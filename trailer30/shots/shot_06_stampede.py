"""Shot 06 — Downtown avenue 500-fan sprint stampede & kinetic LEVEL 900 title slam (F649-F720)."""

from __future__ import annotations

import math

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.character_rig import create_character, set_expression
from trailer30.core.city_and_crowd import build_crowd_instancer, build_modular_city_street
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


def _animate_sprint_cycle(char: dict, start_frame: int, end_frame: int, step: int = 4) -> None:
    """Fast comical forward-leaning sprint cycle on character pivots."""
    hip = char["pivots"]["hip"]
    hip.rotation_euler = (math.radians(-18.0), 0.0, 0.0)
    hip.keyframe_insert(data_path="rotation_euler", frame=start_frame)

    toggle = False
    for f in range(start_frame, end_frame + 1, step):
        toggle = not toggle
        ang = math.radians(42.0 if toggle else -42.0)
        for key, mult in (("hip_l", 1.0), ("hip_r", -1.0), ("shoulder_l", -1.0), ("shoulder_r", 1.0)):
            piv = char["pivots"][key]
            piv.rotation_euler = (ang * mult, 0.0, 0.0)
            piv.keyframe_insert(data_path="rotation_euler", frame=f)
        hip.location.z = 0.62 if toggle else 0.54
        hip.keyframe_insert(data_path="location", frame=f)


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("StampedeWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    if world.node_tree is not None:
        bg = world.node_tree.nodes.get("Background")
        if bg is not None:
            bg.inputs[0].default_value = hex_to_rgba("#60A5FA")
            bg.inputs[1].default_value = 0.95

    sun_data = bpy.data.lights.new("S6_NoonSun", type="SUN")
    sun_data.energy = 3.8
    sun_data.color = hex_to_rgba("#FFFBEB")[:3]
    sun_data.angle = math.radians(1.2)
    sun_obj = bpy.data.objects.new("S6_NoonSun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(32.0), math.radians(8.0), math.radians(-22.0))


def _build_street_extras(coll: bpy.types.Collection) -> None:
    """Add parked boxy cars and striped awnings along the wide avenue."""
    car_colors = ["#FFD166", "#EF476F", "#06D6A0", "#118AB2"]
    for i, cy in enumerate((14.0, 32.0, 52.0, 74.0)):
        sx = -1.0 if i % 2 == 0 else 1.0
        body_mat = make_toon_mat(f"S6_CarMat_{i}", car_colors[i % len(car_colors)], "#1E293B", threshold=0.40)
        _make_box(f"S6_ParkedCar_{i}", (sx * 5.8, cy, 0.55), (1.8, 3.6, 0.9), body_mat, coll, outline=0.025)
        _make_box(f"S6_ParkedCarTop_{i}", (sx * 5.8, cy, 1.2), (1.5, 1.8, 0.55), body_mat, coll, outline=0.02)

    awning_red = make_toon_mat("S6_AwningRed", "#E63946", "#991B26", threshold=0.42)
    awning_wht = make_toon_mat("S6_AwningWhite", "#F8FAFC", "#CBD5E1", threshold=0.45)
    for ay in (10.0, 26.0, 42.0, 58.0):
        for sx in (-1.0, 1.0):
            mat = awning_red if int(ay) % 4 == 2 else awning_wht
            awn = _make_box(f"S6_Awning_{sx}_{ay}", (sx * 9.5, ay, 3.4), (2.2, 5.2, 0.25), mat, coll, outline=0.02)
            awn.rotation_euler = (0.0, math.radians(sx * -18.0), 0.0)


def _build_speed_lines(cam_obj: bpy.types.Object, coll: bpy.types.Collection) -> list[bpy.types.Object]:
    """Radial comic speed-line spikes parented to camera edges, hidden on Cut 6B."""
    mat = make_emission_mat("S6_SpeedLines", "#FFFFFF", strength=3.0)
    lines: list[bpy.types.Object] = []
    for i in range(16):
        ang = (i / 16.0) * math.tau
        bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=0.032, radius2=0.0, depth=0.45, location=(0.0, 0.0, 0.0))
        spike = bpy.context.active_object
        spike.name = f"S6_SpeedSpike_{i:02d}"
        _link(spike, coll)
        spike.data.materials.clear()
        spike.data.materials.append(mat)
        spike.parent = cam_obj
        r = 0.72
        spike.location = (math.cos(ang) * r * 1.35, math.sin(ang) * r * 0.75, -1.25)
        spike.rotation_euler = (0.0, math.radians(90.0), ang + math.pi)
        _set_vis_key(spike, True, 649)
        _set_vis_key(spike, False, 709)
        lines.append(spike)
    return lines


def _build_title_stage(coll: bpy.types.Collection) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Isolated dark stage at (0, -100, 0) for Cut 6B kinetic LEVEL 900 title slam."""
    stage_bg_mat = make_emission_mat("S6_TitleBG", "#0B0B0F", strength=1.0)
    _make_box("S6_TitleBackdrop", (0.0, -96.0, 0.0), (30.0, 0.5, 18.0), stage_bg_mat, coll, outline=0.0)

    f_data = bpy.data.curves.new("S6_TitleCurve", type="FONT")
    f_data.body = "LEVEL 900"
    f_data.align_x = "CENTER"
    f_data.align_y = "CENTER"
    f_data.extrude = 0.14
    f_data.bevel_depth = 0.02
    f_data.materials.append(make_emission_mat("S6_TitleGold", "#FFE066", strength=3.4))

    title = bpy.data.objects.new("S6_TitleLevel900", f_data)
    coll.objects.link(title)
    title.location = (0.0, -99.5, 0.0)
    title.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    add_outline(title, thickness=0.03)

    _set_vis_key(title, False, 649)
    _set_vis_key(title, True, 709)
    title.scale = (2.8, 2.8, 2.8)
    title.keyframe_insert(data_path="scale", frame=709)
    title.scale = (1.0, 1.0, 1.0)
    title.keyframe_insert(data_path="scale", frame=714)
    set_key_interp(title, 709, interp="EXPO", easing="EASE_OUT", data_path="scale")

    # White shockwave ring flash at F712
    bpy.ops.mesh.primitive_torus_add(
        major_radius=1.0,
        minor_radius=0.08,
        major_segments=36,
        minor_segments=10,
        location=(0.0, -99.0, 0.0),
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    ring = bpy.context.active_object
    ring.name = "S6_TitleShockwave"
    _link(ring, coll)
    ring.data.materials.clear()
    ring.data.materials.append(make_emission_mat("S6_TitleFlashWhite", "#FFFFFF", strength=4.2))
    _set_vis_key(ring, False, 649)
    _set_vis_key(ring, True, 712)
    _set_vis_key(ring, False, 717)
    ring.scale = (0.8, 0.8, 0.8)
    ring.keyframe_insert(data_path="scale", frame=712)
    ring.scale = (11.0, 11.0, 11.0)
    ring.keyframe_insert(data_path="scale", frame=716)

    return title, ring


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 06 (F649-F720): downtown stampede + LEVEL 900 kinetic title slam."""
    coll = bpy.data.collections.new("Shot06_Stampede")
    scene.collection.children.link(coll)
    _setup_world_and_sun(scene, coll)

    # Wide downtown avenue using core builder
    street = build_modular_city_street(
        name="S6_Avenue",
        length=160.0,
        road_width=14.0,
        include_billboard=False,
        seed=606,
    )
    # Shift street forward to span Y=0..160
    for obj in street["collection"].objects:
        obj.location.y += 80.0
    _build_street_extras(coll)

    # Camera + target
    target = bpy.data.objects.new("S6_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S6_CameraData")
    cam_obj = bpy.data.objects.new("S6_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)
    _build_speed_lines(cam_obj, coll)
    _build_title_stage(coll)

    # Shared sprint tracker parent moving along -Y from 35.0 -> 0.0 over F649-F708
    track_root = bpy.data.objects.new("S6_TrackRoot", None)
    coll.objects.link(track_root)
    track_root.location = (0.0, 35.0, 0.0)
    track_root.keyframe_insert(data_path="location", frame=649)
    track_root.location = (0.0, 0.0, 0.0)
    track_root.keyframe_insert(data_path="location", frame=708)
    set_key_interp(track_root, 649, interp="LINEAR", data_path="location")

    # Hero (900, panic face, 3.2m ahead of lens)
    hero = create_character(
        name="S6_Hero",
        height=1.45,
        shirt_hex="#FFD426",
        pants_hex="#1E293B",
        hair_hex="#2D1E17",
        skin_hex="#FFFFFF",
        level_text="900",
        has_red_bracelet=True,
        location=(0.0, 3.2, 0.0),
        camera_obj=cam_obj,
    )
    hero["root"].parent = track_root
    set_expression(hero, "panic", 649)
    _animate_sprint_cycle(hero, 649, 708, step=4)

    # Hero dust puffs every 7 frames
    dust_mat = make_toon_mat("S6_HeroDust", "#FFFFFF", "#CBD5E1", threshold=0.38)
    for pf in range(650, 708, 7):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.18, location=(0.0, 3.6, 0.14))
        puff = bpy.context.active_object
        puff.name = f"S6_Dust_{pf}"
        _link(puff, coll)
        puff.data.materials.clear()
        puff.data.materials.append(dust_mat)
        puff.parent = track_root
        _set_vis_key(puff, False, 649)
        _set_vis_key(puff, True, pf)
        _set_vis_key(puff, False, pf + 5)
        puff.scale = (0.4, 0.4, 0.4)
        puff.keyframe_insert(data_path="scale", frame=pf)
        puff.scale = (1.35, 1.35, 1.35)
        puff.keyframe_insert(data_path="scale", frame=pf + 3)

    # 3 Foreground Sight-Gag Chasers at Y_cam + 7.5..11.0
    grandpa = create_character(
        name="S6_Grandpa",
        height=1.42,
        shirt_hex="#3B82F6",
        pants_hex="#1E3A8A",
        hair_hex="#F8FAFC",
        skin_hex="#F5D0C5",
        level_text="72",
        location=(-1.8, 8.2, 0.0),
        camera_obj=cam_obj,
    )
    grandpa["root"].parent = track_root
    _animate_sprint_cycle(grandpa, 649, 708, step=5)
    can_mat = make_toon_mat("S6_WateringCan", "#10B981", "#065F46", threshold=0.42)
    w_can = _make_box("S6_WateringCanProp", (0.0, -0.14, -0.18), (0.24, 0.28, 0.22), can_mat, coll, outline=0.015)
    w_can.parent = grandpa["pivots"]["elbow_r"]

    brush_guy = create_character(
        name="S6_ToothbrushGuy",
        height=1.48,
        shirt_hex="#EC4899",
        pants_hex="#831843",
        hair_hex="#3F2E21",
        skin_hex="#F5D0C5",
        level_text="14",
        location=(1.7, 9.4, 0.0),
        camera_obj=cam_obj,
    )
    brush_guy["root"].parent = track_root
    _animate_sprint_cycle(brush_guy, 649, 708, step=4)
    tb_mat = make_emission_mat("S6_ToothbrushWhite", "#FFFFFF", strength=1.2)
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.025, depth=0.34, location=(0.06, -0.34, 0.17))
    tb = bpy.context.active_object
    tb.name = "S6_ToothbrushProp"
    tb.rotation_euler = (math.radians(80.0), 0.0, math.radians(22.0))
    _link(tb, coll)
    tb.data.materials.clear()
    tb.data.materials.append(tb_mat)
    add_outline(tb, thickness=0.008)
    tb.parent = brush_guy["pivots"]["head"]

    scooter_kid = create_character(
        name="S6_ScooterKid",
        height=1.25,
        shirt_hex="#F59E0B",
        pants_hex="#1F2937",
        hair_hex="#111827",
        skin_hex="#F5D0C5",
        level_text="9",
        location=(0.2, 10.6, 0.16),
        camera_obj=cam_obj,
    )
    scooter_kid["root"].parent = track_root
    scooter_kid["pivots"]["hip"].rotation_euler = (math.radians(-22.0), 0.0, 0.0)
    sc_mat = make_toon_mat("S6_ScooterDeck", "#38BDF8", "#0369A1", threshold=0.42)
    deck = _make_box("S6_ScooterDeck", (0.0, 0.0, 0.08), (0.18, 0.85, 0.06), sc_mat, coll, outline=0.012)
    deck.parent = scooter_kid["root"]
    stem = _make_box("S6_ScooterStem", (0.0, -0.35, 0.48), (0.06, 0.06, 0.78), sc_mat, coll, outline=0.01)
    stem.parent = scooter_kid["root"]
    bar = _make_box("S6_ScooterBar", (0.0, -0.35, 0.86), (0.46, 0.06, 0.06), sc_mat, coll, outline=0.01)
    bar.parent = scooter_kid["root"]

    # 500-Person Tsunami closing gap slightly (+0.5m forward creep)
    tsunami_root = bpy.data.objects.new("S6_TsunamiRoot", None)
    coll.objects.link(tsunami_root)
    tsunami_root.parent = track_root
    tsunami_root.location = (0.0, 0.0, 0.0)
    tsunami_root.keyframe_insert(data_path="location", frame=649)
    tsunami_root.location = (0.0, -0.5, 0.0)
    tsunami_root.keyframe_insert(data_path="location", frame=708)
    set_key_interp(tsunami_root, 649, interp="LINEAR", data_path="location")

    crowd = build_crowd_instancer(
        name="S6_Tsunami500",
        count=500,
        area_bounds=(-6.2, 6.2, 11.0, 32.0),
        mode="sprint",
        facing_deg=0.0,
        frame_start=649,
        frame_end=708,
        seed=606,
    )
    for agent in crowd["agents"]:
        agent.parent = tsunami_root

    # --- Camera Cut 6A (F649-F708): Backward tracking + handheld sprint bob ---
    cam_data.lens = 22.0
    cam_data.keyframe_insert(data_path="lens", frame=649)
    cam_data.keyframe_insert(data_path="lens", frame=708)

    cam_obj.location = (0.0, 35.0, 0.95)
    cam_obj.keyframe_insert(data_path="location", frame=649)
    target.location = (0.0, 43.0, 1.2)
    target.keyframe_insert(data_path="location", frame=649)
    for f in range(655, 709, 6):
        t = (f - 649) / float(708 - 649)
        y_cam = 35.0 * (1.0 - t)
        bob = 0.06 if ((f - 649) // 6) % 2 == 1 else -0.06
        cam_obj.location = (0.0, y_cam, 0.95 + bob)
        cam_obj.keyframe_insert(data_path="location", frame=f)
        target.location = (0.0, y_cam + 8.0, 1.2)
        target.keyframe_insert(data_path="location", frame=f)
    cam_obj.location = (0.0, 0.0, 0.95)
    cam_obj.keyframe_insert(data_path="location", frame=708)
    target.location = (0.0, 8.0, 1.2)
    target.keyframe_insert(data_path="location", frame=708)
    set_key_interp(cam_obj, 649, interp="LINEAR", data_path="location")
    set_key_interp(target, 649, interp="LINEAR", data_path="location")

    # --- Camera Cut 6B (F709-F720): CONSTANT hard cut to dark title stage ---
    cam_obj.location = (0.0, -108.0, 0.0)
    cam_obj.keyframe_insert(data_path="location", frame=709)
    target.location = (0.0, -99.5, 0.0)
    target.keyframe_insert(data_path="location", frame=709)
    cam_data.lens = 35.0
    cam_data.keyframe_insert(data_path="lens", frame=709)
    set_key_interp(cam_obj, 708, interp="CONSTANT", data_path="location")
    set_key_interp(target, 708, interp="CONSTANT", data_path="location")
    set_key_interp(cam_data, 708, interp="CONSTANT", data_path="lens")

    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.85
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=649)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=708)
    scene.render.motion_blur_shutter = 0.25
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=709)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=720)

    return {"collection": coll, "camera": cam_obj, "target": target, "hero": hero, "crowd": crowd}
