import bpy
import bmesh
import math
import os
import sys
import random
import zipfile
import numpy as np
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import stryga_lookdev_v2 as ld

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def srgb(c):
    return ld.srgb(c)

def srgb_to_linear_np(arr):
    a = np.clip(arr, 0.0, 1.0).astype(np.float32)
    return np.where(a <= 0.04045, a / 12.92, np.power((a + 0.055) / 1.055, 2.4))

def save_rgba_png(srgb_arr, path):
    h, w, _ = srgb_arr.shape
    lin = np.empty_like(srgb_arr, dtype=np.float32)
    lin[:, :, :3] = srgb_to_linear_np(srgb_arr[:, :, :3])
    lin[:, :, 3]  = np.clip(srgb_arr[:, :, 3], 0.0, 1.0)
    img = bpy.data.images.new("_tmp_p2d", width=w, height=h, alpha=True)
    img.pixels.foreach_set(lin.ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def get_col(name, parent=None):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(c)
    return c

def link_only(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)

def make_toon_mat(name, rgb, rough=0.80, emit_rgb=None, emit_str=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    if emit_rgb is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (srgb(emit_rgb[0]), srgb(emit_rgb[1]), srgb(emit_rgb[2]), 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_str
    return m

def make_tex_mat(name, png_path, rough=0.72, emit_str=0.35, repeat=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(png_path, check_existing=False); im.pack()
    tex.image = im; tex.extension = 'REPEAT' if repeat else 'EXTEND'
    bsdf.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.08
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if emit_str > 0.0 and "Emission Color" in bsdf.inputs:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_str
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return m

def make_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts: v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        for lp in f.loops: lp[uv].uv = (0.5, 0.5)
    bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM"); bmi = bmesh.new(); bmesh.ops.create_cube(bmi, size=1.0)
        for v in bmi.verts: v.co = Vector((v.co.x * (sx + 2 * ink), v.co.y * (sy + 2 * ink), v.co.z * (sz + 2 * ink)))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces); bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free(); me_i.materials.append(ld.get_or_create_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False; col.objects.link(oi)
    return o

def make_uv_panel(name, center, w, h, mat, col, rot_deg=(0, 0, 0)):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    vs = [bm.verts.new((-w * 0.5, 0, -h * 0.5)), bm.verts.new((w * 0.5, 0, -h * 0.5)),
          bm.verts.new((w * 0.5, 0, h * 0.5)), bm.verts.new((-w * 0.5, 0, h * 0.5))]
    f = bm.faces.new(vs)
    for lp, tc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))): lp[uv].uv = tc
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    return o

def add_ink_hull(base_obj, thick, col, max_verts=3800):
    if base_obj.type != 'MESH' or len(base_obj.data.vertices) == 0 or len(base_obj.data.vertices) > max_verts:
        return None
    me = base_obj.data.copy(); me.name = f"{base_obj.name}_InkM"
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.003)
    bm.normal_update()
    for v in bm.verts: v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.clear(); me.materials.append(ld.get_or_create_ink_mat())
    o = bpy.data.objects.new(f"{base_obj.name}_Ink", me)
    o.location = base_obj.location.copy(); o.rotation_euler = base_obj.rotation_euler.copy()
    o.scale = base_obj.scale.copy(); o.visible_shadow = False
    col.objects.link(o)
    return o

# ==============================================================================
# 1. STYLIZED SURFACE TEXTURES (ROADS, GRASS, SIDEWALKS, WALLS) — NON-DESTRUCTIVE
# ==============================================================================
def upgrade_environment_surface_textures(tex_dir):
    slog("=== STEP 1: Upgrading Roads, Grass, Sidewalks & Walls w/ Crafted Stylized Textures ===")
    os.makedirs(tex_dir, exist_ok=True)
    rng = np.random.default_rng(7070)
    S = 512

    # A) Stylized Weathered Asphalt Grain Texture
    asph = np.ones((S, S, 4), dtype=np.float32)
    base_a = np.array([0.42, 0.46, 0.54], dtype=np.float32)
    noise = rng.uniform(-0.045, 0.045, size=(S // 4, S // 4, 1)).repeat(4, axis=0).repeat(4, axis=1)
    # Subtle tire-track bands along road direction
    xx = np.linspace(0, 1, S, dtype=np.float32)[None, :, None]
    wear = -0.03 * (np.exp(-((xx - 0.28) / 0.09) ** 2) + np.exp(-((xx - 0.72) / 0.09) ** 2))
    asph[:, :, :3] = np.clip(base_a + noise + wear, 0.0, 1.0)
    p_asph = os.path.join(tex_dir, "v7_asphalt_stylized.png"); save_rgba_png(asph, p_asph)

    # B) Hand-Painted Cel Turf Grass (Blades + Soft Clover Tufts!)
    gr = np.ones((S, S, 4), dtype=np.float32)
    gr[:, :, :3] = [0.36, 0.73, 0.32]
    yy, xg = np.mgrid[0:S, 0:S]
    patch = 0.045 * np.sin(xg * 0.045) * np.cos(yy * 0.045) + 0.025 * np.sin((xg + yy) * 0.09)
    gr[:, :, 0] = np.clip(gr[:, :, 0] + patch * 0.6, 0, 1)
    gr[:, :, 1] = np.clip(gr[:, :, 1] + patch, 0, 1)
    gr[:, :, 2] = np.clip(gr[:, :, 2] + patch * 0.4, 0, 1)
    for _ in range(420):
        tx, ty = int(rng.integers(6, S - 6)), int(rng.integers(6, S - 6))
        col_t = [0.27, 0.61, 0.24] if rng.random() < 0.65 else [0.48, 0.83, 0.38]
        gr[ty - 4:ty + 2, tx - 1:tx + 2, :3] = col_t
        gr[ty - 2:ty + 3, tx - 3:tx + 4, :3] = col_t
    p_gr = os.path.join(tex_dir, "v7_grass_stylized.png"); save_rgba_png(gr, p_gr)

    # C) Crafted Sidewalk Paving Slab Grid
    sw = np.ones((S, S, 4), dtype=np.float32)
    sw[:, :, :3] = [0.81, 0.78, 0.72]
    step = 64
    for r in range(0, S, step):
        for c in range(0, S, step):
            dv = rng.uniform(-0.025, 0.025)
            sw[r:r + step, c:c + step, :3] = np.clip(np.array([0.81 + dv, 0.78 + dv, 0.72 + dv]), 0, 1)
    sw[::step, :, :3] = [0.66, 0.63, 0.58]; sw[1::step, :, :3] = [0.66, 0.63, 0.58]
    sw[:, ::step, :3] = [0.66, 0.63, 0.58]; sw[:, 1::step, :3] = [0.66, 0.63, 0.58]
    p_sw = os.path.join(tex_dir, "v7_sidewalk_slabs.png"); save_rgba_png(sw, p_sw)

    def bind_tiled_tex(mat_names, png_path, uv_scale):
        im = bpy.data.images.load(png_path, check_existing=False); im.pack()
        cnt = 0
        for mn in mat_names:
            m = bpy.data.materials.get(mn)
            if not m or not m.use_nodes: continue
            nt = m.node_tree
            bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if not bsdf or bsdf.inputs["Base Color"].is_linked: continue
            tc = nt.nodes.new("ShaderNodeTexCoord")
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = (uv_scale, uv_scale, 1.0)
            tx = nt.nodes.new("ShaderNodeTexImage")
            tx.image = im; tx.extension = 'REPEAT'
            nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
            nt.links.new(mp.outputs["Vector"], tx.inputs["Vector"])
            nt.links.new(tx.outputs["Color"], bsdf.inputs["Base Color"])
            cnt += 1
        return cnt

    ca = bind_tiled_tex(["Road_Asphalt_ATP"], p_asph, 12.0)
    cg = bind_tiled_tex(["ATP_ParkGrass", "ATP_CParkGrass", "V6_ParkGrass", "V6_YardGrass", "V6_PlazaGrass"], p_gr, 8.0)
    cs = bind_tiled_tex(["ATP_WarmSidewalk", "V6_HaloPlazaStone"], p_sw, 26.0)
    slog(f"  [SURFACE TEXTURES OK] Asphalt={ca}, Grass={cg}, Sidewalk={cs} materials upgraded w/ stylized tile textures.")

# ==============================================================================
# 2. GITHUB PROP LOADER (SHARED INSTANCING FOR FAST 60 FPS GLB!)
# ==============================================================================
def index_glbs(in_dir, work_dir):
    os.makedirs(work_dir, exist_ok=True)
    for fn in sorted(os.listdir(in_dir)):
        if fn.lower().endswith(".zip"):
            dst = os.path.join(work_dir, os.path.splitext(fn)[0]); os.makedirs(dst, exist_ok=True)
            try:
                with zipfile.ZipFile(os.path.join(in_dir, fn)) as zf: zf.extractall(dst)
            except Exception as e:
                slog(f"  [WARN ZIP] {fn}: {e}")
    all_glbs = []
    for r, _, fs in os.walk(work_dir):
        for fn in fs:
            if fn.lower().endswith(".glb"): all_glbs.append(os.path.join(r, fn))
    all_glbs.sort()
    return all_glbs

def find_glb(all_glbs, stem, pack_hint=None):
    st = stem.lower()
    if pack_hint:
        hit = next((p for p in all_glbs if pack_hint.lower() in p.lower() and os.path.splitext(os.path.basename(p))[0].lower() == st), None)
        if hit: return hit
    hit = next((p for p in all_glbs if os.path.splitext(os.path.basename(p))[0].lower() == st), None)
    if hit: return hit
    return next((p for p in all_glbs if st in os.path.basename(p).lower()), None)

def load_prop_proto(key, glb_path, col_proto, target_h=None, target_xy=None, ink_thick=0.015):
    if not glb_path or not os.path.exists(glb_path): return None
    before = set(bpy.data.objects)
    try: bpy.ops.import_scene.gltf(filepath=glb_path)
    except Exception: return None
    ms = []
    for o in [x for x in bpy.data.objects if x not in before]:
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw; ms.append(o)
        else:
            bpy.data.objects.remove(o, do_unlink=True)
    if not ms: return None
    bpy.ops.object.select_all(action='DESELECT')
    for m in ms: m.select_set(True)
    bpy.context.view_layer.objects.active = ms[0]
    if len(ms) > 1: bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    coords = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)
    mn, mx = coords.min(axis=0), coords.max(axis=0)
    dx, dy, dz = float(mx[0] - mn[0]), float(mx[1] - mn[1]), float(mx[2] - mn[2])
    sc = (target_xy / max(dx, dy, 1e-4)) if target_xy else ((target_h / max(dz, 1e-4)) if target_h else 1.0)
    cx_m, cy_m, z0 = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1]), mn[2]
    new_co = (coords - np.array([cx_m, cy_m, z0], dtype=np.float32)) * sc
    for v, nc in zip(obj.data.vertices, new_co):
        v.co = Vector((float(nc[0]), float(nc[1]), float(nc[2])))
    obj.data.update()
    obj.name = f"Proto_V7_{key}"
    link_only(obj, col_proto)
    ink_o = add_ink_hull(obj, ink_thick, col_proto) if ink_thick > 0 else None
    return {"me": obj.data, "ink": (ink_o.data if ink_o else None)}

def spawn_p(pr, name, loc, yaw_deg, col, scale=1.0):
    if not pr: return None
    o = bpy.data.objects.new(name, pr["me"])
    o.location = Vector(loc); o.rotation_euler = (0, 0, math.radians(yaw_deg)); o.scale = (scale, scale, scale)
    col.objects.link(o)
    if pr["ink"]:
        oi = bpy.data.objects.new(f"{name}_Ink", pr["ink"])
        oi.location = Vector(loc); oi.rotation_euler = (0, 0, math.radians(yaw_deg)); oi.scale = (scale, scale, scale)
        oi.visible_shadow = False; col.objects.link(oi)
    return o

# ==============================================================================
# 3. CITY EXTERIOR SET DRESSING (GLOWING SIGNS, STREETLAMP BULBS & SIDEWALK LIFE!)
# ==============================================================================
def bake_glowing_sign_mats(tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    mats = {}
    ink = np.array([0.12, 0.12, 0.20], dtype=np.float32)

    def make_sign(key, w, h, bg, draw_fn):
        arr = np.ones((h, w, 4), dtype=np.float32)
        arr[:, :, :3] = bg
        yy, xx = np.mgrid[0:h, 0:w]
        draw_fn(arr, xx, yy, w, h)
        arr[:8, :, :3] = ink; arr[-8:, :, :3] = ink; arr[:, :8, :3] = ink; arr[:, -8:, :3] = ink
        p = os.path.join(tex_dir, f"v7_sign_{key}.png"); save_rgba_png(arr, p)
        mats[key] = make_tex_mat(f"STRYGA_V7_SIGN_{key}", p, rough=0.50, emit_str=0.45, repeat=False)

    # 1) Vertical Ramen Bowl Neon Sign
    def draw_ramen(a, x, y, w, h):
        d = np.sqrt((x - w * 0.5) ** 2 + (y - h * 0.42) ** 2)
        a[(d < 78) & (y < h * 0.45), :3] = [0.92, 0.28, 0.24]
        a[(np.abs(y - h * 0.46) < 16) & (np.abs(x - w * 0.5) < 74), :3] = [0.99, 0.86, 0.42]
        # Rising warm steam curls
        for sx in (-28, 0, 28):
            a[(np.abs(x - (w * 0.5 + sx)) < 7) & (y > h * 0.54) & (y < h * 0.82), :3] = [0.98, 0.96, 0.90]
    make_sign("ramen", 256, 512, (0.16, 0.20, 0.38), draw_ramen)

    # 2) Vertical Coffee Cup Neon Sign
    def draw_coffee(a, x, y, w, h):
        a[(np.abs(x - w * 0.5) < 62) & (y > h * 0.26) & (y < h * 0.56), :3] = [0.96, 0.93, 0.86]
        a[(np.abs(x - w * 0.5) < 66) & (y > h * 0.40) & (y < h * 0.48), :3] = [0.58, 0.34, 0.18]
        for sx in (-22, 22):
            a[(np.abs(x - (w * 0.5 + sx)) < 6) & (y > h * 0.62) & (y < h * 0.84), :3] = [1.0, 0.88, 0.54]
    make_sign("coffee", 256, 512, (0.20, 0.48, 0.48), draw_coffee)

    # 3) Horizontal Pizza / Bakery Banner
    def draw_pizza(a, x, y, w, h):
        d = np.sqrt((x - w * 0.5) ** 2 + (y - h * 0.5) ** 2)
        a[d < 92, :3] = [0.96, 0.78, 0.26]
        a[(d >= 80) & (d < 94), :3] = [0.86, 0.52, 0.20]
        for px, py in [(220, 125), (285, 145), (245, 185), (295, 100)]:
            a[((x - px) ** 2 + (y - py) ** 2) < 18 ** 2, :3] = [0.88, 0.24, 0.20]
    make_sign("pizza", 512, 256, (0.94, 0.36, 0.26), draw_pizza)

    # 4) Vertical Arcade Star Sign
    def draw_arcade(a, x, y, w, h):
        d = np.sqrt((x - w * 0.5) ** 2 + (y - h * 0.55) ** 2)
        a[d < 72, :3] = [0.99, 0.82, 0.20]
        a[(y > h * 0.15) & (y < h * 0.28) & (x > 36) & (x < w - 36), :3] = [0.36, 0.86, 0.94]
    make_sign("arcade", 256, 512, (0.34, 0.20, 0.56), draw_arcade)

    return mats

def populate_city_exterior_dressing(all_glbs, tex_dir, col_ext, col_proto):
    slog("=== STEP 2: Populating Rich City Exterior Decorations, Glowing Signs & Street Props ===")
    sign_mats = bake_glowing_sign_mats(tex_dir)
    m_frame = make_toon_mat("V7_SignFrame", (0.94, 0.74, 0.24), rough=0.45)
    m_bulb  = make_toon_mat("V7_StreetLampGlow", (1.0, 0.92, 0.62), rough=0.2, emit_rgb=(1.0, 0.90, 0.55), emit_str=3.4)
    m_wire  = make_toon_mat("V7_StringWire", (0.16, 0.17, 0.24), rough=0.7)

    # 1) 12 Vibrant Glowing Vertical & Horizontal Storefront Signs along Main Ave & Financial Core!
    sign_spots = [
        ("ramen",  (-12.2, -10.5, 9.2),  2.4, 5.2, (0, 0,  90)),
        ("coffee", ( 12.2, -10.5, 9.4),  2.4, 5.2, (0, 0, -90)),
        ("arcade", (-12.2,  72.0, 10.6), 2.6, 5.6, (0, 0,  90)),
        ("ramen",  ( 12.2,  72.0, 10.4), 2.6, 5.6, (0, 0, -90)),
        ("coffee", (-12.2, 106.0, 10.2), 2.6, 5.6, (0, 0,  90)),
        ("arcade", ( 12.2, 106.0, 10.8), 2.6, 5.6, (0, 0, -90)),
        ("pizza",  (-12.2, 128.0,  9.2), 6.2, 3.2, (0, 0,  90)),
        ("pizza",  ( 12.2, 128.0,  9.2), 6.2, 3.2, (0, 0, -90)),
        ("coffee", (-72.0, 106.0, 10.5), 2.6, 5.6, (0, 0,  90)),
        ("ramen",  ( 72.0, 106.0, 10.5), 2.6, 5.6, (0, 0, -90)),
        ("arcade", (-42.0, 156.0,  9.6), 2.8, 5.8, (0, 0,   0)),
        ("pizza",  ( 42.0, 156.0,  9.6), 6.4, 3.2, (0, 0,   0)),
    ]
    for si, (sk, loc, sw, sh, rot) in enumerate(sign_spots):
        make_box(f"V7_SignFrm_{si}", loc, (sw + 0.45, 0.36, sh + 0.45), m_frame, col_ext, rot_deg=rot, ink=0.04)
        yaw = math.radians(rot[2])
        make_uv_panel(f"V7_SignArt_{si}", (loc[0] + math.sin(yaw) * 0.22, loc[1] - math.cos(yaw) * 0.22, loc[2]), sw, sh, sign_mats[sk], col_ext, rot_deg=rot)

    # 2) Glowing Warm Streetlamp Bulbs (drives dreamy radial Fog Glow & golden Lens Flare on streets!)
    bulb_cnt = 0
    for ly in (-38, -18, 2, 22, 42, 68, 98, 122, 140):
        for sx in (-8.3, 8.3):
            ld.create_lens_flare_orb(f"V7_LampBulb_{bulb_cnt}", (sx, float(ly), 5.05), radius=0.22, strength=3.4, col=col_ext)
            bulb_cnt += 1
    for sy in (88, 148):
        for sx in (-125, -42, 42, 90, 138):
            ld.create_lens_flare_orb(f"V7_FinBulb_{bulb_cnt}", (float(sx) + 4.5, float(sy) + 7.3, 5.25), radius=0.24, strength=3.4, col=col_ext)
            bulb_cnt += 1

    # 3) Festive Glowing Warm Café String Lights across Main Ave Sidewalk & Halo Grand Plaza!
    for si, (pA, pB) in enumerate([
        (Vector((-11.8, -24.5, 4.4)), Vector((-8.6, -24.5, 4.6))),
        (Vector((-11.8, -31.5, 4.4)), Vector((-8.6, -31.5, 4.6))),
        (Vector((-13.5, 166.0, 5.4)), Vector(( 13.5, 166.0, 5.4))),
        (Vector((-13.5, 172.0, 5.4)), Vector(( 13.5, 172.0, 5.4))),
    ]):
        for bi in range(1, 7):
            bp = pA.lerp(pB, bi / 7.0)
            bp.z -= 0.45 * math.sin(math.pi * bi / 7.0)
            ld.create_lens_flare_orb(f"V7_StrBulb_{si}_{bi}", bp, radius=0.11, strength=3.6, col=col_ext)

    # 4) Everyday Street Furniture & Commercial Props from Your GitHub Packs!
    p_defs = [
        ("cafe_set",  "Outdoor_Set_Green",         2.25, 0.018),
        ("a_frame",   "A_Frame_Sign",              1.05, 0.015),
        ("vend_cola", "Prop_Vending_Cola",         1.92, 0.018),
        ("vend_wat",  "Prop_Vending_Water",        1.92, 0.018),
        ("hotdog",    "Prop_HotDogCart",           2.20, 0.018),
        ("fruit",     "Prop_FruitStand",           2.05, 0.018),
        ("phone_red", "Street_26_Phone_Booth_Red", 2.35, 0.018),
        ("mail_blue", "Street_11_Mailbox_Blue",    1.22, 0.015),
        ("news_red",  "Street_24_Newspaper_Box_Red",1.12, 0.015),
        ("hydrant",   "Street_03_Fire_Hydrant_Red",0.80, 0.012),
        ("meter",     "Street_20_Parking_Meter",   1.25, 0.012),
        ("planter",   "Prop_Planter",              1.05, 0.015),
        ("trash",     "Street_05_Trash_Bin_Green", 0.98, 0.015),
        ("taxi_st",   "low-poly-taxi-stand",       3.10, 0.020),
        ("atm",       "town-atm-booth",            2.35, 0.018),
    ]
    pr = {}
    for k, stem, th, ink in p_defs:
        gp = find_glb(all_glbs, stem)
        if gp:
            loaded = load_prop_proto(f"Ext_{k}", gp, col_proto, target_h=th, ink_thick=ink)
            if loaded: pr[k] = loaded

    placed = 0
    for idx_y, cy in enumerate([-84, -68, -22, 8, 18, 46, 62, 102, 118, 132]):
        spawn_p(pr.get("cafe_set" if idx_y % 2 == 0 else "planter"), f"Ext_MainW_{idx_y}", (-10.8, float(cy), 0.18), 90, col_ext)
        spawn_p(pr.get("a_frame" if idx_y % 2 == 0 else "vend_cola"), f"Ext_MainE_{idx_y}", ( 10.8, float(cy), 0.18), -90, col_ext)
        spawn_p(pr.get("meter" if idx_y % 2 == 0 else "hydrant"), f"Ext_CurbW_{idx_y}", (-8.3, float(cy) + 2.5, 0.18), 90, col_ext)
        spawn_p(pr.get("trash" if idx_y % 2 == 0 else "mail_blue"), f"Ext_CurbE_{idx_y}", ( 8.3, float(cy) - 2.5, 0.18), -90, col_ext)
        placed += 4
    for i, (k, loc, yaw) in enumerate([
        ("hotdog",   ( 11.0,  26.0, 0.18), -90), ("fruit",    (-11.2,  14.0, 0.18),  90),
        ("phone_red",( 11.0,  56.0, 0.18), -90), ("phone_red",(-11.0, 112.0, 0.18),  90),
        ("news_red", (-11.0,   4.0, 0.18),  90), ("atm",      ( 11.0, 112.0, 0.18), -90),
        ("taxi_st",  (-11.0, 138.0, 0.18),  90), ("taxi_st",  ( 11.0, 138.0, 0.18), -90),
        ("vend_wat", ( 11.0, -24.0, 0.18), -90), ("hotdog",   ( 78.0,  46.0, 0.02), 180),
        ("cafe_set", (-38.0, 140.0, 0.02),   0), ("cafe_set", ( 38.0, 140.0, 0.02),   0),
    ]):
        spawn_p(pr.get(k), f"Ext_HeroProp_{i}", loc, yaw, col_ext); placed += 1
    slog(f"  [EXTERIOR DRESSING OK] Added 12 glowing signs, {bulb_cnt} glowing streetlight bulbs, café string lights & {placed} street props.")

# ==============================================================================
# 4. LIVED-IN HOUSE & SCHOOL INTERIOR DECORATIONS (REAL GITHUB INTERIOR PROPS!)
# ==============================================================================
def populate_lived_in_interiors(all_glbs, col_int, col_proto):
    slog("=== STEP 3: Dressing Hero's Apartment & School Interiors w/ Everyday Lived-In Props ===")
    i_defs = [
        ("laptop",     "laptop",               0.26, "kenney_furniture_kit"),
        ("books",      "books",                0.28, "kenney_furniture_kit"),
        ("book_set",   "book_set",             0.28, "kaykit_furniture_bits"),
        ("armchair",   "armchair_pillows",     0.92, "kaykit_furniture_bits"),
        ("floor_lamp", "lampRoundFloor",       1.65, "kenney_furniture_kit"),
        ("table_lamp", "lamp_table",           0.46, "kaykit_furniture_bits"),
        ("cactus",     "cactus_small_A",       0.38, "kaykit_furniture_bits"),
        ("potted",     "pottedPlant",          0.88, "kenney_furniture_kit"),
        ("bookcase",   "bookcaseOpen",         1.85, "kenney_furniture_kit"),
        ("shelf_dec",  "shelf_B_small_decorated", 0.52, "kaykit_furniture_bits"),
        ("box_open",   "cardboardBoxOpen",     0.42, "kenney_furniture_kit"),
        ("trash_in",   "trashcan",             0.40, "kenney_furniture_kit"),
        ("coat_rack",  "coatRackStanding",     1.78, "kenney_furniture_kit"),
        ("coffee_m",   "kitchenCoffeeMachine", 0.42, "kenney_furniture_kit"),
        ("toaster",    "toaster",              0.24, "kenney_furniture_kit"),
        ("microwave",  "kitchenMicrowave",     0.34, "kenney_furniture_kit"),
        ("blender",    "kitchenBlender",       0.38, "kenney_furniture_kit"),
        ("pot_stew",   "pot-stew",             0.24, "kenney_food_kit"),
        ("plate_din",  "plate-dinner",         0.08, "kenney_food_kit"),
        ("mug",        "mug",                  0.14, "kenney_food_kit"),
        ("cake",       "cake",                 0.22, "kenney_food_kit"),
        ("croissant",  "croissant",            0.10, "kenney_food_kit"),
        ("apple",      "apple",                0.10, "kenney_food_kit"),
        ("doormat",    "rugDoormat",           0.04, "kenney_furniture_kit"),
    ]
    pr = {}
    for k, stem, th, hint in i_defs:
        gp = find_glb(all_glbs, stem, pack_hint=hint)
        if gp:
            loaded = load_prop_proto(f"Int_{k}", gp, col_proto, target_h=th, ink_thick=0.008)
            if loaded: pr[k] = loaded

    Z2 = 3.68  # Hero Apartment Floor 2!
    Z1 = 0.22  # School Ground Floor!
    cnt = 0

    # --- A) HERO'S LAVENDER BEDROOM (X=[-22.2..-12.8], Y=[-24.6..-17.3], Z=3.68) ---
    bed_items = [
        ("laptop",     (-15.55, -17.92, Z2 + 0.79), 170),  # On yellow study desk!
        ("books",      (-16.15, -17.85, Z2 + 0.79),  25),  # Stacked books on desk!
        ("mug",        (-15.10, -18.08, Z2 + 0.79), -20),  # Study mug on desk!
        ("cactus",     (-18.52, -17.82, Z2 + 0.63),  15),  # Cute cactus on nightstand!
        ("armchair",   (-14.20, -22.90, Z2),        135),  # Cozy reading corner armchair!
        ("floor_lamp", (-13.45, -23.60, Z2),          0),  # Tall standing bedroom lamp!
        ("bookcase",   (-21.65, -22.85, Z2),         90),  # Open bookcase by back window!
        ("box_open",   (-19.20, -24.15, Z2),         12),  # Lived-in storage box by wardrobe!
        ("trash_in",   (-14.40, -18.10, Z2),          0),  # Study desk wastebasket!
        ("potted",     (-13.35, -18.25, Z2),         30),  # Corner greenery!
    ]
    for k, loc, yaw in bed_items:
        spawn_p(pr.get(k), f"BedDec_{cnt}_{k}", loc, yaw, col_int); cnt += 1

    # Glowing warm bulb inside Hero's standing floor lamp & desk lamp (exact oz8jscnaPDo halation!)
    ld.create_lens_flare_orb("Bed_FloorLampGlow", (-13.45, -23.60, Z2 + 1.50), radius=0.14, strength=4.2, col=col_int)
    ld.create_lens_flare_orb("Bed_DeskLampGlow",  (-16.05, -17.77, Z2 + 1.18), radius=0.08, strength=3.6, col=col_int)

    # --- B) HERO'S HALLWAY (Y=[-32.0..-25.0], Z=3.68) ---
    hall_items = [
        ("table_lamp", (-15.55, -25.35, Z2 + 0.87),   0),  # Glowing console table lamp!
        ("books",      (-14.55, -25.35, Z2 + 0.87),  10),
        ("coat_rack",  (-21.60, -25.85, Z2),         45),
        ("doormat",    (-21.45, -29.80, Z2 + 0.01),  90),
        ("potted",     (-13.40, -31.20, Z2),        -25),
    ]
    for k, loc, yaw in hall_items:
        spawn_p(pr.get(k), f"HallDec_{cnt}_{k}", loc, yaw, col_int); cnt += 1
    ld.create_lens_flare_orb("Hall_ConsoleLampGlow", (-15.55, -25.35, Z2 + 1.22), radius=0.11, strength=3.8, col=col_int)

    # --- C) HERO'S KITCHEN & DINING NOOK (Y=[-38.7..-32.3], Z=3.68) ---
    kit_items = [
        ("coffee_m",  (-19.55, -38.25, Z2 + 0.93),   0),
        ("toaster",   (-18.70, -38.25, Z2 + 0.93),   8),
        ("microwave", (-16.10, -38.25, Z2 + 0.93),   0),
        ("blender",   (-15.30, -38.25, Z2 + 0.93), -15),
        ("pot_stew",  (-17.45, -38.22, Z2 + 0.93),  20),
        ("cake",      (-17.20, -35.20, Z2 + 0.79),   0),  # Birthday cake centerpiece on dining table!
        ("plate_din", (-16.72, -35.20, Z2 + 0.79),   0),
        ("plate_din", (-17.68, -35.20, Z2 + 0.79), 180),
        ("mug",       (-16.90, -34.82, Z2 + 0.79),  35),
        ("croissant", (-17.48, -34.88, Z2 + 0.79), -20),
        ("apple",     (-17.25, -35.62, Z2 + 0.79),  10),
        ("trash_in",  (-14.40, -38.15, Z2),          0),
    ]
    for k, loc, yaw in kit_items:
        spawn_p(pr.get(k), f"KitDec_{cnt}_{k}", loc, yaw, col_int); cnt += 1

    # --- D) SCHOOL CLASSROOM & NURSE'S OFFICE (Z=0.22) ---
    sch_items = [
        ("laptop",   (38.60, -35.25, Z1 + 0.82),  90),  # Teacher laptop on desk!
        ("mug",      (38.55, -35.95, Z1 + 0.82), -15),  # Teacher coffee mug!
        ("books",    (38.60, -36.15, Z1 + 0.82),  12),
        ("bookcase", (28.60, -32.85, Z1),        -90),  # Classroom back-wall bookcase 1!
        ("bookcase", (28.60, -38.10, Z1),        -90),  # Classroom back-wall bookcase 2!
        ("potted",   (40.15, -32.45, Z1),         25),  # Classroom corner plant!
        ("trash_in", (40.10, -38.65, Z1),          0),  # Classroom wastebasket!
        # Student notebooks/books on desks!
        ("book_set", (36.20, -33.40, Z1 + 0.77),  90),
        ("books",    (33.50, -35.50, Z1 + 0.77),  85),
        ("book_set", (30.80, -33.40, Z1 + 0.77),  95),
        ("books",    (30.80, -37.60, Z1 + 0.77),  88),
        # Nurse's Office extra lived-in desk props!
        ("laptop",   (22.35, -35.25, Z1 + 0.79), -90),
        ("books",    (22.45, -35.65, Z1 + 0.79),  15),
        ("trash_in", (23.60, -36.10, Z1),          0),
    ]
    for k, loc, yaw in sch_items:
        spawn_p(pr.get(k), f"SchDec_{cnt}_{k}", loc, yaw, col_int); cnt += 1
    ld.create_lens_flare_orb("Nurse_DeskLampGlow", (22.30, -34.35, Z1 + 1.12), radius=0.09, strength=3.6, col=col_int)
    slog(f"  [LIVED-IN INTERIORS OK] Placed {cnt} everyday props + glowing interior lamps across Hero Apt & School.")

# ==============================================================================
# 5. MODULAR DIAGONAL WARM SUNRAYS & GOLDEN LENS FLARE BEACONS (`ATP_V7_SunraysAndGlow`)
# ==============================================================================
def build_modular_sunrays_and_flare_rig(col_rays):
    slog("=== STEP 4: Adding Modular Warm Diagonal Sunrays (Interiors + Streets) & Sun Flare Rig ===")
    Z2, Z1 = 3.68, 0.22
    # Interior window sunbeams (Hero Bedroom, Hero Hallway Balcony, School Classroom!)
    rays = [
        ("Sunray_HeroBed_Front1", (-12.70, -20.2, Z2 + 2.45), (-16.6, -20.8, Z2 + 0.02), 1.4, 2.5, 0.68),
        ("Sunray_HeroBed_Front2", (-12.70, -21.6, Z2 + 2.45), (-16.6, -22.2, Z2 + 0.02), 1.3, 2.4, 0.58),
        ("Sunray_HeroHall_Balc",  (-12.70, -28.2, Z2 + 2.35), (-16.8, -28.6, Z2 + 0.02), 1.8, 3.0, 0.62),
        ("Sunray_SchoolCls_W1",   ( 32.40, -39.2, Z1 + 2.55), ( 33.4, -34.6, Z1 + 0.02), 2.8, 4.4, 0.65),
        ("Sunray_SchoolCls_W2",   ( 37.10, -39.2, Z1 + 2.55), ( 38.0, -34.6, Z1 + 0.02), 2.8, 4.4, 0.62),
        # Outdoor cinematic diagonal golden-hour shafts across Main Avenue & Halo Grand Plaza!
        ("Sunray_MainAve_Shaft1", (-14.0,  16.0, 26.0), (  4.0,  12.0, 0.1),  5.5, 11.0, 0.34),
        ("Sunray_MainAve_Shaft2", (-14.0,  46.0, 28.0), (  4.0,  42.0, 0.1),  6.0, 12.0, 0.32),
        ("Sunray_HaloPlaza_Shaft",(-22.0, 168.0, 42.0), (  4.0, 164.0, 0.2),  8.5, 16.0, 0.30),
    ]
    for nm, p0, p1, wt, wb, st in rays:
        ld.create_sunray_shaft(nm, p0, p1, wt, wb, col_rays, strength=st)

    # High Golden Sun Orb in upper sky (gives subtle warm anamorphic lens flare on wide skyline/avenue shots!)
    ld.create_lens_flare_orb("ATP_SunFlare_Beacon", (-165.0, 280.0, 195.0), radius=6.5, strength=5.0, col=col_rays)
    slog(f"  [SUNRAYS & LENS FLARE OK] Built {len(rays)} modular diagonal golden sunbeam shafts + sky sun flare orb.")

# ==============================================================================
# 6. FAST FREE-CPU QA RENDERER (4-PANEL PROOF OF SUNRAYS, GLOW, LENS FLARE & PROPS!)
# ==============================================================================
def configure_fast_qa(rx, ry, samples=4):
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):
        try: sc.render.engine = eng; break
        except TypeError: pass
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    ee = sc.eevee
    for attr, val in (("taa_render_samples", samples), ("use_raytracing", False), ("use_gtao", False),
                      ("shadow_ray_count", 1), ("shadow_step_count", 2), ("shadow_resolution_scale", 0.5)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = -0.06
    return sc

def aim_cam(cam, loc, target, lens=24.0):
    cam.location = Vector(loc); cam.data.lens = lens; cam.data.clip_end = 3500.0
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def stitch_grid_png(img_paths, cols, out_png):
    imgs = []
    for p in img_paths:
        im = bpy.data.images.load(p, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape((im.size[1], im.size[0], 4))
        bpy.data.images.remove(im); imgs.append(arr)
    h, w, _ = imgs[0].shape
    rows = math.ceil(len(imgs) / float(cols))
    canvas = np.ones((rows * h, cols * w, 4), dtype=np.float32) * 0.08; canvas[:, :, 3] = 1.0
    for idx, arr in enumerate(imgs):
        r, c = idx // cols, idx % cols
        canvas[(rows - 1 - r) * h:(rows - r) * h, c * w:(c + 1) * w] = arr
    out_im = bpy.data.images.new("_st", width=cols * w, height=rows * h, alpha=True)
    out_im.pixels.foreach_set(canvas.ravel()); out_im.filepath_raw = out_png; out_im.file_format = 'PNG'; out_im.save()
    bpy.data.images.remove(out_im)

def append_hero_at(hero_blend, loc, yaw_deg, col):
    with bpy.data.libraries.load(hero_blend, link=False) as (df, dt): dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    roots = [o for o in objs if o.parent is None]
    for o in objs:
        col.objects.link(o)
        if o.type == 'ARMATURE' and o.animation_data: o.animation_data.action = None
    for r in roots:
        r.location = Vector(loc); r.rotation_euler = (0, 0, math.radians(yaw_deg))
    return objs

def render_phase2_qa_sheet(out_dir, hero_v5_blend):
    sc = configure_fast_qa(768, 432, samples=4)
    cam = bpy.data.objects.new("P2D_QACam", bpy.data.cameras.new("P2D_QACam"))
    sc.collection.objects.link(cam); sc.camera = cam

    col_h = get_col("QA_P2D_TempHero")
    Z2, Z1 = 3.68, 0.22
    h_bed = append_hero_at(hero_v5_blend, (-16.8, -20.9, Z2), 145.0, col_h)
    h_cls = append_hero_at(hero_v5_blend, ( 31.8, -33.6, Z1), -70.0, col_h)
    h_ave = append_hero_at(hero_v5_blend, ( -9.6,   7.0, 0.18), -35.0, col_h)

    col_apt_up = bpy.data.collections.get("HeroApt_UpperFloors_Roof")
    col_sch_up = bpy.data.collections.get("School_UpperFloors_Roof")

    panels = []
    # Panel 1 (TL): Hero's Sunlit Lavender Bedroom (Diagonal Sunrays, Laptop, Books, Armchair, Glowing Floor Lamp & Spike-Free Hero!)
    if col_apt_up: col_apt_up.hide_render = True
    aim_cam(cam, (-20.4, -22.2, Z2 + 1.95), (-14.8, -19.8, Z2 + 1.10), lens=23.0)
    p1 = os.path.join(out_dir, "_v7_bed_sunrays.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); panels.append(p1)

    # Panel 2 (TR): Hero's Lived-In Kitchen & Dining Nook (Coffee Machine, Toaster, Cake, Plates & Hallway Lamp!)
    aim_cam(cam, (-14.0, -33.2, Z2 + 2.15), (-18.6, -37.2, Z2 + 0.95), lens=23.0)
    p2 = os.path.join(out_dir, "_v7_kitchen_decor.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); panels.append(p2)
    if col_apt_up: col_apt_up.hide_render = False

    # Panel 3 (BL): School Classroom w/ Morning Golden Sunrays, Bookshelves, Teacher Laptop & Notebooks!
    if col_sch_up: col_sch_up.hide_render = True
    aim_cam(cam, (29.2, -37.2, Z1 + 2.25), (39.0, -35.0, Z1 + 1.15), lens=23.0)
    p3 = os.path.join(out_dir, "_v7_class_sunrays.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); panels.append(p3)
    if col_sch_up: col_sch_up.hide_render = False

    # Panel 4 (BR): Main Avenue Outdoor Set Dressing (Glowing Signs, Streetlamp Halation, Café Props, Sunbeams & Lens Flare!)
    aim_cam(cam, (-3.5, -10.5, 4.4), (0.0, 42.0, 8.5), lens=26.0)
    p4 = os.path.join(out_dir, "_v7_ave_flare.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); panels.append(p4)

    out_qa = os.path.join(out_dir, "atp_v7_phase2_dressing_sunrays_qa.png")
    stitch_grid_png(panels, cols=2, out_png=out_qa)
    slog(f"[QA RENDERED] {os.path.basename(out_qa)}")

    for o in h_bed + h_cls + h_ave:
        if o and o.name in bpy.data.objects: bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, hero_v5_blend, out_dir = argv[0], argv[1], argv[2]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_p2_unzip")
    tex_dir = os.path.join(out_dir, "_p2_tex")

    bpy.ops.wm.open_mainfile(filepath=os.path.join(in_dir, "stryga_atp_city_master_v6.blend"))
    all_glbs = index_glbs(in_dir, work)

    col_proto = get_col("_ATP_V7_P2_Prototypes")
    col_ext   = get_col("ATP_V7_ExteriorSetDressing")
    col_int   = get_col("ATP_V7_InteriorDecor")
    col_rays  = get_col("ATP_V7_SunraysAndGlow")

    upgrade_environment_surface_textures(tex_dir)
    populate_city_exterior_dressing(all_glbs, tex_dir, col_ext, col_proto)
    populate_lived_in_interiors(all_glbs, col_int, col_proto)
    build_modular_sunrays_and_flare_rig(col_rays)

    # Apply Universal Stryga Lookdev V2 (2D Shine + Warm Rim + Fog Glow + Lens Flare) City-Wide!
    mc, _ = ld.apply_lookdev_to_current_scene(is_character_file=False, add_rigged_outlines=False, enable_lens_flare=True)
    slog(f"[CITY LOOKDEV V2 SYNCED] Upgraded {mc} city/prop/interior materials + Fog Glow + Golden Lens Flare.")

    col_proto.hide_viewport = True
    col_proto.hide_render = True

    render_phase2_qa_sheet(out_dir, hero_v5_blend)

    # Export GLB-safe Master V7 Dressed City (with clean Principled + Coat shine!)
    ld.set_glb_export_mode(True)
    hidden_cols = {
        bpy.data.collections.get("_ATP_Prototypes"),
        bpy.data.collections.get("_ATP_P2_Prototypes"),
        bpy.data.collections.get("_ATP_GH_SwapProtos"),
        bpy.data.collections.get("_ATP_V6_Prototypes"),
        col_proto,
        col_rays,  # Exclude translucent sunbeam planes from mobile solid GLB viewer
    }
    bpy.ops.object.select_all(action='DESELECT')
    mesh_cnt = 0
    for o in bpy.data.objects:
        if o.type != 'MESH': continue
        if any(c in hidden_cols for c in o.users_collection): continue
        o.select_set(True); mesh_cnt += 1
    out_glb = os.path.join(out_dir, "stryga_atp_city_master_v7_dressed.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED V7 DRESSED GLB] stryga_atp_city_master_v7_dressed.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB, {mesh_cnt} meshes)")

    # Restore full EEVEE 2D-Shine + Sunrays + Lens Flare & Archive .blend for Phase 3!
    ld.set_glb_export_mode(False)
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    out_blend = os.path.join(out_dir, "stryga_atp_city_master_v7_dressed.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED V7 DRESSED BLEND] stryga_atp_city_master_v7_dressed.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "phase2_dressing_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
