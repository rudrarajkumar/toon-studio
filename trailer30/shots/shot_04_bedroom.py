"""Shot 04 — Bedroom belt drop, alarm clock ring, teacher shadow & window dash (F325-F564)."""

from __future__ import annotations

import math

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
    outline: float = 0.02,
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


def _build_room(coll: bpy.types.Collection) -> None:
    wall_mat = make_toon_mat("S4_WallPurple", "#6D597A", "#4A3B59", threshold=0.42)
    floor_mat = make_toon_mat("S4_WoodFloor", "#C68B59", "#8E5E36", threshold=0.42)
    bed_mat = make_toon_mat("S4_BedBlue", "#457B9D", "#294D63", threshold=0.42)
    pillow_mat = make_toon_mat("S4_Pillow", "#F8FAFC", "#CBD5E1", threshold=0.45)
    wood_mat = make_toon_mat("S4_Nightstand", "#A47148", "#6F4B2D", threshold=0.42)
    pack_mat = make_toon_mat("S4_Backpack", "#2563EB", "#1E3A8A", threshold=0.42)
    sky_mat = make_emission_mat("S4_OutsideSky", "#7DD3FC", strength=1.8)

    # Cozy bedroom 6m x 6m x 3.2m
    _make_box("S4_Floor", (0.0, 0.0, -0.05), (6.0, 6.0, 0.1), floor_mat, coll, outline=0.0)
    _make_box("S4_Ceiling", (0.0, 0.0, 3.25), (6.0, 6.0, 0.1), wall_mat, coll, outline=0.0)
    _make_box("S4_WallL", (-3.05, 0.0, 1.6), (0.1, 6.0, 3.2), wall_mat, coll, outline=0.0)
    _make_box("S4_WallR", (3.05, 0.0, 1.6), (0.1, 6.0, 3.2), wall_mat, coll, outline=0.0)
    # Rear wall at Y=3.0 with open window gap centered at (0, 3.0, 1.75)
    _make_box("S4_BackWallL", (-1.95, 3.0, 1.6), (2.1, 0.12, 3.2), wall_mat, coll, outline=0.0)
    _make_box("S4_BackWallR", (1.95, 3.0, 1.6), (2.1, 0.12, 3.2), wall_mat, coll, outline=0.0)
    _make_box("S4_BackWallBot", (0.0, 3.0, 0.5), (1.8, 0.12, 1.0), wall_mat, coll, outline=0.0)
    _make_box("S4_BackWallTop", (0.0, 3.0, 2.85), (1.8, 0.12, 0.7), wall_mat, coll, outline=0.0)
    # Bright sky plane outside window
    _make_box("S4_SkyPlane", (0.0, 4.6, 1.75), (4.6, 0.1, 3.2), sky_mat, coll, outline=0.0)

    # Single bed at X=-2.0
    _make_box("S4_BedFrame", (-2.0, 1.4, 0.25), (1.4, 2.3, 0.45), wood_mat, coll, outline=0.02)
    _make_box("S4_BedMattress", (-2.0, 1.4, 0.56), (1.32, 2.2, 0.22), bed_mat, coll, outline=0.02)
    _make_box("S4_Pillow", (-2.0, 2.15, 0.74), (0.95, 0.45, 0.18), pillow_mat, coll, outline=0.015)

    # Nightstand at (-0.6, 2.2, 0)
    _make_box("S4_Nightstand", (-0.6, 2.2, 0.28), (0.65, 0.55, 0.56), wood_mat, coll, outline=0.02)

    # Blue backpack at (1.4, 1.0, 0)
    pack = _make_box("S4_Backpack", (1.4, 1.0, 0.26), (0.42, 0.26, 0.52), pack_mat, coll, outline=0.02)
    pack.location = (1.4, 1.0, 0.26)
    pack.keyframe_insert(data_path="location", frame=325)
    pack.keyframe_insert(data_path="location", frame=541)
    pack.location = (0.0, 0.22, 0.92)
    pack.keyframe_insert(data_path="location", frame=542)
    pack.location = (0.0, 2.95, 1.05)
    pack.keyframe_insert(data_path="location", frame=556)
    set_key_interp(pack, 541, interp="CONSTANT", data_path="location")


def _build_alarm_clock(coll: bpy.types.Collection) -> bpy.types.Object:
    red_mat = make_toon_mat("S4_ClockRed", "#E63946", "#991B26", threshold=0.40)
    face_mat = make_toon_mat("S4_ClockFace", "#FFFDF7", "#E5E7EB", threshold=0.45)
    ink_mat = make_emission_mat("S4_ClockHand", "#0B0B0F", strength=1.0)
    arc_mat = make_emission_mat("S4_VibrationArc", "#FFFBEB", strength=3.0)

    root = bpy.data.objects.new("S4_AlarmClockRoot", None)
    coll.objects.link(root)
    root.location = (-0.6, 2.2, 0.72)

    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.16, depth=0.11, location=(0.0, 0.0, 0.0))
    body = bpy.context.active_object
    body.name = "S4_ClockBody"
    body.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    _link(body, coll)
    body.data.materials.clear()
    body.data.materials.append(red_mat)
    add_outline(body, thickness=0.012)
    body.parent = root

    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.125, depth=0.02, location=(0.0, -0.055, 0.0))
    face = bpy.context.active_object
    face.name = "S4_ClockFace"
    face.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    _link(face, coll)
    face.data.materials.clear()
    face.data.materials.append(face_mat)
    face.parent = root

    # Twin bells
    for side, sx in (("L", -1.0), ("R", 1.0)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.055, location=(sx * 0.11, 0.0, 0.15))
        bell = bpy.context.active_object
        bell.name = f"S4_ClockBell_{side}"
        _link(bell, coll)
        bell.data.materials.clear()
        bell.data.materials.append(red_mat)
        add_outline(bell, thickness=0.008)
        bell.parent = root

    # Hour & minute hands
    hour_hand = _make_box("S4_HourHand", (-0.02, -0.072, 0.01), (0.075, 0.01, 0.016), ink_mat, coll, outline=0.0)
    hour_hand.rotation_euler = (0.0, math.radians(-28.0), 0.0)
    hour_hand.parent = root

    min_piv = bpy.data.objects.new("S4_MinHandPivot", None)
    coll.objects.link(min_piv)
    min_piv.location = (0.0, -0.075, 0.0)
    min_piv.parent = root
    min_hand = _make_box("S4_MinHand", (0.0, 0.0, 0.045), (0.014, 0.01, 0.095), ink_mat, coll, outline=0.0)
    min_hand.parent = min_piv

    # Minute hand ticks sharply to 8:20 (120 deg clockwise) at F398
    min_piv.rotation_euler = (0.0, math.radians(102.0), 0.0)
    min_piv.keyframe_insert(data_path="rotation_euler", frame=385)
    min_piv.keyframe_insert(data_path="rotation_euler", frame=397)
    min_piv.rotation_euler = (0.0, math.radians(120.0), 0.0)
    min_piv.keyframe_insert(data_path="rotation_euler", frame=398)
    set_key_interp(min_piv, 397, interp="CONSTANT", data_path="rotation_euler")

    # Hop +0.06m Z and tilt +/-12 deg Y every 2-3 frames on F406-F444
    root.keyframe_insert(data_path="location", frame=325)
    root.keyframe_insert(data_path="rotation_euler", frame=325)
    root.keyframe_insert(data_path="location", frame=405)
    root.keyframe_insert(data_path="rotation_euler", frame=405)
    toggle = False
    for f in range(406, 445, 2):
        toggle = not toggle
        root.location = (-0.6, 2.2, 0.78 if toggle else 0.72)
        root.rotation_euler = (0.0, math.radians(12.0 if toggle else -12.0), 0.0)
        root.keyframe_insert(data_path="location", frame=f)
        root.keyframe_insert(data_path="rotation_euler", frame=f)

    # 2D curved vibration arcs around twin bells
    for side, sx in (("L", -1.0), ("R", 1.0)):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.11,
            minor_radius=0.01,
            major_segments=16,
            minor_segments=6,
            location=(sx * 0.21, -0.02, 0.20),
            rotation=(math.radians(90.0), 0.0, 0.0),
        )
        arc = bpy.context.active_object
        arc.name = f"S4_VibArc_{side}"
        _link(arc, coll)
        arc.data.materials.clear()
        arc.data.materials.append(arc_mat)
        arc.parent = root
        _set_vis_key(arc, False, 325)
        for f in range(406, 445, 4):
            _set_vis_key(arc, True, f)
            _set_vis_key(arc, False, f + 2)
        _set_vis_key(arc, False, 445)

    return root


def _build_teacher_shadow(coll: bpy.types.Collection) -> bpy.types.Object:
    """Flat dark Math Teacher silhouette on back wall with glowing white square glasses & ruler."""
    ink_mat = make_emission_mat("S4_TeacherInk", "#0B0B0F", strength=1.0)
    glass_mat = make_emission_mat("S4_TeacherGlasses", "#FFFFFF", strength=3.5)
    flash_mat = make_emission_mat("S4_RedFlashBackdrop", "#D62828", strength=2.6)
    line_mat = make_emission_mat("S4_SpeedLineWhite", "#FFFFFF", strength=3.2)

    # Red flash backdrop + white radial speed lines on F491-F495
    flash = _make_box("S4_TeacherRedFlash", (0.0, 2.86, 1.6), (5.8, 0.05, 3.1), flash_mat, coll, outline=0.0)
    _set_vis_key(flash, False, 325)
    _set_vis_key(flash, True, 491)
    _set_vis_key(flash, False, 496)

    for li in range(8):
        ang = (li / 8.0) * math.tau
        line = _make_box(f"S4_SpeedLine_{li}", (math.cos(ang) * 1.4, 2.82, 1.6 + math.sin(ang) * 0.9), (1.8, 0.03, 0.05), line_mat, coll, outline=0.0)
        line.rotation_euler = (0.0, -ang, 0.0)
        _set_vis_key(line, False, 325)
        _set_vis_key(line, True, 491)
        _set_vis_key(line, False, 496)

    root = bpy.data.objects.new("S4_TeacherShadowRoot", None)
    coll.objects.link(root)
    root.location = (0.0, 2.75, 1.35)

    torso = _make_box("S4_TeacherTorso", (0.0, 0.0, -0.35), (0.68, 0.04, 0.85), ink_mat, coll, outline=0.0)
    head = _make_box("S4_TeacherHead", (0.0, 0.0, 0.28), (0.42, 0.04, 0.44), ink_mat, coll, outline=0.0)
    hair = _make_box("S4_TeacherPointyHair", (0.0, 0.0, 0.56), (0.50, 0.04, 0.18), ink_mat, coll, outline=0.0)
    hair.rotation_euler = (0.0, math.radians(8.0), 0.0)
    ruler = _make_box("S4_TeacherRuler", (0.52, -0.02, -0.05), (0.85, 0.04, 0.07), ink_mat, coll, outline=0.0)
    ruler.rotation_euler = (0.0, math.radians(-22.0), 0.0)
    eye_l = _make_box("S4_TeacherEyeL", (-0.10, -0.03, 0.30), (0.11, 0.02, 0.08), glass_mat, coll, outline=0.0)
    eye_r = _make_box("S4_TeacherEyeR", (0.10, -0.03, 0.30), (0.11, 0.02, 0.08), glass_mat, coll, outline=0.0)

    parts = (torso, head, hair, ruler, eye_l, eye_r)
    for p in parts:
        p.parent = root
        _set_vis_key(p, False, 325)
        _set_vis_key(p, True, 445)
        _set_vis_key(p, False, 505)

    # Scale up 0.6 -> 2.4 over F445-F490, rumble shake +/-0.03m to F504
    root.scale = (0.6, 0.6, 0.6)
    root.keyframe_insert(data_path="scale", frame=445)
    root.scale = (2.4, 2.4, 2.4)
    root.keyframe_insert(data_path="scale", frame=490)
    set_key_interp(root, 445, interp="BEZIER", easing="EASE_OUT", data_path="scale")

    root.keyframe_insert(data_path="location", frame=490)
    for f in range(491, 505):
        off = 0.03 if f % 2 == 0 else -0.03
        root.location = (off, 2.75, 1.35 + off * 0.5)
        root.keyframe_insert(data_path="location", frame=f)

    return root


def _setup_lighting(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("BedroomWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    if world.node_tree is not None:
        bg = world.node_tree.nodes.get("Background")
        if bg is not None:
            bg.inputs[0].default_value = hex_to_rgba("#3D314A")
            bg.inputs[1].default_value = 0.45

    ceil_data = bpy.data.lights.new("S4_CeilingArea", type="AREA")
    ceil_data.energy = 90.0
    ceil_data.color = hex_to_rgba("#FFF1D0")[:3]
    ceil_data.size = 2.6
    ceil = bpy.data.objects.new("S4_CeilingArea", ceil_data)
    coll.objects.link(ceil)
    ceil.location = (0.0, 0.0, 3.0)

    win_data = bpy.data.lights.new("S4_WindowArea", type="AREA")
    win_data.energy = 120.0
    win_data.color = hex_to_rgba("#A8DADC")[:3]
    win_data.size = 1.8
    win = bpy.data.objects.new("S4_WindowArea", win_data)
    coll.objects.link(win)
    win.location = (0.0, 2.85, 1.8)
    win.rotation_euler = (math.radians(-90.0), 0.0, 0.0)

    rim_data = bpy.data.lights.new("S4_CrimsonRim", type="AREA")
    rim_data.energy = 0.0
    rim_data.color = hex_to_rgba("#E63946")[:3]
    rim_data.size = 2.8
    rim = bpy.data.objects.new("S4_CrimsonRim", rim_data)
    coll.objects.link(rim)
    rim.location = (0.0, 1.8, 2.2)
    rim.rotation_euler = (math.radians(-110.0), 0.0, 0.0)

    # Light transitions for Cut 4C ominous shadow and restore in Cut 4D
    ceil_data.keyframe_insert(data_path="energy", frame=444)
    rim_data.keyframe_insert(data_path="energy", frame=444)
    ceil_data.energy = 18.0
    rim_data.energy = 140.0
    ceil_data.keyframe_insert(data_path="energy", frame=460)
    rim_data.keyframe_insert(data_path="energy", frame=460)
    ceil_data.keyframe_insert(data_path="energy", frame=504)
    rim_data.keyframe_insert(data_path="energy", frame=504)
    ceil_data.energy = 90.0
    rim_data.energy = 0.0
    ceil_data.keyframe_insert(data_path="energy", frame=505)
    rim_data.keyframe_insert(data_path="energy", frame=505)
    set_key_interp(ceil, 504, interp="CONSTANT", data_path="energy")
    set_key_interp(rim, 504, interp="CONSTANT", data_path="energy")


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 04 (F325-F564): bedroom belt drop, clock ring, teacher shadow, panic dash."""
    coll = bpy.data.collections.new("Shot04_Bedroom")
    scene.collection.children.link(coll)
    _setup_lighting(scene, coll)
    _build_room(coll)
    _build_alarm_clock(coll)
    _build_teacher_shadow(coll)

    # Camera + target
    target = bpy.data.objects.new("S4_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S4_CameraData")
    cam_obj = bpy.data.objects.new("S4_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    # Hero character
    hero = create_character(
        name="S4_Hero",
        height=1.45,
        shirt_hex="#FFD426",
        pants_hex="#1E293B",
        hair_hex="#2D1E17",
        skin_hex="#FFFFFF",
        level_text="900",
        has_red_bracelet=True,
        location=(0.0, 0.0, 0.0),
        camera_obj=cam_obj,
    )
    set_expression(hero, "neutral", 325)
    set_expression(hero, "awkward", 349)
    set_expression(hero, "shock", 505)

    # Hero head tilt down +25 deg on F349-F384
    hero["pivots"]["head"].rotation_euler = (0.0, 0.0, 0.0)
    hero["pivots"]["head"].keyframe_insert(data_path="rotation_euler", frame=348)
    hero["pivots"]["head"].rotation_euler = (math.radians(25.0), 0.0, 0.0)
    hero["pivots"]["head"].keyframe_insert(data_path="rotation_euler", frame=356)
    hero["pivots"]["head"].keyframe_insert(data_path="rotation_euler", frame=384)
    hero["pivots"]["head"].rotation_euler = (0.0, 0.0, 0.0)
    hero["pivots"]["head"].keyframe_insert(data_path="rotation_euler", frame=505)
    set_key_interp(hero["pivots"]["head"], 384, interp="CONSTANT", data_path="rotation_euler")

    # Oversized belt drop (Z=0.78 -> 0.34, BACK bounce at F342, kicked aside at F530)
    belt_mat = make_toon_mat("S4_OversizedBelt", "#FFB703", "#B45309", threshold=0.38)
    belt = _make_box("S4_HeroBeltDrop", (0.0, 0.0, 0.78), (0.62, 0.42, 0.14), belt_mat, coll, outline=0.016)
    belt.location = (0.0, 0.0, 0.78)
    belt.keyframe_insert(data_path="location", frame=325)
    belt.location = (0.0, 0.0, 0.34)
    belt.keyframe_insert(data_path="location", frame=342)
    set_key_interp(belt, 325, interp="BACK", easing="EASE_OUT", data_path="location")
    belt.keyframe_insert(data_path="location", frame=529)
    belt.location = (1.6, 0.6, 0.12)
    belt.keyframe_insert(data_path="location", frame=535)

    # 3 stylized blue sweat drops flying outward on F505-F528
    sweat_mat = make_emission_mat("S4_SweatBlue", "#38BDF8", strength=2.2)
    for si, (dx, dz) in enumerate(((-0.25, 0.15), (0.28, 0.18), (0.22, -0.05))):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=0.045, location=(0.0, -0.25, 1.32))
        drop = bpy.context.active_object
        drop.name = f"S4_SweatDrop_{si}"
        _link(drop, coll)
        drop.data.materials.clear()
        drop.data.materials.append(sweat_mat)
        _set_vis_key(drop, False, 325)
        _set_vis_key(drop, True, 505)
        _set_vis_key(drop, False, 529)
        drop.location = (dx * 0.4, -0.25, 1.32)
        drop.keyframe_insert(data_path="location", frame=505)
        drop.location = (dx * 2.1, -0.28, 1.32 + dz * 2.2)
        drop.keyframe_insert(data_path="location", frame=522)

    # Hero sprint toward open window in Cut 4D (F542-F556)
    hero["root"].location = (0.0, 0.0, 0.0)
    hero["root"].keyframe_insert(data_path="location", frame=325)
    hero["root"].keyframe_insert(data_path="location", frame=541)
    hero["root"].location = (0.0, 2.8, 0.15)
    hero["root"].keyframe_insert(data_path="location", frame=556)

    # --- Camera cuts (all hard cuts use CONSTANT on location, target, lens) ---
    # Cut 4A (F325-F384): Oversized belt drop
    cam_obj.location = (0.0, -2.8, 1.1)
    cam_obj.keyframe_insert(data_path="location", frame=325)
    target.location = (0.0, 0.0, 0.88)
    target.keyframe_insert(data_path="location", frame=325)
    cam_data.lens = 40.0
    cam_data.keyframe_insert(data_path="lens", frame=325)
    cam_obj.keyframe_insert(data_path="location", frame=384)
    target.keyframe_insert(data_path="location", frame=384)
    cam_data.keyframe_insert(data_path="lens", frame=384)

    # Cut 4B (F385-F444): Red alarm clock snap-zoom
    cam_obj.location = (-0.6, 1.3, 0.75)
    cam_obj.keyframe_insert(data_path="location", frame=385)
    target.location = (-0.6, 2.2, 0.72)
    target.keyframe_insert(data_path="location", frame=385)
    cam_data.lens = 65.0
    cam_data.keyframe_insert(data_path="lens", frame=385)
    cam_obj.location = (-0.6, 1.65, 0.75)
    cam_obj.keyframe_insert(data_path="location", frame=405)
    cam_obj.keyframe_insert(data_path="location", frame=444)
    target.keyframe_insert(data_path="location", frame=444)
    cam_data.keyframe_insert(data_path="lens", frame=444)

    # Cut 4C (F445-F504): Ominous Math Teacher wall shadow
    cam_obj.location = (0.0, -2.5, 1.5)
    cam_obj.keyframe_insert(data_path="location", frame=445)
    target.location = (0.0, 2.8, 1.55)
    target.keyframe_insert(data_path="location", frame=445)
    cam_data.lens = 35.0
    cam_data.keyframe_insert(data_path="lens", frame=445)
    cam_obj.keyframe_insert(data_path="location", frame=504)
    target.keyframe_insert(data_path="location", frame=504)
    cam_data.keyframe_insert(data_path="lens", frame=504)

    # Cut 4D tight (F505-F528): Hero shock face
    cam_obj.location = (0.0, -1.3, 1.25)
    cam_obj.keyframe_insert(data_path="location", frame=505)
    target.location = (0.0, 0.0, 1.22)
    target.keyframe_insert(data_path="location", frame=505)
    cam_data.lens = 50.0
    cam_data.keyframe_insert(data_path="lens", frame=505)
    cam_obj.keyframe_insert(data_path="location", frame=528)
    target.keyframe_insert(data_path="location", frame=528)
    cam_data.keyframe_insert(data_path="lens", frame=528)

    # Cut 4D wide (F529-F556): Panic scramble & window dash
    cam_obj.location = (-2.2, -2.6, 1.6)
    cam_obj.keyframe_insert(data_path="location", frame=529)
    target.location = (0.2, 1.6, 1.0)
    target.keyframe_insert(data_path="location", frame=529)
    cam_data.lens = 28.0
    cam_data.keyframe_insert(data_path="lens", frame=529)
    cam_obj.keyframe_insert(data_path="location", frame=556)
    target.keyframe_insert(data_path="location", frame=556)

    # F557-F564: Whip forward through open window into Scene 5
    cam_obj.location = (0.0, 3.6, 1.75)
    cam_obj.keyframe_insert(data_path="location", frame=564)
    target.location = (0.0, 12.0, 1.5)
    target.keyframe_insert(data_path="location", frame=564)
    set_key_interp(cam_obj, 556, interp="EXPO", easing="EASE_IN", data_path="location")

    # Enforce CONSTANT on every hard cut
    for cut_frame in (384, 444, 504, 528):
        set_key_interp(cam_obj, cut_frame, interp="CONSTANT", data_path="location")
        set_key_interp(target, cut_frame, interp="CONSTANT", data_path="location")
        set_key_interp(cam_data, cut_frame, interp="CONSTANT", data_path="lens")

    # Motion blur shutter ramp
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.25
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=325)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=528)
    scene.render.motion_blur_shutter = 0.75
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=529)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=556)
    scene.render.motion_blur_shutter = 0.9
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=557)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=564)

    return {"collection": coll, "camera": cam_obj, "target": target, "hero": hero}
