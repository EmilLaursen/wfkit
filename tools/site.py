import argparse
import json
import sqlite3
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ah
import armory
import ep
import itemdb
import upgrades

PAGE = Path(__file__).resolve().parent / "site" / "index.html"
LOCK = threading.Lock()
STATE = {"prices": None, "prices_key": None}


def prices(days=0):
    if not ep.AH_DB.exists():
        return {}
    con = sqlite3.connect(ep.AH_DB)
    row = con.execute("select house, fetched from houses order by fetched desc limit 1").fetchone()
    if not row:
        return {}
    with LOCK:
        key = (row, days)
        if STATE["prices_key"] != key:
            STATE["prices"] = ep.load_prices(row[0], days)
            STATE["prices_key"] = key
        return STATE["prices"]


UNSAFE = {"db", "help", "sv"}


def namespace(q, extra=None):
    p = ep.parser()
    for name, kind in (extra or {}).items():
        p.add_argument(f"--{name}", type=kind)
    a = p.parse_args([])
    for action in p._actions:
        if action.dest in UNSAFE or action.type is Path:
            continue
        key = action.dest.replace("_", "-")
        raw = q.get(key, q.get(action.dest))
        if raw is None or raw == "":
            continue
        if action.const is True:
            setattr(a, action.dest, raw in ("1", "true", "on", "yes"))
        elif action.type:
            setattr(a, action.dest, action.type(raw))
        else:
            setattr(a, action.dest, raw)
    return a


def craft_filter(a, q, char=None):
    mode = q.get("craft", "mine")
    if mode == "all":
        a.professions = None
    elif mode == "none":
        a.professions = []
    elif char is not None and char.get("professions") is not None:
        a.professions = char["professions"]
    elif q.get("professions") is not None:
        a.professions = [x for x in q["professions"].split(",") if x]
    else:
        a.professions = None


def load_character(q):
    if q.get("armory"):
        name, _, surname = q["armory"].strip().partition("-")
        return armory.character(name, surname, q.get("region", "eu"), q.get("refresh") == "1")
    return upgrades.snapshot_character(None, q.get("char") or None)


def api_items(q):
    a = namespace(q)
    char = None
    if q.get("armory") and q.get("use_char") == "1":
        char = load_character(q)
        upgrades.apply_baseline(a, char, q.get("baseline", "1") == "1")
    else:
        ep.settle(a)
    craft_filter(a, q, char)
    pr = prices(a.days) if a.ah or a.listed else {}
    if (a.ah or a.listed) and not pr:
        raise LookupError("no auction data yet, press Rescan AH")
    scored, off, dfn, unit, _ = ep.rank(a, pr)
    limit = int(q.get("limit") or 200)
    return {"rows": scored[:limit], "total": len(scored), "unit": unit, "weights": off, "survival": dfn,
            "level": a.level, "sta": a.sta, "prices": price_info(pr)}


def api_upgrades(q):
    a = namespace(q, {"ahead": int, "alternatives": int})
    a.ahead = a.ahead or 0
    a.alternatives = a.alternatives or 3
    char = load_character(q)
    upgrades.apply_baseline(a, char, q.get("baseline", "1") == "1")
    craft_filter(a, q, char)
    pr = prices(a.days) if a.ah or a.listed else {}
    out = upgrades.compute(a, char, pr, a.ahead)
    summary = {k: v for k, v in char.items() if k != "gear"}
    return {"character": summary, "lines": out["lines"], "unit": out["unit"], "level": a.level,
            "baseline": {"hp": a.hp, "armor": a.armor, "total": a.total, "sta": a.sta,
                         "gear_hit": out["gear_hit"], "hit_cap": out["hit_cap"]},
            "prices": price_info(pr)}


def price_info(pr):
    if not pr:
        return None
    return {"house": pr.house, "fetched": pr.age, "days": pr.days, "credit": ep.CREDIT, "home": "https://umbralmarket.com/forever",
            "item_url": ep.ITEM_URL}


def api_meta(q):
    con = sqlite3.connect(ep.DB)
    armor = [r[0] for r in con.execute(
        "select distinct armor from armor_proficiency where class in ('Druid', 'Rogue') order by armor")]
    weapons = [r[0] for r in con.execute(
        "select distinct subclass from proficiency where class in ('Druid', 'Rogue') order by subclass")]
    houses = []
    if ep.AH_DB.exists():
        houses = [dict(zip(("house", "region", "set", "ruleset", "faction", "fetched"), r)) for r in
                  sqlite3.connect(ep.AH_DB).execute(
                      "select house, region, setkey, ruleset, faction, fetched from houses order by fetched desc")]
    return {"slots": [label for label, _ in upgrades.SLOTS.values()],
            "item_slots": ["Head", "Neck", "Shoulder", "Back", "Chest", "Wrist", "Hands", "Waist", "Legs", "Feet",
                           "Finger", "Trinket", "Two-Hand", "One-Hand", "Main Hand", "Off Hand", "Held In Off-hand", "Ranged",
                           "Thrown", "Relic"],
            "subclasses": armor + weapons, "roles": list(ep.ROLE_DEFAULTS), "houses": houses, "now": int(time.time())}


def api_rescan(q):
    con = ah.connect()
    before = dict(con.execute("select house, fetched from houses").fetchall())
    house = ah.fetch(con, q.get("region", "eu"), q.get("ruleset", "pvp"), q.get("faction", "alliance"))
    after = con.execute("select fetched from houses where house = ?", (house,)).fetchone()
    return {"house": house, "fetched": after[0] if after else None, "new": before.get(house) != (after and after[0])}


ROUTES = {"/api/items": api_items, "/api/upgrades": api_upgrades, "/api/meta": api_meta}
POSTS = {"/api/rescan": api_rescan}


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def handle_api(self, table):
        url = urllib.parse.urlparse(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}
        fn = table.get(url.path)
        if not fn:
            return self.send(404, {"error": "not found"})
        try:
            self.send(200, fn(q))
        except (LookupError, ValueError, SystemExit) as e:
            self.send(400, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            self.send(500, {"error": f"{type(e).__name__}: {e}"})

    def trusted(self, post):
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in hosts:
            return False
        origin = self.headers.get("Origin")
        if post and origin is not None and origin not in {f"http://{h}" for h in hosts}:
            return False
        return True

    def do_GET(self):
        if not self.trusted(False):
            return self.send(403, {"error": "forbidden"})
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        self.handle_api(ROUTES)

    def do_POST(self):
        if not self.trusted(True):
            return self.send(403, {"error": "forbidden"})
        self.handle_api(POSTS)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))


def main():
    p = argparse.ArgumentParser(description="Local web UI for the druid item tools")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-refresh", action="store_true", help="do not refresh the item database at start")
    a = p.parse_args()
    if not a.no_refresh:
        try:
            itemdb.refresh(ep.DB)
        except OSError as e:
            print(f"item database refresh failed: {e}")
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"http://127.0.0.1:{a.port}/")
    server.serve_forever()


if __name__ == "__main__":
    main()
