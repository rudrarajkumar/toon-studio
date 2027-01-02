#!/usr/bin/env python3
"""
Stryga V24 REA Cinematic Lookdev & Universal Character Morphing (Blender 4.1.1 EEVEE Legacy).
  - Full soft shadows + contact shadows on every object in every frame
  - Dreamy warm bloom + Compositor subtle lens flare streaks in every frame
  - Selective Depth of Field (shallow blur on intense chats/close-ups; crisp deep focus on wide/action)
  - Universal character body/head/outfit morphing on top of locked v6 rigs
"""
import math
import bpy
from mathutils import Vector


def apply_rea_cinema_lookdev(sc, warm_tint: tuple = (1.0, 0.96, 0.88)):
    """Upgrades Blender 4.1.1 EEVEE with crisp shadows, dreamy bloom, lens flare & vibrant color."""
    ee = sc.eevee

    # 1) Full crisp shadows of everything
    if hasattr(ee, "shadow_cube_size"):
        ee.shadow_cube_size = "1024"
    if hasattr(ee, "shadow_cascade_size"):
        ee.shadow_cascade_size = "2048"
    if hasattr(ee, "use_soft_shadows"):
        ee.use_soft_shadows = True
    if hasattr(ee, "use_gtao"):
        ee.use_gtao = True
        ee.gtao_distance = 0.45
        ee.gtao_factor = 0.55

    # 2) Dreamy soft bloom in every frame
    if hasattr(ee, "use_bloom"):
        ee.use_bloom = True
        ee.bloom_threshold = 0.82
        ee.bloom_knee = 0.55
        ee.bloom_radius = 6.2
        ee.bloom_intensity = 0.14
        ee.bloom_color = warm_tint

    # Ensure every Sun light casts clean soft + contact shadows
    for obj in bpy.data.objects:
        if obj.type == "LIGHT" and obj.data.type == "SUN":
            obj.data.use_shadow = True
            if hasattr(obj.data, "use_contact_shadow"):
                obj.data.use_contact_shadow = True
                obj.data.contact_shadow_distance = 0.35
                obj.data.contact_shadow_thickness = 0.08
            if hasattr(obj.data, "shadow_cascade_max_distance"):
                obj.data.shadow_cascade_max_distance = 140.0

    # 3) Compositor: Subtle dreamy fog-glow + cinematic 4-point lens flare streaks + vibrant color
    sc.use_nodes = True
    nt = sc.node_tree
    nt.nodes.clear()

    rl = nt.nodes.new("CompositorNodeRLayers")
    fog = nt.nodes.new("CompositorNodeGlare")
    fog.glare_type = "FOG_GLOW"
    fog.quality = "MEDIUM"
    fog.threshold = 0.88
    fog.mix = -0.78
    fog.size = 7

    flare = nt.nodes.new("CompositorNodeGlare")
    flare.glare_type = "STREAKS"
    flare.quality = "MEDIUM"
    flare.streaks = 4
    flare.angle_offset = math.radians(18.0)
    flare.threshold = 1.05
    flare.fade = 0.88
    flare.mix = -0.82

    cb = nt.nodes.new("CompositorNodeColorBalance")
    cb.correction_method = "LIFT_GAMMA_GAIN"
    cb.lift = (1.01, 1.00, 1.02)
    cb.gamma = (1.03, 1.02, 1.00)
    cb.gain = (1.05, 1.03, 1.01)

    comp = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Image"], fog.inputs["Image"])
    nt.links.new(fog.outputs["Image"], flare.inputs["Image"])
    nt.links.new(flare.outputs["Image"], cb.inputs["Image"])
    nt.links.new(cb.outputs["Image"], comp.inputs["Image"])

    # Vibrant filmic/standard view transform
    try:
        sc.view_settings.view_transform = "Standard"
        sc.view_settings.look = "Medium High Contrast"
        sc.view_settings.exposure = 0.08
    except Exception:
        pass


def apply_shot_dof_keyframes(sc, shots: list):
    """
    Applies selective Depth of Field across shots:
      - Close-ups / intense chats (lens >= 38mm or dof_mode=='shallow_blur'): f/2.4 soft background blur
      - Wide / action / establishing shots: f/11.0 crisp full-world focus
    """
    cam = sc.camera
    if not cam or not cam.data:
        return
    cam.data.dof.use_dof = True
    for sh in shots:
        s0, s1 = int(sh["start"]), int(sh["end"])
        lens = float(sh.get("lens", 30.0))
        shallow = (sh.get("dof_mode") == "shallow_blur") or (lens >= 38.0 and sh.get("dof_mode") != "deep_crisp")
        fstop = 2.4 if shallow else 11.0
        d0 = max(0.8, (Vector(sh["loc_start"]) - Vector(sh["tgt_start"])).length)
        d1 = max(0.8, (Vector(sh["loc_end"]) - Vector(sh["tgt_end"])).length)

        cam.data.dof.focus_distance = d0
        cam.data.dof.aperture_fstop = fstop
        cam.data.dof.keyframe_insert(data_path="focus_distance", frame=s0)
        cam.data.dof.keyframe_insert(data_path="aperture_fstop", frame=s0)

        cam.data.dof.focus_distance = d1
        cam.data.dof.aperture_fstop = fstop
        cam.data.dof.keyframe_insert(data_path="focus_distance", frame=s1)
        cam.data.dof.keyframe_insert(data_path="aperture_fstop", frame=s1)


def apply_universal_character_morph(char_info: dict, build: str = "standard", scale_h: float = 1.0, outfit_tint_rgb=None):
    """
    Tweaks a cloned universal v6 character rig cleanly to match script-described body build
    (standard / slim / buff_broad / short_round / kid_pear) & vibrant custom outfit tint!
    """
    arm = char_info["arm"]
    build_scales = {
        "standard":    (1.00, 1.00, 1.00),
        "slim":        (0.92, 0.94, 1.02),
        "buff_broad":  (1.26, 1.18, 1.12),
        "short_round": (1.08, 1.08, 0.88),
        "kid_pear":    (0.84, 0.86, 0.82),
    }
    sx, sy, sz = build_scales.get(build, (1.0, 1.0, 1.0))
    arm.scale = (arm.scale.x * sx * scale_h, arm.scale.y * sy * scale_h, arm.scale.z * sz * scale_h)

    if outfit_tint_rgb:
        r, g, b = outfit_tint_rgb
        for obj in char_info.get("meshes", []):
            if any(k in obj.name.lower() for k in ("head", "face", "skin", "eye", "hair", "glass", "hand")):
                continue
            for mat in (obj.data.materials or []):
                if not mat or not mat.use_nodes or "Ink" in mat.name:
                    continue
                for n in mat.node_tree.nodes:
                    if n.type == "VALTORGB" and len(n.color_ramp.elements) >= 2:
                        n.color_ramp.elements[0].color = (r * 0.58, g * 0.58, b * 0.66, 1.0)
                        n.color_ramp.elements[1].color = (min(1.0, r), min(1.0, g), min(1.0, b), 1.0)


def spawn_power_shockwave_ring(sc, col, center_xyz: tuple, trigger_frame: int, total_frames: int, color_rgb=(1.0, 0.84, 0.14), tag="PowerWave"):
    """Spawns a crisp cel-shaded expanding power shockwave ring synced to exact climax frame!"""
    bpy.ops.mesh.primitive_torus_add(
        major_radius=1.0, minor_radius=0.07, major_segments=32, minor_segments=8,
        location=center_xyz,
    )
    ring = bpy.context.active_object
    ring.name = f"REA_{tag}"
    for c in list(ring.users_collection):
        c.objects.unlink(ring)
    col.objects.link(ring)

    mat = bpy.data.materials.new(f"REA_{tag}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Color"].default_value = (color_rgb[0], color_rgb[1], color_rgb[2], 1.0)
    emi.inputs["Strength"].default_value = 2.6
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    ring.data.materials.append(mat)

    f0 = max(2, min(total_frames - 18, int(trigger_frame)))
    ring.hide_render = True
    ring.hide_viewport = True
    ring.scale = (0.15, 0.15, 0.15)
    ring.keyframe_insert(data_path="hide_render", frame=1)
    ring.keyframe_insert(data_path="hide_viewport", frame=1)
    ring.keyframe_insert(data_path="scale", frame=1)

    ring.hide_render = False
    ring.hide_viewport = False
    ring.scale = (0.25, 0.25, 0.25)
    ring.keyframe_insert(data_path="hide_render", frame=f0)
    ring.keyframe_insert(data_path="hide_viewport", frame=f0)
    ring.keyframe_insert(data_path="scale", frame=f0)

    ring.scale = (9.5, 9.5, 1.4)
    ring.keyframe_insert(data_path="scale", frame=f0 + 14)

    ring.hide_render = True
    ring.hide_viewport = True
    ring.keyframe_insert(data_path="hide_render", frame=f0 + 15)
    ring.keyframe_insert(data_path="hide_viewport", frame=f0 + 15)
    return ring
