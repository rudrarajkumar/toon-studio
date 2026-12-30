#!/usr/bin/env bash
set -uo pipefail

REPO="rudrarajkumar/toon-studio"
REPO_DIR="${REPO_DIR:-$HOME/toon-studio}"
WORKFLOW="${1:-threejs_lookdev.yml}"
MODE="${2:-factoryqa}"
TARGET_PNG="${3:-qa_part3_silhouettes_v1.png}"
COMMIT_MSG="${4:-chore: automated Termux CI update}"
shift 4 || true
FILES_TO_ADD=("$@")

TMP_BASE="${TMPDIR:-$HOME/.cache}"
mkdir -p "$TMP_BASE" "$HOME/storage/downloads" 2>/dev/null || true
STEP_LOG="$TMP_BASE/toon_ci_step.log"
ERR_FILE="$HOME/storage/downloads/last_ci_error.txt"

copy_error_to_clipboard() {
  local title="$1"
  local body="$2"
  local report
  report="$(printf "=== TOON-STUDIO ERROR REPORT ===\nStage: %s\nTime: %s\nRepo: %s\n\n%s\n" \
    "$title" "$(date '+%Y-%m-%d %H:%M:%S')" "$REPO" "$body")"

  printf "%s\n" "$report" > "$ERR_FILE" 2>/dev/null || true

  # Android 14+ W^X fix for termux-am clipboard bridge
  if [ -n "${PREFIX:-}" ] && [ -f "$PREFIX/libexec/termux-am/am.apk" ]; then
    chmod 400 "$PREFIX/libexec/termux-am/am.apk" 2>/dev/null || true
  fi

  echo ""
  echo "❌ FAILED AT: $title"
  if command -v termux-clipboard-set >/dev/null 2>&1; then
    if printf "%s" "$report" | timeout 4 termux-clipboard-set 2>/dev/null; then
      echo "📋 Error log AUTOMATICALLY COPIED TO CLIPBOARD — just paste it into Gemini."
      echo "📄 Backup saved: $ERR_FILE"
      return 0
    fi
  fi
  echo "⚠️ Clipboard bridge unavailable (make sure Termux:API app is installed from the same store as Termux)."
  echo "📄 Full error log saved to: $ERR_FILE"
}

run_checked() {
  local label="$1"
  shift
  echo "▶ $label"
  if "$@" >"$STEP_LOG" 2>&1; then
    cat "$STEP_LOG"
    return 0
  else
    local rc=$?
    cat "$STEP_LOG"
    copy_error_to_clipboard "$label (exit $rc)" "$(tail -n 120 "$STEP_LOG")"
    exit "$rc"
  fi
}

# Step 1: Local preflight checks (graceful fallback if Termux node still needs full pkg upgrade)
if node -v >/dev/null 2>&1; then
  echo "✅ Local Node OK: $(node -v)"
  for f in "${FILES_TO_ADD[@]}"; do
    case "$f" in
      *.js|*.mjs)
        run_checked "Syntax check $f" node --check "$REPO_DIR/$f"
        ;;
      *.json)
        run_checked "JSON check $f" node -e "JSON.parse(require('fs').readFileSync('$REPO_DIR/$f','utf8')); console.log('$f OK')"
        ;;
    esac
  done
else
  echo "⚠️ Local Termux node still missing a shared library; skipping local JS check (GitHub Actions Node 22 will verify)."
  if command -v python3 >/dev/null 2>&1; then
    for f in "${FILES_TO_ADD[@]}"; do
      case "$f" in
        *.json) run_checked "JSON check $f" python3 -m json.tool "$REPO_DIR/$f" ;;
      esac
    done
  fi
fi

# Step 2: Stage, commit & resilient HTTP/1.1 push
if [ "${#FILES_TO_ADD[@]}" -gt 0 ]; then
  run_checked "Git add" git -C "$REPO_DIR" add "${FILES_TO_ADD[@]}"
fi
git -C "$REPO_DIR" status --short
if ! git -C "$REPO_DIR" diff --cached --quiet; then
  run_checked "Git commit" git -C "$REPO_DIR" commit -m "$COMMIT_MSG"
else
  echo "ℹ️ No new local diff to commit; proceeding to push & CI."
fi

PUSH_OK=0
for attempt in 1 2 3; do
  echo "▶ Git push (attempt $attempt/3)"
  if git -C "$REPO_DIR" -c http.version=HTTP/1.1 push origin main >"$STEP_LOG" 2>&1; then
    cat "$STEP_LOG"
    PUSH_OK=1
    break
  fi
  cat "$STEP_LOG"
  sleep 3
done
if [ "$PUSH_OK" -ne 1 ]; then
  copy_error_to_clipboard "Git push failed after 3 attempts" "$(tail -n 80 "$STEP_LOG")"
  exit 1
fi

# Step 3: Trigger workflow & locate exact NEW run ID
PREV_ID="$(gh run list -R "$REPO" --workflow "$WORKFLOW" -L 1 --json databaseId -q '.[0].databaseId' 2>/dev/null || echo "")"
GH_FIELDS=(-f "mode=$MODE")
if [ -n "${WORKFLOW_FIELDS:-}" ]; then
  for kv in $WORKFLOW_FIELDS; do
    GH_FIELDS+=(-f "$kv")
  done
fi
run_checked "Trigger GitHub Actions ($WORKFLOW mode=$MODE ${WORKFLOW_FIELDS:-})" \
  gh workflow run "$WORKFLOW" -R "$REPO" "${GH_FIELDS[@]}"

echo "⏳ Waiting for GitHub to register new run..."
RUN_ID=""
for _ in $(seq 1 20); do
  sleep 3
  CAND_ID="$(gh run list -R "$REPO" --workflow "$WORKFLOW" -L 1 --json databaseId -q '.[0].databaseId' 2>/dev/null || echo "")"
  if [ -n "$CAND_ID" ] && [ "$CAND_ID" != "$PREV_ID" ]; then
    RUN_ID="$CAND_ID"
    break
  fi
done

if [ -z "$RUN_ID" ]; then
  copy_error_to_clipboard "Timed out waiting for new GitHub Actions run ID" \
    "$(gh run list -R "$REPO" --workflow "$WORKFLOW" -L 5 2>&1)"
  exit 1
fi

echo ""
echo "🚀 LIVE GITHUB PROGRESS — Run #$RUN_ID"
echo "🔗 https://github.com/$REPO/actions/runs/$RUN_ID"
echo ""

# Step 4: Live streaming progress from GitHub Actions + auto-clipboard on CI failure
if ! gh run watch "$RUN_ID" -R "$REPO" --interval 3 --exit-status; then
  echo ""
  echo "🔍 Fetching failed GitHub Actions logs for run $RUN_ID..."
  FAILED_LOG="$(gh run view "$RUN_ID" -R "$REPO" --log-failed 2>&1 | tail -n 120)"
  echo "$FAILED_LOG"
  copy_error_to_clipboard "GitHub Actions Run #$RUN_ID FAILED ($WORKFLOW mode=$MODE)" "$FAILED_LOG"
  exit 1
fi

# Step 5: Download artifact & copy target PNG straight to Android Downloads
OUT_DIR="$HOME/storage/downloads/${MODE}_qa"
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
run_checked "Download artifact from run #$RUN_ID" \
  gh run download "$RUN_ID" -R "$REPO" -D "$OUT_DIR"

FOUND_PNG="$(find "$OUT_DIR" -name "$TARGET_PNG" -type f | head -n 1)"
if [ -z "$FOUND_PNG" ]; then
  ALL_FILES="$(find "$OUT_DIR" -maxdepth 4 -type f 2>&1)"
  copy_error_to_clipboard "Expected PNG ($TARGET_PNG) missing from run #$RUN_ID" "$ALL_FILES"
  exit 1
fi

cp "$FOUND_PNG" "$HOME/storage/downloads/$TARGET_PNG"
echo ""
echo "✅ ALL DONE (₹0.00 spent)!"
ls -lh "$HOME/storage/downloads/$TARGET_PNG"
