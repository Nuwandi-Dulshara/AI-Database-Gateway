"""MCP Tools page: live SDK tool discovery, parameter inputs, and execution."""

from __future__ import annotations

import json
import streamlit as st


def render(mcp_client, **_kwargs) -> None:
    st.header("MCP Tools Inspector")
    st.caption("Discovers tools dynamically from `backend/mcp_server.py` over stdio.")

    if st.button("Refresh Discovered Tools") or "discovered_mcp_tools" not in st.session_state:
        with st.spinner("Connecting to MCP stdio server..."):
            try:
                st.session_state.discovered_mcp_tools = mcp_client.list_tools()
            except Exception as exc:
                st.error(f"MCP discovery failed: {exc}")
                return

    tools = st.session_state.get("discovered_mcp_tools", [])
    if not tools:
        st.warning("No MCP tools discovered.")
        return

    st.success(f"Discovered {len(tools)} MCP tools.")

    tool_names = [t["name"] for t in tools]
    selected_name = st.selectbox("Select Tool", tool_names)
    tool = next(t for t in tools if t["name"] == selected_name)

    st.markdown(f"**Description:** {tool.get('description', '')}")

    schema = tool.get("inputSchema", {})
    properties = schema.get("properties", {})
    required = set(schema.get("required", []))

    st.subheader("Parameters")
    arg_values: dict[str, object] = {}
    for prop_name, prop_spec in properties.items():
        prop_type = prop_spec.get("type", "string")
        default_val = prop_spec.get("default")
        label = f"{prop_name}{' *' if prop_name in required else ''}"

        if prop_type == "integer":
            arg_values[prop_name] = st.number_input(
                label,
                value=int(default_val) if default_val is not None else 10,
                step=1,
                key=f"mcp_{selected_name}_{prop_name}",
            )
        elif prop_name in {"params"}:
            raw_json = st.text_input(
                f"{label} (JSON array/object, optional)",
                value="",
                key=f"mcp_{selected_name}_{prop_name}",
            )
            if raw_json.strip():
                try:
                    arg_values[prop_name] = json.loads(raw_json)
                except json.JSONDecodeError:
                    st.warning(f"Invalid JSON for `{prop_name}`.")
        else:
            val = st.text_input(
                label,
                value="" if default_val is None else str(default_val),
                key=f"mcp_{selected_name}_{prop_name}",
            )
            if val != "" or prop_name in required:
                arg_values[prop_name] = val

    if st.button("Invoke MCP Tool", type="primary"):
        with st.spinner(f"Calling `{selected_name}` via MCP..."):
            res = mcp_client.call_tool(selected_name, arg_values)
        if res.get("ok"):
            st.success(f"Tool `{selected_name}` succeeded.")
        else:
            st.error(f"Tool `{selected_name}` returned error: {res.get('error')}")
        st.json(res)

