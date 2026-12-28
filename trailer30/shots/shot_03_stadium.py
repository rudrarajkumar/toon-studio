"""Shot 03 — Stadium ring launch & spinning championship belt match-cut (F181-F324)."""

from __future__ import annotations

import math
import random

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.character_rig import create_character, set_expression
from trailer30.core.toon_materials import (
    add_outline,
    hex_to_rgba,
    make_emission_mat,
    make_toon_mat,
)


def _link(obj: bpy.types.Object, coll: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def _make_box(
    name: str,
    location: tuple[float, float, float],
    scale: tuple[float, float, float],
    mat: bpy.types.Material,
    coll: bpy.types.Collection,
    outline: float = 0.025,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(obj, coll)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    if outline > 0:
        add_outline(obj, thickness=outline)
    return obj


def _set_vis_key(obj: bpy.types.Object, visible: bool, frame: int) -> None:
    obj.hide_render = not visible
    obj.hide_viewport = not visible
    obj.keyframe_insert(data_path="hide_render", frame=frame)
    obj.keyframe_insert(data_path="hide_viewport", frame=frame)
    set_key_interp(obj, frame, interp="CONSTANT", data_path="hide_render")
    set_key_interp(obj, frame, interp="CONSTANT", data_path="hide_viewport")


def _set_char_vis_key(char: dict, visible: bool, frame: int) -> None:
    """Toggle visibility for all objects inside a character collection."""
    for obj in char["collection"].objects:
        if obj.name.endswith("_Face_neutral") or "_Face_" in obj.name:
            continue
        _set_vis_key(obj, visible, frame)
    if not visible:
        for plane in char["face_planes"].values():
            _set_vis_key(plane, False, frame)


def _make_alpha_emission_mat(name: str, color_hex: str, strength: float = 1.6, alpha: float = 0.14) -> bpy.types.Material:
    """Low-alpha emissive material for volumetric-style arena light beam cones."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    mat = bpy.data.materials.new(name=name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (480, 0)
    mix = nodes.new("ShaderNodeMixShader")
    mix.location = (260, 0)
    mix.inputs["Fac"].default_value = float(alpha)

    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (0, 100)
    em = nodes.new("ShaderNodeEmission")
    em.location = (0, -80)
    em.inputs["Color"].default_value = hex_to_rgba(color_hex)
    em.inputs["Strength"].default_value = float(strength)

    links.new(transp.outputs["BSDF"], mix.inputs[1])
    links.new(em.outputs["Emission"], mix.inputs[2])
    links.new(mix.outputs["Shader"], out.inputs["Surface"])

    if hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    return mat


def _build_stadium_and_ring(coll: bpy.types.Collection) -> None:
    bowl_mat = make_toon_mat("S3_Bowl", "#0F172A", "#070B14", threshold=0.45)
    canvas_mat = make_toon_mat("S3_Canvas", "#E2E8F0", "#94A3B8", threshold=0.42)
    apron_mat = make_toon_mat("S3_Apron", "#1E293B", "#0F172A", threshold=0.45)
    post_mat = make_toon_mat("S3_PostRed", "#E63946", "#991B26", threshold=0.42)
    rope_mat = make_toon_mat("S3_RopeWhite", "#F8FAFC", "#CBD5E1", threshold=0.45)

    # Dark navy circular stadium bowl
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=32.0, depth=0.6, location=(0.0, 0.0, -0.3))
    floor = bpy.context.active_object
    floor.name = "S3_ArenaFloor"
    _link(floor, coll)
    floor.data.materials.clear()
    floor.data.materials.append(bowl_mat)

    # Build clean ring-shaped bleacher tiers with hollow torus segments
    for tier in range(5):
        major_r = 12.5 + tier * 2.6
        z = 0.9 + tier * 1.15
        bpy.ops.mesh.primitive_torus_add(
            major_radius=major_r,
            minor_radius=0.85,
            major_segments=40,
            minor_segments=6,
            location=(0.0, 0.0, z),
        )
        t_obj = bpy.context.active_object
        t_obj.name = f"S3_BleacherRing_{tier}"
        t_obj.scale = (1.0, 1.0, 0.55)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _link(t_obj, coll)
        t_obj.data.materials.clear()
        t_obj.data.materials.append(bowl_mat)

    # Raised 8m x 8m wrestling/boxing ring (floor Z=1.0)
    _make_box("S3_RingBase", (0.0, 0.0, 0.45), (8.2, 8.2, 0.9), apron_mat, coll, outline=0.03)
    _make_box("S3_RingCanvas", (0.0, 0.0, 0.95), (8.0, 8.0, 0.1), canvas_mat, coll, outline=0.02)

    # 4 red corner posts
    for sx in (-3.9, 3.9):
        for sy in (-3.9, 3.9):
            bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.14, depth=2.3, location=(sx, sy, 1.75))
            post = bpy.context.active_object
            post.name = f"S3_Post_{sx}_{sy}"
            _link(post, coll)
            post.data.materials.clear()
            post.data.materials.append(post_mat)
            add_outline(post, thickness=0.02)

    # 3 white rope tiers at Z=1.4, 1.8, 2.2
    for rz in (1.4, 1.8, 2.2):
        _make_box(f"S3_Rope_N_{rz}", (0.0, 3.9, rz), (7.8, 0.07, 0.07), rope_mat, coll, outline=0.01)
        _make_box(f"S3_Rope_S_{rz}", (0.0, -3.9, rz), (7.8, 0.07, 0.07), rope_mat, coll, outline=0.01)
        _make_box(f"S3_Rope_W_{rz}", (-3.9, 0.0, rz), (0.07, 7.8, 0.07), rope_mat, coll, outline=0.01)
        _make_box(f"S3_Rope_E_{rz}", (3.9, 0.0, rz), (0.07, 7.8, 0.07), rope_mat, coll, outline=0.01)


def _build_bleacher_crowd(coll: bpy.types.Collection, count: int = 300) -> None:
    """300 lightweight shared-mesh dark-silhouette fans with NO Solidify modifiers."""
    rng = random.Random(303)
    sil_mat = make_toon_mat("S3_SilhouetteFan", "#1E293B", "#090E1A", threshold=0.50)

    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.22, depth=1.25, location=(0.0, 0.0, -100.0))
    proto = bpy.context.active_object
    shared_mesh = proto.data
    shared_mesh.materials.clear()
    shared_mesh.materials.append(sil_mat)
    bpy.data.objects.remove(proto, do_unlink=True)

    for i in range(count):
        tier = i % 5
        angle = (i / float(count)) * math.tau * 5.0 + rng.uniform(-0.08, 0.08)
        radius = 12.2 + tier * 2.6 + rng.uniform(-0.45, 0.45)
        z = 1.65 + tier * 1.15
        obj = bpy.data.objects.new(f"S3_CrowdFan_{i:03d}", shared_mesh)
        coll.objects.link(obj)
        obj.location = (math.cos(angle) * radius, math.sin(angle) * radius, z)
        obj.rotation_euler = (0.0, 0.0, angle + math.pi * 0.5)


def _setup_lighting(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("StadiumWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    if world.node_tree is not None:
        bg = world.node_tree.nodes.get("Background")
        if bg is not None:
            bg.inputs[0].default_value = hex_to_rgba("#090E1C")
            bg.inputs[1].default_value = 0.25

    # Soft fill key so cel-shading reads cleanly inside the ring
    fill_data = bpy.data.lights.new("S3_RingFill", type="AREA")
    fill_data.energy = 180.0
    fill_data.color = hex_to_rgba("#E2E8F0")[:3]
    fill_data.size = 6.0
    fill_obj = bpy.data.objects.new("S3_RingFill", fill_data)
    coll.objects.link(fill_obj)
    fill_obj.location = (0.0, -4.5, 6.5)
    fill_obj.rotation_euler = (math.radians(52.0), 0.0, 0.0)

    ring_target = bpy.data.objects.new("S3_SpotTarget", None)
    coll.objects.link(ring_target)
    ring_target.location = (0.0, 0.0, 1.8)

    spot_configs = [
        ((-5.5, -5.5, 8.8), "#38BDF8"),
        ((5.5, -5.5, 8.8), "#FDE047"),
        ((-5.5, 5.5, 8.8), "#FDE047"),
        ((5.5, 5.5, 8.8), "#38BDF8"),
    ]
    for idx, (loc, color_hex) in enumerate(spot_configs):
        sp_data = bpy.data.lights.new(f"S3_Spot_{idx}", type="SPOT")
        sp_data.energy = 1500.0
        sp_data.color = hex_to_rgba(color_hex)[:3]
        sp_data.spot_size = math.radians(46.0)
        sp_data.spot_blend = 0.35
        sp_obj = bpy.data.objects.new(f"S3_Spot_{idx}", sp_data)
        coll.objects.link(sp_obj)
        sp_obj.location = loc
        animate_camera_look_at(sp_obj, ring_target, name=f"SpotAim_{idx}")

        # Low-alpha emissive volumetric-style cone beam
        bpy.ops.mesh.primitive_cone_add(
            vertices=16,
            radius1=2.4,
            radius2=0.18,
            depth=9.0,
            location=(loc[0] * 0.5, loc[1] * 0.5, loc[2] * 0.55),
        )
        cone = bpy.context.active_object
        cone.name = f"S3_LightCone_{idx}"
        _link(cone, coll)
        cone.data.materials.clear()
        cone.data.materials.append(_make_alpha_emission_mat(f"S3_ConeMat_{color_hex.lstrip('#')}", color_hex))
        animate_camera_look_at(cone, ring_target, name=f"ConeAim_{idx}")


def _build_macro_belt_and_sparkles(coll: bpy.types.Collection) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    gold_mat = make_toon_mat("S3_BeltGold", "#FFB703", "#B45309", threshold=0.38)
    strap_mat = make_toon_mat("S3_BeltStrap", "#E63946", "#8F1D26", threshold=0.42)
    sparkle_mat = make_emission_mat("S3_SparkleMat", "#FFFBEB", strength=4.0)

    belt_root = bpy.data.objects.new("S3_MacroBeltRoot", None)
    coll.objects.link(belt_root)
    belt_root.location = (0.0, 0.0, 1.5)

    strap = _make_box("S3_MacroBeltStrap", (0.0, 0.0, 0.0), (1.45, 0.35, 0.28), strap_mat, coll, outline=0.018)
    strap.parent = belt_root
    plate = _make_box("S3_MacroBeltPlate", (0.0, -0.18, 0.0), (0.68, 0.08, 0.44), gold_mat, coll, outline=0.018)
    plate.parent = belt_root

    # Embossed 100
    f_data = bpy.data.curves.new("S3_BeltText_Curve", type="FONT")
    f_data.body = "100"
    f_data.align_x = "CENTER"
    f_data.align_y = "CENTER"
    f_data.extrude = 0.04
    txt = bpy.data.objects.new("S3_MacroBeltText", f_data)
    coll.objects.link(txt)
    txt.location = (0.0, -0.25, 0.0)
    txt.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    txt.scale = (0.28, 0.28, 0.28)
    f_data.materials.append(make_emission_mat("S3_BeltNumEmit", "#FFFBEB", strength=1.5))
    add_outline(txt, thickness=0.008)
    txt.parent = belt_root

    # Hide belt until Cut 3B (F253)
    for obj in (belt_root, strap, plate, txt):
        _set_vis_key(obj, False, 181)
        _set_vis_key(obj, True, 253)

    # 6 four-point cartoon sparkle meshes hidden until F253
    sparkles: list[bpy.types.Object] = []
    spark_offsets = [
        (-0.85, -0.30, 0.38, 256),
        (0.88, -0.25, 0.30, 264),
        (-0.55, -0.32, -0.34, 272),
        (0.62, -0.28, -0.32, 280),
        (0.05, -0.35, 0.50, 288),
        (-0.18, -0.35, -0.46, 294),
    ]
    for i, (ox, oy, oz, pop_f) in enumerate(spark_offsets):
        sp_root = bpy.data.objects.new(f"S3_Sparkle_{i}", None)
        coll.objects.link(sp_root)
        sp_root.location = (ox, oy, 1.5 + oz)
        sp_root.parent = belt_root

        bar_v = _make_box(f"S3_SparkleV_{i}", (0.0, 0.0, 0.0), (0.05, 0.04, 0.32), sparkle_mat, coll, outline=0.0)
        bar_h = _make_box(f"S3_SparkleH_{i}", (0.0, 0.0, 0.0), (0.32, 0.04, 0.05), sparkle_mat, coll, outline=0.0)
        bar_v.parent = sp_root
        bar_h.parent = sp_root

        _set_vis_key(bar_v, False, 181)
        _set_vis_key(bar_h, False, 181)
        _set_vis_key(bar_v, True, 253)
        _set_vis_key(bar_h, True, 253)

        sp_root.scale = (0.0, 0.0, 0.0)
        sp_root.keyframe_insert(data_path="scale", frame=252)
        sp_root.keyframe_insert(data_path="scale", frame=pop_f - 2)
        sp_root.scale = (1.2, 1.2, 1.2)
        sp_root.keyframe_insert(data_path="scale", frame=pop_f + 2)
        sp_root.scale = (0.0, 0.0, 0.0)
        sp_root.keyframe_insert(data_path="scale", frame=pop_f + 8)
        set_key_interp(sp_root, pop_f - 2, interp="BEZIER", easing="EASE_OUT", data_path="scale")
        sparkles.append(sp_root)

    return belt_root, sparkles


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 03 (F181-F324): stadium ring launch + spinning macro belt match-cut."""
    coll = bpy.data.collections.new("Shot03_Stadium")
    scene.collection.children.link(coll)
    _setup_lighting(scene, coll)
    _build_stadium_and_ring(coll)
    _build_bleacher_crowd(coll, count=300)

    # Camera + target
    target = bpy.data.objects.new("S3_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S3_CameraData")
    cam_obj = bpy.data.objects.new("S3_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    # Characters
    champ = create_character(
        name="S3_Champion",
        height=2.85,
        shirt_hex="#F2B880",
        pants_hex="#D62828",
        hair_hex="#1C1917",
        skin_hex="#F2B880",
        level_text="100",
        has_belt=True,
        location=(0.0, 0.8, 1.0),
        camera_obj=cam_obj,
    )
    # Broad V-taper torso
    champ["pivots"]["hip"].scale = (1.38, 1.15, 1.0)
    champ["root"].rotation_euler = (0.0, 0.0, 0.0)

    hero = create_character(
        name="S3_Hero",
        height=1.45,
        shirt_hex="#FFD426",
        pants_hex="#1E293B",
        hair_hex="#2D1E17",
        skin_hex="#FFFFFF",
        level_text="900",
        has_red_bracelet=True,
        location=(0.0, -0.8, 1.0),
        camera_obj=cam_obj,
    )
    hero["root"].rotation_euler = (0.0, 0.0, math.pi)
    if hero["level_badge"] is not None:
        hero["level_badge"].data.materials[0] = make_emission_mat("S3_Hero900Gold", "#FFE066", strength=2.6)

    set_expression(hero, "neutral", 181)
    set_expression(champ, "confident", 181)
    set_expression(champ, "shock", 212)

    # F181-F199: Champion flex
    champ["pivots"]["shoulder_l"].rotation_euler = (math.radians(-65.0), 0.0, math.radians(-35.0))
    champ["pivots"]["shoulder_r"].rotation_euler = (math.radians(-65.0), 0.0, math.radians(35.0))
    champ["pivots"]["shoulder_l"].keyframe_insert(data_path="rotation_euler", frame=181)
    champ["pivots"]["shoulder_r"].keyframe_insert(data_path="rotation_euler", frame=181)

    # F200-F211: Hero raises right arm poking beneath Champion's waist
    hero_sh_r = hero["pivots"]["shoulder_r"]
    hero_sh_r.rotation_euler = (0.0, 0.0, 0.0)
    hero_sh_r.keyframe_insert(data_path="rotation_euler", frame=199)
    hero_sh_r.rotation_euler = (math.radians(-85.0), 0.0, 0.0)
    hero_sh_r.keyframe_insert(data_path="rotation_euler", frame=211)
    set_key_interp(hero_sh_r, 199, interp="BEZIER", easing="EASE_OUT", data_path="rotation_euler")

    # Shockwave torus at F212 (0.2 -> 12.0 over F212-F222, hidden at F223)
    bpy.ops.mesh.primitive_torus_add(
        major_radius=1.0,
        minor_radius=0.10,
        major_segments=32,
        minor_segments=10,
        location=(0.0, 0.2, 1.4),
    )
    shock = bpy.context.active_object
    shock.name = "S3_ImpactShockwave"
    _link(shock, coll)
    shock.data.materials.clear()
    shock.data.materials.append(make_emission_mat("S3_ImpactGold", "#FFF1A8", strength=3.2))
    _set_vis_key(shock, False, 181)
    _set_vis_key(shock, True, 212)
    _set_vis_key(shock, False, 223)
    shock.scale = (0.2, 0.2, 0.2)
    shock.keyframe_insert(data_path="scale", frame=212)
    shock.scale = (12.0, 12.0, 12.0)
    shock.keyframe_insert(data_path="scale", frame=222)

    # Champion launch Z=1.0 -> 3.6 (F212-F220), slow-mo float -> 3.95 (F221-F242) with flailing limbs
    champ["root"].location = (0.0, 0.8, 1.0)
    champ["root"].keyframe_insert(data_path="location", frame=211)
    champ["root"].location = (0.0, 0.8, 3.6)
    champ["root"].keyframe_insert(data_path="location", frame=220)
    champ["root"].location = (0.0, 0.8, 3.95)
    champ["root"].keyframe_insert(data_path="location", frame=242)
    set_key_interp(champ["root"], 211, interp="BEZIER", easing="EASE_OUT", data_path="location")

    for side, sgn in (("l", -1.0), ("r", 1.0)):
        hip_p = champ["pivots"][f"hip_{side}"]
        sh_p = champ["pivots"][f"shoulder_{side}"]
        hip_p.keyframe_insert(data_path="rotation_euler", frame=211)
        sh_p.keyframe_insert(data_path="rotation_euler", frame=211)
        hip_p.rotation_euler = (math.radians(sgn * 40.0), 0.0, math.radians(sgn * 18.0))
        sh_p.rotation_euler = (math.radians(-120.0), 0.0, math.radians(sgn * 55.0))
        hip_p.keyframe_insert(data_path="rotation_euler", frame=224)
        sh_p.keyframe_insert(data_path="rotation_euler", frame=224)
        hip_p.rotation_euler = (math.radians(-sgn * 35.0), 0.0, math.radians(sgn * 25.0))
        sh_p.rotation_euler = (math.radians(-95.0), 0.0, math.radians(sgn * 70.0))
        hip_p.keyframe_insert(data_path="rotation_euler", frame=242)
        sh_p.keyframe_insert(data_path="rotation_euler", frame=242)

    # Hide ring fighters on Cut 3B (F253)
    _set_char_vis_key(champ, False, 253)
    _set_char_vis_key(hero, False, 253)

    # Macro belt + sparkles for Cut 3B
    belt_root, _ = _build_macro_belt_and_sparkles(coll)
    belt_root.rotation_euler = (0.0, 0.0, 0.0)
    belt_root.keyframe_insert(data_path="rotation_euler", frame=253)
    belt_root.rotation_euler = (0.0, 0.0, math.radians(720.0))
    belt_root.keyframe_insert(data_path="rotation_euler", frame=300)
    set_key_interp(belt_root, 253, interp="LINEAR", data_path="rotation_euler")

    belt_root.location = (0.0, 0.0, 1.5)
    belt_root.keyframe_insert(data_path="location", frame=300)
    belt_root.location = (0.0, 0.0, -0.8)
    belt_root.keyframe_insert(data_path="location", frame=324)
    set_key_interp(belt_root, 300, interp="EXPO", easing="EASE_IN", data_path="location")

    # Camera Cut 3A (F181-F252)
    cam_obj.location = (0.0, -6.5, 1.9)
    cam_obj.keyframe_insert(data_path="location", frame=181)
    cam_obj.keyframe_insert(data_path="location", frame=211)
    target.location = (0.0, 0.2, 2.2)
    target.keyframe_insert(data_path="location", frame=181)
    target.keyframe_insert(data_path="location", frame=211)
    cam_data.lens = 35.0
    cam_data.keyframe_insert(data_path="lens", frame=181)
    cam_data.keyframe_insert(data_path="lens", frame=242)

    # 4-frame micro-shake at F212-F215 (+/-0.12m)
    shake_offsets = [(-0.12, -6.5, 2.02), (0.12, -6.5, 1.78), (-0.10, -6.5, 1.98), (0.08, -6.5, 1.84)]
    for i, sloc in enumerate(shake_offsets):
        cam_obj.location = sloc
        cam_obj.keyframe_insert(data_path="location", frame=212 + i)

    # Smooth 35-deg orbit around Z
    cam_obj.location = (-3.2, -5.6, 2.2)
    cam_obj.keyframe_insert(data_path="location", frame=218)
    cam_obj.location = (2.8, -5.8, 2.6)
    cam_obj.keyframe_insert(data_path="location", frame=242)
    target.location = (0.0, 0.4, 3.0)
    target.keyframe_insert(data_path="location", frame=242)

    # F243-F252 snap-zoom toward Champion's belt
    cam_data.lens = 55.0
    cam_data.keyframe_insert(data_path="lens", frame=252)
    cam_obj.keyframe_insert(data_path="location", frame=252)
    target.keyframe_insert(data_path="location", frame=252)

    # Cut 3B (F253-F324): Hard CONSTANT cut to macro belt framing with shallow DOF
    cam_obj.location = (0.0, -2.4, 1.5)
    cam_obj.keyframe_insert(data_path="location", frame=253)
    target.location = (0.0, 0.0, 1.5)
    target.keyframe_insert(data_path="location", frame=253)
    cam_data.lens = 50.0
    cam_data.keyframe_insert(data_path="lens", frame=253)
    set_key_interp(cam_obj, 252, interp="CONSTANT", data_path="location")
    set_key_interp(target, 252, interp="CONSTANT", data_path="location")
    set_key_interp(cam_data, 252, interp="CONSTANT", data_path="lens")

    cam_data.dof.use_dof = False
    cam_data.dof.keyframe_insert(data_path="use_dof", frame=252)
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = 2.4
    cam_data.dof.aperture_fstop = 2.0
    cam_data.dof.keyframe_insert(data_path="use_dof", frame=253)
    set_key_interp(cam_data, 252, interp="CONSTANT", data_path="dof.use_dof")

    return {"collection": coll, "camera": cam_obj, "target": target, "champ": champ, "hero": hero}
