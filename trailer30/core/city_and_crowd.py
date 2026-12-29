"""Modular cel-shaded city street, metropolis expansion, and real instanced chibi crowd."""

from __future__ import annotations

import math
import random

import bpy

from .asset_loader import import_model
from .character_rig import HAIR_STYLES, create_character, set_expression
from .toon_materials import add_outline, hex_to_rgba, make_emission_mat, make_toon_mat


def _link_to_collection(obj: bpy.types.Object, coll: bpy.types.Collection) -> None:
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
    _link_to_collection(obj, coll)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    if outline > 0:
        add_outline(obj, thickness=outline)
    return obj


def build_modular_city_street(
    name: str = "CityStreet",
    length: float = 56.0,
    road_width: float = 12.0,
    include_billboard: bool = True,
    seed: int = 42,
) -> dict:
    """Build colorful cel-shaded buildings with inset dark windows, road, crosswalks, sidewalks, lampposts."""
    rng = random.Random(seed)
    coll = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(coll)

    road_mat = make_toon_mat("City_Road", "#2D323E", "#1A1D26", threshold=0.42)
    walk_mat = make_toon_mat("City_Sidewalk", "#C9C5BD", "#918D86", threshold=0.45)
    stripe_mat = make_emission_mat("City_Stripe", "#F8FAFC", strength=0.9)
    win_mat = make_toon_mat("City_WindowDark", "#1F2937", "#0F172A", threshold=0.50)
    pole_mat = make_toon_mat("City_LampPole", "#374151", "#1F2937", threshold=0.45)
    bulb_mat = make_emission_mat("City_LampBulb", "#FEF08A", strength=1.8)

    palette = [
        ("#5B8DEF", "#355BA8"),
        ("#FF8A65", "#B84F32"),
        ("#4DB6AC", "#2A726B"),
        ("#FFD54F", "#B58E22"),
        ("#BA68C8", "#743980"),
        ("#81C784", "#467D49"),
    ]
    bldg_mats = [make_toon_mat(f"City_Bldg_{i}", lit, shd, threshold=0.40) for i, (lit, shd) in enumerate(palette)]

    half_len = length * 0.5
    half_road = road_width * 0.5

    _make_box(f"{name}_Road", (0.0, 0.0, -0.15), (road_width, length, 0.3), road_mat, coll, outline=0.01)
    _make_box(f"{name}_Sidewalk_L", (-(half_road + 3.0), 0.0, 0.06), (6.0, length, 0.2), walk_mat, coll, outline=0.015)
    _make_box(f"{name}_Sidewalk_R", (half_road + 3.0, 0.0, 0.06), (6.0, length, 0.2), walk_mat, coll, outline=0.015)

    for cy in (-12.0, 12.0):
        for sx in range(-4, 5):
            _make_box(
                f"{name}_Crosswalk_{cy}_{sx}",
                (sx * 1.15, cy, 0.015),
                (0.65, 2.8, 0.02),
                stripe_mat,
                coll,
                outline=0.0,
            )

    buildings = []
    y_cursor = -half_len + 4.5
    idx = 0
    while y_cursor < half_len - 2.0:
        b_depth = 6.2
        b_width = 6.8
        for side, sx in (("L", -1.0), ("R", 1.0)):
            b_h = rng.uniform(9.0, 20.0)
            bx = sx * (half_road + 6.4)
            mat = bldg_mats[(idx + (0 if side == "L" else 2)) % len(bldg_mats)]
            bldg = _make_box(
                f"{name}_Bldg_{side}_{idx}",
                (bx, y_cursor, b_h * 0.5),
                (b_width, b_depth, b_h),
                mat,
                coll,
                outline=0.04,
            )
            buildings.append(bldg)

            face_x = bx - sx * (b_width * 0.5 + 0.02)
            floors = max(2, int(b_h // 3.0))
            for fl in range(1, floors):
                wz = fl * 2.8
                for wy_off in (-1.6, 0.0, 1.6):
                    _make_box(
                        f"{name}_Win_{side}_{idx}_{fl}_{wy_off}",
                        (face_x, y_cursor + wy_off, wz),
                        (0.12, 1.05, 1.35),
                        win_mat,
                        coll,
                        outline=0.0,
                    )
        y_cursor += 7.8
        idx += 1

    for ly in (-18.0, -6.0, 6.0, 18.0):
        for side, sx in (("L", -1.0), ("R", 1.0)):
            lx = sx * (half_road + 0.7)
            _make_box(f"{name}_LampPole_{side}_{ly}", (lx, ly, 2.2), (0.18, 0.18, 4.4), pole_mat, coll, outline=0.012)
            _make_box(f"{name}_LampBulb_{side}_{ly}", (lx - sx * 0.35, ly, 4.35), (0.55, 0.35, 0.22), bulb_mat, coll, outline=0.0)

    billboard = None
    if include_billboard:
        bb_mat = make_emission_mat(f"{name}_BillboardGlow", "#38BDF8", strength=1.5)
        billboard = _make_box(f"{name}_Billboard", (0.0, half_len - 3.0, 9.5), (9.5, 0.4, 4.5), bb_mat, coll, outline=0.03)
        billboard.scale = (1.0, 1.0, 1.0)
        billboard.keyframe_insert(data_path="scale", frame=1)
        billboard.scale = (1.03, 1.0, 1.03)
        billboard.keyframe_insert(data_path="scale", frame=36)
        billboard.scale = (1.0, 1.0, 1.0)
        billboard.keyframe_insert(data_path="scale", frame=72)

    return {"collection": coll, "buildings": buildings, "billboard": billboard}


def build_chibi_crowd(
    name: str = "ChibiCrowd500",
    count: int = 500,
    area_bounds: tuple[float, float, float, float] = (-5.2, 5.2, -16.0, 16.0),
    mode: str = "cheer",
    facing_deg: float = 0.0,
    frame_start: int = 1,
    frame_end: int = 720,
    seed: int = 101,
) -> dict:
    """Build 6 real rounded chibi character templates and instance them organically."""
    rng = random.Random(seed)
    coll = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(coll)

    # Hidden collection container holding template source collections
    templates_root = bpy.data.collections.new(f"{name}_Templates")
    bpy.context.scene.collection.children.link(templates_root)

    shirt_palette = ["#EF4444", "#3B82F6", "#10B981", "#F59E0B", "#A855F7", "#EC4899"]
    hair_palette = ["#2D1E17", "#4A2C2A", "#1F2937", "#92400E", "#B45309", "#374151"]
    expr_cycle = ("cheer", "happy", "cheer", "happy", "confident", "cheer")

    template_colls: list[bpy.types.Collection] = []
    for vi in range(6):
        has_glasses = vi in (1, 4)  # ~33-35% wearing round black wire-frame glasses
        char = create_character(
            name=f"{name}_Tpl_{vi}",
            height=1.25,
            shirt_hex=shirt_palette[vi],
            pants_hex="#2B4C7E",
            hair_hex=hair_palette[vi],
            skin_hex="#FFFFFF",
            level_text="",
            hair_style=HAIR_STYLES[vi % len(HAIR_STYLES)],
            has_glasses=has_glasses,
            location=(0.0, 0.0, 0.0),
        )
        # Pose template cleanly for cheering or sprinting
        if mode == "cheer":
            char["pivots"]["shoulder_l"].rotation_euler = (math.radians(-145.0), 0.0, math.radians(-22.0))
            char["pivots"]["shoulder_r"].rotation_euler = (math.radians(-145.0), 0.0, math.radians(22.0))
            set_expression(char, expr_cycle[vi], frame_start)
        else:
            char["pivots"]["hip"].rotation_euler = (math.radians(-16.0), 0.0, 0.0)
            char["pivots"]["shoulder_l"].rotation_euler = (math.radians(-50.0), 0.0, 0.0)
            char["pivots"]["shoulder_r"].rotation_euler = (math.radians(40.0), 0.0, 0.0)
            set_expression(char, "cheer" if vi % 2 == 0 else "shock", frame_start)

        # Keep template collection out of direct camera view (instances still render!)
        tpl_coll = char["collection"]
        if tpl_coll.name in bpy.context.scene.collection.children:
            bpy.context.scene.collection.children.unlink(tpl_coll)
        templates_root.children.link(tpl_coll)
        template_colls.append(tpl_coll)

    # Exclude template container from active view layer so templates sit at origin invisibly
    vl_templates = bpy.context.view_layer.layer_collection.children.get(templates_root.name)
    if vl_templates is not None:
        vl_templates.exclude = True

    level_mat = make_emission_mat(f"{name}_LevelText", "#FFFFFF", strength=1.4)
    x_min, x_max, y_min, y_max = area_bounds
    agents: list[bpy.types.Object] = []

    base_rot_z = math.radians(facing_deg)
    step = 8 if mode == "cheer" else 6

    for i in range(int(count)):
        px = rng.uniform(x_min, x_max)
        py = rng.uniform(y_min, y_max)
        tpl_coll = template_colls[i % len(template_colls)]

        # Lightweight Collection Instance (zero duplicated mesh memory!)
        inst = bpy.data.objects.new(f"{name}_Chibi_{i:03d}", None)
        inst.instance_type = "COLLECTION"
        inst.instance_collection = tpl_coll
        coll.objects.link(inst)

        scale_jit = rng.uniform(0.90, 1.12)
        yaw_jit = math.radians(rng.uniform(-16.0, 16.0))
        inst.scale = (scale_jit, scale_jit, scale_jit)
        inst.location = (px, py, 0.0)
        inst.rotation_euler = (0.0, 0.0, base_rot_z + yaw_jit)
        agents.append(inst)

        # Frame-offset bounce or sprint keyframes (subset for fast scene build)
        phase = i % 12
        f0 = frame_start + phase
        amp = rng.uniform(0.16, 0.28) if mode == "cheer" else rng.uniform(0.10, 0.18)
        stride = 0.0 if mode == "cheer" else -1.8
        for f in range(f0, min(frame_end, f0 + 48) + 1, step):
            k = ((f - f0) // step) % 2
            inst.location.z = amp if k == 1 else 0.0
            if stride != 0.0:
                inst.location.y = py + ((f - f0) / 48.0) * stride
            inst.keyframe_insert(data_path="location", frame=f)

        # Sparse floating level numbers above chibi heads
        if i % 25 == 0:
            lvl_curve = bpy.data.curves.new(name=f"{name}_Lvl_{i:03d}", type="FONT")
            lvl_curve.body = str(rng.randint(1, 999))
            lvl_curve.align_x = "CENTER"
            lvl_curve.align_y = "CENTER"
            lvl_curve.extrude = 0.04
            lvl_curve.bevel_depth = 0.01
            lvl_curve.materials.append(level_mat)
            lvl_obj = bpy.data.objects.new(f"{name}_LvlObj_{i:03d}", lvl_curve)
            coll.objects.link(lvl_obj)
            lvl_obj.parent = inst
            lvl_obj.location = (0.0, 0.0, 1.55)
            lvl_obj.scale = (0.30, 0.30, 0.30)
            add_outline(lvl_obj, thickness=0.025)

    return {"collection": coll, "agents": agents, "mode": mode, "facing_deg": facing_deg}


# Backwards-compatible alias for existing shot scripts
build_crowd_instancer = build_chibi_crowd


def build_metropolis_expansion(
    base_collection: bpy.types.Collection,
    grid_radius: int = 3,
    tile_size: float = 48.0,
    skyscraper_pool: list[str] | None = None,
    seed: int = 77,
) -> dict:
    """Tile a base city collection with 90-deg variety, Central Park + pond, skyscrapers, ocean & hills."""
    rng = random.Random(seed)
    exp_coll = bpy.data.collections.new("MetropolisExpansion")
    bpy.context.scene.collection.children.link(exp_coll)

    # Park & pond tile coordinate (offset from center hero block)
    park_coord = (1, 1) if grid_radius >= 1 else None
    tiles: list[bpy.types.Object] = []

    for gx in range(-grid_radius, grid_radius + 1):
        for gy in range(-grid_radius, grid_radius + 1):
            if gx == 0 and gy == 0:
                continue  # Keep original hero city tile at origin
            tx = gx * tile_size
            ty = gy * tile_size

            if park_coord is not None and (gx, gy) == park_coord:
                grass_mat = make_toon_mat("Metro_ParkGrass", "#70C173", "#3D8B44", threshold=0.40)
                pond_mat = make_toon_mat("Metro_ParkPond", "#38BDF8", "#0284C7", threshold=0.42)
                _make_box("Metro_CentralPark", (tx, ty, 0.05), (tile_size * 0.92, tile_size * 0.92, 0.2), grass_mat, exp_coll, outline=0.015)
                bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=tile_size * 0.24, depth=0.14, location=(tx, ty, 0.14))
                pond = bpy.context.active_object
                pond.name = "Metro_ParkPond"
                _link_to_collection(pond, exp_coll)
                pond.data.materials.append(pond_mat)
                continue

            inst = bpy.data.objects.new(f"MetroTile_{gx}_{gy}", None)
            inst.instance_type = "COLLECTION"
            inst.instance_collection = base_collection
            inst.location = (tx, ty, 0.0)
            inst.rotation_euler = (0.0, 0.0, math.radians(90.0 * rng.randint(0, 3)))
            exp_coll.objects.link(inst)
            tiles.append(inst)

    # Scatter tall stylized glass skyscrapers (or imported skyscraper models) around the core
    glass_mats = [
        make_toon_mat("Metro_SkyBlue", "#60A5FA", "#2563EB", threshold=0.38),
        make_toon_mat("Metro_SkyCyan", "#38BDF8", "#0369A1", threshold=0.38),
        make_toon_mat("Metro_SkyMint", "#5EEAD4", "#0F766E", threshold=0.38),
    ]
    ring_radius = max(1.5, float(grid_radius) * 0.65) * tile_size
    for si in range(10):
        ang = (si / 10.0) * math.tau + rng.uniform(-0.15, 0.15)
        dist = ring_radius + rng.uniform(0.0, tile_size * 0.5)
        sx = math.cos(ang) * dist
        sy = math.sin(ang) * dist
        sh = rng.uniform(42.0, 82.0)

        imported = False
        if skyscraper_pool:
            try:
                model_path = skyscraper_pool[si % len(skyscraper_pool)]
                res = import_model(model_path, exp_coll, target_height=sh, normalize_ground=True)
                if res is not None:
                    anchor, _, _ = res
                    anchor.location.x = sx
                    anchor.location.y = sy
                    anchor.rotation_euler.z = math.radians(90.0 * rng.randint(0, 3))
                    imported = True
            except Exception as exc:
                print(f"[METRO] Skyscraper import fallback ({exc})")

        if not imported:
            _make_box(
                f"Metro_Skyscraper_{si}",
                (sx, sy, sh * 0.5),
                (rng.uniform(12.0, 18.0), rng.uniform(12.0, 18.0), sh),
                glass_mats[si % len(glass_mats)],
                exp_coll,
                outline=0.04,
            )

    # Wide bright-blue ocean plane
    ocean_mat = make_toon_mat("Metro_Ocean", "#38BDF8", "#0284C7", threshold=0.45)
    ocean_size = tile_size * (grid_radius * 2 + 12)
    bpy.ops.mesh.primitive_plane_add(size=ocean_size, location=(0.0, 0.0, -0.8))
    ocean = bpy.context.active_object
    ocean.name = "Metro_OceanPlane"
    _link_to_collection(ocean, exp_coll)
    ocean.data.materials.append(ocean_mat)

    # Distant hazy green hills around horizon
    hill_mat = make_toon_mat("Metro_Hills", "#86EFAC", "#4ADE80", threshold=0.45)
    hill_dist = tile_size * (grid_radius + 3.2)
    for hi in range(12):
        ang = (hi / 12.0) * math.tau
        hx = math.cos(ang) * hill_dist
        hy = math.sin(ang) * hill_dist
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=1.0, location=(hx, hy, -8.0))
        hill = bpy.context.active_object
        hill.name = f"Metro_Hill_{hi}"
        hill.scale = (rng.uniform(55.0, 95.0), rng.uniform(45.0, 80.0), rng.uniform(22.0, 44.0))
        _link_to_collection(hill, exp_coll)
        hill.data.materials.append(hill_mat)

    # Soft sky-blue horizon mist
    world = bpy.context.scene.world
    if world is not None and hasattr(world, "mist_settings"):
        world.mist_settings.use_mist = True
        world.mist_settings.start = tile_size * 1.4
        world.mist_settings.depth = tile_size * (grid_radius * 2 + 4.5)
        world.mist_settings.falloff = "QUADRATIC"

    return {"collection": exp_coll, "tiles": tiles, "ocean": ocean}


def snap_turn_all(
    crowd: dict,
    start_frame: int,
    end_frame: int,
    delta_deg: float = 180.0,
) -> None:
    """Keyframe a synchronized snap-turn across all agents in the crowd."""
    delta_rad = math.radians(delta_deg)
    for obj in crowd.get("agents", []):
        obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
        obj.rotation_euler.z += delta_rad
        obj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
