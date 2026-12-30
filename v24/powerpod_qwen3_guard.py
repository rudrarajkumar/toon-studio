#!/usr/bin/env python3
"""
Guarded PowerPod GPU Runner for Qwen3-TTS VoiceDesign Audition.
Executes exclusively inside Render PowerPod (Kill-Switch Guard) (powerpod_guard.yml).
Reuses v24/powerpod_v24_guard.py's broken-host blacklist, 2-host failover,
instant POST /instances/{id}/destroy in finally:, and structured error reporting.
"""
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "v24"))
import powerpod_ci  # noqa: E402
import powerpod_v24_guard as g  # noqa: E402


def main():
    t0 = time.time()
    gpu_filter = os.environ.get("GPU_FILTER", "RTX 4060 Ti").strip()
    template_id = int(os.environ.get("TEMPLATE_ID", "1"))  # Template 1 = PyTorch + CUDA preinstalled
    disk_gb = max(25, int(os.environ.get("DISK_GB", "25")))
    stop_min = int(os.environ.get("STOP_AFTER_MINUTES", "15"))
    boot_cap_min = min(4, int(os.environ.get("MAX_WAIT_MINUTES", "4")))

    out_dir = Path("v24_voice_out")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "shard_id": "VOICE",
        "status": "FAILED",
        "error_code": "E_UNKNOWN",
        "gpu": gpu_filter,
        "offer_id": "",
        "hourly_rate": "",
        "instance_id": "",
        "destroy_confirmed": False,
        "destroy_note": "",
        "elapsed_sec": 0,
        "files_pulled": [],
        "message": "",
        "failover_notes": [],
        "stderr_tail": "",
    }

    api_key = powerpod_ci.get_api_key()
    inst_id = ""
    ssh_key_id = None
    temp_key_path = None

    try:
        orig_run = os.environ.get("GITHUB_RUN_ID", str(int(time.time()))).strip()
        os.environ["GITHUB_RUN_ID"] = f"{orig_run}-qwen3"
        ssh_key_id = powerpod_ci.generate_and_register_ssh_key(api_key)

        ssh_key_env = os.environ.get("POWERPOD_SSH_KEY", "").strip()
        if ssh_key_env:
            fd, tmp_name = tempfile.mkstemp(prefix="pp_qwen3_id_", dir="/tmp")
            os.close(fd)
            temp_key_path = Path(tmp_name)
            temp_key_path.write_text(ssh_key_env if ssh_key_env.endswith("\n") else ssh_key_env + "\n", encoding="utf-8")
            os.chmod(temp_key_path, 0o600)
            id_path = temp_key_path
        else:
            id_path = Path(powerpod_ci.EPHEMERAL_KEY_PATH)
            os.chmod(id_path, 0o600)

        candidates = g.pick_shard_candidates(api_key, gpu_filter, disk_gb, 0)
        tried = set()
        target = ""
        ssh_opts, scp_opts = [], []

        for host_try in range(1, 3):
            try:
                inst_id, target, ssh_opts, scp_opts = g.boot_and_verify_ssh(
                    api_key, "VOICE", candidates, tried,
                    template_id, disk_gb, stop_min, boot_cap_min,
                    ssh_key_id, id_path, report,
                )
                break
            except g.GuardError as exc:
                failed_id = report.get("instance_id", "")
                if failed_id:
                    ok_d, _ = g.destroy_instance_now(api_key, failed_id, None)
                    report["failover_notes"].append(f"Host#{host_try} id={failed_id} failed ({exc.code}) -> destroyed={ok_d}")
                    inst_id = ""
                    report["instance_id"] = ""
                    Path(powerpod_ci.INSTANCE_ID_FILE).unlink(missing_ok=True)
                if host_try < 2 and exc.code in ("E_HOST_DOCKER_ERR", "E_BOOT_FAILED", "E_BOOT_TIMEOUT", "E_SSH_UNREACHABLE"):
                    continue
                raise

        remote_sh = Path("/tmp/run_qwen3_audition.sh")
        remote_sh.write_text(
            """#!/usr/bin/env bash
set -uo pipefail
mkdir -p /tmp/qwen3_out
if ! nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; then
  echo "GUARD_CODE=E_NO_NVIDIA" >&2
  exit 21
fi
PY_BIN="$(command -v python3 || command -v python)"
echo "[POD VOICE] Python: $("$PY_BIN" --version) | Installing qwen-tts & soundfile..."
if ! command -v sox >/dev/null 2>&1; then
  apt-get update -qq && apt-get install -y -qq sox libsox-fmt-all >/dev/null 2>&1 || true
fi
"$PY_BIN" -m pip install -q -U qwen-tts soundfile 2>&1 | tail -n 15

echo "[POD VOICE] Launching Qwen3-TTS-12Hz-1.7B-VoiceDesign with anti-idle watchdog..."
"$PY_BIN" -u /tmp/qwen3_work/qwen3_voice_audition.py --out /tmp/qwen3_out > /tmp/qwen3_tts.log 2>&1 &
TPID=$!

START_TS="$(date +%s)"
LAST_TS="$START_TS"
LAST_N=0
STALL=""

while kill -0 "$TPID" 2>/dev/null; do
  sleep 8
  NOW="$(date +%s)"
  CUR_N="$(find /tmp/qwen3_out -maxdepth 1 -name '*.wav' 2>/dev/null | wc -l | tr -d ' ')"
  if [ "$CUR_N" -gt "$LAST_N" ]; then
    echo "[POD VOICE] Progress: $CUR_N / 11 WAVs ready ($((NOW - START_TS))s elapsed)"
    LAST_N="$CUR_N"
    LAST_TS="$NOW"
  else
    IDLE="$((NOW - LAST_TS))"
    if [ "$CUR_N" -eq 0 ] && [ "$IDLE" -ge 300 ]; then
      STALL="E_MODEL_LOAD_STALL"
      echo "GUARD_CODE=E_MODEL_LOAD_STALL (0 wavs after ${IDLE}s)" >&2
      kill -9 "$TPID" 2>/dev/null || true
      break
    elif [ "$CUR_N" -gt 0 ] && [ "$IDLE" -ge 90 ]; then
      STALL="E_TTS_STALL"
      echo "GUARD_CODE=E_TTS_STALL (stalled at $CUR_N wavs for ${IDLE}s)" >&2
      kill -9 "$TPID" 2>/dev/null || true
      break
    fi
  fi
done

wait "$TPID"
RC=$?
cat /tmp/qwen3_tts.log | tail -n 35
if [ -n "$STALL" ]; then exit 25; fi
if [ "$RC" -ne 0 ]; then
  echo "GUARD_CODE=E_QWEN3_CRASH (rc=$RC)" >&2
  exit 26
fi
tar -czf /tmp/qwen3_audition_bundle.tar.gz -C /tmp/qwen3_out .
ls -lh /tmp/qwen3_audition_bundle.tar.gz
""",
            encoding="utf-8",
        )

        bundle = Path("/tmp/qwen3_work_bundle.tar.gz")
        with tarfile.open(bundle, "w:gz") as tf:
            tf.add("v24/qwen3_voice_audition.py", arcname="qwen3_voice_audition.py")
            tf.add(str(remote_sh), arcname="run_qwen3_audition.sh")

        up = subprocess.run(["scp", *scp_opts, str(bundle), f"{target}:/tmp/qwen3_work_bundle.tar.gz"], capture_output=True, text=True, timeout=60)
        if up.returncode != 0:
            raise g.GuardError("E_SCP_UPLOAD", "Failed uploading Qwen3 bundle", g.tail_text(up.stderr))

        rem = subprocess.run(
            ["ssh", *ssh_opts, target, "mkdir -p /tmp/qwen3_work && tar -xzf /tmp/qwen3_work_bundle.tar.gz -C /tmp/qwen3_work && bash /tmp/qwen3_work/run_qwen3_audition.sh"],
            capture_output=True, text=True, timeout=max(360, (stop_min - 2) * 60),
        )
        print(rem.stdout)
        if rem.returncode != 0:
            comb = rem.stderr + "\n" + rem.stdout
            gcode = "E_QWEN3_FAIL"
            for ln in comb.splitlines():
                if "GUARD_CODE=" in ln:
                    gcode = ln.split("GUARD_CODE=", 1)[1].strip().split()[0]
                    break
            raise g.GuardError(gcode, f"Qwen3-TTS pod aborted (rc={rem.returncode})", g.tail_text(comb, 40))

        tar_local = out_dir / "qwen3_audition_bundle.tar.gz"
        dl = subprocess.run(["scp", *scp_opts, f"{target}:/tmp/qwen3_audition_bundle.tar.gz", str(tar_local)], capture_output=True, text=True, timeout=120)
        if dl.returncode != 0 or not tar_local.is_file():
            raise g.GuardError("E_SCP_PULL", "Failed pulling Qwen3 audition tar", g.tail_text(dl.stderr))

        with tarfile.open(tar_local, "r:gz") as tf:
            tf.extractall(out_dir)
        tar_local.unlink(missing_ok=True)
        report["files_pulled"] = sorted([p.name for p in out_dir.glob("*.wav")])
        report["status"] = "SUCCESS"
        report["error_code"] = "NONE"
        report["message"] = f"Generated {len(report['files_pulled'])} real expressive Qwen3-TTS WAVs cleanly."

    except g.GuardError as exc:
        report["error_code"] = exc.code
        report["message"] = str(exc)
        report["stderr_tail"] = exc.stderr_tail
    except Exception as exc:
        report["error_code"] = "E_UNEXPECTED"
        report["message"] = f"{type(exc).__name__}: {exc}"
    finally:
        ok_d, note_d = g.destroy_instance_now(api_key, inst_id, ssh_key_id)
        if ok_d:
            Path(powerpod_ci.INSTANCE_ID_FILE).unlink(missing_ok=True)
            Path(powerpod_ci.SSH_KEY_ID_FILE).unlink(missing_ok=True)
        report["destroy_confirmed"] = ok_d
        report["destroy_note"] = note_d
        report["elapsed_sec"] = round(time.time() - t0, 1)
        if temp_key_path:
            temp_key_path.unlink(missing_ok=True)
        (out_dir / "qwen3_voice_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))

    if report["status"] != "SUCCESS":
        sys.exit(1)


if __name__ == "__main__":
    main()
