"""Table Explorer page: schema, keys, search, filters, bounded pagination, CSV export."""

from __future__ import annotations

import pandas as pd
import streamlit as st


def render(db_service, **_kwargs) -> None:
    st.header("Table Explorer")

    tables = db_service.list_tables()
    if not tables:
        st.info("No user tables found in the active database.")
        return

    selected_table = st.selectbox("Select Table", tables)
    schema = db_service.get_schema(selected_table)

    st.subheader(f"Schema: `{selected_table}`")
    df_schema = pd.DataFrame(schema)
    st.dataframe(df_schema, use_container_width=True, hide_index=True)

    st.subheader("Browse Records")
    col_names = [col["name"] for col in schema]

    f1, f2, f3, f4 = st.columns([2, 2, 2, 1])
    with f1:
        search_col = st.selectbox("Filter Column", ["(Any Text)"] + col_names)
    with f2:
        search_term = st.text_input("Search Contains", value="")
    with f3:
        order_col = st.selectbox("Sort By", ["(Default)"] + col_names)
    with f4:
        page_size = st.selectbox("Page Size", [25, 50, 100, 250], index=1)

    page_num = st.number_input("Page", min_value=1, value=1, step=1)
    offset = (int(page_num) - 1) * int(page_size)

    where_clauses: list[str] = []
    params: dict[str, object] = {"limit": int(page_size), "offset": int(offset)}

    if search_term.strip():
        like_val = f"%{search_term.strip()}%"
        params["q"] = like_val
        if search_col == "(Any Text)":
            or_parts = [f'CAST("{c}" AS TEXT) LIKE :q' for c in col_names]
            where_clauses.append(f"({' OR '.join(or_parts)})")
        else:
            where_clauses.append(f'CAST("{search_col}" AS TEXT) LIKE :q')

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    order_sql = f'ORDER BY "{order_col}" ASC' if order_col != "(Default)" else ""

    count_sql = f'SELECT COUNT(*) AS total FROM "{selected_table}" {where_sql};'
    count_params = {"q": params["q"]} if "q" in params else None
    total_rows = db_service.execute_query(count_sql, params=count_params, max_rows=1)["rows"][0][0]

    data_sql = (
        f'SELECT * FROM "{selected_table}" {where_sql} {order_sql} '
        f"LIMIT :limit OFFSET :offset;"
    )
    result = db_service.execute_query(data_sql, params=params, max_rows=int(page_size))
    df_rows = pd.DataFrame(result["rows"], columns=result["columns"])

    st.caption(
        f"Showing {len(df_rows)} of {total_rows} matching rows "
        f"(page {page_num}, {result['elapsed_ms']:.2f} ms)."
    )
    st.dataframe(df_rows, use_container_width=True, hide_index=True)

    if not df_rows.empty:
        st.download_button(
            "Export Page as CSV",
            data=df_rows.to_csv(index=False),
            file_name=f"{selected_table}_page_{page_num}.csv",
            mime="text/csv",
        )

