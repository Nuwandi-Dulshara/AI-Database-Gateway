"""Analytics page with date/category filters, trends, customers, and inventory."""

from __future__ import annotations

from datetime import date
import pandas as pd
import plotly.express as px
import streamlit as st


def render(db_service, **_kwargs) -> None:
    st.header("Retail Analytics")

    if not db_service.is_retail_schema():
        st.warning(
            "Retail analytics are disabled because the active database does not match the "
            "retail schema (`customers`, `products`, `orders`, `order_items`)."
        )
        return

    bounds = db_service.execute_query(
        "SELECT MIN(order_date) AS min_d, MAX(order_date) AS max_d FROM orders;",
        max_rows=1,
    )["rows"][0]
    min_d = date.fromisoformat(bounds[0]) if bounds[0] else date(2026, 4, 1)
    max_d = date.fromisoformat(bounds[1]) if bounds[1] else date(2026, 11, 15)

    cats_res = db_service.execute_query("SELECT DISTINCT category FROM products ORDER BY category;")
    all_categories = [r[0] for r in cats_res["rows"]]

    f1, f2, f3 = st.columns(3)
    start_date = f1.date_input("Start Date", value=min_d, min_value=min_d, max_value=max_d).isoformat()
    end_date = f2.date_input("End Date", value=max_d, min_value=min_d, max_value=max_d).isoformat()
    selected_cats = f3.multiselect("Categories", all_categories, default=all_categories)

    if start_date > end_date:
        st.error("Start Date cannot be after End Date.")
        return

    rev = db_service.get_total_revenue(start_date, end_date)
    st.metric("Filtered Completed Revenue", f"${rev['revenue_usd']:,.2f}", delta=f"{rev['completed_orders']} orders")

    c_left, c_right = st.columns(2)
    with c_left:
        st.subheader("Monthly Revenue Trend")
        monthly = db_service.get_monthly_sales(start_date, end_date)
        if monthly:
            df_m = pd.DataFrame(monthly)
            fig = px.line(
                df_m,
                x="month",
                y="revenue_usd",
                markers=True,
                color_discrete_sequence=["#15803d"],
            )
            fig.update_layout(plot_bgcolor="white", paper_bgcolor="white")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No sales in selected date range.")

    with c_right:
        st.subheader("Category Comparison")
        cat_sales = db_service.get_sales_by_category(start_date, end_date)
        if cat_sales:
            df_c = pd.DataFrame(cat_sales)
            if selected_cats:
                df_c = df_c[df_c["category"].isin(selected_cats)]
            fig_c = px.bar(
                df_c,
                x="category",
                y="revenue_usd",
                color_discrete_sequence=["#16a34a"],
            )
            fig_c.update_layout(plot_bgcolor="white", paper_bgcolor="white")
            st.plotly_chart(fig_c, use_container_width=True)

    tab_prod, tab_cust, tab_inv = st.tabs(["Product Comparison", "Customer Spending", "Inventory Health"])

    with tab_prod:
        top_p = db_service.get_top_products(limit=30, start_date=start_date, end_date=end_date)
        df_p = pd.DataFrame(top_p)
        if not df_p.empty and selected_cats:
            df_p = df_p[df_p["category"].isin(selected_cats)]
        st.dataframe(df_p, use_container_width=True, hide_index=True)

    with tab_cust:
        top_c = db_service.get_customer_insights(limit=25, start_date=start_date, end_date=end_date)
        st.dataframe(pd.DataFrame(top_c), use_container_width=True, hide_index=True)

    with tab_inv:
        thresh = st.slider("Low-Stock Threshold", min_value=1, max_value=50, value=10)
        low_s = db_service.get_low_stock(threshold=thresh)
        st.dataframe(pd.DataFrame(low_s), use_container_width=True, hide_index=True)

