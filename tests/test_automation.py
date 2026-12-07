import base64
from contextlib import redirect_stdout
from datetime import date, timedelta
from hashlib import sha1
from io import BytesIO, StringIO
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import detect_skills
from discover_repositories import DiscoveryError, GitHub
import render_snapshot
import update_contributions
import update_profile

OWNER = "anushrij16"


def repository(repo_id, name, **changes):
    return {
        "id": repo_id, "name": name, "owner": {"login": OWNER},
        "private": False, "visibility": "public", "description": "",
        "topics": [], "archived": False, "fork": False, "size": 1,
        "default_branch": "main", "pushed_at": "2026-12-04T10:00:00Z", **changes,
    }


class Response(BytesIO):
    def __init__(self, payload, headers=None):
        super().__init__(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
        self.headers = headers or {}


class PublicGitHub:
    """Serve paginated REST data and tracked file fixtures without network access."""

    def __init__(self):
        self.repos = []
        self.files = {}
        self.languages = {}
        self.calls = []
        self.error = None

    def __call__(self, request, timeout):
        parts = urlsplit(request.full_url)
        self.calls.append(parts.path)
        if self.error:
            raise self.error
        if parts.path == f"/users/{OWNER}/repos":
            if parts.query == "page=2":
                return Response([*self.repos[:1], *self.repos[1:]])
            return Response(self.repos[:1], {
                "Link": f'<https://api.github.com/users/{OWNER}/repos?page=2>; rel="next"'
            })
        _, _, owner, name, *endpoint = parts.path.split("/")
        assert owner == OWNER
        repo = next(repo for repo in self.repos if repo["name"] == name)
        assert repo["private"] is False and repo["visibility"] == "public"
        if not endpoint:
            return Response(repo)
        files = list(self.files.get(repo["id"], {}).items())
        if endpoint[0] == "languages":
            return Response(self.languages.get(repo["id"], {}))
        if endpoint[:2] == ["git", "trees"]:
            return Response({"truncated": False, "sha": sha1(repr(files).encode()).hexdigest(), "tree": [
                {"path": path, "type": "blob", "mode": "100644", "size": len(body), "sha": f"{index:040x}"}
                for index, (path, body) in enumerate(files)
            ]})
        if endpoint[:2] == ["git", "blobs"]:
            data = files[int(endpoint[-1], 16)][1].encode()
            return Response({"encoding": "base64", "content": base64.b64encode(data).decode()})
        raise AssertionError(f"Unhandled fixture endpoint {endpoint}")


class LocalProfile(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        for directory in ("config", "assets"):
            shutil.copytree(ROOT / directory, self.workspace / directory)
        self.manual = "\n## Manual Notes\n\nLeave this line as written.\n"
        self.readme = self.workspace / "README.md"
        self.readme.write_text((ROOT / "README.md").read_text(encoding="utf-8") + self.manual, encoding="utf-8")
        for module in (render_snapshot, update_profile, update_contributions):
            replacement = patch.object(module, "ROOT", self.workspace)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.transport = PublicGitHub()
        self.client = GitHub(transport=self.transport, sleep=lambda _: None)

    def refresh(self):
        with redirect_stdout(StringIO()):
            update_profile.update(self.client)
        return self.readme.read_text(encoding="utf-8")

    def directory(self, doc):
        return doc.split("<!-- BEGIN: directory -->")[1].split("<!-- END: directory -->")[0]

    def test_project_lifecycle_and_repeat_run(self):
        self.transport.repos = [
            repository(1, "DevPilot-AI", description="Original description"),
            repository(2, "Empty", size=0), repository(3, "RemoveMe"),
            repository(4, "Private", private=True, visibility="private"),
            repository(5, OWNER), repository(6, "Fork", fork=True),
            repository(7, "ReadmeOnly"),
        ]
        self.transport.files = {
            1: {"package.json": '{"dependencies":{"react":"*"}}', "app.py": "import langgraph\n"},
            3: {"main.py": "print(1)"},
            7: {"README.md": "nothing else", ".github/ISSUE_TEMPLATE/default.yml": "name: test"},
        }
        self.transport.languages = {1: {"Python": 123}}
        initial = self.refresh()
        self.assertIn("2 projects in the active directory", initial)
        self.assertIn("Original description", initial)
        self.assertIn("LangGraph", initial)
        self.assertIn("Agentic AI and automation", initial)
        self.assertIn("React", initial)
        self.assertIn("Python", initial)
        self.assertTrue(initial.endswith(self.manual))
        for name in ("Empty", "Private", "Fork", "ReadmeOnly"):
            self.assertNotIn(f"/{name})", self.directory(initial))
        self.assertNotIn(f"/{OWNER})", self.directory(initial))
        self.assertTrue(all("/Private" not in path for path in self.transport.calls))
        self.assertTrue(all("/Fork" not in path for path in self.transport.calls))
        self.assertEqual(self.directory(initial).count("/DevPilot-AI)"), 1)

        self.transport.repos = [
            repository(1, "Renamed", description="New public description", topics=["hackathon"]),
            repository(2, "Empty"), repository(8, "Latest"), repository(9, "Archived", archived=True),
        ]
        self.transport.files.update({
            2: {"tool.py": "import pandas\n"},
            8: {"main.ino": '#include <HX711.h>'},
        })
        second = self.refresh()
        self.assertIn("3 projects in the active directory", second)
        self.assertIn("New public description", second)
        self.assertIn("Academic and hackathon projects", second)
        self.assertIn("/Empty)", self.directory(second))
        self.assertIn("/Latest)", self.directory(second))
        self.assertNotIn("/RemoveMe)", self.directory(second))
        self.assertNotIn("/Archived)", self.directory(second))
        self.assertNotIn("/DevPilot-AI)", self.directory(second))
        featured = second.split("<!-- BEGIN: featured -->")[1].split("<!-- END: featured -->")[0]
        self.assertIn("[DevPilot AI](https://github.com/anushrij16/Renamed)", featured)
        report = self.workspace / "generated" / "project-evidence.json"
        records = {item["name"]: item for item in json.loads(report.read_text())["repositories"]}
        self.assertEqual(records["Renamed"]["technologies"]["LangGraph"], [{"kind": "source import", "path": "app.py"}])
        self.assertEqual(records["Latest"]["technologies"]["HX711"], [{"kind": "source import", "path": "main.ino"}])
        self.assertNotIn("Private", records)
        self.assertNotIn("RemoveMe", records)
        self.assertTrue(second.endswith(self.manual))
        stamps = {path: path.stat().st_mtime_ns for path in self.workspace.rglob("*") if path.is_file()}
        self.transport.calls.clear()
        self.assertEqual(self.refresh(), second)
        self.assertTrue(all("/git/blobs/" not in path for path in self.transport.calls))
        self.assertTrue(all(path.stat().st_mtime_ns == old for path, old in stamps.items()))

    def test_archiving_existing_project_and_failure_preservation(self):
        self.transport.repos = [repository(1, "Existing")]
        self.transport.files = {1: {"app.py": "import fastapi\n"}}
        self.assertIn("/Existing)", self.directory(self.refresh()))
        self.transport.repos[0]["archived"] = True
        self.assertNotIn("/Existing)", self.directory(self.refresh()))
        before = {path: path.read_bytes() for path in self.workspace.rglob("*") if path.is_file()}
        self.transport.error = URLError("fixture connection error")
        with self.assertRaises(DiscoveryError):
            self.refresh()
        self.assertTrue(all(path.read_bytes() == data for path, data in before.items()))

    def test_inventory_changes_mid_refresh_do_not_publish(self):
        self.transport.repos = [repository(1, "Visible")]
        self.transport.files = {1: {"app.py": "import fastapi\n"}}
        original = self.readme.read_bytes()
        inventory = self.client.public_inventory
        calls = 0

        def unstable(owner, aliases):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.transport.repos[0].update(private=True, visibility="private")
            return inventory(owner, aliases)

        with patch.object(self.client, "public_inventory", unstable), self.assertRaises(DiscoveryError):
            self.refresh()
        self.assertEqual(self.readme.read_bytes(), original)
        self.assertFalse((self.workspace / "generated").exists())

    def test_new_languages_frameworks_and_untrusted_metadata(self):
        self.transport.repos = [repository(
            10, "New-Go-Web", description='<!-- END: directory --> [link](https://example.test) www.example.test',
        )]
        self.transport.files = {10: {
            "main.go": "package main",
            "go.mod": "require github.com/gin-gonic/gin v1.1.0\n",
            "private-5555501234.py": "import polars\n",
        }}
        self.transport.languages = {10: {"Go": 240, "Python": 40}}
        doc = self.refresh()
        self.assertIn("| Go |", doc)
        self.assertIn("**Gin**", doc)
        self.assertIn("Backend development", self.directory(doc))
        self.assertEqual(doc.count("<!-- END: directory -->"), 1)
        self.assertNotIn("](https://example.test)", doc)
        self.assertNotIn("www.example.test", doc)
        record = (self.workspace / "generated/project-evidence.json").read_text(encoding="utf-8")
        self.assertNotIn("5555501234", record)
        self.assertIn("Polars", record)
        before = (ROOT / "README.md").read_text(encoding="utf-8")
        for section in ("header", "about", "education", "achievements", "certifications", "learning", "contact"):
            start, end = f"<!-- BEGIN: {section} -->", f"<!-- END: {section} -->"
            self.assertEqual(doc.split(start)[1].split(end)[0], before.split(start)[1].split(end)[0])

    def test_empty_default_branch_passing_metadata_check(self):
        row = repository(1, "UnbornBranch", size=0)

        def transport(request, timeout):
            if "/git/trees/" in request.full_url:
                raise HTTPError(request.full_url, 409, "empty", {}, BytesIO())
            return Response(row)

        client = GitHub(transport=transport)
        item = {"id": "1", "name": "UnbornBranch", "size": 0, "defaultBranchRef": {"name": "main"}}
        self.assertEqual(client.tree(OWNER, item), (None, []))

    def test_personal_and_credential_like_descriptions_are_omitted(self):
        for description in ("Contact person@example.test", "Phone +91 55555 01234", "password: placeholder123"):
            self.assertEqual(render_snapshot.public_description(description), "")
        regular = "Public prototype for weather alerts"
        self.assertEqual(render_snapshot.public_description(regular), regular)

    def test_invalid_markers_fail_before_generated_writes(self):
        self.readme.write_text(self.readme.read_text(encoding="utf-8").replace("<!-- END: directory -->", ""))
        with self.assertRaises(ValueError):
            self.refresh()
        self.assertFalse((self.workspace / "generated").exists())

    def test_ignored_sources_and_non_public_owner(self):
        self.transport.repos = [
            repository(1, "Visible"), repository(2, "Other", owner={"login": "someone-else"}),
            repository(3, "Internal", visibility="internal"),
        ]
        self.transport.files = {1: {
            "src/main.py": "import cv2\n# import torch",
            "src/generated.py": "# Auto-generated by tool\nimport torch",
            "examples/ai.py": "import torch",
            "vendor/ai.py": "import torch",
            "package-lock.json": '{"dependencies":{"react":"*"}}',
            "build/generated.kt": "import androidx.compose",
        }}
        self.transport.languages = {1: {"Python": 18, "Kotlin": 18}}
        self.refresh()
        evidence = json.loads((self.workspace / "generated/project-evidence.json").read_text())
        self.assertEqual(len(evidence["repositories"]), 1)
        self.assertEqual(set(evidence["repositories"][0]["technologies"]), {"OpenCV", "Python"})

    def test_contribution_workflow_output_and_linked_in(self):
        # A deployed README may reference the project updater's existing badge.
        badge = ROOT / "generated/detected-technologies.svg"
        if badge.is_file():
            local_badge = self.workspace / "generated" / badge.name
            local_badge.parent.mkdir()
            shutil.copyfile(badge, local_badge)
        today = date(2026, 12, 7)
        cells = []
        for index in range(8):
            active = index in (4, 5, 6)
            cells.append({
                "date": (today - timedelta(days=7 - index)).isoformat(),
                "contributionCount": 2 if active else 0,
                "contributionLevel": "FIRST_QUARTILE" if active else "NONE",
            })
        payload = {"data": {"user": {"login": OWNER, "contributionsCollection": {
            "contributionCalendar": {"weeks": [{"contributionDays": cells[:4]}, {"contributionDays": cells[4:]}]}
        }}}}

        def transport(request, timeout):
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture")
            self.assertEqual(request.full_url, "https://api.github.com/graphql")
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.get_header("Content-type"), "application/json")
            query = json.loads(request.data)
            self.assertEqual(query["variables"], {"login": OWNER})
            self.assertIn("contributionCalendar", query["query"])
            return Response(payload)

        with redirect_stdout(StringIO()):
            update_contributions.update(GitHub(transport=transport, token="fixture"), today)
        document = self.readme.read_text(encoding="utf-8")
        self.assertIn("Current streak **3 days**", document)
        self.assertIn('media="(prefers-color-scheme: dark)"', document)
        self.assertEqual(document.count(update_profile.PUBLIC_LINKEDIN), 2)
        self.assertTrue(document.endswith(self.manual))
        for mode in ("dark", "light"):
            element = ElementTree.parse(self.workspace / "assets" / f"contribution-snake-{mode}.svg")
            self.assertEqual(len(list(element.iter("{http://www.w3.org/2000/svg}animateTransform"))), 5)
        generated = [
            self.readme, self.workspace / "generated/contributions.json",
            *(self.workspace / f"assets/contribution-snake-{mode}.svg" for mode in ("dark", "light")),
        ]
        before = {path: path.read_bytes() for path in generated}
        cells.pop(5)
        payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"] = [
            {"contributionDays": cells}
        ]
        client = GitHub(transport=transport, token="fixture")
        with self.assertRaisesRegex(DiscoveryError, "stale or incomplete"):
            update_contributions.update(client, today)

        # GraphQL reports errors inside a successful HTTP response.
        payload["errors"] = [{"message": "fixture only"}]
        with self.assertRaisesRegex(DiscoveryError, "GraphQL returned an error"):
            update_contributions.update(client, today)
        self.assertEqual({path: path.read_bytes() for path in generated}, before)

    def test_streak_does_not_skip_a_zero_day_yesterday(self):
        today = date(2026, 12, 7)
        days = [(today - timedelta(days=2), 1), (today - timedelta(days=1), 0)]
        self.assertEqual(update_contributions.streak_stats(days, today)["currentStreakDays"], 0)
        with self.assertRaisesRegex(DiscoveryError, "Set GITHUB_TOKEN"):
            update_contributions.update(GitHub(), today)


class ApiRetries(unittest.TestCase):
    def test_network_and_rate_limit_recovery(self):
        delays = []
        errors = [
            URLError("offline"),
            HTTPError("https://api.github.com", 429, "rate limit", {"Retry-After": "5"}, BytesIO()),
            HTTPError("https://api.github.com", 503, "temporary", {}, BytesIO()),
        ]

        def transport(request, timeout):
            if errors:
                raise errors.pop(0)
            return Response([])

        result, _ = GitHub(transport=transport, sleep=delays.append).json("/users/example/repos")
        self.assertEqual(result, [])
        self.assertEqual(delays, [1, 5, 4])

    def test_non_retryable_or_long_rate_limit_aborts(self):
        for status, headers in ((401, {}), (403, {}), (429, {"Retry-After": "300"})):
            with self.subTest(status=status, headers=headers):
                def transport(request, timeout):
                    raise HTTPError(request.full_url, status, "error", headers, BytesIO())

                delays = []
                with self.assertRaises(DiscoveryError):
                    GitHub(transport=transport, sleep=delays.append).json("/users/example/repos")
                self.assertEqual(delays, [])

    def test_rate_limit_secondary_403_without_retry_header(self):
        delays = []
        error = HTTPError("https://api.github.com", 403, "limit", {}, BytesIO(b"secondary rate limit"))

        def transport(request, timeout):
            if not delays:
                raise error
            return Response([])

        GitHub(transport=transport, sleep=delays.append).json("/users/example/repos")
        self.assertEqual(delays, [60])


class Detectors(unittest.TestCase):
    def test_supported_dependency_and_config_formats(self):
        cases = [
            ("requirements.txt", "FastAPI>=1\n# torch", "fastapi", detect_skills.dependency_keys),
            ("pyproject.toml", '[project]\ndependencies=["pandas>=2"]', "pandas", detect_skills.dependency_keys),
            ("pom.xml", "<project><dependencies><dependency><artifactId>spring-boot-starter</artifactId></dependency></dependencies></project>", "spring-boot-starter", detect_skills.dependency_keys),
            ("go.mod", "require github.com/gin-gonic/gin v1.1.0\n", "gin-gonic/gin", detect_skills.dependency_keys),
            ("Cargo.toml", '[dependencies]\naxum="0.8"', "axum", detect_skills.dependency_keys),
            ("build.gradle.kts", 'plugins { id("com.android.application") }', "android", detect_skills.configuration_keys),
            ("Dockerfile", "FROM python:3.12", "docker", detect_skills.configuration_keys),
            ("deploy/container.yml", "apiVersion: apps/v1\nkind: Deployment", "kubernetes", detect_skills.configuration_keys),
            ("main.tf", 'resource "aws_s3_bucket" "fixture" {}', "terraform", detect_skills.configuration_keys),
            ("main.ts", 'import {foo} from "@supabase/supabase-js";', "@supabase/supabase-js", detect_skills.source_keys),
        ]
        for path, content, key, detector in cases:
            with self.subTest(path=path):
                self.assertIn(key, detector(path, content))


if __name__ == "__main__":
    unittest.main()
