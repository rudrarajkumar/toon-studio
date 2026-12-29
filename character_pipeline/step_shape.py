#!/usr/bin/env python3
"""Subprocess 1: Generate raw multi-view hero meshes using Hunyuan3D-2mv (fp16).

Runs in its own isolated Python process so 100% of GPU VRAM is released on exit
before step_paint.py runs on a 12 GB RTX 3060.

Verified view mapping (from hy3dgen/shapegen/preprocessors.py MVImageProcessorV2
and assets/example_mv_images/1/{front,left}.png):
  - 'front' -> camera in front of subject
  - 'left'  -> camera on subject's LEFT side (subject facing viewer-LEFT)
  - 'back'  -> camera behind subject
  - 'right' -> camera on subject's RIGHT side (subject facing viewer-RIGHT)
"""

from __future__ import annotations

import os

os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")

import argparse
import gc
import time
from pathlib import Path

import torch
from PIL import Image

from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline


def _load_rgba(path: Path) -> Image.Image:
    if not path.is_file():
        raise FileNotFoundError(f"Missing prepared view image: {path}")
    img = Image.open(path).convert("RGBA")
    return img


def _run_shape(
    pipeline: Hunyuan3DDiTFlowMatchingPipeline,
    images: dict[str, Image.Image],
    out_path: Path,
    steps: int,
    octree_resolution: int,
    num_chunks: int,
    seed: int,
) -> None:
    print(
        f"[SHAPE] Generating {out_path.name} with views={list(images.keys())} "
        f"(steps={steps}, octree={octree_resolution}, chunks={num_chunks}, seed={seed})",
        flush=True,
    )
    t0 = time.time()
    mesh = pipeline(
        image=images,
        num_inference_steps=steps,
        octree_resolution=octree_resolution,
        num_chunks=num_chunks,
        generator=torch.manual_seed(seed),
        output_type="trimesh",
    )[0]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(out_path))
    elapsed = time.time() - t0
    verts = len(getattr(mesh, "vertices", []))
    faces = len(getattr(mesh, "faces", []))
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(
        f"[SHAPE] Saved {out_path} ({verts} verts, {faces} faces, {size_mb:.2f} MB) in {elapsed:.1f}s",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Hunyuan3D-2mv shape generation subprocess")
    parser.add_argument("--prepared-dir", default="character_pipeline/prepared")
    parser.add_argument("--out-dir", default="character_pipeline/out")
    parser.add_argument("--repo-id", default="tencent/Hunyuan3D-2mv")
    parser.add_argument("--subfolder", default="hunyuan3d-dit-v2-mv")
    parser.add_argument("--variant", default="fp16")
    parser.add_argument("--steps", type=int, default=50)
    parser.add_argument("--octree-resolution", type=int, default=380)
    parser.add_argument("--num-chunks", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=12345)
    args = parser.parse_args()

    prep = Path(args.prepared_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    front = _load_rgba(prep / "front.png")
    side_left = _load_rgba(prep / "side_left.png")
    back = _load_rgba(prep / "back.png")
    side_right = _load_rgba(prep / "side_right.png")

    print(
        f"[SHAPE] Loading {args.repo_id} (subfolder={args.subfolder}, variant={args.variant})...",
        flush=True,
    )
    t_load = time.time()
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
        args.repo_id,
        subfolder=args.subfolder,
        variant=args.variant,
    )
    print(f"[SHAPE] Pipeline loaded in {time.time() - t_load:.1f}s", flush=True)

    # 1. All 4 views (front, left, back, right)
    mv4_images = {
        "front": front,
        "left": side_left,
        "back": back,
        "right": side_right,
    }
    _run_shape(
        pipeline,
        mv4_images,
        out_dir / "hero_mv4_raw.glb",
        steps=args.steps,
        octree_resolution=args.octree_resolution,
        num_chunks=args.num_chunks,
        seed=args.seed,
    )

    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    # 2. A-pose backup: front + back only (in case side views pull arms close to torso)
    mv2_images = {
        "front": front,
        "back": back,
    }
    _run_shape(
        pipeline,
        mv2_images,
        out_dir / "hero_mv2_apose_raw.glb",
        steps=args.steps,
        octree_resolution=args.octree_resolution,
        num_chunks=args.num_chunks,
        seed=args.seed,
    )

    print("[SHAPE] Done. Exiting subprocess to release 100% VRAM.", flush=True)


if __name__ == "__main__":
    main()
