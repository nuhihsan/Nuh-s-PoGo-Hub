"""PvP (GO Battle League) data for the app.

Sources (free, raw.githubusercontent.com):
  - ScrapedDuck events.json: the weekly GO Battle League rotation (which cups run when)
  - PvPoke rankings: meta ranking, recommended movesets, best wins and counters,
    plus the lead / switch / closer role rankings
  - PvPoke gamemaster: move power, energy and buffs (for the battle simulator)

Team win rates come from a small 1-on-1 battle simulator (fast and charged moves,
shields, guaranteed stat buffs). They are estimates, not PvPoke's own simulations.
"""
import math, re, sys
from datetime import datetime, timedelta, timezone

RANK_URL = "https://raw.githubusercontent.com/pvpoke/pvpoke/master/src/data/rankings/{cup}/{cat}/rankings-{cp}.json"
TOP_META = 30      # opponents used for win rates and shown in the meta list
CANDIDATES = 40    # Pokemon considered when building teams
SHIELDS = (0, 1, 2)
PVP_BONUS = 1.3
SHADOW_ATK, SHADOW_DEF = 1.2, 1 / 1.2

LEAGUE_CP = {"little": 500, "great": 1500, "ultra": 2500, "master": 10000}
CP_NAME = {500: "Little League", 1500: "Great League", 2500: "Ultra League", 10000: "Master League"}


# ---------------------------------------------------------------- schedule
def parse_league(txt, cups):
    """'Holiday Cup: Great League Edition' -> (title, cup, cp)."""
    t = txt.strip()
    low = t.lower()
    cp = 1500
    for k, v in LEAGUE_CP.items():
        if k + " league" in low:
            cp = v
            break
    m = re.match(r"^(\d{4}) GO (\w+) Cup", t)
    if m:
        return t, (m.group(2) + m.group(1)).lower(), cp
    m = re.match(r"^(.+?) Cup\b", t)
    if m:
        slug = re.sub(r"[^a-z0-9]", "", m.group(1).lower())
        return t, slug, cp
    if re.search(r"premier", low):
        return t, "premier", cp
    if "mega edition" in low:
        return t, "mega", cp
    return t, "all", cp


def split_names(name):
    name = name.split(" | ")[0]
    parts = re.split(r",\s*(?:and\s+)?|\s+and\s+", name)
    return [p.strip() for p in parts if p.strip()], None


def schedule(events, cups):
    now = datetime.now(timezone.utc)
    weeks = []
    for e in events:
        if e.get("eventType") != "go-battle-league":
            continue
        try:
            s = datetime.fromisoformat(e["start"].replace("Z", "+00:00"))
            en = datetime.fromisoformat(e["end"].replace("Z", "+00:00"))
        except Exception:
            continue
        if s.tzinfo is None:
            s, en = s.replace(tzinfo=timezone(timedelta(hours=8))), en.replace(tzinfo=timezone(timedelta(hours=8)))
        if en < now:
            continue
        names, _ = split_names(e["name"])
        season = e["name"].split(" | ")[1].strip() if " | " in e["name"] else ""
        weeks.append(dict(s=e["start"], e=e["end"], season=season,
                          leagues=[parse_league(n, cups) for n in names], _s=s))
    weeks.sort(key=lambda w: w["_s"])
    return weeks[:5]


# ---------------------------------------------------------------- rules text
def rules_for(cup, cp, gm):
    for f in gm.get("formats", []):
        if f.get("cup") == cup and f.get("cp") == cp and f.get("rules"):
            return f["rules"]
    out = ["No CP limit." if cp >= 10000 else f"Pokémon must be at or below {cp:,} CP."]
    c = next((x for x in gm.get("cups", []) if x["name"] == cup), None)
    if c:
        for inc in c.get("include", []):
            if inc.get("filterType") == "type" and inc.get("values"):
                v = [x.title() for x in inc["values"]]
                out.append("Only " + ", ".join(v[:-1]) + (" and " if len(v) > 1 else "") + v[-1] + " types.")
        tags = [v for ex in c.get("exclude", []) if ex.get("filterType") == "tag" for v in ex.get("values", [])]
        if "mega" in tags:
            out.append("No Mega Evolutions.")
        elif cup == "mega":
            out.append("Mega Evolutions allowed, one per team.")
        bits = [t for t in ("legendary", "mythical", "ultrabeast") if t in tags]
        if bits:
            out.append("No " + ", ".join({"ultrabeast": "Ultra Beasts", "legendary": "Legendaries", "mythical": "Mythicals"}[b] for b in bits) + ".")
    out.append("Three Pokémon per team, no two of the same species.")
    return out


# ---------------------------------------------------------------- battle sim
def stage_mult(s):
    return (4 + s) / 4 if s > 0 else 4 / (4 - s)


class Mon:
    __slots__ = ("id", "atk", "de", "hp0", "types", "fast", "chs", "guard")

    def __init__(self, r, sp, mv):
        st = r["stats"]
        shadow = r["speciesId"].endswith("_shadow")
        self.id = r["speciesId"]
        self.atk = st["atk"] * (SHADOW_ATK if shadow else 1)
        self.de = st["def"] * (SHADOW_DEF if shadow else 1)
        self.hp0 = int(st["hp"])
        self.types = [t for t in sp["types"] if t != "none"]
        self.fast = mv[r["moveset"][0]]
        self.chs = [mv[m] for m in r["moveset"][1:] if m in mv]
        # Mimikyu's Disguise: the first charged attack it takes does no damage
        self.guard = (sp.get("formChange") or {}).get("effect") == "protect"


def dmg(move, a, ab, d, db, eff):
    stab = 1.2 if move["type"] in a.types else 1.0
    return math.floor(0.5 * move["power"] * (a.atk * stage_mult(ab)) / (d.de * stage_mult(db))
                      * stab * eff(move["type"], d.types) * PVP_BONUS) + 1


def battle(A, B, shields, eff):
    """1v1 with both sides on `shields` shields. Returns (A won?, A rating 0-1000)."""
    st = []
    for m in (A, B):
        st.append(dict(m=m, hp=m.hp0, en=0, sh=shields, cd=0, pend=None, ab=0, db=0, guard=m.guard))
    turn = 0
    while turn < 600:
        turn += 1
        # fast moves that finish this turn land
        for i in (0, 1):
            me, op = st[i], st[1 - i]
            if me["cd"] > 0:
                me["cd"] -= 1
                if me["cd"] == 0 and me["pend"]:
                    op["hp"] -= dmg(me["pend"], me["m"], me["ab"], op["m"], op["db"], eff)
                    me["en"] = min(100, me["en"] + me["pend"]["energyGain"])
                    me["pend"] = None
        if st[0]["hp"] <= 0 or st[1]["hp"] <= 0:
            break
        # charged moves, higher attack goes first
        order = sorted((0, 1), key=lambda i: -st[i]["m"].atk)
        acted = set()
        for i in order:
            me, op = st[i], st[1 - i]
            if me["cd"] > 0 or me["hp"] <= 0:
                continue
            mv = choose(me, op, eff)
            if not mv:
                continue
            acted.add(i)
            me["en"] -= mv["energy"]
            d = dmg(mv, me["m"], me["ab"], op["m"], op["db"], eff)
            if op["guard"]:
                op["guard"] = False
                d = 0
            elif op["sh"] > 0 and d > 1:
                op["sh"] -= 1
                d = 1
            op["hp"] -= d
            b = mv.get("buffs")
            if b and str(mv.get("buffApplyChance", "0")) == "1":
                tgt = me if mv.get("buffTarget") == "self" else op
                tgt["ab"] = max(-4, min(4, tgt["ab"] + b[0]))
                tgt["db"] = max(-4, min(4, tgt["db"] + b[1]))
            if op["hp"] <= 0:
                break
        if st[0]["hp"] <= 0 or st[1]["hp"] <= 0:
            break
        # otherwise start a fast move
        for i in (0, 1):
            me = st[i]
            if i not in acted and me["cd"] == 0:
                me["pend"] = me["m"].fast
                me["cd"] = max(1, me["m"].fast.get("turns", 1))
    a, b = st
    dealt = min(1.0, (b["m"].hp0 - max(0, b["hp"])) / b["m"].hp0)
    kept = max(0, a["hp"]) / a["m"].hp0
    won = b["hp"] <= 0 and (a["hp"] > 0 or a["m"].atk > b["m"].atk)
    rating = round(500 * dealt + 500 * kept)
    return won, rating


def self_debuff(c):
    b = c.get("buffs")
    return bool(b) and c.get("buffTarget") == "self" and min(b) < 0


def choose(me, op, eff):
    chs = [c for c in me["m"].chs if c["energy"] <= me["en"]]
    if not chs:
        return None
    hit = lambda c: dmg(c, me["m"], me["ab"], op["m"], op["db"], eff)
    # moves that lower your own stats are worth a bit less
    val = lambda c: hit(c) / c["energy"] * (0.8 if self_debuff(c) else 1.0)
    best = max(me["m"].chs, key=val)
    # finish the opponent if any affordable move can
    if op["sh"] == 0 and not op["guard"]:
        for c in sorted(chs, key=lambda c: c["energy"]):
            if hit(c) >= op["hp"]:
                return c
    # about to faint: throw the hardest-hitting move we can afford
    if me["hp"] <= 2 * dmg(op["m"].fast, op["m"], op["ab"], me["m"], me["db"], eff):
        return max(chs, key=hit)
    if op["sh"] > 0 or op["guard"]:
        # bait the shield with the cheapest move, avoiding self-debuffs when a clean move costs about the same
        cheap = min(me["m"].chs, key=lambda c: c["energy"])
        clean = [c for c in me["m"].chs if not self_debuff(c) and c["energy"] <= cheap["energy"] + 10]
        bait = min(clean, key=lambda c: c["energy"]) if clean else cheap
        return bait if bait in chs else None
    return best if best in chs else None


# ---------------------------------------------------------------- league build
def build_league(key, title, cup, cp, fetch, gm, mvs, eff, icon_idx):
    try:
        ov = fetch(RANK_URL.format(cup=cup, cat="overall", cp=cp), f"pvp_{cup}_overall_{cp}.json")
    except Exception as e:
        print("no PvPoke rankings for", key, e, file=sys.stderr)
        return None
    roles = {}
    for cat in ("leads", "switches", "closers"):
        try:
            roles[cat] = fetch(RANK_URL.format(cup=cup, cat=cat, cp=cp), f"pvp_{cup}_{cat}_{cp}.json")
        except Exception:
            roles[cat] = []
    sp = {p["speciesId"]: p for p in gm["pokemon"]}
    rk = {r["speciesId"]: (i, r) for i, r in enumerate(ov)
          if r["speciesId"] in sp and r.get("stats") and r.get("moveset") and all(m in mvs for m in r["moveset"])}
    ov = [r for r in ov if r["speciesId"] in rk]
    top = ov[:TOP_META]
    role_rank = {cat: {r["speciesId"]: i for i, r in enumerate(lst)} for cat, lst in roles.items()}
    cand = {r["speciesId"] for r in ov[:CANDIDATES]}
    for cat in roles:
        cand |= {r["speciesId"] for r in roles[cat][:15] if r["speciesId"] in rk}
    cand = sorted(cand, key=lambda i: rk[i][0])
    mons = {}

    def mk(i):
        if i not in mons:
            mons[i] = Mon(rk[i][1], sp[i], mvs)
        return mons[i]

    W = {}
    for c in cand:
        a = mk(c)
        row = []
        for o in top:
            b = mk(o["speciesId"])
            row.append(sum(battle(a, b, s, eff)[0] for s in SHIELDS) / len(SHIELDS))
        W[c] = row
    n = len(top)
    wr = {c: sum(W[c]) / n for c in cand}

    def dex(i):
        return sp[i]["dex"]
    def is_mega(i):
        return "mega" in sp[i].get("tags", []) or "_mega" in i or "_primal" in i

    leads = [c for c in sorted(cand, key=lambda i: role_rank["leads"].get(i, 999))][:12]
    pool = cand[:CANDIDATES]
    scored = []
    for L in leads:
        for i, x in enumerate(pool):
            for y in pool[i + 1:]:
                team = [L, x, y]
                if len({dex(t) for t in team}) < 3 or sum(is_mega(t) for t in team) > 1:
                    continue
                cov = 0; tot = 0.0
                for k in range(n):
                    v = sorted((W[t][k] for t in team), reverse=True)
                    cov += v[0] > 0.5
                    tot += 0.6 * v[0] + 0.3 * v[1] + 0.1 * v[2]
                avg = (wr[L] + wr[x] + wr[y]) / 3
                scored.append((tot / n + 0.5 * avg + 0.15 * cov / n, team, cov, avg))
    scored.sort(key=lambda s: -s[0])
    teams = []
    for sc, team, cov, avg in scored:
        if any(len(set(team) & set(t["m"])) > 1 or t["m"][0] == team[0] for t in teams):
            continue
        L, x, y = team
        sw, cl = (x, y) if role_rank["switches"].get(x, 999) <= role_rank["switches"].get(y, 999) else (y, x)
        # threats: meta Pokemon that beat at least two of the three, highest ranked first
        th = [top[k]["speciesId"] for k in range(n)
              if top[k]["speciesId"] not in team and sum(W[t][k] < 0.5 for t in team) >= 2][:4]
        teams.append(dict(m=[L, sw, cl], wr=round(100 * avg), cov=cov, n=n, th=th))
        if len(teams) == 3:
            break

    used = set(r["speciesId"] for r in top) | {m for t in teams for m in t["m"]}
    for r in top:
        used |= {x["opponent"] for x in r.get("counters", []) if x["opponent"] in rk}
        used |= {x["opponent"] for x in r.get("matchups", []) if x["opponent"] in rk}
    out = {}
    for i in used:
        pos, r = rk[i]
        p = sp[i]
        out[i] = dict(n=p["speciesName"], t=[t for t in p["types"] if t != "none"],
                      s=1 if i.endswith("_shadow") else 0, m=1 if is_mega(i) else 0,
                      i=icon_idx(i), r=pos + 1, sc=r.get("score"), ms=r["moveset"],
                      e=[m for m in r["moveset"] if m in set(p.get("eliteMoves", []))],
                      b=[x["opponent"] for x in r.get("matchups", []) if x["opponent"] in rk][:5],
                      l=[x["opponent"] for x in r.get("counters", []) if x["opponent"] in rk][:5])
        if i in wr:
            out[i]["wr"] = round(100 * wr[i])
    return dict(t=title, cup=cup, cp=cp, rules=rules_for(cup, cp, gm),
                top=[r["speciesId"] for r in top], mon=out, teams=teams)


def build(events, gm, fetch, eff, icon_idx):
    mvs = {m["moveId"]: m for m in gm["moves"]}
    weeks = schedule(events, gm.get("cups", []))
    want = []
    for w in weeks[:3]:
        for title, cup, cp in w["leagues"]:
            want.append((title, cup, cp))
    for cp in (1500, 2500, 10000):
        want.append((CP_NAME[cp], "all", cp))
    leagues = {}
    for title, cup, cp in want:
        key = f"{cup}-{cp}"
        if key in leagues:
            continue
        lg = build_league(key, title, cup, cp, fetch, gm, mvs, eff, icon_idx)
        leagues[key] = lg if lg else dict(t=title, cup=cup, cp=cp, rules=rules_for(cup, cp, gm), top=[], mon={}, teams=[])
        print(f"pvp {key}: {len(leagues[key]['top'])} ranked, {len(leagues[key]['teams'])} teams", file=sys.stderr)
    sched = [dict(s=w["s"], e=w["e"], season=w["season"],
                  lg=[dict(t=t, k=f"{c}-{cp}") for t, c, cp in w["leagues"]]) for w in weeks]
    used = set()
    for lg in leagues.values():
        for m in lg["mon"].values():
            used |= set(m["ms"])
    mv = {k: [mvs[k]["name"], mvs[k]["type"], mvs[k].get("energy", 0)] for k in used if k in mvs}
    return dict(sched=sched, lg=leagues, mv=mv)
