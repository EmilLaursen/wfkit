import argparse
import gzip
import json
import sqlite3
import time
import urllib.request
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "data" / "ah.db"
BASE = "https://umbralmarket.com/api/forever/v1"
UA = "wfkit-tools/0.1"
CREDIT = "Data by Umbral Market, https://umbralmarket.com/forever"
ITEM_URL = "https://umbralmarket.com/forever/item/{id}"
MIN_AGE = 3600


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=120) as r:
        body = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return json.loads(body)


def connect(path=DB):
    con = sqlite3.connect(path)
    con.executescript("""
        create table if not exists houses (house integer primary key, region text, setkey text, ruleset text,
            faction text, fetched integer, updated integer);
        create table if not exists prices (house integer, id integer, bkey text, sfx text, name text, q integer,
            req integer, minp integer, mkt integer, med integer, qty integer, n integer, chg24 real,
            sold_per_day real, sale_rate real, avg_sale integer, primary key (house, id, bkey));
        create index if not exists ix_prices_id on prices(id);
        create table if not exists hist (house integer, id integer, day integer, minp integer, mkt integer,
            med integer, qty real, primary key (house, id, day));
        create table if not exists recipes (spell integer primary key, recipe integer, name text, profession text,
            product integer, qty real, reagents text, taught_by text, skill integer, yellow integer, grey integer);
        create index if not exists ix_recipes_product on recipes(product);
        create table if not exists fetches (what text primary key, fetched integer);
    """)
    return con


def house_id(region, ruleset, faction):
    for s in get(f"/houses?region={region}")["sets"]:
        if s["ruleset"] == ruleset:
            return s["set"], s["houses"][faction], s["updated"]
    raise SystemExit(f"no {ruleset} realm type in {region}")


def fetch(con, region, ruleset, faction):
    setkey, house, updated = house_id(region, ruleset, faction)
    row = con.execute("select fetched, updated from houses where house = ?", (house,)).fetchone()
    if row and time.time() - row[0] < MIN_AGE:
        print(f"house {house} fetched {int((time.time() - row[0]) / 60)} min ago, keeping it")
        return house
    if row and row[1] == updated:
        print(f"house {house} not republished since the last fetch, keeping it")
        return house
    data = get(f"/items?region={region}&set={setkey}&faction={faction}")
    fields = data["fields"]
    want = ["id", "bkey", "sfx", "name", "q", "req", "minp", "mkt", "med", "qty", "n", "chg24",
            "sold_per_day", "sale_rate", "avg_sale"]
    idx = [fields.index(f) for f in want]
    with con:
        con.execute("delete from prices where house = ?", (house,))
        con.executemany(
            f"insert or replace into prices values (?, {', '.join('?' * len(want))})",
            ([house] + [r[i] for i in idx] for r in data["rows"]))
        con.execute("insert or replace into houses values (?, ?, ?, ?, ?, ?, ?)",
                    (house, region, setkey, ruleset, faction, int(time.time()), updated))
    hist = get(f"/history?region={region}&house={house}")
    hf = hist["fields"]
    hidx = [hf.index(f) for f in ("minp", "mkt", "med", "qty")]
    with con:
        con.execute("delete from hist where house = ?", (house,))
        con.executemany("insert into hist values (?, ?, ?, ?, ?, ?, ?)",
                        ((house, int(i), day, *(v[k] for k in hidx))
                         for i, vals in hist["items"].items()
                         for day, v in zip(hist["days"], vals) if v))
    print(f"house {house} ({region} {ruleset} {faction}): {len(data['rows'])} rows,"
          f" {len(hist['items'])} items with {len(hist['days'])} days of history")
    fetch_recipes(con)
    return house


def fetch_recipes(con):
    row = con.execute("select fetched from fetches where what = 'recipes'").fetchone()
    if row and time.time() - row[0] < 86400:
        return
    data = get("/recipes")
    with con:
        con.execute("delete from recipes")
        con.executemany("insert or replace into recipes values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        ((x["spell"], x.get("recipe"), x["name"], x["profession"], x.get("product"), x.get("qty") or 1,
                          json.dumps(x.get("reagents") or []), json.dumps(x.get("taught_by") or []),
                          x.get("skill"), x.get("yellow"), x.get("grey")) for x in data["recipes"]))
        con.execute("insert or replace into fetches values ('recipes', ?)", (int(time.time()),))
    print(f"{len(data['recipes'])} recipes")


def main():
    p = argparse.ArgumentParser(description="Fetch a whole WoW Forever auction house from Umbral Market")
    p.add_argument("--region", default="eu")
    p.add_argument("--ruleset", default="pvp", choices=["normal", "pvp", "rp", "rppvp"])
    p.add_argument("--faction", default="alliance", choices=["alliance", "horde", "neutral"])
    p.add_argument("--db", type=Path, default=DB)
    a = p.parse_args()
    fetch(connect(a.db), a.region, a.ruleset, a.faction)
    print(CREDIT)


if __name__ == "__main__":
    main()
