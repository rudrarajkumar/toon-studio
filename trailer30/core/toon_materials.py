"""Toon shading, imported-material cel conversion, brick shader, outlines, and level badges."""

from __future__ import annotations

import bpy


def hex_to_rgba(color_hex: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """Convert '#RRGGBB' (or 'RRGGBB') hex string to linear RGBA tuple."""
    h = color_hex.strip().lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Expected 6-digit hex color, got {color_hex!r}")
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (_lin(r), _lin(g), _lin(b), float(alpha))


def _ensure_nodes(mat: bpy.types.Material) -> tuple[bpy.types.Nodes, bpy.types.NodeLinks]:
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return nt.nodes, nt.links


def make_toon_mat(
    name: str,
    lit_hex: str,
    shadow_hex: str,
    threshold: float = 0.42,
) -> bpy.types.Material:
    """Create stepped cel shader: Diffuse BSDF -> Shader to RGB -> CONSTANT ColorRamp."""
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
    wall_hex: str = "#F4A261",
    shadow_hex: str = "#C87544",
    mortar_hex: str = "#8C5332",
    scale: float = 5.5,
) -> bpy.types.Material:
    """Procedural cartoon brick wall shader routed into a 2-band cel-shader."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (760, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-680, 160)

    brick = nodes.new("ShaderNodeTexBrick")
    brick.location = (-420, 160)
    brick.inputs["Scale"].default_value = float(scale)
    brick.inputs["Mortar Size"].default_value = 0.025
    brick.inputs["Mortar Smooth"].default_value = 0.0
    brick.inputs["Color1"].default_value = hex_to_rgba(wall_hex)
    brick.inputs["Color2"].default_value = hex_to_rgba(shadow_hex)
    brick.inputs["Mortar"].default_value = hex_to_rgba(mortar_hex)
    brick.offset = 0.5
    links.new(tex_coord.outputs["Object"], brick.inputs["Vector"])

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
    ramp.color_ramp.elements[0].color = (0.58, 0.54, 0.64, 1.0)
    ramp.color_ramp.elements[1].position = 0.38
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (440, 40)
    mix.inputs["Factor"].default_value = 1.0
    links.new(brick.outputs["Color"], mix.inputs["A"])
    links.new(ramp.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], out.inputs["Surface"])
    return mat


def _find_base_color_source(mat: bpy.types.Material) -> tuple[bpy.types.Image | None, tuple[float, float, float, float]]:
    """Extract existing Image Texture or Base Color from an imported material."""
    default_rgba = (0.82, 0.84, 0.88, 1.0)
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return None, default_rgba

    # First check Principled BSDF Base Color socket
    for node in nt.nodes:
        if node.type == "BSDF_PRINCIPLED":
            bc = node.inputs.get("Base Color")
            if bc is not None:
                if bc.is_linked and bc.links:
                    src = bc.links[0].from_node
                    if src.type == "TEX_IMAGE" and getattr(src, "image", None) is not None:
                        return src.image, tuple(bc.default_value)
                return None, tuple(bc.default_value)

    # Fallback: any image texture node
    for node in nt.nodes:
        if node.type == "TEX_IMAGE" and getattr(node, "image", None) is not None:
            return node.image, default_rgba

    return None, default_rgba


def convert_imported_materials_to_toon(
    objects: list[bpy.types.Object],
    threshold: float = 0.38,
    ao_factor: float = 0.22,
) -> int:
    """Convert imported PBR materials into unified 2-band cel shaders using ShaderNodeMix (RGBA)."""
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
            nodes, links = _ensure_nodes(mat)

            out = nodes.new("ShaderNodeOutputMaterial")
            out.location = (820, 0)

            # Lighting band: Diffuse BSDF -> ShaderToRGB -> 2-band CONSTANT ColorRamp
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
            ramp.color_ramp.elements[0].color = (0.58, 0.56, 0.68, 1.0)
            ramp.color_ramp.elements[1].position = float(threshold)
            ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

            # Subtle Ambient Occlusion corner darkening
            ao = nodes.new("ShaderNodeAmbientOcclusion")
            ao.location = (-40, -400)
            ao.samples = 4
            ao.inputs["Distance"].default_value = 0.65

            ao_mix = nodes.new("ShaderNodeMix")
            ao_mix.data_type = "RGBA"
            ao_mix.blend_type = "MULTIPLY"
            ao_mix.location = (260, -220)
            ao_mix.inputs["Factor"].default_value = float(ao_factor)
            links.new(ramp.outputs["Color"], ao_mix.inputs["A"])
            links.new(ao.outputs["Color"], ao_mix.inputs["B"])

            # Multiply original albedo (Image Texture or Base Color) with toon light + AO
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


def make_emission_mat(name: str, color_hex: str, strength: float = 1.0) -> bpy.types.Material:
    """Create flat unlit emission material."""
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


def make_outline_mat(name: str = "InkOutline", color_hex: str = "#0B0B0F") -> bpy.types.Material:
    """Create backface-culled Emission ink outline material."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = make_emission_mat(name=name, color_hex=color_hex, strength=1.0)
    mat.use_backface_culling = True
    return mat


def add_outline(obj: bpy.types.Object, thickness: float = 0.018) -> bpy.types.Modifier | None:
    """Append InkOutline to material slot 1 and add flipped-normal SOLIDIFY modifier."""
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
    scale: float = 0.45,
    camera_obj: bpy.types.Object | None = None,
    name: str | None = None,
    collection: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    """Create bold rounded 3D FONT level indicator with crisp white fill and thick dark outline."""
    obj_name = name or f"LevelBadge_{text}"
    font_data = bpy.data.curves.new(name=f"{obj_name}_Curve", type="FONT")
    font_data.body = str(text)
    font_data.align_x = "CENTER"
    font_data.align_y = "CENTER"
    font_data.extrude = 0.075
    font_data.bevel_depth = 0.015
    font_data.bevel_resolution = 3

    obj = bpy.data.objects.new(obj_name, font_data)
    target_coll = collection or bpy.context.scene.collection
    target_coll.objects.link(obj)
    obj.location = location
    obj.scale = (scale, scale, scale)

    em_mat = make_emission_mat(f"LevelEmit_{color_hex.lstrip('#')}", color_hex, strength=1.6)
    font_data.materials.clear()
    font_data.materials.append(em_mat)
    add_outline(obj, thickness=0.032)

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
    import math

    steps = max(4, int(math.hypot(x1 - x0, y1 - y0) * 1.2))
    for i in range(steps + 1):
        t = i / steps
        _bb_draw_disk(buf, w, h, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, rgba)


def make_billboard_texture(name: str, kind: str = "sunburst_900", size: int = 512) -> bpy.types.Image:
    """Pure-Python cartoon billboard texture generator (zero Pillow dependency)."""
    import math

    existing = bpy.data.images.get(name)
    if existing is not None:
        return existing

    w = int(size)
    h = int(size * 0.56)
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True)
    buf = [0.0] * (w * h * 4)

    cx, cy = w * 0.5, h * 0.5
    ink = (0.04, 0.04, 0.06, 1.0)
    border = max(8, int(w * 0.022))

    if kind == "sunburst_900":
        c1 = hex_to_rgba("#FFC300")
        c2 = hex_to_rgba("#FFD84D")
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
        c1 = hex_to_rgba("#1D6FE8")
        c2 = hex_to_rgba("#2E86FF")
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

        # Center golden pillar & base
        _bb_draw_segment(buf, w, h, cx, h * 0.16, cx, h * 0.66, 13.0, ink)
        _bb_draw_segment(buf, w, h, cx, h * 0.16, cx, h * 0.66, 9.0, gold)
        _bb_draw_segment(buf, w, h, cx - w * 0.14, h * 0.16, cx + w * 0.14, h * 0.16, 14.0, ink)
        _bb_draw_segment(buf, w, h, cx - w * 0.14, h * 0.16, cx + w * 0.14, h * 0.16, 9.5, gold)

        # Tilted beam: left lower (100 heavier/lower), right higher (900)
        lx, ly = w * 0.23, h * 0.56
        rx, ry = w * 0.77, h * 0.70
        _bb_draw_segment(buf, w, h, lx, ly, rx, ry, 12.0, ink)
        _bb_draw_segment(buf, w, h, lx, ly, rx, ry, 7.5, gold)

        # Red fulcrum dot with ink border
        _bb_draw_disk(buf, w, h, cx, h * 0.63, 18.0, ink)
        _bb_draw_disk(buf, w, h, cx, h * 0.63, 13.0, red)

        # Hanging chains & golden scale pans
        for px, py, pan_y in ((lx, ly, h * 0.30), (rx, ry, h * 0.44)):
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


def make_billboard_material(name: str, kind: str = "sunburst_900", size: int = 512, strength: float = 1.2) -> bpy.types.Material:
    """Create unlit emissive material using make_billboard_texture()."""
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
