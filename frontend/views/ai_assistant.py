"""AI Assistant page backed by Ollama and real MCP tool calls."""

from __future__ import annotations

import json
import pandas as pd
import streamlit as st

SUGGESTED_QUESTIONS = [
    "What are the top five products by revenue?",
    "What is the total completed revenue and how many orders were completed?",
    "Which products have low stock below 10 units?",
    "Show monthly sales revenue from 2026-04-01 to 2026-11-30.",
    "Who are the top 5 customers by total spending?",
]


def _render_tool_calls(tool_calls: list[dict]) -> None:
    if not tool_calls:
        return
    with st.expander(f"Executed MCP Tools ({len(tool_calls)})", expanded=False):
        for idx, tc in enumerate(tool_calls, start=1):
            status_label = "OK" if tc.get("ok") else "ERROR"
            st.markdown(f"**{idx}. `{tc['name']}`** — `{status_label}`")
            if tc.get("sql"):
                st.code(tc["sql"], language="sql")
            elif tc.get("arguments"):
                st.json(tc["arguments"])

            result = tc.get("result", {})
            data = result.get("data") if isinstance(result, dict) else None
            if isinstance(data, dict) and "columns" in data and "rows" in data:
                df = pd.DataFrame(data["rows"], columns=data["columns"])
                st.dataframe(df, use_container_width=True, hide_index=True)
            elif isinstance(data, list) and data and isinstance(data[0], dict):
                st.dataframe(pd.DataFrame(data), use_container_width=True, hide_index=True)
            else:
                st.json(result)


def render(ai_agent, **_kwargs) -> None:
    st.header("AI Database Assistant")
    st.caption("Natural-language queries executed via Ollama + MCP stdio tools + C++ SQLite gateway.")

    top_cols = st.columns([3, 1, 1])
    with top_cols[0]:
        conn_status = ai_agent.check_connection()
        if conn_status["reachable"] and conn_status["model_available"]:
            st.success(f"Ollama connected: `{conn_status['model']}`")
        elif conn_status["reachable"]:
            st.warning(
                f"Ollama reachable, but model `{conn_status['model']}` is not pulled. "
                f"Available: {', '.join(conn_status['available_models']) or 'none'}"
            )
        else:
            st.error(f"Ollama unavailable at `{conn_status['host']}`: {conn_status.get('error', '')}")

    with top_cols[1]:
        if st.button("Clear History", use_container_width=True):
            st.session_state.chat_history = []
            st.rerun()

    with top_cols[2]:
        if st.session_state.chat_history:
            export_md = "\n\n".join(
                f"### {m['role'].title()}\n{m['content']}"
                for m in st.session_state.chat_history
            )
            st.download_button(
                "Download Chat",
                data=export_md,
                file_name="ai_assistant_transcript.md",
                mime="text/markdown",
                use_container_width=True,
            )

    st.markdown("**Suggested questions:**")
    q_cols = st.columns(len(SUGGESTED_QUESTIONS))
    pending_prompt = None
    for idx, q in enumerate(SUGGESTED_QUESTIONS):
        if q_cols[idx].button(q, key=f"suggest_{idx}", use_container_width=True):
            pending_prompt = q

    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("tool_calls"):
                _render_tool_calls(msg["tool_calls"])
            if msg["role"] == "assistant":
                st.download_button(
                    "Download Response JSON",
                    data=json.dumps(msg, indent=2, default=str),
                    file_name="assistant_response.json",
                    mime="application/json",
                    key=f"dl_{id(msg)}",
                )

    user_input = st.chat_input("Ask a question about the database...")
    prompt = pending_prompt or user_input

    if prompt:
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        history_for_model = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.chat_history[:-1]
        ]
        with st.chat_message("assistant"):
            with st.spinner("Running MCP tools and generating answer..."):
                result = ai_agent.ask(prompt, history=history_for_model)

            if result["status"] == "ok":
                st.markdown(result["answer"])
            else:
                st.error(result["answer"])
            _render_tool_calls(result.get("tool_calls", []))

        st.session_state.chat_history.append(
            {
                "role": "assistant",
                "content": result["answer"],
                "tool_calls": result.get("tool_calls", []),
                "status": result["status"],
            }
        )
        st.rerun()

