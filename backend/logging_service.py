"""Logging, query history, and saved-query persistence (separate from business DB)."""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SENSITIVE_PATTERN = re.compile(
    r"(?i)(password|passwd|secret|token|api_key|apikey|authorization|bearer)\s*[:=]\s*['\"]?([^\s,'\";]+)"
)
_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def redact_sensitive(text: str | None) -> str:
    """Redact credentials, tokens, and email addresses from log strings."""
    if not text:
        return ""
    redacted = _SENSITIVE_PATTERN.sub(r"\1=[REDACTED]", text)
    redacted = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", redacted)
    return redacted


class LoggingService:
    """Manages structured logs, SQL history, and saved queries in a separate SQLite DB."""

    def __init__(
        self,
        state_db_path: str | None = None,
        log_file_path: str | None = None,
    ) -> None:
        self.state_db_path = Path(
            state_db_path or os.environ.get("APP_STATE_DB_PATH", "./logs/app_state.db")
        )
        self.log_file_path = Path(
            log_file_path or os.environ.get("LOG_PATH", "./logs/gateway.log")
        )
        self.state_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_file_path.parent.mkdir(parents=True, exist_ok=True)

        self._logger = self._configure_file_logger()
        self._init_db()

    def _configure_file_logger(self) -> logging.Logger:
        logger = logging.getLogger(f"gateway.{self.log_file_path}")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        if not logger.handlers:
            handler = logging.FileHandler(self.log_file_path, encoding="utf-8")
            formatter = logging.Formatter(
                "%(asctime)s [%(levelname)s] %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%SZ",
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        return logger

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.state_db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS system_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    source TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    elapsed_ms REAL NOT NULL DEFAULT 0.0,
                    row_count INTEGER NOT NULL DEFAULT 0,
                    details TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT ''
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    sql TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_system_logs_ts ON system_logs(timestamp DESC);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_system_logs_status ON system_logs(status);"
            )

    def log_event(
        self,
        source: str,
        action: str,
        status: str,
        elapsed_ms: float = 0.0,
        row_count: int = 0,
        details: Any = "",
        error: str = "",
    ) -> None:
        """Record a structured event in app_state.db and the file log."""
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if isinstance(details, (dict, list)):
            details_str = json.dumps(details, default=str)
        else:
            details_str = str(details or "")

        safe_details = redact_sensitive(details_str)[:2000]
        safe_error = redact_sensitive(error)[:1000]

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO system_logs (timestamp, source, action, status, elapsed_ms, row_count, details, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (ts, source, action, status, float(elapsed_ms), int(row_count), safe_details, safe_error),
            )

        log_msg = f"source={source} action={action} status={status} elapsed_ms={elapsed_ms:.2f} rows={row_count}"
        if safe_error:
            self._logger.error("%s error=%s", log_msg, safe_error)
        else:
            self._logger.info("%s details=%s", log_msg, safe_details)

    def get_logs(
        self,
        limit: int = 200,
        source: str | None = None,
        status: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query recent system logs with optional filters."""
        clauses: list[str] = []
        params: list[Any] = []
        if source and source != "All":
            clauses.append("source = ?")
            params.append(source)
        if status and status != "All":
            clauses.append("status = ?")
            params.append(status)
        if search:
            clauses.append("(action LIKE ? OR details LIKE ? OR error LIKE ?)")
            like_val = f"%{search}%"
            params.extend([like_val, like_val, like_val])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, timestamp, source, action, status, elapsed_ms, row_count, details, error
            FROM system_logs
            {where_sql}
            ORDER BY id DESC
            LIMIT ?;
        """
        params.append(max(1, min(limit, 1000)))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def save_query(self, name: str, sql: str) -> None:
        """Save or update a named SQL query."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Query name cannot be empty.")
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO saved_queries (name, sql, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET sql = excluded.sql, created_at = excluded.created_at;
                """,
                (clean_name, sql, ts),
            )

    def list_saved_queries(self) -> list[dict[str, Any]]:
        """Return all saved SQL queries."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, sql, created_at FROM saved_queries ORDER BY name ASC;"
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_saved_query(self, query_id: int) -> None:
        """Delete a saved SQL query by ID."""
        with self._connect() as conn:
            conn.execute("DELETE FROM saved_queries WHERE id = ?;", (query_id,))

