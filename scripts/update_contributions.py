"""Build a contribution animation and streak from GitHub's public calendar."""

from datetime import date, datetime, timedelta, timezone
import json
import os
from xml.etree import ElementTree

from discover_repositories import API, DiscoveryError, GitHub
from render_snapshot import ROOT, config, fill_markers, snake_section, streak_section
from update_profile import atomic_write, validate_profile

PALETTES = {
    "light": ("#f6f8ff", "#394879", "#54249e", ("#e4e9f7", "#bdcaff", "#8a9ef8", "#5f6edb", "#4148a8")),
    "dark": ("#10182f", "#b1bfdc", "#75f4ff", ("#212d4d", "#293e75", "#4056a9", "#6976df", "#b393ff")),
}


CALENDAR_QUERY = """
query ProfileCalendar($login: String!) {
  user(login: $login) {
    login
    contributionsCollection {
      contributionCalendar {
        weeks {
          contributionDays { date contributionCount contributionLevel }
        }
      }
    }
  }
}
"""
LEVELS = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}


def contribution_days(client, owner, today):
    if not client.token:
        raise DiscoveryError("Set GITHUB_TOKEN to read the contribution calendar")
    request = json.dumps({"query": CALENDAR_QUERY, "variables": {"login": owner}}).encode("utf-8")
    payload, _ = client.request(API + "/graphql", data=request)
    result = json.loads(payload)
    if result.get("errors"):
        raise DiscoveryError("GitHub GraphQL returned an error for the contribution calendar")
    user = result["data"].get("user")
    if not user or user["login"].casefold() != owner.casefold():
        raise DiscoveryError("GitHub GraphQL did not return the requested profile")
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = {}
    earliest = today - timedelta(days=365)
    for week in weeks:
        for cell in week["contributionDays"]:
            day = date.fromisoformat(cell["date"])
            if not earliest <= day <= today:
                continue
            level = LEVELS[cell["contributionLevel"]]
            count = cell["contributionCount"]
            if type(count) is not int or count < 0 or bool(count) != bool(level):
                raise DiscoveryError("GitHub GraphQL returned inconsistent contribution data")
            if day in days:
                raise DiscoveryError("GitHub GraphQL returned duplicate contribution dates")
            days[day] = level

    ordered = sorted(days.items())
    if (
        not ordered
        or ordered[-1][0] < today - timedelta(days=1)
        or any(end[0] - start[0] != timedelta(days=1) for start, end in zip(ordered, ordered[1:]))
    ):
        raise DiscoveryError("GitHub GraphQL returned a stale or incomplete contribution calendar")
    return ordered


def streak_stats(days, today):
    longest = run = 0
    for _, level in days:
        run = run + 1 if level else 0
        longest = max(run, longest)
    recent = days[:-1] if days[-1] == (today, 0) else days
    current = 0
    for _, level in reversed(recent):
        if not level:
            break
        current += 1
    return {
        "asOf": days[-1][0].isoformat(),
        "currentStreakDays": current,
        "longestStreakDays": longest,
    }


def snake_svg(days, theme):
    background, text_color, snake_color, colors = PALETTES[theme]
    first = days[0][0]
    offset = (first.weekday() + 1) % 7
    columns = {}
    cells = []
    for day, level in days:
        column, row = divmod((day - first).days + offset, 7)
        x, y = 15 + 12 * column, 38 + 12 * row
        columns.setdefault(column, []).append((x, y))
        cells.append(f'<rect x="{x}" y="{y}" width="10" height="10" rx="2" fill="{colors[level]}"/>')
    route = [
        coordinate
        for column, points in columns.items()
        for coordinate in (reversed(points) if column % 2 else points)
    ]
    segments = []
    for index, opacity in enumerate((0.3, 0.45, 0.6, 0.8, 1)):
        trail = [route[max(0, position - (4 - index))] for position in range(len(route))]
        values = ";".join(f"{x + 5} {y + 5}" for x, y in trail)
        x, y = trail[0]
        segments.append(
            f'<circle r="4.2" opacity="{opacity}" transform="translate({x + 5} {y + 5})">'
            '<animateTransform attributeName="transform" type="translate" '
            f'values="{values}" dur="25s" repeatCount="2" calcMode="discrete"/></circle>'
        )
    width = 30 + len(columns) * 12
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 134" role="img" aria-labelledby="title desc">',
        '<title id="title">GitHub contribution snake</title>',
        '<desc id="desc">An animated snake travels across the dates in the public GitHub contribution calendar.</desc>',
        '<style>@media (prefers-reduced-motion: reduce) {.snake {display:none}}</style>',
        f'<rect width="{width}" height="134" rx="12" fill="{background}"/>',
        f'<text x="15" y="25" fill="{text_color}" font-family="system-ui, sans-serif" font-size="15">'
        'GitHub contribution calendar</text>',
        *cells, f'<g class="snake" fill="{snake_color}">', *segments, '</g>', '</svg>', '',
    ])


def update(client, today):
    owner = config("profile")["username"]
    days = contribution_days(client, owner, today)
    stats = streak_stats(days, today)
    assets = {f"assets/contribution-snake-{mode}.svg": snake_svg(days, mode) for mode in PALETTES}
    for svg in assets.values():
        ElementTree.fromstring(svg)
    readme = ROOT / "README.md"
    document = fill_markers(readme.read_text(encoding="utf-8"), {
        "streak": streak_section(owner, stats),
        "snake": snake_section(True),
    })
    validate_profile(document, assets)
    for relative, svg in assets.items():
        atomic_write(ROOT / relative, svg)
    atomic_write(ROOT / "generated" / "contributions.json", json.dumps(stats, indent=2) + "\n")
    atomic_write(readme, document)
    print(f"Validated {len(days)} contribution calendar dates.")


def main():
    try:
        # The workflow uses a token scoped to the public profile repository.
        update(GitHub(token=os.environ.get("GITHUB_TOKEN")), datetime.now(timezone.utc).date())
    except (DiscoveryError, ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        detail = str(error) if isinstance(error, DiscoveryError) else type(error).__name__
        raise SystemExit(f"Contribution update stopped: {detail}") from None


if __name__ == "__main__":
    main()
