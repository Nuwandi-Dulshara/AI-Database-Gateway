"""Idempotent deterministic seed script for the retail SQLite database."""

from __future__ import annotations

import argparse
import os
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

FIRST_NAMES = [
    "Alice", "Bob", "Carol", "David", "Emma", "Frank", "Grace", "Henry",
    "Iris", "Jack", "Kate", "Liam", "Maya", "Noah", "Olivia", "Paul",
    "Quinn", "Ruby", "Sam", "Tara", "Uma", "Victor", "Wendy", "Xander",
    "Yara", "Zane",
]

LAST_NAMES = [
    "Anderson", "Brooks", "Chen", "Davis", "Evans", "Foster", "Garcia",
    "Harris", "Irwin", "Johnson", "Kim", "Lopez", "Miller", "Nguyen",
    "Patel", "Reed", "Smith", "Taylor", "Vargas", "Walker",
]

COUNTRIES = [
    "United States", "Canada", "United Kingdom", "Germany",
    "Australia", "Japan", "France", "Netherlands",
]

PRODUCTS_CATALOG = [
    # Electronics (8)
    ("Wireless Ergonomic Mouse", "Electronics", 3499, 45),
    ("Mechanical Keyboard TKL", "Electronics", 8999, 28),
    ("USB-C Multiport Hub", "Electronics", 4999, 6),
    ("27-Inch 4K Monitor", "Electronics", 32999, 14),
    ("Noise-Cancelling Headphones", "Electronics", 14999, 4),
    ("1080p Streaming Webcam", "Electronics", 5999, 33),
    ("Portable SSD 1TB", "Electronics", 10999, 19),
    ("Smart Desk Lamp", "Electronics", 4299, 3),
    # Office Supplies (6)
    ("A4 Premium Notebook 3-Pack", "Office Supplies", 1499, 120),
    ("Gel Pen Set 12-Pack", "Office Supplies", 999, 95),
    ("Aluminum Laptop Stand", "Office Supplies", 3999, 7),
    ("Desk Organizer Tray", "Office Supplies", 2299, 54),
    ("Whiteboard Marker Kit", "Office Supplies", 1299, 80),
    ("Ergonomic Wrist Rest", "Office Supplies", 1899, 38),
    # Home & Kitchen (6)
    ("Insulated Coffee Tumbler", "Home & Kitchen", 2499, 64),
    ("Electric Pour-Over Kettle", "Home & Kitchen", 6999, 5),
    ("Ceramic Mug Set", "Home & Kitchen", 2999, 41),
    ("Bamboo Cutting Board", "Home & Kitchen", 1999, 50),
    ("Stainless French Press", "Home & Kitchen", 3499, 22),
    ("Digital Kitchen Scale", "Home & Kitchen", 2199, 8),
    # Apparel (5)
    ("Cotton Crewneck T-Shirt", "Apparel", 1999, 75),
    ("Fleece Zip Hoodie", "Apparel", 4999, 31),
    ("Canvas Tote Bag", "Apparel", 1599, 9),
    ("Merino Wool Socks 3-Pack", "Apparel", 2499, 60),
    ("Lightweight Rain Jacket", "Apparel", 7999, 17),
    # Fitness & Outdoors (5)
    ("Non-Slip Yoga Mat", "Fitness & Outdoors", 3299, 29),
    ("Stainless Water Bottle 32oz", "Fitness & Outdoors", 2799, 44),
    ("Resistance Bands Set", "Fitness & Outdoors", 1899, 2),
    ("Insulated Daypack 20L", "Fitness & Outdoors", 6499, 16),
    ("Jump Rope Speed Cable", "Fitness & Outdoors", 1499, 52),
]


def seed_database(db_path: str | Path, schema_path: str | Path | None = None) -> dict[str, int]:
    """Create and deterministically seed the retail SQLite database.

    The operation is idempotent: existing data in the target tables is replaced
    so repeated runs yield the exact same dataset.
    """
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    if schema_path is None:
        schema_path = Path(__file__).resolve().parent / "schema.sql"
    schema_sql = Path(schema_path).read_text(encoding="utf-8")

    rng = random.Random(20260401)
    base_date = date(2026, 4, 1)  # 7+ months up to 2026-11-15

    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(schema_sql)

        with conn:
            conn.execute("DELETE FROM order_items;")
            conn.execute("DELETE FROM orders;")
            conn.execute("DELETE FROM products;")
            conn.execute("DELETE FROM customers;")

            # 50 deterministic customers
            customers = []
            for cid in range(1, 51):
                first = FIRST_NAMES[(cid - 1) % len(FIRST_NAMES)]
                last = LAST_NAMES[((cid - 1) * 3 + (cid - 1) // len(FIRST_NAMES)) % len(LAST_NAMES)]
                country = COUNTRIES[(cid - 1) % len(COUNTRIES)]
                created_at = (base_date - timedelta(days=rng.randint(10, 180))).isoformat()
                customers.append((cid, f"{first} {last}", country, created_at))

            conn.executemany(
                "INSERT INTO customers (customer_id, name, country, created_at) VALUES (?, ?, ?, ?);",
                customers,
            )

            # 30 deterministic products (includes low-stock items < 10)
            products = [
                (pid, name, category, price, stock)
                for pid, (name, category, price, stock) in enumerate(PRODUCTS_CATALOG, start=1)
            ]
            conn.executemany(
                "INSERT INTO products (product_id, product_name, category, price, stock_quantity) VALUES (?, ?, ?, ?, ?);",
                products,
            )

            # 200 deterministic orders spanning ~7.5 months (2026-04-01 to 2026-11-15)
            # ~78% completed, ~10% pending, ~12% cancelled
            orders = []
            order_items = []
            item_id = 1
            for oid in range(1, 201):
                customer_id = rng.randint(1, 50)
                day_offset = int((oid - 1) * 228 / 199)
                order_date = (base_date + timedelta(days=day_offset)).isoformat()
                roll = rng.random()
                if roll < 0.78:
                    status = "completed"
                elif roll < 0.88:
                    status = "pending"
                else:
                    status = "cancelled"
                orders.append((oid, customer_id, order_date, status))

                num_items = rng.randint(1, 4)
                chosen_products = rng.sample(range(1, 31), k=num_items)
                for pid in chosen_products:
                    qty = rng.randint(1, 5)
                    unit_price = PRODUCTS_CATALOG[pid - 1][2]
                    order_items.append((item_id, oid, pid, qty, unit_price))
                    item_id += 1

            conn.executemany(
                "INSERT INTO orders (order_id, customer_id, order_date, status) VALUES (?, ?, ?, ?);",
                orders,
            )
            conn.executemany(
                "INSERT INTO order_items (item_id, order_id, product_id, quantity, unit_price) VALUES (?, ?, ?, ?, ?);",
                order_items,
            )

        return {
            "customers": len(customers),
            "products": len(products),
            "orders": len(orders),
            "order_items": len(order_items),
        }
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the retail SQLite database.")
    parser.add_argument(
        "--db-path",
        default=os.environ.get("DATABASE_PATH", "./data/retail.db"),
        help="Path to the SQLite database file.",
    )
    args = parser.parse_args()
    counts = seed_database(args.db_path)
    print(f"Seeded {args.db_path}: {counts}")


if __name__ == "__main__":
    main()

