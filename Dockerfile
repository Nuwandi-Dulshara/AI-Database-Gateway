FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_PATH=/app/data/retail.db \
    APPROVED_DB_DIR=/app/data \
    LOG_PATH=/app/logs/gateway.log \
    APP_STATE_DB_PATH=/app/logs/app_state.db \
    OLLAMA_HOST=http://ollama:11434 \
    OLLAMA_MODEL=qwen2.5:7b

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    libsqlite3-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/cpp_gateway/ ./backend/cpp_gateway/
RUN cmake -S backend/cpp_gateway -B backend/cpp_gateway/build \
        -DCMAKE_BUILD_TYPE=Release \
        -Dpybind11_DIR="$(python -m pybind11 --cmakedir)" \
    && cmake --build backend/cpp_gateway/build --config Release \
    && cp backend/cpp_gateway/build/db_gateway*.so /app/

COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY tests/ ./tests/
COPY .streamlit/ ./.streamlit/

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/data /app/logs \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

CMD ["sh", "-c", "if [ ! -f \"$DATABASE_PATH\" ]; then python backend/database/seed_data.py --db-path \"$DATABASE_PATH\"; fi && exec streamlit run frontend/app.py --server.port=8501 --server.address=0.0.0.0 --server.headless=true"]

