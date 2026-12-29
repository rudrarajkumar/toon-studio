"""Pure-bmesh cached 'In Your Shoes' character rig: exact compact V-tuft Hero hair, 10 fitted crowd hairstyles, authentic comic faces, deep-green hoodie & <1s 42-fan instancing."""

from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

from .toon_materials import (
    create_floating_level,
    make_emission_mat,
    make_logo_decal_mat,
    make_outline_mat,
    make_toon_mat,
)

EXPRESSION_STATES = ("neutral", "happy", "cheer", "awkward", "panic", "shock", "confident")

CROWD_HAIR_STYLES = (
    "short_crop",
    "side_part_bob",
    "elder_tufts",
    "long_bob",
    "twin_buns",
    "high_ponytail",
    "curly_cap",
    "wavy_curtains",
    "buzz_cut",
    "top_bun",
)
HAIR_STYLES = ("hero_signature",) + CROWD_HAIR_STYLES

_HAIR_ALIASES = {
    "spiky_tuft": "hero_signature",
    "messy_sweep": "short_crop",
    "bowl_bob": "long_bob",
    "side_part": "side_part_bob",
    "curly_puffs": "curly_cap",
    "curly_afro": "curly_cap",
    "buzz_fade": "buzz_cut",
    "long_wavy": "long_bob",
    "pompadour": "short_crop",
    "top_knot": "top_bun",
    "wavy_part": "wavy_curtains",
    "fluffy_crop": "curly_cap",
    "fringe": "side_part_bob",
}

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_LOGO_CANDIDATES = (
    _REPO_ROOT / "trailer30" / "assets" / "kei_logo.png",
    _REPO_ROOT / "kei_logo.png",
)

_TORSO_PROFILE = (
    (0.000, 0.144, 0.090),
    (0.038, 0.156, 0.098),
    (0.115, 0.154, 0.095),
    (0.215, 0.148, 0.091),
    (0.310, 0.140, 0.085),
    (0.365, 0.114, 0.072),
    (0.392, 0.076, 0.062),
)

_HEAD_RX, _HEAD_RY, _HEAD_RZ, _HEAD_ZC = 0.196, 0.184, 0.204, 0.200


def resolve_default_logo_path() -> Path | None:
    for p in _DEFAULT_LOGO_CANDIDATES:
        if p.is_file():
            return p
    return None


def _eval_torso_radii(z_norm: float) -> tuple[float, float]:
    if z_norm <= _TORSO_PROFILE[0][0]:
        return _TORSO_PROFILE[0][1], _TORSO_PROFILE[0][2]
    for i in range(len(_TORSO_PROFILE) - 1):
        z0, rx0, ry0 = _TORSO_PROFILE[i]
        z1, rx1, ry1 = _TORSO_PROFILE[i + 1]
        if z0 <= z_norm <= z1:
            t = (z_norm - z0) / max(z1 - z0, 1e-6)
            return rx0 + (rx1 - rx0) * t, ry0 + (ry1 - ry0) * t
    return _TORSO_PROFILE[-1][1], _TORSO_PROFILE[-1][2]


def _darken_hex(color_hex: str, factor: float = 0.62) -> str:
    h = color_hex.strip().lstrip("#")
    r = max(0, min(255, int(int(h[0:2], 16) * factor)))
    g = max(0, min(255, int(int(h[2:4], 16) * factor)))
    b = max(0, min(255, int(int(h[4:6], 16) * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"


def _blend_pixel(buf: list[float], idx: int, rgba: tuple[float, float, float, float], cov: float) -> None:
    a = max(0.0, min(1.0, rgba[3] * cov))
    if a <= 0.001:
        return
    dst_a = buf[idx + 3]
    out_a = a + dst_a * (1.0 - a)
    if out_a <= 1e-5:
        return
    for c in range(3):
        buf[idx + c] = (rgba[c] * a + buf[idx + c] * dst_a * (1.0 - a)) / out_a
    buf[idx + 3] = out_a


def _draw_aa_ellipse(buf, size: int, cx: float, cy: float, rx: float, ry: float, rgba) -> None:
    x0 = max(0, int(cx - rx - 3))
    x1 = min(size - 1, int(cx + rx + 3))
    y0 = max(0, int(cy - ry - 3))
    y1 = min(size - 1, int(cy + ry + 3))
    aa = 1.6 / max(min(rx, ry), 1.0)
    for y in range(y0, y1 + 1):
        dy = (y - cy) / max(ry, 1e-4)
        for x in range(x0, x1 + 1):
            dx = (x - cx) / max(rx, 1e-4)
            d = math.sqrt(dx * dx + dy * dy)
            if d <= 1.0 + aa:
                cov = 1.0 if d <= 1.0 - aa else max(0.0, (1.0 + aa - d) / (2.0 * aa))
                _blend_pixel(buf, (y * size + x) * 4, rgba, cov)


def _draw_aa_capsule(buf, size: int, x0: float, y0: float, x1: float, y1: float, radius: float, rgba) -> None:
    min_x = max(0, int(min(x0, x1) - radius - 3))
    max_x = min(size - 1, int(max(x0, x1) + radius + 3))
    min_y = max(0, int(min(y0, y1) - radius - 3))
    max_y = min(size - 1, int(max(y0, y1) + radius + 3))
    vx, vy = x1 - x0, y1 - y0
    seg_len2 = vx * vx + vy * vy
    aa = 1.5
    for y in range(min_y, max_y + 1):
        for x in range(min_x, max_x + 1):
            if seg_len2 < 1e-6:
                d = math.hypot(x - x0, y - y0)
            else:
                t = max(0.0, min(1.0, ((x - x0) * vx + (y - y0) * vy) / seg_len2))
                d = math.hypot(x - (x0 + t * vx), y - (y0 + t * vy))
            if d <= radius + aa:
                cov = 1.0 if d <= radius - aa else max(0.0, (radius + aa - d) / (2.0 * aa))
                _blend_pixel(buf, (y * size + x) * 4, rgba, cov)


def _draw_aa_arc(buf, size: int, cx: float, cy: float, rx: float, ry: float, a0_deg: float, a1_deg: float, radius: float, rgba, steps: int = 18) -> None:
    pts = []
    for i in range(steps + 1):
        ang = math.radians(a0_deg + (a1_deg - a0_deg) * (i / steps))
        pts.append((cx + rx * math.cos(ang), cy + ry * math.sin(ang)))
    for i in range(steps):
        _draw_aa_capsule(buf, size, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], radius, rgba)


def _build_expression_image(state: str, size: int = 512) -> bpy.types.Image:
    """Authentic 'In Your Shoes' 2D comic face expressions (pure matte-black oval eyes, zero pink blush, zero anime glints)."""
    img_name = f"ComicFace512V4_{state}"
    existing = bpy.data.images.get(img_name)
    if existing is not None:
        return existing

    img = bpy.data.images.new(name=img_name, width=size, height=size, alpha=True)
    buf = [0.0] * (size * size * 4)

    ink = (0.03, 0.03, 0.05, 1.0)
    white = (1.0, 1.0, 1.0, 1.0)
    mouth_red = (0.84, 0.23, 0.27, 1.0)
    sweat = (0.35, 0.78, 1.0, 0.96)

    lx, rx = size * 0.32, size * 0.68
    ey = size * 0.54
    my = size * 0.28

    if state == "neutral":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.056, size * 0.076, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.056, size * 0.076, ink)
        _draw_aa_capsule(buf, size, lx - 34, ey + 66, lx + 26, ey + 70, 9.5, ink)
        _draw_aa_capsule(buf, size, rx - 26, ey + 70, rx + 34, ey + 66, 9.5, ink)
        _draw_aa_arc(buf, size, size * 0.50, my + 12, size * 0.11, size * 0.045, 200.0, 340.0, 9.0, ink)
    elif state == "happy":
        _draw_aa_arc(buf, size, lx, ey - 10, size * 0.088, size * 0.068, 22.0, 158.0, 11.5, ink)
        _draw_aa_arc(buf, size, rx, ey - 10, size * 0.088, size * 0.068, 22.0, 158.0, 11.5, ink)
        _draw_aa_arc(buf, size, lx, ey + 52, size * 0.070, size * 0.032, 30.0, 150.0, 9.0, ink)
        _draw_aa_arc(buf, size, rx, ey + 52, size * 0.070, size * 0.032, 30.0, 150.0, 9.0, ink)
        _draw_aa_arc(buf, size, size * 0.50, my + 16, size * 0.115, size * 0.072, 200.0, 340.0, 10.0, ink)
    elif state == "cheer":
        _draw_aa_arc(buf, size, lx, ey - 4, size * 0.080, size * 0.062, 20.0, 160.0, 11.0, ink)
        _draw_aa_arc(buf, size, rx, ey - 4, size * 0.080, size * 0.062, 20.0, 160.0, 11.0, ink)
        _draw_aa_capsule(buf, size, lx - 30, ey + 66, lx + 26, ey + 78, 9.5, ink)
        _draw_aa_capsule(buf, size, rx - 26, ey + 78, rx + 30, ey + 66, 9.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 4, size * 0.175, size * 0.125, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 22, size * 0.135, size * 0.078, mouth_red)
        _draw_aa_ellipse(buf, size, size * 0.50, my + 28, size * 0.135, size * 0.028, white)
    elif state == "awkward":
        _draw_aa_ellipse(buf, size, lx, ey - 6, size * 0.056, size * 0.068, ink)
        _draw_aa_ellipse(buf, size, rx, ey - 6, size * 0.056, size * 0.068, ink)
        _draw_aa_capsule(buf, size, lx - 38, ey + 34, lx + 34, ey + 34, 11.0, ink)
        _draw_aa_capsule(buf, size, rx - 34, ey + 34, rx + 38, ey + 34, 11.0, ink)
        _draw_aa_arc(buf, size, size * 0.50, my + 8, size * 0.11, size * 0.036, 205.0, 335.0, 9.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.84, size * 0.68, 13.0, 22.0, sweat)
    elif state == "panic":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.115, size * 0.130, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.115, size * 0.130, ink)
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.095, size * 0.110, white)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.095, size * 0.110, white)
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.030, size * 0.038, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.030, size * 0.038, ink)
        _draw_aa_capsule(buf, size, lx - 36, ey + 78, lx + 28, ey + 96, 10.0, ink)
        _draw_aa_capsule(buf, size, rx - 28, ey + 96, rx + 36, ey + 78, 10.0, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 8, size * 0.135, size * 0.135, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 22, size * 0.098, size * 0.082, mouth_red)
    elif state == "shock":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.068, size * 0.088, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.068, size * 0.088, ink)
        _draw_aa_capsule(buf, size, lx - 34, ey + 76, lx + 28, ey + 84, 10.0, ink)
        _draw_aa_capsule(buf, size, rx - 28, ey + 84, rx + 34, ey + 76, 10.0, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 6, size * 0.085, size * 0.115, ink)
    elif state == "confident":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.060, size * 0.080, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.060, size * 0.080, ink)
        _draw_aa_capsule(buf, size, lx - 36, ey + 72, lx + 30, ey + 58, 10.5, ink)
        _draw_aa_capsule(buf, size, rx - 30, ey + 58, rx + 36, ey + 72, 10.5, ink)
        _draw_aa_arc(buf, size, size * 0.51, my + 24, size * 0.145, size * 0.085, 208.0, 342.0, 10.5, ink)
    else:
        raise ValueError(f"Unknown expression state: {state!r}")

    img.pixels.foreach_set(buf)
    if hasattr(img, "pack"):
        try:
            img.pack()
        except Exception:
            pass
    img.use_fake_user = True
    return img


def _make_face_material(state: str) -> bpy.types.Material:
    mat_name = f"ComicFaceMatV4_{state}"
    existing = bpy.data.materials.get(mat_name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=mat_name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    mix = nodes.new("ShaderNodeMixShader")
    mix.location = (300, 0)
    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (60, 120)
    em = nodes.new("ShaderNodeEmission")
    em.location = (60, -80)
    em.inputs["Strength"].default_value = 1.0

    tex = nodes.new("ShaderNodeTexImage")
    tex.location = (-260, 0)
    tex.image = _build_expression_image(state)
    tex.extension = "CLIP"

    fac_in = mix.inputs.get("Fac") or mix.inputs.get("Factor") or mix.inputs[0]
    links.new(tex.outputs["Alpha"], fac_in)
    links.new(transp.outputs["BSDF"], mix.inputs[1])
    links.new(em.outputs["Emission"], mix.inputs[2])
    links.new(tex.outputs["Color"], em.inputs["Color"])
    links.new(mix.outputs["Shader"], out.inputs["Surface"])

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    mat.use_fake_user = True
    return mat


def _finalize_cached_mesh(name: str, bm: bmesh.types.BMesh, with_outline_slot: bool = True) -> bpy.types.Mesh:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        f.smooth = True
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(make_toon_mat("DefaultToonFallback", "#E5E7EB", "#9CA3AF"))
    if with_outline_slot:
        mesh.materials.append(make_outline_mat())
    mesh.use_fake_user = True
    return mesh


def _get_cached_mesh(name: str, builder_fn) -> bpy.types.Mesh:
    existing = bpy.data.meshes.get(name)
    if existing is not None:
        return existing
    return builder_fn(name)


def _spawn_part(
    name: str,
    mesh: bpy.types.Mesh,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    outline_thickness: float = 0.008,
    visible_shadow: bool = True,
) -> bpy.types.Object:
    """Zero-bpy.ops cached mesh instance with per-object material slot 0 and shared InkOutline slot 1."""
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    if len(obj.material_slots) >= 1:
        obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = mat
    if outline_thickness > 0.0:
        mod = obj.modifiers.new(name="InkOutlineSolidify", type="SOLIDIFY")
        mod.thickness = abs(float(outline_thickness))
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.material_offset = 1
        mod.use_rim = False
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = visible_shadow
    obj.parent = parent
    obj.location = location
    obj.rotation_euler = rotation_euler
    obj.scale = scale
    return obj


def _make_pivot(name: str, location: tuple, parent: bpy.types.Object, coll: bpy.types.Collection) -> bpy.types.Object:
    empty = bpy.data.objects.new(name, None)
    empty.empty_display_type = "PLAIN_AXES"
    empty.empty_display_size = 0.05
    coll.objects.link(empty)
    empty.location = location
    empty.parent = parent
    return empty


def _add_ellipsoid(bm: bmesh.types.BMesh, center: tuple[float, float, float], radii: tuple[float, float, float], segs: int = 16, rings: int = 10) -> None:
    mat = Matrix.Translation(center) @ Matrix.Diagonal((radii[0], radii[1], radii[2], 1.0))
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=1.0, matrix=mat)


def _add_beveled_box(bm: bmesh.types.BMesh, center: tuple[float, float, float], dims: tuple[float, float, float], bevel_w: float) -> None:
    mat = Matrix.Translation(center) @ Matrix.Diagonal((dims[0], dims[1], dims[2], 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    edges = list({e for v in verts for e in v.link_edges})
    if bevel_w > 0.0:
        bmesh.ops.bevel(bm, geom=edges, offset=bevel_w, segments=3, affect="EDGES", clamp_overlap=True)


def _add_torus(bm: bmesh.types.BMesh, major_r: float, minor_r: float, maj_seg: int = 18, min_seg: int = 8, scale_xyz: tuple[float, float, float] = (1.0, 1.0, 1.0), rot_x: float = 0.0, rot_y: float = 0.0, center: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:
    rot_m = Matrix.Rotation(rot_y, 4, "Y") @ Matrix.Rotation(rot_x, 4, "X")
    sc_m = Matrix.Diagonal((scale_xyz[0], scale_xyz[1], scale_xyz[2], 1.0))
    tr_m = Matrix.Translation(center)
    xf = tr_m @ rot_m @ sc_m
    rings = []
    for i in range(maj_seg):
        u = (math.tau * i) / maj_seg
        cu, su = math.cos(u), math.sin(u)
        ring = []
        for j in range(min_seg):
            v = (math.tau * j) / min_seg
            cv, sv = math.cos(v), math.sin(v)
            r = major_r + minor_r * cv
            pt = xf @ Vector((r * cu, r * su, minor_r * sv))
            ring.append(bm.verts.new(pt))
        rings.append(ring)
    for i in range(maj_seg):
        ni = (i + 1) % maj_seg
        for j in range(min_seg):
            nj = (j + 1) % min_seg
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))


def _add_bezier_lock(bm: bmesh.types.BMesh, root_pt: tuple, tip_pt: tuple, mid_bend: tuple, base_r: float, segs: int = 10, rings: int = 6) -> None:
    p0 = Vector(root_pt)
    p2 = Vector(tip_pt)
    p1 = (p0 + p2) * 0.5 + Vector(mid_bend)
    chord = p2 - p0
    chord = chord.normalized() if chord.length > 1e-5 else Vector((0.0, 0.0, 1.0))
    ref = Vector((0.0, 0.0, 1.0)) if abs(chord.z) < 0.85 else Vector((1.0, 0.0, 0.0))

    ring_verts = []
    for k in range(rings):
        t = k / float(rings)
        pos = ((1.0 - t) ** 2) * p0 + 2.0 * (1.0 - t) * t * p1 + (t ** 2) * p2
        tan = 2.0 * (1.0 - t) * (p1 - p0) + 2.0 * t * (p2 - p1)
        tan = tan.normalized() if tan.length > 1e-6 else chord
        side = tan.cross(ref)
        if side.length < 1e-6:
            side = tan.cross(Vector((0.0, 1.0, 0.0)))
        side.normalize()
        binorm = side.cross(tan).normalized()
        r = base_r * max(0.10, (1.0 - t) ** 0.72) * (0.90 if k == 0 else 1.0)
        ring = [bm.verts.new(pos + side * (r * 1.12 * math.cos(math.tau * i / segs)) + binorm * (r * 0.80 * math.sin(math.tau * i / segs))) for i in range(segs)]
        ring_verts.append(ring)

    root_cap = bm.verts.new(p0)
    tip_cap = bm.verts.new(p2)
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((root_cap, ring_verts[0][ni], ring_verts[0][i]))
        bm.faces.new((ring_verts[-1][i], ring_verts[-1][ni], tip_cap))
    for k in range(rings - 1):
        r0, r1 = ring_verts[k], ring_verts[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))


def _build_torso_mesh(name: str) -> bpy.types.Mesh:
    """Smooth 15-ring interpolated A-line hoodie loft with chamfered caps (silky smooth, zero n-gon pinch, zero SUBSURF cost)."""
    segs = 24
    bm = bmesh.new()
    sample_zs = [0.000, 0.010, 0.025, 0.045, 0.080, 0.125, 0.175, 0.225, 0.275, 0.318, 0.348, 0.368, 0.382, 0.392]
    rings = []
    for idx, z in enumerate(sample_zs):
        rx, ry = _eval_torso_radii(z)
        if idx == 0:
            rx, ry = rx * 0.86, ry * 0.86
        elif idx == len(sample_zs) - 1:
            rx, ry = rx * 0.82, ry * 0.82
        ring = []
        for i in range(segs):
            ang = (math.tau * i) / segs
            ca, sa = math.cos(ang), math.sin(ang)
            x = rx * math.copysign(abs(ca) ** 0.88, ca)
            y = ry * math.copysign(abs(sa) ** 0.88, sa)
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    bot_c = bm.verts.new((0.0, 0.0, -0.004))
    top_c = bm.verts.new((0.0, 0.0, 0.396))
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((bot_c, rings[0][ni], rings[0][i]))
        bm.faces.new((rings[-1][i], rings[-1][ni], top_c))
    for r in range(len(rings) - 1):
        r0, r1 = rings[r], rings[r + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    return _finalize_cached_mesh(name, bm)


def _build_capsule_mesh(name: str, r_top: float, r_bot: float, length: float, segs: int = 16) -> bpy.types.Mesh:
    bm = bmesh.new()
    half_cyl = max(0.005, (length - r_top - r_bot) * 0.5)
    cap_rings = 4
    specs = []
    for k in range(1, cap_rings + 1):
        phi = -math.pi * 0.5 + (math.pi * 0.5) * (k / cap_rings)
        specs.append((-half_cyl + r_bot * math.sin(phi), r_bot * math.cos(phi)))
    for k in range(0, cap_rings):
        phi = (math.pi * 0.5) * (k / cap_rings)
        specs.append((half_cyl + r_top * math.sin(phi), r_top * math.cos(phi)))

    bot_pole = bm.verts.new((0.0, 0.0, -half_cyl - r_bot))
    top_pole = bm.verts.new((0.0, 0.0, half_cyl + r_top))
    rings = [[bm.verts.new((r * math.cos(math.tau * i / segs), r * math.sin(math.tau * i / segs), z)) for i in range(segs)] for z, r in specs]

    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((bot_pole, rings[0][ni], rings[0][i]))
        bm.faces.new((rings[-1][i], rings[-1][ni], top_pole))
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    return _finalize_cached_mesh(name, bm)


def _build_head_mesh(name: str) -> bpy.types.Mesh:
    bm = bmesh.new()
    _add_ellipsoid(bm, (0.0, 0.0, _HEAD_ZC), (_HEAD_RX, _HEAD_RY, _HEAD_RZ), segs=26, rings=18)
    return _finalize_cached_mesh(name, bm)


def _build_face_patch_mesh(name: str) -> bpy.types.Mesh:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    nx, nz = 10, 10
    rx, ry, rz = _HEAD_RX + 0.0045, _HEAD_RY + 0.0045, _HEAD_RZ + 0.0045
    max_theta = math.radians(44.0)
    max_phi = math.radians(38.0)

    grid = []
    for iz in range(nz + 1):
        phi = (iz / nz - 0.5) * 2.0 * max_phi
        cp, sp = math.cos(phi), math.sin(phi)
        row = []
        for ix in range(nx + 1):
            theta = (ix / nx - 0.5) * 2.0 * max_theta
            row.append(bm.verts.new((rx * math.sin(theta) * cp, -ry * math.cos(theta) * cp, (_HEAD_ZC - 0.004) + rz * sp)))
        grid.append(row)

    for iz in range(nz):
        for ix in range(nx):
            face = bm.faces.new((grid[iz][ix], grid[iz][ix + 1], grid[iz + 1][ix + 1], grid[iz + 1][ix]))
            for loop, uv in zip(face.loops, ((ix / nx, iz / nz), ((ix + 1) / nx, iz / nz), ((ix + 1) / nx, (iz + 1) / nz), (ix / nx, (iz + 1) / nz))):
                loop[uv_layer].uv = uv
    return _finalize_cached_mesh(name, bm, with_outline_slot=False)


def _build_curved_logo_mesh(name: str, size: float, z_center: float, is_back: bool, offset: float = 0.0044) -> bpy.types.Mesh:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    nx, nz = 10, 10
    half = size * 0.5
    sign_y = 1.0 if is_back else -1.0
    exp_inv = 2.0 / 0.88

    grid = []
    for iz in range(nz + 1):
        z_local = z_center - half + size * (iz / nz)
        rx, ry = _eval_torso_radii(z_local)
        row = []
        for ix in range(nx + 1):
            u = ix / nx
            x_local = (half - size * u) if is_back else (-half + size * u)
            ratio = min(0.95, abs(x_local) / max(rx, 1e-5))
            y_surf = ry * ((1.0 - (ratio ** exp_inv)) ** (0.88 * 0.5))
            row.append(bm.verts.new((x_local, sign_y * (y_surf + offset), z_local)))
        grid.append(row)

    for iz in range(nz):
        for ix in range(nx):
            face = bm.faces.new((grid[iz][ix], grid[iz][ix + 1], grid[iz + 1][ix + 1], grid[iz + 1][ix]))
            for loop, uv in zip(face.loops, ((ix / nx, iz / nz), ((ix + 1) / nx, iz / nz), ((ix + 1) / nx, (iz + 1) / nz), (ix / nx, (iz + 1) / nz))):
                loop[uv_layer].uv = uv
    return _finalize_cached_mesh(name, bm, with_outline_slot=False)


def _add_fitted_scalp_shell(
    bm: bmesh.types.BMesh,
    phi_fn,
    thickness: float = 0.015,
    segs: int = 24,
    rings: int = 7,
) -> None:
    """Analytical watertight hair shell hugging the exact head ellipsoid (physically cannot float off skull)."""
    r_in_off = -0.005
    outer_top = bm.verts.new((0.0, 0.0, _HEAD_ZC + _HEAD_RZ + thickness))
    inner_top = bm.verts.new((0.0, 0.0, _HEAD_ZC + _HEAD_RZ + r_in_off))

    out_rings, in_rings = [], []
    for ri in range(1, rings + 1):
        frac = ri / float(rings)
        o_ring, i_ring = [], []
        rim_t = thickness * (0.55 if ri == rings else 1.0)
        for si in range(segs):
            th = (math.tau * si) / segs
            phi = phi_fn(th) * frac
            sp, cp = math.sin(phi), math.cos(phi)
            ct, st = math.cos(th), math.sin(th)
            o_ring.append(bm.verts.new(((_HEAD_RX + rim_t) * sp * ct, (_HEAD_RY + rim_t) * sp * st, _HEAD_ZC + (_HEAD_RZ + rim_t) * cp)))
            i_ring.append(bm.verts.new(((_HEAD_RX + r_in_off) * sp * ct, (_HEAD_RY + r_in_off) * sp * st, _HEAD_ZC + (_HEAD_RZ + r_in_off) * cp)))
        out_rings.append(o_ring)
        in_rings.append(i_ring)

    for si in range(segs):
        ns = (si + 1) % segs
        bm.faces.new((outer_top, out_rings[0][si], out_rings[0][ns]))
        bm.faces.new((inner_top, in_rings[0][ns], in_rings[0][si]))
    for ri in range(rings - 1):
        o0, o1 = out_rings[ri], out_rings[ri + 1]
        i0, i1 = in_rings[ri], in_rings[ri + 1]
        for si in range(segs):
            ns = (si + 1) % segs
            bm.faces.new((o0[si], o1[si], o1[ns], o0[ns]))
            bm.faces.new((i0[si], i0[ns], i1[ns], i1[si]))
    ob, ib = out_rings[-1], in_rings[-1]
    for si in range(segs):
        ns = (si + 1) % segs
        bm.faces.new((ob[si], ib[si], ib[ns], ob[ns]))


def _build_hair_mesh(style: str) -> bpy.types.Mesh:
    """Build exact 'In Your Shoes' compact Hero V-tuft hair or 10 clean skull-fitted crowd hairstyles (cached once)."""
    canonical = _HAIR_ALIASES.get(style, style)
    mesh_name = f"CharMesh_Hair_{canonical}"
    existing = bpy.data.meshes.get(mesh_name)
    if existing is not None:
        return existing

    bm = bmesh.new()

    if canonical == "hero_signature":
        nu, nv = 8, 9
        thick = 0.017
        o_grid, i_grid = [], []
        for iv in range(nv + 1):
            v = iv / float(nv)
            phi_y = math.radians(-44.0 + 66.0 * v)
            half_ang_x = math.radians(3.5 + 25.0 * (math.sin(v * math.pi) ** 0.70))
            o_row, i_row = [], []
            for iu in range(nu + 1):
                u = (iu / float(nu)) * 2.0 - 1.0
                ang_x = u * half_ang_x
                sx = math.sin(ang_x)
                sy = math.cos(ang_x) * math.sin(phi_y)
                sz = math.cos(ang_x) * math.cos(phi_y)
                crest_boost = 0.012 * (1.0 - u * u) * math.sin(v * math.pi)
                edge_t = (thick + crest_boost) * (0.45 if (iu in (0, nu) or iv in (0, nv)) else 1.0)
                o_row.append(bm.verts.new(((_HEAD_RX + edge_t) * sx, (_HEAD_RY + edge_t) * sy, _HEAD_ZC + (_HEAD_RZ + edge_t) * sz)))
                i_row.append(bm.verts.new(((_HEAD_RX - 0.006) * sx, (_HEAD_RY - 0.006) * sy, _HEAD_ZC + (_HEAD_RZ - 0.006) * sz)))
            o_grid.append(o_row)
            i_grid.append(i_row)

        for iv in range(nv):
            for iu in range(nu):
                bm.faces.new((o_grid[iv][iu], o_grid[iv][iu + 1], o_grid[iv + 1][iu + 1], o_grid[iv + 1][iu]))
                bm.faces.new((i_grid[iv][iu], i_grid[iv + 1][iu], i_grid[iv + 1][iu + 1], i_grid[iv][iu + 1]))
        for iu in range(nu):
            bm.faces.new((o_grid[0][iu], i_grid[0][iu], i_grid[0][iu + 1], o_grid[0][iu + 1]))
            bm.faces.new((o_grid[nv][iu], o_grid[nv][iu + 1], i_grid[nv][iu + 1], i_grid[nv][iu]))
        for iv in range(nv):
            bm.faces.new((o_grid[iv][0], o_grid[iv + 1][0], i_grid[iv + 1][0], i_grid[iv][0]))
            bm.faces.new((o_grid[iv][nu], i_grid[iv][nu], i_grid[iv + 1][nu], o_grid[iv + 1][nu]))

        _add_bezier_lock(bm, (0.0, -0.042, 0.394), (0.004, -0.068, 0.432), (0.0, -0.008, 0.008), 0.032)
        _add_bezier_lock(bm, (-0.032, -0.015, 0.396), (-0.052, -0.028, 0.428), (-0.008, -0.004, 0.006), 0.028)
        _add_bezier_lock(bm, (0.032, -0.012, 0.396), (0.052, -0.022, 0.427), (0.008, -0.004, 0.006), 0.028)

    elif canonical == "short_crop":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            return math.radians(74.0 - 24.0 * front + 16.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.015)

    elif canonical == "side_part_bob":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            asym = 0.5 + 0.5 * math.cos(th + 0.6)
            return math.radians(82.0 - 26.0 * front + 10.0 * front * asym + 18.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.018)

    elif canonical == "elder_tufts":
        for sx in (-1.0, 1.0):
            _add_ellipsoid(bm, (sx * 0.195, 0.015, 0.245), (0.044, 0.062, 0.068), segs=12, rings=8)
            _add_ellipsoid(bm, (sx * 0.186, 0.055, 0.215), (0.038, 0.055, 0.055), segs=10, rings=8)

    elif canonical == "long_bob":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            return math.radians(108.0 - 52.0 * (front ** 1.4) + 12.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.019)

    elif canonical == "twin_buns":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            return math.radians(78.0 - 26.0 * front + 14.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.015)
        for sx in (-1.0, 1.0):
            _add_ellipsoid(bm, (sx * 0.175, 0.045, 0.348), (0.062, 0.060, 0.060), segs=12, rings=8)

    elif canonical == "high_ponytail":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            return math.radians(76.0 - 24.0 * front + 14.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.015)
        _add_bezier_lock(bm, (0.0, 0.155, 0.335), (0.0, 0.285, 0.175), (0.0, 0.075, 0.045), 0.052)

    elif canonical == "curly_cap":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            return math.radians(72.0 - 22.0 * front + 14.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.016)
        for cx, cy, cz in ((-0.12, -0.05, 0.355), (0.0, -0.08, 0.378), (0.12, -0.05, 0.355), (-0.11, 0.07, 0.365), (0.11, 0.07, 0.365), (0.0, 0.02, 0.402)):
            _add_ellipsoid(bm, (cx, cy, cz), (0.056, 0.056, 0.048), segs=10, rings=8)

    elif canonical == "wavy_curtains":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            center_gap = max(0.0, -math.sin(th)) ** 4
            back = max(0.0, math.sin(th))
            return math.radians(88.0 - 24.0 * front - 14.0 * center_gap + 14.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.017)

    elif canonical == "buzz_cut":
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            return math.radians(64.0 - 18.0 * front + 14.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.010)

    else:  # top_bun
        def _phi(th):
            front = max(0.0, -math.sin(th))
            back = max(0.0, math.sin(th))
            return math.radians(74.0 - 22.0 * front + 14.0 * back)
        _add_fitted_scalp_shell(bm, _phi, thickness=0.014)
        _add_ellipsoid(bm, (0.0, 0.045, 0.422), (0.064, 0.064, 0.056), segs=12, rings=8)

    return _finalize_cached_mesh(mesh_name, bm)


def _build_glasses_mesh(name: str, square: bool = False) -> bpy.types.Mesh:
    bm = bmesh.new()
    gy, gz = -0.189, 0.208
    maj_r = 0.056 if square else 0.050
    bridge_w = 0.058 if square else 0.044
    for sx in (-1.0, 1.0):
        _add_torus(
            bm,
            major_r=maj_r,
            minor_r=0.0065,
            maj_seg=4 if square else 18,
            min_seg=6,
            rot_x=math.radians(90.0),
            rot_y=math.radians(45.0 if square else 0.0),
            center=(sx * 0.068, gy, gz),
        )
    _add_beveled_box(bm, (0.0, gy, gz), (bridge_w, 0.009, 0.009), 0.002)
    return _finalize_cached_mesh(name, bm, with_outline_slot=False)


def _build_mustache_mesh(name: str) -> bpy.types.Mesh:
    bm = bmesh.new()
    gy, gz = -0.190, 0.152
    for sx in (-1.0, 1.0):
        _add_ellipsoid(bm, (sx * 0.034, gy, gz), (0.040, 0.016, 0.018), segs=10, rings=8)
    return _finalize_cached_mesh(name, bm)


def _bm_torus(major_r: float, minor_r: float, scale_xyz: tuple) -> bmesh.types.BMesh:
    bm = bmesh.new()
    _add_torus(bm, major_r, minor_r, maj_seg=18, min_seg=8, scale_xyz=scale_xyz)
    return bm


def _bm_box(dims: tuple, bevel_w: float) -> bmesh.types.BMesh:
    bm = bmesh.new()
    _add_beveled_box(bm, (0.0, 0.0, 0.0), dims, bevel_w)
    return bm


def _bm_ellipsoid(radii: tuple) -> bmesh.types.BMesh:
    bm = bmesh.new()
    _add_ellipsoid(bm, (0.0, 0.0, 0.0), radii, segs=14, rings=10)
    return bm


def _get_standard_body_meshes() -> dict[str, bpy.types.Mesh]:
    return {
        "torso": _get_cached_mesh("CharMesh_Torso", _build_torso_mesh),
        "hem": _get_cached_mesh("CharMesh_HoodieHem", lambda n: _finalize_cached_mesh(n, _bm_torus(0.122, 0.017, (1.16, 0.74, 1.0)))),
        "pocket": _get_cached_mesh("CharMesh_Pocket", lambda n: _finalize_cached_mesh(n, _bm_box((0.175, 0.036, 0.098), 0.014))),
        "hood": _get_cached_mesh("CharMesh_DrapedHood", lambda n: _finalize_cached_mesh(n, _bm_box((0.215, 0.068, 0.092), 0.024))),
        "collar": _get_cached_mesh("CharMesh_HoodCollar", lambda n: _finalize_cached_mesh(n, _bm_torus(0.082, 0.024, (1.0, 1.0, 1.0)))),
        "drawstring": _get_cached_mesh("CharMesh_Drawstring", lambda n: _build_capsule_mesh(n, 0.0048, 0.0048, 0.070, segs=8)),
        "head": _get_cached_mesh("CharMesh_Head", _build_head_mesh),
        "face_patch": _get_cached_mesh("CharMesh_FacePatch", _build_face_patch_mesh),
        "upper_arm": _get_cached_mesh("CharMesh_UpperArm", lambda n: _build_capsule_mesh(n, 0.041, 0.036, 0.195, segs=14)),
        "lower_arm": _get_cached_mesh("CharMesh_LowerArm", lambda n: _build_capsule_mesh(n, 0.036, 0.031, 0.182, segs=14)),
        "hand": _get_cached_mesh("CharMesh_Hand", lambda n: _finalize_cached_mesh(n, _bm_ellipsoid((0.037, 0.034, 0.039)))),
        "bracelet": _get_cached_mesh("CharMesh_Bracelet", lambda n: _build_capsule_mesh(n, 0.039, 0.039, 0.034, segs=12)),
        "upper_leg": _get_cached_mesh("CharMesh_UpperLeg", lambda n: _build_capsule_mesh(n, 0.046, 0.042, 0.275, segs=14)),
        "lower_leg": _get_cached_mesh("CharMesh_LowerLeg", lambda n: _build_capsule_mesh(n, 0.042, 0.037, 0.255, segs=14)),
        "shoe": _get_cached_mesh("CharMesh_Shoe", lambda n: _finalize_cached_mesh(n, _bm_box((0.092, 0.172, 0.066), 0.022))),
        "sole": _get_cached_mesh("CharMesh_ShoeSole", lambda n: _finalize_cached_mesh(n, _bm_box((0.098, 0.180, 0.024), 0.008))),
        "belt": _get_cached_mesh("CharMesh_Belt", lambda n: _finalize_cached_mesh(n, _bm_box((0.295, 0.185, 0.065), 0.015))),
        "buckle": _get_cached_mesh("CharMesh_Buckle", lambda n: _finalize_cached_mesh(n, _bm_box((0.085, 0.030, 0.065), 0.008))),
        "back_logo": _get_cached_mesh("CharMesh_BackLogo", lambda n: _build_curved_logo_mesh(n, 0.228, 0.176, True)),
        "front_logo": _get_cached_mesh("CharMesh_FrontLogo", lambda n: _build_curved_logo_mesh(n, 0.145, 0.224, False)),
        "glasses_round": _get_cached_mesh("CharMesh_GlassesRound", lambda n: _build_glasses_mesh(n, False)),
        "glasses_square": _get_cached_mesh("CharMesh_GlassesSquare", lambda n: _build_glasses_mesh(n, True)),
        "mustache": _get_cached_mesh("CharMesh_Mustache", _build_mustache_mesh),
    }


def create_character(
    name: str,
    height: float = 1.25,
    shirt_hex: str = "#1E8A52",
    pants_hex: str = "#35507A",
    hair_hex: str = "#14161F",
    skin_hex: str = "#FFFFFF",
    level_text: str = "900",
    has_red_bracelet: bool = False,
    has_belt: bool = False,
    hair_style: str = "hero_signature",
    has_glasses: bool = False,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    camera_obj: bpy.types.Object | None = None,
    shoe_hex: str = "#2D3748",
    has_hoodie: bool = True,
    logo_path: str | Path | None = None,
    single_expression: str | None = None,
    hair_var: float = 0.0,
    has_mustache: bool = False,
    square_glasses: bool = False,
    parent_collection: bpy.types.Collection | None = None,
) -> dict:
    """Create a fast pure-bmesh instanced 'In Your Shoes' character rig (deep forest-emerald hoodie default)."""
    coll = bpy.data.collections.new(f"Char_{name}")
    host_coll = parent_collection if parent_collection is not None else bpy.context.scene.collection
    host_coll.children.link(coll)

    s = float(height) / 1.25
    outline_t = 0.0085
    meshes = _get_standard_body_meshes()

    skin_key = skin_hex.upper().lstrip("#")
    shirt_key = shirt_hex.upper().lstrip("#")
    pants_key = pants_hex.upper().lstrip("#")
    hair_key = hair_hex.upper().lstrip("#")
    shoe_key = shoe_hex.upper().lstrip("#")

    skin_mat = make_toon_mat(
        f"MatSkin_{skin_key}",
        skin_hex,
        "#CBD5E8" if skin_key == "FFFFFF" else _darken_hex(skin_hex, 0.82),
        threshold=0.38,
        softness=0.018,
    )
    shirt_mat = make_toon_mat(f"MatShirt_{shirt_key}", shirt_hex, _darken_hex(shirt_hex, 0.56), threshold=0.38, softness=0.018)
    pocket_mat = make_toon_mat(f"MatPocket_{shirt_key}", _darken_hex(shirt_hex, 0.90), _darken_hex(shirt_hex, 0.52), threshold=0.38, softness=0.018)
    pants_mat = make_toon_mat(f"MatPants_{pants_key}", pants_hex, _darken_hex(pants_hex, 0.58), threshold=0.38, softness=0.018)
    hair_mat = make_toon_mat(f"MatHair_{hair_key}", hair_hex, _darken_hex(hair_hex, 0.55), threshold=0.38, softness=0.018)
    shoe_mat = make_toon_mat(f"MatShoe_{shoe_key}", shoe_hex, _darken_hex(shoe_hex, 0.60), threshold=0.38, softness=0.018)
    sole_mat = make_toon_mat("MatShoeSole_F8FAFC", "#F8FAFC", "#CBD5E1", threshold=0.40, softness=0.018)
    string_mat = make_toon_mat("MatDrawstring_F8FAFC", "#F8FAFC", "#CBD5E1", threshold=0.40, softness=0.018)

    root = bpy.data.objects.new(f"{name}_Root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 0.16
    coll.objects.link(root)
    root.location = location
    root.scale = (s, s, s)

    hip = _make_pivot(f"{name}_Hip", (0.0, 0.0, 0.49), root, coll)
    _spawn_part(f"{name}_Torso", meshes["torso"], shirt_mat, hip, coll, outline_thickness=outline_t)

    if has_hoodie:
        _spawn_part(f"{name}_HoodieHem", meshes["hem"], pocket_mat, hip, coll, location=(0.0, 0.0, 0.015), outline_thickness=outline_t * 0.65)
        _spawn_part(f"{name}_Pocket", meshes["pocket"], pocket_mat, hip, coll, location=(0.0, -0.078, 0.086), outline_thickness=outline_t * 0.60)
        _spawn_part(f"{name}_DrapedHood", meshes["hood"], shirt_mat, hip, coll, location=(0.0, 0.084, 0.348), rotation_euler=(math.radians(-16.0), 0.0, 0.0), outline_thickness=outline_t * 0.80)
        _spawn_part(f"{name}_HoodCollar", meshes["collar"], shirt_mat, hip, coll, location=(0.0, 0.008, 0.384), rotation_euler=(math.radians(10.0), 0.0, 0.0), outline_thickness=outline_t * 0.65)
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _spawn_part(f"{name}_Drawstring_{side}", meshes["drawstring"], string_mat, hip, coll, location=(sx * 0.056, -0.091, 0.336), outline_thickness=0.0020)

    if logo_path is not None:
        logo_mat = make_logo_decal_mat("HeroHoodieLogoMat", logo_path)
        if logo_mat is not None:
            _spawn_part(f"{name}_BackLogo", meshes["back_logo"], logo_mat, hip, coll, outline_thickness=0.0, visible_shadow=False)
            _spawn_part(f"{name}_FrontLogo", meshes["front_logo"], logo_mat, hip, coll, outline_thickness=0.0, visible_shadow=False)

    if has_belt:
        belt_mat = make_toon_mat("MatBelt_F59E0B", "#F59E0B", "#B45309", threshold=0.38)
        buckle_mat = make_emission_mat("MatBuckle_FDE047", "#FDE047", strength=1.2)
        _spawn_part(f"{name}_BeltMesh", meshes["belt"], belt_mat, hip, coll, location=(0.0, 0.0, 0.03), outline_thickness=outline_t * 0.75)
        _spawn_part(f"{name}_BeltBuckle", meshes["buckle"], buckle_mat, hip, coll, location=(0.0, -0.095, 0.03), outline_thickness=outline_t * 0.45)

    head_pivot = _make_pivot(f"{name}_HeadPivot", (0.0, 0.0, 0.388), hip, coll)
    head = _spawn_part(f"{name}_Head", meshes["head"], skin_mat, head_pivot, coll, outline_thickness=outline_t)

    hair_mesh = _build_hair_mesh(hair_style)
    if hair_style != "hero_signature":
        hair_sc = (1.0 + 0.025 * hair_var, 1.0, 1.0 + 0.025 * abs(hair_var))
        hair_rot = (0.0, 0.0, math.radians(5.0 * hair_var))
    else:
        hair_sc = (1.0, 1.0, 1.0)
        hair_rot = (0.0, 0.0, 0.0)
    _spawn_part(f"{name}_Hair", hair_mesh, hair_mat, head_pivot, coll, rotation_euler=hair_rot, scale=hair_sc, outline_thickness=outline_t * 0.85)

    if has_glasses:
        g_mesh = meshes["glasses_square"] if square_glasses else meshes["glasses_round"]
        frame_mat = make_outline_mat("GlassesFrameMat", "#111622")
        _spawn_part(f"{name}_Glasses", g_mesh, frame_mat, head_pivot, coll, outline_thickness=0.0, visible_shadow=False)
    if has_mustache:
        _spawn_part(f"{name}_Mustache", meshes["mustache"], hair_mat, head_pivot, coll, outline_thickness=outline_t * 0.50, visible_shadow=False)

    face_planes: dict[str, bpy.types.Object] = {}
    states_to_build = (single_expression,) if single_expression else EXPRESSION_STATES
    for state in states_to_build:
        patch = _spawn_part(f"{name}_Face_{state}", meshes["face_patch"], _make_face_material(state), head_pivot, coll, outline_thickness=0.0, visible_shadow=False)
        visible = state == (single_expression or "neutral")
        patch.hide_render = not visible
        patch.hide_viewport = not visible
        face_planes[state] = patch

    pivots = {"root": root, "hip": hip, "head": head_pivot}
    for side, sx in (("L", -1.0), ("R", 1.0)):
        sh_piv = _make_pivot(f"{name}_Shoulder_{side}", (sx * 0.155, 0.0, 0.330), hip, coll)
        _spawn_part(f"{name}_UpperArm_{side}", meshes["upper_arm"], shirt_mat, sh_piv, coll, location=(0.0, 0.0, -0.078), outline_thickness=outline_t * 0.78)
        el_piv = _make_pivot(f"{name}_Elbow_{side}", (0.0, 0.0, -0.155), sh_piv, coll)
        _spawn_part(f"{name}_LowerArm_{side}", meshes["lower_arm"], shirt_mat, el_piv, coll, location=(0.0, 0.0, -0.072), outline_thickness=outline_t * 0.78)
        _spawn_part(f"{name}_Hand_{side}", meshes["hand"], skin_mat, el_piv, coll, location=(0.0, 0.0, -0.152), outline_thickness=outline_t * 0.70)
        if has_red_bracelet and side == "R":
            red_mat = make_emission_mat("MatRedBracelet_EF4444", "#EF4444", strength=1.35)
            _spawn_part(f"{name}_Bracelet_{side}", meshes["bracelet"], red_mat, el_piv, coll, location=(0.0, 0.0, -0.125), outline_thickness=outline_t * 0.40)
        pivots[f"shoulder_{side.lower()}"] = sh_piv
        pivots[f"elbow_{side.lower()}"] = el_piv

    for side, sx in (("L", -1.0), ("R", 1.0)):
        leg_piv = _make_pivot(f"{name}_Hip_{side}", (sx * 0.066, 0.0, 0.015), hip, coll)
        _spawn_part(f"{name}_UpperLeg_{side}", meshes["upper_leg"], pants_mat, leg_piv, coll, location=(0.0, 0.0, -0.115), outline_thickness=outline_t * 0.80)
        kn_piv = _make_pivot(f"{name}_Knee_{side}", (0.0, 0.0, -0.225), leg_piv, coll)
        _spawn_part(f"{name}_LowerLeg_{side}", meshes["lower_leg"], pants_mat, kn_piv, coll, location=(0.0, 0.0, -0.105), outline_thickness=outline_t * 0.80)
        _spawn_part(f"{name}_Shoe_{side}", meshes["shoe"], shoe_mat, kn_piv, coll, location=(0.0, -0.032, -0.228), outline_thickness=outline_t * 0.78)
        _spawn_part(f"{name}_ShoeSole_{side}", meshes["sole"], sole_mat, kn_piv, coll, location=(0.0, -0.034, -0.258), outline_thickness=outline_t * 0.45)
        pivots[f"hip_{side.lower()}"] = leg_piv
        pivots[f"knee_{side.lower()}"] = kn_piv

    level_obj = None
    if level_text:
        level_obj = create_floating_level(
            str(level_text),
            location=(0.0, 0.0, 0.56),
            color_hex="#FFFFFF",
            scale=0.30,
            camera_obj=camera_obj,
            name=f"{name}_LevelBadge",
            collection=coll,
        )
        level_obj.parent = head_pivot

    return {
        "name": name,
        "collection": coll,
        "root": root,
        "pivots": pivots,
        "head": head,
        "face_planes": face_planes,
        "level_badge": level_obj,
    }


def set_expression(char: dict, state: str, frame: int) -> None:
    if state not in char["face_planes"]:
        raise ValueError(f"Unknown expression {state!r}; expected one of {list(char['face_planes'])}")
    for expr_name, plane in char["face_planes"].items():
        hidden = expr_name != state
        plane.hide_render = hidden
        plane.hide_viewport = hidden
        plane.keyframe_insert(data_path="hide_render", frame=frame)
        plane.keyframe_insert(data_path="hide_viewport", frame=frame)


def build_library_character_assets(logo_path: str | Path | None = None) -> bpy.types.Collection:
    """Populate ToonLibrary_Characters with Hero rig, all 10 crowd hair templates, accessories, and all 7 expression materials."""
    lib_coll = bpy.data.collections.new("ToonLibrary_Characters")
    bpy.context.scene.collection.children.link(lib_coll)

    create_character(
        name="Lib_Hero",
        height=1.25,
        shirt_hex="#1E8A52",
        pants_hex="#35507A",
        hair_hex="#14161F",
        level_text="",
        has_red_bracelet=True,
        hair_style="hero_signature",
        location=(0.0, 0.0, 0.0),
        has_hoodie=True,
        logo_path=logo_path,
        parent_collection=lib_coll,
    )

    hair_mat = make_toon_mat("MatHair_3A2A1E", "#3A2A1E", "#201710", threshold=0.38, softness=0.018)
    for idx, h_style in enumerate(CROWD_HAIR_STYLES):
        h_mesh = _build_hair_mesh(h_style)
        h_obj = bpy.data.objects.new(f"LibHair_{h_style}", h_mesh)
        lib_coll.objects.link(h_obj)
        h_obj.location = (2.0 + idx * 0.75, 0.0, 0.0)
        h_obj.material_slots[0].link = "OBJECT"
        h_obj.material_slots[0].material = hair_mat

    meshes = _get_standard_body_meshes()
    frame_mat = make_outline_mat("GlassesFrameMat", "#111622")
    for acc_name, m_key, ax, mat in (
        ("LibAcc_GlassesRound", "glasses_round", 2.0, frame_mat),
        ("LibAcc_GlassesSquare", "glasses_square", 2.75, frame_mat),
        ("LibAcc_Mustache", "mustache", 3.5, hair_mat),
    ):
        a_obj = bpy.data.objects.new(acc_name, meshes[m_key])
        lib_coll.objects.link(a_obj)
        a_obj.location = (ax, 1.2, 0.0)
        a_obj.material_slots[0].link = "OBJECT"
        a_obj.material_slots[0].material = mat

    for state in EXPRESSION_STATES:
        _make_face_material(state)

    return lib_coll
