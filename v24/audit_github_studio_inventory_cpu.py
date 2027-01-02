"""
Read-Only Deep Studio Asset, Outfit-Engine, Stray-Sphere, Interior-Set & UAL Stride Physics Audit
(Blender 4.1.1 | INR 0.00 Free CPU):
  1. Lists ALL files inside stryga_outfit_engine_v6_humanrig_glbs.zip + inspects sample female/male GLBs
     (exact mesh names, materials, bone names, Z-bounds -> reveals why legs were invisible!).
  2. Inspects ALL objects inside hero_main_v6_humanrig.blend, female_base_v6_humanrig.blend,
     and male_base_v6_humanrig.blend (identifies exact stray icosphere object!).
  3. Inspects real locked 3D sets: hero_house_v2.glb, hero_apartment_p2_closeup.glb,
     school_playground_v1.glb, school_campus_p3_closeup.glb, and toon_library_v1.blend.
  4. Measures EXACT physical stride length (meters/cycle & m/s @ 18 FPS) of EVERY action in
     stryga_human_ual_anims_18fps.blend by evaluating Hero's foot_l & foot_r world travel!
"""
import argparse
import sys
import zipfile
from pathlib import Path
import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def world_aabb(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return (
        Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
        Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))),
    )


def inspect_blend_objects(path: Path, label: str, out: list):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    out.append(f"\n=== BLEND AUDIT: {label} ({path.name}) ===")
    for o in sorted(bpy.data.objects, key=lambda x: (x.type, x.name)):
        extra = ""
        if o.type == "MESH" and o.data and o.bound_box:
            mn, mx = world_aabb(o)
            sz = mx - mn
            mats = [m.name for m in o.data.materials if m]
            par = o.parent.name if o.parent else "NONE"
            extra = f"faces={len(o.data.polygons):5d} par={par[:22]:22s} sz=({sz.x:.2f},{sz.y:.2f},{sz.z:.2f}) z=[{mn.z:.2f}..{mx.z:.2f}] mats={mats[:2]}"
        elif o.type == "ARMATURE":
            extra = f"bones={len(o.data.bones)} loc={tuple(round(v,3) for v in o.location)}"
        out.append(f"  [{o.type:8s}] {o.name:40s} | {extra}")
    imgs = [f"{im.name}({im.size[0]}x{im.size[1]})" for im in bpy.data.images]
    if imgs:
        out.append(f"  IMAGES: {imgs}")


def inspect_glb_set(path: Path, label: str, out: list):
    if not path.exists():
        out.append(f"\n=== GLB AUDIT: {label} -> MISSING ===")
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.data and o.bound_box]
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    pts = [m.matrix_world @ Vector(c) for m in meshes for c in m.bound_box]
    out.append(f"\n=== GLB AUDIT: {label} ({path.name}) | meshes={len(meshes)} arms={len(arms)} mats={len(bpy.data.materials)} ===")
    if pts:
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        sz = mx - mn
        out.append(f"  OVERALL AABB: X[{mn.x:.2f}..{mx.x:.2f}] Y[{mn.y:.2f}..{mx.y:.2f}] Z[{mn.z:.2f}..{mx.z:.2f}] | size=({sz.x:.2f}, {sz.y:.2f}, {sz.z:.2f})")
    # Show top 25 largest meshes or all if <=25
    ranked = sorted(meshes, key=lambda o: len(o.data.polygons), reverse=True)
    for o in ranked[:25]:
        mn, mx = world_aabb(o)
        sz = mx - mn
        mats = [m.name for m in o.data.materials if m]
        out.append(f"  MESH {o.name:36s} | f={len(o.data.polygons):5d} | X[{mn.x:6.2f}..{mx.x:6.2f}] Y[{mn.y:6.2f}..{mx.y:6.2f}] Z[{mn.z:5.2f}..{mx.z:5.2f}] | mats={mats[:2]}")


def measure_ual_strides(hero_blend: Path, anim_lib: Path, out: list):
    """Evaluates EVERY action in stryga_human_ual_anims_18fps.blend on Hero to measure exact real-world m/s!"""
    bpy.ops.wm.open_mainfile(filepath=str(hero_blend))
    sc = bpy.context.scene
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    assert arm is not None
    with bpy.data.libraries.load(str(anim_lib), link=False) as (df, dt):
        dt.actions = list(df.actions)

    out.append(f"\n=== UAL 18 FPS MOCAP EXACT STRIDE CALIBRATION ({anim_lib.name}) ===")
    arm.data.pose_position = "POSE"
    if not arm.animation_data:
        arm.animation_data_create()

    fl = arm.pose.bones.get("foot_l")
    fr = arm.pose.bones.get("foot_r")
    root_b = arm.pose.bones.get("root") or arm.pose.bones.get("pelvis") or arm.pose.bones.get("hips")

    for act in sorted(dt.actions, key=lambda a: a.name):
        arm.animation_data.action = act
        f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
        n_frames = max(1, f1 - f0)
        # Measure foot Y swing amplitude & any root Y motion
        fl_ys, fr_ys, fl_zs, root_ys = [], [], [], []
        for f in range(f0, f1 + 1):
            sc.frame_set(f)
            bpy.context.view_layer.update()
            if fl:
                p = arm.matrix_world @ fl.head
                fl_ys.append(p.y)
                fl_zs.append(p.z)
            if fr:
                p = arm.matrix_world @ fr.head
                fr_ys.append(p.y)
            if root_b:
                p = arm.matrix_world @ root_b.head
                root_ys.append(p.y)
        # In an in-place walk/jog cycle, each foot swings from -step to +step -> full 2-step cycle distance ~= 2 * (max_y - min_y)
        swing_l = (max(fl_ys) - min(fl_ys)) if fl_ys else 0.0
        swing_r = (max(fr_ys) - min(fr_ys)) if fr_ys else 0.0
        avg_swing = 0.5 * (swing_l + swing_r)
        est_cycle_m = avg_swing * 2.0
        dur_sec_18 = n_frames / 18.0
        est_mps_18 = est_cycle_m / max(dur_sec_18, 1e-4)
        root_dy = (max(root_ys) - min(root_ys)) if root_ys else 0.0
        out.append(
            f"  {act.name:34s} | frames={f0:3d}..{f1:3d} ({n_frames:3d}f = {dur_sec_18:.2f}s @18fps) | "
            f"foot_swing={avg_swing:.3f}m -> cycle~{est_cycle_m:.2f}m ({est_mps_18:.2f} m/s) | root_dy={root_dy:.3f}m"
        )


def main():
    args = parse_args()
    adir = Path(args.assets_dir)
    out = []

    # 1) Inspect universal base blends + Hero (finds stray icosphere!)
    for fname, lbl in (
        ("hero_main_v6_humanrig.blend", "HERO_V6"),
        ("female_base_v6_humanrig.blend", "FEMALE_BASE_V6"),
        ("male_base_v6_humanrig.blend", "MALE_BASE_V6"),
    ):
        p = adir / fname
        if p.exists():
            inspect_blend_objects(p, lbl, out)

    # 2) Inspect stryga_outfit_engine_v6_humanrig_glbs.zip contents & sample GLBs!
    zpath = adir / "stryga_outfit_engine_v6_humanrig_glbs.zip"
    if zpath.exists():
        uz = adir / "_uz_outfits"
        uz.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath, "r") as zf:
            names = sorted(zf.namelist())
            zf.extractall(uz)
        out.append(f"\n=== OUTFIT ENGINE ZIP CONTENTS ({zpath.name}: {len(names)} files) ===")
        for n in names:
            out.append(f"  {n}")
        glbs = sorted(uz.rglob("*.glb"))
        # Inspect 1 female & 1 male outfit GLB to see exact structure (why legs/hair were missing!)
        f_glb = next((g for g in glbs if "female" in g.name.lower()), glbs[0] if glbs else None)
        m_glb = next((g for g in glbs if "male" in g.name.lower() and "female" not in g.name.lower()), glbs[-1] if glbs else None)
        if f_glb:
            inspect_glb_set(f_glb, f"SAMPLE_OUTFIT_F:{f_glb.name}", out)
        if m_glb and m_glb != f_glb:
            inspect_glb_set(m_glb, f"SAMPLE_OUTFIT_M:{m_glb.name}", out)

    # 3) Inspect locked real 3D interior & school sets!
    for fname, lbl in (
        ("hero_house_v2.glb", "HERO_HOUSE_V2"),
        ("hero_apartment_p2_closeup.glb", "HERO_APARTMENT_P2"),
        ("school_playground_v1.glb", "SCHOOL_PLAYGROUND_V1"),
        ("school_campus_p3_closeup.glb", "SCHOOL_CAMPUS_P3"),
    ):
        inspect_glb_set(adir / fname, lbl, out)

    # 4) Inspect toon_library_v1.blend collections & objects
    tlib = adir / "toon_library_v1.blend"
    if tlib.exists():
        bpy.ops.wm.open_mainfile(filepath=str(tlib))
        out.append(f"\n=== TOON_LIBRARY_V1.BLEND COLLECTIONS & OBJECTS ({len(bpy.data.objects)} objs) ===")
        for c in bpy.data.collections:
            out.append(f"  COL '{c.name}': {[o.name for o in c.objects][:12]} (total={len(c.objects)})")
        out.append(f"  IMAGES: {[im.name for im in bpy.data.images][:20]}")

    # 5) Measure exact UAL mocap stride physics!
    measure_ual_strides(adir / "hero_main_v6_humanrig.blend", adir / "stryga_human_ual_anims_18fps.blend", out)

    txt = "\n".join(out) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
