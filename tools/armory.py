import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "data" / "armory"
UA = {"User-Agent": "wfkit-tools/0.1"}
MAX_AGE = 600
REGIONS = {"eu", "us", "kr", "tw"}
URL = "https://worldofwarcraft.blizzard.com/en-gb/forever/{region}/armory/character/{slug}"

SLOTS = {"HEAD": 1, "NECK": 2, "SHOULDER": 3, "CHEST": 5, "WAIST": 6, "LEGS": 7, "FEET": 8, "WRIST": 9,
         "HANDS": 10, "FINGER_1": 11, "FINGER_2": 12, "TRINKET_1": 13, "TRINKET_2": 14, "BACK": 15,
         "MAIN_HAND": 16, "OFF_HAND": 17, "RANGED": 18}

STATS = {"STRENGTH": "strength", "AGILITY": "agility", "STAMINA": "stamina", "INTELLECT": "intellect",
         "SPIRIT": "spirit", "ATTACK_POWER": "attack_power", "CRIT_RATING": "crit", "HIT_RATING": "hit",
         "DODGE_RATING": "dodge", "DEFENSE_SKILL_RATING": "defense", "SPELL_POWER": "spell_power",
         "MANA_REGENERATION": "mp5", "BONUS_ARMOR": "bonus_armor"}
IGNORED = re.compile(r"_RESISTANCE$")


def slug(name, surname):
    return f"{name}-{surname}".strip("-").lower()


def fetch(name, surname, region="eu", force=False):
    if region not in REGIONS:
        raise ValueError(f"unknown region: {region}")
    key = slug(name, surname)
    if not re.fullmatch(r"[^\W\d_]+(-[^\W\d_]+)?", key):
        raise ValueError(f"not a character name: {key}")
    path = CACHE / f"{region}-{key}.json"
    if path.exists() and not force and time.time() - path.stat().st_mtime < MAX_AGE:
        return json.loads(path.read_text())
    url = URL.format(region=region, slug=urllib.parse.quote(key))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            html = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise LookupError(f"armory has no character {key} in {region} (HTTP {e.code})") from None
    i = html.find("var characterProfileInitialState")
    if i < 0:
        raise LookupError(f"no character data on the armory page for {key}")
    state, _ = json.JSONDecoder().raw_decode(html[html.index("=", i) + 1:].lstrip())
    char = state.get("character")
    if not char or not char.get("name"):
        raise LookupError(f"armory has no character {key} in {region}")
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(char))
    return char


def stat_value(char, enum):
    for o in char.get("stats", {}).get("overview", []):
        if o.get("enum") == enum:
            return o["value"]["value"]
    for g in char.get("stats", {}).get("groups", []):
        for o in g.get("stats", []):
            if o.get("enum") == enum:
                return o.get("value", {}).get("value")
    return None


def character(name, surname, region="eu", force=False):
    c = fetch(name, surname, region, force)
    gear = {}
    unknown = set()
    dps = 0.0
    oh = 0.0
    for item in c.get("gear", {}).values():
        slot = SLOTS.get(item.get("slot", {}).get("type"))
        if not slot:
            continue
        stats = {}
        for s in item.get("stats", []):
            t = s["type"]["type"]
            if t in STATS:
                stats[STATS[t]] = stats.get(STATS[t], 0) + s["value"]
            elif not IGNORED.search(t):
                unknown.add(t)
        if item.get("armor"):
            stats["armor"] = item["armor"]["value"]
        if item.get("weapon"):
            stats["dps"] = item["weapon"]["dps"]["value"]
            if slot == 16:
                dps = stats["dps"]
            elif slot == 17:
                oh = stats["dps"]
        gear[slot] = {"id": item["id"], "name": item["name"], "bonuses": item.get("bonus_list", []),
                      "stats": stats, "inventory": item.get("inventory_type", {}).get("name")}
    profs = c.get("professions", {})
    professions = [p["name"] for p in profs.get("primaries", []) + profs.get("secondaries", [])]
    ap = stat_value(c, "ATTACKPOWER") or 0
    agi = stat_value(c, "AGILITY") or 0
    return {
        "source": "armory",
        "name": c["name"],
        "surname": c.get("surname", ""),
        "level": c["level"],
        "class": c.get("class", {}).get("enum"),
        "faction": c.get("faction", {}).get("enum", "").lower(),
        "ruleset": c.get("ruleset", {}).get("slug"),
        "race": c.get("race", {}).get("name"),
        "updated": c.get("lastUpdatedTimestamp", {}).get("iso8601"),
        "url": URL.format(region=region, slug=c.get("slug", slug(name, surname))),
        "professions": professions,
        "baseline": {"hp": stat_value(c, "HEALTH"), "armor": stat_value(c, "ARMOR"),
                     "mana": stat_value(c, "MANA"), "total": round(14 * dps + ap + agi),
                     "attack_power": ap, "agility": agi, "weapon_dps": dps, "offhand_dps": oh},
        "gear": gear,
        "unknown_stats": sorted(unknown),
    }
