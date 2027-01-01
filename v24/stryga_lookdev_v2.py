import re
"""
Stryga Lookdev V2.1 — Spike-Free Comic Outlines, 3-Tone Cel + 2D Crescent Shine,
Warm Golden Rim, Soft Fog Glow Halation, Cinematic Lens Flare (Streaks + Ghosts)
& Modular Diagonal Golden Sunrays.
"""
import bpy
import bmesh
import math
from mathutils import Vector

INK_MAT_NAME = "ATP_InkOutline"
INK_RGB_SRGB = (0.118, 0.106, 0.180)  # Deep navy-charcoal (#1E1B2E)

def srgb(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def get_or_create_ink_mat():
    m = bpy.data.materials.get(INK_MAT_NAME)
    if m is None:
        m = bpy.data.materials.new(INK_MAT_NAME)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (srgb(INK_RGB_SRGB[0]), srgb(INK_RGB_SRGB[1]), srgb(INK_RGB_SRGB[2]), 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "use_backface_culling_shadow"):
        m.use_backface_culling_shadow = True
    return m

def _is_outline_mat(name):
    low = name.lower()
    if any(fp in low for fp in ("pink", "sink", "drink", "link", "blink")):
        return False
    return bool(re.search(r'(?:^|[_\-\.\s])(ink|inkoutline|outline|contour|lineart)(?:$|[_\-\.\s])', low)) or low.endswith("_ink") or ("inkoutline" in low)

def _skip_cel_upgrade(mat):
    low = mat.name.lower()
    if any(k in low for k in (
        "face", "eye", "brow", "lash", "mouth", "decal", "logo", "kei", "blush",
        "sign", "poster", "chalk", "mural", "clock", "skybowl", "cloud",
        "ocean", "lake", "pond", "water", "sunray", "puddle", "flare", "glass", "mirror",
        "lantern", "glow", "bulb", "lamp_glow", "stryga_v7_sign"
    )):
        return True
    if mat.use_nodes:
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf and (bsdf.inputs["Alpha"].is_linked or bsdf.inputs["Alpha"].default_value < 0.96):
            return True
    return False

def _is_emissive_mat(mat):
    if not mat.use_nodes:
        return False
    for n in mat.node_tree.nodes:
        if n.type == 'EMISSION' and n.name != "STRYGA_V2_TOON_OUT":
            return True
        if n.type == 'BSDF_PRINCIPLED' and "Emission Strength" in n.inputs:
            if n.inputs["Emission Strength"].default_value > 0.30:
                return True
    return False

def upgrade_material_to_2d_shine_toon(mat, is_character=True, shine_strength=0.32, rim_strength=0.36):
    if not mat:
        return False
    if _is_outline_mat(mat.name):
        mat.use_nodes = True
        bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (srgb(INK_RGB_SRGB[0]), srgb(INK_RGB_SRGB[1]), srgb(INK_RGB_SRGB[2]), 1.0)
            bsdf.inputs["Roughness"].default_value = 1.0
            if "Specular IOR Level" in bsdf.inputs:
                bsdf.inputs["Specular IOR Level"].default_value = 0.0
        mat.use_backface_culling = True
        if hasattr(mat, "use_backface_culling_shadow"):
            mat.use_backface_culling_shadow = True
        return True

    if not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    if nt.nodes.get("STRYGA_V2_CEL_MIX") is not None:
        return False

    out_n = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not out_n or not bsdf:
        return False

    if _is_emissive_mat(mat):
        return False

    skip_cel = _skip_cel_upgrade(mat)

    # Calibrate Principled BSDF for BOTH clean GLB viewing AND cel lighting input
    bsdf.inputs["Roughness"].default_value = 0.68 if is_character else 0.80
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.14 if is_character else 0.09
    if not skip_cel and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.34 if is_character else 0.16
        bsdf.inputs["Coat Roughness"].default_value = 0.16

    if skip_cel:
        return True

    base_col_val = tuple(bsdf.inputs["Base Color"].default_value)
    base_col_link = bsdf.inputs["Base Color"].links[0].from_socket if bsdf.inputs["Base Color"].is_linked else None

    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.name = "STRYGA_V2_DIFF_PROBE"
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.inputs["Roughness"].default_value = 0.5
    diff.location = (bsdf.location.x - 100, bsdf.location.y - 420)

    s2rgb_diff = nt.nodes.new("ShaderNodeShaderToRGB")
    s2rgb_diff.name = "STRYGA_V2_S2RGB_DIFF"
    s2rgb_diff.location = (diff.location.x + 200, diff.location.y)
    nt.links.new(diff.outputs["BSDF"], s2rgb_diff.inputs["Shader"])

    ramp_cel = nt.nodes.new("ShaderNodeValToRGB")
    ramp_cel.name = "STRYGA_V2_CEL_RAMP"
    ramp_cel.location = (s2rgb_diff.location.x + 200, s2rgb_diff.location.y)
    cr = ramp_cel.color_ramp
    cr.interpolation = 'LINEAR'
    cr.elements[0].position = 0.24
    cr.elements[0].color = (0.64, 0.62, 0.74, 1.0)
    e_mid = cr.elements.new(0.32)
    e_mid.color = (0.91, 0.90, 0.92, 1.0)
    cr.elements[-1].position = 0.72
    cr.elements[-1].color = (1.04, 1.02, 0.99, 1.0)
    nt.links.new(s2rgb_diff.outputs["Color"], ramp_cel.inputs["Fac"])

    mul_cel = nt.nodes.new("ShaderNodeMix")
    mul_cel.name = "STRYGA_V2_CEL_MUL"
    mul_cel.data_type = 'RGBA'
    mul_cel.blend_type = 'MULTIPLY'
    mul_cel.inputs["Factor"].default_value = 1.0
    mul_cel.location = (ramp_cel.location.x + 280, ramp_cel.location.y + 80)
    if base_col_link:
        nt.links.new(base_col_link, mul_cel.inputs[6])
    else:
        mul_cel.inputs[6].default_value = base_col_val
    nt.links.new(ramp_cel.outputs["Color"], mul_cel.inputs[7])

    # Crisp 2D Crescent Specular Highlight
    gloss = nt.nodes.new("ShaderNodeBsdfGlossy")
    gloss.name = "STRYGA_V2_GLOSS_PROBE"
    gloss.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    gloss.inputs["Roughness"].default_value = 0.20 if is_character else 0.28
    gloss.location = (diff.location.x, diff.location.y - 260)

    s2rgb_spec = nt.nodes.new("ShaderNodeShaderToRGB")
    s2rgb_spec.name = "STRYGA_V2_S2RGB_SPEC"
    s2rgb_spec.location = (gloss.location.x + 200, gloss.location.y)
    nt.links.new(gloss.outputs["BSDF"], s2rgb_spec.inputs["Shader"])

    ramp_spec = nt.nodes.new("ShaderNodeValToRGB")
    ramp_spec.name = "STRYGA_V2_SPEC_RAMP"
    ramp_spec.location = (s2rgb_spec.location.x + 200, s2rgb_spec.location.y)
    sr = ramp_spec.color_ramp
    sr.interpolation = 'LINEAR'
    sr.elements[0].position = 0.52
    sr.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    sr.elements[1].position = 0.62
    sr.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(s2rgb_spec.outputs["Color"], ramp_spec.inputs["Fac"])

    spec_scale = nt.nodes.new("ShaderNodeMath")
    spec_scale.name = "STRYGA_V2_SPEC_SCALE"
    spec_scale.operation = 'MULTIPLY'
    spec_scale.inputs[1].default_value = shine_strength
    spec_scale.location = (ramp_spec.location.x + 260, ramp_spec.location.y)
    nt.links.new(ramp_spec.outputs["Color"], spec_scale.inputs[0])

    mix_spec = nt.nodes.new("ShaderNodeMix")
    mix_spec.name = "STRYGA_V2_SPEC_MIX"
    mix_spec.data_type = 'RGBA'
    mix_spec.blend_type = 'MIX'
    mix_spec.inputs[7].default_value = (1.0, 0.98, 0.92, 1.0)
    mix_spec.location = (mul_cel.location.x + 220, mul_cel.location.y)
    nt.links.new(spec_scale.outputs["Value"], mix_spec.inputs["Factor"])
    nt.links.new(mul_cel.outputs[2], mix_spec.inputs[6])

    # Warm Golden Rim Highlight along Rounded Edges & Corners
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.name = "STRYGA_V2_RIM_LW"
    lw.inputs["Blend"].default_value = 0.30
    lw.location = (diff.location.x, diff.location.y - 520)

    ramp_rim = nt.nodes.new("ShaderNodeValToRGB")
    ramp_rim.name = "STRYGA_V2_RIM_RAMP"
    ramp_rim.location = (lw.location.x + 200, lw.location.y)
    rr = ramp_rim.color_ramp
    rr.interpolation = 'LINEAR'
    rr.elements[0].position = 0.56
    rr.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    rr.elements[1].position = 0.74
    rr.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(lw.outputs["Facing"], ramp_rim.inputs["Fac"])

    rim_lit = nt.nodes.new("ShaderNodeMath")
    rim_lit.name = "STRYGA_V2_RIM_LIT"
    rim_lit.operation = 'MULTIPLY'
    rim_lit.location = (ramp_rim.location.x + 260, ramp_rim.location.y)
    nt.links.new(ramp_rim.outputs["Color"], rim_lit.inputs[0])
    nt.links.new(s2rgb_diff.outputs["Color"], rim_lit.inputs[1])

    rim_scale = nt.nodes.new("ShaderNodeMath")
    rim_scale.name = "STRYGA_V2_RIM_SCALE"
    rim_scale.operation = 'MULTIPLY'
    rim_scale.inputs[1].default_value = rim_strength
    rim_scale.location = (rim_lit.location.x + 180, rim_lit.location.y)
    nt.links.new(rim_lit.outputs["Value"], rim_scale.inputs[0])

    mix_rim = nt.nodes.new("ShaderNodeMix")
    mix_rim.name = "STRYGA_V2_CEL_MIX"
    mix_rim.data_type = 'RGBA'
    mix_rim.blend_type = 'SCREEN'
    mix_rim.inputs[7].default_value = (1.0, 0.89, 0.64, 1.0)
    mix_rim.location = (mix_spec.location.x + 220, mix_spec.location.y)
    nt.links.new(rim_scale.outputs["Value"], mix_rim.inputs["Factor"])
    nt.links.new(mix_spec.outputs[2], mix_rim.inputs[6])

    em_out = nt.nodes.new("ShaderNodeEmission")
    em_out.name = "STRYGA_V2_TOON_OUT"
    em_out.inputs["Strength"].default_value = 1.0
    em_out.location = (mix_rim.location.x + 200, mix_rim.location.y)
    nt.links.new(mix_rim.outputs[2], em_out.inputs["Color"])

    nt.links.new(em_out.outputs["Emission"], out_n.inputs["Surface"])
    return True

def set_glb_export_mode(enable_glb=True):
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes:
            continue
        nt = mat.node_tree
        out_n = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
        bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        toon_out = nt.nodes.get("STRYGA_V2_TOON_OUT")
        if out_n and bsdf and toon_out:
            if enable_glb:
                nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
            else:
                nt.links.new(toon_out.outputs["Emission"], out_n.inputs["Surface"])

def ensure_rigged_comic_outline(obj, thickness=0.008):
    """Spike-proof outline check:
       1) Skips any mesh that already carries an Ink/Outline material slot, sibling _Ink/_Outline object,
          or existing Solidify modifier (fixes chin/armpit spikes on hero_main_v4/male/female!).
       2) When adding Solidify to an un-outlined mesh, disables `use_even_offset` and clamps thickness."""
    if obj.type != 'MESH' or len(obj.data.vertices) == 0:
        return False
    low = obj.name.lower()
    if any(k in low for k in ("_ink", "outline", "face", "eye", "lash", "brow", "mouth", "plane", "sunray", "sky", "cloud", "flare")):
        return False
    # Check if baked outline material slot already exists on this mesh!
    for m in obj.data.materials:
        if m and _is_outline_mat(m.name):
            return False
    # Check for sibling outline object
    for suf in ("_Ink", "_Outline", "_outline", ".ink"):
        if bpy.data.objects.get(f"{obj.name}{suf}") is not None:
            return False
    # Fix any existing Solidify modifier so it can NEVER spike
    for m in obj.modifiers:
        if m.type == 'SOLIDIFY':
            m.use_even_offset = False
            if hasattr(m, "thickness_clamp"):
                m.thickness_clamp = 0.25
            return False

    ink_m = get_or_create_ink_mat()
    obj.data.materials.append(ink_m)
    ink_idx = len(obj.data.materials) - 1
    mod = obj.modifiers.new(name="Stryga_ComicOutline", type='SOLIDIFY')
    mod.thickness = thickness
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.use_even_offset = False  # Strictly False -> zero vertex explosion spikes!
    mod.use_rim = False
    if hasattr(mod, "thickness_clamp"):
        mod.thickness_clamp = 0.25
    mod.material_offset = ink_idx
    mod.material_offset_rim = ink_idx
    return True

def setup_cinematic_compositor(scene, glow_threshold=0.90, glow_mix=-0.30, glow_size=8,
                               enable_lens_flare=True):
    """Configures Dreamy Fog Glow Halation + Golden Anamorphic Lens Flare (Streaks + Ghosts)
       + Warm Storybook Color Grade matching oz8jscnaPDo."""
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    rl.location = (-600, 0)

    # 1) Soft Cinematic Dreamy Fog Glow (Bloom / Halation around lamps, windows & rim edges)
    glare_glow = nt.nodes.new("CompositorNodeGlare")
    glare_glow.name = "Stryga_DreamyFogGlow"
    glare_glow.location = (-340, 0)
    for attr, val in (("glare_type", 'FOG_GLOW'), ("quality", 'HIGH'),
                      ("threshold", glow_threshold), ("mix", glow_mix), ("size", glow_size)):
        if hasattr(glare_glow, attr):
            try: setattr(glare_glow, attr, val)
            except Exception: pass
    nt.links.new(rl.outputs["Image"], glare_glow.inputs["Image"])
    prev_out = glare_glow.outputs["Image"]

    # 2) Cinematic Lens Flare: Golden Horizontal Streaks + Subtle Optical Ghosts!
    if enable_lens_flare:
        glare_streaks = nt.nodes.new("CompositorNodeGlare")
        glare_streaks.name = "Stryga_LensFlare_Streaks"
        glare_streaks.location = (-100, 0)
        for attr, val in (("glare_type", 'STREAKS'), ("quality", 'HIGH'),
                          ("streaks", 2), ("angle_offset", math.radians(7.0)),
                          ("fade", 0.87), ("color_modulation", 0.25),
                          ("threshold", 1.35), ("mix", -0.58), ("iterations", 3)):
            if hasattr(glare_streaks, attr):
                try: setattr(glare_streaks, attr, val)
                except Exception: pass
        nt.links.new(prev_out, glare_streaks.inputs["Image"])

        glare_ghosts = nt.nodes.new("CompositorNodeGlare")
        glare_ghosts.name = "Stryga_LensFlare_Ghosts"
        glare_ghosts.location = (140, 0)
        for attr, val in (("glare_type", 'GHOSTS'), ("quality", 'HIGH'),
                          ("iterations", 3), ("color_modulation", 0.35),
                          ("threshold", 1.55), ("mix", -0.74)):
            if hasattr(glare_ghosts, attr):
                try: setattr(glare_ghosts, attr, val)
                except Exception: pass
        nt.links.new(glare_streaks.outputs["Image"], glare_ghosts.inputs["Image"])
        prev_out = glare_ghosts.outputs["Image"]

    # 3) Warm Storybook Color Balance
    cb = nt.nodes.new("CompositorNodeColorBalance")
    cb.name = "Stryga_WarmStorybookGrade"
    cb.location = (380, 0)
    cb.correction_method = 'LIFT_GAMMA_GAIN'
    cb.lift  = (0.985, 0.982, 1.015)
    cb.gamma = (1.015, 1.005, 0.985)
    cb.gain  = (1.032, 1.008, 0.958)

    comp = nt.nodes.new("CompositorNodeComposite")
    comp.location = (640, 0)

    nt.links.new(prev_out, cb.inputs["Image"])
    nt.links.new(cb.outputs["Image"], comp.inputs["Image"])
    return glare_glow, cb

def get_or_create_sunray_mat(name="ATP_WarmSunray_Mat", strength=0.62, rgb=(1.0, 0.89, 0.62)):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_s = nt.nodes.new("ShaderNodeMixShader")
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit  = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)
    emit.inputs["Strength"].default_value = strength

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    ramp_v = nt.nodes.new("ShaderNodeValToRGB")
    rv = ramp_v.color_ramp
    rv.elements[0].position = 0.02; rv.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    e_hi = rv.elements.new(0.76);   e_hi.color = (0.32, 0.32, 0.32, 1.0)
    rv.elements[-1].position = 0.99; rv.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["Y"], ramp_v.inputs["Fac"])

    ramp_u = nt.nodes.new("ShaderNodeValToRGB")
    ru = ramp_u.color_ramp
    ru.elements[0].position = 0.0;  ru.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    e_c = ru.elements.new(0.5);     e_c.color = (1.0, 1.0, 1.0, 1.0)
    ru.elements[-1].position = 1.0; ru.elements[-1].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(sep.outputs["X"], ramp_u.inputs["Fac"])

    mul_a = nt.nodes.new("ShaderNodeMath")
    mul_a.operation = 'MULTIPLY'
    nt.links.new(ramp_v.outputs["Color"], mul_a.inputs[0])
    nt.links.new(ramp_u.outputs["Color"], mul_a.inputs[1])

    nt.links.new(mul_a.outputs["Value"], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix_s.inputs[2])
    nt.links.new(mix_s.outputs["Shader"], out_n.inputs["Surface"])

    if hasattr(m, "surface_render_method"):
        m.surface_render_method = 'BLENDED'
    elif hasattr(m, "blend_method"):
        m.blend_method = 'BLEND'
    return m

def create_sunray_shaft(name, origin_top, target_bot, width_top=1.6, width_bot=2.8, col=None, strength=0.62):
    p0 = Vector(origin_top)
    p1 = Vector(target_bot)
    axis = p1 - p0
    length = max(axis.length, 0.1)
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    for ang_deg in (0.0, 55.0):
        rad = math.radians(ang_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        v0 = bm.verts.new((-width_bot * 0.5 * ca, -width_bot * 0.5 * sa, 0.0))
        v1 = bm.verts.new(( width_bot * 0.5 * ca,  width_bot * 0.5 * sa, 0.0))
        v2 = bm.verts.new(( width_top * 0.5 * ca,  width_top * 0.5 * sa, length))
        v3 = bm.verts.new((-width_top * 0.5 * ca, -width_top * 0.5 * sa, length))
        f = bm.faces.new((v0, v1, v2, v3))
        for lp, tc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv].uv = tc
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.append(get_or_create_sunray_mat(strength=strength))
    o = bpy.data.objects.new(name, me)
    o.location = p1
    o.rotation_euler = (-axis).to_track_quat('Z', 'Y').to_euler()
    o.visible_shadow = False
    (col or bpy.context.scene.collection).objects.link(o)
    return o

def create_lens_flare_orb(name, loc, radius=0.45, strength=4.2, rgb=(1.0, 0.92, 0.66), col=None):
    """Modular glowing golden flare emitter (drives crisp anamorphic lens flare streaks & ghosts)."""
    mat_nm = f"ATP_LensFlareCore_{int(strength*10)}"
    m = bpy.data.materials.get(mat_nm)
    if m is None:
        m = bpy.data.materials.new(mat_nm)
        m.use_nodes = True
        nt = m.node_tree; nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)
        em.inputs["Strength"].default_value = strength
        nt.links.new(em.outputs["Emission"], out_n.inputs["Surface"])
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=2, radius=radius)
    bm.to_mesh(me); bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(m)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(loc)
    o.visible_shadow = False
    (col or bpy.context.scene.collection).objects.link(o)
    return o

def apply_lookdev_to_current_scene(is_character_file=True, add_rigged_outlines=True, enable_lens_flare=True):
    mat_cnt = 0
    for mat in list(bpy.data.materials):
        if upgrade_material_to_2d_shine_toon(
            mat,
            is_character=is_character_file,
            shine_strength=0.34 if is_character_file else 0.20,
            rim_strength=0.38 if is_character_file else 0.24,
        ):
            mat_cnt += 1
    out_cnt = 0
    if add_rigged_outlines:
        for obj in list(bpy.data.objects):
            if obj.type == 'MESH':
                low = obj.name.lower()
                th = 0.010 if any(k in low for k in ("head", "hair", "cowlick")) else 0.0075
                if ensure_rigged_comic_outline(obj, thickness=th):
                    out_cnt += 1
    setup_cinematic_compositor(bpy.context.scene, enable_lens_flare=enable_lens_flare)
    return mat_cnt, out_cnt
