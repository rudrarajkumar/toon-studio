"""Shot 01 (Look-Dev Pass D) — Sunlit coastal metropolis canyon, red arch bridge, glass towers & vivid billboards."""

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
    setup_toon_sky_world,
)


def _link(obj: bpy.types.Object, coll: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def _set_instance_tint(anchor: bpy.types.Object, tint_hex: str) -> None:
    rgba = hex_to_rgba(tint_hex)

    def _walk(obj):
        if obj.type == "MESH":
            obj.color = rgba
        for ch in obj.children:
            _walk(ch)

    _walk(anchor)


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


def _make_crisp_billboard_text(
    name: str,
    body: str,
    location: tuple[float, float, float],
    scale: float,
    color_hex: str,
    coll: bpy.types.Collection,
) -> None:
    """Crisp broadcast-grade billboard digits using clean dark drop-shadow (zero SOLIDIFY corner spikes)."""
    ink_mat = make_emission_mat(f"{name}_ShadowMat", "#0E131F", strength=1.0)
    fg_mat = make_emission_mat(f"{name}_FgMat", color_hex, strength=1.35)

    for suffix, offset_y, offset_z, sc_mul, mat in (
        ("Shadow", 0.06, -0.09, 1.05, ink_mat),
        ("Main", 0.0, 0.0, 1.0, fg_mat),
    ):
        f_data = bpy.data.curves.new(name=f"{name}_{suffix}_Curve", type="FONT")
        f_data.body = body
        f_data.align_x = "CENTER"
        f_data.align_y = "CENTER"
        f_data.extrude = 0.03
        f_data.bevel_depth = 0.008
        f_data.bevel_resolution = 2
        f_data.materials.append(mat)

        obj = bpy.data.objects.new(f"{name}_{suffix}", f_data)
        coll.objects.link(obj)
        obj.location = (location[0], location[1] + offset_y, location[2] + offset_z)
        obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        obj.scale = (scale * sc_mul, scale * sc_mul, scale * sc_mul)
        if hasattr(obj, "visible_shadow"):
            obj.visible_shadow = False


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    # Split sky world: vibrant sky for camera, low ambient bounce so building cast shadows cut crisply across the street
    setup_toon_sky_world(
        scene,
        name="CoastalSkyWorld",
        horizon_hex="#E4F4FF",
        zenith_hex="#5AB0F5",
        camera_strength=0.95,
        ambient_strength=0.16,
    )

    sun_data = bpy.data.lights.new("S1_Sun", type="SUN")
    sun_data.energy = 4.2
    sun_data.color = hex_to_rgba("#FFF4DE")[:3]
    sun_data.angle = math.radians(1.0)
    sun_obj = bpy.data.objects.new("S1_Sun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(38.0), math.radians(8.0), math.radians(-42.0))


def _make_street_tree(name: str, loc: tuple[float, float, float], coll: bpy.types.Collection, trunk_mat, leaf_mat) -> None:
    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.20, depth=2.0, location=(loc[0], loc[1], 1.0))
    tr = bpy.context.active_object
    tr.name = f"{name}_Trunk"
    _link(tr, coll)
    tr.data.materials.append(trunk_mat)
    add_outline(tr, thickness=0.015)

    for pi, (ox, oy, oz, rad) in enumerate(((0.0, 0.0, 3.0, 1.35), (0.6, 0.35, 2.7, 0.95), (-0.55, -0.3, 2.75, 0.98))):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=rad, location=(loc[0] + ox, loc[1] + oy, oz))
        lf = bpy.context.active_object
        lf.name = f"{name}_Puff_{pi}"
        lf.scale = (1.05, 1.05, 0.85)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _link(lf, coll)
        lf.data.materials.append(leaf_mat)
        add_outline(lf, thickness=0.020)


def _build_red_pedestrian_bridge(coll: bpy.types.Collection, y_pos: float = 64.0) -> None:
    """Signature red arched pedestrian bridge spanning the avenue (matches video_1.mp4 00:04)."""
    red_mat = make_toon_mat("S1_BridgeRed", "#DC2626", "#991B1B", threshold=0.35, softness=0.10, haze=True)
    deck_mat = make_toon_mat("S1_BridgeDeck", "#475569", "#1E293B", threshold=0.38, softness=0.10, haze=True)

    # Main walkway deck spanning X=-12..+12 at Z=6.8
    _make_box("S1_BridgeDeck", (0.0, y_pos, 6.8), (24.0, 3.4, 0.55), deck_mat, coll, outline=0.020)
    # Left & right support piers on sidewalks
    _make_box("S1_BridgePierL", (-11.6, y_pos, 3.4), (0.85, 2.8, 6.8), red_mat, coll, outline=0.020)
    _make_box("S1_BridgePierR", (11.6, y_pos, 3.4), (0.85, 2.8, 6.8), red_mat, coll, outline=0.020)

    # Twin parabolic red arches + vertical hangers on front and back edges
    for side, dy in (("F", -1.55), ("B", 1.55)):
        pts = []
        steps = 12
        for i in range(steps + 1):
            t = -1.0 + 2.0 * (i / steps)
            x = t * 11.4
            z = 6.9 + 4.8 * (1.0 - t * t)
            pts.append((x, z))
            if 0 < i < steps and i % 2 == 0:
                h = z - 6.9
                _make_box(f"S1_BrHanger_{side}_{i}", (x, y_pos + dy, 6.9 + h * 0.5), (0.22, 0.22, h), red_mat, coll, outline=0.010)
        for i in range(steps):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            seg_len = math.hypot(x1 - x0, z1 - z0)
            ang = math.atan2(z1 - z0, x1 - x0)
            beam = _make_box(f"S1_BrArch_{side}_{i}", ((x0 + x1) * 0.5, y_pos + dy, (z0 + z1) * 0.5), (seg_len + 0.12, 0.34, 0.42), red_mat, coll, outline=0.014)
            beam.rotation_euler = (0.0, -ang, 0.0)


def _build_detailed_corner_towers(coll: bpy.types.Collection) -> None:
    """Detailed architectural corner towers set wide at X=±20.5 so the sunlit avenue breathes cinematically."""
    left_wall = make_toon_mat("S1_LeftWallMat", "#EBB88A", "#C48A62", threshold=0.35, softness=0.10, haze=True)
    right_glass = make_toon_mat("S1_RightGlassMat", "#6EA8E8", "#4270B0", threshold=0.36, softness=0.10, haze=True)
    mullion_mat = make_toon_mat("S1_MullionMat", "#2C3E55", "#182334", threshold=0.40, softness=0.08, haze=True)
    warm_win = make_toon_mat("S1_WarmShopWin", "#FDE68A", "#D97706", threshold=0.40, softness=0.08)
    roof_mat = make_toon_mat("S1_RoofMat", "#CBD5E1", "#94A3B8", threshold=0.38, softness=0.10, haze=True)
    awn_red = make_toon_mat("S1_AwningRed", "#EF4444", "#B91C1C", threshold=0.38)
    awn_wht = make_toon_mat("S1_AwningWhite", "#F8FAFC", "#CBD5E1", threshold=0.40)

    # --- LEFT HERO CORNER TOWER (X=-20.5, Y=40.0, 13m x 13m x 34m) ---
    _make_box("S1_LeftTowerBody", (-20.5, 40.0, 17.0), (13.0, 13.0, 34.0), left_wall, coll, outline=0.032)
    _make_box("S1_LeftRoofParapet", (-20.5, 40.0, 34.5), (13.6, 13.6, 1.0), mullion_mat, coll, outline=0.025)
    _make_box("S1_LeftRoofHVAC", (-21.5, 41.5, 35.9), (4.4, 3.6, 1.8), roof_mat, coll, outline=0.022)

    for fz in (6.5, 11.5, 16.5, 21.5, 26.5, 31.0):
        _make_box(f"S1_LLedge_{fz}", (-20.5, 40.0, fz - 1.3), (13.3, 13.3, 0.35), mullion_mat, coll, outline=0.0)
        _make_box(f"S1_LGlassSide_{fz}", (-13.92, 40.0, fz), (0.25, 10.6, 2.3), right_glass, coll, outline=0.012)
        for vy in (35.8, 38.6, 41.4, 44.2):
            _make_box(f"S1_LMul_{fz}_{vy}", (-13.85, vy, fz), (0.28, 0.25, 2.5), mullion_mat, coll, outline=0.0)

    _make_box("S1_LShopGlass", (-20.5, 33.4, 2.2), (11.4, 0.3, 3.6), warm_win, coll, outline=0.014)
    for i in range(6):
        ax = -25.5 + i * 2.0
        mat = awn_red if i % 2 == 0 else awn_wht
        awn = _make_box(f"S1_LAwning_{i}", (ax, 32.5, 4.3), (1.95, 1.8, 0.26), mat, coll, outline=0.015)
        awn.rotation_euler = (math.radians(-20.0), 0.0, 0.0)

    # Upper billboard (Z=24.8): Yellow sunburst 900
    _make_box("S1_UpperBBFrame", (-20.5, 33.2, 24.8), (11.2, 0.55, 6.4), mullion_mat, coll, outline=0.024)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-20.5, 32.88, 24.8), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_up = bpy.context.active_object
    bb_up.name = "S1_UpperBBScreen"
    bb_up.scale = (10.6, 5.8, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_up, coll)
    bb_up.data.materials.append(make_billboard_material("S1_BBSunburst900", kind="sunburst_900", size=512, strength=1.10))
    _make_crisp_billboard_text("S1_UpperText900", "900", (-20.5, 32.76, 24.8), 3.4, "#FFFFFF", coll)

    # Lower billboard (Z=15.4): Blue balance scale (100 vs 900)
    _make_box("S1_LowerBBFrame", (-20.5, 33.2, 15.4), (11.2, 0.55, 6.6), mullion_mat, coll, outline=0.024)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-20.5, 32.88, 15.4), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_lo = bpy.context.active_object
    bb_lo.name = "S1_LowerBBScreen"
    bb_lo.scale = (10.6, 6.0, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_lo, coll)
    bb_lo.data.materials.append(make_billboard_material("S1_BBScale100900", kind="scale_100_900", size=512, strength=1.08))
    _make_crisp_billboard_text("S1_LowerText100", "100", (-23.4, 32.76, 16.4), 1.58, "#EF4444", coll)
    _make_crisp_billboard_text("S1_LowerText900", "900", (-17.5, 32.76, 15.1), 1.68, "#FFFFFF", coll)

    # --- RIGHT HERO GLASS SKYSCRAPER (X=+20.5, Y=42.0, 13m x 13m x 42m) ---
    _make_box("S1_RightTowerBody", (20.5, 42.0, 21.0), (13.0, 13.0, 42.0), right_glass, coll, outline=0.032)
    _make_box("S1_RightRoofCap", (20.5, 42.0, 42.5), (13.6, 13.6, 1.0), mullion_mat, coll, outline=0.025)
    for fz in range(5, 42, 4):
        _make_box(f"S1_RHBar_{fz}", (20.5, 42.0, float(fz)), (13.28, 13.28, 0.38), mullion_mat, coll, outline=0.0)
    for vx in (15.5, 18.8, 22.2, 25.5):
        _make_box(f"S1_RVBarF_{vx}", (vx, 35.42, 21.0), (0.32, 0.28, 41.0), mullion_mat, coll, outline=0.0)
    for vy in (37.0, 40.3, 43.7, 47.0):
        _make_box(f"S1_RVBarS_{vy}", (13.92, vy, 21.0), (0.28, 0.32, 41.0), mullion_mat, coll, outline=0.0)

    _make_box("S1_RUpBBFrame", (20.5, 35.2, 26.5), (10.8, 0.55, 6.0), mullion_mat, coll, outline=0.024)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(20.5, 34.88, 26.5), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_ru = bpy.context.active_object
    bb_ru.name = "S1_RUpBBScreen"
    bb_ru.scale = (10.2, 5.4, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_ru, coll)
    bb_ru.data.materials.append(make_billboard_material("S1_BBRightArrow", kind="arrow_up", size=512, strength=1.08))

    _make_box("S1_RLoBBFrame", (20.5, 35.2, 17.5), (10.8, 0.55, 6.0), mullion_mat, coll, outline=0.024)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(20.5, 34.88, 17.5), rotation=(math.radians(90.0), 0.0, 0.0))
    bb_rl = bpy.context.active_object
    bb_rl.name = "S1_RLoBBScreen"
    bb_rl.scale = (10.2, 5.4, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(bb_rl, coll)
    bb_rl.data.materials.append(make_billboard_material("S1_BBRight900", kind="sunburst_900", size=512, strength=1.10))
    _make_crisp_billboard_text("S1_RightText900", "900", (20.5, 34.76, 17.5), 3.2, "#FFFFFF", coll)


def _build_coastal_avenue_and_city(coll: bpy.types.Collection, assets_dir: str) -> None:
    """Build grand sunlit avenue, pink+green trees, red bridge, multi-tinted Kenney skyline, and soft coastal bay."""
    ground_mat = make_toon_mat("S1_CityBase", "#A8B6C8", "#7D8CA1", threshold=0.36, softness=0.10, haze=True)
    road_mat = make_toon_mat("S1_Road", "#5B687A", "#3F4B5E", threshold=0.35, softness=0.10, haze=True)
    walk_mat = make_toon_mat("S1_Sidewalk", "#EAE3D6", "#BDB3A5", threshold=0.36, softness=0.10, haze=True)
    stripe_mat = make_emission_mat("S1_Stripe", "#F8FAFC", strength=1.02)
    ocean_mat = make_toon_mat("S1_Ocean", "#87CEFA", "#5BA7E0", threshold=0.36, softness=0.12, haze=True)
    hill_mat = make_toon_mat("S1_Hills", "#A8D5BA", "#84B89E", threshold=0.38, softness=0.14, haze=True)
    trunk_mat = make_toon_mat("S1_TreeTrunk", "#8B5A3C", "#5C3A24", threshold=0.38, softness=0.10)
    leaf_green = make_toon_mat("S1_TreeGreen", "#4ADE80", "#22A055", threshold=0.35, softness=0.12, haze=True)
    leaf_pink = make_toon_mat("S1_TreePink", "#F9A8D4", "#DB70A4", threshold=0.35, softness=0.12, haze=True)

    _make_box("S1_CityGround", (0.0, 88.0, -0.35), (320.0, 260.0, 0.5), ground_mat, coll, outline=0.0)
    _make_box("S1_OceanBay", (0.0, 355.0, -0.55), (720.0, 320.0, 0.4), ocean_mat, coll, outline=0.0)
    for hx, hy, sx, sz in ((-135.0, 460.0, 165.0, 20.0), (25.0, 480.0, 195.0, 24.0), (170.0, 465.0, 175.0, 18.0)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=1.0, location=(hx, hy, -5.0))
        h = bpy.context.active_object
        h.name = f"S1_CoastHill_{int(hx)}"
        h.scale = (sx, 65.0, sz)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _link(h, coll)
        h.data.materials.append(hill_mat)

    _make_box("S1_MainAvenue", (0.0, 88.0, -0.05), (16.4, 250.0, 0.2), road_mat, coll, outline=0.0)
    _make_box("S1_CrossStreet", (0.0, 24.0, -0.04), (130.0, 12.0, 0.2), road_mat, coll, outline=0.0)
    _make_box("S1_WalkL", (-10.8, 102.0, 0.08), (5.2, 165.0, 0.24), walk_mat, coll, outline=0.015)
    _make_box("S1_WalkR", (10.8, 102.0, 0.08), (5.2, 165.0, 0.24), walk_mat, coll, outline=0.015)

    for dy in range(-10, 195, 10):
        if 17 <= dy <= 31:
            continue
        _make_box(f"S1_Dash_{dy}", (0.0, float(dy), 0.07), (0.30, 4.0, 0.03), stripe_mat, coll, outline=0.0)
    for cx in (-6.0, -3.6, -1.2, 1.2, 3.6, 6.0):
        _make_box(f"S1_XWalk_{cx}", (cx, 31.2, 0.07), (1.0, 3.4, 0.03), stripe_mat, coll, outline=0.0)

    # Alternating green & cherry-blossom pink trees lining sidewalks
    for idx, ty in enumerate(range(38, 164, 14)):
        if abs(ty - 64) < 5:
            continue
        l_mat = leaf_pink if idx % 3 == 1 else leaf_green
        r_mat = leaf_pink if idx % 3 == 2 else leaf_green
        _make_street_tree(f"S1_TreeL_{ty}", (-10.2, float(ty), 0.0), coll, trunk_mat, l_mat)
        _make_street_tree(f"S1_TreeR_{ty}", (10.2, float(ty), 0.0), coll, trunk_mat, r_mat)

    _build_red_pedestrian_bridge(coll, y_pos=64.0)

    # Import curated Kenney commercial & skyscraper GLBs while templates_coll is VISIBLE
    buckets = discover_assets(assets_dir) if assets_dir else {}
    apt_pool = (buckets.get("apartments") or []) + (buckets.get("industrial") or [])
    sky_pool = buckets.get("skyscrapers") or []
    car_pool = buckets.get("cars") or []

    templates_coll = bpy.data.collections.new("S1_AssetTemplates")
    bpy.context.scene.collection.children.link(templates_coll)

    rng = random.Random(42)
    apt_templates: list[bpy.types.Object] = []
    for i, p in enumerate(apt_pool[:10]):
        res = import_model(p, templates_coll, target_height=19.0 + (i % 4) * 5.0, normalize_ground=True, center_xy=True)
        if res is not None:
            apt_templates.append(res[0])

    sky_templates: list[bpy.types.Object] = []
    for i, p in enumerate(sky_pool[:6]):
        res = import_model(p, templates_coll, target_height=36.0 + (i % 3) * 10.0, normalize_ground=True, center_xy=True)
        if res is not None:
            sky_templates.append(res[0])

    car_templates: list[bpy.types.Object] = []
    for p in car_pool[:6]:
        res = import_model(p, templates_coll, target_height=1.65, normalize_ground=True, center_xy=True)
        if res is not None:
            car_templates.append(res[0])

    templates_coll.hide_viewport = True
    templates_coll.hide_render = True

    all_bldg_templates = apt_templates + sky_templates
    bldg_tints = [
        "#F6C596",
        "#9AC7F5",
        "#F5D88E",
        "#F2A68D",
        "#B9D4EA",
        "#EED8BE",
        "#A3D9C9",
    ]

    def _place_building(idx: int, bx: float, by: float, tall: bool = False):
        pool = (sky_templates if (tall and sky_templates) else all_bldg_templates)
        tint = bldg_tints[idx % len(bldg_tints)]
        if pool:
            src = pool[idx % len(pool)]
            inst = duplicate_anchor_hierarchy(src, coll, f"S1_Bldg_{idx}")
            inst.location = (bx, by, 0.0)
            inst.rotation_euler.z = math.radians(90.0 * (idx % 4))
            sc_mul = rng.uniform(0.90, 1.14)
            inst.scale = (inst.scale.x * sc_mul, inst.scale.y * sc_mul, inst.scale.z * rng.uniform(0.92, 1.24))
            _set_instance_tint(inst, tint)
        else:
            h = (36.0 if tall else 19.0) + rng.uniform(0.0, 12.0)
            _make_box(f"S1_FBBldg_{idx}", (bx, by, h * 0.5), (12.0, 12.0, h), make_toon_mat(f"S1_FBM_{idx % 5}", tint, "#64748B", haze=True), coll, outline=0.035)

    # Zero overlap with hero corner towers (Y=33..49) by starting rows at Y=60
    b_idx = 0
    for row_y in range(60, 200, 19):
        for col_x in (-78, -58, -39, -20.5, 20.5, 39, 58, 78):
            tall = abs(col_x) >= 39 or row_y >= 98
            _place_building(b_idx, float(col_x), float(row_y), tall=tall)
            b_idx += 1
    for row_y in (4, 22, 41):
        for col_x in (-58, -39, 39, 58):
            _place_building(b_idx, float(col_x), float(row_y), tall=False)
            b_idx += 1

    car_tints = ["#FFD166", "#EF476F", "#38BDF8", "#FACC15", "#34D399", "#FB923C"]
    for ci in range(18):
        lane_x = -3.6 if ci % 2 == 0 else 3.6
        cy = 10.0 + ci * 8.4
        if car_templates:
            inst = duplicate_anchor_hierarchy(car_templates[ci % len(car_templates)], coll, f"S1_Car_{ci}")
            inst.location = (lane_x, cy, 0.05)
            inst.rotation_euler.z = 0.0 if ci % 2 == 0 else math.pi
            _set_instance_tint(inst, car_tints[ci % len(car_tints)])
        else:
            _make_box(f"S1_FBCar_{ci}", (lane_x, cy, 0.7), (1.8, 3.6, 1.3), make_toon_mat(f"S1_CarM_{ci % 6}", car_tints[ci % 6], "#1E293B"), coll, outline=0.02)


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 01 (F001-F072, hero_frame=54): Sunlit coastal metropolis canyon, red bridge & dual billboards."""
    coll = bpy.data.collections.new("Shot01_Skyline")
    scene.collection.children.link(coll)
    scene.render.use_freestyle = False

    _setup_world_and_sun(scene, coll)
    _build_detailed_corner_towers(coll)
    _build_coastal_avenue_and_city(coll, str(shot_cfg.get("assets_dir") or ""))

    target = bpy.data.objects.new("S1_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S1_CameraData")
    cam_data.clip_end = 1000.0
    cam_obj = bpy.data.objects.new("S1_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    cam_obj.location = (1.5, -30.0, 58.0)
    cam_obj.keyframe_insert(data_path="location", frame=1)
    target.location = (0.0, 58.0, 15.0)
    target.keyframe_insert(data_path="location", frame=1)
    cam_data.lens = 24.0
    cam_data.keyframe_insert(data_path="lens", frame=1)

    # Frame 54 (hero_frame): Wide cinematic avenue showing detailed corner towers, red arch bridge & coastal horizon
    cam_obj.location = (0.0, -10.0, 22.0)
    cam_obj.keyframe_insert(data_path="location", frame=48)
    cam_obj.keyframe_insert(data_path="location", frame=54)
    cam_obj.keyframe_insert(data_path="location", frame=72)
    target.location = (0.0, 48.0, 16.5)
    target.keyframe_insert(data_path="location", frame=48)
    target.keyframe_insert(data_path="location", frame=54)
    target.keyframe_insert(data_path="location", frame=64)
    cam_data.lens = 26.0
    cam_data.keyframe_insert(data_path="lens", frame=48)
    cam_data.keyframe_insert(data_path="lens", frame=54)
    cam_data.keyframe_insert(data_path="lens", frame=72)

    target.location = (14.0, 48.0, 2.0)
    target.keyframe_insert(data_path="location", frame=72)
    set_key_interp(target, 64, interp="EXPO", easing="EASE_IN", data_path="location")

    return {"collection": coll, "camera": cam_obj, "target": target}
