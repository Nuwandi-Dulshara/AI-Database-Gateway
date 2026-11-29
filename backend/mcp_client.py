"""Official MCP Python SDK client using stdio_client and ClientSession."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


class MCPGatewayClient:
    """Discovers and invokes MCP tools over stdio against backend/mcp_server.py."""

    def __init__(
        self,
        db_path: str | None = None,
        approved_dir: str | None = None,
        python_executable: str | None = None,
    ) -> None:
        self.db_path = db_path or os.environ.get("DATABASE_PATH", "./data/retail.db")
        self.approved_dir = approved_dir or os.environ.get("APPROVED_DB_DIR", "./data")
        self.python_executable = python_executable or sys.executable
        self.server_script = str(_PROJECT_ROOT / "backend" / "mcp_server.py")

    def _server_params(self) -> StdioServerParameters:
        env = os.environ.copy()
        env["DATABASE_PATH"] = str(self.db_path)
        env["APPROVED_DB_DIR"] = str(self.approved_dir)
        env["PYTHONPATH"] = str(_PROJECT_ROOT)
        return StdioServerParameters(
            command=self.python_executable,
            args=[self.server_script],
            env=env,
        )

    async def list_tools_async(self) -> list[dict[str, Any]]:
        """Discover all tools exposed by the MCP server."""
        async with stdio_client(self._server_params()) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                response = await session.list_tools()
                return [
                    {
                        "name": tool.name,
                        "description": tool.description or "",
                        "inputSchema": tool.inputSchema or {"type": "object", "properties": {}},
                    }
                    for tool in response.tools
                ]

    async def call_tool_async(
        self, tool_name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Invoke an MCP tool by name and return its parsed JSON payload."""
        args = arguments or {}
        async with stdio_client(self._server_params()) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments=args)

                if result.isError:
                    texts = [
                        getattr(c, "text", str(c))
                        for c in (result.content or [])
                    ]
                    return {
                        "ok": False,
                        "tool": tool_name,
                        "error": "\n".join(texts) or "MCP tool returned an error.",
                    }

                if result.structuredContent is not None:
                    return result.structuredContent

                texts = [getattr(c, "text", "") for c in (result.content or [])]
                joined = "\n".join(t for t in texts if t).strip()
                if not joined:
                    return {"ok": True, "tool": tool_name, "data": None}
                try:
                    return json.loads(joined)
                except json.JSONDecodeError:
                    return {"ok": True, "tool": tool_name, "data": joined}

    def list_tools(self) -> list[dict[str, Any]]:
        """Synchronous wrapper for discovering MCP tools."""
        return _run_sync(self.list_tools_async())

    def call_tool(
        self, tool_name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Synchronous wrapper for invoking an MCP tool."""
        return _run_sync(self.call_tool_async(tool_name, arguments))


def _run_sync(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Fallback if called from an environment with an active event loop
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()

