"""Procedural marshmallow-head toon character rig and 2D face expressions."""

from __future__ import annotations

import math

import bpy

from .toon_materials import (
    add_outline,
    create_floating_level,
    make_emission_mat,
    make_toon_mat,
)

EXPRESSION_STATES = ("neutral", "awkward", "panic", "shock", "confident")


def _darken_hex(color_hex: str, factor: float = 0.65) -> str:
    h = color_hex.strip().lstrip("#")
    r = max(0, min(255, int(int(h[0:2], 16) * factor)))
    g = max(0, min(255, int(int(h[2:4], 16) * factor)))
    b = max(0, min(255, int(int(h[4:6], 16) * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"


def _draw_disk(buf: list[float], w: int, h: int, cx: float, cy: float, rx: float, ry: float, rgba: tuple) -> None:
    x0 = max(0, int(cx - rx - 1))
    x1 = min(w - 1, int(cx + rx + 1))
    y0 = max(0, int(cy - ry - 1))
    y1 = min(h - 1, int(cy + ry + 1))
    for y in range(y0, y1 + 1):
        dy = (y - cy) / max(ry, 1e-4)
        for x in range(x0, x1 + 1):
            dx = (x - cx) / max(rx, 1e-4)
            if dx * dx + dy * dy <= 1.0:
                idx = (y * w + x) * 4
                buf[idx] = rgba[0]
                buf[idx + 1] = rgba[1]
                buf[idx + 2] = rgba[2]
                buf[idx + 3] = rgba[3]


def _draw_segment(buf: list[float], w: int, h: int, x0: float, y0: float, x1: float, y1: float, r: float, rgba: tuple) -> None:
    steps = max(4, int(math.hypot(x1 - x0, y1 - y0) * 1.5))
    for i in range(steps + 1):
        t = i / steps
        _draw_disk(buf, w, h, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, r, rgba)


def _build_expression_image(state: str, size: int = 128) -> bpy.types.Image:
    """Pure-Python RGBA expression texture drawn into Blender's image buffer."""
    img_name = f"ToonFaceExpr_{state}"
    existing = bpy.data.images.get(img_name)
    if existing is not None:
        return existing

    img = bpy.data.images.new(name=img_name, width=size, height=size, alpha=True)
    buf = [0.0] * (size * size * 4)
    ink = (0.04, 0.04, 0.06, 1.0)
    white = (1.0, 1.0, 1.0, 1.0)
    mouth_red = (0.72, 0.16, 0.20, 1.0)
    sweat = (0.45, 0.80, 1.0, 0.95)

    lx, rx = size * 0.34, size * 0.66
    ey = size * 0.58
    my = size * 0.32

    if state == "neutral":
        _draw_disk(buf, size, size, lx, ey, size * 0.055, size * 0.07, ink)
        _draw_disk(buf, size, size, rx, ey, size * 0.055, size * 0.07, ink)
        _draw_segment(buf, size, size, size * 0.42, my, size * 0.58, my, 2.2, ink)
    elif state == "awkward":
        _draw_disk(buf, size, size, lx, ey, size * 0.05, size * 0.05, ink)
        _draw_disk(buf, size, size, rx, ey, size * 0.05, size * 0.05, ink)
        _draw_segment(buf, size, size, size * 0.26, ey + 13, size * 0.40, ey + 18, 2.2, ink)
        _draw_segment(buf, size, size, size * 0.60, ey + 18, size * 0.74, ey + 13, 2.2, ink)
        # Wavy awkward mouth
        _draw_segment(buf, size, size, size * 0.36, my, size * 0.46, my + 4, 2.2, ink)
        _draw_segment(buf, size, size, size * 0.46, my + 4, size * 0.54, my - 3, 2.2, ink)
        _draw_segment(buf, size, size, size * 0.54, my - 3, size * 0.64, my + 2, 2.2, ink)
        _draw_disk(buf, size, size, size * 0.80, size * 0.72, 4.5, 7.5, sweat)
    elif state == "panic":
        _draw_disk(buf, size, size, lx, ey, size * 0.095, size * 0.11, white)
        _draw_disk(buf, size, size, rx, ey, size * 0.095, size * 0.11, white)
        _draw_disk(buf, size, size, lx, ey, size * 0.032, size * 0.036, ink)
        _draw_disk(buf, size, size, rx, ey, size * 0.032, size * 0.036, ink)
        _draw_segment(buf, size, size, size * 0.24, ey + 20, size * 0.40, ey + 24, 2.5, ink)
        _draw_segment(buf, size, size, size * 0.60, ey + 24, size * 0.76, ey + 20, 2.5, ink)
        _draw_disk(buf, size, size, size * 0.50, my, size * 0.11, size * 0.13, ink)
        _draw_disk(buf, size, size, size * 0.50, my - 3, size * 0.08, size * 0.08, mouth_red)
    elif state == "shock":
        _draw_disk(buf, size, size, lx, ey, size * 0.08, size * 0.09, ink)
        _draw_disk(buf, size, size, rx, ey, size * 0.08, size * 0.09, ink)
        _draw_disk(buf, size, size, lx - 2, ey + 3, size * 0.025, size * 0.028, white)
        _draw_disk(buf, size, size, rx - 2, ey + 3, size * 0.025, size * 0.028, white)
        _draw_disk(buf, size, size, size * 0.50, my - 2, size * 0.075, size * 0.11, ink)
    elif state == "confident":
        _draw_disk(buf, size, size, lx, ey, size * 0.055, size * 0.06, ink)
        _draw_disk(buf, size, size, rx, ey, size * 0.055, size * 0.06, ink)
        _draw_segment(buf, size, size, size * 0.25, ey + 15, size * 0.42, ey + 10, 2.6, ink)
        _draw_segment(buf, size, size, size * 0.58, ey + 10, size * 0.75, ey + 15, 2.6, ink)
        _draw_segment(buf, size, size, size * 0.36, my + 2, size * 0.50, my - 5, 2.5, ink)
        _draw_segment(buf, size, size, size * 0.50, my - 5, size * 0.65, my + 5, 2.5, ink)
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
    mat_name = f"ToonFaceMat_{state}"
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


def _make_pivot(name: str, location: tuple, parent: bpy.types.Object, coll: bpy.types.Collection) -> bpy.types.Object:
    empty = bpy.data.objects.new(name, None)
    empty.empty_display_type = "PLAIN_AXES"
    empty.empty_display_size = 0.08
    coll.objects.link(empty)
    empty.location = location
    empty.parent = parent
    return empty


def _make_box_part(
    name: str,
    location: tuple,
    scale: tuple,
    mat: bpy.types.Material,
    parent: bpy.types.Object,
    coll: bpy.types.Collection,
    outline_thickness: float = 0.015,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    add_outline(obj, thickness=outline_thickness)
    obj.parent = parent
    obj.location = location
    return obj


def create_character(
    name: str,
    height: float = 1.45,
    shirt_hex: str = "#3B82F6",
    pants_hex: str = "#1F2937",
    hair_hex: str = "#2D1E17",
    skin_hex: str = "#FFFFFF",
    level_text: str = "900",
    has_red_bracelet: bool = False,
    has_belt: bool = False,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    camera_obj: bpy.types.Object | None = None,
) -> dict:
    """Create a marshmallow-head toon rig with clean rotation pivots and face planes."""
    coll = bpy.data.collections.new(f"Char_{name}")
    bpy.context.scene.collection.children.link(coll)

    s = float(height) / 1.45

    skin_mat = make_toon_mat(f"{name}_Skin", skin_hex, _darken_hex(skin_hex, 0.84), threshold=0.42)
    shirt_mat = make_toon_mat(f"{name}_Shirt", shirt_hex, _darken_hex(shirt_hex, 0.65), threshold=0.42)
    pants_mat = make_toon_mat(f"{name}_Pants", pants_hex, _darken_hex(pants_hex, 0.62), threshold=0.42)
    hair_mat = make_toon_mat(f"{name}_Hair", hair_hex, _darken_hex(hair_hex, 0.60), threshold=0.42)
    shoe_mat = make_toon_mat(f"{name}_Shoe", "#1E2028", "#0E0F14", threshold=0.45)

    root = bpy.data.objects.new(f"{name}_Root", None)
    root.empty_display_type = "ARROWS"
    root.empty_display_size = 0.25 * s
    coll.objects.link(root)
    root.location = location

    # Hip / pelvis pivot
    hip = _make_pivot(f"{name}_Hip", (0.0, 0.0, 0.58 * s), root, coll)
    # Torso / hoodie
    _make_box_part(f"{name}_Torso", (0.0, 0.0, 0.24 * s), (0.38 * s, 0.24 * s, 0.48 * s), shirt_mat, hip, coll, 0.015 * s)

    if has_belt:
        belt_mat = make_toon_mat(f"{name}_Belt", "#F59E0B", "#B45309", threshold=0.42)
        _make_box_part(f"{name}_BeltMesh", (0.0, 0.0, 0.03 * s), (0.42 * s, 0.28 * s, 0.08 * s), belt_mat, hip, coll, 0.012 * s)
        buckle_mat = make_emission_mat(f"{name}_Buckle", "#FDE047", strength=1.1)
        _make_box_part(f"{name}_BeltBuckle", (0.0, -0.14 * s, 0.03 * s), (0.12 * s, 0.04 * s, 0.09 * s), buckle_mat, hip, coll, 0.008 * s)

    # Head pivot
    head_pivot = _make_pivot(f"{name}_HeadPivot", (0.0, 0.0, 0.50 * s), hip, coll)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=14, radius=0.28 * s, location=(0.0, 0.0, 0.0))
    head = bpy.context.active_object
    head.name = f"{name}_Head"
    for c in list(head.users_collection):
        c.objects.unlink(head)
    coll.objects.link(head)
    head.data.materials.clear()
    head.data.materials.append(skin_mat)
    add_outline(head, thickness=0.018 * s)
    head.parent = head_pivot
    head.location = (0.0, 0.0, 0.26 * s)

    # Stylized hair cap
    bpy.ops.mesh.primitive_uv_sphere_add(segments=18, ring_count=10, radius=0.30 * s, location=(0.0, 0.0, 0.0))
    hair = bpy.context.active_object
    hair.name = f"{name}_Hair"
    hair.scale = (1.0, 1.0, 0.62)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    for c in list(hair.users_collection):
        c.objects.unlink(hair)
    coll.objects.link(hair)
    hair.data.materials.clear()
    hair.data.materials.append(hair_mat)
    add_outline(hair, thickness=0.015 * s)
    hair.parent = head_pivot
    hair.location = (0.0, 0.04 * s, 0.36 * s)

    # Expression planes placed 0.01m in front of the head face (-Y forward)
    face_planes: dict[str, bpy.types.Object] = {}
    face_y = -(0.28 * s + 0.01)
    for state in EXPRESSION_STATES:
        bpy.ops.mesh.primitive_plane_add(size=0.38 * s, location=(0.0, 0.0, 0.0))
        plane = bpy.context.active_object
        plane.name = f"{name}_Face_{state}"
        plane.rotation_euler = (math.radians(90), 0.0, 0.0)
        for c in list(plane.users_collection):
            c.objects.unlink(plane)
        coll.objects.link(plane)
        plane.data.materials.clear()
        plane.data.materials.append(_make_face_material(state))
        plane.parent = head_pivot
        plane.location = (0.0, face_y, 0.26 * s)
        visible = state == "neutral"
        plane.hide_render = not visible
        plane.hide_viewport = not visible
        face_planes[state] = plane

    # Arms (left/right upper & lower pivots)
    pivots = {"root": root, "hip": hip, "head": head_pivot}
    for side, sx in (("L", -1.0), ("R", 1.0)):
        sh_piv = _make_pivot(f"{name}_Shoulder_{side}", (sx * 0.25 * s, 0.0, 0.44 * s), hip, coll)
        _make_box_part(f"{name}_UpperArm_{side}", (0.0, 0.0, -0.11 * s), (0.11 * s, 0.11 * s, 0.22 * s), shirt_mat, sh_piv, coll, 0.012 * s)
        el_piv = _make_pivot(f"{name}_Elbow_{side}", (0.0, 0.0, -0.22 * s), sh_piv, coll)
        _make_box_part(f"{name}_LowerArm_{side}", (0.0, 0.0, -0.10 * s), (0.095 * s, 0.095 * s, 0.20 * s), skin_mat, el_piv, coll, 0.011 * s)
        if has_red_bracelet and side == "R":
            red_mat = make_emission_mat(f"{name}_RedBracelet", "#EF4444", strength=1.2)
            _make_box_part(f"{name}_Bracelet_{side}", (0.0, 0.0, -0.17 * s), (0.125 * s, 0.125 * s, 0.035 * s), red_mat, el_piv, coll, 0.006 * s)
        pivots[f"shoulder_{side.lower()}"] = sh_piv
        pivots[f"elbow_{side.lower()}"] = el_piv

    # Legs (left/right upper & lower pivots + shoes)
    for side, sx in (("L", -1.0), ("R", 1.0)):
        leg_piv = _make_pivot(f"{name}_Hip_{side}", (sx * 0.11 * s, 0.0, 0.0), hip, coll)
        _make_box_part(f"{name}_UpperLeg_{side}", (0.0, 0.0, -0.14 * s), (0.13 * s, 0.13 * s, 0.28 * s), pants_mat, leg_piv, coll, 0.012 * s)
        kn_piv = _make_pivot(f"{name}_Knee_{side}", (0.0, 0.0, -0.28 * s), leg_piv, coll)
        _make_box_part(f"{name}_LowerLeg_{side}", (0.0, 0.0, -0.13 * s), (0.11 * s, 0.11 * s, 0.26 * s), pants_mat, kn_piv, coll, 0.011 * s)
        _make_box_part(f"{name}_Shoe_{side}", (0.0, -0.04 * s, -0.28 * s), (0.13 * s, 0.22 * s, 0.08 * s), shoe_mat, kn_piv, coll, 0.010 * s)
        pivots[f"hip_{side.lower()}"] = leg_piv
        pivots[f"knee_{side.lower()}"] = kn_piv

    # Floating 3D level badge above head
    level_obj = None
    if level_text:
        level_obj = create_floating_level(
            str(level_text),
            location=(0.0, 0.0, 0.85 * s),
            color_hex="#FFFFFF",
            scale=0.35 * s,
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
