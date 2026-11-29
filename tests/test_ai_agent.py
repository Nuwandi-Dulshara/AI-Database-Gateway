"""Tests for Ollama AI agent error handling and live tool-backed answers."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("db_gateway")

from backend.ai_agent import DatabaseAIAgent
from backend.mcp_client import MCPGatewayClient


def test_unavailable_ollama_handled_gracefully(seeded_db_dir: tuple[Path, Path], tmp_path: Path) -> None:
    db_path, approved_dir = seeded_db_dir
    client = MCPGatewayClient(db_path=str(db_path), approved_dir=str(approved_dir))
    agent = DatabaseAIAgent(
        mcp_client=client,
        ollama_host="http://127.0.0.1:59999",
        model="qwen2.5:7b",
        timeout_seconds=2.0,
    )

    status = agent.check_connection()
    assert status["reachable"] is False

    res = agent.ask("What are the top five products by revenue?")
    assert res["status"] == "error"
    assert "unavailable" in res["answer"].lower() or "error" in res["answer"].lower()


def test_empty_prompt_rejected(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, approved_dir = seeded_db_dir
    client = MCPGatewayClient(db_path=str(db_path), approved_dir=str(approved_dir))
    agent = DatabaseAIAgent(mcp_client=client)
    res = agent.ask("   ")
    assert res["status"] == "error"


def test_live_ollama_question_when_available(seeded_db_dir: tuple[Path, Path]) -> None:
    db_path, approved_dir = seeded_db_dir
    client = MCPGatewayClient(db_path=str(db_path), approved_dir=str(approved_dir))
    agent = DatabaseAIAgent(
        mcp_client=client,
        ollama_host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
        model=os.environ.get("OLLAMA_MODEL", "qwen2.5:7b"),
    )
    status = agent.check_connection()
    if not (status["reachable"] and status["model_available"]):
        pytest.skip("Local Ollama server or configured model is not available.")

    res = agent.ask("What are the top five products by revenue?")
    assert res["status"] == "ok"
    assert len(res["tool_calls"]) >= 1
    assert any(tc["ok"] for tc in res["tool_calls"])
    assert res["answer"]

