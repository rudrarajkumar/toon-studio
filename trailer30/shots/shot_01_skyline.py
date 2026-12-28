"""Shot 01 — Skyline dive into giant LED billboard MAX: 100 -> 900 shatter (F001-F072)."""

from __future__ import annotations

import math

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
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
    outline: float = 0.04,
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


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("SkylineWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    if nt is not None:
        nodes = nt.nodes
        links = nt.links
        nodes.clear()

        out = nodes.new("ShaderNodeOutputWorld")
        out.location = (520, 0)
        bg = nodes.new("ShaderNodeBackground")
        bg.location = (300, 0)
        bg.inputs["Strength"].default_value = 1.0

        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.location = (40, 0)
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_rgba("#56CCF2")
        ramp.color_ramp.elements[1].position = 0.65
        ramp.color_ramp.elements[1].color = hex_to_rgba("#2F80ED")

        sep = nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-180, 0)
        tex_coord = nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-380, 0)

        links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
        links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bg.inputs["Color"])
        links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_data = bpy.data.lights.new("SkylineSun", type="SUN")
    sun_data.energy = 3.2
    sun_data.color = hex_to_rgba("#FFF6E0")[:3]
    sun_data.angle = math.radians(1.5)
    sun_obj = bpy.data.objects.new("SkylineSun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(48.0), 0.0, math.radians(-35.0))


def _make_font(
    name: str,
    body: str,
    location: tuple[float, float, float],
    scale: float,
    color_hex: str,
    coll: bpy.types.Collection,
    strength: float = 1.6,
    outline: float = 0.015,
) -> bpy.types.Object:
    font_data = bpy.data.curves.new(name=f"{name}_Curve", type="FONT")
    font_data.body = body
    font_data.align_x = "CENTER"
    font_data.align_y = "CENTER"
    font_data.extrude = 0.08
    font_data.bevel_depth = 0.012
    obj = bpy.data.objects.new(name, font_data)
    coll.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    obj.scale = (scale, scale, scale)
    font_data.materials.append(make_emission_mat(f"{name}_Emit", color_hex, strength=strength))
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


def _build_car(name: str, body_hex: str, x: float, y_start: float, y_end: float, coll: bpy.types.Collection) -> None:
    body_mat = make_toon_mat(f"{name}_Body", body_hex, "#1D3557", threshold=0.40)
    glass_mat = make_toon_mat(f"{name}_Glass", "#A8DADC", "#457B9D", threshold=0.45)

    root = bpy.data.objects.new(f"{name}_Root", None)
    coll.objects.link(root)
    root.location = (x, y_start, 0.45)

    chassis = _make_box(f"{name}_Chassis", (0.0, 0.0, 0.0), (1.8, 3.6, 0.7), body_mat, coll, outline=0.025)
    chassis.parent = root
    cabin = _make_box(f"{name}_Cabin", (0.0, -0.15, 0.55), (1.5, 1.9, 0.55), glass_mat, coll, outline=0.02)
    cabin.parent = root

    root.location = (x, y_start, 0.45)
    root.keyframe_insert(data_path="location", frame=1)
    root.location = (x, y_end, 0.45)
    root.keyframe_insert(data_path="location", frame=72)
    set_key_interp(root, 1, interp="LINEAR", data_path="location")


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 01 (F001-F072): bright city canyon dive and MAX:100 -> 900 shatter."""
    coll = bpy.data.collections.new("Shot01_Skyline")
    scene.collection.children.link(coll)
    _setup_world_and_sun(scene, coll)

    road_mat = make_toon_mat("S1_Road", "#2E3440", "#1B1F27", threshold=0.42)
    walk_mat = make_toon_mat("S1_Sidewalk", "#CBD5E1", "#94A3B8", threshold=0.44)
    win_mat = make_toon_mat("S1_Window", "#1D3557", "#0F1E33", threshold=0.50)
    frame_mat = make_toon_mat("S1_BillboardFrame", "#1F2937", "#0B0B0F", threshold=0.45)
    screen_mat = make_toon_mat("S1_BillboardScreen", "#111827", "#06090F", threshold=0.50)
    accent_red = make_emission_mat("S1_AccentRed", "#EF4444", strength=2.2)
    gold_mat = make_emission_mat("S1_ShockGold", "#FFE066", strength=3.0)

    bldg_hexes = ["#F4A261", "#4EA8DE", "#E76F51", "#F9C74F", "#90BE6D"]
    shadow_hexes = ["#B86D3B", "#2F6C96", "#A4442C", "#BC9126", "#5B8442"]
    bldg_mats = [
        make_toon_mat(f"S1_BldgMat_{i}", lit, shd, threshold=0.40)
        for i, (lit, shd) in enumerate(zip(bldg_hexes, shadow_hexes))
    ]

    # Canyon floor & sidewalks along Y=0..120
    _make_box("S1_Road", (0.0, 60.0, -0.2), (16.0, 140.0, 0.4), road_mat, coll, outline=0.0)
    _make_box("S1_Sidewalk_L", (-10.0, 60.0, 0.05), (4.5, 140.0, 0.2), walk_mat, coll, outline=0.015)
    _make_box("S1_Sidewalk_R", (10.0, 60.0, 0.05), (4.5, 140.0, 0.2), walk_mat, coll, outline=0.015)

    # 16 modular cel-shaded buildings (6m x 6m, heights 18m-42m)
    heights_left = [22.0, 30.0, 18.0, 38.0, 26.0, 42.0, 24.0, 34.0]
    heights_right = [26.0, 20.0, 36.0, 28.0, 40.0, 22.0, 32.0, 19.0]
    for i in range(8):
        y = 8.0 + i * 14.0
        for side, sx, h in (("L", -1.0, heights_left[i]), ("R", 1.0, heights_right[i])):
            bx = sx * 12.2
            mat = bldg_mats[(i + (0 if side == "L" else 2)) % len(bldg_mats)]
            _make_box(f"S1_Bldg_{side}_{i}", (bx, y, h * 0.5), (6.0, 6.0, h), mat, coll, outline=0.04)

            face_x = bx - sx * 3.04
            for fl in range(1, max(3, int(h // 4.5))):
                wz = fl * 4.2
                for wy_off in (-1.6, 0.0, 1.6):
                    _make_box(
                        f"S1_Win_{side}_{i}_{fl}_{wy_off}",
                        (face_x, y + wy_off, wz),
                        (0.14, 1.05, 1.9),
                        win_mat,
                        coll,
                        outline=0.0,
                    )

    # Two cruising stylized cars along Z=0
    _build_car("S1_Taxi", "#FFD166", -3.2, 6.0, 66.0, coll)
    _build_car("S1_Hatch", "#EF476F", 3.2, 58.0, 10.0, coll)

    # Giant hero LED billboard (12m x 6.5m) at (0, 48, 22) facing -Y
    _make_box("S1_BillboardFrame", (0.0, 48.0, 22.0), (12.8, 1.2, 7.3), frame_mat, coll, outline=0.04)
    _make_box("S1_BillboardScreen", (0.0, 47.35, 22.0), (12.0, 0.2, 6.5), screen_mat, coll, outline=0.0)
    # Support pillars
    _make_box("S1_Pillar_L", (-4.8, 48.0, 9.5), (0.8, 0.8, 19.0), frame_mat, coll, outline=0.03)
    _make_box("S1_Pillar_R", (4.8, 48.0, 9.5), (0.8, 0.8, 19.0), frame_mat, coll, outline=0.03)

    # MAX: 100 text + red lock accent
    txt_max = _make_font("S1_TextMax100", "MAX: 100", (0.0, 46.9, 22.1), 2.1, "#FFFFFF", coll, strength=2.2)
    lock_bar = _make_box("S1_RedAccentLock", (0.0, 46.95, 20.0), (8.6, 0.12, 0.35), accent_red, coll, outline=0.0)

    # Red crack bars flashing across "100" on F044-F048
    cracks = []
    crack_specs = [
        ((1.8, 46.75, 22.2), (3.4, 0.1, 0.22), 28.0),
        ((2.2, 46.75, 21.8), (2.8, 0.1, 0.20), -35.0),
        ((1.4, 46.75, 22.6), (2.4, 0.1, 0.18), 62.0),
    ]
    for ci, (loc, scl, deg) in enumerate(crack_specs):
        crack = _make_box(f"S1_Crack_{ci}", loc, scl, accent_red, coll, outline=0.0)
        crack.rotation_euler = (0.0, math.radians(deg), 0.0)
        _set_vis_key(crack, False, 1)
        _set_vis_key(crack, False, 43)
        _set_vis_key(crack, True, 44)
        _set_vis_key(crack, False, 49)
        cracks.append(crack)

    # Glowing gold 900 pop at F049
    txt_900 = _make_font("S1_Text900", "900", (0.0, 46.85, 22.1), 3.4, "#FFE066", coll, strength=3.2)
    _set_vis_key(txt_max, True, 1)
    _set_vis_key(txt_max, False, 49)
    _set_vis_key(lock_bar, True, 1)
    _set_vis_key(lock_bar, False, 49)
    _set_vis_key(txt_900, False, 1)
    _set_vis_key(txt_900, True, 49)

    txt_900.scale = (0.4, 0.4, 0.4)
    txt_900.keyframe_insert(data_path="scale", frame=49)
    txt_900.scale = (4.25, 4.25, 4.25)
    txt_900.keyframe_insert(data_path="scale", frame=53)
    txt_900.scale = (3.4, 3.4, 3.4)
    txt_900.keyframe_insert(data_path="scale", frame=56)
    set_key_interp(txt_900, 49, interp="BACK", easing="EASE_OUT", data_path="scale")
    set_key_interp(txt_900, 53, interp="BEZIER", easing="AUTO", data_path="scale")

    # Expanding golden torus shockwave ring at (0, 46.5, 22)
    bpy.ops.mesh.primitive_torus_add(
        major_radius=1.0,
        minor_radius=0.14,
        major_segments=36,
        minor_segments=12,
        location=(0.0, 46.5, 22.0),
        rotation=(math.radians(90.0), 0.0, 0.0),
    )
    ring = bpy.context.active_object
    ring.name = "S1_ShockwaveRing"
    _link(ring, coll)
    ring.data.materials.clear()
    ring.data.materials.append(gold_mat)
    _set_vis_key(ring, False, 1)
    _set_vis_key(ring, True, 49)
    _set_vis_key(ring, False, 63)

    ring.scale = (1.0, 1.0, 1.0)
    ring.keyframe_insert(data_path="scale", frame=49)
    ring.scale = (18.0, 18.0, 18.0)
    ring.keyframe_insert(data_path="scale", frame=62)
    set_key_interp(ring, 49, interp="BEZIER", easing="EASE_OUT", data_path="scale")

    # Camera + LookAt target
    target = bpy.data.objects.new("S1_CamTarget", None)
    coll.objects.link(target)
    target.location = (0.0, 48.0, 22.0)
    target.keyframe_insert(data_path="location", frame=1)
    target.keyframe_insert(data_path="location", frame=64)
    target.location = (25.0, 48.0, 2.0)
    target.keyframe_insert(data_path="location", frame=72)
    set_key_interp(target, 64, interp="EXPO", easing="EASE_IN", data_path="location")

    cam_data = bpy.data.cameras.new("S1_CameraData")
    cam_obj = bpy.data.objects.new("S1_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    # F001-F032 plunge
    cam_obj.location = (0.0, -18.0, 62.0)
    cam_obj.keyframe_insert(data_path="location", frame=1)
    cam_data.lens = 24.0
    cam_data.keyframe_insert(data_path="lens", frame=1)

    cam_obj.location = (0.0, 14.0, 24.0)
    cam_obj.keyframe_insert(data_path="location", frame=32)
    cam_data.lens = 24.0
    cam_data.keyframe_insert(data_path="lens", frame=32)

    # F033-F048 ease to close billboard framing
    cam_obj.location = (0.0, 26.0, 22.0)
    cam_obj.keyframe_insert(data_path="location", frame=48)
    cam_data.lens = 35.0
    cam_data.keyframe_insert(data_path="lens", frame=48)

    # F049-F051 micro-shake (+/-0.15m)
    cam_obj.location = (-0.15, 26.0, 22.15)
    cam_obj.keyframe_insert(data_path="location", frame=49)
    cam_obj.location = (0.15, 26.0, 21.85)
    cam_obj.keyframe_insert(data_path="location", frame=50)
    cam_obj.location = (0.0, 26.0, 22.0)
    cam_obj.keyframe_insert(data_path="location", frame=51)
    cam_obj.keyframe_insert(data_path="location", frame=72)

    # Motion blur shutter ramp (0.6 -> 0.9 at F065-F072)
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.6
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=1)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=64)
    scene.render.motion_blur_shutter = 0.9
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=65)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=72)

    return {"collection": coll, "camera": cam_obj, "target": target}
