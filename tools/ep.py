import argparse
import re
import sqlite3
import statistics
import sys
import time
from pathlib import Path

import wowhead
from suffix import Suffixes

DB = Path(__file__).resolve().parent.parent / "data" / "wow_forever.db"
AH_DB = DB.parent / "ah.db"
CREDIT = "Data by Umbral Market, https://umbralmarket.com/forever"
ITEM_URL = "https://umbralmarket.com/forever/item/{id}"

AP_PER_DPS = 14.0
CAT_WEAPON_SHARE = 0.7
HIT_CAP = {"cat": 8.0, "bear": 8.0}
PVP_HIT_CAP = 5.0
STR_AP = 2.0
AGI_AP = 1.0
AGI_PER_CRIT = 20.0
AGI_PER_DODGE = 20.0
AGI_ARMOR = 2.0
CRIT_RATING = 14.0
DODGE_RATING = 12.0
DEFENSE_AVOID = 0.12
HIT_RATING = 10.0
HP_PER_STA = 15.0
HP_UNIT = 10.0
MANA_PER_INT = 15.0
INT_PER_SPELL_CRIT = 60.0
SPELL_CRIT_BONUS = 0.5
BEAR_ARMOR = 2.8
DIRE_BEAR_ARMOR = 4.6
DRUID_BIT = 1 << 10
ROGUE_STR_AP = 1.0
ROGUE_AGI_PER_CRIT = 29.0
ROGUE_AGI_PER_DODGE = 14.5
ROGUE_ABILITY_SHARE = 0.6
ROGUE_OH_DAMAGE = 0.5
ROGUE_HIT_BONUS = 1.2
RANGED_DPS_AP = 2.0
CLASSES = {"Druid": 1 << 10, "Rogue": 1 << 3}
ROLE_CLASS = {"cat": "Druid", "bear": "Druid", "heal": "Druid", "rogue": "Rogue"}

STAT_COLUMNS = ["dps", "attack_power", "strength", "agility", "crit", "hit", "stamina", "armor", "bonus_armor",
                "intellect", "spirit", "mp5", "healing", "spell_power", "dodge", "defense"]

ROLE_DEFAULTS = {
    "cat": {"sta": 1.0, "physical": 0.7},
    "bear": {"sta": 3.0, "physical": 0.85},
    "heal": {"sta": 0.3, "physical": 0.7},
    "rogue": {"sta": 1.0, "physical": 0.7},
}


def survival(a, armor_mult, agi_per_dodge=AGI_PER_DODGE):
    hp = a.hp or 35.0 * a.level
    armor = a.armor or 25.0 * a.level * armor_mult
    k = 400.0 + 85.0 * a.level
    p = a.physical
    sta_eh = HP_UNIT * (p * (armor + k) / k + (1 - p))
    armor_sta = p * hp / k / sta_eh
    dodge_sta = p * hp * (armor + k) / k / 100.0 / sta_eh
    return {
        "stamina": HP_PER_STA / HP_UNIT,
        "armor": armor_sta * armor_mult,
        "bonus_armor": armor_sta,
        "agility": dodge_sta / agi_per_dodge + AGI_ARMOR * armor_sta,
        "dodge": dodge_sta / DODGE_RATING,
        "defense": dodge_sta * DEFENSE_AVOID,
    }


def melee(a, agi_ap, weapon_share=1.0):
    pct = (a.total or 21.0 * a.level) / 100.0
    return {
        "intellect": a.int,
        "dps": AP_PER_DPS * weapon_share,
        "attack_power": 1.0,
        "strength": STR_AP,
        "agility": agi_ap + pct / AGI_PER_CRIT,
        "crit": pct / CRIT_RATING,
        "hit": pct / HIT_RATING,
    }


def rogue_ap_dps():
    return (1.0 + ROGUE_ABILITY_SHARE + ROGUE_OH_DAMAGE) / AP_PER_DPS


def rogue(a):
    pct = (a.total or 16.0 * a.level) / 100.0
    per_ap = rogue_ap_dps()
    return {
        "dps": (1.0 + ROGUE_ABILITY_SHARE) / per_ap,
        "oh_dps": ROGUE_OH_DAMAGE / per_ap,
        "ranged_dps": RANGED_DPS_AP,
        "attack_power": 1.0,
        "strength": ROGUE_STR_AP,
        "agility": AGI_AP + pct / ROGUE_AGI_PER_CRIT,
        "crit": pct / CRIT_RATING,
        "hit": pct * ROGUE_HIT_BONUS / HIT_RATING,
    }


def weapon_hand(v, slot, role, hand=None):
    if role != "rogue" or not v.get("dps"):
        return v
    hand = hand or {"Off Hand": "oh", "Ranged": "ranged", "Thrown": "ranged"}.get(slot, "mh")
    if hand == "oh":
        v["oh_dps"] = v.pop("dps")
    elif hand == "ranged":
        v["ranged_dps"] = v.pop("dps")
    return v


def healer(a):
    cost = a.cost or 7.7 * a.level
    pool = a.mana or 30.0 * a.level
    regen = (15.0 + a.base_spirit / 5.0) / 2.0
    mana = pool + a.fight * a.outside * regen
    casts = mana / cost
    per_heal = casts * a.coef
    heal_done = mana * a.hpm
    per_mana = a.hpm / per_heal
    crit = heal_done * SPELL_CRIT_BONUS / INT_PER_SPELL_CRIT / 100.0 / per_heal
    return {
        "healing": 1.0,
        "spell_power": 1.0,
        "intellect": MANA_PER_INT * per_mana + crit,
        "spirit": a.fight * a.outside / 10.0 * per_mana,
        "mp5": a.fight / 5.0 * per_mana,
    }, casts


def weights(a):
    if a.role == "cat":
        return melee(a, AGI_AP, a.weapon_share), survival(a, 1.0), "AP"
    if a.role == "rogue":
        return rogue(a), survival(a, 1.0, ROGUE_AGI_PER_DODGE), "AP"
    if a.role == "bear":
        mult = DIRE_BEAR_ARMOR if a.level >= 40 else BEAR_ARMOR
        return melee(a, 0.0), survival(a, mult), "AP"
    off, casts = healer(a)
    return off, {"stamina": HP_PER_STA / HP_UNIT}, "+healing"


def hit_cap(a):
    if getattr(a, "hit_cap", None) is not None:
        return a.hit_cap
    if a.role not in HIT_CAP:
        return None
    return PVP_HIT_CAP if getattr(a, "pvp", False) else HIT_CAP[a.role]


def hit_room(a, gear_hit=0.0):
    cap = hit_cap(a)
    if cap is None:
        return None
    return max(0.0, (cap - (getattr(a, "base_hit", 0) or 0)) * HIT_RATING - gear_hit)


def parser(description="Item value for a druid (cat, bear, healer) or a rogue"):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--role", choices=ROLE_DEFAULTS, default="cat")
    p.add_argument("--slot")
    p.add_argument("--subclass")
    p.add_argument("--quality", type=int)
    p.add_argument("--req", default="0-60", help="required level range, e.g. 14-24")
    p.add_argument("--no-hint", action="store_true", help="do not include req 0 items whose level hint is in range")
    p.add_argument("--no-bop-crafted", action="store_true", help="hide BoP crafted items, they need the profession")
    p.add_argument("--level", type=float, help="your level, sets the baselines, default 25")
    p.add_argument("--sta", type=float, help="value of 10 health in the role's unit, cat 1, bear 3, heal 0.3, one stamina gives 15 health")
    p.add_argument("--int", type=float, default=0.2, help="cat and bear: AP one intellect is worth, mana for shifting")
    p.add_argument("--physical", type=float, help="share of incoming damage that is physical")
    p.add_argument("--total", type=float, help="melee: total damage in AP units, default 21 x level")
    p.add_argument("--weapon-share", type=float, default=CAT_WEAPON_SHARE,
                   help="cat: share of damage that scales with weapon DPS (auto attacks, Claw, Shred), default 0.7")
    p.add_argument("--pvp", action="store_true", help="cat and bear: hit cap 5%% instead of 8%%")
    p.add_argument("--hit-cap", type=float, help="hit cap in percent, hit above it is worth nothing, cat and bear default 8")
    p.add_argument("--base-hit", type=float, default=0, help="hit in percent from talents, counts toward the cap")
    p.add_argument("--hp", type=float, help="your health, default 35 x level")
    p.add_argument("--armor", type=float, help="your armor, default 25 x level, times the bear multiplier")
    p.add_argument("--fight", type=float, default=180, help="heal: seconds between drinks")
    p.add_argument("--outside", type=float, default=0.3, help="heal: share of that time not casting, spirit regen time")
    p.add_argument("--mana", type=float, help="heal: mana pool, default 30 x level")
    p.add_argument("--cost", type=float, help="heal: mana per heal cast, default 7.7 x level")
    p.add_argument("--hpm", type=float, default=2.2, help="heal: healing per mana of your main heal")
    p.add_argument("--coef", type=float, default=1.0, help="heal: share of +healing the main heal gets")
    p.add_argument("--base-spirit", type=float, default=50, help="heal: your spirit without the item")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--sort", choices=["ep", "per-req", "per-gold"], default="ep",
                   help="per-req: EP per required level, per-gold: EP per gold on the auction house")
    p.add_argument("--min-ep", type=float, default=0, help="hide items under this EP, or under this share of the best EP if below 1")
    p.add_argument("--one-suffix", action="store_true", help="keep only the best suffix of each random suffix item")
    p.add_argument("--max-gold", type=float, help="hide items priced above this many gold, unpriced items stay")
    p.add_argument("--ah", action="store_true", help="show auction house prices from tools/ah.py")
    p.add_argument("--listed", action="store_true", help="only items listed on the auction house, implies --ah")
    p.add_argument("--house", type=int, help="auction house id, default the last one fetched")
    p.add_argument("--days", type=int, default=0,
                   help="price as the median daily market value of the last 7 or 30 days instead of the current listing")
    p.add_argument("--no-wowhead", action="store_true",
                   help="do not look up the Forever tooltip on Wowhead for Classic estimates in the result")
    p.add_argument("--db", type=Path, default=DB)
    return p


def settle(a, level=None):
    a.level = a.level or level or 25
    for k, v in ROLE_DEFAULTS[a.role].items():
        if getattr(a, k) is None:
            setattr(a, k, v)


def filters(a, lo, hi):
    cls = ROLE_CLASS[a.role]
    where = ["(class_mask in (-1, 0) or class_mask & ?)",
             "(item_class != 'Weapon' or subclass in (select subclass from proficiency where class = ?))",
             "(item_class != 'Armor' or subclass in (select armor from armor_proficiency where class = ?))"]
    args = [CLASSES[cls], cls, cls]
    if a.no_hint:
        where.append("required_level between ? and ?")
        args += [lo, hi]
    else:
        where.append("max(required_level, coalesce(level_hint, 0)) between ? and ?")
        args += [lo, hi]
    if a.no_bop_crafted:
        where.append("not (bonding = 'Binds when picked up' and source_types = 'crafted')")
    for col in ("slot", "subclass", "quality"):
        if getattr(a, col) is not None:
            where.append(f"{col} = ?")
            args.append(getattr(a, col))
    return where, args


SELECT = ("select id, name, slot, item_class, subclass, quality, item_level, inventory_type, required_level, level_hint,"
          " estimated, bonding, source_summary, source_types, wowhead,"
          f" effects, {', '.join(STAT_COLUMNS)} from visible_items")


def base_stats(r):
    return {c: r[c] or 0 for c in STAT_COLUMNS}


def with_suffix(r, extra):
    v = base_stats(r)
    for k, n in extra.items():
        v[k] = v.get(k, 0) + n
    return v


def score(v, off, dfn, sta, room=None):
    if room is not None and v.get("hit", 0) > room:
        v = dict(v, hit=room)
    o = sum(w * v.get(c, 0) for c, w in off.items())
    d = sum(w * v.get(c, 0) for c, w in dfn.items()) * sta
    return o, d


def scored_entry(r, v, off, dfn, sta, gold, suffix, short, room=None):
    o, d = score(v, off, dfn, sta, room)
    if o + d <= 0:
        return None
    level = max(r["required_level"] or 0, r["level_hint"] or 0, 1)
    name = r["name"] + (f" {suffix}" if suffix else "")
    return {
        "id": r["id"],
        "ep": o + d,
        "per_req": (o + d) / level,
        "per_gold": (o + d) / gold if gold else None,
        "gold": gold,
        "off": o,
        "def": d,
        "req": str(r["required_level"]) if (r["required_level"] or 0) >= (r["level_hint"] or 0)
               else f"{r['required_level']}({r['level_hint']})",
        "name": name + (" +fx" if r["effects"] else ""),
        "bop": "BoP" if r["bonding"] == "Binds when picked up" else "",
        "stats": " ".join(f"{v[c]:g}{s}" for c, s in short.items() if v.get(c)),
        "source": r["source_summary"] or "",
        "quality": r["quality"],
        "slot": r["slot"],
        "subclass": r["subclass"],
        "level": level,
        "wowhead": r["wowhead"],
        "estimated": bool(r["estimated"]),
        "corrected": bool(r["corrected"]) if "corrected" in r.keys() else False,
        "effects": r["effects"] or "",
        "values": {k: v[k] for k in SHORT if v.get(k)},
    }


SHORT = {"dps": "dps", "oh_dps": "oh dps", "ranged_dps": "ranged dps", "strength": "str", "agility": "agi", "stamina": "sta", "attack_power": "ap", "crit": "crit",
         "hit": "hit", "intellect": "int", "spirit": "spi", "mp5": "mp5", "healing": "heal", "spell_power": "sp",
         "armor": "arm", "dodge": "dodge", "defense": "def"}


CRAFTED = re.compile(r"Crafted: ([A-Za-z ]+?) \d")


def crafted_by(r):
    m = CRAFTED.search(r["source_summary"] or "")
    return m.group(1) if m else None


def usable_craft(r, professions):
    if professions is None or r["bonding"] != "Binds when picked up" or r["source_types"] != "crafted":
        return True
    return crafted_by(r) in professions


def variants(r, prices, sfx, listed):
    by_bonus = {}
    for bkey, suffix, gold in getattr(prices, "variants", {}).get(r["id"], []):
        keys = sfx.keys(bkey)
        main = next((k for k in keys if k in sfx.names), keys[0] if keys else None)
        if main is not None and (main not in by_bonus or gold < by_bonus[main][1]):
            by_bonus[main] = (suffix, gold)
    out = []
    plain = prices.get(r["id"]) if prices else None
    if not listed or plain is not None:
        if not sfx.possible(r["id"]) or plain is not None:
            out.append(([], "", plain))
    seen = set()
    for bonus, name in sfx.possible(r["id"]):
        seen.add(bonus)
        gold = by_bonus.get(bonus, (None, None))[1]
        if listed and gold is None:
            continue
        out.append(([bonus], name, gold))
    for bonus, (suffix, gold) in by_bonus.items():
        if bonus not in seen:
            out.append(([bonus], suffix, gold))
    return out


def need_db(path):
    if not Path(path).exists():
        raise SystemExit(f"no item database at {path}, download it with:\n"
                         f"  curl -Lo {path} https://gblaku.github.io/wow-forever-kb/wow_forever.db")


CORRECTIONS = {}


def corrections():
    if "c" not in CORRECTIONS:
        CORRECTIONS["c"] = wowhead.Corrections()
    return CORRECTIONS["c"]


def corrected(r, corr):
    if not r["estimated"] or corr is None:
        return r
    data = corr.get(r["id"])
    if not data:
        return r
    d = dict(zip(r.keys(), r))
    for c in STAT_COLUMNS:
        d[c] = data["stats"].get(c, 0)
    d["item_level"] = data.get("item_level") or d["item_level"]
    if data.get("required_level") is not None:
        d["required_level"] = data["required_level"]
    d["effects"] = " | ".join(data.get("effects") or [])
    d["estimated"] = 0
    d["corrected"] = 1
    return d


def in_range(r, lo, hi):
    if "corrected" not in r.keys():
        return True
    return lo <= (r["required_level"] or 0) <= hi


def look_up(a, shown):
    if getattr(a, "no_wowhead", False):
        return 0
    corr = corrections()
    need = list(dict.fromkeys(s["id"] for s in shown if s.get("estimated") and not corr.fresh(s["id"])))
    return corr.fetch(need) if need else 0


def rank(a, prices=None, sfx=None):
    need_db(a.db)
    off, dfn, unit = weights(a)
    lo, hi = (int(x) for x in a.req.split("-"))
    where, args = filters(a, lo, hi)
    con = sqlite3.connect(a.db)
    con.row_factory = sqlite3.Row
    rows = con.execute(f"{SELECT} where {' and '.join(where)}", args).fetchall()
    if prices is None:
        prices = load_prices(a.house, a.days) if a.ah or a.listed else {}
    if sfx is None:
        sfx = Suffixes(a.db)
    professions = getattr(a, "professions", None)
    room = hit_room(a)
    corr = None if getattr(a, "no_wowhead", False) else corrections()
    for _ in range(4):
        fixed = [c for c in (corrected(r, corr) for r in rows) if in_range(c, lo, hi)]
        scored = score_rows(a, fixed, prices, sfx, professions, off, dfn, room)
        if not look_up(a, scored[:a.limit]):
            break
    return scored, off, dfn, unit, prices


def score_rows(a, rows, prices, sfx, professions, off, dfn, room):
    scored = []
    for r in rows:
        if not usable_craft(r, professions):
            continue
        best = {}
        for bonuses, suffix, gold in variants(r, prices, sfx, a.listed):
            if a.max_gold is not None and gold is not None and gold > a.max_gold:
                continue
            v = with_suffix(r, sfx.stats(bonuses, r["item_level"], r["quality"], r["inventory_type"])) if bonuses else base_stats(r)
            v = weapon_hand(v, r["slot"], a.role)
            entry = scored_entry(r, v, off, dfn, a.sta, gold, suffix, SHORT, room)
            if not entry:
                continue
            if a.one_suffix:
                if r["id"] not in best or entry["ep"] > best[r["id"]]["ep"]:
                    best[r["id"]] = entry
            else:
                scored.append(entry)
        scored.extend(best.values())
    if a.min_ep and scored:
        floor = a.min_ep * max(s["ep"] for s in scored) if a.min_ep < 1 else a.min_ep
        scored = [s for s in scored if s["ep"] >= floor]
    key = {"ep": "ep", "per-req": "per_req", "per-gold": "per_gold"}[a.sort]
    scored.sort(key=lambda s: -(s[key] or 0))
    return scored


def main():
    a = parser().parse_args()
    settle(a)
    scored, off, dfn, unit, prices = rank(a)

    print(f"{a.role}, values in {unit}: " + ", ".join(f"{c} {w:.2f}" for c, w in off.items())
          + f" | survival x {a.sta:g}: " + ", ".join(f"{c} {w:.3f}" for c, w in dfn.items()))
    if hit_cap(a) is not None:
        print(f"hit counts up to the {hit_cap(a):g}% cap" + (f", {a.base_hit:g}% from talents" if a.base_hit else ""))
    head = "heal" if a.role == "heal" else "dmg"
    money = f" {'gold':>8} {'EP/g':>7}" if prices else ""
    print(f"{'EP':>6} {'EP/req':>6}{money} {head:>6} {'surv':>5}  {'req':<6} {'item':<32} {'bind':<4} {'stats':<34} source")
    tty = sys.stdout.isatty()
    for s in scored[:a.limit]:
        shown = s["name"] + (" (est)" if s["estimated"] else "")
        name = f"{shown[:32]:<32}"
        url = ITEM_URL.format(id=s["id"])
        if prices and tty:
            name = f"\033]8;;{url}\033\\{name}\033]8;;\033\\"
        cost = ""
        if prices:
            cost = f" {s['gold']:8.2f} {s['per_gold']:7.1f}" if s["gold"] else f" {'':>8} {'':>7}"
        tail = f" {url}" if prices and not tty else ""
        print(f"{s['ep']:6.1f} {s['per_req']:6.2f}{cost} {s['off']:6.1f} {s['def']:5.1f}  {s['req']:<6} {name}"
              f" {s['bop']:<4} {s['stats'][:34]:<34} {s['source'][:55]}{tail}")
    print("(est) Classic estimate, Forever stats not known yet. +fx has an equip or use effect not counted")
    if prices:
        span = f"{prices.days} day median market value" if prices.days else "market value"
        print(f"gold is the {span} in house {prices.house}, fetched {prices.age}. {CREDIT}")


def history(con, house, days):
    since = time.time() - days * 86400
    series = {}
    for i, m in con.execute("select id, mkt from hist where house = ? and day >= ? and mkt > 0", (house, since)):
        series.setdefault(i, []).append(m)
    return {i: statistics.median(v) / 10000.0 for i, v in series.items()}


def load_prices(house, days=0):
    if not AH_DB.exists():
        raise SystemExit("no auction data yet, run tools/ah.py first")
    con = sqlite3.connect(AH_DB)
    if house is None:
        row = con.execute("select house from houses order by fetched desc limit 1").fetchone()
        if not row:
            raise SystemExit("no auction data yet, run tools/ah.py first")
        house = row[0]
    fetched = con.execute("select fetched from houses where house = ?", (house,)).fetchone()
    if not fetched:
        raise SystemExit(f"house {house} not fetched, run tools/ah.py")
    out = Prices()
    out.variants = {}
    for i, bkey, suffix, price in con.execute(
            "select id, bkey, sfx, coalesce(mkt, minp) from prices where house = ? and coalesce(mkt, minp) > 0", (house,)):
        if bkey:
            out.variants.setdefault(i, []).append((bkey, suffix, price / 10000.0))
        else:
            out[i] = price / 10000.0
    if days:
        out.update(history(con, house, days))
    out.days = days
    out.house = house
    out.age = time.strftime("%Y-%m-%d %H:%M", time.localtime(fetched[0]))
    return out


class Prices(dict):
    pass

if __name__ == "__main__":
    main()
