"""Shot 05 (Look-Dev Pass B) — Sunlit brick alley confrontation with chibi Hero & 65 chibi fans (F565-F648)."""

from __future__ import annotations

import math

import bpy

from trailer30.core.anim_helpers import animate_camera_look_at, set_key_interp
from trailer30.core.asset_loader import discover_assets, import_model
from trailer30.core.character_rig import create_character, set_expression
from trailer30.core.city_and_crowd import build_chibi_crowd, snap_turn_all
from trailer30.core.render_settings import enable_freestyle_ink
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


def _setup_world_and_sun(scene: bpy.types.Scene, coll: bpy.types.Collection) -> None:
    world = bpy.data.worlds.new("AlleyConfrontWorld")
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
        bg.inputs["Strength"].default_value = 0.65

        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.location = (40, 0)
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_rgba("#7DD3FC")
        ramp.color_ramp.elements[1].position = 0.65
        ramp.color_ramp.elements[1].color = hex_to_rgba("#38BDF8")

        sep = nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-180, 0)
        tex_coord = nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-380, 0)

        links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
        links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bg.inputs["Color"])
        links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm directional sun angled to cast a crisp diagonal shadow from left alley wall
    sun_data = bpy.data.lights.new("S5_Sun", type="SUN")
    sun_data.energy = 3.6
    sun_data.color = hex_to_rgba("#FFF7E6")[:3]
    sun_data.angle = math.radians(1.0)
    sun_obj = bpy.data.objects.new("S5_Sun", sun_data)
    coll.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(46.0), math.radians(12.0), math.radians(-52.0))

    # Soft cool blue-violet fill so shadows stay clean cool-blue, never black
    fill_data = bpy.data.lights.new("S5_CoolFill", type="AREA")
    fill_data.energy = 110.0
    fill_data.color = hex_to_rgba("#93C5FD")[:3]
    fill_data.size = 10.0
    fill_obj = bpy.data.objects.new("S5_CoolFill", fill_data)
    coll.objects.link(fill_obj)
    fill_obj.location = (0.0, 2.0, 7.5)
    fill_obj.rotation_euler = (math.radians(20.0), 0.0, 0.0)


def _build_alley_stage(coll: bpy.types.Collection) -> None:
    right_brick = make_brick_toon_mat("S5_RightBrick", "#F5A65B", "#C97A42", "#8C5332", scale=5.0)
    left_brick = make_brick_toon_mat("S5_LeftBrick", "#B8846F", "#825B54", "#59413D", scale=5.0)
    molding_mat = make_toon_mat("S5_Molding", "#E5D5C0", "#A69888", threshold=0.42)
    asphalt_mat = make_toon_mat("S5_Asphalt", "#64748B", "#475569", threshold=0.40)
    curb_mat = make_toon_mat("S5_Curb", "#E2E8F0", "#94A3B8", threshold=0.42)
    puddle_mat = make_toon_mat("S5_Puddle", "#93C5FD", "#60A5FA", threshold=0.35)
    box_mat = make_toon_mat("S5_Cardboard", "#A9744F", "#734B30", threshold=0.40)

    # Alley floor & far street ground
    _make_box("S5_Ground", (0.0, 14.0, -0.15), (72.0, 56.0, 0.3), asphalt_mat, coll, outline=0.0)
    # Sunlit curb strip at Y=6.8
    _make_box("S5_CurbStrip", (0.0, 6.8, 0.06), (14.0, 0.65, 0.14), curb_mat, coll, outline=0.015)

    # Subtle foreground light-blue puddle at (0.0, -0.9, 0.01)
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.95, depth=0.02, location=(0.0, -0.9, 0.01))
    puddle = bpy.context.active_object
    puddle.name = "S5_ForegroundPuddle"
    puddle.scale = (1.35, 0.65, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _link(puddle, coll)
    puddle.data.materials.append(puddle_mat)

    # Right warm sunlit brick wall (X=+3.1) with top trim molding
    _make_box("S5_RightWall", (3.65, 1.75, 4.8), (1.1, 11.5, 9.6), right_brick, coll, outline=0.03)
    _make_box("S5_RightMolding", (3.08, 1.75, 9.35), (0.36, 11.7, 0.42), molding_mat, coll, outline=0.02)

    # Left shaded brick corner casting diagonal shadow (X=-3.1)
    _make_box("S5_LeftWall", (-3.85, 1.2, 5.2), (1.5, 10.4, 10.4), left_brick, coll, outline=0.03)

    # 3 slightly offset stacked cardboard boxes at right foreground (2.1, 1.9, 0.0)
    b1 = _make_box("S5_Box1", (2.1, 1.9, 0.34), (0.78, 0.72, 0.68), box_mat, coll, outline=0.018)
    b1.rotation_euler = (0.0, 0.0, math.radians(-8.0))
    b2 = _make_box("S5_Box2", (2.05, 1.95, 0.94), (0.66, 0.60, 0.52), box_mat, coll, outline=0.018)
    b2.rotation_euler = (0.0, 0.0, math.radians(11.0))
    b3 = _make_box("S5_Box3", (2.18, 1.88, 1.39), (0.50, 0.46, 0.38), box_mat, coll, outline=0.016)
    b3.rotation_euler = (0.0, 0.0, math.radians(-16.0))


def _build_background_street(coll: bpy.types.Collection, assets_dir: str) -> None:
    """Line 4-6 real multi-story assets-v1 buildings shoulder-to-shoulder along Y=21.0."""
    buckets = discover_assets(assets_dir) if assets_dir else {}
    bldg_pool = (buckets.get("apartments") or []) + [
        p for p in (buckets.get("skyscrapers") or []) if p not in (buckets.get("apartments") or [])
    ]
    if not bldg_pool:
        bldg_pool = buckets.get("all_models") or []

    target_heights = [18.0, 22.0, 16.5, 20.5, 19.0, 17.5]
    placed = 0
    cursor_x = -19.0

    if bldg_pool:
        for i in range(min(6, len(bldg_pool))):
            if cursor_x > 20.0:
                break
            model_path = bldg_pool[(i * 2) % len(bldg_pool)]
            try:
                anchor, _, bbox = import_model(
                    model_path,
                    coll,
                    target_height=target_heights[i % len(target_heights)],
                    normalize_ground=True,
                    center_xy=True,
                )
                width = max(4.5, float(bbox.x))
                anchor.location = (cursor_x + width * 0.5, 21.5, 0.0)
                cursor_x += width + 0.6
                placed += 1
            except Exception as exc:
                print(f"[S5] Building import skipped ({model_path}): {exc}")

    if placed == 0:
        # Procedural fallback only if assets_dir is empty or failed
        colors = [("#F4A261", "#B86D3B"), ("#4EA8DE", "#2F6C96"), ("#E76F51", "#A4442C"), ("#F9C74F", "#BC9126")]
        for i, bx in enumerate((-15.0, -7.5, 0.0, 7.5, 15.0)):
            h = target_heights[i % len(target_heights)]
            lit, shd = colors[i % len(colors)]
            _make_box(f"S5_FallbackApt_{i}", (bx, 22.0, h * 0.5), (7.0, 6.5, h), make_toon_mat(f"S5_FBM_{i}", lit, shd), coll, outline=0.04)

    # Trees along Y=15.5 (imported if available, otherwise puffy stylized toon trees)
    tree_pool = buckets.get("trees") or []
    for idx, tx in enumerate((-9.0, -3.5, 4.8, 10.5)):
        imported_tree = False
        if tree_pool:
            try:
                t_anchor, _, _ = import_model(
                    tree_pool[idx % len(tree_pool)],
                    coll,
                    target_height=4.8,
                    normalize_ground=True,
                    center_xy=True,
                )
                t_anchor.location = (tx, 15.5, 0.0)
                imported_tree = True
            except Exception:
                pass
        if not imported_tree:
            trunk_mat = make_toon_mat("S5_Trunk", "#7C4A2D", "#4F2E1A", threshold=0.40)
            leaf_mat = make_toon_mat("S5_Leaf", "#66BB6A", "#2E7D32", threshold=0.40)
            bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.22, depth=2.0, location=(tx, 15.5, 1.0))
            tr = bpy.context.active_object
            tr.name = f"S5_TreeTrunk_{idx}"
            _link(tr, coll)
            tr.data.materials.append(trunk_mat)
            add_outline(tr, thickness=0.015)

            bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=10, radius=1.45, location=(tx, 15.5, 3.0))
            lf = bpy.context.active_object
            lf.name = f"S5_TreeCrown_{idx}"
            _link(lf, coll)
            lf.data.materials.append(leaf_mat)
            add_outline(lf, thickness=0.025)


def build_shot(scene: bpy.types.Scene, shot_cfg: dict) -> dict:
    """Build Shot 05 (F565-F648, hero_frame=632): Alley Confrontation look-dev."""
    coll = bpy.data.collections.new("Shot05_AlleyJump")
    scene.collection.children.link(coll)
    enable_freestyle_ink(scene, thickness=1.5, crease_angle_deg=130.0)
    _setup_world_and_sun(scene, coll)
    _build_alley_stage(coll)
    _build_background_street(coll, str(shot_cfg.get("assets_dir") or ""))

    # Camera + LookAt target (hero_frame=632 composition)
    target = bpy.data.objects.new("S5_CamTarget", None)
    coll.objects.link(target)
    cam_data = bpy.data.cameras.new("S5_CameraData")
    cam_obj = bpy.data.objects.new("S5_Camera", cam_data)
    coll.objects.link(cam_obj)
    scene.camera = cam_obj
    animate_camera_look_at(cam_obj, target)

    # Hero chibi (1.25m, yellow hoodie #FFC300, jeans #2B4C7E, red bracelet) facing +Y (away from camera)
    hero = create_character(
        name="S5_Hero",
        height=1.25,
        shirt_hex="#FFC300",
        pants_hex="#2B4C7E",
        hair_hex="#2D1E17",
        skin_hex="#FFFFFF",
        level_text="",
        has_red_bracelet=True,
        hair_style="spiky_tuft",
        location=(0.35, 0.8, 0.0),
        camera_obj=cam_obj,
    )
    hero["root"].rotation_euler = (0.0, 0.0, math.pi)
    hero["pivots"]["shoulder_l"].rotation_euler = (math.radians(-18.0), 0.0, math.radians(-26.0))
    hero["pivots"]["shoulder_r"].rotation_euler = (math.radians(-18.0), 0.0, math.radians(26.0))
    set_expression(hero, "confident", 565)

    # Crisp thick-outlined white 900 floating cleanly above Hero facing camera
    create_floating_level(
        "900",
        location=(0.35, 0.8, 1.62),
        color_hex="#FFFFFF",
        scale=0.46,
        camera_obj=cam_obj,
        name="S5_HeroLevel900",
        collection=coll,
    )

    # Hero quick landing hop into confrontation pose (settled by hero_frame 632)
    hero["root"].location = (0.35, 0.1, 2.2)
    hero["root"].keyframe_insert(data_path="location", frame=565)
    hero["root"].location = (0.35, 0.8, 0.0)
    hero["root"].keyframe_insert(data_path="location", frame=598)
    hero["root"].keyframe_insert(data_path="location", frame=648)
    set_key_interp(hero["root"], 565, interp="BEZIER", easing="EASE_OUT", data_path="location")

    # 65 dense real chibi fans surging across the sunlit alley mouth facing -Y directly toward Hero & camera
    crowd = build_chibi_crowd(
        name="S5_ChibiCrowd65",
        count=65,
        area_bounds=(-4.8, 2.6, 6.2, 14.0),
        mode="cheer",
        facing_deg=0.0,
        frame_start=565,
        frame_end=648,
        seed=505,
    )
    snap_turn_all(crowd, start_frame=621, end_frame=625, delta_deg=0.0)

    # Camera animation (hero_frame=632 locks exact Alley Confrontation framing)
    cam_obj.location = (0.4, -2.9, 1.25)
    cam_obj.keyframe_insert(data_path="location", frame=565)
    target.location = (0.2, 6.0, 2.2)
    target.keyframe_insert(data_path="location", frame=565)
    cam_data.lens = 28.0
    cam_data.keyframe_insert(data_path="lens", frame=565)

    cam_obj.location = (0.0, -2.5, 1.08)
    cam_obj.keyframe_insert(data_path="location", frame=605)
    cam_obj.keyframe_insert(data_path="location", frame=632)
    cam_obj.keyframe_insert(data_path="location", frame=648)
    target.location = (0.0, 9.5, 1.55)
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
