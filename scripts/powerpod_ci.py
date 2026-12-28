#!/usr/bin/env python3
"""PowerPod CI helper using only the Python 3 standard library.

Subcommands:
  preflight  Read-only check of balance, active instances, templates, and offers.
  rent       Validate parameters and create a PowerPod instance.
  wait       Poll instance status until running or abort on non-boot failure.
  destroy    Destroy the created instance with retries (idempotent on 404).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://powerpod.si/api/v1"
USER_AGENT = "toon-studio-ci/1.0"
INSTANCE_ID_FILE = "/tmp/powerpod_instance_id"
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


def cmd_preflight(args: argparse.Namespace) -> None:
    api_key = get_api_key()
    gpu_filter = (args.gpu_filter if args.gpu_filter is not None else os.environ.get("GPU_FILTER", "")).strip()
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
            code, data = api_request("GET", f"/instances/{urllib.parse.quote(inst_id, safe='')}", api_key)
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
            ssh_available = bool(access.get("ssh_command"))
            print(f"status=running, ssh_available={ssh_available}")
            sys.exit(0)

        if status not in BOOT_STATES:
            print(f"ERROR: status={status}, last_error={inst.get('last_error')}")
            sys.exit(1)

        print(f"status={status}")
        time.sleep(10)

    sys.exit(f"ERROR: Timed out after {max_wait_minutes} minutes waiting for instance {inst_id}.")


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
