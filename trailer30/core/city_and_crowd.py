"""Modular cel-shaded city street builder and lightweight instanced crowd system."""

from __future__ import annotations

import math
import random

import bpy

from .toon_materials import add_outline, make_emission_mat, make_toon_mat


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

    # Road & sidewalks
    _make_box(f"{name}_Road", (0.0, 0.0, -0.15), (road_width, length, 0.3), road_mat, coll, outline=0.01)
    _make_box(f"{name}_Sidewalk_L", (-(half_road + 3.0), 0.0, 0.06), (6.0, length, 0.2), walk_mat, coll, outline=0.015)
    _make_box(f"{name}_Sidewalk_R", (half_road + 3.0, 0.0, 0.06), (6.0, length, 0.2), walk_mat, coll, outline=0.015)

    # Crosswalk stripes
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

    # Buildings with inset dark windows on both sides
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

            # Dark window strips facing the street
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

    # Lampposts
    for ly in (-18.0, -6.0, 6.0, 18.0):
        for side, sx in (("L", -1.0), ("R", 1.0)):
            lx = sx * (half_road + 0.7)
            _make_box(f"{name}_LampPole_{side}_{ly}", (lx, ly, 2.2), (0.18, 0.18, 4.4), pole_mat, coll, outline=0.012)
            _make_box(f"{name}_LampBulb_{side}_{ly}", (lx - sx * 0.35, ly, 4.35), (0.55, 0.35, 0.22), bulb_mat, coll, outline=0.0)

    billboard = None
    if include_billboard:
        bb_mat = make_emission_mat(f"{name}_BillboardGlow", "#38BDF8", strength=1.5)
        billboard = _make_box(f"{name}_Billboard", (0.0, half_len - 3.0, 9.5), (9.5, 0.4, 4.5), bb_mat, coll, outline=0.03)
        # Subtle pulse animation
        billboard.scale = (1.0, 1.0, 1.0)
        billboard.keyframe_insert(data_path="scale", frame=1)
        billboard.scale = (1.03, 1.0, 1.03)
        billboard.keyframe_insert(data_path="scale", frame=36)
        billboard.scale = (1.0, 1.0, 1.0)
        billboard.keyframe_insert(data_path="scale", frame=72)

    return {"collection": coll, "buildings": buildings, "billboard": billboard}


def build_crowd_instancer(
    name: str = "Crowd500",
    count: int = 500,
    area_bounds: tuple[float, float, float, float] = (-5.2, 5.2, -16.0, 16.0),
    mode: str = "cheer",
    facing_deg: float = 0.0,
    frame_start: int = 1,
    frame_end: int = 720,
    seed: int = 101,
) -> dict:
    """Lightweight crowd of 6 pre-colored low-poly fan variants with bounce/sprint animation."""
    rng = random.Random(seed)
    coll = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(coll)

    variant_colors = [
        ("#EF4444", "#991B1B"),
        ("#3B82F6", "#1E40AF"),
        ("#10B981", "#065F46"),
        ("#F59E0B", "#92400E"),
        ("#A855F7", "#6B21A8"),
        ("#EC4899", "#9D174D"),
    ]
    variant_meshes: list[bpy.types.Mesh] = []
    for vi, (lit, shd) in enumerate(variant_colors):
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.22, depth=1.15, location=(0.0, 0.0, -100.0))
        proto = bpy.context.active_object
        proto.name = f"{name}_VariantProto_{vi}"
        mat = make_toon_mat(f"{name}_FanMat_{vi}", lit, shd, threshold=0.42)
        proto.data.materials.clear()
        proto.data.materials.append(mat)
        add_outline(proto, thickness=0.015)
        variant_meshes.append(proto.data)
        bpy.data.objects.remove(proto, do_unlink=True)

    level_mat = make_emission_mat(f"{name}_LevelText", "#FFFFFF", strength=1.1)
    x_min, x_max, y_min, y_max = area_bounds
    agents: list[bpy.types.Object] = []

    base_rot_z = math.radians(facing_deg)
    step = 8 if mode == "cheer" else 6

    for i in range(int(count)):
        px = rng.uniform(x_min, x_max)
        py = rng.uniform(y_min, y_max)
        variant_mesh = variant_meshes[i % len(variant_meshes)]
        obj = bpy.data.objects.new(f"{name}_Fan_{i:03d}", variant_mesh)
        coll.objects.link(obj)
        obj.location = (px, py, 0.58)
        obj.rotation_euler = (0.0, 0.0, base_rot_z)
        agents.append(obj)

        # Frame-offset bounce or sprint keyframes (subset for ultra-fast scene build)
        phase = i % 12
        f0 = frame_start + phase
        amp = 0.22 if mode == "cheer" else 0.14
        stride = 0.0 if mode == "cheer" else -1.8
        for f in range(f0, min(frame_end, f0 + 48) + 1, step):
            k = ((f - f0) // step) % 2
            obj.location.z = 0.58 + (amp if k == 1 else 0.0)
            if stride != 0.0:
                obj.location.y = py + ((f - f0) / 48.0) * stride
            obj.keyframe_insert(data_path="location", frame=f)

        # Add floating level numbers to a sparse subset for readability + speed
        if i % 25 == 0:
            lvl_curve = bpy.data.curves.new(name=f"{name}_Lvl_{i:03d}", type="FONT")
            lvl_curve.body = str(rng.randint(1, 999))
            lvl_curve.align_x = "CENTER"
            lvl_curve.align_y = "CENTER"
            lvl_curve.materials.append(level_mat)
            lvl_obj = bpy.data.objects.new(f"{name}_LvlObj_{i:03d}", lvl_curve)
            coll.objects.link(lvl_obj)
            lvl_obj.parent = obj
            lvl_obj.location = (0.0, 0.0, 0.95)
            lvl_obj.scale = (0.32, 0.32, 0.32)

    return {"collection": coll, "agents": agents, "mode": mode, "facing_deg": facing_deg}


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
