#!/usr/bin/env python3
"""Render the animated SVG cards (and README.md) for the GitHub profile.

Standard library only, so the workflow needs no `pip install`.

    python profile/render.py              # real data; needs GH_TOKEN (or GITHUB_TOKEN)
    python profile/render.py --demo --out preview   # fake data, for local previews only

Edit profile/config.json to change any text; this file only draws.
"""
import base64
import datetime as dt
import hashlib
import json
import os
import random
import re
import sys
import urllib.request
from html import escape
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))

T = {
    "bg": "#0b1020", "panel": "#121a36", "line": "#24305c", "text": "#e8ebf7",
    "muted": "#8f98c2", "dim": "#5b6591",
    "a1": "#c084fc", "a2": "#22d3ee", "a3": "#f472b6", "a4": "#86efac", "a5": "#fbbf24",
}
ACCENTS = [T["a1"], T["a2"], T["a3"], T["a4"], T["a5"]]
HEAT = ["#161d3b", "#3b2470", "#6633b8", "#9d5cf5", "#d4b5ff"]
SANS = "'Segoe UI',Ubuntu,'Helvetica Neue',Arial,sans-serif"
MONO = "'Cascadia Code','JetBrains Mono',Consolas,'SF Mono',Menlo,monospace"

BASE_CSS = Template("""
text{font-family:$sans;fill:$text}
.mono{font-family:$mono}
.fade{opacity:0;animation:fade .7s ease-out forwards}
.rise{opacity:0;animation:rise .7s cubic-bezier(.2,.8,.2,1) forwards}
.grow{transform:scaleX(0);transform-box:fill-box;transform-origin:left center;animation:grow 1.2s cubic-bezier(.2,.8,.2,1) .3s forwards}
.draw{stroke-dasharray:1;stroke-dashoffset:1;animation:draw 2.2s ease-out .3s forwards}
.blink{animation:blink 1.1s steps(1) infinite}
.spin{animation:spin 26s linear infinite}
.spinr{animation:spin 40s linear infinite reverse}
.float{animation:float 10s ease-in-out infinite alternate}
.pulse{transform-box:fill-box;transform-origin:center;animation:pulse 2.2s ease-in-out infinite}
@keyframes fade{to{opacity:1}}
@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)}}
@keyframes grow{to{transform:scaleX(1)}}
@keyframes draw{to{stroke-dashoffset:0}}
@keyframes blink{50%{opacity:0}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes float{to{transform:translate(36px,-14px)}}
@keyframes pulse{50%{transform:scale(2.2);opacity:0}}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01s!important;animation-delay:0s!important;animation-iteration-count:1!important}}
""").substitute(sans=SANS, mono=MONO, text=T["text"])


# ---------------------------------------------------------------- helpers
def e(s):
    return escape(str(s), quote=True)


def t(x, y, s, size=14, fill=None, weight=None, cls="", anchor=None,
      delay=None, spacing=None, raw=False, extra=""):
    a = [f'x="{x:g}"', f'y="{y:g}"', f'font-size="{size}"']
    if weight:
        a.append(f'font-weight="{weight}"')
    if anchor:
        a.append(f'text-anchor="{anchor}"')
    if spacing:
        a.append(f'letter-spacing="{spacing}"')
    if cls:
        a.append(f'class="{cls}"')
    st = []
    if fill:
        st.append(f"fill:{fill}")
    if delay is not None:
        st.append(f"animation-delay:{delay:.2f}s")
    if st:
        a.append(f'style="{";".join(st)}"')
    if extra:
        a.append(extra)
    return f'<text {" ".join(a)}>{s if raw else e(s)}</text>'


def d(delay):
    return f'style="animation-delay:{delay:.2f}s"'


def heading(x, y, label, delay=0.0):
    return (f'<g class="fade" {d(delay)}>'
            f'<rect x="{x}" y="{y - 11}" width="4" height="14" rx="2" fill="url(#g)"/>'
            + t(x + 14, y, label.upper(), 12, T["muted"], 600, "mono", spacing=2.5)
            + "</g>")


def card(w, h, title, body, css="", defs=""):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="title">'
        f'<title id="title">{e(title)}</title>'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{T["a1"]}"/><stop offset="1" stop-color="{T["a2"]}"/>'
        f'</linearGradient><clipPath id="clip"><rect width="{w}" height="{h}" rx="16"/></clipPath>{defs}</defs>'
        f"<style>{BASE_CSS}{css}</style>"
        f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="16" fill="{T["bg"]}" stroke="{T["line"]}"/>'
        f"{body}</svg>\n"
    )


def wrap(s, n):
    lines, cur = [], ""
    for word in s.split():
        if cur and len(cur) + 1 + len(word) > n:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    if cur:
        lines.append(cur)
    return lines


def kfmt(n):
    if n >= 10000:
        return f"{n / 1000:.0f}k"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def mday(iso):
    return dt.date.fromisoformat(iso).strftime("%b %d").replace(" 0", " ")


def pill(x, y, label, color, size=12.5, h=26, delay=0.0):
    w = len(label) * size * 0.6 + 24
    return w, (f'<g class="rise" {d(delay)}>'
               f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h}" rx="{h / 2:g}" '
               f'fill="{color}" fill-opacity=".1" stroke="{color}" stroke-opacity=".55"/>'
               + t(x + w / 2, y + h / 2 + size * 0.36, label, size, color, 500, "mono", "middle")
               + "</g>")


# ---------------------------------------------------------------- data
QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    repositories(ownerAffiliations: OWNER, first: 100,
                 orderBy: {field: UPDATED_AT, direction: DESC}) {
      totalCount
      nodes {
        ...Repo
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    pinnedItems(first: 6, types: REPOSITORY) { nodes { ... on Repository { ...Repo } } }
    contributionsCollection {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount contributionLevel weekday } }
      }
    }
  }
}
fragment Repo on Repository {
  name description url stargazerCount forkCount isFork isArchived pushedAt
  primaryLanguage { name color }
  repositoryTopics(first: 6) { nodes { topic { name } } }
}"""
LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
          "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}


def scrape_calendar(login):
    """Read the public contribution graph exactly as github.com shows it on the profile.

    The workflow's GITHUB_TOKEN only sees part of a user's activity through the API,
    so the public graph is the source of truth for the calendar, streaks and activity.
    """
    req = urllib.request.Request(f"https://github.com/users/{login}/contributions",
                                 headers={"User-Agent": "profile-cards"})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8")
    cells = {}
    for tag in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", html):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
        if "data-date" in a and "id" in a:
            cells[a["id"]] = [a["data-date"], 0, int(a.get("data-level", 0))]
    for fid, txt in re.findall(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>([^<]*)</tool-tip>', html):
        m = re.match(r"\s*([\d,]+) contribution", txt)
        if fid in cells and m:
            cells[fid][1] = int(m.group(1).replace(",", ""))
    if len(cells) < 300:
        raise ValueError(f"only found {len(cells)} days")
    weeks, week = [], []
    for iso, count, level in sorted(cells.values()):
        wd = (dt.date.fromisoformat(iso).weekday() + 1) % 7  # Sunday = 0
        if week and wd == 0:
            weeks.append(week)
            week = []
        week.append((iso, count, level, wd))
    weeks.append(week)
    m = re.search(r"([\d,]+)\s+contributions?\s+in the last year", re.sub(r"\s+", " ", html))
    total = int(m.group(1).replace(",", "")) if m else sum(d[1] for w in weeks for d in w)
    return weeks, total


def fetch(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-cards"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.load(r)
    if res.get("errors") or not res.get("data", {}).get("user"):
        sys.exit(f"GitHub API error: {res.get('errors')}")
    u = res["data"]["user"]
    repos = u["repositories"]
    sizes, colors = {}, {}
    skip = set(CFG.get("exclude_languages", []))
    own = [n for n in repos["nodes"] if not n["isFork"]]  # forks are other people's code
    for node in own:
        for edge in node["languages"]["edges"]:
            name = edge["node"]["name"]
            if name in skip:
                continue
            sizes[name] = sizes.get(name, 0) + edge["size"]
            colors[name] = edge["node"]["color"] or T["muted"]
    cc = u["contributionsCollection"]
    try:
        weeks, total = scrape_calendar(login)
    except Exception as err:  # page layout changed: fall back to the (partial) API calendar
        print(f"warning: could not read the public contribution graph ({err}); using the API", file=sys.stderr)
        weeks = [[(x["date"], x["contributionCount"], LEVELS[x["contributionLevel"]], x["weekday"])
                  for x in w["contributionDays"]] for w in cc["contributionCalendar"]["weeks"]]
        total = cc["contributionCalendar"]["totalContributions"]
    return {
        "stars": sum(n["stargazerCount"] for n in own),
        "prs": u["pullRequests"]["totalCount"],
        "issues": u["issues"]["totalCount"],
        "repos": repos["totalCount"],
        "followers": u["followers"]["totalCount"],
        "total": total,
        "langs": langs_from(sizes, colors),
        "weeks": weeks,
        "projects": pick_projects(u["pinnedItems"]["nodes"], repos["nodes"]),
    }


def pick_projects(pinned, owned):
    """Repos named in config "featured" first, then pinned repos, then recently pushed own repos."""
    want = CFG.get("project_count", 4)
    by_name = {r["name"].lower(): r for r in owned}
    chosen = []
    for name in CFG.get("featured", []):
        r = by_name.get(name.lower())
        if r is None:
            print(f"warning: featured repo {name!r} not found", file=sys.stderr)
        elif r not in chosen:
            chosen.append(r)
    chosen += [r for r in pinned if r and r["name"] not in {c["name"] for c in chosen}]
    names = {r["name"] for r in chosen}
    rest = sorted((r for r in owned if not r["isArchived"] and not r["isFork"]
                   and r["name"] != CFG["login"] and r["name"] not in names),
                  key=lambda r: r["pushedAt"] or "", reverse=True)
    chosen += rest[:max(0, want - len(chosen))]
    notes = CFG.get("project_desc", {})
    out = []
    for r in chosen[:want]:
        lang = r["primaryLanguage"] or {}
        out.append({
            "name": r["name"],
            "desc": (notes.get(r["name"]) or r["description"]
                     or "No description yet — add one in the repo's About settings."),
            "url": r["url"],
            "stars": r["stargazerCount"], "forks": r["forkCount"], "fork": r["isFork"],
            "lang": lang.get("name"), "lang_color": lang.get("color") or T["muted"],
            "tags": [n["topic"]["name"] for n in r["repositoryTopics"]["nodes"]],
        })
    return out


def langs_from(sizes, colors):
    total = sum(sizes.values()) or 1
    ranked = sorted(sizes.items(), key=lambda kv: -kv[1])
    return [(name, colors[name], size * 100 / total) for name, size in ranked]


def demo():
    """Made-up numbers, only for previewing the layout locally."""
    rnd = random.Random(7)
    today = dt.datetime.now(dt.timezone.utc).date()
    start = today - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    days, cur = [], start
    while cur <= today:
        busy = rnd.random() < (0.55 if cur.weekday() < 5 else 0.25)
        days.append((cur.isoformat(), rnd.randint(1, 12) if busy else 0, cur))
        cur += dt.timedelta(days=1)
    for i in range(1, 9):  # make a visible current streak
        iso, _, day = days[-i]
        days[-i] = (iso, max(days[-i][1], rnd.randint(1, 6)), day)
    counts = sorted(c for _, c, _ in days if c)
    q = [counts[len(counts) * k // 4] for k in (1, 2, 3)]
    weeks, week = [], []
    for iso, c, day in days:
        lvl = 0 if c == 0 else 1 + sum(c > v for v in q)
        week.append((iso, c, lvl, (day.weekday() + 1) % 7))
        if len(week) == 7:
            weeks.append(week)
            week = []
    if week:
        weeks.append(week)
    sizes = {"JavaScript": 410, "Python": 320, "C#": 150, "HTML": 90, "CSS": 60, "TypeScript": 40}
    colors = {"JavaScript": "#f1e05a", "Python": "#3572A5", "C#": "#178600",
              "HTML": "#e34c26", "CSS": "#663399", "TypeScript": "#3178c6"}
    projects = [
        {"name": "DriverDrowsinessDetection", "desc": CFG["project_desc"]["DriverDrowsinessDetection"],
         "url": "#", "stars": 3, "forks": 1, "fork": False, "lang": "Jupyter Notebook",
         "lang_color": "#DA5B0B", "tags": ["opencv", "cnn", "deep-learning"]},
        {"name": "sentinel-reverse-proxy", "desc": "", "url": "#", "stars": 0, "forks": 0, "fork": False,
         "lang": "JavaScript", "lang_color": "#f1e05a", "tags": []},
        {"name": "Intelligent_Traffic_Management", "desc": CFG["project_desc"]["Intelligent_Traffic_Management"],
         "url": "#", "stars": 1, "forks": 0, "fork": True, "lang": None, "lang_color": T["muted"],
         "tags": ["mern", "jenkins"]},
        {"name": "skylark-monday-bi-agent", "desc": "", "url": "#", "stars": 0, "forks": 0, "fork": False,
         "lang": "Python", "lang_color": "#3572A5", "tags": ["agents", "bi"]},
    ]
    for p in projects:
        p["desc"] = p["desc"] or "No description yet — add one in the repo's About settings."
    return {"stars": 12, "commits": 486, "prs": 23, "issues": 9, "repos": 18, "followers": 15,
            "total": sum(c for _, c, _ in days), "langs": langs_from(sizes, colors), "weeks": weeks,
            "projects": projects}


def streaks(days):
    """days: list of (date, count). Returns (current, cur_start, cur_end, longest, l_start, l_end)."""
    best = (0, None, None)
    run, run_start = 0, None
    for iso, c in days:
        if c:
            run_start = iso if run == 0 else run_start
            run += 1
            if run > best[0]:
                best = (run, run_start, iso)
        else:
            run = 0
    i = len(days) - 1
    if i >= 0 and days[i][1] == 0:  # today not counted yet
        i -= 1
    end, cur = (days[i][0] if i >= 0 else None), 0
    while i >= 0 and days[i][1]:
        cur += 1
        i -= 1
    start = days[i + 1][0] if cur else None
    return cur, start, end if cur else None, *best


# ---------------------------------------------------------------- cards
def c_header():
    W, H = 840, 230
    roles = CFG["roles"]
    per, n = 3.2, len(roles)
    p = 100 / n
    css = (f"@keyframes cyc{{0%{{opacity:0;transform:translateY(8px)}}"
           f"{p * .1:.2f}%{{opacity:1;transform:translateY(0)}}"
           f"{p * .85:.2f}%{{opacity:1;transform:translateY(0)}}"
           f"{p:.2f}%,100%{{opacity:0;transform:translateY(-8px)}}}}"
           f".role{{opacity:0;animation:cyc {per * n:g}s infinite}}")
    defs = (f'<radialGradient id="o1"><stop offset="0" stop-color="{T["a1"]}" stop-opacity=".35"/>'
            f'<stop offset="1" stop-color="{T["a1"]}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="o2"><stop offset="0" stop-color="{T["a2"]}" stop-opacity=".25"/>'
            f'<stop offset="1" stop-color="{T["a2"]}" stop-opacity="0"/></radialGradient>'
            f'<pattern id="dots" width="20" height="20" patternUnits="userSpaceOnUse">'
            f'<circle cx="2" cy="2" r="1" fill="{T["line"]}"/></pattern>')
    b = [f'<g clip-path="url(#clip)"><rect width="{W}" height="{H}" fill="url(#dots)" opacity=".7"/>'
         f'<g class="float"><circle cx="110" cy="30" r="170" fill="url(#o1)"/></g>'
         f'<g class="float" style="animation-duration:13s;animation-delay:-5s">'
         f'<circle cx="720" cy="220" r="190" fill="url(#o2)"/></g></g>']
    b.append(t(48, 64, CFG["greeting"], 13, T["a2"], 600, "mono rise", spacing=3))
    b.append(t(45, 122, CFG["name"], 52, "url(#g)", 800, "rise", delay=.15, spacing=-1))
    b.append(t(48, 164, "&gt;", 18, T["a1"], 700, "mono fade", delay=.4, raw=True))
    for i, role in enumerate(roles):
        caret_x = 72 + len(role) * 10.8 + 4
        b.append(f'<g class="role" {d(i * per + .4)}>'
                 + t(72, 164, role, 18, T["text"], None, "mono")
                 + f'<rect class="blink" x="{caret_x:g}" y="149" width="9" height="19" fill="{T["a2"]}"/></g>')
    b.append(t(48, 200, "   ·   ".join(CFG["meta"]), 13, T["muted"], None, "fade",
               delay=.7, extra='xml:space="preserve"'))
    # orbit decoration
    cx, cy = 705, 115
    b.append(f'<g transform="translate({cx},{cy})"><g class="fade" {d(.5)}>'
             f'<circle r="86" fill="none" stroke="{T["line"]}"/>'
             f'<g class="spin"><circle r="72" fill="none" stroke="{T["a1"]}" stroke-opacity=".55" '
             f'stroke-dasharray="3 9"/><circle cx="72" r="5" fill="{T["a1"]}"/>'
             f'<circle cx="-51" cy="51" r="3.5" fill="{T["a3"]}"/></g>'
             f'<g class="spinr"><circle r="50" fill="none" stroke="{T["a2"]}" stroke-opacity=".5" '
             f'stroke-dasharray="14 10"/><circle cy="-50" r="4" fill="{T["a2"]}"/></g>'
             f'<circle r="32" fill="{T["panel"]}" stroke="{T["line"]}"/>'
             + t(0, 8, CFG["monogram"], 22, "url(#g)", 800, "mono", "middle")
             + "</g></g>")
    return card(W, H, f'{CFG["name"]} — {CFG["roles"][0]}', "".join(b), css, defs)


def fetch_avatar(login):
    """Current GitHub avatar as a data URI (an SVG shown on GitHub may not load outside images)."""
    try:
        req = urllib.request.Request(f"https://github.com/{login}.png?size=96",
                                     headers={"User-Agent": "profile-cards"})
        with urllib.request.urlopen(req, timeout=30) as r:
            kind = r.headers.get_content_type() or "image/png"
            return f"data:{kind};base64," + base64.b64encode(r.read()).decode()
    except Exception as err:
        print(f"warning: could not fetch avatar ({err}); using the monogram", file=sys.stderr)
        return None


def c_about(avatar=None):
    chat = CFG["chat"]
    W, pad, fs, lh = 840, 28, 13.5, 19
    maxw = 580  # widest bubble
    chars = int((maxw - 32) / (fs * 0.49))
    css = (".pop{opacity:0;transform-box:fill-box;animation:pop .45s cubic-bezier(.2,1.3,.4,1) forwards}"
           ".pl{transform-origin:left bottom}.pr{transform-origin:right bottom}"
           "@keyframes pop{from{opacity:0;transform:scale(.85)}to{opacity:1;transform:scale(1)}}"
           ".typing{opacity:0;animation:typing 1s ease both}"
           "@keyframes typing{0%{opacity:0}15%,85%{opacity:1}100%{opacity:0}}"
           ".dot{animation:bounce .9s ease-in-out infinite}"
           "@keyframes bounce{0%,60%,100%{transform:translateY(0)}30%{transform:translateY(-4px)}}")
    defs = '<clipPath id="av"><circle cx="46" cy="38" r="18"/></clipPath>'

    # header bar: avatar, name, status, label
    b = [f'<path d="M1 17a16 16 0 0 1 16-16h{W - 34}a16 16 0 0 1 16 16v59H1z" fill="{T["panel"]}"/>',
         f'<line x1="1" y1="76" x2="{W - 1}" y2="76" stroke="{T["line"]}"/>',
         f'<circle cx="46" cy="38" r="19.5" fill="none" stroke="url(#g)" stroke-width="1.5"/>']
    if avatar:
        b.append(f'<image href="{avatar}" x="28" y="20" width="36" height="36" clip-path="url(#av)" '
                 f'preserveAspectRatio="xMidYMid slice"/>')
    else:
        b.append(f'<circle cx="46" cy="38" r="18" fill="{T["bg"]}"/>'
                 + t(46, 43, CFG["monogram"], 13, "url(#g)", 800, "mono", "middle"))
    b.append(f'<circle cx="59" cy="51" r="5" fill="{T["a4"]}" stroke="{T["panel"]}" stroke-width="2"/>'
             f'<circle class="pulse" cx="59" cy="51" r="4" fill="{T["a4"]}"/>')
    b.append(t(76, 35, CFG["name"], 15, T["text"], 700))
    b.append(t(76, 54, chat["status"], 11.5, T["a4"], None, "mono"))
    b.append(t(W - pad, 42, "ABOUT ME", 11, T["dim"], 600, "mono", "end", spacing=2))

    y, clock = 100, .4
    for q, a in chat["messages"]:
        # question, left, grey bubble
        lines = wrap(q, chars)
        w = max(len(s) for s in lines) * fs * 0.49 + 32
        h = len(lines) * lh + 18
        b.append(bubble(pad, y, w, h, lines, "left", T["panel"], T["text"], clock))
        y += h + 14
        clock += .6
        # typing indicator where the reply will appear, then the reply
        lines = wrap(a, chars)
        w = max(len(s) for s in lines) * fs * 0.49 + 32
        h = len(lines) * lh + 18
        tx = W - pad - 62
        b.append(f'<g class="typing" {d(clock)}><rect x="{tx}" y="{y}" width="62" height="34" rx="17" '
                 f'fill="{T["panel"]}"/>'
                 + "".join(f'<circle class="dot" cx="{tx + 19 + k * 12}" cy="{y + 17}" r="3.5" fill="{T["muted"]}" '
                           f'style="animation-delay:{k * .15:.2f}s"/>' for k in range(3))
                 + "</g>")
        clock += .9
        b.append(bubble(W - pad - w, y, w, h, lines, "right", "url(#g)", T["bg"], clock))
        y += h + 22
        clock += .5
    return card(W, y + 4, "About me — a quick chat", "".join(b), css, defs)


def bubble(x, y, w, h, lines, side, fill, ink, delay):
    """Chat bubble with a small tail on the bottom corner facing its sender."""
    r = min(17, h / 2)
    if side == "left":
        tail = f'<path d="M{x + 2} {y + h - 12} Q{x + 2} {y + h + 2} {x - 7} {y + h + 4} Q{x + 8} {y + h + 3} {x + 16} {y + h - 4}Z" fill="{fill}"/>'
    else:
        xr = x + w
        tail = f'<path d="M{xr - 2} {y + h - 12} Q{xr - 2} {y + h + 2} {xr + 7} {y + h + 4} Q{xr - 8} {y + h + 3} {xr - 16} {y + h - 4}Z" fill="{fill}"/>'
    txt = "".join(t(x + 16, y + 22 + i * 19, s, 13.5, ink, 600) for i, s in enumerate(lines))
    cls = "pl" if side == "left" else "pr"
    tail = tail.replace("url(#g)", T["a2"])  # solid tail; the gradient ends in a2 on the right
    return (f'<g class="pop {cls}" {d(delay)}>{tail}'
            f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="{r}" fill="{fill}"/>{txt}</g>')


def c_stack():
    W, x0, xmax = 840, 196, 812
    y, b = 72, [heading(32, 40, "tech stack")]
    n = 0
    for gi, group in enumerate(CFG["stack"]):
        color = ACCENTS[gi % len(ACCENTS)]
        b.append(t(32, y + 18, group["label"], 12, T["muted"], 600, "mono fade", delay=gi * .1, spacing=1.5))
        x = x0
        for item in group["items"]:
            w = len(item) * 12.5 * 0.6 + 24
            if x + w > xmax:
                x, y = x0, y + 36
            _, svg = pill(x, y, item, color, delay=.15 + n * .03)
            b.append(svg)
            x += w + 8
            n += 1
        y += 36 + 12
        if gi < len(CFG["stack"]) - 1:
            b.append(f'<line x1="32" y1="{y - 12}" x2="{xmax}" y2="{y - 12}" stroke="{T["line"]}" '
                     f'stroke-dasharray="2 6"/>')
    return card(W, y + 8, "Tech stack", "".join(b))


def c_stats(data):
    W, H = 415, 214
    rows = [("stars earned", data["stars"]), ("contributions · 1 yr", data["total"]),
            ("pull requests", data["prs"]), ("issues opened", data["issues"]),
            ("public repos", data["repos"]), ("followers", data["followers"])]
    b = [heading(28, 40, "github stats")]
    for i, (label, val) in enumerate(rows):
        x, y = 28 + (i % 2) * 190, 86 + (i // 2) * 46
        c = ACCENTS[i % len(ACCENTS)]
        b.append(f'<g class="rise" {d(.2 + i * .08)}><circle cx="{x + 4}" cy="{y - 8}" r="4" fill="{c}"/>'
                 + t(x + 18, y, kfmt(val), 22, T["text"], 700)
                 + t(x + 18, y + 18, label, 11.5, T["muted"], None, "mono") + "</g>")
    return card(W, H, "GitHub stats", "".join(b))


def c_langs(data):
    W, H = 415, 214
    b = [heading(28, 40, "most used languages")]
    langs = data["langs"]
    if not langs:
        b.append(t(W / 2, 120, "no language data yet", 13, T["muted"], None, "mono", "middle"))
        return card(W, H, "Most used languages", "".join(b))
    top = langs[:6]
    bx, bw, x = 28, W - 56, 28.0
    segs = []
    for name, color, pct in top:
        w = bw * pct / 100
        segs.append(f'<rect x="{x:.2f}" y="60" width="{w + .5:.2f}" height="10" fill="{color}"/>')
        x += w
    if x < bx + bw:
        segs.append(f'<rect x="{x:.2f}" y="60" width="{bx + bw - x:.2f}" height="10" fill="{T["line"]}"/>')
    b.append(f'<defs><clipPath id="bar"><rect x="{bx}" y="60" width="{bw}" height="10" rx="5"/></clipPath></defs>'
             f'<rect x="{bx}" y="60" width="{bw}" height="10" rx="5" fill="{T["panel"]}"/>'
             f'<g clip-path="url(#bar)"><g class="grow">{"".join(segs)}</g></g>')
    for i, (name, color, pct) in enumerate(top):
        x, y = 28 + (i % 2) * 192, 108 + (i // 2) * 34
        b.append(f'<g class="rise" {d(.4 + i * .08)}><circle cx="{x + 5}" cy="{y - 4.5}" r="5" fill="{color}"/>'
                 + t(x + 18, y, name, 13, T["text"], 600)
                 + t(x + 168, y, f"{pct:.1f}%", 12, T["muted"], None, "mono", "end") + "</g>")
    return card(W, H, "Most used languages", "".join(b))


def c_streak(data):
    W, H = 840, 196
    days = [(iso, c) for w in data["weeks"] for iso, c, _, _ in w]
    cur, cs, ce, best, bs, be = streaks(days)
    first, last = days[0][0], days[-1][0]

    def rng(a, z):
        if not a:
            return "—"
        if a == z:
            return mday(a)
        if a[:4] != z[:4]:
            return f"{mday(a)}, {a[:4]} – {mday(z)}, {z[:4]}"
        return f"{mday(a)} – {mday(z)}"

    frac = min(cur / best, 1) if best else 0
    css = f"@keyframes ring{{to{{stroke-dashoffset:{1 - frac:.3f}}}}}" \
          f".ring{{stroke-dasharray:1;stroke-dashoffset:1;animation:ring 1.8s cubic-bezier(.2,.8,.2,1) .3s forwards}}"
    b = [f'<line x1="280" y1="40" x2="280" y2="156" stroke="{T["line"]}"/>'
         f'<line x1="560" y1="40" x2="560" y2="156" stroke="{T["line"]}"/>']

    def side(cx, val, label, sub, delay, color):
        return (f'<g class="rise" {d(delay)}>'
                + t(cx, 96, f"{val:,}", 38, color, 800, anchor="middle")
                + t(cx, 128, label.upper(), 11.5, T["text"], 600, "mono", "middle", spacing=2)
                + t(cx, 150, sub, 12, T["muted"], None, "mono", "middle") + "</g>")

    b.append(side(140, data["total"], "contributions", rng(first, last), .1, T["a2"]))
    b.append(side(700, best, "longest streak", rng(bs, be), .3, T["a3"]))
    b.append(f'<g class="fade" {d(.2)}><circle cx="420" cy="80" r="46" fill="none" stroke="{T["panel"]}" stroke-width="8"/>'
             f'<circle class="ring" cx="420" cy="80" r="46" fill="none" stroke="url(#g)" stroke-width="8" '
             f'stroke-linecap="round" pathLength="1" transform="rotate(-90 420 80)"/>'
             + t(420, 93, str(cur), 36, T["text"], 800, anchor="middle") + "</g>")
    b.append(t(420, 156, "CURRENT STREAK", 11.5, T["text"], 600, "mono fade", "middle", .5, spacing=2))
    b.append(t(420, 176, rng(cs, ce), 12, T["muted"], None, "mono fade", "middle", .6))
    return card(W, H, "Contribution streak", "".join(b), css)


def c_contrib(data):
    W, H, x0, y0, step, cell = 840, 222, 62, 78, 14, 11
    weeks = data["weeks"]
    b = [heading(32, 40, "contributions · past year"),
         t(W - 32, 40, f'{data["total"]:,} contributions in the last year', 12, T["muted"], None,
           "mono fade", "end")]
    for wd, lbl in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        b.append(t(x0 - 10, y0 + wd * step + 9, lbl, 10.5, T["dim"], None, "mono", "end"))
    last_m, last_w = None, -9
    for wi, week in enumerate(weeks):
        m = week[0][0][:7]
        if m != last_m:
            if wi - last_w >= 3 and wi < len(weeks) - 1:
                label = dt.date.fromisoformat(week[0][0]).strftime("%b")
                b.append(t(x0 + wi * step, y0 - 10, label, 10.5, T["dim"], None, "mono"))
                last_w = wi
            last_m = m
        cells = "".join(
            f'<rect x="{x0 + wi * step}" y="{y0 + wd * step}" width="{cell}" height="{cell}" rx="2.5" '
            f'fill="{HEAT[lvl]}"/>' for _, _, lvl, wd in week)
        b.append(f'<g class="rise" {d(.1 + wi * .02)}>{cells}</g>')
    ly = y0 + 7 * step + 22
    lx = W - 72  # right edge of the legend squares
    b.append(t(lx - 5 * step - 6, ly + 9, "less", 10.5, T["dim"], None, "mono", "end"))
    for i, c in enumerate(HEAT):
        b.append(f'<rect x="{lx - (5 - i) * step}" y="{ly}" width="{cell}" height="{cell}" rx="2.5" fill="{c}"/>')
    b.append(t(lx + 3, ly + 9, "more", 10.5, T["dim"], None, "mono"))
    return card(W, H, "Contribution graph", "".join(b))


def c_activity(data):
    W, H = 840, 236
    days = [(iso, c) for w in data["weeks"] for iso, c, _, _ in w][-60:]
    xl, xr, yt, yb = 64, 808, 72, 188
    peak = max(c for _, c in days)
    top = max(4, -(-peak // 4) * 4)
    sx = (xr - xl) / (len(days) - 1)
    pts = [(xl + i * sx, yb - c / top * (yb - yt)) for i, (_, c) in enumerate(days)]
    line = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    area = line + f" L{xr} {yb} L{xl} {yb}Z"
    pi = max(range(len(days)), key=lambda i: days[i][1])
    defs = (f'<linearGradient id="fillg" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{T["a1"]}" stop-opacity=".35"/>'
            f'<stop offset="1" stop-color="{T["a1"]}" stop-opacity="0"/></linearGradient>')
    b = [heading(32, 40, "activity · last 60 days"),
         t(W - 32, 40, f"peak: {peak} on {mday(days[pi][0])}", 12, T["muted"], None, "mono fade", "end")]
    for k in range(3):
        v = top * k // 2
        y = yb - v / top * (yb - yt)
        b.append(f'<line x1="{xl}" y1="{y:.1f}" x2="{xr}" y2="{y:.1f}" stroke="{T["line"]}" stroke-dasharray="3 5"/>')
        b.append(t(xl - 12, y + 4, str(v), 10.5, T["dim"], None, "mono", "end"))
    for i in (0, 15, 30, 45, len(days) - 1):
        b.append(t(xl + i * sx, yb + 22, mday(days[i][0]), 10.5, T["dim"], None, "mono", "middle"))
    b.append(f'<path class="fade" {d(1.2)} d="{area}" fill="url(#fillg)"/>')
    b.append(f'<path class="draw" d="{line}" pathLength="1" fill="none" stroke="url(#g)" '
             f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
    px, py = pts[pi]
    b.append(f'<g class="fade" {d(2.2)}><circle class="pulse" cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{T["a3"]}"/>'
             f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{T["a3"]}" stroke="{T["bg"]}" stroke-width="2"/></g>')
    return card(W, H, "Activity over the last 60 days", "".join(b), defs=defs)


def c_project(i, p, total):
    W, H = 415, 210
    color = ACCENTS[i % len(ACCENTS)]
    name = p["name"] if len(p["name"]) <= 34 else p["name"][:33] + "…"
    b = [f'<rect class="grow" x="28" y="26" width="40" height="4" rx="2" fill="url(#g)"/>',
         t(W - 28, 32, ("fork · " if p["fork"] else "") + f"{i + 1:02d} / {total:02d}",
           11.5, T["dim"], None, "mono", "end"),
         t(28, 64, name, 18, T["text"], 700, "rise", delay=.1)]
    lines = wrap(p["desc"], 52)
    if len(lines) > 3:
        lines = lines[:3]
        lines[2] = lines[2].rstrip(".,") + "…"
    for j, ln in enumerate(lines):
        b.append(t(28, 90 + j * 19, ln, 13, T["muted"], None, "fade", delay=.25 + j * .08))
    x = 28.0
    for k, tag in enumerate(p["tags"]):
        w = len(tag) * 11 * 0.6 + 20
        if x + w > W - 28:
            break
        _, svg = pill(x, 144, tag, color, 11, 22, .5 + k * .06)
        b.append(svg)
        x += w + 6
    meta, x = [], 28
    if p["lang"]:
        meta.append(f'<circle cx="{x + 5}" cy="183.5" r="5" fill="{p["lang_color"]}"/>'
                    + t(x + 16, 188, p["lang"], 12, T["text"], None, "mono"))
        x += 16 + len(p["lang"]) * 7.2 + 20
    meta.append(t(x, 188, f"★ {p['stars']}", 12, T["a5"], None, "mono"))
    x += 12 + len(str(p["stars"])) * 7.2 + 20
    meta.append(t(x, 188, f"{p['forks']} fork{'s' if p['forks'] != 1 else ''}", 12, T["muted"], None, "mono"))
    b.append(f'<g class="fade" {d(.7)}>{"".join(meta)}</g>')
    return card(W, H, p["name"], "".join(b))


def c_contact(c):
    W, H = 270, 64
    b = [f'<circle cx="34" cy="32" r="19" fill="{T["panel"]}" stroke="url(#g)" stroke-width="1.5"/>',
         t(34, 37, c["glyph"], 13 if len(c["glyph"]) < 3 else 11, T["a2"], 700, "mono", "middle"),
         t(64, 29, c["label"], 14.5, T["text"], 700),
         t(64, 47, c["value"], 11, T["muted"], None, "mono"),
         f'<path d="M{W - 30} 27l5 5-5 5" fill="none" stroke="{T["a1"]}" stroke-width="2" stroke-linecap="round"/>']
    return card(W, H, f'{c["label"]}: {c["value"]}', "".join(b))


def c_footer(stamp):
    W, H = 840, 140

    def wave(y, amp, per):
        s = f"M0 {y}"
        for _ in range(int(2 * W / per)):
            s += f" q{per / 4:g} {-amp} {per / 2:g} 0 t{per / 2:g} 0"
        return s + f" V{H} H0Z"

    css = (f"@keyframes slide{{to{{transform:translateX(-{W}px)}}}}"
           f".w1{{animation:slide 16s linear infinite}}.w2{{animation:slide 24s linear infinite reverse}}")
    b = [f'<g clip-path="url(#clip)">'
         f'<g transform="translate(0 0)"><path class="w2" d="{wave(112, 8, 280)}" fill="{T["a2"]}" fill-opacity=".10"/></g>'
         f'<path class="w1" d="{wave(118, 10, 210)}" fill="{T["a1"]}" fill-opacity=".16"/></g>',
         t(W / 2, 64, CFG["footer"], 19, "url(#g)", 700, "rise", "middle")]
    return card(W, H, "Thanks for stopping by", "".join(b), css)


# ---------------------------------------------------------------- readme
def readme(projects, contacts, versions=None):
    # ?v=<content hash> gives each card a new URL whenever it changes, so browsers
    # and GitHub's image cache can't keep showing an old version.
    versions = versions or {}
    img = lambda f, alt, w="100%": (f'<img src="./profile/cards/{f}' + (f'?v={versions[f]}' if f in versions else '')
                                     + f'" width="{w}" alt="{e(alt)}"/>')
    out = [
        "<!-- Generated by profile/render.py — edit profile/config.json instead of this file. -->",
        f'<p align="center">{img("01-header.svg", CFG["name"] + " — " + CFG["roles"][0])}</p>',
        f'<p align="center">{img("02-about.svg", "About me — a quick chat")}</p>',
        f'<p align="center">{img("03-stack.svg", "Tech stack")}</p>',
        f'<p align="center">{img("04-stats.svg", "GitHub stats", "49%")} '
        f'{img("04-languages.svg", "Most used languages", "49%")}</p>',
        f'<p align="center">{img("05-streak.svg", "Contribution streak")}</p>',
        f'<p align="center">{img("06-contributions.svg", "Contribution graph")}</p>',
        f'<p align="center">{img("07-activity.svg", "Activity over the last 60 days")}</p>',
    ]
    for k in range(0, len(projects), 2):
        cells = [f'<a href="{e(p["url"])}">{img(f, p["name"], "49%")}</a>' for f, p in projects[k:k + 2]]
        out.append(f'<p align="center">{" ".join(cells)}</p>')
    if contacts:
        cells = [f'<a href="{e(c["url"])}">{img(f, c["label"], "32%")}</a>' for f, c in contacts]
        out.append(f'<p align="center">{" ".join(cells)}</p>')
    out.append(f'<p align="center">{img("99-footer.svg", "Thanks for stopping by")}</p>')
    return "\n\n".join(out) + "\n"


# ---------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    is_demo = "--demo" in args
    out = Path(args[args.index("--out") + 1]).resolve() if "--out" in args else HERE / "cards"
    if is_demo:
        data = demo()
    else:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            sys.exit("Set GH_TOKEN (or run with --demo --out <dir> for a local preview).")
        data = fetch(CFG["login"], token)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.svg"):
        old.unlink()

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    files = {
        "01-header.svg": c_header(), "02-about.svg": c_about(None if is_demo else fetch_avatar(CFG["login"])), "03-stack.svg": c_stack(),
        "04-stats.svg": c_stats(data), "04-languages.svg": c_langs(data),
        "05-streak.svg": c_streak(data), "06-contributions.svg": c_contrib(data),
        "07-activity.svg": c_activity(data), "99-footer.svg": c_footer(stamp),
    }
    projects = []
    for i, p in enumerate(data["projects"]):
        f = f"11-project-{i + 1}.svg"
        files[f] = c_project(i, p, len(data["projects"]))
        projects.append((f, p))
    contacts = []
    for i, c in enumerate(x for x in CFG["contacts"] if x.get("url")):
        f = f"12-contact-{i + 1}.svg"
        files[f] = c_contact(c)
        contacts.append((f, c))
    for name, svg in files.items():
        (out / name).write_text(svg, encoding="utf-8")
    if not is_demo:
        (REPO / "README.md").write_text(readme(projects, contacts, {n: hashlib.sha1(v.encode()).hexdigest()[:8] for n, v in files.items()}), encoding="utf-8")
    print(f"wrote {len(files)} cards to {out}" + (" (DEMO DATA)" if is_demo else ""))


if __name__ == "__main__":
    main()
