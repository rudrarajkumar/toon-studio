#!/usr/bin/env bash
# Usage: bash v24/safe_push.sh "commit message" [episode_json]
set -euo pipefail

REPO_DIR="$HOME/toon-studio"
MSG="${1:-chore: verified studio update}"
EP_JSON="${2:-}"

echo "[SAFE-PUSH] Running local contract check + AI pre-push auto-fix..."
if [ -n "$EP_JSON" ]; then
  python3 "$REPO_DIR/v24/ai_self_heal.py" --repo-dir "$REPO_DIR" --episode "$EP_JSON" --check --autofix
else
  python3 "$REPO_DIR/v24/ai_self_heal.py" --repo-dir "$REPO_DIR" --check --autofix
fi

git -C "$REPO_DIR" add -A
git -C "$REPO_DIR" commit -m "$MSG" || true
git -C "$REPO_DIR" -c http.version=HTTP/1.1 push origin main </dev/null
echo "[SAFE-PUSH] Verified & pushed cleanly to main!"
