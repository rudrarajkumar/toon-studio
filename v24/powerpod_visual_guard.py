#!/usr/bin/env python3
"""
Dedicated Visual-Only PowerPod Kill-Switch Guard (Zero Audio / Zero Legacy V24 Coupling).
Fixes E_BOOT_TIMEOUT and protects credit balance:
  - Free 'scan' mode: inspects live /templates + cheapest active GPU offers (INR 0.00).
  - Full PowerPod boot-state support: requested, booting, settling, attaching_key (default 8m cap).
  - Instant kill on host container errors + automatic 2-host failover + dead-offer blacklist.
  - Works on ANY fast-booting CUDA/Ubuntu template (auto-downloads Blender 4.3.2 LTS if missing).
  - Strict NVIDIA hardware gate (blocks silent llvmpipe CPU fallback) + 45s frame-stall watchdog.
  - Guaranteed POST /instances/{id}/destroy in finally: + writes ID files for redundant Kill-Switch #2.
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

BLACKLIST_OFFER_IDS = {
    58936607079966,   # Docker daemon "No such container"
    193278236300766,  # Run #45 Host #1 boot timeout
    153858616307206,  # Run #45 Host #2 boot timeout
}

POWERPOD_BOOT_STATES = {
    "requested",
    "pending",
    "creating",
    "queued",
    "booting",
    "starting",
    "provisioning",
    "pulling",
    "settling",
    "attaching_key",
}

FATAL_BOOT_ERRORS = (
    "no such container",
    "error response from daemon",
    "manifest unknown",
    "pull access denied",
    "no space left",
    "failed to create",
    "insufficient",
)


class VisualGuardError(RuntimeError):
    def __init__(self, code: str, message: str, stderr_tail: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr_tail = stderr_tail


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


def fetch_cheapest_offers(api_key: str, gpu_filter: str, disk_gb: int, max_hourly: float, shard_idx: int = 0) -> list[dict]:
    gpu_chain = []
    for g in (gpu_filter, "RTX 3060", "RTX 4060 Ti", "RTX 4070", "RTX 3070", "RTX 3090"):
        gc = (g or "").strip()
        if gc and gc not in gpu_chain:
            gpu_chain.append(gc)

    pool = []
    seen = set()
    for gname in gpu_chain:
        try:
            offers = powerpod_ci.select_eligible_offers(api_key, gname, disk_gb=disk_gb, max_hourly=max_hourly) or []
        except (SystemExit, Exception):
            offers = []
        for o in offers:
            oid = int(o["id"])
            if oid in BLACKLIST_OFFER_IDS or oid in seen:
                continue
            seen.add(oid)
            pool.append(o)

    if not pool:
        # Relax price cap slightly only to show what exists if strict cap is empty
        for gname in gpu_chain[:3]:
            try:
                offers = powerpod_ci.select_eligible_offers(api_key, gname, disk_gb=disk_gb) or []
            except (SystemExit, Exception):
                offers = []
            for o in offers:
                oid = int(o["id"])
                if oid in BLACKLIST_OFFER_IDS or oid in seen:
                    continue
                seen.add(oid)
                pool.append(o)

    def offer_sort_key(o: dict):
        loc = str(o.get("location") or o.get("region") or o.get("country") or "").lower()
        is_cn = (loc.endswith(", cn") or "china" in loc or "henan" in loc or "guangdong" in loc or "beijing" in loc)
        return (1 if is_cn else 0, get_hourly_rate(o))

    pool.sort(key=offer_sort_key)
    if not pool:
        raise VisualGuardError("E_NO_OFFERS", f"No eligible GPU offers found across {gpu_chain}")
    shift = shard_idx % len(pool)
    return (pool[shift:] + pool[:shift])[:12]


def run_free_scan(api_key: str, out_dir: Path, gpu_filter: str, max_hourly: float):
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = ["=== VISUAL-ONLY POWERPOD FREE SCAN (INR 0.00) ==="]

    # 1) Balance / active instances check if endpoint available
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

    # 2) Templates list (so we pick the fastest-booting base image!)
    lines.append("\n--- AVAILABLE POWERPOD TEMPLATES ---")
    try:
        tpls = fetch_all_templates(api_key)
        for t in tpls:
            tid = t.get("id")
            name = t.get("name") or t.get("title") or "?"
            img = t.get("image") or t.get("docker_image") or ""
            lines.append(f"  template_id={str(tid):>3s} | {name:34s} | {img}")
    except Exception as exc:
        lines.append(f"  (template scan warning: {exc})")

    # 3) Cheapest eligible GPU offers
    lines.append(f"\n--- CHEAPEST LIVE GPU OFFERS (target <= {max_hourly}/hr) ---")
    try:
        offers = fetch_cheapest_offers(api_key, gpu_filter, disk_gb=20, max_hourly=max_hourly, shard_idx=0)
        for o in offers[:12]:
            rate = get_hourly_rate(o)
            loc = o.get("location") or o.get("region") or o.get("country") or ""
            vram = o.get("vram_gb") or o.get("gpu_ram_gb") or ""
            lines.append(
                f"  offer_id={str(o.get('id')):>16s} | {str(o.get('gpu')):14s} | "
                f"rate={rate:>5.1f}/hr | vram={vram}GB | {loc}"
            )
    except Exception as exc:
        lines.append(f"  (offer scan warning: {exc})")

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
        f"FRAME_RANGE:       {rep['start_frame']}..{rep['end_frame']} (step={rep['frame_step']})",
        f"GPU / OFFER:       {rep['gpu']} (offer_id={rep['offer_id']}, rate={rep['hourly_rate']}/hr, tpl={rep['template_id']})",
        f"INSTANCE_ID:       {rep['instance_id']}",
        f"DESTROY_CONFIRMED: {rep['destroy_confirmed']} ({rep['destroy_note']})",
        f"ELAPSED_SEC:       {rep['elapsed_sec']}s",
        f"MP4_BYTES:         {rep['mp4_bytes']}",
        f"MESSAGE:           {rep['message']}",
    ]
    if rep.get("failover_notes"):
        lines.append("FAILOVER_LOG:      " + " ; ".join(rep["failover_notes"]))
    if rep.get("stderr_tail"):
        lines.append("--- LOG TAIL ---")
        lines.append(rep["stderr_tail"])
    txt = "\n".join(lines) + "\n"
    (out_dir / f"visual_shard_{sid}_report.txt").write_text(txt, encoding="utf-8")
    print(txt)


def boot_and_ssh(
    api_key: str,
    shard_id: str,
    candidates: list[dict],
    tried: set[int],
    template_id: int,
    disk_gb: int,
    stop_min: int,
    boot_cap_min: int,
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
        payload = {
            "offer_id": oid,
            "template_id": template_id,
            "disk_gb": disk_gb,
            "stop_after_minutes": max(10, stop_min),
            "ssh_key_ids": [ssh_key_id],
        }
        print(f"[VGUARD s{shard_id}] Renting offer={oid} ({rep['gpu']} @ {rep['hourly_rate']}/hr, tpl={template_id}, disk={disk_gb}GB, stop={stop_min}m)", flush=True)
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
    print(f"[VGUARD s{shard_id}] Instance created: id={inst_id} (boot cap={boot_cap_min}m)", flush=True)

    deadline = time.time() + boot_cap_min * 60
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
        time.sleep(10)

    if not ssh_meta:
        raise VisualGuardError("E_BOOT_TIMEOUT", f"Instance {inst_id} did not reach running+SSH within {boot_cap_min}m", last_err_seen)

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
        time.sleep(8)

    raise VisualGuardError("E_SSH_UNREACHABLE", f"SSH unreachable on {target}:{port}", tail_text(last_ssh_err))


def main():
    t0 = time.time()
    mode = os.environ.get("VISUAL_MODE", "scan").strip().lower()
    gpu_filter = os.environ.get("GPU_FILTER", "RTX 4060 Ti").strip()
    max_hourly = float(os.environ.get("MAX_HOURLY", "22.0") or "22.0")
    out_dir = Path("visual_out")
    out_dir.mkdir(parents=True, exist_ok=True)

    api_key = powerpod_ci.get_api_key()
    if mode == "scan":
        run_free_scan(api_key, out_dir, gpu_filter, max_hourly)
        return

    shard_id = os.environ.get("SHARD_ID", "01").strip().zfill(2)
    shard_idx = max(0, int(shard_id) - 1)
    start_frame = int(os.environ.get("START_FRAME", "1"))
    end_frame = int(os.environ.get("END_FRAME", "120"))
    frame_step = max(1, int(os.environ.get("FRAME_STEP", "2")))
    samples = max(1, int(os.environ.get("SAMPLES", "4")))
    width = int(os.environ.get("RES_WIDTH", "1920"))
    height = int(os.environ.get("RES_HEIGHT", "1080"))
    template_id = int(os.environ.get("TEMPLATE_ID", "1"))
    offer_override = os.environ.get("OFFER_ID", "").strip()
    disk_gb = max(20, int(os.environ.get("DISK_GB", "20")))
    stop_min = int(os.environ.get("STOP_AFTER_MINUTES", "15"))
    boot_cap_min = max(4, min(10, int(os.environ.get("BOOT_CAP_MINUTES", "8"))))
    shotlist_rel = os.environ.get("SHOTLIST_PATH", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "rudrarajkumar/toon-studio")
    blend_url = os.environ.get("BLEND_URL", "").strip() or (
        f"https://github.com/{repo}/releases/download/library-v1/stryga_atp_city_master_v7_living.blend"
    )

    rep = {
        "shard_id": shard_id,
        "status": "FAILED",
        "error_code": "E_UNKNOWN",
        "start_frame": start_frame,
        "end_frame": end_frame,
        "frame_step": frame_step,
        "template_id": template_id,
        "gpu": gpu_filter,
        "offer_id": offer_override,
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

    inst_id = ""
    ssh_key_id: int | None = None
    temp_key_path: Path | None = None

    try:
        if shard_idx > 0:
            time.sleep(shard_idx * 6)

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
            candidates = [{"id": int(offer_override), "gpu": gpu_filter, "inr_per_hour": 0}]
        else:
            candidates = fetch_cheapest_offers(api_key, gpu_filter, disk_gb, max_hourly, shard_idx)

        tried: set[int] = set()
        target, ssh_opts, scp_opts = "", [], []
        for host_try in range(1, 3):
            try:
                inst_id, target, ssh_opts, scp_opts = boot_and_ssh(
                    api_key, shard_id, candidates, tried,
                    template_id, disk_gb, stop_min, boot_cap_min,
                    ssh_key_id, id_path, rep,
                )
                break
            except VisualGuardError as exc:
                fid = rep.get("instance_id", "")
                foid = rep.get("offer_id", "")
                if fid:
                    ok_d, _ = destroy_now(api_key, fid, None)
                    rep["failover_notes"].append(f"Host#{host_try} offer={foid} id={fid} ({exc.code}) -> destroyed={ok_d}")
                    inst_id = ""
                    rep["instance_id"] = ""
                    Path(powerpod_ci.INSTANCE_ID_FILE).unlink(missing_ok=True)
                if host_try < 2 and exc.code in ("E_HOST_DOCKER_ERR", "E_BOOT_FAILED", "E_BOOT_TIMEOUT", "E_SSH_UNREACHABLE"):
                    print(f"[VGUARD s{shard_id}] Failing over to Host#{host_try + 1}...", flush=True)
                    continue
                raise

        expected_frames = len(range(start_frame, end_frame + 1, frame_step))
        in_fps = max(1, round(24 / frame_step))
        shotlist_arg = "--shotlist /tmp/vis_work/shotlist.json" if (shotlist_rel and Path(shotlist_rel).is_file()) else ""

        pod_sh = Path("/tmp/run_visual_pod.sh")
        pod_sh.write_text(
            f"""#!/usr/bin/env bash
set -uo pipefail
mkdir -p /tmp/vis_work /tmp/vis_frames /tmp/vis_out

echo "[POD s{shard_id}] 1. NVIDIA Hardware Gate..."
if ! nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; then
  echo "GUARD_CODE=E_NO_NVIDIA" >&2
  exit 21
fi

echo "[POD s{shard_id}] 2. Parallel install of EGL/Vulkan libs + Blender 4.3.2 LTS + scene.blend..."
BLENDER_BIN="$(command -v blender || find /opt /usr/local /tmp/blender -maxdepth 3 -name blender -type f 2>/dev/null | head -n 1 || true)"

# Kick off parallel downloads while apt ensures runtime libraries
(curl -fsSL --retry 2 --max-time 120 -o /tmp/vis_work/scene.blend "{blend_url}" || echo "BLEND_DL_ERR" > /tmp/vis_dl_err) &
PID_BLEND=$!
PID_BL=""
if [ -z "$BLENDER_BIN" ]; then
  (curl -fsSL --retry 2 --max-time 180 "https://download.blender.org/release/Blender4.3/blender-4.3.2-linux-x64.tar.xz" -o /tmp/blender.tar.xz || echo "BLENDER_DL_ERR" > /tmp/vis_dl_err) &
  PID_BL=$!
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq ffmpeg curl xz-utils libglvnd0 libegl1 libgl1 libgles2 libvulkan1 libx11-6 libxi6 libxrender1 libxkbcommon0 libsm6 libxxf86vm1 libxfixes3 libglu1-mesa >/dev/null 2>&1 || true

wait "$PID_BLEND" || true
if [ -n "$PID_BL" ]; then
  wait "$PID_BL" || true
fi
if [ -f /tmp/vis_dl_err ] || [ ! -s /tmp/vis_work/scene.blend ]; then
  echo "GUARD_CODE=E_BLEND_DOWNLOAD" >&2
  cat /tmp/vis_dl_err 2>/dev/null >&2 || true
  exit 24
fi
if [ -z "$BLENDER_BIN" ]; then
  if [ ! -s /tmp/blender.tar.xz ]; then
    echo "GUARD_CODE=E_NO_BLENDER" >&2
    exit 22
  fi
  mkdir -p /tmp/blender
  tar -xf /tmp/blender.tar.xz -C /tmp/blender --strip-components=1
  rm -f /tmp/blender.tar.xz
  BLENDER_BIN="/tmp/blender/blender"
fi
echo "[POD s{shard_id}] Blender: $("$BLENDER_BIN" --version | head -n 1)"
ls -lh /tmp/vis_work/scene.blend

echo "[POD s{shard_id}] 3. Blender 4.3 Headless NVIDIA EGL/Vulkan Hardware Gate..."
unset DISPLAY
if [ -f /usr/share/glvnd/egl_vendor.d/10_nvidia.json ]; then
  export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
  export __GLX_VENDOR_LIBRARY_NAME=nvidia
fi
if [ -f /etc/vulkan/icd.d/nvidia_icd.json ]; then
  export VK_ICD_FILENAMES=/etc/vulkan/icd.d/nvidia_icd.json
fi

cat <<'PYPROBE' > /tmp/vis_gpu_probe.py
import time, bpy, gpu

if hasattr(gpu, "init"):
    try:
        gpu.init()
    except Exception:
        pass

info = {"renderer": "", "vendor": ""}
def _grab(_sc, *_a):
    try:
        r = str(gpu.platform.renderer_get() or "")
        v = str(gpu.platform.vendor_get() or "")
        if r and r != "Unknown":
            info["renderer"] = r
        if v and v != "Unknown":
            info["vendor"] = v
    except Exception as e:
        info["renderer"] = f"ERR:{e}"

bpy.app.handlers.render_pre.append(_grab)
bpy.app.handlers.render_post.append(_grab)

sc = bpy.context.scene
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        sc.render.engine = eng
        break
    except TypeError:
        pass
sc.render.resolution_x = 64
sc.render.resolution_y = 64
if hasattr(sc.eevee, "taa_render_samples"):
    sc.eevee.taa_render_samples = 1
sc.render.filepath = "/tmp/vis_probe.png"
t0 = time.time()
bpy.ops.render.render(write_still=True)
dt = round(time.time() - t0, 3)
_grab(sc)
print(f"GPU_VENDOR={info['vendor']}")
print(f"GPU_RENDERER={info['renderer']}")
print(f"PROBE_SEC={dt}")
PYPROBE

BACKEND_ARGS=""
PROBE="$("$BLENDER_BIN" -b --factory-startup --debug-gpu --python /tmp/vis_gpu_probe.py 2>&1 || true)"
echo "$PROBE" | grep -iE "GPU_VENDOR|GPU_RENDERER|PROBE_SEC|NVIDIA|GeForce|RTX|llvmpipe|softpipe|Error|Unable|Failed" | tail -n 15
if echo "$PROBE" | grep -qiE "NVIDIA|GeForce|RTX|Tesla|Quadro" && ! echo "$PROBE" | grep -qiE "llvmpipe|softpipe|swrast"; then
  echo "[POD s{shard_id}] Hardware NVIDIA EGL verified cleanly!"
else
  echo "[POD s{shard_id}] OpenGL/EGL probe did not confirm NVIDIA; probing Vulkan..."
  PROBE2="$("$BLENDER_BIN" -b --factory-startup --gpu-backend vulkan --debug-gpu --python /tmp/vis_gpu_probe.py 2>&1 || true)"
  echo "$PROBE2" | grep -iE "GPU_VENDOR|GPU_RENDERER|PROBE_SEC|NVIDIA|GeForce|RTX|llvmpipe|softpipe|Error|Unable|Failed" | tail -n 15
  if echo "$PROBE2" | grep -qiE "NVIDIA|GeForce|RTX|Tesla|Quadro" && ! echo "$PROBE2" | grep -qiE "llvmpipe|softpipe|swrast"; then
    BACKEND_ARGS="--gpu-backend vulkan"
    echo "[POD s{shard_id}] Hardware NVIDIA Vulkan verified cleanly!"
  else
    echo "[POD s{shard_id}] Full OpenGL probe tail:" >&2
    echo "$PROBE" | tail -n 20 >&2
    echo "[POD s{shard_id}] Full Vulkan probe tail:" >&2
    echo "$PROBE2" | tail -n 20 >&2
    echo "GUARD_CODE=E_GPU_CPU_FALLBACK" >&2
    exit 23
  fi
fi

echo "[POD s{shard_id}] 5. Rendering {expected_frames} unique frames ({start_frame}..{end_frame}, step={frame_step}, {width}x{height}, samples={samples})..."
"$BLENDER_BIN" -b --factory-startup $BACKEND_ARGS --python-exit-code 1 \\
  --python /tmp/vis_work/visual_render_worker.py -- \\
  --blend /tmp/vis_work/scene.blend {shotlist_arg} \\
  --start {start_frame} --end {end_frame} --frame-step {frame_step} \\
  --samples {samples} --width {width} --height {height} \\
  --out /tmp/vis_frames/frame_#### \\
  > /tmp/vis_blender.log 2>&1 &
BPID=$!

START_TS="$(date +%s)"
LAST_PROG_TS="$START_TS"
LAST_COUNT=0
STALL_CODE=""

while kill -0 "$BPID" 2>/dev/null; do
  sleep 6
  NOW="$(date +%s)"
  CUR_COUNT="$(find /tmp/vis_frames -maxdepth 1 -name "frame_*.png" 2>/dev/null | wc -l | tr -d "[:space:]")"
  if [ "$CUR_COUNT" -gt "$LAST_COUNT" ]; then
    ELAP="$((NOW - START_TS))"
    echo "[POD s{shard_id}] Progress: $CUR_COUNT / {expected_frames} frames (${{ELAP}}s)"
    LAST_COUNT="$CUR_COUNT"
    LAST_PROG_TS="$NOW"
  else
    IDLE="$((NOW - LAST_PROG_TS))"
    if [ "$CUR_COUNT" -eq 0 ] && [ "$IDLE" -ge 120 ]; then
      STALL_CODE="E_STARTUP_STALL"
      echo "GUARD_CODE=E_STARTUP_STALL (0 frames after ${{IDLE}}s)" >&2
      kill -9 "$BPID" 2>/dev/null || true
      break
    elif [ "$CUR_COUNT" -gt 0 ] && [ "$IDLE" -ge 45 ]; then
      STALL_CODE="E_FRAME_STALL"
      echo "GUARD_CODE=E_FRAME_STALL (stalled at frame $CUR_COUNT for ${{IDLE}}s)" >&2
      kill -9 "$BPID" 2>/dev/null || true
      break
    fi
  fi
done

wait "$BPID"
BRC=$?
if [ -n "$STALL_CODE" ]; then
  tail -n 35 /tmp/vis_blender.log >&2
  exit 25
fi
if [ "$BRC" -ne 0 ]; then
  echo "GUARD_CODE=E_BLENDER_CRASH" >&2
  tail -n 40 /tmp/vis_blender.log >&2
  exit 26
fi

FINAL_COUNT="$(find /tmp/vis_frames -maxdepth 1 -name "frame_*.png" 2>/dev/null | wc -l | tr -d "[:space:]")"
if [ "$FINAL_COUNT" -lt 1 ]; then
  echo "GUARD_CODE=E_ZERO_FRAMES" >&2
  tail -n 35 /tmp/vis_blender.log >&2
  exit 27
fi
grep "VISUAL-WORKER" /tmp/vis_blender.log || true

echo "[POD s{shard_id}] 6. Encoding visual_shard_{shard_id}.mp4 ($FINAL_COUNT frames @ {in_fps}->24 FPS)..."
if ! ffmpeg -y -framerate {in_fps} -pattern_type glob -i '/tmp/vis_frames/frame_*.png' \\
  -r 24 -c:v libx264 -pix_fmt yuv420p -crf 18 -preset veryfast -movflags +faststart \\
  "/tmp/vis_out/visual_shard_{shard_id}.mp4" >/tmp/vis_ff.log 2>&1; then
  echo "GUARD_CODE=E_FFMPEG_FAIL" >&2
  tail -n 25 /tmp/vis_ff.log >&2
  exit 28
fi
ls -lh /tmp/vis_out
""",
            encoding="utf-8",
        )

        bundle = Path("/tmp/visual_bundle.tar.gz")
        with tarfile.open(bundle, "w:gz") as tf:
            tf.add("v24/visual_render_worker.py", arcname="visual_render_worker.py")
            tf.add(str(pod_sh), arcname="run_visual_pod.sh")
            if shotlist_rel and Path(shotlist_rel).is_file():
                tf.add(shotlist_rel, arcname="shotlist.json")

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
        if rc != 0:
            gcode = "E_REMOTE_FAIL"
            for ln in out_lines:
                if "GUARD_CODE=" in ln:
                    gcode = ln.split("GUARD_CODE=", 1)[1].strip().split()[0]
                    break
            raise VisualGuardError(gcode, f"Remote render failed (rc={rc})", tail_text(comb, 40))

        mp4_local = out_dir / f"visual_shard_{shard_id}.mp4"
        dl = subprocess.run(["scp", *scp_opts, f"{target}:/tmp/vis_out/visual_shard_{shard_id}.mp4", str(mp4_local)], capture_output=True, text=True, timeout=180)
        if dl.returncode != 0 or not mp4_local.is_file() or mp4_local.stat().st_size < 10000:
            raise VisualGuardError("E_SCP_PULL", "Failed pulling rendered MP4", tail_text(dl.stderr))

        rep["status"] = "SUCCESS"
        rep["error_code"] = "NONE"
        rep["mp4_bytes"] = mp4_local.stat().st_size
        rep["message"] = f"Visual shard {shard_id} rendered f{start_frame}..f{end_frame} (step={frame_step}) cleanly on NVIDIA GPU."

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
