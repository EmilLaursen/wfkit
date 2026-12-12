import csv
import math
import re
import sqlite3
import urllib.request
from pathlib import Path

CLIENT = Path(__file__).resolve().parent.parent / "data" / "client"
UA = {"User-Agent": "wfkit-tools/0.1"}

STATS = {3: "agility", 4: "strength", 5: "intellect", 6: "spirit", 7: "stamina", 12: "defense", 13: "dodge",
         31: "hit", 32: "crit", 38: "attack_power", 41: "healing", 43: "mp5", 45: "spell_power", 50: "bonus_armor"}
QUALITY = {2: "Good", 3: "Superior", 4: "Epic"}


SLOT_KIND = {
    "major": ["head", "chest", "legs", "two_hand", "robe"],
    "medium": ["shoulder", "waist", "feet", "hands", "trinket"],
    "minor": ["neck", "wrist", "finger", "shield", "back", "held_off_hand"],
    "weapon": ["one_hand", "main_hand", "off_hand"],
    "ranged": ["ranged", "thrown", "ranged_right", "relic"],
}
POINTS_FIELD = {"major": 0, "medium": 1, "minor": 2, "weapon": 3, "ranged": 4}
INVENTORY_TYPES = {
    "head": 1, "neck": 2, "shoulder": 3, "chest": 5, "waist": 6, "legs": 7, "feet": 8, "wrist": 9, "hands": 10,
    "finger": 11, "trinket": 12, "one_hand": 13, "shield": 14, "ranged": 15, "back": 16, "two_hand": 17,
    "robe": 20, "main_hand": 21, "off_hand": 22, "held_off_hand": 23, "thrown": 25, "ranged_right": 26, "relic": 28,
}
POINTS_BY_INVENTORY = {INVENTORY_TYPES[slot]: POINTS_FIELD[kind] for kind, slots in SLOT_KIND.items() for slot in slots}


def table(name, build):
    path = CLIENT / f"{name}.csv"
    if not path.exists():
        CLIENT.mkdir(parents=True, exist_ok=True)
        url = f"https://wago.tools/db2/{name}/csv?build={build}"
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
            path.write_bytes(r.read())
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


class Suffixes:
    def __init__(self, db):
        build = sqlite3.connect(db).execute("select value from meta where key = 'build'").fetchone()
        build = build[0] if build else "1.60.1.71309"
        self.bonus = {}
        for r in table("ItemBonus", build):
            if r["Type"] == "2":
                self.bonus.setdefault(int(r["ParentItemBonusListID"]), []).append(
                    (int(r["Value_0"]), int(r["Value_1"])))
        self.points = {int(r["ID"]): r for r in table("RandPropPoints", build)}
        names = {int(r["ID"]): r["Description_lang"] for r in table("ItemNameDescription", build)}
        self.names = {}
        for r in table("ItemBonus", build):
            if r["Type"] == "5":
                self.names[int(r["ParentItemBonusListID"])] = names.get(int(r["Value_0"]), "")
        self.nodes = {}
        for r in table("ItemBonusTreeNode", build):
            self.nodes.setdefault(int(r["ParentItemBonusTreeID"]), []).append(
                (int(r["ChildItemBonusTreeID"]), int(r["ChildItemBonusListID"])))
        self.trees = {}
        for r in table("ItemXBonusTree", build):
            self.trees.setdefault(int(r["ItemID"]), []).append(int(r["ItemBonusTreeID"]))
        self._possible = {}

    def possible(self, item_id):
        if item_id in self._possible:
            return self._possible[item_id]
        out, seen, todo = [], set(), list(self.trees.get(item_id, []))
        while todo:
            tree = todo.pop()
            if tree in seen:
                continue
            seen.add(tree)
            for child, bonus in self.nodes.get(tree, []):
                if child:
                    todo.append(child)
                if bonus and bonus in self.bonus and bonus not in [b for b, _ in out]:
                    out.append((bonus, self.names.get(bonus, "")))
        self._possible[item_id] = out
        return out

    def keys(self, text):
        return [int(k) for k in re.findall(r"\d+", str(text or ""))]

    def stats(self, bkeys, ilvl, quality, inv):
        out = {}
        col = POINTS_BY_INVENTORY.get(inv)
        row = self.points.get(ilvl)
        kind = QUALITY.get(quality)
        if col is None or row is None or kind is None:
            return out
        budget = float(row[f"{kind}_{col}"])
        for key in bkeys:
            for stat, alloc in self.bonus.get(key, []):
                name = STATS.get(stat)
                if name:
                    out[name] = out.get(name, 0) + int(math.floor(alloc * budget / 10000 + 0.5))
        return out
