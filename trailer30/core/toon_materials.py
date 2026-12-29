"""Soft-stepped 'In Your Shoes' toon shaders, shadow-preserving sky world, per-instance GLB tinting, haze, brick, puddle, and logos."""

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


def _brighten_rgba(rgba: tuple[float, float, float, float], mul: float = 1.07) -> tuple[float, float, float, float]:
    return (min(1.0, rgba[0] * mul), min(1.0, rgba[1] * mul), min(1.0, rgba[2] * mul), rgba[3])


def _ensure_nodes(mat: bpy.types.Material):
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return nt.nodes, nt.links


def _rgba_in(mix_node, name: str):
    """Explicitly return the RGBA-typed input socket ('A' or 'B') on ShaderNodeMix."""
    for sock in mix_node.inputs:
        if sock.type == "RGBA" and sock.name == name:
            return sock
    return mix_node.inputs[name]


def _rgba_out(mix_node):
    """Explicitly return the RGBA-typed Result output socket on ShaderNodeMix."""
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
    horizon_hex: str = "#E0F2FE",
    zenith_hex: str = "#5AB0F5",
    camera_strength: float = 0.95,
    ambient_strength: float = 0.15,
) -> bpy.types.World:
    """Split sky background via LightPath so camera sees vibrant sky while diffuse bounce stays low enough for crisp cast shadows."""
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
    out.location = (760, 0)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-440, 0)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-240, 0)
    links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-20, 0)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_to_rgba(horizon_hex)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_to_rgba(zenith_hex)
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])

    bg_cam = nodes.new("ShaderNodeBackground")
    bg_cam.location = (280, 120)
    bg_cam.inputs["Strength"].default_value = float(camera_strength)
    links.new(ramp.outputs["Color"], bg_cam.inputs["Color"])

    bg_amb = nodes.new("ShaderNodeBackground")
    bg_amb.location = (280, -100)
    bg_amb.inputs["Strength"].default_value = float(ambient_strength)
    links.new(ramp.outputs["Color"], bg_amb.inputs["Color"])

    lp = nodes.new("ShaderNodeLightPath")
    lp.location = (280, 320)

    mix_sh = nodes.new("ShaderNodeMixShader")
    mix_sh.location = (540, 20)
    links.new(lp.outputs["Is Camera Ray"], mix_sh.inputs["Fac"])
    links.new(bg_amb.outputs["Background"], mix_sh.inputs[1])
    links.new(bg_cam.outputs["Background"], mix_sh.inputs[2])
    links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return world


def _attach_distance_haze(
    nodes,
    links,
    surface_socket,
    out_node,
    haze_hex: str = "#CBE8FF",
    start_dist: float = 65.0,
    end_dist: float = 260.0,
    max_strength: float = 0.62,
) -> None:
    """Zero-cost GPU atmospheric depth haze blending distant buildings softly into sky horizon."""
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
    links.new(mr.outputs["Result"], haze_mix.inputs[0])
    links.new(surface_socket, _rgba_in(haze_mix, "A"))

    out_node.location = (1160, 0)
    links.new(_rgba_out(haze_mix), out_node.inputs["Surface"])


def make_toon_mat(
    name: str,
    lit_hex: str,
    shadow_hex: str,
    threshold: float = 0.34,
    softness: float = 0.08,
    haze: bool = False,
) -> bpy.types.Material:
    """Soft-stepped stylized toon shader (smooth shadow feather + crisp cast-shadow response)."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=name)
    nodes, links = _ensure_nodes(mat)

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (620, 0)

    lit_rgba = hex_to_rgba(lit_hex)
    shd_rgba = hex_to_rgba(shadow_hex)
    hi_rgba = _brighten_rgba(lit_rgba, 1.07)

    t0 = max(0.02, min(0.84, float(threshold) - float(softness) * 0.5))
    t1 = max(t0 + 0.02, min(0.90, float(threshold) + float(softness) * 0.5))

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (220, 0)
    ramp.color_ramp.interpolation = "LINEAR"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.0
    elems[0].color = shd_rgba
    elems[1].position = 0.94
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
    links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

    if haze:
        _attach_distance_haze(nodes, links, ramp.outputs["Color"], out)
    else:
        links.new(ramp.outputs["Color"], out.inputs["Surface"])
    return mat


def make_brick_toon_mat(
    name: str,
    wall_hex: str = "#E2C3A3",
    shadow_hex: str = "#D4B08C",
    mortar_hex: str = "#B5957A",
    scale: float = 1.45,
) -> bpy.types.Material:
    """Warm, soft-stepped horizontal-course cartoon brick shader using (X+Y, Z) wall mapping."""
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
    elems[0].color = (0.56, 0.54, 0.68, 1.0)
    elems[1].position = 0.92
    elems[1].color = (1.04, 1.02, 0.98, 1.0)
    e1 = elems.new(0.28)
    e1.color = (0.58, 0.56, 0.70, 1.0)
    e2 = elems.new(0.40)
    e2.color = (1.0, 0.99, 0.96, 1.0)
    links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (20, -380)
    ao.samples = 4
    ao.inputs["Distance"].default_value = 0.9

    ao_mix = nodes.new("ShaderNodeMix")
    ao_mix.data_type = "RGBA"
    ao_mix.blend_type = "MULTIPLY"
    ao_mix.location = (300, -180)
    ao_mix.inputs[0].default_value = 0.22
    links.new(ramp.outputs["Color"], _rgba_in(ao_mix, "A"))
    links.new(ao.outputs["Color"], _rgba_in(ao_mix, "B"))

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (560, 40)
    mix.inputs[0].default_value = 1.0
    links.new(brick.outputs["Color"], _rgba_in(mix, "A"))
    links.new(_rgba_out(ao_mix), _rgba_in(mix, "B"))
    links.new(_rgba_out(mix), out.inputs["Surface"])
    return mat


def make_puddle_mat(name: str = "AlleyPuddleWater") -> bpy.types.Material:
    """Stylized sky-reflecting cartoon puddle shader (clean with use_raytracing=False, zero black ring)."""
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

    # Soft sky-blue reflection gradient with crisp bright sky highlight band
    sky_ramp = nodes.new("ShaderNodeValToRGB")
    sky_ramp.location = (-80, 120)
    sky_ramp.color_ramp.interpolation = "LINEAR"
    el = sky_ramp.color_ramp.elements
    el[0].position = 0.0
    el[0].color = hex_to_rgba("#649FD1")
    el[1].position = 1.0
    el[1].color = hex_to_rgba("#A9DCFF")
    e_mid = el.new(0.58)
    e_mid.color = hex_to_rgba("#D8F1FF")
    links.new(sep.outputs["Y"], sky_ramp.inputs["Fac"])

    # Subtle ambient lighting modulation so puddle still feels grounded in the alley
    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-320, -160)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-120, -160)
    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])

    lit_ramp = nodes.new("ShaderNodeValToRGB")
    lit_ramp.location = (80, -160)
    lit_ramp.color_ramp.elements[0].position = 0.24
    lit_ramp.color_ramp.elements[0].color = (0.78, 0.82, 0.92, 1.0)
    lit_ramp.color_ramp.elements[1].position = 0.42
    lit_ramp.color_ramp.elements[1].color = (1.05, 1.05, 1.05, 1.0)
    links.new(s2rgb.outputs["Color"], lit_ramp.inputs["Fac"])

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.location = (380, 20)
    mix.inputs[0].default_value = 1.0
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
    threshold: float = 0.34,
    ao_factor: float = 0.24,
) -> int:
    """Convert imported GLBs into soft-stepped cel shaders with per-instance Object Color tinting & distance haze."""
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
            elems[0].color = (0.54, 0.56, 0.72, 1.0)
            elems[1].position = 0.94
            elems[1].color = (1.05, 1.03, 0.99, 1.0)
            e1 = elems.new(max(0.05, float(threshold) - 0.06))
            e1.color = (0.58, 0.58, 0.74, 1.0)
            e2 = elems.new(min(0.88, float(threshold) + 0.08))
            e2.color = (1.0, 0.99, 0.97, 1.0)
            links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

            ao = nodes.new("ShaderNodeAmbientOcclusion")
            ao.location = (-120, -400)
            ao.samples = 4
            ao.inputs["Distance"].default_value = 0.8

            ao_mix = nodes.new("ShaderNodeMix")
            ao_mix.data_type = "RGBA"
            ao_mix.blend_type = "MULTIPLY"
            ao_mix.location = (180, -220)
            ao_mix.inputs[0].default_value = float(ao_factor)
            links.new(ramp.outputs["Color"], _rgba_in(ao_mix, "A"))
            links.new(ao.outputs["Color"], _rgba_in(ao_mix, "B"))

            obj_info = nodes.new("ShaderNodeObjectInfo")
            obj_info.location = (-260, 340)

            tint_mix = nodes.new("ShaderNodeMix")
            tint_mix.data_type = "RGBA"
            tint_mix.blend_type = "MULTIPLY"
            tint_mix.location = (120, 180)
            tint_mix.inputs[0].default_value = 0.68
            links.new(obj_info.outputs["Color"], _rgba_in(tint_mix, "B"))

            if img is not None:
                tex = nodes.new("ShaderNodeTexImage")
                tex.location = (-260, 140)
                tex.image = img
                links.new(tex.outputs["Color"], _rgba_in(tint_mix, "A"))
            else:
                _rgba_in(tint_mix, "A").default_value = base_rgba

            final_mix = nodes.new("ShaderNodeMix")
            final_mix.data_type = "RGBA"
            final_mix.blend_type = "MULTIPLY"
            final_mix.location = (440, 20)
            final_mix.inputs[0].default_value = 1.0
            links.new(_rgba_out(tint_mix), _rgba_in(final_mix, "A"))
            links.new(_rgba_out(ao_mix), _rgba_in(final_mix, "B"))

            _attach_distance_haze(
                nodes,
                links,
                _rgba_out(final_mix),
                out,
                haze_hex="#CBE8FF",
                start_dist=65.0,
                end_dist=250.0,
                max_strength=0.60,
            )

            mat["toon_converted"] = True
            converted_mats.add(mat.name)

    return len(converted_mats)


def make_logo_decal_mat(name: str, logo_path: str | Path) -> bpy.types.Material | None:
    """Load PNG logo and cleanly key out pure-white background (zero halo) with soft-stepped lighting."""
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
    key_ramp.color_ramp.elements[0].position = 0.38
    key_ramp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    key_ramp.color_ramp.elements[1].position = 0.68
    key_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    links.new(min_rgb.outputs["Value"], key_ramp.inputs["Fac"])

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
    lit_ramp.color_ramp.elements[0].position = 0.24
    lit_ramp.color_ramp.elements[0].color = (0.74, 0.74, 0.84, 1.0)
    lit_ramp.color_ramp.elements[1].position = 0.42
    lit_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(s2rgb.outputs["Color"], lit_ramp.inputs["Fac"])

    col_mix = nodes.new("ShaderNodeMix")
    col_mix.data_type = "RGBA"
    col_mix.blend_type = "MULTIPLY"
    col_mix.location = (340, -60)
    col_mix.inputs[0].default_value = 1.0
    links.new(tex.outputs["Color"], _rgba_in(col_mix, "A"))
    links.new(lit_ramp.outputs["Color"], _rgba_in(col_mix, "B"))

    em = nodes.new("ShaderNodeEmission")
    em.location = (540, -80)
    em.inputs["Strength"].default_value = 1.0
    links.new(_rgba_out(col_mix), em.inputs["Color"])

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


def make_outline_mat(name: str = "InkOutline", color_hex: str = "#111622") -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing

    mat = make_emission_mat(name=name, color_hex=color_hex, strength=1.0)
    mat.use_backface_culling = True
    return mat


def add_outline(obj: bpy.types.Object, thickness: float = 0.010) -> bpy.types.Modifier | None:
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
    ink = (0.06, 0.07, 0.10, 1.0)
    border = max(8, int(w * 0.022))

    if kind == "sunburst_900":
        c1 = hex_to_rgba("#F59E0B")
        c2 = hex_to_rgba("#FCD34D")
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
        c2 = hex_to_rgba("#388BFF")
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

        _bb_draw_segment(buf, w, h, cx, h * 0.16, cx, h * 0.64, 12.0, ink)
        _bb_draw_segment(buf, w, h, cx, h * 0.16, cx, h * 0.64, 8.5, gold)
        _bb_draw_segment(buf, w, h, cx - w * 0.14, h * 0.16, cx + w * 0.14, h * 0.16, 13.0, ink)
        _bb_draw_segment(buf, w, h, cx - w * 0.14, h * 0.16, cx + w * 0.14, h * 0.16, 9.0, gold)

        lx, ly = w * 0.23, h * 0.68
        rx, ry = w * 0.77, h * 0.50
        _bb_draw_segment(buf, w, h, lx, ly, rx, ry, 11.0, ink)
        _bb_draw_segment(buf, w, h, lx, ly, rx, ry, 7.0, gold)

        _bb_draw_disk(buf, w, h, cx, h * 0.59, 17.0, ink)
        _bb_draw_disk(buf, w, h, cx, h * 0.59, 12.0, red)

        for px, py, pan_y in ((lx, ly, h * 0.44), (rx, ry, h * 0.25)):
            _bb_draw_segment(buf, w, h, px, py, px - 42, pan_y, 5.0, ink)
            _bb_draw_segment(buf, w, h, px, py, px + 42, pan_y, 5.0, ink)
            _bb_draw_segment(buf, w, h, px, py, px - 42, pan_y, 2.5, gold)
            _bb_draw_segment(buf, w, h, px, py, px + 42, pan_y, 2.5, gold)
            _bb_draw_segment(buf, w, h, px - 56, pan_y, px + 56, pan_y, 13.0, ink)
            _bb_draw_segment(buf, w, h, px - 56, pan_y, px + 56, pan_y, 8.5, gold)
    elif kind == "arrow_up":
        c1 = hex_to_rgba("#10B981")
        c2 = hex_to_rgba("#34D399")
        gold = hex_to_rgba("#FDE047")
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
        _bb_draw_segment(buf, w, h, cx, h * 0.18, cx, h * 0.72, 24.0, ink)
        _bb_draw_segment(buf, w, h, cx, h * 0.18, cx, h * 0.72, 18.0, gold)
        _bb_draw_segment(buf, w, h, cx, h * 0.80, cx - w * 0.14, h * 0.54, 18.0, ink)
        _bb_draw_segment(buf, w, h, cx, h * 0.80, cx + w * 0.14, h * 0.54, 18.0, ink)
        _bb_draw_segment(buf, w, h, cx, h * 0.80, cx - w * 0.14, h * 0.54, 12.0, gold)
        _bb_draw_segment(buf, w, h, cx, h * 0.80, cx + w * 0.14, h * 0.54, 12.0, gold)
    else:
        raise ValueError(f"Unknown billboard texture kind: {kind!r}")

    img.pixels.foreach_set(buf)
    if hasattr(img, "pack"):
        try:
            img.pack()
        except Exception:
            pass
    return img


def make_billboard_material(name: str, kind: str = "sunburst_900", size: int = 512, strength: float = 1.08) -> bpy.types.Material:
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
