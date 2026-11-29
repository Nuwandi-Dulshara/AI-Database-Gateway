"""FastMCP stdio server exposing read-only SQLite tools via the C++ gateway."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

# Ensure project root is importable when launched as a subprocess
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from mcp.server.fastmcp import FastMCP

from backend.database_service import DatabaseService
from backend.logging_service import LoggingService
from backend.report_service import ReportService

mcp = FastMCP("ai-database-gateway")

_logger: LoggingService | None = None
_db_service: DatabaseService | None = None
_report_service: ReportService | None = None


def _get_services() -> tuple[DatabaseService, ReportService, LoggingService]:
    global _logger, _db_service, _report_service
    if _logger is None:
        _logger = LoggingService()
    if _db_service is None:
        _db_service = DatabaseService(logger=_logger)
    if _report_service is None:
        _report_service = ReportService(_db_service)
    return _db_service, _report_service, _logger


def _run_tool(tool_name: str, fn: Any, **kwargs: Any) -> dict[str, Any]:
    _, _, logger = _get_services()
    try:
        data = fn()
        logger.log_event(
            source="mcp_server",
            action=tool_name,
            status="ok",
            details=kwargs,
        )
        return {"ok": True, "tool": tool_name, "data": data}
    except Exception as exc:
        logger.log_event(
            source="mcp_server",
            action=tool_name,
            status="error",
            details=kwargs,
            error=str(exc),
        )
        return {"ok": False, "tool": tool_name, "error": str(exc)}


@mcp.tool()
def list_tables() -> dict[str, Any]:
    """List approved user tables in the active read-only SQLite database."""
    db, _, _ = _get_services()
    return _run_tool("list_tables", db.list_tables)


@mcp.tool()
def get_schema(table_name: str) -> dict[str, Any]:
    """Return column names, types, nullability, primary keys, and foreign keys for an approved table."""
    db, _, _ = _get_services()
    return _run_tool("get_schema", lambda: db.get_schema(table_name), table_name=table_name)


@mcp.tool()
def execute_query(
    sql: str,
    params: list[Any] | dict[str, Any] | None = None,
    max_rows: int = 500,
) -> dict[str, Any]:
    """Execute a single bounded read-only SQL SELECT query with optional bound parameters."""
    db, _, _ = _get_services()
    return _run_tool(
        "execute_query",
        lambda: db.execute_query(sql=sql, params=params, max_rows=max_rows),
        sql=sql[:300],
        max_rows=max_rows,
    )


@mcp.tool()
def get_total_revenue(
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Calculate total completed-order revenue in USD (and minor units) for an optional ISO date range."""
    db, _, _ = _get_services()
    return _run_tool(
        "get_total_revenue",
        lambda: db.get_total_revenue(start_date=start_date, end_date=end_date),
        start_date=start_date,
        end_date=end_date,
    )


@mcp.tool()
def get_monthly_sales(
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Return monthly completed-order sales totals in USD for an optional ISO date range."""
    db, _, _ = _get_services()
    return _run_tool(
        "get_monthly_sales",
        lambda: db.get_monthly_sales(start_date=start_date, end_date=end_date),
        start_date=start_date,
        end_date=end_date,
    )


@mcp.tool()
def get_top_products(
    limit: int = 10,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Return top-selling products ranked by completed-order revenue."""
    db, _, _ = _get_services()
    return _run_tool(
        "get_top_products",
        lambda: db.get_top_products(limit=limit, start_date=start_date, end_date=end_date),
        limit=limit,
        start_date=start_date,
        end_date=end_date,
    )


@mcp.tool()
def get_customer_insights(
    limit: int = 10,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Return top customers ranked by completed-order spending."""
    db, _, _ = _get_services()
    return _run_tool(
        "get_customer_insights",
        lambda: db.get_customer_insights(limit=limit, start_date=start_date, end_date=end_date),
        limit=limit,
        start_date=start_date,
        end_date=end_date,
    )


@mcp.tool()
def get_low_stock(threshold: int = 10) -> dict[str, Any]:
    """Return products with stock_quantity strictly below the given threshold."""
    db, _, _ = _get_services()
    return _run_tool(
        "get_low_stock",
        lambda: db.get_low_stock(threshold=threshold),
        threshold=threshold,
    )


@mcp.tool()
def get_sales_by_category(
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Return completed-order revenue and units sold grouped by product category."""
    db, _, _ = _get_services()
    return _run_tool(
        "get_sales_by_category",
        lambda: db.get_sales_by_category(start_date=start_date, end_date=end_date),
        start_date=start_date,
        end_date=end_date,
    )


@mcp.tool()
def generate_report(
    report_type: str,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 20,
    low_stock_threshold: int = 10,
) -> dict[str, Any]:
    """Generate a structured 'sales', 'customer', or 'inventory' report."""
    _, reports, _ = _get_services()
    return _run_tool(
        "generate_report",
        lambda: reports.generate_report(
            report_type=report_type,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            low_stock_threshold=low_stock_threshold,
        ),
        report_type=report_type,
        start_date=start_date,
        end_date=end_date,
    )


@mcp.tool()
def get_database_status() -> dict[str, Any]:
    """Return active SQLite database connection status and schema metadata."""
    db, _, _ = _get_services()
    return _run_tool("get_database_status", db.get_database_status)


if __name__ == "__main__":
    # Never write logs to stdout when running stdio MCP transport.
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    mcp.run(transport="stdio")

