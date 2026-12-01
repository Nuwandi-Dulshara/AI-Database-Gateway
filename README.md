# AI-Powered Database Integration Gateway

A local, read-only database exploration and natural-language analytics application backed by a C++17 SQLite gateway (`pybind11`), the official Model Context Protocol (`mcp`) Python SDK over `stdio`, a local Ollama model, and a multi-page Streamlit UI.

## Architecture

```text
Streamlit UI (frontend/app.py)
  └── Python AI Agent (backend/ai_agent.py) ──▶ Ollama (local LLM)
        └── MCP Client (backend/mcp_client.py, stdio)
              └── FastMCP Server (backend/mcp_server.py)
                    └── DatabaseService (backend/database_service.py)
                          └── C++17 pybind11 Gateway (backend/cpp_gateway/ -> db_gateway)
                                └── SQLite (SQLITE_OPEN_READONLY + authorizer + progress handler)
```

Manual SQL queries, Table Explorer, Dashboard, Analytics, and Reports all reuse the same `DatabaseService` → `db_gateway` C++ security boundary.

## Prerequisites

- **Python**: 3.11+
- **C++17 Compiler & Build Tools**:
  - Windows: Visual Studio Build Tools (Desktop development with C++)
  - Linux: `build-essential` (`g++`), `cmake`, `libsqlite3-dev`
- **Ollama**: Installed locally with a tool-capable model (default: `qwen2.5:7b`)
- **Docker & Docker Compose** (optional, for containerized deployment)

## Local Setup

1. **Create and activate a virtual environment**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   ```

2. **Install Python dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Seed the retail SQLite database**
   ```bash
   python backend/database/seed_data.py --db-path ./data/retail.db
   ```
   This deterministically creates 50 customers, 30 products (including low-stock items), and 200 orders (spanning 7+ months, including `completed`, `pending`, and `cancelled` orders). Monetary values are stored in integer USD cents.

4. **Build the C++ `db_gateway` pybind11 extension**
   ```bash
   cmake -S backend/cpp_gateway -B backend/cpp_gateway/build -DCMAKE_BUILD_TYPE=Release -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
   cmake --build backend/cpp_gateway/build --config Release
   ```
   Copy the compiled `db_gateway*.pyd` (Windows) or `db_gateway*.so` (Linux/macOS) into the project root so `import db_gateway` succeeds.

5. **Configure Ollama**
   ```bash
   ollama pull qwen2.5:7b
   ```

6. **Run the Streamlit application**
   ```bash
   streamlit run frontend/app.py
   ```
   Open `http://localhost:8501`.

## Docker Setup

1. Build and start the stack (`gateway` + `ollama` with persistent volumes):
   ```bash
   docker compose up --build -d
   ```
2. Pull the local model into the containerized Ollama service:
   ```bash
   docker exec -it ai-gateway-ollama ollama pull qwen2.5:7b
   ```
3. Open `http://127.0.0.1:8501` in your browser.

## Running Tests

```bash
pytest -v
```

## Security Controls

- Business databases are opened with `SQLITE_OPEN_READONLY` and `PRAGMA query_only = ON`.
- Extension loading is disabled via `SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION`.
- `sqlite3_set_authorizer` denies writes, DDL, `ATTACH`/`DETACH`, unsafe `PRAGMA`s, and non-approved tables/functions.
- Multi-statement SQL is rejected via the `sqlite3_prepare_v2` tail pointer, and `sqlite3_stmt_readonly` is verified.
- Queries are bounded to 500 rows by default (1,000 hard cap) and a 5-second `sqlite3_progress_handler` deadline.
- Database paths are canonicalized and restricted to `APPROVED_DB_DIR`.
- System logs and saved queries are stored in a separate SQLite file (`./logs/app_state.db`) with sensitive tokens/emails redacted.

## Known Limitations

- Single-user local deployment; authentication and multi-tenant isolation are out of scope.
- Only SQLite databases are supported.
- Natural-language accuracy depends on the local Ollama model's tool-calling capability.

