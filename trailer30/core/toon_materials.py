"""Anime cel-shading, magenta-proof texture guard, horizontal cartoon brick shader, hoodie logo decal, and billboards."""

from __future__ import annotations

import math
from pathlib import Path

import bpy


def hex_to_rgba(color_hex: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """Convert '#RRGGBB' hex string to linear RGBA tuple."""
    h = color_hex.strip().lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Expected 6-digit hex color, got {color_hex!r}")
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (_lin(r), _lin(g), _lin(b), float(alpha))


def _ensure_nodes(mat: bpy.types.Material):
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return nt.nodes, nt.links


def _is_image_valid(img: bpy.types.Image | None) -> bool:
    """Return True only if img has real pixels (packed, generated, or existing file) to prevent magenta."""
    if img is None:
        return False
    if getattr(img, "packed_file", None) is not None:
        return True
    if getattr(img, "source", "") == "GENERATED" and img.size[0] > 0:
        return True
    fp = getattr(img, "filepath", "") or ""
    if fp:
        abs_fp = bpy.path.abspath(fp)
        if Path(abs_fp).is_file():
            return True
    return False


def make_toon_mat(
    name: str,
    lit_hex: str,
    shadow_hex: str,
    threshold: float = 0.36,
) -> bpy.types.Material:
    """Create crisp 2-band cel shader: Diffuse BSDF -> Shader to RGB -> CONSTANT ColorRamp."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (220, 0)
    ramp.color_ramp.interpolation = "CONSTANT"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.0
    elems[0].color = hex_to_rgba(shadow_hex)
    elems[1].position = max(0.01, min(0.99, float(threshold)))
    elems[1].color = hex_to_rgba(lit_hex)

    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (0, 0)

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-220, 0)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])
    links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], out.inputs["Surface"])
    return mat


def make_brick_toon_mat(
    name: str,
    wall_hex: str = "#D9C2A8",
    shadow_hex: str = "#C8AE92",
    mortar_hex: str = "#8C7562",
    scale: float = 1.35,
) -> bpy.types.Material:
    """Horizontal-course cartoon brick shader using (X+Y, Z) mapping so vertical walls never stretch."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (820, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-920, 180)

    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-740, 180)
    links.new(tex_coord.outputs["Object"], sep.inputs["Vector"])

    add_xy = nodes.new("ShaderNodeMath")
    add_xy.operation = "ADD"
    add_xy.location = (-560, 240)
    links.new(sep.outputs["X"], add_xy.inputs[0])
    links.new(sep.outputs["Y"], add_xy.inputs[1])

    comb = nodes.new("ShaderNodeCombineXYZ")
    comb.location = (-380, 180)
    links.new(add_xy.outputs["Value"], comb.inputs["X"])
    links.new(sep.outputs["Z"], comb.inputs["Y"])

    brick = nodes.new("ShaderNodeTexBrick")
    brick.location = (-180, 180)
    brick.offset = 0.5
    brick.inputs["Scale"].default_value = float(scale)
    brick.inputs["Brick Width"].default_value = 0.56
    brick.inputs["Row Height"].default_value = 0.25
    brick.inputs["Mortar Size"].default_value = 0.015
    brick.inputs["Mortar Smooth"].default_value = 0.0
    brick.inputs["Color1"].default_value = hex_to_rgba(wall_hex)
    brick.inputs["Color2"].default_value = hex_to_rgba(shadow_hex)
    brick.inputs["Mortar"].default_value = hex_to_rgba(mortar_hex)
    links.new(comb.outputs["Vector"], brick.inputs["Vector"])

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-420, -140)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-180, -140)
    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (60, -140)
    ramp.color_ramp.interpolation = "CONSTANT"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.56, 0.52, 0.65, 1.0)
    ramp.color_ramp.elements[1].position = 0.34
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (480, 40)
    mix.inputs["Factor"].default_value = 1.0
    links.new(brick.outputs["Color"], mix.inputs["A"])
    links.new(ramp.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], out.inputs["Surface"])
    return mat


def _find_base_color_source(mat: bpy.types.Material):
    default_rgba = (0.84, 0.86, 0.90, 1.0)
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return None, default_rgba

    for node in nt.nodes:
        if node.type == "BSDF_PRINCIPLED":
            bc = node.inputs.get("Base Color")
            if bc is not None:
                if bc.is_linked and bc.links:
                    src = bc.links[0].from_node
                    if src.type == "TEX_IMAGE" and _is_image_valid(getattr(src, "image", None)):
                        return src.image, tuple(bc.default_value)
                return None, tuple(bc.default_value)

    for node in nt.nodes:
        if node.type == "TEX_IMAGE" and _is_image_valid(getattr(node, "image", None)):
            return node.image, default_rgba

    return None, default_rgba


def convert_imported_materials_to_toon(
    objects: list[bpy.types.Object],
    threshold: float = 0.34,
    ao_factor: float = 0.16,
) -> int:
    """Convert imported GLB materials into crisp, magenta-proof 2-band cel shaders."""
    converted_mats: set[str] = set()
    for obj in objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None or mat.name in converted_mats:
                continue
            if mat.name.startswith("InkOutline") or mat.get("toon_converted", False):
                continue

            img, base_rgba = _find_base_color_source(mat)
            if not _is_image_valid(img):
                img = None

            nodes, links = _ensure_nodes(mat)
            out = nodes.new("ShaderNodeOutputMaterial")
            out.location = (820, 0)

            diffuse = nodes.new("ShaderNodeBsdfDiffuse")
            diffuse.location = (-520, -180)
            diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

            s2rgb = nodes.new("ShaderNodeShaderToRGB")
            s2rgb.location = (-280, -180)
            links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

            ramp = nodes.new("ShaderNodeValToRGB")
            ramp.location = (-40, -180)
            ramp.color_ramp.interpolation = "CONSTANT"
            ramp.color_ramp.elements[0].position = 0.0
            ramp.color_ramp.elements[0].color = (0.58, 0.56, 0.70, 1.0)
            ramp.color_ramp.elements[1].position = float(threshold)
            ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

            ao = nodes.new("ShaderNodeAmbientOcclusion")
            ao.location = (-40, -400)
            ao.samples = 4
            ao.inputs["Distance"].default_value = 0.55

            ao_mix = nodes.new("ShaderNodeMix")
            ao_mix.data_type = "RGBA"
            ao_mix.blend_type = "MULTIPLY"
            ao_mix.location = (260, -220)
            ao_mix.inputs["Factor"].default_value = float(ao_factor)
            links.new(ramp.outputs["Color"], ao_mix.inputs["A"])
            links.new(ao.outputs["Color"], ao_mix.inputs["B"])

            final_mix = nodes.new("ShaderNodeMix")
            final_mix.data_type = "RGBA"
            final_mix.blend_type = "MULTIPLY"
            final_mix.location = (540, 20)
            final_mix.inputs["Factor"].default_value = 1.0

            if img is not None:
                tex = nodes.new("ShaderNodeTexImage")
                tex.location = (-260, 160)
                tex.image = img
                links.new(tex.outputs["Color"], final_mix.inputs["A"])
            else:
                final_mix.inputs["A"].default_value = base_rgba

            links.new(ao_mix.outputs["Result"], final_mix.inputs["B"])
            links.new(final_mix.outputs["Result"], out.inputs["Surface"])

            mat["toon_converted"] = True
            converted_mats.add(mat.name)

    return len(converted_mats)


def make_logo_decal_mat(name: str, logo_path: str | Path) -> bpy.types.Material | None:
    """Load PNG logo and cleanly key out pure-white background (zero white halo) onto the green hoodie."""
    p = Path(logo_path)
    if not p.is_file():
        print(f"[LOGO] Not found: {p}", flush=True)
        return None

    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    img = bpy.data.images.load(str(p), check_existing=True)
    if hasattr(img, "pack"):
        try:
            img.pack()
        except Exception:
            pass
    print(f"[LOGO] Loaded hoodie logo {p} ({img.size[0]}x{img.size[1]})", flush=True)

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (920, 0)

    tex = nodes.new("ShaderNodeTexImage")
    tex.location = (-560, 120)
    tex.image = img
    tex.extension = "CLIP"

    # Key out near-white background in linear space: min(R,G,B) > 0.48..0.76 -> transparent
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-300, 320)
    links.new(tex.outputs["Color"], sep.inputs["Vector"])

    min_rg = nodes.new("ShaderNodeMath")
    min_rg.operation = "MINIMUM"
    min_rg.location = (-100, 360)
    links.new(sep.outputs["X"], min_rg.inputs[0])
    links.new(sep.outputs["Y"], min_rg.inputs[1])

    min_rgb = nodes.new("ShaderNodeMath")
    min_rgb.operation = "MINIMUM"
    min_rgb.location = (80, 320)
    links.new(min_rg.outputs["Value"], min_rgb.inputs[0])
    links.new(sep.outputs["Z"], min_rgb.inputs[1])

    key_ramp = nodes.new("ShaderNodeValToRGB")
    key_ramp.location = (260, 320)
    key_ramp.color_ramp.interpolation = "LINEAR"
    key_ramp.color_ramp.elements[0].position = 0.48
    key_ramp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    key_ramp.color_ramp.elements[1].position = 0.76
    key_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    links.new(min_rgb.outputs["Value"], key_ramp.inputs["Fac"])

    alpha_mul = nodes.new("ShaderNodeMath")
    alpha_mul.operation = "MULTIPLY"
    alpha_mul.use_clamp = True
    alpha_mul.location = (520, 260)
    links.new(key_ramp.outputs["Color"], alpha_mul.inputs[0])
    links.new(tex.outputs["Alpha"], alpha_mul.inputs[1])

    # Cel-shaded ink tint so logo blends naturally with hoodie lighting
    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-300, -180)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-100, -180)
    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

    lit_ramp = nodes.new("ShaderNodeValToRGB")
    lit_ramp.location = (100, -180)
    lit_ramp.color_ramp.interpolation = "CONSTANT"
    lit_ramp.color_ramp.elements[0].position = 0.0
    lit_ramp.color_ramp.elements[0].color = (0.74, 0.74, 0.82, 1.0)
    lit_ramp.color_ramp.elements[1].position = 0.34
    lit_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(s2rgb.outputs["Color"], lit_ramp.inputs["Fac"])

    col_mix = nodes.new("ShaderNodeMix")
    col_mix.data_type = "RGBA"
    col_mix.blend_type = "MULTIPLY"
    col_mix.location = (340, -60)
    col_mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], col_mix.inputs["A"])
    links.new(lit_ramp.outputs["Color"], col_mix.inputs["B"])

    em = nodes.new("ShaderNodeEmission")
    em.location = (540, -80)
    em.inputs["Strength"].default_value = 1.0
    links.new(col_mix.outputs["Result"], em.inputs["Color"])

    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (540, 80)

    mix_sh = nodes.new("ShaderNodeMixShader")
    mix_sh.location = (740, 20)
    links.new(alpha_mul.outputs["Value"], mix_sh.inputs["Fac"])
    links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    links.new(em.outputs["Emission"], mix_sh.inputs[2])
    links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    return mat


def make_emission_mat(name: str, color_hex: str, strength: float = 1.0) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (300, 0)
    em = nodes.new("ShaderNodeEmission")
    em.location = (0, 0)
    em.inputs["Color"].default_value = hex_to_rgba(color_hex)
    em.inputs["Strength"].default_value = float(strength)
    links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def make_outline_mat(name: str = "InkOutline", color_hex: str = "#0E1117") -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = make_emission_mat(name=name, color_hex=color_hex, strength=1.0)
    mat.use_backface_culling = True
    return mat


def add_outline(obj: bpy.types.Object, thickness: float = 0.012) -> bpy.types.Modifier | None:
    if obj.type not in {"MESH", "FONT"} or obj.data is None:
        return None

    outline_mat = make_outline_mat()
    if len(obj.data.materials) == 0:
        obj.data.materials.append(make_toon_mat("DefaultToonFallback", "#E5E7EB", "#9CA3AF"))
    if len(obj.data.materials) == 1:
        obj.data.materials.append(outline_mat)
    else:
        obj.data.materials[1] = outline_mat

    mod = obj.modifiers.get("InkOutlineSolidify")
    if mod is None:
        mod = obj.modifiers.new(name="InkOutlineSolidify", type="SOLIDIFY")
    mod.thickness = abs(float(thickness))
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.material_offset = 1
    mod.use_rim = False
    return mod


def create_floating_level(
    text: str,
    location: tuple[float, float, float],
    color_hex: str = "#FFFFFF",
    scale: float = 0.42,
    camera_obj: bpy.types.Object | None = None,
    name: str | None = None,
    collection: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    obj_name = name or f"LevelBadge_{text}"
    font_data = bpy.data.curves.new(name=f"{obj_name}_Curve", type="FONT")
    font_data.body = str(text)
    font_data.align_x = "CENTER"
    font_data.align_y = "CENTER"
    font_data.extrude = 0.065
    font_data.bevel_depth = 0.012
    font_data.bevel_resolution = 3

    obj = bpy.data.objects.new(obj_name, font_data)
    target_coll = collection or bpy.context.scene.collection
    target_coll.objects.link(obj)
    obj.location = location
    obj.scale = (scale, scale, scale)

    em_mat = make_emission_mat(f"LevelEmit_{color_hex.lstrip('#')}", color_hex, strength=1.45)
    font_data.materials.clear()
    font_data.materials.append(em_mat)
    add_outline(obj, thickness=0.028)
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False

    if camera_obj is not None:
        constraint = obj.constraints.new(type="TRACK_TO")
        constraint.target = camera_obj
        constraint.track_axis = "TRACK_Z"
        constraint.up_axis = "UP_Y"

    return obj


def _bb_draw_disk(buf: list[float], w: int, h: int, cx: float, cy: float, r: float, rgba: tuple) -> None:
    x0 = max(0, int(cx - r - 1))
    x1 = min(w - 1, int(cx + r + 1))
    y0 = max(0, int(cy - r - 1))
    y1 = min(h - 1, int(cy + r + 1))
    r2 = r * r
    for y in range(y0, y1 + 1):
        dy = y - cy
        for x in range(x0, x1 + 1):
            dx = x - cx
            if dx * dx + dy * dy <= r2:
                idx = (y * w + x) * 4
                buf[idx], buf[idx + 1], buf[idx + 2], buf[idx + 3] = rgba


def _bb_draw_segment(buf: list[float], w: int, h: int, x0: float, y0: float, x1: float, y1: float, r: float, rgba: tuple) -> None:
    steps = max(4, int(math.hypot(x1 - x0, y1 - y0) * 1.2))
    for i in range(steps + 1):
        t = i / steps
        _bb_draw_disk(buf, w, h, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, rgba)


def make_billboard_texture(name: str, kind: str = "sunburst_900", size: int = 512) -> bpy.types.Image:
    existing = bpy.data.images.get(name)
    if existing is not None:
        return existing

    w = int(size)
    h = int(size * 0.56)
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True)
    buf = [0.0] * (w * h * 4)

    cx, cy = w * 0.5, h * 0.5
    ink = (0.05, 0.06, 0.08, 1.0)
    border = max(8, int(w * 0.024))

    if kind == "sunburst_900":
        c1 = hex_to_rgba("#FFB703")
        c2 = hex_to_rgba("#FFD644")
        rays = 18
        for y in range(h):
            dy = y - cy
            for x in range(w):
                if x < border or x >= w - border or y < border or y >= h - border:
                    col = ink
                else:
                    ang = math.atan2(dy, x - cx) + math.pi
                    sector = int((ang / math.tau) * rays) % 2
                    col = c1 if sector == 0 else c2
                idx = (y * w + x) * 4
                buf[idx], buf[idx + 1], buf[idx + 2], buf[idx + 3] = col
    elif kind == "scale_100_900":
        c1 = hex_to_rgba("#1A66E8")
        c2 = hex_to_rgba("#2B82FF")
        gold = hex_to_rgba("#FACC15")
        red = hex_to_rgba("#EF4444")
        rays = 16
        for y in range(h):
            dy = y - cy
            for x in range(w):
                if x < border or x >= w - border or y < border or y >= h - border:
                    col = ink
                else:
                    ang = math.atan2(dy, x - cx) + math.pi
                    sector = int((ang / math.tau) * rays) % 2
                    col = c1 if sector == 0 else c2
                idx = (y * w + x) * 4
                buf[idx], buf[idx + 1], buf[idx + 2], buf[idx + 3] = col

        _bb_draw_segment(buf, w, h, cx, h * 0.16, cx, h * 0.66, 13.0, ink)
        _bb_draw_segment(buf, w, h, cx, h * 0.16, cx, h * 0.66, 9.0, gold)
        _bb_draw_segment(buf, w, h, cx - w * 0.14, h * 0.16, cx + w * 0.14, h * 0.16, 14.0, ink)
        _bb_draw_segment(buf, w, h, cx - w * 0.14, h * 0.16, cx + w * 0.14, h * 0.16, 9.5, gold)

        lx, ly = w * 0.23, h * 0.68
        rx, ry = w * 0.77, h * 0.52
        _bb_draw_segment(buf, w, h, lx, ly, rx, ry, 12.0, ink)
        _bb_draw_segment(buf, w, h, lx, ly, rx, ry, 7.5, gold)

        _bb_draw_disk(buf, w, h, cx, h * 0.60, 18.0, ink)
        _bb_draw_disk(buf, w, h, cx, h * 0.60, 13.0, red)

        for px, py, pan_y in ((lx, ly, h * 0.42), (rx, ry, h * 0.26)):
            _bb_draw_segment(buf, w, h, px, py, px - 42, pan_y, 5.5, ink)
            _bb_draw_segment(buf, w, h, px, py, px + 42, pan_y, 5.5, ink)
            _bb_draw_segment(buf, w, h, px, py, px - 42, pan_y, 2.8, gold)
            _bb_draw_segment(buf, w, h, px, py, px + 42, pan_y, 2.8, gold)
            _bb_draw_segment(buf, w, h, px - 56, pan_y, px + 56, pan_y, 14.0, ink)
            _bb_draw_segment(buf, w, h, px - 56, pan_y, px + 56, pan_y, 9.5, gold)
    else:
        raise ValueError(f"Unknown billboard texture kind: {kind!r}")

    img.pixels.foreach_set(buf)
    if hasattr(img, "pack"):
        try:
            img.pack()
        except Exception:
            pass
    return img


def make_billboard_material(name: str, kind: str = "sunburst_900", size: int = 512, strength: float = 1.15) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    em = nodes.new("ShaderNodeEmission")
    em.location = (180, 0)
    em.inputs["Strength"].default_value = float(strength)
    tex = nodes.new("ShaderNodeTexImage")
    tex.location = (-140, 0)
    tex.image = make_billboard_texture(f"{name}_Tex", kind=kind, size=size)
    links.new(tex.outputs["Color"], em.inputs["Color"])
    links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat
