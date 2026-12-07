"""Refresh marked project sections from GitHub's public inventory."""

from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree

from detect_skills import LANGUAGE_COLORS, TECH_DETAILS, infer_categories, meaningful_file, scan
from discover_repositories import DiscoveryError, GitHub
from render_snapshot import (
    ROOT, config, fill_markers, project_sections, public_description, public_repositories, read_json, render,
)

PROJECT_SECTIONS = ("skills", "featured", "directory", "statistics", "languages")
PUBLIC_LINKEDIN = "https://www.linkedin.com/in/anushri-j-549a64323/"


def atomic_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = value.encode("utf-8")
    if path.is_file() and path.read_bytes() == encoded:
        return
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(encoded)
            temporary.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def build_inventory(client, owner, previous_ids, settings, cached_projects):
    projects = client.public_inventory(owner, previous_ids)
    included = {name.casefold() for name in settings["include"]}
    excluded = {name.casefold() for name in settings["exclude"]}
    current = {repo["name"].casefold() for repo in projects}
    for repo in projects:
        name = repo["name"].casefold()
        keys = {name} | {alias.casefold() for alias in repo["aliases"] if alias.casefold() not in current}
        repo["isEmpty"] = not repo["defaultBranchRef"]["name"]
        if (
            not repo["isEmpty"]
            and not keys & excluded
            and (not (repo["isArchived"] or repo["isFork"]) or keys & included)
        ):
            client.verify_public(owner, repo)
            tree_id, tree = client.tree(owner, repo)
            repo["tree"] = tree_id
            repo["isEmpty"] = not any(
                item["type"] == "blob"
                and item.get("mode") in {"100644", "100755"}
                and item.get("size", 0) > 0
                and meaningful_file(item["path"])
                for item in tree
            )
            if tree_id and (not repo["isEmpty"] or keys & included):
                cached = cached_projects.get(repo["id"], {})
                if cached.get("tree") == tree_id:
                    repo["languages"] = cached["languages"]
                    repo["technologies"] = cached["technologies"]
                else:
                    repo["languages"] = client.languages(owner, repo)
                    repo["technologies"] = scan(client, owner, repo, tree)
            client.verify_public(owner, repo)
        repo["categories"] = infer_categories(repo)
    return projects


def technology_badges(active, manual_skills):
    baseline = {name.casefold() for group in manual_skills.values() for name in group}
    names = {name for repo in active for name in repo["technologies"] if name.casefold() not in baseline}
    pastel_pills = (
        ("f3ecfe", "c8b6f2", "4a3a78", "8b74d8"),
        ("fdf0f5", "f0c2d4", "7d3651", "d97c98"),
        ("ecf8f3", "b5e2cf", "296150", "5ea892"),
        ("fff5ec", "f2c8a7", "7b4828", "d4885c"),
    )
    tiles = []
    x, y, width = 0, 0, 620
    for idx, name in enumerate(sorted(names, key=str.casefold)):
        color = TECH_DETAILS.get(name, (None, None))[1] or LANGUAGE_COLORS.get(name)
        if not color:
            continue
        bg, stroke, ink, dot = pastel_pills[idx % len(pastel_pills)]
        tile_width = 30 + len(name) * 8
        if x + tile_width > width:
            x, y = 0, y + 34
        label = escape(name)
        tiles.append(
            f'<rect x="{x}" y="{y}" width="{tile_width}" height="28" rx="8" fill="#{bg}" stroke="#{stroke}"/>'
            f'<path d="m{x + 9} {y + 14} 4-4 4 4-4 4z" fill="#{dot}"/>'
            f'<text x="{x + 22}" y="{y + 18}" fill="#{ink}" font-weight="600">{label}</text>'
        )
        x += tile_width + 8
    body = "\n".join(tiles)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {y + 28}" '
        'role="img" aria-labelledby="title" font-family="system-ui, sans-serif" font-size="13">\n'
        f'<title id="title">Detected technology badges</title>\n{body}\n</svg>\n'
    )
    return svg, bool(tiles)


def validate_profile(document, pending_assets=()):
    linkedin_badge = f'<a href="{PUBLIC_LINKEDIN}"><img src="assets/linkedin.svg"'
    linkedin_contact = f"[LinkedIn]({PUBLIC_LINKEDIN})"
    if linkedin_badge not in document or linkedin_contact not in document:
        raise DiscoveryError("The existing LinkedIn badge or contact link is missing or changed")
    expected_intro = {"assets/banner.svg", "assets/introduction.gif", "assets/linkedin.svg"}
    images = set(re.findall(r'(?:src|srcset)="((?:assets|generated)/[^"]+)"', document))
    images.update(re.findall(r'!\[[^\]]*\]\(((?:assets|generated)/[^)]+)\)', document))
    if not expected_intro <= images:
        raise DiscoveryError("The profile header assets are missing")
    for relative in images - set(pending_assets):
        asset = (ROOT / relative).resolve()
        if not asset.is_relative_to(ROOT) or not asset.is_file():
            raise DiscoveryError("A README image could not be resolved locally")


def update(client):
    profile = config("profile")
    settings = config("projects")
    evidence_path = ROOT / "generated" / "project-evidence.json"
    old = read_json(evidence_path) if evidence_path.exists() else {"repositories": []}
    previous_ids = {item["id"]: item["aliases"] for item in old["repositories"]}
    scan_version = sha256(Path(__file__).with_name("detect_skills.py").read_bytes()).hexdigest()
    cached = {
        item["id"]: item for item in old["repositories"]
        if item.get("tree") and old.get("scanVersion") == scan_version
    }
    inventory = build_inventory(client, profile["username"], previous_ids, settings, cached)
    repositories = public_repositories(inventory, profile["username"])
    _, _, active = project_sections(repositories, settings, live=True)
    svg, has_badges = technology_badges(active, config("skills"))
    ElementTree.fromstring(svg)

    readme = ROOT / "README.md"
    original = readme.read_text(encoding="utf-8")
    sections = render(inventory, detected_badges=has_badges, live=True)
    # Check even untouched marker boundaries before preparing the update.
    fill_markers(original, sections)
    rendered = fill_markers(original, {name: sections[name] for name in PROJECT_SECTIONS})
    validate_profile(rendered, {"generated/detected-technologies.svg"})

    activity_ids = {repo["id"] for repo in active}
    records = [
        {
            "id": repo["id"], "name": repo["name"], "aliases": repo["aliases"],
            "url": repo["url"], "tree": repo.get("tree") if repo["id"] in activity_ids else None,
            "languages": repo["languages"] if repo["id"] in activity_ids else [],
            "technologies": {
                name: [
                    {"kind": item["kind"], "path": public_description(item["path"])}
                    for item in evidence
                ]
                for name, evidence in repo["technologies"].items()
            } if repo["id"] in activity_ids else {},
        }
        for repo in repositories
    ]
    # Cross-check the complete inventory again before exposing any source evidence.
    final = client.public_inventory(profile["username"], {})
    signature_fields = ("id", "name", "description", "topics", "isArchived", "isFork", "defaultBranchRef", "size", "pushedAt")
    def signature(projects):
        return {
            tuple(json.dumps(repo[field], sort_keys=True) for field in signature_fields)
            for repo in projects
        }

    if signature(final) != signature(inventory):
        raise DiscoveryError("The public inventory changed during discovery. Retry the update.")

    atomic_write(evidence_path, json.dumps({"scanVersion": scan_version, "repositories": records}, indent=2, ensure_ascii=False) + "\n")
    atomic_write(ROOT / "generated" / "detected-technologies.svg", svg)
    atomic_write(readme, rendered)
    print(f"Validated {len(active)} active projects.")


def main():
    try:
        update(GitHub(token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")))
    except (DiscoveryError, ValueError, TypeError, KeyError, OSError) as error:
        # Server bodies, API URLs, credentials, and repository source are never printed.
        detail = str(error) if isinstance(error, DiscoveryError) else type(error).__name__
        raise SystemExit(f"Profile update stopped: {detail}") from None


if __name__ == "__main__":
    main()
