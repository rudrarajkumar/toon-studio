#!/usr/bin/env bash
# Stryga Lab Permanent Zero-Stall GitHub Actions Setup & Downloader
# Enforces: IPv4-only, 15s speed-stall abort, 90s apt hard timeout + Ubuntu mirror failover,
# skip-if-installed dpkg check, and fast assets-v1 Blender 4.1.1 (.tar.zst) fetch.
set -euo pipefail

ts() { echo "[$(date -u +%H:%M:%S)] $*"; }

install_deps() {
  local want=(ffmpeg xvfb zstd libegl1 libgl1 libgl1-mesa-dri libxi6 libxrender1 libxkbcommon0 libsm6 libxxf86vm1 libxfixes3 libglu1-mesa)
  local missing=()
  for p in "${want[@]}"; do
    if ! dpkg -s "$p" >/dev/null 2>&1; then
      missing+=("$p")
    fi
  done

  if [ "${#missing[@]}" -eq 0 ]; then
    ts "System deps already installed (0s)."
    return 0
  fi

  export DEBIAN_FRONTEND=noninteractive
  export NEEDRESTART_MODE=a
  local apt_opts=(
    -o Acquire::ForceIPv4=true
    -o Acquire::http::Timeout=15
    -o Acquire::https::Timeout=15
    -o Acquire::Retries=2
    -o DPkg::Lock::Timeout=20
  )

  for attempt in 1 2; do
    ts "Installing ${#missing[@]} missing packages (attempt $attempt): ${missing[*]}"
    if timeout --kill-after=10 60s sudo -E apt-get "${apt_opts[@]}" update -qq \
      && timeout --kill-after=10 90s sudo -E apt-get "${apt_opts[@]}" install -y -qq --no-install-recommends "${missing[@]}"; then
      ts "System deps ready."
      return 0
    fi
    ts "apt-get attempt $attempt stalled/failed — switching mirror to archive.ubuntu.com..."
    sudo sed -i 's|http://azure\.archive\.ubuntu\.com/ubuntu|http://archive.ubuntu.com/ubuntu|g' /etc/apt/sources.list /etc/apt/sources.list.d/*.sources 2>/dev/null || true
    sleep 2
  done

  ts "ERROR: apt-get failed after 2 hardened attempts."
  return 1
}

download_file() {
  local url="$1"
  local dest="$2"
  local use_auth="${3:-yes}"
  local name
  name="$(basename "$dest")"
  mkdir -p "$(dirname "$dest")"

  local auth_args=()
  if [ "$use_auth" = "yes" ] && [ -n "${GH_TOKEN:-}" ]; then
    auth_args=(-H "Authorization: Bearer ${GH_TOKEN}")
  fi

  for attempt in 1 2 3; do
    local t0
    t0="$(date +%s)"
    ts "Downloading $name (attempt $attempt)..."
    if timeout --kill-after=10 75s curl -4 -fSL \
      --connect-timeout 10 \
      --speed-time 15 \
      --speed-limit 20000 \
      --max-time 60 \
      "${auth_args[@]}" \
      "$url" -o "${dest}.part"; then
      mv -f "${dest}.part" "$dest"
      local dt sz
      dt=$(( $(date +%s) - t0 ))
      sz="$(du -h "$dest" | cut -f1)"
      ts "Downloaded $name ($sz in ${dt}s)."
      return 0
    fi
    rm -f "${dest}.part"
    ts "Download $name stalled/failed on attempt $attempt; retrying in 2s..."
    sleep 2
  done

  ts "ERROR: Failed to download $name after 3 attempts."
  return 1
}

ensure_blender() {
  mkdir -p "$HOME/b41"
  if [ -x "$HOME/b41/blender" ]; then
    ts "Blender 4.1.1 cache HIT ($HOME/b41/blender)."
    return 0
  fi

  rm -rf "$HOME/b41" && mkdir -p "$HOME/b41"
  local repo="${GITHUB_REPOSITORY:-rudrarajkumar/toon-studio}"
  local zst_url="https://github.com/${repo}/releases/download/assets-v1/blender-4.1.1-linux-x64.tar.zst"
  local xz_url="https://download.blender.org/release/Blender4.1/blender-4.1.1-linux-x64.tar.xz"

  if command -v zstd >/dev/null 2>&1 && download_file "$zst_url" /tmp/b41.tar.zst yes; then
    ts "Extracting Blender 4.1.1 (zst)..."
    tar --zstd -xf /tmp/b41.tar.zst -C "$HOME/b41" --strip-components=1
    rm -f /tmp/b41.tar.zst
  else
    ts "Falling back to download.blender.org for Blender 4.1.1..."
    download_file "$xz_url" /tmp/b41.tar.xz no
    ts "Extracting Blender 4.1.1 (xz)..."
    tar -xf /tmp/b41.tar.xz -C "$HOME/b41" --strip-components=1
    rm -f /tmp/b41.tar.xz
  fi
  test -x "$HOME/b41/blender"
  ts "Blender 4.1.1 verified ready."
}

MODE="${1:-}"
shift || true
case "$MODE" in
  --deps-only)
    install_deps
    ;;
  --ensure-blender)
    ensure_blender
    ;;
  --deps-and-blender)
    install_deps
    ensure_blender
    ;;
  --download-release)
    TAG="$1"; OUT_DIR="$2"; shift 2
    REPO="${GITHUB_REPOSITORY:-rudrarajkumar/toon-studio}"
    BASE_URL="https://github.com/${REPO}/releases/download/${TAG}"
    for F in "$@"; do
      [ -n "$F" ] || continue
      download_file "${BASE_URL}/${F}" "${OUT_DIR}/${F}" yes
    done
    ;;
  *)
    echo "Usage: $0 [--deps-only | --ensure-blender | --deps-and-blender | --download-release <tag> <dir> <files...>]"
    exit 2
    ;;
esac
