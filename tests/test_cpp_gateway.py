"""Tests for the C++ pybind11 db_gateway module."""

from __future__ import annotations

from pathlib import Path

import pytest

db_gateway = pytest.importorskip("db_gateway")


def test_list_tables_and_get_schema(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, approved_dir = seeded_db_dir
    gw = db_gateway.DatabaseGateway(str(db_path), str(approved_dir), 5000)

    tables = gw.list_tables()
    assert tables == ["customers", "order_items", "orders", "products"]

    schema = gw.get_schema("orders")
    col_names = [c["name"] for c in schema]
    assert col_names == ["order_id", "customer_id", "order_date", "status"]
    pk_cols = [c["name"] for c in schema if c["primary_key"]]
    assert pk_cols == ["order_id"]
    fk_cols = [c for c in schema if c["name"] == "customer_id"]
    assert fk_cols[0]["fk_table"] == "customers"


def test_execute_query_types_null_and_params(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, approved_dir = seeded_db_dir
    gw = db_gateway.DatabaseGateway(str(db_path), str(approved_dir), 5000)

    res = gw.execute_query(
        "SELECT NULL AS n, 42 AS i, 3.5 AS f, :label AS s;",
        params={"label": "hello"},
    )
    assert res["columns"] == ["n", "i", "f", "s"]
    assert res["rows"] == [[None, 42, 3.5, "hello"]]
    assert res["truncated"] is False
    assert res["elapsed_ms"] >= 0.0

    pos = gw.execute_query(
        "SELECT product_id, product_name FROM products WHERE product_id = ?;",
        params=[1],
    )
    assert len(pos["rows"]) == 1
    assert pos["rows"][0][0] == 1


def test_row_cap_and_truncation(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, approved_dir = seeded_db_dir
    gw = db_gateway.DatabaseGateway(str(db_path), str(approved_dir), 5000)

    res = gw.execute_query("SELECT * FROM order_items;", max_rows=5)
    assert len(res["rows"]) == 5
    assert res["truncated"] is True


@pytest.mark.parametrize(
    "unsafe_sql",
    [
        "INSERT INTO customers (customer_id, name, country, created_at) VALUES (999, 'X', 'US', '2026-01-01');",
        "UPDATE products SET price = 0 WHERE product_id = 1;",
        "DELETE FROM orders WHERE order_id = 1;",
        "DROP TABLE customers;",
        "ATTACH DATABASE ':memory:' AS mem;",
        "PRAGMA writable_schema = ON;",
        "SELECT 1; SELECT 2;",
        "SELECT name FROM sqlite_master;",
        "SELECT load_extension('evil');",
    ],
)
def test_unsafe_sql_is_rejected(seeded_db_dir: tuple[Path, Path], unsafe_sql: str) -> None:
    db_path, approved_dir = seeded_db_dir
    gw = db_gateway.DatabaseGateway(str(db_path), str(approved_dir), 5000)

    with pytest.raises(Exception):
        gw.execute_query(unsafe_sql)


def test_deadline_enforcement(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, approved_dir = seeded_db_dir
    gw = db_gateway.DatabaseGateway(str(db_path), str(approved_dir), 50)

    heavy_sql = """
        SELECT COUNT(*)
        FROM order_items a
        CROSS JOIN order_items b
        CROSS JOIN order_items c;
    """
    with pytest.raises(RuntimeError, match="deadline"):
        gw.execute_query(heavy_sql)


def test_rejects_path_outside_approved_dir(seeded_db_dir: tuple[Path, Path], tmp_path: Path) -> None:
    db_path, _ = seeded_db_dir
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    with pytest.raises(RuntimeError, match="outside"):
        db_gateway.DatabaseGateway(str(db_path), str(other_dir), 5000)

