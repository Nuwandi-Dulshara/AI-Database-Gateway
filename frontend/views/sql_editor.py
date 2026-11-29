"""Read-only SQL Editor page with timing, history, saved queries, and exports."""

from __future__ import annotations

import json
import pandas as pd
import streamlit as st

DEFAULT_SQL = """SELECT
    p.product_name,
    p.category,
    SUM(oi.quantity) AS units_sold,
    ROUND(SUM(oi.quantity * oi.unit_price) / 100.0, 2) AS revenue_usd
FROM order_items oi
JOIN orders o ON oi.order_id = o.order_id
JOIN products p ON oi.product_id = p.product_id
WHERE o.status = 'completed'
GROUP BY p.product_id, p.product_name, p.category
ORDER BY revenue_usd DESC
LIMIT 10;"""


def render(db_service, logger, **_kwargs) -> None:
    st.header("SQL Editor (Read-Only)")
    st.caption(
        "Queries are validated and executed by the C++ SQLite gateway with "
        "authorizer enforcement, 5-second timeout, and bounded row limits."
    )

    saved_queries = logger.list_saved_queries()
    col_main, col_side = st.columns([3, 1])

    with col_side:
        st.subheader("Saved Queries")
        if saved_queries:
            names = [q["name"] for q in saved_queries]
            chosen = st.selectbox("Load Saved Query", names)
            if st.button("Load into Editor", use_container_width=True):
                match = next(q for q in saved_queries if q["name"] == chosen)
                st.session_state.sql_editor_text = match["sql"]
                st.rerun()
        else:
            st.caption("No saved queries yet.")

        st.divider()
        save_name = st.text_input("Save Current Query As")
        if st.button("Save Query", use_container_width=True):
            try:
                logger.save_query(save_name, st.session_state.get("sql_editor_text", DEFAULT_SQL))
                st.success(f"Saved '{save_name}'.")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    with col_main:
        if "sql_editor_text" not in st.session_state:
            st.session_state.sql_editor_text = DEFAULT_SQL

        sql_input = st.text_area(
            "SQL Query (SELECT only)",
            value=st.session_state.sql_editor_text,
            height=220,
        )
        st.session_state.sql_editor_text = sql_input

        c_run, c_lim = st.columns([1, 2])
        with c_lim:
            max_rows = st.slider(
                "Max Rows",
                min_value=10,
                max_value=db_service.hard_max_rows,
                value=min(int(st.session_state.get("max_rows", 500)), db_service.hard_max_rows),
                step=10,
            )
        with c_run:
            run_clicked = st.button("Run Query", type="primary", use_container_width=True)

        if run_clicked:
            try:
                res = db_service.execute_query(sql_input, max_rows=max_rows)
                st.session_state.last_sql_result = res
                st.session_state.sql_history.insert(
                    0,
                    {
                        "sql": sql_input.strip(),
                        "status": "ok",
                        "elapsed_ms": round(res["elapsed_ms"], 2),
                        "rows": len(res["rows"]),
                    },
                )
                st.session_state.sql_history = st.session_state.sql_history[:25]
            except Exception as exc:
                st.session_state.last_sql_result = None
                st.session_state.sql_history.insert(
                    0,
                    {
                        "sql": sql_input.strip(),
                        "status": "error",
                        "error": str(exc),
                    },
                )
                st.error(f"Query rejected/failed: {exc}")

        res = st.session_state.get("last_sql_result")
        if res:
            st.success(
                f"Returned {len(res['rows'])} row(s) in {res['elapsed_ms']:.2f} ms"
                + (" (truncated at row cap)" if res.get("truncated") else "")
            )
            df = pd.DataFrame(res["rows"], columns=res["columns"])
            st.dataframe(df, use_container_width=True, hide_index=True)

            exp1, exp2 = st.columns(2)
            exp1.download_button(
                "Export CSV",
                data=df.to_csv(index=False),
                file_name="query_results.csv",
                mime="text/csv",
            )
            exp2.download_button(
                "Export JSON",
                data=json.dumps(df.to_dict(orient="records"), indent=2, default=str),
                file_name="query_results.json",
                mime="application/json",
            )

        if st.session_state.sql_history:
            with st.expander("Recent SQL History"):
                st.dataframe(
                    pd.DataFrame(st.session_state.sql_history),
                    use_container_width=True,
                    hide_index=True,
                )

