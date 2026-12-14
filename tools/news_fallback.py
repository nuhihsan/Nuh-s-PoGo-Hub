#!/usr/bin/env python3
"""Backup news writer, used when no fresh Claude summaries are available.

Reads the official Pokémon GO news list, and for every post that is not yet in
news/news.json it pulls the post's own bullet points and dates into a short
summary marked "auto": true. Posts that already have a summary are kept as
they are, so a better summary written later is never overwritten.
On any network or parsing problem the file is left untouched.
"""
import html, json, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "news", "news.json")
BASE = "https://pokemongo.com"
UA = {"User-Agent": "Mozilla/5.0 (pogo-hub news backup)", "Accept-Language": "en"}
KEEP = 12

MONTHS = r"(January|February|March|April|May|June|July|August|September|October|November|December)"
DATE_RE = re.compile(r"[^.]*\b" + MONTHS + r"\s+\d{1,2}[^.]*\d{1,2}(:\d{2})?\s*[ap]\.?m\.?[^.]*", re.I)
WORTH = re.compile(r"(Pokémon|shiny|raid|bonus|×|\d+x|incense|lure|egg|stardust|xp|candy|ticket|US\$|\$\d|research|encounter|hatch|max|spawn)", re.I)


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def text(fragment):
    t = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def post_list():
    page = get(BASE + "/news")
    seen, out = set(), []
    for slug in re.findall(r'href="(?:https://pokemongo\.com)?/(?:[a-z_]{2,5}/)?(?:news|post)/([a-z0-9][a-z0-9-]+)/?"', page):
        if slug not in seen:
            seen.add(slug)
            out.append(slug)
    return out


def summarise(slug):
    page = get(f"{BASE}/news/{slug}")
    m = re.search(r'<meta property="og:title" content="([^"]+)"', page) or re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    title = text(m.group(1)) if m else slug.replace("-", " ").title()
    body = page.split("<body", 1)[-1]
    body = re.sub(r"<(script|style|nav|footer|header)[\s\S]*?</\1>", " ", body, flags=re.I)
    words = text(body)
    dm = DATE_RE.search(words)
    date = dm.group(0).strip()[:120] if dm else ""
    points = []
    for li in re.findall(r"<li[^>]*>([\s\S]*?)</li>", body, re.I):
        t = text(li)
        if 12 <= len(t) <= 180 and WORTH.search(t) and t not in points:
            points.append(t)
        if len(points) >= 6:
            break
    if len(points) < 3:
        for para in re.findall(r"<p[^>]*>([\s\S]*?)</p>", body, re.I):
            t = text(para)
            if 30 <= len(t) <= 220 and t not in points:
                points.append(t)
            if len(points) >= 4:
                break
    return dict(title=title, id=slug, date=date, points=points[:6], auto=True)


def main():
    try:
        old = json.load(open(PATH, encoding="utf-8"))
    except Exception:
        old = []
    have = {n["id"]: n for n in old}
    try:
        slugs = post_list()[:KEEP]
    except Exception as e:
        print("news list unavailable, keeping old file:", e, file=sys.stderr)
        return
    if not slugs:
        print("no posts found, keeping old file", file=sys.stderr)
        return
    out = []
    for s in slugs:
        if s in have:
            out.append(have[s])
            continue
        try:
            n = summarise(s)
            if n["points"]:
                out.append(n)
                print("added", s)
        except Exception as e:
            print("skip", s, e, file=sys.stderr)
    if len(out) < min(len(old), 8):
        print("too few posts parsed, keeping old file", file=sys.stderr)
        return
    if out and [n["id"] for n in out] != [n["id"] for n in old]:
        json.dump(out, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("news.json updated:", len(out), "posts")
    else:
        print("news unchanged")


if __name__ == "__main__":
    main()
