#!/usr/bin/env python3
"""Prints a short Pokemon GO reminder for Malaysia time (UTC+8).

  python3 notify.py morning   -> everything starting or ending today, plus raids live now
  python3 notify.py evening   -> only things starting between 5 PM and midnight today
Prints NOTHING_TODAY when there is nothing worth a notification.
Data: ScrapedDuck events.json / raids.json (raw.githubusercontent.com).
"""
import json, sys, urllib.request
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))
BASE = "https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/"
SKIP = {"season", "go-pass", "research", "timed-research", "choose-your-path"}

def get(name):
    req = urllib.request.Request(BASE + name, headers={"User-Agent": "pogo-reminder"})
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
                out.append("Raids now: " + ", ".join(top[:6]))
        except Exception:
            pass
    print("\n".join(out) if lines else "NOTHING_TODAY")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "morning")
