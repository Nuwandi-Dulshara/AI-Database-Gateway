"""Structured report generation service backed by DatabaseService."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.database_service import DatabaseService


class ReportService:
    """Generates sales, customer, and inventory reports from the read-only gateway."""

    SUPPORTED_TYPES = ("sales", "customer", "inventory")

    def __init__(self, db_service: DatabaseService) -> None:
        self.db_service = db_service

    def generate_report(
        self,
        report_type: str,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 20,
        low_stock_threshold: int = 10,
    ) -> dict[str, Any]:
        rtype = (report_type or "").strip().lower()
        if rtype not in self.SUPPORTED_TYPES:
            raise ValueError(
                f"Unsupported report_type '{report_type}'. Choose from: {', '.join(self.SUPPORTED_TYPES)}."
            )

        generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if rtype == "sales":
            revenue = self.db_service.get_total_revenue(start_date, end_date)
            monthly = self.db_service.get_monthly_sales(start_date, end_date)
            categories = self.db_service.get_sales_by_category(start_date, end_date)
            top_products = self.db_service.get_top_products(limit=limit, start_date=start_date, end_date=end_date)
            return {
                "report_type": "sales",
                "generated_at": generated_at,
                "date_range": {"start_date": start_date, "end_date": end_date},
                "summary": revenue,
                "monthly_sales": monthly,
                "sales_by_category": categories,
                "top_products": top_products,
            }

        if rtype == "customer":
            customers = self.db_service.get_customer_insights(
                limit=limit, start_date=start_date, end_date=end_date
            )
            country_sql = """
                SELECT
                    c.country,
                    COUNT(DISTINCT c.customer_id) AS customer_count,
                    COUNT(DISTINCT o.order_id) AS completed_orders,
                    COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue_cents
                FROM customers c
                LEFT JOIN orders o ON c.customer_id = o.customer_id AND o.status = 'completed'
                LEFT JOIN order_items oi ON o.order_id = oi.order_id
                GROUP BY c.country
                ORDER BY revenue_cents DESC;
            """
            country_res = self.db_service.execute_query(country_sql, max_rows=50)
            cols = country_res["columns"]
            by_country = []
            for row in country_res["rows"]:
                item = dict(zip(cols, row))
                item["revenue_usd"] = round(int(item["revenue_cents"] or 0) / 100.0, 2)
                by_country.append(item)
            return {
                "report_type": "customer",
                "generated_at": generated_at,
                "date_range": {"start_date": start_date, "end_date": end_date},
                "top_customers": customers,
                "by_country": by_country,
            }

        # inventory
        low_stock = self.db_service.get_low_stock(threshold=low_stock_threshold)
        inv_sql = """
            SELECT
                category,
                COUNT(*) AS sku_count,
                SUM(stock_quantity) AS total_units,
                SUM(price * stock_quantity) AS inventory_value_cents
            FROM products
            GROUP BY category
            ORDER BY inventory_value_cents DESC;
        """
        inv_res = self.db_service.execute_query(inv_sql, max_rows=50)
        cols = inv_res["columns"]
        by_category = []
        for row in inv_res["rows"]:
            item = dict(zip(cols, row))
            item["inventory_value_usd"] = round(
                int(item["inventory_value_cents"] or 0) / 100.0, 2
            )
            by_category.append(item)

        return {
            "report_type": "inventory",
            "generated_at": generated_at,
            "low_stock_threshold": low_stock_threshold,
            "low_stock_products": low_stock,
            "inventory_by_category": by_category,
        }

