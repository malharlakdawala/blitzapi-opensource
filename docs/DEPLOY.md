# Deploy runbook — ICP Prospector

Two pieces: **backend** (FastAPI) on the **Hostinger VPS** via Docker, **frontend** (React SPA) on
**Cloudflare** (Pages or the Workers-assets config in `wrangler.jsonc`). The LLM is Ollama Cloud (an
API), so there is **no model server to host** — the backend container stays light.

```
Cloudflare (static SPA)  ──HTTPS · CORS──▶  FastAPI backend (Hostinger VPS :8000, behind HTTPS)
  VITE_API_BASE ─────────────────────────────┘
```

---

## 1. Backend → Hostinger VPS (Docker)

**Needs from you:** SSH access to the VPS, and `backend/.env` populated (or a Doppler service token).

```bash
# on the VPS
git clone https://github.com/malharlakdawala/salesboutique_ICP.git
cd salesboutique_ICP

# secrets — either copy your working .env up, or create it from the template:
#   cp backend/.env.example backend/.env  && edit it
# required keys: BLITZ_API_KEY, MV_API_KEY, OLLAMA_API_KEY (+ OLLAMA_MODEL=qwen3.5:cloud),
#   DATABASE_URL (Supabase URI), ALLOWED_ORIGINS (your Cloudflare URL), APP_API_KEY (optional),
#   GOOGLE_SERVICE_ACCOUNT_JSON (inline JSON string OR a mounted file path), GOOGLE_SHEET_ID (optional)

docker compose up -d --build
docker compose logs -f backend        # watch it boot; healthcheck hits /api/enums
```

The API now listens on `:8000`. Run checkpoints + the local-xlsx fallback persist in the `icp_data`
volume, so a container restart resumes in-flight pulls.

**Doppler option (no .env on the box):** set a service token and change the compose `command` to
`doppler run -- uvicorn app.main:app --host 0.0.0.0 --port 8000`, passing `DOPPLER_TOKEN` through.

### HTTPS + reverse proxy
Point a subdomain (e.g. `api.<yourdomain>`) at the VPS and terminate TLS with Caddy or Nginx in
front of `:8000`. Minimal Caddy:
```
api.yourdomain.com {
    reverse_proxy localhost:8000
}
```
Set `ALLOWED_ORIGINS` to the exact Cloudflare frontend origin (comma-separated if more than one).

---

## 2. Frontend → Cloudflare

**Needs from you:** a Cloudflare account (and `wrangler login`, which is interactive).

The SPA only needs `VITE_API_BASE` (the public backend URL, e.g. `https://api.yourdomain.com`) and
an optional `VITE_API_KEY` — neither is secret.

**Option A — Cloudflare Pages (recommended, simplest):**
```bash
cd frontend
echo "VITE_API_BASE=https://api.yourdomain.com" > .env.production
npm ci && npm run build            # outputs frontend/dist
npx wrangler pages deploy dist --project-name salesboutique-icp
```
Or connect the GitHub repo in the Pages dashboard with build command `npm run build`, output dir
`frontend/dist`, and set `VITE_API_BASE` as a Pages environment variable.

**Option B — Workers static assets** (`wrangler.jsonc` is already set to serve `frontend/dist`):
```bash
cd frontend && npm ci && npm run build
cd .. && npx wrangler deploy
```

---

## 3. Post-deploy smoke check
```bash
curl https://api.yourdomain.com/api/enums            # 200 + enum JSON
# open the Cloudflare URL, run a TAM count, then a small goal=5 pull, confirm the sheet fills.
```

---

## 4. Still outstanding before a client-facing "done"
- **Google service-account JSON** not yet provided → output currently falls back to a local `.xlsx`.
  Paste the JSON into `GOOGLE_SERVICE_ACCOUNT_JSON` (inline) or mount the file, and share the target
  Google Sheet **and** the blocklist sheet (`1BGSGkJ…`) with the service-account `client_email`.
- Confirm the Hostinger subdomain + TLS, and the exact Cloudflare origin for `ALLOWED_ORIGINS`.
