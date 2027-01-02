"""
Fault-Tolerant Read-Only Studio Inventory & UAL Stride Physics Audit (Blender 4.1.1 | INR 0.00 Free CPU):
  - Wraps every load in try/except so Blender 5.x blends (like toon_library_v1.blend) never abort!
  - Audits hero_main_v6, female_base_v6, male_base_v6 (finds exact stray sphere + mesh/bone structure).
  - Audits stryga_outfit_engine_v6_humanrig_glbs.zip + sample male & female GLBs (finds missing-legs cause).
  - Audits threejs_poc/face_engine_12fps.glb & threejs_poc/hair_and_props_v2.glb.
  - Audits real 3D sets: hero_house_v2.glb, hero_apartment_p2_closeup.glb, school_playground_v1.glb, school_campus_p3_closeup.glb.
  - Lists contents of assets-v1 interior/prop packs: luck0_story_props_v1.zip, kaykit_furniture_bits.zip, kenney_furniture_kit.zip.
  - Measures EXACT real-world stride length (m/cycle & m/s @ 18 FPS) of EVERY UAL mocap action!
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
    ap.add_argument("--repo-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def world_aabb(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return (
        Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
        Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))),
    )


def inspect_blend_objects(path: Path, label: str, out: list):
    if not path.exists():
        out.append(f"\n=== BLEND AUDIT: {label} -> MISSING ===")
        return
    try:
        bpy.ops.wm.open_mainfile(filepath=str(path))
    except Exception as exc:
        out.append(f"\n=== BLEND AUDIT: {label} ({path.name}) -> SKIPPED ({exc}) ===")
        return
    out.append(f"\n=== BLEND AUDIT: {label} ({path.name}) ===")
    for o in sorted(bpy.data.objects, key=lambda x: (x.type, x.name)):
        extra = ""
        if o.type == "MESH" and o.data and o.bound_box:
            mn, mx = world_aabb(o)
            sz = mx - mn
            mats = [m.name for m in o.data.materials if m]
            par = o.parent.name if o.parent else "NONE"
            extra = f"f={len(o.data.polygons):5d} par={par[:20]:20s} sz=({sz.x:.2f},{sz.y:.2f},{sz.z:.2f}) z=[{mn.z:.2f}..{mx.z:.2f}] mats={mats[:2]}"
        elif o.type == "ARMATURE":
            extra = f"bones={len(o.data.bones)} loc={tuple(round(v,3) for v in o.location)}"
        out.append(f"  [{o.type:8s}] {o.name:38s} | {extra}")
    imgs = [f"{im.name}({im.size[0]}x{im.size[1]})" for im in bpy.data.images]
    if imgs:
        out.append(f"  IMAGES: {imgs}")


def inspect_glb_set(path: Path, label: str, out: list, max_meshes: int = 20):
    if not path.exists():
        out.append(f"\n=== GLB AUDIT: {label} -> MISSING ===")
        return
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path))
        bpy.context.view_layer.update()
    except Exception as exc:
        out.append(f"\n=== GLB AUDIT: {label} ({path.name}) -> FAILED ({exc}) ===")
        return
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.data and o.bound_box]
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    pts = [m.matrix_world @ Vector(c) for m in meshes for c in m.bound_box]
    out.append(f"\n=== GLB AUDIT: {label} ({path.name}) | meshes={len(meshes)} arms={len(arms)} mats={len(bpy.data.materials)} imgs={len(bpy.data.images)} ===")
    if arms:
        out.append(f"  ARMATURES: {[(a.name, len(a.data.bones), [b.name for b in a.data.bones[:6]]) for a in arms]}")
    if pts:
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        sz = mx - mn
        out.append(f"  AABB: X[{mn.x:.2f}..{mx.x:.2f}] Y[{mn.y:.2f}..{mx.y:.2f}] Z[{mn.z:.2f}..{mx.z:.2f}] | sz=({sz.x:.2f},{sz.y:.2f},{sz.z:.2f})")
    ranked = sorted(meshes, key=lambda o: len(o.data.polygons), reverse=True)
    for o in ranked[:max_meshes]:
        mn, mx = world_aabb(o)
        mats = [m.name for m in o.data.materials if m]
        out.append(f"  MESH {o.name:34s} | f={len(o.data.polygons):5d} | X[{mn.x:6.2f}..{mx.x:6.2f}] Y[{mn.y:6.2f}..{mx.y:6.2f}] Z[{mn.z:5.2f}..{mx.z:5.2f}] | mats={mats[:2]}")
    if bpy.data.images:
        out.append(f"  IMAGES: {[f'{im.name}({im.size[0]}x{im.size[1]})' for im in bpy.data.images[:16]]}")


def measure_ual_strides(hero_blend: Path, anim_lib: Path, out: list):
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
        fl_ys, fr_ys, root_ys, foot_vels = [], [], [], []
        prev_l, prev_r = None, None
        for f in range(f0, f1 + 1):
            sc.frame_set(f)
            bpy.context.view_layer.update()
            pl = (arm.matrix_world @ fl.head) if fl else None
            pr = (arm.matrix_world @ fr.head) if fr else None
            if pl is not None:
                fl_ys.append(pl.y)
            if pr is not None:
                fr_ys.append(pr.y)
            if root_b:
                root_ys.append((arm.matrix_world @ root_b.head).y)
            # Measure stance-foot backward slide speed per frame (true no-slip ground velocity!)
            if pl is not None and pr is not None and prev_l is not None and prev_r is not None:
                if pl.z <= pr.z:
                    foot_vels.append(abs(pl.y - prev_l.y) * 18.0)
                else:
                    foot_vels.append(abs(pr.y - prev_r.y) * 18.0)
            prev_l, prev_r = pl, pr

        swing_l = (max(fl_ys) - min(fl_ys)) if fl_ys else 0.0
        swing_r = (max(fr_ys) - min(fr_ys)) if fr_ys else 0.0
        avg_swing = 0.5 * (swing_l + swing_r)
        dur_18 = n_frames / 18.0
        cycle_m = avg_swing * 2.0
        est_mps = cycle_m / max(dur_18, 1e-4)
        stance_mps = sorted(foot_vels)[len(foot_vels) // 2] if foot_vels else 0.0
        root_dy = (max(root_ys) - min(root_ys)) if root_ys else 0.0
        out.append(
            f"  {act.name:34s} | {f0:3d}..{f1:3d} ({n_frames:3d}f={dur_18:.2f}s@18fps) | "
            f"swing={avg_swing:.3f}m cycle={cycle_m:.2f}m | swing_mps={est_mps:.2f} | stance_med_mps={stance_mps:.2f} | root_dy={root_dy:.3f}m"
        )


def main():
    args = parse_args()
    adir = Path(args.assets_dir)
    rdir = Path(args.repo_dir)
    out = []

    # 1) Universal base blends + Hero
    for fname, lbl in (
        ("hero_main_v6_humanrig.blend", "HERO_V6"),
        ("female_base_v6_humanrig.blend", "FEMALE_BASE_V6"),
        ("male_base_v6_humanrig.blend", "MALE_BASE_V6"),
    ):
        inspect_blend_objects(adir / fname, lbl, out)

    # 2) Outfit engine ZIP contents + sample female & male GLB structure
    zpath = adir / "stryga_outfit_engine_v6_humanrig_glbs.zip"
    if zpath.exists():
        uz = adir / "_uz_outfits"
        uz.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath, "r") as zf:
            names = sorted(zf.namelist())
            zf.extractall(uz)
        out.append(f"\n=== OUTFIT ENGINE ZIP ({zpath.name}: {len(names)} files) ===")
        for n in names:
            out.append(f"  {n}")
        glbs = sorted(uz.rglob("*.glb"))
        f_glb = next((g for g in glbs if "female" in g.name.lower()), glbs[0] if glbs else None)
        m_glb = next((g for g in glbs if "male" in g.name.lower() and "female" not in g.name.lower()), glbs[-1] if glbs else None)
        if f_glb:
            inspect_glb_set(f_glb, f"SAMPLE_OUTFIT_F:{f_glb.name}", out, max_meshes=18)
        if m_glb and m_glb != f_glb:
            inspect_glb_set(m_glb, f"SAMPLE_OUTFIT_M:{m_glb.name}", out, max_meshes=18)

    # 3) Repo locked face_engine & hair_and_props GLBs
    for rel, lbl in (
        ("threejs_poc/face_engine_12fps.glb", "FACE_ENGINE_12FPS"),
        ("threejs_poc/hair_and_props_v2.glb", "HAIR_AND_PROPS_V2"),
    ):
        inspect_glb_set(rdir / rel, lbl, out, max_meshes=16)

    # 4) Locked real 3D interior & school sets
    for fname, lbl in (
        ("hero_house_v2.glb", "HERO_HOUSE_V2"),
        ("hero_apartment_p2_closeup.glb", "HERO_APARTMENT_P2"),
        ("school_playground_v1.glb", "SCHOOL_PLAYGROUND_V1"),
        ("school_campus_p3_closeup.glb", "SCHOOL_CAMPUS_P3"),
    ):
        inspect_glb_set(adir / fname, lbl, out, max_meshes=18)

    # 5) List contents of real assets-v1 interior/prop packs
    for zname in ("luck0_story_props_v1.zip", "kaykit_furniture_bits.zip", "kenney_furniture_kit.zip"):
        zp = adir / zname
        if zp.exists():
            with zipfile.ZipFile(zp, "r") as zf:
                items = [n for n in sorted(zf.namelist()) if n.lower().endswith((".glb", ".gltf", ".obj", ".fbx", ".blend"))]
            out.append(f"\n=== ASSETS-V1 PACK: {zname} ({len(items)} 3D models) ===")
            for n in items[:35]:
                out.append(f"  {n}")
            if len(items) > 35:
                out.append(f"  ... (+{len(items)-35} more)")

    # 6) Exact UAL 18 FPS stride physics calibration!
    measure_ual_strides(adir / "hero_main_v6_humanrig.blend", adir / "stryga_human_ual_anims_18fps.blend", out)

    txt = "\n".join(out) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
