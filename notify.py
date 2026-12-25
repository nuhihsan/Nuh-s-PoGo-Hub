#!/usr/bin/env python3
"""Prints a short Pokemon GO reminder for Malaysia time (UTC+8).

  python3 notify.py morning   -> everything starting or ending today, plus raids live now
  python3 notify.py evening   -> only things starting between 5 PM and midnight today
Prints NOTHING_TODAY when there is nothing worth a notification.
Data: ScrapedDuck events.json / raids.json, and the app's own raid_ranks.json, which the
daily build refreshes (all from raw.githubusercontent.com).
"""
import json, sys, urllib.request
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))
BASE = "https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/"
RANKS = "https://raw.githubusercontent.com/nuhihsan/nuh-s-pogo-hub/main/news/raid_ranks.json"
SKIP = {"season", "go-pass", "research", "timed-research", "choose-your-path"}

def get(name, base=BASE):
    req = urllib.request.Request(base + name, headers={"User-Agent": "pogo-reminder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def parse(s):
    if not s:
        return None
    if s.endswith("Z"):
        return datetime.fromisoformat(s[:-1].split(".")[0]).replace(tzinfo=timezone.utc).astimezone(TZ)
    return datetime.fromisoformat(s.split(".")[0]).replace(tzinfo=TZ)  # local clock time

def t(d):
    return d.strftime("%-I:%M %p").replace(":00 ", " ")

def boss_line(name, r):
    """'Lugia: PvE #14 psychic | PvP Great CP too high, Ultra #192, Master #11'"""
    def pos(v):
        return "CP too high" if v == "over" else f"#{v}" if v else "unranked"
    pve = pos(r.get("pve")) + f" {r.get('type') or 'overall'}"
    pvp = ", ".join(f"{lg.title()} {pos(r.get(lg))}" for lg in ("great", "ultra", "master"))
    return f"{name}: PvE {pve} | PvP {pvp}"

def raid_lines(names):
    try:
        ranks = get("", RANKS)
    except Exception:
        ranks = {}
    known = [n for n in names if n in ranks]
    if not known:
        return ["Raids now: " + ", ".join(names)]
    return ["Raids now, and how each boss ranks:"] + [boss_line(n, ranks[n]) if n in ranks else n for n in names]

def main(mode):
    now = datetime.now(TZ)
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day1 = day0 + timedelta(days=1)
    lo = day0.replace(hour=17) if mode == "evening" else day0
    lines = []
    for e in get("events.json"):
        if e["eventType"] in SKIP:
            continue
        s, en = parse(e.get("start")), parse(e.get("end"))
        if not s:
            continue
        if lo <= s < day1:
            lines.append((s, f"{t(s)}–{t(en) if en else '?'} {e['name']}"))
        elif mode == "morning" and en and day0 <= en < day1 and s < day0 and e["eventType"] != "go-battle-league":
            lines.append((en, f"Ends {t(en)}: {e['name']}"))
    lines.sort()
    out = [l for _, l in lines]
    if mode == "morning":
        try:
            raids = get("raids.json")
            top = [r["name"] for r in raids if r["tier"].startswith(("5", "Mega"))]
            if top:
                out += raid_lines(top[:6])
        except Exception:
            pass
    print("\n".join(out) if lines else "NOTHING_TODAY")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "morning")
