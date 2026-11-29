"""Dashboard page showing real retail KPIs and charts."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st


def render(db_service, **_kwargs) -> None:
    st.header("Retail Overview Dashboard")

    if not db_service.is_retail_schema():
        st.warning(
            "The active database does not use the retail schema (`customers`, `products`, "
            "`orders`, `order_items`). Retail dashboard metrics are disabled. "
            "Use **Table Explorer**, **SQL Editor**, or **AI Assistant** to explore this database."
        )
        return

    threshold = int(st.session_state.get("low_stock_threshold", 10))
    summary = db_service.get_dashboard_summary(low_stock_threshold=threshold)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Completed Revenue", f"${summary['revenue_usd']:,.2f}")
    c2.metric("Completed Orders", f"{summary['completed_orders']:,}")
    c3.metric("Customers", f"{summary['customer_count']:,}")
    c4.metric("Products", f"{summary['product_count']:,}")
    c5.metric(f"Low Stock (<{threshold})", f"{summary['low_stock_count']:,}")

    st.caption(
        f"Total orders: {summary['total_orders']} "
        f"(cancelled orders excluded from revenue: {summary['cancelled_orders']})."
    )

    col_left, col_right = st.columns(2)

    with col_left:
        st.subheader("Monthly Sales Revenue (USD)")
        monthly = db_service.get_monthly_sales()
        if monthly:
            df_m = pd.DataFrame(monthly)
            fig_m = px.bar(
                df_m,
                x="month",
                y="revenue_usd",
                text_auto=".2s",
                color_discrete_sequence=["#16a34a"],
                labels={"month": "Month", "revenue_usd": "Revenue (USD)"},
            )
            fig_m.update_layout(plot_bgcolor="white", paper_bgcolor="white")
            st.plotly_chart(fig_m, use_container_width=True)
        else:
            st.info("No completed monthly sales found.")

    with col_right:
        st.subheader("Revenue by Category")
        cats = db_service.get_sales_by_category()
        if cats:
            df_c = pd.DataFrame(cats)
            fig_c = px.pie(
                df_c,
                names="category",
                values="revenue_usd",
                color_discrete_sequence=px.colors.sequential.Greens_r,
            )
            fig_c.update_layout(paper_bgcolor="white")
            st.plotly_chart(fig_c, use_container_width=True)
        else:
            st.info("No category sales found.")

    st.subheader("Top 10 Products by Revenue")
    top_products = db_service.get_top_products(limit=10)
    if top_products:
        df_p = pd.DataFrame(top_products)[
            ["product_id", "product_name", "category", "units_sold", "revenue_usd"]
        ]
        st.dataframe(df_p, use_container_width=True, hide_index=True)
    else:
        st.info("No product sales data available.")

