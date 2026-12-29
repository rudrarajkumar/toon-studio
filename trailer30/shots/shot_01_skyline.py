"""Shot 01 (Look-Dev Pass C) — Sunlit coastal metropolis avenue & dual corner billboards (F001-F072)."""

from __future__ import annotations

import math
import random

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.asset_loader import discover_assets, duplicate_anchor_hierarchy, import_model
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


def _make_bold_text(
    name: str,
    body: str,
    location: tuple[float, float, float],
    scale: float,
    color_hex: str,
    coll: bpy.types.Collection,
    rot_z_deg: float = 0.0,
    outline: float = 0.032,
) -> bpy.types.Object:
    f_data = bpy.data.curves.new(name=f"{name}_Curve", type="FONT")
    f_data.body = body
    f_data.align_x = "CENTER"
    f_data.align_y = "CENTER"
    f_data.extrude = 0.08
    f_data.bevel_depth = 0.015
    f_data.bevel_resolution = 3
    f_data.materials.append(make_emission_mat(f"{name}_Mat", color_hex, strength=1.45))

    obj = bpy.data.objects.new(name, f_data)
    coll.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (math.radians(90.0), 0.0, math.radians(rot_z_deg))
    obj.scale = (scale, scale, scale)
    add_outline(obj, thickness=outline)
    return obj


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("CoastalSkyWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    if nt is not None:
        nodes, links = nt.nodes, nt.links
        nodes.clear()

        out = nodes.new("ShaderNodeOutputWorld")
        out.location = (540, 0)
        bg = nodes.new("ShaderNodeBackground")
        bg.location = (300, 0)
        bg.inputs["Strength"].default_value = 0.72

        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.location = (40, 0)
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_rgba("#D8F1FF")
        ramp.color_ramp.elements[1].position = 0.55
        ramp.color_ramp.elements[1].color = hex_to_rgba("#4CA5F5")

        sep = nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-180, 0)
        tex_coord = nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-380, 0)

        links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
        links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bg.inputs["Color"])
        links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_data = bpy.data.lights.new("S1_Sun", type="SUN")
    sun_data.energy = 4.2
    sun_data.color = hex_to_rgba("#FFF5E0")[:3]
    sun_data.angle = math.radians(0.8)
    sun_obj = bpy.data.objects.new("S1_Sun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(42.0), math.radians(8.0), math.radians(-40.0))


def _make_puffy_tree(name: str, loc: tuple[float, float, float], coll: bpy.types.Collection, trunk_mat, leaf_mat) -> None:
    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.22, depth=2.1, location=(loc[0], loc[1], 1.05))
    tr = bpy.context.active_object
    tr.name = f"{name}_Trunk"
    _link(tr, coll)
    tr.data.materials.append(trunk_mat)
    add_outline(tr, thickness=0.018)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=10, radius=1.45, location=(loc[0], loc[1], 3.0))
    lf = bpy.context.active_object
    lf.name = f"{name}_Crown"
    lf.scale = (1.05, 1.05, 0.88)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(lf, coll)
    lf.data.materials.append(leaf_mat)
    add_outline(lf, thickness=0.026)


def _build_hero_billboard_tower(coll: bpy.types.Collection) -> None:
    """Hero left & right corner towers cleanly set back at X=±17.5 (leaving full 4.5m tree-lined sidewalks)."""
    bldg_mat = make_toon_mat("S1_HeroTowerMat", "#F3D5B5", "#C49E7B", threshold=0.36)
    glass_mat = make_toon_mat("S1_HeroGlassMat", "#60A5FA", "#2563EB", threshold=0.40)
    trim_mat = make_toon_mat("S1_HeroTrimMat", "#1E293B", "#0F172A", threshold=0.42)
    awn_red = make_toon_mat("S1_AwningRed", "#EF4444", "#B91C1C", threshold=0.38)
    awn_wht = make_toon_mat("S1_AwningWhite", "#F8FAFC", "#CBD5E1", threshold=0.40)

    # Left corner building (13m x 13m x 32m, X=-24..-11, Y=27.5..40.5)
    _make_box("S1_HeroCornerBldg", (-17.5, 34.0, 16.0), (13.0, 13.0, 32.0), bldg_mat, coll, outline=0.045)
    _make_box("S1_HeroRoofCap", (-17.5, 34.0, 32.35), (13.6, 13.6, 0.7), trim_mat, coll, outline=0.03)
    for wz in (9.0, 15.0, 21.0, 27.0):
        _make_box(f"S1_HeroWinBand_{wz}", (-10.95, 34.0, wz), (0.2, 10.0, 2.2), glass_mat, coll, outline=0.015)

    for i in range(6):
        ax = -22.8 + i * 2.1
        mat = awn_red if i % 2 == 0 else awn_wht
        awn = _make_box(f"S1_Awning_{i}", (ax, 26.8, 3.8), (2.05, 1.9, 0.28), mat, coll, outline=0.018)
        awn.rotation_euler = (math.radians(-18.0), 0.0, 0.0)

    # Upper billboard (Z=24.0): Yellow sunburst 900
    _make_box("S1_UpperBBFrame", (-17.5, 27.2, 24.0), (11.6, 0.55, 6.6), trim_mat, coll, outline=0.03)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-17.5, 26.88, 24.0), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_up = bpy.context.active_object
    bb_up.name = "S1_UpperBBScreen"
    bb_up.scale = (11.0, 6.0, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_up, coll)
    bb_up.data.materials.append(make_billboard_material("S1_BBSunburst900", kind="sunburst_900", size=512, strength=1.18))
    _make_bold_text("S1_UpperText900", "900", (-17.5, 26.75, 24.0), 3.7, "#FFFFFF", coll, outline=0.035)

    # Lower billboard (Z=15.0): Blue balance scale (100 vs 900)
    _make_box("S1_LowerBBFrame", (-17.5, 27.2, 15.0), (11.6, 0.55, 6.8), trim_mat, coll, outline=0.03)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-17.5, 26.88, 15.0), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_lo = bpy.context.active_object
    bb_lo.name = "S1_LowerBBScreen"
    bb_lo.scale = (11.0, 6.2, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_lo, coll)
    bb_lo.data.materials.append(make_billboard_material("S1_BBScale100900", kind="scale_100_900", size=512, strength=1.15))
    _make_bold_text("S1_LowerText100", "100", (-20.6, 26.75, 16.05), 1.75, "#EF4444", coll, outline=0.03)
    _make_bold_text("S1_LowerText900", "900", (-14.4, 26.75, 14.75), 1.85, "#FFFFFF", coll, outline=0.03)

    # Matching right-corner glass skyscraper billboard at (+17.5, 36.0)
    right_mat = make_toon_mat("S1_RightTowerMat", "#93C5FD", "#4F7CAC", threshold=0.38)
    _make_box("S1_RightCornerBldg", (17.5, 36.0, 19.0), (13.0, 13.0, 38.0), right_mat, coll, outline=0.045)
    _make_box("S1_RightBBFrame", (17.5, 29.2, 22.0), (10.6, 0.55, 6.2), trim_mat, coll, outline=0.03)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(17.5, 28.88, 22.0), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_r = bpy.context.active_object
    bb_r.name = "S1_RightBBScreen"
    bb_r.scale = (10.0, 5.6, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_r, coll)
    bb_r.data.materials.append(make_billboard_material("S1_BBRight900", kind="sunburst_900", size=512, strength=1.18))
    _make_bold_text("S1_RightText900", "900", (17.5, 28.75, 22.0), 3.4, "#FFFFFF", coll, outline=0.035)


def _build_coastal_avenue_and_city(coll: bpy.types.Collection, assets_dir: str) -> None:
    """Build sunlit avenue, coastal bay horizon, and clean instanced Kenney GLB city blocks."""
    ground_mat = make_toon_mat("S1_CityBase", "#94A3B8", "#64748B", threshold=0.40)
    road_mat = make_toon_mat("S1_Road", "#475569", "#334155", threshold=0.38)
    walk_mat = make_toon_mat("S1_Sidewalk", "#E2E8F0", "#94A3B8", threshold=0.40)
    stripe_mat = make_emission_mat("S1_Stripe", "#FFFFFF", strength=1.05)
    ocean_mat = make_toon_mat("S1_Ocean", "#38BDF8", "#0284C7", threshold=0.35)
    hill_mat = make_toon_mat("S1_Hills", "#6EE7B7", "#34D399", threshold=0.38)
    trunk_mat = make_toon_mat("S1_TreeTrunk", "#8B5A3C", "#5C3A24", threshold=0.38)
    leaf_mat = make_toon_mat("S1_TreeLeaf", "#4ADE80", "#16A34A", threshold=0.36)

    _make_box("S1_CityGround", (0.0, 65.0, -0.35), (260.0, 220.0, 0.5), ground_mat, coll, outline=0.0)
    _make_box("S1_OceanBay", (0.0, 310.0, -0.55), (560.0, 280.0, 0.4), ocean_mat, coll, outline=0.0)
    for hx, hy, sx, sz in ((-110.0, 390.0, 130.0, 26.0), (20.0, 410.0, 160.0, 32.0), (145.0, 395.0, 140.0, 24.0)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=1.0, location=(hx, hy, -4.0))
        h = bpy.context.active_object
        h.name = f"S1_CoastHill_{int(hx)}"
        h.scale = (sx, 55.0, sz)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _link(h, coll)
        h.data.materials.append(hill_mat)

    _make_box("S1_MainAvenue", (0.0, 65.0, -0.05), (13.0, 210.0, 0.2), road_mat, coll, outline=0.0)
    _make_box("S1_CrossStreet", (0.0, 21.0, -0.04), (110.0, 11.0, 0.2), road_mat, coll, outline=0.0)
    _make_box("S1_WalkL", (-8.75, 85.0, 0.08), (4.5, 120.0, 0.24), walk_mat, coll, outline=0.015)
    _make_box("S1_WalkR", (8.75, 85.0, 0.08), (4.5, 120.0, 0.24), walk_mat, coll, outline=0.015)

    for dy in range(-10, 160, 10):
        if 15 <= dy <= 27:
            continue
        _make_box(f"S1_Dash_{dy}", (0.0, float(dy), 0.07), (0.30, 4.0, 0.03), stripe_mat, coll, outline=0.0)
    for cx in (-5.0, -3.0, -1.0, 1.0, 3.0, 5.0):
        _make_box(f"S1_XWalk_{cx}", (cx, 27.5, 0.07), (0.9, 3.2, 0.03), stripe_mat, coll, outline=0.0)

    # Puffy green trees cleanly centered on sidewalks (X=±8.3, clear of X=±11 building walls)
    for ty in range(34, 134, 14):
        _make_puffy_tree(f"S1_TreeL_{ty}", (-8.3, float(ty), 0.0), coll, trunk_mat, leaf_mat)
        _make_puffy_tree(f"S1_TreeR_{ty}", (8.3, float(ty), 0.0), coll, trunk_mat, leaf_mat)

    # Import commercial & skyscraper templates into a VISIBLE collection first so depsgraph scales them accurately
    buckets = discover_assets(assets_dir) if assets_dir else {}
    apt_pool = (buckets.get("apartments") or []) + (buckets.get("industrial") or [])
    sky_pool = buckets.get("skyscrapers") or []
    car_pool = buckets.get("cars") or []

    templates_coll = bpy.data.collections.new("S1_AssetTemplates")
    bpy.context.scene.collection.children.link(templates_coll)

    rng = random.Random(42)
    apt_templates: list[bpy.types.Object] = []
    for i, p in enumerate(apt_pool[:10]):
        res = import_model(p, templates_coll, target_height=18.0 + (i % 4) * 4.5, normalize_ground=True, center_xy=True)
        if res is not None:
            apt_templates.append(res[0])

    sky_templates: list[bpy.types.Object] = []
    for i, p in enumerate(sky_pool[:6]):
        res = import_model(p, templates_coll, target_height=34.0 + (i % 3) * 9.0, normalize_ground=True, center_xy=True)
        if res is not None:
            sky_templates.append(res[0])

    car_templates: list[bpy.types.Object] = []
    for p in car_pool[:5]:
        res = import_model(p, templates_coll, target_height=1.6, normalize_ground=True, center_xy=True)
        if res is not None:
            car_templates.append(res[0])

    # Hide template source collection ONLY AFTER all imports & normalizations complete
    templates_coll.hide_viewport = True
    templates_coll.hide_render = True

    all_bldg_templates = apt_templates + sky_templates
    fallback_palette = [("#F4A261", "#C47A40"), ("#60A5FA", "#3B70B8"), ("#F9C74F", "#C4952B"), ("#90BE6D", "#5E8C42"), ("#F28482", "#B85C5A")]

    def _place_building(idx: int, bx: float, by: float, tall: bool = False):
        pool = (sky_templates if (tall and sky_templates) else all_bldg_templates)
        if pool:
            src = pool[idx % len(pool)]
            inst = duplicate_anchor_hierarchy(src, coll, f"S1_Bldg_{idx}")
            inst.location = (bx, by, 0.0)
            inst.rotation_euler.z = math.radians(90.0 * (idx % 4))
            sc_mul = rng.uniform(0.88, 1.12)
            inst.scale = (inst.scale.x * sc_mul, inst.scale.y * sc_mul, inst.scale.z * rng.uniform(0.92, 1.22))
        else:
            lit, shd = fallback_palette[idx % len(fallback_palette)]
            h = (36.0 if tall else 18.0) + rng.uniform(0.0, 12.0)
            _make_box(f"S1_FBBldg_{idx}", (bx, by, h * 0.5), (12.0, 12.0, h), make_toon_mat(f"S1_FBM_{idx % 5}", lit, shd), coll, outline=0.04)

    # Clean 18m-spaced city blocks strictly OUTSIDE the camera corridor
    b_idx = 0
    for row_y in range(54, 165, 18):
        for col_x in (-72, -54, -36, -18, 18, 36, 54, 72):
            tall = abs(col_x) >= 36 or row_y >= 90
            _place_building(b_idx, float(col_x), float(row_y), tall=tall)
            b_idx += 1
    for row_y in (2, 18, 36):
        for col_x in (-54, -36, 36, 54):
            _place_building(b_idx, float(col_x), float(row_y), tall=False)
            b_idx += 1

    car_colors = ["#FFD166", "#EF476F", "#06D6A0", "#38BDF8"]
    for ci in range(14):
        lane_x = -3.2 if ci % 2 == 0 else 3.2
        cy = 10.0 + ci * 9.0
        if car_templates:
            inst = duplicate_anchor_hierarchy(car_templates[ci % len(car_templates)], coll, f"S1_Car_{ci}")
            inst.location = (lane_x, cy, 0.05)
            inst.rotation_euler.z = 0.0 if ci % 2 == 0 else math.pi
        else:
            _make_box(f"S1_FBCar_{ci}", (lane_x, cy, 0.7), (1.8, 3.6, 1.3), make_toon_mat(f"S1_CarM_{ci % 4}", car_colors[ci % 4], "#1E293B"), coll, outline=0.02)


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 01 (F001-F072, hero_frame=54): Sunlit coastal metropolis & dual billboards."""
    coll = bpy.data.collections.new("Shot01_Skyline")
    scene.collection.children.link(coll)
    scene.render.use_freestyle = False

    _setup_world_and_sun(scene, coll)
    _build_hero_billboard_tower(coll)
    _build_coastal_avenue_and_city(coll, str(shot_cfg.get("assets_dir") or ""))

    target = bpy.data.objects.new("S1_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S1_CameraData")
    cam_data.clip_end = 1000.0
    cam_obj = bpy.data.objects.new("S1_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    cam_obj.location = (2.0, -26.0, 56.0)
    cam_obj.keyframe_insert(data_path="location", frame=1)
    target.location = (-2.0, 48.0, 14.0)
    target.keyframe_insert(data_path="location", frame=1)
    cam_data.lens = 24.0
    cam_data.keyframe_insert(data_path="lens", frame=1)

    cam_obj.location = (0.5, -10.0, 21.5)
    cam_obj.keyframe_insert(data_path="location", frame=48)
    cam_obj.keyframe_insert(data_path="location", frame=54)
    cam_obj.keyframe_insert(data_path="location", frame=72)
    target.location = (-1.5, 34.0, 16.5)
    target.keyframe_insert(data_path="location", frame=48)
    target.keyframe_insert(data_path="location", frame=54)
    target.keyframe_insert(data_path="location", frame=64)
    cam_data.lens = 25.0
    cam_data.keyframe_insert(data_path="lens", frame=48)
    cam_data.keyframe_insert(data_path="lens", frame=54)
    cam_data.keyframe_insert(data_path="lens", frame=72)

    target.location = (14.0, 34.0, 2.0)
    target.keyframe_insert(data_path="location", frame=72)
    set_key_interp(target, 64, interp="EXPO", easing="EASE_IN", data_path="location")

    return {"collection": coll, "camera": cam_obj, "target": target}
