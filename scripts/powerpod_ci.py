#!/usr/bin/env python3
"""PowerPod CI helper using only the Python 3 standard library.

Subcommands:
  preflight   Read-only check of balance, active instances, templates, and offers.
  rent        Auto-pick offer (if blank), register ephemeral SSH key, rent instance.
  wait        Poll instance status until running and save non-secret SSH metadata.
  run-remote  Wait for SSH, upload Blender script, render remotely, download outputs.
  destroy     Destroy instance (3 retries) and delete ephemeral SSH key.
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
SSH_KEY_ID_FILE = "/tmp/powerpod_ssh_key_id"
SSH_INFO_FILE = "/tmp/powerpod_ssh_info.json"
EPHEMERAL_KEY_PATH = Path("/tmp/pp_ci_key")
EPHEMERAL_PUB_PATH = Path("/tmp/pp_ci_key.pub")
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


def parse_positive_int(name: str, raw: str, minimum: int = 1, maximum: int | None = None) -> int:
    value = raw.strip()
    if not value.isdigit() or int(value) < minimum:
        sys.exit(f"ERROR: {name} must be an integer >= {minimum}, got: {raw!r}")
    parsed = int(value)
    if maximum is not None and parsed > maximum:
        sys.exit(f"ERROR: {name} must be an integer <= {maximum}, got: {raw!r}")
    return parsed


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
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


def sanitize_mapping(obj: dict) -> dict:
    clean = {}
    for key, val in obj.items():
        if any(s in key.lower() for s in REDACT_SUBSTRINGS):
            continue
        clean[key] = val
    return clean


def resolve_saved_id(cli_value: str, env_var: str, file_path: str) -> str:
    value = (cli_value or os.environ.get(env_var, "")).strip()
    if not value and os.path.exists(file_path):
        with open(file_path, encoding="utf-8") as fh:
            value = fh.read().strip()
    return value


def write_github_output(key: str, value: str | int) -> None:
    github_output = os.environ.get("GITHUB_OUTPUT", "").strip()
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}\n")


def parse_ssh_metadata(access: dict) -> dict | None:
    """Extract only non-secret SSH metadata (host, port, user, optional proxy_jump)."""
    user = str(access.get("ssh_user") or access.get("user") or "").strip()
    host = str(access.get("ssh_host") or access.get("host") or "").strip()
    port_raw = access.get("ssh_port") or access.get("port")
    port = int(port_raw) if str(port_raw or "").isdigit() else 22
    proxy_jump = ""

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
            if tok == "-J" and idx + 1 < len(tokens):
                proxy_jump = tokens[idx + 1]
                idx += 2
                continue
            if tok in ("-i", "-o", "-F", "-c") and idx + 1 < len(tokens):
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
    meta: dict = {
        "user": user or "root",
        "host": host,
        "port": port,
        "access_keys": sorted(str(k) for k in access.keys()),
    }
    if proxy_jump:
        meta["proxy_jump"] = proxy_jump
    return meta


def generate_and_register_ssh_key(api_key: str) -> int:
    """Generate an ephemeral ed25519 keypair and register its public key via POST /ssh-keys."""
    EPHEMERAL_KEY_PATH.unlink(missing_ok=True)
    EPHEMERAL_PUB_PATH.unlink(missing_ok=True)

    subprocess.run(
        [
            "ssh-keygen",
            "-t", "ed25519",
            "-N", "",
            "-f", str(EPHEMERAL_KEY_PATH),
            "-C", "toon-studio-ci-ephemeral",
            "-q",
        ],
        check=True,
    )
    os.chmod(EPHEMERAL_KEY_PATH, stat.S_IRUSR | stat.S_IWUSR)

    public_key = EPHEMERAL_PUB_PATH.read_text(encoding="utf-8").strip()
    run_id = os.environ.get("GITHUB_RUN_ID", str(int(time.time()))).strip()
    key_name = f"toon-studio-ci-{run_id}"[:60]

    code, data = api_request(
        "POST",
        "/ssh-keys",
        api_key,
        payload={"name": key_name, "public_key": public_key},
        timeout=20,
    )
    if code < 200 or code >= 300:
        print(f"ERROR: Registering ephemeral SSH key failed (HTTP {code}): {data}", file=sys.stderr)
        sys.exit(1)

    key_id = None
    if isinstance(data, dict):
        key_id = data.get("id")
        if key_id is None and isinstance(data.get("ssh_key"), dict):
            key_id = data["ssh_key"].get("id")
        if key_id is None and isinstance(data.get("key"), dict):
            key_id = data["key"].get("id")

    if key_id is None or not str(key_id).isdigit():
        keys = list(data.keys()) if isinstance(data, dict) else type(data).__name__
        sys.exit(f"ERROR: No integer SSH key id in POST /ssh-keys response (keys: {keys})")

    key_id_int = int(key_id)
    Path(SSH_KEY_ID_FILE).write_text(str(key_id_int), encoding="utf-8")
    write_github_output("ssh_key_id", key_id_int)
    print(f"Registered ephemeral SSH key id={key_id_int}, name={key_name}")
    return key_id_int


def summarize_offer(offer: dict) -> dict:
    """Return safe offer fields including host identity and storage/disk pricing keys."""
    base_keys = (
        "id",
        "machine_id",
        "host_id",
        "node_id",
        "provider_id",
        "gpu",
        "num_gpus",
        "npr_per_hour",
        "per_gpu_per_hour",
        "reliability",
        "country",
    )
    summary: dict = {}
    for k in base_keys:
        if k in offer:
            summary[k] = offer.get(k)
    for k, v in offer.items():
        lk = k.lower()
        if any(s in lk for s in REDACT_SUBSTRINGS):
            continue
        if k not in summary and any(
            tok in lk
            for tok in ("disk", "storage", "machine", "host", "node", "inet", "transfer", "egress", "ingress", "download", "upload", "net_")
        ):
            summary[k] = v
    return summary


SKIP_OFFER_IDS = {12692641971645, 12105336600677}
BAD_HOST_IPS = {"64.83.32.172"}
BAD_HOST_IDS: set[str] = set()


def _matches_bad_host(offer: dict, gpu_filter: str) -> str | None:
    offer_id = int(offer["id"])
    if offer_id in SKIP_OFFER_IDS:
        return f"blacklisted offer_id={offer_id}"
    for id_key in ("machine_id", "host_id", "node_id"):
        val = offer.get(id_key)
        if val is not None and str(val) in BAD_HOST_IDS:
            return f"blacklisted {id_key}={val}"
    # Fallback fingerprint matching broken host 64.83.32.172 across offer_id rotations
    gpu_name = str(offer.get("gpu") or gpu_filter or "").lower()
    if "4060 ti" in gpu_name:
        storage_rate = offer.get("npr_storage_per_gb_month")
        disk_avail = offer.get("disk_gb_available")
        if (
            storage_rate is not None
            and disk_avail is not None
            and float(storage_rate) <= 5.0
            and 238.0 <= float(disk_avail) <= 246.0
        ):
            return (
                f"matches bad host 64.83.32.172 fingerprint "
                f"(storage={storage_rate}, disk_gb_available={disk_avail})"
            )
    return None


def _estimate_transfer_penalty(offer: dict, dl_gb: float = 0.5, ul_gb: float = 0.05) -> float:
    """Estimate transfer cost in NPR from exposed download/upload/per-GB network rate fields."""
    dl_rate = float(offer.get("npr_per_gb_download") or 0.0)
    ul_rate = float(offer.get("npr_per_gb_upload") or 0.0)
    return dl_rate * dl_gb + ul_rate * ul_gb


def _check_strict_offer_eligibility(
    offer: dict,
    gpu_filter: str,
    max_hourly: float | None = None,
    min_disk_bw: float | None = None,
) -> str | None:
    """Return rejection reason if offer fails any strict safety/cost rule, else None."""
    bad_reason = _matches_bad_host(offer, gpu_filter)
    if bad_reason:
        return bad_reason

    dl_rate = offer.get("npr_per_gb_download")
    if dl_rate is None:
        return "missing npr_per_gb_download (refusing to assume free)"
    if float(dl_rate) > 2.0:
        return f"npr_per_gb_download={dl_rate} > 2"

    ul_rate = offer.get("npr_per_gb_upload")
    if ul_rate is None:
        return "missing npr_per_gb_upload (refusing to assume free)"
    if float(ul_rate) > 2.0:
        return f"npr_per_gb_upload={ul_rate} > 2"

    rel = offer.get("reliability")
    if rel is None:
        return "missing reliability"
    if float(rel) < 0.99:
        return f"reliability={rel} < 0.99"

    hourly = offer.get("npr_per_hour", offer.get("per_gpu_per_hour"))
    if hourly is None:
        return "missing npr_per_hour"
    gpu_name = str(offer.get("gpu") or gpu_filter or "").lower()
    if max_hourly is not None and float(hourly) > max_hourly:
        return f"npr_per_hour={hourly} > {max_hourly:g}"
    if max_hourly is None and "4060 ti" in gpu_name and float(hourly) > 22.0:
        return f"npr_per_hour={hourly} > 22"

    if min_disk_bw is not None:
        disk_bw = offer.get("disk_bw_mbs")
        if disk_bw is None or float(disk_bw) < min_disk_bw:
            return f"disk_bw_mbs={disk_bw} < {min_disk_bw:g}"

    inet_down = offer.get("inet_down_mbps")
    if inet_down is not None and float(inet_down) > 0.0 and float(inet_down) < 100.0:
        return f"inet_down_mbps={inet_down} < 100"

    return None


def select_eligible_offers(
    api_key: str,
    gpu_filter: str,
    disk_gb: int = 10,
    max_hourly: float | None = None,
    min_disk_bw: float | None = None,
) -> list[dict]:
    """Query cheapest offers and return strictly-vetted offers ranked by estimated reserve+transfer cost."""
    params: dict[str, str | int] = {"sort": "price", "limit": 10}
    if gpu_filter:
        params["gpu"] = gpu_filter
    qs = urllib.parse.urlencode(params)
    code, offers = api_request("GET", f"/offers?{qs}", api_key, timeout=20)
    if code < 200 or code >= 300:
        print(f"ERROR: Failed to fetch offers (HTTP {code}): {offers}", file=sys.stderr)
        sys.exit(1)

    items = offers.get("offers", offers) if isinstance(offers, dict) else offers
    if not isinstance(items, list) or not items:
        sys.exit(f"ERROR: No offers found for gpu_filter={gpu_filter!r}")

    eligible = []
    for item in items:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        reason = _check_strict_offer_eligibility(
            item, gpu_filter, max_hourly=max_hourly, min_disk_bw=min_disk_bw
        )
        if reason:
            print(f"REJECTED offer_id={item['id']} ({reason})")
            continue
        eligible.append(item)

    if not eligible:
        sys.exit(
            f"ERROR: Zero offers passed strict hard filters (rel>=0.99, dl/ul<=2 NPR/GB, "
            f"hourly<={max_hourly if max_hourly is not None else 22}, "
            f"disk_bw>={min_disk_bw if min_disk_bw is not None else 0}, down>=100 Mbps) "
            f"for gpu_filter={gpu_filter!r}. Aborting with ₹0.00 spent."
        )

    def _est_reserve(offer: dict) -> float:
        hourly = float(offer.get("npr_per_hour", offer.get("per_gpu_per_hour", 1e9)))
        storage_per_gb_month = float(offer.get("npr_storage_per_gb_month") or 0.0)
        return hourly + (storage_per_gb_month * float(disk_gb) * 2.0 / 30.0) + _estimate_transfer_penalty(offer)

    deprioritized = {164784128099868}
    eligible.sort(key=lambda o: (1 if int(o["id"]) in deprioritized else 0, _est_reserve(o)))
    return eligible


def select_cheapest_offer(api_key: str, gpu_filter: str, disk_gb: int = 10) -> int:
    """Return the top strictly-vetted offer ID."""
    chosen = select_eligible_offers(api_key, gpu_filter, disk_gb=disk_gb)[0]
    chosen_id = int(chosen["id"])
    print(
        f"Auto-selected offer_id={chosen_id} "
        f"(gpu={chosen.get('gpu')}, "
        f"npr_per_hour={chosen.get('npr_per_hour')}, "
        f"npr_per_gb_download={chosen.get('npr_per_gb_download')}, "
        f"npr_per_gb_upload={chosen.get('npr_per_gb_upload')}, "
        f"reliability={chosen.get('reliability')}, "
        f"disk_bw_mbs={chosen.get('disk_bw_mbs')})"
    )
    return chosen_id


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
                        print(summarize_offer(offer))
        else:
            print(f"HTTP {code}: {offers}")
            failed = True
    except urllib.error.URLError as exc:
        print(f"ERROR fetching offers: {exc}", file=sys.stderr)
        failed = True

    if failed:
        sys.exit(1)


def _extract_vram_gb(offer: dict) -> float | None:
    for key in ("vram_gb", "gpu_ram_gb", "gpu_vram_gb", "vram"):
        val = offer.get(key)
        if val is not None:
            f = float(val)
            return f / 1024.0 if f > 512 else f
    for key in ("gpu_ram", "gpu_ram_mb", "vram_mb"):
        val = offer.get(key)
        if val is not None:
            f = float(val)
            return f / 1024.0 if f > 512 else f
    return None


def cmd_scan_offers(args: argparse.Namespace) -> None:
    """Read-only template list + filtered GPU offer table (₹0.00 spent)."""
    api_key = get_api_key()
    print("=== 1. Balance (READ-ONLY) ===")
    code, bal = api_request("GET", "/balance", api_key)
    print(f"HTTP {code}: {sanitize_mapping(bal) if isinstance(bal, dict) else bal}")

    print("\n=== 2. Available Templates ===")
    code, tmpls = api_request("GET", "/templates", api_key)
    if code == 200:
        items = tmpls.get("templates", tmpls) if isinstance(tmpls, dict) else tmpls
        for t in items or []:
            if isinstance(t, dict):
                print(
                    f"id={t.get('id')} | slug={t.get('slug')} | name={t.get('name')}"
                    + (f" | desc={t.get('description')}" if t.get("description") else "")
                )
    else:
        print(f"HTTP {code}: {tmpls}")

    targets = ["RTX 3090", "RTX A4000", "RTX 4060 Ti", "RTX 4090"]
    min_vram = float(args.min_vram)
    min_rel = float(args.min_reliability)
    min_down = float(args.min_down_mbps)
    min_disk = float(args.min_disk_gb)
    est_disk = float(args.est_disk_gb)
    est_dl_gb = float(args.est_dl_gb)
    est_minutes = float(args.est_minutes)
    printed_keys = False

    print(
        f"\n=== 3. Filtered Offers (VRAM>={min_vram:g}GB, rel>={min_rel}, "
        f"down>={min_down:g}Mbps, disk>={min_disk:g}GB) ==="
    )
    print(
        f"Cost formula: ({est_minutes:g}/60)*hourly + "
        f"(storage_per_gb_month * {est_disk:g} * ({est_minutes:g}/43200)) + "
        f"({est_dl_gb:g} * dl_per_gb)"
    )

    for gpu in targets:
        qs = urllib.parse.urlencode(
            {
                "gpu": gpu,
                "min_vram": int(min_vram),
                "min_disk": int(min_disk),
                "min_reliability": min_rel,
                "sort": "price",
                "limit": 100,
            }
        )
        code, offers = api_request("GET", f"/offers?{qs}", api_key, timeout=25)
        print(f"\n--- {gpu} (HTTP {code}) ---")
        if code != 200:
            print(f"ERROR: {offers}")
            continue
        raw_items = offers.get("offers", offers) if isinstance(offers, dict) else offers
        if not isinstance(raw_items, list):
            print("Unexpected payload:", type(raw_items).__name__)
            continue
        if raw_items and not printed_keys and isinstance(raw_items[0], dict):
            safe_keys = sorted(
                k for k in raw_items[0].keys() if not any(s in k.lower() for s in REDACT_SUBSTRINGS)
            )
            print(f"[RAW_OFFER_KEYS]: {safe_keys}")
            printed_keys = True

        kept = []
        for o in raw_items:
            if not isinstance(o, dict):
                continue
            vram = _extract_vram_gb(o)
            rel = float(o.get("reliability") or 0.0)
            down = float(o.get("inet_down_mbps") or 0.0)
            disk = float(o.get("disk_gb_available") or 0.0)
            if vram is not None and vram < min_vram:
                continue
            if rel < min_rel or down < min_down or disk < min_disk:
                continue
            hourly = float(o.get("npr_per_hour") or o.get("per_gpu_per_hour") or 0.0)
            stor_mo = float(o.get("npr_storage_per_gb_month") or 0.0)
            dl_gb = float(o.get("npr_per_gb_download") or 0.0)
            ul_gb = float(o.get("npr_per_gb_upload") or 0.0)
            compute_20m = hourly * (est_minutes / 60.0)
            disk_20m = stor_mo * est_disk * (est_minutes / 43200.0)
            xfer_30g = dl_gb * est_dl_gb
            total_est = compute_20m + disk_20m + xfer_30g
            kept.append(
                (
                    total_est,
                    hourly,
                    o.get("id"),
                    o.get("gpu") or o.get("gpu_name") or gpu,
                    vram,
                    o.get("num_gpus"),
                    rel,
                    down,
                    float(o.get("inet_up_mbps") or 0.0),
                    disk,
                    float(o.get("disk_bw_mbs") or 0.0),
                    dl_gb,
                    ul_gb,
                    stor_mo,
                    compute_20m,
                    disk_20m,
                    xfer_30g,
                    o.get("cuda_max_good") or o.get("cuda_version") or o.get("cuda"),
                )
            )
        kept.sort(key=lambda r: (r[0], r[1]))
        print(f"Total fetched={len(raw_items)}, matched filters={len(kept)}")
        for row in kept[:10]:
            (
                total_est,
                hourly,
                oid,
                gname,
                vram,
                ngpus,
                rel,
                down,
                up,
                disk,
                disk_bw,
                dl_gb,
                ul_gb,
                stor_mo,
                c20,
                d20,
                x30,
                cuda,
            ) = row
            print(
                f"id={oid} | gpu={gname} (x{ngpus}) | vram={vram}GB | cuda={cuda} | "
                f"npr/hr={hourly:.2f} | rel={rel:.4f} | down={down:.1f}Mbps | up={up:.1f}Mbps | "
                f"disk={disk:.1f}GB ({disk_bw:.0f}MB/s) | dl={dl_gb:.2f}/GB | ul={ul_gb:.2f}/GB | "
                f"stor={stor_mo:.1f}/GB/mo | est20m={total_est:.2f} (comp={c20:.2f}+disk={d20:.2f}+dl30G={x30:.2f})"
            )


def cmd_rent(args: argparse.Namespace) -> None:
    api_key = get_api_key()

    offer_raw = (args.offer_id if args.offer_id is not None else os.environ.get("OFFER_ID", "")).strip()
    gpu_filter = (
        args.gpu_filter if args.gpu_filter is not None else os.environ.get("GPU_FILTER", "")
    ).strip()
    template_raw = (
        args.template_id if args.template_id is not None else os.environ.get("TEMPLATE_ID", "18")
    ).strip() or "18"
    disk_raw = args.disk_gb if args.disk_gb is not None else os.environ.get("DISK_GB", "10")
    stop_raw = (
        args.stop_after_minutes
        if args.stop_after_minutes is not None
        else os.environ.get("STOP_AFTER_MINUTES", "10")
    )
    ssh_raw = (args.ssh_key_ids if args.ssh_key_ids is not None else os.environ.get("SSH_KEY_IDS", "")).strip()

    template_id = parse_positive_int("template_id", template_raw)
    disk_gb = parse_positive_int("disk_gb", disk_raw, minimum=10, maximum=1000)
    stop_after_minutes = parse_positive_int("stop_after_minutes", stop_raw, minimum=10, maximum=10080)

    max_hourly_raw = os.environ.get("MAX_HOURLY", "").strip()
    min_disk_bw_raw = os.environ.get("MIN_DISK_BW", "").strip()
    max_hourly = float(max_hourly_raw) if max_hourly_raw else None
    min_disk_bw = float(min_disk_bw_raw) if min_disk_bw_raw else None

    if offer_raw:
        candidates = [{"id": parse_positive_int("offer_id", offer_raw)}]
    else:
        candidates = select_eligible_offers(
            api_key,
            gpu_filter,
            disk_gb=disk_gb,
            max_hourly=max_hourly,
            min_disk_bw=min_disk_bw,
        )[:2]

    if ssh_raw:
        ssh_key_ids = parse_ssh_key_ids(ssh_raw)
    else:
        ssh_key_ids = [generate_and_register_ssh_key(api_key)]

    code = 0
    data: dict | list | str = {}
    for idx, offer in enumerate(candidates):
        offer_id = int(offer["id"])
        print(
            f"Attempting offer {idx + 1}/{len(candidates)}: offer_id={offer_id} "
            f"(gpu={offer.get('gpu')}, "
            f"npr_per_hour={offer.get('npr_per_hour')}, "
            f"npr_per_gb_download={offer.get('npr_per_gb_download')}, "
            f"npr_per_gb_upload={offer.get('npr_per_gb_upload')}, "
            f"reliability={offer.get('reliability')}, "
            f"disk_bw_mbs={offer.get('disk_bw_mbs')})"
        )
        payload: dict[str, int | list[int]] = {
            "offer_id": offer_id,
            "template_id": template_id,
            "disk_gb": disk_gb,
            "stop_after_minutes": stop_after_minutes,
            "ssh_key_ids": ssh_key_ids,
        }
        try:
            code, data = api_request("POST", "/instances", api_key, payload=payload, timeout=30)
        except urllib.error.URLError as exc:
            print(f"Rent failed with network error: {exc}", file=sys.stderr)
            sys.exit(1)

        if 200 <= code < 300:
            break
        if code == 410 and idx + 1 < len(candidates):
            print(f"Offer {offer_id} returned HTTP 410 (offer_gone, ₹0 spent); trying next strict-passing offer.")
            continue
        break

    if code < 200 or code >= 300:
        print(f"Rent failed with HTTP {code}: {data}", file=sys.stderr)
        sys.exit(1)

    inst = data.get("instance", data) if isinstance(data, dict) else {}
    inst_id = inst.get("id") if isinstance(inst, dict) else None
    if not inst_id:
        keys = list(data.keys()) if isinstance(data, dict) else type(data).__name__
        sys.exit(f"ERROR: No instance id in response (keys: {keys})")

    # Persist immediately in both places so the kill-switch always finds it.
    Path(INSTANCE_ID_FILE).write_text(str(inst_id), encoding="utf-8")
    write_github_output("instance_id", inst_id)

    print(f"instance_id={inst_id}, status={inst.get('status')}")


def cmd_wait(args: argparse.Namespace) -> None:
    api_key = get_api_key()
    inst_id = resolve_saved_id(args.instance_id or "", "INSTANCE_ID", INSTANCE_ID_FILE)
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


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def resolve_assets_v1_urls(shots: str) -> list[dict[str, str]]:
    """Resolve short-lived signed download URLs for assets-v1 on the runner.

    SECURITY: Never returns or forwards GITHUB_TOKEN; only returns signed URLs.
    """
    selected = {s.strip() for s in shots.split(",") if s.strip()}
    is_all = not selected or "all" in selected

    wanted: set[str] = set()
    if is_all or selected.intersection(
        {"shot_01_skyline", "shot_02_window_crowd", "shot_05_alley_jump", "shot_06_stampede"}
    ):
        wanted.update({
            "kenney_city_commercial.zip",
            "kenney_city_suburban.zip",
            "kenney_city_industrial.zip",
            "kenney_city_roads.zip",
            "kenney_car_kit.zip",
        })

    if not wanted:
        return []

    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
    }
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    release_url = "https://api.github.com/repos/rudrarajkumar/toon-studio/releases/tags/assets-v1"
    req = urllib.request.Request(release_url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            release = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"WARNING: Could not fetch assets-v1 release metadata ({exc}); proceeding without assets.")
        return []

    assets = release.get("assets", []) if isinstance(release, dict) else []
    no_redir = urllib.request.build_opener(_NoRedirectHandler())
    resolved: list[dict[str, str]] = []

    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        if name not in wanted:
            continue
        asset_id = asset.get("id")
        fallback_url = str(asset.get("browser_download_url") or "").strip()
        signed_url = ""

        if asset_id is not None and gh_token:
            asset_api = f"https://api.github.com/repos/rudrarajkumar/toon-studio/releases/assets/{asset_id}"
            a_req = urllib.request.Request(
                asset_api,
                headers={
                    "Accept": "application/octet-stream",
                    "Authorization": f"Bearer {gh_token}",
                    "User-Agent": USER_AGENT,
                },
            )
            try:
                with no_redir.open(a_req, timeout=20) as resp:
                    if resp.geturl() and resp.geturl() != asset_api:
                        signed_url = resp.geturl()
            except urllib.error.HTTPError as exc:
                if exc.code in (301, 302, 303, 307, 308):
                    signed_url = str(exc.headers.get("Location") or "").strip()
            except Exception as exc:
                print(f"WARNING: Failed to resolve signed URL for {name} ({exc})")

        final_url = signed_url or fallback_url
        if final_url:
            resolved.append({"name": name, "url": final_url})
            print(f"Resolved assets-v1 download URL for {name} (signed={'yes' if signed_url else 'fallback'})")

    return resolved


def cmd_run_remote(args: argparse.Namespace) -> None:
    ssh_info_path = Path(args.ssh_info or SSH_INFO_FILE)
    if not ssh_info_path.is_file():
        sys.exit(f"ERROR: SSH metadata file not found: {ssh_info_path}")

    ssh_meta = json.loads(ssh_info_path.read_text(encoding="utf-8"))
    host = str(ssh_meta.get("host") or "").strip()
    user = str(ssh_meta.get("user") or "root").strip()
    port = int(ssh_meta.get("port") or 22)
    proxy_jump = str(ssh_meta.get("proxy_jump") or "").strip()
    access_keys = ssh_meta.get("access_keys") or []
    if not host:
        sys.exit("ERROR: SSH metadata is missing 'host'.")

    print(f"SSH target: {user}@{host}:{port}" + (f" (proxy_jump={proxy_jump})" if proxy_jump else ""))
    if host in BAD_HOST_IPS:
        print(
            f"WARNING: Instance resolved to known-bad host IP {host} (previously failed SSH auth even after post-boot attach).",
            file=sys.stderr,
        )
    if access_keys:
        print(f"access keys present: {access_keys}")

    local_trailer_dir = Path(args.trailer_dir).resolve()
    if not local_trailer_dir.is_dir():
        sys.exit(f"ERROR: Local trailer30 directory not found: {local_trailer_dir}")

    render_mode = (
        args.render_mode if args.render_mode is not None else os.environ.get("RENDER_MODE", "contact_sheet")
    ).strip() or "contact_sheet"
    if render_mode not in ("contact_sheet", "draft", "final"):
        sys.exit(f"ERROR: Invalid render_mode={render_mode!r}")
    shots = (args.shots if args.shots is not None else os.environ.get("SHOTS", "all")).strip() or "all"

    remote_tar = "/tmp/trailer30.tar.gz"
    remote_dir = "/tmp/trailer30"
    remote_out = "/tmp/trailer30_out"
    local_out = Path(args.out_dir)
    local_out.mkdir(parents=True, exist_ok=True)

    ssh_key_env = os.environ.get("POWERPOD_SSH_KEY", "").strip()
    temp_key_path: Path | None = None
    local_tar_path: Path | None = None
    local_urls_path: Path | None = None
    try:
        if ssh_key_env:
            fd, tmp_name = tempfile.mkstemp(prefix="powerpod_id_", dir="/tmp")
            os.close(fd)
            temp_key_path = Path(tmp_name)
            key_content = ssh_key_env if ssh_key_env.endswith("\n") else ssh_key_env + "\n"
            temp_key_path.write_text(key_content, encoding="utf-8")
            os.chmod(temp_key_path, 0o600)
            identity_path = temp_key_path
        elif EPHEMERAL_KEY_PATH.is_file():
            identity_path = EPHEMERAL_KEY_PATH
        else:
            sys.exit(
                "ERROR: No SSH private key found (/tmp/pp_ci_key or POWERPOD_SSH_KEY secret)."
            )

        def _ensure_key_perms() -> None:
            if not identity_path.is_file():
                sys.exit(f"ERROR: SSH identity file missing: {identity_path}")
            os.chmod(identity_path, 0o600)

        ssh_opts = [
            "-i", str(identity_path),
            "-o", "IdentitiesOnly=yes",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ConnectTimeout=10",
        ]
        if proxy_jump:
            ssh_opts.extend(["-J", proxy_jump])
        target = f"{user}@{host}"

        # SSH readiness retry loop (up to 12 attempts, 10s apart = 120s total)
        ssh_ready = False
        attached_post_boot = False
        for attempt in range(1, 13):
            _ensure_key_perms()
            probe = subprocess.run(
                ["ssh", "-p", str(port), *ssh_opts, target, "true"],
                capture_output=True,
                text=True,
            )
            if probe.returncode == 0:
                print(f"SSH ready on attempt {attempt}/12.")
                ssh_ready = True
                break
            err_msg = (probe.stderr or probe.stdout or "").strip()
            print(f"SSH not ready (attempt {attempt}/12, rc={probe.returncode}): {err_msg}")

            is_perm_denied = "permission denied" in err_msg.lower()
            if attempt == 2 and is_perm_denied and not attached_post_boot:
                api_key = os.environ.get("POWERPOD_API_KEY", "").strip()
                inst_id = resolve_saved_id("", "INSTANCE_ID", INSTANCE_ID_FILE)
                ssh_key_id = resolve_saved_id("", "SSH_KEY_ID", SSH_KEY_ID_FILE)
                if api_key and inst_id and ssh_key_id and ssh_key_id.isdigit():
                    print(
                        f"Permission denied on attempt 2; calling POST /instances/{inst_id}/ssh-keys "
                        f"with ssh_key_id={ssh_key_id}..."
                    )
                    attached_post_boot = True
                    try:
                        code, data = api_request(
                            "POST",
                            f"/instances/{urllib.parse.quote(inst_id, safe='')}/ssh-keys",
                            api_key,
                            payload={"ssh_key_id": int(ssh_key_id)},
                            timeout=20,
                        )
                        print(f"Post-boot SSH key attach: HTTP {code} {data}")
                    except urllib.error.URLError as exc:
                        print(f"Post-boot SSH key attach network error: {exc}", file=sys.stderr)
                else:
                    print(
                        "Cannot call post-boot SSH key attach (missing POWERPOD_API_KEY, INSTANCE_ID, or integer SSH_KEY_ID)."
                    )
            elif attempt == 4 and is_perm_denied:
                sys.exit("ERROR: SSH Permission denied persisted through attempt 4; aborting early.")

            if attempt < 12:
                time.sleep(10)
        if not ssh_ready:
            sys.exit("ERROR: SSH did not become ready after 12 attempts (120s).")

        fd_tar, tar_name = tempfile.mkstemp(prefix="trailer30_", suffix=".tar.gz", dir="/tmp")
        os.close(fd_tar)
        local_tar_path = Path(tar_name)
        print(f"Packing {local_trailer_dir} -> {local_tar_path}")
        subprocess.run(
            [
                "tar",
                "--exclude=__pycache__",
                "--exclude=*.pyc",
                "-czf",
                str(local_tar_path),
                "-C",
                str(local_trailer_dir.parent),
                local_trailer_dir.name,
            ],
            check=True,
        )

        print(f"Uploading {local_tar_path.name} -> {remote_tar}")
        _ensure_key_perms()
        subprocess.run(
            ["scp", "-P", str(port), *ssh_opts, str(local_tar_path), f"{target}:{remote_tar}"],
            check=True,
        )

        # Resolve short-lived signed assets-v1 URLs on the runner (never sends GITHUB_TOKEN)
        asset_entries = resolve_assets_v1_urls(shots)
        remote_assets_dir = "/tmp/trailer30_assets"
        remote_urls_json = "/tmp/trailer30_asset_urls.json"
        local_urls_path: Path | None = None
        if asset_entries:
            fd_u, u_name = tempfile.mkstemp(prefix="trailer30_urls_", suffix=".json", dir="/tmp")
            os.close(fd_u)
            local_urls_path = Path(u_name)
            local_urls_path.write_text(json.dumps(asset_entries), encoding="utf-8")
            print(f"Uploading signed URL manifest ({len(asset_entries)} assets) -> {remote_urls_json}")
            _ensure_key_perms()
            subprocess.run(
                ["scp", "-P", str(port), *ssh_opts, str(local_urls_path), f"{target}:{remote_urls_json}"],
                check=True,
            )

        extract_block = ""
        assets_arg = ""
        if asset_entries:
            assets_arg = f"--assets-dir {shlex.quote(remote_assets_dir)}"
            extract_py = "\n".join([
                "import json, pathlib, subprocess, zipfile",
                f"out = pathlib.Path({remote_assets_dir!r})",
                "out.mkdir(parents=True, exist_ok=True)",
                "allowed = {'.glb'}",
                f"urls_path = pathlib.Path({remote_urls_json!r})",
                "items = json.loads(urls_path.read_text(encoding='utf-8'))",
                "for it in items:",
                "    name = it['name']",
                "    url = it['url']",
                "    dst = out / name",
                "    print('[ASSET DL]', name, flush=True)",
                "    subprocess.run(['curl', '-fsSL', '-L', '-o', str(dst), url], check=True)",
                "    if name.lower().endswith('.zip'):",
                "        sub = out / pathlib.Path(name).stem",
                "        sub.mkdir(parents=True, exist_ok=True)",
                "        with zipfile.ZipFile(dst) as zf:",
                "            kept = 0",
                "            for n in zf.namelist():",
                "                nl = n.lower().replace('\\\\', '/')",
                "                if nl.endswith('/'):",
                "                    continue",
                "                ext = pathlib.Path(n).suffix.lower()",
                "                keep_glb = ext in allowed",
                "                keep_png = ext == '.png' and 'models/glb format/' in nl",
                "                if not (keep_glb or keep_png):",
                "                    continue",
                "                zf.extract(n, sub)",
                "                kept += 1",
                "        print(f'[ASSET EXTRACT] {name}: {kept} file(s)', flush=True)",
                "        dst.unlink(missing_ok=True)",
                "urls_path.unlink(missing_ok=True)",
            ])
            extract_block = (
                f"rm -rf {shlex.quote(remote_assets_dir)}; "
                f"python3 -c {shlex.quote(extract_py)}; "
            )

        remote_cmd = (
            "set -e; "
            f"rm -rf {shlex.quote(remote_dir)} {shlex.quote(remote_out)}; "
            f"mkdir -p {shlex.quote(remote_out)}; "
            f"tar -xzf {shlex.quote(remote_tar)} -C /tmp; "
            f"{extract_block}"
            'BLENDER_BIN="$(command -v blender || find /opt /usr -maxdepth 3 -name blender -type f 2>/dev/null | head -n1)"; '
            'if [ -z "$BLENDER_BIN" ]; then echo "ERROR: blender binary not found" >&2; exit 1; fi; '
            'echo "Using blender binary: $BLENDER_BIN"; '
            'if [ -e /dev/nvidia0 ] || command -v nvidia-smi >/dev/null 2>&1; then '
            'export __GLX_VENDOR_LIBRARY_NAME=nvidia; '
            'echo "NVIDIA device detected: __GLX_VENDOR_LIBRARY_NAME=nvidia"; '
            'fi; '
            f'timeout 240 "$BLENDER_BIN" --background --python {shlex.quote(remote_dir + "/render_runner.py")} -- '
            f'--mode {shlex.quote(render_mode)} --shots {shlex.quote(shots)} {assets_arg} --out {shlex.quote(remote_out)}'
        )
        print(f"Running headless Blender trailer30 (mode={render_mode}, shots={shots}, timeout=240s)...", flush=True)
        _ensure_key_perms()
        proc = subprocess.Popen(
            ["ssh", "-p", str(port), *ssh_opts, target, remote_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
        rc = proc.wait()
        if rc != 0:
            sys.exit(f"ERROR: Remote Blender render failed with exit code {rc}.")

        print(f"Downloading {remote_out}/ -> {local_out}/")
        _ensure_key_perms()
        subprocess.run(
            ["scp", "-r", "-P", str(port), *ssh_opts, f"{target}:{remote_out}/.", str(local_out)],
            check=True,
        )

        downloaded = sorted(str(p.relative_to(local_out)) for p in local_out.rglob("*") if p.is_file())
        print(f"Downloaded {len(downloaded)} artifact file(s): {downloaded}")
    finally:
        if temp_key_path is not None and temp_key_path.exists():
            temp_key_path.unlink(missing_ok=True)
        if local_tar_path is not None and local_tar_path.exists():
            local_tar_path.unlink(missing_ok=True)
        if local_urls_path is not None and local_urls_path.exists():
            local_urls_path.unlink(missing_ok=True)


def cmd_run_threejs_gpu(args: argparse.Namespace) -> None:
    """Upload threejs_poc + kei_logo.png, extract Kenney GLBs, run run_gpu_pod.sh remotely, download outputs."""
    ssh_info_path = Path(args.ssh_info or SSH_INFO_FILE)
    if not ssh_info_path.is_file():
        sys.exit(f"ERROR: SSH metadata file not found: {ssh_info_path}")

    ssh_meta = json.loads(ssh_info_path.read_text(encoding="utf-8"))
    host = str(ssh_meta.get("host") or "").strip()
    user = str(ssh_meta.get("user") or "root").strip()
    port = int(ssh_meta.get("port") or 22)
    proxy_jump = str(ssh_meta.get("proxy_jump") or "").strip()
    if not host:
        sys.exit("ERROR: SSH metadata is missing 'host'.")

    print(f"SSH target: {user}@{host}:{port}" + (f" (proxy_jump={proxy_jump})" if proxy_jump else ""))
    if host in BAD_HOST_IPS:
        print(f"WARNING: Instance resolved to known-bad host IP {host}.", file=sys.stderr)

    frames = parse_positive_int("frames", str(args.frames or os.environ.get("FRAMES", "120")), minimum=1, maximum=1200)
    local_poc_dir = Path(args.threejs_dir).resolve()
    if not local_poc_dir.is_dir():
        sys.exit(f"ERROR: Local threejs_poc directory not found: {local_poc_dir}")
    repo_root = local_poc_dir.parent
    local_logo = repo_root / "trailer30" / "assets" / "kei_logo.png"
    if not local_logo.is_file():
        local_logo = repo_root / "kei_logo.png"

    remote_root = "/tmp/toon_studio_gpu"
    remote_tar = "/tmp/threejs_poc_bundle.tar.gz"
    remote_assets_dir = "/tmp/kenney_assets"
    remote_urls_json = f"{remote_root}/kenney_asset_urls.json"
    remote_out = "/tmp/threejs_gpu_out"
    local_out = Path(args.out_dir)
    local_out.mkdir(parents=True, exist_ok=True)

    ssh_key_env = os.environ.get("POWERPOD_SSH_KEY", "").strip()
    temp_key_path: Path | None = None
    local_tar_path: Path | None = None
    local_urls_dir: Path | None = None
    try:
        if ssh_key_env:
            fd, tmp_name = tempfile.mkstemp(prefix="powerpod_id_", dir="/tmp")
            os.close(fd)
            temp_key_path = Path(tmp_name)
            temp_key_path.write_text(
                ssh_key_env if ssh_key_env.endswith("\n") else ssh_key_env + "\n",
                encoding="utf-8",
            )
            os.chmod(temp_key_path, 0o600)
            identity_path = temp_key_path
        elif EPHEMERAL_KEY_PATH.is_file():
            identity_path = EPHEMERAL_KEY_PATH
        else:
            sys.exit("ERROR: No SSH private key found (/tmp/pp_ci_key or POWERPOD_SSH_KEY secret).")

        def _ensure_key_perms() -> None:
            if not identity_path.is_file():
                sys.exit(f"ERROR: SSH identity file missing: {identity_path}")
            os.chmod(identity_path, 0o600)

        ssh_opts = [
            "-i", str(identity_path),
            "-o", "IdentitiesOnly=yes",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=4",
            "-o", "ConnectTimeout=20",
        ]
        if proxy_jump:
            ssh_opts.extend(["-J", proxy_jump])
        target = f"{user}@{host}"

        def _run_with_retry(cmd: list[str], label: str, check: bool = True) -> subprocess.CompletedProcess:
            backoffs = (5, 10)
            last_res: subprocess.CompletedProcess | None = None
            for attempt in range(1, 4):
                _ensure_key_perms()
                res = subprocess.run(cmd, check=False)
                last_res = res
                if res.returncode == 0:
                    return res
                if res.returncode != 255 or attempt == 3:
                    break
                delay = backoffs[attempt - 1]
                print(
                    f"{label} hit rc=255 (attempt {attempt}/3); retrying in {delay}s...",
                    flush=True,
                )
                time.sleep(delay)
            assert last_res is not None
            if check and last_res.returncode != 0:
                raise subprocess.CalledProcessError(last_res.returncode, cmd)
            return last_res

        # SSH readiness loop (identical to run-remote)
        ssh_ready = False
        attached_post_boot = False
        for attempt in range(1, 13):
            _ensure_key_perms()
            probe = subprocess.run(
                ["ssh", "-p", str(port), *ssh_opts, target, "true"],
                capture_output=True,
                text=True,
            )
            if probe.returncode == 0:
                print(f"SSH ready on attempt {attempt}/12.")
                ssh_ready = True
                break
            err_msg = (probe.stderr or probe.stdout or "").strip()
            print(f"SSH not ready (attempt {attempt}/12, rc={probe.returncode}): {err_msg}")
            is_perm_denied = "permission denied" in err_msg.lower()
            if attempt == 2 and is_perm_denied and not attached_post_boot:
                api_key = os.environ.get("POWERPOD_API_KEY", "").strip()
                inst_id = resolve_saved_id("", "INSTANCE_ID", INSTANCE_ID_FILE)
                ssh_key_id = resolve_saved_id("", "SSH_KEY_ID", SSH_KEY_ID_FILE)
                if api_key and inst_id and ssh_key_id and ssh_key_id.isdigit():
                    print(f"Permission denied on attempt 2; attaching ssh_key_id={ssh_key_id}...")
                    attached_post_boot = True
                    try:
                        code, data = api_request(
                            "POST",
                            f"/instances/{urllib.parse.quote(inst_id, safe='')}/ssh-keys",
                            api_key,
                            payload={"ssh_key_id": int(ssh_key_id)},
                            timeout=20,
                        )
                        print(f"Post-boot SSH key attach: HTTP {code} {data}")
                    except urllib.error.URLError as exc:
                        print(f"Post-boot SSH key attach network error: {exc}", file=sys.stderr)
            elif attempt == 4 and is_perm_denied:
                sys.exit("ERROR: SSH Permission denied persisted through attempt 4; aborting early.")
            if attempt < 12:
                time.sleep(10)
        if not ssh_ready:
            sys.exit("ERROR: SSH did not become ready after 12 attempts (120s).")

        # Resolve signed assets-v1 URLs BEFORE tarring so everything travels in ONE scp upload
        asset_entries = resolve_assets_v1_urls("shot_01_skyline,shot_05_alley_jump")

        fd_tar, tar_name = tempfile.mkstemp(prefix="threejs_poc_", suffix=".tar.gz", dir="/tmp")
        os.close(fd_tar)
        local_tar_path = Path(tar_name)
        tar_cmd = [
            "tar",
            "--exclude=node_modules",
            "--exclude=*.pyc",
            "-czf",
            str(local_tar_path),
            "-C",
            str(repo_root),
            "threejs_poc",
        ]
        tar_items = ["threejs_poc"]
        if local_logo.is_file():
            logo_rel = str(local_logo.relative_to(repo_root))
            tar_cmd.append(logo_rel)
            tar_items.append(logo_rel)
        if asset_entries:
            local_urls_dir = Path(tempfile.mkdtemp(prefix="kenney_urls_dir_", dir="/tmp"))
            (local_urls_dir / "kenney_asset_urls.json").write_text(
                json.dumps(asset_entries), encoding="utf-8"
            )
            tar_cmd.extend(["-C", str(local_urls_dir), "kenney_asset_urls.json"])
            tar_items.append(f"kenney_asset_urls.json ({len(asset_entries)} assets)")

        print(f"Packing {tar_items} -> {local_tar_path}")
        subprocess.run(tar_cmd, check=True)

        print(f"Uploading single bundle {local_tar_path.name} -> {remote_tar}")
        _run_with_retry(
            ["scp", "-P", str(port), *ssh_opts, str(local_tar_path), f"{target}:{remote_tar}"],
            "SCP upload",
            check=True,
        )

        extract_block = ""
        if asset_entries:
            extract_py = "\n".join([
                "import json, pathlib, subprocess, zipfile",
                f"out = pathlib.Path({remote_assets_dir!r})",
                "out.mkdir(parents=True, exist_ok=True)",
                f"urls_path = pathlib.Path({remote_urls_json!r})",
                "items = json.loads(urls_path.read_text(encoding='utf-8'))",
                "for it in items:",
                "    name, url = it['name'], it['url']",
                "    dst = out / name",
                "    print('[ASSET DL]', name, flush=True)",
                "    subprocess.run(['curl', '-fsSL', '-L', '-o', str(dst), url], check=True)",
                "    if name.lower().endswith('.zip'):",
                "        sub = out / pathlib.Path(name).stem",
                "        sub.mkdir(parents=True, exist_ok=True)",
                "        kept = 0",
                "        with zipfile.ZipFile(dst) as zf:",
                "            for n in zf.namelist():",
                "                if n.lower().endswith('.glb'):",
                "                    zf.extract(n, sub)",
                "                    kept += 1",
                "        print(f'[ASSET EXTRACT] {name}: {kept} .glb file(s)', flush=True)",
                "        dst.unlink(missing_ok=True)",
                "urls_path.unlink(missing_ok=True)",
            ])
            extract_block = (
                f"rm -rf {shlex.quote(remote_assets_dir)}; "
                f"python3 -c {shlex.quote(extract_py)}; "
            )

        remote_cmd = (
            "set -e; "
            f"rm -rf {shlex.quote(remote_root)} {shlex.quote(remote_out)}; "
            f"mkdir -p {shlex.quote(remote_root)} {shlex.quote(remote_out)}; "
            f"tar -xzf {shlex.quote(remote_tar)} -C {shlex.quote(remote_root)}; "
            f"chmod +x {shlex.quote(remote_root + '/threejs_poc/run_gpu_pod.sh')}; "
            f"{extract_block}"
            f"timeout 480 bash {shlex.quote(remote_root + '/threejs_poc/run_gpu_pod.sh')} "
            f"--assets-dir {shlex.quote(remote_assets_dir)} "
            f"--out {shlex.quote(remote_out)} "
            f"--frames {frames}"
        )
        print(f"Running Three.js GPU benchmark remotely (frames={frames}, timeout=480s)...", flush=True)
        _ensure_key_perms()
        proc = subprocess.Popen(
            ["ssh", "-p", str(port), *ssh_opts, target, remote_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
        rc = proc.wait()
        print(f"Remote Three.js GPU script exited with rc={rc}", flush=True)

        # Always attempt to download diagnostics/metrics/renders even on non-zero exit
        print(f"Downloading {remote_out}/ -> {local_out}/")
        scp_res = _run_with_retry(
            ["scp", "-r", "-P", str(port), *ssh_opts, f"{target}:{remote_out}/.", str(local_out)],
            "SCP download",
            check=False,
        )
        if scp_res.returncode != 0:
            print(f"WARNING: scp download returned rc={scp_res.returncode}", file=sys.stderr)
        downloaded = sorted(str(p.relative_to(local_out)) for p in local_out.rglob("*") if p.is_file())
        print(f"Downloaded {len(downloaded)} artifact file(s): {downloaded}")
        if rc != 0:
            sys.exit(f"ERROR: Remote Three.js GPU benchmark failed with exit code {rc}.")
    finally:
        if temp_key_path is not None and temp_key_path.exists():
            temp_key_path.unlink(missing_ok=True)
        if local_tar_path is not None and local_tar_path.exists():
            local_tar_path.unlink(missing_ok=True)
        if local_urls_dir is not None and local_urls_dir.exists():
            (local_urls_dir / "kenney_asset_urls.json").unlink(missing_ok=True)
            try:
                local_urls_dir.rmdir()
            except OSError:
                pass


def cleanup_ephemeral_ssh_key(api_key: str, ssh_key_id: str) -> None:
    """Delete ephemeral SSH key from PowerPod and remove local temp key files."""
    if ssh_key_id:
        if not api_key:
            print(
                f"WARNING: POWERPOD_API_KEY missing; cannot delete ephemeral SSH key {ssh_key_id}.",
                file=sys.stderr,
            )
        else:
            encoded_key_id = urllib.parse.quote(ssh_key_id, safe="")
            for attempt in range(1, 4):
                try:
                    code, data = api_request("DELETE", f"/ssh-keys/{encoded_key_id}", api_key)
                    if 200 <= code < 300 or code == 404:
                        print(f"SSH key cleanup attempt {attempt}: HTTP {code} - key {ssh_key_id} removed.")
                        break
                    print(f"SSH key cleanup attempt {attempt} failed: HTTP {code} {data}", file=sys.stderr)
                except urllib.error.URLError as exc:
                    print(f"SSH key cleanup attempt {attempt} network error: {exc}", file=sys.stderr)
                if attempt < 3:
                    time.sleep(3)

    EPHEMERAL_KEY_PATH.unlink(missing_ok=True)
    EPHEMERAL_PUB_PATH.unlink(missing_ok=True)


def cmd_destroy(args: argparse.Namespace) -> None:
    inst_id = resolve_saved_id(args.instance_id or "", "INSTANCE_ID", INSTANCE_ID_FILE)
    ssh_key_id = resolve_saved_id(args.ssh_key_id or "", "SSH_KEY_ID", SSH_KEY_ID_FILE)
    api_key = os.environ.get("POWERPOD_API_KEY", "").strip()

    destroy_failed = False
    if not inst_id:
        print("No instance_id found (check_only mode or rent did not create an instance). Nothing to destroy.")
    elif not api_key:
        print(
            f"CRITICAL: POWERPOD_API_KEY is missing! Cannot destroy instance {inst_id}. "
            "Destroy it manually in https://powerpod.si/app#instances immediately.",
            file=sys.stderr,
        )
        destroy_failed = True
    else:
        encoded_id = urllib.parse.quote(inst_id, safe="")
        destroyed = False
        for attempt in range(1, 4):
            try:
                code, data = api_request("POST", f"/instances/{encoded_id}/destroy", api_key)
                if 200 <= code < 300:
                    print(f"Destroy attempt {attempt}: HTTP {code} - instance {inst_id} destroyed.")
                    destroyed = True
                    break
                if code == 404:
                    print(f"Destroy attempt {attempt}: HTTP 404 - instance {inst_id} already gone.")
                    destroyed = True
                    break
                if code == 409 and isinstance(data, dict) and str(data.get("status", "")).lower() == "destroyed":
                    print(f"Destroy attempt {attempt}: HTTP 409 - instance {inst_id} already destroyed.")
                    destroyed = True
                    break
                print(f"Destroy attempt {attempt} failed: HTTP {code} {data}", file=sys.stderr)
            except urllib.error.URLError as exc:
                print(f"Destroy attempt {attempt} network error: {exc}", file=sys.stderr)

            if attempt < 3:
                time.sleep(5)

        if not destroyed:
            print(
                f"CRITICAL: Failed to destroy instance {inst_id} after 3 attempts! "
                "Destroy it manually in https://powerpod.si/app#instances immediately.",
                file=sys.stderr,
            )
            destroy_failed = True

    cleanup_ephemeral_ssh_key(api_key, ssh_key_id)

    if destroy_failed:
        sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PowerPod CI helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_preflight = subparsers.add_parser("preflight", help="Read-only PowerPod preflight check")
    p_preflight.add_argument("--gpu-filter", default=None, help="GPU filter for offer search")
    p_preflight.set_defaults(func=cmd_preflight)

    p_scan = subparsers.add_parser("scan-offers", help="Read-only templates + filtered 16GB+ GPU offers scan")
    p_scan.add_argument("--min-vram", type=float, default=16.0)
    p_scan.add_argument("--min-reliability", type=float, default=0.99)
    p_scan.add_argument("--min-down-mbps", type=float, default=200.0)
    p_scan.add_argument("--min-disk-gb", type=float, default=60.0)
    p_scan.add_argument("--est-disk-gb", type=float, default=60.0)
    p_scan.add_argument("--est-dl-gb", type=float, default=30.0)
    p_scan.add_argument("--est-minutes", type=float, default=20.0)
    p_scan.set_defaults(func=cmd_scan_offers)

    p_rent = subparsers.add_parser("rent", help="Rent a PowerPod instance")
    p_rent.add_argument("--offer-id", default=None, help="Optional positive integer offer_id (auto-picks if blank)")
    p_rent.add_argument("--gpu-filter", default=None, help="GPU filter for auto offer selection")
    p_rent.add_argument("--template-id", default=None, help="Positive integer template_id (default 18)")
    p_rent.add_argument("--disk-gb", default=None, help="Integer disk_gb (10..1000)")
    p_rent.add_argument("--stop-after-minutes", default=None, help="Integer stop_after_minutes (10..10080)")
    p_rent.add_argument("--ssh-key-ids", default=None, help="Optional comma-separated integer SSH key IDs")
    p_rent.set_defaults(func=cmd_rent)

    p_wait = subparsers.add_parser("wait", help="Wait for an instance to enter running state")
    p_wait.add_argument("--instance-id", default=None, help="PowerPod instance ID")
    p_wait.add_argument("--max-wait-minutes", default=None, help="Max minutes to wait")
    p_wait.set_defaults(func=cmd_wait)

    p_remote = subparsers.add_parser(
        "run-remote", help="Upload trailer30/, execute render_runner.py remotely, and download outputs"
    )
    p_remote.add_argument(
        "--ssh-info", default=SSH_INFO_FILE, help="Path to non-secret SSH metadata JSON"
    )
    p_remote.add_argument(
        "--trailer-dir",
        default="trailer30",
        help="Local trailer30 package directory path",
    )
    p_remote.add_argument(
        "--render-mode",
        default=None,
        choices=("contact_sheet", "draft", "final"),
        help="Render preset mode (default from RENDER_MODE env or contact_sheet)",
    )
    p_remote.add_argument(
        "--shots",
        default=None,
        help="Comma-separated shot IDs or 'all' (default from SHOTS env or all)",
    )
    p_remote.add_argument(
        "--out-dir", default="trailer30_out", help="Local destination directory for downloaded renders"
    )
    p_remote.set_defaults(func=cmd_run_remote)

    p_threejs = subparsers.add_parser(
        "run-threejs-gpu", help="Upload threejs_poc/, run run_gpu_pod.sh remotely, and download outputs"
    )
    p_threejs.add_argument("--ssh-info", default=SSH_INFO_FILE, help="Path to non-secret SSH metadata JSON")
    p_threejs.add_argument("--threejs-dir", default="threejs_poc", help="Local threejs_poc directory path")
    p_threejs.add_argument("--frames", default=None, help="Frame count for MP4 export (default 120)")
    p_threejs.add_argument(
        "--out-dir", default="threejs_gpu_out", help="Local destination directory for downloaded outputs"
    )
    p_threejs.set_defaults(func=cmd_run_threejs_gpu)

    p_destroy = subparsers.add_parser("destroy", help="Destroy a PowerPod instance and clean up ephemeral SSH key")
    p_destroy.add_argument("--instance-id", default=None, help="PowerPod instance ID")
    p_destroy.add_argument("--ssh-key-id", default=None, help="Ephemeral PowerPod SSH key ID")
    p_destroy.set_defaults(func=cmd_destroy)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
