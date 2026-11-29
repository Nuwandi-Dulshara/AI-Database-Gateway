"""Reports page: sales/customer/inventory reports, grounded AI summary, exports."""

from __future__ import annotations

from datetime import date
import json
import pandas as pd
import streamlit as st


def render(db_service, report_service, ai_agent, **_kwargs) -> None:
    st.header("Reports")

    if not db_service.is_retail_schema():
        st.warning(
            "Retail reports require the retail schema (`customers`, `products`, `orders`, `order_items`)."
        )
        return

    c1, c2, c3, c4 = st.columns(4)
    report_type = c1.selectbox("Report Type", ["sales", "customer", "inventory"])
    start_date = c2.date_input("Start Date", value=date(2026, 4, 1)).isoformat()
    end_date = c3.date_input("End Date", value=date(2026, 11, 30)).isoformat()
    threshold = c4.number_input("Low-Stock Threshold", min_value=1, max_value=100, value=10)

    if st.button("Generate Report", type="primary"):
        try:
            rep = report_service.generate_report(
                report_type=report_type,
                start_date=start_date,
                end_date=end_date,
                low_stock_threshold=int(threshold),
            )
            st.session_state.current_report = rep
            st.session_state.current_report_ai = None
        except Exception as exc:
            st.error(f"Failed to generate report: {exc}")

    rep = st.session_state.get("current_report")
    if not rep:
        st.info("Select options above and click **Generate Report**.")
        return

    st.subheader(f"{rep['report_type'].title()} Report")
    st.caption(f"Generated at: {rep['generated_at']}")

    primary_df = pd.DataFrame()
    if rep["report_type"] == "sales":
        s = rep["summary"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Completed Revenue", f"${s['revenue_usd']:,.2f}")
        m2.metric("Completed Orders", str(s["completed_orders"]))
        m3.metric("Units Sold", str(s["total_units"]))
        st.markdown("**Monthly Sales**")
        primary_df = pd.DataFrame(rep["monthly_sales"])
        st.dataframe(primary_df, use_container_width=True, hide_index=True)
        st.markdown("**Top Products**")
        st.dataframe(pd.DataFrame(rep["top_products"]), use_container_width=True, hide_index=True)
    elif rep["report_type"] == "customer":
        st.markdown("**Top Customers**")
        primary_df = pd.DataFrame(rep["top_customers"])
        st.dataframe(primary_df, use_container_width=True, hide_index=True)
        st.markdown("**Revenue by Country**")
        st.dataframe(pd.DataFrame(rep["by_country"]), use_container_width=True, hide_index=True)
    else:
        st.markdown("**Low-Stock Products**")
        primary_df = pd.DataFrame(rep["low_stock_products"])
        st.dataframe(primary_df, use_container_width=True, hide_index=True)
        st.markdown("**Inventory by Category**")
        st.dataframe(pd.DataFrame(rep["inventory_by_category"]), use_container_width=True, hide_index=True)

    st.divider()
    if st.button("Generate Grounded AI Summary"):
        with st.spinner("Generating AI summary from report data via MCP..."):
            prompt = (
                f"Generate a concise executive summary for the '{rep['report_type']}' report "
                f"for date range {start_date} to {end_date} using generate_report. "
                "Cite only exact figures returned by the tool."
            )
            ai_res = ai_agent.ask(prompt)
            st.session_state.current_report_ai = ai_res

    ai_res = st.session_state.get("current_report_ai")
    if ai_res:
        if ai_res["status"] == "ok":
            st.success("Grounded AI Summary")
            st.markdown(ai_res["answer"])
        else:
            st.error(f"AI Summary unavailable: {ai_res['answer']}")

    st.divider()
    e1, e2, e3 = st.columns(3)
    if not primary_df.empty:
        e1.download_button(
            "Download CSV",
            data=primary_df.to_csv(index=False),
            file_name=f"{rep['report_type']}_report.csv",
            mime="text/csv",
        )
    e2.download_button(
        "Download JSON",
        data=json.dumps(rep, indent=2, default=str),
        file_name=f"{rep['report_type']}_report.json",
        mime="application/json",
    )
    printable_html = (
        f"<html><body style='font-family:sans-serif;padding:24px;'>"
        f"<h1>{rep['report_type'].title()} Report</h1>"
        f"<p>Generated: {rep['generated_at']}</p>"
        f"<pre>{json.dumps(rep, indent=2, default=str)}</pre>"
        f"</body></html>"
    )
    e3.download_button(
        "Download Printable HTML",
        data=printable_html,
        file_name=f"{rep['report_type']}_report_printable.html",
        mime="text/html",
    )

