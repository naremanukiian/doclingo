#!/usr/bin/env bash
# One-command local start: installs Python deps, prepares the DB, creates demo users + documents, runs the app.
set -euo pipefail
cd "$(dirname "$0")"
command -v tesseract >/dev/null || { echo "Install Tesseract first (see README, step 1)"; exit 1; }
command -v pdftoppm  >/dev/null || { echo "Install Poppler first (see README, step 1)"; exit 1; }
echo "[1/4] Creating Python environment..."
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
echo "[2/4] Installing Python packages (first time: 2-5 minutes, ~150 MB)..."
pip install --progress-bar on -r requirements.txt
echo "[3/4] Preparing the database..."
python manage.py migrate --noinput
if [ ! -f .seeded ]; then
  echo "[4/4] Creating demo users and processing 6 sample documents (about 1 minute)..."
  DOCLINGO_EXECUTION_MODE=sync python manage.py seed_demo && touch .seeded
fi
echo
echo "  Open http://localhost:8000  — sign in as client/client, translator/translator, notary/notary or admin/admin"
echo
python manage.py runserver 0.0.0.0:8000
