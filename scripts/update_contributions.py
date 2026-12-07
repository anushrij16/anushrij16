"""Build a contribution animation and streak from GitHub's public calendar."""

from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import re
from urllib.parse import quote
from xml.etree import ElementTree

from discover_repositories import DiscoveryError, GitHub
from render_snapshot import ROOT, config, fill_markers, snake_section, streak_section
from update_profile import atomic_write, validate_profile

PALETTES = {
    "light": ("#f6f8ff", "#394879", "#54249e", ("#e4e9f7", "#bdcaff", "#8a9ef8", "#5f6edb", "#4148a8")),
    "dark": ("#10182f", "#b1bfdc", "#75f4ff", ("#212d4d", "#293e75", "#4056a9", "#6976df", "#b393ff")),
}


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag != "td" or "ContributionCalendar-day" not in (attributes.get("class") or "").split():
            return
        day, level = attributes.get("data-date"), attributes.get("data-level")
        if day is None and level is None:
            return
        if not day or not re.fullmatch(r"[0-4]", level or ""):
            raise DiscoveryError("GitHub returned an invalid contribution calendar cell")
        parsed = date.fromisoformat(day)
        if parsed in self.days:
            raise DiscoveryError("GitHub returned duplicate contribution calendar dates")
        self.days[parsed] = int(level)


def public_days(page, today):
    parser = CalendarParser()
    parser.feed(page)
    parser.close()
    days = sorted((day, level) for day, level in parser.days.items() if day <= today)
    if (
        not 350 <= len(days) <= 371
        or days[-1][0] < today - timedelta(days=2)
        or any(end[0] - start[0] != timedelta(days=1) for start, end in zip(days, days[1:]))
    ):
        raise DiscoveryError("GitHub's public contribution calendar was incomplete")
    return days


def streak_stats(days):
    longest = run = 0
    for _, level in days:
        run = run + 1 if level else 0
        longest = max(run, longest)
    recent = days if days[-1][1] else days[:-1]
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
    end = today.isoformat()
    start = (today - timedelta(days=364)).isoformat()
    payload, _ = client.request(f"https://github.com/users/{quote(owner, safe='')}/contributions?from={start}&to={end}")
    days = public_days(payload.decode("utf-8"), today)
    stats = streak_stats(days)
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
        # This is the publicly visible calendar. No credential is sent.
        update(GitHub(), datetime.now(timezone.utc).date())
    except (DiscoveryError, ValueError, KeyError, OSError) as error:
        detail = str(error) if isinstance(error, DiscoveryError) else type(error).__name__
        raise SystemExit(f"Contribution update stopped: {detail}") from None


if __name__ == "__main__":
    main()
