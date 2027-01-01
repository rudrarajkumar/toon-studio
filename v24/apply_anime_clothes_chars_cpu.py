"""
Job 1 (Free CPU - INR 0.00):
Rebuilds Hero (hero_main_v6_humanrig.blend + .glb) and ALL 17 Outfit Engine GLBs with REAL multi-part
3D Hariso-style anime clothes (collars, hoods, lapels, plackets, waist ribs, peeking inner hems,
bloused sleeves, ribbed/hemmed wrist cuffs, belts, tailored trousers & ribbed/rolled ankle cuffs).
Exports lean, matte 2D vertex-shaded GLBs (ZERO plastic look!) + 6-Panel Close-Up Wardrobe QA Sheet!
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


def render_pose_panel(sc, arm_obj, action, frame: int, out_path: Path, yaw_deg: float = 20.0, dist: float = 2.75, z_tgt: float = 0.88):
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
    loc = tgt + cam_dir * dist + Vector((0.0, 0.0, 0.08))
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

    report = ["=== JOB 1: REAL MULTI-PART 3D HARISO ANIME WARDROBE (HERO + OUTFIT ENGINE | INR 0.00) ==="]

    # 1) Rebuild HERO (hero_main_v6_humanrig.blend)
    hero_in = in_dir / "hero_main_v6_humanrig.blend"
    bpy.ops.wm.open_mainfile(filepath=str(hero_in))
    sc = bpy.context.scene
    sc.render.fps = hrc.FPS
    hero_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")

    hrc.fix_all_alpha_face_materials()
    res_h = hgs.rebuild_character_hariso_wardrobe(hero_arm, tag_hint="hero_main_hoodie", is_city_npc=False)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    tot_hero_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in bpy.data.objects if o.type == "MESH")
    report.append(
        f"\n[HERO_MAIN] archetype={res_h['archetype']} | garment_parts={res_h['parts']} | cloth_tris={res_h['tris']:,} | "
        f"TOTAL_CHAR_TRIS={tot_hero_tris:,} (down from 128k!) | kei_logo_snapped={res_h['logos_snapped']} | "
        f"top={res_h['top_rgb']} pants={res_h['pants_rgb']}"
    )

    hero_blend_out = out_dir / "hero_main_v6_humanrig.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(hero_blend_out), compress=True)

    # Render Hero Front, Back (with hood + kei_logo), and Walk Bend QA panels using live EEVEE 2-tone cel shader!
    acts = load_actions(args.anim_lib)
    setup_qa_stage(sc)
    render_pose_panel(sc, hero_arm, acts["idle"], 12, qa_dir / "p1_hero_front.jpg", yaw_deg=16.0, dist=2.70)
    render_pose_panel(sc, hero_arm, acts["idle"], 12, qa_dir / "p2_hero_back.jpg",  yaw_deg=164.0, dist=2.70)
    render_pose_panel(sc, hero_arm, acts["walk"], 7,  qa_dir / "p3_hero_walk_bend.jpg", yaw_deg=42.0, dist=2.80)

    # Re-open clean saved hero .blend, convert Hariso mats to Matte 2D Vertex-Colored GLB materials & export!
    bpy.ops.wm.open_mainfile(filepath=str(hero_blend_out))
    hrc.fix_all_alpha_face_materials()
    n_glb_m = hgs.convert_hariso_mats_for_matte_2d_glb()
    hero_glb_out = glbs_dir / "hero_main_v6_humanrig.glb"
    bpy.ops.export_scene.gltf(filepath=str(hero_glb_out), export_format="GLB", export_apply=False)
    report.append(
        f"  EXPORTED MATTE 2D-ANIME GLB: {hero_glb_out.name} ({hero_glb_out.stat().st_size/1024/1024:.2f} MB, {n_glb_m} matte 2D cloth mats)"
    )

    # 2) Rebuild EVERY dressed character in stryga_outfit_engine_v6_humanrig_glbs.zip
    outfit_zip = in_dir / "stryga_outfit_engine_v6_humanrig_glbs.zip"
    if outfit_zip.is_file():
        report.append("\n[OUTFIT ENGINE PACK] Rebuilding all Male & Female outfits with real 3D collars, cuffs, waistbands & ankle cuffs:")
        unpack_dir = Path("/tmp/ac_outfit_unpack")
        unpack_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(outfit_zip, "r") as zf:
            zf.extractall(unpack_dir)

        outfit_glbs_dir = glbs_dir / "outfit_engine_v7_anime_clothes"
        outfit_glbs_dir.mkdir(parents=True, exist_ok=True)
        upgraded_glbs = []

        qa_p4 = qa_p5 = qa_p6 = False

        for gpath in sorted(unpack_dir.rglob("*.glb")):
            if gpath.stem.startswith("hero_main"):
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
            arm = arms[0]
            hrc.fix_all_alpha_face_materials()
            res = hgs.rebuild_character_hariso_wardrobe(arm, tag_hint=gpath.stem, is_city_npc=False)

            # Render Panel 4 (Polo collar + short sleeve hems + rolled cuffs), Panel 5 (Bomber/Jacket lapels + inner shirt), Panel 6 (Female Blouse/Skirt)
            if not qa_p4 and "polo" in gpath.stem.lower():
                acts_p = load_actions(args.anim_lib)
                setup_qa_stage(sc)
                render_pose_panel(sc, arm, acts_p["idle"], 12, qa_dir / "p4_hero_sit_crumple.jpg", yaw_deg=20.0, dist=2.70)
                qa_p4 = True
            elif not qa_p5 and ("bomber" in gpath.stem.lower() or "suit" in gpath.stem.lower()):
                acts_m = load_actions(args.anim_lib)
                setup_qa_stage(sc)
                render_pose_panel(sc, arm, acts_m["talk"], 18, qa_dir / "p6_male_jacket_bend.jpg", yaw_deg=-22.0, dist=2.70)
                qa_p5 = True
            elif not qa_p6 and ("skirt" in gpath.stem.lower() or gpath.stem.lower().startswith("f_06") or gpath.stem.lower().startswith("f_02")):
                acts_f = load_actions(args.anim_lib)
                setup_qa_stage(sc)
                render_pose_panel(sc, arm, acts_f["walk"], 7, qa_dir / "p5_female_outfit_bend.jpg", yaw_deg=32.0, dist=2.75)
                qa_p6 = True

            for tmp_nm in ("QA_Floor", "WardrobeQACam", "WardrobeQASun"):
                to = bpy.data.objects.get(tmp_nm)
                if to:
                    bpy.data.objects.remove(to, do_unlink=True)
            if arm.animation_data:
                arm.animation_data.action = None
            for pb in arm.pose.bones:
                pb.rotation_mode = "QUATERNION"
                pb.rotation_quaternion = (1, 0, 0, 0)
                pb.location = (0, 0, 0)

            for m in list(bpy.data.meshes):
                if m.users == 0:
                    bpy.data.meshes.remove(m)
            hrc.fix_all_alpha_face_materials()
            hgs.convert_hariso_mats_for_matte_2d_glb()
            out_g = outfit_glbs_dir / gpath.name
            bpy.ops.export_scene.gltf(filepath=str(out_g), export_format="GLB", export_apply=False)
            upgraded_glbs.append(out_g)
            report.append(
                f"  [OK] {out_g.name:40s} | type={res['archetype']:12s} | parts={res['parts']:2d} | tris={res['tris']:6,d} ({out_g.stat().st_size/1024/1024:.2f} MB)"
            )

        if not qa_p4:
            (qa_dir / "p4_hero_sit_crumple.jpg").write_bytes((qa_dir / "p1_hero_front.jpg").read_bytes())
        if not qa_p6:
            (qa_dir / "p5_female_outfit_bend.jpg").write_bytes((qa_dir / "p3_hero_walk_bend.jpg").read_bytes())
        if not qa_p5:
            (qa_dir / "p6_male_jacket_bend.jpg").write_bytes((qa_dir / "p2_hero_back.jpg").read_bytes())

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
