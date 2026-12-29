"""Shot 05 (Look-Dev Pass D) — Deep sunlit urban brick alley canyon, dynamic green-hoodie Hero (+ logo) & surging crowd."""

from __future__ import annotations

import math
import random

import bmesh
import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.asset_loader import discover_assets, duplicate_anchor_hierarchy, import_model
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
    outline: float = 0.018,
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
    """Create a smooth, organic kidney-shaped sky-tinted puddle (no black ring, crisp with raytracing off)."""
    bm = bmesh.new()
    center = bm.verts.new((0.0, 0.0, 0.0))
    n = 32
    ring = []
    for i in range(n):
        th = (math.tau * i) / n
        mod = 1.0 + 0.20 * math.cos(2.0 * th - 0.6) + 0.12 * math.sin(3.0 * th + 0.5)
        x = 0.68 * mod * math.cos(th)
        y = 1.75 * mod * math.sin(th)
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
    obj.rotation_euler.z = math.radians(-10.0)
    obj.data.materials.append(make_puddle_mat())
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    return obj


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    # Split sky world: vibrant sky for camera, low ambient (0.14) so diagonal alley cast shadow cuts crisply across asphalt!
    setup_toon_sky_world(
        scene,
        name="AlleyWorld",
        horizon_hex="#E0F2FE",
        zenith_hex="#55AEF7",
        camera_strength=0.95,
        ambient_strength=0.14,
    )

    # Verified diagonal sun: casts crisp shadow across left half of alley (to X=+0.31), bathing Hero (+0.45) & right wall in warm sun
    sun_data = bpy.data.lights.new("S5_Sun", type="SUN")
    sun_data.energy = 4.4
    sun_data.color = hex_to_rgba("#FFF4DF")[:3]
    sun_data.angle = math.radians(0.8)
    sun_obj = bpy.data.objects.new("S5_Sun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(24.0), 0.0, math.radians(-50.0))


def _build_alley_stage(coll: bpy.types.Collection) -> None:
    right_brick = make_brick_toon_mat("S5_RightBrick", "#E6C7A8", "#D8B593", "#B59479", scale=1.45)
    left_brick = make_brick_toon_mat("S5_LeftBrick", "#CBB3A8", "#BA9F94", "#927A72", scale=1.45)
    trim_mat = make_toon_mat("S5_Trim", "#ECE2D0", "#C0B29E", threshold=0.36, softness=0.10)
    asphalt_mat = make_toon_mat("S5_Asphalt", "#75879E", "#4A5872", threshold=0.35, softness=0.10)
    curb_mat = make_toon_mat("S5_Curb", "#E4DFD5", "#B5AEA2", threshold=0.36, softness=0.10)
    box_mat = make_toon_mat("S5_Cardboard", "#C99667", "#966841", threshold=0.35, softness=0.10)
    tape_mat = make_toon_mat("S5_Tape", "#EBD8BC", "#C2AA88", threshold=0.38, softness=0.10)
    iron_mat = make_toon_mat("S5_RustIron", "#6E352C", "#421D18", threshold=0.38, softness=0.10)
    dumpster_mat = make_toon_mat("S5_Dumpster", "#7C6234", "#4D3B1D", threshold=0.36, softness=0.10)
    win_glass = make_toon_mat("S5_WinGlass", "#89CAFA", "#4A85C0", threshold=0.36, softness=0.12)
    ac_mat = make_toon_mat("S5_ACUnit", "#E2E8F0", "#9AA8BA", threshold=0.36, softness=0.10)

    _make_box("S5_Ground", (0.0, 28.0, -0.15), (90.0, 120.0, 0.3), asphalt_mat, coll, outline=0.0)
    _make_box("S5_LeftCurb", (-2.68, 3.6, 0.05), (0.45, 13.5, 0.12), curb_mat, coll, outline=0.012)
    _make_box("S5_RightCurb", (2.68, 3.6, 0.05), (0.45, 13.5, 0.12), curb_mat, coll, outline=0.012)
    _make_box("S5_FarSidewalk", (0.0, 10.6, 0.05), (36.0, 1.4, 0.12), curb_mat, coll, outline=0.012)

    _make_organic_puddle("S5_AlleyPuddle", (-0.68, 2.75, 0.010), coll)

    _make_box("S5_RightWall", (3.65, 3.5, 4.7), (1.5, 13.0, 9.4), right_brick, coll, outline=0.022)
    _make_box("S5_RightMolding", (2.92, 3.5, 9.2), (0.36, 13.2, 0.38), trim_mat, coll, outline=0.016)
    _make_box("S5_LeftWall", (-3.65, 3.5, 4.7), (1.5, 13.0, 9.4), left_brick, coll, outline=0.022)
    _make_box("S5_LeftMolding", (-2.92, 3.5, 9.2), (0.36, 13.2, 0.38), trim_mat, coll, outline=0.016)

    for wy in (1.2, 5.2, 8.2):
        for wz in (2.5, 5.2):
            _make_box(f"S5_RWinFrame_{wy}_{wz}", (2.90, wy, wz), (0.12, 1.38, 1.68), trim_mat, coll, outline=0.012)
            _make_box(f"S5_RWinGlass_{wy}_{wz}", (2.835, wy, wz), (0.03, 1.12, 1.42), win_glass, coll, outline=0.0)
            _make_box(f"S5_LWinFrame_{wy}_{wz}", (-2.90, wy, wz), (0.12, 1.38, 1.68), trim_mat, coll, outline=0.012)
            _make_box(f"S5_LWinGlass_{wy}_{wz}", (-2.835, wy, wz), (0.03, 1.12, 1.42), win_glass, coll, outline=0.0)

    # Dark rust-iron fire escapes neatly placed on left wall (clear of windows)
    for fz in (3.85, 6.55):
        _make_box(f"S5_FEFloor_{fz}", (-2.42, 5.2, fz), (1.0, 2.4, 0.10), iron_mat, coll, outline=0.010)
        _make_box(f"S5_FERailTop_{fz}", (-1.94, 5.2, fz + 0.65), (0.06, 2.4, 0.06), iron_mat, coll, outline=0.008)
        for py in (4.1, 4.8, 5.6, 6.3):
            _make_box(f"S5_FEPost_{fz}_{py}", (-1.94, py, fz + 0.32), (0.05, 0.05, 0.65), iron_mat, coll, outline=0.0)
    ladder = _make_box("S5_FireLadder", (-2.12, 3.35, 5.2), (0.07, 0.36, 3.1), iron_mat, coll, outline=0.008)
    ladder.rotation_euler = (math.radians(24.0), 0.0, 0.0)

    # Exterior AC unit on right wall (matches video_1.mp4 00:28)
    _make_box("S5_ACUnit", (2.62, 3.1, 3.45), (0.50, 0.85, 0.60), ac_mat, coll, outline=0.012)
    _make_box("S5_ACFan", (2.36, 3.1, 3.45), (0.04, 0.44, 0.44), iron_mat, coll, outline=0.0)

    # Brown-olive alley dumpster resting cleanly clear of curb on left side (matches video_1.mp4 00:28)
    _make_box("S5_DumpsterBody", (-1.92, 4.4, 0.56), (0.98, 1.65, 1.12), dumpster_mat, coll, outline=0.016)
    lid = _make_box("S5_DumpsterLid", (-1.92, 4.4, 1.16), (1.05, 1.72, 0.12), iron_mat, coll, outline=0.012)
    lid.rotation_euler = (0.0, math.radians(-8.0), 0.0)

    # Three staggered overhead laundry strings across upper alley canyon (matches video_1.mp4 00:28-00:29)
    flag_cols = ["#EF4444", "#FACC15", "#38BDF8", "#4ADE80", "#A855F7", "#FB923C", "#F472B6"]
    for row_i, (ly, lz) in enumerate(((4.2, 4.85), (6.4, 5.35), (8.6, 5.85))):
        _make_box(f"S5_Wire_{row_i}", (0.0, ly, lz), (5.8, 0.03, 0.03), iron_mat, coll, outline=0.0)
        for fi in range(6):
            fx = -2.0 + fi * 0.80
            sag = -0.22 * (1.0 - ((fx / 2.2) ** 2))
            f_mat = make_toon_mat(f"S5_Cloth_{(fi + row_i * 2) % len(flag_cols)}", flag_cols[(fi + row_i * 2) % len(flag_cols)], "#334155", threshold=0.36, softness=0.10)
            _make_box(f"S5_Cloth_{row_i}_{fi}", (fx, ly, lz - 0.34 + sag), (0.46, 0.04, 0.58), f_mat, coll, outline=0.008)

    # Compact taped cardboard boxes tucked cleanly on right foreground
    boxes = [
        ("S5_Box1", (2.15, 1.65, 0.28), (0.62, 0.56, 0.56), -8.0),
        ("S5_Box2", (2.12, 1.70, 0.76), (0.50, 0.46, 0.42), 10.0),
    ]
    for bname, loc, dims, rz in boxes:
        bx = _make_box(bname, loc, dims, box_mat, coll, outline=0.012)
        bx.rotation_euler = (0.0, 0.0, math.radians(rz))
        tape = _make_box(f"{bname}_Tape", (loc[0], loc[1], loc[2] + dims[2] * 0.505), (dims[0] * 0.94, dims[1] * 0.20, 0.010), tape_mat, coll, outline=0.0)
        tape.rotation_euler = (0.0, 0.0, math.radians(rz))


def _build_open_skyline_backdrop(coll: bpy.types.Collection, assets_dir: str) -> None:
    """Keep center alley exit WIDE OPEN to bright sunlit sky, framed by warm/cool skyscrapers on flanks."""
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

    # Kept cleanly at |X| >= 13.0 so a crisp bright blue sky canyon ALWAYS shines down the center alley exit!
    placements = [
        (-14.5, 30.0, "#F6C596", 1.0),
        (14.5, 30.0, "#9AC7F5", 1.0),
        (-13.5, 48.0, "#F5D88E", 1.15),
        (13.5, 48.0, "#F2A68D", 1.15),
        (-13.0, 68.0, "#B9D4EA", 1.30),
        (13.0, 72.0, "#EED8BE", 1.30),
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
            _make_box(f"S5_FBSky_{i}", (bx, by, h * 0.5), (8.0, 8.0, h), make_toon_mat(f"S5_FBS_{i}", tint, "#64748B", haze=True), coll, outline=0.03)


def _build_surging_alley_crowd(coll: bpy.types.Collection, cam_obj: bpy.types.Object) -> list[dict]:
    """Build 30 expressive, slender fans surging forward with anatomically correct raised cheering arms & strides."""
    rng = random.Random(505)
    shirt_palette = [
        "#EF4444", "#3B82F6", "#F59E0B", "#14B8A6",
        "#8B5CF6", "#F97316", "#EC4899", "#22C55E", "#6366F1",
    ]
    pants_palette = ["#2E4A7D", "#334155", "#3F3F46", "#1E3A5F"]
    hair_palette = ["#1F1A17", "#4A2E1B", "#8D5524", "#D97706", "#374151"]
    shoe_palette = ["#334155", "#2563EB", "#D97706", "#0D9488", "#E11D48"]
    staggered_levels = {0: "31", 2: "45", 5: "72"}

    crowd: list[dict] = []
    rows = [
        (5.9, [-1.55, -0.55, 0.45, 1.45]),
        (7.1, [-2.05, -1.15, -0.25, 0.65, 1.55]),
        (8.4, [-1.95, -1.05, -0.15, 0.75, 1.65]),
        (9.8, [-2.15, -1.25, -0.35, 0.55, 1.45, 2.10]),
        (11.4, [-1.90, -0.95, 0.0, 0.95, 1.90]),
        (13.0, [-2.00, -1.00, 0.0, 1.00, 2.00]),
    ]

    idx = 0
    for ry, xs in rows:
        for bx in xs:
            px = bx + rng.uniform(-0.16, 0.16)
            py = ry + rng.uniform(-0.22, 0.22)
            h = rng.uniform(1.16, 1.32)
            lvl = staggered_levels.get(idx, "")
            fan = create_character(
                name=f"S5_Fan_{idx:02d}",
                height=h,
                shirt_hex=shirt_palette[idx % len(shirt_palette)],
                pants_hex=pants_palette[idx % len(pants_palette)],
                hair_hex=hair_palette[idx % len(hair_palette)],
                level_text=lvl,
                hair_style=HAIR_STYLES[(idx + 1) % len(HAIR_STYLES)],
                has_glasses=(idx % 3 == 1),
                location=(px, py, 0.0),
                camera_obj=cam_obj,
                shoe_hex=shoe_palette[idx % len(shoe_palette)],
                has_hoodie=(idx % 2 == 0),
                single_expression="cheer" if idx % 3 != 2 else "happy",
            )
            # Verified right-hand rule: NEGATIVE X raises arms forward/up; POSITIVE X leans torso forward & bends knees back
            fan["root"].rotation_euler.z = math.radians(rng.uniform(-16.0, 16.0))
            fan["pivots"]["hip"].rotation_euler.x = math.radians(rng.uniform(7.0, 13.0))
            arm_l = math.radians(-rng.uniform(105.0, 150.0))
            arm_r = math.radians(-rng.uniform(85.0, 145.0))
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


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 05 (F565-F648, hero_frame=632): Sunlit brick alley canyon confrontation."""
    coll = bpy.data.collections.new("Shot05_AlleyJump")
    scene.collection.children.link(coll)
    scene.render.use_freestyle = False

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

    # Slender Hero in vibrant emerald-green hoodie (#34CE74) + crisp curved kei_logo.png + athletic 3/4 stance
    logo_path = resolve_default_logo_path()
    hero = create_character(
        name="S5_Hero",
        height=1.28,
        shirt_hex="#34CE74",
        pants_hex="#35507A",
        hair_hex="#1C1B20",
        skin_hex="#FFFFFF",
        level_text="",
        has_red_bracelet=True,
        hair_style="spiky_tuft",
        location=(0.45, 1.15, 0.0),
        camera_obj=cam_obj,
        shoe_hex="#2D3748",
        has_hoodie=True,
        logo_path=logo_path,
    )
    # Verified right-hand rule: +8 deg hip leans Hero forward athletically; -16 deg hip_l steps forward; +knee bends back cleanly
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

    create_floating_level(
        "900",
        location=(0.45, 1.15, 1.52),
        color_hex="#FFFFFF",
        scale=0.38,
        camera_obj=cam_obj,
        name="S5_HeroLevel900",
        collection=coll,
    )

    hero["root"].location = (0.45, 0.35, 1.95)
    hero["root"].keyframe_insert(data_path="location", frame=565)
    hero["root"].location = (0.45, 1.15, 0.0)
    hero["root"].keyframe_insert(data_path="location", frame=598)
    hero["root"].keyframe_insert(data_path="location", frame=648)
    set_key_interp(hero["root"], 565, interp="BEZIER", easing="EASE_OUT", data_path="location")

    crowd = _build_surging_alley_crowd(coll, cam_obj)

    cam_obj.location = (0.35, -2.4, 1.25)
    cam_obj.keyframe_insert(data_path="location", frame=565)
    target.location = (0.10, 7.0, 2.2)
    target.keyframe_insert(data_path="location", frame=565)
    cam_data.lens = 26.0
    cam_data.keyframe_insert(data_path="lens", frame=565)

    # Frame 632: Low dynamic over-the-shoulder alley canyon shot
    cam_obj.location = (-0.05, -1.65, 0.96)
    cam_obj.keyframe_insert(data_path="location", frame=605)
    cam_obj.keyframe_insert(data_path="location", frame=632)
    cam_obj.keyframe_insert(data_path="location", frame=648)
    target.location = (0.05, 10.0, 1.65)
    target.keyframe_insert(data_path="location", frame=605)
    target.keyframe_insert(data_path="location", frame=632)
    target.keyframe_insert(data_path="location", frame=648)
    cam_data.lens = 26.0
    cam_data.keyframe_insert(data_path="lens", frame=605)
    cam_data.keyframe_insert(data_path="lens", frame=632)
    cam_data.keyframe_insert(data_path="lens", frame=648)
    set_key_interp(cam_obj, 604, interp="CONSTANT", data_path="location")
    set_key_interp(target, 604, interp="CONSTANT", data_path="location")
    set_key_interp(cam_data, 604, interp="CONSTANT", data_path="lens")

    return {"collection": coll, "camera": cam_obj, "target": target, "hero": hero, "crowd": crowd}
