#!/usr/bin/env bash
# Stryga Lab Permanent Termux Workflow Watchdog:
# - Prints live per-job counts (ok / run / queue / fail / max_setup_s)
# - Automatically detects ANY job stalled > 270s in Setup and runs `gh run rerun --failed`
#   (preserving ALL green sets and shards!) up to 4 self-heals.
# - Auto-downloads bundle artifacts to Downloads/ and copies report to clipboard.
#
# Usage:
#   bash v24/run_episode_watchdog.sh <workflow.yml> [episode_json] [artifact_name]
#   bash v24/run_episode_watchdog.sh --watch <run_id> [artifact_name]
set -euo pipefail

REPO_SLUG="rudrarajkumar/toon-studio"
DL_ROOT="$HOME/storage/downloads"
[ -d "$DL_ROOT" ] || DL_ROOT="$HOME/downloads"
TMP_WORK="${TMPDIR:-$HOME/.tmp}/stryga_watchdog"
mkdir -p "$TMP_WORK"
REPORT_FILE="$TMP_WORK/watchdog_report.txt"
: > "$REPORT_FILE"

log() { echo "[$(date +%H:%M:%S)] $1" | tee -a "$REPORT_FILE"; }
copy_report() {
  if command -v termux-clipboard-set >/dev/null 2>&1; then
    termux-clipboard-set < "$REPORT_FILE" || true
  fi
}
trap 'log "[FAILED] Line $LINENO"; copy_report' ERR

ARTIFACT_NAME="kito-5min-episode-bundle"
EP_JSON=""
if [ "${1:-}" = "--watch" ]; then
  RUN_ID="$2"
  ARTIFACT_NAME="${3:-kito-5min-episode-bundle}"
  EP_JSON="${4:-}"
else
  WF="${1:-kito_multiset_parallel_18fps.yml}"
  EP_JSON="${2:-}"
  ARTIFACT_NAME="${3:-kito-5min-episode-bundle}"
  if [ -n "$EP_JSON" ]; then
    gh workflow run "$WF" -R "$REPO_SLUG" -f episode_json="$EP_JSON" </dev/null
  else
    gh workflow run "$WF" -R "$REPO_SLUG" </dev/null
  fi
  sleep 6
  RUN_ID="$(gh run list -R "$REPO_SLUG" --workflow "$WF" -L 1 --json databaseId -q '.[0].databaseId' </dev/null)"
fi

log "Watching Run ID: $RUN_ID (auto-heal enabled for Setup stalls > 270s)"
HEALS=0
MAX_HEALS=4

while true; do
  JSON_DATA="$(gh run view "$RUN_ID" -R "$REPO_SLUG" --json status,conclusion,jobs </dev/null)"
  PARSE_OUT="$(python3 - "$JSON_DATA" <<'PYEOF'
import json, sys
from datetime import datetime, timezone

d = json.loads(sys.argv[1])
st = d.get("status", "")
conc = d.get("conclusion") or ""
jobs = d.get("jobs") or []
now = datetime.now(timezone.utc)

done = sum(1 for j in jobs if j.get("status") == "completed" and j.get("conclusion") == "success")
fail = sum(1 for j in jobs if j.get("status") == "completed" and j.get("conclusion") not in ("success", "skipped", None))
runn = sum(1 for j in jobs if j.get("status") == "in_progress")
queu = sum(1 for j in jobs if j.get("status") == "queued")

stalled_job = ""
max_setup_s = 0
for j in jobs:
    if j.get("status") != "in_progress":
        continue
    for s in (j.get("steps") or []):
        if s.get("status") == "in_progress" and "setup" in (s.get("name") or "").lower():
            t0 = s.get("startedAt")
            if t0:
                dt = int((now - datetime.fromisoformat(t0.replace("Z", "+00:00"))).total_seconds())
                if dt > max_setup_s:
                    max_setup_s = dt
                if dt >= 270:
                    stalled_job = f"{j.get('name')} ({dt}s in {s.get('name')})"

print(f"{st}:{conc}|{done}|{runn}|{queu}|{fail}|{max_setup_s}|{stalled_job}")
PYEOF
  )"

  IFS='|' read -r STATE DONE RUNN QUEU FAIL MAX_SETUP STALLED <<< "$PARSE_OUT"
  log "Run $RUN_ID | $STATE | ok=$DONE run=$RUNN queue=$QUEU fail=$FAIL | max_setup=${MAX_SETUP}s"

  if [ -n "$STALLED" ] && [ "$HEALS" -lt "$MAX_HEALS" ]; then
    HEALS=$((HEALS + 1))
    log "[AUTO-HEAL $HEALS/$MAX_HEALS] Detected stalled setup: $STALLED — cancelling & rerunning failed jobs only!"
    gh run cancel "$RUN_ID" -R "$REPO_SLUG" </dev/null || true
    while true; do
      CS="$(gh run view "$RUN_ID" -R "$REPO_SLUG" --json status -q '.status' </dev/null)"
      [ "$CS" = "completed" ] && break
      sleep 5
    done
    gh run rerun "$RUN_ID" -R "$REPO_SLUG" --failed </dev/null
    sleep 10
    continue
  fi

  case "$STATE" in
    completed:success) break ;;
    completed:*)
      FAIL_LOG="$(gh run view "$RUN_ID" -R "$REPO_SLUG" --log-failed </dev/null 2>&1 || true)"
      if echo "$FAIL_LOG" | grep -Eq "Traceback \(most recent call last\)|KeyError:|AttributeError:|NameError:|SyntaxError:|TypeError:|ValueError:|AssertionError:|FileNotFoundError:|ModuleNotFoundError:|Error: script failed"; then
        log "[CODE ERROR] Deterministic Python traceback detected (no blind rerun)."
        if [ -f "$HOME/.stryga_ai.env" ] || [ -n "${GEMINI_API_KEY:-}" ] || [ -n "${OPENROUTER_API_KEY:-}" ]; then
          if [ "${AI_HEALS:-0}" -lt 2 ]; then
            AI_HEALS=$(( ${AI_HEALS:-0} + 1 ))
            log "[AI-HEAL $AI_HEALS/2] Invoking guarded AI self-healer on Run $RUN_ID..."
            if python3 "$HOME/toon-studio/v24/ai_self_heal.py" --repo-dir "$HOME/toon-studio" --fix-run "$RUN_ID" --repo-slug "$REPO_SLUG" && [ -n "$(git -C "$HOME/toon-studio" status --porcelain)" ]; then
              git -C "$HOME/toon-studio" add -u
              git -C "$HOME/toon-studio" commit -m "ai-heal: auto-fix traceback from run $RUN_ID"
              git -C "$HOME/toon-studio" -c http.version=HTTP/1.1 push origin main </dev/null
              if [ -n "${EP_JSON:-}" ]; then
                gh workflow run kito_multiset_parallel_18fps.yml -R "$REPO_SLUG" -f episode_json="$EP_JSON" </dev/null
              else
                gh workflow run kito_multiset_parallel_18fps.yml -R "$REPO_SLUG" </dev/null
              fi
              sleep 6
              RUN_ID="$(gh run list -R "$REPO_SLUG" --workflow kito_multiset_parallel_18fps.yml -L 1 --json databaseId -q '.[0].databaseId' </dev/null)"
              log "[AI-HEAL $AI_HEALS/2] Pushed verified fix! Now watching new Run ID: $RUN_ID"
              continue
            fi
          fi
        fi
        echo "$FAIL_LOG" | tail -n 60 | tee -a "$REPORT_FILE"
        copy_report
        exit 1
      fi
      if [ "$HEALS" -lt "$MAX_HEALS" ] && [ "$FAIL" -gt 0 ] && [ "$FAIL" -le 2 ] && [ "$DONE" -gt 0 ]; then
        HEALS=$((HEALS + 1))
        log "[AUTO-HEAL $HEALS/$MAX_HEALS] Transient runner failure ($FAIL failed, no code traceback) — rerunning failed jobs only!"
        gh run rerun "$RUN_ID" -R "$REPO_SLUG" --failed </dev/null
        sleep 10
        continue
      fi
      echo "$FAIL_LOG" | tail -n 60 | tee -a "$REPORT_FILE"
      copy_report
      exit 1
      ;;
  esac
  sleep 15
done

OUT_DIR="$DL_ROOT/stryga_run_${RUN_ID}"
rm -rf "$OUT_DIR" && mkdir -p "$OUT_DIR"
log "Downloading artifact '$ARTIFACT_NAME'..."
gh run download "$RUN_ID" -R "$REPO_SLUG" -n "$ARTIFACT_NAME" -D "$OUT_DIR" </dev/null
while IFS= read -r F; do
  cp -f "$F" "$DL_ROOT/$(basename "$F")"
  log "Saved: Downloads/$(basename "$F") ($(du -h "$F" | cut -f1))"
done < <(find "$OUT_DIR" -type f \( -name "*.mp4" -o -name "*.jpg" -o -name "*.png" \))

REP_F="$(find "$OUT_DIR" -type f -name "*report*.txt" | head -n 1 || true)"
[ -n "$REP_F" ] && cat "$REP_F" | tee -a "$REPORT_FILE"
log "ZERO RUPEES SPENT! Watch Downloads/stryga_kito_5min_livecity_1080p_18fps.mp4 & Downloads/kito_5min_livecity_4sets_qa.jpg!"
copy_report
