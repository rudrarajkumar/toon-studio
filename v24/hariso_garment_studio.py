"""
Stryga Seamless Welded-Shoulder 3D Hariso Anime Wardrobe Engine (Blender 4.1.1 EEVEE Legacy + Matte 2D GLB).
Fixes ALL structural wardrobe flaws permanently:
  1. SEAMLESS WELDED SHOULDERS: Builds Torso + Trapezius Neck Slope + Rounded Shoulders + Both Sleeves
     as ONE continuous quad-welded manifold mesh (extruded directly from 8-vert armhole openings) then
     Catmull-Clark subdivided -> ZERO shoulder gaps, ZERO flat pipe rims, ZERO boxy robot pads.
  2. SEAMLESS WELDED TROUSERS: Builds Pelvis + Crotch Bridge + Both Trouser Legs as ONE welded mesh.
  3. ZERO CROSS-LIMB STRETCHING: Analytical 53-bone Humanoid UAL skinning applied on the base quad cage
     before subdivision with 100% Left/Right limb isolation (zero ankle bridges, zero armpit-to-rib sticking).
  4. STRICT RADIAL LAYER STACK: Pants < Inner White Hem < Waist Rib < Bloused Torso (zero waist poke-through).
  5. FULL KEI_LOGO BACK PROJECTION: Projects Hero's kei_logo cleanly onto the evaluated outer hoodie back
     (+8mm proud, safely below the resting hood) and preserves original vibrant outfit colors.
"""
import math
import bmesh
import bpy
from mathutils import Matrix, Vector

INK_RGBA = (0.11, 0.08, 0.22, 1.0)  # Deep anime indigo #1C153A

OLD_CLOTH_TOKENS = (
    "hariso_", "cloth", "top", "hoodie", "hood", "shirt", "jacket", "coat", "sweater",
    "knit", "polo", "blouse", "suit", "vest", "pants", "jean", "chino",
    "trouser", "jogger", "skirt", "dress", "track", "sleeve", "blazer",
    "cardigan", "tunic", "legging", "athleisure", "shorts", "apron",
    "overcoat", "bomber", "trucker", "oxford", "sweatshirt", "tee",
    "pocket", "drawstring", "cord", "cuff", "collar", "tie", "lapel",
    "belt", "buckle", "button", "zip", "pin", "badge", "hem", "animeink",
)

PROTECT_LOGO_TOKENS = ("kei", "logo", "emblem", "tiger", "backpatch", "back_patch")

# Authentic vibrant fallback palettes if an outfit GLB has washed-out white cloth materials
CURATED_OUTFIT_PALETTES = {
    "hero":         ((0.28, 0.56, 0.37), (0.20, 0.23, 0.30)),
    "dress_suit":   ((0.18, 0.22, 0.32), (0.16, 0.19, 0.27)),
    "grey_allstar": ((0.44, 0.48, 0.54), (0.20, 0.23, 0.30)),
    "bomber":       ((0.26, 0.39, 0.30), (0.64, 0.54, 0.40)),
    "denim":        ((0.24, 0.41, 0.64), (0.18, 0.23, 0.34)),
    "oxford":       ((0.72, 0.82, 0.94), (0.22, 0.25, 0.32)),
    "knit_winter":  ((0.86, 0.82, 0.75), (0.36, 0.26, 0.20)),
    "athletic":     ((0.25, 0.54, 0.88), (0.19, 0.21, 0.27)),
    "casual_polo":  ((0.92, 0.48, 0.30), (0.86, 0.83, 0.76)),
    "office_blouse":((0.91, 0.93, 0.97), (0.30, 0.32, 0.54)),
    "rose_knit":    ((0.84, 0.48, 0.56), (0.24, 0.36, 0.56)),
    "athleisure":   ((0.40, 0.76, 0.64), (0.20, 0.23, 0.30)),
}


def _is_near_white(rgb) -> bool:
    return (rgb[0] > 0.92 and rgb[1] > 0.92 and rgb[2] > 0.92)


def _clamp_rgb(rgb, lo=0.05, hi=0.96):
    return tuple(max(lo, min(hi, float(v))) for v in rgb[:3])


def _shade_rgb(rgb, mul: float, cool_shift: float = 0.0):
    r, g, b = rgb[0] * mul, rgb[1] * mul, rgb[2] * mul
    if cool_shift > 0.0:
        r *= (1.0 - 0.14 * cool_shift)
        g *= (1.0 - 0.08 * cool_shift)
        b = min(1.0, b * (1.0 + 0.12 * cool_shift))
    return _clamp_rgb((r, g, b))


def extract_mat_rgb(mat) -> tuple[float, float, float] | None:
    if not mat:
        return None
    low = mat.name.lower()
    if any(k in low for k in ("ink", "outline", "face", "eye", "inner", "cord", "belt", "buckle")):
        return None
    if "stryga_base_rgb" in mat:
        return _clamp_rgb(mat["stryga_base_rgb"])
    cands = []
    if mat.use_nodes and mat.node_tree:
        for n in mat.node_tree.nodes:
            if n.type == "MIX" and getattr(n, "data_type", "") == "RGBA":
                for i in (6, 7):
                    if i < len(n.inputs) and not n.inputs[i].is_linked:
                        v = tuple(float(x) for x in n.inputs[i].default_value[:3])
                        if not _is_near_white(v):
                            cands.append((1, v))
            elif n.type == "BSDF_PRINCIPLED":
                bc = n.inputs.get("Base Color")
                if bc and not bc.is_linked:
                    v = tuple(float(x) for x in bc.default_value[:3])
                    cands.append((2 if not _is_near_white(v) else 6, v))
            elif n.type == "RGB":
                v = tuple(float(x) for x in n.outputs[0].default_value[:3])
                if not _is_near_white(v):
                    cands.append((2, v))
    dc = tuple(float(x) for x in mat.diffuse_color[:3])
    if not _is_near_white(dc):
        cands.append((5, dc))
    if not cands:
        return dc
    cands.sort(key=lambda t: t[0])
    return _clamp_rgb(cands[0][1])


def get_anime_ink_material() -> bpy.types.Material:
    mat = bpy.data.materials.get("Stryga_HarisoInk")
    if mat is None:
        mat = bpy.data.materials.new("Stryga_HarisoInk")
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
        bsdf.inputs["Emission Strength"].default_value = 0.72
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    mat.diffuse_color = INK_RGBA
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = True
    if hasattr(mat, "blend_method"):
        mat.blend_method = "OPAQUE"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"
    return mat


def make_hariso_cloth_material(name: str, rgb: tuple[float, float, float], is_city_npc: bool = False) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat["stryga_base_rgb"] = list(rgb)
    mat["stryga_hariso_cloth"] = True
    mat.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "AnimeFold"

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    cel = nt.nodes.new("ShaderNodeValToRGB")
    cel.color_ramp.interpolation = "LINEAR"
    cel.color_ramp.elements[0].position = 0.25
    cel.color_ramp.elements[0].color = (0.58, 0.60, 0.74, 1.0)
    cel.color_ramp.elements[1].position = 0.30
    cel.color_ramp.elements[1].color = (1.00, 1.00, 1.00, 1.0)
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
    nt.links.new(s2r.outputs["Color"], cel.inputs["Fac"])

    if not is_city_npc:
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 4
        ao.only_local = True
        ao.inputs["Distance"].default_value = 0.16
        aor = nt.nodes.new("ShaderNodeValToRGB")
        aor.color_ramp.elements[0].position = 0.45
        aor.color_ramp.elements[0].color = (0.54, 0.56, 0.70, 1.0)
        aor.color_ramp.elements[1].position = 0.72
        aor.color_ramp.elements[1].color = (1.00, 1.00, 1.00, 1.0)
        nt.links.new(ao.outputs["AO"], aor.inputs["Fac"])

        m_sh = nt.nodes.new("ShaderNodeMix")
        m_sh.data_type = "RGBA"
        m_sh.blend_type = "MULTIPLY"
        m_sh.inputs[0].default_value = 1.0
        nt.links.new(cel.outputs["Color"], m_sh.inputs[6])
        nt.links.new(aor.outputs["Color"], m_sh.inputs[7])
        sh_out = m_sh.outputs[2]
    else:
        sh_out = cel.outputs["Color"]

    m_fin = nt.nodes.new("ShaderNodeMix")
    m_fin.data_type = "RGBA"
    m_fin.blend_type = "MULTIPLY"
    m_fin.inputs[0].default_value = 1.0
    nt.links.new(vcol.outputs["Color"], m_fin.inputs[6])
    nt.links.new(sh_out, m_fin.inputs[7])
    nt.links.new(m_fin.outputs[2], out_n.inputs["Surface"])

    if hasattr(mat, "blend_method"):
        mat.blend_method = "OPAQUE"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "OPAQUE"
    return mat


def convert_hariso_mats_for_matte_2d_glb() -> int:
    n = 0
    for mat in bpy.data.materials:
        if not mat or not mat.get("stryga_hariso_cloth"):
            continue
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 1.0
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "AnimeFold"
        nt.links.new(vcol.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
        n += 1
    return n


# ---------------------------------------------------------------------------
# ANATOMY, ARCHETYPE & PALETTE HARVEST
# ---------------------------------------------------------------------------

def detect_local_basis(arm_obj) -> tuple[Vector, Vector, Vector]:
    bl = arm_obj.data.bones.get("upperarm_l") or arm_obj.data.bones.get("thigh_l")
    br = arm_obj.data.bones.get("upperarm_r") or arm_obj.data.bones.get("thigh_r")
    up_v = Vector((0.0, 0.0, 1.0))
    if bl and br:
        left_v = bl.head_local - br.head_local
        left_v.z = 0.0
        if left_v.length > 1e-4:
            left_v.normalize()
            fwd_v = left_v.cross(up_v).normalized()
            right_v = (-left_v).normalized()
            return right_v, fwd_v, up_v
    return Vector((-1.0, 0.0, 0.0)), Vector((0.0, -1.0, 0.0)), up_v


def classify_outfit_archetype(tag_hint: str, old_mesh_names: list[str]) -> str:
    comb = (tag_hint + " " + " ".join(old_mesh_names)).lower()
    if "hero" in comb or "hood" in comb or "allstar" in comb or "athleisure" in comb:
        return "hoodie"
    if any(k in comb for k in ("skirt", "dress", "sundress", "a_line", "pleat")):
        if "blouse" in comb or "office" in comb:
            return "blouse_skirt"
        return "dress"
    if any(k in comb for k in ("suit", "blazer", "tux")):
        return "suit"
    if any(k in comb for k in ("bomber", "trucker", "denim", "jacket", "coat", "cardigan")):
        return "jacket"
    if any(k in comb for k in ("polo", "tee", "tshirt", "summer", "casual")):
        return "polo"
    if any(k in comb for k in ("oxford", "blouse", "formal", "button")):
        return "oxford"
    if any(k in comb for k in ("track", "sport", "athletic")):
        return "track"
    if any(k in comb for k in ("knit", "winter", "sweater", "pullover")):
        return "sweater"
    h = sum(ord(c) for c in tag_hint) % 5
    return ("hoodie", "jacket", "polo", "sweater", "oxford")[h]


def is_logo_mesh(obj) -> bool:
    low = obj.name.lower()
    if any(k in low for k in PROTECT_LOGO_TOKENS):
        return True
    for sl in obj.material_slots:
        if sl.material:
            ml = sl.material.name.lower()
            if any(k in ml for k in PROTECT_LOGO_TOKENS):
                return True
            if sl.material.use_nodes and sl.material.node_tree:
                for n in sl.material.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.image and any(k in n.image.name.lower() for k in PROTECT_LOGO_TOKENS):
                        return True
    return False


def is_old_cloth_obj(obj, arm_obj) -> bool:
    if obj.type != "MESH" or not obj.data:
        return False
    bound = (obj.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in obj.modifiers)
    if not bound:
        return False
    if is_logo_mesh(obj):
        return False
    low = obj.name.lower()
    if any(k in low for k in ("head", "face", "eye", "mouth", "hair", "cowlick", "shoe", "snk", "sneaker", "sole", "lace", "boot", "sock", "glasses", "cap", "hat", "beanie")):
        return False
    if low.startswith(("body", "male_base", "female_base", "base_body", "skin")) and "cloth" not in low:
        return False
    return any(k in low for k in OLD_CLOTH_TOKENS)


def harvest_character_palette(old_cloths: list, tag_hint: str) -> dict:
    top_rgb = None
    pants_rgb = None
    for o in old_cloths:
        low = o.name.lower()
        if any(k in low for k in ("_outline", "_ink", "animeink", "inner", "cord", "belt", "buckle", "button")):
            continue
        rgb = None
        for sl in o.material_slots:
            if sl.material:
                rgb = extract_mat_rgb(sl.material)
                if rgb is not None:
                    break
        if rgb is None:
            continue
        if any(k in low for k in ("pant", "jean", "chino", "trouser", "jogger", "short", "skirt", "leg")):
            if pants_rgb is None or _is_near_white(pants_rgb):
                pants_rgb = rgb
        elif any(k in low for k in ("top", "torso", "hoodie", "shirt", "jacket", "sweater", "knit", "polo", "blouse", "suit", "dress", "track")):
            if top_rgb is None or _is_near_white(top_rgb):
                top_rgb = rgb

    tlow = tag_hint.lower()
    curated_top = curated_pants = None
    for k, (ct, cp) in CURATED_OUTFIT_PALETTES.items():
        if k in tlow:
            curated_top, curated_pants = ct, cp
            break

    allow_white_top = any(k in tlow for k in ("office", "blouse", "knit_winter", "white"))
    allow_white_pants = any(k in tlow for k in ("polo", "summer", "white"))

    if top_rgb is None or (not allow_white_top and _is_near_white(top_rgb)):
        top_rgb = curated_top if curated_top else (0.36, 0.52, 0.72)
    if pants_rgb is None or (not allow_white_pants and _is_near_white(pants_rgb)):
        pants_rgb = curated_pants if curated_pants else (0.20, 0.23, 0.30)

    return {
        "top": top_rgb,
        "top_cuff": _shade_rgb(top_rgb, 0.78, 0.16),
        "top_accent": _shade_rgb(top_rgb, 0.88, 0.12),
        "pants": pants_rgb,
        "pants_cuff": _shade_rgb(pants_rgb, 0.80, 0.14),
        "inner_shirt": (0.95, 0.96, 0.98),
        "belt": (0.18, 0.13, 0.11),
        "buckle": (0.86, 0.72, 0.28),
        "tie": (0.68, 0.16, 0.22),
        "cord": (0.94, 0.94, 0.96),
    }


def collect_arm_local_points(arm_obj, objs: list) -> list[Vector]:
    arm_inv = arm_obj.matrix_world.inverted()
    pts = []
    for o in objs:
        if o.type != "MESH" or not o.data or o.hide_render:
            continue
        low = o.name.lower()
        if any(k in low for k in ("_outline", "_ink", "animeink")):
            continue
        m = arm_inv @ o.matrix_world
        for v in o.data.vertices:
            pts.append(m @ v.co)
    return pts


def measure_torso_ellipse(pts: list[Vector], cx: float, cy: float, z: float, half_band: float, right_v: Vector, fwd_v: Vector, default_rx=0.135, default_ry=0.092):
    xs, ys = [], []
    for p in pts:
        if abs(p.z - z) <= half_band:
            d = Vector((p.x - cx, p.y - cy, 0.0))
            lx, ly = abs(d.dot(right_v)), abs(d.dot(fwd_v))
            if lx < 0.20 and ly < 0.17:
                xs.append(lx)
                ys.append(ly)
    if len(xs) >= 8:
        xs.sort()
        ys.sort()
        return max(0.085, min(0.185, xs[int(len(xs) * 0.92)])), max(0.065, min(0.140, ys[int(len(ys) * 0.92)]))
    return default_rx, default_ry


def measure_limb_radius(pts: list[Vector], p0: Vector, p1: Vector, default_r=0.040) -> float:
    axis = p1 - p0
    L = axis.length
    if L < 1e-4:
        return default_r
    u_ax = axis / L
    rs = []
    for p in pts:
        rel = p - p0
        t = rel.dot(u_ax)
        if 0.14 * L <= t <= 0.86 * L:
            r = (rel - u_ax * t).length
            if r < 0.105:
                rs.append(r)
    if len(rs) >= 6:
        rs.sort()
        return max(0.025, min(0.082, rs[int(len(rs) * 0.88)]))
    return default_r


# ---------------------------------------------------------------------------
# ANALYTICAL 53-BONE HUMANOID UAL SKINNING (ZERO CROSS-LIMB BLEEDING!)
# ---------------------------------------------------------------------------

def _seg_t(pt: Vector, a: Vector, b: Vector) -> float:
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return 0.0
    return max(0.0, min(1.0, (pt - a).dot(ab) / l2))


def compute_analytical_bone_weights(pt: Vector, tag: str, j: dict) -> dict[str, float]:
    """
    Computes exact, silky-smooth, 100% side-isolated 53-bone Humanoid UAL weights!
    - Left sleeves/legs NEVER receive Right weights (impossible to stretch across ankles!)
    - Sleeves NEVER receive lower ribcage weights (impossible to glue to torso!)
    """
    w = {}

    if tag in ("torso", "collar", "hood", "pocket", "waist_rib", "inner_hem", "jacket_detail"):
        # Smooth vertical blend along pelvis -> spine_01 -> spine_02 -> spine_03 -> neck_01
        z_chain = [
            ("pelvis",   j["p_pel"].z),
            ("spine_01", j["p_sp1"].z),
            ("spine_02", j["p_sp2"].z),
            ("spine_03", j["p_sp3"].z),
            ("neck_01",  j["p_neck"].z),
        ]
        z = pt.z
        if tag == "collar":
            t = max(0.0, min(1.0, (z - (j["p_neck"].z - 0.035)) / 0.055))
            w["spine_03"] = 1.0 - 0.45 * t
            w["neck_01"] = 0.45 * t
        elif tag == "hood":
            w["spine_03"] = 0.82
            w["neck_01"] = 0.18
        else:
            if z <= z_chain[0][1]:
                w[z_chain[0][0]] = 1.0
            elif z >= z_chain[-1][1]:
                w["spine_03"] = 0.70
                w["neck_01"] = 0.30
            else:
                for i in range(len(z_chain) - 1):
                    b0, z0 = z_chain[i]
                    b1, z1 = z_chain[i + 1]
                    if z0 <= z <= z1:
                        t = (z - z0) / max(z1 - z0, 1e-4)
                        # Keep neck influence gentle on torso top
                        if b1 == "neck_01":
                            t *= 0.35
                        w[b0] = 1.0 - t
                        w[b1] = t
                        break
            # Subtle shoulder-socket blend ONLY on upper outer shoulder crest of welded torso!
            if tag == "torso" and z > j["p_sh_l"].z - 0.055:
                u_side = (pt - j["p_pel"]).dot(j["right_v"])
                for sfx, sgn, p_sh in (("r", 1.0, j["p_sh_r"]), ("l", -1.0, j["p_sh_l"])):
                    if u_side * sgn > j["rx_c"] * 0.72:
                        prox = max(0.0, min(1.0, (u_side * sgn - j["rx_c"] * 0.72) / max(0.06, j["u_sh"] * 0.45)))
                        d_sh = (pt - p_sh).length
                        arm_inf = prox * max(0.0, min(0.42, (0.11 - d_sh) / 0.11 * 0.42))
                        if arm_inf > 0.02:
                            for k in list(w.keys()):
                                w[k] *= (1.0 - arm_inf)
                            w[f"clavicle_{sfx}"] = w.get(f"clavicle_{sfx}", 0.0) + arm_inf * 0.45
                            w[f"upperarm_{sfx}"] = w.get(f"upperarm_{sfx}", 0.0) + arm_inf * 0.55

    elif tag in ("arm_l", "arm_r"):
        sfx = "l" if tag == "arm_l" else "r"
        p_sh, p_el, p_wr = j[f"p_sh_{sfx}"], j[f"p_el_{sfx}"], j[f"p_wr_{sfx}"]
        t_u = _seg_t(pt, p_sh, p_el)
        t_l = _seg_t(pt, p_el, p_wr)
        # Check whether pt is above or below elbow plane
        v_ua = (p_el - p_sh).normalized()
        along_u = (pt - p_sh).dot(v_ua)
        len_u = (p_el - p_sh).length
        if along_u < 0.18 * len_u:
            # Smooth shoulder-cap blend into spine_03 + clavicle + upperarm (ZERO creasing pinch!)
            s = max(0.0, min(1.0, (along_u + 0.03) / max(0.18 * len_u + 0.03, 1e-4)))
            w["spine_03"] = (1.0 - s) * 0.42
            w[f"clavicle_{sfx}"] = (1.0 - s) * 0.28 + s * 0.08
            w[f"upperarm_{sfx}"] = (1.0 - s) * 0.30 + s * 0.92
        elif along_u < 0.80 * len_u:
            w[f"upperarm_{sfx}"] = 1.0
        elif along_u < 1.08 * len_u:
            # Smooth elbow blend
            e = max(0.0, min(1.0, (along_u - 0.80 * len_u) / max(0.28 * len_u, 1e-4)))
            w[f"upperarm_{sfx}"] = 1.0 - e
            w[f"lowerarm_{sfx}"] = e
        else:
            if t_l > 0.88:
                hw = (t_l - 0.88) / 0.12 * 0.25
                w[f"lowerarm_{sfx}"] = 1.0 - hw
                w[f"hand_{sfx}"] = hw
            else:
                w[f"lowerarm_{sfx}"] = 1.0

    elif tag == "pants_pelvis":
        if pt.z > j["p_pel"].z + 0.04:
            t = max(0.0, min(0.55, (pt.z - (j["p_pel"].z + 0.04)) / 0.08))
            w["pelvis"] = 1.0 - t
            w["spine_01"] = t
        else:
            # Gentle side-isolated thigh blend near crotch/hips
            u_side = (pt - j["p_pel"]).dot(j["right_v"])
            hip_t = max(0.0, min(0.45, (j["p_pel"].z - pt.z) / 0.12))
            if u_side > 0.025:
                w["pelvis"] = 1.0 - hip_t
                w["thigh_r"] = hip_t
            elif u_side < -0.025:
                w["pelvis"] = 1.0 - hip_t
                w["thigh_l"] = hip_t
            else:
                w["pelvis"] = 1.0

    elif tag in ("leg_l", "leg_r"):
        # 100% STRICT SIDE ISOLATION: Left leg ONLY uses pelvis/thigh_l/calf_l/foot_l!
        sfx = "l" if tag == "leg_l" else "r"
        p_hip, p_kn, p_an = j[f"p_hip_{sfx}"], j[f"p_kn_{sfx}"], j[f"p_an_{sfx}"]
        v_th = (p_kn - p_hip).normalized()
        along_t = (pt - p_hip).dot(v_th)
        len_t = (p_kn - p_hip).length
        t_c = _seg_t(pt, p_kn, p_an)
        if along_t < 0.14 * len_t:
            s = max(0.0, min(1.0, (along_t + 0.04) / max(0.14 * len_t + 0.04, 1e-4)))
            w["pelvis"] = (1.0 - s) * 0.65
            w[f"thigh_{sfx}"] = 1.0 - w["pelvis"]
        elif along_t < 0.80 * len_t:
            w[f"thigh_{sfx}"] = 1.0
        elif along_t < 1.08 * len_t:
            k = max(0.0, min(1.0, (along_t - 0.80 * len_t) / max(0.28 * len_t, 1e-4)))
            w[f"thigh_{sfx}"] = 1.0 - k
            w[f"calf_{sfx}"] = k
        else:
            if t_c > 0.90:
                fw = (t_c - 0.90) / 0.10 * 0.18
                w[f"calf_{sfx}"] = 1.0 - fw
                w[f"foot_{sfx}"] = fw
            else:
                w[f"calf_{sfx}"] = 1.0

    elif tag == "skirt":
        u_side = (pt - j["p_pel"]).dot(j["right_v"])
        drop = max(0.0, min(1.0, (j["p_pel"].z - pt.z) / 0.34))
        th_inf = drop * 0.52
        if abs(u_side) < 0.03:
            w["pelvis"] = 1.0 - th_inf * 0.5
            w["thigh_l"] = th_inf * 0.25
            w["thigh_r"] = th_inf * 0.25
        elif u_side > 0:
            w["pelvis"] = 1.0 - th_inf
            w["thigh_r"] = th_inf
        else:
            w["pelvis"] = 1.0 - th_inf
            w["thigh_l"] = th_inf

    else:
        w["spine_02"] = 1.0

    tot = sum(w.values())
    if tot > 1e-6:
        return {k: v / tot for k, v in w.items() if v > 1e-4}
    return {"pelvis": 1.0}


# ---------------------------------------------------------------------------
# VERTEX-COLOR 2D ANIME FOLD SHADING + FINALIZATION (SUBSURF -> FOLDS -> OUTLINE)
# ---------------------------------------------------------------------------

def bake_2d_anime_vertex_colors(me, base_rgb: tuple[float, float, float], fwd_v: Vector):
    if "AnimeFold" in me.color_attributes:
        me.color_attributes.remove(me.color_attributes["AnimeFold"])
    ca = me.color_attributes.new(name="AnimeFold", type="BYTE_COLOR", domain="CORNER")

    up_v = Vector((0.0, 0.0, 1.0))
    left_v = up_v.cross(fwd_v).normalized()
    key_dir = (fwd_v * 0.62 + up_v * 0.66 + left_v * 0.42).normalized()

    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    v_shade = []
    for bv in bm.verts:
        n = bv.normal
        concav = 0.0
        if bv.link_edges:
            avg = Vector((0, 0, 0))
            for e in bv.link_edges:
                avg += e.other_vert(bv).co
            avg /= len(bv.link_edges)
            concav = (avg - bv.co).dot(n)

        ndotl = n.dot(key_dir)
        if ndotl < -0.18:
            sh, cool = 0.72, 0.70
        elif ndotl < 0.04:
            sh, cool = 0.87, 0.32
        else:
            sh, cool = 1.00, 0.0

        if concav > 0.0007:
            sh *= 0.76
            cool = max(cool, 0.75)

        c = _shade_rgb(base_rgb, sh, cool_shift=cool)
        v_shade.append((c[0], c[1], c[2], 1.0))
    bm.free()

    data = ca.data
    for poly in me.polygons:
        for li in poly.loop_indices:
            data[li].color = v_shade[me.loops[li].vertex_index]


def sculpt_subtle_anime_folds(me, j: dict, mode: str):
    """Applies crisp, natural anime fold ridges AFTER subdivision (keeping shoulders 100% smooth!)."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    z_sh = j["z_sh"]
    z_t0 = j["z_t0"]
    for bv in bm.verts:
        p, n = bv.co, bv.normal
        if n.length < 1e-5:
            continue
        ang = math.atan2(p.y - j["cy"], p.x - j["cx"])
        fold = 0.0
        if mode == "top":
            # Keep shoulder cap & neck 100% smooth! Only add subtle creases at waist blousing & elbows/wrists!
            if p.z < z_sh - 0.06:
                d_w = abs(p.z - (z_t0 + 0.048))
                if d_w < 0.09:
                    fold += 0.0028 * math.sin(p.z * 48.0 + math.cos(ang * 3.0) * 1.3) * (1.0 - d_w / 0.09)
                for p_el, p_wr in ((j["p_el_l"], j["p_wr_l"]), (j["p_el_r"], j["p_wr_r"])):
                    de = (p - p_el).length
                    if de < 0.09:
                        fold += 0.0026 * math.sin(de * 64.0 + ang * 2.0) * (1.0 - de / 0.09)
                    dw = (p - p_wr).length
                    if 0.04 < dw < 0.12:
                        fold += 0.0024 * math.sin(dw * 58.0 + ang * 2.0) * (1.0 - abs(dw - 0.08) / 0.04)
        elif mode == "pants":
            for p_kn, p_an in ((j["p_kn_l"], j["p_an_l"]), (j["p_kn_r"], j["p_an_r"])):
                dk = (p - p_kn).length
                if dk < 0.10:
                    fold += 0.0028 * math.sin(p.z * 52.0 + math.cos(ang) * 1.4) * (1.0 - dk / 0.10)
                da = (p - p_an).length
                if 0.03 < da < 0.12:
                    fold += 0.0026 * math.sin(p.z * 56.0 + ang * 2.0) * (1.0 - abs(da - 0.075) / 0.045)
        if abs(fold) > 1e-6:
            bv.co = p + n * fold
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    me.update()


def finalize_tagged_part(
    name: str,
    bm: bmesh.types.BMesh,
    v_tags: list[str],
    arm_obj,
    j: dict,
    mat: bpy.types.Material,
    base_rgb: tuple[float, float, float],
    ink_mat: bpy.types.Material,
    subsurf_levels: int = 0,
    fold_mode: str = "",
    outline_thick: float = 0.0034,
    add_smooth: bool = True,
) -> list:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.ensure_lookup_table()
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat)
    me.update()

    obj = bpy.data.objects.new(name, me)
    for col in arm_obj.users_collection:
        col.objects.link(obj)
    if not obj.users_collection:
        bpy.context.scene.collection.objects.link(obj)

    obj.parent = arm_obj
    obj.parent_type = "OBJECT"
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = Matrix.Identity(4)
    obj.hide_viewport = False
    obj.hide_set(False)

    # Assign exact analytical Humanoid UAL weights on the clean base quad cage!
    valid_bones = set(arm_obj.data.bones.keys())
    vg_cache = {}
    for vi, v in enumerate(me.vertices):
        tag = v_tags[vi] if vi < len(v_tags) else "torso"
        wmap = compute_analytical_bone_weights(v.co, tag, j)
        for bname, wt in wmap.items():
            if bname not in valid_bones:
                continue
            vg = vg_cache.get(bname)
            if vg is None:
                vg = obj.vertex_groups.new(name=bname)
                vg_cache[bname] = vg
            vg.add([vi], wt, "REPLACE")

    # Apply Catmull-Clark Subdivision Surface -> silky smooth welded shoulders AND smooth interpolated weights!
    if subsurf_levels > 0:
        bpy.context.view_layer.update()
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        sub = obj.modifiers.new(name="SmoothGarment", type="SUBSURF")
        sub.levels = subsurf_levels
        sub.render_levels = subsurf_levels
        bpy.ops.object.modifier_apply(modifier=sub.name)
        me = obj.data
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()

    if fold_mode:
        sculpt_subtle_anime_folds(me, j, fold_mode)

    bake_2d_anime_vertex_colors(me, base_rgb, j["fwd_v"])

    am = obj.modifiers.new(name="Armature", type="ARMATURE")
    am.object = arm_obj
    am.use_deform_preserve_volume = True
    if add_smooth:
        cs = obj.modifiers.new(name="FoldSmooth", type="CORRECTIVE_SMOOTH")
        cs.factor = 0.28
        cs.iterations = 2
        cs.smooth_type = "LENGTH_WEIGHTED"

    created = [obj]

    # Build 100% matched backface-culled #1C153A outline inheriting exact subdivided geometry & weights!
    if outline_thick > 0.0005:
        ink_me = me.copy()
        ink_me.name = f"{name}_Ink_Mesh"
        ink_me.materials.clear()
        ink_me.materials.append(ink_mat)
        ibm = bmesh.new()
        ibm.from_mesh(ink_me)
        ibm.normal_update()
        for v in ibm.verts:
            v.co += v.normal * outline_thick
        bmesh.ops.reverse_faces(ibm, faces=ibm.faces)
        ibm.to_mesh(ink_me)
        ibm.free()
        ink_me.polygons.foreach_set("use_smooth", [True] * len(ink_me.polygons))
        ink_me.update()

        ink_obj = bpy.data.objects.new(f"{name}_Ink", ink_me)
        for col in arm_obj.users_collection:
            col.objects.link(ink_obj)
        ink_obj.parent = arm_obj
        ink_obj.parent_type = "OBJECT"
        ink_obj.matrix_parent_inverse = Matrix.Identity(4)
        ink_obj.matrix_basis = Matrix.Identity(4)
        for vg in obj.vertex_groups:
            ink_obj.vertex_groups.new(name=vg.name)
        iam = ink_obj.modifiers.new(name="Armature", type="ARMATURE")
        iam.object = arm_obj
        iam.use_deform_preserve_volume = True
        if add_smooth:
            ics = ink_obj.modifiers.new(name="FoldSmooth", type="CORRECTIVE_SMOOTH")
            ics.factor = 0.28
            ics.iterations = 2
            ics.smooth_type = "LENGTH_WEIGHTED"
        created.append(ink_obj)

    return created


def _safe_face(bm, verts):
    try:
        return bm.faces.new(verts)
    except ValueError:
        return None


def _add_tube_with_tag(bm, v_tags: list[str], tag: str, rings: list, n_seg: int, open_front: float = 0.0, rib_n: int = 0, rib_d: float = 0.0, pleat_n: int = 0, pleat_d: float = 0.0, cap_bot: float = 0.0, cap_top: float = 0.0):
    if open_front > 0.01:
        a0 = math.pi * 0.5 + open_front
        a1 = math.pi * 2.5 - open_front
        angles = [a0 + (i / float(n_seg)) * (a1 - a0) for i in range(n_seg + 1)]
        closed = False
    else:
        angles = [(i / float(n_seg)) * (2.0 * math.pi) for i in range(n_seg)]
        closed = True

    rows = []
    nr = len(rings)
    for ri, (ctr, rax, fax, rx, ry) in enumerate(rings):
        u_r = ri / max(1.0, float(nr - 1))
        row = []
        for a in angles:
            dr = 0.0
            if rib_n > 0:
                dr += rib_d * math.cos(a * rib_n)
            if pleat_n > 0:
                dr += pleat_d * math.sin(a * pleat_n) * (1.0 - 0.65 * u_r)
            p = ctr + rax * ((rx + dr) * math.cos(a)) + fax * ((ry + dr) * math.sin(a))
            row.append(bm.verts.new(p))
            v_tags.append(tag)
        rows.append(row)

    def link(rA, rB):
        m = len(rA)
        lim = m if closed else (m - 1)
        for k in range(lim):
            kn = (k + 1) % m
            _safe_face(bm, (rA[k], rA[kn], rB[kn], rB[k]))

    for ri in range(nr - 1):
        link(rows[ri], rows[ri + 1])

    if cap_bot > 0.001 and nr >= 2:
        ctr, rax, fax, rx, ry = rings[0]
        up_s = (rings[1][0] - rings[0][0])
        up_s = up_s.normalized() * min(0.012, up_s.length * 0.45) if up_s.length > 1e-4 else Vector((0, 0, 0.01))
        ir = []
        for a in angles:
            ir.append(bm.verts.new(ctr + up_s + rax * (max(0.01, rx - cap_bot) * math.cos(a)) + fax * (max(0.01, ry - cap_bot) * math.sin(a))))
            v_tags.append(tag)
        link(ir, rows[0])

    if cap_top > 0.001 and nr >= 2:
        ctr, rax, fax, rx, ry = rings[-1]
        dn_s = (rings[-2][0] - rings[-1][0])
        dn_s = dn_s.normalized() * min(0.012, dn_s.length * 0.45) if dn_s.length > 1e-4 else Vector((0, 0, -0.01))
        ir = []
        for a in angles:
            ir.append(bm.verts.new(ctr + dn_s + rax * (max(0.01, rx - cap_top) * math.cos(a)) + fax * (max(0.01, ry - cap_top) * math.sin(a))))
            v_tags.append(tag)
        link(rows[-1], ir)


# ---------------------------------------------------------------------------
# CORE 1: SEAMLESS WELDED TORSO + SHOULDERS + BOTH SLEEVES (ZERO GAPS!)
# ---------------------------------------------------------------------------

def build_welded_top_and_sleeves_bmesh(j: dict, is_open_front: bool, is_short_sleeve: bool, has_rib_waist: bool, rel_x: float, rel_y: float):
    """
    Constructs ONE unified, watertight, quad-welded Torso + Trapezius Neck Slope + Rounded Shoulders + Both Sleeves!
    When Catmull-Clark subdivided, shoulders curve seamlessly from neck -> deltoid -> sleeve with ZERO gaps/steps!
    """
    bm = bmesh.new()
    v_tags: list[str] = []

    cx, cy = j["cx"], j["cy"]
    right_v, fwd_v, up_v = j["right_v"], j["fwd_v"], j["up_v"]
    left_v = -right_v

    # 12 clean symmetrical oval columns around torso
    fx1 = 0.24 if is_open_front else 0.48
    fy1 = 0.97 if is_open_front else 0.90
    col_uv = [
        (0.00,  1.00),  # 0  Front-Center (omitted if open-front jacket!)
        ( fx1,   fy1),  # 1  Front-Right-1
        (0.86,  0.56),  # 2  Front-Right-2 (Right Armhole Front)
        (1.00,  0.00),  # 3  Right-Center  (Right Armhole Mid)
        (0.86, -0.56),  # 4  Back-Right-2  (Right Armhole Back)
        (0.48, -0.90),  # 5  Back-Right-1
        (0.00, -1.00),  # 6  Back-Center
        (-0.48,-0.90),  # 7  Back-Left-1
        (-0.86,-0.56),  # 8  Back-Left-2   (Left Armhole Back)
        (-1.00, 0.00),  # 9  Left-Center   (Left Armhole Mid)
        (-0.86, 0.56),  # 10 Front-Left-2  (Left Armhole Front)
        (-fx1,   fy1),  # 11 Front-Left-1
    ]

    z_t0 = j["z_t0"]
    z_neck_ring = j["z_neck"] + 0.004
    z_sh_top = min(j["z_sh"] + 0.036, z_neck_ring - 0.022)
    z_armpit = min(j["z_sh"] - 0.072, z_sh_top - 0.078)
    z_sh_mid = 0.5 * (z_armpit + z_sh_top)
    z_blouse = z_t0 + 0.048
    z_mid = 0.5 * (z_blouse + z_armpit)

    blouse_add = 0.011 if has_rib_waist else 0.004
    rx_sh_mid = max(j["rx_c"] + rel_x, j["u_sh"] + 0.006)
    rx_sh_top = max(j["rx_c"] + rel_x * 0.60, j["u_sh"] - 0.014)
    ry_sh_mid = j["ry_c"] + rel_y
    ry_sh_top = j["ry_c"] + rel_y * 0.72

    # 8 Torso rings: r=0 (inner hem lip) -> r=1 (hem) -> r=2 (blouse) -> r=3 (mid) -> r=4 (armpit) -> r=5 (arm mid) -> r=6 (sh crest) -> r=7 (neck) -> r=8 (neck lip)
    torso_spec = [
        (z_t0 + 0.014,          j["rx_h"] + rel_x - 0.016, j["ry_h"] + rel_y - 0.016),  # 0 inner bottom lip
        (z_t0,                  j["rx_h"] + rel_x - 0.002, j["ry_h"] + rel_y - 0.002),  # 1 bottom hem
        (z_blouse,              j["rx_w"] + rel_x + blouse_add, j["ry_w"] + rel_y + blouse_add),  # 2 waist blouse
        (z_mid,                 j["rx_w"] + rel_x + 0.005, j["ry_w"] + rel_y + 0.004),  # 3 mid torso
        (z_armpit,              rx_sh_mid - 0.004,         ry_sh_mid),                  # 4 ARMPIT BOTTOM
        (z_sh_mid,              rx_sh_mid + 0.004,         ry_sh_mid * 0.96),           # 5 ARMHOLE MID
        (z_sh_top,              rx_sh_top,                 ry_sh_top),                  # 6 SHOULDER CREST (slopes to neck!)
        (z_neck_ring,           0.072,                     0.068),                      # 7 NECK OPENING (zero gap!)
        (z_neck_ring - 0.018,   0.056,                     0.054),                      # 8 inner neck lip
    ]

    grid = []
    for ri, (zr, rx, ry) in enumerate(torso_spec):
        row = []
        for ci, (cu, cv) in enumerate(col_uv):
            if is_open_front and ci == 0:
                row.append(None)
                continue
            # Slight natural trapezius dip at outer shoulder crest (r=6, cols 2/3/4 and 8/9/10)
            dz = 0.0
            if ri == 6 and ci in (3, 9):
                dz = -0.008
            elif ri == 6 and ci in (2, 4, 8, 10):
                dz = -0.004
            p = Vector((cx, cy, zr + dz)) + right_v * (rx * cu) + fwd_v * (ry * cv)
            row.append(bm.verts.new(p))
            v_tags.append("torso")
        grid.append(row)

    # Create torso faces, SKIPPING the 4 armhole quads on Right (r=4..6, c=2..4) and Left (r=4..6, c=8..10)!
    armhole_skip = {
        (4, 2), (4, 3), (5, 2), (5, 3),  # Right armhole 2x2 quads
        (4, 8), (4, 9), (5, 8), (5, 9),  # Left armhole 2x2 quads
    }
    for ri in range(len(grid) - 1):
        for ci in range(12):
            cn = (ci + 1) % 12
            if is_open_front and (ci == 0 or cn == 0):
                continue
            if (ri, ci) in armhole_skip:
                continue
            v00, v01 = grid[ri][ci], grid[ri][cn]
            v10, v11 = grid[ri + 1][ci], grid[ri + 1][cn]
            if v00 and v01 and v10 and v11:
                _safe_face(bm, (v00, v01, v11, v10))

    # Remove the 2 unused center vertices inside the armholes
    for vr in (grid[5][3], grid[5][9]):
        if vr is not None and not vr.link_faces:
            # Keep v_tags aligned by leaving vertex unreferenced? Better: track vertex -> tag via dict!
            pass

    # For open-front jackets/suits, fold thick front lapel edges cleanly inward along col 1 & col 11!
    if is_open_front:
        for edge_c, sgn in ((1, 1.0), (11, -1.0)):
            in_col = []
            for ri in range(1, 8):
                vo = grid[ri][edge_c]
                pi = vo.co - fwd_v * 0.016 - right_v * (0.008 * sgn)
                in_col.append(bm.verts.new(pi))
                v_tags.append("torso")
            for k in range(len(in_col) - 1):
                vo0, vo1 = grid[1 + k][edge_c], grid[2 + k][edge_c]
                if edge_c == 1:
                    _safe_face(bm, (in_col[k], vo0, vo1, in_col[k + 1]))
                else:
                    _safe_face(bm, (vo0, in_col[k], in_col[k + 1], vo1))

    # Extrude BOTH Sleeves seamlessly out of their exact 8-vertex armhole loops!
    arm_configs = [
        ("r", "arm_r", right_v, j["p_sh_r"], j["p_el_r"], j["p_wr_r"],
         [grid[6][3], grid[6][4], grid[5][4], grid[4][4], grid[4][3], grid[4][2], grid[5][2], grid[6][2]]),
        ("l", "arm_l", left_v,  j["p_sh_l"], j["p_el_l"], j["p_wr_l"],
         [grid[6][9], grid[6][8], grid[5][8], grid[4][8], grid[4][9], grid[4][10], grid[5][10], grid[6][10]]),
    ]

    # Exact 8 matching angles around sleeve cross-section so ZERO twist occurs!
    ring8_angles = [math.radians(a) for a in (0, -45, -90, -135, 180, 135, 90, 45)]

    for _sfx, arm_tag, side_v, p_sh, p_el, p_wr, ah_loop in arm_configs:
        v_ua = p_el - p_sh
        v_la = p_wr - p_el
        if v_ua.length < 1e-4 or v_la.length < 1e-4:
            continue

        def sleeve_basis(axis_vec):
            ax = axis_vec.normalized()
            f_orth = fwd_v - ax * fwd_v.dot(ax)
            f_orth = f_orth.normalized() if f_orth.length > 1e-4 else fwd_v
            o_orth = ax.cross(f_orth).normalized()
            # Ensure o_orth points strictly OUTWARD/UPWARD (same side as shoulder crest!)
            if o_orth.dot(side_v + up_v * 0.65) < 0.0:
                o_orth = -o_orth
            return o_orth, f_orth

        # Rounded deltoid cap transition axis (halfway between outward horizontal and upper-arm downward!)
        ax_cap = (side_v * 0.45 + v_ua.normalized() * 0.88).normalized()
        o_cap, f_cap = sleeve_basis(ax_cap)
        o_u, f_u = sleeve_basis(v_ua)
        o_l, f_l = sleeve_basis(v_la)

        ah_ctr = sum((v.co for v in ah_loop), Vector((0, 0, 0))) / 8.0
        p_cap = ah_ctr.lerp(p_sh + side_v * (j["r_uarm"] * 0.45) + up_v * 0.004, 0.58)
        r_u, r_l = j["r_uarm"], j["r_larm"]

        if is_short_sleeve:
            sl_specs = [
                (p_cap,                    o_cap, f_cap, r_u + 0.028, r_u + 0.027),  # S0 seamless rounded shoulder cap
                (p_sh.lerp(p_el, 0.28),    o_u,   f_u,   r_u + 0.025, r_u + 0.024),  # S1 upper sleeve
                (p_sh.lerp(p_el, 0.68),    o_u,   f_u,   r_u + 0.026, r_u + 0.025),  # S2 sleeve lower
                (p_sh.lerp(p_el, 0.84),    o_u,   f_u,   r_u + 0.026, r_u + 0.025),  # S3 hem lip
                (p_sh.lerp(p_el, 0.76),    o_u,   f_u,   r_u + 0.009, r_u + 0.009),  # S4 thick hollow inner hem!
            ]
        else:
            sl_specs = [
                (p_cap,                    o_cap, f_cap, r_u + 0.027, r_u + 0.026),  # S0 seamless rounded shoulder cap
                (p_sh.lerp(p_el, 0.30),    o_u,   f_u,   r_u + 0.023, r_u + 0.022),  # S1 bicep
                (p_sh.lerp(p_el, 0.66),    o_u,   f_u,   r_u + 0.022, r_u + 0.021),  # S2 lower bicep
                (p_el,                     o_u,   f_u,   r_u + 0.021, r_u + 0.020),  # S3 elbow
                (p_el.lerp(p_wr, 0.38),    o_l,   f_l,   r_l + 0.022, r_l + 0.021),  # S4 mid-forearm
                (p_el.lerp(p_wr, 0.72),    o_l,   f_l,   r_l + 0.026, r_l + 0.025),  # S5 bloused puff above cuff!
                (p_el.lerp(p_wr, 0.82),    o_l,   f_l,   r_l + 0.017, r_l + 0.016),  # S6 tucked into wrist cuff!
                (p_el.lerp(p_wr, 0.78),    o_l,   f_l,   r_l + 0.007, r_l + 0.007),  # S7 inner hollow rim
            ]

        prev_ring = ah_loop
        for ctr, oa, fa, ro, rf in sl_specs:
            cur_ring = []
            for a in ring8_angles:
                p = ctr + oa * (ro * math.cos(a)) + fa * (rf * math.sin(a))
                cur_ring.append(bm.verts.new(p))
                v_tags.append(arm_tag)
            for k in range(8):
                kn = (k + 1) % 8
                _safe_face(bm, (prev_ring[k], prev_ring[kn], cur_ring[kn], cur_ring[k]))
            prev_ring = cur_ring

    # Clean up the 2 unreferenced interior armhole center verts while preserving exact v_tags alignment!
    bm.verts.ensure_lookup_table()
    # Map vertex object -> tag before deleting unreferenced verts
    vert_to_tag = {bm.verts[i]: v_tags[i] for i in range(len(bm.verts))}
    dead = [v for v in bm.verts if not v.link_faces]
    for dv in dead:
        bm.verts.remove(dv)
    bm.verts.ensure_lookup_table()
    clean_tags = [vert_to_tag[v] for v in bm.verts]
    return bm, clean_tags


# ---------------------------------------------------------------------------
# CORE 2: SEAMLESS WELDED TROUSERS (PELVIS + CROTCH BRIDGE + BOTH LEGS)
# ---------------------------------------------------------------------------

def build_welded_pants_bmesh(j: dict, has_jogger_cuff: bool):
    bm = bmesh.new()
    v_tags: list[str] = []

    cx, cy = j["cx"], j["cy"]
    right_v, fwd_v = j["right_v"], j["fwd_v"]
    # Strict inner layer clearance: pants pelvis sits cleanly INSIDE waist rib & inner hem!
    rx_p = j["rx_h"] + 0.014
    ry_p = j["ry_h"] + 0.014

    col_uv = [
        (0.00,  1.00),  # 0 Front-center
        (0.48,  0.90),  # 1
        (0.86,  0.56),  # 2
        (1.00,  0.00),  # 3 Right-center
        (0.86, -0.56),  # 4
        (0.48, -0.90),  # 5
        (0.00, -1.00),  # 6 Back-center
        (-0.48,-0.90),  # 7
        (-0.86,-0.56),  # 8
        (-1.00, 0.00),  # 9 Left-center
        (-0.86, 0.56),  # 10
        (-0.48, 0.90),  # 11
    ]

    z_top = j["z_hip"] + 0.052
    z_mid = j["z_hip"] + 0.005
    z_cr = min(j["p_hip_l"].z, j["p_hip_r"].z) - 0.068

    pel_rings = []
    for zr, s_xy in ((z_top, 0.98), (z_mid, 1.02), (z_cr, 1.00)):
        row = []
        for cu, cv in col_uv:
            p = Vector((cx, cy, zr)) + right_v * (rx_p * s_xy * cu) + fwd_v * (ry_p * s_xy * cv)
            row.append(bm.verts.new(p))
            v_tags.append("pants_pelvis")
        pel_rings.append(row)

    for ri in range(len(pel_rings) - 1):
        for ci in range(12):
            cn = (ci + 1) % 12
            _safe_face(bm, (pel_rings[ri][ci], pel_rings[ri][cn], pel_rings[ri + 1][cn], pel_rings[ri + 1][ci]))

    # Center crotch bridge vertex splitting bottom pelvis ring into 2 clean 8-vertex leg holes!
    v_cr = bm.verts.new(Vector((cx, cy, z_cr - 0.006)))
    v_tags.append("pants_pelvis")
    bot = pel_rings[-1]

    # Exact 8-vertex leg hole loops ordered cleanly from Front(0°) -> Outer(90°) -> Back(180°) -> Inner(270°):
    # Right leg hole: [0(Front), 1, 2, 3(Right/Out), 4, 5, 6(Back), v_cr(Inner)]
    # Left leg hole:  [0(Front), 11, 10, 9(Left/Out), 8, 7, 6(Back), v_cr(Inner)]
    leg_configs = [
        ("leg_r", right_v, j["p_hip_r"], j["p_kn_r"], j["p_an_r"],
         [bot[0], bot[1], bot[2], bot[3], bot[4], bot[5], bot[6], v_cr]),
        ("leg_l", -right_v, j["p_hip_l"], j["p_kn_l"], j["p_an_l"],
         [bot[0], bot[11], bot[10], bot[9], bot[8], bot[7], bot[6], v_cr]),
    ]
    leg8_angles = [math.radians(a) for a in (0, 38, 68, 90, 118, 145, 180, 270)]
    r_th, r_cf = j["r_thigh"], j["r_calf"]

    for leg_tag, out_v, p_hip, p_kn, p_an, hole_loop in leg_configs:
        v_th = p_kn - p_hip
        v_cf = p_an - p_kn
        if v_th.length < 1e-4 or v_cf.length < 1e-4:
            continue

        def leg_basis(ax_v):
            ax = ax_v.normalized()
            f_o = fwd_v - ax * fwd_v.dot(ax)
            f_o = f_o.normalized() if f_o.length > 1e-4 else fwd_v
            s_o = out_v - ax * out_v.dot(ax)
            s_o = s_o.normalized() if s_o.length > 1e-4 else out_v
            return f_o, s_o

        f_t, s_t = leg_basis(v_th)
        f_c, s_c = leg_basis(v_cf)
        cuff_top_r = r_cf + (0.015 if has_jogger_cuff else 0.022)

        l_specs = [
            (p_hip.lerp(p_kn, 0.36), f_t, s_t, r_th + 0.022, r_th + 0.022),
            (p_hip.lerp(p_kn, 0.72), f_t, s_t, r_th + 0.020, r_th + 0.020),
            (p_kn,                   f_t, s_t, r_th + 0.019, r_th + 0.019),  # knee bend loop
            (p_kn.lerp(p_an, 0.42),  f_c, s_c, r_cf + 0.020, r_cf + 0.020),
            (p_kn.lerp(p_an, 0.76),  f_c, s_c, r_cf + 0.025, r_cf + 0.025),  # ankle stacking puff!
            (p_kn.lerp(p_an, 0.85),  f_c, s_c, cuff_top_r,   cuff_top_r),    # tucked into ankle cuff!
            (p_kn.lerp(p_an, 0.81),  f_c, s_c, r_cf + 0.008, r_cf + 0.008),  # inner hollow rim
        ]

        prev_ring = hole_loop
        for ctr, fa, sa, rf, rs in l_specs:
            cur_ring = []
            for a in leg8_angles:
                p = ctr + fa * (rf * math.cos(a)) + sa * (rs * math.sin(a))
                cur_ring.append(bm.verts.new(p))
                v_tags.append(leg_tag)
            for k in range(8):
                kn = (k + 1) % 8
                _safe_face(bm, (prev_ring[k], prev_ring[kn], cur_ring[kn], cur_ring[k]))
            prev_ring = cur_ring

    return bm, v_tags


# ---------------------------------------------------------------------------
# HERO KEI_LOGO OUTER BACK PROJECTION (100% VISIBLE BELOW HOOD)
# ---------------------------------------------------------------------------

def snap_kei_logo_to_hoodie_back(arm_obj, torso_obj, j: dict) -> list[str]:
    logos = [
        o for o in bpy.data.objects
        if o.type == "MESH" and o.data and is_logo_mesh(o)
        and ((o.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers))
    ]
    if not logos or torso_obj is None:
        return []

    bpy.context.view_layer.update()
    arm_inv = arm_obj.matrix_world.inverted()
    fwd_v = j["fwd_v"]
    back_v = (-fwd_v).normalized()
    target_z_mid = j["z_t0"] + 0.50 * (j["z_sh"] - j["z_t0"])

    found_names = []
    for lg in logos:
        found_names.append(lg.name)
        me = lg.data
        if me.users > 1:
            lg.data = me.copy()
            me = lg.data
        m_to_arm = arm_inv @ lg.matrix_world
        m_from_arm = m_to_arm.inverted()

        # Center logo vertically on middle of back safely BELOW the resting hood!
        zs_arm = [(m_to_arm @ v.co).z for v in me.vertices]
        dz_fix = (target_z_mid - 0.5 * (min(zs_arm) + max(zs_arm))) if zs_arm else 0.0
        # Only shift slightly if it's riding up under the hood
        if dz_fix > 0.0:
            dz_fix = 0.0

        for v in me.vertices:
            p_arm = (m_to_arm @ v.co) + Vector((0, 0, dz_fix))
            orig = p_arm + back_v * 0.65
            hit, hloc, _hnorm, _idx = torso_obj.ray_cast(orig, fwd_v, distance=1.20)
            if hit:
                target_arm = hloc + back_v * 0.009
                v.co = m_from_arm @ target_arm
        me.update()

        # Ensure crisp alpha transparency on logo material for both Blender 4.1 & GLB
        for sl in lg.material_slots:
            if sl.material:
                if hasattr(sl.material, "blend_method"):
                    sl.material.blend_method = "BLEND"
                if hasattr(sl.material, "shadow_method"):
                    sl.material.shadow_method = "NONE"
    return found_names


# ---------------------------------------------------------------------------
# MAIN WARDROBE BUILDER FOR ONE CHARACTER
# ---------------------------------------------------------------------------

def rebuild_character_hariso_wardrobe(arm_obj, tag_hint: str = "", is_city_npc: bool = False) -> dict:
    old_pose = arm_obj.data.pose_position
    arm_obj.data.pose_position = "REST"
    bpy.context.view_layer.update()

    old_cloths = [o for o in list(bpy.data.objects) if is_old_cloth_obj(o, arm_obj)]
    palette = harvest_character_palette(old_cloths, tag_hint)
    archetype = classify_outfit_archetype(tag_hint, [o.name for o in old_cloths])

    body_only = [
        o for o in bpy.data.objects
        if o.type == "MESH" and o.data and not o.hide_render
        and o not in old_cloths
        and not is_logo_mesh(o)
        and not o.name.lower().endswith(("_outline", "_ink", "animeink"))
        and ((o.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers))
    ]
    pts_measure = collect_arm_local_points(arm_obj, body_only)
    right_v, fwd_v, up_v = detect_local_basis(arm_obj)

    def b_pt(bname, fallback=Vector((0, 0, 0.9))):
        b = arm_obj.data.bones.get(bname)
        return b.head_local.copy() if b else fallback.copy()

    p_pel = b_pt("pelvis", Vector((0, 0, 0.84)))
    p_sp1 = b_pt("spine_01", p_pel + Vector((0, 0, 0.09)))
    p_sp2 = b_pt("spine_02", p_sp1 + Vector((0, 0, 0.10)))
    p_sp3 = b_pt("spine_03", p_sp2 + Vector((0, 0, 0.10)))
    p_neck = b_pt("neck_01", p_sp3 + Vector((0, 0, 0.14)))

    p_sh_l, p_el_l, p_wr_l = b_pt("upperarm_l"), b_pt("lowerarm_l"), b_pt("hand_l")
    p_sh_r, p_el_r, p_wr_r = b_pt("upperarm_r"), b_pt("lowerarm_r"), b_pt("hand_r")
    p_hip_l, p_kn_l, p_an_l = b_pt("thigh_l"), b_pt("calf_l"), b_pt("foot_l")
    p_hip_r, p_kn_r, p_an_r = b_pt("thigh_r"), b_pt("calf_r"), b_pt("foot_r")

    cx, cy = p_pel.x, p_pel.y
    z_hip = p_pel.z - 0.035
    z_waist = p_pel.z + 0.032
    z_chest = p_sp3.z
    z_sh = 0.5 * (p_sh_l.z + p_sh_r.z)
    z_neck = p_neck.z
    u_sh = 0.5 * (abs((p_sh_r - p_pel).dot(right_v)) + abs((p_sh_l - p_pel).dot(right_v)))

    rx_w, ry_w = measure_torso_ellipse(pts_measure, cx, cy, z_waist, 0.06, right_v, fwd_v, 0.122, 0.088)
    rx_c, ry_c = measure_torso_ellipse(pts_measure, cx, cy, z_chest, 0.07, right_v, fwd_v, 0.140, 0.095)
    rx_h, ry_h = measure_torso_ellipse(pts_measure, cx, cy, z_hip,   0.06, right_v, fwd_v, 0.132, 0.092)
    r_uarm = measure_limb_radius(pts_measure, p_sh_l, p_el_l, 0.038)
    r_larm = measure_limb_radius(pts_measure, p_el_l, p_wr_l, 0.033)
    r_thigh = measure_limb_radius(pts_measure, p_hip_l, p_kn_l, 0.054)
    r_calf = measure_limb_radius(pts_measure, p_kn_l, p_an_l, 0.044)

    is_open_front = archetype in ("jacket", "suit")
    is_short_sleeve = archetype in ("polo",)
    has_rib_waist = archetype in ("hoodie", "sweater", "track", "jacket")
    has_skirt = archetype in ("dress", "blouse_skirt")
    has_jogger_cuff = archetype in ("hoodie", "track")
    z_t0 = (z_hip + 0.050) if has_rib_waist else ((z_waist + 0.008) if has_skirt else (z_hip - 0.015))

    j = {
        "cx": cx, "cy": cy, "right_v": right_v, "fwd_v": fwd_v, "up_v": up_v,
        "p_pel": p_pel, "p_sp1": p_sp1, "p_sp2": p_sp2, "p_sp3": p_sp3, "p_neck": p_neck,
        "p_sh_l": p_sh_l, "p_el_l": p_el_l, "p_wr_l": p_wr_l,
        "p_sh_r": p_sh_r, "p_el_r": p_el_r, "p_wr_r": p_wr_r,
        "p_hip_l": p_hip_l, "p_kn_l": p_kn_l, "p_an_l": p_an_l,
        "p_hip_r": p_hip_r, "p_kn_r": p_kn_r, "p_an_r": p_an_r,
        "z_hip": z_hip, "z_waist": z_waist, "z_chest": z_chest, "z_sh": z_sh, "z_neck": z_neck, "z_t0": z_t0,
        "rx_w": rx_w, "ry_w": ry_w, "rx_c": rx_c, "ry_c": ry_c, "rx_h": rx_h, "ry_h": ry_h,
        "u_sh": u_sh, "r_uarm": r_uarm, "r_larm": r_larm, "r_thigh": r_thigh, "r_calf": r_calf,
    }

    # Remove old clothes cleanly (never touching head, hair, face, skin, hands, shoes, or kei_logo!)
    for oc in old_cloths:
        if oc.name in bpy.data.objects:
            bpy.data.objects.remove(oc, do_unlink=True)

    sub_main = 1 if is_city_npc else 2
    seg_d = 16 if is_city_npc else 22
    seg_c = 12 if is_city_npc else 16
    ink_t = 0.0038 if is_city_npc else 0.0034
    ink_s = 0.0028 if is_city_npc else 0.0026

    ink_mat = get_anime_ink_material()
    pfx = f"Hariso_{arm_obj.name[:16]}"
    m_top = make_hariso_cloth_material(f"{pfx}_TopMat", palette["top"], is_city_npc)
    m_tcuff = make_hariso_cloth_material(f"{pfx}_TopCuffMat", palette["top_cuff"], is_city_npc)
    m_tacc = make_hariso_cloth_material(f"{pfx}_TopAccMat", palette["top_accent"], is_city_npc)
    m_pants = make_hariso_cloth_material(f"{pfx}_PantsMat", palette["pants"], is_city_npc)
    m_pcuff = make_hariso_cloth_material(f"{pfx}_PantsCuffMat", palette["pants_cuff"], is_city_npc)
    m_inner = make_hariso_cloth_material(f"{pfx}_InnerMat", palette["inner_shirt"], is_city_npc)
    m_belt = make_hariso_cloth_material(f"{pfx}_BeltMat", palette["belt"], is_city_npc)
    m_buckle = make_hariso_cloth_material(f"{pfx}_BuckleMat", palette["buckle"], is_city_npc)
    m_cord = make_hariso_cloth_material(f"{pfx}_CordMat", palette["cord"], is_city_npc)

    all_new = []

    # Strict Radial Layer Stack (ZERO poke-through!):
    #   PantsPelvis (+0.014) < InnerWhiteShirt/Hem (+0.022) < WaistRib (+0.028) < WeldedOuterTorso (+0.033)
    rel_x = 0.034 if archetype in ("hoodie", "jacket", "suit", "sweater", "track") else 0.026
    rel_y = 0.031 if archetype in ("hoodie", "jacket", "suit", "sweater", "track") else 0.024

    # 1) INNER WHITE SHIRT / PEEKING HEM
    if is_open_front:
        bm_in, vt_in = bmesh.new(), []
        _add_tube_with_tag(bm_in, vt_in, "torso", [
            (Vector((cx, cy, z_hip - 0.012)),  right_v, fwd_v, rx_h + 0.021, ry_h + 0.020),
            (Vector((cx, cy, z_waist + 0.02)), right_v, fwd_v, rx_w + 0.021, ry_w + 0.020),
            (Vector((cx, cy, z_chest)),        right_v, fwd_v, rx_c + 0.021, ry_c + 0.020),
            (Vector((cx, cy, z_sh + 0.020)),   right_v, fwd_v, rx_c + 0.012, ry_c + 0.011),
            (Vector((cx, cy, z_neck - 0.004)), right_v, fwd_v, 0.068,        0.064),
        ], seg_d, cap_bot=0.009, cap_top=0.008)
        all_new.extend(finalize_tagged_part(f"{pfx}_InnerShirt", bm_in, vt_in, arm_obj, j, m_inner, palette["inner_shirt"], ink_mat, 0, "", ink_s))
    elif has_rib_waist:
        bm_uh, vt_uh = bmesh.new(), []
        _add_tube_with_tag(bm_uh, vt_uh, "inner_hem", [
            (Vector((cx, cy, z_hip - 0.024)), right_v, fwd_v, rx_h + 0.024, ry_h + 0.023),
            (Vector((cx, cy, z_hip + 0.008)), right_v, fwd_v, rx_h + 0.022, ry_h + 0.021),
            (Vector((cx, cy, z_hip + 0.044)), right_v, fwd_v, rx_h + 0.019, ry_h + 0.018),
        ], seg_d, cap_bot=0.010)
        all_new.extend(finalize_tagged_part(f"{pfx}_InnerHem", bm_uh, vt_uh, arm_obj, j, m_inner, palette["inner_shirt"], ink_mat, 0, "", ink_s))

    # 2) SEPARATE 3D RIBBED WAISTBAND HEM
    if has_rib_waist:
        bm_wb, vt_wb = bmesh.new(), []
        _add_tube_with_tag(bm_wb, vt_wb, "waist_rib", [
            (Vector((cx, cy, z_hip + 0.002)), right_v, fwd_v, rx_h + 0.028, ry_h + 0.026),
            (Vector((cx, cy, z_hip + 0.028)), right_v, fwd_v, rx_h + 0.029, ry_h + 0.027),
            (Vector((cx, cy, z_t0 + 0.008)),  right_v, fwd_v, rx_h + 0.028, ry_h + 0.026),
        ], seg_d, open_front=(0.24 if is_open_front else 0.0), rib_n=(18 if not is_city_npc else 12), rib_d=0.0022, cap_bot=0.010)
        all_new.extend(finalize_tagged_part(f"{pfx}_WaistRib", bm_wb, vt_wb, arm_obj, j, m_tcuff, palette["top_cuff"], ink_mat, 0, "", ink_s))

    # 3) SEAMLESS WELDED TORSO + SHOULDERS + BOTH SLEEVES (Catmull-Clark Subdivided!)
    bm_top, vt_top = build_welded_top_and_sleeves_bmesh(j, is_open_front, is_short_sleeve, has_rib_waist, rel_x, rel_y)
    torso_parts = finalize_tagged_part(
        f"{pfx}_WeldedTopSleeves", bm_top, vt_top, arm_obj, j, m_top, palette["top"], ink_mat,
        subsurf_levels=sub_main, fold_mode="top", outline_thick=ink_t,
    )
    torso_main_obj = torso_parts[0]
    all_new.extend(torso_parts)

    # 4) SEPARATE 3D WRIST CUFFS (for all long-sleeve archetypes!)
    if not is_short_sleeve:
        for s_tag, arm_tag, p_el, p_wr in (("L", "arm_l", p_el_l, p_wr_l), ("R", "arm_r", p_el_r, p_wr_r)):
            v_la = p_wr - p_el
            if v_la.length < 1e-4:
                continue
            ax = v_la.normalized()
            f_l = (fwd_v - ax * fwd_v.dot(ax)).normalized()
            r_l = ax.cross(f_l).normalized()
            p_c0 = p_el.lerp(p_wr, 0.80)
            p_c1 = p_el.lerp(p_wr, 0.99)
            bm_wc, vt_wc = bmesh.new(), []
            _add_tube_with_tag(bm_wc, vt_wc, arm_tag, [
                (p_c0 - ax * 0.004,    r_l, f_l, r_larm + 0.017, r_larm + 0.016),
                (p_c0.lerp(p_c1, 0.5), r_l, f_l, r_larm + 0.015, r_larm + 0.014),
                (p_c1,                 r_l, f_l, r_larm + 0.013, r_larm + 0.013),
            ], seg_c, rib_n=(12 if not is_city_npc else 8), rib_d=0.0017, cap_top=0.008)
            all_new.extend(finalize_tagged_part(f"{pfx}_WristCuff_{s_tag}", bm_wc, vt_wc, arm_obj, j, m_tcuff, palette["top_cuff"], ink_mat, 0, "", ink_s))

    # 5) ARCHETYPE-SPECIFIC 3D COLLAR, HOOD, LAPELS, PLACKET & POCKETS
    if archetype == "hoodie":
        # Thick 3D Hoodie Cowl Collar hugging neck seamlessly
        bm_col, vt_col = bmesh.new(), []
        _add_tube_with_tag(bm_col, vt_col, "collar", [
            (Vector((cx, cy, z_neck - 0.018)), right_v, fwd_v, 0.092, 0.088),
            (Vector((cx, cy, z_neck + 0.008)), right_v, fwd_v, 0.098, 0.094),
            (Vector((cx, cy, z_neck + 0.028)), right_v, fwd_v, 0.086, 0.084),
        ], seg_d, cap_top=0.014)
        all_new.extend(finalize_tagged_part(f"{pfx}_HoodCollar", bm_col, vt_col, arm_obj, j, m_tacc, palette["top_accent"], ink_mat, 0, "", ink_s, add_smooth=False))

        # Sculpted Resting 3D Hood on upper back (positioned cleanly ABOVE kei_logo!)
        bm_hd, vt_hd = bmesh.new(), []
        back_v = -fwd_v
        hd_c = Vector((cx, cy, z_neck - 0.012)) + back_v * (ry_c + rel_y + 0.014)
        _add_tube_with_tag(bm_hd, vt_hd, "hood", [
            (hd_c + Vector((0, 0, -0.042)) + back_v * 0.016, right_v, back_v, 0.096, 0.040),
            (hd_c + Vector((0, 0, -0.006)) + back_v * 0.032, right_v, back_v, 0.118, 0.056),
            (hd_c + Vector((0, 0, +0.028)) + back_v * 0.018, right_v, back_v, 0.104, 0.046),
            (hd_c + Vector((0, 0, +0.044)) - back_v * 0.010, right_v, back_v, 0.076, 0.032),
        ], seg_c, cap_bot=0.014, cap_top=0.012)
        all_new.extend(finalize_tagged_part(f"{pfx}_HoodRest", bm_hd, vt_hd, arm_obj, j, m_top, palette["top"], ink_mat, 1 if not is_city_npc else 0, "", ink_s, add_smooth=False))

        # 3D Kangaroo Pocket on belly
        bm_pk, vt_pk = bmesh.new(), []
        z_p0, z_p1 = z_t0 + 0.008, z_t0 + 0.122
        pk_d = ry_w + rel_y + 0.018
        rows_pk = []
        for zp, hw, da in ((z_p0, rx_w * 0.85, 0.002), (0.5 * (z_p0 + z_p1), rx_w * 0.72, 0.010), (z_p1, rx_w * 0.54, 0.004)):
            ro, ri = [], []
            for k in range(7):
                u = -1.0 + 2.0 * (k / 6.0)
                px = hw * u
                py = pk_d * math.cos(u * 0.70) + da
                ro.append(bm_pk.verts.new(Vector((cx, cy, zp)) + right_v * px + fwd_v * py))
                vt_pk.append("pocket")
                ri.append(bm_pk.verts.new(Vector((cx, cy, zp)) + right_v * (px * 0.94) + fwd_v * (py - 0.014)))
                vt_pk.append("pocket")
            rows_pk.append((ro, ri))
        for idx in range(2):
            ro0, ri0 = rows_pk[idx]
            ro1, ri1 = rows_pk[idx + 1]
            for k in range(6):
                _safe_face(bm_pk, (ro0[k], ro0[k + 1], ro1[k + 1], ro1[k]))
                _safe_face(bm_pk, (ri0[k + 1], ri0[k], ri1[k], ri1[k + 1]))
            _safe_face(bm_pk, (ri0[0], ro0[0], ro1[0], ri1[0]))
            _safe_face(bm_pk, (ro0[-1], ri0[-1], ri1[-1], ro1[-1]))
        for k in range(6):
            _safe_face(bm_pk, (rows_pk[-1][0][k], rows_pk[-1][0][k + 1], rows_pk[-1][1][k + 1], rows_pk[-1][1][k]))
            _safe_face(bm_pk, (rows_pk[0][1][k], rows_pk[0][1][k + 1], rows_pk[0][0][k + 1], rows_pk[0][0][k]))
        all_new.extend(finalize_tagged_part(f"{pfx}_KangarooPocket", bm_pk, vt_pk, arm_obj, j, m_tacc, palette["top_accent"], ink_mat, 0, "", ink_s * 0.85, add_smooth=False))

        # 3D Hoodie Drawstrings
        bm_cd, vt_cd = bmesh.new(), []
        for ss in (-1.0, 1.0):
            base_c = Vector((cx, cy, z_neck - 0.016)) + right_v * (0.032 * ss) + fwd_v * (ry_c + rel_y + 0.010)
            cd_r = [
                (base_c + Vector((0, 0, -0.145 * (k / 4.0))) + right_v * (0.008 * ss * math.sin((k / 4.0) * 2.2)) + fwd_v * (0.007 * math.sin((k / 4.0) * math.pi)),
                 right_v, fwd_v, 0.0052, 0.0044)
                for k in range(5)
            ]
            _add_tube_with_tag(bm_cd, vt_cd, "torso", cd_r, 8, cap_bot=0.003)
        all_new.extend(finalize_tagged_part(f"{pfx}_Drawstrings", bm_cd, vt_cd, arm_obj, j, m_cord, palette["cord"], ink_mat, 0, "", 0.0018, add_smooth=False))

    elif archetype in ("polo", "oxford", "blouse_skirt"):
        # 3D Folded Turn-Down Shirt/Polo Collar + Button Placket + 3D Buttons
        bm_col, vt_col = bmesh.new(), []
        _add_tube_with_tag(bm_col, vt_col, "collar", [
            (Vector((cx, cy, z_neck + 0.022)), right_v, fwd_v, 0.072, 0.068),
            (Vector((cx, cy, z_neck + 0.024)), right_v, fwd_v, 0.088, 0.084),
            (Vector((cx, cy, z_neck - 0.020)), right_v, fwd_v, 0.116, 0.104),
        ], seg_d, open_front=0.22, cap_bot=0.008)
        all_new.extend(finalize_tagged_part(f"{pfx}_FoldCollar", bm_col, vt_col, arm_obj, j, m_tacc, palette["top_accent"], ink_mat, 0, "", ink_s, add_smooth=False))

        z_pl0 = (z_chest - 0.04) if archetype == "polo" else (z_t0 + 0.015)
        z_pl1 = z_neck - 0.012
        n_b = 3 if archetype == "polo" else 4
        bm_pl, vt_pl = bmesh.new(), []
        pl_ctr = Vector((cx, cy, 0.5 * (z_pl0 + z_pl1))) + fwd_v * (ry_c + rel_y + 0.006)
        bmesh.ops.create_cube(bm_pl, size=1.0, matrix=Matrix.Translation(pl_ctr) @ Matrix.Diagonal((0.026 if abs(right_v.x) > 0.5 else 0.012, 0.012 if abs(right_v.x) > 0.5 else 0.026, max(0.08, z_pl1 - z_pl0), 1.0)))
        vt_pl.extend(["torso"] * len(bm_pl.verts))
        all_new.extend(finalize_tagged_part(f"{pfx}_Placket", bm_pl, vt_pl, arm_obj, j, m_tcuff, palette["top_cuff"], ink_mat, 0, "", 0.0018, add_smooth=False))

        bm_bt, vt_bt = bmesh.new(), []
        for bi in range(n_b):
            zb = z_pl1 - 0.028 - bi * ((z_pl1 - z_pl0 - 0.045) / max(1, n_b - 1))
            bmesh.ops.create_uvsphere(bm_bt, u_segments=8, v_segments=6, radius=0.0072, matrix=Matrix.Translation(Vector((cx, cy, zb)) + fwd_v * (ry_c + rel_y + 0.014)))
        vt_bt.extend(["torso"] * len(bm_bt.verts))
        all_new.extend(finalize_tagged_part(f"{pfx}_Buttons", bm_bt, vt_bt, arm_obj, j, m_cord, palette["cord"], ink_mat, 0, "", 0.0016, add_smooth=False))

    elif archetype in ("jacket", "suit"):
        # 3D Folded Jacket Collar + Side Pocket Flaps (+ Tie for Suit)
        bm_lap, vt_lap = bmesh.new(), []
        _add_tube_with_tag(bm_lap, vt_lap, "collar", [
            (Vector((cx, cy, z_neck + 0.024)), right_v, fwd_v, 0.076, 0.074),
            (Vector((cx, cy, z_neck + 0.026)), right_v, fwd_v, 0.096, 0.094),
            (Vector((cx, cy, z_neck - 0.026)), right_v, fwd_v, 0.124, 0.114),
        ], seg_d, open_front=0.28, cap_bot=0.009)
        all_new.extend(finalize_tagged_part(f"{pfx}_JacketCollar", bm_lap, vt_lap, arm_obj, j, m_tacc, palette["top_accent"], ink_mat, 0, "", ink_s, add_smooth=False))

        bm_pf, vt_pf = bmesh.new(), []
        for ss in (-1.0, 1.0):
            pc = Vector((cx, cy, z_t0 + 0.068)) + right_v * (rx_w * 0.65 * ss) + fwd_v * (ry_w + rel_y + 0.010)
            bmesh.ops.create_cube(bm_pf, size=1.0, matrix=Matrix.Translation(pc) @ Matrix.Diagonal((0.066, 0.018, 0.022, 1.0)))
        vt_pf.extend(["pocket"] * len(bm_pf.verts))
        all_new.extend(finalize_tagged_part(f"{pfx}_PocketFlaps", bm_pf, vt_pf, arm_obj, j, m_tcuff, palette["top_cuff"], ink_mat, 0, "", 0.0020, add_smooth=False))

        if archetype == "suit":
            bm_tie, vt_tie = bmesh.new(), []
            m_tie = make_hariso_cloth_material(f"{pfx}_TieMat", palette["tie"], is_city_npc)
            _add_tube_with_tag(bm_tie, vt_tie, "torso", [
                (Vector((cx, cy, z_neck - 0.014)) + fwd_v * (ry_c + 0.026), right_v, fwd_v, 0.018, 0.007),
                (Vector((cx, cy, z_chest - 0.02)) + fwd_v * (ry_c + 0.026), right_v, fwd_v, 0.022, 0.007),
                (Vector((cx, cy, z_waist + 0.04)) + fwd_v * (ry_w + 0.026), right_v, fwd_v, 0.028, 0.007),
                (Vector((cx, cy, z_waist + 0.00)) + fwd_v * (ry_w + 0.024), right_v, fwd_v, 0.006, 0.005),
            ], 8)
            all_new.extend(finalize_tagged_part(f"{pfx}_Tie", bm_tie, vt_tie, arm_obj, j, m_tie, palette["tie"], ink_mat, 0, "", 0.0018, add_smooth=False))

    else:
        # Sweater / Track / Dress -> Chunky 3D Vertically Ribbed Crewneck or Stand Collar
        bm_cr, vt_cr = bmesh.new(), []
        cr_h = 0.040 if archetype == "track" else 0.028
        _add_tube_with_tag(bm_cr, vt_cr, "collar", [
            (Vector((cx, cy, z_neck - 0.014)),        right_v, fwd_v, 0.088, 0.082),
            (Vector((cx, cy, z_neck - 0.014 + cr_h)), right_v, fwd_v, 0.084, 0.078),
        ], seg_d, rib_n=16, rib_d=0.0022, cap_top=0.011)
        all_new.extend(finalize_tagged_part(f"{pfx}_RibCollar", bm_cr, vt_cr, arm_obj, j, m_tcuff, palette["top_cuff"], ink_mat, 0, "", ink_s, add_smooth=False))

    # 6) PLEATED 3D SKIRT OR SEAMLESS WELDED TROUSERS + BELT + ANKLE CUFFS
    if has_skirt:
        bm_blt, vt_blt = bmesh.new(), []
        _add_tube_with_tag(bm_blt, vt_blt, "pants_pelvis", [
            (Vector((cx, cy, z_waist - 0.008)), right_v, fwd_v, rx_w + 0.030, ry_w + 0.028),
            (Vector((cx, cy, z_waist + 0.024)), right_v, fwd_v, rx_w + 0.030, ry_w + 0.028),
        ], seg_d)
        all_new.extend(finalize_tagged_part(f"{pfx}_WaistBelt", bm_blt, vt_blt, arm_obj, j, m_belt, palette["belt"], ink_mat, 0, "", ink_s, add_smooth=False))

        bm_bk, vt_bk = bmesh.new(), []
        bmesh.ops.create_cube(bm_bk, size=1.0, matrix=Matrix.Translation(Vector((cx, cy, z_waist + 0.008)) + fwd_v * (ry_w + 0.033)) @ Matrix.Diagonal((0.036, 0.014, 0.030, 1.0)))
        vt_bk.extend(["pants_pelvis"] * len(bm_bk.verts))
        all_new.extend(finalize_tagged_part(f"{pfx}_BeltBuckle", bm_bk, vt_bk, arm_obj, j, m_buckle, palette["buckle"], ink_mat, 0, "", 0.0018, add_smooth=False))

        z_sk_top = z_waist + 0.004
        z_sk_bot = 0.5 * (p_kn_l.z + p_kn_r.z) + 0.03
        bm_sk, vt_sk = bmesh.new(), []
        _add_tube_with_tag(bm_sk, vt_sk, "skirt", [
            (Vector((cx, cy, z_sk_bot)),                                 right_v, fwd_v, rx_h + 0.095, ry_h + 0.088),
            (Vector((cx, cy, z_sk_bot + 0.36 * (z_sk_top - z_sk_bot))), right_v, fwd_v, rx_h + 0.068, ry_h + 0.062),
            (Vector((cx, cy, z_sk_bot + 0.72 * (z_sk_top - z_sk_bot))), right_v, fwd_v, rx_h + 0.038, ry_h + 0.035),
            (Vector((cx, cy, z_sk_top)),                                 right_v, fwd_v, rx_w + 0.024, ry_w + 0.022),
        ], max(seg_d, 24 if not is_city_npc else 18), pleat_n=12, pleat_d=0.009, cap_bot=0.022)
        all_new.extend(finalize_tagged_part(f"{pfx}_PleatedSkirt", bm_sk, vt_sk, arm_obj, j, m_pants, palette["pants"], ink_mat, 0, "", ink_t))
    else:
        # Separate 3D Pant Waistband / Belt (cleanly layered inside WaistRib or visible on Polos/Suits!)
        if not has_rib_waist:
            bm_pwb, vt_pwb = bmesh.new(), []
            _add_tube_with_tag(bm_pwb, vt_pwb, "pants_pelvis", [
                (Vector((cx, cy, z_hip + 0.015)), right_v, fwd_v, rx_h + 0.018, ry_h + 0.017),
                (Vector((cx, cy, z_hip + 0.056)), right_v, fwd_v, rx_w + 0.018, ry_w + 0.017),
            ], seg_d)
            all_new.extend(finalize_tagged_part(f"{pfx}_PantBelt", bm_pwb, vt_pwb, arm_obj, j, m_belt, palette["belt"], ink_mat, 0, "", ink_s, add_smooth=False))

            bm_bk, vt_bk = bmesh.new(), []
            bmesh.ops.create_cube(bm_bk, size=1.0, matrix=Matrix.Translation(Vector((cx, cy, z_hip + 0.036)) + fwd_v * (ry_h + 0.024)) @ Matrix.Diagonal((0.034, 0.014, 0.028, 1.0)))
            vt_bk.extend(["pants_pelvis"] * len(bm_bk.verts))
            all_new.extend(finalize_tagged_part(f"{pfx}_PantBuckle", bm_bk, vt_bk, arm_obj, j, m_buckle, palette["buckle"], ink_mat, 0, "", 0.0018, add_smooth=False))

        # Seamless Welded Trousers (Pelvis + Crotch Bridge + Both Legs -> 100% side-isolated weights!)
        bm_p, vt_p = build_welded_pants_bmesh(j, has_jogger_cuff)
        all_new.extend(finalize_tagged_part(
            f"{pfx}_WeldedPants", bm_p, vt_p, arm_obj, j, m_pants, palette["pants"], ink_mat,
            subsurf_levels=sub_main, fold_mode="pants", outline_thick=ink_t,
        ))

        # Separate 3D Ribbed Jogger Ankle Cuffs OR Rolled Chino/Denim Ankle Cuffs (100% side-isolated!)
        for s_tag, leg_tag, p_kn, p_an in (("L", "leg_l", p_kn_l, p_an_l), ("R", "leg_r", p_kn_r, p_an_r)):
            v_cf = p_an - p_kn
            if v_cf.length < 1e-4:
                continue
            ax = v_cf.normalized()
            f_c = (fwd_v - ax * fwd_v.dot(ax)).normalized()
            r_c = ax.cross(f_c).normalized()
            p_c0 = p_kn.lerp(p_an, 0.84)
            p_c1 = p_kn.lerp(p_an, 1.00) + Vector((0, 0, 0.012))
            bm_ac, vt_ac = bmesh.new(), []
            if has_jogger_cuff:
                _add_tube_with_tag(bm_ac, vt_ac, leg_tag, [
                    (p_c0 - ax * 0.004,    r_c, f_c, r_calf + 0.016, r_calf + 0.016),
                    (p_c0.lerp(p_c1, 0.5), r_c, f_c, r_calf + 0.014, r_calf + 0.014),
                    (p_c1,                 r_c, f_c, r_calf + 0.012, r_calf + 0.012),
                ], seg_c, rib_n=(12 if not is_city_npc else 8), rib_d=0.0017, cap_top=0.008)
            else:
                _add_tube_with_tag(bm_ac, vt_ac, leg_tag, [
                    (p_c0 - ax * 0.004,    r_c, f_c, r_calf + 0.025, r_calf + 0.025),
                    (p_c0.lerp(p_c1, 0.5), r_c, f_c, r_calf + 0.027, r_calf + 0.027),
                    (p_c1,                 r_c, f_c, r_calf + 0.025, r_calf + 0.025),
                ], seg_c, cap_bot=0.006, cap_top=0.013)
            all_new.extend(finalize_tagged_part(f"{pfx}_AnkleCuff_{s_tag}", bm_ac, vt_ac, arm_obj, j, m_pcuff, palette["pants_cuff"], ink_mat, 0, "", ink_s))

    # Project Hero's kei_logo flush onto the evaluated outer hoodie back (+9mm proud, below hood!)
    snapped_logos = snap_kei_logo_to_hoodie_back(arm_obj, torso_main_obj, j)

    arm_obj.data.pose_position = old_pose
    bpy.context.view_layer.update()

    total_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in all_new if o.type == "MESH")
    return {
        "archetype": archetype,
        "parts": len(all_new),
        "tris": total_tris,
        "logos_snapped": snapped_logos,
        "top_rgb": tuple(round(x, 2) for x in palette["top"]),
        "pants_rgb": tuple(round(x, 2) for x in palette["pants"]),
    }
