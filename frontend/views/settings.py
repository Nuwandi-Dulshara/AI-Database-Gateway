"""Settings page: Ollama model/host, row limits within hard caps, and DB status."""

from __future__ import annotations

import streamlit as st


def render(db_service, ai_agent, **_kwargs) -> None:
    st.header("Settings")

    with st.form("gateway_settings_form"):
        ollama_host = st.text_input("Ollama Host URL", value=st.session_state.ollama_host)
        ollama_model = st.text_input("Ollama Model", value=st.session_state.ollama_model)
        max_rows = st.number_input(
            f"Default Max Rows (hard cap: {db_service.hard_max_rows})",
            min_value=1,
            max_value=db_service.hard_max_rows,
            value=min(int(st.session_state.max_rows), db_service.hard_max_rows),
            step=50,
        )
        low_stock_threshold = st.number_input(
            "Dashboard Low-Stock Threshold",
            min_value=1,
            max_value=500,
            value=int(st.session_state.low_stock_threshold),
            step=1,
        )
        submitted = st.form_submit_button("Save Settings", type="primary")

    if submitted:
        st.session_state.ollama_host = ollama_host.strip()
        st.session_state.ollama_model = ollama_model.strip()
        st.session_state.max_rows = int(max_rows)
        st.session_state.low_stock_threshold = int(low_stock_threshold)
        st.success("Settings updated for this session.")
        st.rerun()

    st.divider()
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Database Gateway Status")
        st.json(db_service.get_database_status())
    with col2:
        st.subheader("Ollama Connection Status")
        st.json(ai_agent.check_connection())

