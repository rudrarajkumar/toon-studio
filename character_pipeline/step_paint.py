#!/usr/bin/env python3
"""Subprocess 2: Texture raw GLB meshes using Hunyuan3DPaintPipeline.

Runs in its own isolated Python process with sequential mesh texturing,
torch.cuda.empty_cache() between meshes, and automatic enable_model_cpu_offload()
fallback if CUDA OOM occurs on a 12 GB RTX 3060.

Verified API (from hy3dgen/texgen/pipelines.py & examples/fast_texture_gen_multiview.py):
  - Hunyuan3DPaintPipeline.from_pretrained('tencent/Hunyuan3D-2', subfolder='hunyuan3d-paint-v2-0-turbo')
  - pipeline(mesh, image=[front, left, back, ...]) accepts a single PIL/str or List[PIL/str]
"""

from __future__ import annotations

import os

os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")

import argparse
import gc
import time
from pathlib import Path

import torch
import trimesh
from PIL import Image

from hy3dgen.texgen import Hunyuan3DPaintPipeline


def _load_rgba(path: Path) -> Image.Image:
    if not path.is_file():
        raise FileNotFoundError(f"Missing prepared view image: {path}")
    return Image.open(path).convert("RGBA")


def _paint_mesh(
    pipeline: Hunyuan3DPaintPipeline,
    mesh_path: Path,
    images: list[Image.Image],
    out_path: Path,
) -> None:
    if not mesh_path.is_file():
        raise FileNotFoundError(f"Missing raw mesh: {mesh_path}")
    print(f"[PAINT] Loading raw mesh {mesh_path} ({len(images)} prompt view(s))...", flush=True)
    mesh = trimesh.load(str(mesh_path))
    t0 = time.time()
    textured = pipeline(mesh, image=images)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    textured.export(str(out_path))
    elapsed = time.time() - t0
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"[PAINT] Saved {out_path} ({size_mb:.2f} MB) in {elapsed:.1f}s", flush=True)


def _is_cuda_oom(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return isinstance(exc, torch.cuda.OutOfMemoryError) or "out of memory" in msg


def main() -> None:
    parser = argparse.ArgumentParser(description="Hunyuan3D-2 Paint texturing subprocess")
    parser.add_argument("--prepared-dir", default="character_pipeline/prepared")
    parser.add_argument("--out-dir", default="character_pipeline/out")
    parser.add_argument("--repo-id", default="tencent/Hunyuan3D-2")
    parser.add_argument("--subfolder", default="hunyuan3d-paint-v2-0-turbo")
    parser.add_argument(
        "--cpu-offload",
        action="store_true",
        help="Start immediately with enable_model_cpu_offload() to minimize VRAM usage",
    )
    args = parser.parse_args()

    prep = Path(args.prepared_dir)
    out_dir = Path(args.out_dir)

    front = _load_rgba(prep / "front.png")
    side_left = _load_rgba(prep / "side_left.png")
    back = _load_rgba(prep / "back.png")

    # Official examples/fast_texture_gen_multiview.py uses [front, left, back].
    mv_prompt_images = [front, side_left, back]

    print(
        f"[PAINT] Loading {args.repo_id} (subfolder={args.subfolder})...",
        flush=True,
    )
    t_load = time.time()
    pipeline = Hunyuan3DPaintPipeline.from_pretrained(
        args.repo_id,
        subfolder=args.subfolder,
    )
    offload_enabled = False
    if args.cpu_offload and hasattr(pipeline, "enable_model_cpu_offload"):
        print("[PAINT] Enabling model CPU offload as requested.", flush=True)
        pipeline.enable_model_cpu_offload()
        offload_enabled = True
    print(f"[PAINT] Pipeline loaded in {time.time() - t_load:.1f}s", flush=True)

    jobs = [
        (out_dir / "hero_mv4_raw.glb", mv_prompt_images, out_dir / "hero_mv4_textured.glb"),
        (out_dir / "hero_mv2_apose_raw.glb", [front, back], out_dir / "hero_mv2_apose_textured.glb"),
    ]

    for src_mesh, imgs, dst_mesh in jobs:
        try:
            _paint_mesh(pipeline, src_mesh, imgs, dst_mesh)
        except Exception as exc:
            if not offload_enabled and _is_cuda_oom(exc) and hasattr(pipeline, "enable_model_cpu_offload"):
                print(
                    f"[PAINT] CUDA OOM on {src_mesh.name}; clearing cache, enabling CPU offload, and retrying once...",
                    flush=True,
                )
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                pipeline.enable_model_cpu_offload()
                offload_enabled = True
                _paint_mesh(pipeline, src_mesh, imgs, dst_mesh)
            else:
                raise
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    print("[PAINT] Done. Exiting subprocess to release 100% VRAM.", flush=True)


if __name__ == "__main__":
    main()
