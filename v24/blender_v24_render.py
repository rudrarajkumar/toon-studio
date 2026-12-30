"""
Headless Blender 5.x EEVEE EGL Renderer for Stryga V24 Living Studio.
Wires real trailer30/core character meshes, per-shot facial expression swaps,
Rhubarb 24 FPS mouth lip-sync cues, animated vehicles/props (school bus, crane,
pigeon, umbrella, soccer ball, hero raincloud), dynamic Poly Haven HDRI skies,
uniform #2B164A ink outlines, selective DOF, and Compositor bloom + lens flare.
"""
import argparse
import inspect
import json
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from trailer30.core import render_settings as t30_rs
    from trailer30.core import character_rig as t30_rig
    from trailer30.core import city_and_crowd as t30_city
except Exception:
    t30_rs = t30_rig = t30_city = None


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
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--save-library", default="")
    return ap.parse_args(argv)


def hex_to_rgba(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) + (1.0,)


def make_cel_material(name: str, hex_col: str, shadow_darken=0.56):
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


def _set_socket(node, name, val):
    sock = node.inputs.get(name)
    if sock is not None:
        try:
            sock.default_value = val
        except Exception:
            pass


def setup_compositor_bloom_flare(scene):
    """Blender 5.0/5.2 LTS native compositor (scene.compositing_node_group + NodeGroupOutput) with 4.x fallback."""
    try:
        scene.render.use_compositing = True
        if hasattr(scene.render, "compositor_device"):
            scene.render.compositor_device = "CPU"

        if hasattr(scene, "compositing_node_group"):
            nt = bpy.data.node_groups.get("V24_Compositor")
            if nt is None:
                nt = bpy.data.node_groups.new("V24_Compositor", "CompositorNodeTree")
            else:
                nt.nodes.clear()
            if not any(it.in_out == "OUTPUT" for it in nt.interface.items_tree):
                nt.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            scene.compositing_node_group = nt

            rl = nt.nodes.new("CompositorNodeRLayers")
            bloom = nt.nodes.new("CompositorNodeGlare")
            _set_socket(bloom, "Type", "Fog Glow")
            _set_socket(bloom, "Quality", "Medium")
            _set_socket(bloom, "Threshold", 0.85)
            _set_socket(bloom, "Size", 7)

            flare = nt.nodes.new("CompositorNodeGlare")
            _set_socket(flare, "Type", "Ghosts")
            _set_socket(flare, "Quality", "Low")
            _set_socket(flare, "Threshold", 1.18)
            _set_socket(flare, "Mix", -0.60)

            out_n = nt.nodes.new("NodeGroupOutput")
            nt.links.new(rl.outputs["Image"], bloom.inputs["Image"])
            nt.links.new(bloom.outputs["Image"], flare.inputs["Image"])
            nt.links.new(flare.outputs["Image"], out_n.inputs[0])
            print("[V24-BLENDER] Configured Blender 5.x compositing_node_group (Fog Glow + Ghosts lens flare)")
            return

        # Legacy Blender 4.x path
        scene.use_nodes = True
        nt = scene.node_tree
        nt.nodes.clear()
        rl = nt.nodes.new("CompositorNodeRLayers")
        bloom = nt.nodes.new("CompositorNodeGlare")
        bloom.glare_type = "FOG_GLOW"
        bloom.threshold = 0.85
        comp = nt.nodes.new("CompositorNodeComposite")
        nt.links.new(rl.outputs["Image"], bloom.inputs["Image"])
        nt.links.new(bloom.outputs["Image"], comp.inputs["Image"])
    except Exception as exc:
        print(f"[V24-BLENDER] Warn: compositor skipped ({exc}); disabling compositing so render succeeds cleanly")
        scene.render.use_compositing = False


def apply_hdri_sky(scene, assets_dir: Path, sky_name: str, cache: dict):
    if cache.get("active") == sky_name:
        return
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
        bg.inputs["Strength"].default_value = 1.15 if "sunny" in sky_name else (0.95 if "sunset" in sky_name else 0.72)
        nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    else:
        col = (0.46, 0.76, 0.98, 1.0) if "sunny" in sky_name else ((0.96, 0.54, 0.34, 1.0) if "sunset" in sky_name else (0.28, 0.34, 0.44, 1.0))
        bg.inputs["Color"].default_value = col
        bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    cache["active"] = sky_name


def get_face_material_safe(expr: str, mat_cache: dict):
    alias = {
        "wide_panic": "panic",
        "shock": "shock",
        "happy": "happy",
        "sparkle_joy": "happy",
        "relieved": "happy",
        "smug": "smug",
        "determined": "angry",
        "cringe": "panic",
    }
    key = alias.get(expr, "neutral")
    if key in mat_cache:
        return mat_cache[key]
    if t30_rig and hasattr(t30_rig, "_make_face_material"):
        for cand in (key, "neutral"):
            try:
                m = t30_rig._make_face_material(cand)
                mat_cache[key] = m
                return m
            except Exception:
                continue
    return None


def build_stylized_boulevard(col):
    """Builds a vibrant cel-shaded city street with sidewalks, crosswalk stripes, buildings & lampposts."""
    road_mat = make_cel_material("V24_ROAD", "#464B5E", 0.72)
    walk_mat = make_cel_material("V24_SIDEWALK", "#E6DCC8", 0.76)
    stripe_mat = make_cel_material("V24_STRIPE", "#FFFFFF", 0.85)
    b_cols = ["#F4A261", "#E76F51", "#2A9D8F", "#6D8EA0", "#E9C46A", "#7A6FA6"]

    def add_box(name, loc, scale, mat, ink=0.0):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        o = bpy.context.active_object
        o.name = name
        o.scale = scale
        o.data.materials.append(mat)
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
        if ink > 0:
            add_uniform_ink(o, ink)
        return o

    add_box("V24_GROUND_WALK", (0, 6.0, -0.05), (120, 26, 0.1), walk_mat)
    add_box("V24_ROAD_DECK", (0, -3.5, -0.02), (120, 7.2, 0.08), road_mat)
    for i in range(-5, 6):
        add_box(f"V24_STRIPE_{i}", (i * 1.4, -3.5, 0.03), (0.7, 3.6, 0.02), stripe_mat)

    for idx, x in enumerate(range(-28, 32, 8)):
        bh = 9.0 + (idx % 3) * 4.2
        bmat = make_cel_material(f"V24_BLDG_{idx}", b_cols[idx % len(b_cols)], 0.62)
        add_box(f"V24_BLDG_N_{idx}", (x, 12.5, bh * 0.5), (6.4, 7.0, bh), bmat, ink=0.035)
        add_box(f"V24_BLDG_S_{idx}", (x, -14.0, (bh * 0.85) * 0.5), (6.4, 7.0, bh * 0.85), bmat, ink=0.035)


def spawn_real_rig_character(name: str, spec: dict, collection, face_cache: dict):
    """Builds universal male/female rig reusing trailer30/core/character_rig sculpted meshes & face shaders."""
    root = bpy.data.objects.new(f"V24_CHAR_{name}", None)
    collection.objects.link(root)

    h = float(spec.get("height", 1.74))
    sc_h = h / 1.74
    build = spec.get("build", "standard")
    is_female = spec.get("base", "male_univ").startswith("female")
    rx_scale = {"buff_broad": 1.20, "short_round": 1.12, "kid_pear": 0.84, "tall_lean": 0.92}.get(build, 0.88 if is_female else 1.0)

    outfit_mat = make_cel_material(f"V24_MAT_{name}_OUTFIT", spec.get("outfit", "#E03E4F"))
    pants_mat = make_cel_material(f"V24_MAT_{name}_PANTS", spec.get("pants", "#222536"))
    skin_mat = make_cel_material(f"V24_MAT_{name}_SKIN", "#FFFFFF", shadow_darken=0.86)
    hair_mat = make_cel_material(f"V24_MAT_{name}_HAIR", spec.get("hair_col", "#FFFFFF"), shadow_darken=0.78)
    shoe_mat = make_cel_material(f"V24_MAT_{name}_SHOE", "#E03E4F" if name == "hero" else "#232533")

    def link_mesh(mesh_data, obj_name, parent, loc, mat, outline_w=0.015):
        obj = bpy.data.objects.new(obj_name, mesh_data)
        obj.location = loc
        obj.parent = parent
        if mat and obj.data.materials:
            obj.data.materials[0] = mat
        elif mat:
            obj.data.materials.append(mat)
        collection.objects.link(obj)
        add_uniform_ink(obj, outline_w)
        return obj

    use_t30 = t30_rig is not None and hasattr(t30_rig, "_build_torso_mesh") and hasattr(t30_rig, "_build_head_mesh")
    face_obj = None
    if use_t30:
        torso = link_mesh(t30_rig._build_torso_mesh(f"v24_torso_{name}"), f"V24_TORSO_{name}", root, (0, 0, 0.72 * sc_h), outfit_mat, 0.015)
        torso.scale = (rx_scale, rx_scale, sc_h)
        head = link_mesh(t30_rig._build_head_mesh(f"v24_head_{name}"), f"V24_HEAD_{name}", torso, (0, 0, 0.68), skin_mat, 0.020)

        face_m = t30_rig._build_face_patch_mesh(f"v24_face_{name}")
        face_obj = bpy.data.objects.new(f"V24_FACE_{name}", face_m)
        face_obj.parent = head
        fm = get_face_material_safe("neutral", face_cache)
        if fm:
            face_obj.data.materials.append(fm)
        collection.objects.link(face_obj)

        hair_pivot = bpy.data.objects.new(f"V24_HAIR_{name}", None)
        hair_pivot.parent = head
        collection.objects.link(hair_pivot)
        style_map = {
            "hero_white_cowlick": "hero",
            "twin_pigtails": "ponytail",
            "auburn_bun": "bun",
            "slick_navy": "spiky",
            "elder_tufts": "short",
            "cap_short": "short",
            "dark_swept": "swept",
        }
        try:
            hair_m = t30_rig._build_hair_mesh(style_map.get(spec.get("hair", ""), "hero" if name == "hero" else "short"))
            link_mesh(hair_m, f"V24_HAIRMESH_{name}", hair_pivot, (0, 0, 0), hair_mat, 0.014)
        except Exception:
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.25, location=(0, 0, 0.06))
            hm = bpy.context.active_object
            hm.parent = hair_pivot
            hm.data.materials.append(hair_mat)
            add_uniform_ink(hm, 0.014)

        arms, legs = [], []
        for side in (-1, 1):
            arm = link_mesh(t30_rig._build_capsule_mesh(f"v24_arm_{name}_{side}", 0.068, 0.056, 0.48 * sc_h), f"V24_ARM_{name}_{side}", torso, (side * 0.28, 0, 0.36), outfit_mat, 0.013)
            arms.append(arm)
            leg = link_mesh(t30_rig._build_capsule_mesh(f"v24_leg_{name}_{side}", 0.082, 0.068, 0.64 * sc_h), f"V24_LEG_{name}_{side}", root, (side * 0.11, 0, 0.68 * sc_h), pants_mat, 0.014)
            legs.append(leg)
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.085, location=(0, -0.04, -0.62 * sc_h))
            shoe = bpy.context.active_object
            shoe.scale = (0.9, 1.45, 0.65)
            shoe.parent = leg
            shoe.data.materials.append(shoe_mat)
            add_uniform_ink(shoe, 0.012)
    else:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.22 * rx_scale, depth=0.66 * sc_h, location=(0, 0, 0.96 * sc_h))
        torso = bpy.context.active_object
        torso.parent = root
        torso.data.materials.append(outfit_mat)
        add_uniform_ink(torso, 0.015)

        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.245, location=(0, 0, 0.58 * sc_h))
        head = bpy.context.active_object
        head.parent = torso
        head.data.materials.append(skin_mat)
        add_uniform_ink(head, 0.020)

        hair_pivot = bpy.data.objects.new(f"V24_HAIR_{name}", None)
        hair_pivot.parent = head
        collection.objects.link(hair_pivot)
        arms, legs = [], []
        for side in (-1, 1):
            bpy.ops.mesh.primitive_cylinder_add(radius=0.06, depth=0.50 * sc_h, location=(side * 0.28, 0, 0.02))
            a = bpy.context.active_object
            a.parent = torso
            a.data.materials.append(outfit_mat)
            add_uniform_ink(a, 0.013)
            arms.append(a)
            bpy.ops.mesh.primitive_cylinder_add(radius=0.072, depth=0.62 * sc_h, location=(side * 0.10, 0, 0.31 * sc_h))
            l = bpy.context.active_object
            l.parent = root
            l.data.materials.append(pants_mat)
            add_uniform_ink(l, 0.014)
            legs.append(l)

    # Personal mini grey raincloud hovering above Hero's 0% tag
    cloud = None
    if name == "hero":
        cloud = bpy.data.objects.new("V24_HERO_RAINCLOUD", None)
        cloud.location = (0, 0, 2.72 * sc_h)
        collection.objects.link(cloud)
        cloud.parent = root
        cmat = make_cel_material("V24_MAT_CLOUD", "#7B879E", 0.65)
        for cx, cy, cz, cr in ((0, 0, 0, 0.32), (-0.28, 0.02, -0.05, 0.24), (0.28, -0.02, -0.04, 0.25)):
            bpy.ops.mesh.primitive_uv_sphere_add(radius=cr, location=(cx, cy, cz))
            puff = bpy.context.active_object
            puff.data.materials.append(cmat)
            for c in list(puff.users_collection):
                c.objects.unlink(puff)
            collection.objects.link(puff)
            puff.parent = cloud
            add_uniform_ink(puff, 0.012)

    # Minimalist crisp floating Luck % tag overhead
    tag_txt = spec.get("tag", "99%")
    bpy.ops.object.text_add(location=(0, 0, 2.15 * sc_h))
    txt_obj = bpy.context.active_object
    txt_obj.data.body = tag_txt
    txt_obj.data.align_x = "CENTER"
    txt_obj.data.size = 0.30
    txt_obj.data.extrude = 0.022
    txt_obj.rotation_euler = (math.radians(90), 0, 0)
    tag_col = "#FF2E55" if tag_txt == "0%" else ("#161224" if tag_txt == "-100%" else "#FFD166")
    txt_obj.data.materials.append(make_cel_material(f"V24_MAT_{name}_TAG", tag_col, shadow_darken=0.92))
    for c in list(txt_obj.users_collection):
        c.objects.unlink(txt_obj)
    collection.objects.link(txt_obj)
    txt_obj.parent = root

    return {"root": root, "torso": torso, "head": head, "hair": hair_pivot, "face": face_obj, "arms": arms, "legs": legs, "tag": txt_obj, "cloud": cloud}


def import_prop_glb(assets_dir: Path, filename: str, name: str, location, scale, collection):
    existing = bpy.data.objects.get(f"V24_PROP_{name}")
    if existing:
        return existing
    found = next(assets_dir.rglob(filename), None) if assets_dir.exists() else None
    if not found or not found.exists():
        return None
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=str(found))
    except Exception as exc:
        print(f"[V24-BLENDER] Warn importing {filename}: {exc}")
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


def eval_pos_track(raw_p: str, t: float):
    if "->" not in raw_p:
        return tuple(float(v) for v in raw_p.split(",")), False
    segs = [[float(v) for v in p.split(",")] for p in raw_p.split("->")]
    sc = t * (len(segs) - 1)
    idx = min(len(segs) - 2, int(sc))
    u = sc - idx
    u = u * u * (3.0 - 2.0 * u)
    a, b = segs[idx], segs[idx + 1]
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u), True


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


def build_lipsync_map(lipsync_path: str) -> dict:
    if not lipsync_path or not Path(lipsync_path).is_file():
        return {}
    raw = json.loads(Path(lipsync_path).read_text(encoding="utf-8"))
    out = {}
    for spk, cues in raw.items():
        sorted_cues = sorted(cues, key=lambda c: int(c["frame"]))
        out[spk] = sorted_cues
    return out


def is_talking_at(lip_map: dict, speaker: str, frame: int) -> bool:
    cues = lip_map.get(speaker)
    if not cues:
        return False
    active = "X"
    for c in cues:
        if int(c["frame"]) <= frame:
            active = c.get("shape", "X")
        else:
            break
    return active != "X"


def main():
    args = parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    assets_dir = Path(args.assets_dir)
    lib_path = Path(args.library_blend)
    lip_map = build_lipsync_map(args.lipsync)

    if lib_path.exists() and lib_path.stat().st_size > 10000:
        bpy.ops.wm.open_mainfile(filepath=str(lib_path))
        print(f"[V24-BLENDER] Opened living library: {lib_path.name} ({lib_path.stat().st_size/1048576:.2f} MB)")
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    ep_col = bpy.data.collections.get("V24_LIVING_WORLD") or bpy.data.collections.new("V24_LIVING_WORLD")
    if ep_col.name not in scene.collection.children:
        scene.collection.children.link(ep_col)

    engines = [e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items]
    scene.render.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in engines else "BLENDER_EEVEE_NEXT"
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = args.samples
    if hasattr(scene.eevee, "use_raytracing"):
        scene.eevee.use_raytracing = False
    scene.render.fps = 24
    w, h = map(int, plan["meta"].get("res", "1920x1080").split("x"))
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.render.resolution_percentage = 100
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"

    sky_cache = {}
    face_cache = {}
    apply_hdri_sky(scene, assets_dir, "sky_sunny_2k.hdr", sky_cache)

    if not bpy.data.objects.get("V24_SUN"):
        bpy.ops.object.light_add(type="SUN", location=(8, -8, 14))
        sun = bpy.context.active_object
        sun.name = "V24_SUN"
        sun.data.energy = 3.2
        sun.rotation_euler = (math.radians(46), math.radians(14), math.radians(30))

    if not bpy.data.objects.get("V24_STREET_BUILT"):
        marker = bpy.data.objects.new("V24_STREET_BUILT", None)
        ep_col.objects.link(marker)
        built_t30 = False
        if t30_city and hasattr(t30_city, "build_modular_city_street"):
            try:
                sig = inspect.signature(t30_city.build_modular_city_street)
                if len(sig.parameters) == 1:
                    t30_city.build_modular_city_street(ep_col)
                    built_t30 = True
            except Exception as exc:
                print(f"[V24-BLENDER] City helper skipped ({exc}); using stylized boulevard")
        if not built_t30:
            build_stylized_boulevard(ep_col)

    props = {
        "crane": import_prop_glb(assets_dir, "crane.glb", "TowerCrane", (9.0, 9.0, 0.0), 1.0, ep_col),
        "bus": import_prop_glb(assets_dir, "traffic_ai_vehicles_lowpoly.glb", "TrafficFleet", (-14.0, -3.5, 0.0), 1.0, ep_col),
        "pigeon": import_prop_glb(assets_dir, "pigeon.glb", "PigeonHero", (-0.5, 0.3, 2.35), 0.35, ep_col),
        "umbrella": import_prop_glb(assets_dir, "umbrella.glb", "HeroUmbrella", (0.45, 0.1, 1.35), 0.85, ep_col),
        "soccer": import_prop_glb(assets_dir, "soccer_ball.glb", "SoccerBall", (2.2, 0.5, 0.25), 0.35, ep_col),
    }

    cast_objs = {name: spawn_real_rig_character(name, spec, ep_col, face_cache) for name, spec in plan["cast"].items()}

    cam = bpy.data.objects.get("V24_CAMERA")
    if not cam:
        bpy.ops.object.camera_add(location=(0, -8.2, 2.2))
        cam = bpy.context.active_object
        cam.name = "V24_CAMERA"
    scene.camera = cam
    setup_compositor_bloom_flare(scene)

    if args.save_library:
        out_lib = Path(args.save_library)
        out_lib.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(out_lib), compress=True)
        print(f"[V24-LIVING-LIB] Saved upgraded toon_library_v1.blend ({out_lib.stat().st_size/1048576:.2f} MB)")

    active_shots = [sh for sh in plan["shots"] if sh["end"] >= args.start and sh["start"] <= args.end]
    for sh in active_shots:
        cfg = sh["cfg"]
        s_f = max(args.start, sh["start"])
        e_f = min(args.end, sh["end"])
        apply_hdri_sky(scene, assets_dir, cfg.get("sky", "sky_sunny_2k.hdr"), sky_cache)
        target = cast_objs.get(cfg.get("target", "hero"), next(iter(cast_objs.values())))["root"]

        # Swap per-shot facial expressions cleanly before rendering this shot
        for act in sh["acts"]:
            rec = cast_objs.get(act["who"])
            if rec and rec["face"] and act.get("expr"):
                fm = get_face_material_safe(act["expr"], face_cache)
                if fm:
                    if rec["face"].data.materials:
                        rec["face"].data.materials[0] = fm
                    else:
                        rec["face"].data.materials.append(fm)

        for f in range(s_f, e_f + 1):
            t = (f - sh["start"]) / max(1, (sh["end"] - sh["start"]))
            scene.frame_set(f)

            for act in sh["acts"]:
                rec = cast_objs.get(act["who"])
                if not rec:
                    continue
                is_moving = False
                if "pos" in act:
                    loc, is_moving = eval_pos_track(act["pos"], t)
                    rec["root"].location = loc

                talking = is_talking_at(lip_map, act["who"], f - 1)
                stride = 0.46 * math.sin(f * 0.48) if is_moving else 0.05 * math.sin(f * 0.14)
                talk_nod = 0.06 * math.sin(f * 0.85) if talking else 0.0
                rec["legs"][0].rotation_euler = (stride, 0.0, 0.0)
                rec["legs"][1].rotation_euler = (-stride, 0.0, 0.0)
                rec["arms"][0].rotation_euler = (-stride * 0.85, 0.0, 0.10)
                rec["arms"][1].rotation_euler = (stride * 0.85, 0.0, -0.10)
                rec["torso"].rotation_euler = (0.14 if is_moving else 0.03 * math.sin(f * 0.12), 0.0, 0.0)
                rec["head"].rotation_euler = (0.04 * math.sin(f * 0.16) + talk_nod, 0.0, 0.06 * math.cos(f * 0.11))
                rec["hair"].rotation_euler = (0.03 * math.sin(f * 0.28 - 0.5), 0.05 * math.cos(f * 0.22 - 0.4), 0.0)
                if rec["face"]:
                    rec["face"].scale = (1.0, 1.0, 1.06 if (talking and (f % 4 < 2)) else 1.0)
                    rec["face"].keyframe_insert(data_path="scale", frame=f)

                for obj_k in (rec["root"], rec["torso"], rec["head"], rec["hair"], *rec["arms"], *rec["legs"]):
                    obj_k.keyframe_insert(data_path="location", frame=f)
                    obj_k.keyframe_insert(data_path="rotation_euler", frame=f)

            # Animate vehicles along VEH tracks with realistic chassis suspension bounce
            if props["bus"] and sh.get("vehs"):
                v_loc, v_mov = eval_pos_track(sh["vehs"][0].get("pos", "-14,-3.5,0"), t)
                bounce = 0.04 * math.sin(f * 0.65) if v_mov else 0.0
                props["bus"].location = (v_loc[0], v_loc[1], v_loc[2] + bounce)
                props["bus"].keyframe_insert(data_path="location", frame=f)

            # Animate signature story props (pigeon hover/swoop, crane storm sway)
            if props["pigeon"]:
                hx, hy, hz = cast_objs["hero"]["root"].location
                props["pigeon"].location = (hx - 0.65, hy + 0.35, hz + 2.35 + 0.14 * math.sin(f * 0.45))
                props["pigeon"].keyframe_insert(data_path="location", frame=f)
            if props["crane"]:
                sway = 0.08 * math.sin(f * 0.18) if "storm" in cfg.get("sky", "") else 0.01 * math.sin(f * 0.08)
                props["crane"].rotation_euler = (0.0, sway, 0.0)
                props["crane"].keyframe_insert(data_path="rotation_euler", frame=f)

            set_camera(cam, cfg.get("cam", "WIDE"), float(cfg.get("lens", 35)), float(cfg.get("dof", 0)), target.location)
            cam.keyframe_insert(data_path="location", frame=f)
            cam.keyframe_insert(data_path="rotation_euler", frame=f)
            cam.data.keyframe_insert(data_path="lens", frame=f)

        scene.frame_start = s_f
        scene.frame_end = e_f
        scene.render.filepath = args.out
        print(f"[V24-BLENDER] Shot {sh['id']} f{s_f}..f{e_f} ({cfg.get('cam','WIDE')}, sky={cfg.get('sky','sunny')})")
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
