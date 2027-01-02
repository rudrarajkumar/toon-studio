#!/usr/bin/env python3
"""
Hard-Locked 49-Point (1..48 + 41.5) Frame-by-Frame 18 FPS Validator & Forward-Facing Motion Gate.
No episode script or frame specification can bypass this check before pushing or rendering.
"""
import json
import math
import sys
from pathlib import Path

MANDATORY_49_KEYS = [
    "01_storyline_scene_rep", "02_twists_turns", "03_logic", "04_direction", "05_pacing", "06_humour",
    "07_world_building", "08_cinematic_environment", "09_places_positions_timing",
    "10_body_structure", "11_facial_structure_mf", "12_hairstyle_single_strand", "13_dress_outfit_mf",
    "14_hero_and_surrounding_cast", "15_random_chars_and_crowds", "16_universal_model_morph_edits",
    "17_facial_expression_emotion", "18_eye_movements", "19_hand_movements", "20_leg_movements",
    "21_torso_movements", "22_back_movements", "23_whole_body_actions",
    "24_vehicle_direction_and_lane", "25_moving_objects_animation",
    "26_camera_movement", "27_closeup_and_wide", "28_low_and_high_angles", "29_slowmo_and_fast_motion",
    "30_scene_cuts", "31_background_blur_focus", "32_dof_vs_wide_action",
    "33_vibrant_color", "34_shading_and_soft_glow", "35_lighting_and_sunrays", "36_shadows_of_everything",
    "37_power_effects", "38_lens_flare_every_frame", "39_unobstructed_camera_view", "40_cinematic_effects",
    "41_clean_presentation", "41_5_camera_character_proportion",
    "42_narration_style", "43_audio_expression_pacing", "44_words_matched_to_visuals",
    "45_audio_emotion_action", "46_frame_scene_sfx", "47_bgm_mood_match", "48_cinematic_sound_effects",
]


def validate_frame_script(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    fps = int(data.get("fps", 0))
    if fps != 18:
        raise ValueError(f"FPS LOCK VIOLATION in {path.name}: expected 18 FPS, got {fps}")

    frames = data.get("frames") or []
    expected_n = int(data.get("total_frames", 0))
    if len(frames) != expected_n or expected_n < 18:
        raise ValueError(f"FRAME COUNT VIOLATION in {path.name}: expected {expected_n} literal frames, found {len(frames)}")

    if not data.get("cast_profiles"):
        raise ValueError(f"Missing cast_profiles defining body/face/hair-strand/outfit morphs in {path.name}")

    prev_char_pos = {}
    prev_veh_pos = {}
    prev_set_id = None

    for idx, fr in enumerate(frames, 1):
        cur_set = fr.get("set_id")
        if cur_set != prev_set_id:
            prev_char_pos.clear()
            prev_veh_pos.clear()
            prev_set_id = cur_set
        if int(fr.get("frame", -1)) != idx:
            raise ValueError(f"Non-sequential frame index at #{idx}: got {fr.get('frame')}")

        spec = fr.get("spec_49")
        if not isinstance(spec, dict):
            raise ValueError(f"Frame {idx}: missing spec_49 dictionary")

        # 1) Verify ALL 49 points exist & are non-empty on THIS exact frame
        for k in MANDATORY_49_KEYS:
            v = spec.get(k)
            if v is None or (isinstance(v, str) and not v.strip()):
                raise ValueError(f"Frame {idx} failed 49-point gate: missing/empty '{k}'")

        # 2) Verify mandatory visual locks on EVERY frame
        if not fr.get("shadows_enabled", False):
            raise ValueError(f"Frame {idx}: shadows_enabled must be True in every frame")
        if not fr.get("lens_flare_enabled", False):
            raise ValueError(f"Frame {idx}: lens_flare_enabled must be True in every frame")
        if not fr.get("dreamy_bloom_enabled", False):
            raise ValueError(f"Frame {idx}: dreamy_bloom_enabled must be True in every frame")

        # 3) HARD-LOCKED FORWARD-FACING & ANATOMICAL MOTION GATE (Characters)
        for ch in fr.get("characters", []):
            name = ch["name"]
            pos = ch["pos"]
            yaw = float(ch["facing_yaw"])
            arm_swing = float(ch.get("arm_back_rad", 0.0))
            if arm_swing < -0.35:
                raise ValueError(f"Frame {idx} ANATOMICAL LOCK VIOLATION: {name} arm_back_rad={arm_swing} (< -0.35)")
            if name in prev_char_pos and not ch.get("allow_backward_step", False):
                px, py = prev_char_pos[name]
                dx, dy = pos[0] - px, pos[1] - py
                dist = math.hypot(dx, dy)
                if dist > 0.015:
                    # Blender character local -Y forward -> world fwd = (sin(yaw), -cos(yaw)) or standard (+X/+Y)
                    fx, fy = math.sin(yaw), -math.cos(yaw)
                    dot = (dx * fx + dy * fy) / dist
                    if dot < 0.65:
                        raise ValueError(
                            f"Frame {idx} FORWARD-FACING LOCK VIOLATION: {name} moved ({dx:.3f},{dy:.3f}) while facing yaw={yaw:.2f} (dot={dot:.2f})"
                        )
            prev_char_pos[name] = (pos[0], pos[1])

        # 4) HARD-LOCKED FORWARD-FACING VEHICLE GATE
        for vh in fr.get("vehicles", []):
            vname = vh["name"]
            pos = vh["pos"]
            vyaw = float(vh["heading_yaw"])
            if vname in prev_veh_pos and not vh.get("reversing_scripted", False):
                px, py = prev_veh_pos[vname]
                dx, dy = pos[0] - px, pos[1] - py
                dist = math.hypot(dx, dy)
                if dist > 0.02 and dist < 8.0:  # ignore loop teleports
                    # Standard car heading: yaw=0 -> +Y, yaw=pi -> -Y
                    fx, fy = -math.sin(vyaw), math.cos(vyaw)
                    dot = (dx * fx + dy * fy) / dist
                    if dot < 0.90:
                        raise ValueError(
                            f"Frame {idx} VEHICLE FORWARD LOCK VIOLATION: {vname} moved ({dx:.3f},{dy:.3f}) with yaw={vyaw:.2f} (dot={dot:.2f})"
                        )
            prev_veh_pos[vname] = (pos[0], pos[1])

    return {"file": path.name, "fps": fps, "frames_validated": len(frames), "points_per_frame": len(MANDATORY_49_KEYS)}


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python3 v24/frame18_rea_validator.py <frame_script.json>")
    res = validate_frame_script(Path(sys.argv[1]))
    print(f"[49-POINT 18FPS LOCK PASS] {res['file']}: {res['frames_validated']} literal frames x {res['points_per_frame']} points + forward-facing & anatomical motion verified!")


if __name__ == "__main__":
    main()
