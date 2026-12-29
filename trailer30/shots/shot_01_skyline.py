"""Shot 01 (Look-Dev Pass B) — Huge coastal metropolis & illustrated corner billboards (F001-F072)."""

from __future__ import annotations

import math

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.asset_loader import discover_assets, import_model
from trailer30.core.city_and_crowd import build_metropolis_expansion
from trailer30.core.render_settings import enable_freestyle_ink
from trailer30.core.toon_materials import (
    add_outline,
    hex_to_rgba,
    make_billboard_material,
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
    outline: float = 0.035,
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


def _make_bold_text(
    name: str,
    body: str,
    location: tuple[float, float, float],
    scale: float,
    color_hex: str,
    coll: bpy.types.Collection,
    outline: float = 0.035,
) -> bpy.types.Object:
    f_data = bpy.data.curves.new(name=f"{name}_Curve", type="FONT")
    f_data.body = body
    f_data.align_x = "CENTER"
    f_data.align_y = "CENTER"
    f_data.extrude = 0.09
    f_data.bevel_depth = 0.018
    f_data.bevel_resolution = 3
    f_data.materials.append(make_emission_mat(f"{name}_Mat", color_hex, strength=1.65))

    obj = bpy.data.objects.new(name, f_data)
    coll.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    obj.scale = (scale, scale, scale)
    add_outline(obj, thickness=outline)
    return obj


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("MetropolisWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    if nt is not None:
        nodes = nt.nodes
        links = nt.links
        nodes.clear()

        out = nodes.new("ShaderNodeOutputWorld")
        out.location = (540, 0)
        bg = nodes.new("ShaderNodeBackground")
        bg.location = (300, 0)
        bg.inputs["Strength"].default_value = 0.95

        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.location = (40, 0)
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_rgba("#BAE6FD")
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

    sun_data = bpy.data.lights.new("S1_MetropolisSun", type="SUN")
    sun_data.energy = 3.4
    sun_data.color = hex_to_rgba("#FFF7E6")[:3]
    sun_data.angle = math.radians(1.2)
    sun_obj = bpy.data.objects.new("S1_MetropolisSun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(44.0), 0.0, math.radians(-38.0))


def _build_hero_corner_building(coll: bpy.types.Collection) -> None:
    """Hero corner building at (-7.5, 32.0, 0.0) with striped awnings and dual illustrated billboards."""
    bldg_mat = make_toon_mat("S1_HeroCornerMat", "#F4D3A1", "#C69D6B", threshold=0.40)
    trim_mat = make_toon_mat("S1_HeroTrimMat", "#1E293B", "#0B0B0F", threshold=0.45)
    awn_red = make_toon_mat("S1_AwningRed", "#EF4444", "#B91C1C", threshold=0.40)
    awn_wht = make_toon_mat("S1_AwningWhite", "#F8FAFC", "#CBD5E1", threshold=0.42)

    # Corner building (14m x 14m x 34m)
    _make_box("S1_HeroCornerBldg", (-7.5, 32.0, 17.0), (14.0, 14.0, 34.0), bldg_mat, coll, outline=0.045)
    _make_box("S1_HeroRoofCap", (-7.5, 32.0, 34.3), (14.6, 14.6, 0.6), trim_mat, coll, outline=0.03)

    # Striped shop awnings along street base facing -Y
    for i in range(6):
        ax = -13.0 + i * 2.2
        mat = awn_red if i % 2 == 0 else awn_wht
        awn = _make_box(f"S1_Awning_{i}", (ax, 24.3, 4.2), (2.15, 2.0, 0.28), mat, coll, outline=0.018)
        awn.rotation_euler = (math.radians(-18.0), 0.0, 0.0)

    # Upper billboard (Z=24.5, 12m x 6.5m): sunburst_900 + bold white 3D 900
    _make_box("S1_UpperBBFrame", (-7.5, 24.6, 24.5), (12.6, 0.6, 7.1), trim_mat, coll, outline=0.03)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-7.5, 24.25, 24.5), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_up = bpy.context.active_object
    bb_up.name = "S1_UpperBBScreen"
    bb_up.scale = (12.0, 6.5, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_up, coll)
    bb_up.data.materials.append(make_billboard_material("S1_BBSunburst900", kind="sunburst_900", size=512, strength=1.25))
    _make_bold_text("S1_UpperText900", "900", (-7.5, 24.16, 24.5), 4.1, "#FFFFFF", coll, outline=0.038)

    # Lower billboard (Z=15.0, 12m x 6.8m): scale_100_900 + red 100 (left) & white 900 (right)
    _make_box("S1_LowerBBFrame", (-7.5, 24.6, 15.0), (12.6, 0.6, 7.4), trim_mat, coll, outline=0.03)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-7.5, 24.25, 15.0), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_lo = bpy.context.active_object
    bb_lo.name = "S1_LowerBBScreen"
    bb_lo.scale = (12.0, 6.8, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_lo, coll)
    bb_lo.data.materials.append(make_billboard_material("S1_BBScale100900", kind="scale_100_900", size=512, strength=1.2))
    _make_bold_text("S1_LowerText100", "100", (-10.8, 24.16, 15.1), 1.85, "#EF4444", coll, outline=0.032)
    _make_bold_text("S1_LowerText900", "900", (-4.2, 24.16, 16.05), 1.95, "#FFFFFF", coll, outline=0.032)


def _build_city_tile_from_assets(assets_dir: str) -> tuple[bpy.types.Collection, list[str]]:
    """Build reusable hero street block collection populated with real assets-v1 models."""
    tile_coll = bpy.data.collections.new("S1_HeroCityTile")
    bpy.context.scene.collection.children.link(tile_coll)

    buckets = discover_assets(assets_dir) if assets_dir else {}
    sky_pool = buckets.get("skyscrapers") or []
    apt_pool = buckets.get("apartments") or []
    car_pool = buckets.get("cars") or []
    road_pool = buckets.get("roads") or []

    road_mat = make_toon_mat("S1_AvenueRoad", "#334155", "#1E293B", threshold=0.42)
    stripe_mat = make_emission_mat("S1_RoadStripe", "#F8FAFC", strength=1.0)
    walk_mat = make_toon_mat("S1_AvenueWalk", "#CBD5E1", "#94A3B8", threshold=0.44)

    # Wide central avenue X=+10..+24, Y=-10..140
    _make_box("S1_MainAvenue", (17.0, 65.0, -0.15), (14.5, 160.0, 0.3), road_mat, tile_coll, outline=0.0)
    _make_box("S1_SidewalkL", (7.2, 65.0, 0.06), (5.5, 160.0, 0.2), walk_mat, tile_coll, outline=0.015)
    _make_box("S1_SidewalkR", (26.8, 65.0, 0.06), (5.5, 160.0, 0.2), walk_mat, tile_coll, outline=0.015)
    for dy in range(-4, 136, 12):
        _make_box(f"S1_Dash_{dy}", (17.0, float(dy), 0.02), (0.32, 4.2, 0.02), stripe_mat, tile_coll, outline=0.0)

    # Optional imported road accent tiles
    if road_pool:
        for ri, ry in enumerate((12.0, 40.0, 68.0)):
            try:
                r_anc, _, _ = import_model(road_pool[ri % len(road_pool)], tile_coll, target_height=0.35, normalize_ground=True, center_xy=True)
                r_anc.location = (17.0, ry, -0.05)
            except Exception:
                pass

    # Import distinct apartments & skyscrapers along right side of avenue
    bldg_pool = apt_pool + sky_pool
    if bldg_pool:
        for idx, by in enumerate((18.0, 34.0, 50.0, 66.0, 82.0)):
            try:
                model_path = bldg_pool[idx % len(bldg_pool)]
                th = 24.0 + (idx % 3) * 10.0
                b_anc, _, _ = import_model(model_path, tile_coll, target_height=th, normalize_ground=True, center_xy=True)
                b_anc.location = (33.0, by, 0.0)
                b_anc.rotation_euler.z = math.radians(-90.0)
            except Exception as exc:
                print(f"[S1] Tile building skip: {exc}")
        for idx, by in enumerate((52.0, 72.0, 92.0)):
            try:
                model_path = (sky_pool or bldg_pool)[idx % len(sky_pool or bldg_pool)]
                b_anc, _, _ = import_model(model_path, tile_coll, target_height=34.0 + idx * 8.0, normalize_ground=True, center_xy=True)
                b_anc.location = (-8.5, by, 0.0)
            except Exception as exc:
                print(f"[S1] Left skyline skip: {exc}")
    else:
        b_colors = [("#4EA8DE", "#2F6C96"), ("#F4A261", "#B86D3B"), ("#90BE6D", "#5B8442"), ("#F9C74F", "#BC9126")]
        for idx, by in enumerate((18.0, 36.0, 54.0, 72.0)):
            lit, shd = b_colors[idx % len(b_colors)]
            h = 22.0 + (idx % 3) * 12.0
            _make_box(f"S1_FBRight_{idx}", (33.0, by, h * 0.5), (12.0, 12.0, h), make_toon_mat(f"S1_FBRM_{idx}", lit, shd), tile_coll, outline=0.04)

    # 12 cruising/parked cars from kenney_car_kit along avenue X=10..24
    car_colors = ["#FFD166", "#EF476F", "#06D6A0", "#38BDF8"]
    for ci in range(12):
        lane_x = 13.5 if ci % 2 == 0 else 20.5
        cy = 4.0 + ci * 10.5
        imported_car = False
        if car_pool:
            try:
                c_anc, _, _ = import_model(car_pool[ci % len(car_pool)], tile_coll, target_height=1.65, normalize_ground=True, center_xy=True)
                c_anc.location = (lane_x, cy, 0.0)
                if ci % 2 == 1:
                    c_anc.rotation_euler.z = math.pi
                imported_car = True
            except Exception:
                pass
        if not imported_car:
            _make_box(
                f"S1_FBCar_{ci}",
                (lane_x, cy, 0.65),
                (1.9, 3.8, 1.3),
                make_toon_mat(f"S1_FBCM_{ci}", car_colors[ci % len(car_colors)], "#1E293B"),
                tile_coll,
                outline=0.025,
            )

    return tile_coll, sky_pool


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 01 (F001-F072, hero_frame=54): Huge metropolis & corner billboards."""
    coll = bpy.data.collections.new("Shot01_Skyline")
    scene.collection.children.link(coll)
    enable_freestyle_ink(scene, thickness=1.3, crease_angle_deg=135.0)
    _setup_world_and_sun(scene, coll)
    _build_hero_corner_building(coll)

    tile_coll, sky_pool = _build_city_tile_from_assets(str(shot_cfg.get("assets_dir") or ""))
    build_metropolis_expansion(
        tile_coll,
        grid_radius=3,
        tile_size=48.0,
        skyscraper_pool=sky_pool or None,
        seed=77,
    )

    # Camera + LookAt target (hero_frame=54 matches elevated 3/4 metropolis composition)
    target = bpy.data.objects.new("S1_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S1_CameraData")
    cam_obj = bpy.data.objects.new("S1_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    cam_obj.location = (12.0, -24.0, 52.0)
    cam_obj.keyframe_insert(data_path="location", frame=1)
    target.location = (-2.0, 34.0, 18.0)
    target.keyframe_insert(data_path="location", frame=1)
    cam_data.lens = 24.0
    cam_data.keyframe_insert(data_path="lens", frame=1)

    cam_obj.location = (8.0, 2.0, 22.0)
    cam_obj.keyframe_insert(data_path="location", frame=48)
    cam_obj.keyframe_insert(data_path="location", frame=54)
    cam_obj.keyframe_insert(data_path="location", frame=72)
    target.location = (-2.0, 34.0, 17.5)
    target.keyframe_insert(data_path="location", frame=48)
    target.keyframe_insert(data_path="location", frame=54)
    target.keyframe_insert(data_path="location", frame=64)
    cam_data.lens = 28.0
    cam_data.keyframe_insert(data_path="lens", frame=48)
    cam_data.keyframe_insert(data_path="lens", frame=54)
    cam_data.keyframe_insert(data_path="lens", frame=72)

    # Whip-pan out at end
    target.location = (22.0, 34.0, 2.0)
    target.keyframe_insert(data_path="location", frame=72)
    set_key_interp(target, 64, interp="EXPO", easing="EASE_IN", data_path="location")

    return {"collection": coll, "camera": cam_obj, "target": target}
