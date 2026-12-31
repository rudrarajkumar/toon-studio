import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

OUTLINE_LINEAR = (0.02416, 0.00750, 0.06848, 1.0)  # sRGB #2B164A in linear

SOURCE_GLBS = [
    "threejs_poc/character_rig.glb",
    "threejs_poc/character_factory.glb",
    "threejs_poc/lie60/lie60_driver.glb",
    "threejs_poc/anim_clips.glb",
    "threejs_poc/outfit_engine_v2.glb",
    "threejs_poc/hair_and_props_v2.glb",
]


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="/tmp/blender_out")
    return ap.parse_args(argv)


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def analyze_image(img):
    """Returns (has_real_transparency, min_alpha, median_rgb, width, height)."""
    if not img or img.size[0] == 0 or img.size[1] == 0:
        return False, 1.0, (0.8, 0.8, 0.8), 0, 0
    w, h = int(img.size[0]), int(img.size[1])
    ch = int(img.channels)
    px = np.array(img.pixels[:], dtype=np.float32)
    if px.size == 0:
        return False, 1.0, (0.8, 0.8, 0.8), w, h
    px = px.reshape((-1, ch))
    if ch >= 4:
        alpha = px[:, 3]
        min_a = float(alpha.min())
        has_trans = bool(min_a < 0.96 and float((alpha < 0.5).mean()) > 0.005)
        opaque_rgb = px[alpha > 0.5, :3]
        if opaque_rgb.size == 0:
            opaque_rgb = px[:, :3]
    else:
        min_a = 1.0
        has_trans = False
        opaque_rgb = px[:, :3]
    med = np.median(opaque_rgb, axis=0)
    return has_trans, min_a, (float(med[0]), float(med[1]), float(med[2])), w, h


def get_mat_info(mat, img_cache):
    if not mat or not mat.use_nodes or not mat.node_tree:
        return {"rgb": None, "has_tex": False, "has_trans": False, "img_w": 0, "img_h": 0, "img_rgb": None, "img": None}
    img = None
    for n in mat.node_tree.nodes:
        if n.type == "TEX_IMAGE" and n.image is not None:
            img = n.image
            break
    has_trans, img_rgb, iw, ih = False, None, 0, 0
    if img is not None:
        if img.name not in img_cache:
            img_cache[img.name] = analyze_image(img)
        has_trans, _, img_rgb, iw, ih = img_cache[img.name]
    rgb = None
    for n in mat.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            c = n.inputs["Base Color"].default_value
            rgb = (float(c[0]), float(c[1]), float(c[2]))
            break
        if n.type in ("EMISSION", "BACKGROUND"):
            c = n.inputs["Color"].default_value
            rgb = (float(c[0]), float(c[1]), float(c[2]))
            break
    return {
        "rgb": rgb, "has_tex": img is not None, "has_trans": has_trans,
        "img_w": iw, "img_h": ih, "img_rgb": img_rgb, "img": img,
    }


def is_dark_purple_outline_color(rgb):
    if not rgb:
        return False
    r, g, b = rgb
    return (r < 0.10 and g < 0.05 and b < 0.24 and b > g * 1.8 and b > r * 1.3)


def signed_mesh_volume(bm):
    vol = 0.0
    for f in bm.faces:
        vs = f.verts
        if len(vs) < 3:
            continue
        v0 = vs[0].co
        for i in range(1, len(vs) - 1):
            vol += v0.dot(vs[i].co.cross(vs[i + 1].co)) / 6.0
    return vol


def flip_mesh_inward(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if signed_mesh_volume(bm) >= 0.0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def ensure_outward_patch_normals(obj, ref_center_world):
    """Ensures an open curved decal patch (face / chest art) has normals facing AWAY from ref_center_world."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.normal_update()
    mw = obj.matrix_world
    rot = mw.to_3x3()
    dots = []
    for f in bm.faces:
        fc = mw @ f.calc_center_median()
        fn = (rot @ f.normal).normalized()
        out_dir = (fc - ref_center_world).normalized()
        dots.append(fn.dot(out_dir))
    if dots and (sum(dots) / len(dots)) < 0.0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.normal_update()
        bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def make_gltf_unlit_outline_mat():
    """Exports as true KHR_materials_unlit + baseColorFactor #2B164A + doubleSided=false."""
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
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = OUTLINE_LINEAR
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return mat


def upgrade_outline_mat_for_cycles(mat):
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
    nt.links.new(em.outputs["Emission"], mix.inputs[1])
    nt.links.new(trans.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


def fix_material_for_mesh(obj, mat, minfo, is_decal=False):
    if not mat or not mat.use_nodes or not mat.node_tree:
        return False
    nt = mat.node_tree
    has_uv = len(obj.data.uv_layers) > 0

    if is_decal:
        # True transparent decal (face overlay / outfit front art): single-sided outward, crisp unlit alpha!
        mat.use_backface_culling = True
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
        return False

    # Opaque body/clothing mesh: NEVER allow alphaMode=BLEND or broken texCoord=-1!
    fixed_opaque = False
    mat.use_backface_culling = False
    try:
        mat.surface_render_method = "SOLID"
    except Exception:
        pass

    # If the mesh has NO UV map, unlink any TEX_IMAGE (fixes texCoord=-1) and bake its sampled RGB color
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf:
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.90
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.05
        elif "Specular" in bsdf.inputs:
            bsdf.inputs["Specular"].default_value = 0.05

        # Remove false Alpha link on opaque textures!
        if "Alpha" in bsdf.inputs:
            for lnk in list(bsdf.inputs["Alpha"].links):
                nt.links.remove(lnk)
                fixed_opaque = True
            bsdf.inputs["Alpha"].default_value = 1.0

        # Fix UV-less mesh with texture (texCoord=-1)
        if not has_uv and bsdf.inputs["Base Color"].is_linked:
            for lnk in list(bsdf.inputs["Base Color"].links):
                nt.links.remove(lnk)
            if minfo["img_rgb"]:
                r, g, b = minfo["img_rgb"]
                bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)
            fixed_opaque = True
    else:
        # Remove Transparent mix on opaque unlit materials if mistakenly present
        mix = next((n for n in nt.nodes if n.type == "MIX_SHADER"), None)
        trans = next((n for n in nt.nodes if n.type == "BSDF_TRANSPARENT"), None)
        if mix and trans:
            out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
            other_in = None
            for idx in (1, 2):
                if mix.inputs[idx].is_linked and mix.inputs[idx].links[0].from_node != trans:
                    other_in = mix.inputs[idx].links[0].from_socket
            if out and other_in:
                nt.links.new(other_in, out.inputs["Surface"])
                fixed_opaque = True
    return fixed_opaque


def cluster_3d_components(meshes, margin=0.045):
    """3D bounding-box connected components (Union-Find) — works for rows, grids & staged scenes."""
    items = []
    for o in meshes:
        mn, mx = world_bbox(o)
        sz = mx - mn
        # Skip huge stage/building/road/sky meshes
        if max(sz.x, sz.y, sz.z) > 2.65:
            continue
        items.append((o, mn, mx))

    n = len(items)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i in range(n):
        _, a0, a1 = items[i]
        ax0, ay0, az0 = a0.x - margin, a0.y - margin, a0.z - margin
        ax1, ay1, az1 = a1.x + margin, a1.y + margin, a1.z + margin
        for j in range(i + 1, n):
            _, b0, b1 = items[j]
            if (ax0 <= b1.x and ax1 >= b0.x and
                ay0 <= b1.y and ay1 >= b0.y and
                az0 <= b1.z and az1 >= b0.z):
                union(i, j)

    groups = {}
    for i, item in enumerate(items):
        groups.setdefault(find(i), []).append(item)

    chars = []
    for g in groups.values():
        if len(g) < 16:
            continue
        mn = Vector((min(t[1].x for t in g), min(t[1].y for t in g), min(t[1].z for t in g)))
        mx = Vector((max(t[2].x for t in g), max(t[2].y for t in g), max(t[2].z for t in g)))
        sz = mx - mn
        # Character envelope filter: height 0.85m..2.50m, compact human footprint
        if 0.85 <= sz.z <= 2.50 and sz.x <= 1.70 and sz.y <= 1.70:
            chars.append((g, mn, mx, (mn + mx) * 0.5))

    chars.sort(key=lambda c: (round(c[3].y, 1), round(c[3].x, 1)))
    return chars


def process_and_export_character(source_glb: Path, cluster_idx: int, out_dir: Path):
    """Freshly imports source_glb, isolates cluster_idx, fixes eye/alpha/outlines, exports .glb."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=str(source_glb.resolve()))
    bpy.context.view_layer.update()

    all_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    chars = cluster_3d_components(all_meshes, margin=0.045)
    if cluster_idx >= len(chars):
        return None

    group, _, _, _ = chars[cluster_idx]
    keep = {t[0] for t in group}

    for obj in list(bpy.data.objects):
        if obj.type == "MESH" and obj in keep:
            mw = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = mw
            if obj.data.users > 1:
                obj.data = obj.data.copy()
            for idx_m, m in enumerate(obj.data.materials):
                if m and m.users > 1:
                    obj.data.materials[idx_m] = m.copy()
        else:
            bpy.data.objects.remove(obj, do_unlink=True)

    bpy.context.view_layer.update()
    c_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    bboxes = {o: world_bbox(o) for o in c_meshes}

    mn = Vector((min(b[0].x for b in bboxes.values()), min(b[0].y for b in bboxes.values()), min(b[0].z for b in bboxes.values())))
    mx = Vector((max(b[1].x for b in bboxes.values()), max(b[1].y for b in bboxes.values()), max(b[1].z for b in bboxes.values())))
    h_total = mx.z - mn.z
    offset = Vector(((mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5, mn.z))
    for o in c_meshes:
        o.location -= offset
    bpy.context.view_layer.update()
    bboxes = {o: world_bbox(o) for o in c_meshes}

    # Analyze materials & geometry
    img_cache = {}
    meta = []
    for o in c_meshes:
        b0, b1 = bboxes[o]
        sz = b1 - b0
        vol_bb = max(sz.x, 1e-4) * max(sz.y, 1e-4) * max(sz.z, 1e-4)
        c = (b0 + b1) * 0.5
        mat = o.active_material
        minfo = get_mat_info(mat, img_cache)
        meta.append({
            "obj": o, "b0": b0, "b1": b1, "sz": sz, "c": c, "vol": vol_bb,
            "vcount": len(o.data.vertices), "name": o.name, "mat": mat,
            "mat_name": mat.name if mat else "", "minfo": minfo,
        })

    # Find approximate head center (largest inner mesh in upper 38% of character)
    head_cands = [m for m in meta if m["c"].z > h_total * 0.62 and not m["minfo"]["has_trans"] and not is_dark_purple_outline_color(m["minfo"]["rgb"])]
    head_center = max(head_cands, key=lambda m: m["vol"])["c"].copy() if head_cands else Vector((0.0, 0.0, h_total * 0.78))

    # =====================================================================
    # FIX 1: DETECT & REMOVE DUPLICATE OVERLAPPING FACE DECALS (MESSY EYE!)
    # =====================================================================
    face_cands = []
    for m in meta:
        low = m["name"].lower()
        in_head_z = m["c"].z > h_total * 0.60
        if in_head_z and (m["minfo"]["has_trans"] or "face" in low or "12fps" in low):
            face_cands.append(m)

    kept_face = None
    removed_faces = []
    if face_cands:
        # Rank: explicit 12fps/overlay first, then highest image resolution, then vert count
        def face_score(m):
            low = m["name"].lower()
            is_12fps = 1 if ("12fps" in low or "face_overlay" in low) else 0
            res = m["minfo"]["img_w"] * m["minfo"]["img_h"]
            return (is_12fps, res, m["vcount"])
        face_cands.sort(key=face_score, reverse=True)
        kept_face = face_cands[0]
        for dup in face_cands[1:]:
            if (dup["c"] - kept_face["c"]).length < 0.25:
                removed_faces.append({
                    "name": dup["name"],
                    "verts": dup["vcount"],
                    "img_res": f"{dup['minfo']['img_w']}x{dup['minfo']['img_h']}",
                })
                bpy.data.objects.remove(dup["obj"], do_unlink=True)
                meta.remove(dup)

    bpy.context.view_layer.update()

    # =====================================================================
    # FIX 2: AUTO-ORIENT CHARACTER TO FACE FRONT (-Y Blender -> +Z glTF)
    # =====================================================================
    yaw_applied_deg = 0.0
    if kept_face is not None:
        # Face patch sits on the front hemisphere of the head
        fdir = Vector((kept_face["c"].x - head_center.x, kept_face["c"].y - head_center.y))
        if fdir.length > 0.015:
            # Desired front vector in Blender is (0, -1)
            cur_ang = math.atan2(fdir.y, fdir.x)
            want_ang = -math.pi * 0.5
            delta = want_ang - cur_ang
            # Snap to nearest 90 deg if close, else exact
            snapped = round(delta / (math.pi * 0.5)) * (math.pi * 0.5)
            rot_z = snapped if abs(delta - snapped) < math.radians(15) else delta
            if abs(rot_z) > math.radians(3):
                rot_m = Matrix.Rotation(rot_z, 4, "Z")
                for m in meta:
                    m["obj"].matrix_world = rot_m @ m["obj"].matrix_world
                head_center = rot_m @ head_center
                yaw_applied_deg = round(math.degrees(rot_z), 1)
                bpy.context.view_layer.update()
                for m in meta:
                    b0, b1 = world_bbox(m["obj"])
                    m["b0"], m["b1"], m["c"] = b0, b1, (b0 + b1) * 0.5

    # =====================================================================
    # FIX 3: DETECT & FLIP ALL INVERTED-HULL #2B164A OUTLINE SHELLS
    # =====================================================================
    outline_mat = make_gltf_unlit_outline_mat()
    outline_objs = set()
    decal_objs = set()
    if kept_face is not None:
        decal_objs.add(kept_face["obj"])

    for m in meta:
        low = f"{m['name']} {m['mat_name']}".lower()
        if "outfit_front_art" in low or (m["minfo"]["has_trans"] and m["obj"] not in decal_objs):
            decal_objs.add(m["obj"])
            continue
        by_name = any(k in low for k in ("outline", "ink", "hull", "silhouette"))
        by_wrap = False
        rgb = m["minfo"]["rgb"]
        is_dark = is_dark_purple_outline_color(rgb) or (rgb is not None and max(rgb) < 0.10 and not m["minfo"]["has_tex"])
        if (not m["minfo"]["has_tex"]) and is_dark:
            tol = 0.028
            for other in meta:
                if other["obj"] == m["obj"] or other["obj"] in decal_objs:
                    continue
                if other["vol"] < m["vol"] * 0.995:
                    if (m["b0"].x - tol <= other["b0"].x and m["b1"].x + tol >= other["b1"].x and
                        m["b0"].y - tol <= other["b0"].y and m["b1"].y + tol >= other["b1"].y and
                        m["b0"].z - tol <= other["b0"].z and m["b1"].z + tol >= other["b1"].z):
                        by_wrap = True
                        break
        if by_name or by_wrap:
            outline_objs.add(m["obj"])

    for m in meta:
        o = m["obj"]
        if o in outline_objs:
            flip_mesh_inward(o)
            o.data.materials.clear()
            o.data.materials.append(outline_mat)
        elif o in decal_objs:
            ref_c = head_center if (kept_face and o == kept_face["obj"]) else Vector((0.0, 0.0, m["c"].z))
            ensure_outward_patch_normals(o, ref_c)
            if m["mat"]:
                fix_material_for_mesh(o, m["mat"], m["minfo"], is_decal=True)

    # =====================================================================
    # FIX 4: STRIP FALSE alphaMode=BLEND & BROKEN texCoord=-1 ON OPAQUE MESHES
    # =====================================================================
    opaque_fixed_count = 0
    for m in meta:
        o = m["obj"]
        if o in outline_objs or o in decal_objs:
            continue
        if m["mat"] and fix_material_for_mesh(o, m["mat"], m["minfo"], is_decal=False):
            opaque_fixed_count += 1

    # Clean single root container
    stem = source_glb.stem
    char_id = f"{stem}__char_{cluster_idx:02d}"
    root = bpy.data.objects.new(char_id, None)
    scene.collection.objects.link(root)
    for m in meta:
        m["obj"].parent = root
    bpy.context.view_layer.update()

    # Export clean 3D-viewer GLB
    glb_dir = out_dir / "character_base_glbs"
    glb_dir.mkdir(parents=True, exist_ok=True)
    glb_path = glb_dir / f"{char_id}.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(glb_path),
        export_format="GLB",
        export_materials="EXPORT",
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
    )

    return {
        "char_id": char_id,
        "source_glb": str(source_glb),
        "glb_file": glb_path.name,
        "glb_kb": round(glb_path.stat().st_size / 1024.0, 1),
        "height_m": round(h_total, 3),
        "mesh_count": len(meta),
        "outlines_fixed": len(outline_objs),
        "opaque_mats_fixed": opaque_fixed_count,
        "kept_face": kept_face["name"] if kept_face else None,
        "kept_face_res": f"{kept_face['minfo']['img_w']}x{kept_face['minfo']['img_h']}" if kept_face else None,
        "duplicate_faces_removed": removed_faces,
        "yaw_aligned_deg": yaw_applied_deg,
    }


def render_qa_previews(extracted: list[dict], out_dir: Path):
    """Renders 1) Hero close-up eye check & 2) Full lineup of ALL extracted characters."""
    if not extracted:
        return
    glb_dir = out_dir / "character_base_glbs"

    def setup_cycles_scene(w, h, samples=16):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        world = bpy.data.worlds.new("QAWorld")
        sc.world = world
        world.use_nodes = True
        world.node_tree.nodes["Background"].inputs[0].default_value = (0.86, 0.88, 0.92, 1.0)
        world.node_tree.nodes["Background"].inputs[1].default_value = 0.85

        sun_d = bpy.data.lights.new("SunKey", "SUN")
        sun_d.energy = 2.6
        sun_d.angle = math.radians(4.0)
        sun_o = bpy.data.objects.new("SunKey", sun_d)
        sc.collection.objects.link(sun_o)
        sun_o.location = Vector((-3.0, -4.0, 5.0))
        sun_o.rotation_euler = (Vector((0, 0, 1.0)) - sun_o.location).to_track_quat("-Z", "Y").to_euler()

        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.samples = samples
        sc.cycles.use_denoising = True
        sc.cycles.transparent_max_bounces = 16
        sc.view_settings.view_transform = "Standard"
        sc.render.resolution_x = w
        sc.render.resolution_y = h
        sc.render.image_settings.file_format = "PNG"
        return sc

    def prep_cycles_outlines():
        for mat in bpy.data.materials:
            if "Outline_Ink_2B164A" in mat.name:
                upgrade_outline_mat_for_cycles(mat)

    # 1. Tight Close-Up Eye Fix QA on Primary Hero (character_rig__char_00.glb)
    sc = setup_cycles_scene(1024, 1024, samples=24)
    hero_glb = glb_dir / extracted[0]["glb_file"]
    bpy.ops.import_scene.gltf(filepath=str(hero_glb))
    prep_cycles_outlines()

    h = extracted[0]["height_m"]
    cam_d = bpy.data.cameras.new("EyeCam")
    cam_d.lens = 75.0
    cam_o = bpy.data.objects.new("EyeCam", cam_d)
    sc.collection.objects.link(cam_o)
    sc.camera = cam_o
    target = Vector((0.0, 0.0, h * 0.76))
    cam_o.location = Vector((0.0, -1.35, h * 0.76))
    cam_o.rotation_euler = (target - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = str(out_dir / "hero_eye_fix_qa.png")
    bpy.ops.render.render(write_still=True)

    # 2. Full Multi-Row Lineup of ALL Extracted Characters
    sc = setup_cycles_scene(1920, 1080, samples=16)
    cols = min(6, max(1, math.ceil(math.sqrt(len(extracted) * 1.4))))
    rows = math.ceil(len(extracted) / cols)
    spacing_x = 1.45
    spacing_z_row = 2.35  # stack rows vertically like a clean 2D shelf so none block each other!

    for idx, info in enumerate(extracted):
        r = idx // cols
        c = idx % cols
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb_dir / info["glb_file"]))
        added = [o for o in bpy.data.objects if o not in before]
        roots = [o for o in added if o.parent is None]
        x_pos = (c - (cols - 1) * 0.5) * spacing_x
        z_pos = ((rows - 1) * 0.5 - r) * spacing_z_row
        for rt in roots:
            rt.location.x += x_pos
            rt.location.z += z_pos

    prep_cycles_outlines()

    cam_d = bpy.data.cameras.new("LineupCam")
    cam_d.type = "ORTHO"
    span_x = cols * spacing_x + 0.8
    span_z = rows * spacing_z_row + 0.6
    cam_d.ortho_scale = max(span_x, span_z * (16.0 / 9.0))
    cam_o = bpy.data.objects.new("LineupCam", cam_d)
    sc.collection.objects.link(cam_o)
    sc.camera = cam_o
    center_z = 0.90
    cam_o.location = Vector((0.0, -8.0, center_z))
    cam_o.rotation_euler = (Vector((0.0, 0.0, center_z)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = str(out_dir / "all_characters_lineup_qa.png")
    bpy.ops.render.render(write_still=True)


def main():
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    extracted = []
    scanned = []

    for rel in SOURCE_GLBS:
        p = Path(rel)
        if not p.is_file():
            scanned.append({"file": rel, "status": "missing"})
            continue

        # Pass 1: count character clusters in this GLB
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(p.resolve()))
        bpy.context.view_layer.update()
        all_m = [o for o in bpy.data.objects if o.type == "MESH"]
        chars = cluster_3d_components(all_m, margin=0.045)
        scanned.append({"file": rel, "total_meshes": len(all_m), "characters_found": len(chars)})
        print(f"[SCAN] {rel}: {len(all_m)} meshes -> {len(chars)} character(s) detected", flush=True)

        # Pass 2: cleanly extract, fix & export each character
        for idx in range(len(chars)):
            res = process_and_export_character(p, idx, out_dir)
            if res:
                extracted.append(res)
                print(
                    f"  [OK] {res['glb_file']} ({res['glb_kb']} KB) | outlines={res['outlines_fixed']} | "
                    f"dup_faces_removed={len(res['duplicate_faces_removed'])} | opaque_fixed={res['opaque_mats_fixed']}",
                    flush=True,
                )

    render_qa_previews(extracted, out_dir)

    report = {
        "blender": bpy.app.version_string,
        "files_scanned": scanned,
        "total_characters_extracted": len(extracted),
        "characters": extracted,
    }
    (out_dir / "extract_all_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[EXTRACT-ALL] COMPLETE: {len(extracted)} fixed character GLBs ready.", flush=True)


if __name__ == "__main__":
    main()
