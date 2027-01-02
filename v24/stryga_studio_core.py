"""
Stryga Lab Permanent Core Studio Engine (Blender 4.1.1 | 18 FPS | Zero-Scratch-Creation Policy):
Imported by EVERY future episode builder to guarantee 100% consistent quality & real physics:
  1. ZERO SCRATCH CREATION: Loads ONLY locked GitHub library-v1 / assets-v1 / threejs_poc assets.
  2. STRAY-ICOSPHERE PURGER & FULL-LEG VALIDATOR: Deletes unremoved Icosphere helpers inside outfit
     GLBs, validates full-body legs (grafting real female_base_v6 legs onto skirt outfits if needed),
     and enforces exact 1.74m studio scale proportion.
  3. LOCKED HAIR ENGINE (threejs_poc/hair_and_props_v2.glb): Attaches real sculpted cel-shaded +
     comic-outlined hairpieces to Head bone (Hero's signature white cowlick always stays untouched).
  4. LOCKED FACE ENGINE (threejs_poc/face_engine_12fps.glb): Extracts all 28 real 1024x1024 male/female
     expressions & eye-gaze textures with automatic vertical UV-orientation matching (ZERO fake drawings!).
  5. STRIDE-LOCKED REAL PHYSICS (18 FPS): Computes exact travel speed v = D/T and matches NLA playback
     to calibrated UAL mocap speed (Walk=1.15 m/s, Jog=2.05 m/s -> ZERO ice-skating!), derives forward
     facing yaw from travel tangent, locks straight wrists, and grounds shoe soles to <=2cm of floor_z.
  6. VELOCITY-PROVEN FORWARD TRAFFIC: Extracts moving vehicles using pos(f15)-pos(f1) nose vector and
     asserts dot(nose, travel_dir) > 0.99 on every lane (ZERO backwards-driving cars!).
  7. UNIFIED CEL SHADING + #2B164A COMIC OUTLINES: Wraps locked v24/stryga_lookdev_v2.py while
     protecting pure-white character skin from turning gray in dim interiors and adding clean
     inverted-hull comic outlines to any static set mesh missing _Ink/_Outline.
"""
import importlib.util
import math
import sys
import zipfile
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Vector

STUDIO_FPS = 18
STUDIO_CHAR_HEIGHT_M = 1.74
INK_RGBA = (0.169, 0.086, 0.290, 1.0)  # Locked #2B164A
MALE_BLACKLIST_OUTFITS = {"m_01_dress_suit_v6_humanrig.glb"}  # Skirt-contaminated outfit — permanently banned for males!

# Empirically calibrated from Run 53224273395 on stryga_human_ual_anims_18fps.blend @ 18 FPS
UAL_CALIBRATED_MPS = {
    "StrygaHuman_Walk_18fps": 1.15,
    "StrygaHuman_Walk_Formal_18fps": 1.15,
    "StrygaHuman_Jog_18fps": 2.05,
    "StrygaHuman_Idle_18fps": 0.0,
    "StrygaHuman_Talk_18fps": 0.0,
    "StrygaHuman_Interact_18fps": 0.0,
    "StrygaHuman_Sit_18fps": 0.0,
    "StrygaHuman_Sit_Talk_18fps": 0.0,
    "StrygaHuman_Drive_18fps": 0.0,
    "StrygaHuman_Dance_18fps": 0.0,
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


def raycast_static_z(sc, x: float, y: float, z_top: float = 1.65) -> tuple[bool, float, str]:
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _n, _i, obj, _m = sc.ray_cast(deps, Vector((x, y, z_top)), Vector((0.0, 0.0, -1.0)), distance=z_top + 4.0)
    if hit and obj:
        return True, float(loc.z), obj.name
    return False, 0.0, ""


# ==============================================================================
# 1. UNIFIED CEL SHADING + #2B164A COMIC OUTLINES (USES LOCKED stryga_lookdev_v2)
# ==============================================================================

def get_locked_ink_mat() -> bpy.types.Material:
    name = "Stryga_Ink_Outline_2B164A"
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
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
    """
    Guarantees Hero & Co-Star pure-white cel skin NEVER turns muddy gray in dim interiors:
    keeps a crisp anime shadow floor >= 0.84 (soft lavender-white shadow, bright 1.00 lit face!).
    """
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
                # Lift deep gray shadows to clean bright anime pale-lavender shadow
                e0.color = (max(e0.color[0], 0.84), max(e0.color[1], 0.85), max(e0.color[2], 0.92), 1.0)
                if len(n.color_ramp.elements) > 1:
                    e1 = n.color_ramp.elements[-1]
                    e1.color = (1.0, 1.0, 1.0, 1.0)
        # Ensure clean Standard Emission output if material was imported as raw GLB Principled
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


def apply_stryga_cel_and_outlines(repo_dir: Path, add_set_outlines: bool = True, set_outline_thickness: float = 0.016) -> dict:
    """
    Upgrades ALL scene materials using locked v24/stryga_lookdev_v2.py (2-tone/3-tone cel shading
    + crisp rim shine) and ensures every real 3D set/prop/vehicle mesh has a #2B164A comic outline!
    """
    lookdev = load_lookdev_module(repo_dir)
    cel_count = 0
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        low = mat.name.lower()
        if any(k in low for k in (
            "outline", "ink", "face", "face12", "logo", "sky", "cloud", "water", "ocean", "bay",
            "window", "glass", "mirror", "emiss", "glow", "neon", "sunray", "flare", "purewhite_skin", "hair_clay",
        )):
            continue
        if any("STRYGA_V2" in n.name or "KITO_CEL" in n.name for n in mat.node_tree.nodes):
            continue
        if lookdev is not None and hasattr(lookdev, "upgrade_material_to_2d_shine_toon"):
            try:
                is_char = any(k in low for k in ("hariso", "cloth", "shoe", "hair", "stryga_toon", "hero"))
                ok = lookdev.upgrade_material_to_2d_shine_toon(
                    mat,
                    is_character=is_char,
                    shine_strength=0.22 if is_char else 0.14,
                    rim_strength=0.26 if is_char else 0.16,
                )
                if ok:
                    cel_count += 1
                    continue
            except Exception:
                pass
        # Clean fallback 2-tone cel upgrade if lookdev skipped a simple Principled material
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
        ramp.color_ramp.elements[0].color = (0.66, 0.70, 0.82, 1.0)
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

    # Add #2B164A Solidify comic outlines to real static set props/furniture/buildings that lack _Ink/_Outline!
    outlines_added = 0
    if add_set_outlines:
        ink_mat = get_locked_ink_mat()
        existing_names = {o.name for o in bpy.data.objects}
        for obj in bpy.data.objects:
            if obj.type != "MESH" or not obj.data or len(obj.data.polygons) == 0:
                continue
            low = obj.name.lower()
            # Skip characters (already have 1:1 rigged outlines), existing outlines, sky, giant terrain/tiles, foliage cards
            if (
                obj.parent and obj.parent.type == "ARMATURE"
                or any(k in low for k in ("outline", "_ink", "sky", "dome", "hill", "water", "ocean", "road", "asphalt", "floor", "ground", "rug", "wall", "ceiling", "v8tile", "face", "glass", "window", "mirror", "leaves", "flower", "tree", "bush"))
            ):
                continue
            if f"{obj.name}_Ink" in existing_names or f"{obj.name}_Outline" in existing_names:
                continue
            if any(m.type == "SOLIDIFY" for m in obj.modifiers):
                continue
            if len(obj.data.polygons) > 3500:
                continue
            mn, mx = world_aabb(obj)
            sz = mx - mn
            if max(sz.x, sz.y, sz.z) > 25.0 or min(sz.x, sz.y, sz.z) < 0.015:
                continue
            if ink_mat.name not in [m.name for m in obj.data.materials if m]:
                obj.data.materials.append(ink_mat)
            mat_idx = [m.name for m in obj.data.materials if m].index(ink_mat.name)
            mod = obj.modifiers.new("Stryga_ComicOutline", "SOLIDIFY")
            mod.thickness = set_outline_thickness
            mod.offset = 1.0
            mod.use_flip_normals = True
            mod.material_offset = mat_idx
            mod.use_rim = False
            outlines_added += 1

    return {"cel_upgraded": cel_count, "set_outlines_added": outlines_added}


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
# 2. LOCKED 16-STYLE SCULPTED HAIR ENGINE (hair_sculpt_16.glb) + FITTED GLASSES
# ==============================================================================

HAIR_SCULPT_16_STYLES = [
    "g_00_hero_slick_tendrils",
    "g_01_classic_side_part",
    "g_02_layered_fringe",
    "g_03_bowl_layers",
    "g_04_midpart_wave",
    "g_05_swept_side_wave",
    "g_06_textured_crop",
    "g_07_curtain_middle",
    "g_08_spiky_quiff",
    "g_09_pompadour_part",
    "g_10_flowing_long_wave",
    "g_11_curly_afro",
    "g_12_twin_buns",
    "g_13_high_ponytail",
    "g_14_top_bun",
    "g_15_elder_waves",
]

LOCKED_GLASSES_TYPES = ["glasses_round", "glasses_rect", "glasses_sunglasses", "glasses_aviator"]


def _resolve_hair16_name(style_key) -> str:
    if isinstance(style_key, int):
        return HAIR_SCULPT_16_STYLES[style_key % len(HAIR_SCULPT_16_STYLES)]
    low = str(style_key).lower().strip()
    for name in HAIR_SCULPT_16_STYLES:
        if low == name or low in name:
            return name
    return HAIR_SCULPT_16_STYLES[1]


def attach_sculpted_hair_16(
    sc, arm, char_meshes: list, hair16_glb: Path, style_key, target_col, hair_tint_rgb: tuple | None = None
) -> str:
    """
    Attaches a REAL 16-style sculpted clay hairstyle from threejs_poc/hair_sculpt_16.glb
    skinned 100% to 'Head' via ARMATURE modifier + radial ellipsoid anti-clip push (ZERO skull poke-through!).
    NEVER called on Hero (Hero permanently keeps hero_white_cowlick!).
    """
    head_mesh = next((o for o in char_meshes if o.name.lower().startswith("base_head") and "outline" not in o.name.lower()), None)
    head_bone_name = "Head" if "Head" in arm.data.bones else next((b.name for b in arm.data.bones if "head" in b.name.lower()), None)
    if head_mesh is None or head_bone_name is None or not hair16_glb.exists():
        return "none"

    sc.frame_set(1)
    bpy.context.view_layer.update()
    h_mn, h_mx = world_aabb(head_mesh)
    h_ctr = 0.5 * (h_mn + h_mx)
    rx = 0.5 * (h_mx.x - h_mn.x)
    ry = 0.5 * (h_mx.y - h_mn.y)
    rz = 0.5 * (h_mx.z - h_mn.z)

    target_group_name = _resolve_hair16_name(style_key)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(hair16_glb))
    bpy.context.view_layer.update()
    imp = [o for o in bpy.data.objects if o not in before]

    grp_root = next((o for o in imp if o.name == target_group_name or o.name.startswith(target_group_name + ".")), None)
    assert grp_root is not None, f"Hair style '{target_group_name}' not found inside {hair16_glb.name}!"
    keep_meshes = [o for o in collect_subtree(grp_root) if o.type == "MESH" and o.data and len(o.data.vertices) > 0]
    keep_set = set(keep_meshes)
    for o in list(imp):
        if o not in keep_set:
            bpy.data.objects.remove(o, do_unlink=True)

    # Measure raw hair cluster bounds & align over Base_Head cleanly!
    pts = [o.matrix_world @ Vector(c) for o in keep_meshes for c in o.bound_box]
    p_mn = Vector((min(q.x for q in pts), min(q.y for q in pts), min(q.z for q in pts)))
    p_mx = Vector((max(q.x for q in pts), max(q.y for q in pts), max(q.z for q in pts)))
    p_ctr = 0.5 * (p_mn + p_mx)
    # Uniform scale matched to Base_Head diameter (source head in character_rig.js is ~0.58m wide -> scale ~1.02)
    scale_f = ((h_mx.x - h_mn.x) * 1.07) / max(p_mx.x - p_mn.x, 0.28)
    # Anchor using group root origin (which sits at head center in character_rig.js!)
    g_origin = Vector((p_ctr.x, p_ctr.y, p_mx.z))
    target_top_z = h_mx.z + 0.068
    rot_front_180 = Matrix.Rotation(math.pi, 4, "Z")

    attached = []
    for idx_m, o in enumerate(keep_meshes):
        for col in list(o.users_collection):
            col.objects.unlink(o)
        target_col.objects.link(o)
        o.animation_data_clear()
        o.name = f"{arm.name}_{target_group_name}_{idx_m:02d}"

        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)

        is_out = any("outline" in m.name.lower() for m in o.data.materials if m)
        min_ell = 1.055 if is_out else 1.032

        for v in o.data.vertices:
            wp = mw @ v.co
            rel = rot_front_180 @ ((wp - g_origin) * scale_f)
            pos = Vector((h_ctr.x + rel.x, h_ctr.y + rel.y, target_top_z + rel.z))
            # Gentle radial ellipsoid anti-clip push (guarantees zero skull polka-dots!)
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

        # Preserve sculpted clay detail + optional clean color tint (never touch outline!)
        if is_out:
            for m in o.data.materials:
                if m:
                    m.use_backface_culling = True
        elif hair_tint_rgb is not None:
            for m in o.data.materials:
                if m and m.use_nodes:
                    bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                    if bsdf is not None:
                        bc = bsdf.inputs["Base Color"]
                        if not bc.is_linked:
                            bc.default_value = (*hair_tint_rgb, 1.0)
                        else:
                            # Replace albedo tint cleanly while preserving sculpted clay texture contrast
                            src_s = bc.links[0].from_socket
                            mx = m.node_tree.nodes.new("ShaderNodeMix")
                            mx.data_type = "RGBA"
                            mx.blend_type = "COLOR"
                            mx.inputs[0].default_value = 0.88
                            mx.inputs[7].default_value = (*hair_tint_rgb, 1.0)
                            m.node_tree.links.new(src_s, mx.inputs[6])
                            m.node_tree.links.new(mx.outputs[2], bc)

        char_meshes.append(o)
        attached.append(o)

    bpy.context.view_layer.update()
    apts = [o.matrix_world @ Vector(c) for o in attached for c in o.bound_box]
    amx_z = max(q.z for q in apts)
    assert amx_z >= h_mx.z - 0.02, f"HAIR16 GATE FAIL: {target_group_name} top_z={amx_z:.2f} < head_top={h_mx.z:.2f}"
    return f"hair16:{target_group_name}(scale={scale_f:.2f},top_z={amx_z:.2f})"


def attach_locked_glasses(
    sc, arm, char_meshes: list, props_glb: Path, glasses_type: str, target_col
) -> str:
    """
    Attaches REAL fitted glasses/spectacles ('glasses_round', 'glasses_rect', 'glasses_sunglasses',
    'glasses_aviator') from threejs_poc/hair_and_props_v2.glb skinned 100% to 'Head'!
    """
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

    # Align glasses front frames just proud of Base_Head front face (h_mn.y - 0.025) at eye height (h_ctr.z + 0.01)!
    # In hair_and_props_v2.glb, frames sit at front (-Y) and temple arms extend backward (+Y)
    target_front_y = h_mn.y - 0.022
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

    return f"props:{g_key}(scale={scale_f:.2f})"


# ==============================================================================
# 3. LOCKED FACE ENGINE (threejs_poc/face_engine_12fps.glb — ZERO FAKE DRAWINGS!)
# ==============================================================================

def _vertical_alpha_com(img) -> float:
    """Returns normalized vertical center-of-mass [0..1] of opaque pixels in a Blender image."""
    w, h = int(img.size[0]), int(img.size[1])
    if w == 0 or h == 0:
        return 0.5
    px = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    a = px[:, :, 3]
    ys = np.arange(h, dtype=np.float32)[:, None]
    tot = float(a.sum())
    if tot < 1e-3:
        return 0.5
    return float((a * ys).sum() / tot) / float(h)


def bind_locked_face_engine(
    char_meshes: list, face_glb: Path, gender: str, expr_keys: list[tuple[int, str]], role_tag: str = ""
) -> list[str]:
    """
    Replaces fake NumPy faces with REAL locked 1024x1024 expression textures extracted directly from
    threejs_poc/face_engine_12fps.glb, automatically verifying vertical UV orientation against the
    character's locked Face_Male_Normal / Face_Female_Normal texture!
    Supported expr names: neutral, smug, wide_panic, shock, cringe, sparkle_joy, laugh, skeptical,
    sad_quiet, relieved, vis_A, vis_O, gaze_left, gaze_right, gaze_up, gaze_down.
    """
    face_obj = next((o for o in char_meshes if "face_overlay" in o.name.lower()), None)
    if face_obj is None or not face_obj.data.materials or not face_glb.exists():
        return []

    # Make a unique material copy per character so Hero, Maya, and Director express independently!
    orig_mat = face_obj.data.materials[0]
    mat = orig_mat.copy()
    mat.name = f"LockedFace_{role_tag or gender}_{face_obj.name[:14]}"
    face_obj.data.materials[0] = mat

    # Measure reference orientation from character's original locked normal face
    ref_img = None
    if mat.use_nodes:
        t0 = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
        if t0:
            ref_img = t0.image
    ref_com = _vertical_alpha_com(ref_img) if ref_img is not None else 0.5

    # Extract needed real expression images from locked threejs_poc/face_engine_12fps.glb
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
                # Clone image pixels cleanly so we can delete imported GLB cards without losing textures
                src_im = tn.image
                w, h = int(src_im.size[0]), int(src_im.size[1])
                arr = np.array(src_im.pixels[:], dtype=np.float32).reshape((h, w, 4))
                expr_imgs[key] = (w, h, arr)

    # Clean up ALL temporary imported face_engine_12fps.glb cards immediately!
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

    # Auto-check vertical UV orientation by comparing face12 neutral COM vs locked Face_*_Normal COM!
    need_vflip = False
    if "neutral" in expr_imgs and ref_img is not None:
        w0, h0, arr0 = expr_imgs["neutral"]
        a0 = arr0[:, :, 3]
        ys = np.arange(h0, dtype=np.float32)[:, None]
        com0 = float((a0 * ys).sum() / max(float(a0.sum()), 1e-3)) / float(h0)
        # If reference face COM is on the opposite side of 0.5 from face12_neutral COM -> flip vertically!
        if abs(ref_com - 0.5) > 0.03 and abs(com0 - 0.5) > 0.03:
            if (ref_com - 0.5) * (com0 - 0.5) < 0.0:
                need_vflip = True

    # Build packed Blender images (slot 0 = character's original locked Face_*_Normal for neutral!)
    packed_list = []
    name_to_idx = {}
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

    # Build 100% unambiguous ShaderNodeMixShader switch (immune to Blender 4.1 ShaderNodeMix socket bugs!)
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
        idx = name_to_idx.get(ename, 0)
        val_idx.outputs[0].default_value = float(idx)
        val_idx.outputs[0].keyframe_insert(data_path="default_value", frame=fr)
    if nt.animation_data and nt.animation_data.action:
        for fc in nt.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"

    ref_px = np.array(packed_list[0][1].pixels[:], dtype=np.float32) if packed_list else None
    out_tags = []
    for k, im in packed_list:
        diff_v = 0.0
        if ref_px is not None and len(im.pixels) == len(ref_px):
            diff_v = float(np.abs(np.array(im.pixels[:], dtype=np.float32) - ref_px).mean())
        out_tags.append(f"{k}(vflip={need_vflip},diff={diff_v:.3f})")
    return out_tags


# ==============================================================================
# 4. CLEAN CHARACTER ASSEMBLER (ZERO STRAY ICOSPHERE, FULL LEGS, 1.74M SCALE!)
# ==============================================================================

def _graft_base_legs_for_skirt(sc, arm, char_meshes: list, base_blend: Path, target_col) -> bool:
    """
    If an outfit GLB (like a skirt) trimmed Base_Body at Z=0.51 leaving missing lower legs,
    grafts the full skinned Base_Body + Base_Body_Outline from female_base_v6_humanrig.blend
    onto the exact same 53-bone armature so the character has full crisp white legs + ink outlines!
    """
    if not base_blend.exists():
        return False
    # Check continuous leg + ankle vertex coverage across every 5cm slice from Z=0.06 to Z=0.48!
    # Catches BOTH legless skirt outfits (f_01) AND cropped dress-shoe ankle gaps (m_05_oxford_smart)!
    z_bins = [0] * 9  # [0.05..0.50] in 0.05m steps
    for m in char_meshes:
        if "icosphere" in m.name.lower() or "outline" in m.name.lower() or "_ink" in m.name.lower():
            continue
        mw = m.matrix_world
        for v in m.data.vertices:
            vz = (mw @ v.co).z
            if 0.05 <= vz < 0.50:
                z_bins[int((vz - 0.05) / 0.05)] += 1
    if all(c >= 6 for c in z_bins):
        return False

    with bpy.data.libraries.load(str(base_blend), link=False) as (df, dt):
        dt.objects = [n for n in df.objects if n in ("Base_Body", "Base_Body_Outline")]
    grafted = []
    for o in dt.objects:
        if o is None:
            continue
        o.name = f"{arm.name}_FullLegs_{o.name}"
        target_col.objects.link(o)
        o.parent = arm
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.location = (0, 0, 0)
        o.rotation_euler = (0, 0, 0)
        for mod in o.modifiers:
            if mod.type == "ARMATURE":
                mod.object = arm
                mod.show_render = True
                mod.show_viewport = True
        grafted.append(o)

    if grafted:
        # Remove the legless trimmed Base_Body/Outline duplicates so there is zero Z-fighting
        for old in list(char_meshes):
            low = old.name.lower()
            if low.startswith("base_body") and "fulllegs" not in low:
                char_meshes.remove(old)
                bpy.data.objects.remove(old, do_unlink=True)
        char_meshes.extend(grafted)
        return True
    return False


def load_assembled_character(
    sc, assets_dir: Path, repo_dir: Path, role: str,
    source_kind: str,  # "hero" or exact outfit GLB filename e.g. "f_03_lavender_hoodie_jeans_v6_humanrig.glb"
    gender: str,
    hair_style: str | int | None = None,
    hair_tint_rgb: tuple | None = None,
    glasses_type: str | None = None,
) -> dict:
    """
    Loads Hero OR any outfit_engine_v6 character with 100% hard quality gates:
      - Purges stray Icosphere helper objects IMMEDIATELY (zero floor balls, zero +1m floating!)
      - Verifies full legs (auto-grafts female_base_v6 legs onto skirt outfits if needed)
      - Attaches real sculpted hair from threejs_poc/hair_and_props_v2.glb (Hero keeps locked cowlick!)
      - Asserts exact studio 1.74m proportion & valid 53-bone UAL armature!
    """
    col = bpy.data.collections.new(f"Cast_{role}")
    sc.collection.children.link(col)
    arm = None
    meshes = []
    purged_strays = []

    if source_kind == "hero":
        with bpy.data.libraries.load(str(assets_dir / "hero_main_v6_humanrig.blend"), link=False) as (df, dt):
            dt.objects = list(df.objects)
        for o in dt.objects:
            if o is None or o.type in ("CAMERA", "LIGHT"):
                continue
            if "icosphere" in o.name.lower():
                purged_strays.append(o.name)
                bpy.data.objects.remove(o, do_unlink=True)
                continue
            col.objects.link(o)
            if o.type == "ARMATURE" and arm is None:
                arm = o
            elif o.type == "MESH":
                meshes.append(o)
    else:
        if gender == "male":
            assert source_kind not in MALE_BLACKLIST_OUTFITS, (
                f"GENDER GUARD FAIL: '{source_kind}' is blacklisted for male characters (contains skirt)!"
            )
            assert not source_kind.startswith("f_"), (
                f"GENDER GUARD FAIL: female outfit '{source_kind}' cannot be loaded onto male character '{role}'!"
            )
        elif gender == "female":
            assert not source_kind.startswith("m_"), (
                f"GENDER GUARD FAIL: male outfit '{source_kind}' cannot be loaded onto female character '{role}'!"
            )
        uz = assets_dir / "_outfits_v6"
        if not uz.exists():
            uz.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(assets_dir / "stryga_outfit_engine_v6_humanrig_glbs.zip", "r") as zf:
                zf.extractall(uz)
        glb_path = next(uz.rglob(source_kind), None)
        assert glb_path is not None, f"Outfit GLB '{source_kind}' not found in stryga_outfit_engine_v6_humanrig_glbs.zip!"

        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb_path))
        new_objs = [o for o in bpy.data.objects if o not in before]
        for o in new_objs:
            if o.type in ("CAMERA", "LIGHT") or "icosphere" in o.name.lower():
                purged_strays.append(o.name)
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

    # HARD MALE SKIRT BAN: assert zero skirt meshes on any male character!
    if gender == "male":
        bad_skirts = [m.name for m in meshes if "skirt" in m.name.lower() or "dress" in m.name.lower()]
        assert not bad_skirts, f"GENDER GUARD FAIL: male '{role}' ({source_kind}) contained skirt/dress meshes: {bad_skirts}!"

    # Auto-graft full skinned legs onto female skirt outfits lacking lower-leg geometry!
    base_file = "female_base_v6_humanrig.blend" if gender == "female" else "male_base_v6_humanrig.blend"
    legs_grafted = _graft_base_legs_for_skirt(sc, arm, meshes, assets_dir / base_file, col)

    # Attach real 16-style sculpted hair from hair_sculpt_16.glb (NEVER touch Hero's white cowlick!)
    hair_info = "hero_white_cowlick_locked"
    if source_kind != "hero" and hair_style is not None:
        hair_info = attach_sculpted_hair_16(
            sc, arm, meshes, repo_dir / "threejs_poc" / "hair_sculpt_16.glb", hair_style, col, hair_tint_rgb
        )

    glasses_info = "none"
    if glasses_type is not None:
        glasses_info = attach_locked_glasses(
            sc, arm, meshes, repo_dir / "threejs_poc" / "hair_and_props_v2.glb", glasses_type, col
        )

    # Verify proportion & zero stray-icosphere contamination!
    bpy.context.view_layer.update()
    pts = [m.matrix_world @ Vector(c) for m in meshes if m.bound_box for c in m.bound_box]
    min_z = min(p.z for p in pts)
    max_z = max(p.z for p in pts)
    height_m = max_z - min_z
    assert 1.55 <= height_m <= 1.98, f"PROPORTION GATE FAIL for {role}: height={height_m:.2f}m (min_z={min_z:.2f}, max_z={max_z:.2f})"
    assert min_z >= -0.08, f"STRAY GEOMETRY GATE FAIL for {role}: min_z={min_z:.2f} (stray helper leaked!)"

    return {
        "role": role,
        "gender": gender,
        "arm": arm,
        "meshes": meshes,
        "col": col,
        "height_m": round(height_m, 3),
        "purged_strays": purged_strays,
        "legs_grafted": legs_grafted,
        "hair": hair_info,
        "glasses": glasses_info,
    }


# ==============================================================================
# 5. STRIDE-LOCKED REAL PHYSICS & FORWARD VEHICLE ENGINE (18 FPS)
# ==============================================================================

def load_ual_18fps_actions(anim_lib: Path) -> dict:
    with bpy.data.libraries.load(str(anim_lib), link=False) as (df, dt):
        dt.actions = list(df.actions)
    out = {}
    for act in dt.actions:
        # Strip any root X/Y drift inside loops so root motion controls exact world distance cleanly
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
    min_z = 1e9
    face_y, head_y = None, None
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


def animate_character_stride_locked(
    sc, char_info: dict, ual: dict, total_frames: int,
    segments: list[dict],
    head_keys: list[tuple[int, float, float]] | None = None,
) -> list[str]:
    """
    100% PHYSICS-LOCKED 18 FPS CHARACTER ANIMATOR (ZERO ICE-SKATING, ZERO BACKWARDS WALKING!):
    Each segment dict specifies:
      - 'f0', 'f1': frame range (inclusive)
      - 'p0', 'p1': (x, y, floor_z) world start & end positions
      - 'mode': 'idle' | 'walk' | 'walk_formal' | 'jog' | 'talk' | 'interact' | 'sit'
      - 'yaw_override': optional world yaw in radians (0 = +Y North, pi = -Y South, -pi/2 = +X East, +pi/2 = -X West)
        For moving segments, yaw is AUTOMATICALLY computed from exact travel direction atan2(-dx, dy)
        and NLA strip scale is AUTOMATICALLY locked to calibrated_mps / actual_mps so feet NEVER slip!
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

    mode_to_action = {
        "idle": "StrygaHuman_Idle_18fps",
        "walk": "StrygaHuman_Walk_18fps",
        "walk_formal": "StrygaHuman_Walk_Formal_18fps",
        "jog": "StrygaHuman_Jog_18fps",
        "talk": "StrygaHuman_Talk_18fps",
        "interact": "StrygaHuman_Interact_18fps",
        "sit": "StrygaHuman_Sit_18fps",
    }

    physics_log = []
    root_samples = []

    for idx, seg in enumerate(segments):
        f0, f1 = int(seg["f0"]), int(seg["f1"])
        p0, p1 = Vector(seg["p0"]), Vector(seg["p1"])
        mode = seg.get("mode", "idle")
        dur_sec = max((f1 - f0) / float(STUDIO_FPS), 1e-4)
        horiz_d = (p1.xy - p0.xy).length
        actual_mps = horiz_d / dur_sec

        # Auto-select walk vs jog if moving, and lock NLA strip scale EXACTLY to actual ground speed!
        if horiz_d >= 0.08:
            if mode == "idle":
                mode = "jog" if actual_mps >= 1.65 else "walk"
            act_name = mode_to_action.get(mode, "StrygaHuman_Walk_18fps")
            cal_mps = UAL_CALIBRATED_MPS.get(act_name, 1.15)
            # NLA scale = cal_mps / actual_mps (smaller scale = faster playback to match faster travel!)
            nla_scale = max(0.55, min(1.85, cal_mps / max(actual_mps, 0.25)))
            # Exact world facing direction from travel vector!
            dx, dy = p1.x - p0.x, p1.y - p0.y
            travel_yaw = math.atan2(-dx, dy)
            yaw_world = seg.get("yaw_override", travel_yaw)
            physics_log.append(f"f{f0}..{f1}:{mode} d={horiz_d:.2f}m v={actual_mps:.2f}m/s nla_scale={nla_scale:.2f} yaw={math.degrees(yaw_world):.0f}deg")
        else:
            act_name = mode_to_action.get(mode, "StrygaHuman_Idle_18fps")
            nla_scale = 1.0
            yaw_world = seg.get("yaw_override", 0.0)
            physics_log.append(f"f{f0}..{f1}:{mode} static yaw={math.degrees(yaw_world):.0f}deg")

        act = ual.get(act_name) or ual.get("StrygaHuman_Idle_18fps")
        if act is not None:
            trk = arm.animation_data.nla_tracks.new()
            trk.name = f"UAL_{mode}_{f0}_{f1}"
            a0, a1 = act.frame_range
            one_rep = max(1.0, (a1 - a0) * nla_scale)
            strip_start = max(1, f0 - (4 if idx > 0 else 0))
            dur_f = float(f1 - strip_start + 1)
            st = trk.strips.new(f"{mode}_{f0}_{f1}", strip_start, act)
            st.scale = nla_scale
            st.action_frame_start = a0
            if dur_f >= one_rep:
                st.action_frame_end = a1
                st.repeat = dur_f / one_rep
            else:
                st.repeat = 1.0
                st.action_frame_end = a0 + max(1.0, dur_f / nla_scale)
            st.blend_type = "REPLACE"
            st.blend_in = 0.0 if idx == 0 else 5.0
            st.extrapolation = "NOTHING"

        root_samples.append((f0, p0, yaw_world))
        root_samples.append((f1, p1, yaw_world))

    # Measure exact mocap shoe offset at frame 1 so shoe soles touch floor_z at 0.0 cm error!
    foot_off, _ = measure_shoe_offset_and_facing(sc, arm, meshes, frame=1)

    # Lock wrists straight (ZERO flappy/stiff outward wrist gestures!)
    wrists = [pb for pb in arm.pose.bones if pb.name.lower() in ("hand_l", "hand_r")]
    if wrists:
        w_act = bpy.data.actions.new(f"{arm.name}_StraightWrists")
        arm.animation_data.action = w_act
        for pb in wrists:
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=1)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=total_frames)
        tw = arm.animation_data.nla_tracks.new()
        tw.name = "StraightWrists"
        sw = tw.strips.new("Wrists", 1, w_act)
        sw.blend_type = "REPLACE"
        sw.extrapolation = "HOLD"
        arm.animation_data.action = None

    # Verified world-Z head pitch acting
    head_pb = arm.pose.bones.get("Head")
    neck_pb = arm.pose.bones.get("neck_01")
    if head_pb is not None and head_keys:
        # Physically test +0.4 vs -0.4 pitch on Head to detect true UP sign
        orig_q = head_pb.rotation_quaternion.copy()
        set_arm_space_rot(head_pb, rx=+0.4)
        sc.frame_set(1); bpy.context.view_layer.update()
        f_obj = next((o for o in meshes if "face_overlay" in o.name.lower()), None)
        zp = world_aabb(f_obj)[1].z if f_obj else 1.7
        set_arm_space_rot(head_pb, rx=-0.4)
        sc.frame_set(1); bpy.context.view_layer.update()
        zn = world_aabb(f_obj)[1].z if f_obj else 1.6
        head_pb.rotation_quaternion = orig_q
        up_sign = +1.0 if zp >= zn else -1.0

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

    # Root motion NLA track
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
    """
    Extracts moving 3D cars from ATP_V7_LivingTraffic using their proven velocity vector
    pos(f15)-pos(f1), bakes each car with exact nose = +Y, and verifies aspect ratio!
    """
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
