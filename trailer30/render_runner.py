#!/usr/bin/env python3
"""Modular 30-second cel-shaded trailer render runner with 3x2 contact sheet & automatic compressed toon_library_v1.blend baking."""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from pathlib import Path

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
    parser.add_argument("--mode", choices=("contact_sheet", "draft", "final"), default="contact_sheet")
    parser.add_argument("--shots", default="all")
    parser.add_argument("--out", default="/tmp/trailer30_out")
    parser.add_argument("--spec", default=str(TRAILER_DIR / "spec.json"))
    parser.add_argument("--assets-dir", default="")
    parser.add_argument("--full-hd", action="store_true")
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


def _bake_toon_library(lib_path: Path, assets_dir: str) -> bool:
    """Save pre-baked Hero rig, 10 crowd hairstyles, accessories, 7 comic face decals & all cel-shaded Kenney city archetypes into a compressed .blend library."""
    try:
        from trailer30.core.asset_loader import discover_assets, import_model
        from trailer30.core.character_rig import build_library_character_assets, resolve_default_logo_path

        t0 = time.perf_counter()
        _reset_scene()

        build_library_character_assets(logo_path=resolve_default_logo_path())

        if assets_dir:
            buckets = discover_assets(assets_dir)
            city_coll = bpy.data.collections.new("ToonLibrary_City")
            bpy.context.scene.collection.children.link(city_coll)

            row_specs = (
                ((buckets.get("apartments") or [])[:10], 16.0, 18.0, lambda i: 20.0 + (i % 4) * 5.0),
                ((buckets.get("skyscrapers") or [])[:6], 38.0, 20.0, lambda i: 38.0 + (i % 3) * 10.0),
                ((buckets.get("industrial") or [])[:6], 60.0, 18.0, lambda i: 16.0 + (i % 3) * 4.0),
                ((buckets.get("suburban") or [])[:6], 80.0, 14.0, lambda i: 7.5 + (i % 2) * 2.0),
                ((buckets.get("cars") or [])[:7], 6.0, 5.0, lambda _i: 1.65),
            )
            for paths, y_row, x_step, h_fn in row_specs:
                cursor_x = 0.0
                for i, p in enumerate(paths):
                    res = import_model(p, city_coll, target_height=h_fn(i), normalize_ground=True, center_xy=True)
                    if res is not None:
                        res[0].location = (cursor_x, y_row, 0.0)
                        cursor_x += x_step

        try:
            bpy.ops.file.pack_all()
        except Exception:
            pass

        lib_path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(lib_path), compress=True)
        size_bytes = lib_path.stat().st_size if lib_path.is_file() else 0
        elapsed = time.perf_counter() - t0
        print(f"[LIBRARY] Baked compressed {lib_path.name} ({size_bytes:,} bytes) in {elapsed:.2f}s", flush=True)
        return size_bytes > 0
    except Exception as exc:
        print(f"[LIBRARY] Warning: failed to bake {lib_path.name} ({exc}); continuing.", flush=True)
        return False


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
            print(f"[RUNNER] Warning: unknown shot id(s) ignored: {missing}", flush=True)

    assets_dir = args.assets_dir.strip()
    if assets_dir:
        try:
            from trailer30.core.asset_loader import discover_assets

            discover_assets(assets_dir, manifest_out=out_dir / "asset_manifest.json")
        except Exception as exc:
            print(f"[RUNNER] Warning: asset discovery failed ({exc}); continuing.", flush=True)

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
            print(f"[RUNNER] Skipping {shot_id} (module trailer30/shots/{shot_id}.py not built yet)", flush=True)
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

        shot_cfg = dict(shot_spec)
        shot_cfg["assets_dir"] = assets_dir

        build_fn = getattr(mod, "build_shot", None) or getattr(mod, "build_scene", None)
        if not callable(build_fn):
            raise RuntimeError(
                f"Shot module trailer30.shots.{shot_id} is missing callable build_shot(scene, shot_cfg)"
            )
        t_build = time.perf_counter()
        build_result = build_fn(scene, shot_cfg)
        print(f"[RUNNER] Built {shot_id} in {time.perf_counter() - t_build:.2f}s", flush=True)

        shot_out = out_dir / shot_id
        shot_out.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()

        if args.mode == "contact_sheet":
            hero_frame = int(shot_spec["hero_frame"])
            orig_cam = scene.camera
            scene.frame_set(hero_frame)
            filepath = shot_out / f"{shot_id}_hero_f{hero_frame:04d}.png"
            scene.render.filepath = str(filepath)
            bpy.ops.render.render(write_still=True)
            output_files.append(str(filepath.relative_to(out_dir)))

            extra_views = build_result.get("extra_views", []) if isinstance(build_result, dict) else []
            for view in extra_views:
                v_cam = view.get("camera") or orig_cam
                v_frame = int(view.get("frame", hero_frame))
                v_suffix = str(view.get("suffix", "extra"))
                scene.camera = v_cam
                scene.frame_set(v_frame)
                v_path = shot_out / f"{shot_id}_{v_suffix}_f{v_frame:04d}.png"
                scene.render.filepath = str(v_path)
                bpy.ops.render.render(write_still=True)
                output_files.append(str(v_path.relative_to(out_dir)))
            scene.camera = orig_cam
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
        print(f"[RUNNER] Rendered {shot_id} ({args.mode}) in {elapsed:.3f}s", flush=True)

    if args.mode == "contact_sheet" and output_files:
        try:
            grid_name = "contact_sheet_grid.png"
            grid_path = out_dir / grid_name
            png_paths = [out_dir / rel for rel in output_files if rel.lower().endswith(".png")][:6]
            if png_paths:
                first_img = bpy.data.images.load(str(png_paths[0]), check_existing=False)
                src_w, src_h = int(first_img.size[0]), int(first_img.size[1])
                cols, rows = (2, 1) if len(png_paths) <= 2 else (3, 2)
                tile_w, tile_h = (960, 540) if cols == 3 else (src_w, src_h)
                grid_w, grid_h = tile_w * cols, tile_h * rows
                grid_img = bpy.data.images.new(
                    name="ContactSheetGrid", width=grid_w, height=grid_h, alpha=True
                )
                grid_buf = [0.05, 0.05, 0.07, 1.0] * (grid_w * grid_h)
                row_stride = grid_w * 4
                tile_row_stride = tile_w * 4

                loaded = [first_img]
                for p in png_paths[1:]:
                    loaded.append(bpy.data.images.load(str(p), check_existing=False))

                for idx, img in enumerate(loaded):
                    if int(img.size[0]) != tile_w or int(img.size[1]) != tile_h:
                        img.scale(tile_w, tile_h)
                    pixels = list(img.pixels[:])
                    col = idx % cols
                    row_from_top = idx // cols
                    row_from_bottom = (rows - 1) - row_from_top
                    dst_x = col * tile_w * 4
                    dst_y_base = row_from_bottom * tile_h
                    for y in range(tile_h):
                        src_start = y * tile_row_stride
                        dst_start = (dst_y_base + y) * row_stride + dst_x
                        grid_buf[dst_start : dst_start + tile_row_stride] = pixels[
                            src_start : src_start + tile_row_stride
                        ]

                grid_img.pixels.foreach_set(grid_buf)
                grid_img.filepath_raw = str(grid_path)
                grid_img.file_format = "PNG"
                grid_img.save()
                output_files.append(grid_name)
                print(f"[RUNNER] Wrote {cols}x{rows} grid {grid_path} ({grid_w}x{grid_h}, tiles={len(loaded)})", flush=True)
        except Exception as exc:
            print(f"[RUNNER] Warning: failed to stitch contact_sheet_grid.png ({exc}); continuing.", flush=True)

        lib_file = out_dir / "toon_library_v1.blend"
        if _bake_toon_library(lib_file, assets_dir):
            output_files.append(lib_file.name)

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
    print(f"[METRICS] Wrote {metrics_path} (rendered={len(per_shot_seconds)}, skipped={len(skipped_shots)}, total={total_seconds:.3f}s)", flush=True)


if __name__ == "__main__":
    main()
