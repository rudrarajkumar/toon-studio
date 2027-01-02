"""
60-Second Free CPU Proof of ALL 3 Requested Fixes:
  1. Panel 1: Live-City Hero Apartment + Striped Awnings + Street + Surrounding Skyline (1000327700.png match!)
  2. Panel 2: Live-City Yellow-Clocktower School + Target Courtyard + Basketball/Soccer Courts + City Skyline (1000327710.png match!)
  3. Panel 3: 4-Cast Close-Up using RESTORED hair_and_props_v2.glb (1000328248.jpg!) + Repaired 12-Expressions + Glasses + Untouched Hero Cowlick
  4. Panel 4: Live-City Hero Alley + Neighboring Apartment Skyline
  5. 10-Second (180f @ 18 FPS) Motion Clip in the Live-City School Courtyard proving desynchronized walking,
     natural relaxed arms, unique conversational gestures, eye-level head tracking & live expression swaps!
"""
import argparse
import math
import subprocess
import sys
import time
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stryga_studio_core as core


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets-dir", required=True)
    ap.add_argument("--repo-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    return ap.parse_args(argv)


def render_still(sc, cam, loc, tgt, lens, out_path: Path, rx=800, ry=450):
    sc.render.resolution_x = rx
    sc.render.resolution_y = ry
    cam.data.lens = lens
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)


def main():
    t0 = time.time()
    args = parse_args()
    adir = Path(args.assets_dir)
    rdir = Path(args.repo_dir)
    odir = Path(args.out_dir)
    odir.mkdir(parents=True, exist_ok=True)
    fdir = odir / "clip_frames"
    fdir.mkdir(parents=True, exist_ok=True)

    # Extract South Neighborhood (covers BOTH Hero Apartment X[-30..-10], Y[-40..-15] AND School X[12..56], Y[-40..-15] + surrounding skyline!)
    nbhd = core.extract_live_city_neighborhood(
        adir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(8.0, -26.0),
        active_radius=105.0,
        skyline_radius=240.0,
        keep_cars_count=2,
    )
    sc = bpy.context.scene
    core.lock_studio_eevee_18fps(sc)

    # Place 2 velocity-proven forward cars cruising along South Main Ave (X=-3.2 / +3.2)
    cars = nbhd["cars"]
    _, road_z, _ = core.raycast_static_z(sc, -3.0, -26.0, z_top=2.0)
    road_z = road_z if road_z > 0.0 else 0.06
    if len(cars) >= 1:
        cars[0].rotation_euler = (0, 0, math.pi)
        cars[0].location = Vector((-3.2, -22.0, road_z))
    if len(cars) >= 2:
        cars[1].rotation_euler = (0, 0, 0.0)
        cars[1].location = Vector((3.2, -30.0, road_z))

    # Probe exact sidewalk Z outside Hero's Apartment (X=-9.8, Y=-27.5) & School Target Courtyard Z (X=27.5, Y=-21.8)!
    saved = core.hide_objs(cars)
    ok_apt, apt_z, apt_obj = core.raycast_static_z(sc, -10.0, -27.5, z_top=2.5)
    ok_sch, sch_z, sch_obj = core.raycast_static_z(sc, 27.5, -21.8, z_top=2.5)
    core.restore_objs(saved)
    apt_z = apt_z if (ok_apt and 0.0 <= apt_z <= 0.5) else 0.18
    sch_z = sch_z if (ok_sch and 0.0 <= sch_z <= 0.5) else 0.18

    # Load 4 Distinct Cast Members using ONLY full-leg outfits + RESTORED hair_and_props_v2.glb + Repaired 12-Expressions!
    ual = core.load_ual_18fps_actions(adir / "stryga_human_ual_anims_18fps.blend")
    face_glb = rdir / "threejs_poc" / "face_engine_12fps.glb"

    hero = core.load_assembled_character(sc, adir, rdir, "Hero", "hero", "male")
    maya = core.load_assembled_character(
        sc, adir, rdir, "Maya", "f_03_lavender_hoodie_jeans_v6_humanrig.glb", "female",
        hair_style="hair_long_wavy", hair_tint_rgb=(0.30, 0.16, 0.12), glasses_type="glasses_round",
    )
    leo = core.load_assembled_character(
        sc, adir, rdir, "Leo", "m_04_denim_trucker_v6_humanrig.glb", "male",
        hair_style="hair_spiky", hair_tint_rgb=(0.18, 0.14, 0.12),
    )
    director = core.load_assembled_character(
        sc, adir, rdir, "Director", "m_08_casual_polo_v6_humanrig.glb", "male",
        hair_style="hair_short_parted", hair_tint_rgb=(0.20, 0.18, 0.24), glasses_type="glasses_rect",
    )

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [(1, "neutral"), (65, "shock"), (125, "sparkle_joy")], role_tag="Hero")
    core.bind_locked_face_engine(maya["meshes"], face_glb, "female", [(1, "sparkle_joy"), (75, "skeptical"), (135, "laugh")], role_tag="Maya")
    core.bind_locked_face_engine(leo["meshes"], face_glb, "male", [(1, "laugh"), (85, "wide_panic"), (140, "smug")], role_tag="Leo")
    core.bind_locked_face_engine(director["meshes"], face_glb, "male", [(1, "smug"), (95, "relieved")], role_tag="Director")

    # Apply unified cel shading while preserving restored illustrated hair textures!
    ld = core.apply_stryga_cel_and_outlines(rdir, add_set_outlines=False)

    cam = bpy.data.objects.new("QA_Cam", bpy.data.cameras.new("QA_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 2500.0

    # --- STILL 1 & 3 & 4: Stage Hero Apartment Neighborhood (X~-10.2, Y~-27.5) & Alley (X~-25, Y~-28) ---
    # Temporarily place cast cleanly outside Hero's red-brick apartment for Panel 1 & Panel 3 (Close-Up)!
    core.animate_character_natural_18fps(sc, hero, ual, 18, [{"f0": 1, "f1": 18, "p0": (-10.0, -27.2, apt_z), "p1": (-10.0, -27.2, apt_z), "mode": "talk_casual", "yaw_override": -math.pi * 0.5}], phase_frames=0)
    core.animate_character_natural_18fps(sc, maya, ual, 18, [{"f0": 1, "f1": 18, "p0": (-10.0, -28.4, apt_z), "p1": (-10.0, -28.4, apt_z), "mode": "listen_engaged", "yaw_override": -1.25}], phase_frames=6)
    core.animate_character_natural_18fps(sc, leo,  ual, 18, [{"f0": 1, "f1": 18, "p0": (-10.0, -26.0, apt_z), "p1": (-10.0, -26.0, apt_z), "mode": "idle_relaxed", "yaw_override": -1.85}], phase_frames=11)
    core.animate_character_natural_18fps(sc, director, ual, 18, [{"f0": 1, "f1": 18, "p0": (-10.0, -29.6, apt_z), "p1": (-10.0, -29.6, apt_z), "mode": "idle_relaxed", "yaw_override": -1.45}], phase_frames=4)
    sc.frame_set(1)
    bpy.context.view_layer.update()

    # Panel 1: Hero's Real Live-City Brick Apartment + Striped Awnings + Street + Surrounding Skyline!
    render_still(sc, cam, (4.0, -17.5, apt_z + 5.2), (-15.0, -28.0, apt_z + 3.2), 24.0, odir / "p1_live_hero_apt.jpg")
    # Panel 3: 4-Cast Close-Up showing RESTORED hair_and_props_v2.glb + Repaired 12-Expressions + Pupil-Centered Glasses!
    render_still(sc, cam, (-5.8, -27.8, apt_z + 1.54), (-10.0, -27.8, apt_z + 1.48), 44.0, odir / "p3_restored_hair_faces.jpg")
    # Panel 4: Hero's Real Live-City Brick Alley looking north toward the colorful city skyline!
    render_still(sc, cam, (-25.0, -35.0, apt_z + 2.4), (-25.0, -18.0, apt_z + 3.5), 24.0, odir / "p4_live_alley_skyline.jpg")

    # --- STILL 2 & 10-SECOND ACTING MOTION CLIP (180 frames @ 18 FPS) IN LIVE-CITY SCHOOL COURTYARD ---
    # Courtyard Target Circle center = (27.5, -21.8), School yellow clocktower behind at Y~-30 facing +Y!
    # Cast walks in DESYNCHRONIZED natural strides, stops cleanly, and converses with natural relaxed hands & eye contact!
    TOTAL_F = 180
    core.animate_character_natural_18fps(
        sc, hero, ual, TOTAL_F,
        segments=[
            {"f0": 1,  "f1": 58,  "p0": (23.2, -21.2, sch_z), "p1": (26.8, -21.2, sch_z), "mode": "walk"},  # 3.6m in 3.2s = 1.13 m/s!
            {"f0": 59, "f1": 180, "p0": (26.8, -21.2, sch_z), "p1": (26.8, -21.2, sch_z), "mode": "talk_casual", "yaw_override": -math.pi * 0.5},
        ],
        phase_frames=0, cadence_mult=1.00,
        head_keys=[(1, 0.0, 0.0), (65, 0.06, -0.10), (115, 0.14, 0.15), (180, 0.04, 0.0)],
    )
    core.animate_character_natural_18fps(
        sc, maya, ual, TOTAL_F,
        segments=[
            {"f0": 1,  "f1": 70,  "p0": (21.6, -20.0, sch_z), "p1": (25.6, -20.2, sch_z), "mode": "walk"},  # 4.0m in 3.8s = 1.05 m/s!
            {"f0": 71, "f1": 180, "p0": (25.6, -20.2, sch_z), "p1": (25.6, -20.2, sch_z), "mode": "listen_engaged", "yaw_override": -1.25},
        ],
        phase_frames=6, cadence_mult=0.95,
        head_keys=[(1, 0.0, 0.0), (75, 0.05, -0.15), (130, 0.12, 0.10), (180, 0.05, 0.0)],
    )
    core.animate_character_natural_18fps(
        sc, leo, ual, TOTAL_F,
        segments=[
            {"f0": 1,  "f1": 64,  "p0": (22.0, -22.6, sch_z), "p1": (25.8, -22.4, sch_z), "mode": "walk"},  # 3.8m in 3.5s = 1.09 m/s!
            {"f0": 65, "f1": 180, "p0": (25.8, -22.4, sch_z), "p1": (25.8, -22.4, sch_z), "mode": "react_shock", "yaw_override": -1.85},
        ],
        phase_frames=11, cadence_mult=1.06,
        head_keys=[(1, 0.0, 0.0), (85, 0.16, 0.18), (140, 0.04, -0.12), (180, 0.04, 0.0)],
    )
    core.animate_character_natural_18fps(
        sc, director, ual, TOTAL_F,
        segments=[
            {"f0": 1,  "f1": 180, "p0": (29.2, -21.2, sch_z), "p1": (29.2, -21.2, sch_z), "mode": "talk_casual", "yaw_override": math.pi * 0.5},
        ],
        phase_frames=4, cadence_mult=0.96,
        head_keys=[(1, 0.02, 0.0), (95, 0.06, 0.12), (180, 0.04, -0.06)],
    )

    sc.frame_set(90)
    bpy.context.view_layer.update()
    # Panel 2: Real Live-City Yellow-Clocktower School + Target Courtyard + Courts + Surrounding City Blocks!
    render_still(sc, cam, (20.0, -9.5, sch_z + 7.2), (28.0, -27.0, sch_z + 3.2), 24.0, odir / "p2_live_school_courtyard.jpg")

    # Stitch 4-Panel Neighborhood & Cast QA Sheet
    subprocess.run([
        "ffmpeg", "-y",
        "-i", str(odir / "p1_live_hero_apt.jpg"),
        "-i", str(odir / "p2_live_school_courtyard.jpg"),
        "-i", str(odir / "p3_restored_hair_faces.jpg"),
        "-i", str(odir / "p4_live_alley_skyline.jpg"),
        "-filter_complex", "[0:v][1:v]hstack=inputs=2[t];[2:v][3:v]hstack=inputs=2[b];[t][b]vstack=inputs=2[out]",
        "-map", "[out]", "-q:v", "3", str(odir / "stryga_live_neighborhood_qa.jpg"),
    ], check=True)

    # Render 10-second (180f @ 18 FPS) Natural Acting Motion Proof Clip with 3 crisp KITO camera cuts!
    sc.render.resolution_x = 1280
    sc.render.resolution_y = 720
    cuts = [
        (1,   60,  26.0, Vector((25.5, -13.5, sch_z + 3.2)), Vector((27.0, -15.5, sch_z + 2.2)), Vector((25.5, -21.4, sch_z + 1.3)), Vector((27.5, -21.4, sch_z + 1.3))),
        (61,  120, 42.0, Vector((28.8, -19.0, sch_z + 1.52)), Vector((28.4, -19.2, sch_z + 1.52)), Vector((26.4, -21.2, sch_z + 1.44)), Vector((26.4, -21.2, sch_z + 1.46))),
        (121, 180, 28.0, Vector((27.8, -16.2, sch_z + 1.85)), Vector((24.0, -14.8, sch_z + 2.80)), Vector((27.6, -21.6, sch_z + 1.45)), Vector((27.8, -22.5, sch_z + 1.85))),
    ]
    for f0, f1, lens, l0, l1, t0v, t1v in cuts:
        cam.data.lens = lens
        for fr in range(f0, f1 + 1):
            u = (fr - f0) / max(float(f1 - f0), 1.0)
            loc = l0.lerp(l1, u)
            tgt = t0v.lerp(t1v, u)
            sc.frame_set(fr)
            cam.location = loc
            cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
            sc.render.filepath = str(fdir / f"f_{fr:04d}.jpg")
            bpy.ops.render.render(write_still=True)

    out_mp4 = odir / "stryga_natural_acting_10s_18fps.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-framerate", "18", "-i", str(fdir / "f_%04d.jpg"),
        "-vf", "scale=1920:1080:flags=lanczos",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_mp4),
    ], check=True)

    rep = "\n".join([
        "=== STRYGA LIVE-CITY NEIGHBORHOOD + RESTORED HAIR_V2 + NATURAL ACTING PROOF (INR 0.00) ===",
        f"LIVE CITY TILES:  active={nbhd['active_tiles']} | skyline_backdrop={nbhd['skyline_tiles']} | cars={nbhd['car_log']}",
        f"GROUND PROBES:    hero_apt_z={apt_z:.3f} ({apt_obj}) | school_courtyard_z={sch_z:.3f} ({sch_obj})",
        f"RESTORED HAIR V2: Hero={hero['hair']} | Maya={maya['hair']}+{maya['glasses']} | Leo={leo['hair']} | Director={director['hair']}+{director['glasses']}",
        f"LOOKDEV:          {ld} | 10s_clip={round(out_mp4.stat().st_size/1024, 1)} KB | total_time={round(time.time()-t0, 1)}s",
    ]) + "\n"
    (odir / "live_nbhd_acting_report.txt").write_text(rep, encoding="utf-8")
    print(rep, flush=True)


if __name__ == "__main__":
    main()
