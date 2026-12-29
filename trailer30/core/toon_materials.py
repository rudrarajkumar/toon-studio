"""Crisp 2-band 'In Your Shoes' cel shaders, smooth realistic sky-gradient glass, brick, puddle, haze & logos."""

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


def _brighten_rgba(rgba: tuple[float, float, float, float], mul: float = 1.06) -> tuple[float, float, float, float]:
    return (min(1.0, rgba[0] * mul), min(1.0, rgba[1] * mul), min(1.0, rgba[2] * mul), rgba[3])


def _ensure_nodes(mat: bpy.types.Material):
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return nt.nodes, nt.links


def _sock(sockets, *names: str):
    """Blender 4.x/5.x safe socket resolver (handles 'Fac' vs 'Factor' renames)."""
    for n in names:
        s = sockets.get(n)
        if s is not None:
            return s
    return sockets[0]


def _rgba_in(mix_node, name: str):
    for sock in mix_node.inputs:
        if sock.type == "RGBA" and sock.name == name:
            return sock
    return mix_node.inputs[name]


def _rgba_out(mix_node):
    for sock in mix_node.outputs:
        if sock.type == "RGBA":
            return sock
    return mix_node.outputs["Result"]


def _is_image_valid(img: bpy.types.Image | None) -> bool:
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


def setup_toon_sky_world(
    scene: bpy.types.Scene,
    name: str = "ToonSkyWorld",
    horizon_hex: str = "#EAF6FF",
    zenith_hex: str = "#5AB0F5",
    camera_strength: float = 0.96,
    ambient_strength: float = 0.13,
) -> bpy.types.World:
    """Split sky via LightPath: camera sees bright sky & soft clouds while low ambient preserves crisp cel shadows."""
    world = bpy.data.worlds.new(name)
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    if nt is None:
        return world

    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    out.location = (960, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-680, 0)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-480, 80)
    links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])

    sky_ramp = nodes.new("ShaderNodeValToRGB")
    sky_ramp.location = (-240, 120)
    sky_ramp.color_ramp.elements[0].position = 0.0
    sky_ramp.color_ramp.elements[0].color = hex_to_rgba(horizon_hex)
    sky_ramp.color_ramp.elements[1].position = 0.52
    sky_ramp.color_ramp.elements[1].color = hex_to_rgba(zenith_hex)
    links.new(sep.outputs["Z"], _sock(sky_ramp.inputs, "Fac", "Factor"))

    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-480, -180)
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 3.0
    noise.inputs["Roughness"].default_value = 0.45
    links.new(tex_coord.outputs["Generated"], noise.inputs["Vector"])

    cloud_ramp = nodes.new("ShaderNodeValToRGB")
    cloud_ramp.location = (-240, -180)
    cloud_ramp.color_ramp.elements[0].position = 0.56
    cloud_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    cloud_ramp.color_ramp.elements[1].position = 0.72
    cloud_ramp.color_ramp.elements[1].color = (0.50, 0.50, 0.50, 1.0)
    links.new(_sock(noise.outputs, "Fac", "Factor"), _sock(cloud_ramp.inputs, "Fac", "Factor"))

    z_mask = nodes.new("ShaderNodeMapRange")
    z_mask.clamp = True
    z_mask.location = (-240, -400)
    z_mask.inputs["From Min"].default_value = 0.05
    z_mask.inputs["From Max"].default_value = 0.22
    z_mask.inputs["To Min"].default_value = 0.0
    z_mask.inputs["To Max"].default_value = 1.0
    links.new(sep.outputs["Z"], z_mask.inputs["Value"])

    c_mul = nodes.new("ShaderNodeMath")
    c_mul.operation = "MULTIPLY"
    c_mul.location = (20, -240)
    links.new(cloud_ramp.outputs["Color"], c_mul.inputs[0])
    links.new(z_mask.outputs["Result"], c_mul.inputs[1])

    sky_mix = nodes.new("ShaderNodeMix")
    sky_mix.data_type = "RGBA"
    sky_mix.blend_type = "MIX"
    sky_mix.location = (220, 80)
    _rgba_in(sky_mix, "B").default_value = hex_to_rgba("#FFFDF8")
    links.new(c_mul.outputs["Value"], _sock(sky_mix.inputs, "Factor", "Fac"))
    links.new(sky_ramp.outputs["Color"], _rgba_in(sky_mix, "A"))

    bg_cam = nodes.new("ShaderNodeBackground")
    bg_cam.location = (480, 120)
    bg_cam.inputs["Strength"].default_value = float(camera_strength)
    links.new(_rgba_out(sky_mix), bg_cam.inputs["Color"])

    bg_amb = nodes.new("ShaderNodeBackground")
    bg_amb.location = (480, -100)
    bg_amb.inputs["Strength"].default_value = float(ambient_strength)
    links.new(sky_ramp.outputs["Color"], bg_amb.inputs["Color"])

    lp = nodes.new("ShaderNodeLightPath")
    lp.location = (480, 320)

    mix_sh = nodes.new("ShaderNodeMixShader")
    mix_sh.location = (740, 20)
    links.new(lp.outputs["Is Camera Ray"], _sock(mix_sh.inputs, "Fac", "Factor"))
    links.new(bg_amb.outputs["Background"], mix_sh.inputs[1])
    links.new(bg_cam.outputs["Background"], mix_sh.inputs[2])
    links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return world


def _attach_distance_haze(
    nodes,
    links,
    surface_socket,
    out_node,
    haze_hex: str = "#D7EEFF",
    start_dist: float = 60.0,
    end_dist: float = 250.0,
    max_strength: float = 0.62,
) -> None:
    cam_data = nodes.new("ShaderNodeCameraData")
    cam_data.location = (520, -280)

    mr = nodes.new("ShaderNodeMapRange")
    mr.location = (720, -280)
    mr.clamp = True
    mr.inputs["From Min"].default_value = float(start_dist)
    mr.inputs["From Max"].default_value = float(end_dist)
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = float(max_strength)
    links.new(cam_data.outputs["View Z Depth"], mr.inputs["Value"])

    haze_mix = nodes.new("ShaderNodeMix")
    haze_mix.data_type = "RGBA"
    haze_mix.blend_type = "MIX"
    haze_mix.location = (940, 0)
    _rgba_in(haze_mix, "B").default_value = hex_to_rgba(haze_hex)
    links.new(mr.outputs["Result"], _sock(haze_mix.inputs, "Factor", "Fac"))
    links.new(surface_socket, _rgba_in(haze_mix, "A"))

    out_node.location = (1160, 0)
    links.new(_rgba_out(haze_mix), out_node.inputs["Surface"])


def make_toon_mat(
    name: str,
    lit_hex: str,
    shadow_hex: str,
    threshold: float = 0.38,
    softness: float = 0.018,
    haze: bool = False,
) -> bpy.types.Material:
    """Crisp 2-band comic cel shader (bold hard-edged cel shadow band like 'In Your Shoes')."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (620, 0)

    lit_rgba = hex_to_rgba(lit_hex)
    shd_rgba = hex_to_rgba(shadow_hex)
    hi_rgba = _brighten_rgba(lit_rgba, 1.05)

    t0 = max(0.02, min(0.84, float(threshold) - float(softness) * 0.5))
    t1 = max(t0 + 0.008, min(0.90, float(threshold) + float(softness) * 0.5))

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (220, 0)
    ramp.color_ramp.interpolation = "LINEAR"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.0
    elems[0].color = shd_rgba
    elems[1].position = 0.96
    elems[1].color = hi_rgba
    e_shd = elems.new(t0)
    e_shd.color = shd_rgba
    e_lit = elems.new(t1)
    e_lit.color = lit_rgba

    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (0, 0)

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-220, 0)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])
    links.new(s2rgb.outputs["Color"], _sock(ramp.inputs, "Fac", "Factor"))

    if haze:
        _attach_distance_haze(nodes, links, ramp.outputs["Color"], out)
    else:
        links.new(ramp.outputs["Color"], out.inputs["Surface"])
    return mat


def make_glass_toon_mat(
    name: str = "CartoonWindowGlass",
    base_hex: str = "#63AEE8",
    deep_hex: str = "#386FAE",
    streak_hex: str = "#CFEAFF",
    streak_scale: float = 0.20,
    haze: bool = False,
) -> bpy.types.Material:
    """Clean, realistic stylized architectural glass: smooth vertical sky reflection + subtle Fresnel sheen (zero stripes)."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (860, 0)

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-740, 180)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-540, 180)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    grad_ramp = nodes.new("ShaderNodeValToRGB")
    grad_ramp.location = (-300, 220)
    grad_ramp.color_ramp.interpolation = "LINEAR"
    el = grad_ramp.color_ramp.elements
    el[0].position = 0.0
    el[0].color = hex_to_rgba(deep_hex)
    el[1].position = 1.0
    el[1].color = hex_to_rgba(streak_hex)
    e_mid = el.new(0.45)
    e_mid.color = hex_to_rgba(base_hex)
    links.new(sep.outputs["Z"], _sock(grad_ramp.inputs, "Fac", "Factor"))

    lw = nodes.new("ShaderNodeLayerWeight")
    lw.location = (-300, 0)
    lw.inputs["Blend"].default_value = 0.06

    sheen_mix = nodes.new("ShaderNodeMix")
    sheen_mix.data_type = "RGBA"
    sheen_mix.blend_type = "MIX"
    sheen_mix.location = (20, 140)
    _rgba_in(sheen_mix, "B").default_value = hex_to_rgba(streak_hex)
    links.new(lw.outputs["Facing"], _sock(sheen_mix.inputs, "Factor", "Fac"))
    links.new(grad_ramp.outputs["Color"], _rgba_in(sheen_mix, "A"))

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-460, -220)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-240, -220)
    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

    lit_ramp = nodes.new("ShaderNodeValToRGB")
    lit_ramp.location = (20, -220)
    lit_ramp.color_ramp.interpolation = "LINEAR"
    lit_ramp.color_ramp.elements[0].position = 0.34
    lit_ramp.color_ramp.elements[0].color = (0.64, 0.70, 0.86, 1.0)
    lit_ramp.color_ramp.elements[1].position = 0.40
    lit_ramp.color_ramp.elements[1].color = (1.04, 1.04, 1.04, 1.0)
    links.new(s2rgb.outputs["Color"], _sock(lit_ramp.inputs, "Fac", "Factor"))

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (360, 20)
    _sock(mix.inputs, "Factor", "Fac").default_value = 1.0
    links.new(_rgba_out(sheen_mix), _rgba_in(mix, "A"))
    links.new(lit_ramp.outputs["Color"], _rgba_in(mix, "B"))

    if haze:
        _attach_distance_haze(nodes, links, _rgba_out(mix), out)
    else:
        links.new(_rgba_out(mix), out.inputs["Surface"])
    return mat


def make_brick_toon_mat(
    name: str,
    wall_hex: str = "#E6C5A2",
    shadow_hex: str = "#D7B28E",
    mortar_hex: str = "#B59479",
    scale: float = 1.45,
) -> bpy.types.Material:
    """Warm, crisp 2-band cel horizontal-course cartoon brick shader using (X+Y, Z) wall mapping."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (860, 0)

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
    brick.inputs["Mortar Size"].default_value = 0.011
    brick.inputs["Mortar Smooth"].default_value = 0.2
    brick.inputs["Color1"].default_value = hex_to_rgba(wall_hex)
    brick.inputs["Color2"].default_value = hex_to_rgba(shadow_hex)
    brick.inputs["Mortar"].default_value = hex_to_rgba(mortar_hex)
    links.new(comb.outputs["Vector"], brick.inputs["Vector"])

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-460, -140)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-220, -140)
    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (20, -140)
    ramp.color_ramp.interpolation = "LINEAR"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.0
    elems[0].color = (0.54, 0.53, 0.68, 1.0)
    elems[1].position = 0.96
    elems[1].color = (1.04, 1.01, 0.96, 1.0)
    e1 = elems.new(0.35)
    e1.color = (0.56, 0.55, 0.70, 1.0)
    e2 = elems.new(0.39)
    e2.color = (1.0, 0.99, 0.96, 1.0)
    links.new(s2rgb.outputs["Color"], _sock(ramp.inputs, "Fac", "Factor"))

    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (20, -380)
    ao.samples = 4
    ao.inputs["Distance"].default_value = 0.9

    ao_mix = nodes.new("ShaderNodeMix")
    ao_mix.data_type = "RGBA"
    ao_mix.blend_type = "MULTIPLY"
    ao_mix.location = (300, -180)
    _sock(ao_mix.inputs, "Factor", "Fac").default_value = 0.22
    links.new(ramp.outputs["Color"], _rgba_in(ao_mix, "A"))
    links.new(ao.outputs["Color"], _rgba_in(ao_mix, "B"))

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (560, 40)
    _sock(mix.inputs, "Factor", "Fac").default_value = 1.0
    links.new(brick.outputs["Color"], _rgba_in(mix, "A"))
    links.new(_rgba_out(ao_mix), _rgba_in(mix, "B"))
    links.new(_rgba_out(mix), out.inputs["Surface"])
    return mat


def make_puddle_mat(name: str = "AlleyPuddleWater") -> bpy.types.Material:
    """Subtle wet-asphalt sky reflection puddle."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (640, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-520, 100)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-320, 100)
    links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])

    sky_ramp = nodes.new("ShaderNodeValToRGB")
    sky_ramp.location = (-80, 120)
    sky_ramp.color_ramp.interpolation = "LINEAR"
    el = sky_ramp.color_ramp.elements
    el[0].position = 0.0
    el[0].color = hex_to_rgba("#526885")
    el[1].position = 1.0
    el[1].color = hex_to_rgba("#8EBCE2")
    e_mid = el.new(0.60)
    e_mid.color = hex_to_rgba("#B4DAF5")
    links.new(sep.outputs["Y"], _sock(sky_ramp.inputs, "Fac", "Factor"))

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-320, -160)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-120, -160)
    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

    lit_ramp = nodes.new("ShaderNodeValToRGB")
    lit_ramp.location = (80, -160)
    lit_ramp.color_ramp.elements[0].position = 0.34
    lit_ramp.color_ramp.elements[0].color = (0.76, 0.80, 0.90, 1.0)
    lit_ramp.color_ramp.elements[1].position = 0.39
    lit_ramp.color_ramp.elements[1].color = (1.04, 1.04, 1.04, 1.0)
    links.new(s2rgb.outputs["Color"], _sock(lit_ramp.inputs, "Fac", "Factor"))

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (380, 20)
    _sock(mix.inputs, "Factor", "Fac").default_value = 1.0
    links.new(sky_ramp.outputs["Color"], _rgba_in(mix, "A"))
    links.new(lit_ramp.outputs["Color"], _rgba_in(mix, "B"))
    links.new(_rgba_out(mix), out.inputs["Surface"])
    return mat


def _find_base_color_source(mat: bpy.types.Material):
    default_rgba = (0.86, 0.88, 0.92, 1.0)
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
    threshold: float = 0.36,
    ao_factor: float = 0.22,
) -> int:
    """Convert imported GLBs into crisp 2-band sunlit cel shaders with per-instance Object Color tinting & haze."""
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

            diffuse = nodes.new("ShaderNodeBsdfDiffuse")
            diffuse.location = (-600, -180)
            diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

            s2rgb = nodes.new("ShaderNodeShaderToRGB")
            s2rgb.location = (-360, -180)
            links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

            ramp = nodes.new("ShaderNodeValToRGB")
            ramp.location = (-120, -180)
            ramp.color_ramp.interpolation = "LINEAR"
            elems = ramp.color_ramp.elements
            elems[0].position = 0.0
            elems[0].color = (0.54, 0.56, 0.74, 1.0)
            elems[1].position = 0.96
            elems[1].color = (1.06, 1.04, 0.99, 1.0)
            e1 = elems.new(max(0.05, float(threshold) - 0.015))
            e1.color = (0.56, 0.58, 0.76, 1.0)
            e2 = elems.new(min(0.88, float(threshold) + 0.018))
            e2.color = (1.02, 1.00, 0.96, 1.0)
            links.new(s2rgb.outputs["Color"], _sock(ramp.inputs, "Fac", "Factor"))

            ao = nodes.new("ShaderNodeAmbientOcclusion")
            ao.location = (-120, -400)
            ao.samples = 4
            ao.inputs["Distance"].default_value = 0.8

            ao_mix = nodes.new("ShaderNodeMix")
            ao_mix.data_type = "RGBA"
            ao_mix.blend_type = "MULTIPLY"
            ao_mix.location = (180, -220)
            _sock(ao_mix.inputs, "Factor", "Fac").default_value = float(ao_factor)
            links.new(ramp.outputs["Color"], _rgba_in(ao_mix, "A"))
            links.new(ao.outputs["Color"], _rgba_in(ao_mix, "B"))

            obj_info = nodes.new("ShaderNodeObjectInfo")
            obj_info.location = (-300, 340)

            tint_mix = nodes.new("ShaderNodeMix")
            tint_mix.data_type = "RGBA"
            tint_mix.blend_type = "MULTIPLY"
            tint_mix.location = (120, 180)
            _sock(tint_mix.inputs, "Factor", "Fac").default_value = 0.82
            links.new(obj_info.outputs["Color"], _rgba_in(tint_mix, "B"))

            if img is not None:
                tex = nodes.new("ShaderNodeTexImage")
                tex.location = (-300, 140)
                tex.image = img
                links.new(tex.outputs["Color"], _rgba_in(tint_mix, "A"))
            else:
                _rgba_in(tint_mix, "A").default_value = base_rgba

            final_mix = nodes.new("ShaderNodeMix")
            final_mix.data_type = "RGBA"
            final_mix.blend_type = "MULTIPLY"
            final_mix.location = (440, 20)
            _sock(final_mix.inputs, "Factor", "Fac").default_value = 1.0
            links.new(_rgba_out(tint_mix), _rgba_in(final_mix, "A"))
            links.new(_rgba_out(ao_mix), _rgba_in(final_mix, "B"))

            _attach_distance_haze(
                nodes,
                links,
                _rgba_out(final_mix),
                out,
                haze_hex="#D7EEFF",
                start_dist=65.0,
                end_dist=250.0,
                max_strength=0.60,
            )

            mat["toon_converted"] = True
            converted_mats.add(mat.name)

    return len(converted_mats)


def make_logo_decal_mat(name: str, logo_path: str | Path) -> bpy.types.Material | None:
    """Load PNG logo, key out white cleanly, and apply matching crisp 2-band cel lighting."""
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
    key_ramp.color_ramp.elements[0].position = 0.36
    key_ramp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    key_ramp.color_ramp.elements[1].position = 0.66
    key_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    links.new(min_rgb.outputs["Value"], _sock(key_ramp.inputs, "Fac", "Factor"))

    alpha_mul = nodes.new("ShaderNodeMath")
    alpha_mul.operation = "MULTIPLY"
    alpha_mul.use_clamp = True
    alpha_mul.location = (520, 260)
    links.new(key_ramp.outputs["Color"], alpha_mul.inputs[0])
    links.new(tex.outputs["Alpha"], alpha_mul.inputs[1])

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-300, -180)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-100, -180)
    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

    lit_ramp = nodes.new("ShaderNodeValToRGB")
    lit_ramp.location = (100, -180)
    lit_ramp.color_ramp.interpolation = "LINEAR"
    lit_ramp.color_ramp.elements[0].position = 0.35
    lit_ramp.color_ramp.elements[0].color = (0.68, 0.70, 0.80, 1.0)
    lit_ramp.color_ramp.elements[1].position = 0.39
    lit_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(s2rgb.outputs["Color"], _sock(lit_ramp.inputs, "Fac", "Factor"))

    col_mix = nodes.new("ShaderNodeMix")
    col_mix.data_type = "RGBA"
    col_mix.blend_type = "MULTIPLY"
    col_mix.location = (340, -60)
    _sock(col_mix.inputs, "Factor", "Fac").default_value = 1.0
    links.new(tex.outputs["Color"], _rgba_in(col_mix, "A"))
    links.new(lit_ramp.outputs["Color"], _rgba_in(col_mix, "B"))

    em = nodes.new("ShaderNodeEmission")
    em.location = (540, -80)
    em.inputs["Strength"].default_value = 1.08
    links.new(_rgba_out(col_mix), em.inputs["Color"])

    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (540, 80)

    mix_sh = nodes.new("ShaderNodeMixShader")
    mix_sh.location = (740, 20)
    links.new(alpha_mul.outputs["Value"], _sock(mix_sh.inputs, "Fac", "Factor"))
    links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    links.new(em.outputs["Emission"], mix_sh.inputs[2])
    links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    mat.use_fake_user = True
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


def make_outline_mat(name: str = "InkOutline", color_hex: str = "#111622") -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = make_emission_mat(name=name, color_hex=color_hex, strength=1.0)
    mat.use_backface_culling = True
    mat.use_fake_user = True
    return mat


def add_outline(obj: bpy.types.Object, thickness: float = 0.010) -> bpy.types.Modifier | None:
    if obj.type not in {"MESH", "FONT"} or obj.data is None:
        return None

    outline_mat = make_outline_mat()
    if len(obj.data.materials) == 0:
        obj.data.materials.append(make_toon_mat("DefaultToonFallback", "#E5E7EB", "#9CA3AF"))
    if len(obj.data.materials) == 1:
        obj.data.materials.append(outline_mat)
    elif obj.data.materials[1] is None:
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
    scale: float = 0.40,
    camera_obj: bpy.types.Object | None = None,
    name: str | None = None,
    collection: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    obj_name = name or f"LevelBadge_{text}"
    font_data = bpy.data.curves.new(name=f"{obj_name}_Curve", type="FONT")
    font_data.body = str(text)
    font_data.align_x = "CENTER"
    font_data.align_y = "CENTER"
    font_data.extrude = 0.05
    font_data.bevel_depth = 0.010
    font_data.bevel_resolution = 3

    obj = bpy.data.objects.new(obj_name, font_data)
    target_coll = collection or bpy.context.scene.collection
    target_coll.objects.link(obj)
    obj.location = location
    obj.scale = (scale, scale, scale)

    em_mat = make_emission_mat(f"LevelEmit_{color_hex.lstrip('#')}", color_hex, strength=1.35)
    font_data.materials.clear()
    font_data.materials.append(em_mat)
    add_outline(obj, thickness=0.024)
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False

    if camera_obj is not None:
        constraint = obj.constraints.new(type="TRACK_TO")
        constraint.target = camera_obj
        constraint.track_axis = "TRACK_Z"
        constraint.up_axis = "UP_Y"

    return obj
