"""Shot 05 (Look-Dev Pass E) — Detailed urban brick alley, shadowless front-fill lighting, unique-hair green-hoodie Hero, 42-fan diverse crowd + 3 verified close-up views."""

from __future__ import annotations

import math
import random

import bmesh
import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.asset_loader import discover_assets, duplicate_anchor_hierarchy, import_model
from trailer30.core.character_rig import (
    CROWD_HAIR_STYLES,
    create_character,
    resolve_default_logo_path,
    set_expression,
)
from trailer30.core.render_settings import enable_compositor_ink
from trailer30.core.toon_materials import (
    add_outline,
    create_floating_level,
    hex_to_rgba,
    make_brick_toon_mat,
    make_glass_toon_mat,
    make_puddle_mat,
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
    outline: float = 0.014,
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


def _make_organic_puddle(name: str, location: tuple[float, float, float], coll: bpy.types.Collection) -> bpy.types.Object:
    bm = bmesh.new()
    center = bm.verts.new((0.0, 0.0, 0.0))
    n = 32
    ring = []
    for i in range(n):
        th = (math.tau * i) / n
        mod = 1.0 + 0.22 * math.cos(2.0 * th - 0.5) + 0.14 * math.sin(3.0 * th + 0.4)
        x = 0.56 * mod * math.cos(th)
        y = 1.55 * mod * math.sin(th)
        ring.append(bm.verts.new((x, y, 0.0)))
    for i in range(n):
        bm.faces.new((center, ring[i], ring[(i + 1) % n]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    obj.location = location
    obj.rotation_euler.z = math.radians(-8.0)
    obj.data.materials.append(make_puddle_mat())
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    return obj


def _make_hanging_garment(name: str, loc: tuple[float, float, float], kind: str, mat: bpy.types.Material, coll: bpy.types.Collection) -> None:
    x, y, z = loc
    if kind == "shirt":
        _make_box(f"{name}_Body", (x, y, z), (0.44, 0.035, 0.56), mat, coll, outline=0.008)
        sl = _make_box(f"{name}_SL", (x - 0.28, y, z + 0.14), (0.20, 0.035, 0.22), mat, coll, outline=0.007)
        sl.rotation_euler = (0.0, math.radians(-24.0), 0.0)
        sr = _make_box(f"{name}_SR", (x + 0.28, y, z + 0.14), (0.20, 0.035, 0.22), mat, coll, outline=0.007)
        sr.rotation_euler = (0.0, math.radians(24.0), 0.0)
    else:
        _make_box(f"{name}_Waist", (x, y, z + 0.18), (0.42, 0.035, 0.20), mat, coll, outline=0.008)
        _make_box(f"{name}_LegL", (x - 0.11, y, z - 0.10), (0.17, 0.035, 0.44), mat, coll, outline=0.008)
        _make_box(f"{name}_LegR", (x + 0.11, y, z - 0.10), (0.17, 0.035, 0.44), mat, coll, outline=0.008)


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    setup_toon_sky_world(
        scene,
        name="AlleyWorld",
        horizon_hex="#E6F5FF",
        zenith_hex="#55AEF7",
        camera_strength=0.96,
        ambient_strength=0.14,
    )

    # Primary diagonal sun: casts crisp shadow across left half of alley while bathing Hero & right wall in warm sun
    sun_data = bpy.data.lights.new("S5_Sun", type="SUN")
    sun_data.energy = 4.5
    sun_data.color = hex_to_rgba("#FFF3DC")[:3]
    sun_data.angle = math.radians(0.8)
    sun_obj = bpy.data.objects.new("S5_Sun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(21.0), 0.0, math.radians(-48.0))

    # Shadowless horizontal front-fill sun: illuminates vertical -Y surfaces (Hero head/hoodie/logo & all 42 crowd faces)
    # with zero distance falloff while keeping asphalt cast shadows crisp (ground dot = 0.27 -> 0.18 < 0.35 threshold!)
    fill_data = bpy.data.lights.new("S5_FrontFillSun", type="SUN")
    fill_data.energy = 1.25
    fill_data.color = hex_to_rgba("#FFF9F0")[:3]
    if hasattr(fill_data, "use_shadow"):
        fill_data.use_shadow = False
    fill_obj = bpy.data.objects.new("S5_FrontFillSun", fill_data)
    coll.objects.link(fill_obj)
    fill_obj.rotation_euler = (math.radians(74.0), 0.0, math.radians(-22.0))


def _build_alley_stage(coll: bpy.types.Collection) -> None:
    right_brick = make_brick_toon_mat("S5_RightBrick", "#E8C6A3", "#D8B28E", "#B49176", scale=1.45)
    left_brick = make_brick_toon_mat("S5_LeftBrick", "#CCB1A4", "#B99D90", "#90776E", scale=1.45)
    trim_mat = make_toon_mat("S5_Trim", "#F0E6D6", "#C2B4A0", threshold=0.35, softness=0.10)
    shutter_mat = make_toon_mat("S5_TealShutter", "#1E9C7B", "#116954", threshold=0.35, softness=0.10)
    asphalt_mat = make_toon_mat("S5_Asphalt", "#75879E", "#4A5872", threshold=0.35, softness=0.10)
    curb_mat = make_toon_mat("S5_Curb", "#EAE4DA", "#BCB5A8", threshold=0.35, softness=0.10)
    box_mat = make_toon_mat("S5_Cardboard", "#C99667", "#966841", threshold=0.35, softness=0.10)
    tape_mat = make_toon_mat("S5_Tape", "#EBD8BC", "#C2AA88", threshold=0.38, softness=0.10)
    iron_mat = make_toon_mat("S5_RustIron", "#5E322C", "#361B18", threshold=0.38, softness=0.10)
    pipe_mat = make_toon_mat("S5_WallPipe", "#64748B", "#3B4758", threshold=0.36, softness=0.10)
    dumpster_mat = make_toon_mat("S5_Dumpster", "#4B6B4F", "#2D4532", threshold=0.35, softness=0.10)
    dump_rib_mat = make_toon_mat("S5_DumpRib", "#3C5740", "#223426", threshold=0.36, softness=0.10)
    win_glass = make_glass_toon_mat("S5_WinGlass", "#70B8F5", "#407EC0", "#E4F7FF", streak_scale=1.1)
    ac_mat = make_toon_mat("S5_ACUnit", "#E8EDF4", "#A0AEC0", threshold=0.35, softness=0.10)
    pot_mat = make_toon_mat("S5_TerracottaPot", "#D97742", "#9A4A22", threshold=0.36, softness=0.10)
    leaf_mat = make_toon_mat("S5_BalconyPlant", "#4ADE80", "#16A34A", threshold=0.35, softness=0.10)

    _make_box("S5_Ground", (0.0, 28.0, -0.15), (90.0, 120.0, 0.3), asphalt_mat, coll, outline=0.0)
    _make_box("S5_LeftCurb", (-2.68, 3.6, 0.05), (0.45, 13.5, 0.12), curb_mat, coll, outline=0.010)
    _make_box("S5_RightCurb", (2.68, 3.6, 0.05), (0.45, 13.5, 0.12), curb_mat, coll, outline=0.010)
    _make_box("S5_FarSidewalk", (0.0, 10.6, 0.05), (36.0, 1.4, 0.12), curb_mat, coll, outline=0.010)

    _make_organic_puddle("S5_AlleyPuddle", (-0.92, 2.55, 0.010), coll)

    _make_box("S5_RightWall", (3.65, 3.5, 4.3), (1.5, 13.0, 8.6), right_brick, coll, outline=0.018)
    _make_box("S5_RightMolding", (2.92, 3.5, 8.4), (0.36, 13.2, 0.38), trim_mat, coll, outline=0.014)
    _make_box("S5_LeftWall", (-3.65, 3.5, 4.3), (1.5, 13.0, 8.6), left_brick, coll, outline=0.018)
    _make_box("S5_LeftMolding", (-2.92, 3.5, 8.4), (0.36, 13.2, 0.38), trim_mat, coll, outline=0.014)

    for wy in (1.2, 5.2, 8.2):
        for wz in (2.5, 5.1):
            for side_name, wx, inward in (("R", 2.90, -1.0), ("L", -2.90, 1.0)):
                _make_box(f"S5_{side_name}WFrame_{wy}_{wz}", (wx, wy, wz), (0.14, 1.38, 1.66), trim_mat, coll, outline=0.010)
                _make_box(f"S5_{side_name}WGlass_{wy}_{wz}", (wx + inward * 0.075, wy, wz), (0.03, 1.12, 1.40), win_glass, coll, outline=0.0)
                _make_box(f"S5_{side_name}WMullH_{wy}_{wz}", (wx + inward * 0.095, wy, wz), (0.04, 1.18, 0.07), trim_mat, coll, outline=0.0)
                _make_box(f"S5_{side_name}WMullV_{wy}_{wz}", (wx + inward * 0.095, wy, wz), (0.04, 0.07, 1.46), trim_mat, coll, outline=0.0)
                _make_box(f"S5_{side_name}WSill_{wy}_{wz}", (wx + inward * 0.14, wy, wz - 0.86), (0.28, 1.56, 0.11), trim_mat, coll, outline=0.010)
                for sy in (-0.90, 0.90):
                    _make_box(f"S5_{side_name}Shut_{wy}_{wz}_{sy}", (wx + inward * 0.09, wy + sy, wz), (0.06, 0.38, 1.62), shutter_mat, coll, outline=0.008)

    for pname, px, py in (("S5_PipeL", -2.84, 3.3), ("S5_PipeR", 2.84, 6.8)):
        bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.06, depth=8.4, location=(px, py, 4.2))
        p_obj = bpy.context.active_object
        p_obj.name = pname
        _link(p_obj, coll)
        p_obj.data.materials.append(pipe_mat)
        add_outline(p_obj, thickness=0.008)

    for fz in (3.85, 6.45):
        _make_box(f"S5_FEFloor_{fz}", (-2.42, 5.2, fz), (0.98, 2.5, 0.10), iron_mat, coll, outline=0.008)
        _make_box(f"S5_FERailTop_{fz}", (-1.95, 5.2, fz + 0.65), (0.06, 2.5, 0.06), iron_mat, coll, outline=0.007)
        for pi in range(7):
            py = 4.05 + pi * 0.38
            _make_box(f"S5_FEPost_{fz}_{pi}", (-1.95, py, fz + 0.32), (0.04, 0.04, 0.65), iron_mat, coll, outline=0.0)
    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.16, depth=0.26, location=(-2.25, 4.35, 4.04))
    pot = bpy.context.active_object
    pot.name = "S5_BalcPot"
    _link(pot, coll)
    pot.data.materials.append(pot_mat)
    add_outline(pot, thickness=0.008)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.28, location=(-2.25, 4.35, 4.36))
    bush = bpy.context.active_object
    bush.name = "S5_BalcPlant"
    _link(bush, coll)
    bush.data.materials.append(leaf_mat)
    add_outline(bush, thickness=0.010)

    ladder = _make_box("S5_FireLadder", (-2.12, 3.35, 5.15), (0.07, 0.36, 3.0), iron_mat, coll, outline=0.008)
    ladder.rotation_euler = (math.radians(24.0), 0.0, 0.0)

    _make_box("S5_ACUnit", (2.64, 3.1, 3.45), (0.48, 0.86, 0.58), ac_mat, coll, outline=0.010)
    _make_box("S5_ACFan", (2.39, 3.1, 3.45), (0.04, 0.42, 0.42), iron_mat, coll, outline=0.0)
    for by in (2.78, 3.42):
        _make_box(f"S5_ACBrk_{by}", (2.66, by, 3.12), (0.44, 0.06, 0.08), iron_mat, coll, outline=0.0)

    _make_box("S5_DumpBody", (-2.12, 5.15, 0.52), (0.86, 1.48, 0.88), dumpster_mat, coll, outline=0.012)
    for ry in (4.65, 5.15, 5.65):
        _make_box(f"S5_DumpRib_{ry}", (-1.68, ry, 0.52), (0.06, 0.12, 0.84), dump_rib_mat, coll, outline=0.006)
    _make_box("S5_DumpRim", (-2.12, 5.15, 0.98), (0.94, 1.56, 0.08), dump_rib_mat, coll, outline=0.008)
    lid = _make_box("S5_DumpLid", (-2.12, 5.15, 1.07), (0.92, 1.54, 0.09), iron_mat, coll, outline=0.010)
    lid.rotation_euler = (0.0, math.radians(-10.0), 0.0)
    for wx in (-2.42, -1.82):
        for wy in (4.55, 5.75):
            bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.07, depth=0.06, location=(wx, wy, 0.07), rotation=(0.0, math.radians(90.0), 0.0))
            wh = bpy.context.active_object
            wh.name = f"S5_DumpWheel_{wx}_{wy}"
            _link(wh, coll)
            wh.data.materials.append(iron_mat)

    flag_cols = ["#EF4444", "#FACC15", "#38BDF8", "#4ADE80", "#A855F7", "#FB923C", "#F472B6"]
    for row_i, (ly, lz) in enumerate(((4.2, 4.75), (6.5, 5.25), (8.8, 5.75))):
        _make_box(f"S5_Wire_{row_i}", (0.0, ly, lz), (5.8, 0.025, 0.025), iron_mat, coll, outline=0.0)
        for fi in range(5):
            fx = -1.8 + fi * 0.90
            sag = -0.24 * (1.0 - ((fx / 2.2) ** 2))
            f_mat = make_toon_mat(f"S5_Cloth_{(fi + row_i * 2) % len(flag_cols)}", flag_cols[(fi + row_i * 2) % len(flag_cols)], "#334155", threshold=0.35, softness=0.10)
            kind = "shirt" if (fi + row_i) % 2 == 0 else "pants"
            _make_hanging_garment(f"S5_Garment_{row_i}_{fi}", (fx, ly, lz - 0.34 + sag), kind, f_mat, coll)

    boxes = [
        ("S5_Box1", (2.28, 1.55, 0.26), (0.58, 0.52, 0.52), -8.0),
        ("S5_Box2", (2.25, 1.60, 0.71), (0.46, 0.44, 0.38), 10.0),
    ]
    for bname, loc, dims, rz in boxes:
        bx = _make_box(bname, loc, dims, box_mat, coll, outline=0.010)
        bx.rotation_euler = (0.0, 0.0, math.radians(rz))
        tape = _make_box(f"{bname}_Tape", (loc[0], loc[1], loc[2] + dims[2] * 0.505), (dims[0] * 0.94, dims[1] * 0.20, 0.010), tape_mat, coll, outline=0.0)
        tape.rotation_euler = (0.0, 0.0, math.radians(rz))


def _build_open_skyline_backdrop(coll: bpy.types.Collection, assets_dir: str) -> None:
    buckets = discover_assets(assets_dir) if assets_dir else {}
    sky_pool = (buckets.get("skyscrapers") or []) + (buckets.get("apartments") or [])

    templates_coll = bpy.data.collections.new("S5_SkylineTemplates")
    bpy.context.scene.collection.children.link(templates_coll)

    templates: list[bpy.types.Object] = []
    for i, p in enumerate(sky_pool[:6]):
        res = import_model(p, templates_coll, target_height=28.0 + (i % 3) * 10.0, normalize_ground=True, center_xy=True)
        if res is not None:
            templates.append(res[0])

    templates_coll.hide_viewport = True
    templates_coll.hide_render = True

    placements = [
        (-19.5, 34.0, "#F6C596", 1.0),
        (19.5, 34.0, "#9AC7F5", 1.0),
        (-18.5, 54.0, "#F5D88E", 1.15),
        (18.5, 54.0, "#F2A68D", 1.15),
        (-20.0, 76.0, "#B9D4EA", 1.30),
        (20.0, 76.0, "#EED8BE", 1.30),
    ]
    for i, (bx, by, tint, smul) in enumerate(placements):
        if templates:
            inst = duplicate_anchor_hierarchy(templates[i % len(templates)], coll, f"S5_SkyBldg_{i}")
            inst.location = (bx, by, 0.0)
            inst.rotation_euler.z = math.radians(90.0 * (i % 4))
            inst.scale = (inst.scale.x * smul, inst.scale.y * smul, inst.scale.z * smul)
            _set_instance_tint(inst, tint)
        else:
            h = 30.0 * smul
            _make_box(f"S5_FBSky_{i}", (bx, by, h * 0.5), (8.0, 8.0, h), make_toon_mat(f"S5_FBS_{i}", tint, "#64748B", haze=True), coll, outline=0.0)


def _build_surging_alley_crowd(coll: bpy.types.Collection, cam_obj: bpy.types.Object) -> list[dict]:
    """Build 42 expressive slender fans surging wall-to-wall with 12 distinct hairstyles, varied colors, glasses & mustaches."""
    rng = random.Random(505)
    shirt_palette = [
        "#EF4444", "#3B82F6", "#F59E0B", "#14B8A6", "#8B5CF6",
        "#F97316", "#EC4899", "#22C55E", "#6366F1", "#EAB308", "#0EA5E9",
    ]
    pants_palette = ["#2E4A7D", "#334155", "#3F3F46", "#1E3A5F", "#475569"]
    hair_palette = [
        "#1A1A20", "#4A2E1B", "#7C4A26", "#C27829", "#E5E7EB",
        "#2B2D42", "#9A3412", "#6B4423", "#D4A373", "#374151",
    ]
    shoe_palette = ["#334155", "#2563EB", "#D97706", "#0D9488", "#E11D48", "#6D28D9"]
    staggered_levels = {1: "31", 4: "72", 7: "45", 10: "18"}

    crowd: list[dict] = []
    rows = [
        (5.7, [-0.85, 0.05, 0.95, 1.80]),
        (6.6, [-1.85, -1.05, -0.25, 0.55, 1.35, 2.05]),
        (7.6, [-2.15, -1.35, -0.55, 0.25, 1.05, 1.85]),
        (8.7, [-2.00, -1.20, -0.40, 0.40, 1.20, 2.00]),
        (9.9, [-2.20, -1.40, -0.60, 0.20, 1.00, 1.80, 2.35]),
        (11.2, [-2.05, -1.25, -0.45, 0.35, 1.15, 1.95]),
        (12.6, [-2.10, -1.30, -0.50, 0.30, 1.10, 1.90, 2.40]),
    ]

    idx = 0
    for ry, xs in rows:
        for bx in xs:
            px = bx + rng.uniform(-0.14, 0.14)
            py = ry + rng.uniform(-0.18, 0.18)
            h = rng.uniform(1.16, 1.33)
            lvl = staggered_levels.get(idx, "")
            h_style = CROWD_HAIR_STYLES[idx % len(CROWD_HAIR_STYLES)]
            h_color = hair_palette[(idx * 3 + 1) % len(hair_palette)]
            fan = create_character(
                name=f"S5_Fan_{idx:02d}",
                height=h,
                shirt_hex=shirt_palette[idx % len(shirt_palette)],
                pants_hex=pants_palette[idx % len(pants_palette)],
                hair_hex=h_color,
                level_text=lvl,
                hair_style=h_style,
                has_glasses=(idx % 4 == 1),
                location=(px, py, 0.0),
                camera_obj=cam_obj,
                shoe_hex=shoe_palette[idx % len(shoe_palette)],
                has_hoodie=(idx % 2 == 0),
                single_expression=("cheer", "happy", "shock")[idx % 3],
                hair_var=rng.uniform(-1.0, 1.0),
                has_mustache=(idx % 7 == 3),
                square_glasses=(idx % 8 == 5),
            )
            fan["root"].rotation_euler.z = math.radians(rng.uniform(-16.0, 16.0))
            fan["pivots"]["hip"].rotation_euler.x = math.radians(rng.uniform(7.0, 13.0))
            arm_l = math.radians(-rng.uniform(100.0, 150.0))
            arm_r = math.radians(-rng.uniform(80.0, 145.0))
            fan["pivots"]["shoulder_l"].rotation_euler = (arm_l, 0.0, math.radians(-16.0))
            fan["pivots"]["shoulder_r"].rotation_euler = (arm_r, 0.0, math.radians(16.0))
            fan["pivots"]["elbow_l"].rotation_euler = (math.radians(-24.0), 0.0, 0.0)
            fan["pivots"]["elbow_r"].rotation_euler = (math.radians(-24.0), 0.0, 0.0)
            stride = math.radians(rng.uniform(-28.0, 28.0))
            fan["pivots"]["hip_l"].rotation_euler = (stride, 0.0, 0.0)
            fan["pivots"]["hip_r"].rotation_euler = (-stride, 0.0, 0.0)
            fan["pivots"]["knee_l"].rotation_euler = (max(0.0, -stride * 0.75), 0.0, 0.0)
            fan["pivots"]["knee_r"].rotation_euler = (max(0.0, stride * 0.75), 0.0, 0.0)
            crowd.append(fan)
            idx += 1

    return crowd


def _build_hero_turnaround_stage(coll: bpy.types.Collection, logo_path) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Dedicated sunlit front-portrait & full-body turnaround mini-stage at X=48 for Panels 4 & 5."""
    sx = 48.0
    floor_mat = make_toon_mat("S5_StageFloor", "#DCE4EE", "#B0BCCB", threshold=0.36, softness=0.10)
    wall_mat = make_brick_toon_mat("S5_StageWall", "#EACAA6", "#D9B691", "#B59479", scale=1.45)

    _make_box("S5_TurnFloor", (sx, 0.0, -0.10), (8.0, 8.0, 0.2), floor_mat, coll, outline=0.0)
    _make_box("S5_TurnBackdrop", (sx, 2.4, 2.2), (8.0, 0.3, 4.4), wall_mat, coll, outline=0.0)

    hero_front = create_character(
        name="S5_HeroTurnaround",
        height=1.28,
        shirt_hex="#34D87A",
        pants_hex="#35507A",
        hair_hex="#1A1E2B",
        skin_hex="#FFFFFF",
        level_text="",
        has_red_bracelet=True,
        hair_style="hero_signature",
        location=(sx, 0.0, 0.0),
        shoe_hex="#2D3748",
        has_hoodie=True,
        logo_path=logo_path,
        single_expression="confident",
    )
    hero_front["root"].rotation_euler = (0.0, 0.0, math.radians(-16.0))
    hero_front["pivots"]["head"].rotation_euler = (0.0, 0.0, math.radians(10.0))
    hero_front["pivots"]["shoulder_l"].rotation_euler = (math.radians(-10.0), 0.0, math.radians(-10.0))
    hero_front["pivots"]["elbow_l"].rotation_euler = (math.radians(-18.0), 0.0, 0.0)
    hero_front["pivots"]["shoulder_r"].rotation_euler = (math.radians(8.0), 0.0, math.radians(12.0))
    hero_front["pivots"]["elbow_r"].rotation_euler = (math.radians(-22.0), 0.0, 0.0)

    # Panel 4 Camera: Verified framing Z=0.58..1.46m (chest kei_logo.png cleanly up past full windswept hair crest at 1.41m!)
    t_face = bpy.data.objects.new("S5_FaceCamTarget", None)
    coll.objects.link(t_face)
    t_face.location = (sx, 0.0, 1.02)
    cd_face = bpy.data.cameras.new("S5_FaceCamData")
    cd_face.lens = 45.0
    cam_face = bpy.data.objects.new("S5_FaceCam", cd_face)
    coll.objects.link(cam_face)
    cam_face.location = (sx - 0.22, -1.95, 1.06)
    animate_camera_look_at(cam_face, t_face)

    # Panel 5 Camera: Verified full-body framing Z=-0.18..1.58m (clean head-to-toe turnaround margins)
    t_full = bpy.data.objects.new("S5_FullCamTarget", None)
    coll.objects.link(t_full)
    t_full.location = (sx, 0.0, 0.70)
    cd_full = bpy.data.cameras.new("S5_FullCamData")
    cd_full.lens = 40.0
    cam_full = bpy.data.objects.new("S5_FullCam", cd_full)
    coll.objects.link(cam_full)
    cam_full.location = (sx - 0.52, -3.45, 0.78)
    animate_camera_look_at(cam_full, t_full)

    return cam_face, cam_full


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 05 (F565-F648, hero_frame=632) + 3 close-up inspection views for 3x2 look-dev sheet."""
    coll = bpy.data.collections.new("Shot05_AlleyJump")
    scene.collection.children.link(coll)
    scene.render.use_freestyle = False
    enable_compositor_ink(scene, edge_min=0.42, edge_max=0.95, ink_opacity=0.52)

    _setup_world_and_sun(scene, coll)
    _build_alley_stage(coll)
    _build_open_skyline_backdrop(coll, str(shot_cfg.get("assets_dir") or ""))

    target = bpy.data.objects.new("S5_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S5_CameraData")
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new("S5_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    logo_path = resolve_default_logo_path()
    hero = create_character(
        name="S5_Hero",
        height=1.28,
        shirt_hex="#34D87A",
        pants_hex="#35507A",
        hair_hex="#1A1E2B",
        skin_hex="#FFFFFF",
        level_text="",
        has_red_bracelet=True,
        hair_style="hero_signature",
        location=(0.42, 1.15, 0.0),
        camera_obj=cam_obj,
        shoe_hex="#2D3748",
        has_hoodie=True,
        logo_path=logo_path,
    )
    hero["root"].rotation_euler = (0.0, 0.0, math.radians(160.0))
    hero["pivots"]["hip"].location.z -= 0.025
    hero["pivots"]["hip"].rotation_euler = (math.radians(8.0), 0.0, 0.0)
    hero["pivots"]["head"].rotation_euler = (math.radians(-6.0), 0.0, math.radians(14.0))
    hero["pivots"]["shoulder_l"].rotation_euler = (math.radians(-22.0), 0.0, math.radians(-16.0))
    hero["pivots"]["elbow_l"].rotation_euler = (math.radians(-30.0), 0.0, 0.0)
    hero["pivots"]["shoulder_r"].rotation_euler = (math.radians(16.0), 0.0, math.radians(18.0))
    hero["pivots"]["elbow_r"].rotation_euler = (math.radians(-26.0), 0.0, 0.0)
    hero["pivots"]["hip_l"].rotation_euler = (math.radians(-16.0), 0.0, 0.0)
    hero["pivots"]["knee_l"].rotation_euler = (math.radians(16.0), 0.0, 0.0)
    hero["pivots"]["hip_r"].rotation_euler = (math.radians(14.0), 0.0, 0.0)
    hero["pivots"]["knee_r"].rotation_euler = (math.radians(14.0), 0.0, 0.0)
    set_expression(hero, "confident", 565)

    # Raised cleanly above windswept hair crest (crest peak ~1.41m -> badge at 1.66m)
    create_floating_level(
        "900",
        location=(0.42, 1.15, 1.66),
        color_hex="#FFFFFF",
        scale=0.35,
        camera_obj=cam_obj,
        name="S5_HeroLevel900",
        collection=coll,
    )

    hero["root"].location = (0.42, 0.35, 1.95)
    hero["root"].keyframe_insert(data_path="location", frame=565)
    hero["root"].location = (0.42, 1.15, 0.0)
    hero["root"].keyframe_insert(data_path="location", frame=598)
    hero["root"].keyframe_insert(data_path="location", frame=648)
    set_key_interp(hero["root"], 565, interp="BEZIER", easing="EASE_OUT", data_path="location")

    crowd = _build_surging_alley_crowd(coll, cam_obj)

    cam_face, cam_full = _build_hero_turnaround_stage(coll, logo_path)

    # Panel 6: Tight Crowd Hair & Expression Variety Close-Up
    t_crowd = bpy.data.objects.new("S5_CrowdCamTarget", None)
    coll.objects.link(t_crowd)
    t_crowd.location = (0.15, 7.2, 0.96)
    cd_crowd = bpy.data.cameras.new("S5_CrowdCamData")
    cd_crowd.lens = 36.0
    cam_crowd = bpy.data.objects.new("S5_CrowdCam", cd_crowd)
    coll.objects.link(cam_crowd)
    cam_crowd.location = (0.10, 3.15, 1.15)
    animate_camera_look_at(cam_crowd, t_crowd)

    cam_obj.location = (0.35, -2.4, 1.25)
    cam_obj.keyframe_insert(data_path="location", frame=565)
    target.location = (0.10, 7.0, 2.2)
    target.keyframe_insert(data_path="location", frame=565)
    cam_data.lens = 25.0
    cam_data.keyframe_insert(data_path="lens", frame=565)

    cam_obj.location = (-0.16, -1.68, 0.90)
    cam_obj.keyframe_insert(data_path="location", frame=605)
    cam_obj.keyframe_insert(data_path="location", frame=632)
    cam_obj.keyframe_insert(data_path="location", frame=648)
    target.location = (0.12, 10.2, 1.72)
    target.keyframe_insert(data_path="location", frame=605)
    target.keyframe_insert(data_path="location", frame=632)
    target.keyframe_insert(data_path="location", frame=648)
    cam_data.lens = 25.0
    cam_data.keyframe_insert(data_path="lens", frame=605)
    cam_data.keyframe_insert(data_path="lens", frame=632)
    cam_data.keyframe_insert(data_path="lens", frame=648)
    set_key_interp(cam_obj, 604, interp="CONSTANT", data_path="location")
    set_key_interp(target, 604, interp="CONSTANT", data_path="location")
    set_key_interp(cam_data, 604, interp="CONSTANT", data_path="lens")

    return {
        "collection": coll,
        "camera": cam_obj,
        "target": target,
        "hero": hero,
        "crowd": crowd,
        "extra_views": [
            {"suffix": "hero_face_closeup", "camera": cam_face, "frame": 632},
            {"suffix": "hero_fullbody_front", "camera": cam_full, "frame": 632},
            {"suffix": "crowd_variety_closeup", "camera": cam_crowd, "frame": 632},
        ],
    }
