#!/usr/bin/env bash
set -u
REPO="rudrarajkumar/toon-studio"
DL_DIR="$HOME/storage/downloads"
mkdir -p "$DL_DIR"

CMD="${1:-check}"
ARG2="${2:-}"
AUDIO_RUN="${AUDIO_RUN_ID:-52793217594}"
POLL_CONC=""

copy_clip() {
  local f="$1"
  cat "$f"
  if command -v termux-clipboard-set >/dev/null 2>&1; then
    termux-clipboard-set < "$f" || true
    echo ""
    echo "COPIED REPORT TO TABLET CLIPBOARD: $f"
  fi
}

poll_run() {
  local rid="$1"
  echo "Monitoring Run #$rid (live updates every 10s - safe from screen taps)..."
  while true; do
    local info
    info="$(gh run view "$rid" -R "$REPO" --json status,conclusion -q '"\(.status)|\(.conclusion // "")"' </dev/null 2>/dev/null || echo "unknown|")"
    local st="${info%%|*}"
    local conc="${info##*|}"
    echo "  [$(date '+%H:%M:%S')] Run #$rid -> status=$st conclusion=${conc:-running}"
    if [ "$st" = "completed" ]; then
      POLL_CONC="$conc"
      return 0
    fi
    sleep 10
  done
}

PREV_ID="$(gh run list -R "$REPO" --workflow=powerpod_guard.yml --limit 1 --json databaseId -q '.[0].databaseId // ""' </dev/null 2>/dev/null || echo "")"

case "$CMD" in
  check)
    echo "Dispatching FREE (INR 0.00) PowerPod Guard preflight..."
    gh workflow run powerpod_guard.yml -R "$REPO" -f mode=check_only -f gpu_filter="RTX 4060 Ti" </dev/null
    ;;
  preview)
    echo "Dispatching 5-second 1080p 24 FPS Look-Dev Preview (1 Guarded GPU, ~INR 0.50 + auto-mux audio #$AUDIO_RUN)..."
    gh workflow run powerpod_guard.yml -R "$REPO" \
      -f mode=v24_render_3gpu -f shards=01 -f total_frames=120 \
      -f stop_after_minutes=15 -f disk_gb=20 -f max_wait_minutes=4 -f publish_world_build=true \
      -f audio_run_id="$AUDIO_RUN" -f lang=en </dev/null
    ;;
  full)
    echo "Dispatching FULL 18-Min 3-GPU Independent Guarded Render (GPUs 01,02,03 in parallel)..."
    gh workflow run powerpod_guard.yml -R "$REPO" \
      -f mode=v24_render_3gpu -f shards="01,02,03" -f total_frames=0 \
      -f stop_after_minutes=110 -f disk_gb=20 -f publish_world_build=true \
      -f audio_run_id="$AUDIO_RUN" -f lang=en </dev/null
    ;;
  retry)
    [ -z "$ARG2" ] && { echo "Usage: bash ~/toon-studio/v24/studio.sh retry 02"; exit 1; }
    echo "Retrying ONLY failed GPU shard(s): $ARG2..."
    gh workflow run powerpod_guard.yml -R "$REPO" \
      -f mode=v24_render_3gpu -f shards="$ARG2" -f total_frames=0 \
      -f stop_after_minutes=110 -f disk_gb=20 -f publish_world_build=false \
      -f audio_run_id="$AUDIO_RUN" -f lang=en </dev/null
    ;;
  *)
    echo "Usage: bash ~/toon-studio/v24/studio.sh [check|preview|full|retry 02]"
    exit 1
    ;;
esac

RUN_ID=""
for _ in $(seq 1 20); do
  CAND="$(gh run list -R "$REPO" --workflow=powerpod_guard.yml --limit 1 --json databaseId -q '.[0].databaseId // ""' </dev/null 2>/dev/null || echo "")"
  if [ -n "$CAND" ] && [ "$CAND" != "$PREV_ID" ]; then
    RUN_ID="$CAND"
    break
  fi
  sleep 2
done

if [ -z "$RUN_ID" ]; then
  ERR_F="$DL_DIR/studio_error_report.txt"
  echo "ERROR: Timed out locating dispatched powerpod_guard.yml run." > "$ERR_F"
  copy_clip "$ERR_F"
  exit 1
fi

poll_run "$RUN_ID"
CONC="$POLL_CONC"
OUT_REPORT="$DL_DIR/studio_run_${RUN_ID}_report.txt"
TMP_DL="$HOME/.cache/v24_dl_${RUN_ID}"
rm -rf "$TMP_DL" && mkdir -p "$TMP_DL"

if [ "$CMD" = "check" ]; then
  {
    echo "=== POWERPOD KILL-SWITCH PREFLIGHT REPORT (RUN #$RUN_ID | $CONC) ==="
    gh run view "$RUN_ID" -R "$REPO" --log </dev/null 2>&1 | grep -i -E "balance|inr|offer|rtx|template|error|selected|active|destroy" | tail -n 30
  } > "$OUT_REPORT"
  copy_clip "$OUT_REPORT"
  exit 0
fi

gh run download "$RUN_ID" -R "$REPO" -n v24-3gpu-master-bundle -D "$TMP_DL" </dev/null 2>/dev/null || true
if [ -f "$TMP_DL/v24_3gpu_master_report.txt" ]; then
  cp "$TMP_DL/v24_3gpu_master_report.txt" "$OUT_REPORT"
else
  {
    echo "=== RUN #$RUN_ID FAILED BEFORE SUMMARY ($CONC) ==="
    gh run view "$RUN_ID" -R "$REPO" --log-failed </dev/null 2>&1 | tail -n 90
  } > "$OUT_REPORT"
fi

for mp4 in "$TMP_DL"/*.mp4; do
  [ -f "$mp4" ] || continue
  cp "$mp4" "$DL_DIR/$(basename "$mp4")"
  echo "SAVED FINAL VIDEO TO ANDROID DOWNLOADS: $DL_DIR/$(basename "$mp4")" >> "$OUT_REPORT"
done

rm -rf "$TMP_DL"
copy_clip "$OUT_REPORT"
