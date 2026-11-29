"""Tests verifying DatabaseService, ReportService, LoggingService, and CSV/SQLite imports."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

pytest.importorskip("db_gateway")

from backend.database_service import DatabaseService
from backend.logging_service import LoggingService, redact_sensitive
from backend.report_service import ReportService


def test_dashboard_and_analytics_match_direct_sql(seeded_db_dir: tuple[Path, Path], tmp_path: Path) -> None:
    db_path, approved_dir = seeded_db_dir
    logger = LoggingService(
        state_db_path=str(tmp_path / "state.db"),
        log_file_path=str(tmp_path / "gw.log"),
    )
    svc = DatabaseService(db_path=str(db_path), approved_dir=str(approved_dir), logger=logger)

    summary = svc.get_dashboard_summary(low_stock_threshold=10)
    conn = sqlite3.connect(str(db_path))
    try:
        expected_cents = conn.execute(
            """
            SELECT SUM(oi.quantity * oi.unit_price)
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            WHERE o.status = 'completed';
            """
        ).fetchone()[0]
    finally:
        conn.close()

    assert summary["revenue_cents"] == expected_cents
    assert summary["revenue_usd"] == round(expected_cents / 100.0, 2)
    assert summary["customer_count"] == 50
    assert summary["product_count"] == 30
    assert summary["total_orders"] == 200

    reports = ReportService(svc)
    sales_rep = reports.generate_report("sales", start_date="2026-04-01", end_date="2026-11-30")
    assert sales_rep["summary"]["revenue_cents"] == expected_cents


def test_csv_import_creates_separate_db_and_logs_redact(
    seeded_db_dir: tuple[Path, Path], tmp_path: Path
) -> None:
    db_path, approved_dir = seeded_db_dir
    logger = LoggingService(
        state_db_path=str(tmp_path / "state.db"),
        log_file_path=str(tmp_path / "gw.log"),
    )
    svc = DatabaseService(db_path=str(db_path), approved_dir=str(approved_dir), logger=logger)

    csv_data = b"item,qty,unit_cost\nWidget,3,12.50\nGadget,1,99.95\n"
    imported = svc.import_csv_as_database(csv_data, table_name="widgets", db_label="test_csv")
    assert imported["row_count"] == 2
    assert (approved_dir / imported["filename"]).is_file()

    svc.set_active_database(imported["filename"])
    assert svc.is_retail_schema() is False
    with pytest.raises(ValueError, match="retail schema"):
        svc.get_total_revenue()

    assert "[REDACTED]" in redact_sensitive("password=supersecret token=abc123")
    assert "[REDACTED_EMAIL]" in redact_sensitive("user@example.com")

