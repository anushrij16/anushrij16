"""Render the local profile from the supplied public GitHub CLI export."""

import argparse
from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    data = path.read_bytes()
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    return json.loads(data.decode(encoding))


def config(name):
    return read_json(ROOT / "config" / f"{name}.json")


def bullets(items):
    return "\n".join(f"- {item}" for item in items)


def plain(value):
    """Keep inventory text from introducing Markdown, HTML, or image URLs."""
    safe = escape(" ".join(value.split())).replace("@", "&#64;").replace(":", "&#58;")
    safe = re.sub(r"(?i)\bwww\.", lambda match: match[0][:-1] + "&#46;", safe)
    return re.sub(r"([\\\x60*_\[\]{}()!#|])", r"\\\1", safe)



PRIVATE_TEXT = re.compile(
    r"(?:[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}"
    r"|(?<!\w)\+?\d(?:[(). \t-]*\d){9,14}(?!\w)"
    r"|\b(?:gh[pousr]_[A-Z0-9]{20,}|github_pat_[A-Z0-9_]{20,}|AKIA[A-Z0-9]{16}|AIza[A-Z0-9_-]{35})\b"
    r"|\b(?:token|password|secret|api[_ -]?key)\s*[:=]\s*\S{8,})",
    re.IGNORECASE,
)


def public_description(description):
    """Omit descriptions that look like contact details or credentials."""
    return "" if PRIVATE_TEXT.search(description) else description


def public_repositories(inventory, username):
    # The CLI export is a user-supplied public inventory. Reject explicit
    # non-public metadata when available and require canonical owner URLs.
    repositories = {}
    for repo in inventory:
        name = repo["name"]
        if repo.get("isPrivate") or repo.get("private"):
            continue
        if repo.get("visibility", "public").lower() != "public":
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            continue
        url = urlsplit(repo["url"])
        if url.geturl() != f"https://github.com/{username}/{name}":
            continue
        if name.casefold() != username.casefold():
            repositories[name.casefold()] = repo
    return sorted(repositories.values(), key=lambda repo: repo["name"].casefold())


def project_sections(repositories, settings, *, live=False):
    featured = {}
    directory = defaultdict(list)
    learning = []
    inactive = []
    active = []
    current_names = {repo["name"].casefold() for repo in repositories}
    settings_by_name = {name.casefold(): value for name, value in settings["overrides"].items()}
    excluded = {name.casefold() for name in settings["exclude"]}
    included = {name.casefold() for name in settings["include"]}
    for repo in repositories:
        name = repo["name"]
        key = name.casefold()
        aliases = [key, *(alias.casefold() for alias in reversed(repo.get("aliases", []))
                           if alias.casefold() not in current_names)]
        if excluded.intersection(aliases):
            continue
        project = next((settings_by_name[alias] for alias in aliases if alias in settings_by_name), {})
        title = plain(project.get("title", name))
        description = public_description(repo.get("description") or "")
        summary = (description if live else "") or project.get("summary") or description or "Description pending."
        item = f"[{title}]({repo['url']}) — {plain(summary)}"
        categories = list(dict.fromkeys([*project.get("categories", []), *repo.get("categories", [])]))
        categories = categories or ["Uncategorized"]
        empty = repo.get("isEmpty", not (repo.get("defaultBranchRef") or {}).get("name"))
        if not included.intersection(aliases) and (empty or repo.get("isArchived") or repo.get("isFork")):
            if not live:
                inactive.append(f"{item} · {', '.join(map(plain, categories))}")
            continue
        active.append(repo)
        for alias in aliases:
            featured[alias] = (key, item)
        if project.get("learning") or "practice" in repo.get("topics", []):
            learning.append(f"{item} · {', '.join(map(plain, categories))}")
            continue
        primary, *additional = categories
        if additional:
            item += " · " + ", ".join(map(plain, additional))
        directory[primary].append(item)

    sections = [f"{len(active)} projects in the active directory."]
    sections.extend(f"### {plain(category)}\n\n{bullets(items)}" for category, items in sorted(directory.items()))
    if learning:
        sections.append(f"### Learning Projects\n\n{bullets(learning)}")
    if inactive:
        sections.append(f"<details>\n<summary>Other public repositories</summary>\n\n{bullets(inactive)}\n\n</details>")
    chosen = {
        featured[key][0]: featured[key][1]
        for name in settings["featured"] if (key := name.casefold()) in featured
    }
    selected = list(chosen.values())
    return bullets(selected), "\n\n".join(sections), active


def render(inventory, detected_badges=False, *, live=False):
    profile = config("profile")
    skills = config("skills")
    credentials = config("achievements")
    stats = config("stats")
    generated_stats = ROOT / "generated" / "contributions.json"
    if generated_stats.is_file():
        stats = read_json(generated_stats)
    username = profile["username"]
    linkedin = profile["linkedin"]
    portfolio_url = profile.get("portfolio", f"https://{username}.github.io/")
    email = profile.get("email", "anushj1626@gmail.com")
    phone = profile.get("phone", "+91 8807354215")
    phone_href = re.sub(r"[^+\d]", "", phone)
    repositories = public_repositories(inventory, username)
    featured, directory, active = project_sections(repositories, config("projects"), live=live)

    language_bytes = Counter()
    evidence = defaultdict(list)
    for repo in active:
        for language in repo.get("languages", []):
            name = language["node"]["name"]
            language_bytes[name] += language["size"]
            evidence[name].append(repo["name"])

    baseline = {name.casefold() for group in skills.values() for name in group}
    by_category = defaultdict(list)
    if live:
        from detect_skills import TECH_DETAILS

        evidence.clear()
        for repo in active:
            for name in repo.get("technologies", {}):
                evidence[name].append(repo["name"])
        for name in sorted(evidence, key=str.casefold):
            if name.casefold() not in baseline:
                category, _ = TECH_DETAILS.get(name, ("Programming languages and file types", None))
                by_category[category].append(f"**{plain(name)}** · {', '.join(map(plain, evidence[name]))}")
    else:
        by_category["Language and file classifications"] = [
            f"**{plain(name)}** · {', '.join(map(plain, evidence[name]))}"
            for name in sorted(evidence, key=str.casefold) if name.casefold() not in baseline
        ]
    skill_lines = [f"**{group}** · {', '.join(names)}" for group, names in skills.items()]
    skill_sections = [
        "### Resume and Confirmed Skills",
        '<img src="assets/tech-icons.svg" width="178" alt="JavaScript, Kotlin, React, and Git">',
        "\n\n".join(skill_lines),
    ]
    if any(by_category.values()):
        skill_sections.append("### Additional Technology Signals from Public Projects")
        if detected_badges:
            skill_sections.append("![Detected technology badges](generated/detected-technologies.svg)")
        for category, entries in sorted(by_category.items()):
            if entries:
                skill_sections.append(f"**{category}**\n\n{bullets(entries)}")

    total = sum(language_bytes.values())
    languages = ["Share of GitHub-reported language bytes across the active directory.", ""]
    if total:
        languages.extend(["| Language or file type | Share |", "| --- | ---: |"])
        for name, size in sorted(language_bytes.items(), key=lambda item: (-item[1], item[0])):
            share = f"{size / total:.1%}" if size / total >= 0.001 else "<0.1%"
            languages.append(f"| {plain(name)} | {share} |")
    else:
        languages.append("Language breakdown unavailable.")

    streak = streak_section(username, stats)

    certifications = bullets(credentials["certifications"])
    if credentials["internships"]:
        certifications += "\n\n### Internships\n\n" + bullets(credentials["internships"])

    snake = snake_section(
        all((ROOT / "assets" / f"contribution-snake-{mode}.svg").is_file() for mode in ("dark", "light"))
    )
    inventory_source = "the GitHub public inventory" if live else "the supplied inventory"

    return {
        "header": (
            '<p align="center">\n'
            '  <img src="assets/banner.svg" width="960" alt="Anushri J, engineering student and aspiring software engineer">\n'
            '</p>\n<p align="center">\n'
            '  <img src="assets/introduction.gif" width="480" alt="Hello, I’m Anushri J. I explore software, AI, and web and mobile development.">\n'
            f'  <br>\n'
            f'  <a href="{portfolio_url}"><img src="assets/portfolio.svg" height="36" alt="Live Portfolio"></a>\n'
            f'  <a href="{linkedin}"><img src="assets/linkedin.svg" height="36" alt="Connect with Anushri J on LinkedIn"></a>\n'
            f'  <a href="mailto:{email}"><img src="assets/email.svg" height="36" alt="Email {email}"></a>\n'
            f'  <a href="tel:{phone_href}"><img src="assets/phone.svg" height="36" alt="Phone {phone}"></a>\n'
            '</p>'
        ),
        "about": profile["about"],
        "education": (
            f"**{profile['degree']}** · {profile['institution']}\n\n"
            f"Expected graduation **{profile['graduation']}** · CGPA **{profile['cgpa']}** · {profile['location']}\n\n"
            + " · ".join(profile["interests"])
        ),
        "skills": "\n\n".join(skill_sections),
        "featured": featured or "Featured projects will appear here after selection.",
        "directory": directory,
        "achievements": bullets(credentials["achievements"]),
        "certifications": certifications,
        "statistics": (
            f"**{len(repositories)} public repositories** in {inventory_source} · "
            f"**{len(active)}** in the active project directory.\n\n"
            f"[View GitHub activity](https://github.com/{username})"
        ),
        "languages": "\n".join(languages),
        "streak": streak,
        "snake": snake,
        "learning": bullets(profile["learning"]),
        "contact": f"[Live Portfolio]({portfolio_url}) · [Email: {email}](mailto:{email}) · [Phone: {phone}](tel:{phone_href}) · [LinkedIn]({linkedin}) · [GitHub](https://github.com/{username})",
    }


def streak_section(username, stats):
    streak = f"[View the contribution calendar](https://github.com/{username}#year-list-container)."
    if stats["asOf"] and all(type(stats[key]) is int and stats[key] >= 0 for key in ("currentStreakDays", "longestStreakDays")):
        streak = (
            f"Current streak **{stats['currentStreakDays']} days** · "
            f"Longest in the calendar **{stats['longestStreakDays']} days** · "
            f"As of {plain(stats['asOf'])}.\n\n{streak}"
        )
    else:
        streak = f"Verified streak totals are currently unavailable. {streak}"

    return streak


def snake_section(available):
    if not available:
        return "The animation will appear after the first successful contribution refresh."
    return (
        '<picture>\n'
        '  <source media="(prefers-color-scheme: dark)" srcset="assets/contribution-snake-dark.svg">\n'
        '  <img src="assets/contribution-snake-light.svg" alt="Animated GitHub contribution calendar">\n'
        '</picture>'
    )


def fill_markers(document, sections):
    for name, body in sections.items():
        start = f"<!-- BEGIN: {name} -->"
        end = f"<!-- END: {name} -->"
        if document.count(start) != 1 or document.count(end) != 1:
            raise ValueError(f"Expected one marker pair for {name}")
        prefix, remainder = document.split(start)
        if end not in remainder:
            raise ValueError(f"Invalid marker order for {name}")
        previous_body, suffix = remainder.split(end)
        if "<!-- BEGIN:" in previous_body or "<!-- END:" in previous_body:
            raise ValueError(f"Overlapping markers for {name}")
        document = f"{prefix}{start}\n{body.rstrip()}\n{end}{suffix}"
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path, help="GitHub CLI public inventory JSON")
    args = parser.parse_args()
    output = ROOT / "README.md"
    source = output if output.exists() else ROOT / "profile.template.md"
    before = source.read_text(encoding="utf-8")
    after = fill_markers(before, render(read_json(args.inventory)))
    if not output.exists() or before != after:
        output.write_text(after, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
