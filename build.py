#!/usr/bin/env python3
"""Builds data.json + sprites.webp for the Pokemon GO web app.

Sources (all free, fetched from raw.githubusercontent.com / github.com):
  - ScrapedDuck (LeekDuck-derived): events.json, raids.json
  - PvPoke gamemaster: species, base stats, typings, movepools
  - PvPoke overall rankings: PvP position of each raid boss
  - PokeMiners game master: PvE (raid/gym) move power, duration, energy
  - PokeMiners pogo_assets: in-game Pokemon icons
  - PvPoke rankings + ScrapedDuck GO Battle League schedule: PvP tab (see pvp.py)
Optional: news/news.json  (list of {title,url,date?}) for official headlines.

Usage: python3 build.py   (writes site/data.json, site/*.webp and news/raid_ranks.json)
"""
import io, json, math, os, re, subprocess, sys, urllib.parse, urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.environ.get("POGO_CACHE", "/tmp/pogo-cache"))
SITE = os.path.join(ROOT, "site")
RAW = "https://raw.githubusercontent.com/"
SRC = {
    "events": RAW + "bigfoott/ScrapedDuck/data/events.json",
    "raids": RAW + "bigfoott/ScrapedDuck/data/raids.json",
    "research": RAW + "bigfoott/ScrapedDuck/data/research.json",
    "eggs": RAW + "bigfoott/ScrapedDuck/data/eggs.json",
    "rocket": RAW + "bigfoott/ScrapedDuck/data/rocketLineups.json",
    "pvpoke": RAW + "pvpoke/pvpoke/master/src/data/gamemaster.json",
    "gm": RAW + "PokeMiners/game_masters/master/latest/latest.json",
    "shiny": RAW + "Rplus/Pokemon-shiny/master/assets/pms.json",
}
ICON_BASE = RAW + "PokeMiners/pogo_assets/master/Images/Pokemon/Addressable%20Assets/"
CELL = 96

TYPES = ["normal","fire","water","electric","grass","ice","fighting","poison","ground",
         "flying","psychic","bug","rock","ghost","dragon","dark","steel","fairy"]
SE, NVE, IMM = 1.6, 0.625, 0.390625
CHART = {  # attacker -> {defender: multiplier}
 "normal":{"rock":NVE,"steel":NVE,"ghost":IMM},
 "fire":{"fire":NVE,"water":NVE,"rock":NVE,"dragon":NVE,"grass":SE,"ice":SE,"bug":SE,"steel":SE},
 "water":{"water":NVE,"grass":NVE,"dragon":NVE,"fire":SE,"ground":SE,"rock":SE},
 "electric":{"electric":NVE,"grass":NVE,"dragon":NVE,"ground":IMM,"water":SE,"flying":SE},
 "grass":{"fire":NVE,"grass":NVE,"poison":NVE,"flying":NVE,"bug":NVE,"dragon":NVE,"steel":NVE,"water":SE,"ground":SE,"rock":SE},
 "ice":{"fire":NVE,"water":NVE,"ice":NVE,"steel":NVE,"grass":SE,"ground":SE,"flying":SE,"dragon":SE},
 "fighting":{"poison":NVE,"flying":NVE,"psychic":NVE,"bug":NVE,"fairy":NVE,"ghost":IMM,"normal":SE,"ice":SE,"rock":SE,"dark":SE,"steel":SE},
 "poison":{"poison":NVE,"ground":NVE,"rock":NVE,"ghost":NVE,"steel":IMM,"grass":SE,"fairy":SE},
 "ground":{"grass":NVE,"bug":NVE,"flying":IMM,"fire":SE,"electric":SE,"poison":SE,"rock":SE,"steel":SE},
 "flying":{"electric":NVE,"rock":NVE,"steel":NVE,"grass":SE,"fighting":SE,"bug":SE},
 "psychic":{"psychic":NVE,"steel":NVE,"dark":IMM,"fighting":SE,"poison":SE},
 "bug":{"fire":NVE,"fighting":NVE,"poison":NVE,"flying":NVE,"ghost":NVE,"steel":NVE,"fairy":NVE,"grass":SE,"psychic":SE,"dark":SE},
 "rock":{"fighting":NVE,"ground":NVE,"steel":NVE,"fire":SE,"ice":SE,"flying":SE,"bug":SE},
 "ghost":{"dark":NVE,"normal":IMM,"psychic":SE,"ghost":SE},
 "dragon":{"steel":NVE,"fairy":IMM,"dragon":SE},
 "dark":{"fighting":NVE,"dark":NVE,"fairy":NVE,"psychic":SE,"ghost":SE},
 "steel":{"fire":NVE,"water":NVE,"electric":NVE,"steel":NVE,"ice":SE,"rock":SE,"fairy":SE},
 "fairy":{"fire":NVE,"poison":NVE,"steel":NVE,"fighting":SE,"dragon":SE,"dark":SE},
}
def eff(mt, dtypes):
    m = 1.0
    for d in dtypes:
        m *= CHART[mt].get(d, 1.0)
    return m

CPM40, BOSS_CPM = 0.7903, 0.79
STAB = 1.2
SKIP_MOVES = {"RETURN", "FRUSTRATION"}
MOVE_ALIAS = {"FUTURE_SIGHT": "FUTURESIGHT"}  # PvPoke id -> game master id

def fetch(url, name, binary=False):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        req = urllib.request.Request(url, headers={"User-Agent": "pogo-app-builder"})
        with urllib.request.urlopen(req, timeout=60) as r, open(path + ".tmp", "wb") as f:
            f.write(r.read())
        os.replace(path + ".tmp", path)
    if binary:
        return path
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def norm(s):
    s = s.lower().replace("é", "e").replace("♀", " female").replace("♂", " male")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

# ---------------------------------------------------------------- data load
def load():
    if os.environ.get("POGO_FRESH") != "0":
        for k in ("events", "raids", "pvpoke", "gm", "research", "eggs", "rocket", "shiny"):
            p = os.path.join(CACHE, k + ".json")
            if os.path.exists(p):
                os.remove(p)
    ev = fetch(SRC["events"], "events.json")
    raids = fetch(SRC["raids"], "raids.json")
    pv = fetch(SRC["pvpoke"], "pvpoke.json")
    gm = fetch(SRC["gm"], "gm.json")
    moves = {}
    for x in gm:
        ms = x.get("data", {}).get("moveSettings")
        if not ms:
            continue
        name = re.sub(r"^V\d+_MOVE_", "", x["templateId"])
        e = ms.get("energyDelta", 0)
        moves[name] = dict(type=ms["pokemonType"].replace("POKEMON_TYPE_", "").lower(),
                           power=ms.get("power", 0.0), dur=ms.get("durationMs", 1000) / 1000.0,
                           energy=e)
    names = {m["moveId"]: m["name"] for m in pv["moves"]}
    dmax = {}
    for x in gm:
        m = re.match(r"EXTENDED_V\d+_POKEMON_(.+)$", x["templateId"])
        if not m:
            continue
        modes = set(re.findall(r'"breadMode": "(\w+)"', json.dumps(x["data"])))
        if modes:
            k = m.group(1).lower().replace("_normal", "")
            dmax[k] = "G" if any("DOUGH" in md for md in modes) or dmax.get(k) == "G" else "D"
    return ev, raids, pv, moves, names, dmax

def move(moves, mid, fast):
    m = moves.get(mid + "_FAST") if fast else None
    m = m or moves.get(mid) or moves.get(MOVE_ALIAS.get(mid))
    if not m:
        return None
    if fast and m["energy"] < 0:
        return None
    if not fast and m["energy"] >= 0:
        return None
    return m

# ---------------------------------------------------------------- attackers
def attackers(pv, moves):
    out = []
    for p in pv["pokemon"]:
        tags = p.get("tags", [])
        if not p.get("released") or "duplicate" in tags or "duplicateeuic" in tags:
            continue
        sid = p["speciesId"]
        if sid.endswith("_xs") or sid.endswith("_xl"):
            continue
        types = [t for t in p["types"] if t != "none"]
        shadow = "shadow" in tags
        mega = "mega" in tags
        b = p["baseStats"]
        atk = (b["atk"] + 15) * CPM40
        de = (b["def"] + 15) * CPM40
        hp = math.floor((b["hp"] + 15) * CPM40)
        if shadow:
            atk *= 1.2; de /= 1.2
        elite = set(p.get("eliteMoves", []))
        fasts = [(m, move(moves, m, True)) for m in p["fastMoves"] if m not in SKIP_MOVES]
        chs = [(m, move(moves, m, False)) for m in p["chargedMoves"] if m not in SKIP_MOVES]
        fasts = [(a, b_) for a, b_ in fasts if b_]
        chs = [(a, b_) for a, b_ in chs if b_]
        if not fasts or not chs:
            continue
        out.append(dict(id=sid, name=p["speciesName"], dex=p["dex"], types=types, atk=atk,
                        de=de, hp=hp, shadow=shadow, mega=mega,
                        legend=bool({"legendary", "mythical", "ultrabeast"} & set(tags)),
                        fasts=fasts, chs=chs, elite=elite))
    return out

def dmg(power, atk, de, mult):
    return math.floor(0.5 * power * atk / de * mult) + 1

def cycle_dps(a, f, c, bdef, btypes):
    fm = (STAB if f["type"] in a["types"] else 1) * eff(f["type"], btypes)
    cm = (STAB if c["type"] in a["types"] else 1) * eff(c["type"], btypes)
    fd = dmg(f["power"], a["atk"], bdef, fm)
    cd = dmg(c["power"], a["atk"], bdef, cm)
    n = -c["energy"] / max(f["energy"], 1)
    return (n * fd + cd) / (n * f["dur"] + c["dur"])

def rank(atks, bdef, btypes, need_type=None, top=40):
    """Score = (DPS^3 * TDO)^(1/4). TDO ~ DPS * HP * DEF / incoming effectiveness."""
    rows = []
    for a in atks:
        best = None
        for fid, f in a["fasts"]:
            if need_type and f["type"] != need_type:
                continue
            for cid, c in a["chs"]:
                if need_type and c["type"] != need_type:
                    continue
                dps = cycle_dps(a, f, c, bdef, btypes)
                if best is None or dps > best[0]:
                    cm = (STAB if c["type"] in a["types"] else 1) * eff(c["type"], btypes)
                    best = (dps, fid, cid, f["type"], c["type"], dmg(c["power"], a["atk"], bdef, cm))
        if not best:
            continue
        dps = best[0]
        inc = (sum(eff(t, a["types"]) for t in btypes) / len(btypes)) if btypes else 1.0
        tdo = dps * a["hp"] * a["de"] / inc / 1000.0
        score = (dps ** 3 * tdo) ** 0.25
        rows.append(dict(id=a["id"], dps=round(dps, 1), tdo=round(tdo, 0), score=score,
                         f=best[1], c=best[2], ft=best[3], ct=best[4],
                         fe=best[1] in a["elite"], ce=best[2] in a["elite"], ch=best[5]))
    rows.sort(key=lambda r: -r["score"])
    # keep a balanced pool so the page can filter shadows / megas and still show 12
    keep, counts = [], {}
    amap = {a["id"]: a for a in atks}
    for r in rows:
        a = amap[r["id"]]
        k = ("m" if a["mega"] else "s" if a["shadow"] else "n") + ("L" if a["legend"] else "")
        counts.setdefault(k, 0)
        if counts[k] < top:
            counts[k] += 1
            keep.append(r)
    mx = keep[0]["score"] if keep else 1
    for r in keep:
        r["score"] = round(100 * r["score"] / mx, 1)
    return keep

# ---------------------------------------------------------------- how each boss itself ranks
PVP_RANKS = RAW + "pvpoke/pvpoke/master/src/data/rankings/{cup}/overall/rankings-{cp}.json"
LEAGUES = (("great", 1500), ("ultra", 2500), ("master", 10000))

class BossRanks:
    """Ranks a raid boss as a Pokemon you own: PvE attacker and PvP per open league.

    PvE uses the same level-40 score as the counters, against a neutral target, among every
    released form (shadows and megas included). PvP positions are PvPoke's overall rankings.
    """
    def __init__(self, atks):
        neutral_def = (180 + 15) * BOSS_CPM
        self.overall = self._index(rank(atks, neutral_def, [], top=len(atks)))
        self.by_type = {t: self._index(rank(atks, neutral_def, [], need_type=t, top=len(atks))) for t in TYPES}
        self.pvp = {}
        for cup in ("all", "mega"):
            for lg, cp in LEAGUES:
                try:
                    rows = fetch(PVP_RANKS.format(cup=cup, cp=cp), f"pvp_{cup}_overall_{cp}.json")
                except Exception as e:
                    print("PvP rankings unavailable", cup, cp, e, file=sys.stderr)
                    rows = []
                self.pvp[cup, lg] = {r["speciesId"]: (i + 1, r) for i, r in enumerate(rows)}

    @staticmethod
    def _index(rows):
        return {r["id"]: (i + 1, r) for i, r in enumerate(rows)}

    def pve(self, sid):
        if sid not in self.overall:
            return None
        pos, r = self.overall[sid]
        out = dict(r=pos, of=len(self.overall), f=r["f"], c=r["c"], ft=r["ft"], ct=r["ct"], fe=r["fe"], ce=r["ce"])
        ranked = sorted((ix[sid][0], t) for t, ix in self.by_type.items() if sid in ix)
        if ranked:
            best = ranked[0]
            tr = self.by_type[best[1]][sid][1]
            out.update(t=best[1], tr=best[0], tof=len(self.by_type[best[1]]),
                       f=tr["f"], c=tr["c"], ft=tr["ft"], ct=tr["ct"], fe=tr["fe"], ce=tr["ce"],
                       alt=[[t, n] for n, t in ranked[1:3]])
        return out

    def _league(self, cup, lg, sid, elite):
        hit = self.pvp[cup, lg].get(sid)
        if not hit:
            return None
        pos, r = hit
        return dict(r=pos, of=len(self.pvp[cup, lg]), sc=r.get("score"), ms=r.get("moveset") or [],
                    e=[m for m in r.get("moveset") or [] if m in elite])

    def build(self, p, base, shadow, min_cp):
        """p: the boss's species, base: the form you catch, min_cp: its lowest unboosted catch CP."""
        def own(x):
            sid = x["speciesId"]
            return sid if not shadow or sid.endswith("_shadow") else sid + "_shadow"
        out = dict(pve=self.pve(own(p)), pvp={})
        elite = set(base.get("eliteMoves", []))
        for lg, cap in LEAGUES:
            row = self._league("all", lg, own(base), elite) or {}
            if min_cp > cap:
                row["over"] = min_cp  # a raid catch is already above this league's CP limit
            if row:
                out["pvp"][lg] = row
        if p is not base:
            out["base"] = base["speciesName"]
            me = {lg: self._league("mega", lg, p["speciesId"], elite) for lg, _ in LEAGUES}
            out["mega"] = {lg: r for lg, r in me.items() if r}
        return out

def ranks_summary(bosses):
    """Small file the morning reminder reads: boss name -> ranking positions."""
    out = {}
    for b in bosses:
        rk = b.get("rk")
        if not rk:
            continue
        pve = rk["pve"] or {}
        out[b["name"]] = dict(pve=pve.get("tr") or pve.get("r"), type=pve.get("t"),
                              **{lg: "over" if r.get("over") else r.get("r") for lg, r in rk["pvp"].items()})
    return out

# ---------------------------------------------------------------- name lookup
class Lookup:
    def __init__(self, pv):
        self.by_name, self.by_dex, self.by_id = {}, {}, {}
        for p in pv["pokemon"]:
            self.by_id[p["speciesId"]] = p
            self.by_name.setdefault(norm(p["speciesName"]), p)
            if "shadow" not in p.get("tags", []) and "mega" not in p.get("tags", []):
                self.by_dex.setdefault(p["dex"], p)

    def find(self, name, dex=None):
        n = norm(name)
        n = re.sub(r"\b(forme|form|style|cloak|mode)\b", "", n).strip()
        n = re.sub(r"\s+", " ", n)
        cands = [n]
        m = re.match(r"^mega (.+?)( [xy])?$", n)
        if m:
            cands.insert(0, f"{m.group(1)} mega{m.group(2) or ''}")
        m = re.match(r"^primal (.+)$", n)
        if m:
            cands.insert(0, f"{m.group(1)} primal")
        for reg, word in (("alolan", "alolan"), ("galarian", "galarian"), ("hisuian", "hisuian"), ("paldean", "paldean")):
            if n.startswith(reg + " "):
                cands.insert(0, n[len(reg) + 1:] + " " + word)
        m = re.match(r"^(\w+) (therian|incarnate|origin|altered|sky|land|attack|defense|speed)$", n)
        if m:
            cands.insert(0, f"{m.group(1)} {m.group(2)}")
        m = re.match(r"^(therian|incarnate|origin|altered) (\w+)$", n)
        if m:
            cands.insert(0, f"{m.group(2)} {m.group(1)}")
        for c in cands:
            if c in self.by_name:
                return self.by_name[c]
        base = n.split(" ")[0]
        for k, p in self.by_name.items():
            if k.startswith(base + " ") and "shadow" not in k and "mega" not in k:
                return p
        if base in self.by_name:
            return self.by_name[base]
        if dex and dex in self.by_dex:
            return self.by_dex[dex]
        return None

# ---------------------------------------------------------------- sprites
FORM_MAP = {"alolan": "ALOLA", "galarian": "GALARIAN", "hisuian": "HISUIAN", "paldean": "PALDEA",
            "mega": "MEGA", "mega_x": "MEGA_X", "mega_y": "MEGA_Y", "primal": "PRIMAL"}

def icon_names(pid, dex, icon_list):
    sid = re.sub(r"_shadow$", "", pid)
    parts = sid.split("_")
    tries = []
    for i in range(1, len(parts)):
        suf = "_".join(parts[i:])
        code = FORM_MAP.get(suf, suf.upper())
        tries.append(f"pm{dex}.f{code}.icon.png")
        if suf.startswith("paldean"):
            tries.append(f"pm{dex}.fPALDEA_{suf.split('_')[-1].upper()}.icon.png")
    tries.append(f"pm{dex}.icon.png")
    if icon_list:
        for t in tries:
            if t in icon_list:
                return ICON_BASE + urllib.parse.quote(t)
        pre = f"pm{dex}.f"
        forms = sorted(n for n in icon_list if n.startswith(pre) and n.endswith(".icon.png")
                       and ".s." not in n and "COPY" not in n)
        if forms:
            normal = [n for n in forms if "NORMAL" in n]
            return ICON_BASE + urllib.parse.quote((normal or forms)[0])
    # not in the game-asset dump yet: fall back to PokeAPI artwork for the base species
    return RAW + f"PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/{dex}.png"

def icon_listing():
    path = os.path.join(CACHE, "icon_names.txt")
    if not os.path.exists(path):
        repo = os.path.join(CACHE, "pogo_assets")
        if not os.path.exists(repo):
            subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", "--depth", "1",
                            "https://github.com/PokeMiners/pogo_assets.git", repo], check=True)
        out = subprocess.run(["git", "-C", repo, "ls-tree", "--name-only", "HEAD",
                              "Images/Pokemon/Addressable Assets/"], check=True, capture_output=True, text=True).stdout
        with open(path, "w") as f:
            f.write("\n".join(l.rsplit("/", 1)[-1] for l in out.splitlines()))
    return set(open(path).read().split())

def build_atlas(icons):
    from PIL import Image
    keys = sorted(icons)
    cols = 20
    rows = max(1, math.ceil(len(keys) / cols))
    sheet = Image.new("RGBA", (cols * CELL, rows * CELL), (0, 0, 0, 0))
    pos = {}
    for i, k in enumerate(keys):
        url = icons[k]
        try:
            path = fetch(url, "icon_" + re.sub(r"[^\w.]+", "_", url.split("/", 3)[-1]), binary=True)
            im = Image.open(path).convert("RGBA")
            bb = im.getbbox()
            if bb:
                im = im.crop(bb)
            im.thumbnail((CELL - 4, CELL - 4), Image.LANCZOS)
            x, y = (i % cols) * CELL, (i // cols) * CELL
            sheet.paste(im, (x + (CELL - im.width) // 2, y + (CELL - im.height) // 2), im)
            pos[k] = i
        except Exception as e:
            print("icon failed", url, e, file=sys.stderr)
    sheet.save(os.path.join(SITE, "sprites.webp"), "WEBP", quality=82, method=4)
    return pos, cols

def build_small_atlas(icons, C=40, cols=40):
    from PIL import Image
    keys = sorted(icons)
    sheet = Image.new("RGBA", (cols * C, max(1, math.ceil(len(keys) / cols)) * C), (0, 0, 0, 0))
    pos = {}
    for i, k in enumerate(keys):
        url = icons[k]
        try:
            path = fetch(url, "icon_" + re.sub(r"[^\w.]+", "_", url.split("/", 3)[-1]), binary=True)
            im = Image.open(path).convert("RGBA")
            bb = im.getbbox()
            if bb:
                im = im.crop(bb)
            im.thumbnail((C - 2, C - 2), Image.LANCZOS)
            sheet.paste(im, ((i % cols) * C + (C - im.width) // 2, (i // cols) * C + (C - im.height) // 2), im)
            pos[k] = i
        except Exception as e:
            print("icon failed", url, e, file=sys.stderr)
    sheet.save(os.path.join(SITE, "dex.webp"), "WEBP", quality=80, method=4)
    return pos

def build_type_atlas():
    from PIL import Image
    C = 64
    sheet = Image.new("RGBA", (C * len(TYPES), C), (0, 0, 0, 0))
    for i, t in enumerate(TYPES):
        url = RAW + "PokeMiners/pogo_assets/master/Images/Types/POKEMON_TYPE_" + t.upper() + ".png"
        im = Image.open(fetch(url, "type_" + t + ".png", binary=True)).convert("RGBA")
        bb = im.getbbox()
        if bb:
            im = im.crop(bb)
        im.thumbnail((C, C), Image.LANCZOS)
        sheet.paste(im, (i * C + (C - im.width) // 2, (C - im.height) // 2), im)
    sheet.save(os.path.join(SITE, "types.webp"), "WEBP", quality=90)

# ---------------------------------------------------------------- main
def main():
    ev, raids, pv, moves, mnames, dmax = load()
    atks = attackers(pv, moves)
    look = Lookup(pv)
    boss_ranks = BossRanks(atks)
    icon_list = icon_listing()
    need = {}  # speciesId -> icon filename

    def ref(p):
        need[p["speciesId"]] = icon_names(p["speciesId"], p["dex"], icon_list)
        return p["speciesId"]

    def dex_from(url):
        m = re.search(r"pm(\d+)\.", url or "") or re.search(r"pokemon_icon_(\d+)_", url or "")
        return int(m.group(1)) if m else None

    def boss_entry(name, image, tier, types=None, cp=None, weather=None, shiny=False, when=None):
        shadow = name.lower().startswith("shadow ")
        clean = name[7:] if shadow else name
        p = look.find(clean, dex_from(image))
        btypes = types or ([t for t in p["types"] if t != "none"] if p else [])
        bdef = ((p["baseStats"]["def"] if p else 180) + 15) * BOSS_CPM
        counters = rank(atks, bdef, btypes, top=12) if btypes else []
        for c in counters:
            ref(look.by_id[c["id"]])
        ranks = None
        if p:
            base = look.by_id.get(re.sub(r"_(mega(_[xy])?|primal)$", "", p["speciesId"]), p)
            bs = base["baseStats"]
            def cpc(iv, cpm):
                return max(10, math.floor((bs["atk"] + iv) * math.sqrt(bs["def"] + iv) * math.sqrt(bs["hp"] + iv) * cpm * cpm / 10))
            calc = dict(normal=dict(min=cpc(10, 0.5974), max=cpc(15, 0.5974)),
                        boosted=dict(min=cpc(10, 0.667934), max=cpc(15, 0.667934)))
            cp = cp or calc
            ranks = boss_ranks.build(p, base, shadow, cpc(6 if shadow else 10, 0.5974))
        bcp = bhp = None
        if p:
            mg = bool(re.search(r"_(mega(_[xy])?|primal)$", p["speciesId"]))
            leg = bool({"legendary", "mythical", "ultrabeast"} & set(p.get("tags", [])))
            m_ = re.search(r"(\d)-Star", tier)
            bhp = (22500 if leg else 9000) if (mg or "Mega" in tier) else {"1": 600, "3": 3600, "5": 15000}.get(m_.group(1) if m_ else "5", 15000)
            ps = p["baseStats"]
            bcp = math.floor((ps["atk"] + 15) * math.sqrt(ps["def"] + 15) * math.sqrt(bhp) / 10)
        tl = tier.lower()
        odds = None
        if shiny:
            odds = "about 1 in 20" if ("5-star" in tl or "5-Star" in tier) else "about 1 in 64"
        return dict(name=name, tier=tier, shadow=shadow, types=btypes, cp=cp, weather=weather or [], odds=odds,
                    shiny=shiny, when=when, sp=ref(p) if p else None, counters=counters, bcp=bcp, bhp=bhp, rk=ranks)

    current = []
    for r in raids:
        current.append(boss_entry(r["name"], r.get("image"), r["tier"], [t["name"] for t in r.get("types", [])],
                                  r.get("combatPower"), [w["name"] for w in r.get("boostedWeather", [])],
                                  r.get("canBeShiny")))
    cur_names = {norm(b["name"]) for b in current}

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    def parse(t):
        if not t:
            return None
        return datetime.fromisoformat(t.replace("Z", "").split(".")[0])

    upcoming, seen = [], set()
    for e in ev:
        rb = (e.get("extraData") or {}).get("raidbattles")
        if not rb:
            continue
        st, en = parse(e.get("start")), parse(e.get("end"))
        if en and en < now:
            continue
        kind = "Mega" if "Mega Raids" in e["name"] else "Shadow" if "Shadow Raids" in e["name"] else "5-Star" if "5-star" in e["name"] else ""
        for b in rb.get("bosses", []):
            nm = b["name"]
            if kind == "Shadow" and not nm.lower().startswith("shadow"):
                nm = "Shadow " + nm
            key = norm(nm)
            if key in cur_names or key in seen:
                continue
            if st and st <= now:
                continue  # running now -> already in current list (or not exposed by raids feed)
            seen.add(key)
            upcoming.append(boss_entry(nm, b.get("image"), (kind + " Raids").strip(), shiny=b.get("canBeShiny"),
                                       when=dict(start=e.get("start"), end=e.get("end"), event=e["name"])))

    # type meta
    neutral_def = (180 + 15) * BOSS_CPM
    meta = {}
    for t in TYPES:
        rows = rank(atks, neutral_def, [], need_type=t, top=15)
        for c in rows:
            ref(look.by_id[c["id"]])
        meta[t] = rows

    # events
    news = []
    npath = os.path.join(ROOT, "news", "news.json")
    if os.path.exists(npath):
        try:
            news = [dict(title=n.get("title", ""), date=n.get("date", ""), points=n.get("points") or [],
                         id=n.get("id", "")) for n in json.load(open(npath))[:15]]
        except Exception as e:
            print("news.json unreadable", e, file=sys.stderr)
    STOP = {"the", "and", "in", "of", "pokemon", "go", "during", "event", "with", "for", "a", "2026", "2027",
            "day", "raid", "raids", "battles", "your", "s", "to", "on", "is", "here", "get", "ready", "celebrate", "daydream", "destinations", "december",
            "january", "february", "league", "mega", "edition", "great", "ultra", "master", "cup", "timed",
            "research", "max", "battle", "community", "special", "start", "holiday"}
    def words(t):
        return {w for w in norm(t).split() if w not in STOP and len(w) > 2}
    def match_news(name):
        ew, best, bi = words(name), 0, None
        for i, n in enumerate(news):
            sc = len(ew & (words(n["title"]) | words(n["id"].replace("-", " "))))
            if sc > best:
                best, bi = sc, i
        return bi if best >= 2 or (best == 1 and len(ew) == 1) else None

    events = []
    for e in ev:
        sp, feat = [], []
        xd = e.get("extraData") or {}
        lists = []
        if "spotlight" in xd:
            lists += xd["spotlight"].get("list") or []
        if "communityday" in xd:
            lists += xd["communityday"].get("spawns") or []
        if "raidbattles" in xd:
            lists += xd["raidbattles"].get("bosses") or []
        for s in lists[:12]:
            feat.append(s["name"])
            nm = s["name"][7:] if s["name"].lower().startswith("shadow ") else s["name"]
            p = look.find(nm, dex_from(s.get("image")))
            if p:
                sid = ref(p)
                if sid not in sp:
                    sp.append(sid)
        if not sp:  # try to pick a Pokemon named in the title
            for w in re.findall(r"[A-Z][\w'\-é]+", e["name"]):
                p = look.by_name.get(norm(w))
                if p:
                    sp.append(ref(p)); break
        cd = xd.get("communityday") or {}
        rb = xd.get("raidbattles") or {}
        shin = [x if isinstance(x, str) else x.get("name", "") for x in (cd.get("shinies") or rb.get("shinies") or [])]
        events.append(dict(name=e["name"], type=e["eventType"], heading=e.get("heading"),
                           start=e.get("start"), end=e.get("end"), sp=sp, feat=feat,
                           bonus=(xd.get("spotlight") or {}).get("bonus"),
                           bonuses=[b if isinstance(b, str) else b.get("text", "") for b in cd.get("bonuses") or []],
                           notes=cd.get("bonusDisclaimers") or [],
                           shinies=list(dict.fromkeys(shin))[:40], nw=match_news(e["name"])))

    # ---- field research, eggs, rocket
    def safe(k):
        try:
            return fetch(SRC[k], k + ".json")
        except Exception as e:
            print("fetch failed", k, e, file=sys.stderr)
            return []
    def mon(x):
        nm = x["name"]
        p = look.find(nm[7:] if nm.lower().startswith("shadow ") else nm, dex_from(x.get("image")))
        return dict(n=nm, sp=ref(p) if p else None, sh=bool(x.get("canBeShiny")),
                    cp=(x.get("combatPower") or {}).get("max"))
    research = []
    for r in safe("research"):
        research.append(dict(t=re.sub(r"<[^>]+>", "", r.get("text", "")).strip(), k=r.get("type") or "other",
                             r=[mon(w) for w in r.get("rewards", [])]))
    eggs = []
    for e in safe("eggs"):
        m = mon(e)
        m.update(egg=e.get("eggType"), rar=e.get("rarity"), reg=bool(e.get("isRegional")),
                 adv=bool(e.get("isAdventureSync")), gift=bool(e.get("isGiftExchange")))
        eggs.append(m)
    rocket, rcache = [], {}
    rocket_atks = [a for a in atks if not a["mega"]]
    for g in safe("rocket"):
        slots = []
        for key in ("firstPokemon", "secondPokemon", "thirdPokemon"):
            sl = []
            for x in g.get(key) or []:
                m = mon(x)
                m.update(t=x.get("types") or [], enc=bool(x.get("isEncounter")))
                tk = ",".join(m["t"])
                if m["t"] and tk not in rcache:
                    pp = look.by_id.get(m["sp"]) if m["sp"] else None
                    bdef = ((pp["baseStats"]["def"] if pp else 150) + 15) * 0.7903 / 1.2
                    rows = rank(rocket_atks, bdef, m["t"], top=4)
                    amap_ = {x["id"]: x for x in rocket_atks}
                    ok = [dict(id=c["id"], f=c["f"], c=c["c"], ft=c["ft"], ct=c["ct"], fe=c["fe"], ce=c["ce"])
                          for c in rows if not amap_[c["id"]]["shadow"]]
                    best = ok[:3]
                    budget = [c for c in ok if not amap_[c["id"]]["legend"]][:3]
                    rcache[tk] = best + [c for c in budget if c not in best]
                    for c in rcache[tk]:
                        ref(look.by_id[c["id"]])
                sl.append(m)
            slots.append(sl)
        rocket.append(dict(name=g["name"], title=g.get("title", ""), type=g.get("type", ""), slots=slots))
    # ---- Dynamax picks per type (max move power uses the fast move's type)
    amap0 = {a["id"]: a for a in atks}
    maxmeta = {}
    tanks = []
    for a in atks:
        if a["shadow"] or a["mega"] or a["id"] not in dmax:
            continue
        g = dmax[a["id"]] == "G"
        tanks.append((a["de"] * a["hp"], a["id"]))
        for t in TYPES:
            fs = [fid for fid, f in a["fasts"] if f["type"] == t]
            if not fs:
                continue
            power = 450 if (g and t in a["types"]) else 350
            sc = a["atk"] * power * (STAB if t in a["types"] else 1)
            maxmeta.setdefault(t, []).append(dict(id=a["id"], f=fs[0], fe=fs[0] in a["elite"], g=1 if g else 0, sc=sc))
    for t in maxmeta:
        rows = sorted(maxmeta[t], key=lambda r: -r["sc"])[:10]
        mx = rows[0]["sc"]
        for r in rows:
            r["sc"] = round(100 * r["sc"] / mx, 1)
            ref(look.by_id[r["id"]])
        maxmeta[t] = rows
    tanks = [dict(id=i, g=1 if dmax[i] == "G" else 0) for _, i in sorted(tanks, reverse=True)[:10]]
    for r in tanks:
        ref(look.by_id[r["id"]])
    # ---- shiny availability (community-maintained list of released shinies)
    shiny_any, shiny_al, shiny_ga = set(), set(), set()
    try:
        today = datetime.now(timezone.utc).strftime("%Y/%m/%d")
        for e in fetch(SRC["shiny"], "shiny.json"):
            if not (e.get("shiny_released") or (e.get("released_date") and e["released_date"] <= today)):
                continue
            shiny_any.add(e["dex"])
            if e.get("type") == "_61": shiny_al.add(e["dex"])
            if e.get("type") == "_31": shiny_ga.add(e["dex"])
    except Exception as e_:
        print("shiny list unavailable", e_, file=sys.stderr)
    def has_shiny(sid, dex):
        if "_alolan" in sid: return dex in shiny_al
        if "_galarian" in sid: return dex in shiny_ga
        return dex in shiny_any

    # ---- search index: every released, non-shadow form
    neutral = (180 + 15) * BOSS_CPM
    sidx = []
    for p in pv["pokemon"]:
        tg = p.get("tags", [])
        if not p.get("released") or "shadow" in tg or "duplicate" in tg:
            continue
        a = amap0.get(p["speciesId"])
        bm = None
        if a:
            best = None
            for fid, f in a["fasts"]:
                for cid, c in a["chs"]:
                    d_ = cycle_dps(a, f, c, neutral, [])
                    if best is None or d_ > best[0]:
                        best = (round(d_, 1), fid, cid, f["type"], c["type"], fid in a["elite"], cid in a["elite"])
            bm = best
            if bm:
                mnames.setdefault(bm[1], bm[1]); mnames.setdefault(bm[2], bm[2])
        b = p["baseStats"]
        sidx.append(dict(id=p["speciesId"], n=p["speciesName"], d=p["dex"], t=[t for t in p["types"] if t != "none"],
                         st=[b["atk"], b["def"], b["hp"]], bm=bm, x=dmax.get(p["speciesId"], ""),
                         sh=1 if has_shiny(p["speciesId"], p["dex"]) else 0))
    shop = {}
    spath = os.path.join(ROOT, "news", "shop.json")
    if os.path.exists(spath):
        try:
            shop = json.load(open(spath))
        except Exception as e:
            print("shop.json unreadable", e, file=sys.stderr)
    pos, cols = build_atlas(need)
    build_type_atlas()
    dex_pos = build_small_atlas({x["id"]: icon_names(x["id"], x["d"], icon_list) for x in sidx})
    for x in sidx:
        x["i"] = dex_pos.get(x["id"], -1)
    # ---- PvP: GO Battle League rotation, meta, teams with simulated win rates
    try:
        import pvp
        def icon_idx(i):
            b = re.sub(r"_shadow$", "", i)
            return dex_pos.get(b, dex_pos.get(b.split("_")[0], -1))
        pvpdata = pvp.build(ev, pv, fetch, eff, icon_idx)
    except Exception as e_:
        print("pvp build failed", e_, file=sys.stderr)
        pvpdata = {}
    amap = {a["id"]: a for a in atks}
    species = {}
    for sid in need:
        p = look.by_id[sid]
        a = amap.get(sid)
        species[sid] = dict(d=p["dex"], n=p["speciesName"], t=[t for t in p["types"] if t != "none"], i=pos.get(sid, -1),
                            s=1 if "shadow" in p.get("tags", []) else 0, m=1 if "mega" in p.get("tags", []) else 0,
                            l=1 if a and a["legend"] else 0, sh=1 if has_shiny(sid, p["dex"]) else 0)
    used = set()
    for b in current + upcoming:
        for c in b["counters"]:
            used |= {c["f"], c["c"]}
        if b["rk"]:
            pve = b["rk"]["pve"]
            if pve:
                used |= {pve["f"], pve["c"]}
            for r in [*b["rk"]["pvp"].values(), *b["rk"].get("mega", {}).values()]:
                used |= set(r.get("ms", []))
    for rows in meta.values():
        for c in rows:
            used |= {c["f"], c["c"]}
    for rows in maxmeta.values():
        for c in rows:
            used.add(c["f"])
    for x in sidx:
        if x["bm"]:
            used |= {x["bm"][1], x["bm"][2]}
    for rows in rcache.values():
        for c in rows:
            used |= {c["f"], c["c"]}
    data = dict(updated=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), cell=CELL, cols=cols,
                species=species, moves={m: mnames.get(m, m.title().replace("_", " ")) for m in used},
                current=current, upcoming=upcoming, meta=meta, events=events, news=news, shop=shop, research=research, eggs=eggs, rocket=rocket, rcounters=rcache, maxmeta=maxmeta, tanks=tanks, search=sidx, pvp=pvpdata)
    with open(os.path.join(SITE, "data.json"), "w") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
    with open(os.path.join(ROOT, "news", "raid_ranks.json"), "w") as f:
        json.dump(ranks_summary(current), f, indent=1, ensure_ascii=False)
    print(f"ok: {len(current)} current bosses, {len(upcoming)} upcoming, {len(events)} events, "
          f"{len(news)} news, {len(species)} sprites")

if __name__ == "__main__":
    os.makedirs(SITE, exist_ok=True)
    main()
