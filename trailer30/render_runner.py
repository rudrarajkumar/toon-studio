#!/usr/bin/env python3
"""Modular 30-second cel-shaded trailer render runner (headless Blender CLI).

Usage:
    blender --background --python trailer30/render_runner.py -- \
        --mode contact_sheet|draft|final \
        --shots all|shot_01_skyline,shot_02_window_crowd \
        --out /tmp/trailer30_out
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from pathlib import Path

# Ensure repo root (parent of trailer30/) is importable inside Blender
TRAILER_DIR = Path(__file__).resolve().parent
REPO_ROOT = TRAILER_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bpy  # noqa: E402

from trailer30.core.render_settings import (  # noqa: E402
    apply_render_preset,
    detect_gpu_renderer,
)


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="trailer30 modular render runner")
    parser.add_argument(
        "--mode",
        choices=("contact_sheet", "draft", "final"),
        default="contact_sheet",
        help="Render preset mode",
    )
    parser.add_argument(
        "--shots",
        default="all",
        help="Comma-separated shot IDs or 'all'",
    )
    parser.add_argument(
        "--out",
        default="/tmp/trailer30_out",
        help="Output directory for rendered frames and metrics.json",
    )
    parser.add_argument(
        "--spec",
        default=str(TRAILER_DIR / "spec.json"),
        help="Path to spec.json",
    )
    parser.add_argument(
        "--full-hd",
        action="store_true",
        help="Render 'final' mode at 1920x1080 instead of 1280x720",
    )
    return parser.parse_args(argv)


def _reset_scene() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    return scene


def _import_shot_module(shot_id: str):
    mod_name = f"trailer30.shots.{shot_id}"
    try:
        return importlib.import_module(mod_name)
    except ModuleNotFoundError as exc:
        if exc.name == mod_name:
            return None
        raise


def main() -> None:
    args = parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    spec_path = Path(args.spec)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    fps = int(spec.get("fps", 24))
    all_shots = spec.get("shots", [])

    if args.shots.strip().lower() == "all":
        selected_shots = all_shots
    else:
        wanted = {s.strip() for s in args.shots.split(",") if s.strip()}
        selected_shots = [s for s in all_shots if s["id"] in wanted]
        missing = sorted(wanted - {s["id"] for s in selected_shots})
        if missing:
            print(f"[RUNNER] Warning: unknown shot id(s) ignored: {missing}")

    renderer = detect_gpu_renderer()
    per_shot_seconds: dict[str, float] = {}
    skipped_shots: list[str] = []
    output_files: list[str] = []
    engine_used = "unknown"

    t_all = time.perf_counter()

    for shot_spec in selected_shots:
        shot_id = shot_spec["id"]
        mod = _import_shot_module(shot_id)
        if mod is None:
            print(f"[RUNNER] Skipping {shot_id} (module trailer30/shots/{shot_id}.py not built yet)")
            skipped_shots.append(shot_id)
            continue

        scene = _reset_scene()
        preset_info = apply_render_preset(
            scene,
            mode=args.mode,
            shutter=float(shot_spec.get("shutter", 0.5)),
            fps=fps,
            full_hd=bool(args.full_hd),
        )
        engine_used = preset_info["engine"]

        build_fn = getattr(mod, "build_shot", None) or getattr(mod, "build_scene", None)
        if not callable(build_fn):
            raise RuntimeError(
                f"Shot module trailer30.shots.{shot_id} is missing callable build_shot(scene, shot_cfg)"
            )
        build_fn(scene, shot_spec)

        shot_out = out_dir / shot_id
        shot_out.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()

        if args.mode == "contact_sheet":
            hero_frame = int(shot_spec["hero_frame"])
            scene.frame_set(hero_frame)
            filepath = shot_out / f"{shot_id}_hero_f{hero_frame:04d}.png"
            scene.render.filepath = str(filepath)
            bpy.ops.render.render(write_still=True)
            output_files.append(str(filepath.relative_to(out_dir)))
        else:
            scene.frame_start = int(shot_spec["frame_start"])
            scene.frame_end = int(shot_spec["frame_end"])
            scene.render.filepath = str(shot_out / f"{shot_id}_")
            bpy.ops.render.render(animation=True)
            for p in sorted(shot_out.iterdir()):
                if p.is_file():
                    output_files.append(str(p.relative_to(out_dir)))

        elapsed = round(time.perf_counter() - t0, 4)
        per_shot_seconds[shot_id] = elapsed
        print(f"[RUNNER] Rendered {shot_id} ({args.mode}) in {elapsed:.3f}s")

    total_seconds = round(time.perf_counter() - t_all, 4)
    metrics = {
        "blender_version": bpy.app.version_string,
        "render_engine": engine_used,
        "gpu_renderer": renderer,
        "mode": args.mode,
        "per_shot_render_seconds": per_shot_seconds,
        "skipped_shots": skipped_shots,
        "total_render_seconds": total_seconds,
        "output_files": output_files,
    }
    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"[METRICS] Wrote {metrics_path} (rendered={len(per_shot_seconds)}, skipped={len(skipped_shots)}, total={total_seconds:.3f}s)")


if __name__ == "__main__":
    main()
