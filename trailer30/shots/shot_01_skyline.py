"""Shot 01 (Look-Dev Pass F) — Sweeping sunlit coastal metropolis, realistic sky-gradient glass towers, slim mullions, smooth trees & crisp cel shadows."""

from __future__ import annotations

import math
import random

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.asset_loader import discover_assets, duplicate_anchor_hierarchy, import_model
from trailer30.core.render_settings import enable_compositor_ink
from trailer30.core.toon_materials import (
    add_outline,
    hex_to_rgba,
    make_emission_mat,
    make_glass_toon_mat,
    make_toon_mat,
    setup_toon_sky_world,
)


def _link(obj: bpy.types.Object, coll: bpy.types.Collection) -> None:
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


def _smooth(obj: bpy.types.Object) -> None:
    if obj.type == "MESH" and obj.data is not None:
        for poly in obj.data.polygons:
            poly.use_smooth = True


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
    outline: float = 0.0,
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


def _make_sleek_sign_text(
    name: str,
    body: str,
    location: tuple[float, float, float],
    scale: float,
    color_hex: str,
    rot_z_deg: float,
    coll: bpy.types.Collection,
) -> None:
    f_data = bpy.data.curves.new(name=f"{name}_Curve", type="FONT")
    f_data.body = body
    f_data.align_x = "CENTER"
    f_data.align_y = "CENTER"
    f_data.extrude = 0.04
    f_data.bevel_depth = 0.008
    f_data.bevel_resolution = 2
    f_data.materials.append(make_emission_mat(f"{name}_Mat", color_hex, strength=1.25))
    obj = bpy.data.objects.new(name, f_data)
    coll.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (math.radians(90.0), 0.0, math.radians(rot_z_deg))
    obj.scale = (scale, scale, scale)
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    setup_toon_sky_world(
        scene,
        name="CoastalSkyWorld",
        horizon_hex="#EAF6FF",
        zenith_hex="#5AB0F5",
        camera_strength=0.96,
        ambient_strength=0.13,
    )
    sun_data = bpy.data.lights.new("S1_Sun", type="SUN")
    sun_data.energy = 4.5
    sun_data.color = hex_to_rgba("#FFF3DC")[:3]
    sun_data.angle = math.radians(0.8)
    sun_obj = bpy.data.objects.new("S1_Sun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(36.0), math.radians(8.0), math.radians(-42.0))


def _make_lush_tree(name: str, loc: tuple[float, float, float], coll: bpy.types.Collection, trunk_mat, leaf_mat) -> None:
    bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=0.22, depth=2.3, location=(loc[0], loc[1], 1.15))
    tr = bpy.context.active_object
    tr.name = f"{name}_Trunk"
    _link(tr, coll)
    tr.data.materials.append(trunk_mat)
    _smooth(tr)
    add_outline(tr, thickness=0.015)

    puffs = (
        (0.0, 0.0, 3.35, 1.48),
        (0.75, 0.42, 2.95, 1.05),
        (-0.72, -0.34, 3.00, 1.08),
        (0.22, -0.68, 2.85, 0.98),
        (-0.32, 0.65, 3.05, 1.02),
    )
    for pi, (ox, oy, oz, rad) in enumerate(puffs):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=14, radius=rad, location=(loc[0] + ox, loc[1] + oy, oz))
        lf = bpy.context.active_object
        lf.name = f"{name}_Puff_{pi}"
        lf.scale = (1.06, 1.06, 0.82)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _link(lf, coll)
        lf.data.materials.append(leaf_mat)
        _smooth(lf)
        add_outline(lf, thickness=0.018)


def _make_streetlamp(name: str, x: float, y: float, side_sign: float, coll: bpy.types.Collection, pole_mat, glow_mat) -> None:
    _make_box(f"{name}_Pole", (x, y, 2.8), (0.14, 0.14, 5.6), pole_mat, coll)
    _make_box(f"{name}_Arm", (x - side_sign * 0.65, y, 5.45), (1.3, 0.12, 0.12), pole_mat, coll)
    _make_box(f"{name}_Lamp", (x - side_sign * 1.25, y, 5.32), (0.45, 0.28, 0.14), glow_mat, coll)


def _build_warm_avenue_storefronts(coll: bpy.types.Collection) -> None:
    brick_orange = make_toon_mat("S1_WarmOrangeApt", "#E88B5A", "#B25B36", threshold=0.37, softness=0.02, haze=True)
    brick_cream = make_toon_mat("S1_WarmCreamApt", "#F2CFA5", "#BE956B", threshold=0.37, softness=0.02, haze=True)
    glass_tower = make_glass_toon_mat("S1_GlassTowerMat", "#6CB1EC", "#396EA8", "#D4EEFF", haze=True)
    win_glass = make_glass_toon_mat("S1_AptWinGlass", "#5FA8E6", "#3568A2", "#CBEAFF", haze=True)
    warm_office = make_toon_mat("S1_WarmOfficePane", "#FDE68A", "#C48A32", threshold=0.38, softness=0.02, haze=True)
    shop_warm = make_toon_mat("S1_ShopWarm", "#FDE68A", "#D99B38", threshold=0.38, softness=0.02)
    trim_white = make_toon_mat("S1_TrimWhite", "#F4EFE6", "#BEB7AC", threshold=0.37, softness=0.02, haze=True)
    dark_steel = make_toon_mat("S1_DarkSteel", "#33475E", "#1A2536", threshold=0.38, softness=0.02, haze=True)
    roof_slab = make_toon_mat("S1_RoofSlab", "#D8CFC2", "#A49B8E", threshold=0.37, softness=0.02, haze=True)
    awn_red = make_toon_mat("S1_AwningRed", "#EF4444", "#B91C1C", threshold=0.37, softness=0.02)
    awn_blue = make_toon_mat("S1_AwningBlue", "#3B82F6", "#1D4ED8", threshold=0.37, softness=0.02)
    awn_wht = make_toon_mat("S1_AwningWhite", "#F8FAFC", "#CBD5E1", threshold=0.38, softness=0.02)
    sign_bg = make_toon_mat("S1_SignBG", "#F59E0B", "#B45309", threshold=0.37, softness=0.02)

    left_specs = [
        ("S1_LAptA", -20.5, 28.0, 26.0, brick_orange, awn_red),
        ("S1_LAptB", -20.5, 45.0, 22.0, brick_cream, awn_blue),
        ("S1_LAptC", -20.5, 80.0, 28.0, brick_orange, awn_red),
    ]
    for bname, bx, by, bh, wall_mat, awn_c in left_specs:
        _make_box(f"{bname}_Body", (bx, by, bh * 0.5), (13.0, 15.0, bh), wall_mat, coll)
        _make_box(f"{bname}_RoofRim", (bx, by, bh + 0.35), (13.5, 15.5, 0.7), trim_white, coll)
        _make_box(f"{bname}_RoofBox", (bx - 1.5, by + 1.2, bh + 1.45), (3.8, 3.2, 1.6), roof_slab, coll)
        _make_box(f"{bname}_ShopGlass", (bx + 6.52, by, 2.1), (0.22, 12.6, 3.4), shop_warm, coll)
        for ai in range(6):
            ay = by - 5.2 + ai * 2.08
            amat = awn_c if ai % 2 == 0 else awn_wht
            awn = _make_box(f"{bname}_Awn_{ai}", (bx + 7.25, ay, 4.15), (1.7, 2.02, 0.24), amat, coll)
            awn.rotation_euler = (0.0, math.radians(20.0), 0.0)
        floors = int((bh - 5.0) // 4.0)
        for fl in range(floors):
            wz = 7.0 + fl * 4.0
            _make_box(f"{bname}_Ledge_{fl}", (bx + 6.56, by, wz - 1.35), (0.30, 14.6, 0.22), trim_white, coll)
            for wi in range(4):
                wy = by - 4.8 + wi * 3.2
                _make_box(f"{bname}_WFrame_{fl}_{wi}", (bx + 6.52, wy, wz), (0.14, 1.92, 2.22), trim_white, coll)
                g_mat = warm_office if ((fl + wi) % 7 == 0) else win_glass
                _make_box(f"{bname}_WGlass_{fl}_{wi}", (bx + 6.59, wy, wz), (0.06, 1.64, 1.94), g_mat, coll)

    _make_box("S1_BladeBracket", (-13.85, 32.0, 11.5), (0.45, 0.22, 3.2), dark_steel, coll)
    _make_box("S1_BladeSign", (-12.55, 32.0, 11.5), (2.4, 0.34, 4.6), sign_bg, coll, outline=0.025)
    _make_sleek_sign_text("S1_BladeText", "900", (-12.55, 31.76, 11.5), 1.05, "#FFFFFF", 0.0, coll)

    right_specs = [
        ("S1_RTowerA", 20.5, 30.0, 38.0),
        ("S1_RTowerB", 20.5, 48.0, 30.0),
        ("S1_RTowerC", 20.5, 82.0, 44.0),
    ]
    for ti, (tname, bx, by, bh) in enumerate(right_specs):
        _make_box(f"{tname}_Core", (bx, by, bh * 0.5), (13.0, 15.0, bh), glass_tower, coll)
        _make_box(f"{tname}_Crown", (bx, by, bh + 0.45), (13.4, 15.4, 0.8), dark_steel, coll)
        _make_box(f"{tname}_SpireBox", (bx + 1.0, by, bh + 2.1), (4.4, 4.4, 2.4), roof_slab, coll)
        for fz in range(5, int(bh), 4):
            _make_box(f"{tname}_HBar_{fz}", (bx, by, float(fz)), (13.14, 15.14, 0.15), dark_steel, coll)
        for vy in (by - 4.8, by - 1.6, by + 1.6, by + 4.8):
            _make_box(f"{tname}_VBar_{vy}", (bx - 6.53, vy, bh * 0.5), (0.14, 0.14, bh - 0.8), dark_steel, coll)
        for wz in (11.0, 19.0, 27.0):
            if wz < bh - 3.0:
                wy = by + (-3.2 if (ti + int(wz)) % 2 == 0 else 3.2)
                _make_box(f"{tname}_WarmPane_{wz}", (bx - 6.51, wy, wz), (0.04, 2.9, 3.5), warm_office, coll)
        _make_box(f"{tname}_ShopGlass", (bx - 6.52, by, 2.1), (0.22, 12.4, 3.4), shop_warm, coll)


def _build_red_pedestrian_bridge(coll: bpy.types.Collection, y_pos: float = 64.0) -> None:
    red_mat = make_toon_mat("S1_BridgeRed", "#DC2626", "#991B1B", threshold=0.36, softness=0.02, haze=True)
    deck_mat = make_toon_mat("S1_BridgeDeck", "#475569", "#1E293B", threshold=0.38, softness=0.02, haze=True)

    _make_box("S1_BridgeDeck", (0.0, y_pos, 6.8), (24.0, 3.4, 0.55), deck_mat, coll)
    _make_box("S1_BridgePierL", (-11.6, y_pos, 3.4), (0.85, 2.8, 6.8), red_mat, coll)
    _make_box("S1_BridgePierR", (11.6, y_pos, 3.4), (0.85, 2.8, 6.8), red_mat, coll)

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
                _make_box(f"S1_BrHanger_{side}_{i}", (x, y_pos + dy, 6.9 + h * 0.5), (0.22, 0.22, h), red_mat, coll)
        for i in range(steps):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            seg_len = math.hypot(x1 - x0, z1 - z0)
            ang = math.atan2(z1 - z0, x1 - x0)
            beam = _make_box(f"S1_BrArch_{side}_{i}", ((x0 + x1) * 0.5, y_pos + dy, (z0 + z1) * 0.5), (seg_len + 0.12, 0.34, 0.42), red_mat, coll)
            beam.rotation_euler = (0.0, -ang, 0.0)


def _build_coastal_avenue_and_city(coll: bpy.types.Collection, assets_dir: str) -> None:
    ground_mat = make_toon_mat("S1_CityBase", "#B5C0CE", "#8896AA", threshold=0.37, softness=0.02, haze=True)
    road_mat = make_toon_mat("S1_Road", "#5E6B7D", "#424E60", threshold=0.36, softness=0.02, haze=True)
    walk_mat = make_toon_mat("S1_Sidewalk", "#EFE7DA", "#C4BBAE", threshold=0.37, softness=0.02, haze=True)
    stripe_mat = make_emission_mat("S1_Stripe", "#F8FAFC", strength=1.02)
    ocean_mat = make_toon_mat("S1_Ocean", "#87CEFA", "#5BA7E0", threshold=0.37, softness=0.04, haze=True)
    hill_mat = make_toon_mat("S1_Hills", "#A8D5BA", "#84B89E", threshold=0.38, softness=0.06, haze=True)
    trunk_mat = make_toon_mat("S1_TreeTrunk", "#8B5A3C", "#5C3A24", threshold=0.37, softness=0.02)
    leaf_green = make_toon_mat("S1_TreeGreen", "#4ADE80", "#22A055", threshold=0.36, softness=0.02, haze=True)
    leaf_pink = make_toon_mat("S1_TreePink", "#F9A8D4", "#DB70A4", threshold=0.36, softness=0.02, haze=True)
    pole_mat = make_toon_mat("S1_LampPole", "#334155", "#1E293B", threshold=0.38, softness=0.02)
    lamp_glow = make_emission_mat("S1_LampGlow", "#FEF3C7", strength=1.2)

    _make_box("S1_CityGround", (0.0, 95.0, -0.35), (340.0, 270.0, 0.5), ground_mat, coll)
    _make_box("S1_OceanBay", (0.0, 365.0, -0.55), (760.0, 320.0, 0.4), ocean_mat, coll)
    for hx, hy, sx, sz in ((-145.0, 470.0, 175.0, 22.0), (20.0, 495.0, 210.0, 28.0), (175.0, 475.0, 185.0, 20.0)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=1.0, location=(hx, hy, -5.0))
        h = bpy.context.active_object
        h.name = f"S1_CoastHill_{int(hx)}"
        h.scale = (sx, 68.0, sz)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _link(h, coll)
        h.data.materials.append(hill_mat)
        _smooth(h)

    _make_box("S1_MainAvenue", (0.0, 95.0, -0.05), (16.4, 260.0, 0.2), road_mat, coll)
    _make_box("S1_CrossStreet", (0.0, 14.0, -0.04), (130.0, 12.0, 0.2), road_mat, coll)
    _make_box("S1_WalkL", (-11.0, 105.0, 0.08), (5.6, 195.0, 0.24), walk_mat, coll)
    _make_box("S1_WalkR", (11.0, 105.0, 0.08), (5.6, 195.0, 0.24), walk_mat, coll)

    for dy in range(-12, 205, 9):
        if 8 <= dy <= 21:
            continue
        _make_box(f"S1_DashC_{dy}", (0.0, float(dy), 0.07), (0.28, 3.8, 0.03), stripe_mat, coll)
        _make_box(f"S1_DashL_{dy}", (-4.1, float(dy), 0.07), (0.18, 2.8, 0.03), stripe_mat, coll)
        _make_box(f"S1_DashR_{dy}", (4.1, float(dy), 0.07), (0.18, 2.8, 0.03), stripe_mat, coll)
    for cx in (-6.0, -3.6, -1.2, 1.2, 3.6, 6.0):
        _make_box(f"S1_XWalk_{cx}", (cx, 21.8, 0.07), (1.0, 3.4, 0.03), stripe_mat, coll)

    for idx, ty in enumerate(range(26, 174, 13)):
        if abs(ty - 64) < 5:
            continue
        l_mat = leaf_pink if idx % 3 == 1 else leaf_green
        r_mat = leaf_pink if idx % 3 == 2 else leaf_green
        _make_lush_tree(f"S1_TreeL_{ty}", (-9.6, float(ty), 0.0), coll, trunk_mat, l_mat)
        _make_lush_tree(f"S1_TreeR_{ty}", (9.6, float(ty), 0.0), coll, trunk_mat, r_mat)
        if idx % 2 == 0:
            _make_streetlamp(f"S1_LampL_{ty}", -8.5, float(ty + 6.5), -1.0, coll, pole_mat, lamp_glow)
            _make_streetlamp(f"S1_LampR_{ty}", 8.5, float(ty + 6.5), 1.0, coll, pole_mat, lamp_glow)

    _build_red_pedestrian_bridge(coll, y_pos=64.0)

    buckets = discover_assets(assets_dir) if assets_dir else {}
    apt_pool = (buckets.get("apartments") or []) + (buckets.get("industrial") or [])
    sky_pool = buckets.get("skyscrapers") or []
    car_pool = buckets.get("cars") or []

    templates_coll = bpy.data.collections.new("S1_AssetTemplates")
    bpy.context.scene.collection.children.link(templates_coll)

    rng = random.Random(42)
    apt_templates: list[bpy.types.Object] = []
    for i, p in enumerate(apt_pool[:10]):
        res = import_model(p, templates_coll, target_height=20.0 + (i % 4) * 5.0, normalize_ground=True, center_xy=True)
        if res is not None:
            apt_templates.append(res[0])

    sky_templates: list[bpy.types.Object] = []
    for i, p in enumerate(sky_pool[:6]):
        res = import_model(p, templates_coll, target_height=38.0 + (i % 3) * 10.0, normalize_ground=True, center_xy=True)
        if res is not None:
            sky_templates.append(res[0])

    car_templates: list[bpy.types.Object] = []
    for p in car_pool[:7]:
        res = import_model(p, templates_coll, target_height=1.65, normalize_ground=True, center_xy=True)
        if res is not None:
            car_templates.append(res[0])

    templates_coll.hide_viewport = True
    templates_coll.hide_render = True

    all_bldg_templates = apt_templates + sky_templates
    bldg_tints = [
        "#F5B885",
        "#8EC5FA",
        "#F6D585",
        "#F09E82",
        "#AED2F0",
        "#F0D5B2",
        "#9AD9C8",
    ]

    def _place_building(idx: int, bx: float, by: float, tall: bool = False):
        pool = (sky_templates if (tall and sky_templates) else all_bldg_templates)
        tint = bldg_tints[idx % len(bldg_tints)]
        if pool:
            src = pool[idx % len(pool)]
            inst = duplicate_anchor_hierarchy(src, coll, f"S1_Bldg_{idx}")
            inst.location = (bx, by, 0.0)
            inst.rotation_euler.z = math.radians(90.0 * (idx % 4))
            sc_mul = rng.uniform(0.90, 1.12)
            inst.scale = (inst.scale.x * sc_mul, inst.scale.y * sc_mul, inst.scale.z * rng.uniform(0.94, 1.24))
            _set_instance_tint(inst, tint)
        else:
            h = (38.0 if tall else 20.0) + rng.uniform(0.0, 12.0)
            _make_box(f"S1_FBBldg_{idx}", (bx, by, h * 0.5), (12.0, 12.0, h), make_toon_mat(f"S1_FBM_{idx % 5}", tint, "#64748B", haze=True), coll)

    b_idx = 0
    for row_y in range(98, 212, 19):
        for col_x in (-78, -58, -39, -20.5, 20.5, 39, 58, 78):
            tall = abs(col_x) >= 39 or row_y >= 115
            _place_building(b_idx, float(col_x), float(row_y), tall=tall)
            b_idx += 1
    for row_y in (22, 42, 62, 80):
        for col_x in (-78, -58, -39, 39, 58, 78):
            _place_building(b_idx, float(col_x), float(row_y), tall=(abs(col_x) >= 58))
            b_idx += 1

    car_tints = ["#FACC15", "#FFD166", "#FACC15", "#38BDF8", "#EF476F", "#FACC15", "#34D399", "#FB923C"]
    lanes = (-5.8, -2.0, 2.0, 5.8)
    for ci in range(34):
        lane_idx = ci % 4
        lane_x = lanes[lane_idx]
        cy = 6.0 + (ci // 4) * 15.5 + (lane_idx * 3.7)
        if car_templates:
            inst = duplicate_anchor_hierarchy(car_templates[ci % len(car_templates)], coll, f"S1_Car_{ci}")
            inst.location = (lane_x, cy, 0.05)
            inst.rotation_euler.z = 0.0 if lane_idx < 2 else math.pi
            _set_instance_tint(inst, car_tints[ci % len(car_tints)])
        else:
            _make_box(f"S1_FBCar_{ci}", (lane_x, cy, 0.7), (1.8, 3.6, 1.3), make_toon_mat(f"S1_CarM_{ci % 6}", car_tints[ci % 6], "#1E293B"), coll)


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 01 (F001-F072, hero_frame=54): Sunlit coastal metropolis + aerial view for 3x2 sheet."""
    coll = bpy.data.collections.new("Shot01_Skyline")
    scene.collection.children.link(coll)
    scene.render.use_freestyle = False
    enable_compositor_ink(scene, edge_min=0.56, edge_max=1.18, ink_opacity=0.50)

    _setup_world_and_sun(scene, coll)
    _build_warm_avenue_storefronts(coll)
    _build_coastal_avenue_and_city(coll, str(shot_cfg.get("assets_dir") or ""))

    target = bpy.data.objects.new("S1_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S1_CameraData")
    cam_data.clip_end = 1000.0
    cam_obj = bpy.data.objects.new("S1_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    cam_obj.location = (0.0, -8.0, 62.0)
    cam_obj.keyframe_insert(data_path="location", frame=1)
    target.location = (0.0, 64.0, 12.0)
    target.keyframe_insert(data_path="location", frame=1)
    cam_data.lens = 24.0
    cam_data.keyframe_insert(data_path="lens", frame=1)

    cam_obj.location = (0.0, 2.0, 11.5)
    cam_obj.keyframe_insert(data_path="location", frame=48)
    cam_obj.keyframe_insert(data_path="location", frame=54)
    cam_obj.keyframe_insert(data_path="location", frame=72)
    target.location = (0.0, 68.0, 11.0)
    target.keyframe_insert(data_path="location", frame=48)
    target.keyframe_insert(data_path="location", frame=54)
    target.keyframe_insert(data_path="location", frame=64)
    cam_data.lens = 25.0
    cam_data.keyframe_insert(data_path="lens", frame=48)
    cam_data.keyframe_insert(data_path="lens", frame=54)
    cam_data.keyframe_insert(data_path="lens", frame=72)

    target.location = (14.0, 68.0, 2.0)
    target.keyframe_insert(data_path="location", frame=72)
    set_key_interp(target, 64, interp="EXPO", easing="EASE_IN", data_path="location")

    return {
        "collection": coll,
        "camera": cam_obj,
        "target": target,
        "extra_views": [
            {"suffix": "aerial_dive", "camera": cam_obj, "frame": 1},
        ],
    }
