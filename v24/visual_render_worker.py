"""
Stryga Ultra-Cheap Visual-Only GPU Render Worker (900p @ 15-20 FPS, JPEG Q95, Hold-Pan Skipping).
- Renders 'animated' shots natively at target FPS (default 18 FPS) as fast JPEG Q95.
- Renders 'hold_pan' shots as ONLY 1 GPU frame; Free GitHub CPU applies smooth FFmpeg zoom/pan.
- Supports per-shot collection culling ('hide_collections' / 'only_collections') to cut GPU load.
- Writes shard_manifest.json so 1 or 3 parallel GPUs stitch cleanly with zero frame gaps.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path
import bpy
from mathutils import Vector

# Built-in 6.0s proof @ 18 FPS (108 timeline frames -> only 91 GPU frames via hold_pan!)
DEFAULT_SHOTS = [
    {
        "name": "main_ave_traffic",
        "type": "animated",
        "start": 1, "end": 36, "lens": 26.0,
        "loc_start": [-1.5, -16.0, 5.2], "loc_end": [-1.5, -2.0, 4.8],
        "tgt_start": [0.0, 34.0, 3.5],   "tgt_end": [0.0, 48.0, 3.5],
        "hide_collections": [],
    },
    {
        "name": "npcs_hair_pets",
        "type": "animated",
        "start": 37, "end": 72, "lens": 32.0,
        "loc_start": [-4.0, 3.5, 1.65],  "loc_end": [-4.0, 10.5, 1.65],
        "tgt_start": [-9.5, 10.5, 1.10], "tgt_end": [-9.5, 16.5, 1.10],
        "hide_collections": [],
    },
    {
        "name": "central_park_bridge_hold",
        "type": "hold_pan",
        "start": 73, "end": 90, "lens": 26.0,
        "loc_start": [126.0, -28.0, 14.0], "loc_end": [126.0, -28.0, 14.0],
        "tgt_start": [106.0, 4.0, 1.8],    "tgt_end": [106.0, 4.0, 1.8],
        "zoom_start": 1.00, "zoom_end": 1.08, "pan_x": 0.0, "pan_y": -0.02,
        "hide_collections": [],
    },
    {
        "name": "halo_skyline_aerial",
        "type": "animated",
        "start": 91, "end": 108, "lens": 24.0,
        "loc_start": [-12.0, 130.0, 18.0], "loc_end": [12.0, 138.0, 21.0],
        "tgt_start": [0.0, 178.0, 12.0],   "tgt_end": [0.0, 185.0, 15.0],
        "hide_collections": [],
    },
]


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--shotlist", default="")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=108)
    ap.add_argument("--fps", type=int, default=18)
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--out-dir", required=True)
    return ap.parse_args(argv)


def aim_cam(cam, loc, target, lens=28.0):
    cam.location = Vector(loc)
    cam.data.lens = float(lens)
    cam.data.clip_end = 3500.0
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def set_collection_culling(base_hidden: dict, sh: dict):
    only_cols = sh.get("only_collections") or []
    hide_cols = set(sh.get("hide_collections") or [])
    if only_cols:
        keep = set(only_cols)
        for col in bpy.data.collections:
            if col.name.startswith("_"):
                continue
            col.hide_render = (col.name not in keep) or (col.name in hide_cols)
    else:
        for cname, was_hidden in base_hidden.items():
            col = bpy.data.collections.get(cname)
            if col is not None:
                col.hide_render = True if cname in hide_cols else was_hidden


def main():
    t0 = time.time()
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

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
    sc.render.fps = args.fps

    # Fast JPEG Q95 write (eliminates PNG zlib bottleneck with zero visible loss on flat cel colors)
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 95
    if hasattr(sc.render, "use_persistent_data"):
        sc.render.use_persistent_data = True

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

    sc.use_nodes = True
    if hasattr(sc.render, "compositor_device"):
        try:
            sc.render.compositor_device = "GPU"
        except Exception:
            sc.render.compositor_device = "CPU"

    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -0.05

    shots = DEFAULT_SHOTS
    if args.shotlist and os.path.isfile(args.shotlist):
        with open(args.shotlist, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            shots = data["shots"] if isinstance(data, dict) else data

    base_hidden = {c.name: bool(c.hide_render) for c in bpy.data.collections}

    cam = bpy.data.objects.new("VisualGuardCam", bpy.data.cameras.new("VisualGuardCam"))
    sc.collection.objects.link(cam)
    sc.camera = cam

    segments = []
    rendered_gpu_frames = 0
    timeline_frames_covered = 0
    hold_frames_saved = 0

    for idx, sh in enumerate(shots):
        s0 = int(sh["start"])
        s1 = int(sh["end"])
        stype = str(sh.get("type", "animated")).strip().lower()
        if s1 < args.start or s0 > args.end:
            continue

        set_collection_culling(base_hidden, sh)
        lens = float(sh.get("lens", 28.0))
        l0, l1 = Vector(sh["loc_start"]), Vector(sh["loc_end"])
        t_v0, t_v1 = Vector(sh["tgt_start"]), Vector(sh["tgt_end"])
        span = max(float(s1 - s0), 1.0)

        if stype == "hold_pan":
            # Only the shard owning s0 renders the 1 GPU still; Free CPU handles full smooth zoom/pan
            if not (args.start <= s0 <= args.end):
                continue
            dur = s1 - s0 + 1
            sc.frame_set(s0)
            aim_cam(cam, l0, t_v0, lens=lens)
            fname = f"seg_{idx:04d}_hold.jpg"
            sc.render.filepath = str(out_dir / fname)
            bpy.ops.render.render(write_still=True)
            rendered_gpu_frames += 1
            timeline_frames_covered += dur
            hold_frames_saved += max(0, dur - 1)
            segments.append({
                "seg_id": idx,
                "name": sh.get("name", f"shot_{idx}"),
                "type": "hold_pan",
                "sort_frame": s0,
                "start": s0,
                "end": s1,
                "frames": dur,
                "fps": args.fps,
                "width": args.width,
                "height": args.height,
                "file": fname,
                "zoom_start": float(sh.get("zoom_start", 1.0)),
                "zoom_end": float(sh.get("zoom_end", 1.07)),
                "pan_x": float(sh.get("pan_x", 0.0)),
                "pan_y": float(sh.get("pan_y", 0.0)),
            })
        else:
            c0 = max(s0, args.start)
            c1 = min(s1, args.end)
            prefix = f"seg_{idx:04d}_s{c0:06d}"
            count_seg = 0
            for f in range(c0, c1 + 1):
                sc.frame_set(f)
                u = max(0.0, min(1.0, (f - s0) / span))
                aim_cam(cam, l0.lerp(l1, u), t_v0.lerp(t_v1, u), lens=lens)
                sc.render.filepath = str(out_dir / f"{prefix}_f{f:06d}.jpg")
                bpy.ops.render.render(write_still=True)
                rendered_gpu_frames += 1
                count_seg += 1
            timeline_frames_covered += count_seg
            segments.append({
                "seg_id": idx,
                "name": sh.get("name", f"shot_{idx}"),
                "type": "animated",
                "sort_frame": c0,
                "start": c0,
                "end": c1,
                "frames": count_seg,
                "fps": args.fps,
                "width": args.width,
                "height": args.height,
                "glob": f"{prefix}_f*.jpg",
                "clip_file": f"{prefix}.mp4",
            })

    elapsed = round(time.time() - t0, 2)
    spf = round(elapsed / max(rendered_gpu_frames, 1), 3)
    stats = {
        "rendered_gpu_frames": rendered_gpu_frames,
        "timeline_frames": timeline_frames_covered,
        "hold_frames_saved": hold_frames_saved,
        "render_sec": elapsed,
        "sec_per_gpu_frame": spf,
        "fps": args.fps,
        "width": args.width,
        "height": args.height,
        "samples": args.samples,
    }
    manifest = {"stats": stats, "segments": segments}
    (out_dir / "shard_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[VISUAL-WORKER] STATS_JSON={json.dumps(stats)}", flush=True)
    print(
        f"[VISUAL-WORKER] Done: {rendered_gpu_frames} GPU frames -> {timeline_frames_covered} timeline frames "
        f"(saved {hold_frames_saved} hold frames) @ {args.width}x{args.height} {args.fps}fps in {elapsed}s ({spf}s/frame).",
        flush=True,
    )


if __name__ == "__main__":
    main()
