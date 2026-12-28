"""Shot 02 — Apartment window reveal & 500-fan cheering street crowd (F073-F180)."""

from __future__ import annotations

import math

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.character_rig import create_character, set_expression
from trailer30.core.city_and_crowd import build_crowd_instancer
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
    outline: float = 0.03,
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


def _setup_lighting(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("MorningStreetWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    if world.node_tree is not None:
        bg = world.node_tree.nodes.get("Background")
        if bg is not None:
            bg.inputs[0].default_value = hex_to_rgba("#87CEFA")
            bg.inputs[1].default_value = 0.9

    # Morning sun
    sun_data = bpy.data.lights.new("MorningSun", type="SUN")
    sun_data.energy = 2.8
    sun_data.color = hex_to_rgba("#FFF2D6")[:3]
    sun_data.angle = math.radians(1.6)
    sun_obj = bpy.data.objects.new("MorningSun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(52.0), math.radians(10.0), math.radians(-28.0))

    # Warm bounce AREA aimed up at the 3rd-floor window
    area_data = bpy.data.lights.new("WindowBounceArea", type="AREA")
    area_data.energy = 40.0
    area_data.color = hex_to_rgba("#FFE5B4")[:3]
    area_data.size = 4.0
    area_obj = bpy.data.objects.new("WindowBounceArea", area_data)
    coll.objects.link(area_obj)
    area_obj.location = (0.0, 8.2, 5.2)
    area_obj.rotation_euler = (math.radians(125.0), 0.0, 0.0)


def _build_human_pyramid(coll: bpy.types.Collection) -> None:
    """3-tier human pyramid of 6 fans at (0, 9.5, 0..4.5)."""
    colors = [
        ("#EF4444", "#991B1B"),
        ("#3B82F6", "#1E40AF"),
        ("#10B981", "#065F46"),
        ("#F59E0B", "#92400E"),
        ("#A855F7", "#6B21A8"),
        ("#EC4899", "#9D174D"),
    ]
    positions = [
        (-1.1, 9.5, 0.72), (0.0, 9.5, 0.72), (1.1, 9.5, 0.72),
        (-0.55, 9.5, 2.25), (0.55, 9.5, 2.25),
        (0.0, 9.5, 3.78),
    ]
    for i, ((px, py, pz), (lit, shd)) in enumerate(zip(positions, colors)):
        mat = make_toon_mat(f"S2_PyramidFanMat_{i}", lit, shd, threshold=0.42)
        bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.34, depth=1.35, location=(px, py, pz))
        body = bpy.context.active_object
        body.name = f"S2_PyramidFan_{i}"
        _link(body, coll)
        body.data.materials.clear()
        body.data.materials.append(mat)
        add_outline(body, thickness=0.02)

        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.26, location=(px, py, pz + 0.85))
        head = bpy.context.active_object
        head.name = f"S2_PyramidHead_{i}"
        _link(head, coll)
        head.data.materials.clear()
        head.data.materials.append(make_toon_mat("S2_PyramidSkin", "#FFFFFF", "#D1D5DB", threshold=0.42))
        add_outline(head, thickness=0.015)


def _add_star_flashes(coll: bpy.types.Collection, camera_obj: bpy.types.Object) -> None:
    """Pop white emissive star-flash billboards at crowd positions on F132, F144, F158, F169."""
    flash_mat = make_emission_mat("S2_CameraFlash", "#FFFFFF", strength=4.5)
    flashes = [
        (-4.5, 2.0, 1.8, 132),
        (3.8, 4.5, 1.9, 144),
        (-1.2, 6.2, 2.0, 158),
        (6.0, 1.2, 1.7, 169),
    ]
    for idx, (fx, fy, fz, frame) in enumerate(flashes):
        bpy.ops.mesh.primitive_plane_add(size=0.85, location=(fx, fy, fz))
        plane = bpy.context.active_object
        plane.name = f"S2_Flash_{idx}"
        _link(plane, coll)
        plane.data.materials.clear()
        plane.data.materials.append(flash_mat)

        constraint = plane.constraints.new(type="TRACK_TO")
        constraint.target = camera_obj
        constraint.track_axis = "TRACK_Z"
        constraint.up_axis = "UP_Y"

        plane.scale = (0.0, 0.0, 0.0)
        plane.keyframe_insert(data_path="scale", frame=frame - 1)
        plane.scale = (1.8, 1.8, 1.8)
        plane.keyframe_insert(data_path="scale", frame=frame)
        plane.scale = (0.0, 0.0, 0.0)
        plane.keyframe_insert(data_path="scale", frame=frame + 2)
        set_key_interp(plane, frame - 1, interp="CONSTANT", data_path="scale")
        set_key_interp(plane, frame, interp="BEZIER", data_path="scale")


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 02 (F073-F180): apartment window reveal + 500-fan crowd + OTS cut."""
    coll = bpy.data.collections.new("Shot02_WindowCrowd")
    scene.collection.children.link(coll)
    _setup_lighting(scene, coll)

    apt_mat = make_toon_mat("S2_Apartment", "#F6BD60", "#C98D32", threshold=0.42)
    trim_mat = make_toon_mat("S2_WindowTrim", "#84A59D", "#52716A", threshold=0.44)
    dark_int_mat = make_toon_mat("S2_DarkInterior", "#1B1E28", "#0B0D12", threshold=0.50)
    road_mat = make_toon_mat("S2_Street", "#374151", "#1F2937", threshold=0.42)
    sidewalk_mat = make_toon_mat("S2_Sidewalk", "#E5E7EB", "#9CA3AF", threshold=0.44)

    # Street Y=-6..10 & sidewalk
    _make_box("S2_Street", (0.0, 2.0, -0.2), (40.0, 20.0, 0.4), road_mat, coll, outline=0.0)
    _make_box("S2_Sidewalk", (0.0, 10.6, 0.05), (40.0, 3.2, 0.2), sidewalk_mat, coll, outline=0.015)

    # 4-story cream-orange apartment building at Y=12 facing -Y
    _make_box("S2_AptBody", (0.0, 16.0, 7.5), (26.0, 8.0, 15.0), apt_mat, coll, outline=0.04)
    # Dark interior cutout frame for open 3rd-floor window at (0, 11.8, 9.2) (1.6m x 1.8m)
    _make_box("S2_HeroWinInterior", (0.0, 11.95, 9.2), (1.6, 0.3, 1.8), dark_int_mat, coll, outline=0.0)
    _make_box("S2_HeroWinSill", (0.0, 11.65, 8.22), (1.9, 0.55, 0.16), trim_mat, coll, outline=0.02)
    _make_box("S2_HeroWinTop", (0.0, 11.75, 10.18), (1.9, 0.35, 0.16), trim_mat, coll, outline=0.02)
    _make_box("S2_HeroWinL", (-0.88, 11.75, 9.2), (0.16, 0.35, 1.95), trim_mat, coll, outline=0.02)
    _make_box("S2_HeroWinR", (0.88, 11.75, 9.2), (0.16, 0.35, 1.95), trim_mat, coll, outline=0.02)

    # Secondary windows for facade rhythm
    for wx in (-8.0, -4.2, 4.2, 8.0):
        for wz in (3.2, 6.2, 9.2, 12.2):
            _make_box(f"S2_Win_{wx}_{wz}", (wx, 11.95, wz), (1.5, 0.2, 1.7), dark_int_mat, coll, outline=0.015)

    # Camera + LookAt target (created early so floating level tracks it)
    target = bpy.data.objects.new("S2_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S2_CameraData")
    cam_obj = bpy.data.objects.new("S2_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    # Hero (900, 1.45m, #FFD426 yellow hoodie, red bracelet) leaning out windowsill facing -Y
    hero = create_character(
        name="S2_Hero",
        height=1.45,
        shirt_hex="#FFD426",
        pants_hex="#1F2937",
        hair_hex="#2D1E17",
        skin_hex="#FFFFFF",
        level_text="900",
        has_red_bracelet=True,
        location=(0.0, 11.6, 7.65),
        camera_obj=cam_obj,
    )
    hero["pivots"]["hip"].rotation_euler = (math.radians(-14.0), 0.0, 0.0)
    set_expression(hero, "awkward", 73)
    set_expression(hero, "panic", 155)

    # 500-agent crowd packing X=-16..16, Y=-4..10, Z=0 facing +Y
    build_crowd_instancer(
        name="S2_Crowd500",
        count=500,
        area_bounds=(-16.0, 16.0, -4.0, 10.0),
        mode="cheer",
        facing_deg=0.0,
        frame_start=73,
        frame_end=180,
        seed=202,
    )
    _build_human_pyramid(coll)
    _add_star_flashes(coll, cam_obj)

    # Cut 2A (F073-F120): low glide over crowd -> crane up to hero window
    cam_obj.location = (-6.0, -2.0, 2.8)
    cam_obj.keyframe_insert(data_path="location", frame=73)
    target.location = (0.0, 5.0, 1.8)
    target.keyframe_insert(data_path="location", frame=73)
    cam_data.lens = 28.0
    cam_data.keyframe_insert(data_path="lens", frame=73)

    cam_obj.location = (0.0, 3.5, 3.2)
    cam_obj.keyframe_insert(data_path="location", frame=96)
    target.location = (0.0, 9.0, 2.8)
    target.keyframe_insert(data_path="location", frame=96)

    cam_obj.location = (0.0, 6.2, 9.4)
    cam_obj.keyframe_insert(data_path="location", frame=120)
    target.location = (0.0, 11.6, 9.1)
    target.keyframe_insert(data_path="location", frame=120)
    cam_data.lens = 28.0
    cam_data.keyframe_insert(data_path="lens", frame=120)

    # Cut 2B (F121-F180): Hard CONSTANT jump behind hero's right shoulder looking steeply down
    cam_obj.location = (0.85, 13.1, 10.1)
    cam_obj.keyframe_insert(data_path="location", frame=121)
    target.location = (0.0, 4.0, 0.5)
    target.keyframe_insert(data_path="location", frame=121)
    cam_data.lens = 26.0
    cam_data.keyframe_insert(data_path="lens", frame=121)
    set_key_interp(cam_obj, 120, interp="CONSTANT", data_path="location")
    set_key_interp(target, 120, interp="CONSTANT", data_path="location")
    set_key_interp(cam_data, 120, interp="CONSTANT", data_path="lens")

    # Subtle push-in 0.4m (F150-F172)
    cam_obj.location = (0.85, 13.1, 10.1)
    cam_obj.keyframe_insert(data_path="location", frame=150)
    cam_obj.location = (0.85, 12.7, 9.95)
    cam_obj.keyframe_insert(data_path="location", frame=172)
    target.keyframe_insert(data_path="location", frame=172)

    # Whip-pan left (F173-F180, shutter=0.9)
    target.location = (-18.0, 4.0, 1.5)
    target.keyframe_insert(data_path="location", frame=180)
    set_key_interp(target, 172, interp="EXPO", easing="EASE_IN", data_path="location")

    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.4
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=73)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=172)
    scene.render.motion_blur_shutter = 0.9
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=173)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=180)

    return {"collection": coll, "camera": cam_obj, "target": target, "hero": hero}
