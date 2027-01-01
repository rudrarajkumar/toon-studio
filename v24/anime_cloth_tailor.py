"""
Stryga Realistic-Yet-2D Anime Cloth Tailor & Dynamic Fold-Shadow Engine (Blender 4.1.1 EEVEE Legacy + GLB).
Modeled directly on the HarisoESP 2D-anime 3D garment style:
  1. Subdivides garment geometry in REST pose for smooth physical creasing when human joints bend.
  2. Reshapes tight tubes into relaxed, realistic fabric silhouettes (torso drape, puffed sleeves with
     blousing above ribbed wrist cuffs, tailored anime trousers with ankle stacking, pleated skirt flare).
  3. Sculpts directional cloth-fold ridges around armpits, elbows, waist hem, knees & ankles so bends
     produce crisp 2D fold shadows + adds lightweight CORRECTIVE_SMOOTH after ARMATURE.
  4. Automatically pushes attached surface details (kei_logo, chest pins, pockets, drawstrings, buttons)
     outward to sit cleanly on top of the relaxed cloth with zero clipping.
  5. Rebuilds 100% matched backface-culled deep indigo (#1C153A) outlines that deform 1:1 with the rig.
  6. Applies fast live 2-Tone Cool Cel + Local AO Fold/Crumple Shadow shader in .blend AND exports
     100% true-color Principled BSDF materials in .glb (fixing the white-dress GLB bug permanently).
"""
import math
import bmesh
import bpy
from mathutils import Vector

INK_RGBA = (0.11, 0.08, 0.22, 1.0)  # Deep anime indigo-navy #1C153A

CLOTH_INCLUDE_TOKENS = (
    "cloth", "top", "hoodie", "hood", "shirt", "jacket", "coat", "sweater",
    "knit", "polo", "blouse", "suit", "vest", "pants", "jean", "chino",
    "trouser", "jogger", "skirt", "dress", "track", "sleeve", "blazer",
    "cardigan", "tunic", "legging", "athleisure", "shorts", "apron",
    "overcoat", "bomber", "trucker", "oxford", "sweatshirt", "tee",
)

CLOTH_EXCLUDE_TOKENS = (
    "_outline", "_ink", "outline", "body", "skin", "head", "face", "eye",
    "mouth", "brow", "lash", "hair", "cowlick", "hand", "finger", "foot",
    "shoe", "snk", "sneaker", "sole", "lace", "boot", "sock", "logo", "kei",
    "pin", "button", "drawstring", "cord", "zip", "glasses", "sunglass",
    "cap", "hat", "beanie", "belt", "buckle", "cuff", "collar", "tie",
    "pocket", "lapel", "badge", "earpiece", "mustache", "beard", "pet",
    "dog", "cat", "floor", "ground", "city", "tile", "bldg", "veh", "car", "bus",
)

DETAIL_OFFSET_TOKENS = (
    "kei", "logo", "pocket", "drawstring", "cord", "pin", "button",
    "badge", "zip", "tie", "lapel", "cuff", "collar", "belt", "buckle",
)

# Fallback hero palette strictly if a mesh has lost color to pure white in a prior GLB round-trip
HERO_FALLBACK_COLORS = {
    "top":    (0.32, 0.36, 0.33),  # Hero signature charcoal-olive hoodie
    "hood":   (0.32, 0.36, 0.33),
    "pocket": (0.29, 0.33, 0.30),
    "cuff":   (0.24, 0.27, 0.25),
    "pants":  (0.22, 0.23, 0.25),  # Hero dark charcoal joggers
    "jogger": (0.22, 0.23, 0.25),
}


def get_or_create_anime_ink_material() -> bpy.types.Material:
    mat = bpy.data.materials.get("Stryga_AnimeInk_Indigo")
    if mat is None:
        mat = bpy.data.materials.new("Stryga_AnimeInk_Indigo")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = INK_RGBA
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = INK_RGBA
        bsdf.inputs["Emission Strength"].default_value = 0.85
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    mat.diffuse_color = INK_RGBA
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = True
    if hasattr(mat, "blend_method"):
        mat.blend_method = "OPAQUE"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"
    return mat


def _is_near_white(rgb) -> bool:
    return (rgb[0] > 0.94 and rgb[1] > 0.94 and rgb[2] > 0.94)


def extract_true_material_color(mat, obj_name: str = "") -> tuple[tuple[float, float, float], object | None]:
    """
    Extracts the genuine garment color or image texture from ANY Blender NPR or Principled node tree
    (never fooled by a white Diffuse feeding ShaderToRGB!).
    """
    if not mat:
        return (0.45, 0.50, 0.58), None

    # 1) Respect already-stored true color if previously tagged
    if "stryga_base_rgb" in mat:
        c = tuple(float(v) for v in mat["stryga_base_rgb"][:3])
        tex = None
        if mat.use_nodes and mat.node_tree:
            for n in mat.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image is not None:
                    tex = n.image
                    break
        return c, tex

    tex_img = None
    candidates = []

    if mat.use_nodes and mat.node_tree:
        nodes = list(mat.node_tree.nodes)
        for n in nodes:
            if n.type == "TEX_IMAGE" and n.image is not None:
                tex_img = n.image
                break

        # Priority A: ShaderNodeMix (RGBA A/B inputs — where custom cel shaders store base color)
        for n in nodes:
            if n.type == "MIX" and getattr(n, "data_type", "") == "RGBA":
                for idx in (6, 7):
                    if idx < len(n.inputs) and not n.inputs[idx].is_linked:
                        val = tuple(float(v) for v in n.inputs[idx].default_value[:3])
                        if not _is_near_white(val):
                            candidates.append((1, val))
            elif n.type == "MIX_RGB":
                for idx in (1, 2):
                    if idx < len(n.inputs) and not n.inputs[idx].is_linked:
                        val = tuple(float(v) for v in n.inputs[idx].default_value[:3])
                        if not _is_near_white(val):
                            candidates.append((1, val))

        # Priority B: Explicit RGB node
        for n in nodes:
            if n.type == "RGB":
                val = tuple(float(v) for v in n.outputs[0].default_value[:3])
                if not _is_near_white(val):
                    candidates.append((2, val))

        # Priority C: Principled BSDF Base Color
        for n in nodes:
            if n.type == "BSDF_PRINCIPLED":
                bc = n.inputs.get("Base Color")
                if bc and not bc.is_linked:
                    val = tuple(float(v) for v in bc.default_value[:3])
                    candidates.append((3 if not _is_near_white(val) else 8, val))

        # Priority D: ColorRamp brightest stop (if colored, not pure grayscale cel ramp)
        for n in nodes:
            if n.type == "VALTORGB" and len(n.color_ramp.elements) >= 1:
                el = n.color_ramp.elements[-1]
                val = tuple(float(v) for v in el.color[:3])
                sat = max(val) - min(val)
                if not _is_near_white(val) and (sat > 0.04 or max(val) < 0.85):
                    candidates.append((4, val))

        # Priority E: Emission / Diffuse (only if non-white)
        for n in nodes:
            if n.type in ("EMISSION", "BSDF_DIFFUSE"):
                c_in = n.inputs.get("Color")
                if c_in and not c_in.is_linked:
                    val = tuple(float(v) for v in c_in.default_value[:3])
                    if not _is_near_white(val):
                        candidates.append((5, val))

    dc = tuple(float(v) for v in mat.diffuse_color[:3])
    if not _is_near_white(dc):
        candidates.append((6, dc))

    if candidates:
        candidates.sort(key=lambda t: t[0])
        chosen = candidates[0][1]
    else:
        chosen = dc

    # Guard against washed-out Hero cloth fallback if no texture & near-white
    low_all = (mat.name + " " + obj_name).lower()
    if tex_img is None and _is_near_white(chosen) and ("hero" in low_all):
        for k, col in HERO_FALLBACK_COLORS.items():
            if k in low_all and "white" not in low_all and "undershirt" not in low_all:
                chosen = col
                break

    return chosen, tex_img


def apply_hariso_anime_cloth_shader(mat, obj_name: str = "") -> tuple[float, float, float]:
    """
    Rebuilds a cloth material into the fast HarisoESP 2D-Anime Fold-Shadow Cel Shader:
      Final = (BaseColor or TexImage) * Crisp2ToneCel(CoolIndigoShadow) * LocalAOBendCreaseShadow
    Stores exact true RGB in mat['stryga_base_rgb'] for 100% faithful GLB export.
    """
    rgb, tex_img = extract_true_material_color(mat, obj_name)
    mat["stryga_base_rgb"] = list(rgb)
    mat["stryga_is_anime_cloth"] = True
    mat.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_n = nt.nodes.new("ShaderNodeOutputMaterial")

    # 1) Hard 2-tone anime directional cel shading (cool indigo-tinted shadow band!)
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    cel_ramp = nt.nodes.new("ShaderNodeValToRGB")
    cel_ramp.color_ramp.interpolation = "LINEAR"
    cel_ramp.color_ramp.elements[0].position = 0.25
    cel_ramp.color_ramp.elements[0].color = (0.56, 0.58, 0.72, 1.0)  # Signature cool anime shadow
    cel_ramp.color_ramp.elements[1].position = 0.30
    cel_ramp.color_ramp.elements[1].color = (1.00, 1.00, 1.00, 1.0)  # Crisp bright lit tone
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
    nt.links.new(s2r.outputs["Color"], cel_ramp.inputs["Fac"])

    # 2) Real-time Local Ambient Occlusion fold & bend-crumple crease shadows!
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 4
    ao.only_local = True
    ao.inside = False
    ao.inputs["Distance"].default_value = 0.18
    fold_ramp = nt.nodes.new("ShaderNodeValToRGB")
    fold_ramp.color_ramp.interpolation = "LINEAR"
    fold_ramp.color_ramp.elements[0].position = 0.44
    fold_ramp.color_ramp.elements[0].color = (0.46, 0.48, 0.64, 1.0)  # Deep crisp fold-crease shadow
    fold_ramp.color_ramp.elements[1].position = 0.72
    fold_ramp.color_ramp.elements[1].color = (1.00, 1.00, 1.00, 1.0)
    nt.links.new(ao.outputs["AO"], fold_ramp.inputs["Fac"])

    # 3) Combine Cel * FoldShadow -> then multiply onto BaseColor (or TexImage)
    mix_sh = nt.nodes.new("ShaderNodeMix")
    mix_sh.data_type = "RGBA"
    mix_sh.blend_type = "MULTIPLY"
    mix_sh.inputs[0].default_value = 1.0
    nt.links.new(cel_ramp.outputs["Color"], mix_sh.inputs[6])
    nt.links.new(fold_ramp.outputs["Color"], mix_sh.inputs[7])

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.blend_type = "MULTIPLY"
    mix_col.inputs[0].default_value = 1.0
    if tex_img is not None:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = tex_img
        nt.links.new(tn.outputs["Color"], mix_col.inputs[6])
    else:
        mix_col.inputs[6].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    nt.links.new(mix_sh.outputs[2], mix_col.inputs[7])

    nt.links.new(mix_col.outputs[2], out_n.inputs["Surface"])
    if hasattr(mat, "blend_method"):
        mat.blend_method = "OPAQUE"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "OPAQUE"
    return rgb


def convert_all_anime_cloth_mats_for_glb() -> int:
    """
    Rewires anime cloth materials into glTF 2.0-compliant Principled BSDF right before GLB export
    so every Android/WebGL/Three.js viewer shows 100% accurate vibrant garment colors (NEVER white!).
    """
    n_conv = 0
    for mat in bpy.data.materials:
        if not mat or not mat.get("stryga_is_anime_cloth"):
            continue
        rgb = tuple(float(v) for v in mat.get("stryga_base_rgb", [0.4, 0.45, 0.5])[:3])
        tex_img = None
        if mat.use_nodes and mat.node_tree:
            for n in mat.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image is not None:
                    tex_img = n.image
                    break
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.92
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.05
        if tex_img is not None:
            tn = nt.nodes.new("ShaderNodeTexImage")
            tn.image = tex_img
            nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
        n_conv += 1
    return n_conv


def is_tailorable_cloth_mesh(obj, arm_obj) -> bool:
    if obj.type != "MESH" or not obj.data or obj.hide_render:
        return False
    low = obj.name.lower()
    if any(ex in low for ex in CLOTH_EXCLUDE_TOKENS):
        return False
    # Must belong to this character's armature
    bound = (obj.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in obj.modifiers)
    if not bound:
        return False
    if any(inc in low for inc in CLOTH_INCLUDE_TOKENS):
        return True
    return False


def is_cloth_detail_mesh(obj, arm_obj) -> bool:
    if obj.type != "MESH" or not obj.data or obj.hide_render:
        return False
    low = obj.name.lower()
    if "_outline" in low or "_ink" in low or "outline" in low:
        return False
    bound = (obj.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in obj.modifiers)
    if not bound:
        return False
    return any(tok in low for tok in DETAIL_OFFSET_TOKENS)


def classify_cloth_type(name: str) -> str:
    low = name.lower()
    if any(k in low for k in ("skirt", "dress")):
        return "skirt_dress"
    if any(k in low for k in ("pant", "jean", "chino", "trouser", "jogger", "track", "short", "legging")):
        return "pants"
    if "hood" in low and "hoodie" not in low:
        return "hood"
    return "top"


def find_old_outline_siblings(cloth_obj) -> list:
    """Finds legacy *_Outline / *_Ink sibling meshes matching cloth_obj so they can be replaced cleanly."""
    base = cloth_obj.name
    for suf in ("_Mesh", ".001", ".002", ".003"):
        if base.endswith(suf):
            base = base[:-len(suf)]
    blow = base.lower()
    out = []
    for o in bpy.data.objects:
        if o == cloth_obj or o.type != "MESH":
            continue
        olow = o.name.lower()
        if ("_outline" in olow or "_ink" in olow) and olow.startswith(blow):
            out.append(o)
    return out


def rebuild_matched_outline_mesh(cloth_obj, arm_obj, ink_mat, outline_thick: float = 0.0046):
    """Creates a crisp 1:1 rigged deep-indigo backface-culled outline shell directly from the newly tailored cloth."""
    ink_me = cloth_obj.data.copy()
    ink_me.name = f"{cloth_obj.name}_AnimeInk_Mesh"
    ink_me.materials.clear()
    ink_me.materials.append(ink_mat)

    bm = bmesh.new()
    bm.from_mesh(ink_me)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * outline_thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(ink_me)
    bm.free()
    ink_me.polygons.foreach_set("use_smooth", [True] * len(ink_me.polygons))
    ink_me.update()

    ink_obj = bpy.data.objects.new(f"{cloth_obj.name}_AnimeInk", ink_me)
    for col in cloth_obj.users_collection:
        col.objects.link(ink_obj)
    ink_obj.parent = cloth_obj.parent
    ink_obj.parent_type = cloth_obj.parent_type
    ink_obj.parent_bone = cloth_obj.parent_bone
    ink_obj.matrix_parent_inverse = cloth_obj.matrix_parent_inverse.copy()
    ink_obj.matrix_basis = cloth_obj.matrix_basis.copy()

    # Copy exact vertex groups & Armature + Corrective Smooth modifiers so outline moves 1:1 with cloth!
    for vg in cloth_obj.vertex_groups:
        ink_obj.vertex_groups.new(name=vg.name)
    for m in cloth_obj.modifiers:
        if m.type == "ARMATURE":
            nm = ink_obj.modifiers.new(name=m.name, type="ARMATURE")
            nm.object = arm_obj
            nm.use_deform_preserve_volume = True
        elif m.type == "CORRECTIVE_SMOOTH":
            nm = ink_obj.modifiers.new(name=m.name, type="CORRECTIVE_SMOOTH")
            nm.factor = m.factor
            nm.iterations = m.iterations
            nm.smooth_type = m.smooth_type
    return ink_obj


def tailor_single_cloth_mesh(obj, arm_obj, ctype: str, is_city_npc: bool = False) -> tuple[int, int]:
    """
    Upgrades cloth mesh geometry in REST pose:
      - Subdivides once (Catmull-Clark) if low-poly so elbows/knees/waist bend & crumple smoothly.
      - Relaxes tight tubes into realistic-yet-2D HarisoESP silhouettes with cuff blousing & ankle stacking.
      - Sculpts subtle realistic fold/crumple ridges in joint tension zones (armpits, elbows, waist, knees, ankles).
      - Adds lightweight CORRECTIVE_SMOOTH for realistic joint-bend creasing.
    """
    me = obj.data
    if me.users > 1:
        obj.data = me.copy()
        me = obj.data

    # 1) Subdivide once in REST pose (capped for city NPCs so 32 NPCs stay blazingly fast on RTX 4070!)
    poly_cap = 1600 if is_city_npc else 3600
    if len(me.polygons) < poly_cap and obj.name in bpy.context.view_layer.objects:
        obj.hide_viewport = False
        obj.hide_set(False)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        sub = obj.modifiers.new(name="TailorSubsurf", type="SUBSURF")
        sub.levels = 1
        sub.render_levels = 1
        try:
            bpy.ops.object.modifier_move_to_index(modifier=sub.name, index=0)
            bpy.ops.object.modifier_apply(modifier=sub.name)
        except Exception:
            obj.modifiers.remove(sub)
        me = obj.data

    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()

    # Build bone-group lookup on vertex groups
    vg_names = {vg.index: vg.name.lower() for vg in obj.vertex_groups}

    # Compute local Z bounds of this garment piece for collar/hem/ankle profiling
    zs = [v.co.z for v in me.vertices]
    if not zs:
        return 0, 0
    z_min, z_max = min(zs), max(zs)
    z_span = max(z_max - z_min, 1e-4)

    # Also compute key joint Z heights in mesh local space from the Humanoid Armature
    inv_m = obj.matrix_world.inverted()

    def bone_local_pt(bname, head=True):
        b = arm_obj.data.bones.get(bname)
        if not b:
            return None
        wp = arm_obj.matrix_world @ (b.head_local if head else b.tail_local)
        return inv_m @ wp

    p_pelvis = bone_local_pt("pelvis", True)
    p_chest = bone_local_pt("spine_03", True)
    p_neck = bone_local_pt("neck_01", True)
    p_elb_l = bone_local_pt("lowerarm_l", True)
    p_elb_r = bone_local_pt("lowerarm_r", True)
    p_wr_l = bone_local_pt("hand_l", True)
    p_wr_r = bone_local_pt("hand_r", True)
    p_knee_l = bone_local_pt("calf_l", True)
    p_knee_r = bone_local_pt("calf_r", True)
    p_ank_l = bone_local_pt("foot_l", True)
    p_ank_r = bone_local_pt("foot_r", True)

    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()

    # Pre-read vertex group weights from me.vertices (same vertex order as bm.verts)
    v_infos = []
    for v in me.vertices:
        w_torso = w_uarm = w_larm = w_hand = w_thigh = w_calf = w_foot = w_neck = 0.0
        for g in v.groups:
            bn = vg_names.get(g.group, "")
            wt = g.weight
            if bn in ("pelvis", "spine_01", "spine_02", "spine_03", "clavicle_l", "clavicle_r"):
                w_torso += wt
            elif bn in ("neck_01", "head"):
                w_neck += wt
            elif bn in ("upperarm_l", "upperarm_r"):
                w_uarm += wt
            elif bn in ("lowerarm_l", "lowerarm_r"):
                w_larm += wt
            elif bn in ("hand_l", "hand_r"):
                w_hand += wt
            elif bn in ("thigh_l", "thigh_r"):
                w_thigh += wt
            elif bn in ("calf_l", "calf_r"):
                w_calf += wt
            elif bn in ("foot_l", "foot_r", "ball_l", "ball_r"):
                w_foot += wt
        v_infos.append((w_torso, w_neck, w_uarm, w_larm, w_hand, w_thigh, w_calf, w_foot))

    # Tailor each vertex: relaxed silhouette + realistic cuff/hem blousing + directional fold ridges!
    for bv, (w_torso, w_neck, w_uarm, w_larm, w_hand, w_thigh, w_calf, w_foot) in zip(bm.verts, v_infos):
        p = bv.co
        n = bv.normal
        if n.length < 1e-5:
            continue
        u_z = (p.z - z_min) / z_span  # 0=bottom hem, 1=top collar

        # 1) Base relaxed-fit garment inflation (HarisoESP proportions)
        inflate = 0.0
        fold = 0.0
        ang = math.atan2(p.y, p.x)

        if ctype == "top":
            # Relaxed torso drape (tapers smoothly at neck & bottom hem cuff, puffs slightly at waist blousing!)
            hem_blouse = math.exp(-((u_z - 0.14) / 0.11) ** 2) * 0.008
            neck_taper = 1.0 - min(1.0, w_neck * 0.85)
            t_inf = (0.015 + hem_blouse) * neck_taper * (0.45 + 0.55 * math.sin(min(1.0, u_z) * math.pi * 0.92))
            # Relaxed sleeves with blousing right above wrist cuffs
            s_inf = 0.012 * (w_uarm + w_larm) * (1.0 - min(1.0, w_hand * 0.90))
            if p_wr_l and p_wr_r:
                d_wr = min((p - p_wr_l).length, (p - p_wr_r).length)
                if d_wr < 0.11:
                    s_inf += math.exp(-((d_wr - 0.055) / 0.032) ** 2) * 0.006 * (w_larm)
            inflate = t_inf * min(1.0, w_torso + 0.15) + s_inf

            # Sculpted realistic fabric folds: armpit diagonal tension + elbow creases + waist hem stacking!
            # Waist-hem subtle horizontal pleats
            if u_z < 0.35 and w_torso > 0.4:
                fold += 0.0036 * math.sin(u_z * 26.0 + math.cos(ang * 3.0) * 1.3) * (1.0 - u_z / 0.35)
            # Chest/armpit diagonal drape lines
            if p_chest and w_torso > 0.3:
                d_armpit = abs(p.z - (p_chest.z - 0.04))
                if d_armpit < 0.16:
                    fold += 0.0032 * math.sin((p.z * 22.0) + abs(p.x) * 18.0) * (1.0 - d_armpit / 0.16)
            # Elbow bend fold creases
            if p_elb_l and p_elb_r and (w_uarm + w_larm) > 0.4:
                d_el = min((p - p_elb_l).length, (p - p_elb_r).length)
                if d_el < 0.12:
                    fold += 0.0038 * math.sin(d_el * 58.0 + ang * 2.0) * (1.0 - d_el / 0.12)

        elif ctype == "pants":
            # Relaxed anime trousers (wider than skinny rubber-hose legs, gentle stacking above ankles!)
            leg_inf = (0.015 * w_thigh + 0.013 * w_calf + 0.011 * w_torso) * (1.0 - min(1.0, w_foot * 0.85))
            # Ankle fabric stacking puff just above the shoes
            if p_ank_l and p_ank_r:
                d_ank = min((p - p_ank_l).length, (p - p_ank_r).length)
                if d_ank < 0.14:
                    leg_inf += math.exp(-((d_ank - 0.065) / 0.038) ** 2) * 0.007 * w_calf
                    fold += 0.0038 * math.sin(p.z * 52.0 + ang * 2.0) * (1.0 - d_ank / 0.14)
            # Knee bend crease ridges
            if p_knee_l and p_knee_r and (w_thigh + w_calf) > 0.4:
                d_kn = min((p - p_knee_l).length, (p - p_knee_r).length)
                if d_kn < 0.13:
                    fold += 0.0040 * math.sin(p.z * 48.0 + math.cos(ang) * 1.4) * (1.0 - d_kn / 0.13)
            # Hip/crotch diagonal creases
            if p_pelvis and w_thigh > 0.25:
                d_hip = abs(p.z - (p_pelvis.z - 0.05))
                if d_hip < 0.14:
                    fold += 0.0032 * math.sin(p.z * 32.0 + abs(p.x) * 20.0) * (1.0 - d_hip / 0.14)
            inflate = leg_inf

        elif ctype == "skirt_dress":
            # Crisp A-line pleated drape!
            flare = max(0.0, (0.65 - u_z)) * 0.032
            inflate = 0.012 + flare
            fold = 0.0045 * math.sin(ang * 8.0) * max(0.0, 0.75 - u_z)

        elif ctype == "hood":
            inflate = 0.010
            fold = 0.0032 * math.sin(p.z * 36.0 + ang * 2.0)

        bv.co = p + n * (inflate + fold)

    # Light relaxation pass keeps crease edges crisp without jagged self-intersections
    bmesh.ops.smooth_vert(bm, verts=bm.verts, factor=0.18, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()

    # Add lightweight CORRECTIVE_SMOOTH right after ARMATURE for smooth joint-bend creasing!
    has_cs = any(m.type == "CORRECTIVE_SMOOTH" for m in obj.modifiers)
    if not has_cs:
        cs = obj.modifiers.new(name="AnimeClothFoldSmooth", type="CORRECTIVE_SMOOTH")
        cs.factor = 0.35
        cs.iterations = 2
        cs.smooth_type = "LENGTH_WEIGHTED"

    return len(me.vertices), len(me.polygons)


def offset_attached_detail_mesh(obj, arm_obj, radial_push: float = 0.015):
    """Pushes kei_logo, chest pins, pockets & drawstrings cleanly outward so they sit ON TOP of relaxed cloth."""
    low = obj.name.lower()
    # Cuffs & collars only need tiny push; back logo / pockets / pins / drawstrings need full torso clearance
    if any(k in low for k in ("cuff", "collar", "belt", "buckle")):
        push = 0.009
    elif any(k in low for k in ("kei", "logo", "pin", "badge", "button", "zip", "tie")):
        push = radial_push + 0.004
    else:
        push = radial_push

    me = obj.data
    if me.users > 1:
        obj.data = me.copy()
        me = obj.data

    p_pel = arm_obj.data.bones.get("pelvis")
    center_w = (arm_obj.matrix_world @ p_pel.head_local) if p_pel else arm_obj.matrix_world.translation
    center_l = obj.matrix_world.inverted() @ center_w

    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    for bv in bm.verts:
        rad = Vector((bv.co.x - center_l.x, bv.co.y - center_l.y, 0.0))
        if rad.length > 1e-4:
            dir_v = rad.normalized()
            bv.co += dir_v * push
        else:
            bv.co += bv.normal * push
    bm.to_mesh(me)
    bm.free()
    me.update()


def upgrade_character_clothes_to_hariso_2d_anime(arm_obj, is_city_npc: bool = False) -> dict:
    """
    Applies the complete HarisoESP Realistic-Yet-2D Anime Cloth Upgrade to ONE rigged humanoid character:
      - Tailors all garments in REST pose + sculpts realistic fold creases + adds CORRECTIVE_SMOOTH.
      - Offsets attached pockets/logos/drawstrings cleanly outside the relaxed cloth.
      - Replaces legacy tight cloth outlines with 100% matched deep-indigo #1C153A outlines.
      - Applies fast Hariso 2-Tone Cool Cel + Local AO Fold/Crumple Shadow shader to every cloth material.
    """
    old_pose = arm_obj.data.pose_position
    arm_obj.data.pose_position = "REST"
    bpy.context.view_layer.update()

    ink_mat = get_or_create_anime_ink_material()

    cloth_objs = [o for o in list(bpy.data.objects) if is_tailorable_cloth_mesh(o, arm_obj)]
    detail_objs = [o for o in list(bpy.data.objects) if is_cloth_detail_mesh(o, arm_obj)]

    tailored_count = 0
    details_offset = 0
    outlines_rebuilt = 0
    mats_shaded = {}

    for cobj in cloth_objs:
        ctype = classify_cloth_type(cobj.name)
        # Remove old tight outline siblings BEFORE rebuilding matched outline!
        for old_ink in find_old_outline_siblings(cobj):
            if old_ink.name in bpy.data.objects:
                bpy.data.objects.remove(old_ink, do_unlink=True)

        tailor_single_cloth_mesh(cobj, arm_obj, ctype, is_city_npc=is_city_npc)
        tailored_count += 1

        # Apply Hariso 2D Anime Fold-Shadow Cel Shader to all materials on this cloth piece
        for sl in cobj.material_slots:
            if sl.material and "ink" not in sl.material.name.lower() and "outline" not in sl.material.name.lower():
                rgb = apply_hariso_anime_cloth_shader(sl.material, cobj.name)
                mats_shaded[sl.material.name] = tuple(round(v, 2) for v in rgb)

        # Rebuild 100% matched deep-indigo #1C153A outline
        thick = 0.0044 if not is_city_npc else 0.0050
        rebuild_matched_outline_mesh(cobj, arm_obj, ink_mat, outline_thick=thick)
        outlines_rebuilt += 1

    # Push pockets, kei_logo, drawstrings, collars, cuffs & buttons cleanly outside the relaxed cloth
    for dobj in detail_objs:
        # Also remove & rebuild any legacy outline sibling on pockets/cuffs/collars so they stay crisp!
        has_old_ink = find_old_outline_siblings(dobj)
        for oi in has_old_ink:
            if oi.name in bpy.data.objects:
                bpy.data.objects.remove(oi, do_unlink=True)

        offset_attached_detail_mesh(dobj, arm_obj, radial_push=0.015)
        details_offset += 1

        # Shade non-logo detail fabrics (pockets, cuffs, collars, ties, belts) with matching anime cel shader!
        dlow = dobj.name.lower()
        if not any(k in dlow for k in ("kei", "logo", "pin", "badge", "button")):
            for sl in dobj.material_slots:
                if sl.material and "ink" not in sl.material.name.lower() and "outline" not in sl.material.name.lower():
                    rgb = apply_hariso_anime_cloth_shader(sl.material, dobj.name)
                    mats_shaded[sl.material.name] = tuple(round(v, 2) for v in rgb)
        if has_old_ink and not any(k in dlow for k in ("kei", "logo")):
            rebuild_matched_outline_mesh(dobj, arm_obj, ink_mat, outline_thick=0.0036)
            outlines_rebuilt += 1

    arm_obj.data.pose_position = old_pose
    bpy.context.view_layer.update()

    return {
        "tailored_meshes": tailored_count,
        "details_offset": details_offset,
        "outlines_rebuilt": outlines_rebuilt,
        "mats_shaded": mats_shaded,
    }
