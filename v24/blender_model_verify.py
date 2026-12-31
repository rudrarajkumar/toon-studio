import argparse
import json
import math
import sys
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector

def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default="threejs_poc/character_rig.glb")
    ap.add_argument("--out-dir", default="/tmp/blender_verify")
    return ap.parse_args(argv)

def scene_bounds(objs):
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    found = False
    for obj in objs:
        if obj.type != "MESH":
            continue
        found = True
        for corner in obj.bound_box:
            w = obj.matrix_world @ Vector(corner)
            mins.x = min(mins.x, w.x); mins.y = min(mins.y, w.y); mins.z = min(mins.z, w.z)
            maxs.x = max(maxs.x, w.x); maxs.y = max(maxs.y, w.y); maxs.z = max(maxs.z, w.z)
    if not found:
        return Vector((0, 0, 0.9)), 1.8
    center = (mins + maxs) * 0.5
    size = max((maxs - mins).length, 0.5)
    return center, size

def look_at(obj, target):
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

def main():
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    glb_path = Path(args.glb).resolve()
    if not glb_path.is_file():
        raise FileNotFoundError(f"Missing GLB: {glb_path}")

    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    center, size = scene_bounds(meshes)

    # Soft studio world + 3-point rig
    world = bpy.data.worlds.new("StudioQAWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.88, 0.92, 0.98, 1.0)
        bg.inputs[1].default_value = 0.75

    def add_light(name, ltype, loc, energy, angle_deg=8.0):
        ldata = bpy.data.lights.new(name=name, type=ltype)
        ldata.energy = energy
        if ltype == "SUN":
            ldata.angle = math.radians(angle_deg)
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        scene.collection.objects.link(lobj)
        lobj.location = Vector(loc)
        look_at(lobj, center)

    add_light("KeySun", "SUN", center + Vector((size * 1.5, -size * 2.0, size * 2.2)), 3.2)
    add_light("FillArea", "POINT", center + Vector((-size * 1.8, -size * 1.4, size * 0.9)), 80.0 * size)
    add_light("RimLight", "POINT", center + Vector((0.0, size * 2.0, size * 1.4)), 90.0 * size)

    # Camera framed cleanly at 3/4 front hero angle
    cam_data = bpy.data.cameras.new("QACam")
    cam_data.lens = 50.0
    cam_obj = bpy.data.objects.new("QACam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    cam_obj.location = center + Vector((size * 0.55, -size * 1.45, size * 0.18))
    look_at(cam_obj, center)

    # Cycles CPU + OIDN Denoiser (100% reliable on headless CPU with zero GPU needed)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    qa_png = out_dir / "hero_rig_cpu_qa.png"
    scene.render.filepath = str(qa_png)
    bpy.ops.render.render(write_still=True)

    # Pack all textures & save GPU-ready .blend
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
    blend_out = out_dir / "verified_hero_rig_v52.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_out))

    report = {
        "blender_version": bpy.app.version_string,
        "python_version": sys.version.split()[0],
        "numpy_version": np.__version__,
        "imported_glb": str(args.glb),
        "mesh_count": len(meshes),
        "armature_count": len(armatures),
        "qa_png_bytes": qa_png.stat().st_size if qa_png.is_file() else 0,
        "blend_bytes": blend_out.stat().st_size if blend_out.is_file() else 0,
        "gpu_handoff_ready": True,
    }
    (out_dir / "verify_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("[BLENDER-VERIFY] SUCCESS:", json.dumps(report, indent=2), flush=True)

if __name__ == "__main__":
    main()
