import bpy
import math
import os

WEATHER_PRESETS = {
    "CLEAR_NOON": {
        "hdr": "qwantani_noon_puresky_2k.hdr",
        "world_strength": 1.15,
        "sun_energy": 3.4,
        "sun_color": (1.00, 0.98, 0.94),
        "sun_rot_deg": (32.0, 12.0, -35.0),
        "road_rough": 0.78,
        "road_coat": 0.0,
        "lamp_emit": 0.15,
        "win_emit": 0.10,
        "rain_visible": False,
        "exposure": 0.0,
    },
    "PARTLY_CLOUDY": {
        "hdr": "qwantani_puresky_2k.hdr",
        "world_strength": 1.05,
        "sun_energy": 2.3,
        "sun_color": (0.98, 0.98, 1.00),
        "sun_rot_deg": (44.0, 16.0, -52.0),
        "road_rough": 0.76,
        "road_coat": 0.0,
        "lamp_emit": 0.25,
        "win_emit": 0.15,
        "rain_visible": False,
        "exposure": 0.0,
    },
    "GOLDEN_SUNSET": {
        "hdr": "qwantani_sunset_puresky_2k.hdr",
        "world_strength": 0.52,
        "sun_energy": 2.2,
        "sun_color": (1.00, 0.52, 0.22),
        "sun_rot_deg": (78.0, 8.0, -78.0),
        "road_rough": 0.58,
        "road_coat": 0.15,
        "lamp_emit": 4.5,
        "win_emit": 2.6,
        "rain_visible": False,
        "exposure": -0.35,
    },
    "OVERCAST_RAIN": {
        "hdr": "overcast_soil_puresky_2k.hdr",
        "world_strength": 0.85,
        "sun_energy": 0.65,
        "sun_color": (0.76, 0.84, 0.96),
        "sun_rot_deg": (50.0, 10.0, -25.0),
        "road_rough": 0.13,
        "road_coat": 0.90,
        "lamp_emit": 4.2,
        "win_emit": 2.2,
        "rain_visible": True,
        "exposure": -0.05,
    },
    "NIGHT_NEON": {
        "hdr": "qwantani_night_puresky_2k.hdr",
        "world_strength": 0.45,
        "sun_energy": 0.35,
        "sun_color": (0.48, 0.62, 0.96),
        "sun_rot_deg": (55.0, -18.0, 125.0),
        "road_rough": 0.36,
        "road_coat": 0.35,
        "lamp_emit": 12.0,
        "win_emit": 6.5,
        "rain_visible": False,
        "exposure": 0.25,
    },
}

def setup_weather_system(sky_dir):
    """Loads & packs all 5 Poly Haven 2K HDRIs and creates the switchable World + Key Sun rig."""
    loaded = {}
    for mode, cfg in WEATHER_PRESETS.items():
        p = os.path.join(sky_dir, cfg["hdr"])
        if os.path.exists(p):
            img = bpy.data.images.load(p, check_existing=True)
            img.name = f"HDR_{mode}"
            try:
                img.pack()
            except Exception:
                pass
            loaded[mode] = img

    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("Stryga_DynamicWeather_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out_n = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.name = "Weather_BG"
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.name = "Weather_EnvTex"
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.name = "Weather_Mapping"
    tc = nt.nodes.new("ShaderNodeTexCoord")

    nt.links.new(tc.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out_n.inputs["Surface"])

    sun_o = bpy.data.objects.get("Weather_KeySun")
    if sun_o is None:
        sun_d = bpy.data.lights.new("Weather_KeySun", 'SUN')
        sun_d.angle = math.radians(1.4)
        sun_o = bpy.data.objects.new("Weather_KeySun", sun_d)
        bpy.context.collection.objects.link(sun_o)

    set_weather("CLEAR_NOON")
    return loaded

def set_weather(mode="CLEAR_NOON"):
    """Instant 1-call weather & realistic sky switcher for any video shot."""
    cfg = WEATHER_PRESETS[mode]
    scene = bpy.context.scene
    scene["stryga_weather_mode"] = mode
    scene.view_settings.exposure = cfg["exposure"]

    world = scene.world
    if world and world.use_nodes:
        nt = world.node_tree
        env = nt.nodes.get("Weather_EnvTex")
        bg = nt.nodes.get("Weather_BG")
        img = bpy.data.images.get(f"HDR_{mode}")
        if env and img:
            env.image = img
        if bg:
            bg.inputs["Strength"].default_value = cfg["world_strength"]

    sun_o = bpy.data.objects.get("Weather_KeySun")
    if sun_o:
        sun_o.data.energy = cfg["sun_energy"]
        sun_o.data.color = cfg["sun_color"]
        rx, ry, rz = cfg["sun_rot_deg"]
        sun_o.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))

    # Update road wetness, streetlamps, and glowing house/city windows
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if not bsdf:
            continue
        mn = mat.name
        if "Road_Asphalt" in mn or "Sidewalk_" in mn:
            bsdf.inputs["Roughness"].default_value = cfg["road_rough"]
            if "Coat Weight" in bsdf.inputs:
                bsdf.inputs["Coat Weight"].default_value = cfg["road_coat"]
        elif "StreetLamp_Glow" in mn:
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = cfg["lamp_emit"]
        elif "WarmGlow_Window" in mn or "CoolGlow_Window" in mn:
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = cfg["win_emit"]

    # Toggle Night/Sunset Practical Lights
    lamp_on = cfg["lamp_emit"] >= 2.0
    for obj in bpy.data.objects:
        if obj.type == 'LIGHT' and obj.name.startswith("NightLamp_"):
            obj.data.energy = (950.0 if mode == "NIGHT_NEON" else 320.0) if lamp_on else 0.0
        elif obj.type == 'LIGHT' and obj.name.startswith("HouseLight_"):
            obj.data.energy = 160.0 if mode in ("NIGHT_NEON", "OVERCAST_RAIN", "GOLDEN_SUNSET") else 85.0

    # Toggle Rain Streaks Collection
    rain_col = bpy.data.collections.get("Weather_RainFX")
    if rain_col:
        rain_col.hide_viewport = not cfg["rain_visible"]
        rain_col.hide_render = not cfg["rain_visible"]
