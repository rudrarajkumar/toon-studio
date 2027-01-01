"""
Job 1 (Free CPU - INR 0.00):
Upgrades EVERY humanoid character model stored across GitHub (library-v1 + outfit zips + toon_library + git repo):
  1. hero_main_v5_lookdev.blend   -> hero_main_v6_humanrig.blend + .glb
  2. male_base_v5_lookdev.blend   -> male_base_v6_humanrig.blend + .glb
  3. female_base_v5_lookdev.blend -> female_base_v6_humanrig.blend + .glb
  4. All dressed character .glb files inside stryga_outfit_engine_v5_lookdev_glbs.zip
     -> upgraded *_v6_humanrig.glb + stryga_outfit_engine_v6_humanrig_glbs.zip
  5. Any humanoid character rigs inside library-v1/toon_library_v1.blend -> toon_library_v2_humanrig.blend + .glbs
  6. Any rigged humanoid character .glb found anywhere inside the git repo!
  7. Bakes stryga_human_ual_anims_18fps.blend (10 clean 18 FPS Human UAL actions with outward arm clearance).
  8. Renders fixed 6-Panel Base Character QA Sheet (clean white faces + natural poses + X-ray skeleton).
"""
import argparse
import math
import os
import sys
import time
import zipfile
from pathlib import Path
import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_rig_core as hrc  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-dir", required=True)
    ap.add_argument("--repo-dir", required=True)
    ap.add_argument("--ual-glb", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--glbs-dir", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def setup_studio_qa_stage(sc):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 640
    sc.render.resolution_y = 640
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
        sc.world = bpy.data.worlds.new("QAWorld")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.78, 0.88, 0.96, 1.0)
        bg.inputs[1].default_value = 0.9

    if not any(o.type == "LIGHT" for o in bpy.data.objects):
        ld = bpy.data.lights.new("QASun", type="SUN")
        ld.energy = 2.6
        lo = bpy.data.objects.new("QASun", ld)
        sc.collection.objects.link(lo)
        lo.rotation_euler = Euler((math.radians(48), math.radians(15), math.radians(-35)), "XYZ")

    bpy.ops.mesh.primitive_cylinder_add(radius=1.6, depth=0.04, location=(0, 0, -0.02))
    fl = bpy.context.active_object
    fl.name = "QA_Floor"
    mat = bpy.data.materials.new("QA_FloorMat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.87, 0.89, 0.92, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.95
    fl.data.materials.append(mat)


def render_char_pose(sc, arm_obj, action, frame: int, out_path: Path, yaw_deg: float = 28.0, show_bones: bool = False):
    if not arm_obj.animation_data:
        arm_obj.animation_data_create()
    arm_obj.animation_data.action = action
    sc.frame_set(frame)
    bpy.context.view_layer.update()

    fwd = hrc.detect_human_forward_world(arm_obj)
    cam_dir = (Matrix.Rotation(math.radians(yaw_deg), 3, "Z") @ fwd).normalized()
    cam = bpy.data.objects.get("QACam") or bpy.data.objects.new("QACam", bpy.data.cameras.new("QACam"))
    if cam.name not in sc.collection.objects:
        sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 45.0

    tgt = Vector((0.0, 0.0, 0.90))
    loc = tgt + cam_dir * 3.15 + Vector((0.0, 0.0, 0.12))
    cam.location = loc
    cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()

    bone_viz_objs = []
    if show_bones:
        bmat = bpy.data.materials.new("HumanBoneVizMat")
        bmat.use_nodes = True
        nt = bmat.node_tree
        nt.nodes.clear()
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (0.05, 0.92, 0.35, 1.0)
        em.inputs["Strength"].default_value = 2.4
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])

        for o in bpy.data.objects:
            if o.type == "MESH" and o.name != "QA_Floor" and "face" not in o.name.lower():
                for sl in o.material_slots:
                    if sl.material and "face" not in sl.material.name.lower():
                        sl.material.blend_method = "BLEND"
                        if sl.material.use_nodes:
                            for n in sl.material.node_tree.nodes:
                                if n.type == "BSDF_PRINCIPLED" and "Alpha" in n.inputs and not n.inputs["Alpha"].is_linked:
                                    n.inputs["Alpha"].default_value = 0.25

        for pb in arm_obj.pose.bones:
            if pb.name == "root" or any(fn in pb.name for fn in hrc.FINGER_NAMES):
                continue
            p0 = arm_obj.matrix_world @ pb.head
            p1 = arm_obj.matrix_world @ pb.tail
            vec = p1 - p0
            if vec.length < 0.02:
                continue
            bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.018, depth=vec.length, location=(p0 + p1) * 0.5)
            cyl = bpy.context.active_object
            cyl.rotation_mode = "QUATERNION"
            cyl.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(vec.normalized())
            cyl.data.materials.append(bmat)
            bone_viz_objs.append(cyl)
            bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=0.028, location=p0)
            sph = bpy.context.active_object
            sph.data.materials.append(bmat)
            bone_viz_objs.append(sph)

    sc.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    for o in bone_viz_objs:
        bpy.data.objects.remove(o, do_unlink=True)


def upgrade_single_glb_file(in_glb: Path, out_glb: Path, rig_stem: str) -> tuple[bool, str]:
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(in_glb))
        human_arms = [o for o in bpy.data.objects if hrc.is_humanoid_armature(o)]
        if not human_arms:
            return False, "no humanoid armature (prop/environment/pet - skipped)"

        notes = []
        for idx, arm in enumerate(human_arms):
            rname = f"StrygaHumanRig_{rig_stem}" if idx == 0 else f"StrygaHumanRig_{rig_stem}_{idx}"
            _, msg = hrc.convert_armature_to_human_rig(arm, rig_name=rname, preserve_local_space=(len(human_arms) > 1))
            notes.append(msg)

        afix = hrc.fix_all_alpha_face_materials()
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(out_glb), export_format="GLB", export_apply=False)
        sz_mb = out_glb.stat().st_size / (1024 * 1024)
        return True, f"{'; '.join(notes)} | alpha_mats_fixed={afix} | {out_glb.name} ({sz_mb:.2f} MB)"
    except Exception as exc:
        return False, f"skipped ({type(exc).__name__}: {exc})"


def main():
    t0 = time.time()
    args = parse_args()
    in_dir = Path(args.in_dir)
    repo_dir = Path(args.repo_dir)
    out_dir = Path(args.out_dir)
    glbs_dir = Path(args.glbs_dir)
    qa_dir = Path(args.qa_dir)
    for d in (out_dir, glbs_dir, qa_dir):
        d.mkdir(parents=True, exist_ok=True)

    report = ["=== JOB 1: ALL-GITHUB HUMANOID CHARACTER UPGRADE REPORT (BLENDER 4.1.1 | INR 0.00) ==="]
    exported_glbs = []

    # 1) Upgrade 3 Universal Base Models (Hero, Male Base, Female Base) + Bake Shared 18 FPS UAL Library
    base_models = [
        ("hero_main",   "hero_main_v5_lookdev.blend",   "hero_main_v6_humanrig"),
        ("male_base",   "male_base_v5_lookdev.blend",   "male_base_v6_humanrig"),
        ("female_base", "female_base_v5_lookdev.blend", "female_base_v6_humanrig"),
    ]
    anim_lib_path = out_dir / "stryga_human_ual_anims_18fps.blend"

    for key, in_name, out_stem in base_models:
        src = in_dir / in_name
        bpy.ops.wm.open_mainfile(filepath=str(src))
        sc = bpy.context.scene
        sc.render.fps = hrc.FPS

        arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
        if not arms:
            raise RuntimeError(f"No armature in {src}")
        new_arm, summary = hrc.convert_armature_to_human_rig(arms[0], rig_name=f"StrygaHumanRig_{key}", preserve_local_space=False)
        afix = hrc.fix_all_alpha_face_materials()

        out_blend = out_dir / f"{out_stem}.blend"
        out_glb = glbs_dir / f"{out_stem}.glb"
        bpy.ops.wm.save_as_mainfile(filepath=str(out_blend), compress=True)
        bpy.ops.export_scene.gltf(filepath=str(out_glb), export_format="GLB", export_apply=False)
        exported_glbs.append(out_glb.name)

        report.append(
            f"\n[BASE: {key.upper()}] {summary} | alpha_faces_fixed={afix}\n"
            f"  SAVED: {out_blend.name} ({out_blend.stat().st_size/1024/1024:.2f} MB) & {out_glb.name} ({out_glb.stat().st_size/1024/1024:.2f} MB)"
        )

        # Bake 18 FPS UAL actions with outward shoulder clearance & render 6 QA panels
        before_objs = set(bpy.data.objects)
        before_acts = set(bpy.data.actions)
        bpy.ops.import_scene.gltf(filepath=args.ual_glb)
        ual_objs = [o for o in bpy.data.objects if o not in before_objs]
        ual_acts = [a for a in bpy.data.actions if a not in before_acts]
        ual_arm = next((o for o in ual_objs if o.type == "ARMATURE"), None)

        picked = hrc.pick_ual_library_actions(ual_acts)
        baked = {}
        for aname, (src_act, out_deg) in picked.items():
            if src_act is not None:
                baked[aname] = hrc.bake_ual_action_to_human_rig(
                    sc, ual_arm, src_act, new_arm,
                    out_name=f"StrygaHuman_{aname}_18fps",
                    target_fps=hrc.FPS,
                    arm_outward_deg=out_deg,
                )

        for o in ual_objs:
            o.hide_render = True
            o.hide_viewport = True

        if key == "hero_main":
            for act in baked.values():
                act.use_fake_user = True
            bpy.data.libraries.write(str(anim_lib_path), set(baked.values()), compress=True)
            report.append(
                f"  BAKED SHARED 18 FPS HUMAN ANIM LIBRARY: {anim_lib_path.name} "
                f"({anim_lib_path.stat().st_size/1024:.1f} KB, {len(baked)} actions)"
            )

        setup_studio_qa_stage(sc)
        if key == "hero_main":
            render_char_pose(sc, new_arm, baked["Idle"], 12, qa_dir / "p1_hero_idle.jpg", yaw_deg=18.0)
            render_char_pose(sc, new_arm, baked["Walk"], 7,  qa_dir / "p2_hero_walk.jpg", yaw_deg=44.0)
            render_char_pose(sc, new_arm, baked["Walk"], 7,  qa_dir / "p6_hero_xray_bones.jpg", yaw_deg=40.0, show_bones=True)
        elif key == "male_base":
            render_char_pose(sc, new_arm, baked["Talk"], 18, qa_dir / "p3_male_talk.jpg", yaw_deg=-22.0)
        elif key == "female_base":
            render_char_pose(sc, new_arm, baked["Walk"], 7,  qa_dir / "p4_female_walk.jpg", yaw_deg=42.0)
            render_char_pose(sc, new_arm, baked["Sit"],  15, qa_dir / "p5_female_sit.jpg",  yaw_deg=36.0)

    # 2) Upgrade EVERY dressed character .glb inside library-v1/stryga_outfit_engine_v5_lookdev_glbs.zip
    outfit_zip = in_dir / "stryga_outfit_engine_v5_lookdev_glbs.zip"
    if outfit_zip.is_file():
        report.append("\n[OUTFIT ENGINE GLB PACK] Upgrading all dressed characters in stryga_outfit_engine_v5_lookdev_glbs.zip:")
        unpack_dir = Path("/tmp/hr_outfit_unpack")
        unpack_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(outfit_zip, "r") as zf:
            zf.extractall(unpack_dir)
        outfit_out_dir = glbs_dir / "outfit_engine_v6_humanrig"
        outfit_out_dir.mkdir(parents=True, exist_ok=True)
        upgraded_outfit_files = []
        for g in sorted(unpack_dir.rglob("*.glb")):
            stem = g.stem.replace("_v5_lookdev", "").replace("_v4", "")
            out_g = outfit_out_dir / f"{stem}_v6_humanrig.glb"
            ok, msg = upgrade_single_glb_file(g, out_g, stem)
            report.append(f"  {'[OK]' if ok else '[SKIP]'} {g.name} -> {msg}")
            if ok:
                upgraded_outfit_files.append(out_g)
                exported_glbs.append(f"outfit_engine_v6_humanrig/{out_g.name}")
        if upgraded_outfit_files:
            out_zip = out_dir / "stryga_outfit_engine_v6_humanrig_glbs.zip"
            with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for fg in upgraded_outfit_files:
                    zf.write(fg, arcname=fg.name)
            report.append(f"  PACKED: {out_zip.name} ({len(upgraded_outfit_files)} GLBs, {out_zip.stat().st_size/1024/1024:.2f} MB)")

    # 3) Upgrade any humanoid character rigs inside library-v1/toon_library_v1.blend (safe against Blender 5.x format)
    toon_lib = in_dir / "toon_library_v1.blend"
    if toon_lib.is_file():
        report.append("\n[TOON_LIBRARY_V1.BLEND] Scanning for stored humanoid rigs:")
        hdr = toon_lib.read_bytes()[:20]
        try:
            bpy.ops.wm.open_mainfile(filepath=str(toon_lib))
            h_arms = [o for o in bpy.data.objects if hrc.is_humanoid_armature(o)]
            if h_arms:
                for idx, arm in enumerate(h_arms):
                    nm = arm.name
                    _, msg = hrc.convert_armature_to_human_rig(arm, rig_name=f"StrygaHumanRig_Lib_{idx}", preserve_local_space=True)
                    report.append(f"  [OK] {nm} -> {msg}")
                afix = hrc.fix_all_alpha_face_materials()
                out_lib = out_dir / "toon_library_v2_humanrig.blend"
                bpy.ops.wm.save_as_mainfile(filepath=str(out_lib), compress=True)
                report.append(f"  SAVED: {out_lib.name} ({out_lib.stat().st_size/1024/1024:.2f} MB, alpha_fixed={afix})")
            else:
                report.append("  No humanoid armatures found inside toon_library_v1.blend.")
        except Exception as exc:
            report.append(f"  [SKIPPED - INCOMPATIBLE FORMAT] header={hdr!r} | err={exc}")

    # 4) Scan EVERY .glb stored anywhere inside the git repo!
    report.append("\n[GIT REPO GLB SCAN] Scanning all .glb files in rudrarajkumar/toon-studio:")
    repo_glbs = sorted([p for p in repo_dir.rglob("*.glb") if ".git" not in p.parts])
    repo_upgraded = 0
    for rg in repo_glbs:
        rel = rg.relative_to(repo_dir)
        out_g = glbs_dir / "repo_characters_v6_humanrig" / f"{rg.stem}_v6_humanrig.glb"
        ok, msg = upgrade_single_glb_file(rg, out_g, rg.stem)
        if ok:
            repo_upgraded += 1
            exported_glbs.append(f"repo_characters_v6_humanrig/{out_g.name}")
            report.append(f"  [UPGRADED] {rel} -> {msg}")
        else:
            report.append(f"  [NON-CHAR] {rel}: {msg}")

    report.append(f"\nTOTAL UPGRADED CHARACTER .GLB FILES EXPORTED: {len(exported_glbs)} (repo humanoid GLBs upgraded: {repo_upgraded})")
    report.append(f"JOB 1 FREE CPU TIME: {round(time.time() - t0, 1)}s (INR 0.00)")
    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
