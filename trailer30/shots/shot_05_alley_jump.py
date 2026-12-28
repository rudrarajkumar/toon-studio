"""Shot 05 — Sunlit brick alley parkour leap & 500-head snap-turn (F565-F648)."""

from __future__ import annotations

import math

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.character_rig import create_character, set_expression
from trailer30.core.city_and_crowd import build_crowd_instancer, snap_turn_all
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


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("AlleyWorld")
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
        ramp.color_ramp.elements[0].color = hex_to_rgba("#7DD3FC")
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

    # Bright diagonal outdoor sun casting crisp shadow across alley floor
    sun_data = bpy.data.lights.new("S5_AlleySun", type="SUN")
    sun_data.energy = 3.6
    sun_data.color = hex_to_rgba("#FFF5D6")[:3]
    sun_data.angle = math.radians(1.2)
    sun_obj = bpy.data.objects.new("S5_AlleySun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(42.0), math.radians(18.0), math.radians(-38.0))


def _build_alley_environment(coll: bpy.types.Collection) -> None:
    brick_mat = make_toon_mat("S5_BrickWall", "#BC6C25", "#8C4A18", threshold=0.42)
    floor_mat = make_toon_mat("S5_AlleyFloor", "#64748B", "#334155", threshold=0.44)
    trim_mat = make_toon_mat("S5_IronTrim", "#1F2937", "#0F172A", threshold=0.45)
    apt_mat = make_toon_mat("S5_RearApt", "#F6BD60", "#C98D32", threshold=0.42)
    win_dark_mat = make_toon_mat("S5_WinDark", "#1B1E28", "#0B0D12", threshold=0.50)
    dumpster_mat = make_toon_mat("S5_Dumpster", "#2A9D8F", "#1B6B62", threshold=0.42)
    can_mat = make_toon_mat("S5_TrashCan", "#94A3B8", "#475569", threshold=0.44)

    # Alley floor (width 7m, X=-3.5..3.5, Y=-5..45)
    _make_box("S5_Floor", (0.0, 20.0, -0.15), (9.0, 56.0, 0.3), floor_mat, coll, outline=0.0)

    # Terracotta brick side walls
    _make_box("S5_Wall_L", (-3.85, 20.0, 6.5), (0.7, 56.0, 13.0), brick_mat, coll, outline=0.03)
    _make_box("S5_Wall_R", (3.85, 20.0, 6.5), (0.7, 56.0, 13.0), brick_mat, coll, outline=0.03)

    # Side trim / fire-escape bars
    for fy in (4.0, 10.0, 16.0, 22.0):
        for fz in (4.8, 8.2):
            _make_box(f"S5_Escape_L_{fy}_{fz}", (-3.25, fy, fz), (0.55, 2.8, 0.12), trim_mat, coll, outline=0.015)
            _make_box(f"S5_EscapeRail_L_{fy}_{fz}", (-3.0, fy, fz + 0.55), (0.08, 2.8, 0.9), trim_mat, coll, outline=0.01)

    # Rear apartment facade at Y=-2.0 with open 2nd-floor window at (0, -2.0, 5.2)
    _make_box("S5_RearApt_L", (-2.6, -2.5, 6.0), (3.4, 1.0, 12.0), apt_mat, coll, outline=0.035)
    _make_box("S5_RearApt_R", (2.6, -2.5, 6.0), (3.4, 1.0, 12.0), apt_mat, coll, outline=0.035)
    _make_box("S5_RearApt_Bot", (0.0, -2.5, 2.1), (1.8, 1.0, 4.2), apt_mat, coll, outline=0.03)
    _make_box("S5_RearApt_Top", (0.0, -2.5, 9.1), (1.8, 1.0, 5.8), apt_mat, coll, outline=0.03)
    _make_box("S5_WinDarkRoom", (0.0, -3.2, 5.2), (1.9, 0.2, 2.1), win_dark_mat, coll, outline=0.0)
    _make_box("S5_WinSill", (0.0, -1.9, 4.18), (2.0, 0.38, 0.16), trim_mat, coll, outline=0.018)

    # Green dumpster at (-2.6, 1.5, 0)
    _make_box("S5_DumpsterBody", (-2.6, 1.5, 0.65), (1.45, 2.1, 1.3), dumpster_mat, coll, outline=0.025)
    _make_box("S5_DumpsterLid", (-2.6, 1.5, 1.35), (1.52, 2.18, 0.14), trim_mat, coll, outline=0.018)

    # Trash cans along alley edge
    for idx, (tx, ty) in enumerate(((2.9, 2.8), (2.9, 3.8), (-2.85, 4.8))):
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.34, depth=0.92, location=(tx, ty, 0.46))
        can = bpy.context.active_object
        can.name = f"S5_TrashCan_{idx}"
        _link(can, coll)
        can.data.materials.clear()
        can.data.materials.append(can_mat)
        add_outline(can, thickness=0.018)


def _build_landing_dust_puffs(coll: bpy.types.Collection) -> None:
    """White cartoon dust-puff ring (8 low-poly icospheres expanding radius 0.3->1.8m at F598)."""
    dust_mat = make_toon_mat("S5_DustWhite", "#FFFFFF", "#CBD5E1", threshold=0.38)
    for i in range(8):
        ang = (i / 8.0) * math.tau
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.28, location=(0.0, 2.2, 0.18))
        puff = bpy.context.active_object
        puff.name = f"S5_DustPuff_{i}"
        _link(puff, coll)
        puff.data.materials.clear()
        puff.data.materials.append(dust_mat)
        add_outline(puff, thickness=0.014)

        _set_vis_key(puff, False, 565)
        _set_vis_key(puff, True, 598)
        _set_vis_key(puff, False, 605)

        puff.location = (math.cos(ang) * 0.3, 2.2 + math.sin(ang) * 0.3, 0.18)
        puff.scale = (0.5, 0.5, 0.5)
        puff.keyframe_insert(data_path="location", frame=598)
        puff.keyframe_insert(data_path="scale", frame=598)

        puff.location = (math.cos(ang) * 1.8, 2.2 + math.sin(ang) * 1.8, 0.42)
        puff.scale = (0.01, 0.01, 0.01)
        puff.keyframe_insert(data_path="location", frame=604)
        puff.keyframe_insert(data_path="scale", frame=604)
        set_key_interp(puff, 598, interp="BEZIER", easing="EASE_OUT", data_path="location")
        set_key_interp(puff, 598, interp="BEZIER", easing="EASE_IN", data_path="scale")


def _build_exclamation_marks(coll: bpy.types.Collection, camera_obj: bpy.types.Object) -> None:
    """12 red 3D exclamation marks (!) above front 12 fans (Y=14..18), hidden until F626."""
    em_mat = make_emission_mat("S5_ExclaimRed", "#E63946", strength=2.6)
    positions = [
        (-2.4, 14.2), (-1.4, 14.8), (-0.4, 14.3), (0.6, 14.7), (1.6, 14.4), (2.5, 14.9),
        (-2.1, 16.5), (-1.1, 16.2), (0.1, 16.8), (1.2, 16.3), (2.2, 16.9), (0.0, 17.8),
    ]
    for i, (px, py) in enumerate(positions):
        f_data = bpy.data.curves.new(f"S5_ExclaimCurve_{i}", type="FONT")
        f_data.body = "!"
        f_data.align_x = "CENTER"
        f_data.align_y = "CENTER"
        f_data.extrude = 0.08
        f_data.bevel_depth = 0.012
        f_data.materials.append(em_mat)

        obj = bpy.data.objects.new(f"S5_Exclaim_{i:02d}", f_data)
        coll.objects.link(obj)
        obj.location = (px, py, 2.35)
        add_outline(obj, thickness=0.014)

        constraint = obj.constraints.new(type="TRACK_TO")
        constraint.target = camera_obj
        constraint.track_axis = "TRACK_Z"
        constraint.up_axis = "UP_Y"

        _set_vis_key(obj, False, 565)
        _set_vis_key(obj, True, 626)

        obj.scale = (0.0, 0.0, 0.0)
        obj.keyframe_insert(data_path="scale", frame=625)
        obj.scale = (1.3, 1.3, 1.3)
        obj.keyframe_insert(data_path="scale", frame=629)
        obj.scale = (1.0, 1.0, 1.0)
        obj.keyframe_insert(data_path="scale", frame=632)
        set_key_interp(obj, 626, interp="BACK", easing="EASE_OUT", data_path="scale")


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 05 (F565-F648): slow-mo alley parkour jump & 500-head snap-turn."""
    coll = bpy.data.collections.new("Shot05_AlleyJump")
    scene.collection.children.link(coll)
    _setup_world_and_sun(scene, coll)
    _build_alley_environment(coll)
    _build_landing_dust_puffs(coll)

    # Camera + target
    target = bpy.data.objects.new("S5_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S5_CameraData")
    cam_obj = bpy.data.objects.new("S5_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    # Hero (900, yellow hoodie, red bracelet) facing +Y (rotation_z = pi because rig faces -Y)
    hero = create_character(
        name="S5_Hero",
        height=1.45,
        shirt_hex="#FFD426",
        pants_hex="#1E293B",
        hair_hex="#2D1E17",
        skin_hex="#FFFFFF",
        level_text="900",
        has_red_bracelet=True,
        location=(0.0, -2.0, 5.2),
        camera_obj=cam_obj,
    )
    hero["root"].rotation_euler = (0.0, 0.0, math.pi)
    set_expression(hero, "confident", 565)

    # Hero parkour leap trajectory
    root = hero["root"]
    hip = hero["pivots"]["hip"]
    root.location = (0.0, -2.0, 5.2)
    root.keyframe_insert(data_path="location", frame=565)
    hip.rotation_euler = (math.radians(-42.0), 0.0, 0.0)
    hip.keyframe_insert(data_path="rotation_euler", frame=565)

    root.location = (0.0, 0.2, 4.8)
    root.keyframe_insert(data_path="location", frame=574)
    hip.rotation_euler = (math.radians(-55.0), 0.0, 0.0)
    hip.keyframe_insert(data_path="rotation_euler", frame=574)

    # F575-F592 slow-mo hang
    root.location = (0.0, 1.6, 3.6)
    root.keyframe_insert(data_path="location", frame=592)
    hip.rotation_euler = (math.radians(18.0), 0.0, 0.0)
    hip.keyframe_insert(data_path="rotation_euler", frame=592)

    # F593-F598 fast snap landing crouch -> upright at F605
    root.location = (0.0, 2.2, 0.0)
    root.keyframe_insert(data_path="location", frame=598)
    hip.location = (0.0, 0.0, 0.36)
    hip.rotation_euler = (math.radians(28.0), 0.0, 0.0)
    hip.keyframe_insert(data_path="location", frame=598)
    hip.keyframe_insert(data_path="rotation_euler", frame=598)

    hip.location = (0.0, 0.0, 0.58)
    hip.rotation_euler = (0.0, 0.0, 0.0)
    hip.keyframe_insert(data_path="location", frame=605)
    hip.keyframe_insert(data_path="rotation_euler", frame=605)
    set_key_interp(hip, 604, interp="CONSTANT", data_path="location")
    set_key_interp(hip, 604, interp="CONSTANT", data_path="rotation_euler")

    # 500-agent crowd facing AWAY (+Y -> facing_deg=180) then snapping 180 deg at F621-F625
    crowd = build_crowd_instancer(
        name="S5_Crowd500",
        count=500,
        area_bounds=(-3.0, 3.0, 14.0, 38.0),
        mode="cheer",
        facing_deg=180.0,
        frame_start=565,
        frame_end=648,
        seed=505,
    )
    snap_turn_all(crowd, start_frame=621, end_frame=625, delta_deg=180.0)
    for agent in crowd["agents"]:
        set_key_interp(agent, 621, interp="LINEAR", data_path="rotation_euler")

    _build_exclamation_marks(coll, cam_obj)

    # --- Camera Cuts ---
    # Cut 5A (F565-F604): Low-angle exterior leap + 25 deg slow-mo orbit + landing shake
    cam_obj.location = (2.8, 2.2, 1.2)
    cam_obj.keyframe_insert(data_path="location", frame=565)
    target.location = (0.0, -0.5, 4.9)
    target.keyframe_insert(data_path="location", frame=565)
    cam_data.lens = 28.0
    cam_data.keyframe_insert(data_path="lens", frame=565)

    cam_obj.location = (2.6, 2.6, 1.3)
    cam_obj.keyframe_insert(data_path="location", frame=574)
    target.location = (0.0, 0.2, 4.7)
    target.keyframe_insert(data_path="location", frame=574)

    # Orbit 25 deg right-to-left beneath Hero during slow-mo
    cam_obj.location = (-1.8, 3.0, 1.35)
    cam_obj.keyframe_insert(data_path="location", frame=592)
    target.location = (0.0, 1.6, 3.5)
    target.keyframe_insert(data_path="location", frame=592)

    cam_obj.location = (-1.8, 3.0, 1.35)
    cam_obj.keyframe_insert(data_path="location", frame=597)
    target.location = (0.0, 2.2, 0.85)
    target.keyframe_insert(data_path="location", frame=598)

    # 3-frame vertical camera shake on landing (F598-F600, +/-0.12m)
    for idx, dz in enumerate((0.12, -0.12, 0.08)):
        cam_obj.location = (-1.8, 3.0, 1.35 + dz)
        cam_obj.keyframe_insert(data_path="location", frame=598 + idx)
    cam_obj.location = (-1.8, 3.0, 1.35)
    cam_obj.keyframe_insert(data_path="location", frame=604)
    cam_data.keyframe_insert(data_path="lens", frame=604)
    target.keyframe_insert(data_path="location", frame=604)

    # Cut 5B (F605-F648): CONSTANT hard cut behind Hero -> 500-head snap-turn -> dolly-zoom punch
    cam_obj.location = (0.0, -1.5, 1.5)
    cam_obj.keyframe_insert(data_path="location", frame=605)
    target.location = (0.0, 18.0, 1.6)
    target.keyframe_insert(data_path="location", frame=605)
    cam_data.lens = 32.0
    cam_data.keyframe_insert(data_path="lens", frame=605)
    set_key_interp(cam_obj, 604, interp="CONSTANT", data_path="location")
    set_key_interp(target, 604, interp="CONSTANT", data_path="location")
    set_key_interp(cam_data, 604, interp="CONSTANT", data_path="lens")

    cam_obj.keyframe_insert(data_path="location", frame=625)
    cam_data.keyframe_insert(data_path="lens", frame=625)

    # Rapid dolly-zoom punch (F626-F648)
    cam_obj.location = (0.0, 0.4, 1.5)
    cam_obj.keyframe_insert(data_path="location", frame=648)
    cam_data.lens = 45.0
    cam_data.keyframe_insert(data_path="lens", frame=648)
    target.keyframe_insert(data_path="location", frame=648)
    set_key_interp(cam_obj, 625, interp="BEZIER", easing="EASE_OUT", data_path="location")
    set_key_interp(cam_data, 625, interp="BEZIER", easing="EASE_OUT", data_path="lens")

    # Motion blur shutter ramp
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.45
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=565)
    scene.render.motion_blur_shutter = 0.25
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=575)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=592)
    scene.render.motion_blur_shutter = 0.55
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=593)
    scene.render.keyframe_insert(data_path="motion_blur_shutter", frame=648)

    return {"collection": coll, "camera": cam_obj, "target": target, "hero": hero, "crowd": crowd}
