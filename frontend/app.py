"""Main Streamlit application for the AI-Powered Database Integration Gateway."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import streamlit as st

from backend.ai_agent import DatabaseAIAgent
from backend.database_service import DatabaseService
from backend.logging_service import LoggingService
from backend.mcp_client import MCPGatewayClient
from backend.report_service import ReportService
from frontend.views import (
    ai_assistant,
    analytics,
    dashboard,
    databases,
    mcp_tools,
    reports,
    settings,
    sql_editor,
    system_logs,
    table_explorer,
)

st.set_page_config(
    page_title="AI Database Gateway",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .stApp {
        background-color: #ffffff;
        color: #111827;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
    .stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp label, .stApp span {
        color: #111827;
    }
    section[data-testid="stSidebar"] {
        background-color: #f8fafc;
        border-right: 1px solid #e2e8f0;
    }
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] span,
    section[data-testid="stSidebar"] div[data-testid="stCaptionContainer"] {
        color: #111827 !important;
    }
    section[data-testid="stSidebar"] code {
        background-color: #dcfce7 !important;
        color: #14532d !important;
        padding: 2px 6px;
        border-radius: 4px;
        font-weight: 600;
    }
    section[data-testid="stSidebar"] .stButton > button {
        justify-content: flex-start;
        text-align: left;
        border-radius: 8px;
        padding: 0.45rem 0.75rem;
        font-weight: 500;
    }
    section[data-testid="stSidebar"] .stButton > button[kind="secondary"] {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        color: #1f2937 !important;
    }
    section[data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {
        background-color: #f0fdf4;
        border-color: #86efac;
        color: #14532d !important;
    }
    .stButton > button[kind="primary"] {
        background-color: #15803d !important;
        border-color: #15803d !important;
        color: #ffffff !important;
    }
    .stButton > button[kind="primary"] p,
    .stButton > button[kind="primary"] span {
        color: #ffffff !important;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #166534 !important;
        border-color: #166534 !important;
    }
    div[data-testid="stMetric"] {
        background-color: #f0fdf4;
        border: 1px solid #bbf7d0;
        border-radius: 10px;
        padding: 14px 18px;
    }
    div[data-testid="stMetricValue"] {
        color: #14532d !important;
    }
    .gateway-badge {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        background-color: #dcfce7;
        color: #166534 !important;
        border: 1px solid #86efac;
        margin-bottom: 6px;
    }
</style>
"""


def _init_session_state() -> None:
    if "active_db_path" not in st.session_state:
        st.session_state.active_db_path = os.environ.get("DATABASE_PATH", "./data/retail.db")
    if "approved_dir" not in st.session_state:
        st.session_state.approved_dir = os.environ.get("APPROVED_DB_DIR", "./data")
    if "ollama_host" not in st.session_state:
        st.session_state.ollama_host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    if "ollama_model" not in st.session_state:
        st.session_state.ollama_model = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
    if "max_rows" not in st.session_state:
        st.session_state.max_rows = int(os.environ.get("DEFAULT_MAX_ROWS", "500"))
    if "low_stock_threshold" not in st.session_state:
        st.session_state.low_stock_threshold = 10
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "sql_history" not in st.session_state:
        st.session_state.sql_history = []


def _get_services() -> tuple[LoggingService, DatabaseService, ReportService, MCPGatewayClient, DatabaseAIAgent]:
    logger = LoggingService()
    db_service = DatabaseService(
        db_path=st.session_state.active_db_path,
        approved_dir=st.session_state.approved_dir,
        logger=logger,
    )
    db_service.default_max_rows = min(
        int(st.session_state.max_rows), db_service.hard_max_rows
    )
    report_service = ReportService(db_service)
    mcp_client = MCPGatewayClient(
        db_path=str(db_service.db_path),
        approved_dir=str(db_service.approved_dir),
    )
    ai_agent = DatabaseAIAgent(
        mcp_client=mcp_client,
        ollama_host=st.session_state.ollama_host,
        model=st.session_state.ollama_model,
        logger=logger,
    )
    return logger, db_service, report_service, mcp_client, ai_agent


PAGES = {
    "Dashboard": dashboard.render,
    "AI Assistant": ai_assistant.render,
    "Databases": databases.render,
    "Table Explorer": table_explorer.render,
    "SQL Editor": sql_editor.render,
    "Analytics": analytics.render,
    "Reports": reports.render,
    "MCP Tools": mcp_tools.render,
    "System Logs": system_logs.render,
    "Settings": settings.render,
}


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    _init_session_state()

    try:
        logger, db_service, report_service, mcp_client, ai_agent = _get_services()
    except Exception as exc:
        st.error(f"Gateway initialization failed: {exc}")
        st.info(
            "Ensure the retail database is seeded (`python backend/database/seed_data.py`) "
            "and the C++ `db_gateway` extension is built."
        )
        return

    with st.sidebar:
        st.title("AI Database Gateway")
        st.markdown('<span class="gateway-badge">Read-Only C++ / MCP</span>', unsafe_allow_html=True)
        st.caption(f"Active DB: `{db_service.db_path.name}`")
        st.divider()

        if "selected_page" not in st.session_state or st.session_state.selected_page not in PAGES:
            st.session_state.selected_page = "Dashboard"

        page_icons = {
            "Dashboard": "📊",
            "AI Assistant": "🤖",
            "Databases": "🗄️",
            "Table Explorer": "📋",
            "SQL Editor": "💻",
            "Analytics": "📈",
            "Reports": "📄",
            "MCP Tools": "🔌",
            "System Logs": "📜",
            "Settings": "⚙️",
        }

        for page_name in PAGES:
            is_active = st.session_state.selected_page == page_name
            icon = page_icons.get(page_name, "")
            if st.button(
                f"{icon}  {page_name}",
                key=f"nav_{page_name}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                st.session_state.selected_page = page_name
                st.rerun()

        selected_page = st.session_state.selected_page
        st.divider()
        st.caption(f"Model: `{st.session_state.ollama_model}`")
        st.caption(f"Row Cap: `{st.session_state.max_rows}` (hard max 1,000)")

    PAGES[selected_page](
        db_service=db_service,
        report_service=report_service,
        mcp_client=mcp_client,
        ai_agent=ai_agent,
        logger=logger,
    )


if __name__ == "__main__":
    main()

