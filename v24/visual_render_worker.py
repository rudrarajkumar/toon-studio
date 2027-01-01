"""
Stryga Visual-Only GPU Render Worker (No Audio / No Legacy V24 Bloat).
Renders 1080p toon animation directly from a locked .blend (default: living city)
at 12 FPS on 2s (frame_step=2) with ultra-fast EEVEE settings (samples=4, raytracing=False).
Supports either a custom JSON shotlist (--shotlist) or the built-in 4-shot living city proof.
"""
import argparse
import json
import sys
import time
import bpy
from mathutils import Vector

DEFAULT_SHOTS = [
    # Built-in 4-shot living city proof (each shot spans 30 timeline frames = 15 unique frames on 2s -> 120f = 5s @ 24fps)
    {
        "name": "main_ave_traffic",
        "start": 1, "end": 30, "lens": 26.0,
        "loc_start": [-1.5, -16.0, 5.2], "loc_end": [-1.5, -4.0, 4.8],
        "tgt_start": [0.0, 34.0, 3.5],   "tgt_end": [0.0, 46.0, 3.5],
        "hide_collections": []
    },
    {
        "name": "npcs_hair_pets",
        "start": 31, "end": 60, "lens": 34.0,
        "loc_start": [-4.2, 1.5, 1.6],   "loc_end": [-4.2, 7.0, 1.6],
        "tgt_start": [-9.6, 8.5, 1.0],   "tgt_end": [-9.6, 13.5, 1.0],
        "hide_collections": []
    },
    {
        "name": "central_park_bridge",
        "start": 61, "end": 90, "lens": 26.0,
        "loc_start": [126.0, -28.0, 14.0], "loc_end": [110.0, -22.0, 11.5],
        "tgt_start": [108.0, 2.0, 1.8],    "tgt_end": [94.0, 14.0, 1.6],
        "hide_collections": []
    },
    {
        "name": "halo_plaza_skyline",
        "start": 91, "end": 120, "lens": 25.0,
        "loc_start": [-3.0, 148.0, 5.5], "loc_end": [3.0, 154.0, 7.2],
        "tgt_start": [0.0, 174.0, 4.5],  "tgt_end": [0.0, 178.0, 9.0],
        "hide_collections": []
    },
]


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--shotlist", default="")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=120)
    ap.add_argument("--frame-step", type=int, default=2)
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--out", required=True)
    return ap.parse_args(argv)


def aim_cam(cam, loc, target, lens=28.0):
    cam.location = Vector(loc)
    cam.data.lens = float(lens)
    cam.data.clip_end = 3500.0
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def apply_collection_visibility(all_toggle_names, hide_now):
    hide_set = set(hide_now or [])
    for cname in all_toggle_names:
        col = bpy.data.collections.get(cname)
        if col is not None:
            col.hide_render = cname in hide_set


def main():
    t0 = time.time()
    args = parse_args()
    bpy.ops.wm.open_mainfile(filepath=args.blend)
    sc = bpy.context.scene

    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass

    sc.render.resolution_x = args.width
    sc.render.resolution_y = args.height
    sc.render.resolution_percentage = 100
    sc.render.fps = 24
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.compression = 15

    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", args.samples),
        ("use_raytracing", False),
        ("use_gtao", False),
        ("use_volumetric_shadows", False),
        ("shadow_ray_count", 1),
        ("shadow_step_count", 2),
        ("shadow_resolution_scale", 0.5),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass

    # Lightweight GPU compositor (keeps Fog Glow + Lens Flare fast on NVIDIA GPU)
    sc.use_nodes = True
    if hasattr(sc.render, "compositor_device"):
        try:
            sc.render.compositor_device = "GPU"
        except Exception:
            sc.render.compositor_device = "CPU"

    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -0.05

    shots = DEFAULT_SHOTS
    if args.shotlist:
        with open(args.shotlist, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            shots = data["shots"] if isinstance(data, dict) else data

    all_toggle_cols = set()
    for sh in shots:
        for cn in sh.get("hide_collections", []):
            all_toggle_cols.add(cn)

    cam = bpy.data.objects.new("VisualGuardCam", bpy.data.cameras.new("VisualGuardCam"))
    sc.collection.objects.link(cam)
    sc.camera = cam

    step = max(1, args.frame_step)
    rendered = 0
    for f in range(args.start, args.end + 1, step):
        sc.frame_set(f)
        active = shots[-1]
        for sh in shots:
            if sh["start"] <= f <= sh["end"]:
                active = sh
                break
        apply_collection_visibility(all_toggle_cols, active.get("hide_collections", []))

        span = max(float(active["end"] - active["start"]), 1.0)
        u = max(0.0, min(1.0, (f - active["start"]) / span))
        loc = Vector(active["loc_start"]).lerp(Vector(active["loc_end"]), u)
        tgt = Vector(active["tgt_start"]).lerp(Vector(active["tgt_end"]), u)
        aim_cam(cam, loc, tgt, lens=active.get("lens", 28.0))

        sc.render.filepath = args.out.replace("####", f"{f:04d}")
        bpy.ops.render.render(write_still=True)
        rendered += 1

    elapsed = round(time.time() - t0, 2)
    spf = round(elapsed / max(rendered, 1), 3)
    print(f"[VISUAL-WORKER] Done: {rendered} unique frames ({args.width}x{args.height}, step={step}, samples={args.samples}) in {elapsed}s ({spf}s/frame).", flush=True)


if __name__ == "__main__":
    main()
