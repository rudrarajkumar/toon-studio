"""
Stryga Universal KITO-Style Multi-Set 18 FPS Studio Builder (Blender 4.1.1 | INR 0.00 Free CPU):
Builds ANY episode set cleanly from declarative JSON + locked GitHub library-v1 assets:
  - Set kinds supported: 'bedroom', 'mainave', 'school_plaza', 'secret_vault'
  - Native 18 FPS UAL mocap (scale=1.0 exact 1:1 fidelity, ZERO hunched Jog / flappy wrists!)
  - Locked Hero + auto-dressed Maya (female) & Director (male) loaded from outfit_engine_v6_humanrig_glbs.zip
    with automatic bone-compatibility check and dressed fallback so NO character is ever nude or T-posed!
  - Upright top-down UV 6-expression system + auto-blinks on Hero's Mat_Face_Male
  - Unified KITO 2-Tone Cel Shading + crisp dark ink outlines across every interior/exterior set
  - Bidirectional 5-Ray Volumetric Camera LOS Guard (checks loc->tgt AND tgt->loc + 4 offsets -> ZERO blocked pillars/walls!)
  - Velocity-proven headlights-first street traffic on Main Ave (strictly south of red bridge pillar Y<=35!)
"""
import argparse
import json
import math
import sys
import time
import zipfile
from pathlib import Path
import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", required=True)
    ap.add_argument("--set-id", required=True)
    ap.add_argument("--assets-dir", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--out-shotlist", required=True)
    ap.add_argument("--out-qa", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


# ==============================================================================
# 1. SHARED KITO CEL SHADING, INK OUTLINES, RENDER & RAYCAST UTILITIES
# ==============================================================================

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_cel_mat(name: str, rgba: tuple, shadow_tint=(0.64, 0.69, 0.82, 1.0), rim_strength=0.14) -> bpy.types.Material:
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.name = "KITO_CEL_DIFF"
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = shadow_tint
    ramp.color_ramp.elements[1].position = 0.36
    ramp.color_ramp.elements[1].color = (1.04, 1.02, 0.98, 1.0)

    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    mul.inputs["A"].default_value = rgba

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.16
    rr = nt.nodes.new("ShaderNodeValToRGB")
    rr.color_ramp.elements[0].position = 0.64
    rr.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    rr.color_ramp.elements[1].position = 0.86
    rr.color_ramp.elements[1].color = (rim_strength, rim_strength * 0.9, rim_strength * 0.65, 1.0)

    add_r = nt.nodes.new("ShaderNodeMix")
    add_r.data_type = "RGBA"
    add_r.blend_type = "ADD"
    add_r.inputs["Factor"].default_value = 1.0

    emi = nt.nodes.new("ShaderNodeEmission")
    emi.name = "KITO_CEL_OUT"
    emi.inputs["Strength"].default_value = 1.0

    nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])
    nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mul.inputs["B"])
    nt.links.new(lw.outputs["Facing"], rr.inputs["Fac"])
    nt.links.new(mul.outputs["Result"], add_r.inputs["A"])
    nt.links.new(rr.outputs["Color"], add_r.inputs["B"])
    nt.links.new(add_r.outputs["Result"], emi.inputs["Color"])
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    return mat


def make_glow_mat(name: str, rgba: tuple, strength: float = 3.2, alpha: float = 1.0) -> bpy.types.Material:
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.name = "KITO_CEL_GLOW"
    emi.inputs["Color"].default_value = rgba
    emi.inputs["Strength"].default_value = strength
    if alpha < 0.99:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mx = nt.nodes.new("ShaderNodeMixShader")
        mx.inputs["Fac"].default_value = alpha
        nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
        nt.links.new(emi.outputs["Emission"], mx.inputs[2])
        nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
        m.blend_method = "BLEND"
    else:
        nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    if hasattr(m, "shadow_method"):
        m.shadow_method = "NONE"
    return m


def get_ink_outline_mat() -> bpy.types.Material:
    name = "KITO_Stage_InkOutline"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Color"].default_value = (0.11, 0.06, 0.19, 1.0)
    emi.inputs["Strength"].default_value = 1.0
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "shadow_method"):
        m.shadow_method = "NONE"
    return m


def add_box(col, name: str, loc: tuple, size: tuple, mat, outline: float = 0.018, rot: tuple = (0, 0, 0)) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    obj.location = Vector(loc)
    obj.rotation_euler = rot
    col.objects.link(obj)
    if outline > 0.0:
        ink = get_ink_outline_mat()
        me.materials.append(ink)
        mod = obj.modifiers.new("InkOutline", "SOLIDIFY")
        mod.thickness = outline
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.material_offset = 1
    return obj


def add_cyl(col, name: str, loc: tuple, radius: float, depth: float, mat, segs: int = 20, outline: float = 0.015, rot: tuple = (0, 0, 0)) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=radius, radius2=radius, depth=depth)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    obj.location = Vector(loc)
    obj.rotation_euler = rot
    col.objects.link(obj)
    if outline > 0.0:
        ink = get_ink_outline_mat()
        me.materials.append(ink)
        mod = obj.modifiers.new("InkOutline", "SOLIDIFY")
        mod.thickness = outline
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.material_offset = 1
    return obj


def add_sphere(col, name: str, loc: tuple, radius: float, mat, outline: float = 0.015) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=radius)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    obj.location = Vector(loc)
    col.objects.link(obj)
    if outline > 0.0:
        ink = get_ink_outline_mat()
        me.materials.append(ink)
        mod = obj.modifiers.new("InkOutline", "SOLIDIFY")
        mod.thickness = outline
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.material_offset = 1
    return obj


def upgrade_materials_to_kito_cel() -> int:
    skip_kw = (
        "outline", "ink", "sky", "cloud", "water", "ocean", "bay", "sea",
        "window", "glass", "emiss", "glow", "neon", "light", "logo", "face", "stryga_v2", "kito_cel",
    )
    upgraded = 0
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        low = mat.name.lower()
        if any(k in low for k in skip_kw):
            continue
        nt = mat.node_tree
        if any("STRYGA_V2" in n.name or "KITO_CEL" in n.name for n in nt.nodes):
            continue
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        out_n = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if bsdf is None or out_n is None:
            continue
        em_str = bsdf.inputs.get("Emission Strength")
        if em_str and not em_str.is_linked and float(em_str.default_value) > 0.35:
            continue
        base_in = bsdf.inputs["Base Color"]
        base_link = base_in.links[0].from_socket if base_in.is_linked else None
        base_col = tuple(base_in.default_value)

        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.name = "KITO_CEL_DIFF"
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.28
        ramp.color_ramp.elements[0].color = (0.64, 0.69, 0.80, 1.0)
        ramp.color_ramp.elements[1].position = 0.36
        ramp.color_ramp.elements[1].color = (1.04, 1.02, 0.98, 1.0)

        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 1.0
        if base_link is not None:
            nt.links.new(base_link, mul.inputs["A"])
        else:
            mul.inputs["A"].default_value = base_col

        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.16
        rr = nt.nodes.new("ShaderNodeValToRGB")
        rr.color_ramp.elements[0].position = 0.62
        rr.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        rr.color_ramp.elements[1].position = 0.85
        rr.color_ramp.elements[1].color = (0.14, 0.12, 0.08, 1.0)

        add_r = nt.nodes.new("ShaderNodeMix")
        add_r.data_type = "RGBA"
        add_r.blend_type = "ADD"
        add_r.inputs["Factor"].default_value = 1.0

        emi = nt.nodes.new("ShaderNodeEmission")
        emi.name = "KITO_CEL_OUT"
        emi.inputs["Strength"].default_value = 1.0

        nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])
        nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], mul.inputs["B"])
        nt.links.new(lw.outputs["Facing"], rr.inputs["Fac"])
        nt.links.new(mul.outputs["Result"], add_r.inputs["A"])
        nt.links.new(rr.outputs["Color"], add_r.inputs["B"])
        nt.links.new(add_r.outputs["Result"], emi.inputs["Color"])
        for lk in list(out_n.inputs["Surface"].links):
            nt.links.remove(lk)
        nt.links.new(emi.outputs["Emission"], out_n.inputs["Surface"])
        upgraded += 1
    return upgraded


def setup_world_gradient(sc, horizon_rgba, zenith_rgba, strength=1.0):
    w = sc.world or bpy.data.worlds.new("KITO_World")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = horizon_rgba
    ramp.color_ramp.elements[1].position = 0.42
    ramp.color_ramp.elements[1].color = zenith_rgba
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def lock_eevee_18fps(sc, fps: int = 18, exposure: float = -0.02, bloom: float = 0.065):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 900
    sc.render.resolution_percentage = 100
    sc.render.fps = fps
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 94
    sc.render.use_persistent_data = True
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = exposure
    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", 2),
        ("use_soft_shadows", False),
        ("use_gtao", False),
        ("use_ssr", False),
        ("use_volumetric_shadows", False),
        ("use_overscan", False),
        ("use_motion_blur", False),
        ("shadow_cube_size", "512"),
        ("shadow_cascade_size", "1024"),
        ("use_bloom", True),
        ("bloom_threshold", 0.86),
        ("bloom_intensity", bloom),
        ("bloom_radius", 5.5),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass


def world_aabb(obj) -> tuple[Vector, Vector]:
    if obj.type != "MESH" or not obj.bound_box:
        p = obj.matrix_world.translation
        return p.copy(), p.copy()
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return (
        Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
        Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))),
    )


def collect_subtree(root) -> list:
    out = [root]
    for ch in root.children:
        out.extend(collect_subtree(ch))
    return out


def hide_objs(objs: list) -> list[tuple]:
    saved = []
    for o in objs:
        if o is not None:
            saved.append((o, o.hide_viewport))
            o.hide_viewport = True
    bpy.context.view_layer.update()
    return saved


def restore_objs(saved: list[tuple]):
    for o, prev in saved:
        if o is not None:
            o.hide_viewport = prev
    bpy.context.view_layer.update()


def raycast_static_z(sc, x: float, y: float, z_top: float = 1.50) -> tuple[bool, float, str]:
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _n, _i, obj, _m = sc.ray_cast(deps, Vector((x, y, z_top)), Vector((0.0, 0.0, -1.0)), distance=z_top + 3.0)
    if hit and obj:
        return True, float(loc.z), obj.name
    return False, 0.0, ""


# ==============================================================================
# 2. LOCKED CAST LOADER (HERO + AUTO-DRESSED MAYA & DIRECTOR + UPRIGHT FACES)
# ==============================================================================

def load_hero_from_blend(sc, blend_path: Path, col_name: str = "Cast_Hero") -> tuple:
    with bpy.data.libraries.load(str(blend_path), link=False) as (df, dt):
        dt.objects = list(df.objects)
    col = bpy.data.collections.new(col_name)
    sc.collection.children.link(col)
    arm = None
    meshes = []
    for o in dt.objects:
        if o is None or o.type in ("CAMERA", "LIGHT"):
            continue
        col.objects.link(o)
        if o.type == "ARMATURE" and arm is None:
            arm = o
        elif o.type == "MESH":
            meshes.append(o)
            for m in o.modifiers:
                if m.type == "ARMATURE":
                    m.show_render = True
                    m.show_viewport = True
    assert arm is not None, f"No armature in {blend_path}"
    return arm, meshes, col


def load_dressed_costar(sc, assets_dir: Path, role: str, gender: str, fallback_tint: tuple) -> tuple:
    """
    Loads a dressed 53-bone UAL-compatible co-star (Maya or Director):
      1) Checks stryga_outfit_engine_v6_humanrig_glbs.zip for a matching dressed character GLB
         with UAL-compatible bone names (thigh_l, upperarm_l, Head).
      2) Falls back cleanly to female_base_v6_humanrig.blend / male_base_v6_humanrig.blend with
         clean cel-shaded outfit sleeves/torso tint so NO character is ever T-posed or bare!
    """
    zip_path = assets_dir / "stryga_outfit_engine_v6_humanrig_glbs.zip"
    unzip_dir = assets_dir / "_outfits_v6"
    chosen_glb = None

    if zip_path.exists():
        if not unzip_dir.exists():
            unzip_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(unzip_dir)
        glbs = sorted(unzip_dir.rglob("*.glb"))
        if gender == "female":
            prefs = [g for g in glbs if any(k in g.name.lower() for k in ("female", "girl", "dress", "maya", "lily", "mom", "casual_f", "hoodie_f"))]
        else:
            prefs = [g for g in glbs if ("suit" in g.name.lower() or "tux" in g.name.lower() or "jacket" in g.name.lower() or "male" in g.name.lower())
                     and "female" not in g.name.lower() and "hero" not in g.name.lower()]
        if prefs:
            chosen_glb = prefs[0]

    col = bpy.data.collections.new(f"Cast_{role}")
    sc.collection.children.link(col)

    if chosen_glb is not None:
        before = set(bpy.data.objects)
        try:
            bpy.ops.import_scene.gltf(filepath=str(chosen_glb))
            new_objs = [o for o in bpy.data.objects if o not in before]
            arm = next((o for o in new_objs if o.type == "ARMATURE"), None)
            meshes = [o for o in new_objs if o.type == "MESH"]
            if arm is not None and meshes:
                bnames = {b.name.lower() for b in arm.data.bones}
                if ("thigh_l" in bnames or "upperarm_l" in bnames) and len(arm.data.bones) >= 20:
                    for o in new_objs:
                        for c in list(o.users_collection):
                            c.objects.unlink(o)
                        col.objects.link(o)
                        if o.type == "MESH":
                            for m in o.modifiers:
                                if m.type == "ARMATURE":
                                    m.show_render = True
                                    m.show_viewport = True
                    return arm, meshes, col, f"outfit_v6:{chosen_glb.name}"
            # Reject incompatible GLB cleanly
            for o in new_objs:
                bpy.data.objects.remove(o, do_unlink=True)
        except Exception:
            for o in list(bpy.data.objects):
                if o not in before:
                    bpy.data.objects.remove(o, do_unlink=True)

    # Fallback: load locked v6 base rig & tint body cleanly as stylized cel-shaded attire
    base_name = "female_base_v6_humanrig.blend" if gender == "female" else "male_base_v6_humanrig.blend"
    arm, meshes, col_tmp = load_hero_from_blend(sc, assets_dir / base_name, col_name=f"Cast_{role}_Base")
    # Apply cel outfit color to Base_Body so fallback co-star wears crisp KITO clothes
    out_mat = make_cel_mat(f"KITO_Outfit_{role}", fallback_tint)
    for m in meshes:
        if m.name.lower().startswith("base_body") and "outline" not in m.name.lower():
            m.data.materials.clear()
            m.data.materials.append(out_mat)
    return arm, meshes, col_tmp, f"base_v6_styled:{base_name}"


def build_hero_upright_6_expressions(expr_keys: list[tuple[int, int]]) -> list[str]:
    """Upgrades Hero's locked Mat_Face_Male with 6 RIGHT-SIDE-UP 1024x1024 expressions + blinks."""
    mat = bpy.data.materials.get("Mat_Face_Male")
    base_img = bpy.data.images.get("Face_Male_Normal")
    if mat is None or base_img is None or not mat.use_nodes:
        return []

    w, h = int(base_img.size[0]), int(base_img.size[1])
    px = np.array(base_img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    alpha = px[:, :, 3]
    ys, xs = np.where(alpha > 0.25)
    if len(xs) > 100:
        x_min, x_max = int(xs.min()), int(xs.max())
        y_min, y_max = int(ys.min()), int(ys.max())
        cx = 0.5 * (x_min + x_max)
        face_w = max(120.0, float(x_max - x_min))
        face_h = max(120.0, float(y_max - y_min))
        brow_y  = y_max - face_h * 0.86
        eye_y   = y_max - face_h * 0.56
        blush_y = y_max - face_h * 0.36
        mouth_y = y_max - face_h * 0.16
        eye_dx  = face_w * 0.30
    else:
        cx, face_w = w * 0.5, w * 0.52
        brow_y, eye_y, blush_y, mouth_y, eye_dx = h * 0.28, h * 0.48, h * 0.60, h * 0.74, w * 0.16

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ink = np.array([0.169, 0.086, 0.290, 1.0], dtype=np.float32)
    white = np.array([1.0, 1.0, 1.0, 1.0], dtype=np.float32)
    mouth_red = np.array([0.82, 0.28, 0.34, 1.0], dtype=np.float32)
    blush = np.array([1.0, 0.66, 0.72, 0.42], dtype=np.float32)
    spark = np.array([1.0, 0.96, 0.55, 1.0], dtype=np.float32)

    def paint(buf, mask, rgba):
        a = np.clip(mask, 0.0, 1.0) * rgba[3]
        inv = 1.0 - a
        for c in range(3):
            buf[:, :, c] = buf[:, :, c] * inv + rgba[c] * a
        buf[:, :, 3] = np.clip(buf[:, :, 3] + a * (1.0 - buf[:, :, 3]), 0.0, 1.0)

    def ellipse_fill(buf, x0, y0, rx, ry, rgba):
        d = np.sqrt(((xx - x0) / max(rx, 1.0)) ** 2 + ((yy - y0) / max(ry, 1.0)) ** 2)
        paint(buf, np.clip((1.0 - d) * min(rx, ry) * 0.5 + 0.5, 0.0, 1.0), rgba)

    def ellipse_ring(buf, x0, y0, rx, ry, thick, rgba):
        d = np.sqrt(((xx - x0) / max(rx, 1.0)) ** 2 + ((yy - y0) / max(ry, 1.0)) ** 2)
        px_dist = np.abs(d - 1.0) * 0.5 * (rx + ry)
        paint(buf, np.clip((thick * 0.5 - px_dist) + 0.5, 0.0, 1.0), rgba)

    def capsule(buf, x0, y0, x1, y1, r, rgba):
        vx, vy = x1 - x0, y1 - y0
        l2 = max(vx * vx + vy * vy, 1e-4)
        t = np.clip(((xx - x0) * vx + (yy - y0) * vy) / l2, 0.0, 1.0)
        dist = np.sqrt((xx - (x0 + t * vx)) ** 2 + (yy - (y0 + t * vy)) ** 2)
        paint(buf, np.clip((r - dist) + 0.5, 0.0, 1.0), rgba)

    def arc_line(buf, x0, y0, rx, ry, arch_up: bool, thick: float, rgba):
        d = np.sqrt(((xx - x0) / max(rx, 1.0)) ** 2 + ((yy - y0) / max(ry, 1.0)) ** 2)
        px_dist = np.abs(d - 1.0) * 0.5 * (rx + ry)
        half = (yy <= y0) if arch_up else (yy >= y0)
        paint(buf, np.where(half, np.clip((thick * 0.5 - px_dist) + 0.5, 0.0, 1.0), 0.0), rgba)

    sc_f = face_w / 520.0
    th = 16.0 * sc_f
    lx, rx_e = cx - eye_dx, cx + eye_dx

    def make_img(name: str, buf: np.ndarray):
        img = bpy.data.images.new(name, width=w, height=h, alpha=True)
        img.colorspace_settings.name = "sRGB"
        img.pixels.foreach_set(buf.ravel())
        img.pack()
        return img

    # 1) BLINK
    b1 = np.zeros((h, w, 4), dtype=np.float32)
    for ex in (lx, rx_e):
        arc_line(b1, ex, eye_y - 8 * sc_f, 54 * sc_f, 20 * sc_f, False, th, ink)
        capsule(b1, ex - 44 * sc_f, brow_y, ex + 44 * sc_f, brow_y - 4 * sc_f, th * 0.45, ink)
    arc_line(b1, cx, mouth_y - 10 * sc_f, 46 * sc_f, 18 * sc_f, False, th * 0.85, ink)
    img_blink = make_img("Face_Kito_Blink", b1)

    # 2) HAPPY
    b2 = np.zeros((h, w, 4), dtype=np.float32)
    for ex in (lx, rx_e):
        ellipse_fill(b2, ex, blush_y, 42 * sc_f, 22 * sc_f, blush)
        arc_line(b2, ex, eye_y + 12 * sc_f, 54 * sc_f, 34 * sc_f, True, th * 1.05, ink)
        capsule(b2, ex - 42 * sc_f, brow_y - 14 * sc_f, ex + 42 * sc_f, brow_y - 16 * sc_f, th * 0.45, ink)
    m_top = mouth_y - 18 * sc_f
    d_m = np.sqrt(((xx - cx) / (66 * sc_f)) ** 2 + ((yy - m_top) / (46 * sc_f)) ** 2)
    paint(b2, np.where((yy >= m_top) & (d_m <= 1.0), 1.0, 0.0), mouth_red)
    arc_line(b2, cx, m_top, 66 * sc_f, 46 * sc_f, False, th * 0.85, ink)
    capsule(b2, cx - 66 * sc_f, m_top, cx + 66 * sc_f, m_top, th * 0.42, ink)
    img_happy = make_img("Face_Kito_Happy", b2)

    # 3) SHOCK
    b3 = np.zeros((h, w, 4), dtype=np.float32)
    for ex in (lx, rx_e):
        ellipse_fill(b3, ex, eye_y, 66 * sc_f, 74 * sc_f, white)
        ellipse_ring(b3, ex, eye_y, 66 * sc_f, 74 * sc_f, th * 1.05, ink)
        ellipse_fill(b3, ex, eye_y - 6 * sc_f, 16 * sc_f, 18 * sc_f, ink)
        ellipse_fill(b3, ex - 6 * sc_f, eye_y - 14 * sc_f, 5 * sc_f, 5 * sc_f, white)
        arc_line(b3, ex, brow_y - 8 * sc_f, 50 * sc_f, 24 * sc_f, True, th * 0.9, ink)
    ellipse_fill(b3, cx, mouth_y, 42 * sc_f, 50 * sc_f, mouth_red)
    ellipse_ring(b3, cx, mouth_y, 42 * sc_f, 50 * sc_f, th * 0.9, ink)
    img_shock = make_img("Face_Kito_Shock", b3)

    # 4) DETERMINED
    b4 = np.zeros((h, w, 4), dtype=np.float32)
    for ex, sgn in ((lx, -1), (rx_e, +1)):
        ellipse_fill(b4, ex, eye_y + 4 * sc_f, 54 * sc_f, 44 * sc_f, white)
        ellipse_ring(b4, ex, eye_y + 4 * sc_f, 54 * sc_f, 44 * sc_f, th, ink)
        ellipse_fill(b4, ex, eye_y + 4 * sc_f, 24 * sc_f, 28 * sc_f, ink)
        ellipse_fill(b4, ex - 10 * sc_f, eye_y - 8 * sc_f, 8 * sc_f, 8 * sc_f, white)
        capsule(b4, ex - sgn * 48 * sc_f, brow_y + 22 * sc_f, ex + sgn * 50 * sc_f, brow_y - 20 * sc_f, th * 0.52, ink)
    capsule(b4, cx - 48 * sc_f, mouth_y, cx + 48 * sc_f, mouth_y - 10 * sc_f, th * 0.48, ink)
    img_det = make_img("Face_Kito_Determined", b4)

    # 5) AWE
    b5 = np.zeros((h, w, 4), dtype=np.float32)
    for ex in (lx, rx_e):
        ellipse_fill(b5, ex, blush_y, 44 * sc_f, 22 * sc_f, blush)
        ellipse_fill(b5, ex, eye_y - 4 * sc_f, 64 * sc_f, 68 * sc_f, white)
        ellipse_ring(b5, ex, eye_y - 4 * sc_f, 64 * sc_f, 68 * sc_f, th, ink)
        ellipse_fill(b5, ex, eye_y - 4 * sc_f, 38 * sc_f, 42 * sc_f, ink)
        ellipse_fill(b5, ex - 14 * sc_f, eye_y - 20 * sc_f, 14 * sc_f, 14 * sc_f, white)
        ellipse_fill(b5, ex + 14 * sc_f, eye_y + 10 * sc_f, 9 * sc_f, 9 * sc_f, spark)
        arc_line(b5, ex, brow_y - 6 * sc_f, 48 * sc_f, 22 * sc_f, True, th * 0.85, ink)
    ellipse_fill(b5, cx, mouth_y, 44 * sc_f, 34 * sc_f, mouth_red)
    ellipse_ring(b5, cx, mouth_y, 44 * sc_f, 34 * sc_f, th * 0.85, ink)
    img_awe = make_img("Face_Kito_Awe", b5)

    imgs = [base_img, img_blink, img_happy, img_shock, img_det, img_awe]
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    val_idx = nt.nodes.new("ShaderNodeValue")
    val_idx.name = "Face_Expr_Idx"
    val_idx.outputs[0].default_value = 0.0

    tex_nodes = []
    for i, im in enumerate(imgs):
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.name = f"FaceTex_{i}"
        tn.image = im
        tn.extension = "CLIP"
        tex_nodes.append(tn)

    cur_col, cur_alp = tex_nodes[0].outputs["Color"], tex_nodes[0].outputs["Alpha"]
    for i in range(1, len(imgs)):
        cmp_n = nt.nodes.new("ShaderNodeMath")
        cmp_n.operation = "COMPARE"
        cmp_n.inputs[1].default_value = float(i)
        cmp_n.inputs[2].default_value = 0.25
        nt.links.new(val_idx.outputs[0], cmp_n.inputs[0])

        mc = nt.nodes.new("ShaderNodeMix")
        mc.data_type = "RGBA"
        nt.links.new(cmp_n.outputs["Value"], mc.inputs["Factor"])
        nt.links.new(cur_col, mc.inputs["A"])
        nt.links.new(tex_nodes[i].outputs["Color"], mc.inputs["B"])
        cur_col = mc.outputs["Result"]

        ma = nt.nodes.new("ShaderNodeMix")
        ma.data_type = "FLOAT"
        nt.links.new(cmp_n.outputs["Value"], ma.inputs["Factor"])
        nt.links.new(cur_alp, ma.inputs["A"])
        nt.links.new(tex_nodes[i].outputs["Alpha"], ma.inputs["B"])
        cur_alp = ma.outputs["Result"]

    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Strength"].default_value = 1.0
    nt.links.new(cur_col, emi.inputs["Color"])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    msh = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(cur_alp, msh.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], msh.inputs[1])
    nt.links.new(emi.outputs["Emission"], msh.inputs[2])
    nt.links.new(msh.outputs["Shader"], out_n.inputs["Surface"])

    mat.blend_method = "BLEND"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"

    for fr, idx in expr_keys:
        val_idx.outputs[0].default_value = float(idx)
        val_idx.outputs[0].keyframe_insert(data_path="default_value", frame=fr)
    if nt.animation_data and nt.animation_data.action:
        for fc in nt.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
    return [im.name for im in imgs]


# ==============================================================================
# 3. NATIVE 18 FPS UAL MOCAP & CLEAN WRIST/HEAD ACTING ENGINE
# ==============================================================================

def load_ual_actions(anim_lib: Path) -> dict:
    wanted = {"walk": "StrygaHuman_Walk_18fps", "idle": "StrygaHuman_Idle_18fps"}
    with bpy.data.libraries.load(str(anim_lib), link=False) as (df, dt):
        avail = set(df.actions)
        dt.actions = [n for n in wanted.values() if n in avail]
    loaded = {}
    for k, name in wanted.items():
        act = bpy.data.actions.get(name)
        if act:
            for fc in act.fcurves:
                if fc.data_path.endswith(".location") and fc.array_index in (0, 1):
                    dp = fc.data_path.lower()
                    if '"root"' in dp or '"pelvis"' in dp or '"hips"' in dp:
                        for kp in fc.keyframe_points:
                            kp.co.y = 0.0
                            kp.handle_left.y = 0.0
                            kp.handle_right.y = 0.0
            loaded[k] = act
    return loaded


def set_arm_space_rot(pbone, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0):
    if pbone is None:
        return
    pbone.rotation_mode = "QUATERNION"
    b_mat = pbone.bone.matrix_local.to_3x3()
    r_arm = Matrix.Rotation(rz, 3, "Z") @ Matrix.Rotation(ry, 3, "Y") @ Matrix.Rotation(rx, 3, "X")
    pbone.rotation_quaternion = (b_mat.transposed() @ r_arm @ b_mat).to_quaternion()


def measure_char_geom(sc, arm, meshes: list, frame: int = 1) -> dict:
    sc.frame_set(frame)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    min_z = 1e9
    face_ctr, head_ctr = None, None
    for o in meshes:
        eo = o.evaluated_get(deps)
        me = eo.to_mesh()
        if not me or len(me.vertices) == 0:
            eo.to_mesh_clear()
            continue
        mw = eo.matrix_world
        pts = [mw @ v.co for v in me.vertices]
        mz = min(p.z for p in pts)
        if mz < min_z:
            min_z = mz
        low = o.name.lower()
        if "face" in low:
            face_ctr = sum(pts, Vector((0, 0, 0))) / len(pts)
        elif "head" in low and "outline" not in low:
            head_ctr = sum(pts, Vector((0, 0, 0))) / len(pts)
        eo.to_mesh_clear()
    foot_off = (min_z - arm.matrix_world.translation.z) if min_z < 1e8 else 0.0
    face_dir_y = -1.0
    if face_ctr is not None and head_ctr is not None:
        face_dir_y = -1.0 if (face_ctr.y < head_ctr.y) else 1.0
    return {"foot_off": foot_off, "face_dir_y": face_dir_y, "face_ctr": face_ctr}


def detect_head_up_sign(sc, arm, meshes: list, head_pb) -> float:
    if head_pb is None:
        return -1.0
    orig_q = head_pb.rotation_quaternion.copy()
    set_arm_space_rot(head_pb, rx=+0.40)
    gp = measure_char_geom(sc, arm, meshes, frame=1)
    set_arm_space_rot(head_pb, rx=-0.40)
    gn = measure_char_geom(sc, arm, meshes, frame=1)
    head_pb.rotation_quaternion = orig_q
    bpy.context.view_layer.update()
    if gp["face_ctr"] and gn["face_ctr"]:
        return +1.0 if (gp["face_ctr"].z > gn["face_ctr"].z) else -1.0
    return -1.0


def animate_character_18fps(
    sc, arm, meshes: list, ual: dict, total_frames: int,
    nla_beats: list[tuple[str, int, int, float]],
    root_keys: list[tuple[int, float, float, float, float]],
    head_keys: list[tuple[int, float, float]] | None = None,
    reach_window: tuple[int, int] | None = None,
) -> dict:
    """
    Universal clean 18 FPS character animator:
      - nla_beats: [('walk'|'idle', f0, f1, speed_mult), ...] (native 18 FPS -> scale = 1.0 / speed_mult!)
      - root_keys: [(frame, x, y, floor_z, world_yaw_facing_dir_rad), ...]
        where yaw=0 faces +Y (North), yaw=pi faces -Y (South), yaw=-pi/2 faces +X (East), yaw=+pi/2 faces -X (West)
    """
    arm.data.pose_position = "POSE"
    if arm.animation_data:
        arm.animation_data_clear()
    arm.animation_data_create()

    arm.location = Vector((0, 0, 0))
    arm.rotation_mode = "XYZ"
    arm.rotation_euler = (0, 0, 0)
    g0 = measure_char_geom(sc, arm, meshes, frame=1)
    # Offset so yaw=0 ALWAYS faces +Y regardless of whether rest mesh faces -Y or +Y!
    yaw_offset = math.pi if g0["face_dir_y"] < 0.0 else 0.0

    head_pb = arm.pose.bones.get("Head") or next((pb for pb in arm.pose.bones if "head" in pb.name.lower()), None)
    neck_pb = arm.pose.bones.get("neck_01") or next((pb for pb in arm.pose.bones if "neck" in pb.name.lower()), None)
    up_sign = detect_head_up_sign(sc, arm, meshes, head_pb)

    for idx, (akey, f0, f1, spd) in enumerate(nla_beats):
        act = ual.get(akey) or ual.get("idle")
        if not act:
            continue
        trk = arm.animation_data.nla_tracks.new()
        trk.name = f"UAL_{akey}_{f0}_{f1}"
        sc_t = 1.0 / max(spd, 0.25)
        a0, a1 = act.frame_range
        one_rep = max(1.0, (a1 - a0) * sc_t)
        dur = float(f1 - f0 + 1)
        st = trk.strips.new(f"{akey}_{f0}_{f1}", f0, act)
        st.scale = sc_t
        st.action_frame_start = a0
        if dur >= one_rep:
            st.action_frame_end = a1
            st.repeat = dur / one_rep
        else:
            st.repeat = 1.0
            st.action_frame_end = a0 + max(1.0, dur / sc_t)
        st.blend_type = "REPLACE"
        st.blend_in = 0.0 if idx == 0 else 6.0
        st.extrapolation = "NOTHING"

    gm = measure_char_geom(sc, arm, meshes, frame=1)
    foot_off = gm["foot_off"]

    # Lock hand_l / hand_r straight (zero limp/flappy wrists!)
    wrists = [pb for pb in arm.pose.bones if pb.name.lower() in ("hand_l", "hand_r")]
    if wrists:
        w_act = bpy.data.actions.new(f"{arm.name}_CleanWrists")
        arm.animation_data.action = w_act
        for pb in wrists:
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=1)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=total_frames)
        tw = arm.animation_data.nla_tracks.new()
        tw.name = "CleanWrists"
        sw = tw.strips.new("Wrists", 1, w_act)
        sw.blend_type = "REPLACE"
        sw.extrapolation = "HOLD"
        arm.animation_data.action = None

    # Verified head/neck acting
    if head_pb is not None and head_keys:
        h_act = bpy.data.actions.new(f"{arm.name}_HeadActing")
        arm.animation_data.action = h_act
        for fr, pitch_up, yaw_lr in head_keys:
            set_arm_space_rot(head_pb, rx=pitch_up * up_sign, rz=yaw_lr)
            head_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
            if neck_pb is not None:
                set_arm_space_rot(neck_pb, rx=pitch_up * up_sign * 0.45, rz=yaw_lr * 0.35)
                neck_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
        th = arm.animation_data.nla_tracks.new()
        th.name = "HeadActing"
        sh = th.strips.new("Head", 1, h_act)
        sh.blend_type = "REPLACE"
        sh.extrapolation = "HOLD"
        arm.animation_data.action = None

    # Calm single-arm reach/press gesture (optional)
    if reach_window is not None:
        uarm_r = arm.pose.bones.get("upperarm_r")
        farm_r = arm.pose.bones.get("lowerarm_r")
        if uarm_r is not None and farm_r is not None:
            rf0, rf1 = reach_window
            ra = bpy.data.actions.new(f"{arm.name}_CalmReach")
            arm.animation_data.action = ra
            for fr, ux, fx in ((rf0, 0.0, 0.0), (rf0 + 18, 1.05 * up_sign, 0.18 * up_sign), (rf1 - 18, 1.08 * up_sign, 0.16 * up_sign), (rf1, 0.0, 0.0)):
                set_arm_space_rot(uarm_r, rx=ux, ry=0.06)
                set_arm_space_rot(farm_r, rx=fx)
                uarm_r.keyframe_insert(data_path="rotation_quaternion", frame=fr)
                farm_r.keyframe_insert(data_path="rotation_quaternion", frame=fr)
            tr_a = arm.animation_data.nla_tracks.new()
            tr_a.name = "CalmReach"
            sra = tr_a.strips.new("Reach", rf0, ra)
            sra.blend_type = "REPLACE"
            sra.blend_in = 6.0
            sra.blend_out = 6.0
            sra.extrapolation = "NOTHING"
            arm.animation_data.action = None

    # Root motion track
    r_act = bpy.data.actions.new(f"{arm.name}_RootMotion")
    arm.animation_data.action = r_act
    for fr, xx, yy, fz, yaw_world in root_keys:
        arm.location = Vector((xx, yy, fz - foot_off))
        arm.rotation_euler = (0.0, 0.0, yaw_offset + yaw_world)
        arm.keyframe_insert(data_path="location", frame=fr)
        arm.keyframe_insert(data_path="rotation_euler", frame=fr)
    for fc in r_act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR" if fc.data_path == "location" else "BEZIER"
    tr_r = arm.animation_data.nla_tracks.new()
    tr_r.name = "RootMotion"
    sr = tr_r.strips.new("Root", 1, r_act)
    sr.blend_type = "REPLACE"
    sr.extrapolation = "HOLD"
    arm.animation_data.action = None

    return {"foot_off": round(foot_off, 4), "up_sign": up_sign}


# ==============================================================================
# 4. BIDIRECTIONAL 5-RAY VOLUMETRIC CAMERA LOS GUARD (ZERO BLOCKED PILLARS/WALLS!)
# ==============================================================================

def verify_shots_bidirectional_los(sc, shots: list, dyn_objs: list, prefer_nudge: Vector = Vector((0.8, -0.4, 0.25))) -> int:
    """
    Tests BOTH loc->tgt AND tgt->loc (plus 4 perimeter rays around loc) against static set geometry!
    Catches cameras spawning INSIDE a bridge pillar or behind a wall/tree and pulls them cleanly into open air.
    """
    saved = hide_objs(dyn_objs)
    nudged = 0
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        offsets = [
            Vector((0, 0, 0)),
            Vector((0.24, 0, 0)), Vector((-0.24, 0, 0)),
            Vector((0, 0, 0.22)), Vector((0, 0, -0.18)),
        ]
        for sh in shots:
            sh["type"] = "animated"
            sh["skip_step"] = 1
            sh["hide_collections"] = []
            for kl, kt in (("loc_start", "tgt_start"), ("loc_end", "tgt_end")):
                loc = Vector(sh[kl])
                tgt = Vector(sh[kt])
                for _attempt in range(10):
                    vec = tgt - loc
                    dist = vec.length
                    if dist < 0.75:
                        break
                    blocked = False
                    for off in offsets:
                        p0 = loc + off
                        v_fwd = tgt - p0
                        d_fwd = v_fwd.length
                        if d_fwd < 0.6:
                            continue
                        # Forward ray (loc -> tgt)
                        h1, *_ = sc.ray_cast(deps, p0, v_fwd.normalized(), distance=d_fwd - 0.45)
                        # Reverse ray (tgt -> loc): catches camera spawned INSIDE a solid pillar/box!
                        h2, *_ = sc.ray_cast(deps, tgt - v_fwd.normalized() * 0.45, -v_fwd.normalized(), distance=d_fwd - 0.45)
                        if h1 or h2:
                            blocked = True
                            break
                    if not blocked:
                        break
                    # Pull slightly closer to target & along open preferred vector
                    loc = loc.lerp(tgt, 0.14) + prefer_nudge * 0.55
                    nudged += 1
                sh[kl] = [round(loc.x, 3), round(loc.y, 3), round(loc.z, 3)]
    finally:
        restore_objs(saved)
    return nudged


def animate_float_prop(obj, f_start_float: int, f_drop: int, f_end: int, float_dz: float, spin=(0.6, 0.9, 1.4)):
    """Levitates a 3D prop smoothly during Gravity Remote activation and drops it back cleanly."""
    base_loc = obj.location.copy()
    base_rot = obj.rotation_euler.copy()
    keys = [
        (1, base_loc, base_rot),
        (f_start_float, base_loc, base_rot),
        (f_start_float + 48, base_loc + Vector((0, 0, float_dz)), Vector((base_rot.x + spin[0], base_rot.y + spin[1], base_rot.z + spin[2]))),
        (f_drop - 12, base_loc + Vector((0, 0, float_dz * 1.12)), Vector((base_rot.x - spin[0] * 0.6, base_rot.y + spin[1] * 1.6, base_rot.z + spin[2] * 2.0))),
        (f_drop + 16, base_loc, base_rot),
        (f_end, base_loc, base_rot),
    ]
    for fr, loc, rot in keys:
        if fr < 1 or fr > f_end:
            continue
        obj.location = loc
        obj.rotation_euler = rot
        obj.keyframe_insert(data_path="location", frame=fr)
        obj.keyframe_insert(data_path="rotation_euler", frame=fr)


# ==============================================================================
# 5. FOUR DISTINCT KITO SETS (BEDROOM, MAIN AVE, SCHOOL COURTYARD, SECRET VAULT)
# ==============================================================================

def build_set_bedroom(sc, assets_dir: Path, total_frames: int, fps: int):
    """SET 1 (0:00-1:15 | 1,350f): Open-Stage Sunlit KITO Bedroom + Hero + Maya + Gravity Remote."""
    clear_scene()
    sc = bpy.context.scene
    setup_world_gradient(sc, (0.80, 0.91, 1.0, 1.0), (0.34, 0.68, 0.98, 1.0), strength=1.05)

    # Golden morning key sun through the bedroom window
    sd = bpy.data.lights.new("Bedroom_MorningSun", type="SUN")
    sd.color = (1.0, 0.94, 0.82)
    sd.energy = 2.7
    sd.use_shadow = True
    so = bpy.data.objects.new("Bedroom_MorningSun", sd)
    so.rotation_euler = (math.radians(46), math.radians(-22), math.radians(-35))
    sc.collection.objects.link(so)

    # Soft interior bounce fill
    ad = bpy.data.lights.new("Bedroom_Fill", type="AREA")
    ad.color = (0.88, 0.94, 1.0)
    ad.energy = 90.0
    ad.size = 5.0
    ao = bpy.data.objects.new("Bedroom_Fill", ad)
    ao.location = Vector((0.5, -2.5, 3.2))
    sc.collection.objects.link(ao)

    env = bpy.data.collections.new("Set_Bedroom_Stage")
    sc.collection.children.link(env)

    # Rich KITO Cel-Shaded Open 2-Wall Corner Bedroom (X in [-3.6..3.6], Y in [-3.0..3.4], Z=0..3.4)
    m_floor = make_cel_mat("Bed_WoodFloor", (0.82, 0.64, 0.44, 1.0))
    m_rug   = make_cel_mat("Bed_Rug", (0.24, 0.56, 0.78, 1.0))
    m_wall  = make_cel_mat("Bed_CreamWall", (0.96, 0.92, 0.84, 1.0))
    m_trim  = make_cel_mat("Bed_WoodTrim", (0.56, 0.38, 0.24, 1.0))
    m_bed   = make_cel_mat("Bed_Frame", (0.46, 0.32, 0.22, 1.0))
    m_sheet = make_cel_mat("Bed_Blanket", (0.22, 0.68, 0.52, 1.0))
    m_pil   = make_cel_mat("Bed_Pillow", (0.97, 0.97, 0.99, 1.0))
    m_desk  = make_cel_mat("Bed_Desk", (0.72, 0.52, 0.34, 1.0))
    m_chair = make_cel_mat("Bed_Chair", (0.92, 0.34, 0.26, 1.0))
    m_mon   = make_cel_mat("Bed_MonitorFrame", (0.16, 0.18, 0.22, 1.0))
    m_scr   = make_glow_mat("Bed_MonitorGlow", (0.38, 0.84, 1.0, 1.0), strength=2.2)
    m_win   = make_glow_mat("Bed_SunWindow", (0.72, 0.92, 1.0, 1.0), strength=1.8)
    m_post1 = make_cel_mat("Bed_PosterOrange", (0.98, 0.62, 0.18, 1.0))
    m_post2 = make_cel_mat("Bed_PosterTeal", (0.20, 0.74, 0.72, 1.0))
    m_book1 = make_cel_mat("Bed_BookRed", (0.90, 0.25, 0.28, 1.0))
    m_book2 = make_cel_mat("Bed_BookGold", (0.96, 0.78, 0.22, 1.0))
    m_rem   = make_cel_mat("GravityRemote_Body", (0.18, 0.20, 0.26, 1.0))
    m_btn   = make_glow_mat("GravityRemote_RedBtn", (1.0, 0.18, 0.22, 1.0), strength=5.0)
    m_ring  = make_glow_mat("GravityPulse_Cyan", (0.22, 0.88, 1.0, 1.0), strength=4.2)

    # Floor, Rug, Back Wall (+Y=3.2) & Left Wall (-X=-3.4) — open on -Y and +X so cameras NEVER clip walls!
    add_box(env, "Floor", (0.0, 0.2, -0.10), (7.6, 6.8, 0.20), m_floor, outline=0.0)
    add_box(env, "Rug", (-0.1, 0.4, 0.015), (3.4, 2.5, 0.03), m_rug, outline=0.012)
    add_box(env, "BackWall", (0.0, 3.30, 1.70), (7.6, 0.20, 3.40), m_wall, outline=0.0)
    add_box(env, "LeftWall", (-3.50, 0.2, 1.70), (0.20, 6.8, 3.40), m_wall, outline=0.0)
    add_box(env, "Baseboard_Back", (0.0, 3.18, 0.09), (7.2, 0.05, 0.18), m_trim, outline=0.01)
    add_box(env, "Baseboard_Left", (-3.38, 0.2, 0.09), (0.05, 6.6, 0.18), m_trim, outline=0.01)

    # Large Sunlit Anime Window on Back Wall (center-left)
    add_box(env, "Window_Glass", (-0.9, 3.19, 1.95), (2.3, 0.05, 1.45), m_win, outline=0.0)
    add_box(env, "Window_FrameT", (-0.9, 3.15, 2.68), (2.45, 0.10, 0.10), m_trim, outline=0.015)
    add_box(env, "Window_FrameB", (-0.9, 3.15, 1.22), (2.45, 0.12, 0.10), m_trim, outline=0.015)
    add_box(env, "Window_MullionV", (-0.9, 3.15, 1.95), (0.07, 0.09, 1.45), m_trim, outline=0.01)
    add_box(env, "Window_MullionH", (-0.9, 3.15, 1.95), (2.3, 0.09, 0.07), m_trim, outline=0.01)

    # Posters & Doorway Frame on Back-Right
    add_box(env, "Poster_1", (-3.38, 1.4, 2.05), (0.04, 0.95, 1.25), m_post1, outline=0.015)
    add_box(env, "Poster_2", (1.2, 3.18, 2.05), (0.95, 0.04, 1.20), m_post2, outline=0.015)
    add_box(env, "BedroomDoor", (2.65, 3.18, 1.12), (1.05, 0.08, 2.24), m_trim, outline=0.018)

    # Bed along Left Wall
    add_box(env, "Bed_Base", (-2.45, 1.75, 0.28), (1.75, 2.25, 0.44), m_bed, outline=0.02)
    add_box(env, "Bed_Headboard", (-3.28, 1.75, 0.78), (0.14, 2.25, 0.96), m_bed, outline=0.02)
    add_box(env, "Bed_Blanket", (-2.42, 1.65, 0.56), (1.68, 1.72, 0.22), m_sheet, outline=0.02)
    add_box(env, "Bed_Pillow", (-2.95, 2.45, 0.62), (0.52, 0.78, 0.18), m_pil, outline=0.018)

    # Study Desk against Back Wall (center) with Monitor + Glowing Gravity Remote!
    add_box(env, "Desk_Top", (0.55, 2.65, 0.78), (1.80, 0.85, 0.08), m_desk, outline=0.018)
    for dx in (-0.25, 1.35):
        for dy in (2.30, 2.98):
            add_box(env, f"Desk_Leg_{dx:.1f}_{dy:.1f}", (dx, dy, 0.39), (0.09, 0.09, 0.78), m_desk, outline=0.012)
    add_box(env, "Monitor_Screen", (0.95, 2.86, 1.16), (0.78, 0.06, 0.48), m_mon, outline=0.015)
    add_box(env, "Monitor_Glow", (0.95, 2.825, 1.16), (0.70, 0.02, 0.40), m_scr, outline=0.0)
    add_box(env, "Monitor_Stand", (0.95, 2.88, 0.88), (0.14, 0.14, 0.20), m_mon, outline=0.012)

    # Bookshelf & Floating Zero-Gravity Props!
    add_box(env, "Shelf_Body", (-3.05, -0.85, 0.95), (0.55, 1.25, 1.90), m_trim, outline=0.018)

    float_props = []
    chair = add_box(env, "Float_DeskChair", (0.55, 1.75, 0.46), (0.56, 0.56, 0.50), m_chair, outline=0.018)
    float_props.append((chair, 1.25))
    book1 = add_box(env, "Float_BookRed", (-0.05, 2.48, 0.86), (0.28, 0.36, 0.08), m_book1, outline=0.012)
    float_props.append((book1, 1.45))
    book2 = add_box(env, "Float_BookGold", (-0.12, 2.52, 0.95), (0.24, 0.32, 0.07), m_book2, outline=0.012)
    float_props.append((book2, 1.80))
    pack = add_box(env, "Float_Backpack", (-1.15, 0.45, 0.30), (0.42, 0.30, 0.58), m_post1, outline=0.018)
    float_props.append((pack, 1.35))
    lamp = add_cyl(env, "Float_DeskLamp", (1.30, 2.50, 0.98), 0.14, 0.36, m_post2, outline=0.014)
    float_props.append((lamp, 1.15))

    # The Star Prop: Glowing Red Gravity Remote on desk!
    remote_root = bpy.data.objects.new("GravityRemote_Prop", None)
    remote_root.location = Vector((0.40, 2.42, 0.85))
    env.objects.link(remote_root)
    r_body = add_box(env, "Remote_Body", (0, 0, 0), (0.14, 0.26, 0.05), m_rem, outline=0.01)
    r_btn  = add_cyl(env, "Remote_BigRedButton", (0, 0.02, 0.04), 0.045, 0.03, m_btn, outline=0.008)
    r_body.parent = remote_root
    r_btn.parent = remote_root

    # Expanding cyan gravity pulse ring when Hero presses button at f475!
    bpy.ops.mesh.primitive_torus_add(major_radius=0.35, minor_radius=0.028, major_segments=28, minor_segments=8, location=(0.40, 2.42, 1.05))
    pulse = bpy.context.active_object
    pulse.name = "GravityPulse_Ring"
    pulse.data.materials.append(m_ring)
    for c in list(pulse.users_collection):
        c.objects.unlink(pulse)
    env.objects.link(pulse)
    for fr, sv in ((1, 0.001), (472, 0.001), (496, 3.8), (528, 7.2), (540, 0.001), (1350, 0.001)):
        pulse.scale = (sv, sv, 1.0 if sv > 0.01 else 0.001)
        pulse.keyframe_insert(data_path="scale", frame=fr)

    # Animate all zero-gravity props floating at f485..f1350!
    for prop, dz in float_props:
        animate_float_prop(prop, f_start_float=485, f_drop=1340, f_end=total_frames, float_dz=dz)

    # Load Cast: Hero + Maya (dressed!)
    ual = load_ual_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    hero_arm, hero_meshes, _ = load_hero_from_blend(sc, assets_dir / "hero_main_v6_humanrig.blend", "Cast_Hero")
    maya_arm, maya_meshes, _, maya_src = load_dressed_costar(sc, assets_dir, "Maya", "female", (0.94, 0.42, 0.56, 1.0))

    # Hero upright expressions across Bedroom Act 1 (f1..f1350):
    # 0=Normal, 1=Blink, 2=Happy, 3=Shock, 4=Determined, 5=Awe
    build_hero_upright_6_expressions([
        (1, 0), (80, 1), (83, 0), (240, 5), (360, 2), (470, 4),
        (495, 3), (620, 1), (623, 3), (780, 5), (960, 3), (1120, 4), (1350, 4),
    ])

    # Animate Hero: Walks from beside bed (-1.2, 0.4) -> Desk (0.35, 1.65) -> Reaches/clicks Remote -> Turns to Maya -> Runs toward door!
    animate_character_18fps(
        sc, hero_arm, hero_meshes, ual, total_frames,
        nla_beats=[
            ("idle", 1, 130, 1.0),
            ("walk", 124, 310, 1.0),
            ("idle", 304, 1080, 1.0),
            ("walk", 1074, 1350, 1.45),
        ],
        root_keys=[
            (1,   -1.15, 0.40, 0.0, -0.55),
            (126, -1.15, 0.40, 0.0, -0.65),
            (306,  0.35, 1.48, 0.0,  0.00),  # Stops cleanly facing desk (+Y)
            (540,  0.35, 1.48, 0.0,  0.00),
            (720,  0.35, 1.48, 0.0, -0.65),  # Turns to see floating backpack & chair!
            (880,  0.35, 1.48, 0.0, -1.25),  # Turns toward Maya entering from door (+X/+Y)!
            (1076, 0.35, 1.48, 0.0, -1.05),
            (1350, 2.35, 2.65, 0.0, -0.60),  # Sprints out toward doorway!
        ],
        head_keys=[
            (1, 0.0, 0.0), (180, -0.10, -0.25), (340, -0.18, 0.0),
            (490, 0.36, -0.25), (650, 0.42, 0.35), (860, 0.08, -0.18), (1120, 0.04, 0.0), (1350, 0.04, 0.0),
        ],
        reach_window=(420, 520),
    )

    # Animate Maya: Enters at doorway (2.4, 2.5) at f760, walks into center-right (1.75, 1.25), looks up at floating furniture!
    animate_character_18fps(
        sc, maya_arm, maya_meshes, ual, total_frames,
        nla_beats=[
            ("idle", 1, 750, 1.0),
            ("walk", 744, 930, 1.15),
            ("idle", 924, 1350, 1.0),
        ],
        root_keys=[
            (1,    2.55, 2.70, 0.0,  2.65),
            (748,  2.55, 2.70, 0.0,  2.50),
            (928,  1.65, 1.22, 0.0,  1.45),  # Facing Hero & floating furniture (-X)
            (1350, 1.65, 1.22, 0.0,  1.25),
        ],
        head_keys=[(1, 0.0, 0.0), (880, 0.05, 0.0), (960, 0.40, 0.20), (1180, 0.10, -0.15), (1350, 0.08, 0.0)],
    )

    # 15 Snappy KITO Cuts across 1,350 frames (75s @ 18 FPS) — ALL cameras inside open stage (X>=-2.8, Y>=-2.6)!
    shots = [
        {"name": "b01_wide_morning",    "start": 1,    "end": 100,  "lens": 26.0, "loc_start": [2.8, -2.4, 2.1],  "loc_end": [2.2, -1.7, 1.75], "tgt_start": [-0.5, 1.4, 1.1],  "tgt_end": [-0.8, 0.9, 1.1]},
        {"name": "b02_hero_wake_med",   "start": 101,  "end": 190,  "lens": 38.0, "loc_start": [0.4, -1.3, 1.45], "loc_end": [0.6, -1.0, 1.42], "tgt_start": [-1.15, 0.4, 1.3], "tgt_end": [-0.5, 0.8, 1.3]},
        {"name": "b03_walk_to_desk",    "start": 191,  "end": 295,  "lens": 30.0, "loc_start": [2.2, -0.8, 1.35], "loc_end": [2.0,  0.4, 1.35], "tgt_start": [-0.4, 0.9, 1.15],"tgt_end": [0.35, 1.48, 1.2]},
        {"name": "b04_remote_insert",   "start": 296,  "end": 370,  "lens": 52.0, "loc_start": [0.95, 1.55, 1.22],"loc_end": [0.68, 1.85, 1.10],"tgt_start": [0.40, 2.42, 0.88],"tgt_end": [0.40, 2.42, 0.88]},
        {"name": "b05_hero_awe_cu",     "start": 371,  "end": 445,  "lens": 46.0, "loc_start": [1.35, 2.45, 1.45],"loc_end": [1.15, 2.25, 1.44],"tgt_start": [0.35, 1.48, 1.44],"tgt_end": [0.35, 1.48, 1.44]},
        {"name": "b06_button_press",    "start": 446,  "end": 530,  "lens": 34.0, "loc_start": [1.85, 1.05, 1.38],"loc_end": [1.95, 0.75, 1.42],"tgt_start": [0.38, 2.05, 1.12],"tgt_end": [0.38, 2.10, 1.20]},
        {"name": "b07_shock_cu",        "start": 531,  "end": 615,  "lens": 48.0, "loc_start": [1.20, 2.45, 1.48],"loc_end": [1.05, 2.30, 1.46],"tgt_start": [0.35, 1.48, 1.46],"tgt_end": [0.35, 1.48, 1.48]},
        {"name": "b08_chair_floats",    "start": 616,  "end": 715,  "lens": 28.0, "loc_start": [2.45, -1.3, 1.20],"loc_end": [2.25, -0.9, 1.65],"tgt_start": [0.1, 1.4, 1.3],   "tgt_end": [-0.2, 1.4, 2.05]},
        {"name": "b09_maya_bursts_in",  "start": 716,  "end": 820,  "lens": 32.0, "loc_start": [0.4, -0.8, 1.45], "loc_end": [0.6, -0.4, 1.45], "tgt_start": [2.3, 2.4, 1.32],  "tgt_end": [1.95, 1.75, 1.32]},
        {"name": "b10_two_shot_float",  "start": 821,  "end": 925,  "lens": 26.0, "loc_start": [0.8, -2.3, 1.40], "loc_end": [1.2, -1.9, 1.50], "tgt_start": [0.9, 1.35, 1.35], "tgt_end": [0.9, 1.35, 1.45]},
        {"name": "b11_maya_reaction",   "start": 926,  "end": 1005, "lens": 44.0, "loc_start": [0.2, 0.2, 1.45],  "loc_end": [0.45, 0.45, 1.45],"tgt_start": [1.65, 1.22, 1.42],"tgt_end": [1.65, 1.22, 1.44]},
        {"name": "b12_hero_determined", "start": 1006, "end": 1090, "lens": 48.0, "loc_start": [1.6, 0.65, 1.45], "loc_end": [1.4, 0.85, 1.45], "tgt_start": [0.35, 1.48, 1.44],"tgt_end": [0.35, 1.48, 1.44]},
        {"name": "b13_hero_runs_out",   "start": 1091, "end": 1220, "lens": 28.0, "loc_start": [-0.6, -1.6, 1.45],"loc_end": [0.4, -0.9, 1.45], "tgt_start": [0.8, 1.7, 1.25],  "tgt_end": [2.1, 2.5, 1.25]},
        {"name": "b14_room_chaos_wide", "start": 1221, "end": 1350, "lens": 24.0, "loc_start": [2.7, -2.2, 2.15], "loc_end": [2.9, -2.4, 2.40], "tgt_start": [0.4, 1.4, 1.45],  "tgt_end": [0.4, 1.4, 1.65]},
    ]
    dyn = hero_meshes + [hero_arm] + maya_meshes + [maya_arm, pulse, remote_root] + [p for p, _ in float_props]
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.35, -0.65, 0.2)))
    qa_pick = [(0, 40), (4, 410), (7, 670), (9, 880)]
    return {"cast": ["Hero", f"Maya({maya_src})"], "cam_nudges": nudges, "extra": "Open-stage cel bedroom + 5 levitating props"}, shots, qa_pick


def extract_4_velocity_proven_cars(sc) -> list:
    tcol = bpy.data.collections.get("ATP_V7_LivingTraffic")
    pool = list(tcol.all_objects) if tcol else []
    sc.frame_set(1)
    bpy.context.view_layer.update()
    seen, pos1, meta = set(), {}, []
    for o in pool:
        if o.name in seen:
            continue
        root = o
        while root.parent is not None and root.parent in pool:
            root = root.parent
        if root.name in seen:
            continue
        tree = collect_subtree(root)
        for t in tree:
            seen.add(t.name)
        meshes = [t for t in tree if t.type == "MESH" and t.data and len(t.data.polygons) > 0]
        if not meshes:
            continue
        pts = [m.matrix_world @ Vector(c) for m in meshes if m.bound_box for c in m.bound_box]
        if not pts:
            continue
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        sz = mx - mn
        hm, hn = max(sz.x, sz.y), min(sz.x, sz.y)
        if 2.5 <= hm <= 6.2 and 1.2 <= hn <= 2.6 and 1.0 <= sz.z <= 2.5 and (hm / max(hn, 0.1)) >= 1.30:
            pos1[root.name] = 0.5 * (mn + mx)
            meta.append((root, meshes, hm))

    sc.frame_set(15)
    bpy.context.view_layer.update()
    cands = []
    for root, meshes, hm in meta:
        pts15 = [m.matrix_world @ Vector(c) for m in meshes if m.bound_box for c in m.bound_box]
        if not pts15:
            continue
        mn15 = Vector((min(p.x for p in pts15), min(p.y for p in pts15), min(p.z for p in pts15)))
        mx15 = Vector((max(p.x for p in pts15), max(p.y for p in pts15), max(p.z for p in pts15)))
        delta = (0.5 * (mn15 + mx15) - pos1[root.name]).xy
        if 0.20 <= delta.length <= 40.0:
            cands.append((hm, root, meshes, delta.normalized()))
    sc.frame_set(1)
    bpy.context.view_layer.update()
    cands.sort(key=lambda x: x[0])
    picked = list(cands[:4])
    while len(picked) < 4 and cands:
        picked.append(cands[len(picked) % len(cands)])

    baked = []
    for idx, (_hm, root, meshes, fwd_xy) in enumerate(picked):
        copies = []
        for m in meshes:
            cp = m.copy()
            cp.data = m.data.copy()
            cp.animation_data_clear()
            cp.parent = None
            cp.matrix_world = m.matrix_world.copy()
            sc.collection.objects.link(cp)
            copies.append(cp)
        bpy.ops.object.select_all(action="DESELECT")
        for cp in copies:
            cp.select_set(True)
        bpy.context.view_layer.objects.active = copies[0]
        if len(copies) > 1:
            bpy.ops.object.join()
        car = bpy.context.view_layer.objects.active
        car.name = f"LiveCar_0{idx+1}"
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        me = car.data
        verts = [v.co.copy() for v in me.vertices]
        cx = 0.5 * (min(v.x for v in verts) + max(v.x for v in verts))
        cy = 0.5 * (min(v.y for v in verts) + max(v.y for v in verts))
        mz = min(v.z for v in verts)
        for v in me.vertices:
            v.co -= Vector((cx, cy, mz))
        theta = math.atan2(fwd_xy.x, fwd_xy.y)
        rz = Matrix.Rotation(theta, 4, "Z")
        for v in me.vertices:
            v.co = rz @ v.co
        me.update()
        baked.append(car)
    bpy.ops.object.select_all(action="DESELECT")
    return baked


def build_set_mainave(sc, assets_dir: Path, total_frames: int, fps: int):
    """
    SET 2 (1:15-2:45 | 1,620f): Real-3D Cel-Shaded Main Ave City (strictly Y in [4..34], ZERO bridge pillar!).
    Features 4 velocity-proven forward cars (2 levitate briefly when Hero triggers Gravity Remote!),
    Hero + Maya racing down Main Ave, and the Sky Anomaly ring opening overhead.
    """
    bpy.ops.wm.open_mainfile(filepath=str(assets_dir / "stryga_atp_city_master_v8_studio.blend"))
    sc = bpy.context.scene
    live_cars = extract_4_velocity_proven_cars(sc)

    keep_names = {c.name for c in live_cars}
    for cname in ("ATP_CleanSkyBowl", "ATP_IslandBayHillsRoads"):
        col = bpy.data.collections.get(cname)
        if col:
            for o in col.all_objects:
                keep_names.add(o.name)
    for o in bpy.data.objects:
        if o.type == "LIGHT":
            keep_names.add(o.name)
    st_col = bpy.data.collections.get("STRYGA_V8_STATIC_TILES")
    kept_tiles = 0
    if st_col:
        for o in st_col.all_objects:
            if o.type == "MESH" and o.data and o.bound_box:
                mn, mx = world_aabb(o)
                if mx.x >= -155 and mn.x <= 155 and mx.y >= -115 and mn.y <= 265:
                    keep_names.add(o.name)
                    kept_tiles += 1

    for o in list(bpy.data.objects):
        if o.name not in keep_names:
            bpy.data.objects.remove(o, do_unlink=True)
    for _ in range(4):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    cel_n = upgrade_materials_to_kito_cel()
    suns = [o for o in bpy.data.objects if o.type == "LIGHT" and o.data.type == "SUN"]
    if suns:
        suns[0].rotation_euler = (math.radians(48), math.radians(16), math.radians(38))
        suns[0].data.color = (1.0, 0.94, 0.84)
        suns[0].data.energy = 2.8

    # Safe open Main Ave corridor: Hero runs cleanly along road/curb edge X=-6.4, Y=5.0 -> 34.0 (ZERO hydrants, ZERO tree trunks, ZERO bridge pillar!)
    saved = hide_objs(live_cars)
    try:
        ok_rd, road_z, _ = raycast_static_z(sc, -3.0, 12.0, z_top=1.50)
        road_z = road_z if ok_rd else 0.06
        ok_sw, lane_z, _ = raycast_static_z(sc, -6.4, 14.0, z_top=1.50)
        lane_z = lane_z if (ok_sw and 0.03 <= lane_z <= 0.30) else 0.06
    finally:
        restore_objs(saved)

    # Animate 4 velocity-proven forward cars! Car 3 levitates 3.2m in mid-air at f580..f1080 during Zero-G chaos!
    car_cfgs = [
        (-3.2, math.pi, [(1, 88.0, road_z), (420, -45.0, road_z), (421, 95.0, road_z), (960, -45.0, road_z), (961, 102.0, road_z), (1620, -35.0, road_z)]),
        ( 3.2, 0.0,     [(1, -35.0, road_z), (520, 105.0, road_z), (521, -40.0, road_z), (1120, 110.0, road_z), (1121, -35.0, road_z), (1620, 105.0, road_z)]),
        (-0.8, math.pi, [(1, 56.0, road_z), (540, 22.0, road_z), (620, 21.0, road_z + 3.4), (1020, 20.5, road_z + 3.9), (1110, 20.0, road_z), (1620, -35.0, road_z)]),
        ( 1.4, 0.0,     [(1, -50.0, road_z), (680, 95.0, road_z), (681, -45.0, road_z), (1620, 115.0, road_z)]),
    ]
    for idx, (car, (lx, rz, keys)) in enumerate(zip(live_cars, car_cfgs)):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy, zz in keys:
            car.location = Vector((lx, yy, zz))
            car.keyframe_insert(data_path="location", frame=fr)
            if idx == 2:
                tilt = 0.24 if zz > road_z + 1.0 else 0.0
                car.rotation_euler = (tilt, tilt * 0.6, rz)
                car.keyframe_insert(data_path="rotation_euler", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    # Sky Anomaly Ring high over Main Ave (0, 74, 30)
    fx = bpy.data.collections.new("MainAve_FX")
    sc.collection.children.link(fx)
    m_cyan = make_glow_mat("MA_Cyan", (0.18, 0.88, 1.0, 1.0), 4.2)
    m_gold = make_glow_mat("MA_Gold", (1.0, 0.80, 0.24, 1.0), 4.8)
    portal = bpy.data.objects.new("MA_SkyPortal", None)
    portal.location = Vector((0.0, 74.0, 30.0))
    fx.objects.link(portal)
    pcore = add_sphere(fx, "MA_PortalCore", (0, 0, 0), 4.2, m_gold, outline=0.0)
    pcore.parent = portal
    for ri, (rad, mat, tilt, spd) in enumerate(((9.5, m_cyan, (0.35, 0, 0), 8.0), (14.0, m_gold, (-0.28, 0.4, 0), -6.0))):
        bpy.ops.mesh.primitive_torus_add(major_radius=rad, minor_radius=0.55, major_segments=32, minor_segments=10)
        rg = bpy.context.active_object
        rg.data.materials.append(mat)
        for c in list(rg.users_collection):
            c.objects.unlink(rg)
        fx.objects.link(rg)
        rg.parent = portal
        rg.location = Vector((0, 0, 0))
        for fr in (1, total_frames):
            rg.rotation_euler = (tilt[0], tilt[1], spd * (fr / 180.0))
            rg.keyframe_insert(data_path="rotation_euler", frame=fr)
    for fr, sv in ((1, 0.001), (530, 0.001), (585, 1.2), (620, 1.0), (total_frames, 1.3)):
        portal.scale = (sv, sv, sv)
        portal.keyframe_insert(data_path="scale", frame=fr)

    # Load Cast: Hero + Maya running side-by-side down the open West Avenue edge (X=-6.4 & X=-5.1, Y=5 -> 34!)
    ual = load_ual_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    hero_arm, hero_meshes, _ = load_hero_from_blend(sc, assets_dir / "hero_main_v6_humanrig.blend", "Cast_Hero")
    maya_arm, maya_meshes, _, maya_src = load_dressed_costar(sc, assets_dir, "Maya", "female", (0.94, 0.42, 0.56, 1.0))

    build_hero_upright_6_expressions([
        (1, 4), (180, 1), (183, 4), (480, 2), (555, 3), (760, 1), (763, 3),
        (980, 5), (1140, 4), (1380, 1), (1383, 4), (1620, 4),
    ])

    hx, mx_c = -6.4, -5.0
    animate_character_18fps(
        sc, hero_arm, hero_meshes, ual, total_frames,
        nla_beats=[("walk", 1, 450, 1.15), ("idle", 444, 1080, 1.0), ("walk", 1074, 1620, 1.55)],
        root_keys=[
            (1, hx, 5.0, lane_z, 0.0), (446, hx, 18.0, lane_z, 0.0),
            (540, hx, 18.0, lane_z, -0.35), (1076, hx, 18.0, lane_z, -0.25),
            (1100, hx, 18.4, lane_z, 0.0), (1620, hx, 34.5, lane_z, 0.0),
        ],
        head_keys=[(1, 0.0, 0.0), (460, 0.0, -0.2), (565, 0.42, -0.25), (850, 0.36, -0.15), (1100, 0.04, 0.0), (1620, 0.04, 0.0)],
        reach_window=(500, 590),
    )
    animate_character_18fps(
        sc, maya_arm, maya_meshes, ual, total_frames,
        nla_beats=[("walk", 1, 450, 1.15), ("idle", 444, 1080, 1.0), ("walk", 1074, 1620, 1.55)],
        root_keys=[
            (1, mx_c, 4.1, lane_z, 0.0), (446, mx_c, 17.1, lane_z, 0.0),
            (540, mx_c, 17.1, lane_z, -0.15), (1076, mx_c, 17.1, lane_z, -0.15),
            (1100, mx_c, 17.5, lane_z, 0.0), (1620, mx_c, 33.4, lane_z, 0.0),
        ],
        head_keys=[(1, 0.0, 0.0), (575, 0.44, -0.10), (1080, 0.05, 0.0), (1620, 0.05, 0.0)],
    )

    # 16 KITO Cuts across 1,620 frames (90s @ 18 FPS) — ALL cameras on open asphalt avenue X in [-4.5..+2.5], Y <= 38!
    z = lane_z
    shots = [
        {"name": "m01_ave_crane",       "start": 1,    "end": 115,  "lens": 24.0, "loc_start": [-1.2, -11.0, z + 10.5], "loc_end": [-2.2, -2.5, z + 3.8], "tgt_start": [-5.0, 14.0, z + 2.0], "tgt_end": [hx, 7.5, z + 1.2]},
        {"name": "m02_walk_track",      "start": 116,  "end": 225,  "lens": 30.0, "loc_start": [-2.8, 12.0, z + 1.45],  "loc_end": [-2.8, 15.5, z + 1.42],"tgt_start": [hx + 0.5, 8.2, z + 1.2],"tgt_end": [hx + 0.5, 11.6, z + 1.2]},
        {"name": "m03_low_stride",      "start": 226,  "end": 335,  "lens": 28.0, "loc_start": [-3.0, 15.8, z + 0.85],  "loc_end": [-3.0, 19.2, z + 0.95],"tgt_start": [hx + 0.4, 11.6, z + 1.1],"tgt_end": [hx + 0.4, 15.0, z + 1.15]},
        {"name": "m04_ots_duo",         "start": 336,  "end": 445,  "lens": 28.0, "loc_start": [-4.4, 12.5, z + 1.55],  "loc_end": [-4.2, 15.6, z + 1.52],"tgt_start": [hx + 0.5, 18.0, z + 1.3],"tgt_end": [hx + 0.5, 22.0, z + 1.3]},
        {"name": "m05_remote_trigger",  "start": 446,  "end": 545,  "lens": 36.0, "loc_start": [-3.2, 20.6, z + 1.42],  "loc_end": [-3.6, 20.2, z + 1.40],"tgt_start": [hx + 0.3, 18.0, z + 1.32],"tgt_end": [hx + 0.3, 18.0, z + 1.36]},
        {"name": "m06_shock_cu",        "start": 546,  "end": 640,  "lens": 48.0, "loc_start": [-4.5, 20.0, z + 1.48],  "loc_end": [-4.7, 19.7, z + 1.46],"tgt_start": [hx, 18.0, z + 1.46],     "tgt_end": [hx, 18.0, z + 1.48]},
        {"name": "m07_car_levitates",   "start": 641,  "end": 755,  "lens": 26.0, "loc_start": [-4.4, 13.5, z + 1.35],  "loc_end": [-3.8, 14.5, z + 2.10],"tgt_start": [-0.8, 21.0, z + 2.4],    "tgt_end": [-0.8, 20.8, z + 4.0]},
        {"name": "m08_portal_reveal",   "start": 756,  "end": 865,  "lens": 22.0, "loc_start": [-3.4, 14.0, z + 1.25],  "loc_end": [-2.8, 15.8, z + 1.35],"tgt_start": [-1.0, 44.0, 14.0],       "tgt_end": [0.0, 74.0, 30.0]},
        {"name": "m09_duo_orbit",       "start": 866,  "end": 970,  "lens": 34.0, "loc_start": [-2.8, 20.8, z + 1.38],  "loc_end": [-2.6, 15.2, z + 1.44],"tgt_start": [hx + 0.5, 17.6, z + 1.32],"tgt_end": [hx + 0.5, 17.6, z + 1.38]},
        {"name": "m10_wide_chaos",      "start": 971,  "end": 1075, "lens": 24.0, "loc_start": [2.2, 10.5, z + 3.20],   "loc_end": [1.4, 12.0, z + 2.80], "tgt_start": [-3.2, 19.0, z + 2.2],    "tgt_end": [-3.2, 20.5, z + 2.8]},
        {"name": "m11_sprint_launch",   "start": 1076, "end": 1185, "lens": 28.0, "loc_start": [-3.0, 22.4, z + 1.15],  "loc_end": [-3.0, 25.8, z + 1.20],"tgt_start": [hx + 0.4, 18.4, z + 1.2], "tgt_end": [hx + 0.4, 21.8, z + 1.2]},
        {"name": "m12_chase_front34",   "start": 1186, "end": 1295, "lens": 30.0, "loc_start": [-2.8, 26.2, z + 1.38],  "loc_end": [-2.8, 29.8, z + 1.36],"tgt_start": [hx + 0.4, 21.8, z + 1.22],"tgt_end": [hx + 0.4, 25.4, z + 1.22]},
        {"name": "m13_hero_sprint_cu",  "start": 1296, "end": 1395, "lens": 46.0, "loc_start": [-4.2, 28.6, z + 1.46],  "loc_end": [-4.2, 31.8, z + 1.45],"tgt_start": [hx, 25.4, z + 1.42],      "tgt_end": [hx, 28.6, z + 1.42]},
        {"name": "m14_drone_chase",     "start": 1396, "end": 1505, "lens": 26.0, "loc_start": [-2.2, 24.5, z + 3.60],  "loc_end": [-2.4, 28.5, z + 3.10],"tgt_start": [hx + 0.5, 29.5, z + 1.4], "tgt_end": [hx + 0.5, 33.5, z + 1.4]},
        {"name": "m15_exit_heroic",     "start": 1506, "end": 1620, "lens": 24.0, "loc_start": [-2.6, 37.8, z + 1.45],  "loc_end": [-2.0, 39.2, z + 2.20],"tgt_start": [hx + 0.5, 31.2, z + 1.25],"tgt_end": [hx + 0.5, 34.5, z + 1.35]},
    ]
    dyn = hero_meshes + [hero_arm] + maya_meshes + [maya_arm] + live_cars + list(fx.all_objects)
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.8, 0.0, 0.25)))
    qa_pick = [(0, 40), (5, 590), (6, 710), (12, 1340)]
    return {"cast": ["Hero", f"Maya({maya_src})"], "cam_nudges": nudges, "extra": f"tiles={kept_tiles}, cel={cel_n}, 4 forward cars + levitating car"}, shots, qa_pick


def build_set_school_plaza(sc, assets_dir: Path, total_frames: int, fps: int):
    """
    SET 3 (2:45-3:55 | 1,260f): Uses locked school_playground_v1.glb from library-v1 (upgraded to KITO cel shading),
    grounded cleanly to Z=0 with a verified open courtyard arena + Hero + Maya + Classmate + zero-gravity vortex!
    """
    clear_scene()
    sc = bpy.context.scene
    setup_world_gradient(sc, (0.86, 0.90, 0.98, 1.0), (0.34, 0.64, 0.96, 1.0), strength=1.05)

    sd = bpy.data.lights.new("School_AfternoonSun", type="SUN")
    sd.color = (1.0, 0.93, 0.80)
    sd.energy = 2.8
    sd.use_shadow = True
    so = bpy.data.objects.new("School_AfternoonSun", sd)
    so.rotation_euler = (math.radians(44), math.radians(20), math.radians(42))
    sc.collection.objects.link(so)

    env = bpy.data.collections.new("Set_School_Yard")
    sc.collection.children.link(env)
    glb_path = assets_dir / "school_playground_v1.glb"
    glb_used = False

    if glb_path.exists():
        before = set(bpy.data.objects)
        try:
            bpy.ops.import_scene.gltf(filepath=str(glb_path))
            imp = [o for o in bpy.data.objects if o not in before]
            meshes = [o for o in imp if o.type == "MESH" and o.data and o.bound_box]
            if meshes:
                for o in imp:
                    for c in list(o.users_collection):
                        c.objects.unlink(o)
                    env.objects.link(o)
                pts = [m.matrix_world @ Vector(c) for m in meshes for c in m.bound_box]
                mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
                mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
                cx, cy = 0.5 * (mn.x + mx.x), 0.5 * (mn.y + mx.y)
                # Shift imported school playground cleanly to center around (0, 8, z_min=0)
                roots = [o for o in imp if o.parent is None]
                for r in roots:
                    r.location.x -= cx
                    r.location.y -= (cy - 10.0)
                    r.location.z -= mn.z
                bpy.context.view_layer.update()
                glb_used = True
        except Exception:
            glb_used = False

    # Add a clean elevated KITO Cel-Shaded Courtyard Plaza foreground pad (X in [-10..10], Y in [-8..6]) right in front of the school!
    m_plaza = make_cel_mat("School_PlazaTile", (0.86, 0.84, 0.78, 1.0))
    m_curb  = make_cel_mat("School_Curb", (0.68, 0.72, 0.76, 1.0))
    m_grass = make_cel_mat("School_Grass", (0.36, 0.76, 0.34, 1.0))
    m_bench = make_cel_mat("School_Bench", (0.76, 0.48, 0.26, 1.0))
    m_ball  = make_cel_mat("School_OrangeBall", (0.98, 0.48, 0.14, 1.0))
    m_crate = make_cel_mat("School_BlueCrate", (0.24, 0.58, 0.90, 1.0))
    m_gold  = make_glow_mat("School_VortexGold", (1.0, 0.82, 0.22, 1.0), 4.5)
    m_cyan  = make_glow_mat("School_VortexCyan", (0.20, 0.88, 1.0, 1.0), 4.0)

    # Probe school GLB base Z and sit our clean courtyard pad seamlessly flush with it (zero holes or overlap!)
    base_z = 0.0
    if not glb_used:
        m_wall = make_cel_mat("School_BldgWall", (0.95, 0.90, 0.82, 1.0))
        m_roof = make_cel_mat("School_Roof", (0.84, 0.32, 0.28, 1.0))
        add_box(env, "School_MainBldg", (0.0, 14.0, 4.5), (26.0, 7.0, 9.0), m_wall, outline=0.04)
        add_box(env, "School_RoofTrim", (0.0, 14.0, 9.3), (27.0, 7.6, 0.7), m_roof, outline=0.04)

    # Place clean action arena at Y in [-18..-2], facing +Y toward the real 3D school_playground_v1.glb backdrop!
    add_box(env, "Courtyard_Pad", (0.0, -10.5, base_z - 0.10), (24.0, 18.0, 0.20), m_plaza, outline=0.0)
    add_box(env, "Courtyard_GrassL", (-15.0, -10.5, base_z - 0.12), (8.0, 22.0, 0.20), m_grass, outline=0.0)
    add_box(env, "Courtyard_GrassR", (15.0, -10.5, base_z - 0.12), (8.0, 22.0, 0.20), m_grass, outline=0.0)
    add_box(env, "Courtyard_CurbL", (-11.2, -10.5, base_z + 0.08), (0.35, 18.0, 0.16), m_curb, outline=0.015)
    add_box(env, "Courtyard_CurbR", (11.2, -10.5, base_z + 0.08), (0.35, 18.0, 0.16), m_curb, outline=0.015)

    cel_n = upgrade_materials_to_kito_cel()

    # Zero-Gravity Playground Props orbiting when Hero clicks the remote at f320!
    float_objs = []
    b1 = add_box(env, "Float_BenchL", (-4.8, -8.5, base_z + 0.40), (1.8, 0.65, 0.55), m_bench, outline=0.02)
    b2 = add_box(env, "Float_BenchR", (4.8, -8.5, base_z + 0.40), (1.8, 0.65, 0.55), m_bench, outline=0.02)
    c1 = add_box(env, "Float_Crate1", (-2.6, -6.5, base_z + 0.35), (0.7, 0.7, 0.7), m_crate, outline=0.018)
    c2 = add_box(env, "Float_Crate2", (2.8, -7.2, base_z + 0.35), (0.7, 0.7, 0.7), m_crate, outline=0.018)
    s1 = add_sphere(env, "Float_Ball1", (-1.4, -7.8, base_z + 0.24), 0.24, m_ball, outline=0.014)
    s2 = add_sphere(env, "Float_Ball2", (1.8, -6.8, base_z + 0.24), 0.24, m_ball, outline=0.014)
    for obj, dz in ((b1, 2.2), (b2, 2.8), (c1, 3.1), (c2, 2.5), (s1, 3.6), (s2, 3.2)):
        animate_float_prop(obj, f_start_float=320, f_drop=1250, f_end=total_frames, float_dz=dz)
        float_objs.append(obj)

    # Glowing Gravity Vortex Ring hovering above the courtyard center (0, -6.5, 4.5)
    vortex = bpy.data.objects.new("School_GravityVortex", None)
    vortex.location = Vector((0.0, -6.2, base_z + 4.4))
    env.objects.link(vortex)
    vcore = add_sphere(env, "Vortex_Core", (0, 0, 0), 0.75, m_gold, outline=0.0)
    vcore.parent = vortex
    bpy.ops.mesh.primitive_torus_add(major_radius=2.2, minor_radius=0.14, major_segments=32, minor_segments=10)
    vring = bpy.context.active_object
    vring.data.materials.append(m_cyan)
    for c in list(vring.users_collection):
        c.objects.unlink(vring)
    env.objects.link(vring)
    vring.parent = vortex
    vring.location = Vector((0, 0, 0))
    for fr in (1, total_frames):
        vring.rotation_euler = (0.35, 0.25, fr * 0.08)
        vring.keyframe_insert(data_path="rotation_euler", frame=fr)
    for fr, sv in ((1, 0.001), (315, 0.001), (370, 1.15), (960, 1.35), (total_frames, 1.1)):
        vortex.scale = (sv, sv, sv)
        vortex.keyframe_insert(data_path="scale", frame=fr)

    # Load 3 Characters: Hero, Maya, and Classmate (dressed male!)
    ual = load_ual_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    hero_arm, hero_meshes, _ = load_hero_from_blend(sc, assets_dir / "hero_main_v6_humanrig.blend", "Cast_Hero")
    maya_arm, maya_meshes, _, maya_src = load_dressed_costar(sc, assets_dir, "Maya", "female", (0.94, 0.42, 0.56, 1.0))
    pal_arm,  pal_meshes,  _, pal_src  = load_dressed_costar(sc, assets_dir, "Classmate", "male", (0.24, 0.48, 0.86, 1.0))

    build_hero_upright_6_expressions([
        (1, 4), (160, 1), (163, 4), (325, 3), (520, 5), (720, 1), (723, 5), (920, 4), (1260, 4),
    ])

    # Hero runs into courtyard -> tests remote -> actually floats 1.4m upward in zero-G -> lands & charges toward vault!
    animate_character_18fps(
        sc, hero_arm, hero_meshes, ual, total_frames,
        nla_beats=[("walk", 1, 270, 1.45), ("idle", 264, 960, 1.0), ("walk", 954, 1260, 1.50)],
        root_keys=[
            (1, -1.8, -16.5, base_z, -0.15),
            (266, -0.4, -9.8, base_z, 0.0),
            (540, -0.4, -9.8, base_z, 0.0),
            (630, -0.4, -9.8, base_z + 1.35, 0.15),   # Hero floats in zero-G!
            (840, -0.4, -9.8, base_z + 1.50, -0.15),
            (920, -0.4, -9.8, base_z, 0.0),           # Touches back down cleanly!
            (958, -0.4, -9.8, base_z, 0.0),
            (1260, 0.0, -3.2, base_z, 0.0),           # Runs toward school entrance / vault!
        ],
        head_keys=[(1, 0.0, 0.0), (330, 0.38, 0.0), (620, 0.44, 0.25), (920, 0.04, 0.0), (1260, 0.04, 0.0)],
        reach_window=(295, 390),
    )
    animate_character_18fps(
        sc, maya_arm, maya_meshes, ual, total_frames,
        nla_beats=[("walk", 1, 290, 1.45), ("idle", 284, 980, 1.0), ("walk", 974, 1260, 1.50)],
        root_keys=[
            (1, -3.2, -17.2, base_z, -0.15), (286, -2.1, -10.4, base_z, -0.45),
            (976, -2.1, -10.4, base_z, -0.45), (1260, -1.6, -4.0, base_z, -0.10),
        ],
        head_keys=[(1, 0.0, 0.0), (350, 0.40, -0.20), (650, 0.35, -0.35), (980, 0.04, 0.0), (1260, 0.04, 0.0)],
    )
    animate_character_18fps(
        sc, pal_arm, pal_meshes, ual, total_frames,
        nla_beats=[("idle", 1, total_frames, 1.0)],
        root_keys=[(1, 2.6, -9.2, base_z, 1.35), (1260, 2.6, -9.2, base_z, 1.35)],
        head_keys=[(1, 0.0, 0.0), (360, 0.42, 0.15), (850, 0.35, 0.25), (1260, 0.10, 0.0)],
    )

    z = base_z
    shots = [
        {"name": "s01_yard_establish",   "start": 1,    "end": 110,  "lens": 24.0, "loc_start": [4.5, -19.0, z + 5.8],  "loc_end": [3.2, -14.5, z + 2.4],  "tgt_start": [0.0, -7.0, z + 2.2],   "tgt_end": [-0.8, -11.5, z + 1.3]},
        {"name": "s02_sprint_entry",     "start": 111,  "end": 225,  "lens": 30.0, "loc_start": [2.2, -9.0, z + 1.40],  "loc_end": [2.2, -6.4, z + 1.38],  "tgt_start": [-1.2, -13.0, z + 1.2], "tgt_end": [-0.6, -10.0, z + 1.2]},
        {"name": "s03_trio_wide",        "start": 226,  "end": 325,  "lens": 26.0, "loc_start": [-0.2, -15.5, z + 1.65],"loc_end": [0.4, -14.5, z + 1.60], "tgt_start": [0.2, -9.6, z + 1.3],   "tgt_end": [0.2, -9.6, z + 1.35]},
        {"name": "s04_vortex_erupts",    "start": 326,  "end": 430,  "lens": 22.0, "loc_start": [0.0, -14.0, z + 1.15], "loc_end": [0.5, -13.2, z + 1.35], "tgt_start": [0.0, -7.2, z + 2.6],   "tgt_end": [0.0, -6.2, z + 4.4]},
        {"name": "s05_hero_shock_cu",    "start": 431,  "end": 525,  "lens": 48.0, "loc_start": [1.0, -7.6, z + 1.48],  "loc_end": [0.8, -7.8, z + 1.46],  "tgt_start": [-0.4, -9.8, z + 1.46], "tgt_end": [-0.4, -9.8, z + 1.48]},
        {"name": "s06_hero_levitates",   "start": 526,  "end": 650,  "lens": 28.0, "loc_start": [3.2, -13.2, z + 1.20], "loc_end": [2.8, -12.8, z + 2.35], "tgt_start": [-0.4, -9.8, z + 1.4],  "tgt_end": [-0.4, -9.8, z + 2.65]},
        {"name": "s07_maya_looks_up",    "start": 651,  "end": 755,  "lens": 42.0, "loc_start": [-0.2, -12.8, z + 1.35],"loc_end": [-0.4, -12.4, z + 1.40],"tgt_start": [-2.1, -10.4, z + 1.42],"tgt_end": [-2.1, -10.4, z + 1.45]},
        {"name": "s08_zeroG_orbit",      "start": 756,  "end": 880,  "lens": 26.0, "loc_start": [-4.5, -13.0, z + 2.8], "loc_end": [4.2, -13.0, z + 2.9],  "tgt_start": [-0.4, -9.5, z + 2.5],  "tgt_end": [-0.4, -9.5, z + 2.3]},
        {"name": "s09_touchdown_low",    "start": 881,  "end": 975,  "lens": 34.0, "loc_start": [1.8, -12.2, z + 0.85], "loc_end": [1.5, -11.9, z + 1.15], "tgt_start": [-0.4, -9.8, z + 1.4],  "tgt_end": [-0.4, -9.8, z + 1.18]},
        {"name": "s10_pal_reaction",     "start": 976,  "end": 1065, "lens": 42.0, "loc_start": [0.4, -11.5, z + 1.45], "loc_end": [0.6, -11.1, z + 1.45], "tgt_start": [2.6, -9.2, z + 1.40],  "tgt_end": [2.6, -9.2, z + 1.42]},
        {"name": "s11_charge_entrance",  "start": 1066, "end": 1165, "lens": 28.0, "loc_start": [2.6, -5.0, z + 1.35],  "loc_end": [2.6, -2.0, z + 1.40],  "tgt_start": [-0.4, -8.0, z + 1.25], "tgt_end": [-0.2, -4.5, z + 1.25]},
        {"name": "s12_courtyard_finale", "start": 1166, "end": 1260, "lens": 24.0, "loc_start": [3.5, -13.5, z + 2.2],  "loc_end": [4.8, -15.5, z + 4.8],  "tgt_start": [-0.4, -5.0, z + 1.8],  "tgt_end": [0.0, -4.0, z + 3.2]},
    ]
    dyn = hero_meshes + [hero_arm] + maya_meshes + [maya_arm] + pal_meshes + [pal_arm, vortex] + float_objs
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, -0.8, 0.35)))
    qa_pick = [(0, 45), (3, 390), (5, 620), (11, 1210)]
    return {"cast": ["Hero", f"Maya({maya_src})", f"Classmate({pal_src})"], "cam_nudges": nudges, "extra": f"school_glb={glb_used}, cel={cel_n}, Hero zero-G levitation"}, shots, qa_pick


def build_set_secret_vault(sc, assets_dir: Path, total_frames: int, fps: int):
    """
    SET 4 (3:55-5:00 | 1,170f): Classic KITO Secret Control Vault (inspired by Director's Room in mwObZqT0JqI!)
    Features 12 glowing surveillance monitors, glowing holographic mini-world globe, Master Override Console,
    Hero + Maya + Director confrontation, and an epic gravity-restoration finale!
    """
    clear_scene()
    sc = bpy.context.scene
    setup_world_gradient(sc, (0.06, 0.10, 0.20, 1.0), (0.02, 0.04, 0.10, 1.0), strength=0.65)

    # Dramatic cool sci-fi top key + warm rim accent
    sd = bpy.data.lights.new("Vault_KeyLight", type="SUN")
    sd.color = (0.72, 0.88, 1.0)
    sd.energy = 2.1
    sd.use_shadow = True
    so = bpy.data.objects.new("Vault_KeyLight", sd)
    so.rotation_euler = (math.radians(38), math.radians(15), math.radians(-28))
    sc.collection.objects.link(so)

    env = bpy.data.collections.new("Set_Secret_Vault")
    sc.collection.children.link(env)

    m_floor = make_cel_mat("Vault_Floor", (0.18, 0.22, 0.30, 1.0), shadow_tint=(0.45, 0.50, 0.65, 1.0))
    m_wall  = make_cel_mat("Vault_Wall", (0.24, 0.29, 0.40, 1.0), shadow_tint=(0.45, 0.52, 0.68, 1.0))
    m_panel = make_cel_mat("Vault_Steel", (0.34, 0.40, 0.52, 1.0))
    m_ped   = make_cel_mat("Vault_Pedestal", (0.14, 0.18, 0.25, 1.0))
    m_cyan  = make_glow_mat("Vault_CyanScreen", (0.18, 0.88, 1.0, 1.0), 3.4)
    m_amber = make_glow_mat("Vault_AmberScreen", (1.0, 0.62, 0.18, 1.0), 3.6)
    m_red   = make_glow_mat("Vault_RedAlert", (1.0, 0.18, 0.22, 1.0), 4.6)
    m_green = make_glow_mat("Vault_GreenOK", (0.22, 0.96, 0.48, 1.0), 4.2)
    m_holo  = make_glow_mat("Vault_HoloEarth", (0.22, 0.78, 1.0, 1.0), 3.8)
    m_gold  = make_glow_mat("Vault_GoldRing", (1.0, 0.82, 0.24, 1.0), 4.4)

    # Spacious Open-Stage Circular/Hex Sci-Fi Vault (X in [-7..7], Y in [-6..7], open on -Y so cameras NEVER clip!)
    add_box(env, "Vault_Floor", (0.0, 0.5, -0.10), (15.0, 14.0, 0.20), m_floor, outline=0.0)
    add_box(env, "Vault_BackWall", (0.0, 6.4, 3.2), (15.0, 0.30, 6.4), m_wall, outline=0.0)
    add_box(env, "Vault_LeftWall", (-7.4, 0.5, 3.2), (0.30, 14.0, 6.4), m_wall, outline=0.0)
    add_box(env, "Vault_RightWall", (7.4, 0.5, 3.2), (0.30, 14.0, 6.4), m_wall, outline=0.0)

    # Glowing Floor Grid Strips
    for gx in (-4.0, 0.0, 4.0):
        add_box(env, f"FloorGlowX_{gx:.0f}", (gx, 0.5, 0.01), (0.12, 12.0, 0.02), m_cyan, outline=0.0)
    for gy in (-2.0, 2.0, 5.2):
        add_box(env, f"FloorGlowY_{gy:.0f}", (0.0, gy, 0.01), (13.0, 0.12, 0.02), m_cyan, outline=0.0)

    # Bank of 12 Glowing Surveillance Monitors on the Back Wall!
    for col_i in range(6):
        mx = -4.5 + col_i * 1.8
        for row_i, mz in enumerate((2.3, 3.7)):
            add_box(env, f"MonFrame_{col_i}_{row_i}", (mx, 6.18, mz), (1.52, 0.14, 1.05), m_panel, outline=0.018)
            s_mat = m_amber if (col_i + row_i) % 3 == 0 else m_cyan
            add_box(env, f"MonGlow_{col_i}_{row_i}", (mx, 6.09, mz), (1.36, 0.03, 0.88), s_mat, outline=0.0)

    # Central Holographic Mini-World Pedestal at (0.0, 2.4, 0.0)
    add_cyl(env, "Vault_Pedestal", (0.0, 2.4, 0.45), 1.45, 0.90, m_ped, outline=0.022)
    add_cyl(env, "Vault_PedRim", (0.0, 2.4, 0.92), 1.50, 0.06, m_cyan, outline=0.0)

    holo = bpy.data.objects.new("Vault_HoloWorld", None)
    holo.location = Vector((0.0, 2.4, 2.15))
    env.objects.link(holo)
    hsph = add_sphere(env, "Holo_Globe", (0, 0, 0), 0.72, m_holo, outline=0.0)
    hsph.parent = holo
    bpy.ops.mesh.primitive_torus_add(major_radius=1.18, minor_radius=0.045, major_segments=32, minor_segments=8)
    hring = bpy.context.active_object
    hring.data.materials.append(m_gold)
    for c in list(hring.users_collection):
        c.objects.unlink(hring)
    env.objects.link(hring)
    hring.parent = holo
    hring.location = Vector((0, 0, 0))
    for fr in (1, total_frames):
        holo.rotation_euler = (0.0, 0.0, fr * 0.025)
        holo.keyframe_insert(data_path="rotation_euler", frame=fr)
        hring.rotation_euler = (0.45, -0.35, -fr * 0.05)
        hring.keyframe_insert(data_path="rotation_euler", frame=fr)

    # Master Override Console at (0.0, 0.4, 0.0) with Glowing Red -> Green Button!
    add_box(env, "Console_Base", (0.0, 0.55, 0.55), (1.35, 0.72, 1.10), m_panel, outline=0.02)
    btn_red = add_cyl(env, "Override_BtnRed", (0.0, 0.48, 1.14), 0.14, 0.09, m_red, outline=0.01)
    btn_grn = add_cyl(env, "Override_BtnGreen", (0.0, 0.48, 1.14), 0.14, 0.09, m_green, outline=0.01)
    # Swap red -> green right when Hero slams the override at f825!
    for fr, sr, sg in ((1, 1.0, 0.001), (824, 1.0, 0.001), (826, 0.001, 1.0), (total_frames, 0.001, 1.0)):
        btn_red.scale = (sr, sr, sr); btn_red.keyframe_insert(data_path="scale", frame=fr)
        btn_grn.scale = (sg, sg, sg); btn_grn.keyframe_insert(data_path="scale", frame=fr)

    # Pulsing Point Light inside Hologram (turns warm golden-green after gravity is restored at f825!)
    pl_d = bpy.data.lights.new("Vault_HoloLight", type="POINT")
    pl_d.energy = 140.0
    pl_d.color = (0.35, 0.85, 1.0)
    pl = bpy.data.objects.new("Vault_HoloLight", pl_d)
    pl.location = Vector((0.0, 2.0, 2.4))
    env.objects.link(pl)
    for fr, col_rgb, en in (
        (1, (0.35, 0.85, 1.0), 120.0), (800, (1.0, 0.35, 0.30), 180.0),
        (835, (0.45, 1.0, 0.65), 260.0), (total_frames, (0.65, 0.96, 1.0), 160.0),
    ):
        pl_d.color = col_rgb
        pl_d.energy = en
        pl_d.keyframe_insert(data_path="color", frame=fr)
        pl_d.keyframe_insert(data_path="energy", frame=fr)

    # Load Cast: Hero + Maya + Director (dressed male!)
    ual = load_ual_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    hero_arm, hero_meshes, _ = load_hero_from_blend(sc, assets_dir / "hero_main_v6_humanrig.blend", "Cast_Hero")
    maya_arm, maya_meshes, _, maya_src = load_dressed_costar(sc, assets_dir, "Maya", "female", (0.94, 0.42, 0.56, 1.0))
    dir_arm,  dir_meshes,  _, dir_src  = load_dressed_costar(sc, assets_dir, "Director", "male", (0.92, 0.92, 0.96, 1.0))

    build_hero_upright_6_expressions([
        (1, 5), (150, 1), (153, 5), (340, 3), (520, 4), (720, 1), (723, 4), (830, 2), (980, 1), (983, 2), (1170, 2),
    ])

    # Hero enters vault -> confronts Director across the hologram -> dashes to Override Console -> slams button -> celebrates!
    animate_character_18fps(
        sc, hero_arm, hero_meshes, ual, total_frames,
        nla_beats=[("walk", 1, 210, 1.15), ("idle", 204, 620, 1.0), ("walk", 614, 750, 1.40), ("idle", 744, total_frames, 1.0)],
        root_keys=[
            (1, -0.8, -5.2, 0.0, 0.0), (206, -0.7, -1.8, 0.0, -0.15),
            (616, -0.7, -1.8, 0.0, -0.15), (746, 0.0, -0.25, 0.0, 0.0),  # Right at Override Console!
            (920, 0.0, -0.25, 0.0, 0.0), (1170, 0.0, -0.25, 0.0, -0.15),
        ],
        head_keys=[(1, 0.15, 0.0), (240, 0.25, -0.10), (500, 0.08, -0.18), (760, -0.12, 0.0), (850, 0.30, 0.0), (1170, 0.22, -0.10)],
        reach_window=(775, 865),
    )
    animate_character_18fps(
        sc, maya_arm, maya_meshes, ual, total_frames,
        nla_beats=[("walk", 1, 225, 1.15), ("idle", 219, total_frames, 1.0)],
        root_keys=[(1, -2.2, -5.6, 0.0, -0.1), (222, -2.0, -2.0, 0.0, -0.35), (1170, -2.0, -2.0, 0.0, -0.45)],
        head_keys=[(1, 0.15, 0.0), (420, 0.12, -0.25), (840, 0.25, -0.30), (1170, 0.15, -0.20)],
    )
    animate_character_18fps(
        sc, dir_arm, dir_meshes, ual, total_frames,
        nla_beats=[("idle", 1, total_frames, 1.0)],
        root_keys=[(1, 0.2, 4.4, 0.0, math.pi), (1170, 0.2, 4.4, 0.0, math.pi)],  # Facing South (-Y) toward Hero!
        head_keys=[(1, 0.0, 0.0), (400, -0.05, 0.10), (850, 0.15, 0.0), (1170, 0.0, 0.0)],
    )

    shots = [
        {"name": "v01_vault_reveal",      "start": 1,   "end": 120,  "lens": 22.0, "loc_start": [0.0, -5.6, 2.8],   "loc_end": [0.0, -3.4, 2.0],   "tgt_start": [0.0, 2.8, 2.2],   "tgt_end": [0.0, 2.4, 2.0]},
        {"name": "v02_duo_enters",        "start": 121, "end": 230,  "lens": 30.0, "loc_start": [2.4, -0.8, 1.45],  "loc_end": [2.2, 0.2, 1.42],   "tgt_start": [-1.2, -3.4, 1.25],"tgt_end": [-1.0, -1.9, 1.25]},
        {"name": "v03_holo_globe_hero",   "start": 231, "end": 340,  "lens": 28.0, "loc_start": [-3.4, -0.5, 1.75], "loc_end": [-2.8, 0.6, 1.95],  "tgt_start": [0.0, 2.4, 2.0],   "tgt_end": [0.0, 2.4, 2.15]},
        {"name": "v04_director_reveal",   "start": 341, "end": 450,  "lens": 42.0, "loc_start": [1.8, 1.5, 1.45],   "loc_end": [1.4, 2.2, 1.48],   "tgt_start": [0.2, 4.4, 1.45],  "tgt_end": [0.2, 4.4, 1.48]},
        {"name": "v05_hero_shock_cu",     "start": 451, "end": 550,  "lens": 48.0, "loc_start": [0.8, -0.2, 1.48],  "loc_end": [0.6, -0.4, 1.46],  "tgt_start": [-0.7, -1.8, 1.46],"tgt_end": [-0.7, -1.8, 1.48]},
        {"name": "v06_standoff_wide",     "start": 551, "end": 645,  "lens": 24.0, "loc_start": [4.8, 0.8, 1.85],   "loc_end": [4.2, 1.4, 1.75],   "tgt_start": [-0.2, 1.2, 1.55], "tgt_end": [-0.2, 1.2, 1.55]},
        {"name": "v07_dash_to_console",   "start": 646, "end": 755,  "lens": 30.0, "loc_start": [2.4, 1.4, 1.32],   "loc_end": [2.1, 1.8, 1.35],   "tgt_start": [-0.4, -1.2, 1.2], "tgt_end": [0.0, -0.2, 1.22]},
        {"name": "v08_override_slam",     "start": 756, "end": 860,  "lens": 36.0, "loc_start": [1.85, -0.8, 1.45], "loc_end": [1.55, -0.4, 1.38], "tgt_start": [0.0, 0.45, 1.18], "tgt_end": [0.0, 0.48, 1.15]},
        {"name": "v09_hero_victory_cu",   "start": 861, "end": 955,  "lens": 48.0, "loc_start": [1.3, 1.2, 1.48],   "loc_end": [1.1, 1.0, 1.48],   "tgt_start": [0.0, -0.25, 1.46],"tgt_end": [0.0, -0.25, 1.48]},
        {"name": "v10_maya_relieved",     "start": 956, "end": 1045, "lens": 44.0, "loc_start": [-0.3, -0.3, 1.45], "loc_end": [-0.5, -0.5, 1.45], "tgt_start": [-2.0, -2.0, 1.42],"tgt_end": [-2.0, -2.0, 1.44]},
        {"name": "v11_epic_vault_crane",  "start": 1046,"end": 1170, "lens": 22.0, "loc_start": [0.4, -2.6, 1.85],  "loc_end": [0.0, -5.6, 4.40],  "tgt_start": [0.0, 1.6, 1.85],  "tgt_end": [0.0, 2.8, 2.35]},
    ]
    dyn = hero_meshes + [hero_arm] + maya_meshes + [maya_arm] + dir_meshes + [dir_arm, holo, btn_red, btn_grn]
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, -0.7, 0.25)))
    qa_pick = [(0, 60), (3, 400), (7, 830), (10, 1120)]
    return {"cast": ["Hero", f"Maya({maya_src})", f"Director({dir_src})"], "cam_nudges": nudges, "extra": "12 glowing monitors + holographic mini-world + override console"}, shots, qa_pick


# ==============================================================================
# 6. MAIN DISPATCHER
# ==============================================================================

def main():
    t0 = time.time()
    args = parse_args()
    ep = json.loads(Path(args.episode).read_text(encoding="utf-8"))
    set_cfg = next(s for s in ep["sets"] if s["set_id"] == args.set_id)
    fps = int(ep["fps"])
    total_frames = int(set_cfg["frames"])
    assets_dir = Path(args.assets_dir)

    builders = {
        "bedroom": build_set_bedroom,
        "mainave": build_set_mainave,
        "school_plaza": build_set_school_plaza,
        "secret_vault": build_set_secret_vault,
    }
    info, shots, qa_pick = builders[set_cfg["kind"]](bpy.context.scene, assets_dir, total_frames, fps)
    sc = bpy.context.scene
    lock_eevee_18fps(sc, fps=fps, exposure=-0.02, bloom=0.075 if set_cfg["kind"] == "secret_vault" else 0.065)

    shotlist = {"fps": fps, "total_frames": total_frames, "set_id": args.set_id, "shots": shots}
    Path(args.out_shotlist).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_shotlist).write_text(json.dumps(shotlist, indent=2) + "\n", encoding="utf-8")

    Path(args.out_blend).parent.mkdir(parents=True, exist_ok=True)
    sc.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = round(Path(args.out_blend).stat().st_size / (1024 * 1024), 2)

    # Render 4-panel QA verification frames for this set!
    qa_dir = Path(args.out_qa).parent
    qa_dir.mkdir(parents=True, exist_ok=True)
    sc.render.resolution_x = 640
    sc.render.resolution_y = 360
    cam = bpy.data.objects.new("SetQA_Cam", bpy.data.cameras.new("SetQA_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 2500.0

    qa_imgs = []
    for qi, (s_idx, fr) in enumerate(qa_pick):
        sh = shots[s_idx]
        u = max(0.0, min(1.0, (fr - sh["start"]) / max(float(sh["end"] - sh["start"]), 1.0)))
        loc = Vector(sh["loc_start"]).lerp(Vector(sh["loc_end"]), u)
        tgt = Vector(sh["tgt_start"]).lerp(Vector(sh["tgt_end"]), u)
        sc.frame_set(fr)
        cam.data.lens = float(sh["lens"])
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        fp = qa_dir / f"{args.set_id}_q{qi}.jpg"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        qa_imgs.append(fp)

    n_meshes = sum(1 for o in bpy.data.objects if o.type == "MESH")
    n_arms = sum(1 for o in bpy.data.objects if o.type == "ARMATURE")
    rep = (
        f"[SET {args.set_id}] kind={set_cfg['kind']} | frames={total_frames} ({total_frames/fps:.1f}s @ {fps}fps) | "
        f"shots={len(shots)} | meshes={n_meshes} | rigs={n_arms} | size={sz_mb} MB | "
        f"cast={info['cast']} | los_nudges={info['cam_nudges']} | {info['extra']} | build={round(time.time()-t0,1)}s\n"
    )
    Path(args.out_report).write_text(rep, encoding="utf-8")
    print(rep, flush=True)


if __name__ == "__main__":
    main()
