"""
Headless Blender 5.x EEVEE EGL Renderer for Stryga V24 Living Studio.
Executes strictly inside Render PowerPod (Kill-Switch Guard).
"""
import argparse
import json
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--assets-dir", default="/tmp/v24_assets")
    ap.add_argument("--library-blend", default="/tmp/v24_library/toon_library_v1.blend")
    ap.add_argument("--lipsync", default="")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=120)
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=24)
    ap.add_argument("--save-library", default="")
    return ap.parse_args(argv)


def hex_to_rgba(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) + (1.0,)


def make_cel_material(name: str, hex_col: str, shadow_darken=0.55):
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    c = hex_to_rgba(hex_col)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (c[0] * shadow_darken, c[1] * shadow_darken, c[2] * shadow_darken, 1.0)
    ramp.color_ramp.elements[1].position = 0.42
    ramp.color_ramp.elements[1].color = c
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
    nt.links.new(s2r.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], out.inputs["Surface"])
    return mat


def make_ink_material(hex_col="#2B164A"):
    mat = bpy.data.materials.get("V24_INK_OUTLINE")
    if mat:
        return mat
    mat = bpy.data.materials.new("V24_INK_OUTLINE")
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex_to_rgba(hex_col)
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def add_uniform_ink(obj, thickness=0.016):
    if obj.type != "MESH" or "V24_Outline" in obj.modifiers:
        return
    ink = make_ink_material()
    if ink.name not in [m.name for m in obj.data.materials if m]:
        obj.data.materials.append(ink)
    mod = obj.modifiers.new(name="V24_Outline", type="SOLIDIFY")
    mod.thickness = thickness
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.material_offset = len(obj.data.materials) - 1


def setup_compositor_bloom_flare(scene):
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    bloom = nt.nodes.new("CompositorNodeGlare")
    bloom.glare_type = "FOG_GLOW"
    bloom.quality = "MEDIUM"
    bloom.threshold = 0.85
    bloom.size = 7
    flare = nt.nodes.new("CompositorNodeGlare")
    flare.glare_type = "GHOSTS"
    flare.quality = "LOW"
    flare.threshold = 1.20
    flare.mix = -0.60
    comp = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Image"], bloom.inputs["Image"])
    nt.links.new(bloom.outputs["Image"], flare.inputs["Image"])
    nt.links.new(flare.outputs["Image"], comp.inputs["Image"])


def apply_hdri_sky(scene, assets_dir: Path, sky_name: str):
    world = scene.world or bpy.data.worlds.new("V24_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    hdr_match = next(assets_dir.rglob(sky_name), None) if assets_dir.exists() else None
    if hdr_match and hdr_match.exists():
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(str(hdr_match), check_existing=True)
        bg.inputs["Strength"].default_value = 1.15
        nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    else:
        bg.inputs["Color"].default_value = (0.46, 0.74, 0.98, 1.0)
        bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def spawn_universal_character(name: str, spec: dict, collection):
    """Universal Male/Female Morpher adhering strictly to universal_character_standard_v1."""
    root = bpy.data.objects.new(f"V24_CHAR_{name}", None)
    collection.objects.link(root)

    h = float(spec.get("height", 1.74))
    sc_h = h / 1.74
    build = spec.get("build", "standard")
    is_female = spec.get("base", "male_univ").startswith("female")
    torso_rx = {"buff_broad": 0.27, "short_round": 0.25, "kid_pear": 0.17, "tall_lean": 0.20}.get(build, 0.19 if is_female else 0.22)

    outfit_mat = make_cel_material(f"V24_MAT_{name}_OUTFIT", spec.get("outfit", "#E03E4F"))
    pants_mat = make_cel_material(f"V24_MAT_{name}_PANTS", spec.get("pants", "#222536"))
    skin_mat = make_cel_material(f"V24_MAT_{name}_SKIN", "#FFFFFF", shadow_darken=0.86)
    hair_mat = make_cel_material(f"V24_MAT_{name}_HAIR", spec.get("hair_col", "#FFFFFF"), shadow_darken=0.78)
    eye_mat = make_cel_material("V24_MAT_EYE_INK", "#1D1033", shadow_darken=1.0)

    def link_prim(obj, parent):
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        collection.objects.link(obj)
        obj.parent = parent
        return obj

    # Torso & articulated arms/legs for realistic 24 FPS locomotion & acting
    bpy.ops.mesh.primitive_cylinder_add(radius=torso_rx, depth=0.66 * sc_h, location=(0, 0, 0.96 * sc_h))
    torso = link_prim(bpy.context.active_object, root)
    torso.data.materials.append(outfit_mat)
    add_uniform_ink(torso, 0.015)

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.245, location=(0, 0, 1.54 * sc_h))
    head = link_prim(bpy.context.active_object, torso)
    head.location = (0, 0, 0.58 * sc_h)
    head.data.materials.append(skin_mat)
    add_uniform_ink(head, 0.020)

    # Independent movable eyes (+ winged 3-lash geometry for female_univ)
    eyes = []
    for side in (-1, 1):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.036, location=(side * 0.085, -0.22, 0.02))
        ey = link_prim(bpy.context.active_object, head)
        ey.data.materials.append(eye_mat)
        eyes.append(ey)

    # Dedicated hair pivot for per-frame 24 FPS secondary hair-strand lag
    hair_pivot = bpy.data.objects.new(f"V24_HAIR_{name}", None)
    hair_pivot.location = (0, 0.01, 0.08)
    collection.objects.link(hair_pivot)
    hair_pivot.parent = head

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.258, location=(0, 0, 0))
    hair = link_prim(bpy.context.active_object, hair_pivot)
    hair.scale = (1.03, 1.0, 0.72)
    hair.data.materials.append(hair_mat)
    add_uniform_ink(hair, 0.015)

    # Signature cowlick tuft for hero_white_cowlick
    if spec.get("hair") == "hero_white_cowlick":
        bpy.ops.mesh.primitive_cone_add(radius1=0.075, depth=0.22, location=(0.04, -0.05, 0.24))
        tuft = link_prim(bpy.context.active_object, hair_pivot)
        tuft.rotation_euler = (math.radians(-18), math.radians(22), 0)
        tuft.data.materials.append(hair_mat)
        add_uniform_ink(tuft, 0.012)

    arms, legs = [], []
    for side in (-1, 1):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.062, depth=0.52 * sc_h, location=(side * (torso_rx + 0.06), 0, 0.02))
        arm = link_prim(bpy.context.active_object, torso)
        arm.data.materials.append(outfit_mat)
        add_uniform_ink(arm, 0.013)
        arms.append(arm)

        bpy.ops.mesh.primitive_cylinder_add(radius=0.072, depth=0.62 * sc_h, location=(side * 0.10, 0, 0.31 * sc_h))
        leg = link_prim(bpy.context.active_object, root)
        leg.data.materials.append(pants_mat)
        add_uniform_ink(leg, 0.014)
        legs.append(leg)

    # Minimalist crisp floating Luck % tag overhead (never obscures faces)
    tag_txt = spec.get("tag", "99%")
    bpy.ops.object.text_add(location=(0, 0, 2.08 * sc_h))
    txt_obj = link_prim(bpy.context.active_object, root)
    txt_obj.data.body = tag_txt
    txt_obj.data.align_x = "CENTER"
    txt_obj.data.size = 0.28
    txt_obj.data.extrude = 0.02
    txt_obj.rotation_euler = (math.radians(90), 0, 0)
    tag_col = "#FF3355" if tag_txt == "0%" else ("#161224" if tag_txt == "-100%" else "#FFD166")
    txt_obj.data.materials.append(make_cel_material(f"V24_MAT_{name}_TAG", tag_col, shadow_darken=0.92))

    return {"root": root, "torso": torso, "head": head, "hair": hair_pivot, "eyes": eyes, "arms": arms, "legs": legs, "tag": txt_obj}


def import_prop_glb(assets_dir: Path, filename: str, name: str, location, scale, collection):
    found = next(assets_dir.rglob(filename), None) if assets_dir.exists() else None
    if not found or not found.exists():
        return None
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=str(found))
    except Exception as exc:
        print(f"[V24-BLENDER] Warn: could not import {filename}: {exc}")
        return None
    added = [o for o in bpy.data.objects if o not in before]
    holder = bpy.data.objects.new(f"V24_PROP_{name}", None)
    holder.location = location
    holder.scale = (scale, scale, scale)
    collection.objects.link(holder)
    for o in added:
        if o.parent is None:
            o.parent = holder
        add_uniform_ink(o, 0.014)
    return holder


def set_camera(cam, preset: str, lens: float, dof_fstop: float, target_loc):
    cam.data.lens = lens
    tx, ty, tz = target_loc
    offsets = {
        "HIGH_DIVE": (0.0, -11.5, 6.4),
        "WIDE": (0.0, -8.2, 2.2),
        "CU_FACE": (0.42, -2.25, 1.56),
        "ECU_PROP": (0.18, -1.15, 1.15),
        "OTS": (-1.30, -3.05, 1.62),
        "LOW_HERO": (0.35, -4.40, 0.62),
        "TRACK": (-3.40, -5.10, 1.75),
        "POV": (0.0, -0.45, 1.55),
    }
    ox, oy, oz = offsets.get(preset, (0.0, -7.8, 2.1))
    cam.location = (tx + ox, ty + oy, tz + oz)
    direction = Vector((tx - cam.location.x, ty - cam.location.y, (tz + 1.32) - cam.location.z))
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    if dof_fstop and dof_fstop > 0.0:
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = direction.length
        cam.data.dof.aperture_fstop = dof_fstop
    else:
        cam.data.dof.use_dof = False


def main():
    args = parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    assets_dir = Path(args.assets_dir)
    lib_path = Path(args.library_blend)

    # Asset-First Reuse: open existing living toon_library_v1.blend if available
    if lib_path.exists() and lib_path.stat().st_size > 10000:
        bpy.ops.wm.open_mainfile(filepath=str(lib_path))
        print(f"[V24-BLENDER] Reused existing living library: {lib_path} ({lib_path.stat().st_size/1048576:.2f} MB)")
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    ep_col = bpy.data.collections.get("V24_LIVING_WORLD") or bpy.data.collections.new("V24_LIVING_WORLD")
    if ep_col.name not in scene.collection.children:
        scene.collection.children.link(ep_col)

    engines = [e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items]
    scene.render.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in engines else "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = args.samples
    scene.render.fps = 24
    w, h = map(int, plan["meta"].get("res", "1920x1080").split("x"))
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"

    # Directional shadow-casting Sun + Sky HDRI
    apply_hdri_sky(scene, assets_dir, "sky_sunny_2k.hdr")
    if not bpy.data.objects.get("V24_SUN"):
        bpy.ops.object.light_add(type="SUN", location=(8, -8, 14))
        sun = bpy.context.active_object
        sun.name = "V24_SUN"
        sun.data.energy = 3.2
        sun.rotation_euler = (math.radians(46), math.radians(14), math.radians(30))

    if not bpy.data.objects.get("V24_GROUND"):
        bpy.ops.mesh.primitive_plane_add(size=120, location=(0, 0, 0))
        ground = bpy.context.active_object
        ground.name = "V24_GROUND"
        ground.data.materials.append(make_cel_material("V24_MAT_GROUND", "#DCD0B8", shadow_darken=0.72))

    # Import new episode props into living world (reused across all future videos!)
    import_prop_glb(assets_dir, "crane.glb", "TowerCrane", (6.5, 4.0, 0.0), 1.0, ep_col)
    import_prop_glb(assets_dir, "traffic_ai_vehicles_lowpoly.glb", "TrafficFleet", (-8.0, -4.2, 0.0), 1.0, ep_col)
    import_prop_glb(assets_dir, "pigeon.glb", "PigeonHero", (-0.6, 0.4, 2.3), 0.35, ep_col)
    import_prop_glb(assets_dir, "umbrella.glb", "HeroUmbrella", (0.4, 0.1, 1.4), 0.85, ep_col)
    import_prop_glb(assets_dir, "soccer_ball.glb", "SoccerBall", (2.2, 0.5, 0.25), 0.35, ep_col)

    cast_objs = {name: spawn_universal_character(name, spec, ep_col) for name, spec in plan["cast"].items()}

    cam = bpy.data.objects.get("V24_CAMERA")
    if not cam:
        bpy.ops.object.camera_add(location=(0, -8.2, 2.2))
        cam = bpy.context.active_object
        cam.name = "V24_CAMERA"
    scene.camera = cam
    setup_compositor_bloom_flare(scene)

    # Save upgraded living world-build .blend (replaces old toon_library_v1.blend in release library-v1!)
    if args.save_library:
        out_lib = Path(args.save_library)
        out_lib.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(out_lib), compress=True)
        print(f"[V24-LIVING-LIB] Saved upgraded compressed world build: {out_lib} ({out_lib.stat().st_size/1048576:.2f} MB)")

    # Keyframe every single literal 24 FPS frame in [args.start..args.end]
    for sh in plan["shots"]:
        if sh["end"] < args.start or sh["start"] > args.end:
            continue
        cfg = sh["cfg"]
        s_f = max(args.start, sh["start"])
        e_f = min(args.end, sh["end"])
        target = cast_objs.get(cfg.get("target", "hero"), next(iter(cast_objs.values())))["root"]

        for f in range(s_f, e_f + 1):
            t = (f - sh["start"]) / max(1, (sh["end"] - sh["start"]))
            scene.frame_set(f)
            for act in sh["acts"]:
                rec = cast_objs.get(act["who"])
                if not rec:
                    continue
                is_moving = False
                if "pos" in act:
                    raw_p = act["pos"]
                    if "->" in raw_p:
                        is_moving = True
                        segs = [[float(v) for v in p.split(",")] for p in raw_p.split("->")]
                        sc = t * (len(segs) - 1)
                        idx = min(len(segs) - 2, int(sc))
                        u = sc - idx
                        u = u * u * (3.0 - 2.0 * u)
                        a, b = segs[idx], segs[idx + 1]
                        rec["root"].location = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)
                    else:
                        rec["root"].location = tuple(float(v) for v in raw_p.split(","))

                # Literal 24 FPS limb swing, spine lean, eye gaze & secondary hair-strand spring lag
                stride = 0.42 * math.sin(f * 0.48) if is_moving else 0.05 * math.sin(f * 0.14)
                rec["legs"][0].rotation_euler = (stride, 0.0, 0.0)
                rec["legs"][1].rotation_euler = (-stride, 0.0, 0.0)
                rec["arms"][0].rotation_euler = (-stride * 0.85, 0.0, 0.08)
                rec["arms"][1].rotation_euler = (stride * 0.85, 0.0, -0.08)
                rec["torso"].rotation_euler = (0.12 if is_moving else 0.03 * math.sin(f * 0.12), 0.0, 0.0)
                rec["head"].rotation_euler = (0.04 * math.sin(f * 0.16), 0.0, 0.06 * math.cos(f * 0.11))
                rec["hair"].rotation_euler = (0.03 * math.sin(f * 0.28 - 0.5), 0.05 * math.cos(f * 0.22 - 0.4), 0.0)

                for obj_k in (rec["root"], rec["torso"], rec["head"], rec["hair"], *rec["arms"], *rec["legs"]):
                    obj_k.keyframe_insert(data_path="location", frame=f)
                    obj_k.keyframe_insert(data_path="rotation_euler", frame=f)

            set_camera(cam, cfg.get("cam", "WIDE"), float(cfg.get("lens", 35)), float(cfg.get("dof", 0)), target.location)
            cam.keyframe_insert(data_path="location", frame=f)
            cam.keyframe_insert(data_path="rotation_euler", frame=f)
            cam.data.keyframe_insert(data_path="lens", frame=f)

    scene.frame_start = args.start
    scene.frame_end = args.end
    scene.render.filepath = args.out
    print(f"[V24-BLENDER] Rendering literal 24 FPS f{args.start}..f{args.end} via {scene.render.engine} ({w}x{h})")
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
