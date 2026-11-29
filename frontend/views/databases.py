"""Databases management page: status, approved selection, SQLite upload, CSV import."""

from __future__ import annotations

import pandas as pd
import streamlit as st


def render(db_service, **_kwargs) -> None:
    st.header("Databases")

    status = db_service.get_database_status()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Connection", "Connected" if status.get("connected") else "Disconnected")
    c2.metric("Active DB", status.get("active_filename", ""))
    c3.metric("SQLite Version", status.get("sqlite_version", ""))
    c4.metric("Tables", str(status.get("table_count", 0)))

    st.caption(f"Approved directory: `{status.get('approved_dir')}`")

    st.subheader("Approved Databases")
    approved = db_service.list_approved_databases()
    if approved:
        df = pd.DataFrame(approved)[["name", "size_bytes", "active"]]
        st.dataframe(df, use_container_width=True, hide_index=True)

        db_names = [d["name"] for d in approved]
        current_idx = next((i for i, d in enumerate(approved) if d["active"]), 0)
        selected_name = st.selectbox("Switch Active Database", db_names, index=current_idx)
        if st.button("Activate Selected Database", type="primary"):
            try:
                db_service.set_active_database(selected_name)
                st.session_state.active_db_path = str(db_service.db_path)
                st.success(f"Switched active database to `{selected_name}`.")
                st.rerun()
            except Exception as exc:
                st.error(f"Failed to switch database: {exc}")
    else:
        st.info("No approved SQLite files found in the approved directory.")

    st.divider()
    col_up, col_csv = st.columns(2)

    with col_up:
        st.subheader("Upload Validated SQLite Database")
        st.caption("Creates a new read-only approved database with a generated filename.")
        sqlite_file = st.file_uploader("Choose a .db or .sqlite file", type=["db", "sqlite", "sqlite3"])
        if sqlite_file is not None and st.button("Import SQLite File", type="primary"):
            try:
                res = db_service.import_sqlite_upload(sqlite_file.getvalue(), sqlite_file.name)
                st.success(
                    f"Imported `{res['filename']}` ({len(res['tables'])} tables: {', '.join(res['tables'])})."
                )
            except Exception as exc:
                st.error(f"SQLite upload rejected: {exc}")

    with col_csv:
        st.subheader("Import CSV as Separate Database")
        st.caption("Creates a separate approved SQLite database; never modifies the active DB.")
        csv_file = st.file_uploader("Choose a .csv file", type=["csv"])
        table_name = st.text_input("Target Table Name", value="imported_records")
        db_label = st.text_input("Database Label", value="csv_dataset")
        if csv_file is not None and st.button("Create Database from CSV", type="primary"):
            try:
                res = db_service.import_csv_as_database(
                    csv_bytes=csv_file.getvalue(),
                    table_name=table_name,
                    db_label=db_label,
                )
                st.success(
                    f"Created `{res['filename']}` with table `{res['table_name']}` ({res['row_count']} rows)."
                )
            except Exception as exc:
                st.error(f"CSV import rejected: {exc}")

