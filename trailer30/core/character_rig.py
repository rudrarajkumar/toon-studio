"""Sculpted slender character rig with analytical curved face decals, Bezier bmesh hair locks, Hero signature hair & 12 crowd hairstyles."""

from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

from .toon_materials import (
    add_outline,
    create_floating_level,
    make_emission_mat,
    make_logo_decal_mat,
    make_outline_mat,
    make_toon_mat,
)

EXPRESSION_STATES = ("neutral", "happy", "cheer", "awkward", "panic", "shock", "confident")
HAIR_STYLES = (
    "hero_signature",
    "messy_sweep",
    "bowl_bob",
    "side_part",
    "curly_afro",
    "twin_buns",
    "high_ponytail",
    "buzz_fade",
    "long_wavy",
    "pompadour",
    "top_knot",
    "wavy_part",
    "fluffy_crop",
)
CROWD_HAIR_STYLES = HAIR_STYLES[1:]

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


def _darken_hex(color_hex: str, factor: float = 0.68) -> str:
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


def _build_expression_image(state: str, size: int = 512) -> bpy.types.Image:
    """Clean, expressive 2D cartoon ink faces with lively eye highlights."""
    img_name = f"CleanFace512V2_{state}"
    existing = bpy.data.images.get(img_name)
    if existing is not None:
        return existing

    img = bpy.data.images.new(name=img_name, width=size, height=size, alpha=True)
    buf = [0.0] * (size * size * 4)

    ink = (0.04, 0.04, 0.06, 1.0)
    white = (1.0, 1.0, 1.0, 1.0)
    blush = (1.0, 0.58, 0.62, 0.30)
    mouth_red = (0.84, 0.24, 0.28, 1.0)
    sweat = (0.35, 0.78, 1.0, 0.95)

    lx, rx = size * 0.34, size * 0.66
    ey = size * 0.53
    my = size * 0.28

    def _expressive_eye(cx: float, cy: float, erx: float, ery: float) -> None:
        _draw_aa_ellipse(buf, size, cx, cy, erx, ery, ink)
        _draw_aa_ellipse(buf, size, cx - erx * 0.28, cy + ery * 0.30, erx * 0.30, ery * 0.26, white)

    _draw_aa_ellipse(buf, size, size * 0.22, size * 0.41, size * 0.055, size * 0.030, blush)
    _draw_aa_ellipse(buf, size, size * 0.78, size * 0.41, size * 0.055, size * 0.030, blush)

    if state == "neutral":
        _expressive_eye(lx, ey, size * 0.052, size * 0.070)
        _expressive_eye(rx, ey, size * 0.052, size * 0.070)
        _draw_aa_capsule(buf, size, lx - 24, ey + 60, lx + 22, ey + 64, 8.0, ink)
        _draw_aa_capsule(buf, size, rx - 22, ey + 64, rx + 24, ey + 60, 8.0, ink)
        _draw_aa_capsule(buf, size, size * 0.43, my, size * 0.57, my, 7.5, ink)
    elif state == "happy":
        _draw_aa_capsule(buf, size, lx - 28, ey - 8, lx, ey + 20, 10.0, ink)
        _draw_aa_capsule(buf, size, lx, ey + 20, lx + 28, ey - 8, 10.0, ink)
        _draw_aa_capsule(buf, size, rx - 28, ey - 8, rx, ey + 20, 10.0, ink)
        _draw_aa_capsule(buf, size, rx, ey + 20, rx + 28, ey - 8, 10.0, ink)
        _draw_aa_capsule(buf, size, size * 0.38, my + 8, size * 0.50, my - 16, 9.0, ink)
        _draw_aa_capsule(buf, size, size * 0.50, my - 16, size * 0.62, my + 8, 9.0, ink)
    elif state == "cheer":
        _expressive_eye(lx, ey + 6, size * 0.056, size * 0.076)
        _expressive_eye(rx, ey + 6, size * 0.056, size * 0.076)
        _draw_aa_capsule(buf, size, lx - 26, ey + 66, lx + 24, ey + 76, 8.5, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 76, rx + 26, ey + 66, 8.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 2, size * 0.140, size * 0.105, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 18, size * 0.105, size * 0.064, mouth_red)
        _draw_aa_ellipse(buf, size, size * 0.50, my + 22, size * 0.105, size * 0.025, white)
    elif state == "awkward":
        _expressive_eye(lx, ey, size * 0.044, size * 0.056)
        _expressive_eye(rx, ey, size * 0.044, size * 0.056)
        _draw_aa_capsule(buf, size, lx - 24, ey + 44, lx + 24, ey + 62, 8.0, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 62, rx + 24, ey + 44, 8.0, ink)
        _draw_aa_capsule(buf, size, size * 0.38, my, size * 0.50, my + 14, 8.0, ink)
        _draw_aa_capsule(buf, size, size * 0.50, my + 14, size * 0.62, my - 6, 8.0, ink)
        _draw_aa_ellipse(buf, size, size * 0.80, size * 0.70, 12.0, 20.0, sweat)
    elif state == "panic":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.092, size * 0.108, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.092, size * 0.108, ink)
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.078, size * 0.094, white)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.078, size * 0.094, white)
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.026, size * 0.034, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.026, size * 0.034, ink)
        _draw_aa_capsule(buf, size, lx - 28, ey + 74, lx + 26, ey + 88, 8.5, ink)
        _draw_aa_capsule(buf, size, rx - 26, ey + 88, rx + 28, ey + 74, 8.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 4, size * 0.115, size * 0.125, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 18, size * 0.082, size * 0.074, mouth_red)
    elif state == "shock":
        _expressive_eye(lx, ey, size * 0.062, size * 0.082)
        _expressive_eye(rx, ey, size * 0.062, size * 0.082)
        _draw_aa_capsule(buf, size, lx - 26, ey + 76, lx + 24, ey + 82, 8.0, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 82, rx + 26, ey + 76, 8.0, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 4, size * 0.072, size * 0.100, ink)
    elif state == "confident":
        _expressive_eye(lx, ey, size * 0.056, size * 0.074)
        _expressive_eye(rx, ey, size * 0.056, size * 0.074)
        _draw_aa_capsule(buf, size, lx - 28, ey + 64, lx + 26, ey + 50, 8.5, ink)
        _draw_aa_capsule(buf, size, rx - 26, ey + 50, rx + 28, ey + 64, 8.5, ink)
        _draw_aa_capsule(buf, size, size * 0.37, my + 8, size * 0.50, my - 15, 8.5, ink)
        _draw_aa_capsule(buf, size, size * 0.50, my - 15, size * 0.65, my + 12, 8.5, ink)
    else:
        raise ValueError(f"Unknown expression state: {state!r}")

    img.pixels.foreach_set(buf)
    if hasattr(img, "pack"):
        try:
            img.pack()
        except Exception:
            pass
    return img


def _make_face_material(state: str) -> bpy.types.Material:
    mat_name = f"CleanFaceMatV2_{state}"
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
    return mat


def _link_to(obj: bpy.types.Object, coll: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def _smooth(obj: bpy.types.Object, subsurf_level: int = 0) -> None:
    if obj.type != "MESH" or obj.data is None:
        return
    for poly in obj.data.polygons:
        poly.use_smooth = True
    if subsurf_level > 0:
        mod = obj.modifiers.new(name="SmoothSubsurf", type="SUBSURF")
        mod.levels = subsurf_level
        mod.render_levels = subsurf_level


def _make_pivot(name: str, location: tuple, parent: bpy.types.Object, coll: bpy.types.Collection) -> bpy.types.Object:
    empty = bpy.data.objects.new(name, None)
    empty.empty_display_type = "PLAIN_AXES"
    empty.empty_display_size = 0.05
    coll.objects.link(empty)
    empty.location = location
    empty.parent = parent
    return empty


def _make_sculpted_hoodie_torso(
    name: str,
    s: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float,
) -> bpy.types.Object:
    segs = 20
    bm = bmesh.new()
    rings: list[list] = []
    for zn, rxn, ryn in _TORSO_PROFILE:
        z, rx, ry = zn * s, rxn * s, ryn * s
        ring = []
        for i in range(segs):
            ang = (math.tau * i) / segs
            ca, sa = math.cos(ang), math.sin(ang)
            x = rx * math.copysign(abs(ca) ** 0.88, ca)
            y = ry * math.copysign(abs(sa) ** 0.88, sa)
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    for r in range(len(rings) - 1):
        r0, r1 = rings[r], rings[r + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))

    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    obj.data.materials.append(mat)
    _smooth(obj, subsurf_level=1)
    if outline_thickness > 0:
        add_outline(obj, thickness=outline_thickness)
    obj.parent = parent
    obj.location = (0.0, 0.0, 0.0)
    return obj


def _make_capsule_limb(
    name: str,
    location: tuple,
    r_top: float,
    r_bot: float,
    length: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float = 0.0075,
    segs: int = 16,
) -> bpy.types.Object:
    bm = bmesh.new()
    half_cyl = max(0.005, (length - r_top - r_bot) * 0.5)
    cap_rings = 4
    ring_specs: list[tuple[float, float]] = []

    for k in range(1, cap_rings + 1):
        phi = -math.pi * 0.5 + (math.pi * 0.5) * (k / cap_rings)
        ring_specs.append((-half_cyl + r_bot * math.sin(phi), r_bot * math.cos(phi)))
    for k in range(0, cap_rings):
        phi = (math.pi * 0.5) * (k / cap_rings)
        ring_specs.append((half_cyl + r_top * math.sin(phi), r_top * math.cos(phi)))

    bot_pole = bm.verts.new((0.0, 0.0, -half_cyl - r_bot))
    top_pole = bm.verts.new((0.0, 0.0, half_cyl + r_top))

    rings: list[list] = []
    for z, r in ring_specs:
        ring = []
        for i in range(segs):
            ang = (math.tau * i) / segs
            ring.append(bm.verts.new((r * math.cos(ang), r * math.sin(ang), z)))
        rings.append(ring)

    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((bot_pole, rings[0][ni], rings[0][i]))
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((rings[-1][i], rings[-1][ni], top_pole))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    obj.data.materials.append(mat)
    _smooth(obj)
    if outline_thickness > 0:
        add_outline(obj, thickness=outline_thickness)
    obj.parent = parent
    obj.location = location
    return obj


def _make_curved_face_patch(
    name: str,
    s: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
) -> bpy.types.Object:
    """Analytical curved spherical decal hugging 4.5mm outside the front head ellipsoid (zero cheek detachment at 3/4 angles)."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    nx, nz = 10, 10
    rx = 0.196 * s + 0.0045 * s
    ry = 0.184 * s + 0.0045 * s
    rz = 0.204 * s + 0.0045 * s
    z_center = 0.196 * s
    max_theta = math.radians(40.0)
    max_phi = math.radians(36.0)

    grid: list[list] = []
    for iz in range(nz + 1):
        v = iz / nz
        phi = (v - 0.5) * 2.0 * max_phi
        cp, sp = math.cos(phi), math.sin(phi)
        row = []
        for ix in range(nx + 1):
            u = ix / nx
            theta = (u - 0.5) * 2.0 * max_theta
            x = rx * math.sin(theta) * cp
            y = -ry * math.cos(theta) * cp
            z = z_center + rz * sp
            row.append(bm.verts.new((x, y, z)))
        grid.append(row)

    for iz in range(nz):
        for ix in range(nx):
            face = bm.faces.new((grid[iz][ix], grid[iz][ix + 1], grid[iz + 1][ix + 1], grid[iz + 1][ix]))
            uvs = (
                (ix / nx, iz / nz),
                ((ix + 1) / nx, iz / nz),
                ((ix + 1) / nx, (iz + 1) / nz),
                (ix / nx, (iz + 1) / nz),
            )
            for loop, uv in zip(face.loops, uvs):
                loop[uv_layer].uv = uv

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    obj.data.materials.append(mat)
    _smooth(obj)
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    obj.parent = parent
    obj.location = (0.0, 0.0, 0.0)
    return obj


def _make_curved_hoodie_logo(
    name: str,
    s: float,
    size: float,
    z_center: float,
    is_back: bool,
    logo_mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    offset: float = 0.0044,
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    nx, nz = 10, 10
    half = size * 0.5
    sign_y = 1.0 if is_back else -1.0
    exp_inv = 2.0 / 0.88

    grid_verts: list[list] = []
    for iz in range(nz + 1):
        v = iz / nz
        z_local = z_center - half + size * v
        z_norm = z_local / max(s, 1e-6)
        rx_n, ry_n = _eval_torso_radii(z_norm)
        rx, ry = rx_n * s, ry_n * s
        row = []
        for ix in range(nx + 1):
            u = ix / nx
            x_local = (half - size * u) if is_back else (-half + size * u)
            ratio = min(0.95, abs(x_local) / max(rx, 1e-5))
            y_surf = ry * ((1.0 - (ratio ** exp_inv)) ** (0.88 * 0.5))
            y_local = sign_y * (y_surf + offset * s)
            row.append(bm.verts.new((x_local, y_local, z_local)))
        grid_verts.append(row)

    for iz in range(nz):
        for ix in range(nx):
            v00 = grid_verts[iz][ix]
            v10 = grid_verts[iz][ix + 1]
            v11 = grid_verts[iz + 1][ix + 1]
            v01 = grid_verts[iz + 1][ix]
            face = bm.faces.new((v00, v10, v11, v01))
            uvs = (
                (ix / nx, iz / nz),
                ((ix + 1) / nx, iz / nz),
                ((ix + 1) / nx, (iz + 1) / nz),
                (ix / nx, (iz + 1) / nz),
            )
            for loop, uv in zip(face.loops, uvs):
                loop[uv_layer].uv = uv

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    obj.data.materials.append(logo_mat)
    _smooth(obj)
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    obj.parent = parent
    obj.location = (0.0, 0.0, 0.0)
    return obj


def _make_hair_lock(
    name: str,
    root_pt: tuple[float, float, float],
    tip_pt: tuple[float, float, float],
    mid_bend: tuple[float, float, float],
    base_r: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_t: float,
    segs: int = 10,
    rings: int = 6,
) -> bpy.types.Object:
    """Analytical quadratic-Bezier sculpted hair lock from explicit scalp root to outward tip (never pokes into skull)."""
    p0 = Vector(root_pt)
    p2 = Vector(tip_pt)
    p1 = (p0 + p2) * 0.5 + Vector(mid_bend)

    chord = p2 - p0
    if chord.length < 1e-5:
        chord = Vector((0.0, 0.0, 1.0))
    else:
        chord.normalize()
    ref = Vector((0.0, 0.0, 1.0)) if abs(chord.z) < 0.85 else Vector((1.0, 0.0, 0.0))

    bm = bmesh.new()
    ring_verts: list[list] = []
    for k in range(rings):
        t = k / float(rings)
        pos = ((1.0 - t) ** 2) * p0 + 2.0 * (1.0 - t) * t * p1 + (t ** 2) * p2
        tan = 2.0 * (1.0 - t) * (p1 - p0) + 2.0 * t * (p2 - p1)
        if tan.length < 1e-6:
            tan = chord
        else:
            tan.normalize()
        side = tan.cross(ref)
        if side.length < 1e-6:
            side = tan.cross(Vector((0.0, 1.0, 0.0)))
        side.normalize()
        binorm = side.cross(tan).normalized()

        # Sleek slightly flattened anime lock taper
        r = base_r * max(0.08, (1.0 - t) ** 0.72)
        if k == 0:
            r *= 0.88
        ring = []
        for i in range(segs):
            ang = (math.tau * i) / segs
            offset_v = side * (r * 1.15 * math.cos(ang)) + binorm * (r * 0.78 * math.sin(ang))
            ring.append(bm.verts.new(pos + offset_v))
        ring_verts.append(ring)

    root_cap = bm.verts.new(p0)
    tip_cap = bm.verts.new(p2)

    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((root_cap, ring_verts[0][ni], ring_verts[0][i]))
    for k in range(rings - 1):
        r0, r1 = ring_verts[k], ring_verts[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((ring_verts[-1][i], ring_verts[-1][ni], tip_cap))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    obj.data.materials.append(mat)
    _smooth(obj)
    if outline_t > 0:
        add_outline(obj, thickness=outline_t)
    obj.parent = parent
    obj.location = (0.0, 0.0, 0.0)
    return obj


def _make_tailored_box(
    name: str,
    location: tuple,
    dims: tuple[float, float, float],
    bevel_width: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float = 0.008,
    subsurf: int = 1,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link_to(obj, coll)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    bev = obj.modifiers.new(name="TailorBevel", type="BEVEL")
    bev.width = bevel_width
    bev.segments = 3
    bev.use_clamp_overlap = True
    _smooth(obj, subsurf_level=subsurf)
    if outline_thickness > 0:
        add_outline(obj, thickness=outline_thickness)
    obj.parent = parent
    obj.location = location
    return obj


def _make_sphere_part(
    name: str,
    location: tuple,
    scale: tuple,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float = 0.0085,
    segments: int = 18,
    rings: int = 12,
    subsurf: int = 0,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings, radius=0.5, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link_to(obj, coll)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    _smooth(obj, subsurf_level=subsurf)
    if outline_thickness > 0:
        add_outline(obj, thickness=outline_thickness)
    obj.parent = parent
    obj.location = location
    return obj


def _build_hair(
    name: str,
    style: str,
    s: float,
    hair_mat: bpy.types.Material,
    head_pivot: bpy.types.Object,
    coll: bpy.types.Collection,
    hair_var: float = 0.0,
) -> None:
    """Build unique Hero signature windswept-crest hairstyle or 12 distinct varied crowd hairstyles."""
    outline_t = 0.0072 * s
    vmul = 1.0 + 0.06 * hair_var
    mirror = -1.0 if hair_var < -0.35 else 1.0

    def _sc(pt: tuple[float, float, float]) -> tuple[float, float, float]:
        return (pt[0] * s, pt[1] * s, pt[2] * s)

    if style in ("hero_signature", "spiky_tuft"):
        # Snug smooth crown cap hugging top & upper-back of head
        _make_sphere_part(
            f"{name}_HairCap",
            (0.0, 0.022 * s, 0.282 * s),
            (0.414 * s, 0.388 * s, 0.280 * s),
            hair_mat,
            head_pivot,
            coll,
            outline_thickness=outline_t,
            segments=20,
            rings=14,
        )
        # Asymmetric swept layered bangs curving cleanly OUTSIDE forehead above eyebrows (Z >= 0.280)
        bang_specs = (
            ((-0.090, -0.090, 0.372), (-0.160, -0.172, 0.282), (-0.024, -0.044, 0.012), 0.046),
            ((-0.040, -0.110, 0.386), (0.055, -0.195, 0.288), (0.008, -0.052, 0.016), 0.052),
            ((0.042, -0.108, 0.382), (0.140, -0.180, 0.284), (0.022, -0.045, 0.012), 0.046),
            ((0.105, -0.080, 0.365), (0.188, -0.138, 0.272), (0.026, -0.036, 0.008), 0.038),
        )
        for idx, (r_pt, t_pt, b_pt, rad) in enumerate(bang_specs):
            _make_hair_lock(f"{name}_HeroBang_{idx}", _sc(r_pt), _sc(t_pt), _sc(b_pt), rad * s, hair_mat, head_pivot, coll, outline_t * 0.8)

        # Signature windswept protagonist double-crest wave on top crown (iconic front & back silhouette!)
        _make_hair_lock(f"{name}_HeroCrestMain", _sc((-0.020, -0.030, 0.392)), _sc((0.145, 0.055, 0.495)), _sc((0.020, -0.020, 0.048)), 0.054 * s, hair_mat, head_pivot, coll, outline_t * 0.85)
        _make_hair_lock(f"{name}_HeroCrestSub", _sc((-0.058, 0.020, 0.388)), _sc((-0.155, 0.072, 0.460)), _sc((-0.022, 0.012, 0.036)), 0.042 * s, hair_mat, head_pivot, coll, outline_t * 0.80)

        # Clean tapered sideburns + outward-curving nape flicks for stylish back view
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_hair_lock(f"{name}_Sideburn_{side}", _sc((sx * 0.184, -0.012, 0.268)), _sc((sx * 0.194, -0.052, 0.145)), _sc((sx * 0.022, -0.014, 0.0)), 0.030 * s, hair_mat, head_pivot, coll, outline_t * 0.72)
            _make_hair_lock(f"{name}_NapeFlick_{side}", _sc((sx * 0.095, 0.148, 0.192)), _sc((sx * 0.148, 0.208, 0.112)), _sc((sx * 0.022, 0.026, -0.004)), 0.036 * s, hair_mat, head_pivot, coll, outline_t * 0.75)
        _make_hair_lock(f"{name}_NapeCenter", _sc((0.0, 0.166, 0.188)), _sc((0.0, 0.228, 0.105)), _sc((0.0, 0.030, -0.004)), 0.042 * s, hair_mat, head_pivot, coll, outline_t * 0.75)

    elif style == "messy_sweep":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.02 * s, 0.28 * s), (0.41 * s * vmul, 0.385 * s, 0.272 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        for idx, (rx, tx, tz) in enumerate(((-0.08, -0.02, 0.295), (0.0, 0.08, 0.290), (0.08, 0.16, 0.285))):
            _make_hair_lock(f"{name}_MS_{idx}", _sc((mirror * rx, -0.10, 0.375)), _sc((mirror * tx, -0.188, tz)), _sc((0.0, -0.042, 0.012)), 0.044 * s, hair_mat, head_pivot, coll, outline_t * 0.75)

    elif style == "bowl_bob":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.024 * s, 0.258 * s), (0.425 * s * vmul, 0.398 * s, 0.325 * s), hair_mat, head_pivot, coll, outline_t, 18, 12)
        _make_tailored_box(f"{name}_HBangs", (0.0, -0.125 * s, 0.314 * s), (0.315 * s, 0.135 * s, 0.092 * s), 0.025 * s, hair_mat, head_pivot, coll, outline_t * 0.75, 0)

    elif style == "side_part":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.020 * s, 0.280 * s), (0.405 * s, 0.382 * s, 0.268 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        _make_sphere_part(f"{name}_HSweep", (mirror * -0.068 * s, -0.112 * s, 0.332 * s), (0.26 * s * vmul, 0.16 * s, 0.115 * s), hair_mat, head_pivot, coll, outline_t * 0.75, 14, 10)

    elif style == "curly_afro":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.022 * s, 0.285 * s), (0.415 * s, 0.390 * s, 0.280 * s), hair_mat, head_pivot, coll, outline_t, 14, 10)
        puffs = ((-0.16, -0.03, 0.33), (-0.07, -0.09, 0.37), (0.06, -0.09, 0.38), (0.16, -0.03, 0.33), (-0.12, 0.09, 0.36), (0.12, 0.09, 0.36), (0.0, 0.02, 0.41))
        for idx, (ox, oy, oz) in enumerate(puffs):
            _make_sphere_part(f"{name}_HPuff_{idx}", (ox * s, oy * s, oz * s), (0.145 * s * vmul, 0.145 * s, 0.145 * s), hair_mat, head_pivot, coll, outline_t * 0.7, 10, 8)

    elif style == "twin_buns":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.022 * s, 0.275 * s), (0.405 * s, 0.382 * s, 0.268 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_sphere_part(f"{name}_HBun_{side}", (sx * 0.205 * s, 0.03 * s, 0.345 * s), (0.142 * s * vmul, 0.142 * s, 0.142 * s), hair_mat, head_pivot, coll, outline_t * 0.8, 12, 8)

    elif style == "high_ponytail":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.022 * s, 0.278 * s), (0.408 * s, 0.385 * s, 0.270 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        _make_hair_lock(f"{name}_Pony", _sc((0.0, 0.162, 0.338)), _sc((0.0, 0.318, 0.165)), _sc((0.0, 0.088, 0.056)), 0.064 * s * vmul, hair_mat, head_pivot, coll, outline_t * 0.8)

    elif style == "buzz_fade":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.015 * s, 0.305 * s), (0.375 * s, 0.355 * s, 0.215 * s * vmul), hair_mat, head_pivot, coll, outline_t, 16, 10)

    elif style == "long_wavy":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.025 * s, 0.270 * s), (0.415 * s, 0.392 * s, 0.295 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_capsule_limb(f"{name}_SideLock_{side}", (sx * 0.190 * s, 0.01 * s, 0.155 * s), 0.048 * s, 0.036 * s, 0.24 * s * vmul, hair_mat, head_pivot, coll, outline_t * 0.75, 10)
        _make_tailored_box(f"{name}_BackDrape", (0.0, 0.162 * s, 0.165 * s), (0.32 * s, 0.095 * s, 0.24 * s), 0.032 * s, hair_mat, head_pivot, coll, outline_t * 0.75, 0)

    elif style == "pompadour":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.020 * s, 0.285 * s), (0.395 * s, 0.375 * s, 0.255 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        wave = _make_tailored_box(f"{name}_PompWave", (0.0, -0.075 * s, 0.390 * s), (0.21 * s, 0.25 * s * vmul, 0.125 * s), 0.042 * s, hair_mat, head_pivot, coll, outline_t * 0.85, 1)
        wave.rotation_euler = (math.radians(-18.0), 0.0, 0.0)

    elif style == "top_knot":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.018 * s, 0.285 * s), (0.398 * s, 0.375 * s, 0.255 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        _make_sphere_part(f"{name}_TopBun", (0.0, 0.055 * s, 0.435 * s), (0.145 * s * vmul, 0.145 * s, 0.135 * s), hair_mat, head_pivot, coll, outline_t * 0.8, 12, 8)

    elif style == "wavy_part":
        _make_sphere_part(f"{name}_HDome", (0.0, 0.022 * s, 0.278 * s), (0.410 * s, 0.388 * s, 0.272 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_hair_lock(f"{name}_Curtain_{side}", _sc((sx * 0.045, -0.115, 0.378)), _sc((sx * 0.175, -0.158, 0.265)), _sc((sx * 0.032, -0.042, 0.012)), 0.046 * s * vmul, hair_mat, head_pivot, coll, outline_t * 0.75)

    else:  # fluffy_crop
        _make_sphere_part(f"{name}_HDome", (0.0, 0.022 * s, 0.282 * s), (0.410 * s, 0.385 * s, 0.270 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        for idx, (ox, oy, oz) in enumerate(((-0.11, -0.10, 0.35), (0.0, -0.12, 0.365), (0.11, -0.10, 0.35), (0.0, 0.0, 0.395))):
            _make_sphere_part(f"{name}_Crop_{idx}", (ox * s, oy * s, oz * s), (0.145 * s * vmul, 0.135 * s, 0.115 * s), hair_mat, head_pivot, coll, outline_t * 0.72, 10, 8)


def _build_glasses(name: str, s: float, head_pivot: bpy.types.Object, coll: bpy.types.Collection, square: bool = False) -> None:
    frame_mat = make_outline_mat(f"{name}_GlassesFrame", "#111622")
    gy = -(0.188 * s + 0.015 * s)
    gz = 0.210 * s
    for side, sx in (("L", -1.0), ("R", 1.0)):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.048 * s,
            minor_radius=0.0065 * s,
            major_segments=4 if square else 18,
            minor_segments=6,
            location=(0.0, 0.0, 0.0),
        )
        rim = bpy.context.active_object
        rim.name = f"{name}_GlassRim_{side}"
        _link_to(rim, coll)
        rim.data.materials.append(frame_mat)
        rim.parent = head_pivot
        rim.location = (sx * 0.066 * s, gy, gz)
        rim.rotation_euler = (math.radians(90.0), math.radians(45.0 if square else 0.0), 0.0)

    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.0055 * s, depth=0.038 * s, location=(0.0, 0.0, 0.0))
    bridge = bpy.context.active_object
    bridge.name = f"{name}_GlassBridge"
    _link_to(bridge, coll)
    bridge.data.materials.append(frame_mat)
    bridge.parent = head_pivot
    bridge.location = (0.0, gy, gz)
    bridge.rotation_euler = (0.0, math.radians(90.0), 0.0)


def _build_mustache(name: str, s: float, hair_mat: bpy.types.Material, head_pivot: bpy.types.Object, coll: bpy.types.Collection) -> None:
    gy = -(0.184 * s + 0.014 * s)
    gz = 0.155 * s
    for side, sx in (("L", -1.0), ("R", 1.0)):
        stache = _make_sphere_part(f"{name}_Stache_{side}", (sx * 0.032 * s, gy, gz), (0.072 * s, 0.032 * s, 0.032 * s), hair_mat, head_pivot, coll, 0.005 * s, 10, 8)
        stache.rotation_euler = (0.0, math.radians(sx * 16.0), 0.0)


def create_character(
    name: str,
    height: float = 1.25,
    shirt_hex: str = "#34D87A",
    pants_hex: str = "#35507A",
    hair_hex: str = "#1A1E2B",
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
) -> dict:
    """Create a sculpted, slender stylized character rig with curved face decals, unique hair & curved hoodie logo."""
    coll = bpy.data.collections.new(f"Char_{name}")
    bpy.context.scene.collection.children.link(coll)

    s = float(height) / 1.25
    outline_t = 0.008 * s

    skin_mat = make_toon_mat(
        f"{name}_Skin",
        skin_hex,
        "#CBD6E8" if skin_hex.upper() == "#FFFFFF" else _darken_hex(skin_hex, 0.84),
        threshold=0.33,
        softness=0.14,
    )
    shirt_mat = make_toon_mat(f"{name}_Shirt", shirt_hex, _darken_hex(shirt_hex, 0.68), threshold=0.34, softness=0.10)
    pocket_mat = make_toon_mat(f"{name}_Pocket", _darken_hex(shirt_hex, 0.90), _darken_hex(shirt_hex, 0.62), threshold=0.34, softness=0.10)
    pants_mat = make_toon_mat(f"{name}_Pants", pants_hex, _darken_hex(pants_hex, 0.65), threshold=0.35, softness=0.10)
    hair_mat = make_toon_mat(f"{name}_Hair", hair_hex, _darken_hex(hair_hex, 0.60), threshold=0.35, softness=0.10)
    shoe_mat = make_toon_mat(f"{name}_Shoe", shoe_hex, _darken_hex(shoe_hex, 0.65), threshold=0.36, softness=0.10)
    sole_mat = make_toon_mat(f"{name}_Sole", "#F8FAFC", "#CBD5E1", threshold=0.38, softness=0.10)
    string_mat = make_toon_mat(f"{name}_String", "#F8FAFC", "#CBD5E1", threshold=0.38, softness=0.10)

    root = bpy.data.objects.new(f"{name}_Root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 0.16 * s
    coll.objects.link(root)
    root.location = location

    hip = _make_pivot(f"{name}_Hip", (0.0, 0.0, 0.49 * s), root, coll)
    _make_sculpted_hoodie_torso(f"{name}_Torso", s, shirt_mat, hip, coll, outline_t)

    if has_hoodie:
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.122 * s,
            minor_radius=0.017 * s,
            major_segments=20,
            minor_segments=8,
            location=(0.0, 0.0, 0.0),
        )
        hem = bpy.context.active_object
        hem.name = f"{name}_HoodieHem"
        hem.scale = (1.16, 0.74, 1.0)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _link_to(hem, coll)
        hem.data.materials.append(pocket_mat)
        _smooth(hem)
        add_outline(hem, thickness=outline_t * 0.65)
        hem.parent = hip
        hem.location = (0.0, 0.0, 0.015 * s)

        _make_tailored_box(
            f"{name}_Pocket",
            (0.0, -0.078 * s, 0.086 * s),
            (0.175 * s, 0.036 * s, 0.098 * s),
            bevel_width=0.014 * s,
            mat=pocket_mat,
            parent=hip,
            coll=coll,
            outline_thickness=outline_t * 0.6,
            subsurf=0,
        )
        hood = _make_tailored_box(
            f"{name}_DrapedHood",
            (0.0, 0.084 * s, 0.348 * s),
            (0.215 * s, 0.068 * s, 0.092 * s),
            bevel_width=0.024 * s,
            mat=shirt_mat,
            parent=hip,
            coll=coll,
            outline_thickness=outline_t * 0.8,
            subsurf=1,
        )
        hood.rotation_euler = (math.radians(-16.0), 0.0, 0.0)

        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.082 * s,
            minor_radius=0.024 * s,
            major_segments=18,
            minor_segments=8,
            location=(0.0, 0.0, 0.0),
        )
        collar = bpy.context.active_object
        collar.name = f"{name}_HoodCollar"
        _link_to(collar, coll)
        collar.data.materials.append(shirt_mat)
        _smooth(collar)
        add_outline(collar, thickness=outline_t * 0.65)
        collar.parent = hip
        collar.location = (0.0, 0.008 * s, 0.384 * s)
        collar.rotation_euler = (math.radians(10.0), 0.0, 0.0)

        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_capsule_limb(
                f"{name}_Drawstring_{side}",
                (sx * 0.056 * s, -0.092 * s, 0.336 * s),
                0.006 * s,
                0.006 * s,
                0.072 * s,
                string_mat,
                hip,
                coll,
                outline_thickness=outline_t * 0.3,
                segs=8,
            )

    if logo_path is not None:
        logo_mat = make_logo_decal_mat(f"{name}_HoodieLogoMat", logo_path)
        if logo_mat is not None:
            _make_curved_hoodie_logo(
                f"{name}_BackLogo",
                s=s,
                size=0.228 * s,
                z_center=0.176 * s,
                is_back=True,
                logo_mat=logo_mat,
                parent=hip,
                coll=coll,
                offset=0.0044,
            )
            _make_curved_hoodie_logo(
                f"{name}_FrontLogo",
                s=s,
                size=0.145 * s,
                z_center=0.224 * s,
                is_back=False,
                logo_mat=logo_mat,
                parent=hip,
                coll=coll,
                offset=0.0044,
            )

    if has_belt:
        belt_mat = make_toon_mat(f"{name}_Belt", "#F59E0B", "#B45309", threshold=0.38)
        _make_tailored_box(f"{name}_BeltMesh", (0.0, 0.0, 0.03 * s), (0.295 * s, 0.185 * s, 0.065 * s), 0.015 * s, belt_mat, hip, coll, outline_t * 0.75, 0)
        buckle_mat = make_emission_mat(f"{name}_Buckle", "#FDE047", strength=1.2)
        _make_tailored_box(f"{name}_BeltBuckle", (0.0, -0.095 * s, 0.03 * s), (0.085 * s, 0.03 * s, 0.065 * s), 0.008 * s, buckle_mat, hip, coll, outline_t * 0.45, 0)

    head_pivot = _make_pivot(f"{name}_HeadPivot", (0.0, 0.0, 0.388 * s), hip, coll)
    head = _make_sphere_part(
        f"{name}_Head",
        (0.0, 0.0, 0.200 * s),
        (0.392 * s, 0.368 * s, 0.408 * s),
        skin_mat,
        head_pivot,
        coll,
        outline_thickness=outline_t,
        segments=24,
        rings=16,
        subsurf=1,
    )

    _build_hair(name, hair_style, s, hair_mat, head_pivot, coll, hair_var=hair_var)
    if has_glasses:
        _build_glasses(name, s, head_pivot, coll, square=square_glasses)
    if has_mustache:
        _build_mustache(name, s, hair_mat, head_pivot, coll)

    # Analytical curved spherical face decals (flush at 4.5mm across curved cheeks from every camera angle)
    face_planes: dict[str, bpy.types.Object] = {}
    states_to_build = (single_expression,) if single_expression else EXPRESSION_STATES
    for state in states_to_build:
        patch = _make_curved_face_patch(f"{name}_Face_{state}", s, _make_face_material(state), head_pivot, coll)
        visible = state == (single_expression or "neutral")
        patch.hide_render = not visible
        patch.hide_viewport = not visible
        face_planes[state] = patch

    pivots = {"root": root, "hip": hip, "head": head_pivot}
    for side, sx in (("L", -1.0), ("R", 1.0)):
        sh_piv = _make_pivot(f"{name}_Shoulder_{side}", (sx * 0.155 * s, 0.0, 0.330 * s), hip, coll)
        _make_capsule_limb(f"{name}_UpperArm_{side}", (0.0, 0.0, -0.078 * s), 0.041 * s, 0.036 * s, 0.195 * s, shirt_mat, sh_piv, coll, outline_t * 0.78)
        el_piv = _make_pivot(f"{name}_Elbow_{side}", (0.0, 0.0, -0.155 * s), sh_piv, coll)
        _make_capsule_limb(f"{name}_LowerArm_{side}", (0.0, 0.0, -0.072 * s), 0.036 * s, 0.031 * s, 0.182 * s, shirt_mat, el_piv, coll, outline_t * 0.78)
        _make_sphere_part(f"{name}_Hand_{side}", (0.0, 0.0, -0.152 * s), (0.074 * s, 0.068 * s, 0.078 * s), skin_mat, el_piv, coll, outline_t * 0.7, 14, 10)
        if has_red_bracelet and side == "R":
            red_mat = make_emission_mat(f"{name}_RedBracelet", "#EF4444", strength=1.35)
            _make_capsule_limb(f"{name}_Bracelet_{side}", (0.0, 0.0, -0.125 * s), 0.039 * s, 0.039 * s, 0.034 * s, red_mat, el_piv, coll, outline_t * 0.4, 12)
        pivots[f"shoulder_{side.lower()}"] = sh_piv
        pivots[f"elbow_{side.lower()}"] = el_piv

    for side, sx in (("L", -1.0), ("R", 1.0)):
        leg_piv = _make_pivot(f"{name}_Hip_{side}", (sx * 0.066 * s, 0.0, 0.015 * s), hip, coll)
        _make_capsule_limb(f"{name}_UpperLeg_{side}", (0.0, 0.0, -0.115 * s), 0.046 * s, 0.042 * s, 0.275 * s, pants_mat, leg_piv, coll, outline_t * 0.80)
        kn_piv = _make_pivot(f"{name}_Knee_{side}", (0.0, 0.0, -0.225 * s), leg_piv, coll)
        _make_capsule_limb(f"{name}_LowerLeg_{side}", (0.0, 0.0, -0.105 * s), 0.042 * s, 0.037 * s, 0.255 * s, pants_mat, kn_piv, coll, outline_t * 0.80)
        _make_tailored_box(f"{name}_Shoe_{side}", (0.0, -0.032 * s, -0.228 * s), (0.092 * s, 0.172 * s, 0.066 * s), 0.022 * s, shoe_mat, kn_piv, coll, outline_t * 0.78, 0)
        _make_tailored_box(f"{name}_ShoeSole_{side}", (0.0, -0.034 * s, -0.258 * s), (0.098 * s, 0.180 * s, 0.024 * s), 0.008 * s, sole_mat, kn_piv, coll, outline_t * 0.45, 0)
        pivots[f"hip_{side.lower()}"] = leg_piv
        pivots[f"knee_{side.lower()}"] = kn_piv

    level_obj = None
    if level_text:
        level_obj = create_floating_level(
            str(level_text),
            location=(0.0, 0.0, 0.56 * s),
            color_hex="#FFFFFF",
            scale=0.30 * s,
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
