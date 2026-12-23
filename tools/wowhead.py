import html
import json
import re
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "data" / "wowhead.db"
URL = "https://nether.wowhead.com/forever/tooltip/item/{id}"
UA = "wfkit-tools/0.1"
MAX_AGE = 7 * 86400
MISSING_AGE = 2 * 86400
DELAY = 0.5
CRIT_RATING = 14.0
HIT_RATING = 10.0
DODGE_RATING = 12.0

BASE = {3: "agility", 4: "strength", 5: "intellect", 6: "spirit", 7: "stamina"}
EQUIP = [
    (re.compile(r"critical strike (?:with melee attacks )?by (\d+(?:\.\d+)?)%"), "crit", CRIT_RATING),
    (re.compile(r"chance to hit (?:with melee attacks )?by (\d+(?:\.\d+)?)%"), "hit", HIT_RATING),
    (re.compile(r"chance to dodge an attack by (\d+(?:\.\d+)?)%"), "dodge", DODGE_RATING),
    (re.compile(r"^\+(\d+) Attack Power\.$"), "attack_power", 1),
    (re.compile(r"damage and healing done by magical spells and effects by up to (\d+)"), "spell_power", 1),
    (re.compile(r"^Increases healing done by spells and effects by up to (\d+)"), "healing", 1),
    (re.compile(r"[Rr]estores (\d+) mana per 5 sec"), "mp5", 1),
    (re.compile(r"Increased Defense \+(\d+)"), "defense", 1),
]
SPELL_ONLY = re.compile(r"with spells|spell critical|with spells and attacks")


def text(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def parse(tooltip):
    out = {"stats": {}, "effects": []}
    m = re.search(r"<!--ilvl-->(\d+)", tooltip)
    out["item_level"] = int(m.group(1)) if m else None
    m = re.search(r"<!--rlvl-->(\d+)", tooltip)
    out["required_level"] = int(m.group(1)) if m else None
    m = re.search(r"<!--dmg-->(\d+) - (\d+)", tooltip)
    if m:
        out["min_damage"], out["max_damage"] = int(m.group(1)), int(m.group(2))
    m = re.search(r"<!--spd-->(\d+(?:\.\d+)?)", tooltip)
    out["speed"] = float(m.group(1)) if m else None
    m = re.search(r"\((\d+(?:\.\d+)?) damage per second\)", tooltip)
    if m:
        out["stats"]["dps"] = float(m.group(1))
    m = re.search(r"<!--amr-->(\d+) Armor", tooltip)
    if m:
        out["stats"]["armor"] = int(m.group(1))
    for stat, value in re.findall(r"<!--stat(\d+)-->\+(\d+)", tooltip):
        name = BASE.get(int(stat))
        if name:
            out["stats"][name] = out["stats"].get(name, 0) + int(value)
    for chunk in re.split(r"<br\s*/?>|<div", tooltip):
        line = text(chunk)
        if not line.startswith(("Equip:", "Use:", "Chance on hit:")):
            continue
        body = line.split(":", 1)[1].strip()
        for pattern, name, scale in EQUIP:
            m = pattern.search(body)
            if m and line.startswith("Equip:") and not SPELL_ONLY.search(body):
                out["stats"][name] = out["stats"].get(name, 0) + round(float(m.group(1)) * scale, 1)
                break
        else:
            out["effects"].append(line)
    return out


class Corrections:
    def __init__(self, path=CACHE):
        self.path = path
        self.con = None
        self.known = {}
        self.last = 0.0
        if path.exists():
            con = sqlite3.connect(path)
            self.known = {i: (f, json.loads(d) if d else None) for i, f, d in
                          con.execute("select id, fetched, data from tooltip")}

    def db(self):
        if self.con is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.con = sqlite3.connect(self.path, check_same_thread=False)
            self.con.execute("create table if not exists tooltip (id integer primary key, fetched integer, data text)")
        return self.con

    def fresh(self, i):
        row = self.known.get(i)
        if not row:
            return False
        return time.time() - row[0] < (MAX_AGE if row[1] else MISSING_AGE)

    def get(self, i):
        row = self.known.get(i)
        return row[1] if row else None

    def fetch(self, ids, budget=20):
        done = 0
        for i in ids:
            if self.fresh(i) or done >= budget:
                continue
            wait = DELAY - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            done += 1
            data = None
            try:
                req = urllib.request.Request(URL.format(id=i), headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=30) as r:
                    body = json.loads(r.read())
                if body.get("tooltip"):
                    data = parse(body["tooltip"])
                    data["name"] = body.get("name")
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    continue
            except (OSError, ValueError):
                continue
            now = int(time.time())
            self.known[i] = (now, data)
            with self.db() as con:
                con.execute("insert or replace into tooltip values (?, ?, ?)", (i, now, json.dumps(data) if data else None))
        return done
