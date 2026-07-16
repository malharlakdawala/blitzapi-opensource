#!/usr/bin/env bash
# One-time Doppler setup for the backend.
# PREREQUISITE (interactive, run it yourself once):   doppler login
#
# Then run this from the backend/ folder:             bash scripts/doppler_setup.sh
set -e
cd "$(dirname "$0")/.."   # -> backend/

# 1) create the project (ignore error if it already exists) and pick the dev config
doppler projects create salesboutique-icp 2>/dev/null || true
doppler setup --no-interactive -p salesboutique-icp -c dev

# 2) import every key from your local .env into Doppler (comments are stripped automatically)
doppler secrets upload .env

# 3) (optional) store the Google service-account JSON as ONE secret (the code accepts inline JSON)
if [ -f google_service_account.json ] && ! grep -q PASTE_ME google_service_account.json; then
  doppler secrets set GOOGLE_SERVICE_ACCOUNT_JSON="$(cat google_service_account.json)"
fi

echo
echo "Doppler ready. Run the API with secrets injected (no .env needed):"
echo "    doppler run -- uvicorn app.main:app --reload --port 8000"
