# Sales Boutique — ICP Prospector (Python)

An Apollo-style lead-sourcing tool for Sales Boutique. Search people/companies via **BlitzAPI**,
classify against an **ICP** (with clear misfit reasons), enrich company + email data, find
same-company colleagues (buyer personas), verify emails with **MillionVerifier**, and write the
results to **Google Sheets** — built to run memory-safely for 20k-lead searches.

This is a ground-up Python rebuild of the previous n8n workflow, which suffered OOM/memory
crashes at volume and an over-strict ICP filter (900 passing leads collapsing to ~100). The ICP
scoring rules are ported from the n8n logic; the known bugs are fixed (see `docs/PORT_NOTES.md`).

## Architecture

```
Cloudflare Pages (static SPA)  ──HTTPS/CORS──▶  FastAPI backend (Hostinger VPS)
  Apollo-style search UI                          ├─ /api (search, presets, blocklist, runs)
                                                   ├─ background worker (chunked pipeline)
                                                   ├─ SQLite (runs, presets, blocklists)
                                                   ├─ Ollama (local LLM classify/normalize)
                                                   └─ Blitz · MillionVerifier · Google Sheets
```

## Quick start (backend, local)

```bash
cd backend
python -m venv .venv && . .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                # fill in the keys
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the API.

## Environment

See `backend/.env.example`. You must supply: `BLITZ_API_KEY`, `MV_API_KEY`,
`GOOGLE_SERVICE_ACCOUNT_JSON` (+ share the target Sheet with the service-account email), and a
running **Ollama** with a model pulled (`OLLAMA_MODEL`).

## Tests

```bash
cd backend && pytest -q
```

## Secrets with Doppler (recommended)

The backend reads all config from environment variables (Pydantic settings), so Doppler works with
zero code changes — it just injects the vars. Env vars override `.env`, so Doppler always wins.

```bash
# one-time
winget install doppler.doppler          # or: scoop install doppler
doppler login
cd backend && doppler setup             # pick/create project "salesboutique-icp", config "dev"

# add secrets (or paste them in the Doppler dashboard)
doppler secrets set BLITZ_API_KEY=... MV_API_KEY=... OLLAMA_API_KEY=...
# store the WHOLE Google service-account JSON as ONE secret (code accepts inline JSON):
doppler secrets set GOOGLE_SERVICE_ACCOUNT_JSON='{"type":"service_account", ... }'

# run with secrets injected (no .env needed)
doppler run -- uvicorn app.main:app --reload --port 8000
```

- **Server/VPS:** create a Doppler *service token* and run `DOPPLER_TOKEN=dp.st.xxx doppler run -- uvicorn ...`
  (or in the Docker entrypoint / systemd unit).
- **Frontend (Cloudflare Pages):** the frontend only needs `VITE_API_BASE` (+ optional `VITE_API_KEY`),
  which aren't secret — set them in the Pages dashboard, or use Doppler's Cloudflare Pages integration to sync.
- `GOOGLE_SERVICE_ACCOUNT_JSON` may be a **file path** (local) or the **raw JSON string** (Doppler).

## Deployment

- **Backend + Ollama**: Docker on the Hostinger VPS (`docker-compose.yml`).
- **Frontend**: `frontend/` builds to a static bundle for Cloudflare Pages; set `VITE_API_BASE`.

See `docs/PORT_NOTES.md` for the mapping from old n8n nodes to Python modules and the QA log.
