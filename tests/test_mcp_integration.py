"""Integration tests for MCP stdio discovery and tool invocation."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("db_gateway")

from backend.mcp_client import MCPGatewayClient


def test_mcp_discovery_and_tool_calls(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, approved_dir = seeded_db_dir
    client = MCPGatewayClient(db_path=str(db_path), approved_dir=str(approved_dir))

    tools = client.list_tools()
    tool_names = {t["name"] for t in tools}
    expected = {
        "list_tables",
        "get_schema",
        "execute_query",
        "get_total_revenue",
        "get_monthly_sales",
        "get_top_products",
        "get_customer_insights",
        "get_low_stock",
        "get_sales_by_category",
        "generate_report",
        "get_database_status",
    }
    assert expected.issubset(tool_names)

    tables_res = client.call_tool("list_tables")
    assert tables_res["ok"] is True
    assert tables_res["data"] == ["customers", "order_items", "orders", "products"]

    rev_res = client.call_tool("get_total_revenue")
    assert rev_res["ok"] is True
    assert rev_res["data"]["revenue_usd"] > 0

    top_res = client.call_tool("get_top_products", {"limit": 5})
    assert top_res["ok"] is True
    assert len(top_res["data"]) == 5

    unsafe_res = client.call_tool("execute_query", {"sql": "DELETE FROM orders;"})
    assert unsafe_res["ok"] is False
    assert unsafe_res["error"]

