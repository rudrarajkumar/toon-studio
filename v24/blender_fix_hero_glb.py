import argparse
import json
import math
import sys
from pathlib import Path
import bmesh
import bpy
from mathutils import Vector

OUTLINE_LINEAR = (0.02416, 0.00750, 0.06848, 1.0)  # exact sRGB #2B164A in linear


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default="threejs_poc/character_rig.glb")
    ap.add_argument("--out-dir", default="/tmp/blender_out")
    ap.add_argument("--cluster-index", type=int, default=-1, help="Force specific X-cluster index (-1 = auto)")
    return ap.parse_args(argv)


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def get_mat_color_and_tex(mat):
    if not mat or not mat.use_nodes or not mat.node_tree:
        return None, False
    has_tex = any(n.type == "TEX_IMAGE" and n.image is not None for n in mat.node_tree.nodes)
    for n in mat.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            c = n.inputs["Base Color"].default_value
            return (float(c[0]), float(c[1]), float(c[2])), has_tex
        if n.type == "EMISSION":
            c = n.inputs["Color"].default_value
            return (float(c[0]), float(c[1]), float(c[2])), has_tex
    return None, has_tex


def is_dark_purple_outline_color(rgb):
    if not rgb:
        return False
    r, g, b = rgb
    # #2B164A in linear is ~(0.024, 0.0075, 0.068); allow tolerance for sRGB/gamma variants
    return (r < 0.09 and g < 0.045 and b < 0.22 and b > g * 1.9 and b > r * 1.35)


def signed_mesh_volume(bm):
    vol = 0.0
    for f in bm.faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        v0 = verts[0].co
        for i in range(1, len(verts) - 1):
            v1 = verts[i].co
            v2 = verts[i + 1].co
            vol += v0.dot(v1.cross(v2)) / 6.0
    return vol


def flip_mesh_inward(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    vol = signed_mesh_volume(bm)
    if vol >= 0.0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.normal_update()
    new_vol = signed_mesh_volume(bm)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return vol, new_vol


def make_gltf_outline_mat():
    mat = bpy.data.materials.new("Outline_Ink_2B164A")
    mat.use_nodes = True
    mat.use_backface_culling = True
    try:
        mat.use_backface_culling_shadow = True
    except Exception:
        pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = OUTLINE_LINEAR
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def upgrade_outline_mat_for_cycles(mat):
    """Makes Cycles honor inward-facing hull culling identically to glTF/EEVEE."""
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = OUTLINE_LINEAR
    em.inputs["Strength"].default_value = 1.0
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    nt.links.new(geom.outputs["Backfacing"], mix.inputs["Fac"])
    nt.links.new(em.outputs["Emission"], mix.inputs[1])      # Backfacing=0 -> far inward silhouette
    nt.links.new(trans.outputs["BSDF"], mix.inputs[2])       # Backfacing=1 -> near front side (invisible)
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


def clean_inner_material(mat):
    if not mat or not mat.use_nodes or not mat.node_tree:
        return
    mat.use_backface_culling = False
    for n in mat.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            if "Roughness" in n.inputs:
                n.inputs["Roughness"].default_value = 0.90
            if "Metallic" in n.inputs:
                n.inputs["Metallic"].default_value = 0.0
            if "Specular IOR Level" in n.inputs:
                n.inputs["Specular IOR Level"].default_value = 0.05
            elif "Specular" in n.inputs:
                n.inputs["Specular"].default_value = 0.05
            # Ensure image textures with alpha stay clean
            if "Alpha" in n.inputs and not n.inputs["Alpha"].is_linked:
                for lnk in mat.node_tree.links:
                    if lnk.to_node == n and lnk.to_socket.name == "Base Color" and lnk.from_node.type == "TEX_IMAGE":
                        img = lnk.from_node.image
                        if img and img.channels == 4:
                            mat.node_tree.links.new(lnk.from_node.outputs["Alpha"], n.inputs["Alpha"])


def cluster_meshes_by_x(meshes, gap=0.45):
    info = []
    for o in meshes:
        mn, mx = world_bbox(o)
        info.append((o, mn, mx, (mn + mx) * 0.5))
    info.sort(key=lambda t: t[3].x)
    clusters = []
    for item in info:
        if not clusters:
            clusters.append([item])
        else:
            prev_max_x = max(x[2].x for x in clusters[-1])
            if item[1].x - prev_max_x > gap:
                clusters.append([item])
            else:
                clusters[-1].append(item)
    return clusters


def look_at(obj, target):
    obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()


def main():
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=str(Path(args.glb).resolve()))
    bpy.context.view_layer.update()

    all_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    clusters = cluster_meshes_by_x(all_meshes, gap=0.45)

    cluster_summaries = []
    full_char_indices = []
    for idx, cl in enumerate(clusters):
        mn = Vector((min(t[1].x for t in cl), min(t[1].y for t in cl), min(t[1].z for t in cl)))
        mx = Vector((max(t[2].x for t in cl), max(t[2].y for t in cl), max(t[2].z for t in cl)))
        h = mx.z - mn.z
        names_sample = [t[0].name for t in cl[:6]]
        cluster_summaries.append({
            "index": idx,
            "mesh_count": len(cl),
            "height": round(h, 3),
            "center_x": round((mn.x + mx.x) * 0.5, 3),
            "sample_names": names_sample,
        })
        if len(cl) >= 20 and h >= 0.8:
            full_char_indices.append(idx)

    # Pick primary Hero cluster (middle full-height figure if 3 variants exist, or explicit index)
    if args.cluster_index >= 0 and args.cluster_index < len(clusters):
        pick_idx = args.cluster_index
    elif full_char_indices:
        # Prefer cluster with "neutral" or "hero" in names, else middle full character (closest to X=0)
        scored = []
        for idx in full_char_indices:
            blob = " ".join(t[0].name.lower() for t in clusters[idx])
            score = (10 if "neutral" in blob else 0) + (5 if "hero" in blob else 0)
            cx = abs(cluster_summaries[idx]["center_x"])
            scored.append((score, -cx, idx))
        scored.sort(reverse=True)
        pick_idx = scored[0][2]
    else:
        pick_idx = 0

    keep_meshes = {t[0] for t in clusters[pick_idx]}

    # Bake world transforms cleanly onto kept meshes & delete everything else
    for obj in list(bpy.data.objects):
        if obj.type == "MESH" and obj in keep_meshes:
            mw = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = mw
            # Make mesh data single-user so flipping normals never mutates shared data
            if obj.data.users > 1:
                obj.data = obj.data.copy()
        else:
            bpy.data.objects.remove(obj, do_unlink=True)

    bpy.context.view_layer.update()
    hero_meshes = [o for o in bpy.data.objects if o.type == "MESH"]

    # Center Hero cleanly at X=0, Y=0, feet at Z=0
    bboxes = {o: world_bbox(o) for o in hero_meshes}
    mn = Vector((min(b[0].x for b in bboxes.values()), min(b[0].y for b in bboxes.values()), min(b[0].z for b in bboxes.values())))
    mx = Vector((max(b[1].x for b in bboxes.values()), max(b[1].y for b in bboxes.values()), max(b[1].z for b in bboxes.values())))
    offset = Vector(((mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5, mn.z))
    for o in hero_meshes:
        o.location -= offset
    bpy.context.view_layer.update()
    bboxes = {o: world_bbox(o) for o in hero_meshes}

    # Check if Hero faces +Y instead of -Y (Blender front = -Y => glTF +Z) using red pin / eyes offset
    front_votes = []
    for o in hero_meshes:
        mat = o.active_material
        rgb, _ = get_mat_color_and_tex(mat)
        c = (bboxes[o][0] + bboxes[o][1]) * 0.5
        sz = bboxes[o][1] - bboxes[o][0]
        # Small red chest pin or tiny white eye highlights sit on the front side of the body/head
        if rgb and ((rgb[0] > 0.35 and rgb[1] < 0.12 and rgb[2] < 0.12 and max(sz) < 0.12) or
                    (rgb[0] > 0.8 and rgb[1] > 0.8 and rgb[2] > 0.8 and c.z > (mx.z - mn.z) * 0.65 and max(sz) < 0.08)):
            front_votes.append(c.y)
    rotated_180 = False
    if front_votes and (sum(front_votes) / len(front_votes)) > 0.02:
        # Rotate 180 deg around Z so Hero faces -Y (standard Blender front & glTF +Z front)
        for o in hero_meshes:
            o.location.x = -o.location.x
            o.location.y = -o.location.y
            o.rotation_mode = "XYZ"
            o.rotation_euler.z += math.pi
        rotated_180 = True
        bpy.context.view_layer.update()
        bboxes = {o: world_bbox(o) for o in hero_meshes}

    # Precompute volumes & centers for geometric outline hull detection
    meta = []
    for o in hero_meshes:
        b0, b1 = bboxes[o]
        sz = b1 - b0
        vol_bb = max(sz.x, 1e-4) * max(sz.y, 1e-4) * max(sz.z, 1e-4)
        c = (b0 + b1) * 0.5
        mat = o.active_material
        rgb, has_tex = get_mat_color_and_tex(mat)
        meta.append({
            "obj": o, "b0": b0, "b1": b1, "sz": sz, "c": c,
            "vol": vol_bb, "rgb": rgb, "has_tex": has_tex,
            "name": o.name, "mat_name": mat.name if mat else "",
        })

    outline_mat = make_gltf_outline_mat()
    outline_meshes = []
    inner_meshes = []

    for m in meta:
        low = f"{m['name']} {m['mat_name']}".lower()
        by_name = any(k in low for k in ("outline", "ink", "hull", "silhouette"))
        by_color_and_wrap = False
        if (not m["has_tex"]) and is_dark_purple_outline_color(m["rgb"]):
            # Check if this dark-purple mesh encloses any smaller mesh (true hull)
            for other in meta:
                if other["obj"] == m["obj"]:
                    continue
                if other["vol"] < m["vol"] * 0.99:
                    # Does m's bbox contain other's bbox (with small 2cm tolerance)?
                    tol = 0.025
                    if (m["b0"].x - tol <= other["b0"].x and m["b1"].x + tol >= other["b1"].x and
                        m["b0"].y - tol <= other["b0"].y and m["b1"].y + tol >= other["b1"].y and
                        m["b0"].z - tol <= other["b0"].z and m["b1"].z + tol >= other["b1"].z):
                        by_color_and_wrap = True
                        break
        if by_name or by_color_and_wrap:
            outline_meshes.append(m)
        else:
            inner_meshes.append(m)

    # Fix every detected outline hull: flip normals strictly INWARD + assign single-sided #2B164A ink mat
    flipped_log = []
    for m in outline_meshes:
        o = m["obj"]
        v_before, v_after = flip_mesh_inward(o)
        o.data.materials.clear()
        o.data.materials.append(outline_mat)
        flipped_log.append({"name": o.name, "vol_before": round(v_before, 6), "vol_after": round(v_after, 6)})

    # Clean inner toon materials (preserve textures & vibrant colors, kill glossy plastic)
    seen_mats = set()
    inner_colors_sample = []
    for m in inner_meshes:
        o = m["obj"]
        for mat in o.data.materials:
            if mat and mat.name not in seen_mats:
                seen_mats.add(mat.name)
                clean_inner_material(mat)
                rgb, has_tex = get_mat_color_and_tex(mat)
                inner_colors_sample.append({
                    "mat": mat.name, "has_tex": has_tex,
                    "rgb": [round(x, 3) for x in rgb] if rgb else None,
                })

    # Parent all hero meshes cleanly under a single Hero_Main_V1 root Empty
    root = bpy.data.objects.new("Hero_Main_V1", None)
    scene.collection.objects.link(root)
    for o in hero_meshes:
        o.parent = root

    bpy.context.view_layer.update()

    # =========================================================================
    # 1. EXPORT CLEAN 3D-VIEWER-READY .GLB (BEFORE Cycles-only shader tweak!)
    # =========================================================================
    glb_out = out_dir / "hero_main_v1_fixed.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(glb_out),
        export_format="GLB",
        export_materials="EXPORT",
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
    )

    # =========================================================================
    # 2. RENDER CYCLES CPU QA PREVIEW (Front + Soft Studio Lighting)
    # =========================================================================
    upgrade_outline_mat_for_cycles(outline_mat)

    world = bpy.data.worlds.new("HeroQAWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.80, 0.78, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    h_total = max(b[1].z for b in bboxes.values())
    target = Vector((0.0, 0.0, h_total * 0.52))

    # Flat bright studio sun (matches warm top-left lighting in reference image)
    sun_d = bpy.data.lights.new("KeySun", type="SUN")
    sun_d.energy = 2.6
    sun_d.angle = math.radians(6.0)
    sun_o = bpy.data.objects.new("KeySun", sun_d)
    scene.collection.objects.link(sun_o)
    sun_o.location = Vector((-2.2, -2.8, 3.4))
    look_at(sun_o, target)

    fill_d = bpy.data.lights.new("FillSun", type="SUN")
    fill_d.energy = 1.1
    fill_d.angle = math.radians(35.0)
    fill_o = bpy.data.objects.new("FillSun", fill_d)
    scene.collection.objects.link(fill_o)
    fill_o.location = Vector((2.5, -2.0, 1.4))
    look_at(fill_o, target)

    cam_d = bpy.data.cameras.new("FrontCam")
    cam_d.lens = 55.0
    cam_o = bpy.data.objects.new("FrontCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o
    cam_o.location = Vector((0.0, -h_total * 2.15, h_total * 0.54))
    look_at(cam_o, target)

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.cycles.transparent_max_bounces = 16
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"

    qa_png = out_dir / "hero_fixed_qa.png"
    scene.render.filepath = str(qa_png)
    bpy.ops.render.render(write_still=True)

    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
    blend_out = out_dir / "hero_main_v1_fixed.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_out))

    report = {
        "source_glb": args.glb,
        "clusters_found": cluster_summaries,
        "selected_cluster": pick_idx,
        "rotated_180_to_front": rotated_180,
        "hero_height_m": round(h_total, 3),
        "total_hero_meshes": len(hero_meshes),
        "outline_shells_fixed": len(outline_meshes),
        "inner_meshes_preserved": len(inner_meshes),
        "inner_materials_sample": inner_colors_sample[:14],
        "fixed_glb_bytes": glb_out.stat().st_size if glb_out.is_file() else 0,
        "qa_png_bytes": qa_png.stat().st_size if qa_png.is_file() else 0,
    }
    (out_dir / "hero_fix_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("[HERO-FIX] DONE:", json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
