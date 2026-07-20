# ICP Prospector backend — FastAPI on Uvicorn.
# LLM is Ollama Cloud (an API), so no model runs in this container — it stays light.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# deps first for layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# app code
COPY . .

# persisted run checkpoints / local-xlsx fallback live here (mount a volume in compose)
RUN mkdir -p data/jobs data/runs

EXPOSE 8000

# Secrets come from the environment (docker-compose env_file, -e, or a Doppler service token —
# see docs/DEPLOY.md). config.py reads them via pydantic BaseSettings.
# Bind to $PORT when the platform provides one (Railway/Render/etc.); fall back to 8000 locally.
# --workers 1 is REQUIRED: the app is single-heavy-run-by-design (asyncio in-process run-lock +
# in-memory job registry). Multiple workers = split state = status flicker + the lock stops working.
# Concurrency within a run is async (one event loop drives many concurrent Blitz/MV/LLM calls).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
