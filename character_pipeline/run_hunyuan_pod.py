#!/usr/bin/env python3
"""Orchestrator for Stage 1 hero 3D generation on a PowerPod GPU (DO NOT run without green light).

Runs 3 isolated subprocesses so GPU VRAM is 100% freed between stages on a 12 GB RTX 3060:
  1. step_shape.py  -> hero_mv4_raw.glb (4 views) + hero_mv2_apose_raw.glb (front + back)
  2. step_paint.py  -> hero_mv4_textured.glb + hero_mv2_apose_textured.glb
  3. turntable QA   -> previews/hero_3d_stage1_qa.png (Front / Left / Back / Right x 2 models)
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent

BLENDER_QA_SCRIPT = textwrap.dedent(
    """
    import math, sys
    from pathlib import Path
    import bpy
    from mathutils import Vector

    argv = sys.argv[sys.argv.index("--") + 1:]
    mv4_glb, mv2_glb, out_dir = Path(argv[0]), Path(argv[1]), Path(argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    angles = [("front", 0), ("left", 90), ("back", 180), ("right", 270)]
    jobs = [("mv4", mv4_glb), ("mv2", mv2_glb)]

    for tag, glb in jobs:
        if not glb.is_file():
            print(f"[QA] Skipping missing {glb}", flush=True)
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [i.identifier for i in scene.render.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE"
        scene.render.resolution_x = 512
        scene.render.resolution_y = 512
        scene.render.image_settings.file_format = "PNG"
        scene.view_settings.view_transform = "Standard"
        if scene.world is None:
            scene.world = bpy.data.worlds.new("World")
        scene.world.use_nodes = True
        bg = scene.world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs[0].default_value = (0.14, 0.16, 0.20, 1.0)
            bg.inputs[1].default_value = 1.0

        bpy.ops.import_scene.gltf(filepath=str(glb))
        meshes = [o for o in scene.objects if o.type == "MESH"]
        if not meshes:
            continue
        min_v = Vector((1e9, 1e9, 1e9))
        max_v = Vector((-1e9, -1e9, -1e9))
        for obj in meshes:
            for corner in obj.bound_box:
                wc = obj.matrix_world @ Vector(corner)
                min_v.x, min_v.y, min_v.z = min(min_v.x, wc.x), min(min_v.y, wc.y), min(min_v.z, wc.z)
                max_v.x, max_v.y, max_v.z = max(max_v.x, wc.x), max(max_v.y, wc.y), max(max_v.z, wc.z)
        center = (min_v + max_v) * 0.5
        size = max(max_v.x - min_v.x, max_v.y - min_v.y, max_v.z - min_v.z, 1e-3)
        dist = size * 2.2

        for lx, ly, lz, energy in [(dist, -dist, dist, 2.5), (-dist, dist, dist * 0.6, 1.5), (0, dist, dist * 0.8, 1.2)]:
            ldata = bpy.data.lights.new("Sun", type="SUN")
            ldata.energy = energy
            lobj = bpy.data.objects.new("Sun", ldata)
            scene.collection.objects.link(lobj)
            lobj.location = (lx, ly, lz)
            direction = center - lobj.location
            lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

        cdata = bpy.data.cameras.new("Cam")
        cobj = bpy.data.objects.new("Cam", cdata)
        scene.collection.objects.link(cobj)
        scene.camera = cobj

        for label, deg in angles:
            rad = math.radians(deg)
            cobj.location = (
                center.x + math.sin(rad) * dist,
                center.y - math.cos(rad) * dist,
                center.z + size * 0.05,
            )
            direction = center - cobj.location
            cobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
            out_png = out_dir / f"{tag}_{label}.png"
            scene.render.filepath = str(out_png)
            bpy.ops.render.render(write_still=True)
            print(f"[QA] Rendered {out_png}", flush=True)
    """
)


def _run_subprocess(cmd: list[str], env: dict[str, str], label: str) -> None:
    print(f"\n=== [{label}] Running: {' '.join(cmd)} ===", flush=True)
    subprocess.run(cmd, env=env, check=True)


def _stitch_qa_sheet(tiles_dir: Path, qa_out: Path) -> None:
    from PIL import Image, ImageDraw

    rows = ["mv4", "mv2"]
    cols = ["front", "left", "back", "right"]
    tile = 512
    sheet = Image.new("RGB", (tile * 4, tile * 2), (24, 28, 36))
    draw = ImageDraw.Draw(sheet)

    found = 0
    for r, row in enumerate(rows):
        for c, col in enumerate(cols):
            p = tiles_dir / f"{row}_{col}.png"
            x, y = c * tile, r * tile
            if p.is_file():
                im = Image.open(p).convert("RGB").resize((tile, tile), Image.Resampling.LANCZOS)
                sheet.paste(im, (x, y))
                found += 1
            else:
                draw.text((x + 16, y + 40), f"MISSING: {p.name}", fill=(255, 120, 120))
            draw.rectangle([x, y, x + tile - 1, y + 26], fill=(12, 14, 20))
            draw.text((x + 10, y + 7), f"{row.upper()} — {col.upper()}", fill=(240, 244, 255))

    if found == 0:
        raise RuntimeError("No QA turntable PNG tiles were rendered.")
    qa_out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(qa_out)
    print(f"[QA] Saved turntable sheet {qa_out} ({sheet.width}x{sheet.height}, {found}/8 tiles)", flush=True)


def _render_qa_turntable(out_dir: Path, qa_out: Path, env: dict[str, str]) -> None:
    mv4_glb = out_dir / "hero_mv4_textured.glb"
    mv2_glb = out_dir / "hero_mv2_apose_textured.glb"
    blender_bin = shutil.which("blender")
    if blender_bin:
        with tempfile.TemporaryDirectory(prefix="hy3d_qa_") as tmp:
            tmp_dir = Path(tmp)
            helper = tmp_dir / "render_turntable.py"
            helper.write_text(BLENDER_QA_SCRIPT, encoding="utf-8")
            tiles_dir = tmp_dir / "tiles"
            _run_subprocess(
                [
                    blender_bin,
                    "--background",
                    "--python",
                    str(helper),
                    "--",
                    str(mv4_glb),
                    str(mv2_glb),
                    str(tiles_dir),
                ],
                env,
                "QA TURNTABLE (BLENDER)",
            )
            _stitch_qa_sheet(tiles_dir, qa_out)
        return

    print(
        "[QA] WARNING: `blender` binary not found in PATH on this pod. "
        "Skipping Blender turntable render; download hero_mv4_textured.glb and "
        "hero_mv2_apose_textured.glb and render via Three.js/Playwright on the CI runner.",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Hunyuan3D-2mv isolated multi-subprocess runner")
    parser.add_argument("--prepared-dir", default=str(HERE / "prepared"))
    parser.add_argument("--out-dir", default=str(HERE / "out"))
    parser.add_argument("--qa-out", default=str(REPO_ROOT / "previews" / "hero_3d_stage1_qa.png"))
    parser.add_argument("--paint-subfolder", default="hunyuan3d-paint-v2-0-turbo")
    parser.add_argument("--cpu-offload", action="store_true")
    parser.add_argument("--skip-paint", action="store_true")
    parser.add_argument("--skip-qa", action="store_true")
    args = parser.parse_args()

    env = os.environ.copy()
    env["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"
    env["PYTHONUNBUFFERED"] = "1"

    py = sys.executable

    # Subprocess 1: Shape generation (100% VRAM released on exit)
    _run_subprocess(
        [
            py,
            str(HERE / "step_shape.py"),
            "--prepared-dir",
            args.prepared_dir,
            "--out-dir",
            args.out_dir,
        ],
        env,
        "STEP 1: SHAPE (Hunyuan3D-2mv)",
    )

    # Subprocess 2: Texture painting (100% VRAM released on exit)
    if not args.skip_paint:
        paint_cmd = [
            py,
            str(HERE / "step_paint.py"),
            "--prepared-dir",
            args.prepared_dir,
            "--out-dir",
            args.out_dir,
            "--subfolder",
            args.paint_subfolder,
        ]
        if args.cpu_offload:
            paint_cmd.append("--cpu-offload")
        _run_subprocess(paint_cmd, env, "STEP 2: PAINT (Hunyuan3DPaintPipeline)")

    # Subprocess 3: 4-angle turntable QA contact sheet
    if not args.skip_qa and not args.skip_paint:
        _render_qa_turntable(Path(args.out_dir), Path(args.qa_out), env)

    print("\n=== ALL REQUESTED STAGES COMPLETE ===", flush=True)


if __name__ == "__main__":
    main()
