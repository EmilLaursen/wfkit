import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import ep

SVDUMP = Path(__file__).resolve().parent / "svdump.lua"

SLOTS = {
    1: ("Head", ["Head"]),
    2: ("Neck", ["Neck"]),
    3: ("Shoulder", ["Shoulder"]),
    5: ("Chest", ["Chest"]),
    6: ("Waist", ["Waist"]),
    7: ("Legs", ["Legs"]),
    8: ("Feet", ["Feet"]),
    9: ("Wrist", ["Wrist"]),
    10: ("Hands", ["Hands"]),
    11: ("Finger 1", ["Finger"]),
    12: ("Finger 2", ["Finger"]),
    13: ("Trinket 1", ["Trinket"]),
    14: ("Trinket 2", ["Trinket"]),
    15: ("Back", ["Back"]),
    16: ("Main hand", ["Two-Hand", "One-Hand", "Main Hand"]),
    17: ("Off hand", ["Held In Off-hand"]),
    18: ("Relic", ["Relic"]),
}
PAIRS = {11: 12, 12: 11, 13: 14, 14: 13}
ROGUE_SLOTS = dict(SLOTS)
ROGUE_SLOTS.update({
    16: ("Main hand", ["One-Hand", "Main Hand"]),
    17: ("Off hand", ["One-Hand", "Off Hand"]),
    18: ("Ranged", ["Ranged", "Thrown"]),
})
HANDS = {16: "mh", 17: "oh", 18: "ranged"}


def slots_for(role):
    return ROGUE_SLOTS if role == "rogue" else SLOTS


def saved_variables(path):
    if path:
        return Path(path)
    wow = os.environ.get("WOW_DIR")
    if not wow:
        raise SystemExit("set WOW_DIR or pass --sv")
    flavor = os.environ.get("WOW_FLAVOR", "_forever_")
    found = glob.glob(os.path.join(wow, flavor, "WTF", "Account", "*", "SavedVariables", "WFKit.lua"))
    if not found:
        raise SystemExit("no WFKit.lua SavedVariables found, /reload in game first")
    return Path(max(found, key=os.path.getmtime))


def snapshot(path, name):
    out = subprocess.run(["luajit", str(SVDUMP), str(path)], capture_output=True, text=True, check=True).stdout
    snaps = json.loads(out).get("WFKitDB", {}).get("snapshots", {})
    chars = [s for s in snaps.values() if s.get("character")]
    if name:
        chars = [s for s in chars if s["character"].get("name", "").lower() == name.lower()]
    else:
        chars = [s for s in chars if s["character"].get("class") == "DRUID"]
    if not chars:
        known = ", ".join(sorted(s["character"].get("name", "?") for s in snaps.values() if s.get("character")))
        raise SystemExit(f"no matching character in the snapshots, known: {known}")
    return max(chars, key=lambda s: s.get("meta", {}).get("time", 0))


def link_name(link):
    m = re.search(r"\|h\[(.*?)\]\|h", link or "")
    return m.group(1) if m else None


def full_name(r, suffix):
    return r["name"] + (f" {suffix}" if suffix else "")


def link_bonuses(link):
    m = re.search(r"\|Hitem:([^|]*)\|h", link or "")
    if not m:
        return []
    f = m.group(1).split(":")
    if len(f) < 13 or not f[12].isdigit():
        return []
    n = int(f[12])
    return [int(x) for x in f[13:13 + n] if x.isdigit()]


def snapshot_character(sv, name):
    snap = snapshot(saved_variables(sv), name)
    c = snap["character"]
    gear = {}
    for g in snap.get("gear", []):
        gear[g["slot"]] = {"id": g["id"], "name": link_name(g.get("link")), "bonuses": link_bonuses(g.get("link")),
                           "stats": None}
    return {"source": "snapshot", "name": c.get("name"), "surname": "", "level": c.get("level"),
            "class": c.get("class"), "updated": snap.get("meta", {}).get("date"), "professions": None,
            "baseline": {"hp": c.get("healthMax"), "mana": c.get("manaMax")}, "gear": gear, "unknown_stats": []}


def apply_baseline(a, char, use=True):
    ep.settle(a, char.get("level"))
    if not use:
        return
    b = char.get("baseline") or {}
    if a.hp is None and b.get("hp"):
        a.hp = b["hp"]
    if a.armor is None and b.get("armor"):
        a.armor = b["armor"] * (ep.BEAR_ARMOR if a.role == "bear" else 1.0)
    if a.total is None and a.role == "rogue" and b.get("weapon_dps") is not None:
        per_ap = ep.rogue_ap_dps()
        dps = (b["weapon_dps"] * (1 + ep.ROGUE_ABILITY_SHARE) + b.get("offhand_dps", 0) * ep.ROGUE_OH_DAMAGE
               + (b.get("attack_power") or 0) * per_ap)
        a.total = round(dps / per_ap)
    elif a.total is None and b.get("total"):
        a.total = b["total"]
    if a.mana is None and b.get("mana"):
        a.mana = b["mana"]
    if getattr(a, "professions", None) is None and char.get("professions") is not None:
        a.professions = char["professions"]


def compute(a, char, prices=None, ahead=0):
    for _ in range(4):
        out = compute_once(a, char, prices, ahead)
        prices = out["prices"]
        shown = []
        for line in out["lines"]:
            e = line["equipped"]
            if e and e.get("estimated"):
                shown.append(e)
            shown.extend(line["options"])
        if not ep.look_up(a, shown):
            return out
    return out


def compute_once(a, char, prices=None, ahead=0):
    ep.need_db(a.db)
    level = int(a.level)
    off, dfn, unit = ep.weights(a)
    where, args = ep.filters(a, 0, level + ahead)
    con = sqlite3.connect(a.db)
    con.row_factory = sqlite3.Row
    if prices is None:
        prices = ep.load_prices(a.house, a.days) if a.ah or a.listed else {}
    sfx = ep.Suffixes(a.db)
    professions = getattr(a, "professions", None)
    corr = None if getattr(a, "no_wowhead", False) else ep.corrections()

    slots = slots_for(a.role)

    def value(r, bonuses=(), stats=None, slot=None, room=None):
        if stats is not None:
            v = {c: stats.get(c, 0) for c in ep.STAT_COLUMNS}
        else:
            extra = sfx.stats(bonuses, r["item_level"], r["quality"], r["inventory_type"]) if bonuses else {}
            v = ep.with_suffix(r, extra)
        v = ep.weapon_hand(v, r["slot"] if r is not None else None, a.role, HANDS.get(slot))
        o, d = ep.score(v, off, dfn, a.sta, room)
        return o + d, v

    equipped = {}
    for slot in slots:
        g = char["gear"].get(slot)
        if not g:
            equipped[slot] = None
            continue
        r = con.execute(f"{ep.SELECT.replace('visible_items', 'items')} where id = ?", (g["id"],)).fetchone()
        r = ep.corrected(r, corr) if r is not None else None
        shown = g.get("name") or (r["name"] if r else str(g["id"]))
        bonuses = g.get("bonuses") or []
        exact = g.get("stats") is not None
        unknown = not exact and r is not None and shown != r["name"] and not any(b in sfx.bonus for b in bonuses)
        val, v = value(r, bonuses, g.get("stats"), slot) if (r is not None or exact) else (None, {})
        equipped[slot] = {"id": g["id"], "name": shown, "row": r, "ep": val, "unknown_suffix": unknown,
                          "missing": r is None and not exact,
                          "estimated": bool(r is not None and not exact and r["estimated"]), "values": {k: v[k] for k in ep.SHORT if v.get(k)}}

    gear_hit = sum((e["values"].get("hit", 0) for e in equipped.values() if e), 0.0)
    rooms = {}
    for slot, e in equipped.items():
        own = e["values"].get("hit", 0) if e else 0
        rooms[slot] = ep.hit_room(a, gear_hit - own)
        if e and e["ep"] is not None and own:
            g = char["gear"][slot]
            e["ep"], _ = value(e["row"], g.get("bonuses") or [], g.get("stats"), slot, rooms[slot])

    main_hand = equipped.get(16)
    two_hand = a.role != "rogue" and bool(main_hand and main_hand["row"] is not None and main_hand["row"]["slot"] == "Two-Hand")

    candidates = {}
    for slot, (_, kinds) in slots.items():
        q = f"{ep.SELECT} where {' and '.join(where)} and slot in ({', '.join('?' * len(kinds))})"
        rows = []
        for r in con.execute(q, args + kinds):
            r = ep.corrected(r, corr)
            if not ep.in_range(r, 0, level + ahead) or not ep.usable_craft(r, professions):
                continue
            for bonuses, suffix, gold in ep.variants(r, prices, sfx, a.listed):
                if a.max_gold is not None and gold is not None and gold > a.max_gold:
                    continue
                val, v = value(r, bonuses, None, slot, rooms[slot])
                if val > 0:
                    rows.append((val, r, suffix, gold, v))
        rows.sort(key=lambda x: -x[0])
        candidates[slot] = rows

    order = sorted(slots, key=lambda s: (equipped[s]["ep"] or 0) if equipped[s] else -1)
    picks = {}
    for slot in order:
        if slot == 17 and two_hand:
            continue
        taken = set()
        other = PAIRS.get(slot)
        if other:
            if equipped[other]:
                taken.add(equipped[other]["id"])
            if picks.get(other):
                taken.add(picks[other][0][1]["id"])
        mine = equipped[slot]["name"] if equipped[slot] else None
        chosen, ids = [], set()
        for c in candidates[slot]:
            if c[1]["id"] in taken or c[1]["id"] in ids or full_name(c[1], c[2]) == mine:
                continue
            chosen.append(c)
            ids.add(c[1]["id"])
            if len(chosen) >= a.alternatives:
                break
        picks[slot] = chosen

    lines = []
    for slot, (label, _) in slots.items():
        if slot == 17 and two_hand:
            continue
        e = equipped[slot]
        have = e["ep"] if e and e["ep"] is not None else 0.0
        options = []
        for val, r, suffix, gold, v in picks.get(slot) or []:
            options.append({
                "id": r["id"], "name": full_name(r, suffix), "ep": val, "gain": val - have, "gold": gold,
                "estimated": bool(r["estimated"]), "bop": r["bonding"] == "Binds when picked up",
                "req": r["required_level"], "level": max(r["required_level"] or 0, r["level_hint"] or 0),
                "source": r["source_summary"] or "", "wowhead": r["wowhead"], "quality": r["quality"],
                "values": {k: v[k] for k in ep.SHORT if v.get(k)},
            })
        lines.append({"slot": slot, "label": label, "equipped": e and {k: e[k] for k in e if k != "row"},
                      "have": have, "options": options, "gain": options[0]["gain"] if options else 0.0})
    lines.sort(key=lambda x: -x["gain"])
    return {"lines": lines, "unit": unit, "off": off, "def": dfn, "prices": prices, "gear_hit": gear_hit / ep.HIT_RATING,
            "hit_cap": ep.hit_cap(a)}


def main():
    p = ep.parser("Rank the gear of a character by how much an upgrade would gain")
    p.add_argument("--armory", help="Name-Surname, read the character from the Blizzard armory")
    p.add_argument("--region", default="eu")
    p.add_argument("--char", help="character name in the WFKit snapshot, default the most recent druid")
    p.add_argument("--sv", help="path to WFKit.lua SavedVariables")
    p.add_argument("--ahead", type=int, default=0, help="also consider items up to this many levels above yours")
    p.add_argument("--alternatives", type=int, default=1)
    p.add_argument("--guess-baseline", action="store_true", help="ignore the character's real health, armor and damage")
    a = p.parse_args()

    if a.armory:
        import armory
        name, _, surname = a.armory.partition("-")
        char = armory.character(name, surname, a.region)
    else:
        char = snapshot_character(a.sv, a.char)
    apply_baseline(a, char, not a.guess_baseline)
    out = compute(a, char, ahead=a.ahead)
    prices = out["prices"]
    level = int(a.level)

    print(f"{char['name']} level {level} ({char['source']}, {char.get('updated')}), {a.role}, EP in {out['unit']},"
          f" candidates up to req {level + a.ahead}" + (", auction house only" if a.listed else ""))
    if char.get("professions") is not None:
        print(f"professions: {', '.join(char['professions']) or 'none'}, BoP crafted items from others are hidden")
    money = f" {'gold':>7}" if prices else ""
    if out["hit_cap"] is not None:
        print(f"hit on gear {out['gear_hit']:g}% plus {a.base_hit:g}% from talents, cap {out['hit_cap']:g}%")
    print(f"{'gain':>6}  {'slot':<9} {'equipped':<30} {'EP':>6}  {'best upgrade':<32} {'EP':>6}{money}  source")
    tty = sys.stdout.isatty()
    for line in out["lines"]:
        e = line["equipped"]
        mine = "(empty)" if e is None else (e["name"] + (" (est)" if e["estimated"] else "") + (" +sfx" if e["unknown_suffix"] else "")
                                             + (" ?" if e["missing"] else ""))
        for n, o in enumerate(line["options"] or [None]):
            head = f"{line['gain'] if n == 0 else o['gain'] if o else 0:6.1f}  {line['label'] if n == 0 else '':<9} {mine[:30] if n == 0 else '':<30} {line['have'] if n == 0 else 0:6.1f}" if n == 0 else f"{o['gain']:6.1f}  {'':<9} {'':<30} {'':>6}"
            if o is None:
                print(f"{head}  {'(nothing better found)':<32}")
                continue
            name = o["name"] + (" (est)" if o["estimated"] else "") + (" BoP" if o["bop"] else "")
            name = f"{name[:32]:<32}"
            if prices and o["gold"] and tty:
                name = f"\033]8;;{ep.ITEM_URL.format(id=o['id'])}\033\\{name}\033]8;;\033\\"
            cost = (f" {o['gold']:7.2f}" if o["gold"] else f" {'':>7}") if prices else ""
            src = (o["source"] or "no known source, new in Forever")[:50]
            tail = f" {ep.ITEM_URL.format(id=o['id'])}" if prices and o["gold"] and not tty else ""
            print(f"{head}  {name} {o['ep']:6.1f}{cost}  {src}{tail}")
    print("+sfx suffix stats unknown, not counted. ? not in the item db. (est) Classic estimate, Forever stats not known yet.")
    if char.get("unknown_stats"):
        print(f"armory stat types not counted: {', '.join(char['unknown_stats'])}")
    if prices:
        span = f"{prices.days} day median market value" if prices.days else "market value"
        print(f"gold is the {span} in house {prices.house}, fetched {prices.age}. {ep.CREDIT}")


if __name__ == "__main__":
    main()
