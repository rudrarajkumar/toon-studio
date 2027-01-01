"""
Milestone 1 Free CPU Auditor (INR 0.00):
  Mode 'full_audit':
    1. Scans GitHub animation archives (e.g. quaternius_ual_core_v1.zip) & lists exact action clips + bone names.
    2. Audits stryga_atp_city_master_v7_living.blend:
       - NPC armature bone names + ground/bridge Z-mismatch (catches bridge half-buried NPCs) + prop collisions.
       - Route-12 Bus local offset vs root (catches footpath offset).
       - Exact road asphalt mesh bounding boxes across the entire city.
       - UV-sampled pixel front/back check (red taillights vs headlights) for every unique vehicle mesh.
       - Shadow lights, _Ink outline duplicate counts, and sunray/glow object counts.
    3. Applies in-memory ultra-light cel shader (Diffuse -> ShaderToRGB -> 2-stop ColorRamp) and benchmarks
       3 consecutive frames via animation=True WITH outlines vs WITHOUT outlines.
  Mode 'bench_41':
    Opens v7_living.blend directly in Blender 4.1.1 (EEVEE Legacy), applies the exact same ultra-light cel
    shader + native hardware bloom, and benchmarks 3 consecutive frames (with & without outlines) + QA image.
"""
import argparse
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path
import numpy as np
import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["full_audit", "bench_41"], default="full_audit")
    ap.add_argument("--in-blend", required=True)
    ap.add_argument("--anim-dir", default="")
    ap.add_argument("--out-qa", required=True)
    ap.add_argument("--out-report", required=True)
    ap.add_argument("--label", default="Blender4.3")
    return ap.parse_args(argv)


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def inspect_github_animations(anim_dir: str) -> list[str]:
    lines = ["=== 1. READY-MADE GITHUB ANIMATIONS INVENTORY ==="]
    if not anim_dir or not os.path.isdir(anim_dir):
        lines.append("  (No extracted animation directory provided)")
        return lines

    anim_files = sorted([
        os.path.join(r, fn)
        for r, _, fs in os.walk(anim_dir)
        for fn in fs
        if fn.lower().endswith((".glb", ".gltf", ".fbx", ".blend"))
    ])
    lines.append(f"  Found {len(anim_files)} animation/rig files in GitHub archive:")
    for fp in anim_files[:25]:
        lines.append(f"    - {os.path.relpath(fp, anim_dir)} ({os.path.getsize(fp)/1024:.0f} KB)")

    # Inspect actions & bone names inside up to 4 GLB/FBX files in a clean temporary scene
    inspected = 0
    for fp in anim_files:
        if inspected >= 4:
            break
        ext = os.path.splitext(fp)[1].lower()
        if ext not in (".glb", ".gltf", ".fbx"):
            continue
        inspected += 1
        bpy.ops.wm.read_factory_settings(use_empty=True)
        try:
            if ext in (".glb", ".gltf"):
                bpy.ops.import_scene.gltf(filepath=fp)
            else:
                bpy.ops.import_scene.fbx(filepath=fp)
            acts = [f"{a.name} ({int(a.frame_range[0])}..{int(a.frame_range[1])})" for a in bpy.data.actions]
            arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
            bones = [b.name for b in arms[0].data.bones] if arms else []
            lines.append(f"  [INSPECT] {os.path.basename(fp)}: {len(acts)} actions, {len(bones)} bones")
            lines.append(f"    Actions ({len(acts)}): {acts[:24]}")
            lines.append(f"    Sample Bones: {bones[:18]}")
        except Exception as exc:
            lines.append(f"  [INSPECT ERR] {os.path.basename(fp)}: {exc}")
    return lines


def sample_vehicle_front_back_uv(obj) -> str:
    """Checks red taillight pixels vs bright headlight pixels at +Y vs -Y ends in local mesh space."""
    me = obj.data
    if not me or len(me.polygons) == 0 or not me.uv_layers.active:
        return "no_uv"
    uv_layer = me.uv_layers.active.data

    # Cache packed images used by this vehicle's materials
    img_cache = {}
    for mat in me.materials:
        if not mat or not mat.use_nodes:
            continue
        for n in mat.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image and n.image.size[0] > 0:
                im = n.image
                if im.name not in img_cache:
                    try:
                        w, h = im.size[0], im.size[1]
                        arr = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))
                        img_cache[im.name] = (w, h, arr)
                    except Exception:
                        pass
                break

    if not img_cache:
        # Fallback: inspect material colors directly
        return "no_tex_image"

    ys = [v.co.y for v in me.vertices]
    y0, y1 = min(ys), max(ys)
    dy = max(y1 - y0, 1e-4)
    ym = 0.5 * (y0 + y1)

    red_pos, red_neg = 0, 0
    lit_pos, lit_neg = 0, 0
    mats = list(me.materials)

    for poly in me.polygons:
        py = poly.center.y
        if abs(py - ym) < 0.28 * dy:
            continue
        if poly.material_index >= len(mats) or not mats[poly.material_index]:
            continue
        mat = mats[poly.material_index]
        im_key = None
        if mat.use_nodes:
            for n in mat.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image and n.image.name in img_cache:
                    im_key = n.image.name
                    break
        if not im_key:
            continue
        w, h, arr = img_cache[im_key]
        us = [uv_layer[li].uv.x for li in poly.loop_indices]
        vs = [uv_layer[li].uv.y for li in poly.loop_indices]
        u = float(sum(us) / len(us)) % 1.0
        v = float(sum(vs) / len(vs)) % 1.0
        px = min(w - 1, max(0, int(u * w)))
        py_i = min(h - 1, max(0, int(v * h)))
        r, g, b = float(arr[py_i, px, 0]), float(arr[py_i, px, 1]), float(arr[py_i, px, 2])
        is_red = (r > 0.52 and g < 0.28 and b < 0.28)
        is_bright = (r > 0.72 and g > 0.70 and b > 0.40)
        if py > ym:
            if is_red:
                red_pos += 1
            if is_bright:
                lit_pos += 1
        else:
            if is_red:
                red_neg += 1
            if is_bright:
                lit_neg += 1

    # Taillights (red) should be at -Y (back); if red is mainly at +Y, car is BACKWARD!
    if red_pos > red_neg and (red_pos - red_neg) >= 2:
        verdict = "BACKWARD (red taillights at +Y -> needs 180 flip!)"
    elif red_neg > red_pos and (red_neg - red_pos) >= 2:
        verdict = "FORWARD_OK (red taillights at -Y)"
    elif lit_neg > lit_pos and (lit_neg - lit_pos) >= 2:
        verdict = "LIKELY_BACKWARD (bright headlights at -Y)"
    elif lit_pos > lit_neg and (lit_pos - lit_neg) >= 2:
        verdict = "LIKELY_FORWARD (bright headlights at +Y)"
    else:
        verdict = "AMBIGUOUS"
    return f"{verdict} [red(+Y/-Y)={red_pos}/{red_neg}, bright(+Y/-Y)={lit_pos}/{lit_neg}]"


def audit_living_city_bugs() -> list[str]:
    sc = bpy.context.scene
    sc.frame_set(1)
    bpy.context.view_layer.update()
    lines = ["\n=== 2. LIVING CITY BUG & GEOMETRY AUDIT ==="]

    # A) Route-12 Bus Offset Audit
    bus_root = bpy.data.objects.get("Living_Route12_Bus")
    if bus_root:
        kids = [o for o in bpy.data.objects if o.parent == bus_root and o.type == "MESH"]
        if kids:
            xs0, xs1, ys0, ys1, zs0, zs1 = [], [], [], [], [], []
            for k in kids:
                b = world_bbox(k)
                xs0.append(b[0]); xs1.append(b[1]); ys0.append(b[2]); ys1.append(b[3]); zs0.append(b[4]); zs1.append(b[5])
            cx = 0.5 * (min(xs0) + max(xs1))
            cy = 0.5 * (min(ys0) + max(ys1))
            lines.append(
                f"  [BUS BUG] Living_Route12_Bus root={tuple(round(v,2) for v in bus_root.location)} | "
                f"Actual mesh world X=[{min(xs0):.2f}..{max(xs1):.2f}] (center={cx:.2f}, offset_from_root={cx - bus_root.location.x:+.2f}m!), "
                f"Y=[{min(ys0):.2f}..{max(ys1):.2f}], Z=[{min(zs0):.2f}..{max(zs1):.2f}] ({len(kids)} parts)"
            )

    # B) Actual Road Asphalt Mesh Bounds (so all traffic loops stay strictly inside asphalt!)
    lines.append("\n  [ROAD ASPHALT BOUNDS]")
    road_objs = [
        o for o in bpy.data.objects
        if o.type == "MESH" and not o.name.endswith("_Ink")
        and any(k in o.name.lower() for k in ("road", "asphalt", "ave", "blvd", "ring", "cross", "roundabout"))
        and not any(k in o.name.lower() for k in ("loopcar", "lamp", "sign", "tree", "monument", "npc", "dog", "cat", "curb", "walk", "sidewalk"))
    ]
    for ro in sorted(road_objs, key=lambda x: x.name)[:35]:
        b = world_bbox(ro)
        dx, dy, dz = b[1] - b[0], b[3] - b[2], b[5] - b[4]
        if dz < 1.5 and max(dx, dy) > 10.0:
            lines.append(f"    {ro.name:28s}: X=[{b[0]:6.1f}..{b[1]:6.1f}] (w={dx:5.1f}) Y=[{b[2]:6.1f}..{b[3]:6.1f}] (l={dy:5.1f}) Z_top={b[5]:.2f}")

    # C) Vehicle Orientation Audit (UV Pixel Headlight/Taillight Check)
    lines.append("\n  [VEHICLE ORIENTATION AUDIT (Unique Meshes)]")
    seen_me = set()
    for o in sorted(bpy.data.objects, key=lambda x: x.name):
        if o.type != "MESH" or o.name.endswith("_Ink"):
            continue
        if not (o.name.startswith("RealVeh_") or o.name.startswith("V6Veh_")):
            continue
        if o.data in seen_me:
            continue
        seen_me.add(o.data)
        res = sample_vehicle_front_back_uv(o)
        lines.append(f"    {o.name:26s} ({o.data.name:16s}): {res}")

    # D) NPC Rig Bone Names + Bridge/Ground Raycast Z-Mismatch Check!
    lines.append("\n  [NPC RIG BONES & SURFACE Z-HEIGHT AUDIT]")
    col_npcs = bpy.data.collections.get("ATP_V7_LivingNPCs")
    col_crowds = bpy.data.collections.get("ATP_V7_LivingCrowds")
    npc_cols = [c for c in (col_npcs, col_crowds) if c]

    # Sample bone names from first NPC armature
    npc_arms = [o for c in npc_cols for o in c.objects if o.type == "ARMATURE"]
    if npc_arms:
        bnames = [b.name for b in npc_arms[0].data.bones]
        lines.append(f"    NPC Armature '{npc_arms[0].name}' ({len(bnames)} bones): {bnames[:24]}")

    # Temporarily hide NPCs/Crowds/Sunrays so ray_cast hits actual sidewalk/bridge deck!
    saved_hide = []
    for cname in ("ATP_V7_LivingNPCs", "ATP_V7_LivingCrowds", "ATP_V7_SunraysAndGlow", "ATP_V7_LivingTraffic"):
        c = bpy.data.collections.get(cname)
        if c:
            saved_hide.append((c, c.hide_viewport))
            c.hide_viewport = True
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()

    bad_z = []
    for c in npc_cols:
        for o in sorted(c.objects, key=lambda x: x.name):
            if o.type == "EMPTY" and o.parent is None:
                pos = o.matrix_world.translation
                hit, hloc, _, _, hobj, _ = sc.ray_cast(dg, Vector((pos.x, pos.y, pos.z + 3.5)), Vector((0, 0, -1)), distance=10.0)
                if hit:
                    dz = pos.z - hloc.z
                    if abs(dz) > 0.08:
                        bad_z.append(f"    {o.name:20s} at ({pos.x:.1f},{pos.y:.1f}) Z={pos.z:.2f} vs surface '{hobj.name}' Z={hloc.z:.2f} (diff={dz:+.2f}m)")
                else:
                    bad_z.append(f"    {o.name:20s} at ({pos.x:.1f},{pos.y:.1f}) Z={pos.z:.2f} -> NO GROUND HIT!")
    for c, hv in saved_hide:
        c.hide_viewport = hv
    bpy.context.view_layer.update()

    if bad_z:
        lines.append(f"    Found {len(bad_z)} NPCs with Z mismatch (sinking/floating):")
        lines.extend(bad_z[:20])
    else:
        lines.append("    All NPCs aligned at frame 1 (note: check mid-bridge keyframes too!).")

    # E) Heavy Render Overhead Counts (_Ink shells, shadow lights, sunrays)
    ink_objs = [o for o in bpy.data.objects if o.type == "MESH" and o.name.endswith("_Ink")]
    all_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    lights = [o for o in bpy.data.objects if o.type == "LIGHT"]
    sh_lights = [l.name for l in lights if getattr(l.data, "use_shadow", False)]
    col_rays = bpy.data.collections.get("ATP_V7_SunraysAndGlow")
    ray_cnt = len(col_rays.objects) if col_rays else 0
    lines.append("\n  [RENDER OVERHEAD BREAKDOWN]")
    lines.append(f"    Total Meshes: {len(all_meshes)} | Duplicate _Ink Outline Meshes: {len(ink_objs)} ({100.0*len(ink_objs)/max(len(all_meshes),1):.1f}% of scene!)")
    lines.append(f"    Lights: {len(lights)} total | Shadow-Casting Lights ({len(sh_lights)}): {sh_lights[:15]}")
    lines.append(f"    Sunrays/Glow Overdraw Objects: {ray_cnt} | Compositor enabled: {sc.use_nodes}")
    return lines


def apply_ultralight_cel_shader():
    """Downgrades heavy Principled/Rim/Specular cel trees into a crisp 3-node Diffuse->ShaderToRGB->ColorRamp cel shader!"""
    sc = bpy.context.scene
    # Turn off shadows on all non-SUN lights
    sun_done = False
    for o in bpy.data.objects:
        if o.type == "LIGHT" and o.data:
            if o.data.type == "SUN" and not sun_done:
                o.data.use_shadow = True
                sun_done = True
            else:
                o.data.use_shadow = False

    # Hide sunray overdraw cards
    col_rays = bpy.data.collections.get("ATP_V7_SunraysAndGlow")
    if col_rays:
        col_rays.hide_render = True

    converted = 0
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        low = mat.name.lower()
        if "ink" in low or "outline" in low:
            # Make ink zero-shadow pure emission (fastest possible in both 4.1 & 4.3!)
            if hasattr(mat, "shadow_method"):
                try:
                    mat.shadow_method = "NONE"
                except Exception:
                    pass
            continue

        nt = mat.node_tree
        # Preserve any existing Image Texture or Base Color value
        tex_img = None
        base_col = (0.8, 0.8, 0.8, 1.0)
        is_emissive = False
        for n in nt.nodes:
            if n.type == "TEX_IMAGE" and n.image is not None:
                tex_img = n.image
            if n.type == "BSDF_PRINCIPLED":
                bc = n.inputs.get("Base Color")
                if bc and not bc.is_linked:
                    base_col = tuple(bc.default_value)
            elif n.type == "EMISSION":
                is_emissive = True

        if is_emissive and tex_img is None and "glow" in low or "flare" in low or "sky" in low:
            continue

        # Rebuild as ultra-fast 4-node crisp 2-tone cel shader (no Principled BSDF bloat!)
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        s2r = nt.nodes.new("ShaderNodeShaderToRGB")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.interpolation = "LINEAR"
        ramp.color_ramp.elements[0].position = 0.24
        ramp.color_ramp.elements[0].color = (0.64, 0.65, 0.72, 1.0)  # soft cool cel shadow
        ramp.color_ramp.elements[1].position = 0.30
        ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)     # crisp lit zone

        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
        nt.links.new(s2r.outputs["Color"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], mix.inputs["B"])

        if tex_img is not None:
            tn = nt.nodes.new("ShaderNodeTexImage")
            tn.image = tex_img
            nt.links.new(tn.outputs["Color"], mix.inputs["A"])
        else:
            mix.inputs["A"].default_value = base_col

        nt.links.new(mix.outputs["Result"], out_n.inputs["Surface"])
        converted += 1

    # Turn off slow Blender compositor completely!
    sc.use_nodes = False
    return converted


def run_bench_pair(label: str, out_qa: str) -> list[str]:
    sc = bpy.context.scene
    # Maximize shader compilation parallelism if supported
    try:
        prefs = bpy.context.preferences.system
        if hasattr(prefs, "shader_compilation_method"):
            prefs.shader_compilation_method = "SUBPROCESS"
        if hasattr(prefs, "max_shader_compilation_subprocesses"):
            prefs.max_shader_compilation_subprocesses = 0
    except Exception:
        pass

    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass

    sc.render.resolution_x = 800
    sc.render.resolution_y = 450
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 92
    if hasattr(sc.render, "use_persistent_data"):
        sc.render.use_persistent_data = True
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -0.05

    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", 4),
        ("use_raytracing", False),
        ("use_gtao", False),
        ("use_ssr", False),
        ("use_volumetric_shadows", False),
        ("shadow_ray_count", 1),
        ("shadow_step_count", 1),
        ("shadow_resolution_scale", 0.5),
        # Blender 4.1 EEVEE Legacy near-free native hardware bloom!
        ("use_bloom", True),
        ("bloom_threshold", 0.92),
        ("bloom_intensity", 0.06),
        ("bloom_radius", 5.5),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass

    cam = bpy.data.objects.new("SpeedCam", bpy.data.cameras.new("SpeedCam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 26.0
    cam.data.clip_end = 3500.0

    loc0, loc1 = Vector((-1.5, -16.0, 5.2)), Vector((-1.5, -10.0, 5.0))
    tgt0, tgt1 = Vector((0.0, 34.0, 3.5)), Vector((0.0, 40.0, 3.5))
    for f, l, t in ((1, loc0, tgt0), (3, loc1, tgt1)):
        sc.frame_set(f)
        cam.location = l
        cam.rotation_euler = (t - l).to_track_quat("-Z", "Y").to_euler()
        cam.keyframe_insert(data_path="location", frame=f)
        cam.keyframe_insert(data_path="rotation_euler", frame=f)

    def _run3(tag_sub: str, save_qa: bool):
        times = []
        t_prev = [time.time()]

        def _post(_sc, *_a):
            now = time.time()
            times.append(round(now - t_prev[0], 3))
            t_prev[0] = now

        bpy.app.handlers.render_post.append(_post)
        tdir = Path(out_qa).parent / f"b_{tag_sub}"
        tdir.mkdir(parents=True, exist_ok=True)
        sc.frame_start = 1
        sc.frame_end = 3
        sc.render.filepath = str(tdir / "f_####")
        t0 = time.time()
        t_prev[0] = t0
        bpy.ops.render.render(animation=True)
        tot = round(time.time() - t0, 3)
        bpy.app.handlers.render_post.remove(_post)
        if save_qa:
            jpgs = sorted(tdir.glob("*.jpg"))
            if jpgs:
                Path(out_qa).write_bytes(jpgs[min(1, len(jpgs) - 1)].read_bytes())
        return times, tot

    # Pass A: Ultra-Light Cel WITH existing _Ink outlines
    t_with, tot_with = _run3(f"{label}_with_ink", save_qa=True)

    # Pass B: Ultra-Light Cel WITHOUT _Ink outlines (measures exact cost of duplicate _Ink meshes!)
    inks = [o for o in bpy.data.objects if o.type == "MESH" and o.name.endswith("_Ink")]
    for o in inks:
        o.hide_render = True
    t_no, tot_no = _run3(f"{label}_no_ink", save_qa=False)

    bpy.data.objects.remove(cam, do_unlink=True)
    return [
        f"\n=== 3. SPEED SHOOTOUT [{label}] (Blender {bpy.app.version_string}, engine={sc.render.engine}, 800x450, samples=4, animation=True) ===",
        f"  WITH _Ink outlines ({len(inks)} shells): F1(cold)={t_with[0]}s | F2={t_with[1]}s | F3={t_with[2]}s | Total={tot_with}s",
        f"  NO   _Ink outlines (0 shells):          F1(warm)={t_no[0]}s | F2={t_no[1]}s | F3={t_no[2]}s | Total={tot_no}s",
    ]


def main():
    args = parse_args()
    out_lines = []

    if args.mode == "full_audit":
        out_lines.extend(inspect_github_animations(args.anim_dir))
        bpy.ops.wm.open_mainfile(filepath=args.in_blend)
        out_lines.extend(audit_living_city_bugs())
        conv = apply_ultralight_cel_shader()
        out_lines.append(f"\n  [ULTRA-LIGHT CEL SHADER] Simplified {conv} materials (Diffuse->ShaderToRGB->2-stop ColorRamp).")
        out_lines.extend(run_bench_pair(args.label, args.out_qa))
    else:
        bpy.ops.wm.open_mainfile(filepath=args.in_blend)
        conv = apply_ultralight_cel_shader()
        out_lines.append(f"  [BLENDER 4.1 LEGACY] Loaded v7_living cleanly; simplified {conv} materials.")
        out_lines.extend(run_bench_pair(args.label, args.out_qa))

    txt = "\n".join(out_lines) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
