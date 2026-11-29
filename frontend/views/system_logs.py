"""System Logs page: query/tool timings, status, errors, filtering, and redaction."""

from __future__ import annotations

import pandas as pd
import streamlit as st


def render(logger, **_kwargs) -> None:
    st.header("System Logs")
    st.caption(
        "Stored separately from the read-only business database. "
        "Credentials, tokens, and email addresses are automatically redacted."
    )

    c1, c2, c3, c4 = st.columns([1, 1, 2, 1])
    source_filter = c1.selectbox(
        "Source", ["All", "database_service", "mcp_server", "ai_agent"]
    )
    status_filter = c2.selectbox("Status", ["All", "ok", "error"])
    search_text = c3.text_input("Search Action / Details / Error", value="")
    limit = c4.number_input("Limit", min_value=10, max_value=1000, value=200, step=50)

    logs = logger.get_logs(
        limit=int(limit),
        source=source_filter,
        status=status_filter,
        search=search_text.strip() or None,
    )

    if not logs:
        st.info("No log entries match the current filters.")
        return

    df = pd.DataFrame(logs)
    m1, m2, m3 = st.columns(3)
    m1.metric("Displayed Events", str(len(df)))
    m2.metric("Errors", str(int((df["status"] == "error").sum())))
    m3.metric("Avg Elapsed (ms)", f"{df['elapsed_ms'].mean():.2f}")

    st.dataframe(df, use_container_width=True, hide_index=True)
    st.download_button(
        "Export Logs CSV",
        data=df.to_csv(index=False),
        file_name="gateway_logs.csv",
        mime="text/csv",
    )

