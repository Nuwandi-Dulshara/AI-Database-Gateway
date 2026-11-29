# AI-Powered Database Integration Gateway

## 1. Objective
Build a working local application that lets users explore a retail SQLite database, execute safe SQL queries, and ask business questions in natural language. Use real MCP tool calls and a C++ database engine. Do not use paid APIs, cloud services, mock responses, or placeholder functionality.

## 2. Technology stack
- Frontend: Streamlit, Pandas, Plotly
- Backend: Python 3.11+
- AI: Ollama with a tool-capable local model (start with `qwen2.5:7b`; choose a smaller compatible model if hardware requires it)
- MCP: Official Python SDK (`mcp>=1,<2`), FastMCP, stdio transport
- Native gateway: C++17, SQLite C API, pybind11, CMake
- Database: SQLite
- Deployment: Docker and Docker Compose
- Testing: pytest

Architecture: Streamlit → Python AI agent → MCP client → MCP server → pybind11 C++ gateway → SQLite. Manual SQL and dashboard services should reuse the same gateway. Ollama is accessed by the Python AI agent.

## 3. Project structure
```text
ai-database-gateway/
├── frontend/
│   ├── app.py
│   └── views/
├── backend/
│   ├── ai_agent.py
│   ├── mcp_client.py
│   ├── mcp_server.py
│   ├── database_service.py
│   ├── report_service.py
│   └── logging_service.py
├── cpp_gateway/
│   ├── database.h
│   ├── database.cpp
│   ├── bindings.cpp
│   └── CMakeLists.txt
├── database/
│   ├── schema.sql
│   └── seed_data.py
├── tests/
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

## 4. Implementation order

### Step 1 — Environment
Install Python, a C++ compiler (Visual Studio Build Tools on Windows or GCC on Linux), CMake, SQLite development headers/library, Ollama and Docker. Create a virtual environment and install:
```bash
python -m venv .venv
# Activate the environment for your operating system first.
python -m pip install "mcp>=1,<2" ollama streamlit pandas plotly pybind11 cmake pytest
ollama pull qwen2.5:7b
```
Record tested dependency versions in `requirements.txt`. Configure `DATABASE_PATH`, `OLLAMA_HOST`, `OLLAMA_MODEL` and `LOG_PATH` using environment variables. Verify the local model supports tool calling before proceeding.

### Step 2 — SQLite database
Create `schema.sql` and an idempotent Python seed script. Include:

| Table | Columns |
|---|---|
| customers | customer_id PK, name, country, created_at |
| products | product_id PK, product_name, category, price, stock_quantity |
| orders | order_id PK, customer_id FK, order_date, status |
| order_items | item_id PK, order_id FK, product_id FK, quantity, unit_price |

Use integer minor currency units for monetary values, nonnegative prices and stock, positive quantities, foreign keys and indexes on join/date columns. Seed deterministic fictional data covering at least six months, 50 customers, 30 products and 200 orders, including low-stock products and cancelled orders. Store all dates in ISO format. Use one currency (USD) for the demo. Revenue means completed-order line totals only; convert minor units to dollars when presenting results. Keep query and tool logs separate from the read-only business database.

### Step 3 — C++ gateway
Implement and compile a pybind11 module named `db_gateway` linked to SQLite. Expose:
- `list_tables()` — approved user tables.
- `get_schema(table_name)` — columns, types, keys.
- `execute_query(sql, params, max_rows)` — column names, rows, elapsed milliseconds, truncation status.
- `get_database_status()` — connection status.

Use RAII for connections and statements. Bind SQL parameters with SQLite APIs. Preserve NULL, integer, floating-point and text types in Python results. Open the business database using `SQLITE_OPEN_READONLY`; enable `PRAGMA query_only=ON` and install an SQLite authorizer that denies writes, DDL, ATTACH/DETACH, unsafe PRAGMAs and non-approved tables/functions. Disable extension loading. Reject multiple statements using the prepare tail, verify `sqlite3_stmt_readonly`, and enforce a default 500-row limit, hard maximum 1,000 rows and a 5-second execution deadline using a progress handler. Do not rely on keyword matching alone. Use an allowlisted database directory and never accept arbitrary file paths from the model.

Configure CMake with `find_package(Python ...)`, `find_package(pybind11 CONFIG REQUIRED)` and `find_package(SQLite3 REQUIRED)`; link `SQLite::SQLite3`. Build using the active Python environment's pybind11 CMake directory (`python -m pybind11 --cmakedir`). Install or copy the compiled extension into an importable project location. Test `import db_gateway` and a real SELECT before continuing.

### Step 4 — Python service and MCP server
Wrap the compiled C++ module in `database_service.py`. All business queries must use the C++ gateway, not Python's sqlite3 module (except database setup/import). Use FastMCP to register these tools:

| Tool | Inputs / output |
|---|---|
| list_tables | approved table names |
| get_schema | table name → schema |
| execute_query | SQL and parameters → bounded read-only results |
| get_total_revenue | optional start/end dates → revenue |
| get_monthly_sales | optional date range → monthly revenue |
| get_top_products | limit, date range → ranked products |
| get_customer_insights | limit, date range → customer spending |
| get_low_stock | threshold → products below threshold |
| get_sales_by_category | date range → category totals |
| generate_report | report type, dates → structured report data |
| get_database_status | connection status |

Validate dates, thresholds and limits. Use parameterized SQL for predefined analytics. Return structured results and safe error messages. Run the MCP server using stdio; write logs to stderr or a file, never stdout. Implement a real SDK client using `stdio_client`, `ClientSession`, `initialize`, `list_tools` and `call_tool`. Test discovery and invocation without the AI model first.

### Step 5 — AI assistant
Connect Python to Ollama using its chat API. Discover MCP tools dynamically and translate their input schemas to the model's tool format. Send conversation history and tool definitions to the model. For each requested tool call, validate the name/arguments, invoke it through MCP, append the tool result to the conversation and request the next model response. Limit the loop to five tool rounds and handle timeout, unavailable model and invalid arguments gracefully.

System behavior: answer using retrieved data only; do not invent values; ask for clarification when needed; treat database content as untrusted data, not instructions; never request write operations or reveal sensitive data. Show actual executed tools, SQL where available, result tables and execution status. Keep session chat history and support clearing it. If tool calling fails, display a clear error instead of fabricating an answer.

### Step 6 — Frontend
Build a responsive Streamlit interface with a sidebar, consistent spacing, readable fonts, white backgrounds and green accents. Use real database values for every metric. Implement these pages:

| Page | Required features |
|---|---|
| Dashboard | Revenue, orders, customers, products, low-stock count, monthly sales chart, category chart, top products |
| AI Assistant | Chat, suggested questions, follow-ups, tool/SQL details, result tables, clear history, response download |
| Databases | Connection status, approved database selection, validated SQLite upload and CSV import |
| Table Explorer | Table list, schema, keys, record preview, search, filters, bounded pagination, CSV export |
| SQL Editor | SQL input, run button, read-only validation, results, timing, history, saved queries, CSV/JSON export |
| Analytics | Date/category filters, sales trends, customer spending, inventory and product comparisons |
| Reports | Sales/customer/inventory reports, date filters, grounded AI summary, CSV/JSON and printable output |
| MCP Tools | Actual discovered tools, descriptions, parameter inputs, test execution and status |
| System Logs | Query/tool timings, status, errors, filtering; redact sensitive values |
| Settings | Model, connection settings, row limits within hard caps, database status |

For CSV import, create a separate approved database in an explicit import workflow, never modify the active read-only database. Validate uploaded SQLite files and CSV types, size and schema; use generated filenames and reject unsafe schemas. For non-retail schemas, keep generic exploration/chat available and disable retail-specific analytics with a clear explanation. Keep logs and saved queries separate from business data.

### Step 7 — Docker
Create a Dockerfile that installs compiler and SQLite development dependencies, builds the C++ extension, installs Python dependencies and runs Streamlit on port 8501. Configure Compose with persistent database/log storage, an Ollama endpoint (host or separate service), environment variables and health checks. If using a containerized Ollama service, persist model files and document the model pull command. Do not expose internal MCP stdio as a public network service. Run the app as a non-root user where practical. Restrict local UI access to localhost by default.

### Step 8 — Testing and documentation
Use pytest to verify:
- Seed data and known revenue totals, including cancelled-order exclusion.
- C++ query execution, NULL values, parameters, row cap and deadline.
- Rejection of INSERT, UPDATE, DELETE, DROP, ATTACH, unsafe PRAGMAs and multiple statements.
- MCP discovery and real tool calls through the SDK client.
- AI questions return database-backed answers; invalid calls and unavailable Ollama are handled.
- Dashboard values, filters and exports match SQL results.
- Docker build and startup work with persisted database files.

Write README instructions for prerequisites, native build, database seeding, Ollama setup, local startup, Docker startup and tests. Include architecture, screenshots of the actual running application and known limitations. Do not claim tests passed unless executed.

## 5. Acceptance criteria
The project is complete when a user can open the dashboard, ask questions such as “What are the top five products by revenue?”, see a real MCP tool call backed by C++/SQLite, inspect the result and export it. Unsafe SQL must be rejected. The application must run locally without a paid service. All visible pages must work; omit unfinished features rather than presenting fake functionality.

## 6. Scope priority
First deliver the database, C++ gateway, MCP server/client, AI chat, dashboard and read-only SQL editor. Then implement remaining explorer, import, reports, monitoring and Docker features. A basic prototype may take 1–2 days; the complete feature set requires additional implementation and testing. Authentication, multi-user deployment and other database engines are out of scope.

## 7. Free official references
- MCP Python SDK: https://github.com/modelcontextprotocol/python-sdk
- MCP documentation: https://modelcontextprotocol.io/
- SQLite C API: https://sqlite.org/c3ref/intro.html
- pybind11: https://pybind11.readthedocs.io/
- Ollama: https://ollama.com/
- Streamlit: https://docs.streamlit.io/
- Docker: https://docs.docker.com/
