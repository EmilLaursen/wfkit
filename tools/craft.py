import argparse
import json
import re
import sqlite3
import sys

import ep

AH_CUT = 0.05
MIN_VENDORS = 8
VENDORS = re.compile(r"Vendor: ([^|(]*?)(?: \+(\d+) more)? \(costs")


def vendor_count(summary):
    m = VENDORS.search(summary or "")
    if not m:
        return 0
    return len(m.group(1).split(";")) + int(m.group(2) or 0)
FISH = [6291, 6303, 6289, 6317, 6361, 6308, 6362, 8365, 4603, 21071, 21153, 13754, 13756, 13758, 13755, 13759, 13760,
        13889, 13888, 13893, 8959, 6522, 251524, 6358, 6359, 6299, 13422, 13757, 286152, 7974, 7971, 13926]


class Market:
    def __init__(self, house, days, min_vendors=MIN_VENDORS):
        self.ah = sqlite3.connect(ep.AH_DB)
        self.ah.execute("attach ? as k", (str(ep.DB),))
        if house is None:
            row = self.ah.execute("select house from houses order by fetched desc limit 1").fetchone()
            if not row:
                raise SystemExit("no auction data yet, run tools/ah.py first")
            house = row[0]
        self.house = house
        self.days = days
        self.now = {r[0]: r[1:] for r in self.ah.execute(
            "select id, coalesce(mkt, minp), qty, sold_per_day, n from prices where house = ? and bkey = ''",
            (house,))}
        self.avg = ep.history(self.ah, house, days) if days else {}
        self.vendor = {i: c for i, c, summary in self.ah.execute(
            "select id, buy_price_copper, source_summary from k.items where buy_price_copper > 0 and source_summary like '%Vendor:%'")
            if vendor_count(summary) >= min_vendors}
        self.items = {r[0]: r[1:] for r in self.ah.execute(
            "select id, name, required_level, sell_price_copper from k.items")}
        self.make = {}
        self.made = {}

    def can_make(self, professions):
        for profession, product, qty, reagents in self.ah.execute(
                "select profession, product, qty, reagents from recipes where product is not null"):
            if profession in professions and product not in self.make:
                self.make[product] = (qty or 1, json.loads(reagents))

    def craft_cost(self, i, seen=()):
        if i in self.made:
            return self.made[i]
        if i not in self.make or i in seen:
            return None
        qty, reagents = self.make[i]
        total = 0.0
        for j, n in reagents:
            c, _ = self.cost(j, seen + (i,))
            if c is None:
                return None
            total += c * n
        self.made[i] = total / qty
        return self.made[i]

    def price(self, i):
        if i in self.avg:
            return self.avg[i]
        row = self.now.get(i)
        return row[0] / 10000.0 if row and row[0] else None

    def cost(self, i, seen=()):
        options = []
        if self.vendor.get(i) is not None:
            options.append((self.vendor[i] / 10000.0, "vendor"))
        if self.price(i) is not None:
            options.append((self.price(i), "ah"))
        made = self.craft_cost(i, seen)
        if made is not None:
            options.append((made, "make"))
        return min(options) if options else (None, None)

    def sold(self, i):
        row = self.now.get(i)
        return row[2] if row else None

    def auctions(self, i):
        row = self.now.get(i)
        return row[3] if row else None

    def listed(self, i):
        row = self.now.get(i)
        return row[1] if row else 0

    def name(self, i):
        return (self.items.get(i) or (None,))[0] or f"item {i}"

    def vendor_sell(self, i):
        row = self.items.get(i)
        return (row[2] or 0) / 10000.0 if row else 0.0


def recipes(m, profession, reagent_ids=None):
    out = []
    for name, product, qty, reagents, skill, yellow, grey in m.ah.execute(
            "select name, product, qty, reagents, skill, yellow, grey from recipes where profession = ? and product is not null",
            (profession,)):
        reagents = json.loads(reagents)
        if reagent_ids and not any(r[0] in reagent_ids for r in reagents):
            continue
        cost, missing, parts = 0.0, [], []
        for i, n in reagents:
            c, where = m.cost(i)
            if c is None:
                missing.append(m.name(i))
                continue
            cost += c * n
            parts.append(f"{n}x {m.name(i)}" + {"vendor": " (vendor)", "make": " (make)"}.get(where, ""))
        sell = m.price(product)
        value = sell * qty * (1 - AH_CUT) if sell is not None else None
        profit = value - cost if value is not None and not missing else None
        fish = sum(n for i, n in reagents if reagent_ids and i in reagent_ids) or 1
        out.append({"name": name, "product": product, "skill": skill or 1, "yellow": yellow, "grey": grey,
                    "sell": sell, "qty": qty, "cost": cost, "profit": profit,
                    "per_fish": profit / fish if profit is not None else None,
                    "ratio": value / cost if value is not None and cost and not missing else None,
                    "auctions": m.auctions(product),
                    "sold": m.sold(product), "listed": m.listed(product), "req": (m.items.get(product) or (0, 0))[1],
                    "reagents": ", ".join(parts + [f"{x} (no price)" for x in missing])})
    return out


def link(text, i, width, tty):
    cell = f"{text[:width]:<{width}}"
    if tty:
        return f"\033]8;;{ep.ITEM_URL.format(id=i)}\033\\{cell}\033]8;;\033\\"
    return cell


def money(gold):
    c = round(abs(gold) * 10000)
    gg, s, cc = c // 10000, c // 100 % 100, c % 100
    text = f"{gg}g{s:02d}s" if gg else f"{s}s{cc:02d}c" if s else f"{cc}c"
    return ("-" if gold < 0 and c else "") + text


def g(x, w=8):
    return f"{money(x):>{w}}" if x is not None else f"{'':>{w}}"


def main():
    p = argparse.ArgumentParser(description="Auction house prices of fish and profit of profession recipes")
    p.add_argument("--profession", default="cooking")
    p.add_argument("--fish", action="store_true", help="list fish prices, and only recipes that use fish")
    p.add_argument("--days", type=int, default=7, help="median daily market value over this many days, 0 for the current listing")
    p.add_argument("--house", type=int)
    p.add_argument("--sort", choices=["profit", "per-fish", "skill", "sold", "ratio", "daily"], default="profit",
                   help="daily: profit times sold per day")
    p.add_argument("--make", default="", help="professions whose recipes may make reagents, comma separated,"
                   " besides --profession, e.g. mining for smelting")
    p.add_argument("--min-vendors", type=int, default=MIN_VENDORS,
                   help="count a vendor price only for items sold by at least this many vendors, fewer usually means limited stock")
    p.add_argument("--max-skill", type=int, help="hide recipes that need more skill than this")
    p.add_argument("--min-sold", type=float, default=0, help="hide products selling less than this many per day")
    p.add_argument("--limit", type=int, default=60)
    a = p.parse_args()
    m = Market(a.house, a.days, a.min_vendors)
    m.can_make({a.profession, *[x for x in a.make.split(",") if x]})
    tty = sys.stdout.isatty()
    basis = f"{a.days} day median market value" if a.days else "market value now"

    if a.fish:
        print(f"Fish, price each, {basis}. sold/day is TSM's region average for one house.")
        print(f"{'price':>8} {'vendor':>7} {'sold/d':>7} {'listed':>7}  item")
        rows = sorted(FISH, key=lambda i: -(m.price(i) or 0))
        for i in rows:
            sold = m.sold(i)
            print(f"{g(m.price(i))} {g(m.vendor_sell(i), 7)} {sold or 0:7.0f} {m.listed(i):7d}  {link(m.name(i), i, 40, tty)}"
                  + ("" if tty else f" {ep.ITEM_URL.format(id=i)}"))
        print()

    rows = [r for r in recipes(m, a.profession, set(FISH) if a.fish else None) if (r["sold"] or 0) >= a.min_sold
            and (a.max_skill is None or r["skill"] <= a.max_skill)]
    key = {"ratio": lambda r: -(r["ratio"] or 0),
           "daily": lambda r: -((r["profit"] or 0) / r["qty"] * min(r["sold"] or 0, r["qty"] * 20)),"profit": lambda r: -(r["profit"] if r["profit"] is not None else -1e9),
           "per-fish": lambda r: -(r["per_fish"] if r["per_fish"] is not None else -1e9),
           "skill": lambda r: r["skill"], "sold": lambda r: -(r["sold"] or 0)}[a.sort]
    rows.sort(key=key)
    print(f"{a.profession} recipes, per craft, {basis}, after the 5% auction house cut."
          f" Reagents at the cheapest of vendor, auction house and making them ({', '.join(sorted({a.profession, *a.make.split(',')} - {''}))})."
          f" sold/d is TSM's region average for one house, listed is units on the auction house now.")
    print(f"{'profit':>8} {'/fish' if a.fish else 'ratio':>7} {'sells':>8} {'cost':>8} {'sold/d':>7} {'listed':>6} {'skill':>9} {'req':>3}  "
          f"{'product':<30} reagents")
    for r in rows[:a.limit]:
        skill = f"{r['skill']}-{r['grey'] or ''}"
        per = g(r["per_fish"], 7) if a.fish else (f"{r['ratio']:7.2f}" if r["ratio"] else f"{'':>7}")
        qty = f" x{r['qty']:g}" if r["qty"] != 1 else ""
        print(f"{g(r['profit'])} {per} {g(r['sell'])} {g(r['cost'])} {r['sold'] or 0:7.0f} {r['listed'] or 0:6d} {skill:>9} {r['req'] or 0:3d}  "
              f"{link(r['name'] + qty, r['product'], 30, tty)} {r['reagents']}"
              + ("" if tty else f" {ep.ITEM_URL.format(id=r['product'])}"))
    print(f"house {m.house}. {ep.CREDIT}")


if __name__ == "__main__":
    main()
