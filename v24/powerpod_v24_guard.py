#!/usr/bin/env python3
"""
Per-GPU Independent Kill-Switch Guard for Stryga V24 (Strictly Zero Kaggle).
Includes:
  - Broken-host blacklist + rotated per-shard offers
  - Instant Docker daemon error kill (last_error check) + 4-min boot cap
  - Automatic 2-host failover (destroys failed Host #1 -> rents Host #2 cleanly)
  - NVIDIA/EGL hardware gate (blocks silent llvmpipe CPU fallback)
  - Live frame-heartbeat anti-idle watchdog + instant POST /instances/{id}/destroy
"""
import json
import os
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

BAD_OFFER_IDS = {
    58936607079966,  # BC, CA RTX 4060 Ti: "Error response from daemon: No such container"
}

FATAL_BOOT_ERRORS = (
    "no such container",
    "error response from daemon",
    "manifest unknown",
    "pull access denied",
    "no space left",
    "failed to create",
)


class GuardError(RuntimeError):
    def __init__(self, code: str, message: str, stderr_tail: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr_tail = stderr_tail


def tail_text(txt: str, max_lines: int = 35) -> str:
    lines = [ln for ln in (txt or "").splitlines() if ln.strip()]
    return "\n".join(lines[-max_lines:])


def destroy_instance_now(api_key: str, inst_id: str, ssh_key_id: int | None) -> tuple[bool, str]:
    notes = []
    destroyed = True
    if inst_id:
        destroyed = False
        enc = urllib.parse.quote(str(inst_id), safe="")
        for attempt in range(1, 4):
            try:
                code, data = powerpod_ci.api_request("POST", f"/instances/{enc}/destroy", api_key, timeout=25)
                if (200 <= code < 300) or code == 404 or (
                    code == 409 and isinstance(data, dict) and str(data.get("status", "")).lower() == "destroyed"
                ):
                    notes.append(f"POST /instances/{inst_id}/destroy -> HTTP {code} (CONFIRMED)")
                    destroyed = True
                    break
                notes.append(f"Attempt {attempt}: HTTP {code} {str(data)[:160]}")
            except Exception as exc:
                notes.append(f"Attempt {attempt} exception: {exc}")
            if attempt < 3:
                time.sleep(3)
    else:
        notes.append("No active instance.")

    if ssh_key_id is not None:
        try:
            powerpod_ci.cleanup_ephemeral_ssh_key(api_key, str(ssh_key_id))
            notes.append(f"Cleaned ephemeral ssh_key_id={ssh_key_id}")
        except Exception as exc:
            notes.append(f"SSH key cleanup warning: {exc}")
    return destroyed, " | ".join(notes)


def pick_shard_candidates(api_key: str, primary_gpu: str, disk_gb: int, shard_idx: int) -> list[dict]:
    gpu_chain = []
    for g in (primary_gpu, "RTX 4060 Ti", "RTX 3060", "RTX 4070"):
        g_clean = (g or "").strip()
        if g_clean and g_clean not in gpu_chain:
            gpu_chain.append(g_clean)

    pool: list[dict] = []
    seen_ids: set[int] = set()
    for gpu_name in gpu_chain:
        try:
            offers = powerpod_ci.select_eligible_offers(api_key, gpu_name, disk_gb=disk_gb, max_hourly=16.0) or powerpod_ci.select_eligible_offers(api_key, gpu_name, disk_gb=disk_gb)
        except (SystemExit, Exception):
            offers = []
        for o in offers:
            oid = int(o["id"])
            if oid in BAD_OFFER_IDS or oid in seen_ids:
                continue
            seen_ids.add(oid)
            pool.append(o)
        if len(pool) >= 8:
            break

    if not pool:
        raise GuardError("E_NO_OFFERS", f"No reliable eligible PowerPod offers found across {gpu_chain}")

    shift = shard_idx % len(pool)
    return (pool[shift:] + pool[:shift])[:8]


def write_report(out_dir: Path, report: dict):
    out_dir.mkdir(parents=True, exist_ok=True)
    sid = report["shard_id"]
    (out_dir / f"shard_{sid}_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = [
        f"=== GPU SHARD {sid} KILL-SWITCH REPORT ===",
        f"STATUS:            {report['status']}",
        f"ERROR_CODE:        {report['error_code']}",
        f"FRAME_RANGE:       {report['start_frame']}..{report['end_frame']}",
        f"GPU / OFFER:       {report['gpu']} (offer_id={report['offer_id']}, rate={report['hourly_rate']}/h)",
        f"INSTANCE_ID:       {report['instance_id']}",
        f"DESTROY_CONFIRMED: {report['destroy_confirmed']} ({report['destroy_note']})",
        f"ELAPSED_SEC:       {report['elapsed_sec']}s",
        f"SHARD_MP4_BYTES:   {report['mp4_bytes']}",
        f"MESSAGE:           {report['message']}",
    ]
    if report.get("failover_notes"):
        lines.append("FAILOVER_LOG:      " + " ; ".join(report["failover_notes"]))
    if report.get("stderr_tail"):
        lines.append("--- ERROR / LOG TAIL ---")
        lines.append(report["stderr_tail"])
    (out_dir / f"shard_{sid}_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def boot_and_verify_ssh(
    api_key: str,
    shard_id: str,
    candidates: list[dict],
    tried_offers: set[int],
    template_id: int,
    disk_gb: int,
    stop_min: int,
    boot_cap_min: int,
    ssh_key_id: int,
    id_path: Path,
    report: dict,
):
    """Rents 1 un-tried offer, waits <= boot_cap_min with instant Docker error detection, and verifies SSH."""
    inst_id = ""
    rent_data = None
    for cand in candidates:
        oid = int(cand["id"])
        if oid in tried_offers:
            continue
        tried_offers.add(oid)
        report["offer_id"] = str(oid)
        report["gpu"] = str(cand.get("gpu") or report["gpu"])
        report["hourly_rate"] = str(cand.get("npr_per_hour") or cand.get("inr_per_hour") or "?")
        payload = {
            "offer_id": oid,
            "template_id": template_id,
            "disk_gb": disk_gb,
            "stop_after_minutes": max(10, stop_min),
            "ssh_key_ids": [ssh_key_id],
        }
        print(f"[GUARD s{shard_id}] Renting offer_id={oid} ({report['gpu']} @ {report['hourly_rate']}/h, disk={disk_gb}GB, stop={stop_min}m)")
        code, data = powerpod_ci.api_request("POST", "/instances", api_key, payload=payload, timeout=30)
        if 200 <= code < 300:
            rent_data = data
            break
        if code == 410:
            print(f"[GUARD s{shard_id}] Offer {oid} gone (HTTP 410, INR 0 spent); skipping...")
            continue
        raise GuardError("E_RENT_HTTP", f"PowerPod rent HTTP {code}", str(data)[:400])

    if not rent_data:
        raise GuardError("E_RENT_EXHAUSTED", "No remaining eligible GPU offers available to rent.")

    inst_obj = rent_data.get("instance", rent_data) if isinstance(rent_data, dict) else {}
    inst_id = str(inst_obj.get("id") or rent_data.get("id") or "").strip()
    if not inst_id:
        raise GuardError("E_RENT_NO_ID", f"Rent response missing instance id: {rent_data}")

    report["instance_id"] = inst_id
    Path(powerpod_ci.INSTANCE_ID_FILE).write_text(inst_id, encoding="utf-8")
    Path(powerpod_ci.SSH_KEY_ID_FILE).write_text(str(ssh_key_id), encoding="utf-8")
    print(f"[GUARD s{shard_id}] Instance created: id={inst_id}")

    deadline = time.time() + boot_cap_min * 60
    ssh_meta = None
    last_seen_err = ""
    while time.time() < deadline:
        code, data = powerpod_ci.api_request("GET", f"/instances/{urllib.parse.quote(inst_id, safe='')}", api_key, timeout=20)
        if 200 <= code < 300 and isinstance(data, dict):
            inst = data.get("instance", data)
            st = str(inst.get("status", "unknown")).lower()
            last_err = str(inst.get("last_error") or inst.get("error") or "").strip()
            if last_err:
                last_seen_err = last_err
            if any(tok in last_err.lower() for tok in FATAL_BOOT_ERRORS):
                raise GuardError("E_HOST_DOCKER_ERR", f"Host container error on instance {inst_id}: {last_err}", last_err)
            if st == "running":
                access = inst.get("access") if isinstance(inst.get("access"), dict) else {}
                ssh_meta = powerpod_ci.parse_ssh_metadata(access)
                if ssh_meta:
                    break
            elif st not in powerpod_ci.BOOT_STATES:
                raise GuardError("E_BOOT_FAILED", f"Instance {inst_id} entered status={st}", last_err)
            print(f"[GUARD s{shard_id}] id={inst_id} status={st}" + (f" err={last_err[:80]}" if last_err else ""))
        time.sleep(8)

    if not ssh_meta:
        raise GuardError("E_BOOT_TIMEOUT", f"Instance {inst_id} did not become SSH-ready within {boot_cap_min}m", last_seen_err)

    host = str(ssh_meta["host"])
    port = str(ssh_meta.get("port") or 22)
    user = str(ssh_meta.get("user") or "root")
    proxy_jump = str(ssh_meta.get("proxy_jump") or "").strip()

    base_opts = [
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
        base_opts.extend(["-J", proxy_jump])
    ssh_opts = [*base_opts, "-p", port]
    scp_opts = [*base_opts, "-P", port]
    target = f"{user}@{host}"

    last_ssh_err = ""
    for attempt in range(1, 9):
        r = subprocess.run(["ssh", *ssh_opts, target, "echo SSH_OK"], capture_output=True, text=True, timeout=25)
        if r.returncode == 0 and "SSH_OK" in r.stdout:
            print(f"[GUARD s{shard_id}] SSH connected cleanly to {target}:{port}")
            return inst_id, target, ssh_opts, scp_opts
        last_ssh_err = r.stderr.strip() or r.stdout.strip()
        print(f"[GUARD s{shard_id}] SSH attempt {attempt}/8 waiting...")
        time.sleep(8)

    raise GuardError("E_SSH_UNREACHABLE", f"SSH unreachable on {target}:{port}", tail_text(last_ssh_err))


def main():
    t0 = time.time()
    shard_id = os.environ.get("SHARD_ID", "01").strip().zfill(2)
    shard_idx = max(0, int(shard_id) - 1)
    start_frame = int(os.environ.get("START_FRAME", "1"))
    end_frame = int(os.environ.get("END_FRAME", "120"))
    episode_score = os.environ.get("EPISODE_SCORE", "v24/episodes/ep01_zero_percent_luck.v24")
    gpu_filter = os.environ.get("GPU_FILTER", "RTX 4060 Ti").strip()
    template_id = int(os.environ.get("TEMPLATE_ID", "18"))
    disk_gb = max(20, int(os.environ.get("DISK_GB", "20")))
    stop_min = int(os.environ.get("STOP_AFTER_MINUTES", "15"))
    boot_cap_min = min(4, int(os.environ.get("MAX_WAIT_MINUTES", "4")))
    publish_world = os.environ.get("PUBLISH_WORLD_BUILD", "false").lower() == "true"
    repo = os.environ.get("GITHUB_REPOSITORY", "rudrarajkumar/toon-studio")
    audio_run_id = os.environ.get("AUDIO_RUN_ID", "").strip()
    lang_code = os.environ.get("LANG_CODE", "en").strip() or "en"

    out_dir = Path("v24_out")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "shard_id": shard_id,
        "status": "FAILED",
        "error_code": "E_UNKNOWN",
        "start_frame": start_frame,
        "end_frame": end_frame,
        "gpu": gpu_filter,
        "offer_id": "",
        "hourly_rate": "",
        "instance_id": "",
        "destroy_confirmed": False,
        "destroy_note": "",
        "elapsed_sec": 0,
        "mp4_bytes": 0,
        "message": "",
        "failover_notes": [],
        "stderr_tail": "",
    }

    api_key = powerpod_ci.get_api_key()
    inst_id = ""
    ssh_key_id: int | None = None
    temp_key_path: Path | None = None

    try:
        plan_path = Path("/tmp/v24_plan.json")
        comp = subprocess.run(
            [sys.executable, "v24/v24_compiler.py", "--score", episode_score, "--out", str(plan_path)],
            capture_output=True, text=True,
        )
        if comp.returncode != 0:
            raise GuardError("E_V24_COMPILE", "Local .v24 audit failed before GPU rent", tail_text(comp.stdout + "\n" + comp.stderr))

        if shard_idx > 0:
            time.sleep(shard_idx * 7)

        ssh_key_env = os.environ.get("POWERPOD_SSH_KEY", "").strip()
        orig_run_id = os.environ.get("GITHUB_RUN_ID", str(int(time.time()))).strip()
        os.environ["GITHUB_RUN_ID"] = f"{orig_run_id}-s{shard_id}"
        try:
            ssh_key_id = powerpod_ci.generate_and_register_ssh_key(api_key)
        except SystemExit as exc:
            raise GuardError("E_SSH_KEY_REG", f"Ephemeral SSH key registration failed: {exc}")

        if ssh_key_env:
            fd, tmp_name = tempfile.mkstemp(prefix="pp_v24_id_", dir="/tmp")
            os.close(fd)
            temp_key_path = Path(tmp_name)
            temp_key_path.write_text(ssh_key_env if ssh_key_env.endswith("\n") else ssh_key_env + "\n", encoding="utf-8")
            os.chmod(temp_key_path, 0o600)
            id_path = temp_key_path
        else:
            id_path = Path(powerpod_ci.EPHEMERAL_KEY_PATH)
            os.chmod(id_path, 0o600)

        candidates = pick_shard_candidates(api_key, gpu_filter, disk_gb, shard_idx)
        tried_offers: set[int] = set()
        target = ""
        ssh_opts: list[str] = []
        scp_opts: list[str] = []

        # Automatic 2-Host Failover: if Host #1 fails boot/SSH, destroy immediately & try Host #2!
        for host_try in range(1, 3):
            try:
                inst_id, target, ssh_opts, scp_opts = boot_and_verify_ssh(
                    api_key, shard_id, candidates, tried_offers,
                    template_id, disk_gb, stop_min, boot_cap_min,
                    ssh_key_id, id_path, report,
                )
                break
            except GuardError as exc:
                failed_id = report.get("instance_id", "")
                failed_offer = report.get("offer_id", "")
                if failed_id:
                    ok_d, note_d = destroy_instance_now(api_key, failed_id, None)
                    report["failover_notes"].append(f"Host#{host_try} offer={failed_offer} id={failed_id} failed ({exc.code}) -> destroyed={ok_d}")
                    inst_id = ""
                    report["instance_id"] = ""
                    Path(powerpod_ci.INSTANCE_ID_FILE).unlink(missing_ok=True)
                if host_try < 2 and exc.code in ("E_HOST_DOCKER_ERR", "E_BOOT_FAILED", "E_BOOT_TIMEOUT", "E_SSH_UNREACHABLE"):
                    print(f"[GUARD s{shard_id}] Host#{host_try} failed ({exc.code}) & destroyed. Failing over to Host#{host_try + 1}...")
                    continue
                raise

        lipsync_local = Path("/tmp/v24_lipsync/lipsync_24fps.json")
        if audio_run_id:
            subprocess.run(
                ["gh", "run", "download", audio_run_id, "-R", repo, "-n", f"v24-audio-bundle-{lang_code}", "-D", "/tmp/v24_lipsync"],
                check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

        watchdog_sh = Path("/tmp/v24_run_guarded.sh")
        save_lib_flag = "--save-library /tmp/v24_out/toon_library_v1.blend" if publish_world else ""
        lipsync_flag = "--lipsync /tmp/v24_work/lipsync_24fps.json" if lipsync_local.is_file() else ""
        total_shard_frames = end_frame - start_frame + 1

        watchdog_sh.write_text(
            f"""#!/usr/bin/env bash
set -uo pipefail
mkdir -p /tmp/v24_work /tmp/v24_assets /tmp/v24_library /tmp/v24_frames /tmp/v24_out

echo "[POD s{shard_id}] 1. Hardware GPU Gate..."
if ! nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; then
  echo "GUARD_CODE=E_NO_NVIDIA" >&2
  exit 21
fi

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v unzip >/dev/null 2>&1; then apt-get update -qq && apt-get install -y -qq ffmpeg unzip curl libegl1 libgl1 >/dev/null 2>&1 || true; fi

BLENDER_BIN="$(command -v blender || find /opt /usr/local -maxdepth 3 -name blender -type f 2>/dev/null | head -n 1)"
if [ -z "$BLENDER_BIN" ]; then
  echo "GUARD_CODE=E_NO_BLENDER" >&2
  exit 22
fi
echo "[POD s{shard_id}] Blender: $("$BLENDER_BIN" --version | head -n 1)"

BACKEND_ARGS=""
GPU_PROBE="$("$BLENDER_BIN" -b --factory-startup --python-expr "import sys; sys.path.insert(0,'/tmp/v24_work'); import gpu; gpu.init(); print('GPU_RENDERER=' + gpu.platform.renderer_get())" 2>&1 || true)"
echo "$GPU_PROBE" | grep -E "GPU_RENDERER|ERROR|EGL" | tail -n 10
if echo "$GPU_PROBE" | grep -qiE "llvmpipe|softpipe|swrast|mesa.*software"; then
  echo "[POD s{shard_id}] OpenGL hit software llvmpipe; probing Vulkan GPU backend..."
  GPU_PROBE2="$("$BLENDER_BIN" -b --factory-startup --gpu-backend vulkan --python-expr "import sys; sys.path.insert(0,'/tmp/v24_work'); import gpu; gpu.init(); print('GPU_RENDERER=' + gpu.platform.renderer_get())" 2>&1 || true)"
  echo "$GPU_PROBE2" | grep -E "GPU_RENDERER|ERROR" | tail -n 10
  if echo "$GPU_PROBE2" | grep -qiE "llvmpipe|softpipe|swrast|unavailable"; then
    echo "GUARD_CODE=E_GPU_CPU_FALLBACK" >&2
    exit 23
  fi
  BACKEND_ARGS="--gpu-backend vulkan"
fi

echo "[POD s{shard_id}] 3. Pulling living master blend & packs..."
if [ "{audio_run_id}" = "LIVING_SHOWCASE" ]; then
  curl -fsSL --retry 2 --max-time 120 -o /tmp/v24_library/stryga_atp_city_master_v7_living.blend "https://github.com/{repo}/releases/download/library-v1/stryga_atp_city_master_v7_living.blend"
  echo "[POD s{shard_id}] 4. Launching 1080p 12-FPS-on-2s Living City GPU Showcase ({start_frame}..{end_frame})..."
  "$BLENDER_BIN" -b --factory-startup $BACKEND_ARGS --python-exit-code 1 \
    --python /tmp/v24_work/v24/render_living_city_showcase_gpu.py -- \
    --blend /tmp/v24_library/stryga_atp_city_master_v7_living.blend \
    --start {start_frame} --end {end_frame} --frame-step 2 --samples 4 \
    --out /tmp/v24_frames/frame_#### \
    > /tmp/v24_blender.log 2>&1 &
else
  (curl -fsSL --retry 2 --max-time 90 -o /tmp/v24_library/toon_library_v1.blend "https://github.com/{repo}/releases/download/library-v1/toon_library_v1.blend" || true) &
  for pack in polyhaven_skies_v1.zip luck0_story_props_v1.zip; do
    (curl -fsSL --retry 2 --max-time 120 -o "/tmp/$pack" "https://github.com/{repo}/releases/download/assets-v1/$pack" && unzip -qo "/tmp/$pack" -d "/tmp/v24_assets/${{pack%.zip}}" && rm -f "/tmp/$pack") &
  done
  wait
  echo "[POD s{shard_id}] 4. Launching guarded Blender render ({start_frame}..{end_frame}, {total_shard_frames} frames)..."
  "$BLENDER_BIN" -b --factory-startup $BACKEND_ARGS --python-exit-code 1 \
    --python /tmp/v24_work/v24/blender_v24_render.py -- \
    --plan /tmp/v24_work/v24_plan.json \
    --assets-dir /tmp/v24_assets \
    --library-blend /tmp/v24_library/toon_library_v1.blend \
    {lipsync_flag} \
    --start {start_frame} --end {end_frame} --samples 4 \
    --out /tmp/v24_frames/frame_#### {save_lib_flag} \
    > /tmp/v24_blender.log 2>&1 &
fi
BPID=$!

START_TS="$(date +%s)"
LAST_PROG_TS="$START_TS"
LAST_COUNT=0
STALL_CODE=""

while kill -0 "$BPID" 2>/dev/null; do
  sleep 8
  NOW="$(date +%s)"
  CUR_COUNT="$(find /tmp/v24_frames -maxdepth 1 -name "frame_*.png" 2>/dev/null | wc -l | tr -d "[:space:]")"
  if [ "$CUR_COUNT" -gt "$LAST_COUNT" ]; then
    ELAP="$((NOW - START_TS))"
    echo "[POD s{shard_id}] Progress: $CUR_COUNT / {total_shard_frames} frames rendered (${{ELAP}}s elapsed)"
    LAST_COUNT="$CUR_COUNT"
    LAST_PROG_TS="$NOW"
  else
    IDLE="$((NOW - LAST_PROG_TS))"
    if [ "$CUR_COUNT" -eq 0 ] && [ "$IDLE" -ge 150 ]; then
      STALL_CODE="E_STARTUP_STALL"
      echo "GUARD_CODE=E_STARTUP_STALL (0 frames after ${{IDLE}}s - killing hung pod)" >&2
      kill -9 "$BPID" 2>/dev/null || true
      break
    elif [ "$CUR_COUNT" -gt 0 ] && [ "$IDLE" -ge 45 ]; then
      STALL_CODE="E_FRAME_STALL"
      echo "GUARD_CODE=E_FRAME_STALL (stalled at frame $CUR_COUNT for ${{IDLE}}s - killing hung pod)" >&2
      kill -9 "$BPID" 2>/dev/null || true
      break
    fi
  fi
done

wait "$BPID"
BRC=$?
if [ -n "$STALL_CODE" ]; then
  tail -n 35 /tmp/v24_blender.log >&2
  exit 25
fi
if [ "$BRC" -ne 0 ]; then
  echo "GUARD_CODE=E_BLENDER_CRASH (rc=$BRC)" >&2
  tail -n 40 /tmp/v24_blender.log >&2
  exit 26
fi

FINAL_COUNT="$(find /tmp/v24_frames -maxdepth 1 -name "frame_*.png" 2>/dev/null | wc -l | tr -d "[:space:]")"
if [ "$FINAL_COUNT" -lt 1 ]; then
  echo "GUARD_CODE=E_ZERO_FRAMES" >&2
  tail -n 35 /tmp/v24_blender.log >&2
  exit 27
fi

IN_FPS="24"
if [ "{audio_run_id}" = "LIVING_SHOWCASE" ]; then IN_FPS="12"; fi
echo "[POD s{shard_id}] 5. Encoding shard_{shard_id}.mp4 ($FINAL_COUNT unique frames @ ${{IN_FPS}}->24 FPS)..."
if ! ffmpeg -y -framerate "$IN_FPS" -pattern_type glob -i '/tmp/v24_frames/frame_*.png' \
  -r 24 -c:v libx264 -pix_fmt yuv420p -crf 18 -preset veryfast "/tmp/v24_out/shard_{shard_id}.mp4" >/tmp/v24_ff.log 2>&1; then
  echo "GUARD_CODE=E_FFMPEG_FAIL" >&2
  tail -n 25 /tmp/v24_ff.log >&2
  exit 28
fi
ls -lh /tmp/v24_out
""",
            encoding="utf-8",
        )

        bundle = Path("/tmp/v24_bundle.tar.gz")
        with tarfile.open(bundle, "w:gz") as tf:
            tf.add("v24/blender_v24_render.py", arcname="v24/blender_v24_render.py")
            tf.add("v24/render_living_city_showcase_gpu.py", arcname="v24/render_living_city_showcase_gpu.py")
            tf.add("trailer30/core", arcname="trailer30/core")
            tf.add(str(plan_path), arcname="v24_plan.json")
            tf.add(str(watchdog_sh), arcname="run_guarded.sh")
            if lipsync_local.is_file():
                tf.add(str(lipsync_local), arcname="lipsync_24fps.json")

        up = subprocess.run(["scp", *scp_opts, str(bundle), f"{target}:/tmp/v24_bundle.tar.gz"], capture_output=True, text=True, timeout=90)
        if up.returncode != 0:
            raise GuardError("E_SCP_UPLOAD", "Failed uploading bundle to pod", tail_text(up.stderr))

        run_budget = max(240, (stop_min - 2) * 60)
        rem = subprocess.run(
            ["ssh", *ssh_opts, target, "mkdir -p /tmp/v24_work && tar -xzf /tmp/v24_bundle.tar.gz -C /tmp/v24_work && bash /tmp/v24_work/run_guarded.sh"],
            capture_output=True, text=True, timeout=run_budget,
        )
        print(rem.stdout)
        if rem.returncode != 0:
            combined = rem.stderr + "\n" + rem.stdout
            gcode = "E_REMOTE_FAIL"
            for ln in combined.splitlines():
                if "GUARD_CODE=" in ln:
                    gcode = ln.split("GUARD_CODE=", 1)[1].strip().split()[0]
                    break
            raise GuardError(gcode, f"Remote pod aborted (rc={rem.returncode})", tail_text(combined, 40))

        mp4_local = out_dir / f"shard_{shard_id}.mp4"
        dl = subprocess.run(["scp", *scp_opts, f"{target}:/tmp/v24_out/shard_{shard_id}.mp4", str(mp4_local)], capture_output=True, text=True, timeout=180)
        if dl.returncode != 0 or not mp4_local.is_file() or mp4_local.stat().st_size < 10000:
            raise GuardError("E_SCP_PULL", "Failed pulling rendered shard MP4", tail_text(dl.stderr))

        if publish_world:
            subprocess.run(["scp", *scp_opts, f"{target}:/tmp/v24_out/toon_library_v1.blend", str(out_dir / "toon_library_v1.blend")], check=False, timeout=180)

        report["status"] = "SUCCESS"
        report["error_code"] = "NONE"
        report["mp4_bytes"] = mp4_local.stat().st_size
        report["message"] = f"Shard {shard_id} rendered f{start_frame}..f{end_frame} cleanly on NVIDIA GPU."

    except subprocess.TimeoutExpired as exc:
        report["error_code"] = "E_HARD_TIMEOUT"
        report["message"] = f"Hard SSH timeout reached ({exc.timeout}s) - destroying pod immediately."
        report["stderr_tail"] = tail_text(str(exc.stderr or exc.output or ""))
    except GuardError as exc:
        report["error_code"] = exc.code
        report["message"] = str(exc)
        report["stderr_tail"] = exc.stderr_tail
    except Exception as exc:
        report["error_code"] = "E_UNEXPECTED"
        report["message"] = f"{type(exc).__name__}: {exc}"
    finally:
        ok_destroy, note = destroy_instance_now(api_key, inst_id, ssh_key_id)
        if ok_destroy:
            Path(powerpod_ci.INSTANCE_ID_FILE).unlink(missing_ok=True)
            Path(powerpod_ci.SSH_KEY_ID_FILE).unlink(missing_ok=True)
        report["destroy_confirmed"] = ok_destroy
        report["destroy_note"] = note
        report["elapsed_sec"] = round(time.time() - t0, 1)
        if temp_key_path:
            temp_key_path.unlink(missing_ok=True)
        write_report(out_dir, report)

    if report["status"] != "SUCCESS":
        sys.exit(1)


if __name__ == "__main__":
    main()
