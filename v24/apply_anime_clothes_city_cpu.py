"""
Job 2 (Free CPU - INR 0.00):
Upgrades ALL 32 active NPCs & Crowds inside stryga_atp_city_master_v8_studio.blend (zero missed!)
to the exact same HarisoESP Realistic-Yet-2D Anime Cloth Design & Dynamic Bend/Fold-Shadow Cel Shader,
preserving all verified Humanoid UAL 18 FPS animations, road-locked Bus, 66 forward vehicles, bridge
grounding & Blender 4.1.1 900p @ 18 FPS studio defaults.
"""
import argparse
import sys
import time
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_rig_core as hrc  # noqa: E402
import anime_cloth_tailor as act  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-blend", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def render_city_cloth_qa(sc, qa_dir: Path):
    qa_dir.mkdir(parents=True, exist_ok=True)
    old_w, old_h = sc.render.resolution_x, sc.render.resolution_y
    sc.render.resolution_x = 640
    sc.render.resolution_y = 360

    cam = bpy.data.objects.new("CityClothQACam", bpy.data.cameras.new("CityClothQACam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 3500.0

    def pos_at(name, frame, fallback):
        sc.frame_set(frame)
        bpy.context.view_layer.update()
        o = bpy.data.objects.get(name)
        return o.matrix_world.translation.copy() if o else Vector(fallback)

    br_p = pos_at("NPC_CPark_Bridge", 36, (113.0, -5.0, 2.2))
    walk1_p = pos_at("NPC_MainW_Walk1", 14, (-9.9, 12.0, 0.2))
    walk2_p = pos_at("NPC_MainE_Walk1", 14, (9.9, 12.0, 0.2))
    crowd_p = pos_at("Crowd_CParkFnt_1", 16, (86.0, 14.0, 0.36))
    school_p = pos_at("Crowd_SchoolYrd_0", 16, (25.5, -21.2, 0.2))

    panels = [
        ("p1_bridge_closeup.jpg",   36, 48.0, br_p + Vector((-3.2, -2.6, 1.45)),    br_p + Vector((0.0, 0.0, 0.95))),
        ("p2_mainw_walker.jpg",     14, 48.0, walk1_p + Vector((2.6, -2.6, 1.35)),  walk1_p + Vector((0.0, 0.0, 0.95))),
        ("p3_maine_walker.jpg",     14, 48.0, walk2_p + Vector((-2.6, -2.6, 1.35)), walk2_p + Vector((0.0, 0.0, 0.95))),
        ("p4_park_fountain.jpg",    16, 40.0, crowd_p + Vector((-3.8, -4.4, 1.85)), Vector((86.4, 19.6, 1.05))),
        ("p5_school_crowd.jpg",     16, 44.0, school_p + Vector((-3.0, -3.5, 1.55)), school_p + Vector((1.2, 0.2, 0.95))),
        ("p6_main_ave_street.jpg",  12, 26.0, Vector((-1.0, -24.0, 6.2)),           Vector((1.5, 22.0, 2.5))),
    ]
    for fn, fr, lens, loc, tgt in panels:
        sc.frame_set(fr)
        cam.data.lens = lens
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(qa_dir / fn)
        bpy.ops.render.render(write_still=True)

    bpy.data.objects.remove(cam, do_unlink=True)
    sc.render.resolution_x, sc.render.resolution_y = old_w, old_h
    sc.frame_set(1)


def main():
    t0 = time.time()
    args = parse_args()
    bpy.ops.wm.open_mainfile(filepath=args.in_blend)
    sc = bpy.context.scene
    sc.render.fps = hrc.FPS

    human_arms = [
        o for o in sorted(bpy.data.objects, key=lambda x: x.name)
        if hrc.is_humanoid_armature(o) and not o.hide_render
    ]
    report = [
        "=== JOB 2: ALL 32 LIVE-CITY NPCs HARISO 2D-ANIME CLOTHES UPGRADE (BLENDER 4.1.1 | INR 0.00) ===",
        f"DISCOVERED ACTIVE CITY HUMAN NPCs/CROWDS: {len(human_arms)}",
    ]

    tot_tailored = 0
    tot_details = 0
    tot_outlines = 0
    missed = 0

    for arm in human_arms:
        res = act.upgrade_character_clothes_to_hariso_2d_anime(arm, is_city_npc=True)
        tot_tailored += res["tailored_meshes"]
        tot_details += res["details_offset"]
        tot_outlines += res["outlines_rebuilt"]
        if res["tailored_meshes"] == 0:
            missed += 1
        report.append(
            f"  [NPC] {arm.name:30s} | garments={res['tailored_meshes']} details={res['details_offset']} "
            f"outlines={res['outlines_rebuilt']}"
        )

    afix = hrc.fix_all_alpha_face_materials()
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    # Ensure locked Blender 4.1.1 900p @ 18 FPS studio render settings remain intact
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 900
    sc.render.fps = hrc.FPS
    sc.render.use_persistent_data = True
    sc.use_nodes = False
    sc.eevee.taa_render_samples = 4
    sc.eevee.use_bloom = True
    sc.eevee.bloom_intensity = 0.05

    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = Path(args.out_blend).stat().st_size / (1024 * 1024)

    render_city_cloth_qa(sc, Path(args.qa_dir))

    report.append(f"\nSUMMARY: upgraded {len(human_arms) - missed}/{len(human_arms)} NPCs (MISSED={missed})")
    report.append(f"TOTAL GARMENTS TAILORED: {tot_tailored} | DETAILS OFFSET: {tot_details} | OUTLINES REBUILT: {tot_outlines} | ALPHA FACES: {afix}")
    report.append(f"SAVED MASTER CITY: {Path(args.out_blend).name} ({sz_mb:.2f} MB) | CPU TIME: {round(time.time() - t0, 1)}s (INR 0.00)")

    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
