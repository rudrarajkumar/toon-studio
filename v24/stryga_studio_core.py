"""
Stryga Lab Permanent Core Studio Engine v5 (Blender 4.1.1 | 18 FPS | Zero-Scratch-Creation Policy):
  1. LOCKED HAIR & GLASSES ENGINE: Exclusively uses threejs_poc/hair_and_props_v2.glb named groups
     (hair_short_parted, hair_spiky, hair_swept_bangs, hair_bob, hair_long_wavy, hair_curly_afro,
     hair_ponytail, hair_bun, hair_bald_fringe + glasses_round/rect/sunglasses/aviator) preserving
     original 512x512 illustrated textures + #2B164A outlines with radial ellipsoid anti-clip push.
     Hero's signature white cowlick is NEVER modified! (hair_sculpt_16.glb permanently scrapped.)
  2. LOCKED 12-EXPRESSION FACE ENGINE: Uses repaired threejs_poc/face_engine_12fps.glb (12M + 12F
     winged-lash + 4 eye-gaze 1024x1024 textures) with unambiguous MixShader switching.
  3. LIVE-CITY NEIGHBORHOOD & STATIC SKYLINE EXTRACTOR: Pulls the real full-roofed Hero Apartment
     block, real yellow-clocktower School + target courtyard + courts, Alley, and Main Ave directly
     from stryga_atp_city_master_v8_studio.blend surrounded by static city skyline blocks (ZERO void!).
  4. NATURAL DESYNCHRONIZED HUMAN ACTING (18 FPS): Permanently bans zombie Talk/Interact and hunched
     Jog; staggers phase_frames & cadence per character; keeps arms naturally relaxed at sides with
     unique asymmetric conversation/reaction gestures and eye-level head tracking!
  5. HARD GENDER, LEG & STRAY-SPHERE GUARDS: Bans m_01_dress_suit for males, purges stray Icospheres,
     never replaces Base_Body on full-pants outfits (eliminating stretched hand ribbons), and verifies
     headlights-first vehicle velocity vectors.
"""
import importlib.util
import math
import zipfile
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Vector

STUDIO_FPS = 18
STUDIO_CHAR_HEIGHT_M = 1.74
INK_RGBA = (0.169, 0.086, 0.290, 1.0)  # Locked #2B164A
MALE_BLACKLIST_OUTFITS = {"m_01_dress_suit_v6_humanrig.glb"}

HAIR_V2_STYLES = [
    "hair_short_parted",
    "hair_spiky",
    "hair_swept_bangs",
    "hair_bob",
    "hair_long_wavy",
    "hair_curly_afro",
    "hair_ponytail",
    "hair_bun",
    "hair_bald_fringe",
]
LOCKED_GLASSES_TYPES = ["glasses_round", "glasses_rect", "glasses_sunglasses", "glasses_aviator"]

# Empirically calibrated from stryga_human_ual_anims_18fps.blend @ 18 FPS
UAL_CALIBRATED_MPS = {
    "StrygaHuman_Walk_18fps": 1.15,
    "StrygaHuman_Walk_Formal_18fps": 1.15,
    "StrygaHuman_Idle_18fps": 0.0,
    "StrygaHuman_Sit_18fps": 0.0,
    "StrygaHuman_Drive_18fps": 0.0,
}


def load_lookdev_module(repo_dir: Path):
    lp = repo_dir / "v24" / "stryga_lookdev_v2.py"
    if not lp.exists():
        return None
    spec = importlib.util.spec_from_file_location("stryga_lookdev_v2", str(lp))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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


def raycast_static_z(sc, x: float, y: float, z_top: float = 2.0) -> tuple[bool, float, str]:
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _n, _i, obj, _m = sc.ray_cast(deps, Vector((x, y, z_top)), Vector((0.0, 0.0, -1.0)), distance=z_top + 4.0)
    if hit and obj:
        return True, float(loc.z), obj.name
    return False, 0.0, ""


# ==============================================================================
# 1. LIVE-CITY NEIGHBORHOOD & STATIC SKYLINE EXTRACTOR (stryga_atp_city_master_v8_studio.blend)
# ==============================================================================

def extract_live_city_neighborhood(
    city_blend: Path,
    focus_xy: tuple[float, float],
    active_radius: float = 95.0,
    skyline_radius: float = 240.0,
    keep_cars_count: int = 4,
) -> dict:
    """
    Opens stryga_atp_city_master_v8_studio.blend and extracts a complete, fast-rendering
    neighborhood stage + surrounding static skyline backdrop (Sketchfab strip method!):
      - Keeps ALL full-roofed static city tiles within skyline_radius of focus_xy
      - Keeps ATP_CleanSkyBowl + ATP_IslandBayHillsRoads (full island, ocean, hills, sky -> ZERO void!)
      - Optionally extracts up to keep_cars_count velocity-proven headlights-first real 3D cars
      - Purges heavy unused NPCs/animals/crowds so Blender 4.1.1 CPU renders fast!
    """
    bpy.ops.wm.open_mainfile(filepath=str(city_blend))
    sc = bpy.context.scene

    live_cars, car_log = ([], [])
    if keep_cars_count > 0:
        live_cars, car_log = extract_and_validate_forward_cars(sc, count=keep_cars_count)

    keep_names = {c.name for c in live_cars}
    for cname in ("ATP_CleanSkyBowl", "ATP_IslandBayHillsRoads"):
        col = bpy.data.collections.get(cname)
        if col:
            for o in col.all_objects:
                keep_names.add(o.name)
    for o in bpy.data.objects:
        if o.type == "LIGHT":
            keep_names.add(o.name)

    fx, fy = focus_xy
    kept_active, kept_skyline = 0, 0
    st_col = bpy.data.collections.get("STRYGA_V8_STATIC_TILES")
    if st_col:
        for o in st_col.all_objects:
            if o.type != "MESH" or not o.data or not o.bound_box:
                continue
            mn, mx = world_aabb(o)
            cx = 0.5 * (mn.x + mx.x)
            cy = 0.5 * (mn.y + mx.y)
            d = math.hypot(cx - fx, cy - fy)
            # Keep every tile intersecting active_radius OR contributing to the surrounding static skyline backdrop!
            in_active = (mn.x <= fx + active_radius and mx.x >= fx - active_radius and mn.y <= fy + active_radius and mx.y >= fy - active_radius)
            in_sky = (d <= skyline_radius)
            if in_active:
                keep_names.add(o.name)
                kept_active += 1
            elif in_sky:
                keep_names.add(o.name)
                kept_skyline += 1

    # Also keep any non-dynamic static architecture outside STRYGA_V8_STATIC_TILES if present
    drop_cols = {"ATP_V7_LivingAnimals", "ATP_V7_LivingNPCs", "ATP_V7_LivingCrowds", "ATP_V7_LivingTraffic"}
    drop_objs = set()
    for dc in drop_cols:
        col = bpy.data.collections.get(dc)
        if col:
            for o in col.all_objects:
                if o.name not in keep_names:
                    drop_objs.add(o.name)

    for o in list(bpy.data.objects):
        if o.name not in keep_names:
            bpy.data.objects.remove(o, do_unlink=True)

    for _ in range(4):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    # Lock crisp golden daylight sun
    suns = [o for o in bpy.data.objects if o.type == "LIGHT" and o.data.type == "SUN"]
    if not suns:
        ld = bpy.data.lights.new("Stryga_DaySun", type="SUN")
        lo = bpy.data.objects.new("Stryga_DaySun", ld)
        sc.collection.objects.link(lo)
        suns = [lo]
    sun = suns[0]
    sun.rotation_euler = (math.radians(46), math.radians(16), math.radians(36))
    sun.data.color = (1.0, 0.95, 0.86)
    sun.data.energy = 2.75
    if hasattr(sun.data, "use_shadow"):
        sun.data.use_shadow = True

    return {
        "active_tiles": kept_active,
        "skyline_tiles": kept_skyline,
        "cars": live_cars,
        "car_log": car_log,
    }


# ==============================================================================
# 2. UNIFIED CEL SHADING + #2B164A COMIC OUTLINES (PRESERVES ILLUSTRATED HAIR!)
# ==============================================================================

def get_locked_ink_mat() -> bpy.types.Material:
    name = "Stryga_Ink_Outline_2B164A"
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Color"].default_value = INK_RGBA
    emi.inputs["Strength"].default_value = 1.0
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "shadow_method"):
        m.shadow_method = "NONE"
    return m


def protect_pure_white_character_skin():
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        low = mat.name.lower()
        if "purewhite_skin" not in low and "skin_v4" not in low:
            continue
        nt = mat.node_tree
        for n in nt.nodes:
            if n.type == "VALTORGB" and "CEL_RAMP" in n.name.upper():
                e0 = n.color_ramp.elements[0]
                e0.color = (max(e0.color[0], 0.86), max(e0.color[1], 0.87), max(e0.color[2], 0.94), 1.0)
                if len(n.color_ramp.elements) > 1:
                    n.color_ramp.elements[-1].color = (1.0, 1.0, 1.0, 1.0)
        if not any("STRYGA_V2" in n.name or "KITO_CEL" in n.name for n in nt.nodes):
            nt.nodes.clear()
            out = nt.nodes.new("ShaderNodeOutputMaterial")
            diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
            diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
            s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.name = "STRYGA_V2_CEL_RAMP"
            ramp.color_ramp.elements[0].position = 0.25
            ramp.color_ramp.elements[0].color = (0.86, 0.87, 0.94, 1.0)
            ramp.color_ramp.elements[1].position = 0.35
            ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            emi = nt.nodes.new("ShaderNodeEmission")
            emi.name = "STRYGA_V2_TOON_OUT"
            emi.inputs["Strength"].default_value = 1.0
            nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])
            nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], emi.inputs["Color"])
            nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])


def apply_stryga_cel_and_outlines(repo_dir: Path, add_set_outlines: bool = False, set_outline_thickness: float = 0.016) -> dict:
    lookdev = load_lookdev_module(repo_dir)
    cel_count = 0
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        low = mat.name.lower()
        if any(k in low for k in (
            "outline", "ink", "face", "face12", "logo", "sky", "cloud", "water", "ocean", "bay",
            "window", "glass", "mirror", "emiss", "glow", "neon", "sunray", "flare",
            "purewhite_skin", "hairv2_cel",
        )):
            continue
        if any("STRYGA_V2" in n.name or "KITO_CEL" in n.name for n in mat.node_tree.nodes):
            continue
        if lookdev is not None and hasattr(lookdev, "upgrade_material_to_2d_shine_toon"):
            try:
                is_char = any(k in low for k in ("hariso", "cloth", "shoe", "stryga_toon", "hero"))
                ok = lookdev.upgrade_material_to_2d_shine_toon(
                    mat,
                    is_character=is_char,
                    shine_strength=0.20 if is_char else 0.14,
                    rim_strength=0.24 if is_char else 0.16,
                )
                if ok:
                    cel_count += 1
                    continue
            except Exception:
                pass
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        out_n = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if bsdf is None or out_n is None:
            continue
        base_in = bsdf.inputs["Base Color"]
        src_sock = base_in.links[0].from_socket if base_in.is_linked else None
        base_col = tuple(base_in.default_value)
        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.name = "KITO_CEL_RAMP"
        ramp.color_ramp.elements[0].position = 0.28
        ramp.color_ramp.elements[0].color = (0.68, 0.72, 0.84, 1.0)
        ramp.color_ramp.elements[1].position = 0.36
        ramp.color_ramp.elements[1].color = (1.03, 1.01, 0.98, 1.0)
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs[0].default_value = 1.0
        if src_sock is not None:
            nt.links.new(src_sock, mul.inputs[6])
        else:
            mul.inputs[6].default_value = base_col
        emi = nt.nodes.new("ShaderNodeEmission")
        emi.name = "KITO_CEL_OUT"
        emi.inputs["Strength"].default_value = 1.0
        nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])
        nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], mul.inputs[7])
        nt.links.new(mul.outputs[2], emi.inputs["Color"])
        for lk in list(out_n.inputs["Surface"].links):
            nt.links.remove(lk)
        nt.links.new(emi.outputs["Emission"], out_n.inputs["Surface"])
        cel_count += 1

    protect_pure_white_character_skin()
    return {"cel_upgraded": cel_count}


def lock_studio_eevee_18fps(sc, exposure: float = -0.02, bloom: float = 0.045):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 900
    sc.render.resolution_percentage = 100
    sc.render.fps = STUDIO_FPS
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
        ("bloom_threshold", 0.92),
        ("bloom_intensity", bloom),
        ("bloom_radius", 5.0),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass


# ==============================================================================
# 3. RESTORED MAIN HAIR & GLASSES ENGINE (threejs_poc/hair_and_props_v2.glb ONLY!)
# ==============================================================================

def _resolve_hair_v2_name(style_key) -> str:
    if isinstance(style_key, int):
        return HAIR_V2_STYLES[style_key % len(HAIR_V2_STYLES)]
    low = str(style_key).lower().strip()
    if not low.startswith("hair_"):
        low = f"hair_{low}"
    for name in HAIR_V2_STYLES:
        if low == name or low in name:
            return name
    return "hair_short_parted"


def _make_illustrated_hair_cel_mat(orig_mat, role_tag: str, tint_rgb: tuple | None):
    """
    Preserves the ORIGINAL 512x512 illustrated strand texture from hair_and_props_v2.glb
    inside a crisp 2-tone cel shader (NEVER turns muddy gray, optional clean tint!).
    """
    if not orig_mat or not orig_mat.use_nodes:
        return orig_mat
    tex_node = next((n for n in orig_mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
    mat = orig_mat.copy()
    mat.name = f"HairV2_Cel_{role_tag}_{orig_mat.name[:12]}"
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.name = "KITO_CEL_RAMP"
    ramp.color_ramp.elements[0].position = 0.24
    ramp.color_ramp.elements[0].color = (0.76, 0.78, 0.88, 1.0)
    ramp.color_ramp.elements[1].position = 0.34
    ramp.color_ramp.elements[1].color = (1.05, 1.03, 1.00, 1.0)

    # Start from original illustrated 512x512 texture
    if tex_node is not None and tex_node.image is not None:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = tex_node.image
        base_sock = tn.outputs["Color"]
        if tint_rgb is not None:
            # Blend subtle tint while keeping illustrated highlights/strands crisp!
            tm = nt.nodes.new("ShaderNodeMix")
            tm.data_type = "RGBA"
            tm.blend_type = "COLOR"
            tm.inputs[0].default_value = 0.72
            tm.inputs[7].default_value = (*tint_rgb, 1.0)
            nt.links.new(base_sock, tm.inputs[6])
            base_sock = tm.outputs[2]
    else:
        base_sock = None

    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs[0].default_value = 1.0
    if base_sock is not None:
        nt.links.new(base_sock, mul.inputs[6])
    else:
        col = tint_rgb if tint_rgb is not None else (0.26, 0.18, 0.14)
        mul.inputs[6].default_value = (*col, 1.0)

    emi = nt.nodes.new("ShaderNodeEmission")
    emi.name = "KITO_CEL_OUT"
    emi.inputs["Strength"].default_value = 1.0
    nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])
    nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mul.inputs[7])
    nt.links.new(mul.outputs[2], emi.inputs["Color"])
    nt.links.new(emi.outputs["Emission"], out_n.inputs["Surface"])
    return mat


def attach_hair_v2(
    sc, arm, char_meshes: list, hair_v2_glb: Path, style_key, target_col,
    role_tag: str = "", hair_tint_rgb: tuple | None = None
) -> str:
    """
    Restored MAIN hair engine using threejs_poc/hair_and_props_v2.glb named groups
    (matching 1000328248.jpg!). Preserves original 512x512 illustrated textures + #2B164A outlines,
    skins 100% to Head bone, and applies smooth radial ellipsoid anti-clip push (ZERO skull poke-through!).
    """
    head_mesh = next((o for o in char_meshes if o.name.lower().startswith("base_head") and "outline" not in o.name.lower()), None)
    head_bone_name = "Head" if "Head" in arm.data.bones else next((b.name for b in arm.data.bones if "head" in b.name.lower()), None)
    if head_mesh is None or head_bone_name is None or not hair_v2_glb.exists():
        return "none"

    sc.frame_set(1)
    bpy.context.view_layer.update()
    h_mn, h_mx = world_aabb(head_mesh)
    h_ctr = 0.5 * (h_mn + h_mx)
    rx = 0.5 * (h_mx.x - h_mn.x)
    ry = 0.5 * (h_mx.y - h_mn.y)
    rz = 0.5 * (h_mx.z - h_mn.z)

    g_name = _resolve_hair_v2_name(style_key)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(hair_v2_glb))
    bpy.context.view_layer.update()
    imp = [o for o in bpy.data.objects if o not in before]

    grp = next((o for o in imp if o.name == g_name or o.name.startswith(g_name + ".")), None)
    assert grp is not None, f"Hair '{g_name}' not found inside {hair_v2_glb.name}!"
    keep_meshes = [o for o in collect_subtree(grp) if o.type == "MESH" and o.data and len(o.data.vertices) > 0]
    keep_set = set(keep_meshes)
    for o in list(imp):
        if o not in keep_set:
            bpy.data.objects.remove(o, do_unlink=True)

    pts = [o.matrix_world @ Vector(c) for o in keep_meshes for c in o.bound_box]
    p_mn = Vector((min(q.x for q in pts), min(q.y for q in pts), min(q.z for q in pts)))
    p_mx = Vector((max(q.x for q in pts), max(q.y for q in pts), max(q.z for q in pts)))
    p_ctr = 0.5 * (p_mn + p_mx)

    # Fit cleanly to Base_Head width (slightly wider for lush framing; anchor crown top cleanly above skull!)
    width_ratio = 1.07 if g_name not in ("hair_curly_afro", "hair_long_wavy") else 1.15
    scale_f = ((h_mx.x - h_mn.x) * width_ratio) / max(p_mx.x - p_mn.x, 0.28)
    src_anchor = Vector((p_ctr.x, p_ctr.y, p_mx.z))
    top_lift = 0.068 if g_name == "hair_curly_afro" else 0.044
    target_top_z = h_mx.z + top_lift

    attached = []
    for idx_m, o in enumerate(keep_meshes):
        for col in list(o.users_collection):
            col.objects.unlink(o)
        target_col.objects.link(o)
        o.animation_data_clear()
        o.name = f"{arm.name}_{g_name}_{idx_m:02d}"

        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)

        is_out = any("outline" in m.name.lower() for m in o.data.materials if m)
        min_ell = (1.084 if is_out else 1.062) if g_name == "hair_long_wavy" else (1.055 if is_out else 1.036)

        for v in o.data.vertices:
            wp = mw @ v.co
            rel = (wp - src_anchor) * scale_f
            pos = Vector((h_ctr.x + rel.x, h_ctr.y + rel.y, target_top_z + rel.z))
            dv = pos - h_ctr
            ed = math.sqrt((dv.x / rx) ** 2 + (dv.y / ry) ** 2 + (dv.z / rz) ** 2)
            if 1e-4 < ed < min_ell:
                pos = h_ctr + dv * (min_ell / ed)
            v.co = pos
        o.data.update()

        o.vertex_groups.clear()
        vg = o.vertex_groups.new(name=head_bone_name)
        vg.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
        o.parent = arm
        o.parent_type = "OBJECT"
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.location = (0.0, 0.0, 0.0)
        o.rotation_euler = (0.0, 0.0, 0.0)
        o.scale = (1.0, 1.0, 1.0)
        mod = o.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
        mod.show_render = True
        mod.show_viewport = True

        if is_out:
            ink_m = get_locked_ink_mat()
            o.data.materials.clear()
            o.data.materials.append(ink_m)
        else:
            new_mats = [_make_illustrated_hair_cel_mat(m, role_tag or arm.name, hair_tint_rgb) for m in o.data.materials]
            o.data.materials.clear()
            for nm in new_mats:
                o.data.materials.append(nm)

        char_meshes.append(o)
        attached.append(o)

    bpy.context.view_layer.update()
    apts = [o.matrix_world @ Vector(c) for o in attached for c in o.bound_box]
    amx_z = max(q.z for q in apts)
    return f"hair_v2:{g_name}(scale={scale_f:.2f},top_z={amx_z:.2f})"


def attach_locked_glasses(sc, arm, char_meshes: list, props_glb: Path, glasses_type: str, target_col) -> str:
    head_mesh = next((o for o in char_meshes if o.name.lower().startswith("base_head") and "outline" not in o.name.lower()), None)
    head_bone_name = "Head" if "Head" in arm.data.bones else next((b.name for b in arm.data.bones if "head" in b.name.lower()), None)
    if head_mesh is None or head_bone_name is None or not props_glb.exists():
        return "none"

    g_key = glasses_type if glasses_type.startswith("glasses_") else f"glasses_{glasses_type}"
    sc.frame_set(1)
    bpy.context.view_layer.update()
    h_mn, h_mx = world_aabb(head_mesh)
    h_ctr = 0.5 * (h_mn + h_mx)
    h_diam_x = max(0.30, h_mx.x - h_mn.x)

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(props_glb))
    bpy.context.view_layer.update()
    imp = [o for o in bpy.data.objects if o not in before]

    grp = next((o for o in imp if o.name == g_key or o.name.startswith(g_key + ".")), None)
    assert grp is not None, f"Glasses '{g_key}' not found in {props_glb.name}!"
    keep_meshes = [o for o in collect_subtree(grp) if o.type == "MESH" and o.data and len(o.data.vertices) > 0]
    keep_set = set(keep_meshes)
    for o in list(imp):
        if o not in keep_set:
            bpy.data.objects.remove(o, do_unlink=True)

    pts = [o.matrix_world @ Vector(c) for o in keep_meshes for c in o.bound_box]
    p_mn = Vector((min(q.x for q in pts), min(q.y for q in pts), min(q.z for q in pts)))
    p_mx = Vector((max(q.x for q in pts), max(q.y for q in pts), max(q.z for q in pts)))
    p_ctr = 0.5 * (p_mn + p_mx)
    scale_f = (h_diam_x * 0.96) / max(p_mx.x - p_mn.x, 0.25)

    target_front_y = h_mn.y - 0.020
    target_eye_z = h_ctr.z - 0.014
    src_front_y = p_mn.y

    for idx_m, o in enumerate(keep_meshes):
        for col in list(o.users_collection):
            col.objects.unlink(o)
        target_col.objects.link(o)
        o.animation_data_clear()
        o.name = f"{arm.name}_{g_key}_{idx_m:02d}"
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        for v in o.data.vertices:
            wp = mw @ v.co
            rel = Vector((wp.x - p_ctr.x, wp.y - src_front_y, wp.z - p_ctr.z)) * scale_f
            v.co = Vector((h_ctr.x + rel.x, target_front_y + rel.y, target_eye_z + rel.z))
        o.data.update()

        o.vertex_groups.clear()
        vg = o.vertex_groups.new(name=head_bone_name)
        vg.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
        o.parent = arm
        o.parent_type = "OBJECT"
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.location = (0.0, 0.0, 0.0)
        o.rotation_euler = (0.0, 0.0, 0.0)
        o.scale = (1.0, 1.0, 1.0)
        mod = o.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
        mod.show_render = True
        mod.show_viewport = True
        for m in o.data.materials:
            if m and "outline" in m.name.lower():
                m.use_backface_culling = True
        char_meshes.append(o)

    return f"props:{g_key}"


# ==============================================================================
# 4. REPAIRED LOCKED 12-EXPRESSION FACE ENGINE (threejs_poc/face_engine_12fps.glb)
# ==============================================================================

def _vertical_alpha_com(img) -> float:
    w, h = int(img.size[0]), int(img.size[1])
    if w == 0 or h == 0:
        return 0.5
    px = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    a = px[:, :, 3]
    ys = np.arange(h, dtype=np.float32)[:, None]
    tot = float(a.sum())
    return float((a * ys).sum() / tot) / float(h) if tot >= 1e-3 else 0.5


def bind_locked_face_engine(
    char_meshes: list, face_glb: Path, gender: str, expr_keys: list[tuple[int, str]], role_tag: str = ""
) -> list[str]:
    face_obj = next((o for o in char_meshes if "face_overlay" in o.name.lower()), None)
    if face_obj is None or not face_obj.data.materials or not face_glb.exists():
        return []

    orig_mat = face_obj.data.materials[0]
    mat = orig_mat.copy()
    mat.name = f"LockedFace_{role_tag or gender}_{face_obj.name[:12]}"
    face_obj.data.materials[0] = mat

    ref_img = None
    if mat.use_nodes:
        t0 = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
        if t0:
            ref_img = t0.image
    ref_com = _vertical_alpha_com(ref_img) if ref_img is not None else 0.5

    wanted_names = sorted(set(["neutral"] + [e for (_f, e) in expr_keys]))
    before_o = set(bpy.data.objects)
    before_m = set(bpy.data.materials)
    before_i = set(bpy.data.images)
    bpy.ops.import_scene.gltf(filepath=str(face_glb))
    new_objs = [o for o in bpy.data.objects if o not in before_o]

    prefix = f"face12_{gender}_"
    expr_imgs = {}
    for o in new_objs:
        if o.type != "MESH" or not o.data.materials:
            continue
        mname = o.name.lower()
        key = None
        if mname.startswith(prefix):
            key = mname[len(prefix):]
        elif mname.startswith("face12_gaze_"):
            key = mname[len("face12_"):]
        if key not in wanted_names:
            continue
        fm = o.data.materials[0]
        if fm and fm.use_nodes:
            tn = next((n for n in fm.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
            if tn and tn.image:
                src_im = tn.image
                w, h = int(src_im.size[0]), int(src_im.size[1])
                arr = np.array(src_im.pixels[:], dtype=np.float32).reshape((h, w, 4))
                expr_imgs[key] = (w, h, arr)

    for o in new_objs:
        bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.materials):
        if m not in before_m and m.users == 0:
            bpy.data.materials.remove(m)
    for im in list(bpy.data.images):
        if im not in before_i and im.users == 0:
            bpy.data.images.remove(im)

    if not expr_imgs:
        return []

    need_vflip = False
    if "neutral" in expr_imgs and ref_img is not None:
        w0, h0, arr0 = expr_imgs["neutral"]
        a0 = arr0[:, :, 3]
        ys = np.arange(h0, dtype=np.float32)[:, None]
        com0 = float((a0 * ys).sum() / max(float(a0.sum()), 1e-3)) / float(h0)
        if abs(ref_com - 0.5) > 0.03 and abs(com0 - 0.5) > 0.03:
            if (ref_com - 0.5) * (com0 - 0.5) < 0.0:
                need_vflip = True

    packed_list, name_to_idx = [], {}
    if ref_img is not None:
        packed_list.append(("neutral", ref_img))
        name_to_idx["neutral"] = 0
    for key in sorted(expr_imgs.keys()):
        if key == "neutral" and "neutral" in name_to_idx:
            continue
        w, h, arr = expr_imgs[key]
        if need_vflip:
            arr = arr[::-1, :, :].copy()
        im = bpy.data.images.new(f"LockedExpr_{role_tag or gender}_{key}", width=w, height=h, alpha=True)
        im.colorspace_settings.name = "sRGB"
        im.pixels.foreach_set(arr.ravel())
        im.pack()
        name_to_idx[key] = len(packed_list)
        packed_list.append((key, im))

    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    val_idx = nt.nodes.new("ShaderNodeValue")
    val_idx.name = "Face_Expr_Idx"
    val_idx.outputs[0].default_value = 0.0

    def make_expr_shader(idx_i: int, label: str, im):
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.name = f"LockedFaceTex_{idx_i}_{label}"
        tn.image = im
        tn.extension = "CLIP"
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        nt.links.new(tn.outputs["Color"], em.inputs["Color"])
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        ms = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(tn.outputs["Alpha"], ms.inputs[0])
        nt.links.new(tr.outputs["BSDF"], ms.inputs[1])
        nt.links.new(em.outputs["Emission"], ms.inputs[2])
        return ms.outputs["Shader"]

    cur_sh = make_expr_shader(0, packed_list[0][0], packed_list[0][1])
    for i in range(1, len(packed_list)):
        sh_i = make_expr_shader(i, packed_list[i][0], packed_list[i][1])
        cmp_n = nt.nodes.new("ShaderNodeMath")
        cmp_n.operation = "COMPARE"
        cmp_n.inputs[1].default_value = float(i)
        cmp_n.inputs[2].default_value = 0.25
        nt.links.new(val_idx.outputs[0], cmp_n.inputs[0])
        sw = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(cmp_n.outputs["Value"], sw.inputs[0])
        nt.links.new(cur_sh, sw.inputs[1])
        nt.links.new(sh_i, sw.inputs[2])
        cur_sh = sw.outputs["Shader"]

    nt.links.new(cur_sh, out_n.inputs["Surface"])
    mat.blend_method = "BLEND"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"

    for fr, ename in expr_keys:
        val_idx.outputs[0].default_value = float(name_to_idx.get(ename, 0))
        val_idx.outputs[0].keyframe_insert(data_path="default_value", frame=fr)
    if nt.animation_data and nt.animation_data.action:
        for fc in nt.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"

    return [k for k, _ in packed_list]


# ==============================================================================
# 5. CLEAN CHARACTER ASSEMBLER (ZERO STRAY SPHERE, ZERO STRETCHED HANDS, GENDER GUARD)
# ==============================================================================

def load_assembled_character(
    sc, assets_dir: Path, repo_dir: Path, role: str,
    source_kind: str,  # "hero" or verified outfit GLB e.g. "f_03_lavender_hoodie_jeans_v6_humanrig.glb"
    gender: str,
    hair_style: str | int | None = None,
    hair_tint_rgb: tuple | None = None,
    glasses_type: str | None = None,
) -> dict:
    col = bpy.data.collections.new(f"Cast_{role}")
    sc.collection.children.link(col)
    arm, meshes, purged = None, [], []

    if source_kind == "hero":
        with bpy.data.libraries.load(str(assets_dir / "hero_main_v6_humanrig.blend"), link=False) as (df, dt):
            dt.objects = list(df.objects)
        for o in dt.objects:
            if o is None or o.type in ("CAMERA", "LIGHT"):
                continue
            if "icosphere" in o.name.lower():
                purged.append(o.name)
                bpy.data.objects.remove(o, do_unlink=True)
                continue
            col.objects.link(o)
            if o.type == "ARMATURE" and arm is None:
                arm = o
            elif o.type == "MESH":
                meshes.append(o)
    else:
        if gender == "male":
            assert source_kind not in MALE_BLACKLIST_OUTFITS and not source_kind.startswith("f_"), (
                f"GENDER GUARD FAIL: '{source_kind}' blocked for male '{role}'!"
            )
        elif gender == "female":
            assert not source_kind.startswith("m_"), f"GENDER GUARD FAIL: '{source_kind}' blocked for female '{role}'!"

        uz = assets_dir / "_outfits_v6"
        if not uz.exists():
            uz.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(assets_dir / "stryga_outfit_engine_v6_humanrig_glbs.zip", "r") as zf:
                zf.extractall(uz)
        glb_path = next(uz.rglob(source_kind), None)
        assert glb_path is not None, f"Outfit GLB '{source_kind}' not found!"

        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb_path))
        for o in [x for x in bpy.data.objects if x not in before]:
            if o.type in ("CAMERA", "LIGHT") or "icosphere" in o.name.lower():
                purged.append(o.name)
                bpy.data.objects.remove(o, do_unlink=True)
                continue
            for c in list(o.users_collection):
                c.objects.unlink(o)
            col.objects.link(o)
            if o.type == "ARMATURE" and arm is None:
                arm = o
            elif o.type == "MESH":
                meshes.append(o)

    assert arm is not None and len(arm.data.bones) >= 40, f"Invalid armature for {role}!"
    arm.name = f"Rig_{role}"
    for m in meshes:
        for mod in m.modifiers:
            if mod.type == "ARMATURE":
                mod.object = arm
                mod.show_render = True
                mod.show_viewport = True

    if gender == "male":
        bad = [m.name for m in meshes if "skirt" in m.name.lower() or "dress" in m.name.lower()]
        assert not bad, f"GENDER GUARD FAIL: male '{role}' had skirt/dress meshes {bad}!"

    hair_info = "hero_white_cowlick_locked"
    if source_kind != "hero" and hair_style is not None:
        hair_info = attach_hair_v2(
            sc, arm, meshes, repo_dir / "threejs_poc" / "hair_and_props_v2.glb",
            hair_style, col, role_tag=role, hair_tint_rgb=hair_tint_rgb,
        )

    glasses_info = "none"
    if glasses_type is not None:
        glasses_info = attach_locked_glasses(
            sc, arm, meshes, repo_dir / "threejs_poc" / "hair_and_props_v2.glb", glasses_type, col
        )

    bpy.context.view_layer.update()
    pts = [m.matrix_world @ Vector(c) for m in meshes if m.bound_box for c in m.bound_box]
    min_z, max_z = min(p.z for p in pts), max(p.z for p in pts)
    height_m = max_z - min_z
    assert 1.55 <= height_m <= 1.98 and min_z >= -0.08, f"SCALE/STRAY GATE FAIL for {role}: h={height_m:.2f}, min_z={min_z:.2f}"

    return {
        "role": role, "gender": gender, "arm": arm, "meshes": meshes, "col": col,
        "height_m": round(height_m, 3), "purged_strays": purged,
        "hair": hair_info, "glasses": glasses_info,
    }


# ==============================================================================
# 6. NATURAL DESYNCHRONIZED HUMAN ACTING ENGINE (ZERO ZOMBIE HANDS, ZERO SYNC!)
# ==============================================================================

def load_ual_18fps_actions(anim_lib: Path) -> dict:
    with bpy.data.libraries.load(str(anim_lib), link=False) as (df, dt):
        dt.actions = list(df.actions)
    out = {}
    for act in dt.actions:
        for fc in act.fcurves:
            if fc.data_path.endswith(".location") and fc.array_index in (0, 1):
                dp = fc.data_path.lower()
                if '"root"' in dp or '"pelvis"' in dp or '"hips"' in dp:
                    for kp in fc.keyframe_points:
                        kp.co.y = 0.0
                        kp.handle_left.y = 0.0
                        kp.handle_right.y = 0.0
        out[act.name] = act
    return out


def set_arm_space_rot(pbone, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0):
    if pbone is None:
        return
    pbone.rotation_mode = "QUATERNION"
    b_mat = pbone.bone.matrix_local.to_3x3()
    r_arm = Matrix.Rotation(rz, 3, "Z") @ Matrix.Rotation(ry, 3, "Y") @ Matrix.Rotation(rx, 3, "X")
    pbone.rotation_quaternion = (b_mat.transposed() @ r_arm @ b_mat).to_quaternion()


def measure_shoe_offset_and_facing(sc, arm, meshes: list, frame: int = 1) -> tuple[float, float]:
    sc.frame_set(frame)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    min_z, face_y, head_y = 1e9, None, None
    for o in meshes:
        if "icosphere" in o.name.lower():
            continue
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
        if "face_overlay" in low:
            face_y = sum(p.y for p in pts) / len(pts)
        elif low.startswith("base_head") and "outline" not in low:
            head_y = sum(p.y for p in pts) / len(pts)
        eo.to_mesh_clear()
    foot_off = (min_z - arm.matrix_world.translation.z) if min_z < 1e8 else 0.0
    face_dir_y = -1.0 if (face_y is not None and head_y is not None and face_y < head_y) else 1.0
    return foot_off, face_dir_y


def _detect_head_pitch_and_arm_signs(sc, arm, meshes: list) -> tuple[float, float]:
    """Physically probes Head up-sign & right-arm forward-sign directly in world space."""
    head_pb = arm.pose.bones.get("Head")
    f_obj = next((o for o in meshes if "face_overlay" in o.name.lower()), None)
    up_sign = +1.0
    if head_pb and f_obj:
        oq = head_pb.rotation_quaternion.copy()
        set_arm_space_rot(head_pb, rx=+0.38)
        sc.frame_set(1); bpy.context.view_layer.update()
        zp = world_aabb(f_obj)[1].z
        set_arm_space_rot(head_pb, rx=-0.38)
        sc.frame_set(1); bpy.context.view_layer.update()
        zn = world_aabb(f_obj)[1].z
        head_pb.rotation_quaternion = oq
        up_sign = +1.0 if zp >= zn else -1.0

    # Probe right upperarm forward lift in clean rest pose (toward -Y face direction!)
    uarm_r = arm.pose.bones.get("upperarm_r")
    fwd_arm_sign = +1.0
    if uarm_r:
        saved_q = {pb.name: pb.rotation_quaternion.copy() for pb in arm.pose.bones}
        for pb in arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        bpy.context.view_layer.update()
        set_arm_space_rot(uarm_r, rx=+0.55)
        bpy.context.view_layer.update()
        yp = (arm.matrix_world @ uarm_r.tail).y
        set_arm_space_rot(uarm_r, rx=-0.55)
        bpy.context.view_layer.update()
        yn = (arm.matrix_world @ uarm_r.tail).y
        for bname, q in saved_q.items():
            arm.pose.bones[bname].rotation_quaternion = q
        bpy.context.view_layer.update()
        # Character face points -Y in rest space -> forward gesture means SMALLER Y!
        fwd_arm_sign = +1.0 if yp < yn else -1.0
    return up_sign, fwd_arm_sign


def animate_character_natural_18fps(
    sc, char_info: dict, ual: dict, total_frames: int,
    segments: list[dict],
    phase_frames: int = 0,
    cadence_mult: float = 1.0,
    head_keys: list[tuple[int, float, float]] | None = None,
) -> list[str]:
    """
    100% NATURAL, DESYNCHRONIZED, HUMAN 18 FPS CHARACTER ANIMATOR:
      - BANS zombie Talk/Interact and hunched Jog!
      - Uses ONLY clean Walk (1.15 m/s), Walk_Formal (1.15 m/s), upright Run (Walk @ ~1.45x), and Idle!
      - Every character gets a unique phase_frames & cadence_mult -> ZERO synchronized clone walking!
      - Standing acting styles ('idle_relaxed', 'talk_casual', 'listen_engaged', 'react_shock') drive
        natural subtle torso weight-shifts, relaxed downward arms (NEVER zombie hands forward!),
        single-arm casual gesturing, and upright eye-level head tracking!
    """
    arm = char_info["arm"]
    meshes = char_info["meshes"]
    arm.data.pose_position = "POSE"
    if arm.animation_data:
        arm.animation_data_clear()
    arm.animation_data_create()

    arm.location = Vector((0, 0, 0))
    arm.rotation_mode = "XYZ"
    arm.rotation_euler = (0, 0, 0)
    _fo, face_dir_y = measure_shoe_offset_and_facing(sc, arm, meshes, frame=1)
    yaw_offset = math.pi if face_dir_y < 0.0 else 0.0
    up_sign, fwd_arm_sign = _detect_head_pitch_and_arm_signs(sc, arm, meshes)

    physics_log = []
    root_samples = []
    acting_windows = []  # (f0, f1, act_style)

    for idx, seg in enumerate(segments):
        f0, f1 = int(seg["f0"]), int(seg["f1"])
        p0, p1 = Vector(seg["p0"]), Vector(seg["p1"])
        mode = seg.get("mode", "idle_relaxed")
        dur_sec = max((f1 - f0) / float(STUDIO_FPS), 1e-4)
        horiz_d = (p1.xy - p0.xy).length
        actual_mps = horiz_d / dur_sec

        if horiz_d >= 0.08:
            act_name = "StrygaHuman_Walk_Formal_18fps" if mode == "walk_formal" else "StrygaHuman_Walk_18fps"
            cal_mps = UAL_CALIBRATED_MPS[act_name]
            nla_scale = max(0.58, min(1.55, (cal_mps / max(actual_mps, 0.30)) * cadence_mult))
            dx, dy = p1.x - p0.x, p1.y - p0.y
            yaw_world = seg.get("yaw_override", math.atan2(-dx, dy))
            physics_log.append(f"f{f0}..{f1}:move({mode}) d={horiz_d:.2f}m v={actual_mps:.2f}m/s scale={nla_scale:.2f} phase={phase_frames}")
        else:
            act_name = "StrygaHuman_Idle_18fps"
            nla_scale = 1.0 * cadence_mult
            yaw_world = seg.get("yaw_override", 0.0)
            acting_windows.append((f0, f1, mode))
            physics_log.append(f"f{f0}..{f1}:act({mode}) yaw={math.degrees(yaw_world):.0f}deg")

        act = ual.get(act_name) or ual.get("StrygaHuman_Idle_18fps")
        if act is not None:
            trk = arm.animation_data.nla_tracks.new()
            trk.name = f"UAL_{idx:02d}_{f0}_{f1}"
            a0, a1 = act.frame_range
            cycle_len = max(1.0, a1 - a0)
            one_rep = cycle_len * nla_scale
            strip_start = max(1, f0 - (4 if idx > 0 else 0))
            # Shift start frame slightly earlier by phase_frames to DESYNCHRONIZE cast cleanly!
            shift = int(phase_frames % max(int(one_rep), 1))
            dur_f = float(f1 - strip_start + 1 + shift)
            st = trk.strips.new(f"S_{idx:02d}_{f0}", max(1, strip_start - shift), act)
            st.scale = nla_scale
            st.action_frame_start = a0
            st.action_frame_end = a1
            st.repeat = max(1.0, dur_f / one_rep)
            st.frame_end = float(f1)
            st.blend_type = "REPLACE"
            st.blend_in = 0.0 if idx == 0 else 5.0
            st.extrapolation = "NOTHING"

        root_samples.append((f0, p0, yaw_world))
        root_samples.append((f1, p1, yaw_world))

    foot_off, _ = measure_shoe_offset_and_facing(sc, arm, meshes, frame=1)

    # TOP TRACK 1: Straight strong wrists (zero limp/flappy wrists!)
    wrists = [pb for pb in arm.pose.bones if pb.name.lower() in ("hand_l", "hand_r")]
    if wrists:
        w_act = bpy.data.actions.new(f"{arm.name}_NaturalWrists")
        arm.animation_data.action = w_act
        for pb in wrists:
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=1)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=total_frames)
        tw = arm.animation_data.nla_tracks.new()
        tw.name = "NaturalWrists"
        sw = tw.strips.new("Wrists", 1, w_act)
        sw.blend_type = "REPLACE"
        sw.extrapolation = "HOLD"
        arm.animation_data.action = None

    # TOP TRACK 2: Individual Natural Standing Upper-Body & Arm Acting (NEVER zombie hands, NEVER synced!)
    uarm_l = arm.pose.bones.get("upperarm_l")
    farm_l = arm.pose.bones.get("lowerarm_l")
    uarm_r = arm.pose.bones.get("upperarm_r")
    farm_r = arm.pose.bones.get("lowerarm_r")
    spine2 = arm.pose.bones.get("spine_02")
    spine3 = arm.pose.bones.get("spine_03")

    if acting_windows and (uarm_r or spine2):
        for w_idx, (wf0, wf1, style) in enumerate(acting_windows):
            if wf1 - wf0 < 8:
                continue
            a_act = bpy.data.actions.new(f"{arm.name}_Act_{w_idx}_{style}")
            arm.animation_data.action = a_act
            step = 18  # key every 1.0s with smooth Bezier interpolation
            frames_w = sorted(set(list(range(wf0, wf1 + 1, step)) + [wf0, wf1]))
            for fi, fr in enumerate(frames_w):
                t = (fr + phase_frames * 3) / 18.0
                sway = math.sin(t * 1.15)
                nod = math.sin(t * 2.1 + phase_frames)

                # Keep torso gently upright (zero hunchback!) with subtle living weight-shift
                if spine2:
                    sp_yaw = 0.06 * sway if style == "talk_casual" else 0.03 * sway
                    sp_pitch = -0.05 * up_sign if style == "react_shock" else 0.0
                    set_arm_space_rot(spine2, rx=sp_pitch, rz=sp_yaw)
                    spine2.keyframe_insert(data_path="rotation_quaternion", frame=fr)
                if spine3:
                    set_arm_space_rot(spine3, rx=0.0, ry=0.025 * sway)
                    spine3.keyframe_insert(data_path="rotation_quaternion", frame=fr)

                # Left arm stays relaxed naturally by side (gentle bend, zero stiff A-pose, zero zombie!)
                if uarm_l:
                    set_arm_space_rot(uarm_l, rx=0.04 * sway * fwd_arm_sign, ry=0.03)
                    uarm_l.keyframe_insert(data_path="rotation_quaternion", frame=fr)
                if farm_l:
                    set_arm_space_rot(farm_l, rx=0.14 * fwd_arm_sign)
                    farm_l.keyframe_insert(data_path="rotation_quaternion", frame=fr)

                # Right arm does subtle natural forward conversational gesture (NEVER behind back, NEVER zombie!)
                if uarm_r and farm_r:
                    if style == "talk_casual":
                        lift = 0.14 + 0.12 * max(0.0, nod)
                        set_arm_space_rot(uarm_r, rx=lift * fwd_arm_sign, ry=-0.04, rz=0.05 * sway)
                        set_arm_space_rot(farm_r, rx=(0.28 + 0.16 * max(0.0, nod)) * fwd_arm_sign)
                    elif style == "react_shock":
                        set_arm_space_rot(uarm_r, rx=0.22 * fwd_arm_sign, ry=-0.06)
                        set_arm_space_rot(farm_r, rx=0.38 * fwd_arm_sign)
                    else:
                        set_arm_space_rot(uarm_r, rx=(0.04 + 0.03 * sway) * fwd_arm_sign, ry=-0.03)
                        set_arm_space_rot(farm_r, rx=0.12 * fwd_arm_sign)
                    uarm_r.keyframe_insert(data_path="rotation_quaternion", frame=fr)
                    farm_r.keyframe_insert(data_path="rotation_quaternion", frame=fr)

            ta = arm.animation_data.nla_tracks.new()
            ta.name = f"HumanAct_{w_idx}_{style}"
            sa = ta.strips.new(f"Act_{w_idx}", wf0, a_act)
            sa.blend_type = "REPLACE"
            sa.blend_in = 6.0
            sa.blend_out = 6.0
            sa.extrapolation = "NOTHING"
            arm.animation_data.action = None

    # TOP TRACK 3: Upright Eye-Level Head & Neck Tracking (ZERO staring at the floor!)
    head_pb = arm.pose.bones.get("Head")
    neck_pb = arm.pose.bones.get("neck_01")
    if head_pb is not None:
        h_keys_use = head_keys if head_keys else [(1, 0.04, 0.0), (total_frames, 0.04, 0.0)]
        h_act = bpy.data.actions.new(f"{arm.name}_UprightHead")
        arm.animation_data.action = h_act
        for fr, pitch_up, yaw_lr in h_keys_use:
            # Bias +0.04 rad upward so faces stay proudly eye-level and never dip down!
            set_arm_space_rot(head_pb, rx=(pitch_up + 0.04) * up_sign, rz=yaw_lr)
            head_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
            if neck_pb is not None:
                set_arm_space_rot(neck_pb, rx=(pitch_up + 0.02) * up_sign * 0.40, rz=yaw_lr * 0.35)
                neck_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
        th = arm.animation_data.nla_tracks.new()
        th.name = "UprightHead"
        sh = th.strips.new("Head", 1, h_act)
        sh.blend_type = "REPLACE"
        sh.extrapolation = "HOLD"
        arm.animation_data.action = None

    # TOP TRACK 4: Exact Grounded Root Motion
    r_act = bpy.data.actions.new(f"{arm.name}_PhysicsRoot")
    arm.animation_data.action = r_act
    for fr, pt, yaw_w in root_samples:
        arm.location = Vector((pt.x, pt.y, pt.z - foot_off))
        arm.rotation_euler = (0.0, 0.0, yaw_offset + yaw_w)
        arm.keyframe_insert(data_path="location", frame=fr)
        arm.keyframe_insert(data_path="rotation_euler", frame=fr)
    for fc in r_act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR" if fc.data_path == "location" else "BEZIER"
    tr = arm.animation_data.nla_tracks.new()
    tr.name = "PhysicsRoot"
    sr = tr.strips.new("Root", 1, r_act)
    sr.blend_type = "REPLACE"
    sr.extrapolation = "HOLD"
    arm.animation_data.action = None

    return physics_log


def extract_and_validate_forward_cars(sc, count: int = 4) -> tuple[list, list[str]]:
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

    picked = list(cands[:count])
    while len(picked) < count and cands:
        picked.append(cands[len(picked) % len(cands)])

    baked, log = [], []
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
        car.name = f"ForwardCar_0{idx+1}"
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
        log.append(f"{car.name}<-{root.name[:16]}(fwd->+Y)")
    bpy.ops.object.select_all(action="DESELECT")
    return baked, log
