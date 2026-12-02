#!/usr/bin/env python3
"""
Retail360 pre-load data profiler (standard library only).

Reports per file: row count, null/blank counts, exact-duplicate rows, duplicate primary keys,
numeric ranges. Then checks the business-realism targets on a batch:
  - revenue concentration (top 20% of customers' share of completed revenue)
  - monthly seasonality
  - cancelled / returned order rates
  - products below reorder level, high-selling products
  - promotion lift (avg daily units in window vs the 28 days before it, applicable category)

Usage:  python scripts/profile_data.py [--batch 1]
"""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

PK = {"customers": "customer_id", "products": "product_id", "orders": "order_id",
      "order_items": "order_item_id", "promotions": "promotion_id"}
NUMERIC = {"customers": ["loyalty_score"], "products": ["price", "stock_quantity", "reorder_level"],
           "orders": ["order_total"], "order_items": ["quantity", "unit_price"], "promotions": ["discount_pct"]}


def load(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def pct(a, b):
    return f"{100.0 * a / b:5.1f}%" if b else "n/a"


def profile_file(entity, rows):
    print(f"\n== {entity}: {len(rows):,} rows")
    cols = list(rows[0].keys())
    for c in cols:
        nulls = sum(1 for r in rows if (r[c] or "").strip() == "")
        if nulls:
            print(f"   nulls  {c:<20} {nulls:>6}  ({pct(nulls, len(rows)).strip()})")
    exact = len(rows) - len({tuple(r.values()) for r in rows})
    keys = Counter(r[PK[entity]] for r in rows)
    pk_dups = sum(v - 1 for v in keys.values() if v > 1)
    print(f"   exact duplicate rows: {exact}   duplicate primary keys ({PK[entity]}): {pk_dups}")
    for c in NUMERIC[entity]:
        vals = [float(r[c]) for r in rows if (r[c] or "").strip()]
        print(f"   range  {c:<20} min={min(vals):,.2f}  max={max(vals):,.2f}  avg={sum(vals) / len(vals):,.2f}")
    if entity == "orders":
        print("   status values:", dict(Counter(r["status"] for r in rows)))


def business_checks(d, tag):
    orders = {r["order_id"]: r for r in load(d / f"orders_batch_{tag}.csv")}
    items = list({r["order_item_id"]: r for r in load(d / f"order_items_batch_{tag}.csv")}.values())
    products = {r["product_id"]: r for r in load(d / f"products_batch_{tag}.csv")}
    promos = load(d / f"promotions_batch_{tag}.csv")
    custs = load(d / f"customers_batch_{tag}.csv")

    def norm(s):
        s = s.strip().lower()
        return "cancelled" if s in ("canceled", "cancelled") else s

    print("\n== Business realism checks")
    st = Counter(norm(o["status"]) for o in orders.values())
    n = len(orders)
    print(f"   cancelled {pct(st['cancelled'], n)}   returned {pct(st['returned'], n)}   "
          f"completed {pct(st['completed'], n)}")

    spend = defaultdict(float)
    for o in orders.values():
        if norm(o["status"]) == "completed":
            spend[o["customer_id"]] += float(o["order_total"])
    ranked = sorted(spend.values(), reverse=True)
    top20 = ranked[:max(1, len(ranked) // 5)]
    top1 = ranked[:max(1, len(ranked) // 100)]
    print(f"   revenue concentration: top 20% customers = {pct(sum(top20), sum(ranked)).strip()}, "
          f"top 1% = {pct(sum(top1), sum(ranked)).strip()}  ({len(ranked):,} buying customers)")

    month = Counter(o["order_date"][:7] for o in orders.values())
    print("   orders per month:")
    for m in sorted(month):
        print(f"      {m}  {month[m]:>5}  {'#' * (month[m] // 100)}")

    units = Counter()
    for it in items:
        o = orders.get(it["order_id"])
        if o and norm(o["status"]) != "cancelled":
            units[it["product_id"]] += int(it["quantity"])
    avg_u = sum(units.values()) / len(products)
    hot = [(p, u) for p, u in units.most_common(10) if u > 3 * avg_u]
    print(f"   high-selling products (>3x avg units {avg_u:,.0f}): " + ", ".join(f"{p}={u:,}" for p, u in hot))
    low = [p for p in products.values() if int(p["stock_quantity"]) < int(p["reorder_level"])]
    print(f"   products below reorder level: {len(low)}  -> " + ", ".join(p["product_id"] for p in low))

    print("   promotion lift (avg daily units, applicable category, in-window vs prior 28 days):")
    cat_day = defaultdict(int)
    for it in items:
        o = orders.get(it["order_id"])
        if o and norm(o["status"]) != "cancelled":
            cat_day[(products[it["product_id"]]["category"].strip().title(), o["order_date"])] += int(it["quantity"])
    all_days = sorted({o["order_date"] for o in orders.values()})
    d0, d1 = date.fromisoformat(all_days[0]), date.fromisoformat(all_days[-1])
    for p in promos:
        cat = p["applicable_category"].strip().title()
        s, e = date.fromisoformat(p["start_date"]), date.fromisoformat(p["end_date"])
        if s - timedelta(28) < d0 or e > d1:
            continue
        inn = out = n_in = n_out = 0
        day = s - timedelta(28)
        while day <= e:
            u = cat_day.get((cat, day.isoformat()), 0)
            if day >= s:
                inn += u
                n_in += 1
            else:
                out += u
                n_out += 1
            day += timedelta(1)
        if out:
            lift = (inn / n_in) / (out / n_out) - 1
            print(f"      {p['promotion_id']} {cat:<15} {p['discount_pct']:>3}% off  uplift: {lift:+.0%}")
    print(f"   customers in file: {len(custs):,}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--data", default=str(Path(__file__).resolve().parents[1] / "data"))
    a = ap.parse_args()
    tag = f"{a.batch:03d}"
    d = Path(a.data) / f"batch_{tag}"
    print(f"Profiling {d}")
    for entity in PK:
        profile_file(entity, load(d / f"{entity}_batch_{tag}.csv"))
    business_checks(d, tag)


if __name__ == "__main__":
    main()
