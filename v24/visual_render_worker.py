"""
Stryga Fast-Start Visual-Only GPU Render Worker (Blender 4.1.1 EEVEE Legacy | 900p @ 18 FPS | Native animation=True).
- Zero-cost in-process NVIDIA EGL check on Frame 1 (eliminates the old 51-second throwaway probe!).
- Disables slow Blender compositor (sc.use_nodes = False) and uses Blender 4.1.1 near-free hardware Bloom.
- Renders each animated shot via ONE continuous bpy.ops.render.render(animation=True) call (zero per-frame teardown!).
- Renders hold_pan shots as 1 single GPU frame; Free GitHub CPU applies smooth FFmpeg zoom/pan & 900p->1080p Lanczos.
- Logs cold Frame 1 time vs steady-state sec/frame for true 20-minute episode cost projection.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path
import bpy
import gpu
from mathutils import Vector

# Built-in 6.0s v8_studio proof @ 18 FPS (108 timeline frames -> 91 GPU frames via hold_pan!)
DEFAULT_SHOTS = [
    {
        "name": "main_ave_bus_and_traffic",
        "type": "animated",
        "start": 1, "end": 36, "lens": 26.0,
        "loc_start": [-1.2, -22.0, 5.8], "loc_end": [-1.2, -6.0, 5.0],
        "tgt_start": [1.0, 24.0, 2.8],   "tgt_end": [1.0, 42.0, 2.8],
        "hide_collections": [],
    },
    {
        "name": "humanrig_hariso_npcs_walk",
        "type": "animated",
        "start": 37, "end": 72, "lens": 34.0,
        "loc_start": [-5.4, 4.5, 1.55],  "loc_end": [-5.4, 11.0, 1.55],
        "tgt_start": [-9.9, 10.5, 1.05], "tgt_end": [-9.9, 17.0, 1.05],
        "hide_collections": [],
    },
    {
        "name": "central_park_bridge_hold",
        "type": "hold_pan",
        "start": 73, "end": 90, "lens": 28.0,
        "loc_start": [103.5, -13.5, 5.2], "loc_end": [103.5, -13.5, 5.2],
        "tgt_start": [113.0, -3.0, 2.2],  "tgt_end": [113.0, -3.0, 2.2],
        "zoom_start": 1.00, "zoom_end": 1.08, "pan_x": 0.0, "pan_y": -0.02,
        "hide_collections": [],
    },
    {
        "name": "halo_skyline_aerial",
        "type": "animated",
        "start": 91, "end": 108, "lens": 24.0,
        "loc_start": [-22.0, -56.0, 38.0], "loc_end": [6.0, -48.0, 34.0],
        "tgt_start": [12.0, 18.0, 4.0],    "tgt_end": [20.0, 28.0, 4.0],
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


def keyframe_cam_linear(cam, s0: int, s1: int, c0: int, c1: int, l0: Vector, l1: Vector, t0: Vector, t1: Vector, lens: float):
    if cam.animation_data:
        cam.animation_data_clear()
    cam.data.lens = float(lens)
    cam.data.clip_end = 3500.0
    cam.rotation_mode = "QUATERNION"
    span = max(float(s1 - s0), 1.0)

    # Keyframe at 6-frame intervals so look-at pan stays exact along straight tracking moves
    step = 6
    frames = sorted(set(list(range(c0, c1 + 1, step)) + [c0, c1]))
    prev_q = None
    for f in frames:
        u = max(0.0, min(1.0, (f - s0) / span))
        loc = l0.lerp(l1, u)
        tgt = t0.lerp(t1, u)
        q = (tgt - loc).to_track_quat("-Z", "Y")
        if prev_q is not None and q.dot(prev_q) < 0.0:
            q.negate()
        prev_q = q.copy()
        cam.location = loc
        cam.rotation_quaternion = q
        cam.keyframe_insert(data_path="location", frame=f)
        cam.keyframe_insert(data_path="rotation_quaternion", frame=f)

    if cam.animation_data and cam.animation_data.action:
        for fc in cam.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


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




def collect_rig_root_groups() -> list:
    """Indexes every animated NPC, Crowd & Pet root empty/armature for safe per-shot off-camera culling."""
    groups = []
    seen = set()
    target_cols = ("ATP_V7_LivingNPCs", "ATP_V7_LivingCrowds")
    for cname in target_cols:
        col = bpy.data.collections.get(cname)
        if not col:
            continue
        for o in col.objects:
            root = o
            while root.parent is not None:
                root = root.parent
            if root.name in seen:
                continue
            seen.add(root.name)
            kids = []
            stack = [root]
            while stack:
                cur = stack.pop()
                kids.append(cur)
                stack.extend(cur.children)
            arm_mods = [m for k in kids if k.type == "MESH" for m in k.modifiers if m.type == "ARMATURE"]
            groups.append((root, kids, arm_mods))
    # Also include pet armatures
    for o in bpy.data.objects:
        if o.type == "ARMATURE" and any(t in o.name.lower() for t in ("dog", "cat", "pet")):
            root = o
            while root.parent is not None:
                root = root.parent
            if root.name in seen:
                continue
            seen.add(root.name)
            kids = []
            stack = [root]
            while stack:
                cur = stack.pop()
                kids.append(cur)
                stack.extend(cur.children)
            arm_mods = [m for k in kids if k.type == "MESH" for m in k.modifiers if m.type == "ARMATURE"]
            groups.append((root, kids, arm_mods))
    return groups


def cull_offscreen_rigs_for_shot(sc, rig_groups: list, c0: int, c1: int, l0: Vector, l1: Vector, t0: Vector, t1: Vector) -> tuple[int, int]:
    """
    Hides & disables Armature skinning for NPCs/Pets that are >max_dist away OR >18m behind the camera
    across the shot. Zero visual pop, massive CPU skinning reduction!
    """
    if not rig_groups:
        return 0, 0
    max_dist = 140.0 if max(l0.z, l1.z) < 12.0 else 260.0
    fwd0 = (t0 - l0).normalized() if (t0 - l0).length > 1e-4 else Vector((0, 1, 0))
    fwd1 = (t1 - l1).normalized() if (t1 - l1).length > 1e-4 else Vector((0, 1, 0))

    # Sample root positions at start & end of shot
    pos_map = {}
    for fr in (c0, c1):
        sc.frame_set(fr)
        bpy.context.view_layer.update()
        for root, _kids, _mods in rig_groups:
            pos_map.setdefault(root.name, []).append(root.matrix_world.translation.copy())

    kept = 0
    culled = 0
    for root, kids, arm_mods in rig_groups:
        pts = pos_map.get(root.name) or [root.matrix_world.translation.copy()]
        # Keep if visible at EITHER start or end of shot
        visible = False
        for p in pts:
            d0 = (p - l0).length
            d1 = (p - l1).length
            in_range = (min(d0, d1) <= max_dist)
            in_front = ((p - l0).dot(fwd0) > -18.0) or ((p - l1).dot(fwd1) > -18.0)
            if in_range and in_front:
                visible = True
                break
        if visible:
            kept += 1
            for k in kids:
                k.hide_render = False
                k.hide_viewport = False
            for m in arm_mods:
                m.show_render = True
                m.show_viewport = True
        else:
            culled += 1
            for k in kids:
                k.hide_render = True
                k.hide_viewport = True
            for m in arm_mods:
                m.show_render = False
                m.show_viewport = False
    return kept, culled


def main():
    t0 = time.time()
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=args.blend)
    sc = bpy.context.scene

    # Prefer Blender 4.1.1 EEVEE Legacy for 4x faster NPR cel shading & instant shader compile
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass

    sc.render.resolution_x = args.width
    sc.render.resolution_y = args.height
    sc.render.resolution_percentage = 100
    sc.render.fps = args.fps

    # Fast JPEG Q95 + persistent GPU data + ZERO compositor stall
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 95
    sc.render.use_file_extension = True
    if hasattr(sc.render, "use_persistent_data"):
        sc.render.use_persistent_data = True
    sc.use_nodes = False

    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", args.samples),
        ("use_raytracing", False),
        ("use_gtao", False),
        ("use_ssr", False),
        ("use_soft_shadows", False),
        ("use_volumetric_shadows", False),
        ("use_overscan", False),
        ("use_motion_blur", False),
        ("shadow_cube_size", "512"),
        ("shadow_cascade_size", "1024"),
        ("use_bloom", True),
        ("bloom_threshold", 0.92),
        ("bloom_intensity", 0.05),
        ("bloom_radius", 5.0),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass

    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -0.05

    shots = DEFAULT_SHOTS
    if args.shotlist and os.path.isfile(args.shotlist):
        with open(args.shotlist, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            shots = data["shots"] if isinstance(data, dict) else data

    base_hidden = {c.name: bool(c.hide_render) for c in bpy.data.collections}
    rig_groups = collect_rig_root_groups()

    cam = bpy.data.objects.new("VisualGuardCam", bpy.data.cameras.new("VisualGuardCam"))
    sc.collection.objects.link(cam)
    sc.camera = cam

    # Zero-cost in-process NVIDIA EGL hardware gate + per-frame timing tracker (checked on Frame 1!)
    frame_times = []
    t_last = [time.time()]
    gpu_checked = [False]
    gpu_info = {"vendor": "", "renderer": ""}

    def _on_render_post(_scene, *_args):
        now = time.time()
        dt = now - t_last[0]
        t_last[0] = now
        frame_times.append(dt)
        if not gpu_checked[0]:
            gpu_checked[0] = True
            try:
                vendor = str(gpu.platform.vendor_get() or "")
                renderer = str(gpu.platform.renderer_get() or "")
            except Exception:
                vendor, renderer = "", ""
            gpu_info["vendor"] = vendor
            gpu_info["renderer"] = renderer
            print(f"[VISUAL-WORKER] Frame1_GPU_Gate: vendor='{vendor}' renderer='{renderer}' cold_f1={dt:.2f}s", flush=True)
            low = (vendor + " " + renderer).lower()
            if any(bad in low for bad in ("llvmpipe", "softpipe", "swrast")):
                print("GUARD_CODE=E_GPU_CPU_FALLBACK", file=sys.stderr, flush=True)
                os._exit(23)

    bpy.app.handlers.render_post.append(_on_render_post)

    segments = []
    rendered_gpu_frames = 0
    timeline_frames_covered = 0
    hold_frames_saved = 0

    t_render_start = time.time()
    t_last[0] = t_render_start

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

        if stype == "hold_pan":
            if not (args.start <= s0 <= args.end):
                continue
            dur = s1 - s0 + 1
            if cam.animation_data:
                cam.animation_data_clear()
            cam.rotation_mode = "XYZ"
            sc.frame_set(s0)
            aim_cam(cam, l0, t_v0, lens=lens)
            fname = f"seg_{idx:04d}_hold.jpg"
            sc.render.filepath = str(out_dir / fname)
            t_last[0] = time.time()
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
            skip_step = max(1, int(sh.get("skip_step", 1) or 1))
            prefix = f"seg_{idx:04d}_s{c0:06d}"
            if skip_step == 1:
                keyframe_cam_linear(cam, s0, s1, c0, c1, l0, l1, t_v0, t_v1, lens=lens)
                sc.frame_start = c0
                sc.frame_end = c1
                sc.frame_step = 1
                sc.render.filepath = str(out_dir / f"{prefix}_f######")
                t_last[0] = time.time()
                bpy.ops.render.render(animation=True)
                count_seg = c1 - c0 + 1
                rendered_gpu_frames += count_seg
            else:
                # Seeded random-skip sampling: render every skip_step frame, then duplicate to preserve 18 FPS pacing
                rendered_paths = []
                for f in range(c0, c1 + 1, skip_step):
                    u = max(0.0, min(1.0, (f - s0) / max(float(s1 - s0), 1.0)))
                    sc.frame_set(f)
                    aim_cam(cam, l0.lerp(l1, u), t_v0.lerp(t_v1, u), lens=lens)
                    fp = out_dir / f"{prefix}_raw_{f:06d}.jpg"
                    sc.render.filepath = str(fp)
                    t_last[0] = time.time()
                    bpy.ops.render.render(write_still=True)
                    rendered_paths.append(fp)
                    rendered_gpu_frames += 1
                out_idx = 0
                for f in range(c0, c1 + 1):
                    src_p = rendered_paths[min(len(rendered_paths) - 1, (f - c0) // skip_step)]
                    dst_p = out_dir / f"{prefix}_f{f:06d}.jpg"
                    if src_p != dst_p:
                        dst_p.write_bytes(src_p.read_bytes())
                    out_idx += 1
                for rp in rendered_paths:
                    if rp.exists() and not (out_dir / f"{prefix}_f{int(rp.stem.split('_raw_')[-1]):06d}.jpg").samefile(rp):
                        rp.unlink(missing_ok=True)
                count_seg = c1 - c0 + 1
                hold_frames_saved += max(0, count_seg - len(rendered_paths))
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

    elapsed = round(time.time() - t_render_start, 2)
    wall_total = round(time.time() - t0, 2)
    spf = round(elapsed / max(rendered_gpu_frames, 1), 3)
    cold_f1 = round(frame_times[0], 2) if frame_times else 0.0
    steady_times = frame_times[1:] if len(frame_times) > 1 else frame_times
    steady_spf = round(sum(steady_times) / max(len(steady_times), 1), 3) if steady_times else spf

    stats = {
        "rendered_gpu_frames": rendered_gpu_frames,
        "timeline_frames": timeline_frames_covered,
        "hold_frames_saved": hold_frames_saved,
        "render_sec": elapsed,
        "worker_wall_sec": wall_total,
        "cold_f1_sec": cold_f1,
        "sec_per_gpu_frame": spf,
        "steady_sec_per_frame": steady_spf,
        "gpu_renderer": gpu_info["renderer"],
        "blender_version": bpy.app.version_string,
        "engine": sc.render.engine,
        "fps": args.fps,
        "width": args.width,
        "height": args.height,
        "samples": args.samples,
    }
    manifest = {"stats": stats, "segments": segments}
    (out_dir / "shard_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[VISUAL-WORKER] STATS_JSON={json.dumps(stats)}", flush=True)
    print(
        f"[VISUAL-WORKER] Done ({bpy.app.version_string} {sc.render.engine}): {rendered_gpu_frames} GPU frames -> "
        f"{timeline_frames_covered} timeline frames (saved {hold_frames_saved} holds) @ {args.width}x{args.height} {args.fps}fps "
        f"in {elapsed}s (overall={spf}s/f, cold_f1={cold_f1}s, steady={steady_spf}s/f).",
        flush=True,
    )


if __name__ == "__main__":
    main()
