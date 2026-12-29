#!/usr/bin/env bash
set -euo pipefail

ASSETS_DIR="/tmp/kenney_assets"
OUT_DIR="/tmp/threejs_gpu_out"
FRAMES="120"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --assets-dir) ASSETS_DIR="$2"; shift 2 ;;
    --out) OUT_DIR="$2"; shift 2 ;;
    --frames) FRAMES="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$OUT_DIR"

echo "[POD] Checking NVIDIA GPU & graphics ICDs..."
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader || true
echo "[POD] NVIDIA_DRIVER_CAPABILITIES=${NVIDIA_DRIVER_CAPABILITIES:-unset}"

MISSING_PKGS=()
for pkg in ffmpeg libvulkan1 libegl1 libgles2 libdrm2 libgbm1 mesa-utils vulkan-tools curl ca-certificates; do
  dpkg -s "$pkg" >/dev/null 2>&1 || MISSING_PKGS+=("$pkg")
done
if [[ ${#MISSING_PKGS[@]} -gt 0 ]]; then
  echo "[POD] Installing system packages: ${MISSING_PKGS[*]}"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq "${MISSING_PKGS[@]}"
  ldconfig || true
fi

NODE_MAJOR=0
if command -v node >/dev/null 2>&1; then
  NODE_MAJOR="$(node -v | sed 's/^v//' | cut -d. -f1 || echo 0)"
fi
if [[ "$NODE_MAJOR" -lt 20 ]]; then
  echo "[POD] Installing Node.js 22..."
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nodejs
fi
echo "[POD] Node $(node -v) | FFmpeg $(ffmpeg -version | head -n 1)"

cd "$SCRIPT_DIR"
npm install --no-audit --no-fund
npx playwright install chromium --with-deps

node "$SCRIPT_DIR/export_mp4.mjs" \
  --assets-dir "$ASSETS_DIR" \
  --out "$OUT_DIR" \
  --frames "$FRAMES"

ls -lh "$OUT_DIR"
cat "$OUT_DIR/threejs_gpu_metrics.json"
