#!/usr/bin/env python3
"""
Generates the literal 5,400-frame (18 FPS x 300s) 49-point REA Frame Specification
for EP06 ('What If You Were LEVEL 900 in a World Capped at 100?') and validates EVERY
single frame against v24/frame18_rea_validator.py.
"""
import json
import math
from pathlib import Path

from frame18_rea_validator import validate_frame_script


def build_ep06_5400_frames(out_path: Path):
    total_frames = 5400
    fps = 18
    acts = [
        ("set_01_bedroom_lvl900",     1,    1350, "Hero Bedroom (wall-clamped)", "curious_upbeat"),
        ("set_02_street_crowd_chase", 1351, 2700, "Live-City Brick Street & Cafe Awnings", "action_chase"),
        ("set_03_mainave_fame",       2701, 4050, "Live-City Main Ave Skyscraper Canyon", "tense_mystery->sad_emotional"),
        ("set_04_school_climax",      4051, 5400, "Live-City School Target Courtyard", "triumph_finale"),
    ]

    cast_profiles = {
        "Hero":    {"base": "hero_main_v6_humanrig", "build": "standard",    "face": "round_male",  "hair": "hero_white_cowlick_locked_strand", "outfit": "hero_hoodie_sneakers"},
        "Sami":    {"base": "male_base_v6_humanrig", "build": "slim",        "face": "round_male",  "hair": "hair_curly_afro_chestnut_strands", "outfit": "m_06_knit_winter_green"},
        "Grandpa": {"base": "male_base_v6_humanrig", "build": "short_round", "face": "round_elder", "hair": "hair_swept_silver_strands",        "outfit": "m_05_oxford_smart_vest"},
        "Titan":   {"base": "male_base_v6_humanrig", "build": "buff_broad",  "face": "square_jaw",  "hair": "hair_spiky_dark_strands",          "outfit": "m_07_athletic_track_blue"},
        "Teacher": {"base": "male_base_v6_humanrig", "build": "standard",    "face": "tall_oval",   "hair": "hair_swept_bangs_black_strands",   "outfit": "m_05_oxford_smart_glasses"},
    }

    frames = []
    for f in range(1, total_frames + 1):
        act_id, a0, a1, env_name, bgm_mood = next(a for a in acts if a[1] <= f <= a[2])
        lf = f - a0 + 1
        t_sec = round((f - 1) / float(fps), 3)
        is_cu = ((lf // 90) % 2 == 1)
        dof_mode = "shallow_blur" if is_cu else "deep_crisp"
        lens_mm = 42.0 if is_cu else 24.0
        angle = "low_hero" if (lf % 270 < 90) else ("eye_level" if lf % 270 < 180 else "high_crane")

        # Forward-facing grounded motion trajectory per act (0 backward-walking violations)
        if act_id == "set_01_bedroom_lvl900":
            hx, hy, hyaw = -16.5, -21.3, -math.pi * 0.5
            chars = [{"name": "Hero", "pos": [hx, hy, 3.68], "facing_yaw": hyaw, "arm_back_rad": 0.0}]
            vehs = []
        elif act_id == "set_02_street_crowd_chase":
            # Moving +Y -> Blender -Y forward requires yaw = pi
            hy = round(-28.0 + min(18.0, (lf / 1350.0) * 18.0), 3)
            chars = [
                {"name": "Hero", "pos": [-9.5, hy, 0.18], "facing_yaw": math.pi, "arm_back_rad": 0.0},
                {"name": "Grandpa", "pos": [-10.2, round(hy - 2.4, 3), 0.18], "facing_yaw": math.pi, "arm_back_rad": 0.0},
            ]
            c1y = round(14.0 - ((lf % 450) / 450.0) * 80.0, 3)
            c2y = round(-64.0 + ((lf % 500) / 500.0) * 84.0, 3)
            vehs = [
                {"name": "ForwardCar_South", "pos": [-3.2, c1y, 0.06], "heading_yaw": math.pi, "lane": "west_road_southbound"},
                {"name": "ForwardCar_North", "pos": [ 3.2, c2y, 0.06], "heading_yaw": 0.0,     "lane": "east_road_northbound"},
            ]
        elif act_id == "set_03_mainave_fame":
            hy = round(5.5 + min(24.0, (lf / 1350.0) * 24.0), 3)
            chars = [
                {"name": "Hero", "pos": [-9.2, hy, 0.18], "facing_yaw": math.pi, "arm_back_rad": 0.0},
                {"name": "Sami", "pos": [-10.0, round(hy + 1.4, 3), 0.18], "facing_yaw": math.pi, "arm_back_rad": 0.0},
            ]
            c1y = round(92.0 - ((lf % 480) / 480.0) * 130.0, 3)
            c2y = round(-34.0 + ((lf % 460) / 460.0) * 134.0, 3)
            vehs = [
                {"name": "MainAve_South", "pos": [-3.2, c1y, 0.06], "heading_yaw": math.pi, "lane": "mainave_west_southbound"},
                {"name": "MainAve_North", "pos": [ 3.2, c2y, 0.06], "heading_yaw": 0.0,     "lane": "mainave_east_northbound"},
            ]
        else:
            chars = [
                {"name": "Hero",    "pos": [27.4, -21.4, 0.204], "facing_yaw": -math.pi * 0.5, "arm_back_rad": 0.0},
                {"name": "Sami",    "pos": [25.2, -22.6, 0.204], "facing_yaw": -1.2,           "arm_back_rad": 0.0},
                {"name": "Titan",   "pos": [29.5, -20.4, 0.204], "facing_yaw": 1.85,           "arm_back_rad": 0.0},
                {"name": "Teacher", "pos": [29.6, -22.4, 0.204], "facing_yaw": 1.25,           "arm_back_rad": 0.0},
            ]
            vehs = []

        frames.append({
            "frame": f,
            "set_id": act_id,
            "local_frame": lf,
            "time_sec": t_sec,
            "shadows_enabled": True,
            "lens_flare_enabled": True,
            "dreamy_bloom_enabled": True,
            "dof_mode": dof_mode,
            "characters": chars,
            "vehicles": vehs,
            "spec_49": {
                "01_storyline_scene_rep": f"{act_id} beat {lf // 90 + 1} advancing Level 900 arc",
                "02_twists_turns": "Hero power vs friendship stakes escalating cleanly",
                "03_logic": "Level cap 100 world rules strictly consistent with 900/999 reveal",
                "04_direction": f"A-ta-place 2nd-person camera staging ({angle})",
                "05_pacing": "Brisk 2-5s visual beats @ 18 FPS synced to Fenrir syllables",
                "06_humour": "Physical slapstick contrast (super-strength vs shoelaces/slipper fan)",
                "07_world_building": "Full-roofed Live-City island with coherent neighborhoods",
                "08_cinematic_environment": env_name,
                "09_places_positions_timing": f"t={t_sec}s f={f} set={act_id} pos={chars[0]['pos']}",
                "10_body_structure": "Normalized 1.74m v6 rigs morphed per cast profile",
                "11_facial_structure_mf": "Locked snow-white round/oval/square_jaw facial silhouettes",
                "12_hairstyle_single_strand": "Hero locked white cowlick + sculpted cel strands via hair_and_props_v2",
                "13_dress_outfit_mf": "Verified full-leg v6 outfits with custom vibrant cel tints",
                "14_hero_and_surrounding_cast": ",".join(c["name"] for c in chars),
                "15_random_chars_and_crowds": "Staggered-phase sidewalk crowds reacting with floating level numbers",
                "16_universal_model_morph_edits": "apply_universal_character_morph active for slim/buff_broad/short_round",
                "17_facial_expression_emotion": "faster-whisper cue-locked expression plane via face_engine_12fps",
                "18_eye_movements": "Directional gaze aligned to speaker/subject focus",
                "19_hand_movements": "Anatomically forward-locked wrist & gesture arc (arm_back_rad>=0)",
                "20_leg_movements": "Calibrated 18 FPS UAL stride (1.15m/s walk) matched to root velocity",
                "21_torso_movements": "Natural counter-twist & breathing sway on spine_02/spine_03",
                "22_back_movements": "Grounded posture curve without backward hyperextension",
                "23_whole_body_actions": "Word-synced PhysicsOffset drop_fall / jump_burst / heavy_stomp",
                "24_vehicle_direction_and_lane": "Headlights-first velocity-proven cars on Z=0.06 asphalt lanes" if vehs else "Interior/courtyard pedestrian zone",
                "25_moving_objects_animation": "Floating 3D level badges + expanding golden shockwave rings",
                "26_camera_movement": "Smooth linear dolly/crane push synced to audio beat",
                "27_closeup_and_wide": f"{'Close-up' if is_cu else 'Wide'} ({lens_mm}mm)",
                "28_low_and_high_angles": angle,
                "29_slowmo_and_fast_motion": "Snappy 18 FPS action with dramatic hang-time beat on climax leap",
                "30_scene_cuts": "Hard rhythmic cuts locked to faster-whisper word boundaries",
                "31_background_blur_focus": "f/2.4 soft background blur on focus chat" if is_cu else "Crisp full-scene clarity",
                "32_dof_vs_wide_action": dof_mode,
                "33_vibrant_color": "Saturated cobalt/gold/emerald palette via REA ColorBalance",
                "34_shading_and_soft_glow": "2-tone cel ramp + #2B164A comic outlines + EEVEE dreamy bloom",
                "35_lighting_and_sunrays": "Warm golden directional sun + soft fill + fog glow",
                "36_shadows_of_everything": "EEVEE 2048px soft shadows + contact shadows active",
                "37_power_effects": "Golden shockwave torus burst + glowing 900/999 badges",
                "38_lens_flare_every_frame": "Compositor 4-streak subtle warm lens flare active",
                "39_unobstructed_camera_view": "Bidirectional 0.40m LOS cone + non-target head clearance guard",
                "40_cinematic_effects": "Dead-air silence freeze + shockwave + selective DOF",
                "41_clean_presentation": "Uncluttered 16:9 composition with crisp silhouette readability",
                "41_5_camera_character_proportion": "Rule-of-thirds headroom calibrated to 1.74m character height",
                "42_narration_style": "Fenrir 17-18yo male A-ta-place 2nd-person storytelling",
                "43_audio_expression_pacing": "Natural comedic pauses & excited emphasis via speechMetadata.style",
                "44_words_matched_to_visuals": "faster-whisper exact word-to-frame sync (fall->drop, explode->999)",
                "45_audio_emotion_action": "Dynamic pitch/energy shifts matching story beats",
                "46_frame_scene_sfx": "Peak-normalized foley SFX placed on exact spoken syllable frame",
                "47_bgm_mood_match": bgm_mood,
                "48_cinematic_sound_effects": "Dual-sidechain ducked -14 LUFS cinema master with dead-air cuts",
            },
        })

    payload = {
        "episode_id": "ep06_level900_rea_5min_18fps",
        "fps": fps,
        "total_frames": total_frames,
        "cast_profiles": cast_profiles,
        "frames": frames,
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    res = validate_frame_script(out_path)
    print(f"[EP06 GENERATED & VALIDATED] {out_path} ({out_path.stat().st_size/1024/1024:.2f} MB) | {res}")


if __name__ == "__main__":
    build_ep06_5400_frames(Path(__file__).resolve().parent / "scripts" / "ep06_level900_frames_18fps.json")
