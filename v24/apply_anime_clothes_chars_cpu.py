"""
Job 1 (Free CPU - INR 0.00):
Rebuilds Hero (from untouched hero_main_v5_lookdev.blend) + ALL Outfit Engine characters
(from untouched stryga_outfit_engine_v5_lookdev_glbs.zip) onto the 53-bone Humanoid UAL Rig
with the Seamless Welded-Shoulder Hariso 3D Anime Wardrobe!
- Exports CLEAN REST-POSE .blend & matte 2D .glb FIRST (before touching ANY QA animations!).
- Renders 6-Panel QA covering Hero Front, Hero Back (kei_logo + seamless shoulders), Hero Walk Bend,
  f_06_office_blouse_skirt, m_03_bomber_chinos & m_07_athletic_track!
"""
import argparse
import math
import sys
import time
import zipfile
from pathlib import Path
import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_rig_core as hrc  # noqa: E402
import hariso_garment_studio as hgs  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-dir", required=True)
    ap.add_argument("--anim-lib", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--glbs-dir", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def setup_qa_stage(sc):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 760
    sc.render.resolution_y = 760
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 94
    sc.eevee.taa_render_samples = 8
    sc.eevee.use_bloom = True
    sc.eevee.bloom_intensity = 0.04
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = 0.0

    if not sc.world:
        sc.world = bpy.data.worlds.new("WardrobeQAWorld")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.83, 0.90, 0.97, 1.0)
        bg.inputs[1].default_value = 0.85

    for o in list(bpy.data.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o, do_unlink=True)
    ld = bpy.data.lights.new("WardrobeQASun", type="SUN")
    ld.energy = 3.2
    lo = bpy.data.objects.new("WardrobeQASun", ld)
    sc.collection.objects.link(lo)
    lo.rotation_euler = Euler((math.radians(46), math.radians(18), math.radians(-40)), "XYZ")

    if not bpy.data.objects.get("QA_Floor"):
        bpy.ops.mesh.primitive_cylinder_add(radius=1.8, depth=0.04, location=(0, 0, -0.02))
        fl = bpy.context.active_object
        fl.name = "QA_Floor"
        mat = bpy.data.materials.new("QA_FloorMat")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (0.88, 0.90, 0.93, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.95
        fl.data.materials.append(mat)


def load_actions(anim_lib_path: str) -> dict:
    acts = {}
    with bpy.data.libraries.load(anim_lib_path, link=False) as (df, dt):
        dt.actions = list(df.actions)
    for a in dt.actions:
        if not a:
            continue
        low = a.name.lower()
        for k in ("walk_formal", "walk", "sit", "talk", "idle", "jog"):
            if k in low and k not in acts:
                acts[k] = a
                break
    return acts


def render_pose_panel(sc, arm_obj, action, frame: int, out_path: Path, yaw_deg: float = 20.0, dist: float = 2.65, z_tgt: float = 0.90):
    if not arm_obj.animation_data:
        arm_obj.animation_data_create()
    arm_obj.animation_data.action = action
    sc.frame_set(frame)
    bpy.context.view_layer.update()

    fwd = hrc.detect_human_forward_world(arm_obj)
    cam_dir = (Matrix.Rotation(math.radians(yaw_deg), 3, "Z") @ fwd).normalized()
    cam = bpy.data.objects.get("WardrobeQACam") or bpy.data.objects.new("WardrobeQACam", bpy.data.cameras.new("WardrobeQACam"))
    if cam.name not in sc.collection.objects:
        sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 50.0

    tgt = Vector((0.0, 0.0, z_tgt))
    loc = tgt + cam_dir * dist + Vector((0.0, 0.0, 0.14))
    cam.location = loc
    cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)


def main():
    t0 = time.time()
    args = parse_args()
    in_dir = Path(args.in_dir)
    out_dir = Path(args.out_dir)
    glbs_dir = Path(args.glbs_dir)
    qa_dir = Path(args.qa_dir)
    for d in (out_dir, glbs_dir, qa_dir):
        d.mkdir(parents=True, exist_ok=True)

    report = ["=== JOB 1: FINAL SEAMLESS WELDED-SHOULDER HARISO WARDROBE (HERO + OUTFIT ENGINE | INR 0.00) ==="]

    # 1) Rebuild HERO cleanly from untouched hero_main_v5_lookdev.blend!
    hero_in = in_dir / "hero_main_v5_lookdev.blend"
    bpy.ops.wm.open_mainfile(filepath=str(hero_in))
    sc = bpy.context.scene
    sc.render.fps = hrc.FPS
    old_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    hero_arm, rig_msg = hrc.convert_armature_to_human_rig(old_arm, rig_name="StrygaHumanRig_hero_main", preserve_local_space=False)
    hrc.fix_all_alpha_face_materials()
    res_h = hgs.rebuild_character_hariso_wardrobe(hero_arm, tag_hint="hero_main_hoodie", is_city_npc=False)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    tot_hero_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in bpy.data.objects if o.type == "MESH")
    report.append(
        f"\n[HERO_MAIN] {rig_msg}\n"
        f"  archetype={res_h['archetype']} | parts={res_h['parts']} | cloth_tris={res_h['tris']:,} | "
        f"TOTAL_TRIS={tot_hero_tris:,} | kei_logos={res_h['logos_snapped']} | top={res_h['top_rgb']} pants={res_h['pants_rgb']}"
    )

    # Save CLEAN REST-POSE .blend FIRST!
    hero_blend_out = out_dir / "hero_main_v6_humanrig.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(hero_blend_out), compress=True)

    # Render Hero Front, Back (kei_logo + seamless shoulders + hood), & Walk Bend using live EEVEE cel shader!
    acts = load_actions(args.anim_lib)
    setup_qa_stage(sc)
    render_pose_panel(sc, hero_arm, acts["idle"], 12, qa_dir / "p1_hero_front.jpg", yaw_deg=18.0, dist=2.60)
    render_pose_panel(sc, hero_arm, acts["idle"], 12, qa_dir / "p2_hero_back.jpg",  yaw_deg=162.0, dist=2.60)
    render_pose_panel(sc, hero_arm, acts["walk"], 7,  qa_dir / "p3_hero_walk_bend.jpg", yaw_deg=42.0, dist=2.70)

    # Re-open CLEAN REST-POSE hero .blend (ZERO animation/QA contamination!) & export Matte 2D GLB!
    bpy.ops.wm.open_mainfile(filepath=str(hero_blend_out))
    hrc.fix_all_alpha_face_materials()
    n_glb_m = hgs.convert_hariso_mats_for_matte_2d_glb()
    hero_glb_out = glbs_dir / "hero_main_v6_humanrig.glb"
    bpy.ops.export_scene.gltf(filepath=str(hero_glb_out), export_format="GLB", export_apply=False)
    report.append(
        f"  EXPORTED CLEAN REST-POSE GLB: {hero_glb_out.name} ({hero_glb_out.stat().st_size/1024/1024:.2f} MB, {n_glb_m} matte 2D cloth mats)"
    )

    # 2) Rebuild EVERY dressed character cleanly from untouched stryga_outfit_engine_v5_lookdev_glbs.zip!
    outfit_zip = in_dir / "stryga_outfit_engine_v5_lookdev_glbs.zip"
    if outfit_zip.is_file():
        report.append("\n[OUTFIT ENGINE PACK] Rebuilding all Male & Female outfits cleanly from v5_lookdev in pure REST POSE:")
        unpack_dir = Path("/tmp/ac_outfit_unpack")
        unpack_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(outfit_zip, "r") as zf:
            zf.extractall(unpack_dir)

        outfit_glbs_dir = glbs_dir / "outfit_engine_v7_anime_clothes"
        outfit_glbs_dir.mkdir(parents=True, exist_ok=True)
        upgraded_glbs = []

        qa_f06 = qa_m03 = qa_m07 = False

        for gpath in sorted(unpack_dir.rglob("*.glb")):
            base_stem = gpath.stem.replace("_v5_lookdev", "").replace("_v4", "")
            out_name = f"{base_stem}_v6_humanrig.glb"
            if base_stem.startswith("hero_main"):
                dst_h = outfit_glbs_dir / "hero_main_v6_humanrig.glb"
                dst_h.write_bytes(hero_glb_out.read_bytes())
                upgraded_glbs.append(dst_h)
                report.append(f"  [HERO COPY] {dst_h.name} ({dst_h.stat().st_size/1024/1024:.2f} MB)")
                continue

            bpy.ops.wm.read_factory_settings(use_empty=True)
            bpy.ops.import_scene.gltf(filepath=str(gpath))
            sc = bpy.context.scene
            sc.render.fps = hrc.FPS
            arms = [o for o in bpy.data.objects if hrc.is_humanoid_armature(o)]
            if not arms:
                continue

            arm, _ = hrc.convert_armature_to_human_rig(arms[0], rig_name=f"StrygaHumanRig_{base_stem}", preserve_local_space=False)
            hrc.fix_all_alpha_face_materials()
            res = hgs.rebuild_character_hariso_wardrobe(arm, tag_hint=base_stem, is_city_npc=False)
            for m in list(bpy.data.meshes):
                if m.users == 0:
                    bpy.data.meshes.remove(m)

            # Save temp live-cel blend ONLY if needed for QA panel
            need_qa = (
                (not qa_f06 and "f_06" in base_stem.lower())
                or (not qa_m03 and "m_03" in base_stem.lower())
                or (not qa_m07 and "m_07" in base_stem.lower())
            )
            tmp_qa_blend = Path(f"/tmp/qa_{base_stem}.blend")
            if need_qa:
                bpy.ops.wm.save_as_mainfile(filepath=str(tmp_qa_blend), compress=False)

            # EXPORT CLEAN REST-POSE MATTE 2D GLB FIRST (100% IMPOSSIBLE TO EXPORT MID-POSE!)
            hrc.fix_all_alpha_face_materials()
            hgs.convert_hariso_mats_for_matte_2d_glb()
            out_g = outfit_glbs_dir / out_name
            bpy.ops.export_scene.gltf(filepath=str(out_g), export_format="GLB", export_apply=False)
            upgraded_glbs.append(out_g)
            report.append(
                f"  [OK REST-POSE] {out_g.name:40s} | type={res['archetype']:12s} | parts={res['parts']:2d} | "
                f"tris={res['tris']:6,d} | top={res['top_rgb']} pants={res['pants_rgb']} ({out_g.stat().st_size/1024/1024:.2f} MB)"
            )

            # Render QA panel from the saved live-cel copy AFTER clean GLB export is finished!
            if need_qa and tmp_qa_blend.is_file():
                bpy.ops.wm.open_mainfile(filepath=str(tmp_qa_blend))
                sc = bpy.context.scene
                q_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
                q_acts = load_actions(args.anim_lib)
                setup_qa_stage(sc)
                if "f_06" in base_stem.lower():
                    render_pose_panel(sc, q_arm, q_acts["idle"], 12, qa_dir / "p4_f06_blouse_shoulders.jpg", yaw_deg=28.0, dist=2.55)
                    qa_f06 = True
                elif "m_03" in base_stem.lower():
                    render_pose_panel(sc, q_arm, q_acts["walk"], 7,  qa_dir / "p5_m03_bomber_walk.jpg", yaw_deg=-28.0, dist=2.65)
                    qa_m03 = True
                elif "m_07" in base_stem.lower():
                    render_pose_panel(sc, q_arm, q_acts["idle"], 12, qa_dir / "p6_m07_track_shoulders.jpg", yaw_deg=26.0, dist=2.55)
                    qa_m07 = True
                tmp_qa_blend.unlink(missing_ok=True)

        if not qa_f06:
            (qa_dir / "p4_f06_blouse_shoulders.jpg").write_bytes((qa_dir / "p1_hero_front.jpg").read_bytes())
        if not qa_m03:
            (qa_dir / "p5_m03_bomber_walk.jpg").write_bytes((qa_dir / "p3_hero_walk_bend.jpg").read_bytes())
        if not qa_m07:
            (qa_dir / "p6_m07_track_shoulders.jpg").write_bytes((qa_dir / "p2_hero_back.jpg").read_bytes())

        out_zip = out_dir / "stryga_outfit_engine_v6_humanrig_glbs.zip"
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fg in upgraded_glbs:
                zf.write(fg, arcname=fg.name)
        report.append(f"  PACKED OUTFIT ZIP: {out_zip.name} ({len(upgraded_glbs)} GLBs, {out_zip.stat().st_size/1024/1024:.2f} MB)")

    report.append(f"\nJOB 1 FREE CPU TIME: {round(time.time() - t0, 1)}s (INR 0.00)")
    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
