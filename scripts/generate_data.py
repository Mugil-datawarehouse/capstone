#!/usr/bin/env python3
"""
Retail360 synthetic data generator (standard library only, deterministic).

Produces repeatable CSV batches for: customers, products, orders, order_items, promotions.

  Batch 1  : full history  2024-01-01 .. 2025-09-30  (initial load)
  Batch 2+ : one calendar month each, starting 2025-10 (incremental / refresh simulation)
             - new orders + order items, new customers, new promotions
             - status updates on a few recent orders (Completed -> Returned)
             - customer city / email / loyalty-score changes   (feeds snap_customers)
             - product price / category changes + refreshed stock  (feeds snap_products)

Usage:
    python scripts/generate_data.py                       # batches 1 and 2 -> data/
    python scripts/generate_data.py --batches 3 --seed 7  # batches 1..3
    python scripts/generate_data.py --batches 1           # initial load only

The same seed always reproduces the same files, so batch N is always consistent with batches 1..N-1.

Realism built in
  * customer activity ~ lognormal  -> small share of customers drives most revenue
  * monthly seasonality            -> Oct/Nov/Dec festive peak, plus ~1.5%/month growth
  * ~6.5% cancelled, ~4% returned orders
  * ~7 products below reorder level, ~6 products with unusually high demand
  * promotion windows boost category demand (visible uplift)
  * deliberate "dirty" values (case, whitespace, duplicates, blank cities, 'Canceled') so
    the STAGING layer has real cleaning work to do
"""
import argparse
import bisect
import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------
HISTORY_START = date(2024, 1, 1)
BATCH1_END = date(2025, 9, 30)
CUSTOMER_REG_START = date(2022, 1, 1)
N_CUSTOMERS = 2500
TARGET_BATCH1_ORDERS = 28000
CANCEL_RATE = 0.065
RETURN_RATE = 0.040
MONTHLY_GROWTH = 0.015

SEASONALITY = {1: 0.85, 2: 0.80, 3: 0.90, 4: 0.90, 5: 0.95, 6: 0.85,
               7: 0.90, 8: 1.00, 9: 1.00, 10: 1.50, 11: 1.70, 12: 1.35}

# category: (median price INR, price sigma, number of products, product nouns)
CATEGORIES = {
    "Electronics": (8000, 0.90, 20, ["Smartphone", "Bluetooth Speaker", "Wireless Earbuds", "Smart Watch",
                                     "Power Bank", "Tablet", "Gaming Mouse", "Mechanical Keyboard",
                                     "Webcam", "LED Monitor", "Soundbar", "Action Camera"]),
    "Fashion": (1500, 0.60, 18, ["Cotton T-Shirt", "Slim Fit Jeans", "Running Shoes", "Leather Wallet",
                                 "Hooded Sweatshirt", "Kurta", "Sneakers", "Backpack", "Sunglasses",
                                 "Formal Shirt", "Denim Jacket", "Analog Watch"]),
    "Home & Kitchen": (1800, 0.70, 18, ["Air Fryer", "Mixer Grinder", "Non-Stick Pan Set", "Bedsheet Set",
                                        "Vacuum Flask", "Dinner Set", "Electric Kettle", "Storage Containers",
                                        "Wall Clock", "Table Lamp", "Induction Cooktop", "Curtains"]),
    "Beauty": (600, 0.50, 16, ["Face Serum", "Moisturizer", "Sunscreen SPF50", "Lipstick", "Shampoo",
                               "Hair Oil", "Body Lotion", "Perfume", "Face Wash", "Beard Trimmer"]),
    "Sports": (2000, 0.60, 14, ["Yoga Mat", "Dumbbell Set", "Cricket Bat", "Football", "Badminton Racket",
                                "Resistance Bands", "Skipping Rope", "Gym Gloves", "Cycling Helmet",
                                "Water Bottle"]),
    "Books": (400, 0.40, 12, ["Fiction Novel", "Self-Help Guide", "Cookbook", "Biography", "Children Storybook",
                              "Coding Handbook", "History Anthology", "Poetry Collection", "Comic Series",
                              "Exam Prep Guide"]),
    "Grocery": (250, 0.50, 14, ["Basmati Rice 5kg", "Cold Pressed Oil 1L", "Masala Tea 500g", "Almonds 500g",
                                "Organic Honey", "Instant Coffee", "Oats 1kg", "Dark Chocolate Pack",
                                "Pasta Combo", "Mixed Nuts"]),
    "Toys": (800, 0.60, 10, ["Building Blocks", "Remote Control Car", "Board Game", "Plush Toy", "Puzzle 500pc",
                             "Art Craft Kit", "Doll House", "Science Kit"]),
}
BRANDS = ["Aurora", "Zenith", "Nova", "Urbanic", "Kiwi", "Veda", "Orbit", "Bharat", "Lumina", "Pioneer",
          "Saffron", "Altura", "Maple", "Indigo", "Crest"]

CITIES = [("Mumbai", 14), ("Delhi", 14), ("Bengaluru", 13), ("Hyderabad", 9), ("Chennai", 8), ("Kolkata", 7),
          ("Pune", 8), ("Ahmedabad", 6), ("Jaipur", 4), ("Kochi", 4), ("Lucknow", 4), ("Chandigarh", 3)]
FIRST = ["Aarav", "Vivaan", "Aditya", "Arjun", "Rohan", "Karan", "Rahul", "Siddharth", "Vikram", "Amit",
         "Ananya", "Diya", "Isha", "Kavya", "Meera", "Neha", "Priya", "Riya", "Sneha", "Tanvi",
         "Pooja", "Divya", "Nikhil", "Manish", "Suresh", "Anjali", "Deepak", "Swati", "Harish", "Lakshmi"]
LAST = ["Sharma", "Verma", "Iyer", "Nair", "Reddy", "Patel", "Gupta", "Singh", "Das", "Mehta",
        "Joshi", "Kulkarni", "Banerjee", "Chopra", "Menon", "Rao", "Kapoor", "Bose", "Shah", "Pillai"]
DOMAINS = ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "example.com"]

# id, name, category, discount %, start, end, demand lift (generator-only, not written to CSV)
PROMOS = [
    ("PROMO001", "Republic Day Electronics 2024", "Electronics", 15, "2024-01-20", "2024-01-28", 2.0),
    ("PROMO002", "Summer Fashion Fest", "Fashion", 20, "2024-04-15", "2024-04-30", 2.2),
    ("PROMO003", "Mothers Day Beauty", "Beauty", 15, "2024-05-05", "2024-05-12", 2.3),
    ("PROMO004", "Back To School Books", "Books", 10, "2024-06-10", "2024-06-24", 2.4),
    ("PROMO005", "Monsoon Home Sale", "Home & Kitchen", 20, "2024-07-15", "2024-07-31", 2.0),
    ("PROMO006", "Independence Day Electronics", "Electronics", 12, "2024-08-10", "2024-08-18", 1.9),
    ("PROMO007", "Diwali Electronics 2024", "Electronics", 25, "2024-10-20", "2024-11-03", 2.2),
    ("PROMO008", "Diwali Fashion 2024", "Fashion", 25, "2024-10-15", "2024-11-02", 2.3),
    ("PROMO009", "Black Friday Home 2024", "Home & Kitchen", 20, "2024-11-25", "2024-12-01", 2.1),
    ("PROMO010", "New Year Fitness", "Sports", 18, "2024-12-26", "2025-01-05", 2.4),
    ("PROMO011", "Republic Day Electronics 2025", "Electronics", 15, "2025-01-20", "2025-01-26", 2.0),
    ("PROMO012", "Valentine Beauty", "Beauty", 20, "2025-02-08", "2025-02-16", 2.3),
    ("PROMO013", "Holi Grocery Specials", "Grocery", 10, "2025-03-10", "2025-03-16", 2.0),
    ("PROMO014", "Summer Toys Carnival", "Toys", 20, "2025-05-20", "2025-06-05", 2.3),
    ("PROMO015", "Onam Home Sale", "Home & Kitchen", 15, "2025-08-28", "2025-09-10", 1.9),
    ("PROMO016", "Navratri Fashion 2025", "Fashion", 20, "2025-09-22", "2025-10-02", 2.2),
    ("PROMO017", "Diwali Electronics 2025", "Electronics", 25, "2025-10-10", "2025-10-25", 2.3),
    ("PROMO018", "Diwali Home 2025", "Home & Kitchen", 20, "2025-10-12", "2025-10-26", 2.1),
    ("PROMO019", "Black Friday Electronics 2025", "Electronics", 20, "2025-11-24", "2025-11-30", 2.0),
    ("PROMO020", "Winter Sports Sale", "Sports", 15, "2025-12-10", "2025-12-20", 2.0),
]

FIELDS = {
    "customers": ["customer_id", "customer_name", "email", "city", "registration_date", "loyalty_score"],
    "products": ["product_id", "product_name", "category", "price", "stock_quantity", "reorder_level"],
    "orders": ["order_id", "customer_id", "order_date", "status", "order_total"],
    "order_items": ["order_item_id", "order_id", "product_id", "quantity", "unit_price", "promotion_id"],
    "promotions": ["promotion_id", "promotion_name", "discount_pct", "applicable_category", "start_date", "end_date"],
}


def iso(d):
    return d.isoformat()


def price_style(x):
    """Retail-style price ending in 9 (e.g. 1499, 399)."""
    return max(49, int(round(x / 10.0)) * 10 - 1)


def month_add(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, 1)


def batch_window(batch_no):
    if batch_no == 1:
        return HISTORY_START, BATCH1_END
    start = month_add(date(2025, 10, 1), batch_no - 2)
    return start, month_add(start, 1) - timedelta(days=1)


# --------------------------------------------------------------------------------------
# World state
# --------------------------------------------------------------------------------------
class World:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.customers = []          # dicts, sorted by registration date
        self.products = []
        self.promos = [dict(promotion_id=p[0], promotion_name=p[1], applicable_category=p[2], discount_pct=p[3],
                            start_date=date.fromisoformat(p[4]), end_date=date.fromisoformat(p[5]), lift=p[6])
                       for p in PROMOS]
        self.orders = []
        self.order_by_id = {}
        self.items = []
        self.next_customer = 1
        self.next_order = 1
        self.next_item = 1
        self.base_rate = None
        self._pick_cache = {}

    # ---- customers ---------------------------------------------------------------
    def new_customer(self, reg_date):
        r = self.rng
        first, last = r.choice(FIRST), r.choice(LAST)
        cid = f"CUST{self.next_customer:05d}"
        email = f"{first}.{last}{self.next_customer}@{r.choice(DOMAINS)}".lower()
        city = r.choices([c for c, _ in CITIES], weights=[w for _, w in CITIES])[0]
        c = dict(customer_id=cid, customer_name=f"{first} {last}", email=email, city=city,
                 registration_date=reg_date, loyalty_score=r.randint(5, 35),
                 weight=r.lognormvariate(0, 1.3))
        self.next_customer += 1
        return c

    # ---- products ----------------------------------------------------------------
    def build_products(self):
        r = self.rng
        used, n = set(), 1
        for cat, (median, sigma, count, nouns) in CATEGORIES.items():
            for i in range(count):
                while True:
                    name = f"{r.choice(BRANDS)} {nouns[i % len(nouns)]}"
                    if name not in used:
                        used.add(name)
                        break
                    name = f"{name} Pro"
                    if name not in used:
                        used.add(name)
                        break
                self.products.append(dict(
                    product_id=f"PROD{n:03d}", product_name=name, category=cat,
                    price=price_style(r.lognormvariate(math.log(median), sigma)),
                    stock_quantity=0, reorder_level=0, pop=r.lognormvariate(0, 0.8)))
                n += 1
        for p in r.sample(self.products, 6):         # unusually high-selling products
            p["pop"] *= 4.0
            p["boosted"] = True

    # ---- orders ------------------------------------------------------------------
    def active_promos(self, d):
        return [p for p in self.promos if p["start_date"] <= d <= p["end_date"]]

    def day_weight(self, d):
        months = (d - HISTORY_START).days / 30.4
        w = SEASONALITY[d.month] * (1 + MONTHLY_GROWTH * months)
        if d.weekday() >= 5:
            w *= 1.15
        return w * (1 + 0.10 * len(self.active_promos(d)))

    def _picker(self, d):
        key = tuple(sorted(p["promotion_id"] for p in self.active_promos(d)))
        if key not in self._pick_cache:
            lifts = {p["applicable_category"]: p["lift"] for p in self.active_promos(d)}
            cum, total = [], 0.0
            for prod in self.products:
                total += prod["pop"] * lifts.get(prod["category"], 1.0)
                cum.append(total)
            self._pick_cache[key] = cum
        return self._pick_cache[key]

    def generate_orders(self, start, end):
        r = self.rng
        days = [start + timedelta(n) for n in range((end - start).days + 1)]
        if self.base_rate is None:
            self.base_rate = TARGET_BATCH1_ORDERS / sum(self.day_weight(d) for d in days)
        regs = [c["registration_date"] for c in self.customers]
        cum_w, t = [], 0.0
        for c in self.customers:
            t += c["weight"]
            cum_w.append(t)
        new_orders, new_items = [], []
        for d in days:
            mu = self.base_rate * self.day_weight(d)
            n_orders = max(0, int(round(r.gauss(mu, math.sqrt(mu)))))
            k_active = bisect.bisect_right(regs, d)
            promos_today = self.active_promos(d)
            cum_p = self._picker(d)
            for _ in range(n_orders):
                ci = min(bisect.bisect_right(cum_w, r.random() * cum_w[k_active - 1]), k_active - 1)
                cust = self.customers[ci]
                n_lines = r.choices([1, 2, 3, 4, 5], weights=[38, 28, 17, 10, 7])[0]
                chosen = []
                for _t in range(n_lines * 3):
                    pi = min(bisect.bisect_right(cum_p, r.random() * cum_p[-1]), len(cum_p) - 1)
                    if pi not in chosen:
                        chosen.append(pi)
                    if len(chosen) == n_lines:
                        break
                oid = f"ORD{self.next_order:07d}"
                self.next_order += 1
                total = 0.0
                for pi in chosen:
                    prod = self.products[pi]
                    qty = (r.choices([1, 2, 3, 4, 5, 6], weights=[45, 25, 15, 8, 5, 2])[0] if prod["price"] < 600
                           else r.choices([1, 2, 3, 4], weights=[78, 15, 5, 2])[0])
                    promo = next((p for p in promos_today if p["applicable_category"] == prod["category"]), None)
                    promo_id, disc = None, 0
                    if promo and r.random() < 0.85:
                        promo_id, disc = promo["promotion_id"], promo["discount_pct"]
                    total += round(qty * prod["price"] * (1 - disc / 100.0), 2)
                    new_items.append(dict(order_item_id=f"ITM{self.next_item:08d}", order_id=oid,
                                          product_id=prod["product_id"], quantity=qty,
                                          unit_price=prod["price"], promotion_id=promo_id))
                    self.next_item += 1
                roll = r.random()
                status = ("Cancelled" if roll < CANCEL_RATE
                          else "Returned" if roll < CANCEL_RATE + RETURN_RATE else "Completed")
                order = dict(order_id=oid, customer_id=cust["customer_id"], order_date=d, status=status,
                             order_total=round(total, 2))
                new_orders.append(order)
                self.order_by_id[oid] = order
        self.orders.extend(new_orders)
        self.items.extend(new_items)
        return new_orders, new_items

    # ---- inventory ---------------------------------------------------------------
    def refresh_inventory(self, as_of, first_batch):
        r = self.rng
        by_prod_30, by_prod_90 = {}, {}
        for it in self.items:
            o = self.order_by_id[it["order_id"]]
            if o["status"] == "Cancelled":
                continue
            age = (as_of - o["order_date"]).days
            if age < 30:
                by_prod_30[it["product_id"]] = by_prod_30.get(it["product_id"], 0) + it["quantity"]
            if age < 90:
                by_prod_90[it["product_id"]] = by_prod_90.get(it["product_id"], 0) + it["quantity"]
        for p in self.products:
            u30, u90 = by_prod_30.get(p["product_id"], 0), by_prod_90.get(p["product_id"], 0)
            if first_batch:
                p["reorder_level"] = max(5, int(round(u90 / 3.0 * 0.6)))
            cover_days = r.uniform(30, 100)
            p["stock_quantity"] = max(p["reorder_level"] + 5, int(round(u30 * cover_days / 30.0)))
        boosted = [p for p in self.products if p.get("boosted")]
        others = [p for p in self.products if not p.get("boosted")]
        low = r.sample(boosted, 2) + r.sample(others, 5)      # a few products below reorder level
        for p in low:
            p["stock_quantity"] = r.randint(0, p["reorder_level"] - 1)

    def assign_loyalty_scores(self):
        r = self.rng
        spend = {c["customer_id"]: 0.0 for c in self.customers}
        for o in self.orders:
            if o["status"] == "Completed":
                spend[o["customer_id"]] += o["order_total"]
        ranked = sorted(self.customers, key=lambda c: (spend[c["customer_id"]], r.random()))
        n = len(ranked) - 1
        for i, c in enumerate(ranked):
            c["loyalty_score"] = min(100, max(0, int(round(100.0 * i / n + r.gauss(0, 5)))))


# --------------------------------------------------------------------------------------
# Writers (with deliberate dirty data)
# --------------------------------------------------------------------------------------
def write_csv(path, entity, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS[entity], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"  wrote {path}  ({len(rows):,} rows)")


def dirty_status(r, s):
    x = r.random()
    if x < 0.03:
        return s.lower()
    if x < 0.05:
        return s.upper()
    if x < 0.06:
        return f" {s} "
    if s == "Cancelled" and x < 0.25:
        return "Canceled"
    return s


def add_duplicates(r, rows, pct):
    dups = [dict(row) for row in r.sample(rows, int(len(rows) * pct))] if rows else []
    return rows + dups


def customer_rows(r, customers, blank_cities=True):
    rows = []
    for c in customers:
        name, email, city = c["customer_name"], c["email"], c["city"]
        x = r.random()
        if x < 0.015:
            name = name.upper()
        elif x < 0.025:
            name = f"  {name} "
        if r.random() < 0.02:
            email = email.upper()
        elif r.random() < 0.01:
            email = f" {email}"
        if blank_cities and r.random() < 0.02:
            city = ""
        rows.append(dict(customer_id=c["customer_id"], customer_name=name, email=email, city=city,
                         registration_date=iso(c["registration_date"]), loyalty_score=c["loyalty_score"]))
    return add_duplicates(r, rows, 0.01)


def product_rows(r, products):
    rows = []
    for p in products:
        cat = p["category"]
        x = r.random()
        if x < 0.02:
            cat = cat.lower()
        elif x < 0.04:
            cat = f"{cat} "
        rows.append(dict(product_id=p["product_id"], product_name=p["product_name"], category=cat,
                         price=f"{p['price']:.2f}", stock_quantity=p["stock_quantity"],
                         reorder_level=p["reorder_level"]))
    return rows


def order_rows(r, orders):
    rows = [dict(order_id=o["order_id"], customer_id=o["customer_id"], order_date=iso(o["order_date"]),
                 status=dirty_status(r, o["status"]), order_total=f"{o['order_total']:.2f}") for o in orders]
    return add_duplicates(r, rows, 0.003)


def item_rows(r, items):
    rows = [dict(order_item_id=i["order_item_id"], order_id=i["order_id"], product_id=i["product_id"],
                 quantity=i["quantity"], unit_price=f"{i['unit_price']:.2f}", promotion_id=i["promotion_id"] or "")
            for i in items]
    return add_duplicates(r, rows, 0.002)


def promo_rows(promos):
    return [dict(promotion_id=p["promotion_id"], promotion_name=p["promotion_name"],
                 discount_pct=p["discount_pct"], applicable_category=p["applicable_category"],
                 start_date=iso(p["start_date"]), end_date=iso(p["end_date"])) for p in promos]


# --------------------------------------------------------------------------------------
# Batches
# --------------------------------------------------------------------------------------
def build_batch1(w, out):
    r = w.rng
    start, end = batch_window(1)
    w.build_products()
    span = (end - CUSTOMER_REG_START).days
    regs = sorted(CUSTOMER_REG_START + timedelta(r.randint(0, span)) for _ in range(N_CUSTOMERS))
    w.customers = [w.new_customer(d) for d in regs]
    w.generate_orders(start, end)
    w.assign_loyalty_scores()
    w.refresh_inventory(end, first_batch=True)
    promos = [p for p in w.promos if start <= p["start_date"] <= end]
    d = out / "batch_001"
    write_csv(d / "customers_batch_001.csv", "customers", customer_rows(r, w.customers))
    write_csv(d / "products_batch_001.csv", "products", product_rows(r, w.products))
    write_csv(d / "orders_batch_001.csv", "orders", order_rows(r, w.orders))
    write_csv(d / "order_items_batch_001.csv", "order_items", item_rows(r, w.items))
    write_csv(d / "promotions_batch_001.csv", "promotions", promo_rows(promos))


def build_incremental(w, batch_no, out):
    r = w.rng
    start, end = batch_window(batch_no)
    tag = f"{batch_no:03d}"

    # 1. new customers (registered during the batch window)
    n_new = int(len(w.customers) * 0.035)
    new_regs = sorted(start + timedelta(r.randint(0, (end - start).days)) for _ in range(n_new))
    new_customers = [w.new_customer(d) for d in new_regs]
    existing = list(w.customers)
    w.customers.extend(new_customers)

    # 2. attribute changes on existing customers (SCD type 2 candidates)
    moved = r.sample(existing, 15)
    for c in moved:
        c["city"] = r.choice([x for x, _ in CITIES if x != c["city"]])
    for c in r.sample(existing, 8):
        local = c["email"].split("@")[0]
        c["email"] = f"{local}.work@{r.choice(DOMAINS)}"
    loyalty_changed = r.sample(existing, 60)
    for c in loyalty_changed:
        delta = r.choice([-1, 1]) * r.randint(8, 20)
        c["loyalty_score"] = min(100, max(0, c["loyalty_score"] + delta))
    changed_ids = {c["customer_id"] for c in moved + loyalty_changed}
    changed_ids |= {c["customer_id"] for c in existing if c["email"].count(".work@")}
    changed = [c for c in existing if c["customer_id"] in changed_ids]

    # 3. product price / category changes
    for p in r.sample(w.products, 12):
        p["price"] = price_style(p["price"] * r.uniform(0.88, 1.15))
    for p in r.sample([p for p in w.products if p["category"] == "Beauty"], 2):
        p["category"] = "Grocery"                       # re-classified: personal care -> essentials

    # 4. status updates on a few recent completed orders
    recent = [o for o in w.orders if o["status"] == "Completed" and (start - o["order_date"]).days <= 21]
    updated = r.sample(recent, min(20, len(recent)))
    for o in updated:
        o["status"] = "Returned"

    # 5. new orders for the month
    w._pick_cache.clear()
    new_orders, new_items = w.generate_orders(start, end)
    w.refresh_inventory(end, first_batch=False)
    promos = [p for p in w.promos if start <= p["start_date"] <= end]

    d = out / f"batch_{tag}"
    write_csv(d / f"customers_batch_{tag}.csv", "customers",
              customer_rows(r, changed + new_customers, blank_cities=False))
    write_csv(d / f"products_batch_{tag}.csv", "products", product_rows(r, w.products))
    write_csv(d / f"orders_batch_{tag}.csv", "orders", order_rows(r, updated + new_orders))
    write_csv(d / f"order_items_batch_{tag}.csv", "order_items", item_rows(r, new_items))
    write_csv(d / f"promotions_batch_{tag}.csv", "promotions", promo_rows(promos))


def main():
    ap = argparse.ArgumentParser(description="Generate Retail360 synthetic CSV batches")
    ap.add_argument("--batches", type=int, default=2, help="number of batches to generate (default 2)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data"))
    a = ap.parse_args()
    out = Path(a.out)
    w = World(a.seed)
    for b in range(1, a.batches + 1):
        print(f"Batch {b}: {batch_window(b)[0]} .. {batch_window(b)[1]}")
        build_batch1(w, out) if b == 1 else build_incremental(w, b, out)


if __name__ == "__main__":
    main()
