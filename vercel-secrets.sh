#!/usr/bin/env bash
# vercel-secrets.sh — put the hosted app's secrets into Vercel (production), straight from local files.
# Nothing is printed. Run from the repo root after `vercel link`:
#
#   ./vercel-secrets.sh path/to/web-client-secret.json
#
# Sets: GEMINI_API_KEY and SDF_READONLY_DB_URL (from .env), GOOGLE_CLIENT_SECRET_JSON (the Google "Web application"
# OAuth client file), WUT_TOKEN_KEY (a new random key that encrypts the stored Google tokens; only set if missing,
# because changing it signs everyone out).
set -euo pipefail
cd "$(dirname "$0")"

secret_file="${1:-}"
if [[ -z "$secret_file" || ! -f "$secret_file" ]]; then
  echo "Usage: $0 path/to/web-client-secret.json   (the Web application client downloaded from Google Cloud)"
  exit 1
fi
.venv/bin/python - "$secret_file" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
if "web" not in d:
    sys.exit("That file is not a Web application client (it has no \"web\" section). Create a Web application OAuth client.")
EOF

add() {   # add NAME (value on stdin), replacing any old value
  vercel env add "$1" -e production --sensitive --force -y >/dev/null
  echo "set $1"
}

env_value() {
  .venv/bin/python -c "import sys; from dotenv import dotenv_values; v = dotenv_values('.env').get(sys.argv[1]); sys.stdout.write(v or ''); sys.exit(0 if v else 1)" "$1"
}

env_value GEMINI_API_KEY | add GEMINI_API_KEY
env_value SDF_READONLY_DB_URL | add SDF_READONLY_DB_URL
.venv/bin/python -c "import json,sys; sys.stdout.write(json.dumps(json.load(open(sys.argv[1]))))" "$secret_file" | add GOOGLE_CLIENT_SECRET_JSON

if vercel env ls production 2>/dev/null | grep -q '^ *WUT_TOKEN_KEY '; then
  echo "keep WUT_TOKEN_KEY (already set)"
else
  .venv/bin/python -c "import sys; from cryptography.fernet import Fernet; sys.stdout.write(Fernet.generate_key().decode())" | add WUT_TOKEN_KEY
fi

echo "Done. Redeploy to use them:  vercel deploy --prod"
