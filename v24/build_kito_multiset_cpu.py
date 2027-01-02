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
import stryga_rea_lookdev as rea_ld


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", required=True)
    ap.add_argument("--audio-sync", default="")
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


def verify_shots_bidirectional_los(sc, shots: list, dyn_objs: list, prefer_nudge: Vector, clamp_bounds=None, cast_arms=None) -> int:
    saved = core.hide_objs(dyn_objs)
    nudged = 0
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        offsets = [Vector((0, 0, 0)), Vector((0.40, 0, 0)), Vector((-0.40, 0, 0)), Vector((0, 0.40, 0)), Vector((0, -0.40, 0)), Vector((0, 0, 0.25)), Vector((0, 0, -0.18))]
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
    if cast_arms:
        nudged += enforce_cast_head_clearance(sc, shots, cast_arms)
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


# ==============================================================================
# EP04 PERMANENT UPGRADES: ANTI-PHOTOBOMB HEAD CLEARANCE, DYNAMIC LIVE-CITY
# DISTRICT LOCATORS, BOXING RING & GLOVE ENGINE, AND 18 FPS BOXING CHOREOGRAPHY
# ==============================================================================

def _ep04_world_aabb(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def _ep04_get_ink_mat():
    mat = bpy.data.materials.get("Stryga_InkOutline")
    if mat is None:
        mat = bpy.data.materials.new("Stryga_InkOutline")
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emi = nt.nodes.new("ShaderNodeEmission")
        emi.inputs["Color"].default_value = (0.025, 0.008, 0.072, 1.0)
        emi.inputs["Strength"].default_value = 1.0
        nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    mat.use_backface_culling = True
    return mat


def _ep04_set_arm_space_rot(pb, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0):
    from mathutils import Euler
    pb.rotation_mode = "QUATERNION"
    r_arm = Euler((rx, ry, rz), "XYZ").to_matrix()
    b_mat = pb.bone.matrix_local.to_3x3()
    r_loc = b_mat.transposed() @ r_arm @ b_mat
    pb.rotation_quaternion = r_loc.to_quaternion()


def _ep04_detect_signs(arm):
    saved_q = {pb.name: (pb.rotation_mode, pb.rotation_quaternion.copy()) for pb in arm.pose.bones}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    fwd_arm_sign = +1.0
    uarm_r = arm.pose.bones.get("upperarm_r")
    if uarm_r:
        _ep04_set_arm_space_rot(uarm_r, rx=+0.55)
        bpy.context.view_layer.update()
        yp = (arm.matrix_world @ uarm_r.tail).y
        _ep04_set_arm_space_rot(uarm_r, rx=-0.55)
        bpy.context.view_layer.update()
        yn = (arm.matrix_world @ uarm_r.tail).y
        fwd_arm_sign = +1.0 if yp < yn else -1.0

    up_sign = +1.0
    sp2 = arm.pose.bones.get("spine_02")
    if sp2:
        _ep04_set_arm_space_rot(sp2, rx=+0.35)
        bpy.context.view_layer.update()
        yp = (arm.matrix_world @ sp2.tail).y
        _ep04_set_arm_space_rot(sp2, rx=-0.35)
        bpy.context.view_layer.update()
        yn = (arm.matrix_world @ sp2.tail).y
        up_sign = +1.0 if yp > yn else -1.0

    for bname, (rm, q) in saved_q.items():
        pb = arm.pose.bones[bname]
        pb.rotation_mode = rm
        pb.rotation_quaternion = q
    bpy.context.view_layer.update()
    return up_sign, fwd_arm_sign


def enforce_cast_head_clearance(sc, shots: list, cast_arms: list) -> int:
    fixes = 0
    for sh in shots:
        s0, s1 = int(sh["start"]), int(sh["end"])
        for kl, kt, sample_fr in (("loc_start", "tgt_start", s0), ("loc_end", "tgt_end", s1)):
            loc = Vector(sh[kl])
            tgt = Vector(sh[kt])
            sc.frame_set(sample_fr)
            bpy.context.view_layer.update()
            heads = [arm.matrix_world.translation + Vector((0.0, 0.0, 1.48)) for arm in cast_arms]
            for _attempt in range(8):
                vec = tgt - loc
                dist = vec.length
                if dist < 0.7:
                    break
                vdir = vec.normalized()
                blocker = None
                for hp in heads:
                    if (hp - tgt).length < 0.95:
                        continue
                    d_cam = (hp - loc).length
                    t_proj = (hp - loc).dot(vdir)
                    perp_d = (hp - (loc + vdir * max(0.0, min(dist, t_proj)))).length
                    if d_cam < 0.95 or (0.05 < t_proj < dist - 0.55 and perp_d < 0.62):
                        blocker = hp
                        break
                if blocker is None:
                    break
                side = vdir.cross(Vector((0.0, 0.0, 1.0)))
                if side.length < 1e-4:
                    side = Vector((1.0, 0.0, 0.0))
                side.normalize()
                if (blocker - loc).dot(side) > 0:
                    side = -side
                loc = loc + side * 0.65 + Vector((0.0, 0.0, 0.10))
                fixes += 1
            sh[kl] = [round(loc.x, 3), round(loc.y, 3), round(loc.z, 3)]
    sc.frame_set(1)
    return fixes


def _open_city_and_probe_district(city_blend: Path, district_kind: str, keep_cars_count: int = 0) -> dict:
    """
    Probes the exact open-plaza coordinates of the requested Live-City district
    (park / waterfront / uptown / boxing_plaza), then delegates clean tile/car/sky extraction
    directly to proven core.extract_live_city_neighborhood(...).
    """
    bpy.ops.wm.open_mainfile(filepath=str(city_blend))
    sc = bpy.context.scene
    deps = bpy.context.evaluated_depsgraph_get()

    drop_cols = ("ATP_V7_LivingAnimals", "ATP_V7_LivingNPCs", "ATP_V7_LivingCrowds", "ATP_V7_LivingTraffic")
    dyn_hide = []
    for dc in drop_cols:
        col = bpy.data.collections.get(dc)
        if col:
            dyn_hide.extend(list(col.all_objects))
    saved_h = core.hide_objs(dyn_hide)

    st_col = bpy.data.collections.get("STRYGA_V8_STATIC_TILES")
    static_tiles = [o for o in (st_col.all_objects if st_col else []) if o.type == "MESH" and o.data and o.bound_box]
    if static_tiles:
        aabbs = [(o, *_ep04_world_aabb(o)) for o in static_tiles]
        ix_min = min(mn.x for _, mn, _ in aabbs)
        ix_max = max(mx.x for _, _, mx in aabbs)
        iy_min = min(mn.y for _, mn, _ in aabbs)
        iy_max = max(mx.y for _, _, mx in aabbs)
    else:
        aabbs = []
        ix_min, ix_max, iy_min, iy_max = -80.0, 80.0, -80.0, 80.0

    def eval_clear_spot(cx: float, cy: float, clear_r: float = 3.2, z_lo: float = 0.04, z_hi: float = 0.55):
        ok, gz, _ = core.raycast_static_z(sc, cx, cy, z_top=2.2)
        if not ok or gz < z_lo or gz > z_hi:
            return False, 0.0, -1e6
        hits = 0
        for ang_deg in range(0, 360, 45):
            rad = math.radians(ang_deg)
            dx, dy = math.cos(rad), math.sin(rad)
            ok2, gz2, _ = core.raycast_static_z(sc, cx + dx * 2.0, cy + dy * 2.0, z_top=2.2)
            if not ok2 or abs(gz2 - gz) > 0.22:
                hits += 2
            for hz in (0.45, 1.05, 1.65):
                h, *_ = sc.ray_cast(deps, Vector((cx, cy, gz + hz)), Vector((dx, dy, 0.0)), distance=clear_r)
                if h:
                    hits += 3
        return (hits == 0), gz, (40.0 - hits * 4.0)

    def scan_grid(center_x: float, center_y: float, span: float, step: float, clear_r: float, z_lo=0.04, z_hi=0.55):
        best = (-1e9, center_x, center_y, 0.18)
        n = int(round((span * 2.0) / step))
        for ix in range(n + 1):
            x = center_x - span + ix * step
            for iy in range(n + 1):
                y = center_y - span + iy * step
                _ok, gz, sc_val = eval_clear_spot(x, y, clear_r=clear_r, z_lo=z_lo, z_hi=z_hi)
                score = sc_val - math.hypot(x - center_x, y - center_y) * 0.18
                if score > best[0]:
                    best = (score, round(x, 2), round(y, 2), round(gz, 4))
        return best[1], best[2], best[3], round(best[0], 1)

    stage_info = {}
    if district_kind == "park":
        park_pts = []
        for o, mn, mx in aabbs:
            cx, cy = 0.5 * (mn.x + mx.x), 0.5 * (mn.y + mx.y)
            if cx > 18.0 and cy > 2.0 and (mx.z - mn.z) < 16.0:
                park_pts.append((cx, cy))
        seed_x = sum(p[0] for p in park_pts) / len(park_pts) if park_pts else 44.0
        seed_y = sum(p[1] for p in park_pts) / len(park_pts) if park_pts else 34.0
        sx, sy, sz, scv = scan_grid(seed_x, seed_y, span=26.0, step=2.5, clear_r=3.6, z_lo=0.05, z_hi=0.50)
        stage_info = {"cx": sx, "cy": sy, "cz": sz, "score": scv, "look_dir": (0.0, 1.0)}

    elif district_kind == "waterfront":
        cands = []
        for edge_name, ex, ey, out_dx, out_dy in (
            ("south_bay",  0.0,          iy_min + 2.5,  0.0, -1.0),
            ("east_bay",   ix_max - 2.5, 10.0,          1.0,  0.0),
            ("west_bay",   ix_min + 2.5, 10.0,         -1.0,  0.0),
            ("north_bay",  0.0,          iy_max - 2.5,  0.0,  1.0),
        ):
            for offset in (-28.0, -16.0, -6.0, 6.0, 16.0, 28.0):
                px = ex + (offset if out_dx == 0.0 else 0.0)
                py = ey + (offset if out_dy == 0.0 else 0.0)
                _ok, gz, scv = eval_clear_spot(px, py, clear_r=3.4, z_lo=0.04, z_hi=0.55)
                h_out, *_ = sc.ray_cast(deps, Vector((px, py, gz + 1.5)), Vector((out_dx, out_dy, 0.0)), distance=35.0)
                if not h_out:
                    scv += 18.0
                cands.append((scv, edge_name, round(px, 2), round(py, 2), round(gz, 4), (out_dx, out_dy)))
        cands.sort(key=lambda t: t[0], reverse=True)
        best = cands[0]
        stage_info = {"cx": best[2], "cy": best[3], "cz": best[4], "score": round(best[0], 1), "edge": best[1], "out_dir": best[5]}

    elif district_kind == "uptown":
        tall = sorted(aabbs, key=lambda t: t[2].z, reverse=True)[:6]
        tx = sum(0.5 * (mn.x + mx.x) for _, mn, mx in tall) / max(len(tall), 1)
        ty = sum(0.5 * (mn.y + mx.y) for _, mn, mx in tall) / max(len(tall), 1)
        sx, sy, sz, scv = scan_grid(tx, ty - 18.0, span=26.0, step=2.5, clear_r=3.6, z_lo=0.04, z_hi=0.45)
        vec = Vector((tx - sx, ty - sy))
        ld = (vec.normalized().x, vec.normalized().y) if vec.length > 0.5 else (0.0, 1.0)
        stage_info = {"cx": sx, "cy": sy, "cz": sz, "score": scv, "tower_xy": (round(tx, 1), round(ty, 1)), "look_dir": ld}

    else:
        cands = []
        seeds = [
            (46.0, 34.0), (54.0, 22.0), (ix_max - 6.0, 12.0),
            (0.0, iy_min + 6.0), (ix_min + 6.0, 16.0), (0.0, 56.0),
        ]
        for gx, gy in seeds:
            sx, sy, sz, scv = scan_grid(gx, gy, span=14.0, step=2.5, clear_r=4.6, z_lo=0.04, z_hi=0.50)
            cands.append((scv, sx, sy, sz))
        cands.sort(key=lambda t: t[0], reverse=True)
        best = cands[0]
        stage_info = {"cx": best[1], "cy": best[2], "cz": best[3], "score": round(best[0], 1)}

    core.restore_objs(saved_h)

    nbhd = core.extract_live_city_neighborhood(
        city_blend,
        focus_xy=(stage_info["cx"], stage_info["cy"]),
        active_radius=85.0,
        skyline_radius=190.0,
        keep_cars_count=keep_cars_count,
    )
    stage_info.update({
        "active_tiles": nbhd["active_tiles"],
        "skyline_tiles": nbhd["skyline_tiles"],
        "cars": nbhd["cars"],
        "car_log": nbhd["car_log"],
    })
    return stage_info


def spawn_ep04_cast(sc, assets_dir: Path, repo_dir: Path, roles: list[str]) -> dict:
    cast = {}
    if "Hero" in roles:
        cast["Hero"] = core.load_assembled_character(sc, assets_dir, repo_dir, "Hero", "hero", "male")
    if "Nina" in roles:
        cast["Nina"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Nina", "f_07_rose_knit_jeans_v6_humanrig.glb", "female",
            hair_style="hair_ponytail", hair_tint_rgb=(0.36, 0.20, 0.14), glasses_type="glasses_round",
        )
    if "Viktor" in roles:
        cast["Viktor"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Viktor", "m_02_grey_allstar_v6_humanrig.glb", "male",
            hair_style="hair_spiky", hair_tint_rgb=(0.74, 0.78, 0.86), glasses_type="glasses_sunglasses",
        )
    if "Elena" in roles:
        cast["Elena"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Elena", "f_04_camel_trench_v6_humanrig.glb", "female",
            hair_style="hair_bun", hair_tint_rgb=(0.14, 0.13, 0.18), glasses_type="glasses_rect",
        )
    return cast


def _import_boxing_ring_to_stage(sc, ring_zip: Path, cx: float, cy: float, plaza_z: float) -> tuple[list, float]:
    import shutil, zipfile
    from mathutils import Matrix

    uz = ring_zip.parent / "_boxing_ring_extract"
    if uz.exists():
        shutil.rmtree(uz, ignore_errors=True)
    uz.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ring_zip, "r") as zf:
        zf.extractall(uz)

    # Unpack nested .zip archives (common in Sketchfab / CC0 bundles)
    for _ in range(2):
        nested = [zp for zp in uz.rglob("*") if zp.is_file() and zp.suffix.lower() == ".zip"]
        if not nested:
            break
        for nz in nested:
            sub = nz.parent / (nz.stem + "_unpacked")
            if not sub.exists():
                sub.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(nz, "r") as nzf:
                    nzf.extractall(sub)

    valid_exts = {".glb", ".gltf", ".fbx", ".obj", ".dae", ".blend", ".usd", ".usda", ".usdc", ".usdz", ".stl", ".ply"}
    hits = [fp for fp in uz.rglob("*") if fp.is_file() and fp.suffix.lower() in valid_exts]
    hits.sort(key=lambda x: (x.suffix.lower() not in (".glb", ".gltf", ".fbx", ".obj", ".blend"), -x.stat().st_size))
    if not hits:
        sample = [str(fp.relative_to(uz)) for fp in uz.rglob("*") if fp.is_file()][:25]
        raise AssertionError(f"No 3D model found inside {ring_zip.name}! Contents: {sample}")
    model_file = hits[0]
    print(f"[BOXING_RING] Importing {model_file.name} ({model_file.stat().st_size / 1024:.1f} KB)", flush=True)

    before = set(bpy.data.objects)
    suf = model_file.suffix.lower()
    if suf in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(model_file))
    elif suf == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(model_file))
    elif suf == ".obj":
        bpy.ops.wm.obj_import(filepath=str(model_file))
    elif suf == ".dae":
        bpy.ops.wm.collada_import(filepath=str(model_file))
    elif suf in (".usd", ".usda", ".usdc", ".usdz"):
        bpy.ops.wm.usd_import(filepath=str(model_file))
    elif suf == ".stl":
        if hasattr(bpy.ops.wm, "stl_import"):
            bpy.ops.wm.stl_import(filepath=str(model_file))
        else:
            bpy.ops.import_mesh.stl(filepath=str(model_file))
    elif suf == ".ply":
        bpy.ops.wm.ply_import(filepath=str(model_file))
    elif suf == ".blend":
        with bpy.data.libraries.load(str(model_file), link=False) as (df, dt):
            dt.objects = list(df.objects)
        for o in dt.objects:
            if o and o.type == "MESH":
                sc.collection.objects.link(o)

    bpy.context.view_layer.update()
    imp = [o for o in bpy.data.objects if o not in before]
    meshes = []
    for o in list(imp):
        if o.type == "MESH" and o.data and len(o.data.vertices) > 0 and "collider" not in o.name.lower():
            meshes.append(o)
        elif o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
    assert meshes, f"No meshes imported from {model_file.name}!"

    pts = [o.matrix_world @ Vector(c) for o in meshes if o.bound_box for c in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    span_xy = max(mx.x - mn.x, mx.y - mn.y, 0.1)
    scale_f = 6.4 / span_xy
    ctr_x = 0.5 * (mn.x + mx.x)
    ctr_y = 0.5 * (mn.y + mx.y)
    min_z = mn.z

    rcol = bpy.data.collections.new("Locked_BoxingRing")
    sc.collection.children.link(rcol)
    for o in meshes:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        o.data = o.data.copy()
        for v in o.data.vertices:
            wp = mw @ v.co
            v.co = Vector((
                cx + (wp.x - ctr_x) * scale_f,
                cy + (wp.y - ctr_y) * scale_f,
                plaza_z + (wp.z - min_z) * scale_f,
            ))
        o.data.update()
        for col in list(o.users_collection):
            col.objects.unlink(o)
        rcol.objects.link(o)

    for o in list(imp):
        if o not in meshes and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)

    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _n, _i, _obj, _m = sc.ray_cast(deps, Vector((cx, cy, plaza_z + 2.6)), Vector((0.0, 0.0, -1.0)), distance=3.0)
    mat_z = float(loc.z) if (hit and plaza_z + 0.10 <= loc.z <= plaza_z + 1.55) else (plaza_z + 0.88)
    return meshes, round(mat_z, 4)

def _attach_boxing_gloves(sc, char_info: dict, glove_glb: Path, color_rgb: tuple, tag: str) -> str:
    from mathutils import Matrix
    if not glove_glb.exists():
        return "none"
    arm = char_info["arm"]
    col = char_info["col"]
    if "hand_l" not in arm.data.bones or "hand_r" not in arm.data.bones:
        return "no_hand_bones"

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glove_glb))
    bpy.context.view_layer.update()
    imp = [o for o in bpy.data.objects if o not in before]
    gmeshes = [o for o in imp if o.type == "MESH" and o.data and len(o.data.vertices) > 0]
    if not gmeshes:
        return "empty_glove"

    bpy.ops.object.select_all(action="DESELECT")
    for gm in gmeshes:
        mw = gm.matrix_world.copy()
        gm.parent = None
        gm.matrix_world = mw
        gm.select_set(True)
    bpy.context.view_layer.objects.active = gmeshes[0]
    if len(gmeshes) > 1:
        bpy.ops.object.join()
    base_g = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in list(imp):
        if o != base_g and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)

    verts = [v.co.copy() for v in base_g.data.vertices]
    mn = Vector((min(v.x for v in verts), min(v.y for v in verts), min(v.z for v in verts)))
    mx = Vector((max(v.x for v in verts), max(v.y for v in verts), max(v.z for v in verts)))
    ctr = 0.5 * (mn + mx)
    sf = 0.25 / max(mx.x - mn.x, mx.y - mn.y, mx.z - mn.z, 0.05)
    for v in base_g.data.vertices:
        v.co = (v.co - ctr) * sf
    base_g.data.update()

    gmat = bpy.data.materials.new(f"BoxingGlove_Cel_{tag}")
    gmat.use_nodes = True
    nt = gmat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.name = "KITO_CEL_RAMP"
    ramp.color_ramp.elements[0].position = 0.26
    ramp.color_ramp.elements[0].color = (color_rgb[0] * 0.62, color_rgb[1] * 0.62, color_rgb[2] * 0.72, 1.0)
    ramp.color_ramp.elements[1].position = 0.35
    ramp.color_ramp.elements[1].color = (min(1.0, color_rgb[0] * 1.05), min(1.0, color_rgb[1] * 1.05), min(1.0, color_rgb[2] * 1.05), 1.0)
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.name = "KITO_CEL_OUT"
    emi.inputs["Strength"].default_value = 1.0
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
    nt.links.new(s2r.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], emi.inputs["Color"])
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])

    ink_m = _ep04_get_ink_mat()
    base_g.data.materials.clear()
    base_g.data.materials.append(gmat)
    base_g.data.materials.append(ink_m)

    for bname in ("hand_r", "hand_l"):
        gobj = base_g if bname == "hand_r" else base_g.copy()
        if bname == "hand_l":
            gobj.data = base_g.data.copy()
            for v in gobj.data.vertices:
                v.co.x *= -1.0
            gobj.data.update()
        gobj.name = f"{arm.name}_Glove_{bname}"
        for c in list(gobj.users_collection):
            c.objects.unlink(gobj)
        col.objects.link(gobj)
        gobj.parent = arm
        gobj.parent_type = "BONE"
        gobj.parent_bone = bname
        gobj.matrix_parent_inverse = Matrix.Identity(4)
        gobj.location = (0.0, 0.0, 0.0)
        gobj.rotation_euler = (0.0, 0.0, 0.0)
        gobj.scale = (1.0, 1.0, 1.0)
        sol = gobj.modifiers.new("InkOutline", "SOLIDIFY")
        sol.thickness = 0.012
        sol.offset = 1.0
        sol.use_flip_normals = True
        sol.material_offset = 1
        char_info["meshes"].append(gobj)

    bpy.ops.object.select_all(action="DESELECT")
    return f"gloves:{tag}"


def apply_boxing_bout_overlay(sc, char_info: dict, windows: list[tuple[int, int, str]], phase_frames: int = 0):
    arm = char_info["arm"]
    up_sign, fwd_arm_sign = _ep04_detect_signs(arm)

    uarm_l = arm.pose.bones.get("upperarm_l")
    farm_l = arm.pose.bones.get("lowerarm_l")
    uarm_r = arm.pose.bones.get("upperarm_r")
    farm_r = arm.pose.bones.get("lowerarm_r")
    spine2 = arm.pose.bones.get("spine_02")
    spine3 = arm.pose.bones.get("spine_03")
    if not (uarm_l and farm_l and uarm_r and farm_r):
        return

    for idx, (f0, f1, style) in enumerate(windows):
        if f1 - f0 < 6:
            continue
        act = bpy.data.actions.new(f"{arm.name}_Box_{idx}_{style}")
        arm.animation_data.action = act
        frames_w = sorted(set(list(range(f0, f1 + 1, 6)) + [f0, f1]))
        for fr in frames_w:
            t = (fr + phase_frames * 2) / 18.0
            bob = math.sin(t * 5.2)
            punch = max(0.0, math.sin(t * 4.5))

            if style == "box_guard":
                if spine2:
                    _ep04_set_arm_space_rot(spine2, rx=0.04 * bob * up_sign, rz=0.14 + 0.05 * bob)
                if spine3:
                    _ep04_set_arm_space_rot(spine3, rx=0.03 * bob * up_sign, ry=0.05 * bob)
                _ep04_set_arm_space_rot(uarm_l, rx=(0.48 + 0.08 * bob) * fwd_arm_sign, ry=0.14)
                _ep04_set_arm_space_rot(farm_l, rx=(0.88 + 0.08 * bob) * fwd_arm_sign)
                _ep04_set_arm_space_rot(uarm_r, rx=(0.42 - 0.06 * bob) * fwd_arm_sign, ry=-0.14)
                _ep04_set_arm_space_rot(farm_r, rx=(0.95 - 0.06 * bob) * fwd_arm_sign)
            elif style == "box_jab":
                if spine2:
                    _ep04_set_arm_space_rot(spine2, rx=0.0, rz=-0.26 * punch + 0.12)
                if spine3:
                    _ep04_set_arm_space_rot(spine3, rx=0.0, rz=-0.18 * punch)
                _ep04_set_arm_space_rot(uarm_l, rx=(0.55 + 0.72 * punch) * fwd_arm_sign, ry=0.08)
                _ep04_set_arm_space_rot(farm_l, rx=(0.85 - 0.72 * punch) * fwd_arm_sign)
                _ep04_set_arm_space_rot(uarm_r, rx=0.45 * fwd_arm_sign, ry=-0.15)
                _ep04_set_arm_space_rot(farm_r, rx=0.98 * fwd_arm_sign)
            elif style == "box_hook":
                if spine2:
                    _ep04_set_arm_space_rot(spine2, rx=0.0, rz=0.34 * punch - 0.10)
                if spine3:
                    _ep04_set_arm_space_rot(spine3, rx=0.0, rz=0.22 * punch)
                _ep04_set_arm_space_rot(uarm_l, rx=0.45 * fwd_arm_sign, ry=0.15)
                _ep04_set_arm_space_rot(farm_l, rx=0.95 * fwd_arm_sign)
                _ep04_set_arm_space_rot(uarm_r, rx=(0.52 + 0.78 * punch) * fwd_arm_sign, ry=-0.10, rz=0.22 * punch)
                _ep04_set_arm_space_rot(farm_r, rx=(0.88 - 0.65 * punch) * fwd_arm_sign)
            elif style == "box_stagger":
                if spine2:
                    _ep04_set_arm_space_rot(spine2, rx=-0.20 * up_sign, rz=-0.14 * bob)
                if spine3:
                    _ep04_set_arm_space_rot(spine3, rx=-0.14 * up_sign, ry=0.08 * bob)
                _ep04_set_arm_space_rot(uarm_l, rx=0.25 * fwd_arm_sign, ry=0.28)
                _ep04_set_arm_space_rot(farm_l, rx=0.45 * fwd_arm_sign)
                _ep04_set_arm_space_rot(uarm_r, rx=0.22 * fwd_arm_sign, ry=-0.28)
                _ep04_set_arm_space_rot(farm_r, rx=0.42 * fwd_arm_sign)
            elif style == "box_victory":
                if spine2:
                    _ep04_set_arm_space_rot(spine2, rx=0.06 * up_sign, rz=0.06 * bob)
                if spine3:
                    _ep04_set_arm_space_rot(spine3, rx=0.05 * up_sign)
                _ep04_set_arm_space_rot(uarm_l, rx=(2.25 + 0.14 * bob) * fwd_arm_sign, ry=0.22)
                _ep04_set_arm_space_rot(farm_l, rx=0.15 * fwd_arm_sign)
                _ep04_set_arm_space_rot(uarm_r, rx=(2.25 - 0.14 * bob) * fwd_arm_sign, ry=-0.22)
                _ep04_set_arm_space_rot(farm_r, rx=0.15 * fwd_arm_sign)

            for pb in (uarm_l, farm_l, uarm_r, farm_r, spine2, spine3):
                if pb is not None:
                    pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)

        tr = arm.animation_data.nla_tracks.new()
        tr.name = f"Boxing_{idx}_{style}"
        st = tr.strips.new(f"B_{idx}", f0, act)
        st.blend_type = "REPLACE"
        st.blend_in = 4.0
        st.blend_out = 4.0
        st.extrapolation = "NOTHING"
        arm.animation_data.action = None


# ==============================================================================
# EP04 SET 1: DIRECT LIVE-CITY CENTRAL PARK & FOUNTAIN PLAZA (f1..f1260)
# ==============================================================================

def build_set_ep04_live_central_park(assets_dir: Path, repo_dir: Path, total_frames: int):
    st = _open_city_and_probe_district(assets_dir / "stryga_atp_city_master_v8_studio.blend", "park", keep_cars_count=0)
    sc = bpy.context.scene
    cx, cy, z = st["cx"], st["cy"], st["cz"]

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep04_cast(sc, assets_dir, repo_dir, ["Hero", "Nina"])
    hero, nina = cast["Hero"], cast["Nina"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "neutral"), (140, "skeptical"), (250, "shock"), (300, "wide_panic"),
        (610, "cringe"), (655, "skeptical"), (820, "smug"), (880, "sparkle_joy"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(nina["meshes"], face_glb, "female", [
        (1, "skeptical"), (355, "smug"), (705, "laugh"), (930, "sparkle_joy"),
    ], role_tag="Nina")

    h0 = (cx - 1.2, cy, z)
    h1 = (cx + 2.4, cy + 0.5, z)
    h2 = (cx + 5.0, cy + 0.8, z)
    n0 = (cx - 4.4, cy - 1.2, z)
    n1 = (cx + 0.7, cy - 0.5, z)
    n2 = (cx + 3.8, cy - 1.1, z)
    n3 = (cx + 6.2, cy - 0.8, z)

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 459,  "p0": h0, "p1": h0, "mode": "react_shock",    "yaw_override": -math.pi * 0.5},
        {"f0": 460,  "f1": 580,  "p0": h0, "p1": h1, "mode": "walk"},
        {"f0": 581,  "f1": 1049, "p0": h1, "p1": h1, "mode": "listen_engaged", "yaw_override": -math.pi * 0.5},
        {"f0": 1050, "f1": 1155, "p0": h1, "p1": h2, "mode": "walk"},
        {"f0": 1156, "f1": 1260, "p0": h2, "p1": h2, "mode": "idle_relaxed",   "yaw_override": -math.pi * 0.4},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (140, 0.10, -0.08), (250, 0.08, -0.14), (820, 0.05, 0.0), (1260, 0.04, 0.0)])
    apply_boxing_bout_overlay(sc, hero, [(588, 695, "box_guard")], phase_frames=0)

    core.animate_character_natural_18fps(sc, nina, ual, total_frames, [
        {"f0": 1,    "f1": 84,   "p0": n0, "p1": n1, "mode": "walk"},
        {"f0": 85,   "f1": 465,  "p0": n1, "p1": n1, "mode": "talk_casual",  "yaw_override": math.pi * 0.5},
        {"f0": 466,  "f1": 586,  "p0": n1, "p1": n2, "mode": "walk"},
        {"f0": 587,  "f1": 1055, "p0": n2, "p1": n2, "mode": "talk_casual",  "yaw_override": math.pi * 0.35},
        {"f0": 1056, "f1": 1162, "p0": n2, "p1": n3, "mode": "walk"},
        {"f0": 1163, "f1": 1260, "p0": n3, "p1": n3, "mode": "idle_relaxed", "yaw_override": -math.pi * 0.3},
    ], phase_frames=6, cadence_mult=0.94, head_keys=[(1, 0.02, 0.0), (355, 0.08, 0.06), (705, 0.06, -0.06), (1260, 0.04, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    shots = [
        {"name": "p01_park_crane",     "start": 1,    "end": 115,  "lens": 24.0, "loc_start": [cx - 3.0, cy - 11.5, z + 6.4], "loc_end": [cx - 0.8, cy - 6.8, z + 2.2],  "tgt_start": [cx, cy + 1.0, z + 1.6],     "tgt_end": [cx - 0.4, cy - 0.2, z + 1.3]},
        {"name": "p02_park_2shot",     "start": 116,  "end": 230,  "lens": 30.0, "loc_start": [cx - 0.2, cy - 4.8, z + 1.50], "loc_end": [cx + 0.1, cy - 4.5, z + 1.50], "tgt_start": [cx - 0.3, cy - 0.2, z + 1.35],"tgt_end": [cx - 0.3, cy - 0.2, z + 1.38]},
        {"name": "p03_hero_shock_cu",  "start": 231,  "end": 340,  "lens": 46.0, "loc_start": [cx + 0.5, cy - 1.9, z + 1.48], "loc_end": [cx + 0.3, cy - 1.7, z + 1.48], "tgt_start": [cx - 1.2, cy, z + 1.46],      "tgt_end": [cx - 1.2, cy, z + 1.46]},
        {"name": "p04_nina_smug_cu",   "start": 341,  "end": 455,  "lens": 46.0, "loc_start": [cx - 1.0, cy - 2.3, z + 1.48], "loc_end": [cx - 0.8, cy - 2.1, z + 1.48], "tgt_start": [cx + 0.7, cy - 0.5, z + 1.46],"tgt_end": [cx + 0.7, cy - 0.5, z + 1.46]},
        {"name": "p05_footwork_track", "start": 456,  "end": 585,  "lens": 28.0, "loc_start": [cx - 0.2, cy - 5.2, z + 1.45], "loc_end": [cx + 3.2, cy - 5.0, z + 1.45], "tgt_start": [cx - 0.6, cy - 0.2, z + 1.26],"tgt_end": [cx + 2.8, cy - 0.1, z + 1.26]},
        {"name": "p06_shadowbox_med",  "start": 586,  "end": 695,  "lens": 34.0, "loc_start": [cx + 4.4, cy - 2.4, z + 1.38], "loc_end": [cx + 4.2, cy - 2.1, z + 1.42], "tgt_start": [cx + 2.4, cy + 0.5, z + 1.34],"tgt_end": [cx + 2.4, cy + 0.5, z + 1.38]},
        {"name": "p07_nina_laugh_cu",  "start": 696,  "end": 810,  "lens": 46.0, "loc_start": [cx + 2.0, cy - 2.8, z + 1.48], "loc_end": [cx + 2.2, cy - 2.6, z + 1.48], "tgt_start": [cx + 3.8, cy - 1.1, z + 1.46],"tgt_end": [cx + 3.8, cy - 1.1, z + 1.46]},
        {"name": "p08_hero_smug_cu",   "start": 811,  "end": 925,  "lens": 46.0, "loc_start": [cx + 4.2, cy - 1.3, z + 1.48], "loc_end": [cx + 4.0, cy - 1.1, z + 1.48], "tgt_start": [cx + 2.4, cy + 0.5, z + 1.46],"tgt_end": [cx + 2.4, cy + 0.5, z + 1.46]},
        {"name": "p09_plaza_orbit",    "start": 926,  "end": 1045, "lens": 28.0, "loc_start": [cx + 1.4, cy - 4.8, z + 1.55], "loc_end": [cx + 5.2, cy - 4.4, z + 1.55], "tgt_start": [cx + 3.0, cy - 0.2, z + 1.32],"tgt_end": [cx + 3.0, cy - 0.2, z + 1.35]},
        {"name": "p10_exit_track",     "start": 1046, "end": 1155, "lens": 30.0, "loc_start": [cx + 4.8, cy - 4.4, z + 1.48], "loc_end": [cx + 7.5, cy - 4.0, z + 1.48], "tgt_start": [cx + 3.4, cy, z + 1.30],      "tgt_end": [cx + 5.5, cy + 0.2, z + 1.30]},
        {"name": "p11_park_pullout",   "start": 1156, "end": 1260, "lens": 22.0, "loc_start": [cx + 3.5, cy - 6.0, z + 3.2],  "loc_end": [cx - 1.0, cy - 13.0, z + 8.5], "tgt_start": [cx + 5.0, cy + 0.5, z + 2.0], "tgt_end": [cx + 4.0, cy + 4.0, z + 3.8]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + nina["meshes"] + [nina["arm"]]
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, -0.7, 0.25)), cast_arms=[hero["arm"], nina["arm"]])
    return {"set": "ep04_live_central_park", "stage": {k: st[k] for k in ("cx", "cy", "cz", "score", "active_tiles", "skyline_tiles")}, "ld": ld, "nudges": nudges}, shots, [(0, 55), (2, 290), (5, 640), (10, 1210)]


# ==============================================================================
# EP04 SET 2: DIRECT LIVE-CITY OCEAN WATERFRONT & BAY BRIDGE (f1..f1260)
# ==============================================================================

def build_set_ep04_live_waterfront_pier(assets_dir: Path, repo_dir: Path, total_frames: int):
    st = _open_city_and_probe_district(assets_dir / "stryga_atp_city_master_v8_studio.blend", "waterfront", keep_cars_count=2)
    sc = bpy.context.scene
    cx, cy, z = st["cx"], st["cy"], st["cz"]
    out_dx, out_dy = st["out_dir"]
    tan_x, tan_y = -out_dy, out_dx
    in_x, in_y = -out_dx, -out_dy

    def pt_wf(t_along: float, t_in: float = 0.0) -> tuple:
        return (round(cx + tan_x * t_along + in_x * t_in, 3), round(cy + tan_y * t_along + in_y * t_in, 3), z)

    cars = st["cars"]
    car_yaw_fwd = math.atan2(-tan_x, tan_y)
    car_yaw_rev = math.atan2(tan_x, -tan_y)
    for idx_c, car in enumerate(cars):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, car_yaw_fwd if idx_c == 0 else car_yaw_rev)
        t_seq = [(-38.0, 1), (38.0, 520), (-38.0, 521), (38.0, 1080), (-38.0, 1081), (20.0, total_frames)] if idx_c == 0 else [(38.0, 1), (-38.0, 580), (38.0, 581), (-38.0, total_frames)]
        for ta, fr in t_seq:
            p = pt_wf(ta, t_in=5.8 + idx_c * 2.2)
            car.location = Vector((p[0], p[1], max(0.06, z - 0.10)))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep04_cast(sc, assets_dir, repo_dir, ["Hero", "Nina", "Viktor", "Elena"])
    hero, nina, viktor, elena = cast["Hero"], cast["Nina"], cast["Viktor"], cast["Elena"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "neutral"), (470, "shock"), (520, "wide_panic"), (865, "smug"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(nina["meshes"], face_glb, "female", [
        (1, "smug"), (695, "skeptical"), (760, "sparkle_joy"),
    ], role_tag="Nina")
    core.bind_locked_face_engine(viktor["meshes"], face_glb, "male", [
        (1, "smug"), (415, "laugh"), (860, "smug"),
    ], role_tag="Viktor")
    core.bind_locked_face_engine(elena["meshes"], face_glb, "female", [
        (1, "neutral"), (585, "skeptical"), (645, "smug"),
    ], role_tag="Elena")

    yaw_pos = math.atan2(-tan_x, tan_y)
    yaw_neg = math.atan2(tan_x, -tan_y)

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 115,  "p0": pt_wf(-8.8, 0.3), "p1": pt_wf(-1.6, 0.3), "mode": "walk"},
        {"f0": 116,  "f1": 1089, "p0": pt_wf(-1.6, 0.3), "p1": pt_wf(-1.6, 0.3), "mode": "react_shock",  "yaw_override": yaw_pos},
        {"f0": 1090, "f1": 1185, "p0": pt_wf(-1.6, 0.3), "p1": pt_wf( 4.2, 0.3), "mode": "walk"},
        {"f0": 1186, "f1": 1260, "p0": pt_wf( 4.2, 0.3), "p1": pt_wf( 4.2, 0.3), "mode": "idle_relaxed", "yaw_override": yaw_pos},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.02, 0.0), (470, 0.10, -0.10), (865, 0.04, 0.0), (1260, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, nina, ual, total_frames, [
        {"f0": 1,    "f1": 122,  "p0": pt_wf(-10.0, 1.3), "p1": pt_wf(-2.8, 1.3), "mode": "walk"},
        {"f0": 123,  "f1": 1098, "p0": pt_wf(-2.8, 1.3),  "p1": pt_wf(-2.8, 1.3), "mode": "talk_casual",  "yaw_override": yaw_pos - 0.18},
        {"f0": 1099, "f1": 1196, "p0": pt_wf(-2.8, 1.3),  "p1": pt_wf( 3.0, 1.3), "mode": "walk"},
        {"f0": 1197, "f1": 1260, "p0": pt_wf( 3.0, 1.3),  "p1": pt_wf( 3.0, 1.3), "mode": "idle_relaxed", "yaw_override": yaw_pos},
    ], phase_frames=6, cadence_mult=0.95, head_keys=[(1, 0.02, 0.0), (700, 0.06, 0.10), (1260, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, viktor, ual, total_frames, [
        {"f0": 1,    "f1": 120,  "p0": pt_wf( 9.0, 0.2), "p1": pt_wf( 9.0, 0.2), "mode": "idle_relaxed", "yaw_override": yaw_neg},
        {"f0": 121,  "f1": 235,  "p0": pt_wf( 9.0, 0.2), "p1": pt_wf( 1.6, 0.2), "mode": "walk"},
        {"f0": 236,  "f1": 929,  "p0": pt_wf( 1.6, 0.2), "p1": pt_wf( 1.6, 0.2), "mode": "talk_casual",  "yaw_override": yaw_neg},
        {"f0": 930,  "f1": 1055, "p0": pt_wf( 1.6, 0.2), "p1": pt_wf( 9.2, 0.2), "mode": "walk"},
        {"f0": 1056, "f1": 1260, "p0": pt_wf( 9.2, 0.2), "p1": pt_wf( 9.2, 0.2), "mode": "idle_relaxed", "yaw_override": yaw_pos},
    ], phase_frames=12, cadence_mult=1.05, head_keys=[(1, 0.02, 0.0), (360, 0.08, 0.12), (935, 0.02, 0.0), (1260, 0.02, 0.0)])

    core.animate_character_natural_18fps(sc, elena, ual, total_frames, [
        {"f0": 1,    "f1": 125,  "p0": pt_wf(10.2, 1.3), "p1": pt_wf(10.2, 1.3), "mode": "idle_relaxed",   "yaw_override": yaw_neg},
        {"f0": 126,  "f1": 244,  "p0": pt_wf(10.2, 1.3), "p1": pt_wf( 2.8, 1.3), "mode": "walk"},
        {"f0": 245,  "f1": 938,  "p0": pt_wf( 2.8, 1.3), "p1": pt_wf( 2.8, 1.3), "mode": "listen_engaged", "yaw_override": yaw_neg + 0.18},
        {"f0": 939,  "f1": 1068, "p0": pt_wf( 2.8, 1.3), "p1": pt_wf(10.4, 1.3), "mode": "walk"},
        {"f0": 1069, "f1": 1260, "p0": pt_wf(10.4, 1.3), "p1": pt_wf(10.4, 1.3), "mode": "idle_relaxed",   "yaw_override": yaw_pos},
    ], phase_frames=4, cadence_mult=0.96, head_keys=[(1, 0.02, 0.0), (585, 0.06, -0.08), (1260, 0.02, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    def cam_wf(ta: float, ti: float, dz: float) -> list:
        p = pt_wf(ta, ti)
        return [p[0], p[1], round(z + dz, 3)]

    shots = [
        {"name": "w01_bay_establish",  "start": 1,    "end": 120,  "lens": 22.0, "loc_start": cam_wf(-8.0, 8.5, 5.2),  "loc_end": cam_wf(-3.5, 5.5, 2.2),  "tgt_start": cam_wf(-4.0, -3.0, 1.4), "tgt_end": cam_wf(-2.0, 0.4, 1.3)},
        {"name": "w02_rival_approach", "start": 121,  "end": 240,  "lens": 28.0, "loc_start": cam_wf( 6.5, 5.2, 1.60), "loc_end": cam_wf( 2.0, 5.0, 1.55), "tgt_start": cam_wf( 7.0, 0.4, 1.32), "tgt_end": cam_wf( 1.8, 0.4, 1.32)},
        {"name": "w03_4way_standoff",  "start": 241,  "end": 355,  "lens": 28.0, "loc_start": cam_wf( 0.0, 6.2, 1.62), "loc_end": cam_wf( 0.0, 5.8, 1.58), "tgt_start": cam_wf( 0.0, 0.5, 1.34), "tgt_end": cam_wf( 0.0, 0.5, 1.36)},
        {"name": "w04_viktor_glare",   "start": 356,  "end": 465,  "lens": 46.0, "loc_start": cam_wf(-0.4, 2.0, 1.48), "loc_end": cam_wf(-0.2, 1.8, 1.48), "tgt_start": cam_wf( 1.6, 0.2, 1.46), "tgt_end": cam_wf( 1.6, 0.2, 1.46)},
        {"name": "w05_hero_shock",     "start": 466,  "end": 580,  "lens": 46.0, "loc_start": cam_wf( 0.4, 2.0, 1.48), "loc_end": cam_wf( 0.2, 1.8, 1.48), "tgt_start": cam_wf(-1.6, 0.3, 1.46), "tgt_end": cam_wf(-1.6, 0.3, 1.46)},
        {"name": "w06_elena_call",     "start": 581,  "end": 690,  "lens": 46.0, "loc_start": cam_wf( 0.9, 3.0, 1.48), "loc_end": cam_wf( 1.1, 2.8, 1.48), "tgt_start": cam_wf( 2.8, 1.3, 1.46), "tgt_end": cam_wf( 2.8, 1.3, 1.46)},
        {"name": "w07_nina_coach",     "start": 691,  "end": 805,  "lens": 46.0, "loc_start": cam_wf(-0.9, 3.0, 1.48), "loc_end": cam_wf(-1.1, 2.8, 1.48), "tgt_start": cam_wf(-2.8, 1.3, 1.46), "tgt_end": cam_wf(-2.8, 1.3, 1.46)},
        {"name": "w08_standoff_push",  "start": 806,  "end": 925,  "lens": 28.0, "loc_start": cam_wf( 0.0, 6.2, 1.42), "loc_end": cam_wf( 0.0, 4.4, 1.48), "tgt_start": cam_wf( 0.0, 0.4, 1.36), "tgt_end": cam_wf( 0.0, 0.4, 1.42)},
        {"name": "w09_rivals_exit",    "start": 926,  "end": 1045, "lens": 30.0, "loc_start": cam_wf( 3.0, 5.2, 1.52), "loc_end": cam_wf( 7.8, 5.2, 1.52), "tgt_start": cam_wf( 2.5, 0.5, 1.32), "tgt_end": cam_wf( 8.2, 0.5, 1.32)},
        {"name": "w10_duo_follow",     "start": 1046, "end": 1155, "lens": 32.0, "loc_start": cam_wf(-0.2, 4.8, 1.48), "loc_end": cam_wf( 3.2, 4.8, 1.48), "tgt_start": cam_wf(-1.8, 0.6, 1.32), "tgt_end": cam_wf( 2.5, 0.6, 1.32)},
        {"name": "w11_waterfront_out", "start": 1156, "end": 1260, "lens": 22.0, "loc_start": cam_wf( 3.5, 5.5, 3.0),  "loc_end": cam_wf( 2.0, 11.5, 8.2), "tgt_start": cam_wf( 3.8, -4.0, 1.8), "tgt_end": cam_wf( 2.0, -12.0, 2.2)},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + nina["meshes"] + [nina["arm"]] + viktor["meshes"] + [viktor["arm"]] + elena["meshes"] + [elena["arm"]] + cars
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((in_x * 0.7, in_y * 0.7, 0.25)), cast_arms=[hero["arm"], nina["arm"], viktor["arm"], elena["arm"]])
    return {"set": "ep04_live_waterfront_pier", "stage": {k: st[k] for k in ("cx", "cy", "cz", "edge", "score")}, "ld": ld, "nudges": nudges}, shots, [(0, 50), (2, 290), (3, 410), (10, 1210)]


# ==============================================================================
# EP04 SET 3: DIRECT LIVE-CITY UPTOWN SKYSCRAPER CANYON (f1..f1350)
# ==============================================================================

def build_set_ep04_live_uptown_towers(assets_dir: Path, repo_dir: Path, total_frames: int):
    st = _open_city_and_probe_district(assets_dir / "stryga_atp_city_master_v8_studio.blend", "uptown", keep_cars_count=3)
    sc = bpy.context.scene
    cx, cy, z = st["cx"], st["cy"], st["cz"]
    ldx, ldy = st["look_dir"]
    rx, ry = ldy, -ldx

    def pt_up(t_fwd: float, t_rt: float = 0.0) -> tuple:
        return (round(cx + ldx * t_fwd + rx * t_rt, 3), round(cy + ldy * t_fwd + ry * t_rt, 3), z)

    cars = st["cars"]
    yaw_fwd = math.atan2(-ldx, ldy)
    yaw_rev = math.atan2(ldx, -ldy)
    for idx_c, car in enumerate(cars):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, yaw_fwd if idx_c % 2 == 0 else yaw_rev)
        lane_rt = -6.5 - idx_c * 2.4
        keys = [(-32.0, 1), (36.0, 560), (-32.0, 561), (36.0, 1120), (-32.0, 1121), (18.0, total_frames)] if idx_c % 2 == 0 else [(36.0, 1), (-32.0, 620), (36.0, 621), (-32.0, total_frames)]
        for tf, fr in keys:
            p = pt_up(tf, lane_rt)
            car.location = Vector((p[0], p[1], max(0.06, z - 0.08)))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep04_cast(sc, assets_dir, repo_dir, ["Hero", "Nina"])
    hero, nina = cast["Hero"], cast["Nina"]

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "skeptical"), (270, "sad_quiet"), (445, "cringe"), (780, "shock"), (825, "smug"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(nina["meshes"], face_glb, "female", [
        (1, "neutral"), (505, "skeptical"), (565, "sparkle_joy"), (880, "laugh"), (1120, "sparkle_joy"),
    ], role_tag="Nina")

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 255,  "p0": pt_up(-12.0, 0.0), "p1": pt_up( 2.0, 0.0), "mode": "walk"},
        {"f0": 256,  "f1": 999,  "p0": pt_up(  2.0, 0.0), "p1": pt_up( 2.0, 0.0), "mode": "idle_relaxed", "yaw_override": yaw_fwd - 0.55},
        {"f0": 1000, "f1": 1240, "p0": pt_up(  2.0, 0.0), "p1": pt_up(14.5, 0.0), "mode": "walk"},
        {"f0": 1241, "f1": 1350, "p0": pt_up( 14.5, 0.0), "p1": pt_up(14.5, 0.0), "mode": "idle_relaxed", "yaw_override": yaw_fwd},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.14, 0.0), (270, -0.02, -0.14), (445, -0.04, -0.18), (780, 0.06, 0.0), (1350, 0.04, 0.0)])
    apply_boxing_bout_overlay(sc, hero, [(882, 992, "box_guard")], phase_frames=0)

    core.animate_character_natural_18fps(sc, nina, ual, total_frames, [
        {"f0": 1,    "f1": 265,  "p0": pt_up(-13.2, 1.5), "p1": pt_up( 1.2, 1.5), "mode": "walk"},
        {"f0": 266,  "f1": 1008, "p0": pt_up(  1.2, 1.5), "p1": pt_up( 1.2, 1.5), "mode": "talk_casual",  "yaw_override": yaw_fwd + 0.65},
        {"f0": 1009, "f1": 1252, "p0": pt_up(  1.2, 1.5), "p1": pt_up(13.2, 1.5), "mode": "walk"},
        {"f0": 1253, "f1": 1350, "p0": pt_up( 13.2, 1.5), "p1": pt_up(13.2, 1.5), "mode": "idle_relaxed", "yaw_override": yaw_fwd},
    ], phase_frames=7, cadence_mult=0.95, head_keys=[(1, 0.10, 0.0), (505, 0.06, 0.10), (1010, 0.04, 0.0), (1350, 0.04, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    def cam_up(tf: float, tr: float, dz: float) -> list:
        p = pt_up(tf, tr)
        return [p[0], p[1], round(z + dz, 3)]

    shots = [
        {"name": "u01_towers_crane",   "start": 1,    "end": 125,  "lens": 22.0, "loc_start": cam_up(-17.0, -4.5, 4.2), "loc_end": cam_up(-11.0, -4.0, 2.2), "tgt_start": cam_up( 10.0, 0.0, 14.0), "tgt_end": cam_up(-6.0, 0.5, 1.8)},
        {"name": "u02_plaza_walk",     "start": 126,  "end": 255,  "lens": 28.0, "loc_start": cam_up( -1.0, -4.2, 1.48),"loc_end": cam_up(  5.5, -4.2, 1.48),"tgt_start": cam_up( -5.0, 0.6, 1.28), "tgt_end": cam_up( 1.6, 0.6, 1.28)},
        {"name": "u03_stop_breathe",   "start": 256,  "end": 380,  "lens": 30.0, "loc_start": cam_up(  6.2, -3.6, 1.52),"loc_end": cam_up(  5.8, -3.2, 1.52),"tgt_start": cam_up(  1.6, 0.7, 1.32), "tgt_end": cam_up( 1.6, 0.7, 1.36)},
        {"name": "u04_hero_doubt_cu",  "start": 381,  "end": 500,  "lens": 46.0, "loc_start": cam_up(  3.9, -1.6, 1.48),"loc_end": cam_up(  3.7, -1.4, 1.48),"tgt_start": cam_up(  2.0, 0.0, 1.46), "tgt_end": cam_up( 2.0, 0.0, 1.46)},
        {"name": "u05_nina_pep_cu",    "start": 501,  "end": 625,  "lens": 46.0, "loc_start": cam_up(  3.1, -0.1, 1.48),"loc_end": cam_up(  2.9,  0.1, 1.48),"tgt_start": cam_up(  1.2, 1.5, 1.46), "tgt_end": cam_up( 1.2, 1.5, 1.46)},
        {"name": "u06_uptown_canyon",  "start": 626,  "end": 750,  "lens": 22.0, "loc_start": cam_up( -4.0, -5.0, 2.2), "loc_end": cam_up(  2.0, -4.5, 3.6), "tgt_start": cam_up( 22.0, -3.0, 12.0),"tgt_end": cam_up( 30.0, 0.0, 18.0)},
        {"name": "u07_hero_focus_cu",  "start": 751,  "end": 875,  "lens": 46.0, "loc_start": cam_up(  3.8, -1.5, 1.48),"loc_end": cam_up(  3.6, -1.3, 1.48),"tgt_start": cam_up(  2.0, 0.0, 1.46), "tgt_end": cam_up( 2.0, 0.0, 1.46)},
        {"name": "u08_rhythm_2shot",   "start": 876,  "end": 995,  "lens": 30.0, "loc_start": cam_up(  5.6, -3.0, 1.46),"loc_end": cam_up(  5.2, -2.6, 1.48),"tgt_start": cam_up(  1.6, 0.7, 1.36), "tgt_end": cam_up( 1.6, 0.7, 1.38)},
        {"name": "u09_heroic_march",   "start": 996,  "end": 1125, "lens": 28.0, "loc_start": cam_up(  6.5, -4.0, 1.44),"loc_end": cam_up( 13.5, -4.0, 1.44),"tgt_start": cam_up(  2.5, 0.6, 1.28), "tgt_end": cam_up( 9.5, 0.6, 1.28)},
        {"name": "u10_power_walk",     "start": 1126, "end": 1240, "lens": 34.0, "loc_start": cam_up( 15.0, -3.2, 1.42),"loc_end": cam_up( 18.2, -3.0, 1.46),"tgt_start": cam_up( 10.5, 0.4, 1.32), "tgt_end": cam_up(14.0, 0.4, 1.36)},
        {"name": "u11_skyline_rise",   "start": 1241, "end": 1350, "lens": 22.0, "loc_start": cam_up(  8.0, -4.5, 3.6), "loc_end": cam_up(  1.0, -8.0, 10.5),"tgt_start": cam_up( 18.0, 0.5, 6.0),  "tgt_end": cam_up(28.0, 0.5, 16.0)},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + nina["meshes"] + [nina["arm"]] + cars
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((-rx * 0.7, -ry * 0.7, 0.25)), cast_arms=[hero["arm"], nina["arm"]])
    return {"set": "ep04_live_uptown_towers", "stage": {k: st[k] for k in ("cx", "cy", "cz", "tower_xy", "score")}, "ld": ld, "nudges": nudges}, shots, [(0, 50), (3, 440), (5, 690), (8, 1060)]


# ==============================================================================
# EP04 SET 4: OPEN-AIR LIVE-CITY CHAMPIONSHIP BOXING RING (f1..f1530)
# ==============================================================================

def build_set_ep04_live_boxing_arena(assets_dir: Path, repo_dir: Path, total_frames: int):
    st = _open_city_and_probe_district(assets_dir / "stryga_atp_city_master_v8_studio.blend", "boxing_plaza", keep_cars_count=0)
    sc = bpy.context.scene
    cx, cy, pz = st["cx"], st["cy"], st["cz"]

    ring_meshes, mat_z = _import_boxing_ring_to_stage(sc, assets_dir / "cartoon_boxing_ring.zip", cx, cy, pz)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = spawn_ep04_cast(sc, assets_dir, repo_dir, ["Hero", "Nina", "Viktor", "Elena"])
    hero, nina, viktor, elena = cast["Hero"], cast["Nina"], cast["Viktor"], cast["Elena"]

    glove_glb = assets_dir / "boxing_glove.glb"
    g_hero = _attach_boxing_gloves(sc, hero, glove_glb, (0.88, 0.12, 0.14), "HeroRed")
    g_vik = _attach_boxing_gloves(sc, viktor, glove_glb, (0.12, 0.36, 0.92), "ViktorBlue")

    core.bind_locked_face_engine(hero["meshes"], face_glb, "male", [
        (1, "smug"), (380, "skeptical"), (440, "smug"), (570, "shock"), (595, "cringe"),
        (765, "smug"), (1030, "sparkle_joy"), (1290, "laugh"),
    ], role_tag="Hero")
    core.bind_locked_face_engine(viktor["meshes"], face_glb, "male", [
        (1, "smug"), (320, "laugh"), (500, "smug"), (830, "shock"), (855, "wide_panic"),
        (965, "cringe"), (1130, "relieved"), (1310, "laugh"),
    ], role_tag="Viktor")
    core.bind_locked_face_engine(nina["meshes"], face_glb, "female", [
        (1, "sparkle_joy"), (640, "wide_panic"), (695, "skeptical"), (1050, "sparkle_joy"), (1295, "laugh"),
    ], role_tag="Nina")
    core.bind_locked_face_engine(elena["meshes"], face_glb, "female", [
        (1, "neutral"), (520, "skeptical"), (840, "shock"), (1165, "sparkle_joy"), (1225, "laugh"),
    ], role_tag="Elena")

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1,    "f1": 134,  "p0": (cx - 2.1, cy, mat_z), "p1": (cx - 2.1, cy, mat_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
        {"f0": 135,  "f1": 195,  "p0": (cx - 2.1, cy, mat_z), "p1": (cx - 0.85, cy, mat_z), "mode": "walk"},
        {"f0": 196,  "f1": 764,  "p0": (cx - 0.85, cy, mat_z), "p1": (cx - 0.85, cy, mat_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
        {"f0": 765,  "f1": 795,  "p0": (cx - 0.85, cy, mat_z), "p1": (cx - 0.45, cy, mat_z), "mode": "walk"},
        {"f0": 796,  "f1": 1530, "p0": (cx - 0.45, cy, mat_z), "p1": (cx - 0.45, cy, mat_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.04, 0.0), (570, 0.14, 0.18), (765, 0.04, 0.0), (1290, 0.14, 0.0), (1530, 0.10, 0.0)])
    apply_boxing_bout_overlay(sc, hero, [
        (200, 568, "box_guard"), (569, 635, "box_stagger"), (636, 764, "box_guard"),
        (765, 835, "box_jab"), (836, 900, "box_hook"), (901, 1029, "box_guard"),
        (1030, 1120, "box_hook"), (1121, 1289, "box_guard"), (1290, 1530, "box_victory"),
    ], phase_frames=0)

    core.animate_character_natural_18fps(sc, viktor, ual, total_frames, [
        {"f0": 1,    "f1": 140,  "p0": (cx + 2.1, cy, mat_z), "p1": (cx + 2.1, cy, mat_z), "mode": "idle_relaxed", "yaw_override": math.pi * 0.5},
        {"f0": 141,  "f1": 205,  "p0": (cx + 2.1, cy, mat_z), "p1": (cx + 0.85, cy, mat_z), "mode": "walk"},
        {"f0": 206,  "f1": 832,  "p0": (cx + 0.85, cy, mat_z), "p1": (cx + 0.85, cy, mat_z), "mode": "idle_relaxed", "yaw_override": math.pi * 0.5},
        {"f0": 833,  "f1": 870,  "p0": (cx + 0.85, cy, mat_z), "p1": (cx + 1.45, cy, mat_z), "mode": "walk", "yaw_override": math.pi * 0.5},
        {"f0": 871,  "f1": 1530, "p0": (cx + 1.45, cy, mat_z), "p1": (cx + 1.45, cy, mat_z), "mode": "idle_relaxed", "yaw_override": math.pi * 0.5},
    ], phase_frames=9, cadence_mult=1.04, head_keys=[(1, 0.04, 0.0), (835, 0.16, -0.20), (1130, 0.04, 0.0), (1530, 0.04, 0.0)])
    apply_boxing_bout_overlay(sc, viktor, [
        (210, 498, "box_guard"), (499, 635, "box_hook"), (636, 829, "box_guard"),
        (830, 965, "box_stagger"), (966, 1118, "box_guard"),
    ], phase_frames=9)

    core.animate_character_natural_18fps(sc, nina, ual, total_frames, [
        {"f0": 1, "f1": 1530, "p0": (cx - 4.3, cy - 2.6, pz), "p1": (cx - 4.3, cy - 2.6, pz), "mode": "talk_casual", "yaw_override": -0.75},
    ], phase_frames=5, cadence_mult=0.96, head_keys=[(1, 0.14, 0.0), (650, 0.18, 0.08), (1530, 0.14, 0.0)])

    core.animate_character_natural_18fps(sc, elena, ual, total_frames, [
        {"f0": 1, "f1": 1530, "p0": (cx + 4.3, cy - 2.6, pz), "p1": (cx + 4.3, cy - 2.6, pz), "mode": "talk_casual", "yaw_override": 0.75},
    ], phase_frames=3, cadence_mult=0.98, head_keys=[(1, 0.14, 0.0), (1170, 0.18, -0.08), (1530, 0.14, 0.0)])

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    mz = mat_z
    shots = [
        {"name": "r01_arena_crane",    "start": 1,    "end": 130,  "lens": 24.0, "loc_start": [cx - 6.0, cy - 12.5, pz + 7.2], "loc_end": [cx, cy - 7.4, mz + 2.2],         "tgt_start": [cx, cy, mz + 1.2],             "tgt_end": [cx, cy, mz + 1.3]},
        {"name": "r02_center_touch",   "start": 131,  "end": 255,  "lens": 30.0, "loc_start": [cx, cy - 5.4, mz + 1.65],       "loc_end": [cx, cy - 4.8, mz + 1.55],       "tgt_start": [cx, cy, mz + 1.30],            "tgt_end": [cx, cy, mz + 1.35]},
        {"name": "r03_viktor_cu",      "start": 256,  "end": 375,  "lens": 46.0, "loc_start": [cx - 0.6, cy - 2.0, mz + 1.48], "loc_end": [cx - 0.4, cy - 1.8, mz + 1.48], "tgt_start": [cx + 0.85, cy, mz + 1.46],     "tgt_end": [cx + 0.85, cy, mz + 1.46]},
        {"name": "r04_hero_guard_cu",  "start": 376,  "end": 495,  "lens": 46.0, "loc_start": [cx + 0.6, cy - 2.0, mz + 1.48], "loc_end": [cx + 0.4, cy - 1.8, mz + 1.48], "tgt_start": [cx - 0.85, cy, mz + 1.46],     "tgt_end": [cx - 0.85, cy, mz + 1.46]},
        {"name": "r05_round1_flurry",  "start": 496,  "end": 635,  "lens": 28.0, "loc_start": [cx - 1.0, cy - 4.8, mz + 1.52], "loc_end": [cx + 1.0, cy - 4.6, mz + 1.58], "tgt_start": [cx, cy, mz + 1.32],            "tgt_end": [cx, cy, mz + 1.36]},
        {"name": "r06_nina_corner_cu", "start": 636,  "end": 760,  "lens": 44.0, "loc_start": [cx - 2.7, cy - 4.5, pz + 1.50], "loc_end": [cx - 2.9, cy - 4.3, pz + 1.50], "tgt_start": [cx - 4.3, cy - 2.6, pz + 1.46],"tgt_end": [cx - 4.3, cy - 2.6, pz + 1.46]},
        {"name": "r07_counter_orbit",  "start": 761,  "end": 900,  "lens": 28.0, "loc_start": [cx - 2.4, cy - 4.4, mz + 1.55], "loc_end": [cx + 2.4, cy - 4.4, mz + 1.55], "tgt_start": [cx + 0.2, cy, mz + 1.34],      "tgt_end": [cx + 0.4, cy, mz + 1.38]},
        {"name": "r08_viktor_stagger", "start": 901,  "end": 1025, "lens": 46.0, "loc_start": [cx - 0.1, cy - 2.2, mz + 1.48], "loc_end": [cx + 0.1, cy - 2.0, mz + 1.48], "tgt_start": [cx + 1.45, cy, mz + 1.46],     "tgt_end": [cx + 1.45, cy, mz + 1.46]},
        {"name": "r09_finishing_bell", "start": 1026, "end": 1160, "lens": 28.0, "loc_start": [cx + 0.5, cy - 4.8, mz + 1.42], "loc_end": [cx - 0.6, cy - 4.5, mz + 1.52], "tgt_start": [cx + 0.3, cy, mz + 1.35],      "tgt_end": [cx + 0.3, cy, mz + 1.40]},
        {"name": "r10_elena_winner",   "start": 1161, "end": 1285, "lens": 44.0, "loc_start": [cx + 2.7, cy - 4.5, pz + 1.50], "loc_end": [cx + 2.9, cy - 4.3, pz + 1.50], "tgt_start": [cx + 4.3, cy - 2.6, pz + 1.46],"tgt_end": [cx + 4.3, cy - 2.6, pz + 1.46]},
        {"name": "r11_hero_victory",   "start": 1286, "end": 1410, "lens": 30.0, "loc_start": [cx + 0.2, cy - 5.2, mz + 1.50], "loc_end": [cx - 0.3, cy - 4.8, mz + 1.65], "tgt_start": [cx + 0.2, cy, mz + 1.48],      "tgt_end": [cx + 0.2, cy, mz + 1.58]},
        {"name": "r12_arena_crane_out","start": 1411, "end": 1530, "lens": 22.0, "loc_start": [cx, cy - 7.5, mz + 3.2],        "loc_end": [cx + 7.5, cy - 14.5, pz + 10.5],"tgt_start": [cx, cy, mz + 1.8],             "tgt_end": [cx, cy + 2.0, mz + 3.5]},
    ]
    dyn = hero["meshes"] + [hero["arm"]] + nina["meshes"] + [nina["arm"]] + viktor["meshes"] + [viktor["arm"]] + elena["meshes"] + [elena["arm"]] + ring_meshes
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, -0.7, 0.3)), cast_arms=[hero["arm"], nina["arm"], viktor["arm"], elena["arm"]])
    return {"set": "ep04_live_boxing_arena", "plaza": (cx, cy, pz), "mat_z": mat_z, "gloves": (g_hero, g_vik), "ld": ld, "nudges": nudges}, shots, [(0, 60), (4, 560), (6, 825), (10, 1350)]



# ==============================================================================
# EP05 KITO AUDIO-FIRST ENGINE: FLOATING COMIC BADGES, EXACT WORD-SYNCED
# FALL/JUMP/6-CYCLE PHYSICS & 100% VERIFIED LIVE-CITY SETS
# ==============================================================================

def _ep05_spawn_cast(sc, assets_dir: Path, repo_dir: Path, roles: list[str]) -> dict:
    cast = {}
    if "Hero" in roles:
        cast["Hero"] = core.load_assembled_character(sc, assets_dir, repo_dir, "Hero", "hero", "male")
    if "Maya" in roles:
        cast["Maya"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Maya", "f_08_mint_athleisure_v6_humanrig.glb", "female",
            hair_style="hair_bob", hair_tint_rgb=(0.42, 0.22, 0.14), glasses_type="glasses_round",
        )
    if "Leo" in roles:
        cast["Leo"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Leo", "m_03_bomber_chinos_v6_humanrig.glb", "male",
            hair_style="hair_swept_bangs", hair_tint_rgb=(0.86, 0.68, 0.30),
        )
    if "Coach" in roles:
        cast["Coach"] = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Coach", "m_07_athletic_track_v6_humanrig.glb", "male",
            hair_style="hair_curly_afro", hair_tint_rgb=(0.14, 0.14, 0.18), glasses_type="glasses_sunglasses",
        )
    return cast


def _ep05_bind_synced_faces(cast: dict, face_glb: Path, sync_set: dict, defaults: dict):
    cues = sync_set.get("cues") or []
    gender_map = {"Hero": "male", "Maya": "female", "Leo": "male", "Coach": "male"}
    for role, ch in cast.items():
        base_expr = defaults.get(role, "neutral")
        by_f = {1: base_expr}
        for c in cues:
            if c.get("actor") == role and c.get("expr"):
                by_f[max(1, int(c["frame"]))] = c["expr"]
        core.bind_locked_face_engine(ch["meshes"], face_glb, gender_map.get(role, "male"), sorted(by_f.items()), role_tag=role)


def _ep05_apply_word_physics_and_badges(sc, cast: dict, sync_set: dict, total_frames: int) -> list:
    extra_objs = []
    cues = sync_set.get("cues") or []

    offsets = {}
    for role, ch in cast.items():
        arm = ch["arm"]
        emp = bpy.data.objects.new(f"EP05_PhysOffset_{role}", None)
        emp.empty_display_size = 0.2
        emp.location = (0.0, 0.0, 0.0)
        emp.rotation_mode = "XYZ"
        emp.rotation_euler = (0.0, 0.0, 0.0)
        ch["col"].objects.link(emp)
        arm.parent = emp
        offsets[role] = emp
        extra_objs.append(emp)
        for fr in (1, total_frames):
            emp.keyframe_insert(data_path="location", frame=fr)
            emp.keyframe_insert(data_path="rotation_euler", frame=fr)

    for c in cues:
        act = c.get("action", "")
        role = c.get("actor", "Hero")
        f0 = max(3, min(total_frames - 20, int(c.get("frame", 10))))
        emp = offsets.get(role)
        if not emp or not act:
            continue
        if act == "drop_fall":
            for fr, dz, rx in ((f0 - 2, 0.0, 0.0), (f0 + 4, -0.52, 0.62), (f0 + 18, -0.52, 0.58), (f0 + 28, 0.0, 0.0)):
                emp.location = (0.0, 0.0, dz)
                emp.rotation_euler = (rx, 0.0, 0.0)
                emp.keyframe_insert(data_path="location", frame=min(total_frames, fr))
                emp.keyframe_insert(data_path="rotation_euler", frame=min(total_frames, fr))
        elif act == "jump_burst":
            peak_z = 2.25 if "0G" in c.get("badge", "") else 1.55
            for fr, dz, rx in ((f0 - 2, 0.0, 0.0), (f0 + 2, -0.14, 0.10), (f0 + 12, peak_z, -0.12), (f0 + 20, peak_z * 0.88, -0.06), (f0 + 30, 0.0, 0.0)):
                emp.location = (0.0, 0.0, dz)
                emp.rotation_euler = (rx, 0.0, 0.0)
                emp.keyframe_insert(data_path="location", frame=min(total_frames, fr))
                emp.keyframe_insert(data_path="rotation_euler", frame=min(total_frames, fr))
        elif act == "heavy_stomp":
            for fr, dz in ((f0 - 2, 0.0), (f0 + 2, -0.20), (f0 + 7, -0.16), (f0 + 12, 0.0)):
                emp.location = (0.0, 0.0, dz)
                emp.keyframe_insert(data_path="location", frame=min(total_frames, fr))
        elif act == "spin_cycle":
            for fr, dz, rz in ((f0 - 2, 0.0, 0.0), (f0 + 7, 0.45, math.pi), (f0 + 14, 0.0, 2.0 * math.pi), (f0 + 15, 0.0, 0.0)):
                emp.location = (0.0, 0.0, dz)
                emp.rotation_euler = (0.0, 0.0, rz)
                emp.keyframe_insert(data_path="location", frame=min(total_frames, fr))
                emp.keyframe_insert(data_path="rotation_euler", frame=min(total_frames, fr))

    for vc in [c for c in cues if c.get("action") == "victory_raise" and c.get("actor") in cast]:
        apply_boxing_bout_overlay(sc, cast[vc["actor"]], [(max(4, int(vc["frame"])), total_frames, "box_victory")], phase_frames=0)

    hero = cast.get("Hero")
    badge_events = sorted([(max(1, int(c["frame"])), str(c["badge"])) for c in cues if c.get("badge")], key=lambda x: x[0])
    if hero and badge_events:
        unique_labels = list(dict.fromkeys(lbl for _f, lbl in badge_events))
        bmat = bpy.data.materials.new("KITO_Badge_Fill")
        bmat.use_nodes = True
        nt = bmat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emi = nt.nodes.new("ShaderNodeEmission")
        emi.inputs["Color"].default_value = (1.0, 0.84, 0.14, 1.0)
        emi.inputs["Strength"].default_value = 1.15
        nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])

        ink_m = _ep04_get_ink_mat()
        badge_objs = {}
        for idx_l, lbl in enumerate(unique_labels):
            cu = bpy.data.curves.new(f"BadgeCurve_{idx_l}", type="FONT")
            cu.body = lbl
            cu.align_x = "CENTER"
            cu.align_y = "BOTTOM"
            cu.size = 0.34
            cu.extrude = 0.025
            cu.bevel_depth = 0.008
            bo = bpy.data.objects.new(f"KITO_Badge_{idx_l}", cu)
            bo.data.materials.append(bmat)
            bo.data.materials.append(ink_m)
            hero["col"].objects.link(bo)
            bo.parent = hero["arm"]
            bo.location = (0.0, 0.0, 2.04)
            bo.rotation_mode = "XYZ"
            bo.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
            bo.hide_render = True
            bo.hide_viewport = True
            bo.keyframe_insert(data_path="hide_render", frame=1)
            bo.keyframe_insert(data_path="hide_viewport", frame=1)
            badge_objs[lbl] = bo
            extra_objs.append(bo)

        for bi, (bf, blbl) in enumerate(badge_events):
            end_f = badge_events[bi + 1][0] - 1 if bi + 1 < len(badge_events) else total_frames
            for lbl, bo in badge_objs.items():
                vis = (lbl == blbl)
                bo.hide_render = (not vis)
                bo.hide_viewport = (not vis)
                bo.keyframe_insert(data_path="hide_render", frame=bf)
                bo.keyframe_insert(data_path="hide_viewport", frame=bf)
            act_bo = badge_objs[blbl]
            for sfr, scl in ((bf, 0.55), (min(end_f, bf + 3), 1.18), (min(end_f, bf + 6), 1.00)):
                act_bo.scale = (scl, scl, scl)
                act_bo.keyframe_insert(data_path="scale", frame=sfr)

    return extra_objs


def _ep05_build_synced_shots(sync_set: dict, total_frames: int, preset_bank: dict) -> list:
    cues = sorted(sync_set.get("cues") or [], key=lambda x: int(x["frame"]))
    fallback_key = next(k for k in preset_bank.keys() if not k.startswith("_"))
    if not cues:
        keys = [k for k in preset_bank.keys() if not k.startswith("_")]
        step = max(60, total_frames // max(len(keys), 1))
        out, f = [], 1
        for i, k in enumerate(keys):
            e = total_frames if i == len(keys) - 1 else min(total_frames, f + step - 1)
            sh = dict(preset_bank[k])
            sh.update({"name": f"s{i+1:02d}_{k}", "start": f, "end": e})
            out.append(sh)
            f = e + 1
        return out

    # Build clean non-overlapping shot cuts locked directly to faster-whisper cue frames!
    raw = []
    cur = 1
    for idx, c in enumerate(cues):
        cf = max(cur, int(c["frame"]))
        if idx == 0:
            raw.append([1, total_frames, c.get("cam", fallback_key)])
        elif cf - raw[-1][0] >= 24:
            raw[-1][1] = cf - 1
            raw.append([cf, total_frames, c.get("cam", fallback_key)])
    raw[-1][1] = total_frames

    shots = []
    for i, (f0, f1, ck) in enumerate(raw):
        pk = ck if ck in preset_bank else fallback_key
        sh = dict(preset_bank[pk])
        sh.update({"name": f"k{i+1:02d}_{pk}", "start": f0, "end": f1})
        shots.append(sh)
    return shots


def build_set_ep05_bedroom_gravity(assets_dir: Path, repo_dir: Path, total_frames: int):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    setup_bright_sky_and_sun(sc, sun_rot=(50, 20, 32), sun_energy=2.55)
    bpy.ops.import_scene.gltf(filepath=str(assets_dir / "hero_apartment_p2_closeup.glb"))
    bpy.context.view_layer.update()

    ad = bpy.data.lights.new("EP05_BedFill", type="AREA")
    ad.energy = 125.0
    ad.size = 3.2
    ad.color = (1.0, 0.96, 0.90)
    ao = bpy.data.objects.new("EP05_BedFill", ad)
    ao.location = Vector((-16.0, -21.6, 5.7))
    sc.collection.objects.link(ao)

    floor_z = probe_floor_z(sc, [], -16.2, -21.6, z_top=4.8, default_z=3.68)
    room_mn, room_mx = probe_interior_room_bounds(sc, [], (-16.0, -21.8, floor_z + 1.42), pad=0.45)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep05_spawn_cast(sc, assets_dir, repo_dir, ["Hero", "Maya"])
    hero, maya = cast["Hero"], cast["Maya"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_01_bedroom_gravity", {})
    _ep05_bind_synced_faces(cast, face_glb, sync_set, {"Hero": "wide_panic", "Maya": "skeptical"})

    maya_cue = next((int(c["frame"]) for c in (sync_set.get("cues") or []) if c.get("actor") == "Maya"), int(total_frames * 0.50))
    f_m = max(60, min(total_frames - 60, maya_cue))
    h0, h1 = (-16.5, -21.3, floor_z), (-16.2, -21.7, floor_z)
    m0, m1 = (-14.8, -22.7, floor_z), (-15.3, -22.0, floor_z)

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": f_m - 26, "p0": h0, "p1": h0, "mode": "react_shock", "yaw_override": -math.pi * 0.48},
        {"f0": f_m - 25, "f1": f_m - 5, "p0": h0, "p1": h1, "mode": "walk"},
        {"f0": f_m - 4, "f1": total_frames, "p0": h1, "p1": h1, "mode": "talk_casual", "yaw_override": -math.pi * 0.60},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.06, 0.0), (f_m, 0.04, -0.10), (total_frames, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1, "f1": f_m - 26, "p0": m0, "p1": m0, "mode": "idle_relaxed", "yaw_override": 0.95},
        {"f0": f_m - 25, "f1": f_m - 4, "p0": m0, "p1": m1, "mode": "walk"},
        {"f0": f_m - 3, "f1": total_frames, "p0": m1, "p1": m1, "mode": "talk_casual", "yaw_override": 1.32},
    ], phase_frames=7, cadence_mult=0.95, head_keys=[(1, 0.02, 0.0), (f_m + 18, 0.08, 0.08), (total_frames, 0.04, 0.0)])

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = floor_z
    presets = {
        "wide_to_hero": {"lens": 26.0, "loc_start": [-14.8, -22.9, z + 1.56], "loc_end": [-15.1, -22.6, z + 1.50], "tgt_start": [-16.6, -21.2, z + 1.32], "tgt_end": [-16.5, -21.3, z + 1.38]},
        "cu_hero":      {"lens": 38.0, "loc_start": [-15.1, -22.4, z + 1.52], "loc_end": [-15.3, -22.2, z + 1.52], "tgt_start": [-16.4, -21.5, z + 1.52], "tgt_end": [-16.4, -21.5, z + 1.54]},
        "cu_maya":      {"lens": 40.0, "loc_start": [-16.8, -21.4, z + 1.50], "loc_end": [-16.6, -21.5, z + 1.50], "tgt_start": [-15.3, -22.0, z + 1.48], "tgt_end": [-15.3, -22.0, z + 1.48]},
        "duo_2shot":    {"lens": 26.0, "loc_start": [-17.0, -22.8, z + 1.54], "loc_end": [-16.7, -22.6, z + 1.54], "tgt_start": [-15.8, -21.8, z + 1.44], "tgt_end": [-15.8, -21.8, z + 1.46]},
        "wide":         {"lens": 26.0, "loc_start": [-14.8, -22.9, z + 1.56], "loc_end": [-15.0, -22.7, z + 1.56], "tgt_start": [-16.2, -21.6, z + 1.38], "tgt_end": [-16.2, -21.6, z + 1.42]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]] + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, 0.0, 0.0)), clamp_bounds=(room_mn, room_mx), cast_arms=[hero["arm"], maya["arm"]])
    qa_pick = [(0, min(total_frames, shots[0]["start"] + 20)), (min(len(shots) - 1, 2), min(total_frames, shots[min(len(shots) - 1, 2)]["start"] + 15)), (min(len(shots) - 1, 4), min(total_frames, shots[min(len(shots) - 1, 4)]["start"] + 15)), (len(shots) - 1, max(1, total_frames - 30))]
    return {"set": "ep05_bedroom_gravity", "frames": total_frames, "ld": ld, "nudges": nudges}, shots, qa_pick


def build_set_ep05_street_pursuit(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(-18.0, -26.0), active_radius=85.0, skyline_radius=190.0, keep_cars_count=2,
    )
    sc = bpy.context.scene
    cars = nbhd["cars"]
    road_z = probe_floor_z(sc, cars, -3.0, -26.0, z_top=2.0, default_z=0.06)
    sw_z = probe_floor_z(sc, cars, -9.5, -25.0, z_top=2.0, default_z=0.18)

    car_cfgs = [
        (-3.2, math.pi, [(1, 14.0), (450, -68.0), (451, 20.0), (960, -68.0), (961, 18.0), (total_frames, -58.0)]),
        ( 3.2, 0.0,     [(1, -66.0), (520, 22.0), (521, -66.0), (1080, 22.0), (1081, -62.0), (total_frames, 14.0)]),
    ]
    for car, (lx, rz, keys) in zip(cars, car_cfgs):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=min(total_frames, fr))
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep05_spawn_cast(sc, assets_dir, repo_dir, ["Hero", "Maya", "Leo"])
    hero, maya, leo = cast["Hero"], cast["Maya"], cast["Leo"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_02_street_pursuit", {})
    _ep05_bind_synced_faces(cast, face_glb, sync_set, {"Hero": "skeptical", "Maya": "smug", "Leo": "laugh"})

    f_chase = next((int(c["frame"]) for c in (sync_set.get("cues") or []) if c.get("cam") == "track_chase"), int(total_frames * 0.72))
    f_chase = max(140, min(total_frames - 140, f_chase))

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": 95, "p0": (-9.5, -28.0, sw_z), "p1": (-9.5, -24.5, sw_z), "mode": "walk"},
        {"f0": 96, "f1": f_chase - 1, "p0": (-9.5, -24.5, sw_z), "p1": (-9.5, -24.5, sw_z), "mode": "talk_casual", "yaw_override": -0.15},
        {"f0": f_chase, "f1": min(total_frames, f_chase + 185), "p0": (-9.5, -24.5, sw_z), "p1": (-9.5, -12.0, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_chase + 186), "f1": total_frames, "p0": (-9.5, -12.0, sw_z), "p1": (-9.5, -12.0, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.04, 0.0), (f_chase, 0.06, 0.0), (total_frames, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1, "f1": 108, "p0": (-10.2, -29.2, sw_z), "p1": (-10.2, -25.8, sw_z), "mode": "walk"},
        {"f0": 109, "f1": f_chase + 10, "p0": (-10.2, -25.8, sw_z), "p1": (-10.2, -25.8, sw_z), "mode": "listen_engaged", "yaw_override": -0.12},
        {"f0": f_chase + 11, "f1": min(total_frames, f_chase + 205), "p0": (-10.2, -25.8, sw_z), "p1": (-10.2, -13.4, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_chase + 206), "f1": total_frames, "p0": (-10.2, -13.4, sw_z), "p1": (-10.2, -13.4, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=7, cadence_mult=0.95, head_keys=[(1, 0.04, 0.0), (total_frames, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, leo, ual, total_frames, [
        {"f0": 1, "f1": f_chase - 16, "p0": (-9.4, -21.2, sw_z), "p1": (-9.4, -21.2, sw_z), "mode": "talk_casual", "yaw_override": math.pi * 0.92},
        {"f0": f_chase - 15, "f1": min(total_frames, f_chase + 160), "p0": (-9.4, -21.2, sw_z), "p1": (-9.4, -9.2, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_chase + 161), "f1": total_frames, "p0": (-9.4, -9.2, sw_z), "p1": (-9.4, -9.2, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=12, cadence_mult=1.06, head_keys=[(1, 0.04, 0.0), (total_frames, 0.04, 0.0)])

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sw_z
    presets = {
        "wide_street": {"lens": 24.0, "loc_start": [2.2, -19.0, z + 4.4],  "loc_end": [-2.2, -22.0, z + 2.2], "tgt_start": [-11.0, -25.5, z + 2.2], "tgt_end": [-9.6, -24.5, z + 1.5]},
        "cu_leo":      {"lens": 44.0, "loc_start": [-7.4, -23.0, z + 1.50], "loc_end": [-7.6, -22.8, z + 1.50],"tgt_start": [-9.4, -21.2, z + 1.48],  "tgt_end": [-9.4, -21.2, z + 1.48]},
        "cu_hero":     {"lens": 42.0, "loc_start": [-7.4, -22.9, z + 1.54], "loc_end": [-7.6, -23.1, z + 1.54],"tgt_start": [-9.5, -24.5, z + 1.56],  "tgt_end": [-9.5, -24.5, z + 1.56]},
        "action_med":  {"lens": 26.0, "loc_start": [-4.6, -22.5, z + 1.75], "loc_end": [-4.4, -23.5, z + 2.15],"tgt_start": [-9.5, -24.0, z + 1.65],  "tgt_end": [-9.5, -24.0, z + 2.10]},
        "track_chase": {"lens": 28.0, "loc_start": [-4.6, -21.0, z + 1.65], "loc_end": [-4.6, -9.5, z + 1.65], "tgt_start": [-9.6, -23.8, z + 1.45],  "tgt_end": [-9.6, -12.4, z + 1.45]},
        "wide":        {"lens": 24.0, "loc_start": [-3.0, -17.0, z + 2.8],  "loc_end": [2.2, -12.0, z + 6.4],  "tgt_start": [-10.0, -21.0, z + 2.2],  "tgt_end": [-12.0, -24.0, z + 3.4]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]] + leo["meshes"] + [leo["arm"]] + cars + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.7, 0.0, 0.25)), cast_arms=[hero["arm"], maya["arm"], leo["arm"]])
    qa_pick = [(0, min(total_frames, shots[0]["start"] + 20)), (min(len(shots) - 1, 2), min(total_frames, shots[min(len(shots) - 1, 2)]["start"] + 15)), (min(len(shots) - 1, 5), min(total_frames, shots[min(len(shots) - 1, 5)]["start"] + 15)), (len(shots) - 1, max(1, total_frames - 30))]
    return {"set": "ep05_street_pursuit", "frames": total_frames, "sw_z": round(sw_z, 3), "ld": ld, "nudges": nudges}, shots, qa_pick


def build_set_ep05_mainave_cycles(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(0.0, 20.0), active_radius=85.0, skyline_radius=190.0, keep_cars_count=4,
    )
    sc = bpy.context.scene
    live_cars = nbhd["cars"]
    road_z = probe_floor_z(sc, live_cars, -3.0, 14.0, z_top=1.50, default_z=0.06)
    sw_x, sw_z = scan_clear_lane_x(sc, live_cars, -10.6, -8.1, 4.0, 34.0, road_z + 0.06, 0.35, prefer_x=-9.2)

    car_cfgs = [
        (-3.2, math.pi, [(1, 95.0),  (480, -45.0), (481, 98.0),  (1050, -45.0), (1051, 100.0), (total_frames, -30.0)]),
        ( 3.2, 0.0,     [(1, -32.0), (450, 102.0), (451, -38.0), (1020, 108.0), (1021, -34.0), (total_frames, 106.0)]),
        (-1.3, math.pi, [(1, 118.0), (660, -42.0), (661, 115.0), (total_frames, 8.0)]),
        ( 1.3, 0.0,     [(1, -58.0), (620, 108.0), (621, -52.0), (total_frames, 114.0)]),
    ]
    for car, (lx, rz, keys) in zip(live_cars, car_cfgs):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=min(total_frames, fr))
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep05_spawn_cast(sc, assets_dir, repo_dir, ["Hero", "Maya", "Leo"])
    hero, maya, leo = cast["Hero"], cast["Maya"], cast["Leo"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_03_mainave_cycles", {})
    _ep05_bind_synced_faces(cast, face_glb, sync_set, {"Hero": "smug", "Maya": "sparkle_joy", "Leo": "wide_panic"})

    f_stop = next((int(c["frame"]) for c in (sync_set.get("cues") or []) if c.get("cam") == "cu_maya"), int(total_frames * 0.28))
    f_go = next((int(c["frame"]) for c in (sync_set.get("cues") or []) if c.get("word") == "glide"), int(total_frames * 0.80))
    f_stop = max(90, min(total_frames - 220, f_stop))
    f_go = max(f_stop + 90, min(total_frames - 60, f_go))

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": f_stop - 8, "p0": (sw_x, 5.5, sw_z), "p1": (sw_x, 18.5, sw_z), "mode": "walk"},
        {"f0": f_stop - 7, "f1": f_go - 1, "p0": (sw_x, 18.5, sw_z), "p1": (sw_x, 18.5, sw_z), "mode": "idle_relaxed", "yaw_override": -0.35},
        {"f0": f_go, "f1": min(total_frames, f_go + 190), "p0": (sw_x, 18.5, sw_z), "p1": (sw_x, 32.0, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_go + 191), "f1": total_frames, "p0": (sw_x, 32.0, sw_z), "p1": (sw_x, 32.0, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.04, 0.0), (f_stop, 0.06, -0.10), (f_go, 0.04, 0.0), (total_frames, 0.04, 0.0)])

    mx_sw = sw_x - 0.85
    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1, "f1": f_stop - 4, "p0": (mx_sw, 4.2, sw_z), "p1": (mx_sw, 17.2, sw_z), "mode": "walk"},
        {"f0": f_stop - 3, "f1": f_go + 8, "p0": (mx_sw, 17.2, sw_z), "p1": (mx_sw, 17.2, sw_z), "mode": "talk_casual", "yaw_override": -0.45},
        {"f0": f_go + 9, "f1": min(total_frames, f_go + 205), "p0": (mx_sw, 17.2, sw_z), "p1": (mx_sw, 30.8, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_go + 206), "f1": total_frames, "p0": (mx_sw, 30.8, sw_z), "p1": (mx_sw, 30.8, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=7, cadence_mult=0.95, head_keys=[(1, 0.04, 0.0), (total_frames, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, leo, ual, total_frames, [
        {"f0": 1, "f1": f_stop + 18, "p0": (sw_x, 12.0, sw_z), "p1": (sw_x, 26.0, sw_z), "mode": "walk"},
        {"f0": f_stop + 19, "f1": f_go - 16, "p0": (sw_x, 26.0, sw_z), "p1": (sw_x, 26.0, sw_z), "mode": "idle_relaxed", "yaw_override": math.pi * 0.92},
        {"f0": f_go - 15, "f1": min(total_frames, f_go + 180), "p0": (sw_x, 26.0, sw_z), "p1": (sw_x, 38.0, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_go + 181), "f1": total_frames, "p0": (sw_x, 38.0, sw_z), "p1": (sw_x, 38.0, sw_z), "mode": "idle_relaxed", "yaw_override": 0.0},
    ], phase_frames=12, cadence_mult=1.06, head_keys=[(1, 0.04, 0.0), (total_frames, 0.04, 0.0)])

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sw_z
    cx = sw_x + 4.6
    presets = {
        "wide_ave":  {"lens": 24.0, "loc_start": [-1.8, -8.5, z + 9.6],   "loc_end": [-2.8, 1.5, z + 3.4],    "tgt_start": [-2.5, 18.0, z + 2.4], "tgt_end": [sw_x, 12.0, z + 1.4]},
        "cu_maya":   {"lens": 44.0, "loc_start": [mx_sw + 2.2, 18.8, z + 1.50], "loc_end": [mx_sw + 2.0, 18.6, z + 1.50], "tgt_start": [mx_sw, 17.2, z + 1.48], "tgt_end": [mx_sw, 17.2, z + 1.48]},
        "cu_hero":   {"lens": 42.0, "loc_start": [sw_x + 2.4, 20.1, z + 1.58],  "loc_end": [sw_x + 2.2, 19.9, z + 1.58],  "tgt_start": [sw_x, 18.5, z + 1.62],  "tgt_end": [sw_x, 18.5, z + 1.62]},
        "cycle_a":   {"lens": 30.0, "loc_start": [cx - 0.8, 20.5, z + 1.65],    "loc_end": [cx - 1.1, 19.5, z + 1.70],    "tgt_start": [sw_x, 18.5, z + 1.60],  "tgt_end": [sw_x, 18.5, z + 1.65]},
        "cycle_b":   {"lens": 26.0, "loc_start": [cx, 16.5, z + 1.45],          "loc_end": [cx, 17.5, z + 1.95],          "tgt_start": [sw_x, 18.5, z + 1.70],  "tgt_end": [sw_x, 18.5, z + 2.05]},
        "cycle_c":   {"lens": 34.0, "loc_start": [cx - 1.4, 21.8, z + 1.52],    "loc_end": [cx - 1.2, 21.2, z + 1.58],    "tgt_start": [sw_x, 18.5, z + 1.60],  "tgt_end": [sw_x, 18.5, z + 1.66]},
        "track_ave": {"lens": 28.0, "loc_start": [cx, 20.5, z + 1.55],          "loc_end": [cx, 35.0, z + 1.65],          "tgt_start": [sw_x, 19.5, z + 1.45],  "tgt_end": [sw_x, 32.0, z + 1.45]},
        "wide":      {"lens": 22.0, "loc_start": [-2.0, 22.0, z + 3.6],         "loc_end": [-0.8, 13.0, z + 9.2],         "tgt_start": [sw_x + 2.5, 36.0, z + 3.2], "tgt_end": [0.0, 50.0, z + 6.4]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]] + leo["meshes"] + [leo["arm"]] + live_cars + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.8, 0.0, 0.25)), cast_arms=[hero["arm"], maya["arm"], leo["arm"]])
    qa_pick = [(0, min(total_frames, shots[0]["start"] + 20)), (min(len(shots) - 1, 3), min(total_frames, shots[min(len(shots) - 1, 3)]["start"] + 12)), (min(len(shots) - 1, 6), min(total_frames, shots[min(len(shots) - 1, 6)]["start"] + 12)), (len(shots) - 1, max(1, total_frames - 30))]
    return {"set": "ep05_mainave_cycles", "frames": total_frames, "sw_x": sw_x, "sw_z": sw_z, "ld": ld, "nudges": nudges}, shots, qa_pick


def build_set_ep05_school_showdown(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(25.0, -23.0), active_radius=85.0, skyline_radius=190.0, keep_cars_count=0,
    )
    sc = bpy.context.scene
    sch_z = probe_floor_z(sc, [], 27.4, -21.4, z_top=2.5, default_z=0.204)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep05_spawn_cast(sc, assets_dir, repo_dir, ["Hero", "Maya", "Leo", "Coach"])
    hero, maya, leo, coach = cast["Hero"], cast["Maya"], cast["Leo"], cast["Coach"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_04_school_showdown", {})
    _ep05_bind_synced_faces(cast, face_glb, sync_set, {"Hero": "smug", "Maya": "sparkle_joy", "Leo": "smug", "Coach": "smug"})

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": 90, "p0": (22.0, -21.4, sch_z), "p1": (27.4, -21.4, sch_z), "mode": "walk"},
        {"f0": 91, "f1": total_frames, "p0": (27.4, -21.4, sch_z), "p1": (27.4, -21.4, sch_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.04, 0.0), (total_frames, 0.06, 0.0)])

    core.animate_character_natural_18fps(sc, maya, ual, total_frames, [
        {"f0": 1, "f1": 102, "p0": (20.5, -22.6, sch_z), "p1": (25.2, -22.6, sch_z), "mode": "walk"},
        {"f0": 103, "f1": total_frames, "p0": (25.2, -22.6, sch_z), "p1": (25.2, -22.6, sch_z), "mode": "talk_casual", "yaw_override": -1.2},
    ], phase_frames=6, cadence_mult=0.95, head_keys=[(1, 0.04, 0.0), (total_frames, 0.06, 0.0)])

    core.animate_character_natural_18fps(sc, leo, ual, total_frames, [
        {"f0": 1, "f1": total_frames, "p0": (29.4, -20.2, sch_z), "p1": (29.4, -20.2, sch_z), "mode": "talk_casual", "yaw_override": 1.9},
    ], phase_frames=11, cadence_mult=1.04, head_keys=[(1, 0.04, 0.0), (total_frames, 0.04, 0.0)])

    core.animate_character_natural_18fps(sc, coach, ual, total_frames, [
        {"f0": 1, "f1": total_frames, "p0": (29.6, -22.4, sch_z), "p1": (29.6, -22.4, sch_z), "mode": "talk_casual", "yaw_override": 1.25},
    ], phase_frames=3, cadence_mult=0.97, head_keys=[(1, 0.04, 0.0), (total_frames, 0.04, 0.0)])

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    z = sch_z
    presets = {
        "cu_coach":         {"lens": 44.0, "loc_start": [27.4, -20.8, z + 1.50], "loc_end": [27.6, -21.0, z + 1.50], "tgt_start": [29.6, -22.4, z + 1.48], "tgt_end": [29.6, -22.4, z + 1.48]},
        "action_courtyard": {"lens": 24.0, "loc_start": [26.8, -14.0, z + 2.00], "loc_end": [27.8, -14.6, z + 2.65], "tgt_start": [27.4, -21.4, z + 1.65], "tgt_end": [27.4, -21.4, z + 2.40]},
        "cu_hero":          {"lens": 40.0, "loc_start": [27.4, -18.8, z + 1.65], "loc_end": [27.2, -18.6, z + 1.75], "tgt_start": [27.4, -21.4, z + 1.70], "tgt_end": [27.4, -21.4, z + 1.75]},
        "cu_leo":           {"lens": 44.0, "loc_start": [27.6, -18.6, z + 1.50], "loc_end": [27.8, -18.8, z + 1.50], "tgt_start": [29.4, -20.2, z + 1.48], "tgt_end": [29.4, -20.2, z + 1.48]},
        "crane_finale":     {"lens": 22.0, "loc_start": [26.5, -14.2, z + 2.40], "loc_end": [17.0, -7.5, z + 9.20],  "tgt_start": [27.4, -21.4, z + 1.85], "tgt_end": [27.6, -25.0, z + 4.20]},
        "wide":             {"lens": 24.0, "loc_start": [22.0, -13.0, z + 3.60], "loc_end": [26.0, -14.8, z + 2.10], "tgt_start": [27.4, -21.4, z + 1.60], "tgt_end": [27.4, -21.4, z + 1.50]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + maya["meshes"] + [maya["arm"]] + leo["meshes"] + [leo["arm"]] + coach["meshes"] + [coach["arm"]] + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, 0.8, 0.25)), cast_arms=[hero["arm"], maya["arm"], leo["arm"], coach["arm"]])
    qa_pick = [(0, min(total_frames, shots[0]["start"] + 20)), (min(len(shots) - 1, 3), min(total_frames, shots[min(len(shots) - 1, 3)]["start"] + 15)), (min(len(shots) - 1, 5), min(total_frames, shots[min(len(shots) - 1, 5)]["start"] + 15)), (len(shots) - 1, max(1, total_frames - 30))]
    return {"set": "ep05_school_showdown", "frames": total_frames, "sch_z": round(sch_z, 3), "ld": ld, "nudges": nudges}, shots, qa_pick



# ==============================================================================
# EP06 FULL REA BUILDERS ("LEVEL 900"): UNIVERSAL MORPHING + SHADOWS +
# SELECTIVE DOF + LENS FLARE + DREAMY BLOOM + POWER SHOCKWAVE RINGS
# ==============================================================================

def _ep06_spawn_cast(sc, assets_dir: Path, repo_dir: Path, roles: list[str]) -> dict:
    cast = {}
    if "Hero" in roles:
        cast["Hero"] = core.load_assembled_character(sc, assets_dir, repo_dir, "Hero", "hero", "male")
    if "Sami" in roles:
        ch = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Sami", "m_06_knit_winter_v6_humanrig.glb", "male",
            hair_style="hair_curly_afro", hair_tint_rgb=(0.45, 0.25, 0.14),
        )
        rea_ld.apply_universal_character_morph(ch, build="slim", scale_h=0.98, outfit_tint_rgb=(0.16, 0.68, 0.34))
        cast["Sami"] = ch
    if "Grandpa" in roles:
        ch = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Grandpa", "m_05_oxford_smart_v6_humanrig.glb", "male",
            hair_style="hair_swept_bangs", hair_tint_rgb=(0.82, 0.84, 0.88), glasses_type="glasses_round",
        )
        rea_ld.apply_universal_character_morph(ch, build="short_round", scale_h=0.95, outfit_tint_rgb=(0.24, 0.44, 0.78))
        cast["Grandpa"] = ch
    if "Titan" in roles:
        ch = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Titan", "m_07_athletic_track_v6_humanrig.glb", "male",
            hair_style="hair_spiky", hair_tint_rgb=(0.20, 0.14, 0.12),
        )
        rea_ld.apply_universal_character_morph(ch, build="buff_broad", scale_h=1.10, outfit_tint_rgb=(0.18, 0.34, 0.88))
        cast["Titan"] = ch
    if "Teacher" in roles:
        ch = core.load_assembled_character(
            sc, assets_dir, repo_dir, "Teacher", "m_05_oxford_smart_v6_humanrig.glb", "male",
            hair_style="hair_swept_bangs", hair_tint_rgb=(0.15, 0.13, 0.16), glasses_type="glasses_rect",
        )
        rea_ld.apply_universal_character_morph(ch, build="standard", scale_h=1.02, outfit_tint_rgb=(0.68, 0.18, 0.22))
        cast["Teacher"] = ch
    return cast


def _ep06_bind_faces(cast: dict, face_glb: Path, sync_set: dict, defaults: dict):
    cues = sync_set.get("cues") or []
    for role, ch in cast.items():
        by_f = {1: defaults.get(role, "neutral")}
        for c in cues:
            if c.get("actor") == role and c.get("expr"):
                by_f[max(1, int(c["frame"]))] = c["expr"]
        core.bind_locked_face_engine(ch["meshes"], face_glb, "male", sorted(by_f.items()), role_tag=role)


def build_set_ep06_bedroom_lvl900(assets_dir: Path, repo_dir: Path, total_frames: int):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    setup_bright_sky_and_sun(sc, sun_rot=(48, 22, 34), sun_energy=2.75)
    bpy.ops.import_scene.gltf(filepath=str(assets_dir / "hero_apartment_p2_closeup.glb"))
    bpy.context.view_layer.update()

    ad = bpy.data.lights.new("EP06_BedSunFill", type="AREA")
    ad.energy = 135.0
    ad.size = 3.2
    ad.color = (1.0, 0.95, 0.86)
    ao = bpy.data.objects.new("EP06_BedSunFill", ad)
    ao.location = Vector((-16.0, -21.6, 5.7))
    sc.collection.objects.link(ao)

    floor_z = probe_floor_z(sc, [], -16.2, -21.6, z_top=4.8, default_z=3.68)
    room_mn, room_mx = probe_interior_room_bounds(sc, [], (-16.0, -21.8, floor_z + 1.42), pad=0.45)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep06_spawn_cast(sc, assets_dir, repo_dir, ["Hero"])
    hero = cast["Hero"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_01_bedroom_lvl900", {})
    _ep06_bind_faces(cast, face_glb, sync_set, {"Hero": "wide_panic"})

    h0, h1 = (-16.5, -21.3, floor_z), (-15.7, -22.1, floor_z)
    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": int(total_frames * 0.72), "p0": h0, "p1": h0, "mode": "react_shock", "yaw_override": -math.pi * 0.48},
        {"f0": int(total_frames * 0.72) + 1, "f1": int(total_frames * 0.88), "p0": h0, "p1": h1, "mode": "walk"},
        {"f0": int(total_frames * 0.88) + 1, "f1": total_frames, "p0": h1, "p1": h1, "mode": "talk_casual", "yaw_override": -math.pi * 0.60},
    ], phase_frames=0, cadence_mult=1.00, head_keys=[(1, 0.06, 0.0), (int(total_frames * 0.5), 0.04, -0.10), (total_frames, 0.04, 0.0)])

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    rea_ld.apply_rea_cinema_lookdev(sc)
    z = floor_z
    presets = {
        "wide_to_hero": {"lens": 25.0, "dof_mode": "deep_crisp",   "loc_start": [-14.8, -22.9, z + 1.56], "loc_end": [-15.1, -22.6, z + 1.50], "tgt_start": [-16.6, -21.2, z + 1.32], "tgt_end": [-16.5, -21.3, z + 1.40]},
        "cu_hero":      {"lens": 42.0, "dof_mode": "shallow_blur", "loc_start": [-15.1, -22.4, z + 1.52], "loc_end": [-15.3, -22.2, z + 1.52], "tgt_start": [-16.5, -21.3, z + 1.52], "tgt_end": [-16.5, -21.3, z + 1.54]},
        "duo_2shot":    {"lens": 26.0, "dof_mode": "deep_crisp",   "loc_start": [-17.0, -22.8, z + 1.54], "loc_end": [-16.6, -22.5, z + 1.54], "tgt_start": [-15.9, -21.9, z + 1.44], "tgt_end": [-15.7, -22.1, z + 1.46]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, 0.0, 0.0)), clamp_bounds=(room_mn, room_mx), cast_arms=[hero["arm"]])
    qa_pick = [(0, 25), (min(len(shots)-1, 1), min(total_frames, shots[min(len(shots)-1, 1)]["start"]+15)), (min(len(shots)-1, 3), min(total_frames, shots[min(len(shots)-1, 3)]["start"]+12)), (len(shots)-1, max(1, total_frames-30))]
    return {"set": "ep06_bedroom_lvl900", "frames": total_frames, "rea": True, "ld": ld, "nudges": nudges}, shots, qa_pick


def build_set_ep06_street_crowd_chase(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(-18.0, -26.0), active_radius=85.0, skyline_radius=190.0, keep_cars_count=2,
    )
    sc = bpy.context.scene
    cars = nbhd["cars"]
    road_z = probe_floor_z(sc, cars, -3.0, -26.0, z_top=2.0, default_z=0.06)
    sw_z = probe_floor_z(sc, cars, -9.5, -25.0, z_top=2.0, default_z=0.18)

    for car, (lx, rz, keys) in zip(cars, [
        (-3.2, math.pi, [(1, 14.0), (450, -68.0), (451, 20.0), (960, -68.0), (961, 18.0), (total_frames, -58.0)]),
        ( 3.2, 0.0,     [(1, -66.0), (520, 22.0), (521, -66.0), (1080, 22.0), (1081, -62.0), (total_frames, 14.0)]),
    ]):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=min(total_frames, fr))
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep06_spawn_cast(sc, assets_dir, repo_dir, ["Hero", "Grandpa", "Sami"])
    hero, gpa, sami = cast["Hero"], cast["Grandpa"], cast["Sami"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_02_street_crowd_chase", {})
    _ep06_bind_faces(cast, face_glb, sync_set, {"Hero": "skeptical", "Grandpa": "laugh", "Sami": "shock"})

    f_wave = next((int(c["frame"]) for c in (sync_set.get("cues") or []) if c.get("word") == "shockwave"), int(total_frames * 0.62))
    f_wave = max(140, min(total_frames - 140, f_wave))

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": 100, "p0": (-9.5, -28.0, sw_z), "p1": (-9.5, -24.5, sw_z), "mode": "walk"},
        {"f0": 101, "f1": f_wave + 24, "p0": (-9.5, -24.5, sw_z), "p1": (-9.5, -24.5, sw_z), "mode": "talk_casual", "yaw_override": -0.15},
        {"f0": f_wave + 25, "f1": min(total_frames, f_wave + 220), "p0": (-9.5, -24.5, sw_z), "p1": (-9.5, -11.0, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_wave + 221), "f1": total_frames, "p0": (-9.5, -11.0, sw_z), "p1": (-9.5, -11.0, sw_z), "mode": "idle_relaxed", "yaw_override": math.pi},
    ], phase_frames=0, cadence_mult=1.00)

    core.animate_character_natural_18fps(sc, gpa, ual, total_frames, [
        {"f0": 1, "f1": f_wave + 15, "p0": (-10.1, -29.8, sw_z), "p1": (-10.1, -26.4, sw_z), "mode": "walk"},
        {"f0": f_wave + 16, "f1": min(total_frames, f_wave + 240), "p0": (-10.1, -26.4, sw_z), "p1": (-10.1, -13.2, sw_z), "mode": "walk"},
        {"f0": min(total_frames, f_wave + 241), "f1": total_frames, "p0": (-10.1, -13.2, sw_z), "p1": (-10.1, -13.2, sw_z), "mode": "talk_casual", "yaw_override": math.pi},
    ], phase_frames=6, cadence_mult=1.06)

    core.animate_character_natural_18fps(sc, sami, ual, total_frames, [
        {"f0": 1, "f1": total_frames, "p0": (-10.3, -21.5, sw_z), "p1": (-10.3, -21.5, sw_z), "mode": "listen_engaged", "yaw_override": 0.2},
    ], phase_frames=11, cadence_mult=0.96)

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    wave_ring = rea_ld.spawn_power_shockwave_ring(sc, hero["col"], (-9.5, -24.5, sw_z + 0.95), f_wave, total_frames, color_rgb=(1.0, 0.85, 0.16), tag="StreetShockwave")
    extra.append(wave_ring)

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    rea_ld.apply_rea_cinema_lookdev(sc)
    z = sw_z
    presets = {
        "wide_street": {"lens": 24.0, "dof_mode": "deep_crisp",   "loc_start": [2.2, -19.0, z + 4.4],  "loc_end": [-2.2, -22.0, z + 2.2], "tgt_start": [-11.0, -25.5, z + 2.2], "tgt_end": [-9.6, -24.5, z + 1.5]},
        "cu_grandpa":  {"lens": 44.0, "dof_mode": "shallow_blur", "loc_start": [-7.9, -25.0, z + 1.45],"loc_end": [-8.1, -25.2, z + 1.45],"tgt_start": [-10.1, -26.4, z + 1.38], "tgt_end": [-10.1, -26.4, z + 1.38]},
        "action_med":  {"lens": 26.0, "dof_mode": "deep_crisp",   "loc_start": [-4.6, -22.5, z + 1.75],"loc_end": [-4.4, -23.5, z + 2.15],"tgt_start": [-9.5, -24.5, z + 1.65],  "tgt_end": [-9.5, -24.5, z + 2.05]},
        "track_chase": {"lens": 28.0, "dof_mode": "deep_crisp",   "loc_start": [-4.6, -21.0, z + 1.65],"loc_end": [-4.6, -9.5, z + 1.65], "tgt_start": [-9.6, -23.8, z + 1.45],  "tgt_end": [-9.6, -11.8, z + 1.45]},
        "wide":        {"lens": 22.0, "dof_mode": "deep_crisp",   "loc_start": [-3.0, -17.0, z + 2.8], "loc_end": [2.2, -12.0, z + 6.4],  "tgt_start": [-10.0, -21.0, z + 2.2],  "tgt_end": [-12.0, -24.0, z + 3.4]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + gpa["meshes"] + [gpa["arm"]] + sami["meshes"] + [sami["arm"]] + cars + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.7, 0.0, 0.25)), cast_arms=[hero["arm"], gpa["arm"], sami["arm"]])
    qa_pick = [(0, 25), (min(len(shots)-1, 1), min(total_frames, shots[min(len(shots)-1, 1)]["start"]+15)), (min(len(shots)-1, 3), min(total_frames, f_wave + 4)), (len(shots)-1, max(1, total_frames-30))]
    return {"set": "ep06_street_crowd_chase", "frames": total_frames, "rea": True, "ld": ld, "nudges": nudges}, shots, qa_pick


def build_set_ep06_mainave_fame(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(0.0, 20.0), active_radius=85.0, skyline_radius=190.0, keep_cars_count=4,
    )
    sc = bpy.context.scene
    live_cars = nbhd["cars"]
    road_z = probe_floor_z(sc, live_cars, -3.0, 14.0, z_top=1.50, default_z=0.06)
    sw_x, sw_z = scan_clear_lane_x(sc, live_cars, -10.6, -8.1, 4.0, 34.0, road_z + 0.06, 0.35, prefer_x=-9.2)

    for car, (lx, rz, keys) in zip(live_cars, [
        (-3.2, math.pi, [(1, 95.0),  (480, -45.0), (481, 98.0),  (1050, -45.0), (1051, 100.0), (total_frames, -30.0)]),
        ( 3.2, 0.0,     [(1, -32.0), (450, 102.0), (451, -38.0), (1020, 108.0), (1021, -34.0), (total_frames, 106.0)]),
        (-1.3, math.pi, [(1, 118.0), (660, -42.0), (661, 115.0), (total_frames, 8.0)]),
        ( 1.3, 0.0,     [(1, -58.0), (620, 108.0), (621, -52.0), (total_frames, 114.0)]),
    ]):
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=min(total_frames, fr))
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep06_spawn_cast(sc, assets_dir, repo_dir, ["Hero", "Sami"])
    hero, sami = cast["Hero"], cast["Sami"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_03_mainave_fame", {})
    _ep06_bind_faces(cast, face_glb, sync_set, {"Hero": "neutral", "Sami": "sad_quiet"})

    f_meet = next((int(c["frame"]) for c in (sync_set.get("cues") or []) if c.get("actor") == "Sami"), int(total_frames * 0.36))
    f_meet = max(90, min(total_frames - 180, f_meet))
    sx = sw_x - 0.85

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": f_meet, "p0": (sw_x, 5.5, sw_z), "p1": (sw_x, 18.5, sw_z), "mode": "walk"},
        {"f0": f_meet + 1, "f1": total_frames, "p0": (sw_x, 18.5, sw_z), "p1": (sw_x, 18.5, sw_z), "mode": "idle_relaxed", "yaw_override": -0.42},
    ], phase_frames=0, cadence_mult=1.00)

    core.animate_character_natural_18fps(sc, sami, ual, total_frames, [
        {"f0": 1, "f1": f_meet + 10, "p0": (sx, 12.0, sw_z), "p1": (sx, 20.2, sw_z), "mode": "walk"},
        {"f0": f_meet + 11, "f1": total_frames, "p0": (sx, 20.2, sw_z), "p1": (sx, 20.2, sw_z), "mode": "talk_casual", "yaw_override": math.pi * 0.72},
    ], phase_frames=8, cadence_mult=0.94)

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    rea_ld.apply_rea_cinema_lookdev(sc)
    z = sw_z
    cx = sw_x + 4.6
    presets = {
        "wide_ave":  {"lens": 24.0, "dof_mode": "deep_crisp",   "loc_start": [-1.8, -8.5, z + 9.6],     "loc_end": [-2.8, 1.5, z + 3.4],    "tgt_start": [-2.5, 18.0, z + 2.4], "tgt_end": [sw_x, 12.0, z + 1.4]},
        "cu_hero":   {"lens": 44.0, "dof_mode": "shallow_blur", "loc_start": [sw_x + 2.4, 20.1, z + 1.58], "loc_end": [sw_x + 2.2, 19.9, z + 1.58], "tgt_start": [sw_x, 18.5, z + 1.60], "tgt_end": [sw_x, 18.5, z + 1.62]},
        "cu_sami":   {"lens": 44.0, "dof_mode": "shallow_blur", "loc_start": [sx + 2.3, 18.6, z + 1.50],   "loc_end": [sx + 2.1, 18.8, z + 1.50],   "tgt_start": [sx, 20.2, z + 1.48],   "tgt_end": [sx, 20.2, z + 1.48]},
        "track_ave": {"lens": 26.0, "dof_mode": "deep_crisp",   "loc_start": [cx, 16.5, z + 1.65],         "loc_end": [cx + 0.8, 23.0, z + 2.4],    "tgt_start": [sw_x, 19.2, z + 1.50], "tgt_end": [sw_x, 19.5, z + 1.60]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + sami["meshes"] + [sami["arm"]] + live_cars + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.8, 0.0, 0.25)), cast_arms=[hero["arm"], sami["arm"]])
    qa_pick = [(0, 25), (min(len(shots)-1, 1), min(total_frames, shots[min(len(shots)-1, 1)]["start"]+15)), (min(len(shots)-1, 3), min(total_frames, shots[min(len(shots)-1, 3)]["start"]+15)), (len(shots)-1, max(1, total_frames-30))]
    return {"set": "ep06_mainave_fame", "frames": total_frames, "rea": True, "ld": ld, "nudges": nudges}, shots, qa_pick


def build_set_ep06_school_climax(assets_dir: Path, repo_dir: Path, total_frames: int):
    nbhd = core.extract_live_city_neighborhood(
        assets_dir / "stryga_atp_city_master_v8_studio.blend",
        focus_xy=(25.0, -23.0), active_radius=85.0, skyline_radius=190.0, keep_cars_count=0,
    )
    sc = bpy.context.scene
    sch_z = probe_floor_z(sc, [], 27.4, -21.4, z_top=2.5, default_z=0.204)

    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    face_glb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    cast = _ep06_spawn_cast(sc, assets_dir, repo_dir, ["Hero", "Sami", "Titan", "Teacher"])
    hero, sami, titan, teacher = cast["Hero"], cast["Sami"], cast["Titan"], cast["Teacher"]

    sync_set = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get("set_04_school_climax", {})
    _ep06_bind_faces(cast, face_glb, sync_set, {"Hero": "smug", "Sami": "neutral", "Titan": "laugh", "Teacher": "skeptical"})

    f_exp = next((int(c["frame"]) for c in (sync_set.get("cues") or []) if c.get("word") == "explodes"), int(total_frames * 0.48))
    f_exp = max(100, min(total_frames - 100, f_exp))

    core.animate_character_natural_18fps(sc, hero, ual, total_frames, [
        {"f0": 1, "f1": 90, "p0": (22.0, -21.4, sch_z), "p1": (27.4, -21.4, sch_z), "mode": "walk"},
        {"f0": 91, "f1": total_frames, "p0": (27.4, -21.4, sch_z), "p1": (27.4, -21.4, sch_z), "mode": "idle_relaxed", "yaw_override": -math.pi * 0.5},
    ], phase_frames=0, cadence_mult=1.00)

    core.animate_character_natural_18fps(sc, sami, ual, total_frames, [
        {"f0": 1, "f1": total_frames, "p0": (25.2, -22.6, sch_z), "p1": (25.2, -22.6, sch_z), "mode": "listen_engaged", "yaw_override": -1.2},
    ], phase_frames=5, cadence_mult=0.95)

    core.animate_character_natural_18fps(sc, titan, ual, total_frames, [
        {"f0": 1, "f1": total_frames, "p0": (29.5, -20.2, sch_z), "p1": (29.5, -20.2, sch_z), "mode": "talk_casual", "yaw_override": 1.85},
    ], phase_frames=10, cadence_mult=1.04)

    core.animate_character_natural_18fps(sc, teacher, ual, total_frames, [
        {"f0": 1, "f1": total_frames, "p0": (29.6, -22.4, sch_z), "p1": (29.6, -22.4, sch_z), "mode": "talk_casual", "yaw_override": 1.25},
    ], phase_frames=3, cadence_mult=0.97)

    extra = _ep05_apply_word_physics_and_badges(sc, cast, sync_set, total_frames)
    wave_ring = rea_ld.spawn_power_shockwave_ring(sc, hero["col"], (27.4, -21.4, sch_z + 1.05), f_exp, total_frames, color_rgb=(1.0, 0.90, 0.25), tag="Climax999Wave")
    extra.append(wave_ring)

    ld = core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=False)
    rea_ld.apply_rea_cinema_lookdev(sc)
    z = sch_z
    presets = {
        "wide":             {"lens": 24.0, "dof_mode": "deep_crisp",   "loc_start": [22.0, -13.0, z + 3.60], "loc_end": [26.0, -14.8, z + 2.10], "tgt_start": [27.4, -21.4, z + 1.60], "tgt_end": [27.4, -21.4, z + 1.50]},
        "cu_teacher":       {"lens": 44.0, "dof_mode": "shallow_blur", "loc_start": [27.4, -20.8, z + 1.50], "loc_end": [27.6, -21.0, z + 1.50], "tgt_start": [29.6, -22.4, z + 1.48], "tgt_end": [29.6, -22.4, z + 1.48]},
        "cu_titan":         {"lens": 42.0, "dof_mode": "shallow_blur", "loc_start": [27.2, -18.2, z + 1.65], "loc_end": [27.4, -18.4, z + 1.65], "tgt_start": [29.5, -20.2, z + 1.68], "tgt_end": [29.5, -20.2, z + 1.68]},
        "cu_hero":          {"lens": 44.0, "dof_mode": "shallow_blur", "loc_start": [27.4, -18.8, z + 1.65], "loc_end": [27.2, -18.6, z + 1.75], "tgt_start": [27.4, -21.4, z + 1.70], "tgt_end": [27.4, -21.4, z + 1.75]},
        "action_courtyard": {"lens": 24.0, "dof_mode": "deep_crisp",   "loc_start": [26.8, -14.0, z + 2.00], "loc_end": [27.8, -14.6, z + 2.65], "tgt_start": [27.4, -21.4, z + 1.65], "tgt_end": [27.4, -21.4, z + 2.40]},
        "crane_finale":     {"lens": 22.0, "dof_mode": "deep_crisp",   "loc_start": [26.5, -14.2, z + 2.40], "loc_end": [17.0, -7.5, z + 9.20],  "tgt_start": [27.4, -21.4, z + 1.85], "tgt_end": [27.6, -25.0, z + 4.20]},
    }
    shots = _ep05_build_synced_shots(sync_set, total_frames, presets)
    dyn = hero["meshes"] + [hero["arm"]] + sami["meshes"] + [sami["arm"]] + titan["meshes"] + [titan["arm"]] + teacher["meshes"] + [teacher["arm"]] + extra
    nudges = verify_shots_bidirectional_los(sc, shots, dyn, prefer_nudge=Vector((0.0, 0.8, 0.25)), cast_arms=[hero["arm"], sami["arm"], titan["arm"], teacher["arm"]])
    qa_pick = [(0, 25), (min(len(shots)-1, 2), min(total_frames, shots[min(len(shots)-1, 2)]["start"]+15)), (min(len(shots)-1, 4), min(total_frames, f_exp + 5)), (len(shots)-1, max(1, total_frames-30))]
    return {"set": "ep06_school_climax", "frames": total_frames, "rea": True, "ld": ld, "nudges": nudges}, shots, qa_pick

ACTIVE_AUDIO_SYNC = {}


def main():
    t0 = time.time()
    args = parse_args()
    ep = json.loads(Path(args.episode).read_text(encoding="utf-8"))
    set_cfg = next(s for s in ep["sets"] if s["set_id"] == args.set_id)
    fps = int(ep["fps"])
    global ACTIVE_AUDIO_SYNC
    if args.audio_sync and Path(args.audio_sync).exists():
        ACTIVE_AUDIO_SYNC = json.loads(Path(args.audio_sync).read_text(encoding="utf-8"))
    set_sync = (ACTIVE_AUDIO_SYNC.get("sets") or {}).get(args.set_id, {})
    total_frames = int(set_sync.get("frames") or set_cfg["frames"])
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
        "ep04_live_central_park": build_set_ep04_live_central_park,
        "ep04_live_waterfront_pier": build_set_ep04_live_waterfront_pier,
        "ep04_live_uptown_towers": build_set_ep04_live_uptown_towers,
        "ep04_live_boxing_arena": build_set_ep04_live_boxing_arena,
        "ep05_bedroom_gravity": build_set_ep05_bedroom_gravity,
        "ep05_street_pursuit": build_set_ep05_street_pursuit,
        "ep05_mainave_cycles": build_set_ep05_mainave_cycles,
        "ep05_school_showdown": build_set_ep05_school_showdown,
        "ep06_bedroom_lvl900": build_set_ep06_bedroom_lvl900,
        "ep06_street_crowd_chase": build_set_ep06_street_crowd_chase,
        "ep06_mainave_fame": build_set_ep06_mainave_fame,
        "ep06_school_climax": build_set_ep06_school_climax,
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
    if info.get("rea"):
        rea_ld.apply_shot_dof_keyframes(bpy.context.scene, shots)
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
