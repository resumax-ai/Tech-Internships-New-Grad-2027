#!/usr/bin/env python3
"""Rebuild README.md from ResuMax's public Career Market feed.

Source: https://resumax.ai/api/public/jobs/search (public, unauthenticated,
rate limited per network). Standard library only; no secrets needed.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://resumax.ai/api/public/jobs/search"
SITE = "https://resumax.ai"
SRC = "src=github"
MAX_OFFSET = 960
PAUSE = 1.0  # stay far below the public limit of 90 searches a minute
UA = "resumax-tech-jobs-list/1.0 (+https://github.com)"

CATEGORIES = [
    ("ml", "Machine Learning & AI", re.compile(
        r"\b(machine learning|ml|ai|artificial intelligence|deep learning|computer vision|nlp|"
        r"llm|genai|generative|research scientist|applied scientist|robotics|autonomy|perception)\b", re.I)),
    ("data", "Data Science, Analytics & Data Engineering", re.compile(
        r"\b(data|analytics|analyst|quantitative|quant|statistic\w*|business intelligence|bi)\b", re.I)),
    ("pm", "Product Management", re.compile(
        r"\b(product manager|product management|associate product|apm|technical program manager|"
        r"program manager|product owner)\b", re.I)),
    ("swe", "Software Engineering", re.compile(
        r"\b(software|developer|engineer\w*|programmer|swe|sde|full[- ]?stack|front[- ]?end|back[- ]?end|"
        r"devops|sre|site reliability|cloud|security|cyber\w*|firmware|embedded|mobile|ios|android|web|"
        r"infrastructure|platform|systems|qa|test|automation|it support|network)\b", re.I)),
]
# Engineering titles that are not software/tech (kept out of the list).
NON_TECH = re.compile(
    r"\b(civil|mechanical|structural|chemical|electrical|process|manufacturing engineer(?!.*software)|"
    r"field service|sales|account executive|nurse|nursing|accounting|accountant|marketing|hr|human resources|"
    r"recruit\w*|legal|paralegal|finance intern|tax|audit|construction|environmental|geotechnical|"
    r"mechanic|technician|driver|warehouse|retail|store|customer service|teacher|clinical|pharmac\w*|"
    r"medical|physician|therap\w*|estimator|project engineer|quality engineer|manufacturing)\b", re.I)
TECH_OVERRIDE = re.compile(r"\b(software|data|machine learning|ai|cloud|cyber|security engineer)\b", re.I)


def fetch(level, offset):
    q = urllib.parse.urlencode({"level": level, "posted": "60d", "offset": offset})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get("Retry-After") or 0) if e.code == 429 else 0
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(max(wait, 5 * (attempt + 1)))
                continue
            raise
        except urllib.error.URLError:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"feed unavailable for level={level} offset={offset}")


def collect(level):
    jobs, offset = [], 0
    while offset is not None and offset <= MAX_OFFSET:
        data = fetch(level, offset)
        if not data.get("ok"):
            raise RuntimeError(f"feed error: {data.get('error')}")
        jobs.extend(data.get("jobs") or [])
        offset = data.get("nextOffset")
        time.sleep(PAUSE)
    return jobs


def category(title):
    if NON_TECH.search(title) and not TECH_OVERRIDE.search(title):
        return None
    for key, _, rx in CATEGORIES:
        if rx.search(title):
            return key
    return None


def cell(text):
    return (text or "").replace("|", "/").replace("\n", " ").strip()


def location(job):
    loc = cell(job.get("location"))
    loc = re.sub(r",\s*us$", ", USA", loc, flags=re.I)
    loc = re.sub(r",\s*([a-z]{2})$", lambda m: ", " + m.group(1).upper(), loc)
    if job.get("remote"):
        loc = f"{loc} (Remote)" if loc and "remote" not in loc.lower() else (loc or "Remote")
    return loc or "-"


def link(job):
    href = job.get("href") or f"/career-market/jobs/{job['ref']}"
    sep = "&" if "?" in href else "?"
    return f"{SITE}{href}{sep}{SRC}"


def table(rows):
    out = ["| Company | Role | Location | Posted | Apply & Tailor |", "|---|---|---|---|---|"]
    for j in rows:
        posted = (j.get("postedAt") or "")[:10] or "-"
        out.append(f"| **{cell(j.get('company'))}** | {cell(j.get('title'))} | {location(j)} | {posted} | "
                   f"[Apply]({link(j)}) |")
    return "\n".join(out)


def build(groups, today):
    total = sum(len(v) for sec in groups.values() for v in sec.values())
    intern_n = sum(len(v) for v in groups["internship"].values())
    ng_n = sum(len(v) for v in groups["entry"].values())
    lines = [
        "# Tech Internships & New Grad Jobs (2026-2027)",
        "",
        f"**{total} open roles** for students and new grads in software engineering, machine learning & AI, "
        f"data and product management. Updated automatically every day (last update: **{today} UTC**).",
        "",
        "> **Score & tailor your resume for any role below with [ResuMax AI](https://resumax.ai/?src=github)** "
        "— free ATS check, then a version tailored to the job in one click.",
        "",
        f"- Internships: **{intern_n}**",
        f"- New grad / entry level: **{ng_n}**",
        "- Only roles posted in the last 60 days and checked open by the source in the last few days.",
        "- Every link opens the role on ResuMax with the original company posting and a one-click resume tailor.",
        "",
        "⭐ Star this repo to get the list in your feed; it changes every day.",
        "",
        "## Contents",
        "",
    ]
    sections = []
    for level, level_name in (("internship", "Internships"), ("entry", "New Grad & Entry Level")):
        for key, name, _ in CATEGORIES_ORDER:
            rows = groups[level].get(key) or []
            if not rows:
                continue
            title = f"{level_name}: {name}"
            anchor = re.sub(r"[^a-z0-9 -]", "", title.lower()).replace(" ", "-")
            lines.append(f"- [{title}](#{anchor}) ({len(rows)})")
            sections += ["", f"## {title}", "", table(rows)]
    lines += sections
    lines += [
        "",
        "## How this list works",
        "",
        "A GitHub Actions workflow (`.github/workflows/update-jobs.yml`) runs every day at 14:00 UTC, reads the public "
        "[ResuMax Career Market](https://resumax.ai/career-market?src=github) feed and rewrites this README. "
        "Closed roles drop off automatically.",
        "",
        "## Get more interviews",
        "",
        "- [Free ATS resume check](https://resumax.ai/?src=github): see how a recruiter's system reads your resume.",
        "- Tailor your resume to a role: open any role above and use **Tailor my resume**.",
        "- [Browse all early-career roles](https://resumax.ai/career-market?src=github) with search and filters.",
        "",
        "Found a problem with a listing? Open an issue.",
        "",
    ]
    return "\n".join(lines), total


CATEGORIES_ORDER = [c for k in ("swe", "ml", "data", "pm") for c in CATEGORIES if c[0] == k]


def main():
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    groups = {"internship": {}, "entry": {}}
    seen = set()
    for level in ("internship", "entry"):
        for j in collect(level):
            title = j.get("title") or ""
            key = category(title)
            if not key:
                continue
            dedupe = (cell(j.get("company")).lower(), title.lower().strip(), (j.get("location") or "").lower())
            if dedupe in seen:
                continue
            seen.add(dedupe)
            groups[level].setdefault(key, []).append(j)
    for level in groups:
        for key in groups[level]:
            groups[level][key].sort(key=lambda j: j.get("postedAt") or "", reverse=True)
    readme, total = build(groups, today)
    if total < 20:
        print(f"only {total} roles found; keeping the previous README", file=sys.stderr)
        sys.exit(1)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "README.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(readme)
    print(f"README.md written: {total} roles")


if __name__ == "__main__":
    main()
