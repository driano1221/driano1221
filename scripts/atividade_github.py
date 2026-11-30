"""Render the profile's contribution cards from the seven public projects."""
import argparse
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from html import escape
import json
import os
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

AUTHOR = "driano1221"
BRASILIA = timezone(timedelta(hours=-3))
WEEKS = 26
PROJECTS = {
    "space-cadet-rl": ("Aprendizado por reforço",),
    "enso-local-impact-explorer": ("Clima e meio ambiente",),
    "mariposas-2026": ("Estatística aplicada",),
    "consorcios-mg-dados-territorio": ("Políticas e dados públicos", "Estatística aplicada"),
    "oficina-traducao-editorial": ("IA generativa",),
    "telegram-expense-bot": ("IA generativa",),
    "radar-consorcios-whatsapp": ("Políticas e dados públicos", "Automação e monitoramento"),
}
# Confirmed in the selected projects' code or documented SQL schema.
LANGUAGES = ("Python", "R", "JavaScript", "C++", "SQL")
MONTHS = "jan fev mar abr mai jun jul ago set out nov dez".split()
WEEKDAYS = "seg ter qua qui sex sáb dom".split()
BACK, TEXT, MUTED = "#0F141C", "#F0F4F8", "#A8B2C1"
ACCENT, QUIET, BORDER = "#7CD9C7", "#2B3543", "#303A48"
RADAR_AUTOMATION = (
    "chore: confirmar avanço dos diários",
    "chore: salvar acervo validado do radar",
    "chore: salvar recibos e estado do radar",
    "chore: atualizar sessão do whatsapp",
)


def read_commits(url, token):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "github-profile-activity"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers=headers), timeout=20) as response:
                return json.load(response), response.headers.get("Link", "")
        except HTTPError as error:
            if "Authorization" in headers and error.code in (401, 403, 404):
                del headers["Authorization"]
            elif error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (TimeoutError, URLError):
            if attempt == 2:
                raise
        sleep(2 ** attempt)
    raise RuntimeError("Não foi possível consultar os commits públicos.")


def project_days(repo, start, end, token):
    since = datetime.combine(start, time.min, BRASILIA).astimezone(timezone.utc)
    until = datetime.combine(end + timedelta(days=1), time.min, BRASILIA).astimezone(timezone.utc)
    query = {
        "author": AUTHOR,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "per_page": 100,
    }
    days = set()
    page = 1
    while True:
        params = urlencode({**query, "page": page})
        url = f"https://api.github.com/repos/{AUTHOR}/{repo}/commits?{params}"
        commits, links = read_commits(url, token)
        if not isinstance(commits, list):
            raise ValueError(f"Resposta inesperada ao consultar {repo}.")
        for item in commits:
            if (item.get("author") or {}).get("login") != AUTHOR:
                continue
            commit = item["commit"]
            if repo == "radar-consorcios-whatsapp" and commit["message"].lower().startswith(RADAR_AUTOMATION):
                continue
            authored = datetime.fromisoformat(commit["author"]["date"].replace("Z", "+00:00"))
            day = authored.astimezone(BRASILIA).date()
            if start <= day <= end:
                days.add(day)
        if 'rel="next"' not in links:
            return days
        page += 1


def summarize(activity):
    active = set().union(*activity.values())
    total = sum(map(len, activity.values()))
    counts = Counter({topic: 0 for topics in PROJECTS.values() for topic in topics})
    for project, days in activity.items():
        topics = PROJECTS[project]
        for topic in topics:
            counts[topic] += len(days) / len(topics)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return active, total, [(label, 100 * count / total if total else 0) for label, count in ranked]


def rect(x, y, width, height, fill, radius=0, stroke=None):
    outline = f' stroke="{stroke}"' if stroke else ""
    return f'<rect x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}" rx="{radius:g}" fill="{fill}"{outline}/>'


def label(value, x, y, size, fill=TEXT, bold=False, end=False):
    weight = "600" if bold else "400"
    anchor = "end" if end else "start"
    return (
        f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" fill="{fill}" '
        f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>'
    )


def period_label(start, end):
    first = f"{start.day} {MONTHS[start.month - 1]}"
    if start.year != end.year:
        first += f" {start.year}"
    return f"{first} – {end.day} {MONTHS[end.month - 1]} {end.year}"


def calendar(start, end, active, mobile):
    x, y, step, row, size = (45, 144, 12.25, 17, 9.5) if mobile else (78, 138, 21.35, 23, 17)
    gutter = 20 if mobile else 30
    parts = [label("Calendário de commits", gutter, y - 35, 18 if mobile else 22, bold=True)]
    for weekday, name in enumerate(WEEKDAYS):
        parts.append(label(name, gutter, y + size - 2 + weekday * row, 12 if mobile else 16, MUTED))
    month_labels = {}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        week, weekday = divmod(offset + start.weekday(), 7)
        cell_x = x + step * week
        if offset == 0 or day.day == 1:
            month_labels[week] = MONTHS[day.month - 1]
        parts.append(rect(cell_x, y + weekday * row, size, size, ACCENT if day in active else QUIET, 2 if mobile else 3))
    for week, month in month_labels.items():
        parts.append(label(month, x + step * week, y - 11, 12 if mobile else 17, MUTED))
    legend_y = y + 7 * row + 13
    for legend_x, color, value in ((gutter, ACCENT, "Com atividade"), (148 if mobile else 185, QUIET, "Sem atividade")):
        parts.append(rect(legend_x, legend_y, 12, 12, color, 3))
        parts.append(label(value, legend_x + 19, legend_y + 11, 13 if mobile else 17, MUTED))
    return parts


def themes(ranked, mobile):
    left, right, top, step = (20, 370, 321, 33) if mobile else (665, 1008, 103, 32)
    parts = [label("Temas dos projetos", left, top, 18 if mobile else 22, bold=True)]
    for i, (topic, percent) in enumerate(ranked):
        y = top + 36 + i * step
        parts.extend([
            label(topic, left, y, 14 if mobile else 17.5),
            label(f"{percent:.1f}".replace(".", ",") + "%", right, y, 14 if mobile else 17.5, bold=True, end=True),
            rect(left, y + 10, right - left, 3, QUIET, 1.5),
        ])
        if percent:
            parts.append(rect(left, y + 10, (right - left) * percent / 100, 3, ACCENT, 1.5))
    return parts


def render(start, end, active, ranked, mobile=False):
    width, height = (390, 613) if mobile else (1040, 403)
    gutter, right = (20, 370) if mobile else (30, 1008)
    contents = [
        rect(0.5, 0.5, width - 1, height - 1, BACK, 15, BORDER),
        label("Atividade no GitHub", gutter, 41 if mobile else 49, 23 if mobile else 28, bold=True),
        label(period_label(start, end), gutter if mobile else right, 65 if mobile else 47, 15 if mobile else 19, MUTED, end=not mobile),
        rect(gutter, 80 if mobile else 65, right - gutter, 1, QUIET),
        *calendar(start, end, active, mobile),
        *themes(ranked, mobile),
    ]
    langs_y = 580 if mobile else 378
    contents.extend([
        rect(gutter, 552 if mobile else 348, right - gutter, 1, QUIET),
        label("Linguagens nos projetos", gutter, langs_y, 15 if mobile else 18, bold=True),
        label("  ·  ".join(LANGUAGES), gutter if mobile else 265, langs_y + 22 if mobile else langs_y, 15 if mobile else 18),
        label(f"{len(PROJECTS)} projetos públicos", right, langs_y, 13 if mobile else 17, MUTED, end=True),
    ])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title description" '
        'font-family="system-ui, Segoe UI, sans-serif">\n'
        '<title id="title">Atividade no GitHub</title>\n'
        f'<desc id="description">{len(active)} dias com commits em {len(PROJECTS)} projetos públicos. '
        f'{period_label(start, end)}. Os temas são ponderados por dia e projeto.</desc>\n'
        + "\n".join(contents)
        + "\n</svg>\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end-date", type=date.fromisoformat, default=datetime.now(BRASILIA).date())
    parser.add_argument("--output", type=Path, default=Path("assets"))
    args = parser.parse_args()
    start = args.end_date - timedelta(days=WEEKS * 7 - 1)
    token = os.environ.get("GH_TOKEN")
    activity = {repo: project_days(repo, start, args.end_date, token) for repo in PROJECTS}
    active, total, ranked = summarize(activity)
    args.output.mkdir(parents=True, exist_ok=True)
    for suffix, mobile in (("", False), ("-compacta", True)):
        destination = args.output / f"atividade-github{suffix}.svg"
        destination.write_text(render(start, args.end_date, active, ranked, mobile), encoding="utf-8", newline="\n")
    print(f"{period_label(start, args.end_date)}: {len(active)} dias com commits, {total} dias por projeto.")
    print(", ".join(f"{name}: {len(days)}" for name, days in activity.items()))


if __name__ == "__main__":
    main()
