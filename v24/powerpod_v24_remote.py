#!/usr/bin/env python3
"""
Guarded SSH remote runner executed ONLY inside Render PowerPod (Kill-Switch Guard).
Never rents or destroys pods directly; relies exclusively on powerpod_guard.yml's
rent -> wait -> run -> if: always() destroy & ephemeral SSH key cleanup lifecycle.
"""
import os
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import powerpod_ci  # noqa: E402


def find_ssh_key_file() -> Path:
    # 1. Check POWERPOD_SSH_KEY env secret first
    raw_key = os.environ.get("POWERPOD_SSH_KEY", "").strip()
    if raw_key:
        kp = Path("/tmp/v24_guard_ssh_key")
        kp.write_text(raw_key + ("\n" if not raw_key.endswith("\n") else ""), encoding="utf-8")
        kp.chmod(0o600)
        return kp
    # 2. Reuse ephemeral ed25519 key created by powerpod_ci.py rent
    for cand in (
        Path("/tmp/powerpod_ephemeral_ed25519"),
        Path("/tmp/powerpod_ssh_key"),
        Path(".powerpod_ssh_key"),
        *sorted(Path("/tmp").glob("*powerpod*key*")),
        *sorted(Path("/tmp").glob("*ed25519*")),
    ):
        if cand.is_file() and cand.suffix != ".pub" and cand.stat().st_size > 100:
            cand.chmod(0o600)
            return cand
    raise SystemExit("ERROR: Could not locate SSH private key created by powerpod_ci.py rent.")


def main():
    api_key = powerpod_ci.get_api_key()
    instance_id = os.environ.get("INSTANCE_ID", "").strip()
    if not instance_id:
        raise SystemExit("ERROR: INSTANCE_ID missing (must run inside powerpod_guard.yml).")

    episode_score = os.environ.get("EPISODE_SCORE", "v24/episodes/ep01_zero_percent_luck.v24")
    start_frame = int(os.environ.get("START_FRAME", "1"))
    end_frame = int(os.environ.get("END_FRAME", "120"))
    shard_id = os.environ.get("SHARD_ID", "01")
    publish_world = os.environ.get("PUBLISH_WORLD_BUILD", "true").lower() == "true"
    stop_min = int(os.environ.get("STOP_AFTER_MINUTES", "20"))
    repo = os.environ.get("GITHUB_REPOSITORY", "rudrarajkumar/toon-studio")

    # Compile literal 24 FPS plan on GitHub CPU (₹0) before sending to PowerPod GPU
    plan_path = Path("/tmp/v24_plan.json")
    subprocess.run(
        [sys.executable, "v24/v24_compiler.py", "--score", episode_score, "--out", str(plan_path)],
        check=True,
    )

    # Resolve live SSH endpoint via powerpod_ci
    code, inst = powerpod_ci.api_request("GET", f"/instances/{instance_id}", api_key)
    if code >= 400 or not isinstance(inst, dict):
        raise SystemExit(f"ERROR: Failed fetching PowerPod instance {instance_id}: HTTP {code}")
    ssh_meta = powerpod_ci.parse_ssh_metadata(inst.get("access", inst))
    if not ssh_meta:
        raise SystemExit(f"ERROR: No SSH metadata found on instance {instance_id}")

    host = ssh_meta["host"]
    port = str(ssh_meta["port"])
    user = ssh_meta.get("user", "root")
    key_file = find_ssh_key_file()

    # Bundle lightweight v24 scripts + compiled plan
    bundle = Path("/tmp/v24_bundle.tar.gz")
    with tarfile.open(bundle, "w:gz") as tf:
        tf.add("v24/blender_v24_render.py", arcname="blender_v24_render.py")
        tf.add(str(plan_path), arcname="v24_plan.json")

    ssh_opts = ["-i", str(key_file), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-p", port]
    scp_opts = ["-i", str(key_file), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-P", port]
    remote = f"{user}@{host}"

    subprocess.run(["scp", *scp_opts, str(bundle), f"{remote}:/tmp/v24_bundle.tar.gz"], check=True)

    save_lib_flag = "--save-library /tmp/v24_out/toon_library_v1.blend" if publish_world else ""
    budget_sec = max(180, (stop_min - 3) * 60)
    remote_cmd = (
        "set -euo pipefail; "
        "nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; "
        "apt-get update -qq && apt-get install -y -qq ffmpeg unzip curl libegl1 libgl1 >/dev/null; "
        "mkdir -p /tmp/v24_work /tmp/v24_assets /tmp/v24_library /tmp/v24_frames /tmp/v24_out; "
        "tar -xzf /tmp/v24_bundle.tar.gz -C /tmp/v24_work; "
        f"curl -fsSL -o /tmp/v24_library/toon_library_v1.blend https://github.com/{repo}/releases/download/library-v1/toon_library_v1.blend || true; "
        "for pack in polyhaven_skies_v1.zip luck0_story_props_v1.zip quaternius_ual_core_v1.zip; do "
        f"  curl -fsSL -o /tmp/$pack https://github.com/{repo}/releases/download/assets-v1/$pack && unzip -qo /tmp/$pack -d /tmp/v24_assets/${{pack%.zip}} || true; "
        "done; "
        f"timeout {budget_sec} blender -b --factory-startup --python /tmp/v24_work/blender_v24_render.py -- "
        f"--plan /tmp/v24_work/v24_plan.json --assets-dir /tmp/v24_assets --library-blend /tmp/v24_library/toon_library_v1.blend "
        f"--start {start_frame} --end {end_frame} --out /tmp/v24_frames/frame_#### {save_lib_flag}; "
        f"ffmpeg -y -framerate 24 -start_number {start_frame} -i /tmp/v24_frames/frame_%04d.png "
        f"-c:v libx264 -pix_fmt yuv420p -crf 18 -preset veryfast /tmp/v24_out/shard_{shard_id}.mp4; "
        "ls -lh /tmp/v24_out"
    )
    subprocess.run(["ssh", *ssh_opts, remote, remote_cmd], check=True)

    out_local = Path("v24_out")
    out_local.mkdir(parents=True, exist_ok=True)
    subprocess.run(["scp", *scp_opts, f"{remote}:/tmp/v24_out/shard_{shard_id}.mp4", str(out_local / f"shard_{shard_id}.mp4")], check=True)
    if publish_world:
        subprocess.run(["scp", *scp_opts, f"{remote}:/tmp/v24_out/toon_library_v1.blend", str(out_local / "toon_library_v1.blend")], check=False)
    print(f"[V24-GUARD] Pulled shard_{shard_id}.mp4 cleanly to v24_out/")


if __name__ == "__main__":
    main()
