#!/usr/bin/env python3
"""Registers newly uploaded Gate 4B visual packs & living world-build metadata in asset_library.json."""
import json
from pathlib import Path

lib_file = Path(__file__).resolve().parent.parent / "asset_library.json"
data = json.loads(lib_file.read_text(encoding="utf-8")) if lib_file.exists() else {}

data["version"] = "3.0.0-v24-living"
data["polyhaven_skies_v1"] = {
    "status": "LOCKED",
    "category": "visual_sky_hdri_2k",
    "license": "CC0 1.0 Universal (Poly Haven)",
    "release_tag": "assets-v1",
    "release_asset": "polyhaven_skies_v1.zip",
    "contents": ["sky_sunny_2k.hdr", "sky_storm_2k.hdr", "sky_sunset_2k.hdr"],
}
data["quaternius_ual_core_v1"] = {
    "status": "LOCKED",
    "category": "visual_skeletal_animations",
    "license": "CC0 1.0 Universal (Quaternius)",
    "release_tag": "assets-v1",
    "release_asset": "quaternius_ual_core_v1.zip",
    "usage": "Universal humanoid skeletal locomotion and acting clips for Blender 5.x",
}
data["luck0_story_props_v1"] = {
    "status": "LOCKED",
    "category": "visual_story_props_3d",
    "release_tag": "assets-v1",
    "release_asset": "luck0_story_props_v1.zip",
    "contents": ["crane.glb", "traffic_ai_vehicles_lowpoly.glb", "pigeon.glb", "umbrella.glb", "soccer_ball.glb"],
}
data["living_world_build_v1"] = {
    "status": "LIVING_IN_PLACE_REPLACEMENT",
    "release_tag": "library-v1",
    "release_asset": "toon_library_v1.blend",
    "storage_policy": "Replace older world build in place via --clobber after verification to save GitHub storage.",
    "audio_policy": "100% tool-generated (Kokoro-82M + Rhubarb + generated mood BGM + generated Foley SFX); zero downloaded audio.",
}

lib_file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print("[V24-LIB] Updated asset_library.json (version 3.0.0-v24-living)")
