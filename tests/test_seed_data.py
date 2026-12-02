"""Tests for schema, deterministic seed data, and revenue calculation rules."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from backend.database.seed_data import seed_database


def test_seed_is_idempotent_and_meets_counts(tmp_path: Path) -> None:
    db_path = tmp_path / "retail_test.db"
    first = seed_database(db_path)
    second = seed_database(db_path)

    assert first == second
    assert first["customers"] == 50
    assert first["products"] == 30
    assert first["orders"] == 200
    assert first["order_items"] > 200


def test_seed_covers_six_months_low_stock_and_cancelled_orders(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, _ = seeded_db_dir
    conn = sqlite3.connect(str(db_path))
    try:
        min_d, max_d = conn.execute("SELECT MIN(order_date), MAX(order_date) FROM orders;").fetchone()
        assert min_d == "2026-04-01"
        assert max_d >= "2026-10-01"

        low_stock_count = conn.execute(
            "SELECT COUNT(*) FROM products WHERE stock_quantity < 10;"
        ).fetchone()[0]
        assert low_stock_count > 0

        cancelled_count = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE status = 'cancelled';"
        ).fetchone()[0]
        assert cancelled_count > 0

        completed_rev, all_rev = conn.execute(
            """
            SELECT
                SUM(CASE WHEN o.status = 'completed' THEN oi.quantity * oi.unit_price ELSE 0 END),
                SUM(oi.quantity * oi.unit_price)
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id;
            """
        ).fetchone()
        assert completed_rev > 0
        assert all_rev > completed_rev
    finally:
        conn.close()

