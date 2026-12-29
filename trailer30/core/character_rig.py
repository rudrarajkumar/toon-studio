"""True 'À ta place' chibi toon character rig, 6 hair styles, glasses, and 512x512 face decals."""

from __future__ import annotations

import math

import bpy

from .toon_materials import (
    add_outline,
    create_floating_level,
    make_emission_mat,
    make_outline_mat,
    make_toon_mat,
)

EXPRESSION_STATES = ("neutral", "happy", "cheer", "awkward", "panic", "shock", "confident")
HAIR_STYLES = ("spiky_tuft", "bowl_bob", "side_part", "curly_puffs", "twin_buns", "fringe")


def _darken_hex(color_hex: str, factor: float = 0.65) -> str:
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


def _draw_aa_ellipse(
    buf: list[float],
    size: int,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rgba: tuple[float, float, float, float],
) -> None:
    """Anti-aliased filled ellipse via smooth signed-distance coverage."""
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


def _draw_aa_capsule(
    buf: list[float],
    size: int,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    rgba: tuple[float, float, float, float],
) -> None:
    """Anti-aliased thick stroke segment with rounded endcaps."""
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
    """512x512 crisp anti-aliased chibi face decal generated in pure Python."""
    img_name = f"ChibiFaceExpr512_{state}"
    existing = bpy.data.images.get(img_name)
    if existing is not None:
        return existing

    img = bpy.data.images.new(name=img_name, width=size, height=size, alpha=True)
    buf = [0.0] * (size * size * 4)

    ink = (0.03, 0.03, 0.05, 1.0)
    white = (1.0, 1.0, 1.0, 1.0)
    blush = (1.0, 0.56, 0.62, 0.45)
    mouth_red = (0.82, 0.22, 0.28, 1.0)
    tongue = (0.98, 0.48, 0.56, 1.0)
    sweat = (0.38, 0.78, 1.0, 0.96)

    lx, rx = size * 0.31, size * 0.69
    ey = size * 0.56
    my = size * 0.30

    def _glossy_eye(cx: float, cy: float, erx: float, ery: float) -> None:
        _draw_aa_ellipse(buf, size, cx, cy, erx, ery, ink)
        _draw_aa_ellipse(buf, size, cx - erx * 0.30, cy + ery * 0.34, erx * 0.30, ery * 0.27, white)
        _draw_aa_ellipse(buf, size, cx + erx * 0.26, cy - ery * 0.26, erx * 0.14, ery * 0.13, white)

    # Subtle cheek blush for lively toon warmth
    _draw_aa_ellipse(buf, size, size * 0.20, size * 0.42, size * 0.065, size * 0.038, blush)
    _draw_aa_ellipse(buf, size, size * 0.80, size * 0.42, size * 0.065, size * 0.038, blush)

    if state == "neutral":
        _glossy_eye(lx, ey, size * 0.068, size * 0.088)
        _glossy_eye(rx, ey, size * 0.068, size * 0.088)
        _draw_aa_capsule(buf, size, lx - 24, ey + 62, lx + 22, ey + 66, 7.5, ink)
        _draw_aa_capsule(buf, size, rx - 22, ey + 66, rx + 24, ey + 62, 7.5, ink)
        _draw_aa_capsule(buf, size, size * 0.43, my, size * 0.57, my, 7.0, ink)
    elif state == "happy":
        _glossy_eye(lx, ey, size * 0.072, size * 0.092)
        _glossy_eye(rx, ey, size * 0.072, size * 0.092)
        _draw_aa_capsule(buf, size, lx - 26, ey + 66, lx + 24, ey + 72, 7.5, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 72, rx + 26, ey + 66, 7.5, ink)
        _draw_aa_capsule(buf, size, size * 0.37, my + 12, size * 0.50, my - 18, 8.5, ink)
        _draw_aa_capsule(buf, size, size * 0.50, my - 18, size * 0.63, my + 12, 8.5, ink)
    elif state == "cheer":
        _glossy_eye(lx, ey + 6, size * 0.078, size * 0.098)
        _glossy_eye(rx, ey + 6, size * 0.078, size * 0.098)
        _draw_aa_capsule(buf, size, lx - 28, ey + 76, lx + 24, ey + 86, 8.0, ink)
        _draw_aa_capsule(buf, size, rx - 24, ey + 86, rx + 28, ey + 76, 8.0, ink)
        # Wide excited open D-mouth
        _draw_aa_ellipse(buf, size, size * 0.50, my - 4, size * 0.145, size * 0.115, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 22, size * 0.11, size * 0.068, mouth_red)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 42, size * 0.075, size * 0.04, tongue)
        _draw_aa_ellipse(buf, size, size * 0.50, my + 24, size * 0.11, size * 0.025, white)
    elif state == "awkward":
        _glossy_eye(lx, ey, size * 0.056, size * 0.064)
        _glossy_eye(rx, ey, size * 0.056, size * 0.064)
        _draw_aa_capsule(buf, size, lx - 26, ey + 44, lx + 26, ey + 64, 7.5, ink)
        _draw_aa_capsule(buf, size, rx - 26, ey + 64, rx + 26, ey + 44, 7.5, ink)
        _draw_aa_capsule(buf, size, size * 0.36, my, size * 0.45, my + 12, 7.0, ink)
        _draw_aa_capsule(buf, size, size * 0.45, my + 12, size * 0.55, my - 10, 7.0, ink)
        _draw_aa_capsule(buf, size, size * 0.55, my - 10, size * 0.64, my + 8, 7.0, ink)
        _draw_aa_ellipse(buf, size, size * 0.84, size * 0.72, 14.0, 22.0, sweat)
    elif state == "panic":
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.105, size * 0.125, white)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.105, size * 0.125, white)
        _draw_aa_ellipse(buf, size, lx, ey, size * 0.036, size * 0.042, ink)
        _draw_aa_ellipse(buf, size, rx, ey, size * 0.036, size * 0.042, ink)
        _draw_aa_capsule(buf, size, lx - 34, ey + 78, lx + 30, ey + 96, 8.5, ink)
        _draw_aa_capsule(buf, size, rx - 30, ey + 96, rx + 34, ey + 78, 8.5, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 6, size * 0.13, size * 0.14, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 24, size * 0.095, size * 0.085, mouth_red)
    elif state == "shock":
        _glossy_eye(lx, ey, size * 0.090, size * 0.108)
        _glossy_eye(rx, ey, size * 0.090, size * 0.108)
        _draw_aa_capsule(buf, size, lx - 30, ey + 86, lx + 28, ey + 92, 8.0, ink)
        _draw_aa_capsule(buf, size, rx - 28, ey + 92, rx + 30, ey + 86, 8.0, ink)
        _draw_aa_ellipse(buf, size, size * 0.50, my - 6, size * 0.085, size * 0.125, ink)
    elif state == "confident":
        _glossy_eye(lx, ey, size * 0.068, size * 0.082)
        _glossy_eye(rx, ey, size * 0.068, size * 0.082)
        _draw_aa_capsule(buf, size, lx - 30, ey + 68, lx + 28, ey + 48, 8.5, ink)
        _draw_aa_capsule(buf, size, rx - 28, ey + 48, rx + 30, ey + 68, 8.5, ink)
        _draw_aa_capsule(buf, size, size * 0.36, my + 4, size * 0.50, my - 16, 8.5, ink)
        _draw_aa_capsule(buf, size, size * 0.50, my - 16, size * 0.66, my + 16, 8.5, ink)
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
    mat_name = f"ChibiFaceMat_{state}"
    existing = bpy.data.materials.get(mat_name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=mat_name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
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

    if hasattr(mat, "blend_method"):
        mat.blend_method = "CLIP"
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
        mod = obj.modifiers.new(name="ChibiSmooth", type="SUBSURF")
        mod.levels = subsurf_level
        mod.render_levels = subsurf_level


def _make_pivot(name: str, location: tuple, parent: bpy.types.Object, coll: bpy.types.Collection) -> bpy.types.Object:
    empty = bpy.data.objects.new(name, None)
    empty.empty_display_type = "PLAIN_AXES"
    empty.empty_display_size = 0.06
    coll.objects.link(empty)
    empty.location = location
    empty.parent = parent
    return empty


def _make_rounded_part(
    name: str,
    location: tuple,
    scale: tuple,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float = 0.014,
    segments: int = 16,
    rings: int = 10,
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
    """Build 1 of 6 distinct sculpted chibi hair cap styles."""
    outline_t = 0.013 * s
    # Shared snug base dome
    dome_scale = (0.59 * s, 0.59 * s, 0.42 * s) if style != "bowl_bob" else (0.62 * s, 0.62 * s, 0.50 * s)
    _make_rounded_part(f"{name}_HairDome", (0.0, 0.03 * s, 0.34 * s), dome_scale, hair_mat, head_pivot, coll, outline_t, 18, 12)

    if style == "spiky_tuft":
        for idx, (ox, oz, ry) in enumerate(((-0.08, 0.56, -24.0), (0.0, 0.59, 0.0), (0.09, 0.55, 28.0))):
            bpy.ops.mesh.primitive_cone_add(vertices=10, radius1=0.075 * s, radius2=0.0, depth=0.20 * s, location=(0.0, 0.0, 0.0))
            tuft = bpy.context.active_object
            tuft.name = f"{name}_HairSpike_{idx}"
            _link_to(tuft, coll)
            tuft.data.materials.append(hair_mat)
            _smooth(tuft)
            add_outline(tuft, thickness=outline_t * 0.85)
            tuft.parent = head_pivot
            tuft.location = (ox * s, -0.02 * s, oz * s)
            tuft.rotation_euler = (math.radians(-18.0), math.radians(ry), 0.0)
    elif style == "bowl_bob":
        _make_rounded_part(f"{name}_HairBangs", (0.0, -0.17 * s, 0.38 * s), (0.48 * s, 0.22 * s, 0.16 * s), hair_mat, head_pivot, coll, outline_t * 0.8)
    elif style == "side_part":
        _make_rounded_part(f"{name}_HairSweepL", (-0.12 * s, -0.16 * s, 0.42 * s), (0.34 * s, 0.24 * s, 0.16 * s), hair_mat, head_pivot, coll, outline_t * 0.8)
        _make_rounded_part(f"{name}_HairSweepR", (0.17 * s, -0.12 * s, 0.44 * s), (0.22 * s, 0.20 * s, 0.15 * s), hair_mat, head_pivot, coll, outline_t * 0.8)
    elif style == "curly_puffs":
        for idx, (ox, oy, oz) in enumerate(((-0.22, 0.0, 0.40), (-0.10, -0.06, 0.50), (0.05, -0.08, 0.52), (0.18, -0.02, 0.46), (0.24, 0.06, 0.36))):
            _make_rounded_part(f"{name}_HairPuff_{idx}", (ox * s, oy * s, oz * s), (0.20 * s, 0.20 * s, 0.20 * s), hair_mat, head_pivot, coll, outline_t * 0.75, 12, 8)
    elif style == "twin_buns":
        for side, sx in (("L", -1.0), ("R", 1.0)):
            _make_rounded_part(f"{name}_HairBun_{side}", (sx * 0.28 * s, 0.06 * s, 0.47 * s), (0.20 * s, 0.20 * s, 0.20 * s), hair_mat, head_pivot, coll, outline_t * 0.8, 12, 8)
    elif style == "fringe":
        for idx, ox in enumerate((-0.14, 0.0, 0.14)):
            _make_rounded_part(f"{name}_HairFringe_{idx}", (ox * s, -0.22 * s, 0.41 * s), (0.18 * s, 0.14 * s, 0.16 * s), hair_mat, head_pivot, coll, outline_t * 0.75, 10, 8)


def _build_glasses(name: str, s: float, head_pivot: bpy.types.Object, coll: bpy.types.Collection) -> None:
    """Round black wire-frame glasses floating cleanly across the chibi face."""
    frame_mat = make_outline_mat(f"{name}_GlassesFrame", "#0B0B0F")
    gy = -(0.28 * s + 0.024 * s)
    gz = 0.285 * s
    for side, sx in (("L", -1.0), ("R", 1.0)):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.068 * s,
            minor_radius=0.009 * s,
            major_segments=20,
            minor_segments=6,
            location=(0.0, 0.0, 0.0),
        )
        rim = bpy.context.active_object
        rim.name = f"{name}_GlassRim_{side}"
        _link_to(rim, coll)
        rim.data.materials.append(frame_mat)
        rim.parent = head_pivot
        rim.location = (sx * 0.095 * s, gy, gz)
        rim.rotation_euler = (math.radians(90.0), 0.0, 0.0)

    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.008 * s, depth=0.06 * s, location=(0.0, 0.0, 0.0))
    bridge = bpy.context.active_object
    bridge.name = f"{name}_GlassBridge"
    _link_to(bridge, coll)
    bridge.data.materials.append(frame_mat)
    bridge.parent = head_pivot
    bridge.location = (0.0, gy, gz)
    bridge.rotation_euler = (0.0, math.radians(90.0), 0.0)


def create_character(
    name: str,
    height: float = 1.25,
    shirt_hex: str = "#FFD426",
    pants_hex: str = "#2B4C7E",
    hair_hex: str = "#2D1E17",
    skin_hex: str = "#FFFFFF",
    level_text: str = "900",
    has_red_bracelet: bool = False,
    has_belt: bool = False,
    hair_style: str = "spiky_tuft",
    has_glasses: bool = False,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    camera_obj: bpy.types.Object | None = None,
) -> dict:
    """Create an 'À ta place' chibi toon rig (oversized smooth head, puffy hoodie, mittens, sneakers)."""
    coll = bpy.data.collections.new(f"Char_{name}")
    bpy.context.scene.collection.children.link(coll)

    s = float(height) / 1.25
    outline_t = 0.014 * s

    skin_mat = make_toon_mat(f"{name}_Skin", skin_hex, _darken_hex(skin_hex, 0.86), threshold=0.38)
    shirt_mat = make_toon_mat(f"{name}_Shirt", shirt_hex, _darken_hex(shirt_hex, 0.68), threshold=0.38)
    pants_mat = make_toon_mat(f"{name}_Pants", pants_hex, _darken_hex(pants_hex, 0.65), threshold=0.38)
    hair_mat = make_toon_mat(f"{name}_Hair", hair_hex, _darken_hex(hair_hex, 0.62), threshold=0.38)
    shoe_mat = make_toon_mat(f"{name}_Shoe", "#F8FAFC", "#CBD5E1", threshold=0.42)

    root = bpy.data.objects.new(f"{name}_Root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 0.2 * s
    coll.objects.link(root)
    root.location = location

    # Hip / pelvis pivot
    hip = _make_pivot(f"{name}_Hip", (0.0, 0.0, 0.34 * s), root, coll)

    # Puffy rounded tapered hoodie torso + sculpted collar/hood torus
    _make_rounded_part(f"{name}_Torso", (0.0, 0.0, 0.19 * s), (0.40 * s, 0.32 * s, 0.44 * s), shirt_mat, hip, coll, outline_t, 20, 14)
    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.145 * s,
        minor_radius=0.055 * s,
        major_segments=20,
        minor_segments=10,
        location=(0.0, 0.0, 0.0),
    )
    hood = bpy.context.active_object
    hood.name = f"{name}_HoodCollar"
    _link_to(hood, coll)
    hood.data.materials.append(shirt_mat)
    _smooth(hood)
    add_outline(hood, thickness=outline_t * 0.85)
    hood.parent = hip
    hood.location = (0.0, 0.05 * s, 0.37 * s)
    hood.rotation_euler = (math.radians(16.0), 0.0, 0.0)

    if has_belt:
        belt_mat = make_toon_mat(f"{name}_Belt", "#F59E0B", "#B45309", threshold=0.40)
        _make_rounded_part(f"{name}_BeltMesh", (0.0, 0.0, 0.04 * s), (0.42 * s, 0.33 * s, 0.10 * s), belt_mat, hip, coll, outline_t * 0.8)
        buckle_mat = make_emission_mat(f"{name}_Buckle", "#FDE047", strength=1.2)
        _make_rounded_part(f"{name}_BeltBuckle", (0.0, -0.16 * s, 0.04 * s), (0.12 * s, 0.06 * s, 0.09 * s), buckle_mat, hip, coll, outline_t * 0.5)

    # Head pivot + oversized smooth white sphere head (R=0.28m, ~45% of 1.25m total height)
    head_pivot = _make_pivot(f"{name}_HeadPivot", (0.0, 0.0, 0.39 * s), hip, coll)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.28 * s, location=(0.0, 0.0, 0.0))
    head = bpy.context.active_object
    head.name = f"{name}_Head"
    _link_to(head, coll)
    head.data.materials.clear()
    head.data.materials.append(skin_mat)
    _smooth(head, subsurf_level=2)
    add_outline(head, thickness=outline_t)
    head.parent = head_pivot
    head.location = (0.0, 0.0, 0.27 * s)

    # Sculpted hair cap style
    _build_hair(name, hair_style, s, hair_mat, head_pivot, coll)

    # Optional round black wire-frame glasses
    if has_glasses:
        _build_glasses(name, s, head_pivot, coll)

    # 512x512 face expression decals 0.01m in front of head (-Y forward)
    face_planes: dict[str, bpy.types.Object] = {}
    face_y = -(0.28 * s + 0.012 * s)
    for state in EXPRESSION_STATES:
        bpy.ops.mesh.primitive_plane_add(size=0.39 * s, location=(0.0, 0.0, 0.0))
        plane = bpy.context.active_object
        plane.name = f"{name}_Face_{state}"
        plane.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        _link_to(plane, coll)
        plane.data.materials.clear()
        plane.data.materials.append(_make_face_material(state))
        plane.parent = head_pivot
        plane.location = (0.0, face_y, 0.27 * s)
        visible = state == "neutral"
        plane.hide_render = not visible
        plane.hide_viewport = not visible
        face_planes[state] = plane

    # Rounded sleeve arms + white mitten hands
    pivots = {"root": root, "hip": hip, "head": head_pivot}
    for side, sx in (("L", -1.0), ("R", 1.0)):
        sh_piv = _make_pivot(f"{name}_Shoulder_{side}", (sx * 0.21 * s, 0.0, 0.31 * s), hip, coll)
        _make_rounded_part(f"{name}_UpperArm_{side}", (0.0, 0.0, -0.08 * s), (0.13 * s, 0.13 * s, 0.20 * s), shirt_mat, sh_piv, coll, outline_t * 0.85)
        el_piv = _make_pivot(f"{name}_Elbow_{side}", (0.0, 0.0, -0.17 * s), sh_piv, coll)
        _make_rounded_part(f"{name}_LowerArm_{side}", (0.0, 0.0, -0.06 * s), (0.12 * s, 0.12 * s, 0.16 * s), shirt_mat, el_piv, coll, outline_t * 0.85)
        _make_rounded_part(f"{name}_Mitten_{side}", (0.0, 0.0, -0.14 * s), (0.105 * s, 0.105 * s, 0.105 * s), skin_mat, el_piv, coll, outline_t * 0.75)
        if has_red_bracelet and side == "R":
            red_mat = make_emission_mat(f"{name}_RedBracelet", "#EF4444", strength=1.4)
            _make_rounded_part(f"{name}_Bracelet_{side}", (0.0, 0.0, -0.11 * s), (0.135 * s, 0.135 * s, 0.04 * s), red_mat, el_piv, coll, outline_t * 0.45)
        pivots[f"shoulder_{side.lower()}"] = sh_piv
        pivots[f"elbow_{side.lower()}"] = el_piv

    # Stubby dark-blue jeans legs + chunky rounded white sneakers
    for side, sx in (("L", -1.0), ("R", 1.0)):
        leg_piv = _make_pivot(f"{name}_Hip_{side}", (sx * 0.095 * s, 0.0, 0.02 * s), hip, coll)
        _make_rounded_part(f"{name}_UpperLeg_{side}", (0.0, 0.0, -0.09 * s), (0.14 * s, 0.14 * s, 0.22 * s), pants_mat, leg_piv, coll, outline_t * 0.85)
        kn_piv = _make_pivot(f"{name}_Knee_{side}", (0.0, 0.0, -0.19 * s), leg_piv, coll)
        _make_rounded_part(f"{name}_LowerLeg_{side}", (0.0, 0.0, -0.05 * s), (0.13 * s, 0.13 * s, 0.16 * s), pants_mat, kn_piv, coll, outline_t * 0.85)
        _make_rounded_part(f"{name}_Shoe_{side}", (0.0, -0.045 * s, -0.12 * s), (0.15 * s, 0.24 * s, 0.11 * s), shoe_mat, kn_piv, coll, outline_t * 0.85)
        pivots[f"hip_{side.lower()}"] = leg_piv
        pivots[f"knee_{side.lower()}"] = kn_piv

    # Bold rounded floating 3D level badge
    level_obj = None
    if level_text:
        level_obj = create_floating_level(
            str(level_text),
            location=(0.0, 0.0, 0.78 * s),
            color_hex="#FFFFFF",
            scale=0.34 * s,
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
    """Keyframe face plane visibility so only the requested expression shows at frame."""
    if state not in char["face_planes"]:
        raise ValueError(f"Unknown expression {state!r}; expected one of {list(char['face_planes'])}")
    for expr_name, plane in char["face_planes"].items():
        hidden = expr_name != state
        plane.hide_render = hidden
        plane.hide_viewport = hidden
        plane.keyframe_insert(data_path="hide_render", frame=frame)
        plane.keyframe_insert(data_path="hide_viewport", frame=frame)
