"""Shot 05 (Look-Dev Pass C) — Sunlit urban brick alley with slender green-hoodie Hero (+ logo) & slender crowd."""

from __future__ import annotations

import math
import random

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.asset_loader import discover_assets, import_model
from trailer30.core.character_rig import (
    HAIR_STYLES,
    create_character,
    resolve_default_logo_path,
    set_expression,
)
from trailer30.core.toon_materials import (
    add_outline,
    create_floating_level,
    hex_to_rgba,
    make_brick_toon_mat,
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


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("AlleyWorld")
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
        bg.inputs["Strength"].default_value = 0.45

        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.location = (40, 0)
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_rgba("#BAE6FD")
        ramp.color_ramp.elements[1].position = 0.6
        ramp.color_ramp.elements[1].color = hex_to_rgba("#38BDF8")

        sep = nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-180, 0)
        tex_coord = nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-380, 0)

        links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
        links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bg.inputs["Color"])
        links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Verified sun angle: casts crisp diagonal shadow across left half of alley (to X=-0.07), leaving Hero & right wall sunlit
    sun_data = bpy.data.lights.new("S5_Sun", type="SUN")
    sun_data.energy = 4.3
    sun_data.color = hex_to_rgba("#FFF5E0")[:3]
    sun_data.angle = math.radians(0.8)
    sun_obj = bpy.data.objects.new("S5_Sun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(26.0), 0.0, math.radians(-52.0))

    fill_data = bpy.data.lights.new("S5_SkyFill", type="AREA")
    fill_data.energy = 55.0
    fill_data.color = hex_to_rgba("#A5C8FF")[:3]
    fill_data.size = 9.0
    fill_obj = bpy.data.objects.new("S5_SkyFill", fill_data)
    coll.objects.link(fill_obj)
    fill_obj.location = (0.0, 4.0, 8.5)


def _build_alley_stage(coll: bpy.types.Collection) -> None:
    right_brick = make_brick_toon_mat("S5_RightBrick", "#DBC4A8", "#C8AF92", "#8E7763", scale=1.35)
    left_brick = make_brick_toon_mat("S5_LeftBrick", "#C5A898", "#B09182", "#785F55", scale=1.35)
    trim_mat = make_toon_mat("S5_Trim", "#E9DEC9", "#B4A490", threshold=0.38)
    asphalt_mat = make_toon_mat("S5_Asphalt", "#6B7C93", "#49576E", threshold=0.35)
    curb_mat = make_toon_mat("S5_Curb", "#E2E8F0", "#94A3B8", threshold=0.38)
    puddle_mat = make_toon_mat("S5_Puddle", "#8FD3FE", "#5AA9E6", threshold=0.35)
    box_mat = make_toon_mat("S5_Cardboard", "#C28D5E", "#8D5E38", threshold=0.36)
    tape_mat = make_toon_mat("S5_Tape", "#E7D2B3", "#B89E7A", threshold=0.40)
    iron_mat = make_toon_mat("S5_Iron", "#2B3445", "#161B26", threshold=0.42)
    win_glass = make_toon_mat("S5_WinGlass", "#7CC4F8", "#3B78B5", threshold=0.38)
    ac_mat = make_toon_mat("S5_ACUnit", "#E2E8F0", "#94A3B8", threshold=0.38)

    _make_box("S5_Ground", (0.0, 14.0, -0.15), (76.0, 62.0, 0.3), asphalt_mat, coll, outline=0.0)
    _make_box("S5_CurbStrip", (0.0, 6.4, 0.05), (18.0, 0.7, 0.12), curb_mat, coll, outline=0.014)

    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.85, depth=0.02, location=(-0.15, 3.1, 0.01))
    puddle = bpy.context.active_object
    puddle.name = "S5_AlleyPuddle"
    puddle.scale = (0.78, 1.85, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(puddle, coll)
    puddle.data.materials.append(puddle_mat)
    add_outline(puddle, thickness=0.010)

    # 7.5m walls (above top of frame, tuned so diagonal sunlight hits Hero & right wall cleanly)
    _make_box("S5_RightWall", (3.65, 1.4, 3.75), (1.4, 10.6, 7.5), right_brick, coll, outline=0.025)
    _make_box("S5_RightMolding", (2.94, 1.4, 7.35), (0.35, 10.8, 0.36), trim_mat, coll, outline=0.018)
    _make_box("S5_LeftWall", (-3.65, 1.4, 3.75), (1.4, 10.6, 7.5), left_brick, coll, outline=0.025)
    _make_box("S5_LeftMolding", (-2.94, 1.4, 7.35), (0.35, 10.8, 0.36), trim_mat, coll, outline=0.018)

    # Recessed non-Z-fighting windows on both alley walls
    for wy in (0.6, 3.8):
        for wz in (2.6, 5.1):
            _make_box(f"S5_RWinFrame_{wy}_{wz}", (2.90, wy, wz), (0.12, 1.40, 1.72), trim_mat, coll, outline=0.014)
            _make_box(f"S5_RWinGlass_{wy}_{wz}", (2.835, wy, wz), (0.03, 1.14, 1.46), win_glass, coll, outline=0.0)
            _make_box(f"S5_LWinFrame_{wy}_{wz}", (-2.90, wy, wz), (0.12, 1.40, 1.72), trim_mat, coll, outline=0.014)
            _make_box(f"S5_LWinGlass_{wy}_{wz}", (-2.835, wy, wz), (0.03, 1.14, 1.46), win_glass, coll, outline=0.0)

    # Fire escape balcony + diagonal ladder on left wall
    _make_box("S5_FireEscapeFloor", (-2.42, 3.5, 4.1), (1.05, 3.2, 0.12), iron_mat, coll, outline=0.012)
    _make_box("S5_FireEscapeRail", (-1.92, 3.5, 4.65), (0.08, 3.2, 0.08), iron_mat, coll, outline=0.010)
    ladder = _make_box("S5_FireLadder", (-2.15, 2.2, 2.95), (0.08, 0.35, 2.7), iron_mat, coll, outline=0.010)
    ladder.rotation_euler = (math.radians(24.0), 0.0, 0.0)

    # Exterior AC unit mounted on right wall
    _make_box("S5_ACUnit", (2.68, 4.8, 2.45), (0.48, 0.82, 0.58), ac_mat, coll, outline=0.014)

    # Overhead colorful laundry line across alley gap
    _make_box("S5_LaundryWire", (0.0, 4.4, 4.75), (5.9, 0.03, 0.03), iron_mat, coll, outline=0.0)
    flag_cols = ["#EF4444", "#FACC15", "#38BDF8", "#4ADE80", "#A855F7", "#FB923C"]
    for fi in range(6):
        fx = -2.0 + fi * 0.8
        f_mat = make_toon_mat(f"S5_Cloth_{fi}", flag_cols[fi], "#334155", threshold=0.38)
        _make_box(f"S5_LaundryCloth_{fi}", (fx, 4.4, 4.38), (0.48, 0.04, 0.62), f_mat, coll, outline=0.010)

    # Taped cardboard boxes on right foreground
    boxes = [
        ("S5_Box1", (2.25, 1.75, 0.33), (0.74, 0.68, 0.66), -7.0),
        ("S5_Box2", (2.20, 1.80, 0.90), (0.60, 0.56, 0.48), 9.0),
        ("S5_Box3", (2.32, 1.72, 1.32), (0.44, 0.42, 0.36), -14.0),
    ]
    for bname, loc, dims, rz in boxes:
        bx = _make_box(bname, loc, dims, box_mat, coll, outline=0.014)
        bx.rotation_euler = (0.0, 0.0, math.radians(rz))
        tape = _make_box(f"{bname}_Tape", (loc[0], loc[1], loc[2] + dims[2] * 0.505), (dims[0] * 0.95, dims[1] * 0.22, 0.012), tape_mat, coll, outline=0.0)
        tape.rotation_euler = (0.0, 0.0, math.radians(rz))


def _build_background_street(coll: bpy.types.Collection, assets_dir: str) -> None:
    """Line clean real Kenney commercial/skyscraper GLB buildings across the sunlit street beyond the alley mouth."""
    buckets = discover_assets(assets_dir) if assets_dir else {}
    bldg_pool = (buckets.get("apartments") or []) + (buckets.get("industrial") or []) + (buckets.get("skyscrapers") or [])

    target_heights = [17.0, 21.0, 15.5, 19.5, 18.0, 16.5]
    placed = 0
    cursor_x = -20.0

    for i in range(min(6, len(bldg_pool))):
        if cursor_x > 20.0:
            break
        res = import_model(
            bldg_pool[(i * 3) % len(bldg_pool)],
            coll,
            target_height=target_heights[i % len(target_heights)],
            normalize_ground=True,
            center_xy=True,
        )
        if res is None:
            continue
        anchor, _, bbox = res
        w = max(5.5, float(bbox.x))
        anchor.location = (cursor_x + w * 0.5, 22.0, 0.0)
        cursor_x += w + 0.8
        placed += 1

    if placed == 0:
        cols = [("#F4A261", "#B86D3B"), ("#60A5FA", "#2F6C96"), ("#F9C74F", "#BC9126"), ("#F28482", "#B85C5A")]
        for i, bx in enumerate((-15.0, -7.5, 0.0, 7.5, 15.0)):
            h = target_heights[i % len(target_heights)]
            lit, shd = cols[i % len(cols)]
            _make_box(f"S5_FallbackApt_{i}", (bx, 22.0, h * 0.5), (7.0, 6.5, h), make_toon_mat(f"S5_FBM_{i}", lit, shd), coll, outline=0.035)

    trunk_mat = make_toon_mat("S5_Trunk", "#8B5A3C", "#5C3A24", threshold=0.38)
    leaf_mat = make_toon_mat("S5_Leaf", "#4ADE80", "#16A34A", threshold=0.36)
    for idx, tx in enumerate((-6.5, -2.6, 2.9, 6.8)):
        bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.20, depth=1.9, location=(tx, 16.5, 0.95))
        tr = bpy.context.active_object
        tr.name = f"S5_TreeTrunk_{idx}"
        _link(tr, coll)
        tr.data.materials.append(trunk_mat)
        add_outline(tr, thickness=0.015)

        bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=10, radius=1.35, location=(tx, 16.5, 2.85))
        lf = bpy.context.active_object
        lf.name = f"S5_TreeCrown_{idx}"
        _link(lf, coll)
        lf.data.materials.append(leaf_mat)
        add_outline(lf, thickness=0.024)


def _build_slender_alley_crowd(coll: bpy.types.Collection, cam_obj: bpy.types.Object) -> list[dict]:
    """Build 27 slender, well-spaced crowd fans inside the sunlit alley mouth facing Hero & camera."""
    rng = random.Random(505)
    shirt_palette = [
        "#EF4444", "#3B82F6", "#F59E0B", "#14B8A6",
        "#8B5CF6", "#F97316", "#EC4899", "#22C55E", "#6366F1",
    ]
    pants_palette = ["#2E4A7D", "#334155", "#3F3F46", "#1E3A5F"]
    hair_palette = ["#1F1A17", "#4A2E1B", "#8D5524", "#D97706", "#374151"]
    shoe_palette = ["#334155", "#2563EB", "#D97706", "#0D9488", "#E11D48"]
    front_levels = ["72", "45", "18", "89", "31"]

    crowd: list[dict] = []
    rows = [
        (7.0, [-1.9, -1.0, -0.1, 0.85, 1.75]),
        (8.4, [-2.2, -1.35, -0.45, 0.45, 1.35, 2.15]),
        (9.9, [-2.0, -1.1, -0.2, 0.7, 1.6]),
        (11.5, [-2.3, -1.4, -0.5, 0.4, 1.3, 2.2]),
        (13.2, [-2.1, -1.15, -0.2, 0.75, 1.75]),
    ]

    idx = 0
    for r_i, (ry, xs) in enumerate(rows):
        for bx in xs:
            px = bx + rng.uniform(-0.15, 0.15)
            py = ry + rng.uniform(-0.20, 0.20)
            h = rng.uniform(1.18, 1.30)
            lvl = front_levels[idx] if (r_i == 0 and idx < len(front_levels)) else ""
            fan = create_character(
                name=f"S5_Fan_{idx:02d}",
                height=h,
                shirt_hex=shirt_palette[idx % len(shirt_palette)],
                pants_hex=pants_palette[idx % len(pants_palette)],
                hair_hex=hair_palette[idx % len(hair_palette)],
                level_text=lvl,
                hair_style=HAIR_STYLES[(idx + 1) % len(HAIR_STYLES)],
                has_glasses=(idx % 4 == 1),
                location=(px, py, 0.0),
                camera_obj=cam_obj,
                shoe_hex=shoe_palette[idx % len(shoe_palette)],
                has_hoodie=(idx % 2 == 0),
                single_expression="cheer" if idx % 3 != 2 else "happy",
            )
            fan["root"].rotation_euler.z = math.radians(rng.uniform(-12.0, 12.0))
            arm_raise = math.radians(rng.uniform(115.0, 155.0))
            fan["pivots"]["shoulder_l"].rotation_euler = (arm_raise, 0.0, math.radians(-18.0))
            fan["pivots"]["shoulder_r"].rotation_euler = (arm_raise * rng.uniform(0.7, 1.0), 0.0, math.radians(18.0))
            stride = math.radians(rng.uniform(-20.0, 20.0))
            fan["pivots"]["hip_l"].rotation_euler = (stride, 0.0, 0.0)
            fan["pivots"]["hip_r"].rotation_euler = (-stride, 0.0, 0.0)
            crowd.append(fan)
            idx += 1

    return crowd


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 05 (F565-F648, hero_frame=632): Sunlit brick alley confrontation."""
    coll = bpy.data.collections.new("Shot05_AlleyJump")
    scene.collection.children.link(coll)
    scene.render.use_freestyle = False

    _setup_world_and_sun(scene, coll)
    _build_alley_stage(coll)
    _build_background_street(coll, str(shot_cfg.get("assets_dir") or ""))

    target = bpy.data.objects.new("S5_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S5_CameraData")
    cam_obj = bpy.data.objects.new("S5_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    # Slender Main Character: Vibrant GREEN hoodie (#38C976) + kei_logo.png + slim blue jeans + charcoal/white sneakers
    logo_path = resolve_default_logo_path()
    hero = create_character(
        name="S5_Hero",
        height=1.26,
        shirt_hex="#38C976",
        pants_hex="#35507A",
        hair_hex="#1C1B20",
        skin_hex="#FFFFFF",
        level_text="",
        has_red_bracelet=True,
        hair_style="spiky_tuft",
        location=(0.30, 0.85, 0.0),
        camera_obj=cam_obj,
        shoe_hex="#2D3748",
        has_hoodie=True,
        logo_path=logo_path,
    )
    hero["root"].rotation_euler = (0.0, 0.0, math.pi)
    hero["pivots"]["shoulder_l"].rotation_euler = (math.radians(-12.0), 0.0, math.radians(-16.0))
    hero["pivots"]["shoulder_r"].rotation_euler = (math.radians(-12.0), 0.0, math.radians(16.0))
    set_expression(hero, "confident", 565)

    create_floating_level(
        "900",
        location=(0.30, 0.85, 1.48),
        color_hex="#FFFFFF",
        scale=0.38,
        camera_obj=cam_obj,
        name="S5_HeroLevel900",
        collection=coll,
    )

    hero["root"].location = (0.30, 0.15, 2.0)
    hero["root"].keyframe_insert(data_path="location", frame=565)
    hero["root"].location = (0.30, 0.85, 0.0)
    hero["root"].keyframe_insert(data_path="location", frame=598)
    hero["root"].keyframe_insert(data_path="location", frame=648)
    set_key_interp(hero["root"], 565, interp="BEZIER", easing="EASE_OUT", data_path="location")

    crowd = _build_slender_alley_crowd(coll, cam_obj)

    cam_obj.location = (0.35, -2.5, 1.22)
    cam_obj.keyframe_insert(data_path="location", frame=565)
    target.location = (0.15, 6.0, 2.0)
    target.keyframe_insert(data_path="location", frame=565)
    cam_data.lens = 28.0
    cam_data.keyframe_insert(data_path="lens", frame=565)

    cam_obj.location = (0.05, -1.95, 1.02)
    cam_obj.keyframe_insert(data_path="location", frame=605)
    cam_obj.keyframe_insert(data_path="location", frame=632)
    cam_obj.keyframe_insert(data_path="location", frame=648)
    target.location = (0.0, 9.2, 1.32)
    target.keyframe_insert(data_path="location", frame=605)
    target.keyframe_insert(data_path="location", frame=632)
    target.keyframe_insert(data_path="location", frame=648)
    cam_data.lens = 30.0
    cam_data.keyframe_insert(data_path="lens", frame=605)
    cam_data.keyframe_insert(data_path="lens", frame=632)
    cam_data.keyframe_insert(data_path="lens", frame=648)
    set_key_interp(cam_obj, 604, interp="CONSTANT", data_path="location")
    set_key_interp(target, 604, interp="CONSTANT", data_path="location")
    set_key_interp(cam_data, 604, interp="CONSTANT", data_path="lens")

    return {"collection": coll, "camera": cam_obj, "target": target, "hero": hero, "crowd": crowd}
