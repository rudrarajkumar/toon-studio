#!/usr/bin/env python3
"""
Dedicated Visual-Only PowerPod Kill-Switch Guard (900p @ 15-20 FPS, Fast-Boot Smart Ranking).
  - AUTO GPU ranking: pins proven fast hosts + EU/NA >=99.5% reliability + high bandwidth + speed/INR.
  - Aggressive 3-min cold-pull boot timeout with 3-host automatic failover (INR 0 compute during boot).
  - Renders JPEG Q95 + hold_pan skipping -> fast shard pack transfer -> instant GPU destroy.
  - Free GitHub CPU handles zoompan holds & 900p->1080p Lanczos upscale.
"""
import json
import os
import select
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import powerpod_ci  # noqa: E402

PROVEN_FAST_OFFER_IDS = {
    14682905181255,   # United Kingdom, GB RTX 4070 12GB (15/hr, 99.7% rel, verified NVIDIA EGL)
    213211054759111,  # Indiana, US RTX 4070 12GB (13/hr, 99.4% rel)
    89968620710828,   # New Brunswick, CA RTX 3060 (9/hr)
    234336640675139,  # Poland, PL RTX 3060 (10/hr)
}

BLACKLIST_OFFER_IDS = {"105396717938443", "26071284955232", 
    58936607079966,   # Docker daemon "No such container"
    193278236300766,  # Boot timeout
    153858616307206,  # Boot timeout
    173682559738817,  # Slow South Korea cold pull (job-614)
}

POWERPOD_BOOT_STATES = {
    "requested", "pending", "creating", "queued",
    "booting", "starting", "provisioning", "pulling",
    "settling", "attaching_key",
}

FATAL_BOOT_ERRORS = (
    "no such container", "error response from daemon", "manifest unknown",
    "pull access denied", "no space left", "failed to create", "insufficient",
)

FAST_REGION_TOKENS = (
    ", ca", "quebec", "new brunswick", "ontario",
    ", pl", "poland", ", gb", ", uk", "united kingdom",
    ", us", "united states", ", de", "germany",
    ", nl", "netherlands", ", fr", "france",
    ", fi", "finland", ", se", "sweden",
)

POD_SCRIPT_TEMPLATE = r"""#!/usr/bin/env bash
set -uo pipefail
T0="$(date +%s)"
mkdir -p /tmp/vis_work /tmp/vis_frames /tmp/vis_out /tmp/blender41

echo "[POD s__SHARD_ID__] 1. NVIDIA Hardware Gate..."
if ! nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; then
  echo "GUARD_CODE=E_NO_NVIDIA" >&2
  exit 21
fi

echo "[POD s__SHARD_ID__] 2. Fast-Start Parallel Streaming: Blender 4.1.1 + v8_studio.blend + Minimal EGL Libs..."
# Stream-extract Blender 4.1.1 (EEVEE Legacy = 4x faster than 4.3!) directly from curl -> tar in parallel!
(
  OK=0
  if command -v zstd >/dev/null 2>&1; then
    ZST_URL="https://github.com/rudrarajkumar/toon-studio/releases/download/assets-v1/blender-4.1.1-linux-x64.tar.zst"
    if curl -fsSL --connect-timeout 12 --max-time 90 --retry 2 "$ZST_URL" | tar --use-compress-program=zstd -xf - -C /tmp/blender41 --strip-components=1; then
      [ -x /tmp/blender41/blender ] && OK=1
    fi
    [ "$OK" -eq 1 ] || rm -rf /tmp/blender41/*
  fi
  if [ "$OK" -eq 0 ]; then
    for URL in \
      "https://download.blender.org/release/Blender4.1/blender-4.1.1-linux-x64.tar.xz" \
      "https://ftp.nluug.nl/pub/graphics/blender/release/Blender4.1/blender-4.1.1-linux-x64.tar.xz" \
      "https://mirrors.ocf.berkeley.edu/blender/release/Blender4.1/blender-4.1.1-linux-x64.tar.xz"
    do
      if curl -fsSL --connect-timeout 15 --max-time 180 --retry 2 "$URL" | tar -xJ -C /tmp/blender41 --strip-components=1; then
        if [ -x /tmp/blender41/blender ]; then
          OK=1
          break
        fi
      fi
      rm -rf /tmp/blender41/*
    done
  fi
  [ "$OK" -eq 1 ] || echo "BLENDER_DL_ERR" > /tmp/vis_dl_err
) &
PID_BL=$!

(
  curl -fsSL --connect-timeout 15 --max-time 150 --retry 3 -o /tmp/vis_work/scene.blend "__BLEND_URL__" \
    || echo "BLEND_DL_ERR" > /tmp/vis_dl_err
) &
PID_BLEND=$!

# Skip slow apt-get completely if runtime EGL/X11/FFmpeg libs already exist on the box!
NEED_APT=0
command -v ffmpeg >/dev/null 2>&1 || NEED_APT=1
for LIB in libEGL.so.1 libGL.so.1 libXi.so.6 libXrender.so.1 libXxf86vm.so.1 libXfixes.so.3 libSM.so.6 libxkbcommon.so.0; do
  if ! ldconfig -p 2>/dev/null | grep -q "$LIB"; then
    NEED_APT=1
    break
  fi
done
if [ "$NEED_APT" -eq 1 ]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg xz-utils libglvnd0 libegl1 libgl1 libx11-6 libxi6 libxrender1 libxkbcommon0 libsm6 libxxf86vm1 libxfixes3 libglu1-mesa >/dev/null 2>&1 || true
else
  echo "[POD s__SHARD_ID__] All EGL/X11/FFmpeg libs preinstalled — skipped apt-get!"
fi

wait "$PID_BLEND" || true
wait "$PID_BL" || true

if [ -f /tmp/vis_dl_err ] || [ ! -s /tmp/vis_work/scene.blend ]; then
  echo "GUARD_CODE=E_BLEND_DOWNLOAD" >&2
  cat /tmp/vis_dl_err 2>/dev/null >&2 || true
  exit 24
fi
BLENDER_BIN="/tmp/blender41/blender"
if [ ! -x "$BLENDER_BIN" ]; then
  echo "GUARD_CODE=E_NO_BLENDER" >&2
  exit 22
fi

SETUP_SEC="$(( $(date +%s) - T0 ))"
echo "[POD s__SHARD_ID__] Setup ready in ${SETUP_SEC}s! Blender: $("$BLENDER_BIN" --version | head -n 1)"
ls -lh /tmp/vis_work/scene.blend

# Strict NVIDIA Headless EGL environment (instant start, ZERO hanging eglinfo probe!)
unset DISPLAY
export NVIDIA_DRIVER_CAPABILITIES="${NVIDIA_DRIVER_CAPABILITIES:-compute,utility,graphics}"
if [ -f /usr/share/glvnd/egl_vendor.d/10_nvidia.json ]; then
  export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
  export __GLX_VENDOR_LIBRARY_NAME=nvidia
fi
echo "[POD s__SHARD_ID__] EGL Env: CAP=$NVIDIA_DRIVER_CAPABILITIES | VENDOR=${__EGL_VENDOR_LIBRARY_FILENAMES:-default}"

echo "[POD s__SHARD_ID__] 3. Immediate Render Start: f__START_FRAME__..f__END_FRAME__ @ __WIDTH__x__HEIGHT__ __FPS__fps (Blender 4.1.1 EEVEE Legacy, samples=__SAMPLES__)..."
"$BLENDER_BIN" -b --factory-startup --python-exit-code 1 \
  --python /tmp/vis_work/visual_render_worker.py -- \
  --blend /tmp/vis_work/scene.blend __SHOTLIST_ARG__ \
  --start __START_FRAME__ --end __END_FRAME__ --fps __FPS__ \
  --samples __SAMPLES__ --width __WIDTH__ --height __HEIGHT__ \
  --out-dir /tmp/vis_frames \
  > /tmp/vis_blender.log 2>&1 &
BPID=$!

START_TS="$(date +%s)"
LAST_PROG_TS="$START_TS"
LAST_COUNT=0
STALL_CODE=""

while kill -0 "$BPID" 2>/dev/null; do
  sleep 4
  NOW="$(date +%s)"
  CUR_COUNT="$(find /tmp/vis_frames -maxdepth 1 \( -name "*.jpg" -o -name "*.png" \) 2>/dev/null | wc -l | tr -d "[:space:]")"
  if [ "$CUR_COUNT" -gt "$LAST_COUNT" ]; then
    if [ "$LAST_COUNT" -eq 0 ]; then
      GPU_STAT="$(nvidia-smi --query-gpu=name,utilization.gpu,memory.used --format=csv,noheader 2>/dev/null | head -n 1 || true)"
      echo "[POD s__SHARD_ID__] Frame1 GPU Live: $GPU_STAT"
      grep -iE "Frame1_GPU_Gate|rig culling|llvmpipe|softpipe|EGL_BAD_MATCH" /tmp/vis_blender.log 2>/dev/null | head -n 6 || true
      if grep -qiE "llvmpipe|softpipe|swrast|EGL_BAD_MATCH" /tmp/vis_blender.log 2>/dev/null; then
        echo "GUARD_CODE=E_GPU_CPU_FALLBACK (Blender --debug-gpu fell back to CPU llvmpipe / EGL_BAD_MATCH!)" >&2
        kill -9 "$BPID" 2>/dev/null || true
        STALL_CODE="E_GPU_CPU_FALLBACK"
        break
      fi
    fi
    ELAP="$((NOW - START_TS))"
    echo "[POD s__SHARD_ID__] Progress: $CUR_COUNT GPU frames rendered (${ELAP}s)"
    LAST_COUNT="$CUR_COUNT"
    LAST_PROG_TS="$NOW"
  else
    IDLE="$((NOW - LAST_PROG_TS))"
    if [ "$CUR_COUNT" -eq 0 ] && [ "$((IDLE % 12))" -lt 4 ] && [ "$IDLE" -ge 12 ]; then
      LAST_BL="$(tail -n 2 /tmp/vis_blender.log 2>/dev/null | tr '\n' ' ' | cut -c1-160 || true)"
      echo "[POD s__SHARD_ID__] Waiting for Frame 1 (${IDLE}s/50s): ${LAST_BL:-initializing...}"
    fi
    if [ "$CUR_COUNT" -eq 0 ] && [ "$IDLE" -ge 50 ]; then
      STALL_CODE="E_STARTUP_STALL"
      echo "GUARD_CODE=E_STARTUP_STALL (0 frames after ${IDLE}s)" >&2
      kill -9 "$BPID" 2>/dev/null || true
      break
    elif [ "$CUR_COUNT" -gt 0 ] && [ "$IDLE" -ge 90 ]; then
      STALL_CODE="E_FRAME_STALL"
      echo "GUARD_CODE=E_FRAME_STALL (stalled at frame $CUR_COUNT for ${IDLE}s)" >&2
      kill -9 "$BPID" 2>/dev/null || true
      break
    fi
  fi
done

wait "$BPID"
BRC=$?
if [ "$BRC" -eq 23 ]; then
  echo "GUARD_CODE=E_GPU_CPU_FALLBACK" >&2
  tail -n 35 /tmp/vis_blender.log >&2
  exit 23
fi
if [ -n "$STALL_CODE" ]; then
  tail -n 35 /tmp/vis_blender.log >&2
  exit 25
fi
if [ "$BRC" -ne 0 ]; then
  echo "GUARD_CODE=E_BLENDER_CRASH" >&2
  tail -n 40 /tmp/vis_blender.log >&2
  exit 26
fi
if [ ! -s /tmp/vis_frames/shard_manifest.json ]; then
  echo "GUARD_CODE=E_NO_MANIFEST" >&2
  tail -n 35 /tmp/vis_blender.log >&2
  exit 27
fi
grep "VISUAL-WORKER" /tmp/vis_blender.log || true

echo "[POD s__SHARD_ID__] 4. Fast segment pack (ultrafast animated clips + hold stills)..."
python3 - <<'PYPACK'
import json, shutil, subprocess
from pathlib import Path

fdir = Path("/tmp/vis_frames")
odir = Path("/tmp/vis_out")
manifest = json.loads((fdir / "shard_manifest.json").read_text(encoding="utf-8"))

for seg in manifest.get("segments", []):
    if seg["type"] == "hold_pan":
        shutil.copy2(fdir / seg["file"], odir / seg["file"])
    else:
        fps = int(seg.get("fps", 18))
        pat = str(fdir / seg["glob"])
        out_clip = str(odir / seg["clip_file"])
        r = subprocess.run(
            [
                "ffmpeg", "-y", "-framerate", str(fps), "-pattern_type", "glob", "-i", pat,
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "ultrafast",
                out_clip,
            ],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise SystemExit(f"GUARD_CODE=E_FFMPEG_FAIL\n{r.stderr[-400:]}")

(odir / "shard___SHARD_ID___manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
PYPACK

tar -cf "/tmp/visual_shard___SHARD_ID___pack.tar" -C /tmp/vis_out .
ls -lh "/tmp/visual_shard___SHARD_ID___pack.tar"
"""


class VisualGuardError(RuntimeError):
    def __init__(self, code: str, message: str, stderr_tail: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr_tail = stderr_tail


def build_pod_script(tokens: dict) -> str:
    txt = POD_SCRIPT_TEMPLATE
    for k, v in tokens.items():
        txt = txt.replace(f"__{k}__", str(v))
    return txt


def tail_text(txt: str, max_lines: int = 35) -> str:
    lines = [ln for ln in (txt or "").splitlines() if ln.strip()]
    return "\n".join(lines[-max_lines:])


def get_hourly_rate(offer: dict) -> float:
    for k in ("inr_per_hour", "npr_per_hour", "price_per_hour", "hourly_price", "price"):
        val = offer.get(k)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                pass
    for k in ("inr_per_hour_paisa", "price_paisa"):
        val = offer.get(k)
        if val is not None:
            try:
                return float(val) / 100.0
            except (TypeError, ValueError):
                pass
    return 9999.0


def gpu_speed_weight(gpu_name: str) -> float:
    g = (gpu_name or "").lower()
    if "4090" in g or "5090" in g:
        return 2.6
    if "4080" in g or "5070" in g or "4070 ti" in g:
        return 2.1
    if "4070" in g or "3090" in g:
        return 1.80
    if "4060 ti" in g:
        return 1.45
    if "3070" in g or "3080" in g:
        return 1.40
    if "4060" in g:
        return 1.25
    return 1.0


def offer_sort_key(o: dict):
    oid = int(o.get("id") or 0)
    loc = str(o.get("location") or o.get("region") or o.get("country") or "").lower()
    gname = str(o.get("gpu_name") or o.get("gpu_model") or o.get("gpu") or "")
    rel = float(o.get("reliability") or o.get("reliability2") or 0.99)
    inet_down = float(o.get("inet_down") or o.get("download_mbps") or 0.0)
    rate = get_hourly_rate(o)

    is_cn = (loc.endswith(", cn") or "china" in loc or "henan" in loc or "guangdong" in loc or "beijing" in loc)
    is_fast_region = any(tok in loc for tok in FAST_REGION_TOKENS)

    if oid in PROVEN_FAST_OFFER_IDS:
        tier = 0
    elif is_fast_region and rel >= 0.995:
        tier = 1
    elif is_fast_region:
        tier = 2
    elif not is_cn:
        tier = 3
    else:
        tier = 4

    # Favor faster GPU throughput per rupee + fast fiber download speed
    eff_cost = rate / gpu_speed_weight(gname) - (0.6 if inet_down >= 300 else 0.0)
    return (tier, round(eff_cost, 3), rate)


def fetch_all_templates(api_key: str) -> list[dict]:
    code, data = powerpod_ci.api_request("GET", "/templates", api_key, timeout=25)
    if not (200 <= code < 300):
        raise VisualGuardError("E_TEMPLATES_HTTP", f"GET /templates HTTP {code}", str(data)[:300])
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("templates", "data", "items"):
            if isinstance(data.get(k), list):
                return data[k]
    return []


def fetch_best_offers(api_key: str, gpu_filter: str, disk_gb: int, max_hourly: float, shard_idx: int = 0) -> list[dict]:
    gf = (gpu_filter or "RTX 4070").strip()
    if gf.upper() == "AUTO":
        gf = "RTX 4070"

    # Strictly lock ONE GPU model (RTX 4070 12GB) & strict hourly price ceiling — zero fallback to other GPUs
    pool = []
    seen = set()
    try:
        offers = powerpod_ci.select_eligible_offers(api_key, gf, disk_gb=disk_gb, max_hourly=max_hourly) or []
    except (SystemExit, Exception):
        offers = []

    for o in offers:
        oid = int(o["id"])
        if oid in BLACKLIST_OFFER_IDS or oid in seen:
            continue
        vram = o.get("vram_gb") or o.get("gpu_ram_gb")
        if vram is not None:
            try:
                if float(vram) < 11.5:
                    continue
            except (TypeError, ValueError):
                pass
        if not (o.get("gpu_name") or o.get("gpu_model") or o.get("gpu")):
            o["gpu_name"] = gf
        seen.add(oid)
        pool.append(o)

    pool.sort(key=offer_sort_key)
    if not pool:
        raise VisualGuardError(
            "E_NO_OFFERS",
            f"No eligible {gf} (>=12GB VRAM) offers found <= INR {max_hourly:.1f}/hr (refusing to hop to another GPU).",
        )
    shift = shard_idx % len(pool)
    return (pool[shift:] + pool[:shift])[:15]


def run_free_scan(api_key: str, out_dir: Path, gpu_filter: str, max_hourly: float):
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = ["=== VISUAL-ONLY POWERPOD FREE SCAN (INR 0.00) ==="]
    code_b, data_b = powerpod_ci.api_request("GET", "/instances", api_key, timeout=20)
    if 200 <= code_b < 300:
        insts = data_b.get("instances", data_b) if isinstance(data_b, dict) else data_b
        active = [
            i for i in (insts if isinstance(insts, list) else [])
            if str(i.get("status", "")).lower() not in ("destroyed", "deleted", "terminated")
        ]
        lines.append(f"ACTIVE INSTANCES RIGHT NOW: {len(active)}")
        for a in active:
            lines.append(f"  - id={a.get('id')} status={a.get('status')} gpu={a.get('gpu')}")

    lines.append(f"\n--- RANKED FASTEST-BOOT & BEST SPEED/INR OFFERS (<= {max_hourly}/hr) ---")
    try:
        for o in fetch_best_offers(api_key, gpu_filter, disk_gb=20, max_hourly=max_hourly)[:12]:
            loc = o.get("location") or o.get("region") or ""
            gname = o.get("gpu_name") or o.get("gpu_model") or o.get("gpu") or "?"
            rel = float(o.get("reliability") or 0.0)
            tag = " [PROVEN]" if int(o.get("id") or 0) in PROVEN_FAST_OFFER_IDS else ""
            lines.append(
                f"  offer_id={str(o.get('id')):>16s} | {str(gname):12s} | "
                f"rate={get_hourly_rate(o):>5.1f}/hr | rel={rel:.3f} | {loc}{tag}"
            )
    except Exception as exc:
        lines.append(f"  (offer scan warn: {exc})")

    txt = "\n".join(lines) + "\n"
    (out_dir / "visual_scan_report.txt").write_text(txt, encoding="utf-8")
    print(txt)


def destroy_now(api_key: str, inst_id: str, ssh_key_id: int | None) -> tuple[bool, str]:
    notes = []
    destroyed = True
    if inst_id:
        destroyed = False
        enc = urllib.parse.quote(str(inst_id), safe="")
        for attempt in range(1, 5):
            try:
                code, data = powerpod_ci.api_request("POST", f"/instances/{enc}/destroy", api_key, timeout=25)
                if (200 <= code < 300) or code == 404 or (
                    code == 409 and isinstance(data, dict) and str(data.get("status", "")).lower() == "destroyed"
                ):
                    notes.append(f"POST /instances/{inst_id}/destroy -> HTTP {code} (CONFIRMED)")
                    destroyed = True
                    break
                notes.append(f"Attempt {attempt}: HTTP {code} {str(data)[:140]}")
            except Exception as exc:
                notes.append(f"Attempt {attempt} exc: {exc}")
            time.sleep(3)
    else:
        notes.append("No active instance.")

    if ssh_key_id is not None:
        try:
            powerpod_ci.cleanup_ephemeral_ssh_key(api_key, str(ssh_key_id))
            notes.append(f"Removed ssh_key_id={ssh_key_id}")
        except Exception as exc:
            notes.append(f"SSH key cleanup warn: {exc}")
    return destroyed, " | ".join(notes)


def write_shard_report(out_dir: Path, rep: dict):
    out_dir.mkdir(parents=True, exist_ok=True)
    sid = rep["shard_id"]
    (out_dir / f"visual_shard_{sid}_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    lines = [
        f"=== VISUAL-ONLY GPU SHARD {sid} KILL-SWITCH REPORT ===",
        f"STATUS:            {rep['status']}",
        f"ERROR_CODE:        {rep['error_code']}",
        f"FRAME_RANGE:       {rep['start_frame']}..{rep['end_frame']} @ {rep['fps']}fps ({rep['width']}x{rep['height']})",
        f"GPU / OFFER:       {rep['gpu']} (offer_id={rep['offer_id']}, rate={rep['hourly_rate']}/hr, tpl={rep['template_id']})",
        f"INSTANCE_ID:       {rep['instance_id']}",
        f"DESTROY_CONFIRMED: {rep['destroy_confirmed']} ({rep['destroy_note']})",
        f"ELAPSED_SEC:       {rep['elapsed_sec']}s",
        f"PACK_BYTES:        {rep['pack_bytes']}",
        f"RENDER_STATS:      {json.dumps(rep.get('render_stats') or {})}",
        f"MESSAGE:           {rep['message']}",
    ]
    if rep.get("failover_notes"):
        lines.append("FAILOVER_LOG:      " + " ; ".join(rep["failover_notes"]))
    if rep.get("stderr_tail"):
        lines.append("--- LOG TAIL ---")
        lines.append(rep["stderr_tail"])
    txt = "\n".join(lines) + "\n"
    (out_dir / f"visual_shard_{sid}_report.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def boot_and_ssh(
    api_key: str,
    shard_id: str,
    candidates: list[dict],
    tried: set[int],
    template_id: int,
    disk_gb: int,
    stop_min: int,
    boot_cap_sec: int,
    ssh_key_id: int,
    id_path: Path,
    rep: dict,
):
    rent_data = None
    for cand in candidates:
        oid = int(cand["id"])
        if oid in tried:
            continue
        tried.add(oid)
        rep["offer_id"] = str(oid)
        rep["gpu"] = str(cand.get("gpu_name") or cand.get("gpu_model") or cand.get("gpu") or rep["gpu"])
        rep["hourly_rate"] = f"{get_hourly_rate(cand):.1f}"
        loc = cand.get("location") or cand.get("region") or ""
        payload = {
            "offer_id": oid,
            "template_id": template_id,
            "disk_gb": disk_gb,
            "stop_after_minutes": max(10, stop_min),
            "ssh_key_ids": [ssh_key_id],
        }
        print(f"[VGUARD s{shard_id}] Renting offer={oid} ({rep['gpu']} @ {rep['hourly_rate']}/hr, {loc}, tpl={template_id}, stop={stop_min}m)", flush=True)
        code, data = powerpod_ci.api_request("POST", "/instances", api_key, payload=payload, timeout=30)
        if 200 <= code < 300:
            rent_data = data
            break
        if code == 410:
            print(f"[VGUARD s{shard_id}] Offer {oid} gone (HTTP 410, INR 0); next offer...", flush=True)
            continue
        raise VisualGuardError("E_RENT_HTTP", f"Rent HTTP {code}", str(data)[:400])

    if not rent_data:
        raise VisualGuardError("E_RENT_EXHAUSTED", "All candidate offers unavailable.")

    inst_obj = rent_data.get("instance", rent_data) if isinstance(rent_data, dict) else {}
    inst_id = str(inst_obj.get("id") or rent_data.get("id") or "").strip()
    if not inst_id:
        raise VisualGuardError("E_RENT_NO_ID", f"Missing instance id: {rent_data}")

    rep["instance_id"] = inst_id
    Path(powerpod_ci.INSTANCE_ID_FILE).write_text(inst_id, encoding="utf-8")
    Path(powerpod_ci.SSH_KEY_ID_FILE).write_text(str(ssh_key_id), encoding="utf-8")
    print(f"[VGUARD s{shard_id}] Instance created: id={inst_id} (boot cap={boot_cap_sec}s)", flush=True)

    deadline = time.time() + boot_cap_sec
    ssh_meta = None
    last_err_seen = ""
    while time.time() < deadline:
        code, data = powerpod_ci.api_request("GET", f"/instances/{urllib.parse.quote(inst_id, safe='')}", api_key, timeout=20)
        if 200 <= code < 300 and isinstance(data, dict):
            inst = data.get("instance", data)
            st = str(inst.get("status", "unknown")).lower()
            lerr = str(inst.get("last_error") or inst.get("error") or "").strip()
            if lerr:
                last_err_seen = lerr
            if any(tok in lerr.lower() for tok in FATAL_BOOT_ERRORS):
                raise VisualGuardError("E_HOST_DOCKER_ERR", f"Container error on {inst_id}: {lerr}", lerr)
            if st == "running":
                access = inst.get("access") if isinstance(inst.get("access"), dict) else {}
                ssh_meta = powerpod_ci.parse_ssh_metadata(access)
                if ssh_meta:
                    break
            elif st not in POWERPOD_BOOT_STATES:
                raise VisualGuardError("E_BOOT_FAILED", f"Instance {inst_id} entered status={st}", lerr)
            print(f"[VGUARD s{shard_id}] id={inst_id} status={st}" + (f" err={lerr[:80]}" if lerr else ""), flush=True)
        time.sleep(8)

    if not ssh_meta:
        raise VisualGuardError("E_BOOT_TIMEOUT", f"Instance {inst_id} did not reach running+SSH within {boot_cap_sec}s", last_err_seen)

    host = str(ssh_meta["host"])
    port = str(ssh_meta.get("port") or 22)
    user = str(ssh_meta.get("user") or "root")
    proxy_jump = str(ssh_meta.get("proxy_jump") or "").strip()

    base = [
        "-i", str(id_path),
        "-o", "IdentitiesOnly=yes",
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "ConnectTimeout=12",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
    ]
    if proxy_jump:
        base.extend(["-J", proxy_jump])
    ssh_opts = [*base, "-p", port]
    scp_opts = [*base, "-P", port]
    target = f"{user}@{host}"

    last_ssh_err = ""
    for attempt in range(1, 9):
        r = subprocess.run(["ssh", *ssh_opts, target, "echo SSH_OK"], capture_output=True, text=True, timeout=25)
        if r.returncode == 0 and "SSH_OK" in r.stdout:
            print(f"[VGUARD s{shard_id}] SSH connected to {target}:{port}", flush=True)
            return inst_id, target, ssh_opts, scp_opts
        last_ssh_err = r.stderr.strip() or r.stdout.strip()
        print(f"[VGUARD s{shard_id}] SSH wait {attempt}/8...", flush=True)
        time.sleep(6)

    raise VisualGuardError("E_SSH_UNREACHABLE", f"SSH unreachable on {target}:{port}", tail_text(last_ssh_err))


def main():
    t0 = time.time()
    mode = os.environ.get("VISUAL_MODE", "scan").strip().lower()
    gpu_filter = os.environ.get("GPU_FILTER", "RTX 4070").strip()
    max_hourly = float(os.environ.get("MAX_HOURLY", "18.0") or "18.0")
    out_dir = Path("visual_out")
    out_dir.mkdir(parents=True, exist_ok=True)

    api_key = powerpod_ci.get_api_key()
    if mode == "scan":
        run_free_scan(api_key, out_dir, gpu_filter, max_hourly)
        return

    shard_id = os.environ.get("SHARD_ID", "01").strip().zfill(2)
    shard_idx = max(0, int(shard_id) - 1)
    start_frame = int(os.environ.get("START_FRAME", "1"))
    end_frame = int(os.environ.get("END_FRAME", "108"))
    fps = max(15, min(24, int(os.environ.get("FPS", "18"))))
    samples = max(1, int(os.environ.get("SAMPLES", "4")))
    width = int(os.environ.get("RES_WIDTH", "1600"))
    height = int(os.environ.get("RES_HEIGHT", "900"))
    template_id = int(os.environ.get("TEMPLATE_ID", "6"))
    offer_override = os.environ.get("OFFER_ID", "").strip()
    disk_gb = max(20, int(os.environ.get("DISK_GB", "20")))
    stop_min = int(os.environ.get("STOP_AFTER_MINUTES", "25"))
    boot_cap_min = max(5.0, min(20.0, float(os.environ.get("BOOT_CAP_MINUTES", "12"))))
    boot_cap_sec = int(boot_cap_min * 60)
    shotlist_rel = os.environ.get("SHOTLIST_PATH", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "rudrarajkumar/toon-studio")
    blend_url = os.environ.get("BLEND_URL", "").strip() or (
        f"https://github.com/{repo}/releases/download/library-v1/stryga_atp_city_master_v8_studio.blend"
    )

    rep = {
        "shard_id": shard_id,
        "status": "FAILED",
        "error_code": "E_UNKNOWN",
        "start_frame": start_frame,
        "end_frame": end_frame,
        "fps": fps,
        "width": width,
        "height": height,
        "template_id": template_id,
        "gpu": gpu_filter,
        "offer_id": offer_override,
        "hourly_rate": "",
        "instance_id": "",
        "destroy_confirmed": False,
        "destroy_note": "",
        "elapsed_sec": 0,
        "pack_bytes": 0,
        "render_stats": {},
        "message": "",
        "failover_notes": [],
        "stderr_tail": "",
    }

    inst_id = ""
    ssh_key_id: int | None = None
    temp_key_path: Path | None = None

    try:
        shotlist_arg = "--shotlist /tmp/vis_work/shotlist.json" if (shotlist_rel and Path(shotlist_rel).is_file()) else ""
        pod_script_text = build_pod_script({
            "SHARD_ID": shard_id,
            "BLEND_URL": blend_url,
            "SHOTLIST_ARG": shotlist_arg,
            "START_FRAME": start_frame,
            "END_FRAME": end_frame,
            "FPS": fps,
            "SAMPLES": samples,
            "WIDTH": width,
            "HEIGHT": height,
        })
        pod_sh = Path("/tmp/run_visual_pod.sh")
        pod_sh.write_text(pod_script_text, encoding="utf-8")
        chk = subprocess.run(["bash", "-n", str(pod_sh)], capture_output=True, text=True)
        if chk.returncode != 0:
            raise VisualGuardError("E_LOCAL_SCRIPT_SYNTAX", "Pod script failed local bash -n check before rent", chk.stderr)

        bundle = Path("/tmp/visual_bundle.tar.gz")
        with tarfile.open(bundle, "w:gz") as tf:
            tf.add("v24/visual_render_worker.py", arcname="visual_render_worker.py")
            tf.add(str(pod_sh), arcname="run_visual_pod.sh")
            if shotlist_rel and Path(shotlist_rel).is_file():
                tf.add(shotlist_rel, arcname="shotlist.json")

        if shard_idx > 0:
            time.sleep(shard_idx * 5)

        orig_run = os.environ.get("GITHUB_RUN_ID", str(int(time.time()))).strip()
        os.environ["GITHUB_RUN_ID"] = f"{orig_run}-vis{shard_id}"
        try:
            ssh_key_id = powerpod_ci.generate_and_register_ssh_key(api_key)
        except SystemExit as exc:
            raise VisualGuardError("E_SSH_KEY_REG", f"SSH key register failed: {exc}")

        ssh_key_env = os.environ.get("POWERPOD_SSH_KEY", "").strip()
        if ssh_key_env:
            fd, tmp_name = tempfile.mkstemp(prefix="pp_vis_id_", dir="/tmp")
            os.close(fd)
            temp_key_path = Path(tmp_name)
            temp_key_path.write_text(ssh_key_env if ssh_key_env.endswith("\n") else ssh_key_env + "\n", encoding="utf-8")
            os.chmod(temp_key_path, 0o600)
            id_path = temp_key_path
        else:
            id_path = Path(powerpod_ci.EPHEMERAL_KEY_PATH)
            os.chmod(id_path, 0o600)

        if offer_override:
            candidates = [{"id": int(offer_override), "gpu_name": gpu_filter, "inr_per_hour": 0}]
        else:
            candidates = fetch_best_offers(api_key, gpu_filter, disk_gb, max_hourly, shard_idx)

        tried: set[int] = set()
        target, ssh_opts, scp_opts = "", [], []
        # Single-GPU Lock: rent ONE locked RTX 4070, wait patiently for boot, NEVER hop across multiple GPUs
        inst_id, target, ssh_opts, scp_opts = boot_and_ssh(
            api_key, shard_id, candidates, tried,
            template_id, disk_gb, stop_min, boot_cap_sec,
            ssh_key_id, id_path, rep,
        )

        up = subprocess.run(["scp", *scp_opts, str(bundle), f"{target}:/tmp/visual_bundle.tar.gz"], capture_output=True, text=True, timeout=90)
        if up.returncode != 0:
            raise VisualGuardError("E_SCP_UPLOAD", "Bundle upload failed", tail_text(up.stderr))

        run_budget = max(240, (stop_min - 2) * 60)
        ssh_cmd = [
            "ssh", *ssh_opts, target,
            "mkdir -p /tmp/vis_work && tar -xzf /tmp/visual_bundle.tar.gz -C /tmp/vis_work && bash /tmp/vis_work/run_visual_pod.sh",
        ]
        proc = subprocess.Popen(ssh_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        out_lines = []
        deadline_ssh = time.time() + run_budget
        try:
            while True:
                if time.time() > deadline_ssh:
                    proc.kill()
                    raise subprocess.TimeoutExpired(ssh_cmd, run_budget, output="\n".join(out_lines[-40:]))
                rlist, _, _ = select.select([proc.stdout], [], [], 1.0)
                if rlist:
                    ln = proc.stdout.readline()
                    if ln:
                        print(ln, end="", flush=True)
                        out_lines.append(ln.rstrip("\n"))
                    elif proc.poll() is not None:
                        break
                elif proc.poll() is not None:
                    rem_out = proc.stdout.read()
                    if rem_out:
                        print(rem_out, end="", flush=True)
                        out_lines.extend(rem_out.splitlines())
                    break
        finally:
            if proc.stdout:
                proc.stdout.close()
        rc = proc.wait()
        comb = "\n".join(out_lines)

        for ln in out_lines:
            if "STATS_JSON=" in ln:
                try:
                    rep["render_stats"] = json.loads(ln.split("STATS_JSON=", 1)[1].strip())
                except Exception:
                    pass

        if rc != 0:
            gcode = "E_REMOTE_FAIL"
            for ln in out_lines:
                if "GUARD_CODE=" in ln:
                    gcode = ln.split("GUARD_CODE=", 1)[1].strip().split()[0]
                    break
            raise VisualGuardError(gcode, f"Remote render failed (rc={rc})", tail_text(comb, 40))

        pack_local = out_dir / f"visual_shard_{shard_id}_pack.tar"
        dl = subprocess.run(
            ["scp", *scp_opts, f"{target}:/tmp/visual_shard_{shard_id}_pack.tar", str(pack_local)],
            capture_output=True, text=True, timeout=180,
        )
        if dl.returncode != 0 or not pack_local.is_file() or pack_local.stat().st_size < 10000:
            raise VisualGuardError("E_SCP_PULL", "Failed pulling shard pack tar", tail_text(dl.stderr))

        rep["status"] = "SUCCESS"
        rep["error_code"] = "NONE"
        rep["pack_bytes"] = pack_local.stat().st_size
        rep["message"] = f"Shard {shard_id} rendered f{start_frame}..f{end_frame} @ {width}x{height} {fps}fps cleanly."

    except subprocess.TimeoutExpired as exc:
        rep["error_code"] = "E_HARD_TIMEOUT"
        rep["message"] = f"Hard SSH timeout ({exc.timeout}s) — destroying pod immediately."
        rep["stderr_tail"] = tail_text(str(exc.stderr or exc.output or ""))
    except VisualGuardError as exc:
        rep["error_code"] = exc.code
        rep["message"] = str(exc)
        rep["stderr_tail"] = exc.stderr_tail
    except Exception as exc:
        rep["error_code"] = "E_UNEXPECTED"
        rep["message"] = f"{type(exc).__name__}: {exc}"
    finally:
        ok_d, note = destroy_now(api_key, inst_id, ssh_key_id)
        if ok_d:
            Path(powerpod_ci.INSTANCE_ID_FILE).unlink(missing_ok=True)
            Path(powerpod_ci.SSH_KEY_ID_FILE).unlink(missing_ok=True)
        rep["destroy_confirmed"] = ok_d
        rep["destroy_note"] = note
        rep["elapsed_sec"] = round(time.time() - t0, 1)
        if temp_key_path:
            temp_key_path.unlink(missing_ok=True)
        write_shard_report(out_dir, rep)

    if rep["status"] != "SUCCESS":
        sys.exit(1)


if __name__ == "__main__":
    main()
