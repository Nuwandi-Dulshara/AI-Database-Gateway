"""Database service wrapping the C++ pybind11 db_gateway module."""

from __future__ import annotations

import csv
import io
import os
import re
import sqlite3
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from backend.logging_service import LoggingService

try:
    import db_gateway
except ImportError as exc:  # pragma: no cover - surfaced clearly when native module isn't built
    db_gateway = None
    _DB_GATEWAY_IMPORT_ERROR = str(exc)
else:
    _DB_GATEWAY_IMPORT_ERROR = ""

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_RETAIL_TABLES = {"customers", "products", "orders", "order_items"}
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


def validate_iso_date(value: str | None, field_name: str = "date") -> str | None:
    """Validate an optional ISO YYYY-MM-DD date string."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        raise ValueError(f"Invalid {field_name}: '{value}'. Expected YYYY-MM-DD.")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: '{value}'. {exc}") from exc
    return value


def validate_date_range(
    start_date: str | None, end_date: str | None
) -> tuple[str | None, str | None]:
    """Validate optional start and end ISO dates and ensure start <= end."""
    start = validate_iso_date(start_date, "start_date")
    end = validate_iso_date(end_date, "end_date")
    if start and end and start > end:
        raise ValueError(f"start_date ({start}) cannot be after end_date ({end}).")
    return start, end


def validate_positive_int(value: int, field_name: str, minimum: int = 1, maximum: int = 1000) -> int:
    """Validate an integer within [minimum, maximum]."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer.")
    if value < minimum or value > maximum:
        raise ValueError(f"{field_name} must be between {minimum} and {maximum}.")
    return value


def _rows_to_dicts(result: dict[str, Any]) -> list[dict[str, Any]]:
    cols = result.get("columns", [])
    return [dict(zip(cols, row)) for row in result.get("rows", [])]


class DatabaseService:
    """High-level read-only database service backed by the C++ db_gateway extension."""

    def __init__(
        self,
        db_path: str | None = None,
        approved_dir: str | None = None,
        timeout_ms: int | None = None,
        logger: LoggingService | None = None,
    ) -> None:
        if db_gateway is None:
            raise RuntimeError(
                f"C++ extension 'db_gateway' is not available: {_DB_GATEWAY_IMPORT_ERROR}. "
                "Build backend/cpp_gateway with CMake first."
            )

        self.approved_dir = Path(
            approved_dir or os.environ.get("APPROVED_DB_DIR", "./data")
        ).resolve()
        self.approved_dir.mkdir(parents=True, exist_ok=True)

        resolved_db = Path(
            db_path or os.environ.get("DATABASE_PATH", str(self.approved_dir / "retail.db"))
        ).resolve()
        self.timeout_ms = timeout_ms or int(os.environ.get("QUERY_TIMEOUT_MS", "5000"))
        self.default_max_rows = int(os.environ.get("DEFAULT_MAX_ROWS", "500"))
        self.hard_max_rows = int(os.environ.get("HARD_MAX_ROWS", "1000"))
        self.logger = logger or LoggingService()

        self.db_path = resolved_db
        self._gateway = db_gateway.DatabaseGateway(
            str(self.db_path), str(self.approved_dir), self.timeout_ms
        )

    def set_active_database(self, filename_or_path: str) -> dict[str, Any]:
        """Switch the active read-only database to another file inside approved_dir."""
        candidate = Path(filename_or_path)
        if not candidate.is_absolute():
            candidate = self.approved_dir / candidate
        candidate = candidate.resolve()

        if self.approved_dir not in candidate.parents:
            raise ValueError("Selected database must reside inside the approved directory.")
        if not candidate.is_file():
            raise FileNotFoundError(f"Database file not found: {candidate.name}")

        self._gateway = db_gateway.DatabaseGateway(
            str(candidate), str(self.approved_dir), self.timeout_ms
        )
        self.db_path = candidate
        self.logger.log_event(
            source="database_service",
            action="set_active_database",
            status="ok",
            details={"database": candidate.name},
        )
        return self.get_database_status()

    def list_approved_databases(self) -> list[dict[str, Any]]:
        """List approved SQLite files in approved_dir."""
        items: list[dict[str, Any]] = []
        for path in sorted(self.approved_dir.iterdir()):
            if path.is_file() and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                items.append(
                    {
                        "name": path.name,
                        "path": str(path),
                        "size_bytes": path.stat().st_size,
                        "active": path.resolve() == self.db_path.resolve(),
                    }
                )
        return items

    def list_tables(self) -> list[str]:
        tables = list(self._gateway.list_tables())
        self.logger.log_event(
            source="database_service",
            action="list_tables",
            status="ok",
            row_count=len(tables),
        )
        return tables

    def get_schema(self, table_name: str) -> list[dict[str, Any]]:
        if not table_name or not _SAFE_IDENT_RE.match(table_name):
            raise ValueError(f"Invalid table name: '{table_name}'.")
        schema = list(self._gateway.get_schema(table_name))
        self.logger.log_event(
            source="database_service",
            action="get_schema",
            status="ok",
            row_count=len(schema),
            details={"table": table_name},
        )
        return schema

    def execute_query(
        self,
        sql: str,
        params: list[Any] | dict[str, Any] | None = None,
        max_rows: int | None = None,
    ) -> dict[str, Any]:
        limit = self.default_max_rows if max_rows is None else max_rows
        limit = max(1, min(int(limit), self.hard_max_rows))
        try:
            result = dict(self._gateway.execute_query(sql, params, limit))
            self.logger.log_event(
                source="database_service",
                action="execute_query",
                status="ok",
                elapsed_ms=result.get("elapsed_ms", 0.0),
                row_count=len(result.get("rows", [])),
                details={"sql": sql[:500], "truncated": result.get("truncated", False)},
            )
            return result
        except Exception as exc:
            self.logger.log_event(
                source="database_service",
                action="execute_query",
                status="error",
                details={"sql": sql[:500]},
                error=str(exc),
            )
            raise

    def is_retail_schema(self) -> bool:
        """Check whether the active database contains the expected retail tables."""
        tables = {t.lower() for t in self._gateway.list_tables()}
        return _RETAIL_TABLES.issubset(tables)

    def _require_retail_schema(self) -> None:
        if not self.is_retail_schema():
            raise ValueError(
                "Retail analytics require the standard retail schema "
                "(customers, products, orders, order_items). "
                "Use Table Explorer, SQL Editor, or AI Assistant for this database."
            )

    def get_database_status(self) -> dict[str, Any]:
        status = dict(self._gateway.get_database_status())
        status["is_retail_schema"] = self.is_retail_schema()
        status["active_filename"] = self.db_path.name
        return status

    def get_total_revenue(
        self, start_date: str | None = None, end_date: str | None = None
    ) -> dict[str, Any]:
        self._require_retail_schema()
        start, end = validate_date_range(start_date, end_date)
        clauses = ["o.status = 'completed'"]
        params: dict[str, Any] = {}
        if start:
            clauses.append("o.order_date >= :start_date")
            params["start_date"] = start
        if end:
            clauses.append("o.order_date <= :end_date")
            params["end_date"] = end

        sql = f"""
            SELECT
                COUNT(DISTINCT o.order_id) AS completed_orders,
                COALESCE(SUM(oi.quantity), 0) AS total_units,
                COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue_cents
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            WHERE {' AND '.join(clauses)};
        """
        res = self.execute_query(sql, params=params, max_rows=1)
        row = _rows_to_dicts(res)[0]
        cents = int(row["revenue_cents"] or 0)
        return {
            "currency": "USD",
            "start_date": start,
            "end_date": end,
            "completed_orders": int(row["completed_orders"] or 0),
            "total_units": int(row["total_units"] or 0),
            "revenue_cents": cents,
            "revenue_usd": round(cents / 100.0, 2),
            "elapsed_ms": res["elapsed_ms"],
        }

    def get_monthly_sales(
        self, start_date: str | None = None, end_date: str | None = None
    ) -> list[dict[str, Any]]:
        self._require_retail_schema()
        start, end = validate_date_range(start_date, end_date)
        clauses = ["o.status = 'completed'"]
        params: dict[str, Any] = {}
        if start:
            clauses.append("o.order_date >= :start_date")
            params["start_date"] = start
        if end:
            clauses.append("o.order_date <= :end_date")
            params["end_date"] = end

        sql = f"""
            SELECT
                strftime('%Y-%m', o.order_date) AS month,
                COUNT(DISTINCT o.order_id) AS order_count,
                COALESCE(SUM(oi.quantity), 0) AS units_sold,
                COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue_cents
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            WHERE {' AND '.join(clauses)}
            GROUP BY strftime('%Y-%m', o.order_date)
            ORDER BY month ASC;
        """
        res = self.execute_query(sql, params=params)
        rows = _rows_to_dicts(res)
        for r in rows:
            cents = int(r["revenue_cents"] or 0)
            r["revenue_usd"] = round(cents / 100.0, 2)
        return rows

    def get_top_products(
        self,
        limit: int = 10,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_retail_schema()
        lim = validate_positive_int(limit, "limit", 1, 100)
        start, end = validate_date_range(start_date, end_date)
        clauses = ["o.status = 'completed'"]
        params: dict[str, Any] = {"limit": lim}
        if start:
            clauses.append("o.order_date >= :start_date")
            params["start_date"] = start
        if end:
            clauses.append("o.order_date <= :end_date")
            params["end_date"] = end

        sql = f"""
            SELECT
                p.product_id,
                p.product_name,
                p.category,
                SUM(oi.quantity) AS units_sold,
                SUM(oi.quantity * oi.unit_price) AS revenue_cents
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            JOIN products p ON oi.product_id = p.product_id
            WHERE {' AND '.join(clauses)}
            GROUP BY p.product_id, p.product_name, p.category
            ORDER BY revenue_cents DESC, units_sold DESC
            LIMIT :limit;
        """
        res = self.execute_query(sql, params=params, max_rows=lim)
        rows = _rows_to_dicts(res)
        for r in rows:
            cents = int(r["revenue_cents"] or 0)
            r["revenue_usd"] = round(cents / 100.0, 2)
        return rows

    def get_customer_insights(
        self,
        limit: int = 10,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_retail_schema()
        lim = validate_positive_int(limit, "limit", 1, 100)
        start, end = validate_date_range(start_date, end_date)
        clauses = ["o.status = 'completed'"]
        params: dict[str, Any] = {"limit": lim}
        if start:
            clauses.append("o.order_date >= :start_date")
            params["start_date"] = start
        if end:
            clauses.append("o.order_date <= :end_date")
            params["end_date"] = end

        sql = f"""
            SELECT
                c.customer_id,
                c.name,
                c.country,
                COUNT(DISTINCT o.order_id) AS order_count,
                COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS total_spent_cents
            FROM customers c
            JOIN orders o ON c.customer_id = o.customer_id
            JOIN order_items oi ON o.order_id = oi.order_id
            WHERE {' AND '.join(clauses)}
            GROUP BY c.customer_id, c.name, c.country
            ORDER BY total_spent_cents DESC, order_count DESC
            LIMIT :limit;
        """
        res = self.execute_query(sql, params=params, max_rows=lim)
        rows = _rows_to_dicts(res)
        for r in rows:
            cents = int(r["total_spent_cents"] or 0)
            r["total_spent_usd"] = round(cents / 100.0, 2)
        return rows

    def get_low_stock(self, threshold: int = 10) -> list[dict[str, Any]]:
        self._require_retail_schema()
        thresh = validate_positive_int(threshold, "threshold", 0, 100000)
        sql = """
            SELECT
                product_id,
                product_name,
                category,
                price AS price_cents,
                stock_quantity
            FROM products
            WHERE stock_quantity < :threshold
            ORDER BY stock_quantity ASC, product_name ASC;
        """
        res = self.execute_query(sql, params={"threshold": thresh})
        rows = _rows_to_dicts(res)
        for r in rows:
            cents = int(r["price_cents"] or 0)
            r["price_usd"] = round(cents / 100.0, 2)
        return rows

    def get_sales_by_category(
        self, start_date: str | None = None, end_date: str | None = None
    ) -> list[dict[str, Any]]:
        self._require_retail_schema()
        start, end = validate_date_range(start_date, end_date)
        clauses = ["o.status = 'completed'"]
        params: dict[str, Any] = {}
        if start:
            clauses.append("o.order_date >= :start_date")
            params["start_date"] = start
        if end:
            clauses.append("o.order_date <= :end_date")
            params["end_date"] = end

        sql = f"""
            SELECT
                p.category,
                COUNT(DISTINCT o.order_id) AS order_count,
                COALESCE(SUM(oi.quantity), 0) AS units_sold,
                COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue_cents
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            JOIN products p ON oi.product_id = p.product_id
            WHERE {' AND '.join(clauses)}
            GROUP BY p.category
            ORDER BY revenue_cents DESC;
        """
        res = self.execute_query(sql, params=params)
        rows = _rows_to_dicts(res)
        for r in rows:
            cents = int(r["revenue_cents"] or 0)
            r["revenue_usd"] = round(cents / 100.0, 2)
        return rows

    def get_dashboard_summary(self, low_stock_threshold: int = 10) -> dict[str, Any]:
        """Return headline KPIs for the retail dashboard via the C++ gateway."""
        self._require_retail_schema()
        rev = self.get_total_revenue()
        counts_sql = """
            SELECT
                (SELECT COUNT(*) FROM customers) AS customer_count,
                (SELECT COUNT(*) FROM products) AS product_count,
                (SELECT COUNT(*) FROM orders) AS total_orders,
                (SELECT COUNT(*) FROM orders WHERE status = 'cancelled') AS cancelled_orders,
                (SELECT COUNT(*) FROM products WHERE stock_quantity < :threshold) AS low_stock_count;
        """
        res = self.execute_query(
            counts_sql, params={"threshold": low_stock_threshold}, max_rows=1
        )
        counts = _rows_to_dicts(res)[0]
        return {
            **rev,
            "customer_count": int(counts["customer_count"] or 0),
            "product_count": int(counts["product_count"] or 0),
            "total_orders": int(counts["total_orders"] or 0),
            "cancelled_orders": int(counts["cancelled_orders"] or 0),
            "low_stock_count": int(counts["low_stock_count"] or 0),
        }

    # ------------------------------------------------------------------
    # Explicit import / upload workflows (never modify active read-only DB)
    # ------------------------------------------------------------------

    def import_sqlite_upload(self, file_bytes: bytes, original_name: str) -> dict[str, Any]:
        """Validate an uploaded SQLite file and store it under a generated filename."""
        if not file_bytes or len(file_bytes) > _MAX_UPLOAD_BYTES:
            raise ValueError(f"SQLite upload must be between 1 byte and {_MAX_UPLOAD_BYTES} bytes.")
        if not file_bytes.startswith(b"SQLite format 3\x00"):
            raise ValueError("Uploaded file is not a valid SQLite 3 database.")

        stem = re.sub(r"[^A-Za-z0-9_-]", "_", Path(original_name).stem)[:32] or "uploaded"
        generated_name = f"import_{stem}_{uuid.uuid4().hex[:8]}.db"
        target_path = (self.approved_dir / generated_name).resolve()
        target_path.write_bytes(file_bytes)

        try:
            conn = sqlite3.connect(f"file:{target_path}?mode=ro", uri=True)
            try:
                integrity = conn.execute("PRAGMA quick_check;").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise ValueError("Uploaded SQLite file failed integrity check.")
                tables = [
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
                    ).fetchall()
                ]
                if not tables:
                    raise ValueError("Uploaded SQLite file contains no user tables.")
                for t in tables:
                    if not _SAFE_IDENT_RE.match(t):
                        raise ValueError(f"Unsafe table name detected: '{t}'.")
            finally:
                conn.close()
        except Exception:
            target_path.unlink(missing_ok=True)
            raise

        self.logger.log_event(
            source="database_service",
            action="import_sqlite_upload",
            status="ok",
            details={"generated_file": generated_name, "tables": tables},
        )
        return {"filename": generated_name, "tables": tables, "size_bytes": len(file_bytes)}

    def import_csv_as_database(
        self, csv_bytes: bytes, table_name: str, db_label: str = "csv_import"
    ) -> dict[str, Any]:
        """Create a separate approved SQLite database from a validated CSV upload."""
        if not csv_bytes or len(csv_bytes) > _MAX_UPLOAD_BYTES:
            raise ValueError(f"CSV upload must be between 1 byte and {_MAX_UPLOAD_BYTES} bytes.")

        clean_table = re.sub(r"[^A-Za-z0-9_]", "_", table_name.strip())
        if not clean_table or not _SAFE_IDENT_RE.match(clean_table):
            raise ValueError("Table name must start with a letter/underscore and contain only alphanumerics/underscores.")

        text = csv_bytes.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(text))
        rows = list(reader)
        if len(rows) < 2:
            raise ValueError("CSV must contain a header row and at least one data row.")

        raw_headers = rows[0]
        headers: list[str] = []
        seen: set[str] = set()
        for idx, h in enumerate(raw_headers):
            col = re.sub(r"[^A-Za-z0-9_]", "_", h.strip()) or f"col_{idx + 1}"
            if not col[0].isalpha() and col[0] != "_":
                col = f"col_{col}"
            if col.lower() in seen:
                col = f"{col}_{idx + 1}"
            seen.add(col.lower())
            headers.append(col)

        data_rows = rows[1:]
        if any(len(r) != len(headers) for r in data_rows):
            raise ValueError("All CSV rows must match the header column count.")

        col_types = [_infer_column_type([r[i] for r in data_rows]) for i in range(len(headers))]

        stem = re.sub(r"[^A-Za-z0-9_-]", "_", db_label)[:24] or "csv"
        generated_name = f"csv_{stem}_{uuid.uuid4().hex[:8]}.db"
        target_path = (self.approved_dir / generated_name).resolve()

        col_defs = ", ".join(f'"{h}" {t}' for h, t in zip(headers, col_types))
        placeholders = ", ".join("?" for _ in headers)
        quoted_cols = ", ".join(f'"{h}"' for h in headers)

        try:
            conn = sqlite3.connect(str(target_path))
            try:
                with conn:
                    conn.execute(f'CREATE TABLE "{clean_table}" ({col_defs});')
                    converted = [
                        tuple(_coerce_value(r[i], col_types[i]) for i in range(len(headers)))
                        for r in data_rows
                    ]
                    conn.executemany(
                        f'INSERT INTO "{clean_table}" ({quoted_cols}) VALUES ({placeholders});',
                        converted,
                    )
            finally:
                conn.close()
        except Exception:
            target_path.unlink(missing_ok=True)
            raise

        self.logger.log_event(
            source="database_service",
            action="import_csv_as_database",
            status="ok",
            row_count=len(data_rows),
            details={"generated_file": generated_name, "table": clean_table},
        )
        return {
            "filename": generated_name,
            "table_name": clean_table,
            "columns": list(zip(headers, col_types)),
            "row_count": len(data_rows),
        }


def _infer_column_type(values: list[str]) -> str:
    non_empty = [v.strip() for v in values if v.strip() != ""]
    if not non_empty:
        return "TEXT"
    try:
        for v in non_empty:
            int(v)
        return "INTEGER"
    except ValueError:
        pass
    try:
        for v in non_empty:
            float(v)
        return "REAL"
    except ValueError:
        return "TEXT"


def _coerce_value(raw: str, col_type: str) -> Any:
    val = raw.strip()
    if val == "":
        return None
    if col_type == "INTEGER":
        return int(val)
    if col_type == "REAL":
        return float(val)
    return raw

