"""
Stryga Hariso-Style Multi-Part 3D Anime Wardrobe Studio (Blender 4.1.1 EEVEE Legacy + Matte 2D GLB).
Replaces old single-sheet plastic cloth tubes with authentic multi-piece 3D tailored anime clothes:
  - Separate 3D Collars (Hoodie Cowl + Double Hood + Drawstrings, Folded Polo/Shirt Collar + Button Placket,
    Open Jacket Lapels + Inner Shirt + Zipper/Tie, Chunky Ribbed Crewneck/Stand Collar)
  - Separate 3D Vertically Ribbed Waistband Hem + Bloused Torso Overhang + Peeking White Undershirt Hem
  - Separate 3D Relaxed Sleeves + Elbow/Wrist Fold Creases + Chunky Ribbed Wrist Cuffs (or Open Hemmed Short Sleeves)
  - Separate 3D Tailored Pants + Waistband + Belt/Buckle + Pocket/Fly Seams + Knee/Ankle Stacking Folds
    + Ribbed Jogger Ankle Cuffs OR Folded/Rolled Chino/Denim Ankle Cuffs (or 12-Pleat Flared Skirt)
  - Per-piece matched deep-indigo (#1C153A) backface-culled outlines creating crisp 2D seam linework
  - Baked 2D quantized fold/crease shadows in Vertex Color for ZERO-plastic GLB viewing + Live 2-Tone
    Cool Cel & Local AO Bend/Crumple shadows in .blend!
"""
import math
import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

INK_RGBA = (0.11, 0.08, 0.22, 1.0)  # Deep anime indigo #1C153A
DARK_HOLLOW_RGBA = (0.13, 0.11, 0.20, 1.0)

PROTECT_KEEP_TOKENS = (
    "body", "skin", "head", "face", "eye", "mouth", "brow", "lash", "hair",
    "cowlick", "hand", "finger", "foot", "shoe", "snk", "sneaker", "sole",
    "lace", "boot", "sock", "kei", "logo", "glasses", "sunglass", "cap",
    "hat", "beanie", "earpiece", "mustache", "beard", "pet", "dog", "cat",
)

OLD_CLOTH_TOKENS = (
    "cloth", "top", "hoodie", "hood", "shirt", "jacket", "coat", "sweater",
    "knit", "polo", "blouse", "suit", "vest", "pants", "jean", "chino",
    "trouser", "jogger", "skirt", "dress", "track", "sleeve", "blazer",
    "cardigan", "tunic", "legging", "athleisure", "shorts", "apron",
    "overcoat", "bomber", "trucker", "oxford", "sweatshirt", "tee",
    "pocket", "drawstring", "cord", "cuff", "collar", "tie", "lapel",
    "belt", "buckle", "button", "zip", "pin", "badge", "hem", "animeink",
)

HERO_TOP_DEFAULT = (0.31, 0.56, 0.38)
HERO_PANTS_DEFAULT = (0.20, 0.23, 0.30)


def _is_near_white(rgb) -> bool:
    return (rgb[0] > 0.93 and rgb[1] > 0.93 and rgb[2] > 0.93)


def _clamp_rgb(rgb, lo=0.04, hi=0.97):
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
    if "ink" in low or "outline" in low or "face" in low or "eye" in low:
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
        bsdf.inputs["Emission Strength"].default_value = 0.75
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
    """
    Creates a crisp 2-tone HarisoESP anime cloth material:
      - Uses Vertex Color 'AnimeFold' (baked structural seam/cuff/collar/crease shading)
      - Multiplied by live 2-Tone Directional Cel (cool indigo shadow) + Local AO bend shadow!
      - Tagged with stryga_hariso_cloth=True so GLB export switches cleanly to Matte Vertex-Color Principled BSDF.
    """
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

    # Hard 2-tone anime directional cel shading (cool indigo shadow band)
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
        # Live Local AO crease shadows when joints bend/crumple!
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 4
        ao.only_local = True
        ao.inputs["Distance"].default_value = 0.16
        aor = nt.nodes.new("ShaderNodeValToRGB")
        aor.color_ramp.elements[0].position = 0.45
        aor.color_ramp.elements[0].color = (0.52, 0.54, 0.68, 1.0)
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
    """
    Converts Hariso cloth materials to 100% Matte 2D Vertex-Colored Principled BSDF for glTF 2.0 export:
    - Roughness=1.0, Specular=0.0, Metallic=0.0 (eliminates plastic shine in Android GLB viewers!)
    - Wires baked 2D anime fold/seam Vertex Color ('AnimeFold') directly into Base Color!
    """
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
# ANATOMY & ARCHETYPE DETECTION
# ---------------------------------------------------------------------------

def detect_local_basis(arm_obj) -> tuple[Vector, Vector, Vector]:
    """Returns orthonormal (right_v, fwd_v, up_v) in arm_obj local space."""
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
    # Deterministic variety for unnamed city NPCs
    h = sum(ord(c) for c in tag_hint) % 5
    return ("hoodie", "jacket", "polo", "sweater", "oxford")[h]


def is_old_cloth_obj(obj, arm_obj) -> bool:
    if obj.type != "MESH" or not obj.data:
        return False
    bound = (obj.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in obj.modifiers)
    if not bound:
        return False
    low = obj.name.lower()
    if any(k in low for k in ("kei", "logo", "head", "face", "eye", "mouth", "hair", "cowlick", "shoe", "snk", "sneaker", "sole", "lace", "boot", "sock", "glasses", "cap", "hat", "beanie")):
        return False
    if low.startswith(("body", "male_base", "female_base", "base_body", "skin")) and "cloth" not in low:
        return False
    if any(k in low for k in OLD_CLOTH_TOKENS):
        return True
    return False


def harvest_character_palette(arm_obj, old_cloths: list, tag_hint: str) -> dict:
    top_rgb = None
    pants_rgb = None
    for o in old_cloths:
        low = o.name.lower()
        if "_outline" in low or "_ink" in low or "animeink" in low:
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
        elif any(k in low for k in ("top", "hoodie", "shirt", "jacket", "sweater", "knit", "polo", "blouse", "suit", "dress", "track")):
            if top_rgb is None or _is_near_white(top_rgb):
                top_rgb = rgb

    is_hero = "hero" in tag_hint.lower()
    if top_rgb is None or (is_hero and _is_near_white(top_rgb)):
        top_rgb = HERO_TOP_DEFAULT if is_hero else (0.38, 0.52, 0.72)
    if pants_rgb is None or (is_hero and _is_near_white(pants_rgb)):
        pants_rgb = HERO_PANTS_DEFAULT if is_hero else (0.21, 0.24, 0.31)

    return {
        "top": top_rgb,
        "top_cuff": _shade_rgb(top_rgb, 0.80, 0.15),
        "top_accent": _shade_rgb(top_rgb, 0.90, 0.10),
        "pants": pants_rgb,
        "pants_cuff": _shade_rgb(pants_rgb, 0.82, 0.12),
        "inner_shirt": (0.95, 0.95, 0.97),
        "belt": (0.19, 0.14, 0.12),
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
        if "_outline" in low or "_ink" in low or "animeink" in low:
            continue
        m = arm_inv @ o.matrix_world
        for v in o.data.vertices:
            pts.append(m @ v.co)
    return pts


def measure_torso_ellipse(pts: list[Vector], cx: float, cy: float, z: float, half_band: float, right_v: Vector, fwd_v: Vector, default_rx=0.14, default_ry=0.095):
    xs, ys = [], []
    for p in pts:
        if abs(p.z - z) <= half_band:
            d = Vector((p.x - cx, p.y - cy, 0.0))
            lx = d.dot(right_v)
            ly = d.dot(fwd_v)
            # Exclude outstretched arms outside torso width (< 0.20m)
            if abs(lx) < 0.21 and abs(ly) < 0.18:
                xs.append(abs(lx))
                ys.append(abs(ly))
    if len(xs) >= 8:
        xs.sort()
        ys.sort()
        rx = max(0.08, min(0.20, xs[int(len(xs) * 0.92)]))
        ry = max(0.065, min(0.15, ys[int(len(ys) * 0.92)]))
        return rx, ry
    return default_rx, default_ry


def measure_limb_radius(pts: list[Vector], p0: Vector, p1: Vector, default_r=0.042) -> float:
    axis = p1 - p0
    L = axis.length
    if L < 1e-4:
        return default_r
    u_ax = axis / L
    rs = []
    for p in pts:
        rel = p - p0
        t = rel.dot(u_ax)
        if 0.12 * L <= t <= 0.88 * L:
            perp = rel - u_ax * t
            r = perp.length
            if r < 0.11:
                rs.append(r)
    if len(rs) >= 6:
        rs.sort()
        return max(0.026, min(0.085, rs[int(len(rs) * 0.88)]))
    return default_r


# ---------------------------------------------------------------------------
# CLEAN 3D GARMENT GEOMETRY PRIMITIVES + 2D ANIME FOLD VERTEX SHADING
# ---------------------------------------------------------------------------

def bake_2d_anime_vertex_colors(me, base_rgb: tuple[float, float, float], fwd_v: Vector, ring_fold_fn=None):
    """
    Writes crisp 2D anime shading & structural crease shadows into 'AnimeFold' Vertex Color attribute:
      - Bright clean base color on outer/lit surfaces
      - Subtle cool anime shadow band on downward-facing overhangs, inner fold troughs & seam rims
      - Looks 100% hand-drawn 2D in BOTH Android GLB Viewer AND Blender 4.1!
    """
    if "AnimeFold" in me.color_attributes:
        me.color_attributes.remove(me.color_attributes["AnimeFold"])
    ca = me.color_attributes.new(name="AnimeFold", type="BYTE_COLOR", domain="CORNER")

    # Key 2D anime light direction (upper-front-left)
    up_v = Vector((0.0, 0.0, 1.0))
    left_v = up_v.cross(fwd_v).normalized()
    key_dir = (fwd_v * 0.62 + up_v * 0.66 + left_v * 0.42).normalized()

    # Compute local vertex convexity/crease (concavity inside folds catches crisp dark anime crease shadow!)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    v_shade = []
    for bv in bm.verts:
        n = bv.normal
        # Concavity check: average neighbor offset dot normal (>0 means concave fold trough!)
        concav = 0.0
        if bv.link_edges:
            avg = Vector((0.0, 0.0, 0.0))
            for e in bv.link_edges:
                avg += e.other_vert(bv).co
            avg /= len(bv.link_edges)
            concav = (avg - bv.co).dot(n)

        ndotl = n.dot(key_dir)
        # Hard-ish 2-tone anime shadow quantization with clean transition!
        if ndotl < -0.18:
            sh = 0.72
            cool = 0.70
        elif ndotl < 0.04:
            sh = 0.86
            cool = 0.35
        else:
            sh = 1.00
            cool = 0.0

        # Fold trough darkening (inside ribs, waist overhang, collar crease, knee/ankle folds!)
        if concav > 0.0008:
            sh *= 0.76
            cool = max(cool, 0.75)

        if ring_fold_fn is not None:
            m_extra = ring_fold_fn(bv.co, n)
            sh *= m_extra
            if m_extra < 0.90:
                cool = max(cool, 0.65)

        c = _shade_rgb(base_rgb, sh, cool_shift=cool)
        v_shade.append((c[0], c[1], c[2], 1.0))
    bm.free()

    data = ca.data
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            data[li].color = v_shade[vi]


def add_loft_tube_bmesh(
    bm: bmesh.types.BMesh,
    rings: list[tuple[Vector, Vector, Vector, float, float, float, float]],
    n_seg: int,
    open_front_angle: float = 0.0,
    rib_count: int = 0,
    rib_depth: float = 0.0,
    pleat_count: int = 0,
    pleat_depth: float = 0.0,
    fold_amp: float = 0.0,
    cap_bottom_in: float = 0.0,
    cap_top_in: float = 0.0,
):
    """
    Builds a crisp, quad-clean 3D garment shell lofted through a list of rings:
      each ring = (center, right_axis, fwd_axis, rx, ry, fold_weight, front_split_mult)
    Optionally adds vertical knit ribs, skirt pleats, subtle fold creases, open jacket front & thick inner cuff lips!
    """
    ring_verts = []
    if open_front_angle > 0.01:
        # Open-front jacket spanning from +open_front_angle around the back to (2pi - open_front_angle)
        a0 = math.pi * 0.5 + open_front_angle
        a1 = math.pi * 2.5 - open_front_angle
        angles = [a0 + (i / float(n_seg)) * (a1 - a0) for i in range(n_seg + 1)]
        closed_loop = False
    else:
        angles = [(i / float(n_seg)) * (2.0 * math.pi) for i in range(n_seg)]
        closed_loop = True

    n_rings = len(rings)
    for r_i, (ctr, rax, fax, rx, ry, f_wt, _spl) in enumerate(rings):
        u_r = r_i / max(1.0, float(n_rings - 1))
        row = []
        for a in angles:
            ca, sa = math.cos(a), math.sin(a)
            # Subtle realistic cross-section modulation
            dr = 0.0
            if rib_count > 0 and rib_depth > 0.0:
                dr += rib_depth * math.cos(a * rib_count)
            if pleat_count > 0 and pleat_depth > 0.0:
                dr += pleat_depth * math.sin(a * pleat_count) * (1.0 - 0.65 * u_r)
            if fold_amp > 0.0 and f_wt > 0.0:
                # Diagonal natural cloth tension folds (not noisy blobs)
                dr += fold_amp * f_wt * (
                    0.65 * math.sin(u_r * 14.0 + a * 2.0) +
                    0.35 * math.cos(u_r * 22.0 - a * 3.0)
                )
            p = ctr + rax * ((rx + dr) * ca) + fax * ((ry + dr) * sa)
            row.append(bm.verts.new(p))
        ring_verts.append(row)

    def connect_rows(rA, rB):
        m = len(rA)
        lim = m if closed_loop else (m - 1)
        for j in range(lim):
            jn = (j + 1) % m
            try:
                bm.faces.new((rA[j], rA[jn], rB[jn], rB[j]))
            except ValueError:
                pass

    for r_i in range(n_rings - 1):
        connect_rows(ring_verts[r_i], ring_verts[r_i + 1])

    # Thickened realistic cloth opening rims (so sleeves/hems/cuffs/collars never look paper-thin!)
    if cap_bottom_in > 0.001 and n_rings >= 2:
        ctr, rax, fax, rx, ry, _, _ = rings[0]
        inner_row = []
        # Step inward & slightly up into the garment hollow
        up_step = (rings[1][0] - rings[0][0])
        up_step = up_step.normalized() * min(0.014, up_step.length * 0.5) if up_step.length > 1e-4 else Vector((0, 0, 0.01))
        for a in angles:
            p = ctr + up_step + rax * (max(0.012, rx - cap_bottom_in) * math.cos(a)) + fax * (max(0.012, ry - cap_bottom_in) * math.sin(a))
            inner_row.append(bm.verts.new(p))
        connect_rows(inner_row, ring_verts[0])

    if cap_top_in > 0.001 and n_rings >= 2:
        ctr, rax, fax, rx, ry, _, _ = rings[-1]
        inner_row = []
        dn_step = (rings[-2][0] - rings[-1][0])
        dn_step = dn_step.normalized() * min(0.014, dn_step.length * 0.5) if dn_step.length > 1e-4 else Vector((0, 0, -0.01))
        for a in angles:
            p = ctr + dn_step + rax * (max(0.012, rx - cap_top_in) * math.cos(a)) + fax * (max(0.012, ry - cap_top_in) * math.sin(a))
            inner_row.append(bm.verts.new(p))
        connect_rows(ring_verts[-1], inner_row)

    # If open jacket front, add thick vertical front-edge hem flaps (facing inward slightly)
    if not closed_loop:
        for side_idx in (0, -1):
            edge_in = []
            for r_i, (ctr, rax, fax, rx, ry, _, _) in enumerate(rings):
                v_out = ring_verts[r_i][side_idx].co
                in_dir = (ctr - v_out)
                in_dir.z = 0.0
                in_dir = in_dir.normalized() * 0.014 if in_dir.length > 1e-4 else Vector((0, 0, 0))
                edge_in.append(bm.verts.new(v_out + in_dir))
            for r_i in range(n_rings - 1):
                try:
                    if side_idx == 0:
                        bm.faces.new((edge_in[r_i], ring_verts[r_i][0], ring_verts[r_i + 1][0], edge_in[r_i + 1]))
                    else:
                        bm.faces.new((ring_verts[r_i][-1], edge_in[r_i], edge_in[r_i + 1], ring_verts[r_i + 1][-1]))
                except ValueError:
                    pass


def finalize_garment_part(
    name: str,
    bm: bmesh.types.BMesh,
    arm_obj,
    donor_obj,
    mat: bpy.types.Material,
    base_rgb: tuple[float, float, float],
    fwd_v: Vector,
    ink_mat: bpy.types.Material,
    outline_thick: float = 0.0036,
    add_outline: bool = True,
    add_smooth: bool = True,
    ring_fold_fn=None,
) -> list:
    """Turns a bmesh into a clean skinned object in arm_obj local space + matched #1C153A outline!"""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat)
    me.update()

    bake_2d_anime_vertex_colors(me, base_rgb, fwd_v, ring_fold_fn=ring_fold_fn)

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
    bpy.context.view_layer.update()

    # Transfer exact 53-bone Humanoid UAL skin weights from donor_obj!
    for vg in donor_obj.vertex_groups:
        obj.vertex_groups.new(name=vg.name)

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    dt = obj.modifiers.new(name="TransferSkin", type="DATA_TRANSFER")
    dt.object = donor_obj
    dt.use_vert_data = True
    dt.data_types_verts = {"VGROUP_WEIGHTS"}
    dt.vert_mapping = "POLYINTERP_NEAREST"
    try:
        bpy.ops.object.modifier_apply(modifier=dt.name)
    except Exception:
        obj.modifiers.remove(dt)

    # Normalize & bind Armature with Dual-Quaternion Preserve Volume + Corrective Smooth!
    am = obj.modifiers.new(name="Armature", type="ARMATURE")
    am.object = arm_obj
    am.use_deform_preserve_volume = True
    if add_smooth:
        cs = obj.modifiers.new(name="FoldSmooth", type="CORRECTIVE_SMOOTH")
        cs.factor = 0.30
        cs.iterations = 2
        cs.smooth_type = "LENGTH_WEIGHTED"

    created = [obj]

    if add_outline and outline_thick > 0.0005:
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
            ics.factor = 0.30
            ics.iterations = 2
            ics.smooth_type = "LENGTH_WEIGHTED"
        created.append(ink_obj)

    return created


def build_temporary_skin_donor(arm_obj) -> bpy.types.Object | None:
    """Joins duplicates of all rigged meshes on arm_obj into one clean donor mesh in arm_obj local space for DATA_TRANSFER."""
    arm_inv = arm_obj.matrix_world.inverted()
    sources = [
        o for o in bpy.data.objects
        if o.type == "MESH" and o.data and not o.hide_render
        and len(o.vertex_groups) > 0
        and not o.name.lower().endswith(("_outline", "_ink", "animeink"))
        and ((o.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers))
    ]
    if not sources:
        return None

    dups = []
    for s in sources:
        me = s.data.copy()
        d = bpy.data.objects.new(f"_DonorTmp_{s.name}", me)
        bpy.context.scene.collection.objects.link(d)
        # Bake into arm_obj local space cleanly
        loc_mat = arm_inv @ s.matrix_world
        me.transform(loc_mat)
        me.update()
        d.parent = arm_obj
        d.matrix_parent_inverse = Matrix.Identity(4)
        d.matrix_basis = Matrix.Identity(4)
        for vg in s.vertex_groups:
            d.vertex_groups.new(name=vg.name)
        d.hide_viewport = False
        d.hide_set(False)
        dups.append(d)

    bpy.ops.object.select_all(action="DESELECT")
    active = dups[0]
    for d in dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = active
    if len(dups) > 1:
        bpy.ops.object.join()
    bpy.context.view_layer.update()
    return active


def snap_kei_logo_to_hoodie_back(arm_obj, torso_obj, fwd_v: Vector):
    """Snaps Hero's signature kei_logo patch flush onto the outer back of the newly sculpted hoodie torso!"""
    logos = [
        o for o in bpy.data.objects
        if o.type == "MESH" and o.data and ("kei" in o.name.lower() or "logo" in o.name.lower())
        and ((o.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers))
    ]
    if not logos or torso_obj is None:
        return 0
    bpy.context.view_layer.update()
    arm_inv = arm_obj.matrix_world.inverted()
    back_dir = (-fwd_v).normalized()
    snapped = 0
    for lg in logos:
        me = lg.data
        if me.users > 1:
            lg.data = me.copy()
            me = lg.data
        m_to_arm = arm_inv @ lg.matrix_world
        m_from_arm = m_to_arm.inverted()
        for v in me.vertices:
            p_arm = m_to_arm @ v.co
            # Cast ray from behind the character forward (-back_dir = fwd_v) onto the new hoodie back!
            orig = p_arm + back_dir * 0.35
            hit, hloc, hnorm, _idx = torso_obj.ray_cast(orig, fwd_v, distance=0.70)
            if hit:
                target_arm = hloc + hnorm.normalized() * 0.0045
                v.co = m_from_arm @ target_arm
        me.update()
        snapped += 1
    return snapped


# ---------------------------------------------------------------------------
# MAIN WARDROBE BUILDER FOR ONE CHARACTER
# ---------------------------------------------------------------------------

def rebuild_character_hariso_wardrobe(arm_obj, tag_hint: str = "", is_city_npc: bool = False) -> dict:
    """
    Completely replaces legacy single-sheet plastic clothes on arm_obj with real multi-piece 3D HarisoESP
    anime garments (collars, hoods/lapels/plackets, waist ribs, peeking inner hems, bloused sleeves,
    ribbed/hemmed wrist cuffs, tailored trousers + belts + pockets + ribbed/rolled ankle cuffs or pleated skirts).
    """
    old_pose = arm_obj.data.pose_position
    arm_obj.data.pose_position = "REST"
    bpy.context.view_layer.update()

    old_cloths = [o for o in list(bpy.data.objects) if is_old_cloth_obj(o, arm_obj)]
    palette = harvest_character_palette(arm_obj, old_cloths, tag_hint)
    archetype = classify_outfit_archetype(tag_hint, [o.name for o in old_cloths])

    # Build temporary skin-weight donor & measure exact body cross-sections BEFORE deleting old plastic clothes!
    donor_obj = build_temporary_skin_donor(arm_obj)
    if donor_obj is None:
        arm_obj.data.pose_position = old_pose
        return {"archetype": archetype, "parts": 0, "tris": 0}

    body_only = [
        o for o in bpy.data.objects
        if o.type == "MESH" and o.data and not o.hide_render
        and o not in old_cloths
        and not o.name.startswith("_DonorTmp_")
        and not o.name.lower().endswith(("_outline", "_ink", "animeink"))
        and ((o.parent == arm_obj) or any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers))
    ]
    pts_measure = collect_arm_local_points(arm_obj, body_only if len(body_only) > 0 else [donor_obj])
    pts_all = collect_arm_local_points(arm_obj, [donor_obj])

    right_v, fwd_v, up_v = detect_local_basis(arm_obj)
    left_v = -right_v

    # Extract exact 53-bone Humanoid UAL joint positions in arm_obj local space
    def b_pt(bname, tail=False, fallback=Vector((0, 0, 0.9))):
        b = arm_obj.data.bones.get(bname)
        if not b:
            return fallback.copy()
        return (b.tail_local if tail else b.head_local).copy()

    p_pel = b_pt("pelvis", False, Vector((0, 0, 0.84)))
    p_sp1 = b_pt("spine_01", False, p_pel + Vector((0, 0, 0.09)))
    p_sp2 = b_pt("spine_02", False, p_sp1 + Vector((0, 0, 0.10)))
    p_sp3 = b_pt("spine_03", False, p_sp2 + Vector((0, 0, 0.10)))
    p_neck = b_pt("neck_01", False, p_sp3 + Vector((0, 0, 0.14)))
    p_head = b_pt("Head", False, p_neck + Vector((0, 0, 0.07)))

    p_sh_l, p_el_l, p_wr_l = b_pt("upperarm_l"), b_pt("lowerarm_l"), b_pt("hand_l")
    p_sh_r, p_el_r, p_wr_r = b_pt("upperarm_r"), b_pt("lowerarm_r"), b_pt("hand_r")
    p_hip_l, p_kn_l, p_an_l = b_pt("thigh_l"), b_pt("calf_l"), b_pt("foot_l")
    p_hip_r, p_kn_r, p_an_r = b_pt("thigh_r"), b_pt("calf_r"), b_pt("foot_r")

    cx, cy = p_pel.x, p_pel.y
    z_hip = p_pel.z - 0.04
    z_waist = p_pel.z + 0.03
    z_chest = p_sp3.z
    z_sh = 0.5 * (p_sh_l.z + p_sh_r.z)
    z_neck = p_neck.z

    # Measure true torso & limb radii from the character's actual body mesh
    rx_w, ry_w = measure_torso_ellipse(pts_measure, cx, cy, z_waist, 0.06, right_v, fwd_v, 0.125, 0.090)
    rx_c, ry_c = measure_torso_ellipse(pts_measure, cx, cy, z_chest, 0.07, right_v, fwd_v, 0.145, 0.098)
    rx_h, ry_h = measure_torso_ellipse(pts_measure, cx, cy, z_hip,   0.06, right_v, fwd_v, 0.135, 0.094)
    r_uarm = measure_limb_radius(pts_measure, p_sh_l, p_el_l, 0.040)
    r_larm = measure_limb_radius(pts_measure, p_el_l, p_wr_l, 0.035)
    r_thigh = measure_limb_radius(pts_measure, p_hip_l, p_kn_l, 0.056)
    r_calf = measure_limb_radius(pts_measure, p_kn_l, p_an_l, 0.046)

    # Delete old plastic-sheet cloth meshes & old outlines cleanly (preserving head, hair, face, body, hands, shoes, kei_logo!)
    for oc in old_cloths:
        if oc.name in bpy.data.objects:
            bpy.data.objects.remove(oc, do_unlink=True)

    # Radial resolution (lean & super crisp: 22 for Hero/Outfit Engine, 16 for City NPCs!)
    seg_t = 16 if is_city_npc else 24
    seg_l = 12 if is_city_npc else 16
    ink_t = 0.0040 if is_city_npc else 0.0036
    ink_s = 0.0030 if is_city_npc else 0.0028

    ink_mat = get_anime_ink_material()
    pfx = f"Hariso_{arm_obj.name[:16]}"
    m_top = make_hariso_cloth_material(f"{pfx}_TopMat", palette["top"], is_city_npc)
    m_tcuff = make_hariso_cloth_material(f"{pfx}_TopCuffMat", palette["top_cuff"], is_city_npc)
    m_tacc = make_hariso_cloth_material(f"{pfx}_TopAccMat", palette["top_accent"], is_city_npc)
    m_pants = make_hariso_cloth_material(f"{pfx}_PantsMat", palette["pants"], is_city_npc)
    m_pcuff = make_hariso_cloth_material(f"{pfx}_PantsCuffMat", palette["pants_cuff"], is_city_npc)
    m_inner = make_hariso_cloth_material(f"{pfx}_InnerShirtMat", palette["inner_shirt"], is_city_npc)
    m_belt = make_hariso_cloth_material(f"{pfx}_BeltMat", palette["belt"], is_city_npc)
    m_buckle = make_hariso_cloth_material(f"{pfx}_BuckleMat", palette["buckle"], is_city_npc)
    m_cord = make_hariso_cloth_material(f"{pfx}_CordMat", palette["cord"], is_city_npc)

    all_new = []
    torso_main_obj = None

    is_open_front = archetype in ("jacket", "suit")
    is_short_sleeve = archetype in ("polo",)
    has_rib_waist = archetype in ("hoodie", "sweater", "track", "jacket")
    has_skirt = archetype in ("dress", "blouse_skirt")
    has_jogger_cuff = archetype in ("hoodie", "track")

    # =========================================================================
    # 1. INNER WHITE UNDERSHIRT (Full inner shirt for open jackets/suits OR peeking hem for hoodie/sweater!)
    # =========================================================================
    if is_open_front:
        bm_in = bmesh.new()
        in_rings = [
            (Vector((cx, cy, z_hip - 0.015)),   right_v, fwd_v, rx_h + 0.014, ry_h + 0.014, 0.2, 0.0),
            (Vector((cx, cy, z_waist + 0.02)),  right_v, fwd_v, rx_w + 0.013, ry_w + 0.013, 0.2, 0.0),
            (Vector((cx, cy, z_chest)),         right_v, fwd_v, rx_c + 0.014, ry_c + 0.014, 0.1, 0.0),
            (Vector((cx, cy, z_sh + 0.025)),    right_v, fwd_v, rx_c + 0.008, ry_c + 0.008, 0.0, 0.0),
            (Vector((cx, cy, z_neck - 0.01)),   right_v, fwd_v, 0.068,        0.064,        0.0, 0.0),
        ]
        add_loft_tube_bmesh(bm_in, in_rings, seg_t, cap_bottom_in=0.010, cap_top_in=0.008)
        all_new.extend(finalize_garment_part(f"{pfx}_InnerShirt", bm_in, arm_obj, donor_obj, m_inner, palette["inner_shirt"], fwd_v, ink_mat, ink_s))
    elif has_rib_waist:
        # Classic HarisoESP layered white undershirt hem peeking cleanly beneath waist rib!
        bm_uh = bmesh.new()
        z_u0 = z_hip - 0.022
        z_u1 = z_hip + 0.036
        uh_rings = [
            (Vector((cx, cy, z_u0)), right_v, fwd_v, rx_h + 0.024, ry_h + 0.022, 0.2, 0.0),
            (Vector((cx, cy, 0.5 * (z_u0 + z_u1))), right_v, fwd_v, rx_h + 0.020, ry_h + 0.019, 0.1, 0.0),
            (Vector((cx, cy, z_u1)), right_v, fwd_v, rx_h + 0.015, ry_h + 0.014, 0.0, 0.0),
        ]
        add_loft_tube_bmesh(bm_uh, uh_rings, seg_t, fold_amp=0.0022, cap_bottom_in=0.012)
        all_new.extend(finalize_garment_part(f"{pfx}_InnerHem", bm_uh, arm_obj, donor_obj, m_inner, palette["inner_shirt"], fwd_v, ink_mat, ink_s))

    # =========================================================================
    # 2. SEPARATE 3D RIBBED WAISTBAND HEM (for Hoodie / Sweater / Bomber / Track)
    # =========================================================================
    z_torso_bot = z_hip + 0.048 if has_rib_waist else (z_hip - 0.018 if not has_skirt else z_waist + 0.01)
    if has_rib_waist:
        bm_wb = bmesh.new()
        z_wb0 = z_hip + 0.002
        z_wb1 = z_torso_bot + 0.006
        wb_rings = [
            (Vector((cx, cy, z_wb0)), right_v, fwd_v, rx_h + 0.022, ry_h + 0.021, 0.0, 0.0),
            (Vector((cx, cy, 0.5 * (z_wb0 + z_wb1))), right_v, fwd_v, rx_h + 0.024, ry_h + 0.022, 0.0, 0.0),
            (Vector((cx, cy, z_wb1)), right_v, fwd_v, rx_h + 0.023, ry_h + 0.021, 0.0, 0.0),
        ]
        add_loft_tube_bmesh(
            bm_wb, wb_rings, seg_t,
            open_front_angle=(0.24 if is_open_front else 0.0),
            rib_count=(18 if not is_city_npc else 12),
            rib_depth=0.0026,
            cap_bottom_in=0.012,
        )
        all_new.extend(finalize_garment_part(f"{pfx}_WaistRib", bm_wb, arm_obj, donor_obj, m_tcuff, palette["top_cuff"], fwd_v, ink_mat, ink_s))

    # =========================================================================
    # 3. SCULPTED RELAXED TORSO (Bloused above waist rib, drop-shoulder silhouette, real fold creases)
    # =========================================================================
    bm_top = bmesh.new()
    rel_x = 0.028 if archetype in ("hoodie", "jacket", "suit", "sweater") else 0.020
    rel_y = 0.026 if archetype in ("hoodie", "jacket", "suit", "sweater") else 0.018
    blouse_extra = 0.012 if has_rib_waist else 0.004

    z_t0 = z_torso_bot
    z_t5 = z_neck - 0.018
    t_rings = [
        (Vector((cx, cy, z_t0)),                       right_v, fwd_v, rx_h + rel_x + 0.002,        ry_h + rel_y + 0.002,        0.55, 0.0),
        (Vector((cx, cy, z_t0 + 0.042)),               right_v, fwd_v, rx_w + rel_x + blouse_extra, ry_w + rel_y + blouse_extra, 1.00, 0.0),
        (Vector((cx, cy, 0.5 * (z_t0 + z_chest))),     right_v, fwd_v, rx_w + rel_x + 0.007,        ry_w + rel_y + 0.006,        0.75, 0.0),
        (Vector((cx, cy, z_chest)),                    right_v, fwd_v, rx_c + rel_x + 0.006,        ry_c + rel_y + 0.005,        0.50, 0.0),
        (Vector((cx, cy, z_sh + 0.026)),               right_v, fwd_v, rx_c + rel_x + 0.008,        ry_c + rel_y * 0.85,         0.30, 0.0),
        (Vector((cx, cy, z_t5)),                       right_v, fwd_v, 0.082,                       0.076,                       0.00, 0.0),
    ]
    add_loft_tube_bmesh(
        bm_top, t_rings, seg_t,
        open_front_angle=(0.24 if is_open_front else 0.0),
        fold_amp=0.0038,
        cap_bottom_in=0.015,
        cap_top_in=0.012,
    )
    torso_created = finalize_garment_part(f"{pfx}_Torso", bm_top, arm_obj, donor_obj, m_top, palette["top"], fwd_v, ink_mat, ink_t)
    torso_main_obj = torso_created[0]
    all_new.extend(torso_created)

    # =========================================================================
    # 4. REAL 3D COLLAR, HOOD, LAPELS, PLACKET & POCKETS (ARCHETYPE-SPECIFIC!)
    # =========================================================================
    if archetype == "hoodie":
        # A) Thick layered 3D hoodie cowl collar around neck
        bm_col = bmesh.new()
        col_rings = [
            (Vector((cx, cy, z_neck - 0.026)), right_v, fwd_v, 0.094, 0.090, 0.2, 0.0),
            (Vector((cx, cy, z_neck + 0.004)), right_v, fwd_v, 0.100, 0.098, 0.3, 0.0),
            (Vector((cx, cy, z_neck + 0.028)), right_v, fwd_v, 0.088, 0.086, 0.1, 0.0),
        ]
        add_loft_tube_bmesh(bm_col, col_rings, seg_t, fold_amp=0.0025, cap_top_in=0.016)
        all_new.extend(finalize_garment_part(f"{pfx}_HoodCollar", bm_col, arm_obj, donor_obj, m_tacc, palette["top_accent"], fwd_v, ink_mat, ink_s))

        # B) Sculpted double-folded 3D resting hood on the upper back (above kei_logo!)
        bm_hd = bmesh.new()
        back_v = -fwd_v
        hd_c = Vector((cx, cy, z_neck - 0.028)) + back_v * (ry_c + 0.036)
        hd_rings = [
            (hd_c + Vector((0, 0, -0.052)) + back_v * 0.018, right_v, back_v, 0.105, 0.044, 0.3, 0.0),
            (hd_c + Vector((0, 0, -0.012)) + back_v * 0.036, right_v, back_v, 0.128, 0.062, 0.7, 0.0),
            (hd_c + Vector((0, 0, +0.032)) + back_v * 0.020, right_v, back_v, 0.114, 0.052, 0.4, 0.0),
            (hd_c + Vector((0, 0, +0.052)) - back_v * 0.012, right_v, back_v, 0.082, 0.036, 0.1, 0.0),
        ]
        add_loft_tube_bmesh(bm_hd, hd_rings, seg_l, fold_amp=0.0045, cap_bottom_in=0.018, cap_top_in=0.014)
        all_new.extend(finalize_garment_part(f"{pfx}_HoodRest", bm_hd, arm_obj, donor_obj, m_top, palette["top"], fwd_v, ink_mat, ink_s))

        # C) Thick 3D Kangaroo Pocket on front belly with slanted side openings!
        bm_pk = bmesh.new()
        z_p0 = z_torso_bot + 0.006
        z_p1 = z_torso_bot + 0.122
        pk_w_bot, pk_w_top = rx_w * 0.86, rx_w * 0.56
        pk_depth = ry_w + rel_y + 0.016
        # Curved front pocket panel wrapping cleanly over belly
        rows_pk = []
        for ri, (zp, hw, d_add) in enumerate(((z_p0, pk_w_bot, 0.002), (0.5 * (z_p0 + z_p1), 0.74 * rx_w, 0.009), (z_p1, pk_w_top, 0.004))):
            r_out = []
            r_in = []
            for k in range(7):
                u = -1.0 + 2.0 * (k / 6.0)
                ang = u * 0.72
                px = hw * u
                py = pk_depth * math.cos(ang) + d_add
                p_o = Vector((cx, cy, zp)) + right_v * px + fwd_v * py
                p_i = Vector((cx, cy, zp)) + right_v * (px * 0.94) + fwd_v * (py - 0.014)
                r_out.append(bm_pk.verts.new(p_o))
                r_in.append(bm_pk.verts.new(p_i))
            rows_pk.append((r_out, r_in))
        for ri in range(2):
            ro0, ri0 = rows_pk[ri]
            ro1, ri1 = rows_pk[ri + 1]
            for k in range(6):
                bm_pk.faces.new((ro0[k], ro0[k + 1], ro1[k + 1], ro1[k]))
                bm_pk.faces.new((ri0[k + 1], ri0[k], ri1[k], ri1[k + 1]))
            # Side entry rims
            bm_pk.faces.new((ri0[0], ro0[0], ro1[0], ri1[0]))
            bm_pk.faces.new((ro0[-1], ri0[-1], ri1[-1], ro1[-1]))
        # Top & bottom pocket seams
        for k in range(6):
            bm_pk.faces.new((rows_pk[-1][0][k], rows_pk[-1][0][k + 1], rows_pk[-1][1][k + 1], rows_pk[-1][1][k]))
            bm_pk.faces.new((rows_pk[0][1][k], rows_pk[0][1][k + 1], rows_pk[0][0][k + 1], rows_pk[0][0][k]))
        all_new.extend(finalize_garment_part(f"{pfx}_KangarooPocket", bm_pk, arm_obj, donor_obj, m_tacc, palette["top_accent"], fwd_v, ink_mat, ink_s * 0.9, add_smooth=False))

        # D) Pair of 3D Hoodie Drawstrings with contrast aglet tips!
        bm_cd = bmesh.new()
        for side_s in (-1.0, 1.0):
            base_c = Vector((cx, cy, z_neck - 0.020)) + right_v * (0.032 * side_s) + fwd_v * (ry_c + rel_y + 0.010)
            cd_rings = []
            for k in range(5):
                u = k / 4.0
                pt = base_c + Vector((0, 0, -0.145 * u)) + right_v * (0.008 * side_s * math.sin(u * 2.2)) + fwd_v * (0.007 * math.sin(u * math.pi))
                cd_rings.append((pt, right_v, fwd_v, 0.0055, 0.0045, 0.0, 0.0))
            add_loft_tube_bmesh(bm_cd, cd_rings, 8, cap_bottom_in=0.003)
        all_new.extend(finalize_garment_part(f"{pfx}_Drawstrings", bm_cd, arm_obj, donor_obj, m_cord, palette["cord"], fwd_v, ink_mat, 0.0020, add_smooth=False))

    elif archetype in ("polo", "oxford", "blouse_skirt"):
        # Authentic 3D Folded Turn-Down Shirt/Polo Collar with Front V-Notch!
        bm_col = bmesh.new()
        # Inner neck stand + outer folded flaps flaring smoothly onto shoulders
        col_rings = [
            (Vector((cx, cy, z_neck + 0.022)), right_v, fwd_v, 0.072, 0.068, 0.0, 0.0),  # inner crease top
            (Vector((cx, cy, z_neck + 0.024)), right_v, fwd_v, 0.088, 0.084, 0.0, 0.0),  # fold ridge
            (Vector((cx, cy, z_neck - 0.020)), right_v, fwd_v, 0.118, 0.106, 0.2, 0.0),  # outer pointed collar edge!
        ]
        add_loft_tube_bmesh(bm_col, col_rings, seg_t, open_front_angle=0.22, cap_bottom_in=0.008)
        all_new.extend(finalize_garment_part(f"{pfx}_FoldCollar", bm_col, arm_obj, donor_obj, m_tacc, palette["top_accent"], fwd_v, ink_mat, ink_s, add_smooth=False))

        # Raised 3D Front Button Placket + 3 Buttons!
        bm_pl = bmesh.new()
        z_pl0 = (z_chest - 0.04) if archetype == "polo" else (z_torso_bot + 0.02)
        z_pl1 = z_neck - 0.015
        n_b = 3 if archetype == "polo" else 4
        bmesh.ops.create_cube(
            bm_pl, size=1.0,
            matrix=Matrix.Translation(Vector((cx, cy, 0.5 * (z_pl0 + z_pl1))) + fwd_v * (ry_c + rel_y + 0.008))
            @ Matrix.Diagonal((0.028 if abs(right_v.x) > 0.5 else 0.012, 0.012 if abs(right_v.x) > 0.5 else 0.028, max(0.08, z_pl1 - z_pl0), 1.0))
        )
        all_new.extend(finalize_garment_part(f"{pfx}_Placket", bm_pl, arm_obj, donor_obj, m_tcuff, palette["top_cuff"], fwd_v, ink_mat, 0.0020, add_smooth=False))

        bm_bt = bmesh.new()
        for bi in range(n_b):
            zb = z_pl1 - 0.028 - bi * ((z_pl1 - z_pl0 - 0.045) / max(1, n_b - 1))
            bc = Vector((cx, cy, zb)) + fwd_v * (ry_c + rel_y + 0.016)
            bmesh.ops.create_uvsphere(bm_bt, u_segments=8, v_segments=6, radius=0.0075, matrix=Matrix.Translation(bc))
        all_new.extend(finalize_garment_part(f"{pfx}_Buttons", bm_bt, arm_obj, donor_obj, m_cord, palette["cord"], fwd_v, ink_mat, 0.0018, add_smooth=False))

    elif archetype in ("jacket", "suit"):
        # Thick 3D Stand Collar + Folded Open Jacket Lapels!
        bm_lap = bmesh.new()
        lap_rings = [
            (Vector((cx, cy, z_neck + 0.026)), right_v, fwd_v, 0.078, 0.076, 0.0, 0.0),
            (Vector((cx, cy, z_neck + 0.028)), right_v, fwd_v, 0.098, 0.096, 0.0, 0.0),
            (Vector((cx, cy, z_neck - 0.026)), right_v, fwd_v, 0.126, 0.118, 0.2, 0.0),
        ]
        add_loft_tube_bmesh(bm_lap, lap_rings, seg_t, open_front_angle=0.30, cap_bottom_in=0.009)
        all_new.extend(finalize_garment_part(f"{pfx}_JacketCollar", bm_lap, arm_obj, donor_obj, m_tacc, palette["top_accent"], fwd_v, ink_mat, ink_s, add_smooth=False))

        # Two 3D Side Pocket Flaps on Jacket Front
        bm_pf = bmesh.new()
        for side_s in (-1.0, 1.0):
            pc = Vector((cx, cy, z_torso_bot + 0.068)) + right_v * (rx_w * 0.65 * side_s) + fwd_v * (ry_w + rel_y + 0.012)
            bmesh.ops.create_cube(
                bm_pf, size=1.0,
                matrix=Matrix.Translation(pc) @ Matrix.Diagonal((0.068, 0.018, 0.024, 1.0))
            )
        all_new.extend(finalize_garment_part(f"{pfx}_PocketFlaps", bm_pf, arm_obj, donor_obj, m_tcuff, palette["top_cuff"], fwd_v, ink_mat, 0.0022, add_smooth=False))

        # Tie for Suit!
        if archetype == "suit":
            bm_tie = bmesh.new()
            m_tie = make_hariso_cloth_material(f"{pfx}_TieMat", palette["tie"], is_city_npc)
            tie_pts = [
                (Vector((cx, cy, z_neck - 0.015)) + fwd_v * (ry_c + 0.022), 0.018),
                (Vector((cx, cy, z_chest - 0.02)) + fwd_v * (ry_c + 0.022), 0.022),
                (Vector((cx, cy, z_waist + 0.04)) + fwd_v * (ry_w + 0.022), 0.028),
                (Vector((cx, cy, z_waist + 0.005)) + fwd_v * (ry_w + 0.020), 0.006),
            ]
            t_r = [(pt, right_v, fwd_v, hw, 0.007, 0.0, 0.0) for pt, hw in tie_pts]
            add_loft_tube_bmesh(bm_tie, t_r, 8)
            all_new.extend(finalize_garment_part(f"{pfx}_Tie", bm_tie, arm_obj, donor_obj, m_tie, palette["tie"], fwd_v, ink_mat, 0.0020, add_smooth=False))

    else:
        # Sweater / Track / Dress -> Chunky 3D Ribbed Crewneck or Stand Collar!
        bm_cr = bmesh.new()
        cr_h = 0.042 if archetype == "track" else 0.030
        cr_rings = [
            (Vector((cx, cy, z_neck - 0.020)),        right_v, fwd_v, 0.088, 0.082, 0.0, 0.0),
            (Vector((cx, cy, z_neck - 0.020 + cr_h)), right_v, fwd_v, 0.084, 0.078, 0.0, 0.0),
        ]
        add_loft_tube_bmesh(bm_cr, cr_rings, seg_t, rib_count=16, rib_depth=0.0024, cap_top_in=0.012)
        all_new.extend(finalize_garment_part(f"{pfx}_RibCollar", bm_cr, arm_obj, donor_obj, m_tcuff, palette["top_cuff"], fwd_v, ink_mat, ink_s, add_smooth=False))

    # =========================================================================
    # 5. REAL 3D RELAXED SLEEVES + CHUNKY RIBBED WRIST CUFFS (or OPEN HEMMED SHORT SLEEVES)
    # =========================================================================
    for s_tag, p_sh, p_el, p_wr in (("L", p_sh_l, p_el_l, p_wr_l), ("R", p_sh_r, p_el_r, p_wr_r)):
        v_ua = p_el - p_sh
        v_la = p_wr - p_el
        if v_ua.length < 1e-4 or v_la.length < 1e-4:
            continue

        def arm_axes(seg_vec):
            ax = seg_vec.normalized()
            f_orth = (fwd_v - ax * fwd_v.dot(ax))
            f_orth = f_orth.normalized() if f_orth.length > 1e-4 else Vector((0, -1, 0))
            r_orth = ax.cross(f_orth).normalized()
            return r_orth, f_orth

        r_u, f_u = arm_axes(v_ua)
        r_l, f_l = arm_axes(v_la)

        if is_short_sleeve:
            # Relaxed Short Sleeve ending cleanly above elbow + Separate 3D Hemmed Cuff Ring + Hollow Opening!
            p_end = p_sh.lerp(p_el, 0.84)
            p_cuff0 = p_sh.lerp(p_el, 0.72)
            bm_sl = bmesh.new()
            sl_rings = [
                (p_sh - v_ua.normalized() * 0.020, r_u, f_u, r_uarm + 0.028, r_uarm + 0.026, 0.2, 0.0),
                (p_sh.lerp(p_el, 0.35),            r_u, f_u, r_uarm + 0.024, r_uarm + 0.023, 0.6, 0.0),
                (p_cuff0,                          r_u, f_u, r_uarm + 0.025, r_uarm + 0.024, 0.4, 0.0),
            ]
            add_loft_tube_bmesh(bm_sl, sl_rings, seg_l, fold_amp=0.0026)
            all_new.extend(finalize_garment_part(f"{pfx}_ShortSleeve_{s_tag}", bm_sl, arm_obj, donor_obj, m_top, palette["top"], fwd_v, ink_mat, ink_t))

            # Separate Thickened Short-Sleeve Cuff Band with Hollow Inner Rim!
            bm_sc = bmesh.new()
            sc_rings = [
                (p_cuff0 - v_ua.normalized() * 0.003, r_u, f_u, r_uarm + 0.027, r_uarm + 0.026, 0.0, 0.0),
                (p_end,                               r_u, f_u, r_uarm + 0.027, r_uarm + 0.026, 0.0, 0.0),
            ]
            add_loft_tube_bmesh(bm_sc, sc_rings, seg_l, cap_top_in=0.014)
            all_new.extend(finalize_garment_part(f"{pfx}_SleeveHem_{s_tag}", bm_sc, arm_obj, donor_obj, m_tacc, palette["top_accent"], fwd_v, ink_mat, ink_s))
        else:
            # Relaxed Long Sleeve with Elbow Creases & Wrist Blousing Overhang!
            p_cuff_top = p_el.lerp(p_wr, 0.80)
            p_cuff_bot = p_el.lerp(p_wr, 0.99)
            bm_sl = bmesh.new()
            sl_rings = [
                (p_sh - v_ua.normalized() * 0.022, r_u, f_u, r_uarm + 0.028, r_uarm + 0.026, 0.25, 0.0),
                (p_sh.lerp(p_el, 0.45),            r_u, f_u, r_uarm + 0.023, r_uarm + 0.022, 0.65, 0.0),
                (p_el,                             r_u, f_u, r_uarm + 0.022, r_uarm + 0.021, 1.00, 0.0),  # elbow crease!
                (p_el.lerp(p_wr, 0.42),            r_l, f_l, r_larm + 0.022, r_larm + 0.021, 0.65, 0.0),
                (p_el.lerp(p_wr, 0.72),            r_l, f_l, r_larm + 0.026, r_larm + 0.025, 1.00, 0.0),  # bloused sleeve puff above cuff!
                (p_cuff_top,                       r_l, f_l, r_larm + 0.017, r_larm + 0.016, 0.30, 0.0),  # tucked into cuff!
            ]
            add_loft_tube_bmesh(bm_sl, sl_rings, seg_l, fold_amp=0.0032, cap_top_in=0.010)
            all_new.extend(finalize_garment_part(f"{pfx}_Sleeve_{s_tag}", bm_sl, arm_obj, donor_obj, m_top, palette["top"], fwd_v, ink_mat, ink_t))

            # Separate 3D Chunky Ribbed Wrist Cuff with Hollow Wrist Lip!
            bm_wc = bmesh.new()
            wc_rings = [
                (p_cuff_top - v_la.normalized() * 0.005, r_l, f_l, r_larm + 0.016, r_larm + 0.015, 0.0, 0.0),
                (p_cuff_top.lerp(p_cuff_bot, 0.5),       r_l, f_l, r_larm + 0.015, r_larm + 0.014, 0.0, 0.0),
                (p_cuff_bot,                             r_l, f_l, r_larm + 0.013, r_larm + 0.013, 0.0, 0.0),
            ]
            add_loft_tube_bmesh(
                bm_wc, wc_rings, seg_l,
                rib_count=(12 if not is_city_npc else 8),
                rib_depth=0.0018,
                cap_top_in=0.009,
            )
            all_new.extend(finalize_garment_part(f"{pfx}_WristCuff_{s_tag}", bm_wc, arm_obj, donor_obj, m_tcuff, palette["top_cuff"], fwd_v, ink_mat, ink_s))

    # =========================================================================
    # 6. REAL 3D PLEATED SKIRT OR TAILORED TROUSERS + WAISTBAND/BELT + ANKLE CUFFS
    # =========================================================================
    if has_skirt:
        # 3D Waist Belt + Gold Buckle
        bm_blt = bmesh.new()
        blt_rings = [
            (Vector((cx, cy, z_waist - 0.008)), right_v, fwd_v, rx_w + 0.025, ry_w + 0.023, 0.0, 0.0),
            (Vector((cx, cy, z_waist + 0.024)), right_v, fwd_v, rx_w + 0.025, ry_w + 0.023, 0.0, 0.0),
        ]
        add_loft_tube_bmesh(bm_blt, blt_rings, seg_t)
        all_new.extend(finalize_garment_part(f"{pfx}_WaistBelt", bm_blt, arm_obj, donor_obj, m_belt, palette["belt"], fwd_v, ink_mat, ink_s, add_smooth=False))

        bm_bk = bmesh.new()
        bmesh.ops.create_cube(
            bm_bk, size=1.0,
            matrix=Matrix.Translation(Vector((cx, cy, z_waist + 0.008)) + fwd_v * (ry_w + 0.028)) @ Matrix.Diagonal((0.036, 0.014, 0.030, 1.0))
        )
        all_new.extend(finalize_garment_part(f"{pfx}_BeltBuckle", bm_bk, arm_obj, donor_obj, m_buckle, palette["buckle"], fwd_v, ink_mat, 0.0020, add_smooth=False))

        # Flared 12-Pleat 3D Anime Skirt with Thick Hem!
        z_sk_top = z_waist + 0.002
        z_sk_bot = 0.5 * (p_kn_l.z + p_kn_r.z) + 0.03
        bm_sk = bmesh.new()
        sk_rings = [
            (Vector((cx, cy, z_sk_bot)),                      right_v, fwd_v, rx_h + 0.095, ry_h + 0.088, 0.0, 0.0),
            (Vector((cx, cy, z_sk_bot + 0.35 * (z_sk_top - z_sk_bot))), right_v, fwd_v, rx_h + 0.068, ry_h + 0.062, 0.0, 0.0),
            (Vector((cx, cy, z_sk_bot + 0.72 * (z_sk_top - z_sk_bot))), right_v, fwd_v, rx_h + 0.038, ry_h + 0.035, 0.0, 0.0),
            (Vector((cx, cy, z_sk_top)),                      right_v, fwd_v, rx_w + 0.020, ry_w + 0.019, 0.0, 0.0),
        ]
        add_loft_tube_bmesh(
            bm_sk, sk_rings, max(seg_t, 24 if not is_city_npc else 18),
            pleat_count=12, pleat_depth=0.0095, cap_bottom_in=0.024,
        )
        all_new.extend(finalize_garment_part(f"{pfx}_PleatedSkirt", bm_sk, arm_obj, donor_obj, m_pants, palette["pants"], fwd_v, ink_mat, ink_t))
    else:
        # A) Separate 3D Pant Waistband (+ Belt & Buckle for Chinos/Jeans/Suits/Polos!)
        bm_pwb = bmesh.new()
        pwb_rings = [
            (Vector((cx, cy, z_hip + 0.015)), right_v, fwd_v, rx_h + 0.017, ry_h + 0.016, 0.0, 0.0),
            (Vector((cx, cy, z_hip + 0.056)), right_v, fwd_v, rx_w + 0.017, ry_w + 0.016, 0.0, 0.0),
        ]
        add_loft_tube_bmesh(bm_pwb, pwb_rings, seg_t)
        all_new.extend(finalize_garment_part(
            f"{pfx}_PantWaist", bm_pwb, arm_obj, donor_obj,
            m_belt if not has_jogger_cuff else m_pcuff,
            palette["belt"] if not has_jogger_cuff else palette["pants_cuff"],
            fwd_v, ink_mat, ink_s, add_smooth=False,
        ))

        if not has_jogger_cuff:
            bm_bk = bmesh.new()
            bmesh.ops.create_cube(
                bm_bk, size=1.0,
                matrix=Matrix.Translation(Vector((cx, cy, z_hip + 0.036)) + fwd_v * (ry_h + 0.022)) @ Matrix.Diagonal((0.034, 0.014, 0.028, 1.0))
            )
            all_new.extend(finalize_garment_part(f"{pfx}_PantBuckle", bm_bk, arm_obj, donor_obj, m_buckle, palette["buckle"], fwd_v, ink_mat, 0.0020, add_smooth=False))

        # B) Structured Pelvis/Hips Short Block (seamless trouser top with fly & pocket crease)
        bm_pel = bmesh.new()
        z_crotch = min(p_hip_l.z, p_hip_r.z) - 0.078
        pel_rings = [
            (Vector((cx, cy, z_crotch)),       right_v, fwd_v, rx_h + 0.018, ry_h + 0.018, 0.8, 0.0),
            (Vector((cx, cy, z_hip - 0.025)),  right_v, fwd_v, rx_h + 0.019, ry_h + 0.018, 0.5, 0.0),
            (Vector((cx, cy, z_hip + 0.024)),  right_v, fwd_v, rx_h + 0.017, ry_h + 0.016, 0.2, 0.0),
        ]
        add_loft_tube_bmesh(bm_pel, pel_rings, seg_t, fold_amp=0.0028)
        all_new.extend(finalize_garment_part(f"{pfx}_PantsPelvis", bm_pel, arm_obj, donor_obj, m_pants, palette["pants"], fwd_v, ink_mat, ink_t))

        # C) Tailored Anime Trouser Legs (wider relaxed drape, knee bend folds, ankle stacking puff)
        #    + Separate 3D Ribbed Jogger Ankle Cuffs OR Folded/Rolled Chino/Denim Ankle Cuffs!
        for s_tag, p_hip, p_kn, p_an in (("L", p_hip_l, p_kn_l, p_an_l), ("R", p_hip_r, p_kn_r, p_an_r)):
            v_th = p_kn - p_hip
            v_cf = p_an - p_kn
            if v_th.length < 1e-4 or v_cf.length < 1e-4:
                continue

            def leg_axes(sv):
                ax = sv.normalized()
                f_o = (fwd_v - ax * fwd_v.dot(ax))
                f_o = f_o.normalized() if f_o.length > 1e-4 else fwd_v
                r_o = ax.cross(f_o).normalized()
                return r_o, f_o

            r_t, f_t = leg_axes(v_th)
            r_c, f_c = leg_axes(v_cf)

            p_cuff_top = p_kn.lerp(p_an, 0.84)
            p_cuff_bot = p_kn.lerp(p_an, 1.00) + Vector((0, 0, 0.012))  # sits cleanly right on top of shoe collar!

            bm_leg = bmesh.new()
            leg_rings = [
                (p_hip + Vector((0, 0, 0.025)), r_t, f_t, r_thigh + 0.024, r_thigh + 0.024, 0.35, 0.0),
                (p_hip.lerp(p_kn, 0.45),        r_t, f_t, r_thigh + 0.022, r_thigh + 0.022, 0.65, 0.0),
                (p_kn,                          r_t, f_t, r_thigh + 0.019, r_thigh + 0.020, 1.00, 0.0),  # knee bend crease!
                (p_kn.lerp(p_an, 0.42),         r_c, f_c, r_calf + 0.020,  r_calf + 0.021,  0.65, 0.0),
                (p_kn.lerp(p_an, 0.76),         r_c, f_c, r_calf + 0.024,  r_calf + 0.025,  1.00, 0.0),  # ankle cloth stacking puff!
                (p_cuff_top,                    r_c, f_c, r_calf + (0.014 if has_jogger_cuff else 0.021), r_calf + (0.014 if has_jogger_cuff else 0.021), 0.30, 0.0),
            ]
            add_loft_tube_bmesh(bm_leg, leg_rings, seg_l, fold_amp=0.0036, cap_top_in=0.010)
            all_new.extend(finalize_garment_part(f"{pfx}_PantLeg_{s_tag}", bm_leg, arm_obj, donor_obj, m_pants, palette["pants"], fwd_v, ink_mat, ink_t))

            # Separate 3D Ankle Cuff (Ribbed Jogger Cuff OR Crisp Rolled/Folded Trouser Cuff!)
            bm_ac = bmesh.new()
            if has_jogger_cuff:
                ac_rings = [
                    (p_cuff_top - v_cf.normalized() * 0.004, r_c, f_c, r_calf + 0.015, r_calf + 0.015, 0.0, 0.0),
                    (p_cuff_top.lerp(p_cuff_bot, 0.5),       r_c, f_c, r_calf + 0.013, r_calf + 0.013, 0.0, 0.0),
                    (p_cuff_bot,                             r_c, f_c, r_calf + 0.011, r_calf + 0.011, 0.0, 0.0),
                ]
                add_loft_tube_bmesh(
                    bm_ac, ac_rings, seg_l,
                    rib_count=(12 if not is_city_npc else 8), rib_depth=0.0018, cap_top_in=0.008,
                )
            else:
                # Turned-up rolled chino/denim/trouser cuff (slightly wider crisp lip + hollow inner rim!)
                ac_rings = [
                    (p_cuff_top - v_cf.normalized() * 0.004, r_c, f_c, r_calf + 0.024, r_calf + 0.024, 0.0, 0.0),
                    (p_cuff_top.lerp(p_cuff_bot, 0.5),       r_c, f_c, r_calf + 0.026, r_calf + 0.026, 0.0, 0.0),
                    (p_cuff_bot,                             r_c, f_c, r_calf + 0.024, r_calf + 0.024, 0.0, 0.0),
                ]
                add_loft_tube_bmesh(bm_ac, ac_rings, seg_l, cap_bottom_in=0.006, cap_top_in=0.014)
            all_new.extend(finalize_garment_part(f"{pfx}_AnkleCuff_{s_tag}", bm_ac, arm_obj, donor_obj, m_pcuff, palette["pants_cuff"], fwd_v, ink_mat, ink_s))

    # Snap Hero's kei_logo flush onto the new hoodie back!
    logos_snapped = snap_kei_logo_to_hoodie_back(arm_obj, torso_main_obj, fwd_v)

    # Clean up temporary skin donor
    if donor_obj.name in bpy.data.objects:
        bpy.data.objects.remove(donor_obj, do_unlink=True)

    arm_obj.data.pose_position = old_pose
    bpy.context.view_layer.update()

    total_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in all_new if o.type == "MESH")
    return {
        "archetype": archetype,
        "parts": len(all_new),
        "tris": total_tris,
        "logos_snapped": logos_snapped,
        "top_rgb": tuple(round(x, 2) for x in palette["top"]),
        "pants_rgb": tuple(round(x, 2) for x in palette["pants"]),
    }
