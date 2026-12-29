"""Slender 'In Your Shoes' stylized character rig with emerald-green hoodie & shrink-wrapped logo decal."""

from __future__ import annotations

import math
from pathlib import Path

import bpy

from .toon_materials import (
    add_outline,
    create_floating_level,
    make_emission_mat,
    make_logo_decal_mat,
    make_outline_mat,
    make_toon_mat,
)

EXPRESSION_STATES = ("neutral", "happy", "cheer", "awkward", "panic", "shock", "confident")
HAIR_STYLES = ("spiky_tuft", "bowl_bob", "side_part", "curly_puffs", "twin_buns", "fringe")

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_LOGO_CANDIDATES = (
    _REPO_ROOT / "trailer30" / "assets" / "kei_logo.png",
    _REPO_ROOT / "kei_logo.png",
)


def resolve_default_logo_path() -> Path | None:
    for p in _DEFAULT_LOGO_CANDIDATES:
        if p.is_file():
            return p
    return None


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
    """Clean, crisp 2D ink expression decals matching 'In Your Shoes'."""
    img_name = f"CleanFace512_{state}"
    existing = bpy.data.images.get(img_name)
    if existing is not None:
        return existing

    img = bpy.data.images.new(name=img_name, width=size, height=size, alpha=True)
    buf = [0.0] * (size * size * 4)

    ink = (0.04, 0.04, 0.06, 1.0)
    white = (1.0, 1.0, 1.0, 1.0)
    mouth_red = (0.76, 0.22, 0.28, 1.0)
    sweat = (0.35, 0.78, 1.0, 0.95)

    lx, rx = size * 0.34, size * 0.66
    ey = size * 0.56
    my = size * 0.31

    if state == "neutral":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.044, size * 0.062, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.044, size * 0.062, ink)
        _draw_aa_capsule(buf, size, lx - 22, ey + 56, lx + 20, ey + 60, 7.5, ink)
        _draw_aa_capsule(buf, size, rx - 20, ey + 60, rx + 22, ey + 56, 7.5, ink)
        _draw_aa_capsule(buf, size, size * 0.44, my, size * 0.56, my, 7.0, ink)
    elif state == "happy":
        _draw_aa_capsule(buf, size, lx - 26, ey - 8, lx, ey + 18, 9.0, ink)
        _draw_aa_capsule(buf, size, lx, ey + 18, lx + 26, ey - 8, 9.0, ink)
        _draw_aa_capsule(buf, size, rx - 26, ey - 8, rx, ey + 18, 9.0, ink)
        _draw_aa_capsule(buf, size, rx, ey + 18, rx + 26, ey - 8, 9.0, ink)
        _draw_aa_capsule(buf, size, size * 0.39, my + 8, size * 0.50, my - 14, 8.0, ink)
        _draw_aa_capsule(buf, size, size * 0.50, my - 14, size * 0.61, my + 8, 8.0, ink)
    elif state == "cheer":
        _draw_aa_ellipse(buf, size, lx, ey + 4, size * 0.048, size * 0.068, ink)
        _draw_aa_ellipse(buf, size, rx, ey + 4, size * 0.048, size * 0.068, ink)
        _draw_aa_capsule(buf, size, lx - 24, ey + 62, lx + 22, ey + 70, 7.5, ink)
        _draw_aa_capsule(buf, size, rx - 22, ey + 70, rx + 24, ey + 62, 7.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 2, size * 0.125, size * 0.095, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 18, size * 0.092, size * 0.055, mouth_red)
        _draw_aa_ellipse(buf, size, size * 0.50, my + 18, size * 0.092, size * 0.022, white)
    elif state == "awkward":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.040, size * 0.052, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.040, size * 0.052, ink)
        _draw_aa_capsule(buf, size, lx - 24, ey + 42, lx + 24, ey + 60, 7.5, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 60, rx + 24, ey + 42, 7.5, ink)
        _draw_aa_capsule(buf, size, size * 0.39, my, size * 0.50, my + 12, 7.5, ink)
        _draw_aa_capsule(buf, size, size * 0.50, my + 12, size * 0.61, my - 6, 7.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.80, size * 0.70, 12.0, 20.0, sweat)
    elif state == "panic":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.085, size * 0.100, white)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.085, size * 0.100, white)
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.028, size * 0.036, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.028, size * 0.036, ink)
        _draw_aa_capsule(buf, size, lx - 28, ey + 72, lx + 26, ey + 86, 8.0, ink)
        _draw_aa_capsule(buf, size, rx - 26, ey + 86, rx + 28, ey + 72, 8.0, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 4, size * 0.105, size * 0.115, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 18, size * 0.075, size * 0.068, mouth_red)
    elif state == "shock":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.056, size * 0.074, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.056, size * 0.074, ink)
        _draw_aa_capsule(buf, size, lx - 26, ey + 74, lx + 24, ey + 80, 7.5, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 80, rx + 26, ey + 74, 7.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 4, size * 0.068, size * 0.095, ink)
    elif state == "confident":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.046, size * 0.064, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.046, size * 0.064, ink)
        _draw_aa_capsule(buf, size, lx - 26, ey + 64, lx + 24, ey + 46, 8.0, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 46, rx + 26, ey + 64, 8.0, ink)
        _draw_aa_capsule(buf, size, size * 0.40, my + 4, size * 0.52, my - 12, 8.0, ink)
        _draw_aa_capsule(buf, size, size * 0.52, my - 12, size * 0.64, my + 12, 8.0, ink)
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
    mat_name = f"CleanFaceMat_{state}"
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

    links.new(tex.outputs["Alpha"], mix.inputs["Fac"])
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


def _make_capsule(
    name: str,
    location: tuple,
    radius: float,
    length: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float = 0.009,
    vertices: int = 16,
) -> bpy.types.Object:
    """Sleek uniform-width tube with gentle end bevel (zero lumpy sausage-pinching at joints)."""
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=length, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = name
    _link_to(obj, coll)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    bev = obj.modifiers.new(name="CapsuleBevel", type="BEVEL")
    bev.width = min(radius * 0.45, length * 0.22)
    bev.segments = 2
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(60.0)
    bev.use_clamp_overlap = True
    _smooth(obj)
    if outline_thickness > 0:
        add_outline(obj, thickness=outline_thickness)
    obj.parent = parent
    obj.location = location
    return obj


def _make_tailored_box(
    name: str,
    location: tuple,
    dims: tuple[float, float, float],
    bevel_width: float,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float = 0.010,
    subsurf: int = 1,
) -> bpy.types.Object:
    """Clean flat-front/flat-back tailored rounded block (slender hoodie / pocket / sneaker)."""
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
    outline_thickness: float = 0.010,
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
) -> None:
    """Clean stylized hair matching 'In Your Shoes' (snug top-back crown cap + neat V-tuft for Hero)."""
    outline_t = 0.0085 * s

    if style == "spiky_tuft":
        # Snug rounded top-crown black patch (matches video_1.mp4 00:16-00:30 Hero hair silhouette)
        _make_sphere_part(
            f"{name}_HairCrown",
            (0.0, 0.025 * s, 0.315 * s),
            (0.255 * s, 0.255 * s, 0.165 * s),
            hair_mat,
            head_pivot,
            coll,
            outline_thickness=outline_t,
            segments=18,
            rings=12,
        )
        # Sleek tapered front-top V-tuft sitting flush along the top forehead hairline
        bpy.ops.mesh.primitive_cone_add(vertices=12, radius1=0.052 * s, radius2=0.0, depth=0.115 * s, location=(0.0, 0.0, 0.0))
        tuft = bpy.context.active_object
        tuft.name = f"{name}_HairFrontTuft"
        _link_to(tuft, coll)
        tuft.data.materials.append(hair_mat)
        _smooth(tuft)
        add_outline(tuft, thickness=outline_t * 0.85)
        tuft.parent = head_pivot
        tuft.location = (0.0, -0.068 * s, 0.355 * s)
        tuft.rotation_euler = (math.radians(-68.0), 0.0, 0.0)
    elif style == "bowl_bob":
        _make_sphere_part(f"{name}_HairDome", (0.0, 0.022 * s, 0.255 * s), (0.405 * s, 0.385 * s, 0.310 * s), hair_mat, head_pivot, coll, outline_t, 18, 12)
        _make_tailored_box(f"{name}_HairBangs", (0.0, -0.115 * s, 0.305 * s), (0.31 * s, 0.14 * s, 0.095 * s), 0.025 * s, hair_mat, head_pivot, coll, outline_t * 0.8, 0)
    elif style == "side_part":
        _make_sphere_part(f"{name}_HairDome", (0.0, 0.020 * s, 0.275 * s), (0.395 * s, 0.375 * s, 0.265 * s), hair_mat, head_pivot, coll, outline_t, 18, 12)
        _make_sphere_part(f"{name}_HairSweep", (-0.065 * s, -0.105 * s, 0.320 * s), (0.24 * s, 0.16 * s, 0.11 * s), hair_mat, head_pivot, coll, outline_t * 0.8, 14, 10)
    elif style == "curly_puffs":
        _make_sphere_part(f"{name}_HairDome", (0.0, 0.025 * s, 0.270 * s), (0.395 * s, 0.375 * s, 0.270 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        for idx, (ox, oy, oz) in enumerate(((-0.14, -0.02, 0.32), (0.0, -0.05, 0.36), (0.14, -0.02, 0.32))):
            _make_sphere_part(f"{name}_HairPuff_{idx}", (ox * s, oy * s, oz * s), (0.14 * s, 0.14 * s, 0.14 * s), hair_mat, head_pivot, coll, outline_t * 0.75, 12, 8)
    elif style == "twin_buns":
        _make_sphere_part(f"{name}_HairDome", (0.0, 0.022 * s, 0.265 * s), (0.395 * s, 0.375 * s, 0.270 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_sphere_part(f"{name}_HairBun_{side}", (sx * 0.19 * s, 0.04 * s, 0.33 * s), (0.13 * s, 0.13 * s, 0.13 * s), hair_mat, head_pivot, coll, outline_t * 0.8, 12, 8)
    else:  # fringe
        _make_sphere_part(f"{name}_HairDome", (0.0, 0.022 * s, 0.270 * s), (0.395 * s, 0.375 * s, 0.265 * s), hair_mat, head_pivot, coll, outline_t, 16, 10)
        _make_tailored_box(f"{name}_HairFringe", (0.0, -0.12 * s, 0.32 * s), (0.28 * s, 0.12 * s, 0.085 * s), 0.02 * s, hair_mat, head_pivot, coll, outline_t * 0.75, 0)


def _build_glasses(name: str, s: float, head_pivot: bpy.types.Object, coll: bpy.types.Collection) -> None:
    frame_mat = make_outline_mat(f"{name}_GlassesFrame", "#0E1117")
    gy = -(0.184 * s + 0.016 * s)
    gz = 0.215 * s
    for side, sx in (("L", -1.0), ("R", 1.0)):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.046 * s,
            minor_radius=0.0065 * s,
            major_segments=18,
            minor_segments=6,
            location=(0.0, 0.0, 0.0),
        )
        rim = bpy.context.active_object
        rim.name = f"{name}_GlassRim_{side}"
        _link_to(rim, coll)
        rim.data.materials.append(frame_mat)
        rim.parent = head_pivot
        rim.location = (sx * 0.064 * s, gy, gz)
        rim.rotation_euler = (math.radians(90.0), 0.0, 0.0)

    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.0055 * s, depth=0.038 * s, location=(0.0, 0.0, 0.0))
    bridge = bpy.context.active_object
    bridge.name = f"{name}_GlassBridge"
    _link_to(bridge, coll)
    bridge.data.materials.append(frame_mat)
    bridge.parent = head_pivot
    bridge.location = (0.0, gy, gz)
    bridge.rotation_euler = (0.0, math.radians(90.0), 0.0)


def _attach_wrapped_logo(
    name: str,
    size: float,
    location: tuple[float, float, float],
    rotation_euler: tuple[float, float, float],
    logo_mat: bpy.types.Material,
    torso_obj: bpy.types.Object,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    offset: float,
) -> bpy.types.Object:
    """Create a subdivided decal grid shrink-wrapped flush onto the curved hoodie (zero floating corners/shadows)."""
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=6, y_subdivisions=6, size=size, location=(0.0, 0.0, 0.0))
    grid = bpy.context.active_object
    grid.name = name
    grid.rotation_euler = rotation_euler
    _link_to(grid, coll)
    grid.data.materials.clear()
    grid.data.materials.append(logo_mat)
    if hasattr(grid, "visible_shadow"):
        grid.visible_shadow = False
    grid.parent = parent
    grid.location = location

    sw = grid.modifiers.new(name="WrapToHoodie", type="SHRINKWRAP")
    sw.target = torso_obj
    sw.wrap_method = "NEAREST_SURFACEPOINT"
    sw.wrap_mode = "OUTSIDE_SURFACE"
    sw.offset = offset
    return grid


def create_character(
    name: str,
    height: float = 1.25,
    shirt_hex: str = "#38C976",
    pants_hex: str = "#35507A",
    hair_hex: str = "#1C1B20",
    skin_hex: str = "#FFFFFF",
    level_text: str = "900",
    has_red_bracelet: bool = False,
    has_belt: bool = False,
    hair_style: str = "spiky_tuft",
    has_glasses: bool = False,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    camera_obj: bpy.types.Object | None = None,
    shoe_hex: str = "#2D3748",
    has_hoodie: bool = True,
    logo_path: str | Path | None = None,
    single_expression: str | None = None,
) -> dict:
    """Create a slender, pleasing 'In Your Shoes' cartoon character rig with optional hoodie logo."""
    coll = bpy.data.collections.new(f"Char_{name}")
    bpy.context.scene.collection.children.link(coll)

    s = float(height) / 1.25
    outline_t = 0.009 * s

    skin_mat = make_toon_mat(f"{name}_Skin", skin_hex, "#DCE3EE" if skin_hex.upper() == "#FFFFFF" else _darken_hex(skin_hex, 0.85), threshold=0.35)
    shirt_mat = make_toon_mat(f"{name}_Shirt", shirt_hex, _darken_hex(shirt_hex, 0.68), threshold=0.35)
    pocket_mat = make_toon_mat(f"{name}_Pocket", _darken_hex(shirt_hex, 0.92), _darken_hex(shirt_hex, 0.62), threshold=0.35)
    pants_mat = make_toon_mat(f"{name}_Pants", pants_hex, _darken_hex(pants_hex, 0.66), threshold=0.36)
    hair_mat = make_toon_mat(f"{name}_Hair", hair_hex, _darken_hex(hair_hex, 0.58), threshold=0.36)
    shoe_mat = make_toon_mat(f"{name}_Shoe", shoe_hex, _darken_hex(shoe_hex, 0.66), threshold=0.38)
    sole_mat = make_toon_mat(f"{name}_Sole", "#F8FAFC", "#CBD5E1", threshold=0.40)
    string_mat = make_toon_mat(f"{name}_String", "#F8FAFC", "#CBD5E1", threshold=0.40)

    root = bpy.data.objects.new(f"{name}_Root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 0.16 * s
    coll.objects.link(root)
    root.location = location

    # Slender waist/hip pivot at Z = 0.49m (pleasing slender legs & balanced proportions)
    hip = _make_pivot(f"{name}_Hip", (0.0, 0.0, 0.49 * s), root, coll)

    # Tailored slender hoodie torso
    torso_obj = _make_tailored_box(
        f"{name}_Torso",
        (0.0, 0.0, 0.195 * s),
        (0.275 * s, 0.165 * s, 0.39 * s),
        bevel_width=0.042 * s,
        mat=shirt_mat,
        parent=hip,
        coll=coll,
        outline_thickness=outline_t,
        subsurf=1,
    )

    if has_hoodie:
        # Clean kangaroo pocket on lower front
        _make_tailored_box(
            f"{name}_Pocket",
            (0.0, -0.072 * s, 0.082 * s),
            (0.175 * s, 0.040 * s, 0.100 * s),
            bevel_width=0.012 * s,
            mat=pocket_mat,
            parent=hip,
            coll=coll,
            outline_thickness=outline_t * 0.65,
            subsurf=0,
        )
        # Sleek draped hood resting cleanly on upper back shoulders (leaves mid-back clear for logo)
        hood = _make_tailored_box(
            f"{name}_DrapedHood",
            (0.0, 0.088 * s, 0.338 * s),
            (0.22 * s, 0.072 * s, 0.105 * s),
            bevel_width=0.025 * s,
            mat=shirt_mat,
            parent=hip,
            coll=coll,
            outline_thickness=outline_t * 0.85,
            subsurf=1,
        )
        hood.rotation_euler = (math.radians(-18.0), 0.0, 0.0)

        # Crisp collar rim around neck
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.084 * s,
            minor_radius=0.025 * s,
            major_segments=18,
            minor_segments=8,
            location=(0.0, 0.0, 0.0),
        )
        collar = bpy.context.active_object
        collar.name = f"{name}_HoodCollar"
        _link_to(collar, coll)
        collar.data.materials.append(shirt_mat)
        _smooth(collar)
        add_outline(collar, thickness=outline_t * 0.7)
        collar.parent = hip
        collar.location = (0.0, 0.008 * s, 0.382 * s)
        collar.rotation_euler = (math.radians(10.0), 0.0, 0.0)

        # Two slender white hoodie drawstrings cleanly above chest logo
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_capsule(
                f"{name}_Drawstring_{side}",
                (sx * 0.052 * s, -0.090 * s, 0.332 * s),
                radius=0.0065 * s,
                length=0.078 * s,
                mat=string_mat,
                parent=hip,
                coll=coll,
                outline_thickness=outline_t * 0.35,
                vertices=8,
            )

    # Custom hoodie logo decal (shrink-wrapped cleanly onto back & front chest)
    if logo_path is not None:
        logo_mat = make_logo_decal_mat(f"{name}_HoodieLogoMat", logo_path)
        if logo_mat is not None:
            _attach_wrapped_logo(
                f"{name}_BackLogo",
                size=0.175 * s,
                location=(0.0, 0.092 * s, 0.165 * s),
                rotation_euler=(math.radians(90.0), 0.0, math.radians(180.0)),
                logo_mat=logo_mat,
                torso_obj=torso_obj,
                parent=hip,
                coll=coll,
                offset=0.004 * s,
            )
            _attach_wrapped_logo(
                f"{name}_FrontLogo",
                size=0.115 * s,
                location=(0.0, -0.092 * s, 0.215 * s),
                rotation_euler=(math.radians(90.0), 0.0, 0.0),
                logo_mat=logo_mat,
                torso_obj=torso_obj,
                parent=hip,
                coll=coll,
                offset=0.004 * s,
            )

    if has_belt:
        belt_mat = make_toon_mat(f"{name}_Belt", "#F59E0B", "#B45309", threshold=0.38)
        _make_tailored_box(f"{name}_BeltMesh", (0.0, 0.0, 0.03 * s), (0.295 * s, 0.185 * s, 0.065 * s), 0.015 * s, belt_mat, hip, coll, outline_t * 0.75, 0)
        buckle_mat = make_emission_mat(f"{name}_Buckle", "#FDE047", strength=1.2)
        _make_tailored_box(f"{name}_BeltBuckle", (0.0, -0.095 * s, 0.03 * s), (0.085 * s, 0.03 * s, 0.065 * s), 0.008 * s, buckle_mat, hip, coll, outline_t * 0.45, 0)

    # Clean slightly-ovoid white head (~31% of total height)
    head_pivot = _make_pivot(f"{name}_HeadPivot", (0.0, 0.0, 0.385 * s), hip, coll)
    head = _make_sphere_part(
        f"{name}_Head",
        (0.0, 0.0, 0.195 * s),
        (0.375 * s, 0.355 * s, 0.395 * s),
        skin_mat,
        head_pivot,
        coll,
        outline_thickness=outline_t,
        segments=24,
        rings=16,
        subsurf=1,
    )

    _build_hair(name, hair_style, s, hair_mat, head_pivot, coll)
    if has_glasses:
        _build_glasses(name, s, head_pivot, coll)

    # 512x512 crisp ink face expression planes (shadowless so no square shadow falls on head)
    face_planes: dict[str, bpy.types.Object] = {}
    face_y = -(0.178 * s + 0.011 * s)
    states_to_build = (single_expression,) if single_expression else EXPRESSION_STATES
    for state in states_to_build:
        bpy.ops.mesh.primitive_plane_add(size=0.255 * s, location=(0.0, 0.0, 0.0))
        plane = bpy.context.active_object
        plane.name = f"{name}_Face_{state}"
        plane.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        _link_to(plane, coll)
        plane.data.materials.clear()
        plane.data.materials.append(_make_face_material(state))
        if hasattr(plane, "visible_shadow"):
            plane.visible_shadow = False
        plane.parent = head_pivot
        plane.location = (0.0, face_y, 0.195 * s)
        visible = state == (single_expression or "neutral")
        plane.hide_render = not visible
        plane.hide_viewport = not visible
        face_planes[state] = plane

    # Slender uniform-width tubular arms + neat white hands
    pivots = {"root": root, "hip": hip, "head": head_pivot}
    for side, sx in (("L", -1.0), ("R", 1.0)):
        sh_piv = _make_pivot(f"{name}_Shoulder_{side}", (sx * 0.162 * s, 0.0, 0.335 * s), hip, coll)
        _make_capsule(f"{name}_UpperArm_{side}", (0.0, 0.0, -0.078 * s), 0.037 * s, 0.165 * s, shirt_mat, sh_piv, coll, outline_t * 0.8)
        el_piv = _make_pivot(f"{name}_Elbow_{side}", (0.0, 0.0, -0.155 * s), sh_piv, coll)
        _make_capsule(f"{name}_LowerArm_{side}", (0.0, 0.0, -0.072 * s), 0.034 * s, 0.155 * s, shirt_mat, el_piv, coll, outline_t * 0.8)
        _make_sphere_part(f"{name}_Hand_{side}", (0.0, 0.0, -0.155 * s), (0.076 * s, 0.070 * s, 0.080 * s), skin_mat, el_piv, coll, outline_t * 0.7, 14, 10)
        if has_red_bracelet and side == "R":
            red_mat = make_emission_mat(f"{name}_RedBracelet", "#EF4444", strength=1.35)
            _make_capsule(f"{name}_Bracelet_{side}", (0.0, 0.0, -0.128 * s), 0.043 * s, 0.026 * s, red_mat, el_piv, coll, outline_t * 0.4, 12)
        pivots[f"shoulder_{side.lower()}"] = sh_piv
        pivots[f"elbow_{side.lower()}"] = el_piv

    # Slender straight jeans legs + clean stylized sneakers
    for side, sx in (("L", -1.0), ("R", 1.0)):
        leg_piv = _make_pivot(f"{name}_Hip_{side}", (sx * 0.068 * s, 0.0, 0.015 * s), hip, coll)
        _make_capsule(f"{name}_UpperLeg_{side}", (0.0, 0.0, -0.115 * s), 0.044 * s, 0.24 * s, pants_mat, leg_piv, coll, outline_t * 0.85)
        kn_piv = _make_pivot(f"{name}_Knee_{side}", (0.0, 0.0, -0.225 * s), leg_piv, coll)
        _make_capsule(f"{name}_LowerLeg_{side}", (0.0, 0.0, -0.105 * s), 0.041 * s, 0.22 * s, pants_mat, kn_piv, coll, outline_t * 0.85)
        _make_tailored_box(f"{name}_Shoe_{side}", (0.0, -0.032 * s, -0.228 * s), (0.094 * s, 0.174 * s, 0.068 * s), 0.022 * s, shoe_mat, kn_piv, coll, outline_t * 0.8, 0)
        _make_tailored_box(f"{name}_ShoeSole_{side}", (0.0, -0.034 * s, -0.258 * s), (0.100 * s, 0.182 * s, 0.024 * s), 0.008 * s, sole_mat, kn_piv, coll, outline_t * 0.5, 0)
        pivots[f"hip_{side.lower()}"] = leg_piv
        pivots[f"knee_{side.lower()}"] = kn_piv

    level_obj = None
    if level_text:
        level_obj = create_floating_level(
            str(level_text),
            location=(0.0, 0.0, 0.51 * s),
            color_hex="#FFFFFF",
            scale=0.31 * s,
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
