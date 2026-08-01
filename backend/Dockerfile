# BlitzProspector — single-container image: builds the React frontend, then serves it and the
# FastAPI backend from one Python process. `docker compose up --build` is the entire setup.

FROM node:20-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# deps first for layer caching
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# app code
COPY backend/ .

# built frontend, served by StaticFiles (see app/main.py)
COPY --from=frontend-build /frontend/dist ./frontend_dist

# persisted run checkpoints / local-xlsx fallback live here (mount a volume in compose)
RUN mkdir -p data/jobs data/runs

EXPOSE 8000

# Bind to $PORT when the platform provides one (Railway/Render/etc.); fall back to 8000 locally.
# --workers 1 is REQUIRED: the app is single-heavy-run-by-design (asyncio in-process run-lock +
# in-memory job registry). Multiple workers = split state = status flicker + the lock stops working.
# Concurrency within a run is async (one event loop drives many concurrent Blitz/verifier calls).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
