#!/usr/bin/env python3
"""Ticket 1 Blender v3 vertical-slice benchmark harness (headless CLI).

Usage:
    blender --background --python blender/ticket1_v3_vertical_slice.py -- --out /tmp/ticket1_out
    blender --background --python blender/ticket1_v3_vertical_slice.py -- --out /tmp/ticket1_out --assets-dir /path/to/glb_pack
"""

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import bpy
import gpu
from mathutils import Vector


SHOTS = [
    {
        "name": "01_skyline_dive",
        "location": (26.0, -30.0, 24.0),
        "target": (0.0, 0.0, 5.0),
        "lens": 28.0,
    },
    {
        "name": "02_crowd_street_chase",
        "location": (0.0, -14.0, 2.2),
        "target": (0.0, 4.0, 1.5),
        "lens": 32.0,
    },
    {
        "name": "03_balcony_splash_framing",
        "location": (9.5, -6.5, 7.2),
        "target": (-2.5, 3.0, 2.2),
        "lens": 45.0,
    },
    {
        "name": "04_freeze_frame_orbit",
        "location": (-8.0, -8.5, 3.6),
        "target": (0.0, 0.0, 1.8),
        "lens": 50.0,
    },
    {
        "name": "05_shockwave_push",
        "location": (0.0, -22.0, 10.5),
        "target": (0.0, 0.0, 1.5),
        "lens": 24.0,
    },
]


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Ticket 1 Blender v3 vertical-slice benchmark")
    parser.add_argument("--out", default="/tmp/ticket1_out", help="Output directory for PNG frames and metrics.json")
    parser.add_argument("--assets-dir", default="", help="Optional directory containing CC0 .glb assets (Kenney/Quaternius)")
    parser.add_argument("--crowd-count", type=int, default=500, help="Number of crowd instances for Geometry Nodes")
    parser.add_argument("--width", type=int, default=640, help="Render width in pixels")
    parser.add_argument("--height", type=int, default=360, help="Render height in pixels")
    return parser.parse_args(argv)


def detect_gpu_renderer() -> str:
    """Detect active GPU/OpenGL renderer string and log NVIDIA vs llvmpipe status."""
    renderer = "unknown"
    try:
        renderer = str(gpu.platform.renderer_get())
    except Exception as exc:
        renderer = f"unavailable ({exc})"

    lower = renderer.lower()
    if "nvidia" in lower:
        backend_kind = "NVIDIA_HARDWARE"
    elif "llvmpipe" in lower or "softpipe" in lower or "swrast" in lower:
        backend_kind = "MESA_LLVMPIPE_SOFTWARE"
    else:
        backend_kind = "OTHER"

    print(f"[GPU CHECK] backend_kind={backend_kind} renderer={renderer}")
    return renderer


def reset_scene() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    return scene


def configure_render_engine(scene: bpy.types.Scene, width: int, height: int) -> str:
    """Auto-detect valid EEVEE engine identifier across Blender 3.6, 4.x, and 5.x."""
    engine_enum = [item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items]
    if "BLENDER_EEVEE_NEXT" in engine_enum:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in engine_enum:
        scene.render.engine = "BLENDER_EEVEE"
    else:
        scene.render.engine = engine_enum[0]
    print(f"[ENGINE] Selected render engine={scene.render.engine} (available={engine_enum})")

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 8

    # Flat bright world sky for crisp cel-shaded silhouette readability
    world = bpy.data.worlds.new("ToonWorld")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background") if world.node_tree else None
    if bg:
        bg.inputs[0].default_value = (0.38, 0.56, 0.88, 1.0)
        bg.inputs[1].default_value = 0.85

    # Strong stylized key sun light
    sun_data = bpy.data.lights.new("KeySun", type="SUN")
    sun_data.energy = 3.5
    sun_data.angle = math.radians(1.2)
    sun_obj = bpy.data.objects.new("KeySun", sun_data)
    scene.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(48), math.radians(12), math.radians(-35))
    return scene.render.engine


def create_toon_material(name: str, shadow_rgba: tuple, mid_rgba: tuple, light_rgba: tuple) -> bpy.types.Material:
    """Universal toon shader: Diffuse BSDF -> Shader to RGB -> stepped ColorRamp."""
    mat = bpy.data.materials.new(name=name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (220, 0)
    ramp.color_ramp.interpolation = "CONSTANT"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.0
    elems[0].color = shadow_rgba
    elems[1].position = 0.32
    elems[1].color = mid_rgba
    hi = ramp.color_ramp.elements.new(0.68)
    hi.color = light_rgba

    s2rgb = nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (0, 0)

    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.location = (-220, 0)
    diffuse.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    links.new(diffuse.outputs["BSDF"], s2rgb.inputs["Shader"])
    links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], out.inputs["Surface"])
    return mat


def create_outline_material() -> bpy.types.Material:
    """Inverted-hull backface-culled black ink outline material."""
    mat = bpy.data.materials.new(name="ToonInkOutline")
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    mat.use_backface_culling = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (0.04, 0.04, 0.06, 1.0)
    emission.inputs["Strength"].default_value = 1.0
    links.new(emission.outputs["Emission"], out.inputs["Surface"])
    return mat


def apply_toon_and_outline(
    obj: bpy.types.Object,
    toon_mat: bpy.types.Material,
    outline_mat: bpy.types.Material,
    thickness: float = 0.035,
) -> None:
    if obj.type != "MESH" or not obj.data:
        return
    obj.data.materials.clear()
    obj.data.materials.append(toon_mat)
    obj.data.materials.append(outline_mat)

    mod = obj.modifiers.new(name="InvertedHullOutline", type="SOLIDIFY")
    mod.thickness = -abs(thickness)
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.material_offset = 1
    mod.use_rim = False


def make_box(name: str, location: tuple, scale: tuple, mat: bpy.types.Material, outline_mat: bpy.types.Material, outline: float = 0.03) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    apply_toon_and_outline(obj, mat, outline_mat, thickness=outline)
    return obj


def import_glb_assets(assets_dir: str, outline_mat: bpy.types.Material, fallback_mat: bpy.types.Material) -> list[bpy.types.Object]:
    """Optional hook to import CC0 .glb assets (e.g. Kenney / Quaternius packs)."""
    imported: list[bpy.types.Object] = []
    if not assets_dir:
        return imported
    root = Path(assets_dir)
    if not root.is_dir():
        print(f"[ASSETS] Warning: --assets-dir not found: {assets_dir}")
        return imported

    glb_files = sorted(root.rglob("*.glb"))
    if not glb_files:
        print(f"[ASSETS] No .glb files found in {assets_dir}; using procedural placeholders.")
        return imported

    print(f"[ASSETS] Importing {len(glb_files)} .glb file(s) from {assets_dir}")
    for idx, glb_path in enumerate(glb_files[:20]):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb_path))
        new_objs = [o for o in bpy.data.objects if o not in before]
        for o in new_objs:
            if o.type == "MESH":
                if not o.data.materials:
                    apply_toon_and_outline(o, fallback_mat, outline_mat, thickness=0.025)
                o.location.x += (idx - 2) * 3.5
                imported.append(o)
    return imported


def build_city_and_props(
    outline_mat: bpy.types.Material,
    road_mat: bpy.types.Material,
    bldg_mats: list[bpy.types.Material],
    accent_mat: bpy.types.Material,
) -> None:
    """Modular procedural city block + street props + hero balcony."""
    # Street plane & sidewalks
    make_box("StreetBase", (0.0, 0.0, -0.15), (70.0, 70.0, 0.3), road_mat, outline_mat, outline=0.01)
    make_box("SidewalkLeft", (-10.0, 0.0, 0.05), (8.0, 62.0, 0.2), accent_mat, outline_mat, outline=0.015)
    make_box("SidewalkRight", (10.0, 0.0, 0.05), (8.0, 62.0, 0.2), accent_mat, outline_mat, outline=0.015)

    # Modular city buildings on left and right corridors
    heights = [11.0, 16.5, 9.5, 19.0, 13.0, 15.0]
    for i, h in enumerate(heights):
        y = -20.0 + i * 8.0
        left_mat = bldg_mats[i % len(bldg_mats)]
        right_mat = bldg_mats[(i + 1) % len(bldg_mats)]
        make_box(f"Building_L_{i}", (-13.0, y, h * 0.5), (7.0, 6.2, h), left_mat, outline_mat, outline=0.045)
        make_box(f"Building_R_{i}", (13.0, y, (h * 0.85) * 0.5), (7.0, 6.2, h * 0.85), right_mat, outline_mat, outline=0.045)

    # Balcony slab for shot 03 framing
    make_box("HeroBalcony", (8.6, -4.0, 5.8), (3.4, 4.0, 0.35), accent_mat, outline_mat, outline=0.03)
    make_box("HeroBalconyRail", (7.0, -4.0, 6.4), (0.2, 4.0, 1.0), road_mat, outline_mat, outline=0.025)

    # Street props (lamp posts / bollards)
    for y in (-12.0, -4.0, 4.0, 12.0):
        make_box(f"LampPost_L_{y}", (-6.5, y, 2.2), (0.2, 0.2, 4.4), road_mat, outline_mat, outline=0.015)
        make_box(f"LampPost_R_{y}", (6.5, y, 2.2), (0.2, 0.2, 4.4), road_mat, outline_mat, outline=0.015)


def build_hero_blockout(hero_mat: bpy.types.Material, outline_mat: bpy.types.Material) -> bpy.types.Object:
    """Simple articulated character blockout with an armature rig."""
    arm_data = bpy.data.armatures.new("HeroRigData")
    arm_obj = bpy.data.objects.new("HeroRig", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    root_bone = arm_data.edit_bones.new("Root")
    root_bone.head = (0.0, 0.0, 0.0)
    root_bone.tail = (0.0, 0.0, 1.2)
    spine_bone = arm_data.edit_bones.new("Spine")
    spine_bone.head = (0.0, 0.0, 1.2)
    spine_bone.tail = (0.0, 0.0, 2.1)
    spine_bone.parent = root_bone
    bpy.ops.object.mode_set(mode="OBJECT")

    torso = make_box("HeroTorso", (0.0, 0.0, 1.45), (0.75, 0.45, 1.0), hero_mat, outline_mat, outline=0.03)
    torso.parent = arm_obj
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.35, location=(0.0, 0.0, 2.3))
    head = bpy.context.active_object
    head.name = "HeroHead"
    apply_toon_and_outline(head, hero_mat, outline_mat, thickness=0.025)
    head.parent = arm_obj
    return arm_obj


def build_crowd_geonodes(crowd_count: int, crowd_mat: bpy.types.Material, outline_mat: bpy.types.Material) -> bpy.types.Object:
    """500-instance stylized crowd via Geometry Nodes (Instance on Points)."""
    # Prototype mesh
    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.22, depth=1.35, location=(0.0, 0.0, -50.0))
    proto = bpy.context.active_object
    proto.name = "CrowdFanProto"
    apply_toon_and_outline(proto, crowd_mat, outline_mat, thickness=0.02)
    proto.hide_render = True
    proto.hide_viewport = True

    # Emitter grid covering the street corridor
    cols = max(1, int(math.sqrt(crowd_count)))
    rows = max(1, math.ceil(crowd_count / cols))
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=cols, y_subdivisions=rows, size=1.0, location=(0.0, 2.0, 0.68))
    emitter = bpy.context.active_object
    emitter.name = "CrowdEmitter500"
    emitter.scale = (11.5, 28.0, 1.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

    mod = emitter.modifiers.new(name="CrowdGeoNodes", type="NODES")
    node_group = bpy.data.node_groups.new("CrowdInstanceGraph", "GeometryNodeTree")
    mod.node_group = node_group

    # Blender 4.x interface API (fallback to legacy inputs/outputs if 3.x)
    if hasattr(node_group, "interface"):
        node_group.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        node_group.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    else:
        node_group.inputs.new("NodeSocketGeometry", "Geometry")
        node_group.outputs.new("NodeSocketGeometry", "Geometry")

    nodes = node_group.nodes
    links = node_group.links
    n_in = nodes.new("NodeGroupInput")
    n_in.location = (-400, 0)
    n_out = nodes.new("NodeGroupOutput")
    n_out.location = (420, 0)

    n_obj = nodes.new("GeometryNodeObjectInfo")
    n_obj.location = (-200, -180)
    n_obj.inputs["Object"].default_value = proto

    n_inst = nodes.new("GeometryNodeInstanceOnPoints")
    n_inst.location = (120, 0)

    links.new(n_in.outputs["Geometry"], n_inst.inputs["Points"])
    links.new(n_obj.outputs["Geometry"], n_inst.inputs["Instance"])
    links.new(n_inst.outputs["Instances"], n_out.inputs["Geometry"])
    return emitter


def point_camera_at(cam_obj: bpy.types.Object, target: tuple) -> None:
    direction = Vector(target) - cam_obj.location
    rot_quat = direction.to_track_quat("-Z", "Y")
    cam_obj.rotation_euler = rot_quat.to_euler()


def render_shots(scene: bpy.types.Scene, out_dir: Path) -> tuple[dict[str, float], list[str]]:
    cam_data = bpy.data.cameras.new("BenchmarkCamera")
    cam_obj = bpy.data.objects.new("BenchmarkCamera", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    shot_seconds: dict[str, float] = {}
    output_files: list[str] = []

    for shot in SHOTS:
        cam_data.lens = shot["lens"]
        cam_obj.location = Vector(shot["location"])
        point_camera_at(cam_obj, shot["target"])

        filename = f"{shot['name']}.png"
        filepath = out_dir / filename
        scene.render.filepath = str(filepath)

        t0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        elapsed = round(time.perf_counter() - t0, 4)

        shot_seconds[shot["name"]] = elapsed
        output_files.append(filename)
        print(f"[RENDER] {shot['name']} -> {filename} ({elapsed:.3f}s)")

    return shot_seconds, output_files


def main() -> None:
    args = parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    renderer = detect_gpu_renderer()
    scene = reset_scene()
    render_engine = configure_render_engine(scene, args.width, args.height)

    outline_mat = create_outline_material()
    road_mat = create_toon_material(
        "ToonRoad",
        (0.09, 0.10, 0.14, 1.0),
        (0.18, 0.20, 0.26, 1.0),
        (0.32, 0.35, 0.42, 1.0),
    )
    accent_mat = create_toon_material(
        "ToonAccent",
        (0.45, 0.43, 0.40, 1.0),
        (0.75, 0.72, 0.66, 1.0),
        (0.95, 0.92, 0.85, 1.0),
    )
    bldg_mats = [
        create_toon_material("ToonBldgBlue", (0.14, 0.22, 0.38, 1.0), (0.28, 0.45, 0.72, 1.0), (0.55, 0.72, 0.95, 1.0)),
        create_toon_material("ToonBldgWarm", (0.42, 0.20, 0.16, 1.0), (0.78, 0.38, 0.26, 1.0), (0.98, 0.65, 0.42, 1.0)),
        create_toon_material("ToonBldgTeal", (0.10, 0.30, 0.30, 1.0), (0.20, 0.60, 0.56, 1.0), (0.46, 0.86, 0.80, 1.0)),
    ]
    hero_mat = create_toon_material(
        "ToonHero",
        (0.55, 0.10, 0.16, 1.0),
        (0.92, 0.22, 0.26, 1.0),
        (1.00, 0.55, 0.45, 1.0),
    )
    crowd_mat = create_toon_material(
        "ToonCrowd",
        (0.28, 0.24, 0.08, 1.0),
        (0.75, 0.62, 0.16, 1.0),
        (0.98, 0.86, 0.34, 1.0),
    )

    import_glb_assets(args.assets_dir, outline_mat, accent_mat)
    build_city_and_props(outline_mat, road_mat, bldg_mats, accent_mat)
    build_hero_blockout(hero_mat, outline_mat)
    build_crowd_geonodes(args.crowd_count, crowd_mat, outline_mat)

    t_total = time.perf_counter()
    shot_seconds, output_files = render_shots(scene, out_dir)
    total_seconds = round(time.perf_counter() - t_total, 4)

    metrics = {
        "blender_version": bpy.app.version_string,
        "render_engine": render_engine,
        "gpu_renderer": renderer,
        "resolution": f"{args.width}x{args.height}",
        "crowd_count": args.crowd_count,
        "per_shot_render_seconds": shot_seconds,
        "total_render_seconds": total_seconds,
        "output_files": output_files,
    }
    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"[METRICS] Wrote {metrics_path} (total_render_seconds={total_seconds:.3f}s)")


if __name__ == "__main__":
    main()
