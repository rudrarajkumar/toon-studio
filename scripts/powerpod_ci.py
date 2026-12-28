#!/usr/bin/env python3
"""PowerPod CI helper using only the Python 3 standard library.

Subcommands:
  preflight   Read-only check of balance, active instances, templates, and offers.
  rent        Validate parameters and create a PowerPod instance.
  wait        Poll instance status until running and save non-secret SSH metadata.
  run-remote  Upload Blender script, run headless render remotely, and fetch outputs.
  destroy     Destroy the created instance with retries (idempotent on 404).
"""

import argparse
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_BASE = "https://powerpod.si/api/v1"
USER_AGENT = "toon-studio-ci/1.0"
INSTANCE_ID_FILE = "/tmp/powerpod_instance_id"
SSH_INFO_FILE = "/tmp/powerpod_ssh_info.json"
BOOT_STATES = {
    "requested",
    "booting",
    "settling",
    "attaching_key",
    "queued",
    "starting",
}
REDACT_SUBSTRINGS = ("token", "secret", "password", "api_key", "jupyter")


def get_api_key() -> str:
    key = os.environ.get("POWERPOD_API_KEY", "").strip()
    if not key:
        sys.exit("ERROR: POWERPOD_API_KEY environment variable is empty or missing.")
    return key


def parse_positive_int(name: str, raw: str) -> int:
    value = raw.strip()
    if not value.isdigit() or int(value) <= 0:
        sys.exit(f"ERROR: {name} must be a positive integer, got: {raw!r}")
    return int(value)


def parse_ssh_key_ids(raw: str) -> list[int]:
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    result: list[int] = []
    for part in parts:
        if not part.isdigit() or int(part) <= 0:
            sys.exit(
                f"ERROR: ssh_key_ids must be comma-separated positive integers, got: {raw!r}"
            )
        result.append(int(part))
    return result


def api_request(
    method: str,
    path: str,
    api_key: str,
    payload: dict | None = None,
    timeout: int = 20,
) -> tuple[int, dict | list | str]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        f"{API_BASE}{path}",
        data=data,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw:
                return resp.status, {}
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, body


def sanitize_mapping(obj: dict) -> dict:
    clean = {}
    for key, val in obj.items():
        if any(s in key.lower() for s in REDACT_SUBSTRINGS):
            continue
        clean[key] = val
    return clean


def resolve_instance_id(cli_value: str) -> str:
    inst_id = (cli_value or os.environ.get("INSTANCE_ID", "")).strip()
    if not inst_id and os.path.exists(INSTANCE_ID_FILE):
        with open(INSTANCE_ID_FILE, encoding="utf-8") as fh:
            inst_id = fh.read().strip()
    return inst_id


def parse_ssh_metadata(access: dict) -> dict | None:
    """Extract only non-secret SSH metadata (host, port, user) from instance.access."""
    user = str(access.get("ssh_user") or access.get("user") or "").strip()
    host = str(access.get("ssh_host") or access.get("host") or "").strip()
    port_raw = access.get("ssh_port") or access.get("port")
    port = int(port_raw) if str(port_raw or "").isdigit() else 22

    ssh_cmd = str(access.get("ssh_command") or "").strip()
    if ssh_cmd:
        tokens = shlex.split(ssh_cmd)
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            if tok == "-p" and idx + 1 < len(tokens) and tokens[idx + 1].isdigit():
                port = int(tokens[idx + 1])
                idx += 2
                continue
            if tok == "-l" and idx + 1 < len(tokens):
                user = tokens[idx + 1]
                idx += 2
                continue
            if tok in ("-i", "-o", "-J", "-F", "-c") and idx + 1 < len(tokens):
                idx += 2
                continue
            if tok.startswith("-") or tok == "ssh":
                idx += 1
                continue
            if "@" in tok and not host:
                parsed_user, parsed_host = tok.split("@", 1)
                user = user or parsed_user
                host = parsed_host
            elif not host:
                host = tok
            idx += 1

    if not host:
        return None
    return {"user": user or "root", "host": host, "port": port}


def cmd_preflight(args: argparse.Namespace) -> None:
    api_key = get_api_key()
    gpu_filter = (
        args.gpu_filter if args.gpu_filter is not None else os.environ.get("GPU_FILTER", "")
    ).strip()
    failed = False

    print("=== 1. Balance ===")
    try:
        code, bal = api_request("GET", "/balance", api_key)
        if code == 200 and isinstance(bal, dict):
            print(f"HTTP {code}: {sanitize_mapping(bal)}")
        else:
            print(f"HTTP {code}: {bal}")
            if code != 200:
                failed = True
    except urllib.error.URLError as exc:
        print(f"ERROR fetching balance: {exc}", file=sys.stderr)
        failed = True

    print("\n=== 2. Active Instances ===")
    try:
        code, insts = api_request("GET", "/instances", api_key)
        if code == 200:
            items = insts.get("instances", insts) if isinstance(insts, dict) else insts
            if not items:
                print("None (0 active instances).")
            else:
                for item in items:
                    if isinstance(item, dict):
                        summary = {
                            k: item.get(k)
                            for k in ("id", "name", "status", "gpu", "cost_so_far")
                            if k in item
                        }
                        print(summary)
        else:
            print(f"HTTP {code}: {insts}")
            failed = True
    except urllib.error.URLError as exc:
        print(f"ERROR fetching instances: {exc}", file=sys.stderr)
        failed = True

    print("\n=== 3. Templates ===")
    try:
        code, tmpls = api_request("GET", "/templates", api_key)
        if code == 200:
            items = tmpls.get("templates", tmpls) if isinstance(tmpls, dict) else tmpls
            if not items:
                print("None.")
            else:
                for tmpl in items:
                    if isinstance(tmpl, dict):
                        summary = {
                            k: tmpl.get(k)
                            for k in ("id", "name", "slug")
                            if k in tmpl
                        }
                        print(summary)
        else:
            print(f"HTTP {code}: {tmpls}")
            failed = True
    except urllib.error.URLError as exc:
        print(f"ERROR fetching templates: {exc}", file=sys.stderr)
        failed = True

    print("\n=== 4. Top 5 Cheapest Offers ===")
    params: dict[str, str | int] = {"sort": "price", "limit": 5}
    if gpu_filter:
        params["gpu"] = gpu_filter
    qs = urllib.parse.urlencode(params)
    try:
        code, offers = api_request("GET", f"/offers?{qs}", api_key)
        if code == 200:
            items = offers.get("offers", offers) if isinstance(offers, dict) else offers
            if not items:
                print("No matching offers found.")
            else:
                for offer in items[:5]:
                    if isinstance(offer, dict):
                        summary = {
                            k: offer.get(k)
                            for k in (
                                "id",
                                "gpu",
                                "num_gpus",
                                "npr_per_hour",
                                "per_gpu_per_hour",
                                "reliability",
                                "country",
                            )
                            if k in offer
                        }
                        print(summary)
        else:
            print(f"HTTP {code}: {offers}")
            failed = True
    except urllib.error.URLError as exc:
        print(f"ERROR fetching offers: {exc}", file=sys.stderr)
        failed = True

    if failed:
        sys.exit(1)


def cmd_rent(args: argparse.Namespace) -> None:
    api_key = get_api_key()

    offer_raw = args.offer_id if args.offer_id is not None else os.environ.get("OFFER_ID", "")
    template_raw = args.template_id if args.template_id is not None else os.environ.get("TEMPLATE_ID", "")
    disk_raw = args.disk_gb if args.disk_gb is not None else os.environ.get("DISK_GB", "")
    stop_raw = (
        args.stop_after_minutes
        if args.stop_after_minutes is not None
        else os.environ.get("STOP_AFTER_MINUTES", "")
    )
    ssh_raw = args.ssh_key_ids if args.ssh_key_ids is not None else os.environ.get("SSH_KEY_IDS", "")

    payload: dict[str, int | list[int]] = {
        "offer_id": parse_positive_int("offer_id", offer_raw),
        "template_id": parse_positive_int("template_id", template_raw),
        "disk_gb": parse_positive_int("disk_gb", disk_raw),
        "stop_after_minutes": parse_positive_int("stop_after_minutes", stop_raw),
    }

    ssh_key_ids = parse_ssh_key_ids(ssh_raw)
    if ssh_key_ids:
        payload["ssh_key_ids"] = ssh_key_ids

    try:
        code, data = api_request("POST", "/instances", api_key, payload=payload, timeout=30)
    except urllib.error.URLError as exc:
        print(f"Rent failed with network error: {exc}", file=sys.stderr)
        sys.exit(1)

    if code < 200 or code >= 300:
        print(f"Rent failed with HTTP {code}: {data}", file=sys.stderr)
        sys.exit(1)

    inst = data.get("instance", data) if isinstance(data, dict) else {}
    inst_id = inst.get("id") if isinstance(inst, dict) else None
    if not inst_id:
        keys = list(data.keys()) if isinstance(data, dict) else type(data).__name__
        sys.exit(f"ERROR: No instance id in response (keys: {keys})")

    # Persist immediately in both places so the kill-switch always finds it.
    with open(INSTANCE_ID_FILE, "w", encoding="utf-8") as fh:
        fh.write(str(inst_id))

    github_output = os.environ.get("GITHUB_OUTPUT", "").strip()
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(f"instance_id={inst_id}\n")

    print(f"instance_id={inst_id}, status={inst.get('status')}")


def cmd_wait(args: argparse.Namespace) -> None:
    api_key = get_api_key()
    inst_id = resolve_instance_id(args.instance_id or "")
    if not inst_id:
        sys.exit("ERROR: INSTANCE_ID is empty and no saved instance ID was found.")

    max_wait_raw = (
        args.max_wait_minutes
        if args.max_wait_minutes is not None
        else os.environ.get("MAX_WAIT_MINUTES", "8")
    )
    max_wait_minutes = parse_positive_int("max_wait_minutes", max_wait_raw)
    deadline = time.time() + max_wait_minutes * 60

    while time.time() < deadline:
        try:
            code, data = api_request(
                "GET", f"/instances/{urllib.parse.quote(inst_id, safe='')}", api_key
            )
        except urllib.error.URLError as exc:
            print(f"Poll network error: {exc}")
            time.sleep(10)
            continue

        if code < 200 or code >= 300:
            print(f"Poll HTTP {code}: {data}")
            time.sleep(10)
            continue

        inst = data.get("instance", data) if isinstance(data, dict) else {}
        status = str(inst.get("status", "unknown")).lower()

        if status == "running":
            access = inst.get("access") if isinstance(inst.get("access"), dict) else {}
            ssh_meta = parse_ssh_metadata(access)
            ssh_available = ssh_meta is not None
            if ssh_meta is not None:
                Path(SSH_INFO_FILE).write_text(json.dumps(ssh_meta, indent=2), encoding="utf-8")
            print(f"status=running, ssh_available={ssh_available}")
            sys.exit(0)

        if status not in BOOT_STATES:
            print(f"ERROR: status={status}, last_error={inst.get('last_error')}")
            sys.exit(1)

        print(f"status={status}")
        time.sleep(10)

    sys.exit(f"ERROR: Timed out after {max_wait_minutes} minutes waiting for instance {inst_id}.")


def cmd_run_remote(args: argparse.Namespace) -> None:
    ssh_info_path = Path(args.ssh_info or SSH_INFO_FILE)
    if not ssh_info_path.is_file():
        sys.exit(f"ERROR: SSH metadata file not found: {ssh_info_path}")

    ssh_meta = json.loads(ssh_info_path.read_text(encoding="utf-8"))
    host = str(ssh_meta.get("host") or "").strip()
    user = str(ssh_meta.get("user") or "root").strip()
    port = int(ssh_meta.get("port") or 22)
    if not host:
        sys.exit("ERROR: SSH metadata is missing 'host'.")

    local_script = Path(args.script).resolve()
    if not local_script.is_file():
        sys.exit(f"ERROR: Local Blender script not found: {local_script}")

    remote_script = "/tmp/ticket1_v3_vertical_slice.py"
    remote_out = "/tmp/ticket1_out"
    local_out = Path(args.out_dir)
    local_out.mkdir(parents=True, exist_ok=True)

    ssh_key_env = os.environ.get("POWERPOD_SSH_KEY", "").strip()
    key_path: Path | None = None
    try:
        ssh_opts = [
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=20",
        ]
        if ssh_key_env:
            fd, tmp_name = tempfile.mkstemp(prefix="powerpod_id_", dir="/tmp")
            os.close(fd)
            key_path = Path(tmp_name)
            key_content = ssh_key_env if ssh_key_env.endswith("\n") else ssh_key_env + "\n"
            key_path.write_text(key_content, encoding="utf-8")
            os.chmod(key_path, stat.S_IRUSR | stat.S_IWUSR)
            ssh_opts.extend(["-i", str(key_path)])
        else:
            sys.exit(
                "ERROR: POWERPOD_SSH_KEY secret is missing. Add your private SSH key "
                "as the POWERPOD_SSH_KEY GitHub Actions secret before running remote renders."
            )

        target = f"{user}@{host}"
        scp_upload = [
            "scp",
            "-P", str(port),
            *ssh_opts,
            str(local_script),
            f"{target}:{remote_script}",
        ]
        print(f"Uploading {local_script.name} -> {remote_script}")
        subprocess.run(scp_upload, check=True)

        remote_cmd = (
            f"rm -rf {shlex.quote(remote_out)} && mkdir -p {shlex.quote(remote_out)} && "
            f"blender --background --python {shlex.quote(remote_script)} -- --out {shlex.quote(remote_out)}"
        )
        ssh_exec = [
            "ssh",
            "-p", str(port),
            *ssh_opts,
            target,
            remote_cmd,
        ]
        print("Running headless Blender vertical-slice benchmark...")
        subprocess.run(ssh_exec, check=True)

        scp_download = [
            "scp",
            "-r",
            "-P", str(port),
            *ssh_opts,
            f"{target}:{remote_out}/.",
            str(local_out),
        ]
        print(f"Downloading {remote_out}/ -> {local_out}/")
        subprocess.run(scp_download, check=True)

        downloaded = sorted(p.name for p in local_out.iterdir())
        print(f"Downloaded {len(downloaded)} artifact file(s): {downloaded}")
    finally:
        if key_path is not None and key_path.exists():
            key_path.unlink(missing_ok=True)


def cmd_destroy(args: argparse.Namespace) -> None:
    inst_id = resolve_instance_id(args.instance_id or "")
    if not inst_id:
        print("No instance_id found (check_only mode or rent did not create an instance). Nothing to destroy.")
        sys.exit(0)

    api_key = os.environ.get("POWERPOD_API_KEY", "").strip()
    if not api_key:
        sys.exit(
            f"CRITICAL: POWERPOD_API_KEY is missing! Cannot destroy instance {inst_id}. "
            "Destroy it manually in https://powerpod.si/app#instances immediately."
        )

    encoded_id = urllib.parse.quote(inst_id, safe="")
    for attempt in range(1, 4):
        try:
            code, data = api_request("POST", f"/instances/{encoded_id}/destroy", api_key)
            if 200 <= code < 300:
                print(f"Destroy attempt {attempt}: HTTP {code} - instance {inst_id} destroyed.")
                sys.exit(0)
            if code == 404:
                print(f"Destroy attempt {attempt}: HTTP 404 - instance {inst_id} already gone.")
                sys.exit(0)
            print(f"Destroy attempt {attempt} failed: HTTP {code} {data}", file=sys.stderr)
        except urllib.error.URLError as exc:
            print(f"Destroy attempt {attempt} network error: {exc}", file=sys.stderr)

        if attempt < 3:
            time.sleep(5)

    sys.exit(
        f"CRITICAL: Failed to destroy instance {inst_id} after 3 attempts! "
        "Destroy it manually in https://powerpod.si/app#instances immediately."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PowerPod CI helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_preflight = subparsers.add_parser("preflight", help="Read-only PowerPod preflight check")
    p_preflight.add_argument("--gpu-filter", default=None, help="GPU filter for offer search")
    p_preflight.set_defaults(func=cmd_preflight)

    p_rent = subparsers.add_parser("rent", help="Rent a PowerPod instance")
    p_rent.add_argument("--offer-id", default=None, help="Positive integer offer_id")
    p_rent.add_argument("--template-id", default=None, help="Positive integer template_id")
    p_rent.add_argument("--disk-gb", default=None, help="Positive integer disk_gb")
    p_rent.add_argument("--stop-after-minutes", default=None, help="Positive integer stop_after_minutes")
    p_rent.add_argument("--ssh-key-ids", default=None, help="Optional comma-separated integer SSH key IDs")
    p_rent.set_defaults(func=cmd_rent)

    p_wait = subparsers.add_parser("wait", help="Wait for an instance to enter running state")
    p_wait.add_argument("--instance-id", default=None, help="PowerPod instance ID")
    p_wait.add_argument("--max-wait-minutes", default=None, help="Max minutes to wait")
    p_wait.set_defaults(func=cmd_wait)

    p_remote = subparsers.add_parser(
        "run-remote", help="Upload Blender script, execute remotely, and download outputs"
    )
    p_remote.add_argument(
        "--ssh-info", default=SSH_INFO_FILE, help="Path to non-secret SSH metadata JSON"
    )
    p_remote.add_argument(
        "--script",
        default="blender/ticket1_v3_vertical_slice.py",
        help="Local Blender script path",
    )
    p_remote.add_argument(
        "--out-dir", default="ticket1_out", help="Local destination directory for downloaded renders"
    )
    p_remote.set_defaults(func=cmd_run_remote)

    p_destroy = subparsers.add_parser("destroy", help="Destroy a PowerPod instance with retries")
    p_destroy.add_argument("--instance-id", default=None, help="PowerPod instance ID")
    p_destroy.set_defaults(func=cmd_destroy)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
