"""Read and normalize GitHub's public repository inventory."""

import base64
from datetime import datetime, timezone
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://api.github.com"


class DiscoveryError(RuntimeError):
    """An incomplete inventory must never replace a successful one."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHub:
    def __init__(self, token=None, transport=None, sleep=time.sleep):
        self.token = token
        self.transport = transport or build_opener(NoRedirect()).open
        self.sleep = sleep

    def request(self, url, *, missing=(), data=None):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in {"api.github.com", "github.com"}:
            raise DiscoveryError("Unexpected GitHub request destination")
        headers = {"User-Agent": "github-profile-updater"}
        if parts.netloc == "api.github.com":
            headers.update({
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            })
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"
        if data is not None:
            if url != API + "/graphql":
                raise DiscoveryError("Unexpected GitHub GraphQL destination")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers)
        for attempt in range(4):
            delay = 2 ** attempt
            try:
                with self.transport(request, timeout=25) as response:
                    return response.read(), response.headers
            except HTTPError as error:
                status = error.code
                if status in missing:
                    return None, {}
                retry_after = error.headers.get("Retry-After")
                exhausted = error.headers.get("X-RateLimit-Remaining") == "0"
                secondary = status == 403 and b"secondary rate limit" in error.read(4096).lower()
                limited = status == 429 or (status == 403 and (exhausted or secondary or retry_after))
                if limited:
                    reset = error.headers.get("X-RateLimit-Reset")
                    if retry_after and retry_after.isdigit():
                        delay = max(delay, int(retry_after))
                    elif exhausted and reset and reset.isdigit():
                        now = datetime.now(timezone.utc).timestamp()
                        delay = max(delay, int(reset) - now + 1)
                    else:
                        delay = max(delay, 60)
                if attempt == 3 or delay > 90 or not (limited or 500 <= status < 600):
                    raise DiscoveryError(f"GitHub request failed with HTTP {status}") from None
            except (TimeoutError, URLError, OSError):
                if attempt == 3:
                    raise DiscoveryError("GitHub network retries exhausted") from None
            self.sleep(delay)
        raise AssertionError("GitHub retry loop ended unexpectedly")

    def json(self, path, *, missing=()):
        payload, headers = self.request(API + path, missing=missing)
        return (json.loads(payload) if payload is not None else None), headers

    def public_inventory(self, owner, previous_ids):
        login = quote(owner, safe="")
        path = f"/users/{login}/repos?type=owner&per_page=100"
        seen_pages = set()
        repositories = {}
        while path:
            if path in seen_pages:
                raise DiscoveryError("GitHub returned a repeated pagination link")
            seen_pages.add(path)
            page, headers = self.json(path)
            if not isinstance(page, list):
                raise DiscoveryError("Unexpected repository page")
            for row in page:
                if not is_public_owned(row, owner):
                    continue
                name = row["name"]
                if name.casefold() == owner.casefold():
                    continue
                repo_id = str(row["id"])
                old_names = previous_ids.get(repo_id, [])
                if not isinstance(old_names, list):
                    raise DiscoveryError("Unexpected repository identity cache")
                aliases = list(dict.fromkeys([*old_names, name]))
                repositories[repo_id] = {
                    "id": repo_id,
                    "name": name,
                    "aliases": aliases,
                    "url": f"https://github.com/{owner}/{name}",
                    "description": row.get("description") or "",
                    "topics": row.get("topics") or [],
                    "isArchived": row["archived"],
                    "isFork": row["fork"],
                    "visibility": "public",
                    "defaultBranchRef": {"name": row["default_branch"]},
                    "size": row["size"],
                    "pushedAt": row.get("pushed_at"),
                    "languages": [],
                    "technologies": {},
                }
            next_url = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("Link", ""))
            path = None
            if next_url:
                parts = urlsplit(next_url[1])
                expected = f"/users/{login}/repos"
                if parts.scheme != "https" or parts.netloc != "api.github.com" or parts.path != expected:
                    raise DiscoveryError("Unexpected pagination destination")
                path = parts.path + "?" + parts.query
        names = [repo["name"].casefold() for repo in repositories.values()]
        if len(set(names)) != len(names):
            raise DiscoveryError("GitHub returned conflicting repository identities")
        return list(repositories.values())

    def repository_path(self, owner, repo):
        return f'/repos/{quote(owner, safe="")}/{quote(repo["name"], safe="")}'

    def verify_public(self, owner, repo):
        row, _ = self.json(self.repository_path(owner, repo), missing=(404,))
        if not row or not is_public_owned(row, owner) or str(row["id"]) != repo["id"]:
            raise DiscoveryError("Repository visibility or identity changed during discovery")
        return row

    def tree(self, owner, repo):
        branch = quote(repo["defaultBranchRef"]["name"], safe="")
        path = self.repository_path(owner, repo)
        result, _ = self.json(f"{path}/git/trees/{branch}?recursive=1", missing=(404, 409))
        if result is None:
            current = self.verify_public(owner, repo)
            if repo["size"] == 0 and current["size"] == 0 and current["default_branch"] == repo["defaultBranchRef"]["name"]:
                return None, []
            raise DiscoveryError("Repository default branch changed during discovery")
        if result.get("truncated"):
            raise DiscoveryError("GitHub truncated a repository tree")
        return result["sha"], result["tree"]

    def blob(self, owner, repo, sha):
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise DiscoveryError("Unexpected Git blob identifier")
        path = self.repository_path(owner, repo)
        result, _ = self.json(f"{path}/git/blobs/{sha}")
        if result["encoding"] != "base64":
            raise DiscoveryError("Unexpected Git blob encoding")
        return base64.b64decode(result["content"]).decode("utf-8-sig", errors="replace")

    def languages(self, owner, repo):
        path = self.repository_path(owner, repo)
        values, _ = self.json(f"{path}/languages")
        return [{"node": {"name": name}, "size": size} for name, size in sorted(values.items())]


def is_public_owned(row, owner):
    return (
        row.get("private") is False
        and row.get("visibility") == "public"
        and row.get("owner", {}).get("login", "").casefold() == owner.casefold()
        and re.fullmatch(r"[A-Za-z0-9_.-]+", row.get("name", "")) is not None
    )
