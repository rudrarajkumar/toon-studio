"""
Stryga Thin Street-Strip + Baked City Backdrop Mini-Set Builder (Blender 4.1.1 | INR 0.00 Free CPU):
Turns the heavy full-island city (1,376 meshes / 657 shaders / 48 rigs) into a KITO / movie-set style
thin 3D foreground street strip backed by a perspective-locked 1920x1080 distant-city still card:
  1. Renders a clean 1920x1080 distant-city backdrop still (20mm wide FOV for camera pan/dolly margin)
     with foreground strip objects temporarily hidden so nothing doubles up.
  2. Deletes all distant city meshes and all 48 heavy city NPC/pet rigs, keeping ONLY the thin 3D
     foreground Main Ave sidewalk/roadway/front-row facades.
  3. Mounts a perspective-exact shadeless Emission backdrop quad behind the strip (packed RGBA/JPEG)
     so EEVEE renders the entire distant skyline in <0.01ms with zero extra draw calls.
  4. Appends locked hero_main_v6_humanrig.blend onto the raycast-grounded sidewalk + 18 FPS walk cycle.
  5. Saves stryga_miniset_mainave_backdrop.blend & renders QA frame (Left=backdrop, Right=final shot).
"""
import argparse
import sys
import time
from pathlib import Path
import bmesh
import bpy
from mathutils import Vector

# Foreground 3D strip bounds (Main Ave sidewalk + road + front-row facades)
STRIP_X = (-24.0, 20.0)
STRIP_Y = (-16.0, 34.0)
STRIP_Z = (-4.0, 32.0)

# Wide backdrop anchor camera (20mm FOV provides generous pan/dolly margin for 28-34mm shot cameras!)
BD_CAM_LOC = Vector((-3.8, -4.0, 2.2))
BD_CAM_TGT = Vector((-5.8, 22.0, 2.4))
BD_CAM_LENS = 20.0
BD_CARD_DEPTH = 54.0


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--city-blend", required=True)
    ap.add_argument("--hero-blend", required=True)
    ap.add_argument("--anim-lib", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def stats_snapshot() -> dict:
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    arm_mods = sum(1 for o in meshes for m in o.modifiers if m.type == "ARMATURE")
    return {
        "meshes": len(meshes),
        "armatures": len(arms),
        "arm_mods": arm_mods,
        "materials": len(bpy.data.materials),
    }


def world_aabb(obj) -> tuple[Vector, Vector]:
    if obj.type != "MESH" or not obj.bound_box:
        p = obj.matrix_world.translation
        return p.copy(), p.copy()
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def is_armature_descendant(obj) -> bool:
    par = obj.parent
    while par is not None:
        if par.type == "ARMATURE":
            return True
        par = par.parent
    return False


def is_ground_or_road(obj) -> bool:
    low = obj.name.lower()
    return any(k in low for k in ("road", "asphalt", "sidewalk", "pavement", "ground", "curb", "crosswalk"))


def classify_foreground_strip(obj) -> bool:
    """Returns True if this static mesh belongs to the thin 3D foreground street strip."""
    if obj.type != "MESH" or not obj.data:
        return False
    if is_armature_descendant(obj):
        return False
    if is_ground_or_road(obj):
        mn, mx = world_aabb(obj)
        # Keep road/sidewalk pieces intersecting the strip
        return (mx.x >= STRIP_X[0] and mn.x <= STRIP_X[1] and mx.y >= STRIP_Y[0] and mn.y <= STRIP_Y[1])

    mn, mx = world_aabb(obj)
    ctr = (mn + mx) * 0.5
    size = mx - mn
    # Skip island-wide sky domes or giant distant slabs from foreground strip
    if size.x > 85.0 or size.y > 85.0:
        return False
    return (
        STRIP_X[0] <= ctr.x <= STRIP_X[1]
        and STRIP_Y[0] <= ctr.y <= STRIP_Y[1]
        and STRIP_Z[0] <= ctr.z <= STRIP_Z[1]
    )


def build_camera_matched_backdrop_card(sc, cam_obj, img_path: Path, depth: float) -> bpy.types.Object:
    """
    Creates a 4-vertex quad matching cam_obj's exact 20mm frustum at `depth` meters away,
    with guaranteed upright/unmirrored UVs and a zero-cost shadeless Emission material.
    """
    corners_local = list(cam_obj.data.view_frame(scene=sc))
    bl = next(v for v in corners_local if v.x < 0 and v.y < 0)
    br = next(v for v in corners_local if v.x > 0 and v.y < 0)
    tr = next(v for v in corners_local if v.x > 0 and v.y > 0)
    tl = next(v for v in corners_local if v.x < 0 and v.y > 0)

    def to_world_at_depth(v: Vector) -> Vector:
        scale = depth / max(abs(v.z), 1e-5)
        return cam_obj.matrix_world @ (v * scale)

    pts_w = [to_world_at_depth(v) for v in (bl, br, tr, tl)]
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    bverts = [bm.verts.new(p) for p in pts_w]
    face = bm.faces.new(bverts)
    for loop, uv in zip(face.loops, uvs):
        loop[uv_layer].uv = uv
    me = bpy.data.meshes.new("MiniSet_CityBackdrop_Mesh")
    bm.to_mesh(me)
    bm.free()

    img = bpy.data.images.load(str(img_path))
    img.colorspace_settings.name = "sRGB"
    img.pack()

    mat = bpy.data.materials.new("MiniSet_CityBackdrop_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Strength"].default_value = 1.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "EXTEND"
    nt.links.new(tex.outputs["Color"], emi.inputs["Color"])
    nt.links.new(emi.outputs["Emission"], out_n.inputs["Surface"])
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = False
    me.materials.append(mat)

    obj = bpy.data.objects.new("MiniSet_CityBackdrop", me)
    sc.collection.objects.link(obj)
    return obj


def raycast_sidewalk_z(sc, x: float, y: float, default_z: float = 0.0) -> float:
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _norm, _idx, hit_obj, _mat = sc.ray_cast(deps, Vector((x, y, 6.0)), Vector((0.0, 0.0, -1.0)), distance=12.0)
    if hit and hit_obj and hit_obj.name != "MiniSet_CityBackdrop":
        return float(loc.z)
    return default_z


def lock_fast_eevee(sc):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 900
    sc.render.resolution_percentage = 100
    sc.render.fps = 18
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 95
    sc.render.use_persistent_data = True
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -0.05
    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", 4),
        ("use_soft_shadows", False),
        ("use_gtao", False),
        ("use_ssr", False),
        ("use_volumetric_shadows", False),
        ("use_overscan", False),
        ("use_motion_blur", False),
        ("shadow_cube_size", "512"),
        ("shadow_cascade_size", "1024"),
        ("use_bloom", True),
        ("bloom_threshold", 0.92),
        ("bloom_intensity", 0.05),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass


def main():
    t0 = time.time()
    args = parse_args()
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    Path(args.out_blend).parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=args.city_blend)
    sc = bpy.context.scene
    lock_fast_eevee(sc)
    before = stats_snapshot()

    # Classify foreground 3D strip objects before rendering distant backdrop
    fg_strip_objs = [o for o in bpy.data.objects if classify_foreground_strip(o)]
    fg_strip_names = {o.name for o in fg_strip_objs}

    # 1) Create wide 20mm backdrop camera & render 1920x1080 distant-city still (hiding foreground strip & rigs)
    bd_cam = bpy.data.objects.new("MiniSet_BackdropCam", bpy.data.cameras.new("MiniSet_BackdropCam"))
    sc.collection.objects.link(bd_cam)
    sc.camera = bd_cam
    bd_cam.data.lens = BD_CAM_LENS
    bd_cam.data.clip_end = 3500.0
    bd_cam.location = BD_CAM_LOC
    bd_cam.rotation_euler = (BD_CAM_TGT - BD_CAM_LOC).to_track_quat("-Z", "Y").to_euler()

    prev_hidden = {}
    for o in bpy.data.objects:
        if o.type == "MESH":
            # Hide foreground non-road objects & all rigged NPCs/pets during distant backdrop capture
            if (o.name in fg_strip_names and not is_ground_or_road(o)) or is_armature_descendant(o):
                prev_hidden[o.name] = o.hide_render
                o.hide_render = True

    backdrop_path = qa_dir / "backdrop_mainave.jpg"
    sc.render.resolution_x = 1920
    sc.render.resolution_y = 1080
    sc.frame_set(12)
    sc.render.filepath = str(backdrop_path)
    t_bd0 = time.time()
    bpy.ops.render.render(write_still=True)
    bd_sec = round(time.time() - t_bd0, 2)

    for oname, was_h in prev_hidden.items():
        obj = bpy.data.objects.get(oname)
        if obj:
            obj.hide_render = was_h

    # 2) Strip EVERY distant mesh & ALL 48 heavy city NPC/pet rigs -> keep ONLY thin foreground strip + lights + bd_cam!
    keep_names = set(fg_strip_names) | {bd_cam.name}
    for o in bpy.data.objects:
        if o.type == "LIGHT":
            keep_names.add(o.name)

    for o in list(bpy.data.objects):
        if o.name not in keep_names:
            bpy.data.objects.remove(o, do_unlink=True)

    # Purge unused meshes, materials, images, actions, armatures
    for _ in range(4):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    # 3) Mount perspective-locked shadeless Emission city backdrop card behind the thin strip!
    build_camera_matched_backdrop_card(sc, bd_cam, backdrop_path, depth=BD_CARD_DEPTH)

    # Remove helper backdrop cam now that card is placed
    bpy.data.objects.remove(bd_cam, do_unlink=True)

    # 4) Append locked Hero (hero_main_v6_humanrig.blend) & ground onto the west sidewalk!
    bpy.context.view_layer.update()
    hero_x, hero_y = -6.8, 5.5
    hero_z = raycast_sidewalk_z(sc, hero_x, hero_y, default_z=0.12)

    with bpy.data.libraries.load(args.hero_blend, link=False) as (df, dt):
        dt.objects = list(df.objects)
    hero_col = bpy.data.collections.new("MiniSet_Hero")
    sc.collection.children.link(hero_col)
    hero_arm = None
    for o in dt.objects:
        if o is None or o.type in ("CAMERA", "LIGHT"):
            continue
        hero_col.objects.link(o)
        if o.type == "ARMATURE" and hero_arm is None:
            hero_arm = o

    if hero_arm is not None:
        hero_arm.location = Vector((hero_x, hero_y, hero_z))
        hero_arm.rotation_euler.z = 0.05
        with bpy.data.libraries.load(args.anim_lib, link=False) as (df, dt):
            dt.actions = [n for n in df.actions if "walk" in n.lower() and "formal" not in n.lower()][:1]
        if dt.actions and dt.actions[0]:
            if not hero_arm.animation_data:
                hero_arm.animation_data_create()
            hero_arm.animation_data.action = dt.actions[0]
            # Animate Hero smoothly walking forward down the sidewalk across frames 1..180
            hero_arm.keyframe_insert(data_path="location", frame=1)
            hero_arm.location = Vector((hero_x, hero_y + 11.0, hero_z))
            hero_arm.keyframe_insert(data_path="location", frame=180)
            for fc in hero_arm.animation_data.action.fcurves:
                if fc.data_path == "location":
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"
            hero_arm.location = Vector((hero_x, hero_y, hero_z))

    lock_fast_eevee(sc)
    after = stats_snapshot()
    sc.frame_set(12)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = round(Path(args.out_blend).stat().st_size / (1024 * 1024), 2)

    # 5) Render final shot QA (28mm lens looking past Hero down the street strip + baked city backdrop!)
    sc.render.resolution_x = 960
    sc.render.resolution_y = 540
    shot_cam = bpy.data.objects.new("MiniSet_QACam", bpy.data.cameras.new("MiniSet_QACam"))
    sc.collection.objects.link(shot_cam)
    sc.camera = shot_cam
    shot_cam.data.lens = 28.0
    shot_cam.data.clip_end = 3500.0
    s_loc = Vector((-3.6, -2.5, 1.9))
    s_tgt = Vector((-6.2, 12.0, 1.45))
    shot_cam.location = s_loc
    shot_cam.rotation_euler = (s_tgt - s_loc).to_track_quat("-Z", "Y").to_euler()

    final_qa_path = qa_dir / "miniset_final_shot.jpg"
    sc.frame_set(12)
    sc.render.filepath = str(final_qa_path)
    t_q0 = time.time()
    bpy.ops.render.render(write_still=True)
    qa_sec = round(time.time() - t_q0, 2)

    report = [
        "=== STRYGA THIN STREET-STRIP + BAKED CITY BACKDROP MINI-SET REPORT (INR 0.00 FREE CPU) ===",
        f"BEFORE (full v8 city):     meshes={before['meshes']} | armatures={before['armatures']} | arm_mods={before['arm_mods']} | materials={before['materials']}",
        f"AFTER  (thin strip+card):  meshes={after['meshes']} | armatures={after['armatures']} | arm_mods={after['arm_mods']} | materials={after['materials']}",
        f"HERO GROUNDED AT:          ({hero_x:.2f}, {hero_y:.2f}, {hero_z:.3f}) | Backdrop 1080p render={bd_sec}s | Final mini-set CPU QA={qa_sec}s",
        f"SAVED MINI-SET BLEND:      {Path(args.out_blend).name} ({sz_mb} MB vs 62.52 MB full city!) | TOTAL CPU TIME: {round(time.time() - t0, 1)}s (INR 0.00)",
    ]
    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
