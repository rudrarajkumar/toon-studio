"""
Stryga Live-City Neighborhood Multi-Set 18 FPS Studio Builder (Blender 4.1.1 | INR 0.00 Free CPU):
Pulls ALL exterior sets directly from stryga_atp_city_master_v8_studio.blend with surrounding static
city skyline backdrop (Sketchfab neighborhood method), uses ONLY restored hair_and_props_v2.glb +
repaired 12M/12F face_engine_12fps.glb + natural desynchronized acting (ZERO zombie hands, ZERO stray props!).
"""
import argparse
import json
import math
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
    ap.add_argument("--episode", required=True)
    ap.add_argument("--set-id", required=True)
    ap.add_argument("--assets-dir", required=True)
    ap.add_argument("--repo-dir", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--out-shotlist", required=True)
    ap.add_argument("--out-qa", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def setup_bright_sky_and_sun(sc, sun_rot=(46, 18, 34), sun_energy=2.7):
    w = sc.world or bpy.data.worlds.new("Stryga_DaySky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.78, 0.91, 1.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.42
    ramp.color_ramp.elements[1].color = (0.34, 0.68, 0.98, 1.0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    sd = bpy.data.lights.new("Stryga_KeySun", type="SUN")
    sd.color = (1.0, 0.95, 0.86)
    sd.energy = sun_energy
    sd.use_shadow = True
    so = bpy.data.objects.new("Stryga_KeySun", sd)
    so.rotation_euler = tuple(math.radians(a) for a in sun_rot)
    sc.collection.objects.link(so)


def probe_floor_z(sc, dyn_objs: list, x: float, y: float, z_top: float, default_z: float) -> float:
    saved = core.hide_objs(dyn_objs)
    try:
        ok, gz, _ = core.raycast_static_z(sc, x, y, z_top=z_top)
        return gz if ok else default_z
    finally:
        core.restore_objs(saved)


def verify_shots_bidirectional_los(sc, shots: list, dyn_objs: list, prefer_nudge: Vector, clamp_bounds=None) -> int:
    saved = core.hide_objs(dyn_objs)
    nudged = 0
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        offsets = [Vector((0, 0, 0)), Vector((0.20, 0, 0)), Vector((-0.20, 0, 0)), Vector((0, 0, 0.18)), Vector((0, 0, -0.15))]
        for sh in shots:
            sh["type"] = "animated"
            sh["skip_step"] = 1
            sh["hide_collections"] = []
            for kl, kt in (("loc_start", "tgt_start"), ("loc_end", "tgt_end")):
                loc = Vector(sh[kl])
                tgt = Vector(sh[kt])
                for _attempt in range(8):
                    vec = tgt - loc
                    if vec.length < 0.7:
                        break
                    blocked = False
                    for off in offsets:
                        p0 = loc + off
                        vf = tgt - p0
                        df = vf.length
                        if df < 0.6:
                            continue
                        h1, *_ = sc.ray_cast(deps, p0, vf.normalized(), distance=df - 0.42)
                        h2, *_ = sc.ray_cast(deps, tgt - vf.normalized() * 0.42, -vf.normalized(), distance=df - 0.42)
                        if h1 or h2:
                            blocked = True
                            break
                    if not blocked:
                        break
                    loc = loc.lerp(tgt, 0.14) + prefer_nudge * 0.45
                    nudged += 1
                if clamp_bounds is not None:
                    b_mn, b_mx = clamp_bounds
                    loc = Vector((
                        max(b_mn.x, min(b_mx.x, loc.x)),
                        max(b_mn.y, min(b_mx.y, loc.y)),
                        max(b_mn.z, min(b_mx.z, loc.z)),
                    ))
                sh[kl] = [round(loc.x, 3), round(loc.y, 3), round(loc.z, 3)]
    finally:
        core.restore_objs(saved)
    return nudged


def scan_clear_west_sidewalk(sc, dyn_objs: list, y0: float = 4.0, y1: float = 34.0) -> tuple[float, float, float]:
    saved = core.hide_objs(dyn_objs)
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        ok_rd, road_z, _ = core.raycast_static_z(sc, -3.0, 12.0, z_top=1.50)
        road_z = road_z if ok_rd else 0.06
        best_score, best_x, best_z = -1e9, -9.3, 0.18
        for xi in range(22):
            x = -8.1 - xi * 0.12
            zs, obs = [], 0
            for yi in range(45):
                y = y0 + (y1 - y0) * (yi / 44.0)
                ok, gz, _ = core.raycast_static_z(sc, x, y, z_top=1.50)
                if not ok or gz < road_z + 0.06 or gz > 0.35:
                    obs += 5
                    continue
                zs.append(gz)
                for hz in (0.35, 0.85, 1.35):
                    for dx, dy in ((0.55, 0), (-0.55, 0), (0, 0.55), (0, -0.55)):
                        h, *_ = sc.ray_cast(deps, Vector((x, y, gz + hz)), Vector((dx, dy, 0)).normalized(), distance=0.58)
                        if h:
                            obs += 2
            if len(zs) < 30:
                continue
            med_z = sorted(zs)[len(zs) // 2]
            score = 20.0 - obs * 8.0 - abs(x - (-9.4)) * 1.5
            if score > best_score:
                best_score, best_x, best_z = score, round(x, 3), round(med_z, 4)
        return best_x, best_z, round(road_z, 4)
    finally:
        core.restore_objs(saved)


def spawn_main_cast(sc, assets_dir: Path, repo_dir: Path, include_leo: bool = False, include_director: bool = False) -> dict:
    """Spawns consistent cast across all 4 sets using restored hair_and_props_v2.glb + full-leg outfits."""
    cast = {}
    cast["Hero"] = core.load_assembled_character(sc, assets_dir, repo_dir, "Hero", "hero", "male")
    cast["Maya"] = core.load_assembled_character(
        sc, assets_dir, repo_dir, "Maya", "f_03_lavender_hoodie_jeans_v6_humanrig.glb", "female",
        hair_style="hair_long_wavy", hair_tint_rgb=(0.30, 0.16, 0.12), glasses_type="glasses_round",
    )
    if include_leo:
        cast["Leo"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Leo", "m_04_denim_trucker_v6_humanrig.glb", "male",
            hair_style="hair_spiky", hair_tint_rgb=(0.18, 0.14, 0.12),
        )
    if include_director:
        cast["Director"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Director", "m_08_casual_polo_v6_humanrig.glb", "male",
            hair_style="hair_short_parted", hair_tint_rgb=(0.20, 0.18, 0.24), glasses_type="glasses_rect",
        )
    return cast


# ==============================================================================
# SET 1: REAL BEDROOM INTERIOR (hero_apartment_p2_closeup.glb — INTERIOR ONLY)
# ==============================================================================

def build_set_apt_bedroom(assets_dir: Path, repo_dir: Path, total_frames: int):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    setup_bright_sky_and_sun(sc, sun_rot=(48, 22, 35), sun_energy=2.6)
    bpy.ops.import_scene.gltf(filepath=str(assets_dir / "hero_apartment_p2_closeup.glb"))
    bpy.context.view_layer.update()

    ad = bpy.data.lights.new("Bed_InteriorFill", type="AREA")
    ad.energy = 115.0
    ad.size = 3.5
    ad.color = (1.0, 0.97, 0.92)
    ao = bpy.data.objects.new("Bed_InteriorFill", ad)
    ao.location = Vector((-16.0, -21.5, 5.8))
    sc.collection.objects.link(ao)

    floor_z = probe_floor_z(sc, [], -16.2, -21.4, z_top=4.8, default_z=3.68)
    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_main_cast(sc, assets_dir, repo_dir)
    hero, maya = cast["Hero"], cast["Maya"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "neutral"), (260, "skeptical"), (420, "shock"), (620, "wide_panic"), (860, "smug"), (1050, "shock"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(maya["meshes"], face_glb, "female", [
        (1, "wide_panic"), (560, "shock"), (820, "skeptical"), (1010, "sparkle_joy"),
    ], role_tag="Maya")

    p0, p1, p2, p3 = (-17.2, -20.8, floor_z), (-15.5, -20.8, floor_z), (-15.9, -22.1, floor_z), (-14.5, -23.1, floor_z)
    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 180,  "p0": p0, "p1": p0, "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
        {"f0": 181,  "f1": 212,  "p0": p0, "p1": p1, "mode": "walk"},
        {"f0": 213,  "f1": 520,  "p0": p1, "p1": p1, "mode": "react_shock",  "yaw_override": -math.pi * 0.35},
        {"f0": 521,  "f1": 548,  "p0": p1, "p1": p2, "mode": "walk"},
        {"f0": 549,  "f1": 1060, "p0": p2, "p1": p2, "mode": "talk_casual",  "yaw_override": -math.pi * 0.72},
        {"f0": 1061, "f1": 1090, "p0": p2, "p1": p3, "mode": "walk"},
        {"f0": 1091, "f1": 1260, "p0": p3, "p1": p3, "mode": "idle_relaxed", "yaw_override": -math.pi * 0.65},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (260, -0.04, 0.08), (440, 0.10, 0.22), (640, 0.04, -0.12), (1050, 0.06, 0.0), (1260, 0.02, 0.0)])

    m0, m1 = (-14.3, -23.3, floor_z), (-14.9, -22.5, floor_z)
    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1,    "f1": 490,  "p0": m0, "p1": m0, "mode": "idle_relaxed",   "yaw_override": 0.65},
        {"f0": 491,  "f1": 510,  "p0": m0, "p1": m1, "mode": "walk"},
        {"f0": 511,  "f1": 1120, "p0": m1, "p1": m1, "mode": "listen_engaged", "yaw_override": 1.15},
        {"f0": 1121, "f1": 1140, "p0": m1, "p1": m0, "mode": "walk"},
        {"f0": 1141, "f1": 1260, "p0": m0, "p1": m0, "mode": "idle_relaxed",   "yaw_override": -2.4},
    ], phase_frames=7, cadence_mult=0.95, head_keys=[(1, 0.02, 0.0), (540, 0.08, 0.10), (880, 0.04, -0.08), (1260, 0.02, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = floor_z
    shots = [
        {"name": "a01_room_establish", "start": 1,    "end": 110,  "lens": 24.0, "loc_start": [-14.2, -23.6, z + 1.55], "loc_end": [-14.6, -23.1, z + 1.48], "tgt_start": [-17.6, -20.6, z + 0.95], "tgt_end": [-17.2, -20.8, z + 1.10]},
        {"name": "a02_hero_wake_med",  "start": 111,  "end": 195,  "lens": 38.0, "loc_start": [-15.2, -22.2, z + 1.42], "loc_end": [-15.0, -22.0, z + 1.42], "tgt_start": [-17.2, -20.8, z + 1.32], "tgt_end": [-16.6, -20.8, z + 1.32]},
        {"name": "a03_walk_to_desk",   "start": 196,  "end": 285,  "lens": 32.0, "loc_start": [-15.6, -23.1, z + 1.35], "loc_end": [-14.8, -22.7, z + 1.35], "tgt_start": [-16.4, -20.8, z + 1.18], "tgt_end": [-15.5, -20.8, z + 1.25]},
        {"name": "a04_hero_skept_cu",  "start": 286,  "end": 395,  "lens": 46.0, "loc_start": [-14.2, -21.8, z + 1.48], "loc_end": [-14.4, -21.6, z + 1.48], "tgt_start": [-15.5, -20.8, z + 1.46], "tgt_end": [-15.5, -20.8, z + 1.46]},
        {"name": "a05_hero_shock_cu",  "start": 396,  "end": 495,  "lens": 48.0, "loc_start": [-14.3, -21.7, z + 1.48], "loc_end": [-14.5, -21.5, z + 1.48], "tgt_start": [-15.5, -20.8, z + 1.48], "tgt_end": [-15.5, -20.8, z + 1.48]},
        {"name": "a06_maya_enters",    "start": 496,  "end": 595,  "lens": 34.0, "loc_start": [-16.8, -20.8, z + 1.42], "loc_end": [-16.5, -21.0, z + 1.42], "tgt_start": [-14.8, -22.6, z + 1.34], "tgt_end": [-15.0, -22.4, z + 1.36]},
        {"name": "a07_duo_wide",       "start": 596,  "end": 715,  "lens": 26.0, "loc_start": [-17.4, -23.4, z + 1.45], "loc_end": [-17.1, -23.0, z + 1.45], "tgt_start": [-15.4, -22.3, z + 1.25], "tgt_end": [-15.4, -22.3, z + 1.28]},
        {"name": "a08_maya_panic_cu",  "start": 716,  "end": 825,  "lens": 46.0, "loc_start": [-16.2, -21.7, z + 1.48], "loc_end": [-16.0, -21.9, z + 1.48], "tgt_start": [-14.9, -22.5, z + 1.46], "tgt_end": [-14.9, -22.5, z + 1.46]},
        {"name": "a09_hero_plan_cu",   "start": 826,  "end": 940,  "lens": 46.0, "loc_start": [-14.7, -23.1, z + 1.48], "loc_end": [-14.9, -22.9, z + 1.48], "tgt_start": [-15.9, -22.2, z + 1.46], "tgt_end": [-15.9, -22.2, z + 1.46]},
        {"name": "a10_maya_joy_cu",    "start": 941,  "end": 1045, "lens": 46.0, "loc_start": [-16.2, -21.8, z + 1.48], "loc_end": [-16.0, -22.0, z + 1.48], "tgt_start": [-14.9, -22.5, z + 1.46], "tgt_end": [-14.9, -22.5, z + 1.46]},
        {"name": "a11_dash_to_door",   "start": 1046, "end": 1155, "lens": 28.0, "loc_start": [-17.4, -20.8, z + 1.42], "loc_end": [-16.8, -21.2, z + 1.42], "tgt_start": [-15.6, -22.3, z + 1.24], "tgt_end": [-14.5, -23.1, z + 1.26]},
        {"name": "a12_room_exit_wide", "start": 1156, "end": 1260, "lens": 24.0, "loc_start": [-14.4, -23.6, z + 1.55], "loc_end": [-14.2, -23.8, z + 1.60], "tgt_start": [-17.0, -21.0, z + 1.12], "tgt_end": [-17.5, -20.6, z + 1.15]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]]
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((-0.3, -0.3, 0.0)))
    return {"set": "hero_apartment_p2_closeup.glb", "floor_z": round(floor_z, 3), "ld": ld, "nudges": nudges}, shots, [(0, 45), (4, 445), (6, 650), (9, 1025)]


# ==============================================================================
# SET 2: DIRECT LIVE-CITY HERO APARTMENT BLOCK, STRIPED AWNINGS & BRICK ALLEY
# ==============================================================================

def build_set_live_apt_street(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(-15.0, -27.0),
        active_radius=82.0,
        skyline_radius=185.0,
        keep_cars_count=2,
    )
    sc = bpy.context.scene
    cars = nbhd["cars"]
    road_z = probe_floor_z(sc, cars, -3.0, -26.0, z_top=2.0, default_z=0.06)
    sw_z = probe_floor_z(sc, cars, -9.8, -27.5, z_top=2.0, default_z=0.18)

    # Animate 2 velocity-proven headlights-first cars cruising cleanly past Hero's brick apartment!
    car_cfgs = [
        (-3.2, math.pi, [(1, 12.0), (420, -68.0), (421, 18.0), (880, -68.0), (881, 16.0), (total_frames, -58.0)]),
        ( 3.2, 0.0,     [(1, -66.0), (500, 22.0), (501, -66.0), (1020, 22.0), (1021, -62.0), (total_frames, 12.0)]),
    ]
    for car, (lx, rz, keys) in zip(cars, car_cfgs):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_main_cast(sc, assets_dir, repo_dir, include_leo=True)
    hero, maya, leo = cast["Hero"], cast["Maya"], cast["Leo"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "neutral"), (280, "sparkle_joy"), (520, "shock"), (740, "wide_panic"), (920, "smug"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(maya["meshes"], face_glb, "female", [
        (1, "skeptical"), (310, "laugh"), (540, "shock"), (800, "wide_panic"),
    ], role_tag="Maya")
    core.bind_locked_face_engine(leo["meshes"], face_glb, "male", [
        (1, "smug"), (520, "wide_panic"), (860, "shock"),
    ], role_tag="Leo")

    # Hero & Maya step out of blue front doors (-10.2, -27.2) -> meet Leo on the apartment sidewalk -> walk north along sidewalk!
    # Distances calibrated to Walk=1.15 m/s & brisk hustle=1.45 m/s (ZERO sliding, staggered phase_frames!)
    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,   "f1": 110,  "p0": (-10.2, -27.2, sw_z), "p1": (-10.2, -27.2, sw_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
        {"f0": 111, "f1": 146,  "p0": (-10.2, -27.2, sw_z), "p1": (-9.5,  -25.2, sw_z), "mode": "walk"},  # 2.12m in 1.94s = 1.09 m/s!
        {"f0": 147, "f1": 920,  "p0": (-9.5,  -25.2, sw_z), "p1": (-9.5,  -25.2, sw_z), "mode": "talk_casual",  "yaw_override": -0.35},
        {"f0": 921, "f1": 1080, "p0": (-9.5,  -25.2, sw_z), "p1": (-9.5,  -15.2, sw_z), "mode": "walk"},  # 10.0m in 8.8s = 1.13 m/s!
        {"f0": 1081,"f1": 1170, "p0": (-9.5,  -15.2, sw_z), "p1": (-9.5,  -15.2, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (520, 0.14, -0.25), (840, 0.06, 0.15), (940, 0.02, 0.0), (1170, 0.02, 0.0)])

    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1,   "f1": 124,  "p0": (-10.2, -28.4, sw_z), "p1": (-10.2, -28.4, sw_z), "mode": "idle_relaxed",   "yaw_override": -math.pi * 0.5},
        {"f0": 125, "f1": 166,  "p0": (-10.2, -28.4, sw_z), "p1": (-10.2, -26.1, sw_z), "mode": "walk"},  # 2.30m in 2.28s = 1.01 m/s!
        {"f0": 167, "f1": 936,  "p0": (-10.2, -26.1, sw_z), "p1": (-10.2, -26.1, sw_z), "mode": "listen_engaged", "yaw_override": -0.22},
        {"f0": 937, "f1": 1098, "p0": (-10.2, -26.1, sw_z), "p1": (-10.2, -16.4, sw_z), "mode": "walk"},  # 9.7m in 8.9s = 1.08 m/s!
        {"f0": 1099,"f1": 1170, "p0": (-10.2, -16.4, sw_z), "p1": (-10.2, -16.4, sw_z), "mode": "idle_relaxed",   "yaw_override": 0.0},
    ], phase_frames=6, cadence_mult=0.95, head_keys=[(1, 0.02, 0.0), (535, 0.14, -0.20), (940, 0.02, 0.0), (1170, 0.02, 0.0)])

    core.animate_character_natural_18fps(sc, leo, ual, total_frames, [
        {"f0": 1,   "f1": 910,  "p0": (-9.6, -23.6, sw_z), "p1": (-9.6, -23.6, sw_z), "mode": "react_shock",  "yaw_override": 2.85},
        {"f0": 911, "f1": 1070, "p0": (-9.6, -23.6, sw_z), "p1": (-9.6, -13.8, sw_z), "mode": "walk"},  # 9.8m in 8.8s = 1.11 m/s!
        {"f0": 1071,"f1": 1170, "p0": (-9.6, -13.8, sw_z), "p1": (-9.6, -13.8, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=11, cadence_mult=1.06, head_keys=[(1, 0.02, 0.0), (520, 0.16, 0.22), (915, 0.02, 0.0), (1170, 0.02, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sw_z
    shots = [
        {"name": "h01_apt_establish",  "start": 1,    "end": 120,  "lens": 24.0, "loc_start": [4.2, -16.8, z + 5.6],  "loc_end": [0.5, -21.0, z + 3.0],  "tgt_start": [-14.0, -27.5, z + 3.2], "tgt_end": [-10.0, -27.4, z + 1.6]},
        {"name": "h02_doors_walkout",  "start": 121,  "end": 225,  "lens": 30.0, "loc_start": [-4.8, -24.2, z + 1.55],"loc_end": [-4.6, -25.4, z + 1.48],"tgt_start": [-10.0, -27.4, z + 1.3], "tgt_end": [-9.8, -25.4, z + 1.3]},
        {"name": "h03_trio_sidewalk",  "start": 226,  "end": 345,  "lens": 28.0, "loc_start": [-4.6, -22.8, z + 1.6], "loc_end": [-4.8, -24.6, z + 1.55],"tgt_start": [-9.8, -24.8, z + 1.32], "tgt_end": [-9.8, -24.8, z + 1.32]},
        {"name": "h04_leo_smug_cu",    "start": 346,  "end": 445,  "lens": 46.0, "loc_start": [-7.6, -25.4, z + 1.48],"loc_end": [-7.8, -25.2, z + 1.48],"tgt_start": [-9.6, -23.6, z + 1.46], "tgt_end": [-9.6, -23.6, z + 1.46]},
        {"name": "h05_hero_joy_cu",    "start": 446,  "end": 530,  "lens": 46.0, "loc_start": [-7.5, -23.6, z + 1.48],"loc_end": [-7.7, -23.8, z + 1.48],"tgt_start": [-9.5, -25.2, z + 1.46], "tgt_end": [-9.5, -25.2, z + 1.46]},
        {"name": "h06_alley_mystery",  "start": 531,  "end": 640,  "lens": 24.0, "loc_start": [-25.0, -35.5, z + 2.3],"loc_end": [-25.0, -31.0, z + 2.5],"tgt_start": [-25.0, -18.0, z + 3.4], "tgt_end": [-25.0, -16.0, z + 3.6]},
        {"name": "h07_maya_shock_cu",  "start": 641,  "end": 745,  "lens": 46.0, "loc_start": [-7.9, -24.4, z + 1.48],"loc_end": [-8.1, -24.6, z + 1.48],"tgt_start": [-10.2, -26.1, z + 1.46],"tgt_end": [-10.2, -26.1, z + 1.46]},
        {"name": "h08_hero_panic_cu",  "start": 746,  "end": 845,  "lens": 46.0, "loc_start": [-7.6, -23.5, z + 1.48],"loc_end": [-7.8, -23.7, z + 1.48],"tgt_start": [-9.5, -25.2, z + 1.46], "tgt_end": [-9.5, -25.2, z + 1.46]},
        {"name": "h09_trio_huddle",    "start": 846,  "end": 920,  "lens": 28.0, "loc_start": [-4.5, -27.2, z + 1.65],"loc_end": [-4.8, -25.8, z + 1.55],"tgt_start": [-9.8, -24.8, z + 1.32], "tgt_end": [-9.8, -24.8, z + 1.32]},
        {"name": "h10_walk_north",     "start": 921,  "end": 1075, "lens": 28.0, "loc_start": [-5.0, -21.2, z + 1.48],"loc_end": [-5.0, -11.5, z + 1.48],"tgt_start": [-9.7, -24.6, z + 1.28], "tgt_end": [-9.7, -15.0, z + 1.28]},
        {"name": "h11_street_pullout", "start": 1076, "end": 1170, "lens": 24.0, "loc_start": [-1.5, -18.0, z + 3.2], "loc_end": [3.0, -12.0, z + 7.2],  "tgt_start": [-11.5, -25.0, z + 2.8], "tgt_end": [-14.0, -28.0, z + 4.2]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]] + leo["meshes"] + [leo["arm"]] + cars
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.8, 0.0, 0.25)))
    return {"set": "live_city_hero_apt_neighborhood", "tiles": nbhd["active_tiles"], "sky": nbhd["skyline_tiles"], "sw_z": round(sw_z, 3), "ld": ld, "nudges": nudges}, shots, [(0, 45), (2, 280), (5, 580), (9, 1000)]


# ==============================================================================
# SET 3: DIRECT LIVE-CITY DOWNTOWN MAIN AVE (SIDEWALK + 4 FORWARD CARS + SKYLINE)
# ==============================================================================

def build_set_live_mainave(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(-3.0, 18.0),
        active_radius=85.0,
        skyline_radius=190.0,
        keep_cars_count=4,
    )
    sc = bpy.context.scene
    live_cars = nbhd["cars"]
    sw_x, sw_z, road_z = scan_clear_west_sidewalk(sc, live_cars, y0=4.0, y1=34.0)

    car_cfgs = [
        (-3.2, math.pi, [(1, 88.0), (420, -45.0), (421, 95.0), (960, -45.0), (961, 102.0), (total_frames, -35.0)]),
        ( 3.2, 0.0,     [(1, -35.0), (520, 105.0), (521, -40.0), (1120, 110.0), (1121, -35.0), (total_frames, 105.0)]),
        (-1.3, math.pi, [(1, 120.0), (620, -45.0), (621, 118.0), (1260, -45.0), (1261, 110.0), (total_frames, 15.0)]),
        ( 1.3, 0.0,     [(1, -60.0), (680, 105.0), (681, -55.0), (total_frames, 115.0)]),
    ]
    for car, (lx, rz, keys) in zip(live_cars, car_cfgs):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_main_cast(sc, assets_dir, repo_dir, include_leo=True)
    hero, maya, leo = cast["Hero"], cast["Maya"], cast["Leo"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "neutral"), (360, "skeptical"), (580, "shock"), (820, "wide_panic"), (1100, "smug"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(maya["meshes"], face_glb, "female", [
        (1, "neutral"), (560, "wide_panic"), (920, "shock"), (1180, "skeptical"),
    ], role_tag="Maya")
    core.bind_locked_face_engine(leo["meshes"], face_glb, "male", [
        (1, "smug"), (600, "shock"), (1120, "laugh"),
    ], role_tag="Leo")

    # Desynchronized natural walk (1.13 m/s) -> stop & converse -> brisk upright hustle (1.42 m/s) — ZERO sync, ZERO hunched Jog!
    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 250,  "p0": (sw_x, 4.4, sw_z),  "p1": (sw_x, 20.0, sw_z), "mode": "walk"},
        {"f0": 251,  "f1": 1120, "p0": (sw_x, 20.0, sw_z), "p1": (sw_x, 20.0, sw_z), "mode": "talk_casual",  "yaw_override": -0.35},
        {"f0": 1121, "f1": 1300, "p0": (sw_x, 20.0, sw_z), "p1": (sw_x, 34.2, sw_z), "mode": "walk"},  # 14.2m in 10s = 1.42 m/s upright hustle!
        {"f0": 1301, "f1": 1620, "p0": (sw_x, 34.2, sw_z), "p1": (sw_x, 34.2, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (580, 0.14, -0.30), (860, 0.08, 0.22), (1120, 0.02, 0.0), (1620, 0.02, 0.0)])

    mx_sw = sw_x + 0.85
    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1,    "f1": 264,  "p0": (mx_sw, 3.0, sw_z),  "p1": (mx_sw, 18.8, sw_z), "mode": "walk"},
        {"f0": 265,  "f1": 1134, "p0": (mx_sw, 18.8, sw_z), "p1": (mx_sw, 18.8, sw_z), "mode": "listen_engaged", "yaw_override": -0.22},
        {"f0": 1135, "f1": 1318, "p0": (mx_sw, 18.8, sw_z), "p1": (mx_sw, 33.0, sw_z), "mode": "walk"},
        {"f0": 1319, "f1": 1620, "p0": (mx_sw, 33.0, sw_z), "p1": (mx_sw, 33.0, sw_z), "mode": "idle_relaxed",   "yaw_override": 0.0},
    ], phase_frames=6, cadence_mult=0.95, head_keys=[(1, 0.02, 0.0), (600, 0.16, -0.22), (1135, 0.02, 0.0), (1620, 0.02, 0.0)])

    lx_sw = sw_x - 0.82
    core.animate_character_natural_18fps(sc, leo, ual, total_frames, [
        {"f0": 1,    "f1": 258,  "p0": (lx_sw, 2.0, sw_z),  "p1": (lx_sw, 17.8, sw_z), "mode": "walk"},
        {"f0": 259,  "f1": 1128, "p0": (lx_sw, 17.8, sw_z), "p1": (lx_sw, 17.8, sw_z), "mode": "react_shock",  "yaw_override": -0.42},
        {"f0": 1129, "f1": 1310, "p0": (lx_sw, 17.8, sw_z), "p1": (lx_sw, 32.0, sw_z), "mode": "walk"},
        {"f0": 1311, "f1": 1620, "p0": (lx_sw, 32.0, sw_z), "p1": (lx_sw, 32.0, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=11, cadence_mult=1.06, head_keys=[(1, 0.02, 0.0), (610, 0.12, -0.26), (1130, 0.02, 0.0), (1620, 0.02, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sw_z
    cx = sw_x + 4.4
    shots = [
        {"name": "m01_city_crane",     "start": 1,    "end": 120,  "lens": 24.0, "loc_start": [-1.5, -10.0, z + 10.2],  "loc_end": [-2.8, -1.0, z + 3.8],   "tgt_start": [-3.0, 16.0, z + 2.4],  "tgt_end": [sw_x, 9.0, z + 1.3]},
        {"name": "m02_sidewalk_walk",  "start": 121,  "end": 265,  "lens": 30.0, "loc_start": [cx, 15.5, z + 1.48],     "loc_end": [cx, 23.2, z + 1.44],    "tgt_start": [sw_x, 11.8, z + 1.2],  "tgt_end": [sw_x, 19.6, z + 1.2]},
        {"name": "m03_trio_stop_wide", "start": 266,  "end": 395,  "lens": 28.0, "loc_start": [cx + 0.5, 22.8, z + 1.5], "loc_end": [cx + 0.2, 22.2, z + 1.5],"tgt_start": [sw_x, 19.2, z + 1.25], "tgt_end": [sw_x, 19.2, z + 1.28]},
        {"name": "m04_hero_skept_cu",  "start": 396,  "end": 530,  "lens": 48.0, "loc_start": [sw_x + 2.2, 21.8, z + 1.48],"loc_end": [sw_x + 2.0, 21.6, z + 1.48],"tgt_start": [sw_x, 20.0, z + 1.46],"tgt_end": [sw_x, 20.0, z + 1.46]},
        {"name": "m05_traffic_pan",    "start": 531,  "end": 670,  "lens": 24.0, "loc_start": [sw_x + 2.4, 15.5, z + 1.55],"loc_end": [sw_x + 3.2, 16.5, z + 1.85],"tgt_start": [-1.5, 26.0, z + 1.4], "tgt_end": [1.5, 36.0, z + 2.2]},
        {"name": "m06_hero_shock_cu",  "start": 671,  "end": 805,  "lens": 48.0, "loc_start": [sw_x + 2.2, 21.7, z + 1.48],"loc_end": [sw_x + 2.0, 21.5, z + 1.48],"tgt_start": [sw_x, 20.0, z + 1.48],"tgt_end": [sw_x, 20.0, z + 1.48]},
        {"name": "m07_maya_panic_cu",  "start": 806,  "end": 940,  "lens": 48.0, "loc_start": [mx_sw + 2.1, 20.6, z + 1.48],"loc_end": [mx_sw + 1.9, 20.4, z + 1.48],"tgt_start": [mx_sw, 18.8, z + 1.46],"tgt_end": [mx_sw, 18.8, z + 1.46]},
        {"name": "m08_trio_orbit",     "start": 941,  "end": 1120, "lens": 30.0, "loc_start": [cx, 23.0, z + 1.55],     "loc_end": [cx, 15.2, z + 1.55],    "tgt_start": [sw_x, 19.2, z + 1.3],  "tgt_end": [sw_x, 19.2, z + 1.35]},
        {"name": "m09_hustle_track",   "start": 1121, "end": 1315, "lens": 28.0, "loc_start": [cx, 24.5, z + 1.36],     "loc_end": [cx, 37.8, z + 1.40],    "tgt_start": [sw_x, 20.2, z + 1.24], "tgt_end": [sw_x, 33.8, z + 1.24]},
        {"name": "m10_sprint_finish",  "start": 1316, "end": 1460, "lens": 32.0, "loc_start": [cx - 0.3, 37.2, z + 1.45],"loc_end": [cx + 0.2, 36.6, z + 1.52],"tgt_start": [sw_x, 33.8, z + 1.3],  "tgt_end": [sw_x, 33.8, z + 1.35]},
        {"name": "m11_avenue_vista",   "start": 1461, "end": 1620, "lens": 22.0, "loc_start": [-2.2, 24.0, z + 3.6],    "loc_end": [-1.2, 16.0, z + 9.2],   "tgt_start": [sw_x + 3.0, 38.0, z + 3.2],"tgt_end": [0.0, 52.0, z + 6.5]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]] + leo["meshes"] + [leo["arm"]] + live_cars
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.8, 0.0, 0.25)))
    return {"set": "live_city_mainave", "sw_x": sw_x, "sw_z": sw_z, "cars": nbhd["car_log"], "ld": ld, "nudges": nudges}, shots, [(0, 45), (1, 185), (5, 720), (8, 1210)]


# ==============================================================================
# SET 4: DIRECT LIVE-CITY YELLOW-CLOCKTOWER SCHOOL TARGET COURTYARD & COURTS
# ==============================================================================

def build_set_live_school_yard(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(28.0, -22.0),
        active_radius=82.0,
        skyline_radius=185.0,
        keep_cars_count=0,
    )
    sc = bpy.context.scene
    sch_z = probe_floor_z(sc, [], 27.5, -21.8, z_top=2.5, default_z=0.204)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_main_cast(sc, assets_dir, repo_dir, include_leo=True, include_director=True)
    hero, maya, leo, director = cast["Hero"], cast["Maya"], cast["Leo"], cast["Director"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "neutral"), (310, "shock"), (610, "smug"), (900, "sparkle_joy"), (1090, "laugh"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(maya["meshes"], face_glb, "female", [
        (1, "skeptical"), (350, "shock"), (890, "sparkle_joy"), (1090, "laugh"),
    ], role_tag="Maya")
    core.bind_locked_face_engine(leo["meshes"], face_glb, "male", [
        (1, "neutral"), (510, "skeptical"), (930, "laugh"),
    ], role_tag="Leo")
    core.bind_locked_face_engine(director["meshes"], face_glb, "male", [
        (1, "smug"), (630, "skeptical"), (910, "relieved"),
    ], role_tag="Director")

    # Hero, Maya & Leo walk onto the real red bullseye target circle (27.5, -21.8) in staggered natural strides
    # to confront Director waiting at (29.4, -21.4)!
    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,   "f1": 115,  "p0": (19.6, -21.4, sch_z), "p1": (26.8, -21.4, sch_z), "mode": "walk"},  # 7.2m in 6.3s = 1.14 m/s!
        {"f0": 116, "f1": 890,  "p0": (26.8, -21.4, sch_z), "p1": (26.8, -21.4, sch_z), "mode": "talk_casual",  "yaw_override": -math.pi * 0.5},
        {"f0": 891, "f1": 1350, "p0": (26.8, -21.4, sch_z), "p1": (26.8, -21.4, sch_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.38},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (330, 0.10, -0.10), (920, 0.12, 0.10), (1350, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1,   "f1": 130,  "p0": (18.4, -20.1, sch_z), "p1": (25.6, -20.2, sch_z), "mode": "walk"},
        {"f0": 131, "f1": 1350, "p0": (25.6, -20.2, sch_z), "p1": (25.6, -20.2, sch_z), "mode": "listen_engaged", "yaw_override": -1.32},
    ], phase_frames=6, cadence_mult=0.95, head_keys=[(1, 0.02, 0.0), (360, 0.08, -0.12), (940, 0.10, 0.14), (1350, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, leo, ual, total_frames, [
        {"f0": 1,   "f1": 124,  "p0": (18.6, -22.7, sch_z), "p1": (25.8, -22.6, sch_z), "mode": "walk"},
        {"f0": 125, "f1": 1350, "p0": (25.8, -22.6, sch_z), "p1": (25.8, -22.6, sch_z), "mode": "react_shock", "yaw_override": -1.80},
    ], phase_frames=11, cadence_mult=1.06, head_keys=[(1, 0.02, 0.0), (540, 0.06, 0.12), (960, 0.10, -0.08), (1350, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, director, ual, total_frames, [
        {"f0": 1,   "f1": 1350, "p0": (29.4, -21.4, sch_z), "p1": (29.4, -21.4, sch_z), "mode": "talk_casual", "yaw_override": math.pi * 0.5},
    ], phase_frames=4, cadence_mult=0.96, head_keys=[(1, 0.02, 0.0), (650, -0.03, 0.10), (940, 0.08, -0.06), (1350, 0.04, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sch_z
    shots = [
        {"name": "s01_school_establish", "start": 1,    "end": 115,  "lens": 24.0, "loc_start": [20.5, -9.8, z + 7.2],  "loc_end": [25.0, -14.2, z + 2.8], "tgt_start": [28.0, -26.5, z + 3.2], "tgt_end": [27.0, -21.4, z + 1.5]},
        {"name": "s02_circle_arrival",   "start": 116,  "end": 225,  "lens": 28.0, "loc_start": [26.8, -14.5, z + 1.9], "loc_end": [27.8, -15.6, z + 1.7], "tgt_start": [26.8, -21.4, z + 1.3], "tgt_end": [27.6, -21.4, z + 1.3]},
        {"name": "s03_director_smug_cu", "start": 226,  "end": 340,  "lens": 46.0, "loc_start": [27.0, -19.8, z + 1.48],"loc_end": [27.2, -20.0, z + 1.48],"tgt_start": [29.4, -21.4, z + 1.46], "tgt_end": [29.4, -21.4, z + 1.46]},
        {"name": "s04_hero_shock_cu",    "start": 341,  "end": 455,  "lens": 46.0, "loc_start": [28.9, -20.0, z + 1.48],"loc_end": [28.7, -20.2, z + 1.48],"tgt_start": [26.8, -21.4, z + 1.46], "tgt_end": [26.8, -21.4, z + 1.46]},
        {"name": "s05_maya_shock_cu",    "start": 456,  "end": 565,  "lens": 46.0, "loc_start": [27.8, -18.8, z + 1.48],"loc_end": [27.6, -19.0, z + 1.48],"tgt_start": [25.6, -20.2, z + 1.46], "tgt_end": [25.6, -20.2, z + 1.46]},
        {"name": "s06_standoff_wide",    "start": 566,  "end": 690,  "lens": 26.0, "loc_start": [27.6, -14.2, z + 2.0], "loc_end": [28.4, -15.0, z + 1.85],"tgt_start": [27.6, -21.4, z + 1.45], "tgt_end": [27.6, -21.4, z + 1.45]},
        {"name": "s07_hero_smug_cu",     "start": 691,  "end": 800,  "lens": 46.0, "loc_start": [28.9, -20.1, z + 1.48],"loc_end": [28.7, -20.3, z + 1.48],"tgt_start": [26.8, -21.4, z + 1.46], "tgt_end": [26.8, -21.4, z + 1.46]},
        {"name": "s08_dir_relieved_cu",  "start": 801,  "end": 910,  "lens": 46.0, "loc_start": [27.1, -19.9, z + 1.48],"loc_end": [27.3, -20.1, z + 1.48],"tgt_start": [29.4, -21.4, z + 1.46], "tgt_end": [29.4, -21.4, z + 1.46]},
        {"name": "s09_hero_joy_cu",      "start": 911,  "end": 1020, "lens": 46.0, "loc_start": [28.8, -19.9, z + 1.48],"loc_end": [28.6, -20.1, z + 1.48],"tgt_start": [26.8, -21.4, z + 1.46], "tgt_end": [26.8, -21.4, z + 1.46]},
        {"name": "s10_maya_leo_laugh",   "start": 1021, "end": 1135, "lens": 34.0, "loc_start": [28.4, -19.2, z + 1.50],"loc_end": [28.0, -19.6, z + 1.50],"tgt_start": [25.7, -21.4, z + 1.38], "tgt_end": [25.7, -21.4, z + 1.40]},
        {"name": "s11_group_celebrate",  "start": 1136, "end": 1240, "lens": 26.0, "loc_start": [27.6, -15.0, z + 1.85],"loc_end": [28.0, -14.4, z + 2.10],"tgt_start": [27.5, -21.4, z + 1.45], "tgt_end": [27.5, -21.4, z + 1.55]},
        {"name": "s12_courtyard_crane",  "start": 1241, "end": 1350, "lens": 22.0, "loc_start": [25.0, -13.0, z + 3.2], "loc_end": [17.5, -7.5, z + 9.2],  "tgt_start": [28.0, -23.0, z + 2.4],  "tgt_end": [29.0, -27.5, z + 4.8]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]] + leo["meshes"] + [leo["arm"]] + director["meshes"] + [director["arm"]]
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, 0.8, 0.25)))
    return {"set": "live_city_school_courtyard", "tiles": nbhd["active_tiles"], "sky": nbhd["skyline_tiles"], "sch_z": round(sch_z, 3), "ld": ld, "nudges": nudges}, shots, [(0, 45), (2, 280), (5, 620), (11, 1300)]



# ==============================================================================
# EP03 HELPERS: INTERIOR ROOM WALL PROBE, ALLEY SCANNER & EAST/WEST SIDEWALK SCANNER
# ==============================================================================

def probe_interior_room_bounds(sc, dyn_objs: list, center_xyz: tuple, pad: float = 0.42) -> tuple[Vector, Vector]:
    """Raycasts horizontally & upward from room center so every interior camera stays strictly inside walls & ceiling."""
    saved = core.hide_objs(dyn_objs)
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        c = Vector(center_xyz)
        def cast_dist(d_vec, fallback):
            hit, loc, *_ = sc.ray_cast(deps, c, d_vec.normalized(), distance=8.0)
            return (loc - c).length if hit else fallback
        dx_neg = cast_dist(Vector((-1, 0, 0)), 2.2)
        dx_pos = cast_dist(Vector(( 1, 0, 0)), 2.2)
        dy_neg = cast_dist(Vector((0, -1, 0)), 2.0)
        dy_pos = cast_dist(Vector((0,  1, 0)), 2.0)
        dz_pos = cast_dist(Vector((0,  0, 1)), 2.2)
        mn = Vector((c.x - max(0.6, dx_neg - pad), c.y - max(0.6, dy_neg - pad), c.z - 0.55))
        mx = Vector((c.x + max(0.6, dx_pos - pad), c.y + max(0.6, dy_pos - pad), c.z + max(0.35, dz_pos - pad)))
        return mn, mx
    finally:
        core.restore_objs(saved)


def scan_clear_lane_x(sc, dyn_objs: list, x_min: float, x_max: float, y0: float, y1: float, z_min: float, z_max: float, prefer_x: float) -> tuple[float, float]:
    """Scans a vertical Y corridor across [x_min..x_max] for the cleanest obstacle-free walking lane."""
    saved = core.hide_objs(dyn_objs)
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        best_score, best_x, best_z = -1e9, prefer_x, z_min + 0.08
        steps = 20
        for xi in range(steps + 1):
            x = x_min + (x_max - x_min) * (xi / float(steps))
            zs, obs = [], 0
            for yi in range(36):
                y = y0 + (y1 - y0) * (yi / 35.0)
                ok, gz, _ = core.raycast_static_z(sc, x, y, z_top=1.60)
                if not ok or gz < z_min or gz > z_max:
                    obs += 5
                    continue
                zs.append(gz)
                for hz in (0.35, 0.90, 1.40):
                    for dx, dy in ((0.50, 0), (-0.50, 0), (0, 0.50), (0, -0.50)):
                        h, *_ = sc.ray_cast(deps, Vector((x, y, gz + hz)), Vector((dx, dy, 0)).normalized(), distance=0.52)
                        if h:
                            obs += 2
            if len(zs) < 22:
                continue
            med_z = sorted(zs)[len(zs) // 2]
            score = 25.0 - obs * 7.0 - abs(x - prefer_x) * 1.4
            if score > best_score:
                best_score, best_x, best_z = score, round(x, 3), round(med_z, 4)
        return best_x, best_z
    finally:
        core.restore_objs(saved)


def spawn_ep03_cast(sc, assets_dir: Path, repo_dir: Path, roles: list[str]) -> dict:
    """Brand-new cast for EP03 ('The Missing Exam Key') using verified full-leg outfits & hair_and_props_v2.glb."""
    cast = {}
    if "Hero" in roles:
        cast["Hero"] = core.load_assembled_character(sc, assets_dir, repo_dir, "Hero", "hero", "male")
    if "Zoe" in roles:
        cast["Zoe"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Zoe", "f_08_mint_athleisure_v6_humanrig.glb", "female",
            hair_style="hair_bob", hair_tint_rgb=(0.48, 0.22, 0.14), glasses_type="glasses_aviator",
        )
    if "Sam" in roles:
        cast["Sam"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Sam", "m_03_bomber_chinos_v6_humanrig.glb", "male",
            hair_style="hair_swept_bangs", hair_tint_rgb=(0.86, 0.68, 0.30),
        )
    if "Coach" in roles:
        cast["Coach"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Coach", "m_07_athletic_track_v6_humanrig.glb", "male",
            hair_style="hair_curly_afro", hair_tint_rgb=(0.14, 0.14, 0.18), glasses_type="glasses_sunglasses",
        )
    return cast


# ==============================================================================
# EP03 SET 1: WALL-CLAMPED BEDROOM DISCOVERY (hero_apartment_p2_closeup.glb)
# ==============================================================================

def build_set_ep03_bedroom_discovery(assets_dir: Path, repo_dir: Path, total_frames: int):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    setup_bright_sky_and_sun(sc, sun_rot=(50, 20, 32), sun_energy=2.55)
    bpy.ops.import_scene.gltf(filepath=str(assets_dir / "hero_apartment_p2_closeup.glb"))
    bpy.context.view_layer.update()

    ad = bpy.data.lights.new("EP03_BedFill", type="AREA")
    ad.energy = 120.0
    ad.size = 3.2
    ad.color = (1.0, 0.96, 0.90)
    ao = bpy.data.objects.new("EP03_BedFill", ad)
    ao.location = Vector((-16.0, -21.6, 5.7))
    sc.collection.objects.link(ao)

    floor_z = probe_floor_z(sc, [], -16.2, -21.6, z_top=4.8, default_z=3.68)
    room_mn, room_mx = probe_interior_room_bounds(sc, [], (-16.0, -21.8, floor_z + 1.42), pad=0.45)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep03_cast(sc, assets_dir, repo_dir, ["Hero", "Zoe"])
    hero, zoe = cast["Hero"], cast["Zoe"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "wide_panic"), (230, "shock"), (450, "sad_quiet"), (680, "skeptical"), (890, "smug"), (1030, "shock"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(zoe["meshes"], face_glb, "female", [
        (1, "skeptical"), (520, "smug"), (770, "sparkle_joy"), (980, "laugh"),
    ], role_tag="Zoe")

    # Hero & Zoe stay centered in the open bedroom rug so every close-up faces colorful walls/posters/window!
    h0, h1, h2 = (-16.9, -21.0, floor_z), (-15.7, -21.1, floor_z), (-16.2, -21.9, floor_z)
    z0, z1 = (-14.7, -22.8, floor_z), (-15.3, -22.0, floor_z)

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,   "f1": 150,  "p0": h0, "p1": h0, "mode": "react_shock",  "yaw_override": -math.pi * 0.45},
        {"f0": 151, "f1": 174,  "p0": h0, "p1": h1, "mode": "walk"},
        {"f0": 175, "f1": 460,  "p0": h1, "p1": h1, "mode": "idle_relaxed", "yaw_override": -math.pi * 0.30},
        {"f0": 461, "f1": 482,  "p0": h1, "p1": h2, "mode": "walk"},
        {"f0": 483, "f1": 1030, "p0": h2, "p1": h2, "mode": "talk_casual",  "yaw_override": -math.pi * 0.58},
        {"f0": 1031,"f1": 1060, "p0": h2, "p1": (-14.8, -22.7, floor_z), "mode": "walk"},
        {"f0": 1061,"f1": 1170, "p0": (-14.8, -22.7, floor_z), "p1": (-14.8, -22.7, floor_z), "mode": "idle_relaxed", "yaw_override": -2.2},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.04, 0.0), (240, 0.10, -0.18), (540, 0.04, 0.12), (890, 0.06, -0.08), (1170, 0.02, 0.0)])

    core.animate_character_natural_18fps(sc, zoe, ual, total_frames, [
        {"f0": 1,   "f1": 430,  "p0": z0, "p1": z0, "mode": "idle_relaxed",   "yaw_override": 0.90},
        {"f0": 431, "f1": 452,  "p0": z0, "p1": z1, "mode": "walk"},
        {"f0": 453, "f1": 1065, "p0": z1, "p1": z1, "mode": "talk_casual",    "yaw_override": 1.35},
        {"f0": 1066,"f1": 1088, "p0": z1, "p1": z0, "mode": "walk"},
        {"f0": 1089,"f1": 1170, "p0": z0, "p1": z0, "mode": "idle_relaxed",   "yaw_override": -2.2},
    ], phase_frames=8, cadence_mult=0.95, head_keys=[(1, 0.02, 0.0), (500, 0.08, 0.12), (820, 0.06, -0.10), (1170, 0.02, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = floor_z
    # All 11 shots strictly inside the room looking inward toward bed, posters, desk & window!
    shots = [
        {"name": "b01_bed_wide",       "start": 1,    "end": 105,  "lens": 26.0, "loc_start": [-14.7, -23.0, z + 1.52], "loc_end": [-15.0, -22.7, z + 1.48], "tgt_start": [-17.1, -20.8, z + 1.15], "tgt_end": [-16.9, -21.0, z + 1.25]},
        {"name": "b02_hero_panic_cu",  "start": 106,  "end": 195,  "lens": 40.0, "loc_start": [-15.4, -22.2, z + 1.46], "loc_end": [-15.2, -22.0, z + 1.46], "tgt_start": [-16.8, -21.0, z + 1.44], "tgt_end": [-16.0, -21.1, z + 1.44]},
        {"name": "b03_desk_check",     "start": 196,  "end": 300,  "lens": 36.0, "loc_start": [-16.8, -22.7, z + 1.45], "loc_end": [-16.5, -22.5, z + 1.45], "tgt_start": [-15.7, -21.1, z + 1.38], "tgt_end": [-15.7, -21.1, z + 1.42]},
        {"name": "b04_hero_shock_cu",  "start": 301,  "end": 410,  "lens": 42.0, "loc_start": [-14.8, -22.3, z + 1.48], "loc_end": [-15.0, -22.1, z + 1.48], "tgt_start": [-15.7, -21.1, z + 1.46], "tgt_end": [-15.7, -21.1, z + 1.46]},
        {"name": "b05_zoe_arrival",    "start": 411,  "end": 520,  "lens": 32.0, "loc_start": [-17.0, -21.0, z + 1.44], "loc_end": [-16.8, -21.2, z + 1.44], "tgt_start": [-15.0, -22.4, z + 1.36], "tgt_end": [-15.3, -22.0, z + 1.38]},
        {"name": "b06_duo_clue_2shot", "start": 521,  "end": 640,  "lens": 28.0, "loc_start": [-17.0, -22.9, z + 1.46], "loc_end": [-16.7, -22.7, z + 1.46], "tgt_start": [-15.7, -21.9, z + 1.34], "tgt_end": [-15.7, -21.9, z + 1.36]},
        {"name": "b07_zoe_smug_cu",    "start": 641,  "end": 755,  "lens": 42.0, "loc_start": [-16.8, -21.4, z + 1.48], "loc_end": [-16.6, -21.5, z + 1.48], "tgt_start": [-15.3, -22.0, z + 1.46], "tgt_end": [-15.3, -22.0, z + 1.46]},
        {"name": "b08_hero_idea_cu",   "start": 756,  "end": 870,  "lens": 42.0, "loc_start": [-15.0, -22.8, z + 1.48], "loc_end": [-15.2, -22.6, z + 1.48], "tgt_start": [-16.2, -21.9, z + 1.46], "tgt_end": [-16.2, -21.9, z + 1.46]},
        {"name": "b09_zoe_joy_cu",     "start": 871,  "end": 980,  "lens": 42.0, "loc_start": [-16.8, -21.5, z + 1.48], "loc_end": [-16.6, -21.6, z + 1.48], "tgt_start": [-15.3, -22.0, z + 1.46], "tgt_end": [-15.3, -22.0, z + 1.46]},
        {"name": "b10_duo_exit_med",   "start": 981,  "end": 1075, "lens": 30.0, "loc_start": [-17.1, -21.1, z + 1.45], "loc_end": [-16.8, -21.3, z + 1.45], "tgt_start": [-15.8, -22.0, z + 1.32], "tgt_end": [-14.8, -22.7, z + 1.34]},
        {"name": "b11_room_outro",     "start": 1076, "end": 1170, "lens": 26.0, "loc_start": [-14.8, -23.0, z + 1.52], "loc_end": [-14.7, -23.0, z + 1.56], "tgt_start": [-16.8, -21.0, z + 1.20], "tgt_end": [-17.2, -20.8, z + 1.22]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + zoe["meshes"] + [zoe["arm"]]
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, 0.0, 0.0)), clamp_bounds=(room_mn, room_mx))
    return {"set": "ep03_bedroom_clamped", "floor_z": round(floor_z, 3), "room_mn": [round(v,2) for v in room_mn], "room_mx": [round(v,2) for v in room_mx], "ld": ld, "nudges": nudges}, shots, [(0, 45), (3, 350), (6, 700), (8, 920)]


# ==============================================================================
# EP03 SET 2: DIRECT LIVE-CITY BRICK ALLEY SNEAK & APARTMENT STREET PURSUIT
# ==============================================================================

def build_set_ep03_alley_and_street(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(-18.0, -26.0),
        active_radius=85.0,
        skyline_radius=190.0,
        keep_cars_count=2,
    )
    sc = bpy.context.scene
    cars = nbhd["cars"]
    road_z = probe_floor_z(sc, cars, -3.0, -26.0, z_top=2.0, default_z=0.06)
    sw_z = probe_floor_z(sc, cars, -9.8, -27.2, z_top=2.0, default_z=0.18)
    alley_x, alley_z = scan_clear_lane_x(sc, cars, -26.2, -23.8, -32.0, -21.0, 0.0, 0.45, prefer_x=-25.0)

    car_cfgs = [
        (-3.2, math.pi, [(1, 14.0), (440, -68.0), (441, 20.0), (920, -68.0), (921, 18.0), (total_frames, -58.0)]),
        ( 3.2, 0.0,     [(1, -66.0), (520, 22.0), (521, -66.0), (1050, 22.0), (1051, -62.0), (total_frames, 14.0)]),
    ]
    for car, (lx, rz, keys) in zip(cars, car_cfgs):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep03_cast(sc, assets_dir, repo_dir, ["Hero", "Zoe", "Sam"])
    hero, zoe, sam = cast["Hero"], cast["Zoe"], cast["Sam"]

    core.bind_locked_face_engine(sam["meshes"], face_glb, "male", [
        (1, "smug"), (240, "skeptical"), (380, "wide_panic"), (660, "smug"), (940, "shock"),
    ], role_tag="Sam")
    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "neutral"), (560, "shock"), (760, "skeptical"), (960, "smug"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(zoe["meshes"], face_glb, "female", [
        (1, "skeptical"), (580, "wide_panic"), (820, "smug"), (1020, "sparkle_joy"),
    ], role_tag="Zoe")

    # Sam sneaks north down the brick alley (f1..f440), then during the street cut appears emerging onto the front sidewalk (f460..f1260)!
    core.animate_character_natural_18fps(sc, sam, ual, total_frames, [
        {"f0": 1,    "f1": 160,  "p0": (alley_x, -31.0, alley_z), "p1": (alley_x, -21.5, alley_z), "mode": "walk"},  # 9.5m in 8.9s = 1.07 m/s!
        {"f0": 161,  "f1": 370,  "p0": (alley_x, -21.5, alley_z), "p1": (alley_x, -21.5, alley_z), "mode": "talk_casual", "yaw_override": math.pi * 0.92},
        {"f0": 371,  "f1": 445,  "p0": (alley_x, -21.5, alley_z), "p1": (alley_x, -16.5, alley_z), "mode": "walk"},
        {"f0": 446,  "f1": 448,  "p0": (-9.5, -23.0, sw_z),       "p1": (-9.5, -23.0, sw_z),       "mode": "idle_relaxed", "yaw_override": math.pi * 0.85},
        {"f0": 449,  "f1": 890,  "p0": (-9.5, -23.0, sw_z),       "p1": (-9.5, -23.0, sw_z),       "mode": "talk_casual",  "yaw_override": math.pi * 0.88},
        {"f0": 891,  "f1": 1085, "p0": (-9.5, -23.0, sw_z),       "p1": (-9.5, -10.0, sw_z),       "mode": "walk"},  # 13m in 10.8s = 1.20 m/s!
        {"f0": 1086, "f1": 1260, "p0": (-9.5, -10.0, sw_z),       "p1": (-9.5, -10.0, sw_z),       "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=13, cadence_mult=1.06, head_keys=[(1, 0.02, 0.0), (250, 0.06, 0.25), (380, 0.14, -0.20), (700, 0.06, 0.18), (920, 0.02, 0.0), (1260, 0.02, 0.0)])

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 465,  "p0": (-10.2, -27.2, sw_z), "p1": (-10.2, -27.2, sw_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
        {"f0": 466,  "f1": 502,  "p0": (-10.2, -27.2, sw_z), "p1": (-9.5,  -25.4, sw_z), "mode": "walk"},
        {"f0": 503,  "f1": 940,  "p0": (-9.5,  -25.4, sw_z), "p1": (-9.5,  -25.4, sw_z), "mode": "react_shock",  "yaw_override": -0.20},
        {"f0": 941,  "f1": 1140, "p0": (-9.5,  -25.4, sw_z), "p1": (-9.5,  -12.8, sw_z), "mode": "walk"},  # 12.6m in 11.1s = 1.14 m/s!
        {"f0": 1141, "f1": 1260, "p0": (-9.5,  -12.8, sw_z), "p1": (-9.5,  -12.8, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (570, 0.12, -0.18), (945, 0.02, 0.0), (1260, 0.02, 0.0)])

    core.animate_character_natural_18fps(sc, zoe, ual, total_frames, [
        {"f0": 1,    "f1": 480,  "p0": (-10.2, -28.4, sw_z), "p1": (-10.2, -28.4, sw_z), "mode": "idle_relaxed",   "yaw_override": -math.pi * 0.5},
        {"f0": 481,  "f1": 522,  "p0": (-10.2, -28.4, sw_z), "p1": (-10.1, -26.3, sw_z), "mode": "walk"},
        {"f0": 523,  "f1": 958,  "p0": (-10.1, -26.3, sw_z), "p1": (-10.1, -26.3, sw_z), "mode": "listen_engaged", "yaw_override": -0.15},
        {"f0": 959,  "f1": 1165, "p0": (-10.1, -26.3, sw_z), "p1": (-10.1, -14.0, sw_z), "mode": "walk"},  # 12.3m in 11.4s = 1.07 m/s!
        {"f0": 1166, "f1": 1260, "p0": (-10.1, -14.0, sw_z), "p1": (-10.1, -14.0, sw_z), "mode": "idle_relaxed",   "yaw_override": 0.0},
    ], phase_frames=7, cadence_mult=0.94, head_keys=[(1, 0.02, 0.0), (600, 0.10, -0.14), (960, 0.02, 0.0), (1260, 0.02, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    za, zs = alley_z, sw_z
    shots = [
        {"name": "al01_alley_establish", "start": 1,    "end": 135,  "lens": 24.0, "loc_start": [alley_x, -34.5, za + 2.2], "loc_end": [alley_x, -31.0, za + 1.8], "tgt_start": [alley_x, -22.0, za + 2.0], "tgt_end": [alley_x, -23.0, za + 1.4]},
        {"name": "al02_sam_alley_med",   "start": 136,  "end": 255,  "lens": 36.0, "loc_start": [alley_x + 0.4, -26.0, za + 1.48],"loc_end": [alley_x + 0.2, -24.8, za + 1.48],"tgt_start": [alley_x, -21.5, za + 1.40], "tgt_end": [alley_x, -21.5, za + 1.44]},
        {"name": "al03_sam_smug_cu",     "start": 256,  "end": 365,  "lens": 46.0, "loc_start": [alley_x - 0.3, -23.6, za + 1.48],"loc_end": [alley_x - 0.1, -23.4, za + 1.48],"tgt_start": [alley_x, -21.5, za + 1.46], "tgt_end": [alley_x, -21.5, za + 1.46]},
        {"name": "al04_sam_alley_bolt",  "start": 366,  "end": 450,  "lens": 28.0, "loc_start": [alley_x, -25.5, za + 1.55], "loc_end": [alley_x, -23.5, za + 1.65], "tgt_start": [alley_x, -21.0, za + 1.35], "tgt_end": [alley_x, -16.5, za + 1.35]},
        {"name": "al05_apt_front_wide",  "start": 451,  "end": 565,  "lens": 24.0, "loc_start": [3.5, -18.5, zs + 4.8],   "loc_end": [-1.0, -22.0, zs + 2.5],  "tgt_start": [-12.0, -26.5, zs + 2.4],"tgt_end": [-9.8, -25.8, zs + 1.5]},
        {"name": "al06_hero_spot_cu",    "start": 566,  "end": 680,  "lens": 46.0, "loc_start": [-7.5, -23.8, zs + 1.48], "loc_end": [-7.7, -24.0, zs + 1.48], "tgt_start": [-9.5, -25.4, zs + 1.46], "tgt_end": [-9.5, -25.4, zs + 1.46]},
        {"name": "al07_sam_taunt_cu",    "start": 681,  "end": 790,  "lens": 46.0, "loc_start": [-7.5, -24.8, zs + 1.48], "loc_end": [-7.7, -24.6, zs + 1.48], "tgt_start": [-9.5, -23.0, zs + 1.46], "tgt_end": [-9.5, -23.0, zs + 1.46]},
        {"name": "al08_zoe_ready_cu",    "start": 791,  "end": 900,  "lens": 46.0, "loc_start": [-7.9, -24.6, zs + 1.48], "loc_end": [-8.1, -24.8, zs + 1.48], "tgt_start": [-10.1, -26.3, zs + 1.46],"tgt_end": [-10.1, -26.3, zs + 1.46]},
        {"name": "al09_sidewalk_chase",  "start": 901,  "end": 1085, "lens": 28.0, "loc_start": [-4.8, -20.0, zs + 1.52], "loc_end": [-4.8, -8.5, zs + 1.52],  "tgt_start": [-9.6, -24.0, zs + 1.28], "tgt_end": [-9.6, -12.2, zs + 1.28]},
        {"name": "al10_street_crane",    "start": 1086, "end": 1260, "lens": 22.0, "loc_start": [-2.0, -16.0, zs + 3.0],  "loc_end": [3.5, -10.5, zs + 7.4],   "tgt_start": [-10.5, -18.0, zs + 2.6],"tgt_end": [-14.0, -24.0, zs + 4.0]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + zoe["meshes"] + [zoe["arm"]] + sam["meshes"] + [sam["arm"]] + cars
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.6, 0.0, 0.25)))
    return {"set": "ep03_live_alley_street", "alley_x": alley_x, "alley_z": round(alley_z, 3), "sw_z": round(sw_z, 3), "ld": ld, "nudges": nudges}, shots, [(0, 60), (2, 310), (4, 510), (8, 990)]


# ==============================================================================
# EP03 SET 3: DIRECT LIVE-CITY EAST SIDEWALK DOWNTOWN CHASE & TRAFFIC SURGE
# ==============================================================================

def build_set_ep03_downtown_crosswalk(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(2.0, 20.0),
        active_radius=85.0,
        skyline_radius=190.0,
        keep_cars_count=4,
    )
    sc = bpy.context.scene
    live_cars = nbhd["cars"]
    road_z = probe_floor_z(sc, live_cars, 3.0, 14.0, z_top=1.50, default_z=0.06)
    # Scan EAST sidewalk (X in [8.1..10.6]) for a completely fresh Main Ave angle!
    sw_x, sw_z = scan_clear_lane_x(sc, live_cars, 8.1, 10.6, 4.0, 34.0, road_z + 0.06, 0.35, prefer_x=9.3)

    car_cfgs = [
        ( 3.2, 0.0,     [(1, -32.0), (450, 102.0), (451, -38.0), (1020, 108.0), (1021, -34.0), (total_frames, 106.0)]),
        (-3.2, math.pi, [(1, 92.0),  (480, -45.0), (481, 98.0),  (1080, -45.0), (1081, 100.0), (total_frames, -30.0)]),
        ( 1.3, 0.0,     [(1, -58.0), (620, 108.0), (621, -52.0), (total_frames, 114.0)]),
        (-1.3, math.pi, [(1, 118.0), (660, -42.0), (661, 115.0), (total_frames, 8.0)]),
    ]
    for car, (lx, rz, keys) in zip(live_cars, car_cfgs):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep03_cast(sc, assets_dir, repo_dir, ["Hero", "Zoe", "Sam"])
    hero, zoe, sam = cast["Hero"], cast["Zoe"], cast["Sam"]

    core.bind_locked_face_engine(sam["meshes"], face_glb, "male", [
        (1, "smug"), (420, "laugh"), (740, "shock"), (1080, "wide_panic"),
    ], role_tag="Sam")
    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "skeptical"), (480, "shock"), (820, "wide_panic"), (1140, "smug"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(zoe["meshes"], face_glb, "female", [
        (1, "neutral"), (500, "skeptical"), (860, "shock"), (1160, "sparkle_joy"),
    ], role_tag="Zoe")

    # Sam stays 3.2m ahead of Hero & Zoe along East Sidewalk — 100% desynchronized strides!
    core.animate_character_natural_18fps(sc, sam, ual, total_frames, [
        {"f0": 1,    "f1": 245,  "p0": (sw_x, 7.6, sw_z),  "p1": (sw_x, 22.8, sw_z), "mode": "walk"},  # 15.2m in 13.6s = 1.12 m/s!
        {"f0": 246,  "f1": 1090, "p0": (sw_x, 22.8, sw_z), "p1": (sw_x, 22.8, sw_z), "mode": "talk_casual",  "yaw_override": 2.75},
        {"f0": 1091, "f1": 1245, "p0": (sw_x, 22.8, sw_z), "p1": (sw_x, 34.4, sw_z), "mode": "walk"},  # 11.6m in 8.5s = 1.36 m/s!
        {"f0": 1246, "f1": 1620, "p0": (sw_x, 34.4, sw_z), "p1": (sw_x, 34.4, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=13, cadence_mult=1.07, head_keys=[(1, 0.02, 0.0), (420, 0.08, 0.20), (740, 0.14, -0.25), (1095, 0.02, 0.0), (1620, 0.02, 0.0)])

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 265,  "p0": (sw_x - 0.3, 4.4, sw_z),  "p1": (sw_x - 0.3, 19.6, sw_z), "mode": "walk"},
        {"f0": 266,  "f1": 1120, "p0": (sw_x - 0.3, 19.6, sw_z), "p1": (sw_x - 0.3, 19.6, sw_z), "mode": "react_shock",  "yaw_override": 0.25},
        {"f0": 1121, "f1": 1285, "p0": (sw_x - 0.3, 19.6, sw_z), "p1": (sw_x - 0.3, 32.0, sw_z), "mode": "walk"},
        {"f0": 1286, "f1": 1620, "p0": (sw_x - 0.3, 32.0, sw_z), "p1": (sw_x - 0.3, 32.0, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (500, 0.12, 0.20), (840, 0.14, -0.20), (1125, 0.02, 0.0), (1620, 0.02, 0.0)])

    zx_sw = sw_x + 0.65
    core.animate_character_natural_18fps(sc, zoe, ual, total_frames, [
        {"f0": 1,    "f1": 280,  "p0": (zx_sw, 3.2, sw_z),  "p1": (zx_sw, 18.6, sw_z), "mode": "walk"},
        {"f0": 281,  "f1": 1135, "p0": (zx_sw, 18.6, sw_z), "p1": (zx_sw, 18.6, sw_z), "mode": "listen_engaged", "yaw_override": 0.20},
        {"f0": 1136, "f1": 1305, "p0": (zx_sw, 18.6, sw_z), "p1": (zx_sw, 31.0, sw_z), "mode": "walk"},
        {"f0": 1306, "f1": 1620, "p0": (zx_sw, 31.0, sw_z), "p1": (zx_sw, 31.0, sw_z), "mode": "idle_relaxed",   "yaw_override": 0.0},
    ], phase_frames=7, cadence_mult=0.94, head_keys=[(1, 0.02, 0.0), (520, 0.10, 0.18), (1140, 0.02, 0.0), (1620, 0.02, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sw_z
    cx = sw_x - 4.4  # Open asphalt avenue side looking cleanly toward East Sidewalk & opposite billboards!
    shots = [
        {"name": "e01_ave_crane",      "start": 1,    "end": 120,  "lens": 24.0, "loc_start": [1.8, -9.5, z + 10.0],    "loc_end": [3.0, -0.5, z + 3.6],    "tgt_start": [3.0, 18.0, z + 2.4],  "tgt_end": [sw_x, 10.0, z + 1.3]},
        {"name": "e02_east_chase",     "start": 121,  "end": 275,  "lens": 30.0, "loc_start": [cx, 15.5, z + 1.48],     "loc_end": [cx, 24.2, z + 1.44],    "tgt_start": [sw_x, 12.2, z + 1.24],"tgt_end": [sw_x, 20.6, z + 1.24]},
        {"name": "e03_standoff_wide",  "start": 276,  "end": 410,  "lens": 28.0, "loc_start": [cx - 0.5, 22.8, z + 1.55],"loc_end": [cx - 0.2, 21.8, z + 1.55],"tgt_start": [sw_x, 20.5, z + 1.28],"tgt_end": [sw_x, 20.5, z + 1.30]},
        {"name": "e04_sam_laugh_cu",   "start": 411,  "end": 535,  "lens": 48.0, "loc_start": [sw_x - 2.1, 21.0, z + 1.48],"loc_end": [sw_x - 1.9, 21.2, z + 1.48],"tgt_start": [sw_x, 22.8, z + 1.46],"tgt_end": [sw_x, 22.8, z + 1.46]},
        {"name": "e05_traffic_surge",  "start": 536,  "end": 680,  "lens": 24.0, "loc_start": [sw_x - 2.5, 16.0, z + 1.65],"loc_end": [sw_x - 3.2, 17.5, z + 2.00],"tgt_start": [1.5, 27.0, z + 1.4], "tgt_end": [-1.5, 38.0, z + 2.4]},
        {"name": "e06_hero_shock_cu",  "start": 681,  "end": 815,  "lens": 48.0, "loc_start": [sw_x - 2.3, 21.3, z + 1.48],"loc_end": [sw_x - 2.1, 21.1, z + 1.48],"tgt_start": [sw_x - 0.3, 19.6, z + 1.46],"tgt_end": [sw_x - 0.3, 19.6, z + 1.46]},
        {"name": "e07_zoe_cu",         "start": 816,  "end": 950,  "lens": 48.0, "loc_start": [zx_sw - 2.3, 20.3, z + 1.48],"loc_end": [zx_sw - 2.1, 20.1, z + 1.48],"tgt_start": [zx_sw, 18.6, z + 1.46],"tgt_end": [zx_sw, 18.6, z + 1.46]},
        {"name": "e08_sidewalk_orbit", "start": 951,  "end": 1095, "lens": 30.0, "loc_start": [cx, 23.5, z + 1.55],     "loc_end": [cx, 16.5, z + 1.55],    "tgt_start": [sw_x, 20.8, z + 1.32],"tgt_end": [sw_x, 20.8, z + 1.34]},
        {"name": "e09_sam_breaks_free","start": 1096, "end": 1300, "lens": 28.0, "loc_start": [cx, 25.0, z + 1.38],     "loc_end": [cx, 37.5, z + 1.42],    "tgt_start": [sw_x, 21.5, z + 1.24],"tgt_end": [sw_x, 33.2, z + 1.24]},
        {"name": "e10_sprint_corner",  "start": 1301, "end": 1465, "lens": 32.0, "loc_start": [cx + 0.2, 36.8, z + 1.48],"loc_end": [cx - 0.3, 36.2, z + 1.55],"tgt_start": [sw_x, 32.5, z + 1.32],"tgt_end": [sw_x, 32.5, z + 1.36]},
        {"name": "e11_skyline_vista",  "start": 1466, "end": 1620, "lens": 22.0, "loc_start": [2.2, 24.0, z + 3.6],     "loc_end": [1.0, 15.0, z + 9.4],    "tgt_start": [sw_x - 3.0, 38.0, z + 3.2],"tgt_end": [0.0, 52.0, z + 6.8]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + zoe["meshes"] + [zoe["arm"]] + sam["meshes"] + [sam["arm"]] + live_cars
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((-0.8, 0.0, 0.25)))
    return {"set": "ep03_live_east_mainave", "sw_x": sw_x, "sw_z": sw_z, "cars": nbhd["car_log"], "ld": ld, "nudges": nudges}, shots, [(0, 45), (1, 190), (3, 470), (8, 1200)]


# ==============================================================================
# EP03 SET 4: DIRECT LIVE-CITY SCHOOL COURTS & COURTYARD SHOWDOWN WITH COACH MARCUS
# ==============================================================================

def build_set_ep03_school_courts(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(25.0, -23.0),
        active_radius=85.0,
        skyline_radius=190.0,
        keep_cars_count=0,
    )
    sc = bpy.context.scene
    sch_z = probe_floor_z(sc, [], 27.5, -21.8, z_top=2.5, default_z=0.204)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep03_cast(sc, assets_dir, repo_dir, ["Hero", "Zoe", "Sam", "Coach"])
    hero, zoe, sam, coach = cast["Hero"], cast["Zoe"], cast["Sam"], cast["Coach"]

    core.bind_locked_face_engine(sam["meshes"], face_glb, "male", [
        (1, "wide_panic"), (310, "cringe"), (640, "sad_quiet"), (920, "relieved"), (1100, "laugh"),
    ], role_tag="Sam")
    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "skeptical"), (340, "shock"), (620, "smug"), (900, "sparkle_joy"), (1090, "laugh"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(zoe["meshes"], face_glb, "female", [
        (1, "smug"), (420, "skeptical"), (890, "sparkle_joy"), (1090, "laugh"),
    ], role_tag="Zoe")
    core.bind_locked_face_engine(coach["meshes"], face_glb, "male", [
        (1, "smug"), (520, "skeptical"), (880, "relieved"), (1080, "laugh"),
    ], role_tag="Coach")

    # Sam runs in first from the basketball court edge straight into Coach Marcus on the red target circle!
    core.animate_character_natural_18fps(sc, sam, ual, total_frames, [
        {"f0": 1,   "f1": 100,  "p0": (20.2, -21.4, sch_z), "p1": (27.4, -21.4, sch_z), "mode": "walk"},  # 7.2m in 5.5s = 1.31 m/s!
        {"f0": 101, "f1": 900,  "p0": (27.4, -21.4, sch_z), "p1": (27.4, -21.4, sch_z), "mode": "react_shock",  "yaw_override": -math.pi * 0.5},
        {"f0": 901, "f1": 1350, "p0": (27.4, -21.4, sch_z), "p1": (27.4, -21.4, sch_z), "mode": "idle_relaxed", "yaw_override": math.pi * 0.35},
    ], phase_frames=13, cadence_mult=1.06, head_keys=[(1, 0.02, 0.0), (320, -0.04, 0.14), (920, 0.08, -0.10), (1350, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,   "f1": 138,  "p0": (17.2, -20.4, sch_z), "p1": (25.6, -20.6, sch_z), "mode": "walk"},
        {"f0": 139, "f1": 910,  "p0": (25.6, -20.6, sch_z), "p1": (25.6, -20.6, sch_z), "mode": "talk_casual",  "yaw_override": -1.35},
        {"f0": 911, "f1": 1350, "p0": (25.6, -20.6, sch_z), "p1": (25.6, -20.6, sch_z), "mode": "idle_relaxed", "yaw_override": -1.10},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (350, 0.08, -0.12), (910, 0.12, 0.10), (1350, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, zoe, ual, total_frames, [
        {"f0": 1,   "f1": 152,  "p0": (16.8, -22.5, sch_z), "p1": (25.4, -22.5, sch_z), "mode": "walk"},
        {"f0": 153, "f1": 1350, "p0": (25.4, -22.5, sch_z), "p1": (25.4, -22.5, sch_z), "mode": "listen_engaged", "yaw_override": -1.75},
    ], phase_frames=7, cadence_mult=0.94, head_keys=[(1, 0.02, 0.0), (430, 0.06, -0.10), (920, 0.12, 0.12), (1350, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, coach, ual, total_frames, [
        {"f0": 1,   "f1": 1350, "p0": (29.4, -21.4, sch_z), "p1": (29.4, -21.4, sch_z), "mode": "talk_casual", "yaw_override": math.pi * 0.5},
    ], phase_frames=4, cadence_mult=0.96, head_keys=[(1, 0.02, 0.0), (540, 0.04, 0.12), (900, 0.08, -0.06), (1350, 0.04, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sch_z
    shots = [
        {"name": "c01_courts_establish", "start": 1,    "end": 120,  "lens": 24.0, "loc_start": [16.5, -10.5, z + 6.8], "loc_end": [23.5, -14.2, z + 2.8], "tgt_start": [26.5, -24.5, z + 2.8], "tgt_end": [27.2, -21.4, z + 1.4]},
        {"name": "c02_target_arrival",   "start": 121,  "end": 235,  "lens": 28.0, "loc_start": [26.4, -14.5, z + 1.85],"loc_end": [27.6, -15.6, z + 1.70],"tgt_start": [26.4, -21.4, z + 1.32],"tgt_end": [27.4, -21.4, z + 1.32]},
        {"name": "c03_coach_block_cu",   "start": 236,  "end": 350,  "lens": 46.0, "loc_start": [27.1, -19.8, z + 1.48],"loc_end": [27.3, -20.0, z + 1.48],"tgt_start": [29.4, -21.4, z + 1.46],"tgt_end": [29.4, -21.4, z + 1.46]},
        {"name": "c04_sam_cringe_cu",    "start": 351,  "end": 465,  "lens": 46.0, "loc_start": [29.2, -20.0, z + 1.48],"loc_end": [29.0, -20.2, z + 1.48],"tgt_start": [27.4, -21.4, z + 1.46],"tgt_end": [27.4, -21.4, z + 1.46]},
        {"name": "c05_zoe_smug_cu",      "start": 466,  "end": 580,  "lens": 46.0, "loc_start": [27.5, -21.1, z + 1.48],"loc_end": [27.3, -21.3, z + 1.48],"tgt_start": [25.4, -22.5, z + 1.46],"tgt_end": [25.4, -22.5, z + 1.46]},
        {"name": "c06_quartet_wide",     "start": 581,  "end": 700,  "lens": 26.0, "loc_start": [27.5, -14.2, z + 2.00],"loc_end": [28.3, -15.0, z + 1.85],"tgt_start": [27.4, -21.4, z + 1.45],"tgt_end": [27.4, -21.4, z + 1.45]},
        {"name": "c07_hero_smug_cu",     "start": 701,  "end": 815,  "lens": 46.0, "loc_start": [27.7, -19.2, z + 1.48],"loc_end": [27.5, -19.4, z + 1.48],"tgt_start": [25.6, -20.6, z + 1.46],"tgt_end": [25.6, -20.6, z + 1.46]},
        {"name": "c08_coach_relieved",   "start": 816,  "end": 925,  "lens": 46.0, "loc_start": [27.2, -19.9, z + 1.48],"loc_end": [27.4, -20.1, z + 1.48],"tgt_start": [29.4, -21.4, z + 1.46],"tgt_end": [29.4, -21.4, z + 1.46]},
        {"name": "c09_hero_joy_cu",      "start": 926,  "end": 1035, "lens": 46.0, "loc_start": [27.6, -19.1, z + 1.48],"loc_end": [27.4, -19.3, z + 1.48],"tgt_start": [25.6, -20.6, z + 1.46],"tgt_end": [25.6, -20.6, z + 1.46]},
        {"name": "c10_sam_zoe_laugh",    "start": 1036, "end": 1145, "lens": 34.0, "loc_start": [27.4, -18.5, z + 1.50],"loc_end": [27.0, -18.9, z + 1.50],"tgt_start": [26.4, -21.8, z + 1.38],"tgt_end": [26.4, -21.8, z + 1.40]},
        {"name": "c11_group_finale",     "start": 1146, "end": 1245, "lens": 26.0, "loc_start": [27.4, -14.8, z + 1.85],"loc_end": [27.8, -14.2, z + 2.15],"tgt_start": [27.4, -21.4, z + 1.45],"tgt_end": [27.4, -21.4, z + 1.55]},
        {"name": "c12_courts_crane_out", "start": 1246, "end": 1350, "lens": 22.0, "loc_start": [24.0, -13.0, z + 3.4], "loc_end": [15.0, -7.0, z + 9.8],  "tgt_start": [27.0, -22.5, z + 2.4], "tgt_end": [28.0, -27.5, z + 4.8]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + zoe["meshes"] + [zoe["arm"]] + sam["meshes"] + [sam["arm"]] + coach["meshes"] + [coach["arm"]]
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, 0.8, 0.25)))
    return {"set": "ep03_live_school_courts", "tiles": nbhd["active_tiles"], "sky": nbhd["skyline_tiles"], "sch_z": round(sch_z, 3), "ld": ld, "nudges": nudges}, shots, [(0, 45), (2, 290), (5, 640), (11, 1300)]

def main():
    t0 = time.time()
    args = parse_args()
    ep = json.loads(Path(args.episode).read_text(encoding="utf-8"))
    set_cfg = next(s for s in ep["sets"] if s["set_id"] == args.set_id)
    fps = int(ep["fps"])
    total_frames = int(set_cfg["frames"])
    adir = Path(args.assets_dir)
    rdir = Path(args.repo_dir)

    builders = {
        "apt_bedroom": build_set_apt_bedroom,
        "live_apt_street": build_set_live_apt_street,
        "live_mainave": build_set_live_mainave,
        "live_school_yard": build_set_live_school_yard,
        "ep03_bedroom_discovery": build_set_ep03_bedroom_discovery,
        "ep03_alley_and_street": build_set_ep03_alley_and_street,
        "ep03_downtown_crosswalk": build_set_ep03_downtown_crosswalk,
        "ep03_school_courts": build_set_ep03_school_courts,
    }
    info, shots, qa_pick = builders[set_cfg["kind"]](adir, rdir, total_frames)
    sc = bpy.context.scene
    core.lock_studio_eevee_18fps(sc)
    sc.render.resolution_x = int(ep.get("res_width", 1280))
    sc.render.resolution_y = int(ep.get("res_height", 720))

    shotlist = {"fps": fps, "total_frames": total_frames, "set_id": args.set_id, "shots": shots}
    Path(args.out_shotlist).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_shotlist).write_text(json.dumps(shotlist, indent=2) + "\n", encoding="utf-8")

    Path(args.out_blend).parent.mkdir(parents=True, exist_ok=True)
    sc.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = round(Path(args.out_blend).stat().st_size / (1024 * 1024), 2)

    qa_dir = Path(args.out_qa).parent
    qa_dir.mkdir(parents=True, exist_ok=True)
    sc.render.resolution_x = 640
    sc.render.resolution_y = 360
    cam = bpy.data.objects.new("SetQA_Cam", bpy.data.cameras.new("SetQA_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 2500.0

    for qi, (s_idx, fr) in enumerate(qa_pick):
        sh = shots[s_idx]
        u = max(0.0, min(1.0, (fr - sh["start"]) / max(float(sh["end"] - sh["start"]), 1.0)))
        loc = Vector(sh["loc_start"]).lerp(Vector(sh["loc_end"]), u)
        tgt = Vector(sh["tgt_start"]).lerp(Vector(sh["tgt_end"]), u)
        sc.frame_set(fr)
        cam.data.lens = float(sh["lens"])
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(qa_dir / f"{args.set_id}_q{qi}.jpg")
        bpy.ops.render.render(write_still=True)

    rep = f"[LIVE-CITY SET {args.set_id}] kind={set_cfg['kind']} | frames={total_frames} ({total_frames/fps:.1f}s @ {fps}fps) | shots={len(shots)} | size={sz_mb} MB | info={info} | build={round(time.time()-t0,1)}s\n"
    Path(args.out_report).write_text(rep, encoding="utf-8")
    print(rep, flush=True)


if __name__ == "__main__":
    main()
