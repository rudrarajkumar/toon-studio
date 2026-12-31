import bpy
import bmesh
import math
import os
import sys
import random
import zipfile
import numpy as np
from mathutils import Vector

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def srgb(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def srgb_to_linear_np(arr):
    a = np.clip(arr, 0.0, 1.0).astype(np.float32)
    return np.where(a <= 0.04045, a / 12.92, np.power((a + 0.055) / 1.055, 2.4))

def linear_to_srgb_np(arr):
    a = np.clip(arr, 0.0, 1.0).astype(np.float32)
    return np.where(a <= 0.0031308, a * 12.92, 1.055 * np.power(a, 1.0 / 2.4) - 0.055)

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

def set_smooth(me):
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()

def save_rgba_png(srgb_arr, path):
    """Exact sRGB -> Linear conversion before Blender PNG write (true color in Blender AND GLB!)."""
    h, w, _ = srgb_arr.shape
    lin = np.empty_like(srgb_arr, dtype=np.float32)
    lin[:, :, :3] = srgb_to_linear_np(srgb_arr[:, :, :3])
    lin[:, :, 3]  = np.clip(srgb_arr[:, :, 3], 0.0, 1.0)
    img = bpy.data.images.new("_tmp_p", width=w, height=h, alpha=True)
    img.pixels.foreach_set(lin.ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def make_ink_mat():
    """Refined architectural slate-indigo comic ink (#26293D) matching A ta place."""
    m = bpy.data.materials.get("ATP_InkOutline")
    if m:
        return m
    m = bpy.data.materials.new("ATP_InkOutline")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (srgb(0.15), srgb(0.16), srgb(0.24), 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "use_backface_culling_shadow"):
        m.use_backface_culling_shadow = True
    return m

def make_toon_mat(name, rgb, rough=0.86, spec=0.08, metal=0.0, coat=0.0, alpha=1.0, emit_rgb=None, emit_str=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.22
    if alpha < 0.99:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = 'BLENDED'
        elif hasattr(m, "blend_method"):
            m.blend_method = 'BLEND'
    if emit_rgb is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (srgb(emit_rgb[0]), srgb(emit_rgb[1]), srgb(emit_rgb[2]), 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_str
    return m

def make_tex_mat(name, png_path, rough=0.84, spec=0.10, emit_str=0.0, repeat=True, unlit=False, backface_cull=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(png_path, check_existing=False)
    im.pack()
    tex.image = im
    tex.extension = 'REPEAT' if repeat else 'EXTEND'
    if unlit:
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], out_n.inputs["Surface"])
    else:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = spec
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if emit_str > 0.0 and "Emission Color" in bsdf.inputs:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emit_str
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    if backface_cull:
        mat.use_backface_culling = True
        if hasattr(mat, "use_backface_culling_shadow"):
            mat.use_backface_culling_shadow = True
    return mat

# ==============================================================================
# 1. CLEAN LUMINOUS CEL-SHADED STORYBOOK SKY BOWL (ZERO MUDDY BLACK BLOBS!)
# ==============================================================================
def resize_rgb_bilinear(src, out_h, out_w):
    sh, sw, _ = src.shape
    ys = np.linspace(0, sh - 1, out_h)
    xs = np.linspace(0, sw - 1, out_w)
    y0 = np.floor(ys).astype(np.int32); x0 = np.floor(xs).astype(np.int32)
    y1 = np.minimum(y0 + 1, sh - 1);   x1 = np.minimum(x0 + 1, sw - 1)
    wy = (ys - y0)[:, None, None];     wx = (xs - x0)[None, :, None]
    top = src[y0[:, None], x0[None, :]] * (1.0 - wx) + src[y0[:, None], x1[None, :]] * wx
    bot = src[y1[:, None], x0[None, :]] * (1.0 - wx) + src[y1[:, None], x1[None, :]] * wx
    return top * (1.0 - wy) + bot * wy

def bake_clean_cel_sky_from_hdr(hdr_path, out_png, mat_name, preset="partly_cloudy"):
    """
    Extracts real cloud silhouettes from the user's selected Poly Haven HDRIs and renders them
    into a LUMINOUS, AIRY A-ta-place storybook sky (exact 1000327594.jpg look):
      - Clean warm-cream horizon -> pastel baby blue -> sunlit cerulean zenith
      - Crisp 2-tone sunlit white clouds (warm white lit tops + soft pale sky-blue undersides)
      - Delicate pastel-slate cloud outline (NEVER dark muddy black smudges!)
    """
    im = bpy.data.images.load(hdr_path, check_existing=False)
    w, h = im.size[0], im.size[1]
    raw = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))[:, :, :3]
    bpy.data.images.remove(im)

    y_start = h // 2
    hemi = resize_rgb_bilinear(raw[y_start:, :, :], 512, 1024)
    # Softly normalize HDR luminance strictly to extract real cloud shapes cleanly
    lum_raw = 0.299 * hemi[:, :, 0] + 0.587 * hemi[:, :, 1] + 0.114 * hemi[:, :, 2]
    p95 = float(np.percentile(lum_raw, 96)) + 1e-4
    ln = np.clip(lum_raw / p95, 0.0, 1.5)
    c_max = np.max(hemi, axis=2)
    c_min = np.min(hemi, axis=2)
    sat = (c_max - c_min) / np.maximum(c_max, 1e-4)

    # Smooth cloud density field from real HDR sky
    if preset == "overcast":
        cloud_raw = np.clip((ln - 0.18) * 1.6, 0.0, 1.0)
        sky_bot = np.array([0.85, 0.88, 0.91], dtype=np.float32)
        sky_mid = np.array([0.74, 0.80, 0.87], dtype=np.float32)
        sky_top = np.array([0.58, 0.67, 0.78], dtype=np.float32)
        cld_hi  = np.array([0.96, 0.97, 0.98], dtype=np.float32)
        cld_sh  = np.array([0.76, 0.81, 0.87], dtype=np.float32)
        cld_rim = np.array([0.55, 0.62, 0.72], dtype=np.float32)
    elif preset == "golden":
        cloud_raw = np.clip((0.36 - sat) * 3.8, 0.0, 1.0) * np.clip((ln - 0.14) * 2.4, 0.0, 1.0)
        sky_bot = np.array([0.99, 0.88, 0.70], dtype=np.float32)
        sky_mid = np.array([0.82, 0.89, 0.96], dtype=np.float32)
        sky_top = np.array([0.46, 0.72, 0.92], dtype=np.float32)
        cld_hi  = np.array([1.00, 0.97, 0.90], dtype=np.float32)
        cld_sh  = np.array([0.88, 0.82, 0.82], dtype=np.float32)
        cld_rim = np.array([0.62, 0.64, 0.76], dtype=np.float32)
    else:  # partly_cloudy — EXACT A ta place sunlit storybook daylight!
        cloud_raw = np.clip((0.40 - sat) * 3.5, 0.0, 1.0) * np.clip((ln - 0.18) * 2.5, 0.0, 1.0)
        sky_bot = np.array([0.97, 0.95, 0.85], dtype=np.float32)  # warm creamy horizon (1000327594.jpg!)
        sky_mid = np.array([0.72, 0.89, 0.98], dtype=np.float32)  # airy pastel baby blue
        sky_top = np.array([0.42, 0.73, 0.94], dtype=np.float32)  # luminous sunlit cerulean zenith
        cld_hi  = np.array([0.99, 0.99, 0.97], dtype=np.float32)  # pure sunlit warm white clouds
        cld_sh  = np.array([0.81, 0.89, 0.96], dtype=np.float32)  # soft cel-shaded sky-blue cloud belly
        cld_rim = np.array([0.52, 0.68, 0.84], dtype=np.float32)  # delicate crisp storybook cloud contour!

    # Smooth cloud field gently (2 passes) for clean hand-painted cel edges
    cm = cloud_raw.copy()
    for _ in range(3):
        cm = (np.roll(cm, -1, 0) + np.roll(cm, 1, 0) + np.roll(cm, -1, 1) + np.roll(cm, 1, 1) + 4.0 * cm) / 8.0

    # Fade clouds smoothly out right at the bottom 10% horizon band so horizon glows warm & clean!
    vv = np.linspace(0.0, 1.0, 512, dtype=np.float32)[:, None]
    horiz_fade = np.clip((vv - 0.06) / 0.14, 0.0, 1.0)
    cm *= horiz_fade

    # Smooth 3-stop sunlit sky gradient
    t1 = np.clip(vv / 0.34, 0.0, 1.0)[:, :, None]
    t2 = np.clip((vv - 0.34) / 0.66, 0.0, 1.0)[:, :, None]
    sky_grad = sky_bot * (1.0 - t1) + sky_mid * t1
    sky_grad = sky_grad * (1.0 - t2) + sky_top * t2

    # Crisp 2-tone cel cloud mask (body + sunlit top puff shifted slightly upward!)
    cld_body = np.clip((cm - 0.24) * 14.0, 0.0, 1.0)
    cm_up = np.roll(cm, -6, 0)
    cld_lit = np.clip((cm_up - 0.26) * 12.0, 0.0, 1.0) * cld_body

    # Delicate clean cartoon rim contour strictly around outer cloud edge (width ~2px, soft slate-blue!)
    gx = np.roll(cld_body, -1, 1) - np.roll(cld_body, 1, 1)
    gy = np.roll(cld_body, -1, 0) - np.roll(cld_body, 1, 0)
    rim = np.clip(np.sqrt(gx * gx + gy * gy) * 1.4, 0.0, 0.65)

    # Composite: Sky -> Cel Cloud Shadow Belly -> Sunlit White Cloud Top -> Delicate Comic Rim!
    cld_col = cld_sh * (1.0 - cld_lit[:, :, None]) + cld_hi * cld_lit[:, :, None]
    out_rgb = sky_grad * (1.0 - cld_body[:, :, None]) + cld_col * cld_body[:, :, None]
    out_rgb = out_rgb * (1.0 - rim[:, :, None]) + cld_rim * rim[:, :, None]

    rgba = np.ones((512, 1024, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(out_rgb, 0.0, 1.0)
    save_rgba_png(rgba, out_png)
    slog(f"  [CLEAN CEL SKY] Baked luminous airy cel sky ({preset}) <- {os.path.basename(hdr_path)}")
    return make_tex_mat(mat_name, out_png, unlit=True, repeat=True, backface_cull=True)

def build_sky_bowl_dome(col_sky, sky_dir, tex_dir, center_xy=(0.0, 27.0), radius=548.0):
    slog("=== Building Luminous 360° Cel-Shaded Sky Bowl (Matches 1000327594.jpg!) ===")
    sky_mats = []
    for mname, hfile, preset in [
        ("SkyBowl_PartlyCloudy", "kloofendal_48d_partly_cloudy_puresky_2k.hdr", "partly_cloudy"),
        ("SkyBowl_Kloppenheim",  "kloppenheim_06_puresky_2k.hdr",              "golden"),
        ("SkyBowl_Overcast",     "overcast_soil_puresky_2k.hdr",               "overcast"),
    ]:
        hp = os.path.join(sky_dir, hfile)
        if os.path.exists(hp):
            sky_mats.append(bake_clean_cel_sky_from_hdr(hp, os.path.join(tex_dir, f"{mname}.png"), mname, preset=preset))

    cx, cy = center_xy
    me = bpy.data.meshes.new("ATP_SkyBowl_Dome_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    segs_u, segs_v = 48, 20
    grid = []
    for j in range(segs_v + 1):
        vf = j / float(segs_v)
        elev = vf * (0.5 * math.pi)
        r_ring = radius * math.cos(elev)
        z_ring = -8.0 + (radius * 0.80) * math.sin(elev)
        grid.append([(bm.verts.new((cx + r_ring * math.cos(2.0 * math.pi * i / segs_u),
                                    cy + r_ring * math.sin(2.0 * math.pi * i / segs_u), z_ring)), i / float(segs_u), vf)
                     for i in range(segs_u + 1)])
    for j in range(segs_v):
        ra, rb = grid[j], grid[j + 1]
        for i in range(segs_u):
            v00, u00, v0 = ra[i]; v10, u10, _ = ra[i + 1]
            v11, u11, v1 = rb[i + 1]; v01, u01, _ = rb[i]
            f = bm.faces.new((v00, v01, v11, v10))
            f.loops[0][uv].uv = (u00, v0); f.loops[1][uv].uv = (u01, v1)
            f.loops[2][uv].uv = (u11, v1); f.loops[3][uv].uv = (u10, v0)
    bm.to_mesh(me); bm.free(); set_smooth(me)
    for m in sky_mats:
        me.materials.append(m)
    dome = bpy.data.objects.new("ATP_SkyBowl_Dome", me)
    dome.visible_shadow = False
    col_sky.objects.link(dome)

    # Balanced warm sunlit world fill + key sun (rich colors, crisp cel shadows, zero white-wash!)
    sc = bpy.context.scene
    w = sc.world or bpy.data.worlds.new("ATP_IslandWorld")
    sc.world = w; w.use_nodes = True
    nt = w.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground"); bg.name = "Weather_BG"
    bg.inputs["Strength"].default_value = 0.72
    env = nt.nodes.new("ShaderNodeTexEnvironment"); env.name = "Weather_EnvTex"
    for idx_h, (k_h, fn_h) in enumerate([
        ("HDR_PARTLY_CLOUDY", "kloofendal_48d_partly_cloudy_puresky_2k.hdr"),
        ("HDR_KLOPPENHEIM",   "kloppenheim_06_puresky_2k.hdr"),
        ("HDR_OVERCAST",      "overcast_soil_puresky_2k.hdr"),
    ]):
        ph = os.path.join(sky_dir, fn_h)
        if os.path.exists(ph):
            hi = bpy.data.images.load(ph, check_existing=True); hi.name = k_h; hi.pack()
            if idx_h == 0:
                env.image = hi
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out_n.inputs["Surface"])

    sun = bpy.data.objects.new("Weather_KeySun", bpy.data.lights.new("Weather_KeySun", 'SUN'))
    sun.data.energy = 2.05
    sun.data.color = (1.00, 0.96, 0.88)
    sun.data.angle = math.radians(0.9)
    sun.rotation_euler = (math.radians(44.0), math.radians(14.0), math.radians(-42.0))
    bpy.context.scene.collection.objects.link(sun)
    return dome, sky_mats

# ==============================================================================
# 2. METRIC UV-MAPPED PRIMITIVES (REFINED THIN ARCHITECTURAL OUTLINES!)
# ==============================================================================
def add_ink_hull_from_mesh(base_obj, thick, col):
    me = base_obj.data.copy(); me.name = f"{base_obj.name}_InkM"
    bm = bmesh.new(); bm.from_mesh(me); bm.normal_update()
    for v in bm.verts: v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.clear(); me.materials.append(make_ink_mat())
    o = bpy.data.objects.new(f"{base_obj.name}_Ink", me)
    o.location = base_obj.location.copy(); o.rotation_euler = base_obj.rotation_euler.copy()
    o.scale = base_obj.scale.copy(); o.visible_shadow = False
    col.objects.link(o)
    return o

def make_uv_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0,
                tile_w=12.0, tile_h=16.0, top_mat=None):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts: v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        n = f.normal
        if abs(n.z) > 0.7:
            f.material_index = 1 if top_mat is not None else 0
            for lp in f.loops:
                lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / max(sx, 1e-4), (lp.vert.co.y + sy * 0.5) / max(sy, 1e-4))
        elif abs(n.x) > 0.7:
            f.material_index = 0
            for lp in f.loops:
                lp[uv].uv = ((lp.vert.co.y + sy * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
        else:
            f.material_index = 0
            for lp in f.loops:
                lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
    bm.to_mesh(me); bm.free(); me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM"); bmi = bmesh.new(); bmesh.ops.create_cube(bmi, size=1.0)
        for v in bmi.verts: v.co = Vector((v.co.x * (sx + 2 * ink), v.co.y * (sy + 2 * ink), v.co.z * (sz + 2 * ink)))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces); bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free(); me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False; col.objects.link(oi)
    return o

def make_uv_taper(name, center_bot, bot_wh, top_wh, h, mat, col, rot_z=0.0, ink=0.0,
                  tile_w=14.0, tile_h=18.0, top_mat=None):
    bw, bd = bot_wh; tw, td = top_wh
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    vb = [bm.verts.new((-bw * 0.5, -bd * 0.5, 0)), bm.verts.new((bw * 0.5, -bd * 0.5, 0)),
          bm.verts.new((bw * 0.5, bd * 0.5, 0)), bm.verts.new((-bw * 0.5, bd * 0.5, 0))]
    vt = [bm.verts.new((-tw * 0.5, -td * 0.5, h)), bm.verts.new((tw * 0.5, -td * 0.5, h)),
          bm.verts.new((tw * 0.5, td * 0.5, h)), bm.verts.new((-tw * 0.5, td * 0.5, h))]
    spans = [bw, bd, bw, bd]
    for i in range(4):
        ni = (i + 1) % 4
        f = bm.faces.new((vb[i], vb[ni], vt[ni], vt[i])); f.material_index = 0
        u_s, v_s = spans[i] / tile_w, h / tile_h
        f.loops[0][uv].uv = (0, 0); f.loops[1][uv].uv = (u_s, 0)
        f.loops[2][uv].uv = (u_s, v_s); f.loops[3][uv].uv = (0, v_s)
    ft = bm.faces.new((vt[0], vt[1], vt[2], vt[3])); ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops: lp[uv].uv = (0.5, 0.5)
    bm.faces.new((vb[3], vb[2], vb[1], vb[0])).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center_bot); o.rotation_euler = (0, 0, math.radians(rot_z))
    col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM"); bmi = bmesh.new()
        vbi = [bmi.verts.new(((-bw * 0.5 - ink if sx < 0 else bw * 0.5 + ink), (-bd * 0.5 - ink if sy < 0 else bd * 0.5 + ink), -ink)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        vti = [bmi.verts.new(((-tw * 0.5 - ink if sx < 0 else tw * 0.5 + ink), (-td * 0.5 - ink if sy < 0 else td * 0.5 + ink), h + ink)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for i in range(4): ni = (i + 1) % 4; bmi.faces.new((vbi[i], vbi[ni], vti[ni], vti[i]))
        bmi.faces.new((vti[0], vti[1], vti[2], vti[3])); bmi.faces.new((vbi[3], vbi[2], vbi[1], vbi[0]))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces); bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free(); me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False; col.objects.link(oi)
    return o

def make_uv_cyl(name, center, r1, h, mat, col, segs=20, rot_deg=(0, 0, 0), r2=None,
                ink=0.0, smooth=False, tile_w=14.0, tile_h=16.0, top_mat=None, sx_scale=1.0, sy_scale=1.0):
    r2 = r1 if r2 is None else r2
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    rb, rt = [], []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs; ca, sa = math.cos(a), math.sin(a)
        rb.append(bm.verts.new((r1 * ca * sx_scale, r1 * sa * sy_scale, -h * 0.5)))
        rt.append(bm.verts.new((r2 * ca * sx_scale, r2 * sa * sy_scale,  h * 0.5)))
    circ = 2.0 * math.pi * 0.5 * (r1 + r2) * 0.5 * (sx_scale + sy_scale)
    u_tot = max(1.0, round(circ / tile_w)); v_tot = h / tile_h
    for i in range(segs):
        ni = (i + 1) % segs; f = bm.faces.new((rb[i], rb[ni], rt[ni], rt[i])); f.material_index = 0
        u0, u1 = u_tot * (i / float(segs)), u_tot * ((i + 1) / float(segs))
        f.loops[0][uv].uv = (u0, 0); f.loops[1][uv].uv = (u1, 0)
        f.loops[2][uv].uv = (u1, v_tot); f.loops[3][uv].uv = (u0, v_tot)
    ft = bm.faces.new(rt); ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops: lp[uv].uv = (0.5, 0.5)
    bm.faces.new(list(reversed(rb))).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
    if smooth: set_smooth(me)
    me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0: add_ink_hull_from_mesh(o, ink, col)
    return o

def make_ico(name, center, radius_xyz, mat, col, subdiv=2, ink=0.0, smooth=False):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    rx, ry, rz = radius_xyz
    for v in bm.verts: v.co = Vector((v.co.x * rx, v.co.y * ry, v.co.z * rz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
    if smooth: set_smooth(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center); col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM"); bmi = bmesh.new()
        bmesh.ops.create_icosphere(bmi, subdivisions=subdiv, radius=1.0)
        for v in bmi.verts: v.co = Vector((v.co.x * (rx + ink), v.co.y * (ry + ink), v.co.z * (rz + ink)))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces); bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free()
        if smooth: set_smooth(me_i)
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = Vector(center); oi.visible_shadow = False
        col.objects.link(oi)
    return o

# ==============================================================================
# 3. REFINED A-TA-PLACE ARCHITECTURAL FACADES (NO LEGO STICKERS!) & PAINTERLY OCEAN
# ==============================================================================
def bake_refined_facade_mat(tex_dir, name, wall_rgb, win_rgb, frame_rgb, cols=4, rows=5,
                            style="midrise", blind_prob=0.08):
    """
    Exact A-ta-place architectural window facades (1000327594.jpg & 1000327597.jpg):
      - Soft, sunlit pastel wall tones (NEVER loud primary firetruck red!)
      - Thin, refined wall-matched/light architectural frames (ZERO thick black sticker borders!)
      - Smooth sky-blue glass reflections with gentle warm-sunlit cream blinds (NO yellow night squares!)
    """
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, f"fac4_{name}.png")
    W, H = 512, 512
    img = np.ones((H, W, 4), dtype=np.float32)
    wall = np.array(wall_rgb, dtype=np.float32)
    img[:, :, :3] = wall
    soft_ink = np.clip(wall * 0.56, 0.14, 0.42)  # Soft architectural shadow crease (NOT harsh black!)
    win = np.array(win_rgb, dtype=np.float32)
    win_hi = np.clip(win + 0.14, 0.0, 1.0)
    win_dk = np.clip(win * 0.84, 0.0, 1.0)
    win_blind = np.array([0.92, 0.86, 0.72], dtype=np.float32)  # subtle warm sunlit cream blind!
    frm = np.array(frame_rgb, dtype=np.float32)
    rng = np.random.default_rng(abs(hash(name)) % (2**31))
    yy, xx = np.mgrid[0:H, 0:W]

    if style == "diagrid":
        # Sleek Blue Diagrid Glass Needle Tower (1000327594.jpg right of Halo!)
        sheen = 0.09 * np.sin((xx * 0.65 + yy * 0.45) * 0.025)
        img[:, :, :3] = np.clip(win + sheen[:, :, None], 0.0, 1.0)
        d1 = np.abs(((xx + yy) % 64) - 32) < 3
        d2 = np.abs(((xx - yy) % 64) - 32) < 3
        hz = (yy % 32) < 2
        img[d1 | d2 | hz, :3] = frm
    elif style == "halo_glass":
        # Exact Halo Tower Luminous Sky-Blue Glass w/ soft sunlit horizontal floor bands!
        sheen = 0.11 * np.sin((xx * 0.55 + yy * 0.40) * 0.022)
        img[:, :, :3] = np.clip(win + sheen[:, :, None], 0.0, 1.0)
        img[(yy % 64) < 5, :3] = frm
        img[(xx % 128) < 3, :3] = frm
    elif style == "vertical_deco":
        # Classic Art-Deco White/Warm-Grey Stone Spire w/ crisp vertical recessed blue glass columns!
        cw, ch = W // cols, H // rows
        for c in range(cols):
            x0, x1 = c * cw + 18, (c + 1) * cw - 18
            img[:, x0:x1, :3] = win
            img[:, x0:x0 + 4, :3] = win_dk
            for r in range(rows):
                ly = r * ch
                img[ly:ly + 10, x0 - 2:x1 + 2, :3] = frm
                img[ly + 10:ly + 16, x0:x1, :3] = win_hi
    elif style == "glass_tower":
        # Sleek Contemporary Skyscraper Curtain Wall (soft blue/silver glass ribbons — ZERO yellow checkerboards!)
        cw, ch = W // cols, H // rows
        for r in range(rows):
            ly = r * ch
            # Soft sky-reflection sheen per floor
            row_sheen = 0.08 * math.sin(r * 0.9)
            img[ly + 10:min(H, ly + ch - 4), :, :3] = np.clip(win + row_sheen, 0.0, 1.0)
            # Subtle sunlit diagonal reflection sweep
            for c in range(cols):
                x0, x1 = c * cw + 5, (c + 1) * cw - 5
                y0, y1 = ly + 10, min(H, ly + ch - 4)
                if rng.random() < blind_prob:
                    img[y0:y1, x0:x1, :3] = win_blind
                else:
                    # Subtle top-to-bottom sky reflection gradient inside glass pane
                    grad_v = np.linspace(0.08, -0.06, max(1, y1 - y0), dtype=np.float32)[:, None, None]
                    img[y0:y1, x0:x1, :3] = np.clip(win + row_sheen + grad_v, 0.0, 1.0)
                img[y0:y1, max(0, x0 - 3):x0, :3] = frm
            img[ly:min(H, ly + 10), :, :3] = frm
    else:
        # Warm Storybook Mid-Rise Apartment / Shop Facade (soft terracotta/peach/cream/sage!)
        cw, ch = W // cols, H // rows
        pad_x, pad_y = int(cw * 0.19), int(ch * 0.22)
        for r in range(rows):
            ly = r * ch
            img[ly:min(H, ly + 5), :, :3] = np.clip(wall * 0.86, 0.0, 1.0)
            for c in range(cols):
                x0, x1 = c * cw + pad_x, (c + 1) * cw - pad_x
                y0, y1 = r * ch + pad_y, (r + 1) * ch - pad_y
                # Subtle recessed top shadow lip + clean cream/light frame (NO harsh black sticker box!)
                img[max(0, y0 - 2):min(H, y1 + 2), max(0, x0 - 2):min(W, x1 + 2), :3] = soft_ink
                img[y0:y1, x0:x1, :3] = frm
                ix0, ix1, iy0, iy1 = x0 + 4, x1 - 4, y0 + 4, y1 - 4
                if ix1 > ix0 and iy1 > iy0:
                    if rng.random() < blind_prob:
                        img[iy0:iy1, ix0:ix1, :3] = win_blind
                    else:
                        grad_v = np.linspace(-0.07, 0.10, iy1 - iy0, dtype=np.float32)[:, None, None]
                        img[iy0:iy1, ix0:ix1, :3] = np.clip(win + grad_v, 0.0, 1.0)
                        for dy in range(iy0, iy1):
                            sx = ix0 + int((dy - iy0) * 0.55)
                            if sx + 5 < ix1:
                                img[dy, sx:sx + 5, :3] = win_hi
                # Subtle bottom sill ledge
                img[max(0, y0 - 4):y0, max(0, x0 - 4):min(W, x1 + 4), :3] = frm

    save_rgba_png(img, p)
    return make_tex_mat(f"Mat_Fac4_{name}", p, rough=0.72 if style != "midrise" else 0.86, spec=0.12, repeat=True)

def bake_painterly_ocean(tex_dir, ocean_r, half_w, half_d, chamfer):
    """
    Luminous Painterly Sunlit Ocean Bay (Exact 1000327594.jpg water — ZERO MS Paint stripes!):
      - Smooth sky-blue / cerulean bay gradient with delicate turquoise coastal shallows
      - Clean crisp white surf line hugging the island seawall & outer shoreline
      - Fine, delicate horizontal sunlit sparkle glints!
    """
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, "atp_ocean_painterly_1024.png")
    S = 1024
    lin = np.linspace(-ocean_r, ocean_r, S, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)

    ax, ay = np.abs(xx), np.abs(yy)
    d_box = np.maximum(ax - half_w, ay - half_d)
    d_diag = (ax + ay - (half_w + half_d - chamfer)) * 0.70710678
    d_island = np.maximum(d_box, d_diag)
    r_dist = np.sqrt(xx * xx + yy * yy)
    d_outer = np.maximum(0.0, 392.0 - r_dist)
    d_coast = np.minimum(np.maximum(d_island, 0.0), d_outer)

    # Smooth painterly cerulean tones (matches 1000327594.jpg!)
    col_deep  = np.array([0.28, 0.62, 0.84], dtype=np.float32)
    col_shal  = np.array([0.38, 0.74, 0.88], dtype=np.float32)
    col_foam  = np.array([0.92, 0.97, 0.99], dtype=np.float32)
    col_glint = np.array([0.78, 0.92, 0.98], dtype=np.float32)

    # Smooth shallow-to-deep blend
    t_shal = np.clip(d_coast / 52.0, 0.0, 1.0)[:, :, None]
    water = col_shal * (1.0 - t_shal) + col_deep * t_shal

    # Gentle organic sky-reflection ripple modulation (fine horizontal waves, NO chunky sausages!)
    w1 = np.sin(yy * 0.28 + np.sin(xx * 0.03) * 1.8)
    w2 = np.cos(yy * 0.55 - np.sin(xx * 0.06) * 1.2)
    ripple = 0.045 * w1 + 0.025 * w2
    water = np.clip(water + ripple[:, :, None], 0.0, 1.0)

    # Fine sunlit horizon sparkle glints (thin, subtle, airy — like 1000327594.jpg!)
    sparkle = (w1 > 0.82) & (w2 > 0.52) & (d_coast > 10.0)
    water[sparkle] = water[sparkle] * 0.45 + col_glint * 0.55

    # Crisp delicate cartoon surf-foam edge around Island Seawall & Outer Hills!
    wob = 1.6 * np.sin(xx * 0.06 + yy * 0.05)
    foam_mask = np.clip((5.5 - (d_coast + wob)) * 0.6, 0.0, 0.92)[:, :, None]
    water = water * (1.0 - foam_mask) + col_foam * foam_mask

    rgba = np.ones((S, S, 4), dtype=np.float32)
    rgba[:, :, :3] = water
    save_rgba_png(rgba, p)
    slog("  [PAINTERLY OCEAN] Baked smooth sunlit cerulean bay w/ delicate sparkle & foam rim.")
    return make_tex_mat("ATP_IslandOcean_Mat", p, rough=0.38, spec=0.20, repeat=False)

def bake_billboard_mats(tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    mats = {}
    W, H = 512, 320
    yy, xx = np.mgrid[0:H, 0:W]
    ink = np.array([0.14, 0.14, 0.22], dtype=np.float32)

    def circ(arr, cx, cy, r, col, out=5):
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        if out > 0: arr[(d <= r + out) & (d >= r), :3] = ink
        arr[d < r, :3] = np.array(col, dtype=np.float32)

    def rect(arr, x0, y0, x1, y1, col, out=4):
        if out > 0: arr[max(0, y0 - out):min(H, y1 + out), max(0, x0 - out):min(W, x1 + out), :3] = ink
        arr[max(0, y0):min(H, y1), max(0, x0):min(W, x1), :3] = np.array(col, dtype=np.float32)

    b1 = np.ones((H, W, 4), dtype=np.float32); b1[:, :, :3] = [0.95, 0.72, 0.22]
    circ(b1, 256, 160, 118, (0.98, 0.84, 0.42), 0)
    circ(b1, 256, 180, 108, (0.88, 0.56, 0.24), 6)
    rect(b1, 140, 160, 372, 178, (0.28, 0.70, 0.30), 5)
    rect(b1, 144, 142, 368, 160, (0.98, 0.80, 0.18), 5)
    rect(b1, 138, 110, 374, 142, (0.44, 0.22, 0.14), 6)
    rect(b1, 148, 72, 364, 110, (0.86, 0.54, 0.22), 6)
    p1 = os.path.join(tex_dir, "bb_burger.png"); save_rgba_png(b1, p1)
    mats["burger"] = make_tex_mat("Mat_BB_Burger", p1, rough=0.76, spec=0.06, emit_str=0.08, repeat=False)

    b2 = np.ones((H, W, 4), dtype=np.float32); b2[:, :, :3] = [0.18, 0.22, 0.44]
    for sx, sy, sr in [(64, 250, 8), (430, 260, 10), (96, 80, 6), (420, 95, 7)]:
        circ(b2, sx, sy, sr, (1.0, 0.92, 0.58), 0)
    circ(b2, 256, 160, 78, (0.88, 0.44, 0.32), 6)
    dx, dy = xx - 256.0, yy - 160.0
    rx, ry = dx * math.cos(0.32) + dy * math.sin(0.32), -dx * math.sin(0.32) + dy * math.cos(0.32)
    rd = np.sqrt((rx / 145.0) ** 2 + (ry / 32.0) ** 2)
    b2[(rd > 0.72) & (rd < 1.05) & (yy < 178), :3] = [0.96, 0.78, 0.30]
    p2 = os.path.join(tex_dir, "bb_space.png"); save_rgba_png(b2, p2)
    mats["space"] = make_tex_mat("Mat_BB_Space", p2, rough=0.76, spec=0.06, emit_str=0.08, repeat=False)

    b3 = np.ones((H, W, 4), dtype=np.float32); b3[:, :, :3] = [0.22, 0.64, 0.84]
    rect(b3, 44, 42, 468, 278, (0.95, 0.95, 0.97), 6)
    for bx, bh, bc in [(90, 120, (0.88, 0.34, 0.32)), (170, 165, (0.95, 0.70, 0.22)), (250, 205, (0.28, 0.72, 0.42)), (330, 248, (0.54, 0.36, 0.80))]:
        rect(b3, bx, 60, bx + 56, bh, bc, 5)
    p3 = os.path.join(tex_dir, "bb_chart.png"); save_rgba_png(b3, p3)
    mats["chart"] = make_tex_mat("Mat_BB_Chart", p3, rough=0.76, spec=0.06, emit_str=0.08, repeat=False)

    b4 = np.ones((H, W, 4), dtype=np.float32); b4[:, :, :3] = [0.42, 0.78, 0.70]
    circ(b4, 256, 152, 86, (0.94, 0.62, 0.28), 6)
    circ(b4, 224, 164, 12, (0.14, 0.14, 0.22), 0)
    circ(b4, 288, 164, 12, (0.14, 0.14, 0.22), 0)
    circ(b4, 256, 136, 10, (0.90, 0.42, 0.46), 0)
    p4 = os.path.join(tex_dir, "bb_cat.png"); save_rgba_png(b4, p4)
    mats["cat"] = make_tex_mat("Mat_BB_Cat", p4, rough=0.76, spec=0.06, emit_str=0.08, repeat=False)
    return mats

def make_uv_quad_panel(name, center, w, h, mat, col, rot_deg=(0, 0, 0)):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    vs = [bm.verts.new((-w * 0.5, 0, -h * 0.5)), bm.verts.new((w * 0.5, 0, -h * 0.5)),
          bm.verts.new((w * 0.5, 0, h * 0.5)), bm.verts.new((-w * 0.5, 0, h * 0.5))]
    f = bm.faces.new(vs)
    for lp, tc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))): lp[uv].uv = tc
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    return o

# ==============================================================================
# 4. ISLAND FOUNDATION, PAINTERLY BAY, HAZY BLUE-GREEN HILLS & DENSE FAR CITY
# ==============================================================================
def build_island_foundation(col_base, tex_dir):
    slog("=== Building Island City Deck, Painterly Ocean, Hazy Blue-Green Hills & Clustered Far Skyline ===")
    CX, CY = 0.0, 27.0
    HW, HD, CH = 178.0, 144.0, 24.0

    mat_sand_w = make_toon_mat("ATP_WarmSidewalk", (0.89, 0.84, 0.74), rough=0.86)
    mat_asph   = make_toon_mat("Road_Asphalt_ATP", (0.40, 0.44, 0.52), rough=0.82)
    mat_white  = make_toon_mat("ATP_RoadWhite", (0.95, 0.95, 0.97), rough=0.72)
    mat_yell   = make_toon_mat("ATP_RoadYellow", (0.95, 0.76, 0.20), rough=0.72)
    mat_wall   = make_toon_mat("ATP_IslandSeawall", (0.74, 0.72, 0.68), rough=0.80)
    mat_beach  = make_toon_mat("ATP_BeachSand", (0.92, 0.83, 0.62), rough=0.88)
    mat_pier   = make_toon_mat("ATP_HarborPier", (0.64, 0.48, 0.34), rough=0.82)
    mat_red    = make_toon_mat("ATP_BridgeRed", (0.84, 0.28, 0.24), rough=0.62)
    mat_far_1  = make_toon_mat("ATP_DistantCityA", (0.62, 0.73, 0.82), rough=0.90, spec=0.02)
    mat_far_2  = make_toon_mat("ATP_DistantCityB", (0.72, 0.80, 0.86), rough=0.90, spec=0.02)
    mat_park_g = make_toon_mat("ATP_ParkGrass", (0.36, 0.72, 0.30), rough=0.86)

    pts_2d = [
        (CX - HW + CH, CY - HD), (CX + HW - CH, CY - HD),
        (CX + HW,      CY - HD + CH), (CX + HW, CY + HD - CH),
        (CX + HW - CH, CY + HD), (CX - HW + CH, CY + HD),
        (CX - HW,      CY + HD - CH), (CX - HW, CY - HD + CH),
    ]
    def make_extruded_poly(name, pts, z0, z1, mat, col, ink=0.0):
        me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new()
        vb = [bm.verts.new((px, py, z0)) for px, py in pts]
        vt = [bm.verts.new((px, py, z1)) for px, py in pts]
        n = len(pts)
        for i in range(n): ni = (i + 1) % n; bm.faces.new((vb[i], vb[ni], vt[ni], vt[i]))
        bm.faces.new(vt); bm.faces.new(list(reversed(vb)))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.materials.append(mat)
        o = bpy.data.objects.new(name, me); col.objects.link(o)
        if ink > 0.0: add_ink_hull_from_mesh(o, ink, col)
        return o

    pts_sw = [(px * 1.012, CY + (py - CY) * 1.012) for px, py in pts_2d]
    make_extruded_poly("Island_SeawallBase", pts_sw, -2.4, -0.15, mat_wall, col_base, ink=0.07)
    make_extruded_poly("Island_MainDeck",    pts_2d, -0.25, 0.00, mat_sand_w, col_base, ink=0.06)

    # Smooth Painterly 360° Sunlit Ocean Bay (R = 548m)
    ocean_r = 548.0
    mat_sea = bake_painterly_ocean(tex_dir, ocean_r, HW + 2.0, HD + 2.0, CH)
    wme = bpy.data.meshes.new("Island_Ocean360_M"); wbm = bmesh.new(); wuv = wbm.loops.layers.uv.new("UVMap")
    segs_o = 64; wc = wbm.verts.new((CX, CY, -1.45))
    w_ring = [wbm.verts.new((CX + ocean_r * math.cos(2.0 * math.pi * i / segs_o),
                             CY + ocean_r * math.sin(2.0 * math.pi * i / segs_o), -1.45)) for i in range(segs_o)]
    for i in range(segs_o):
        ni = (i + 1) % segs_o; f = wbm.faces.new((wc, w_ring[i], w_ring[ni]))
        for lp in f.loops:
            lp[wuv].uv = ((lp.vert.co.x - CX) / (2.0 * ocean_r) + 0.5, (lp.vert.co.y - CY) / (2.0 * ocean_r) + 0.5)
    bmesh.ops.recalc_face_normals(wbm, faces=wbm.faces); wbm.to_mesh(wme); wbm.free(); wme.materials.append(mat_sea)
    col_base.objects.link(bpy.data.objects.new("Island_Ocean360", wme))

    # East Beach Cove + West Harbor Pier + South Red-Arch Island Connector Bridge!
    make_uv_cyl("Island_EastBeach", (184.0, 6.0, -1.10), 26.0, 0.90, mat_beach, col_base, segs=22, sx_scale=0.68, sy_scale=1.65, ink=0.05)
    umb_cols = [make_toon_mat("ATP_UmbR", (0.88, 0.34, 0.30)), make_toon_mat("ATP_UmbB", (0.30, 0.62, 0.86)), make_toon_mat("ATP_UmbY", (0.94, 0.78, 0.24))]
    for ui, (ux, uy) in enumerate([(184, -12), (186, 2), (185, 16), (183, 28)]):
        make_uv_cyl(f"BeachUmbP_{ui}", (ux, uy, 0.2), 0.08, 2.2, mat_white, col_base, segs=6)
        make_uv_cyl(f"BeachUmbT_{ui}", (ux, uy, 1.35), 1.7, 0.55, umb_cols[ui % 3], col_base, segs=10, r2=0.1, ink=0.03)

    make_uv_box("Harbor_PierMain", (-188, 128, -0.45), (22.0, 44.0, 1.4), mat_pier, col_base, ink=0.06)
    port_cols = [make_toon_mat("ATP_CR", (0.82, 0.34, 0.28)), make_toon_mat("ATP_CB", (0.28, 0.54, 0.80)),
                 make_toon_mat("ATP_CY", (0.92, 0.74, 0.24)), make_toon_mat("ATP_CT", (0.24, 0.62, 0.58))]
    for ci, (cx, cy, cz) in enumerate([(-184, 138, 1.5), (-184, 128, 1.5), (-184, 118, 1.5), (-184, 138, 4.1), (-175, 132, 1.5)]):
        make_uv_box(f"Harbor_Cont_{ci}", (cx, cy, cz), (2.8, 7.6, 2.6), port_cols[ci % 4], col_base, ink=0.04)
    for gy in (112, 122):
        make_uv_box(f"Crane_Leg_{gy}", (-192, gy, 7.5), (1.0, 1.0, 14.0), mat_red, col_base, ink=0.04)
    make_uv_box("Crane_Boom", (-195, 117, 14.5), (22.0, 1.4, 1.4), mat_red, col_base, ink=0.05)

    # South Red-Arch Island Connector Bridge
    br_yc, br_len = 0.5 * (-117.0 - 370.0), 253.0
    make_uv_box("IslandBridge_Deck", (0.0, br_yc, 0.40), (15.6, br_len, 1.10), mat_wall, col_base, ink=0.06)
    make_uv_box("IslandBridge_Road", (0.0, br_yc, 0.98), (13.6, br_len, 0.08), mat_asph, col_base)
    for dy_p in (-160, -210, -260, -310):
        make_uv_box(f"IslandBridge_Pier_{abs(dy_p)}", (0.0, float(dy_p), -2.2), (14.4, 2.6, 5.2), mat_wall, col_base, ink=0.05)
    for sx in (-7.4, 7.4):
        for k in range(12):
            t0, t1 = -1.0 + 2.0 * (k / 12.0), -1.0 + 2.0 * ((k + 1) / 12.0)
            y0, y1 = -235.0 + t0 * 52.0, -235.0 + t1 * 52.0
            z0, z1 = 1.2 + 22.0 * (1.0 - t0 * t0), 1.2 + 22.0 * (1.0 - t1 * t1)
            dy, dz = y1 - y0, z1 - z0
            make_uv_box(f"IslandBridge_Arch_{int(sx)}_{k}", (sx, 0.5 * (y0 + y1), 0.5 * (z0 + z1)),
                        (0.95, math.hypot(dy, dz) + 0.3, 1.1), mat_red, col_base,
                        rot_deg=(math.degrees(math.atan2(dz, dy)), 0, 0), ink=0.05)

    # Sailboats
    mat_hull = make_toon_mat("ATP_BoatHull", (0.88, 0.38, 0.28), rough=0.70)
    rng = random.Random(42)
    for bi in range(18):
        ang = 2.0 * math.pi * (bi / 18.0) + rng.uniform(-0.10, 0.10)
        dist = rng.uniform(250.0, 345.0)
        bx, by = CX + dist * math.cos(ang), CY + dist * math.sin(ang)
        if abs(bx) < 28.0 and by < -110.0: continue
        yaw = rng.uniform(-45.0, 45.0)
        make_uv_box(f"Sailboat_Hull_{bi}", (bx, by, -1.10), (3.4, 1.3, 0.75), mat_hull, col_base, rot_deg=(0, 0, yaw), ink=0.04)
        make_uv_box(f"Sailboat_Sail_{bi}", (bx, by,  0.65), (0.12, 1.8, 3.0), mat_white, col_base, rot_deg=(0, 8, yaw), ink=0.03)

    # SOFT ATMOSPHERIC HAZY BLUE-GREEN 360° HORIZON HILLS (Exact 1000327594.jpg aerial perspective!)
    hill_grad_p = os.path.join(tex_dir, "atp_hill_ring_hazy_v4.png")
    gh = np.ones((256, 32, 4), dtype=np.float32)
    stops = [
        (0.00, (0.80, 0.80, 0.70)),  # soft pale shoreline sand
        (0.06, (0.58, 0.76, 0.64)),  # misty pastel coastal green
        (0.32, (0.55, 0.75, 0.68)),  # soft hazy sage-green hills (matches 1000327594.jpg!)
        (0.70, (0.61, 0.79, 0.76)),  # airy atmospheric teal-sage ridges
        (1.00, (0.72, 0.85, 0.85)),  # soft sunlit horizon haze crests
    ]
    for y_i in range(256):
        v = y_i / 255.0
        for si in range(len(stops) - 1):
            p0, c0 = stops[si]; p1, c1 = stops[si + 1]
            if p0 <= v <= p1:
                t = (v - p0) / max(p1 - p0, 1e-6)
                gh[y_i, :, :3] = np.array(c0) * (1.0 - t) + np.array(c1) * t
                break
    save_rgba_png(gh, hill_grad_p)
    mat_hill = make_tex_mat("ATP_360_HillRing_Mat", hill_grad_p, rough=0.95, spec=0.02, repeat=False)

    hme = bpy.data.meshes.new("Horizon_360HillRing_M"); hbm = bmesh.new(); huv = hbm.loops.layers.uv.new("UVMap")
    h_segs = 96
    rad_profile = [
        (380.0, -2.2, 0.00), (394.0, 1.4, 0.00), (416.0, 2.8, 0.05),
        (448.0, 28.0, 0.48), (484.0, 68.0, 1.00), (520.0, 44.0, 0.72), (548.0, -3.5, 0.00),
    ]
    h_rings = []
    for r_val, z_base, amp in rad_profile:
        row = []
        for i in range(h_segs):
            a = 2.0 * math.pi * i / h_segs
            mod = (1.00 + 0.24 * math.sin(3.0 * a - 0.5) + 0.18 * math.cos(5.0 * a + 0.8)
                   + 0.12 * math.sin(7.0 * a + 1.4)
                   + 0.16 * math.exp(-(((math.sin(a) - 1.0) ** 2 + math.cos(a) ** 2) / 0.45)))
            z = z_base * (1.0 + amp * (mod - 1.0)) if amp > 0.0 else z_base
            row.append(hbm.verts.new((CX + r_val * math.cos(a), CY + r_val * math.sin(a), z)))
        h_rings.append(row)
    for ri in range(len(h_rings) - 1):
        ra, rb = h_rings[ri], h_rings[ri + 1]
        for i in range(h_segs):
            ni = (i + 1) % h_segs
            f = hbm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
            for lp in f.loops:
                lp[huv].uv = (0.5, max(0.01, min(0.99, (lp.vert.co.z + 2.2) / 92.0)))
    bmesh.ops.recalc_face_normals(hbm, faces=hbm.faces); hbm.to_mesh(hme); hbm.free(); set_smooth(hme)
    hme.materials.append(mat_hill)
    col_base.objects.link(bpy.data.objects.new("Horizon_360HillRing", hme))

    # COHESIVE CLUSTERED DISTANT SHORELINE CITIES (Tight urban massing along North Bay & scenic towns — NO tombstone sticks!)
    far_me_a = bpy.data.meshes.new("FarSkyA_M"); fbm = bmesh.new(); bmesh.ops.create_cube(fbm, size=1.0)
    for v in fbm.verts: v.co.z += 0.5
    bmesh.ops.recalc_face_normals(fbm, faces=fbm.faces); fbm.to_mesh(far_me_a); fbm.free(); far_me_a.materials.append(mat_far_1)
    far_me_b = far_me_a.copy(); far_me_b.materials.clear(); far_me_b.materials.append(mat_far_2)

    # Dense North Waterfront Skyline Cluster (exact match to 1000327594.jpg far shore!) + 3 scenic town clusters (E, S, W)
    cluster_arcs = [
        (math.radians(60),  math.radians(122), 95, 1.00),  # Dense North Bay Far Metropolis!
        (math.radians(188), math.radians(225), 35, 0.58),  # West Coastal Town
        (math.radians(260), math.radians(295), 35, 0.55),  # South Bridgehead Town
        (math.radians(335), math.radians(15),  35, 0.58),  # East Harbor Town
    ]
    fi = 0
    for a0, a1, count, h_mult in cluster_arcs:
        span = (a1 - a0) % (2.0 * math.pi)
        for k in range(count):
            t = (k + rng.uniform(-0.3, 0.3)) / float(count)
            ang = a0 + span * t
            bell = math.sin(max(0.05, min(0.95, t)) * math.pi)
            fh = (7.0 + rng.uniform(8.0, 30.0) * (bell ** 0.7)) * h_mult
            fr = rng.uniform(394.0, 412.0)
            fo = bpy.data.objects.new(f"Far_ClusterBld_{fi}", far_me_a if fi % 2 == 0 else far_me_b)
            fo.location = (CX + fr * math.cos(ang), CY + fr * math.sin(ang), 1.0)
            fo.rotation_euler = (0, 0, ang)
            fo.scale = (rng.uniform(7.5, 13.5), rng.uniform(7.5, 13.5), fh)
            col_base.objects.link(fo)
            fi += 1

    # Closed Island Road Network (Zero dead-ends!)
    make_uv_box("Road_RingNorth", (0,  156, 0.03), (326.0, 11.5, 0.06), mat_asph, col_base)
    make_uv_box("Road_RingSouth", (0, -104, 0.03), (326.0, 11.5, 0.06), mat_asph, col_base)
    make_uv_box("Road_RingWest",  (-164, 26, 0.03), (11.5, 268.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_RingEast",  ( 164, 26, 0.03), (11.5, 268.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_MainAve", (0, 26, 0.032), (15.6, 262.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_WestAve", (-64, 26, 0.032), (13.6, 262.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_EastAve", ( 64, 26, 0.032), (13.6, 262.0, 0.06), mat_asph, col_base)
    for sy in (-48, -8, 32, 88, 144):
        make_uv_box(f"Road_Cross_{sy}", (0, sy, 0.034), (328.0, 13.6, 0.06), mat_asph, col_base)

    for si, (y0, y1) in enumerate([(-97, -57), (-39, -17), (1, 23), (41, 79), (97, 135)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for dx in (-0.18, 0.18):
            make_uv_box(f"MainYLine_{si}_{int(dx*100)}", (dx, yc, 0.072), (0.14, L, 0.014), mat_yell, col_base)

    for ix in (-64, 0, 64):
        for iy in (-48, -8, 32, 88, 144):
            for cy in (iy - 8.4, iy + 8.4):
                for k, sx in enumerate(np.linspace(ix - 5.4, ix + 5.4, 7)):
                    make_uv_box(f"ZH_{ix}_{iy}_{int(cy)}_{k}", (float(sx), cy, 0.074), (0.64, 2.3, 0.014), mat_white, col_base)
            for cx in (ix - 9.0, ix + 9.0):
                for k, sy in enumerate(np.linspace(iy - 4.8, iy + 4.8, 6)):
                    make_uv_box(f"ZV_{ix}_{iy}_{int(cx)}_{k}", (cx, float(sy), 0.074), (2.3, 0.64, 0.014), mat_white, col_base)
    for ang in (45.0, -45.0):
        rad = math.radians(ang)
        for k, t in enumerate(np.linspace(-6.4, 6.4, 11)):
            make_uv_box(f"XScram_{int(ang)}_{k}", (t * math.cos(rad), 32.0 + t * math.sin(rad), 0.076),
                        (0.60, 2.0, 0.014), mat_white, col_base, rot_deg=(0, 0, ang))

    make_uv_cyl("Roundabout_Curb", (0, 88, 0.14), 5.0, 0.24, mat_sand_w, col_base, segs=24, ink=0.04)
    make_uv_cyl("Roundabout_Turf", (0, 88, 0.26), 4.4, 0.10, mat_park_g, col_base, segs=24)
    for bi, (y0, y1) in enumerate([(-97, -56), (-40, -16), (0, 24), (40, 80), (96, 136)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for sgn, st in ((-1, "W"), (1, "E")):
            make_uv_box(f"Curb_Main_{bi}_{st}", (sgn * 9.9, yc, 0.09), (4.2, L, 0.18), mat_sand_w, col_base)

    make_uv_box("Reserved_P2_HeroApt_Pad", (-21.5, -28.0, 0.10), (18.5, 22.0, 0.16), mat_park_g, col_base, ink=0.04)
    make_uv_box("Reserved_P3_School_Pad",  ( 36.0, -28.0, 0.10), (42.0, 24.0, 0.16), mat_park_g, col_base, ink=0.04)

# ==============================================================================
# 5. REFINED PASTEL-STORYBOOK HALO TOWER, SKYLINE & WALL-TO-WALL MID-RISES!
# ==============================================================================
def build_exact_golden_ring_torus(name, center, R, r_tube, segs_u, segs_v, mat, col, ink=0.11):
    cx, cy, cz = center
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); rings = []
    for i in range(segs_u):
        a = 2.0 * math.pi * i / segs_u; ca, sa = math.cos(a), math.sin(a)
        r_mod = r_tube * (1.03 if i % 2 == 0 else 0.98); row = []
        for j in range(segs_v):
            b = 2.0 * math.pi * j / segs_v; cb, sb = math.cos(b), math.sin(b)
            rad = R + r_mod * cb
            row.append(bm.verts.new((cx + rad * ca, cy + r_mod * sb * 0.78, cz + rad * sa)))
        rings.append(row)
    for i in range(segs_u):
        ni = (i + 1) % segs_u
        for j in range(segs_v):
            nj = (j + 1) % segs_v
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); col.objects.link(o)
    if ink > 0.0: add_ink_hull_from_mesh(o, ink, col)
    return o

def build_iconic_skyscrapers(col_sky, tex_dir):
    slog("=== Building Refined 1:1 A-Ta-Place Halo Tower & Soft Pastel-Glass Skyline ===")
    mat_gold   = make_toon_mat("ATP_GoldRing", (0.91, 0.69, 0.22), rough=0.45, spec=0.28, metal=0.18)
    mat_white  = make_toon_mat("ATP_WarmCream", (0.93, 0.90, 0.84), rough=0.80)
    mat_red    = make_toon_mat("ATP_AccentRed", (0.85, 0.30, 0.24), rough=0.65)
    mat_orange = make_toon_mat("ATP_RoofOrange", (0.88, 0.56, 0.30), rough=0.78)

    # Exact 1000327594.jpg pastel sky-blue & silvery glass tones (NO dark royal blue checkerboards!)
    mat_halo_g = bake_refined_facade_mat(tex_dir, "halo_glass", (0.44, 0.71, 0.88), (0.48, 0.75, 0.90), (0.76, 0.87, 0.94), style="halo_glass")
    mat_diag_g = bake_refined_facade_mat(tex_dir, "diag_glass", (0.38, 0.65, 0.84), (0.44, 0.70, 0.88), (0.78, 0.88, 0.94), style="diagrid")
    mat_blue_t = bake_refined_facade_mat(tex_dir, "sky_blue",   (0.46, 0.69, 0.86), (0.50, 0.74, 0.89), (0.80, 0.86, 0.92), cols=5, rows=6, style="glass_tower", blind_prob=0.06)
    mat_silv_t = bake_refined_facade_mat(tex_dir, "sky_silver", (0.76, 0.80, 0.84), (0.56, 0.74, 0.86), (0.84, 0.86, 0.89), cols=5, rows=6, style="glass_tower", blind_prob=0.05)
    mat_teal_t = bake_refined_facade_mat(tex_dir, "sky_teal",   (0.44, 0.68, 0.72), (0.52, 0.76, 0.82), (0.80, 0.88, 0.88), cols=5, rows=6, style="glass_tower", blind_prob=0.06)
    mat_deco_w = bake_refined_facade_mat(tex_dir, "deco_white", (0.86, 0.83, 0.77), (0.54, 0.72, 0.86), (0.80, 0.77, 0.71), cols=4, rows=6, style="vertical_deco")

    hx, hy = 0.0, 118.0
    make_uv_box("HaloTower_Podium", (hx, hy, 5.0), (26.0, 22.0, 10.0), mat_white, col_sky, ink=0.11)
    make_uv_taper("HaloTower_Shaft", (hx, hy, 10.0), (22.0, 18.0), (14.6, 12.2), 98.0,
                  mat_halo_g, col_sky, ink=0.14, tile_w=14.0, tile_h=16.0, top_mat=mat_white)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p0 = Vector((hx + sx * 11.0, hy + sy * 9.0, 10.0))
            p1 = Vector((hx + sx * 7.3,  hy + sy * 6.1, 108.0))
            d = p1 - p0
            make_uv_box(f"Halo_GoldRib_{int(sx+2)}_{int(sy+2)}", 0.5 * (p0 + p1), (1.35, 1.35, d.length),
                        mat_gold, col_sky, rot_deg=(-math.degrees(math.atan2(d.y, d.z)), math.degrees(math.atan2(d.x, d.z)), 0), ink=0.06)
    make_uv_taper("HaloTower_Cap", (hx, hy, 108.0), (15.4, 13.0), (13.6, 11.2), 2.8, mat_white, col_sky, ink=0.09, top_mat=mat_white)
    ring_z, ring_R = 122.0, 10.8
    build_exact_golden_ring_torus("HaloTower_GoldenRing", (hx, hy, ring_z), ring_R, 1.85, 32, 10, mat_gold, col_sky, ink=0.11)
    make_ico("HaloTower_WhiteOrb", (hx, hy, ring_z), (4.6, 4.6, 4.6), mat_white, col_sky, subdiv=3, ink=0.11, smooth=True)
    make_uv_cyl("HaloTower_TopSpire", (hx, hy, ring_z + ring_R + 15.0), 0.72, 28.0, mat_white, col_sky, segs=12, r2=0.10, ink=0.06, smooth=True)

    dx, dy = 36.0, 122.0
    make_uv_taper("DiagPyramid_Tower", (dx, dy, 0.0), (19.0, 19.0), (2.8, 2.8), 114.0,
                  mat_diag_g, col_sky, ink=0.12, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    make_uv_cyl("DiagPyramid_Spire", (dx, dy, 120.5), 0.45, 13.0, mat_white, col_sky, segs=10, r2=0.08, ink=0.05)
    make_uv_box("DiagPyramid_RedBar", (dx, dy, 122.0), (6.4, 0.75, 1.05), mat_red, col_sky, ink=0.05)

    make_uv_cyl("OvalSail_Body", (56, 126, 51.0), 10.2, 102.0, mat_blue_t, col_sky, segs=22, r2=6.6,
                ink=0.12, smooth=True, tile_w=14.0, tile_h=14.0, sx_scale=0.82, sy_scale=1.18)
    make_ico("OvalSail_Dome", (56, 126, 102.0), (6.6 * 0.82, 6.6 * 1.18, 10.5), mat_blue_t, col_sky, subdiv=2, ink=0.11, smooth=True)

    for ci, (cx, cy, r, h, mat_c, cap_m) in enumerate([
        (-28, 120, 8.6, 114.0, mat_silv_t, mat_orange),
        (-54, 122, 8.2, 118.0, mat_teal_t, mat_orange),
        ( 26,  64, 9.2,  86.0, mat_blue_t, mat_orange),
    ]):
        make_uv_cyl(f"CylTower_{ci}", (cx, cy, h * 0.5), r, h, mat_c, col_sky, segs=20, ink=0.11, tile_w=12.0, tile_h=14.0)
        for zf in (0.58, 0.82):
            make_uv_cyl(f"CylRing_{ci}_{int(zf*100)}", (cx, cy, h * zf), r + 0.35, 1.6, mat_gold, col_sky, segs=20, ink=0.05)
        make_uv_cyl(f"CylCap_{ci}", (cx, cy, h + 1.4), r * 0.88, 2.8, cap_m, col_sky, segs=20, ink=0.07)

    make_uv_box("BlueGoldSlab_Body", (-41, 118, 55.0), (16.5, 14.5, 110.0), mat_blue_t, col_sky, ink=0.12, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    for gz in (42.0, 74.0, 102.0):
        make_uv_box(f"BlueGoldSlab_Band_{int(gz)}", (-41, 118, gz), (17.1, 15.1, 1.4), mat_gold, col_sky, ink=0.05)

    for bi, (tx, ty, tw, td, th, tm, is_deco) in enumerate([
        (-28, 66, 22, 20, 106, mat_deco_w, True),  (30, 94, 24, 20, 112, mat_blue_t, False),
        (-78, 122, 18, 16, 116, mat_deco_w, True), (-96, 118, 16, 16, 98, mat_deco_w, True),
        ( 76, 126, 18, 18, 106, mat_deco_w, True), (96, 116, 22, 18, 92, mat_blue_t, False),
        (-84, 66, 22, 20, 94, mat_teal_t, False),  (86, 68, 22, 20, 88, mat_silv_t, False),
        (-114, 96, 22, 20, 86, mat_blue_t, False), (116, 98, 20, 18, 84, mat_teal_t, False),
    ]):
        if is_deco:
            make_uv_box(f"DecoB_{bi}", (tx, ty, th * 0.36), (tw, td, th * 0.72), tm, col_sky, ink=0.11, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"DecoM_{bi}", (tx, ty, th * 0.80), (tw * 0.72, td * 0.72, th * 0.22), tm, col_sky, ink=0.10, tile_w=10.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"DecoT_{bi}", (tx, ty, th * 0.96), (tw * 0.42, td * 0.42, th * 0.12), mat_white, col_sky, ink=0.08)
            make_uv_cyl(f"DecoA_{bi}", (tx, ty, th + 7.5), 0.35, 15.0, mat_red if bi % 2 == 0 else mat_white, col_sky, segs=8, r2=0.08)
        else:
            make_uv_box(f"GlassB_{bi}", (tx, ty, th * 0.50), (tw, td, th), tm, col_sky, ink=0.11, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"GlassCap_{bi}", (tx, ty, th + 0.8), (tw + 0.4, td + 0.4, 1.6), mat_orange if bi % 2 else mat_white, col_sky, ink=0.07)

    ox, oy, oh = -42.0, 96.0, 76.0
    make_uv_box("ObsTower_Body", (ox, oy, oh * 0.5), (20.0, 18.0, oh), mat_teal_t, col_sky, ink=0.11, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    make_uv_cyl("ObsTower_Pad1", (ox, oy, oh + 0.16), 5.8, 0.12, mat_orange, col_sky, segs=24)
    make_uv_cyl("ObsTower_Pad2", (ox, oy, oh + 0.24), 3.4, 0.12, mat_gold, col_sky, segs=24)
    for rx, ry, sx, sy in [(ox, oy - 8.8, 19.6, 0.24), (ox, oy + 8.8, 19.6, 0.24), (ox - 9.8, oy, 0.24, 17.6), (ox + 9.8, oy, 0.24, 17.6)]:
        make_uv_box(f"Obs_Rail_{int(rx)}_{int(ry)}", (rx, ry, oh + 0.85), (sx, sy, 1.25), mat_red, col_sky, ink=0.03)

def build_dense_midrises(col_bld, tex_dir, tree_mats):
    slog("=== Building Exact Pastel-Storybook Wall-to-Wall Mid-Rises (Matches 1000327597.jpg!) ===")
    # Soft, warm harmonious A-ta-place mid-rise palette (NO loud firetruck red or garish yellow!)
    palettes = [
        ("terracotta", (0.80, 0.46, 0.34), (0.48, 0.72, 0.86), (0.91, 0.86, 0.78), (0.87, 0.56, 0.34)),
        ("peach",      (0.89, 0.66, 0.49), (0.50, 0.74, 0.88), (0.94, 0.90, 0.84), (0.85, 0.54, 0.34)),
        ("sage",       (0.56, 0.72, 0.64), (0.48, 0.70, 0.84), (0.89, 0.92, 0.88), (0.62, 0.76, 0.68)),
        ("sky_blue",   (0.45, 0.64, 0.80), (0.62, 0.80, 0.92), (0.88, 0.92, 0.95), (0.52, 0.68, 0.82)),
        ("cream",      (0.90, 0.84, 0.73), (0.48, 0.70, 0.84), (0.80, 0.74, 0.64), (0.86, 0.60, 0.38)),
        ("brick",      (0.74, 0.42, 0.36), (0.52, 0.74, 0.88), (0.90, 0.86, 0.80), (0.58, 0.72, 0.66)),
        ("slate",      (0.48, 0.56, 0.66), (0.60, 0.78, 0.90), (0.84, 0.88, 0.92), (0.58, 0.64, 0.72)),
    ]
    fac_mats  = [bake_refined_facade_mat(tex_dir, f"mr_{n}", w, wn, fr, cols=4, rows=5, style="midrise", blind_prob=0.07) for n, w, wn, fr, _ in palettes]
    roof_mats = [make_toon_mat(f"ATP_Roof_{n}", rf, rough=0.84) for n, _, _, _, rf in palettes]
    mat_rim   = make_toon_mat("ATP_ParapetCream", (0.90, 0.86, 0.79), rough=0.84)
    mat_red   = make_toon_mat("ATP_RoofHutRed", (0.82, 0.30, 0.26), rough=0.70)
    mat_solar = make_toon_mat("ATP_SolarBlue", (0.20, 0.32, 0.50), rough=0.40)
    mat_ac    = make_toon_mat("ATP_ACUnit", (0.72, 0.74, 0.78), rough=0.74)
    mat_deck  = make_toon_mat("ATP_RoofDeckWood", (0.74, 0.54, 0.34), rough=0.78)
    mat_metal = make_toon_mat("ATP_FireEscapeSteel", (0.30, 0.34, 0.40), rough=0.58, metal=0.45)
    awn_mats  = [
        make_toon_mat("ATP_AwnRed", (0.84, 0.32, 0.28), rough=0.76),
        make_toon_mat("ATP_AwnBlue", (0.32, 0.58, 0.82), rough=0.76),
        make_toon_mat("ATP_AwnPurple", (0.56, 0.38, 0.74), rough=0.76),
        make_toon_mat("ATP_AwnTeal", (0.26, 0.64, 0.62), rough=0.76),
    ]

    b_me = bpy.data.meshes.new("Shared_RoofBush_M")
    bbm = bmesh.new(); bmesh.ops.create_icosphere(bbm, subdivisions=1, radius=0.75)
    bmesh.ops.recalc_face_normals(bbm, faces=bbm.faces); bbm.to_mesh(b_me); bbm.free(); b_me.materials.append(tree_mats[0])

    rng = random.Random(901)
    idx = 0

    def spawn_midrise(cx, cy, w, d, h, pi=None, ave_dir=0, add_fe=False):
        nonlocal idx
        p = rng.randrange(len(palettes)) if pi is None else (pi % len(palettes))
        make_uv_box(f"MB_{idx}", (cx, cy, h * 0.5), (w, d, h), fac_mats[p], col_bld,
                    ink=0.068, tile_w=11.0, tile_h=15.0, top_mat=roof_mats[p])
        make_uv_box(f"MRim_{idx}", (cx, cy, h + 0.38), (w + 0.28, d + 0.28, 0.76), mat_rim, col_bld, ink=0.048, top_mat=roof_mats[p])
        hx, hy = cx - w * 0.22, cy + d * 0.16
        make_uv_box(f"MHut_{idx}", (hx, hy, h + 1.85), (3.0, 2.6, 2.3), mat_rim, col_bld, ink=0.04)
        make_uv_box(f"MHutCap_{idx}", (hx, hy, h + 3.15), (3.4, 3.0, 0.42), mat_red, col_bld, ink=0.035)
        make_uv_box(f"MAC_{idx}", (cx + w * 0.24, cy + d * 0.20, h + 1.15), (1.5, 1.2, 0.95), mat_ac, col_bld, ink=0.03)
        if idx % 2 == 0:
            make_uv_box(f"MSol_{idx}", (cx + w * 0.16, cy - d * 0.14, h + 1.15), (4.0, 2.4, 0.16), mat_solar, col_bld, rot_deg=(18, 0, 0), ink=0.03)
        else:
            make_uv_box(f"MDeck_{idx}", (cx + w * 0.14, cy - d * 0.14, h + 0.85), (4.4, 3.0, 0.20), mat_deck, col_bld, ink=0.03)
        if idx % 2 == 0 and w >= 14.0:
            for ti in range(4):
                bo = bpy.data.objects.new(f"MRBush_{idx}_{ti}", b_me)
                bo.location = (cx - w * 0.34 + ti * (w * 0.22), cy - d * 0.34, h + 1.25)
                col_bld.objects.link(bo)
        if ave_dir != 0:
            ax = cx + ave_dir * (w * 0.5 + 1.05)
            make_uv_box(f"MAwn_{idx}", (ax, cy, 3.7), (2.1, d * 0.82, 0.30), awn_mats[idx % 4], col_bld, rot_deg=(0, ave_dir * 16, 0), ink=0.035)
        if add_fe:
            fex = cx + (ave_dir if ave_dir != 0 else -1) * (w * 0.5 + 0.65)
            n_fl = max(2, int(h // 3.4) - 1)
            for fi in range(1, n_fl + 1):
                fz = fi * 3.4
                make_uv_box(f"MFE_P_{idx}_{fi}", (fex, cy - d * 0.22, fz), (1.2, 3.8, 0.14), mat_metal, col_bld, ink=0.025)
                make_uv_box(f"MFE_R_{idx}_{fi}", (fex + (ave_dir if ave_dir != 0 else -1) * 0.55, cy - d * 0.22, fz + 0.55), (0.10, 3.8, 0.95), mat_metal, col_bld)
                if fi < n_fl:
                    make_uv_box(f"MFE_S_{idx}_{fi}", (fex, cy - d * 0.22, fz + 1.7), (0.45, 3.2, 0.12), mat_metal, col_bld, rot_deg=(44 if fi % 2 else -44, 0, 0))
        idx += 1

    for b in [
        (-21.5, -86, 18, 20, 21, 0, +1, False), (-21.5, -66, 18, 18, 25, 3, +1, True),
        (-21.5,   6, 18, 14, 20, 1, +1, False), (-21.5,  19, 18, 12, 26, 3, +1, False),
        (-21.5,  46, 18, 14, 22, 5, +1, False), (-21.5,  59, 18, 12, 28, 2, +1, True),
        (-21.5, 102, 18, 14, 24, 4, +1, True),  (-21.5, 130, 18, 16, 20, 0, +1, False),
        ( 21.5, -86, 18, 20, 22, 2, -1, True),  ( 21.5, -66, 18, 18, 19, 1, -1, False),
        ( 21.5,   6, 18, 14, 24, 4, -1, False), ( 21.5,  19, 18, 12, 21, 0, -1, False),
        ( 21.5,  46, 18, 14, 26, 6, -1, False),
        ( 21.5, 102, 18, 14, 22, 5, -1, False), ( 21.5, 130, 18, 16, 24, 1, -1, False),
    ]:
        spawn_midrise(*b)

    for cx, cy, w, d, h, pi in [
        (-41, -86, 19, 20, 24, 4), (-41, -66, 19, 18, 20, 2), (-41, -28, 19, 22, 23, 6),
        (-41,   6, 19, 14, 27, 0), (-41,  19, 19, 12, 21, 2), (-41,  46, 19, 14, 30, 1),
        (-41,  59, 19, 12, 25, 3), (-41, 130, 19, 16, 22, 5),
        ( 41, -86, 19, 20, 25, 0), ( 41, -66, 19, 18, 21, 3),
        ( 41,   6, 19, 14, 22, 1), ( 41,  19, 19, 12, 28, 4), ( 41,  46, 19, 14, 24, 2),
        ( 41,  62, 19, 14, 26, 5), ( 41, 130, 19, 16, 20, 3),
    ]:
        spawn_midrise(cx, cy, w, d, h, pi=pi)

    for gx in (-84, -106, -128, -146):
        for gy in (-86, -66, -28, 10, 48, 106, 132):
            if (gx == -84 and gy in (48, 106)) or (gx == -106 and gy == 106) or (gx == -146 and gy in (106, 132)):
                continue
            spawn_midrise(gx, gy, 18.0, 17.0, rng.choice([16, 20, 24, 28, 32]))
    for gx in (84, 106, 128, 146):
        for gy in (-86, -66, 66, 132):
            if gx == 84 and gy == 66:
                continue
            spawn_midrise(gx, gy, 18.0, 17.0, rng.choice([16, 20, 24, 28]))

    slog(f"[PASS MID-RISES V4] Built {idx} soft pastel-storybook buildings with refined glass facades.")

# ==============================================================================
# 6. OVERPASS, BILLBOARDS, TREES, CENTRAL PARK, ROUTE-12 BUS, TRAFFIC & PROPS
# ==============================================================================
def build_landmarks_park_bus_traffic(col_str, col_trees, col_park, col_veh, col_props, col_proto, bb_mats, tree_mats, in_dir, work_dir):
    mat_red   = make_toon_mat("ATP_OverpassRed", (0.84, 0.28, 0.24), rough=0.60)
    mat_gold  = make_toon_mat("ATP_BillFrameGold", (0.93, 0.72, 0.22), rough=0.55)
    mat_slate = make_toon_mat("ATP_SteelSlate", (0.28, 0.32, 0.38), rough=0.60)
    mat_trunk = make_toon_mat("ATP_TreeTrunk", (0.48, 0.32, 0.20), rough=0.84)

    # Red Arch Pedestrian Overpass (Y=+50)
    by = 50.0
    make_uv_box("Overpass_Deck", (0, by, 5.4), (20.4, 3.4, 0.46), mat_slate, col_str, ink=0.04)
    for dy in (-1.65, 1.65):
        make_uv_box(f"Overpass_Rail_{int(dy*10)}", (0, by + dy, 6.15), (20.4, 0.18, 1.1), mat_red, col_str, ink=0.03)
        for k in range(10):
            t0, t1 = -1.0 + 2.0 * (k / 10.0), -1.0 + 2.0 * ((k + 1) / 10.0)
            x0, x1 = t0 * 9.2, t1 * 9.2
            z0, z1 = 5.6 + 4.6 * (1.0 - t0 * t0), 5.6 + 4.6 * (1.0 - t1 * t1)
            dx, dz = x1 - x0, z1 - z0
            make_uv_box(f"Overpass_Arch_{int(dy*10)}_{k}", (0.5 * (x0 + x1), by + dy, 0.5 * (z0 + z1)),
                        (math.hypot(dx, dz) + 0.15, 0.30, 0.34), mat_red, col_str,
                        rot_deg=(0, -math.degrees(math.atan2(dz, dx)), 0), ink=0.03)
    for sx in (-9.8, 9.8):
        make_uv_box(f"Overpass_Pier_{int(sx)}", (sx, by, 2.7), (1.0, 3.2, 5.4), mat_slate, col_str, ink=0.04)

    # Corner Vector Billboards
    for bname, loc, bw, bh, rot, bkey in [
        ("BB_1", (-12.2, 19.0, 10.2), 10.5, 6.4, (0, 0,  90), "burger"),
        ("BB_2", ( 12.2, 19.0, 10.8), 10.5, 6.4, (0, 0, -90), "space"),
        ("BB_3", (-12.2, 46.0, 11.4), 11.0, 6.6, (0, 0,  90), "chart"),
        ("BB_4", ( 12.2, 46.0, 10.4), 10.5, 6.4, (0, 0, -90), "cat"),
        ("BB_5", (-12.2,  6.0,  9.4),  9.8, 6.0, (0, 0,  90), "cat"),
        ("BB_6", ( 12.2,  6.0,  9.6),  9.8, 6.0, (0, 0, -90), "burger"),
    ]:
        make_uv_box(f"{bname}_Frm", loc, (bw + 0.85, 0.60, bh + 0.85), mat_gold, col_str, rot_deg=rot, ink=0.05)
        yaw = math.radians(rot[2])
        make_uv_quad_panel(f"{bname}_Art", (loc[0] + math.sin(yaw) * 0.34, loc[1] - math.cos(yaw) * 0.34, loc[2]), bw, bh, bb_mats[bkey], col_str, rot_deg=rot)

    # Shared-Mesh Faceted Trees
    tree_protos = []
    for ci, cname in enumerate(("Green", "Pink", "Orange")):
        t_parts = [
            make_uv_cyl(f"_tp_tr_{ci}", (0, 0, 1.35), 0.22, 2.7, mat_trunk, col_proto, segs=7, r2=0.15),
            make_ico(f"_tp_c1_{ci}", (0, 0, 3.25), (1.42, 1.42, 1.26), tree_mats[ci], col_proto, subdiv=1),
            make_ico(f"_tp_c2_{ci}", (0.48, 0.24, 3.78), (0.92, 0.92, 0.84), tree_mats[ci], col_proto, subdiv=1),
        ]
        bpy.ops.object.select_all(action='DESELECT')
        for o in t_parts: o.select_set(True)
        bpy.context.view_layer.objects.active = t_parts[0]; bpy.ops.object.join()
        tp = bpy.context.view_layer.objects.active; tp.name = f"Proto_ATPTree_{cname}"
        tree_protos.append((tp.data, add_ink_hull_from_mesh(tp, 0.045, col_proto).data))

    t_cnt = 0
    def put_tree(x, y, z, ci, sc=1.0, yaw=0.0, col=col_trees):
        nonlocal t_cnt
        md, idata = tree_protos[ci % 3]
        o = bpy.data.objects.new(f"Tree_{t_cnt}", md); oi = bpy.data.objects.new(f"Tree_{t_cnt}_Ink", idata)
        for obj in (o, oi): obj.location = (x, y, z); obj.rotation_euler = (0, 0, math.radians(yaw)); obj.scale = (sc, sc, sc); col.objects.link(obj)
        oi.visible_shadow = False; t_cnt += 1

    for ti, ty in enumerate([-90, -78, -66, -36, -24, 1, 13, 21, 43, 57, 67, 75, 100, 114, 128]):
        c_idx = 1 if (ti % 4 == 1) else 0
        put_tree(-8.9, ty, 0.18, c_idx, sc=0.92, yaw=ti * 47)
        if abs(ty - 6) > 4:
            put_tree(8.9, ty, 0.18, c_idx, sc=0.92, yaw=ti * 63)

    # Organic Central Park
    mat_grass = make_toon_mat("ATP_CParkGrass", (0.36, 0.72, 0.30), rough=0.86)
    mat_path  = make_toon_mat("ATP_CParkPath",  (0.91, 0.85, 0.72), rough=0.84)
    mat_lake  = make_toon_mat("ATP_CParkLake",  (0.32, 0.68, 0.88), rough=0.35, spec=0.18)
    mat_stone = make_toon_mat("ATP_CParkStone", (0.88, 0.88, 0.90), rough=0.72)
    flag_mats = [make_toon_mat("ATP_FR", (0.86, 0.30, 0.28)), make_toon_mat("ATP_FY", (0.94, 0.76, 0.22)), make_toon_mat("ATP_FB", (0.28, 0.60, 0.86))]

    make_uv_box("CPark_Lawn", (114, 4, 0.14), (84.0, 88.0, 0.28), mat_grass, col_park, ink=0.05)
    for li, (lx, ly, lr, sx, sy) in enumerate([(120, -4, 18.0, 1.15, 0.95), (132, 6, 12.5, 1.0, 1.15)]):
        make_uv_cyl(f"CPark_PathR_{li}", (lx, ly, 0.29), lr + 6.5, 0.06, mat_path, col_park, segs=28, sx_scale=sx, sy_scale=sy)
        make_uv_cyl(f"CPark_Shore_{li}", (lx, ly, 0.31), lr + 2.4, 0.06, mat_grass, col_park, segs=28, sx_scale=sx, sy_scale=sy)
        make_uv_cyl(f"CPark_Lake_{li}",  (lx, ly, 0.34), lr,       0.06, mat_lake, col_park, segs=28, sx_scale=sx, sy_scale=sy, ink=0.05)
    make_uv_box("CPark_Path1", (96, 18, 0.30), (46.0, 4.0, 0.06), mat_path, col_park, rot_deg=(0, 0, -32))
    make_uv_box("CPark_Path2", (94, -14, 0.30), (44.0, 4.0, 0.06), mat_path, col_park, rot_deg=(0, 0, 22))
    fx, fy = 86.0, 18.0
    make_uv_cyl("CPark_FestPlaza", (fx, fy, 0.31), 11.2, 0.08, mat_path, col_park, segs=28, ink=0.05)
    make_uv_cyl("CPark_FntBasin",  (fx, fy, 0.72),  3.5, 0.80, mat_stone, col_park, segs=24, ink=0.05)
    make_uv_cyl("CPark_FntWater",  (fx, fy, 0.96),  3.1, 0.36, mat_lake, col_park, segs=24)
    make_uv_cyl("CPark_FntCol",    (fx, fy, 1.85),  0.62, 2.0, mat_stone, col_park, segs=14, ink=0.04)
    make_uv_cyl("CPark_FntBowl",   (fx, fy, 2.85),  1.55, 0.38, mat_stone, col_park, segs=20, ink=0.04)
    for pi in range(6):
        ang = math.radians(pi * 60.0)
        ux, uy = fx + 9.8 * math.cos(ang), fy + 9.8 * math.sin(ang)
        make_uv_cyl(f"CPark_Pole_{pi}", (ux, uy, 2.3), 0.09, 4.2, mat_stone, col_park, segs=8, ink=0.025)
        make_uv_box(f"CPark_Flag_{pi}", (ux, uy, 4.1), (1.3, 0.10, 0.60), flag_mats[pi % 3], col_park, rot_deg=(0, 0, pi * 60), ink=0.025)

    rng = random.Random(303)
    for ti, (tx, ty, ci) in enumerate([
        (76, 38, 0), (82, 42, 0), (90, 39, 2), (98, 41, 0), (108, 38, 0), (118, 40, 1), (130, 39, 0), (144, 36, 2), (149, 28, 0),
        (76, 26, 2), (76,  4, 0), (77, -8, 2), (76, -22, 0), (78, -33, 0), (88, -34, 2), (98, -35, 0), (108, -34, 0), (118, -35, 2),
        (132, -33, 0), (146, -28, 0), (150, -14, 1), (150, 2, 0), (148, 16, 2), (100, 26, 0), (106, 22, 2), (96, 3, 0),
        (98, -4, 0), (94, -22, 2), (112, 26, 0), (124, 26, 1), (136, 26, 0), (142, -16, 2), (104, 8, 0), (84, -26, 0),
    ]):
        put_tree(tx, ty, 0.28, ci, sc=rng.uniform(0.95, 1.38), yaw=rng.uniform(0, 360), col=col_park)

    # Walk-In Blue & Cream Route-12 City Bus
    bx, by, bz = 4.4, 5.5, 0.07
    mat_b_bl = make_toon_mat("ATP_BusBlue", (0.28, 0.56, 0.84), rough=0.62)
    mat_b_cr = make_toon_mat("ATP_BusCream", (0.94, 0.91, 0.84), rough=0.72)
    mat_b_gl = make_toon_mat("ATP_BusGlass", (0.54, 0.78, 0.92), rough=0.18, alpha=0.40)
    mat_b_st = make_toon_mat("ATP_BusSeatOrange", (0.88, 0.46, 0.20), rough=0.78)
    mat_b_pl = make_toon_mat("ATP_BusPoleYellow", (0.94, 0.76, 0.20), rough=0.48)
    mat_tire = make_toon_mat("ATP_TireBlack", (0.16, 0.16, 0.20), rough=0.86)
    mat_hub  = make_toon_mat("ATP_HubWhite", (0.86, 0.88, 0.90), rough=0.45)
    mat_hl   = make_toon_mat("ATP_BusHL", (1.0, 0.92, 0.68), emit_rgb=(1.0, 0.90, 0.60), emit_str=0.8)
    mat_sgn  = make_toon_mat("ATP_BusSign", (0.96, 0.74, 0.18), emit_rgb=(0.98, 0.76, 0.20), emit_str=0.9)

    make_uv_box("Bus12_Lower", (bx, by, bz + 1.06), (2.44, 10.4, 1.00), mat_b_bl, col_veh, ink=0.04)
    make_uv_box("Bus12_BumF",  (bx, by + 5.25, bz + 0.64), (2.52, 0.24, 0.28), mat_b_cr, col_veh, ink=0.025)
    make_uv_box("Bus12_BumB",  (bx, by - 5.25, bz + 0.64), (2.52, 0.24, 0.28), mat_b_cr, col_veh, ink=0.025)
    make_uv_box("Bus12_Upper", (bx, by, bz + 2.90), (2.48, 10.4, 0.46), mat_b_cr, col_veh, ink=0.04)
    make_uv_box("Bus12_Glass", (bx, by, bz + 2.12), (2.38, 10.1, 1.12), mat_b_gl, col_veh)
    make_uv_box("Bus12_R12",   (bx, by + 5.22, bz + 2.88), (1.30, 0.08, 0.28), mat_sgn, col_veh, ink=0.02)
    for sx in (-1.16, 1.16):
        for sy in (-5.0, -1.7, 1.7, 5.0):
            make_uv_box(f"Bus12_Pil_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 2.12), (0.16, 0.24, 1.15), mat_b_cr, col_veh)
    make_uv_box("Bus12_Hatch", (bx, by + 1.0, bz + 3.20), (1.15, 1.15, 0.16), mat_b_bl, col_veh, ink=0.035)
    for ri, ry in enumerate((-3.8, -2.4, -1.0, 0.4, 1.8, 3.2)):
        for sx in (-0.80, 0.80):
            make_uv_box(f"Bus12_Seat_{ri}_{int(sx*10)}", (bx + sx, by + ry, bz + 1.32), (0.60, 0.62, 0.70), mat_b_st, col_veh)
        make_uv_cyl(f"Bus12_Pole_{ri}", (bx - 0.34, by + ry, bz + 2.02), 0.032, 1.85, mat_b_pl, col_veh, segs=6)
    for sx in (-1.18, 1.18):
        for sy in (-3.1, 3.1):
            make_uv_cyl(f"Bus12_W_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 0.44), 0.44, 0.30, mat_tire, col_veh, segs=16, rot_deg=(0, 90, 0), ink=0.03)
            make_uv_cyl(f"Bus12_H_{int(sx*10)}_{int(sy*10)}", (bx + sx + (0.04 if sx > 0 else -0.04), by + sy, bz + 0.44), 0.22, 0.28, mat_hub, col_veh, segs=12, rot_deg=(0, 90, 0))
    for sx in (-0.82, 0.82):
        make_uv_box(f"Bus12_HL_{int(sx*10)}", (bx + sx, by + 5.24, bz + 0.90), (0.40, 0.08, 0.22), mat_hl, col_veh)

    # Shared Low-Poly Outlined Cars
    mat_c_gl = make_toon_mat("ATP_CarGlass", (0.52, 0.76, 0.90), rough=0.22)
    mat_tsgn = make_toon_mat("ATP_TaxiSign", (0.96, 0.96, 0.98), emit_rgb=(1.0, 0.94, 0.70), emit_str=0.45)
    c_protos = {}
    for k, (rgb, is_t) in {
        "taxi": ((0.94, 0.76, 0.18), True), "red": ((0.84, 0.30, 0.28), False),
        "blue": ((0.32, 0.56, 0.84), False), "green": ((0.32, 0.70, 0.44), False),
        "purple": ((0.56, 0.38, 0.76), False), "orange": ((0.90, 0.52, 0.24), False),
    }.items():
        mb = make_toon_mat(f"ATP_Car_{k}", rgb, rough=0.62, spec=0.14)
        parts = [make_uv_box(f"_cp_b_{k}", (0, 0, 0.64), (1.88, 4.30, 0.66), mb, col_proto),
                 make_uv_box(f"_cp_c_{k}", (0, -0.1, 1.24), (1.64, 2.30, 0.56), mat_c_gl, col_proto)]
        if is_t: parts.append(make_uv_box(f"_cp_t_{k}", (0, -0.1, 1.62), (0.64, 0.26, 0.20), mat_tsgn, col_proto))
        for sx in (-0.90, 0.90):
            for sy in (-1.28, 1.28):
                parts.append(make_uv_cyl(f"_cp_w_{k}_{int(sx*10)}_{int(sy*10)}", (sx, sy, 0.34), 0.34, 0.24, mat_tire, col_proto, segs=12, rot_deg=(0, 90, 0)))
        bpy.ops.object.select_all(action='DESELECT')
        for o in parts: o.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]; bpy.ops.object.join()
        cp = bpy.context.view_layer.objects.active; cp.name = f"Proto_ATPCar_{k}"
        c_protos[k] = (cp.data, add_ink_hull_from_mesh(cp, 0.035, col_proto).data)

    for si, (k, loc, yaw) in enumerate([
        ("taxi", (2.2, 16, 0.07), 0), ("red", (-2.2, 14, 0.07), 180), ("blue", (-5.4, 8, 0.07), 180),
        ("taxi", (-2.2, 4, 0.07), 180), ("green", (-2.2, -16, 0.07), 180), ("purple", (-5.4, -22, 0.07), 180),
        ("orange", (2.2, -18, 0.07), 0), ("taxi", (5.4, -26, 0.07), 0), ("red", (2.2, -32, 0.07), 0),
        ("blue", (5.4, 44, 0.07), 0), ("taxi", (2.2, 52, 0.07), 0), ("green", (5.4, 62, 0.07), 0),
        ("orange", (-2.2, 48, 0.07), 180), ("purple", (-5.4, 58, 0.07), 180), ("taxi", (-2.2, 72, 0.07), 180),
        ("red", (22, 34.8, 0.07), -90), ("taxi", (-24, 29.2, 0.07), 90), ("blue", (36, 29.2, 0.07), 90),
        ("taxi", (3.0, -210, 1.02), 0), ("red", (-3.0, -245, 1.02), 180),
    ]):
        md, idata = c_protos[k]
        o = bpy.data.objects.new(f"TrafficCar_{si}", md); oi = bpy.data.objects.new(f"TrafficCar_{si}_Ink", idata)
        for obj in (o, oi): obj.location = Vector(loc); obj.rotation_euler = (0, 0, math.radians(yaw)); col_veh.objects.link(obj)
        oi.visible_shadow = False

    # Uploaded Free GLB Street/Cafe/Park Props
    all_glbs = []
    for zname in ("atp_mehpoly_cafe_props.zip", "atp_mehpoly_street_props.zip", "atp_mehpoly_shipping_props.zip", "atp_shuriken_town_park_kit.zip", "atp_street_50_glb.zip"):
        zp = os.path.join(in_dir, zname)
        if os.path.exists(zp):
            dst = os.path.join(work_dir, zname[:-4]); os.makedirs(dst, exist_ok=True)
            with zipfile.ZipFile(zp) as zf: zf.extractall(dst)
            for r, _, fs in os.walk(dst):
                for fn in fs:
                    if fn.lower().endswith(".glb"): all_glbs.append(os.path.join(r, fn))
    all_glbs.sort()

    def load_p(key, sub, th):
        hit = next((p for p in all_glbs if sub in os.path.basename(p).lower()), None)
        if not hit: return None
        before = set(bpy.data.objects)
        try: bpy.ops.import_scene.gltf(filepath=hit)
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
        mn = Vector((1e9, 1e9, 1e9)); mx = Vector((-1e9, -1e9, -1e9))
        for c in obj.bound_box:
            p = Vector(c); mn.x = min(mn.x, p.x); mn.y = min(mn.y, p.y); mn.z = min(mn.z, p.z)
            mx.x = max(mx.x, p.x); mx.y = max(mx.y, p.y); mx.z = max(mx.z, p.z)
        sc = th / max(mx.z - mn.z, 1e-4)
        shift = Vector((-0.5 * (mn.x + mx.x), -0.5 * (mn.y + mx.y), -mn.z))
        for v in obj.data.vertices: v.co = (v.co + shift) * sc
        obj.data.update(); obj.name = f"Proto_ATP_{key}"; link_only(obj, col_proto)
        return obj

    protos = {}
    for k, sub, th in [
        ("cafe_set", "outdoor_set_green", 2.25), ("streetlamp", "prop_streetlamp", 5.20),
        ("traffic_lt", "traffic_light", 4.70), ("bench", "prop_bench", 0.88), ("hydrant", "prop_hydrant", 0.80),
        ("bus_stop", "town-bus-stop", 2.85), ("vending", "prop_vending_cola", 1.90), ("hotdog", "prop_hotdogcart", 2.20),
        ("gazebo", "park-gazebo", 4.20), ("picnic", "park-picnic-area", 1.10), ("clock", "town-square-clock", 4.50),
        ("bakery_van", "veh_van_bakery", 2.45),
    ]:
        p = load_p(k, sub, th)
        if p: protos[k] = p

    def put(k, name, loc, yaw=0.0):
        p = protos.get(k)
        if not p: return
        o = bpy.data.objects.new(name, p.data); o.location = Vector(loc); o.rotation_euler = (0, 0, math.radians(yaw))
        col_props.objects.link(o)

    for i, cy in enumerate([5, 16, 46, 62]):
        put("cafe_set", f"AveCafeW_{i}", (-10.8, cy, 0.18), 90); put("cafe_set", f"AveCafeE_{i}", (10.8, cy, 0.18), -90)
    for i, ly in enumerate([-38, -18, 2, 22, 42, 68, 98]):
        put("streetlamp", f"AveLampW_{i}", (-8.4, ly, 0.18), -90); put("streetlamp", f"AveLampE_{i}", (8.4, ly, 0.18), 90)
    for i, (tx, ty, yaw) in enumerate([(-8.6, 24.0, 0), (8.6, 40.0, 180), (-8.6, -16.0, 0), (8.6, 0.0, 180)]):
        put("traffic_lt", f"AveTLight_{i}", (tx, ty, 0.18), yaw)
    put("bus_stop", "MainBusStop_1", (10.6, 5.5, 0.18), -90)
    put("vending", "MainVending_1", (-11.4, 10.0, 0.18), 90)
    put("hotdog", "ParkHotDog_1", (79.0, 13.0, 0.30), -45)
    put("gazebo", "ParkGazebo_1", (96.0, 32.0, 0.28), 20)
    put("picnic", "ParkPicnic_1", (88.0, -22.0, 0.28), 15)
    put("clock", "ParkClock_1", (76.0, 26.0, 0.28), 0)
    if "bakery_van" in protos:
        vp = protos["bakery_van"]
        xs = [c[0] for c in vp.bound_box]; ys = [c[1] for c in vp.bound_box]
        put("bakery_van", "AveBakeryVan_1", (-5.4, 18.0, 0.07), (90.0 if (max(xs) - min(xs)) > (max(ys) - min(ys)) else 0.0) + 180.0)
    for i, by in enumerate([10, 48, 66]):
        put("bench", f"AveBench_{i}", (10.8, by, 0.18), -90); put("hydrant", f"AveHydr_{i}", (-8.3, by + 3, 0.18), 0)

    col_proto.hide_viewport = True
    col_proto.hide_render = True

# ==============================================================================
# 7. FAST FREE-CPU QA RENDERER (100% UNOBSTRUCTED ANGLES!) + FULL .GLB EXPORT
# ==============================================================================
def configure_fast_qa(rx, ry, samples=3):
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'BLENDER_WORKBENCH'):
        try: sc.render.engine = eng; break
        except TypeError: pass
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    ee = sc.eevee
    for attr, val in (("taa_render_samples", samples), ("use_raytracing", False), ("use_volumetric_shadows", False),
                      ("use_gtao", False), ("shadow_ray_count", 1), ("shadow_step_count", 2), ("shadow_resolution_scale", 0.5)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = -0.10
    return sc

def aim_cam(cam, loc, target, lens=26.0):
    cam.location = Vector(loc); cam.data.lens = lens; cam.data.clip_end = 2500.0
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
    for o in objs:
        col.objects.link(o)
        if o.type == 'ARMATURE':
            if o.animation_data: o.animation_data.action = None
            o.location = Vector(loc); o.rotation_euler = (0, 0, math.radians(yaw_deg))
    return objs

def render_v4_qas(out_dir, hero_blend, sky_dome, sky_mats):
    sc = configure_fast_qa(1024, 576, samples=3)
    cam = bpy.data.objects.new("ATP_QACam", bpy.data.cameras.new("ATP_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    col_h = get_col("QA_HeroScale")
    hero_objs = append_hero_at(hero_blend, (8.5, 5.2, 0.18), -110.0, col_h)

    # 1) EXACT 1000327594.jpg ANGLE: Golden Ring Halo Tower, Clean Cel Sky Bowl, Painterly Bay & Hazy Hills!
    aim_cam(cam, (0.0, 74.0, 130.0), (0.0, 155.0, 118.0), lens=22.0)
    sc.render.filepath = os.path.join(out_dir, "atp_p1_v4_golden_ring_vista_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_v4_golden_ring_vista_qa.png")

    # 2) EXACT 1000327596.jpg / 1000327597.jpg ANGLE: Main Avenue, Pastel Rooftops, X-Crosswalk & Central Park!
    aim_cam(cam, (10.0, -56.0, 76.0), (10.0, 34.0, 6.0), lens=24.0)
    sc.render.filepath = os.path.join(out_dir, "atp_p1_v4_avenue_topdown_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_v4_avenue_topdown_qa.png")

    # 3) 2x2 Sheet: Street Level | Full Unobstructed Island Aerial | Kloppenheim Golden Sky | Overcast Park & Beach!
    sc.render.resolution_x, sc.render.resolution_y = 720, 405
    panels = []

    aim_cam(cam, (0.0, -4.0, 4.8), (0.0, 48.0, 8.5), lens=28.0)
    p1 = os.path.join(out_dir, "_v4_street.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); panels.append(p1)

    # Full Unobstructed Island City + Bridge + Beach + Harbor + Painterly Ocean + Hazy Hills!
    aim_cam(cam, (-245.0, -255.0, 215.0), (0.0, 12.0, 10.0), lens=24.0)
    p2 = os.path.join(out_dir, "_v4_island_full.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); panels.append(p2)

    if len(sky_mats) >= 2:
        sky_dome.active_material = sky_mats[1]
        for poly in sky_dome.data.polygons: poly.material_index = 1
    aim_cam(cam, (-24.0, -42.0, 48.0), (4.0, 114.0, 68.0), lens=24.0)
    p3 = os.path.join(out_dir, "_v4_kloppenheim.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); panels.append(p3)

    if len(sky_mats) >= 3:
        sky_dome.active_material = sky_mats[2]
        for poly in sky_dome.data.polygons: poly.material_index = 2
    aim_cam(cam, (68.0, -24.0, 26.0), (118.0, 6.0, 6.0), lens=26.0)
    p4 = os.path.join(out_dir, "_v4_overcast.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); panels.append(p4)

    if sky_mats:
        sky_dome.active_material = sky_mats[0]
        for poly in sky_dome.data.polygons: poly.material_index = 0

    stitch_grid_png(panels, cols=2, out_png=os.path.join(out_dir, "atp_p1_v4_island_skybowl_qa.png"))
    slog("[QA RENDERED] atp_p1_v4_island_skybowl_qa.png")

    for o in hero_objs:
        if o and o.name in bpy.data.objects: bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_work")
    tex_dir = os.path.join(out_dir, "_tex")

    sky_dir = os.path.join(work, "skies")
    os.makedirs(sky_dir, exist_ok=True)
    with zipfile.ZipFile(os.path.join(in_dir, "atp_selected_3skies_2k.zip")) as zf:
        zf.extractall(sky_dir)

    clear_scene()
    col_skybowl = get_col("ATP_CelSkyBowl")
    col_base    = get_col("ATP_IslandBayHillsRoads")
    col_sky     = get_col("ATP_IconicSkyscrapers")
    col_bld     = get_col("ATP_MidRiseBlocks")
    col_str     = get_col("ATP_AvenueLandmarks")
    col_trees   = get_col("ATP_FacetedTrees")
    col_park    = get_col("ATP_CentralPark")
    col_veh     = get_col("ATP_VehiclesAndBus")
    col_props   = get_col("ATP_StreetProps")
    col_proto   = get_col("_ATP_Prototypes")

    # 1) Clean Luminous 360° Cel-Shaded Sky Bowl (No blocking 3D cloud lumps!)
    sky_dome, sky_mats = build_sky_bowl_dome(col_skybowl, sky_dir, tex_dir, center_xy=(0.0, 27.0), radius=548.0)

    tree_mats = [
        make_toon_mat("ATP_LeafGreen",  (0.32, 0.70, 0.30), rough=0.86),
        make_toon_mat("ATP_LeafPink",   (0.94, 0.58, 0.74), rough=0.84),
        make_toon_mat("ATP_LeafOrange", (0.90, 0.50, 0.22), rough=0.86),
    ]

    # 2) Build Complete Refined 1:1 A-Ta-Place Island City!
    build_island_foundation(col_base, tex_dir)
    build_iconic_skyscrapers(col_sky, tex_dir)
    build_dense_midrises(col_bld, tex_dir, tree_mats)
    bb_mats = bake_billboard_mats(tex_dir)
    build_landmarks_park_bus_traffic(col_str, col_trees, col_park, col_veh, col_props, col_proto, bb_mats, tree_mats, in_dir, work)

    # 3) Fast Free-CPU QA Sheets
    render_v4_qas(out_dir, os.path.join(in_dir, "hero_main_v4.blend"), sky_dome, sky_mats)

    # 4) Restore GPU-Ready 24-Sample Settings & Archive Master .blend
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass
    out_blend = os.path.join(out_dir, "stryga_atp_city_p1_v4.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED MASTER BLEND] stryga_atp_city_p1_v4.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    # 5) Export Complete Island City + Clean Cel Sky Bowl .GLB!
    bpy.ops.object.select_all(action='DESELECT')
    for c in (col_skybowl, col_base, col_sky, col_bld, col_str, col_trees, col_park, col_veh, col_props):
        for o in c.objects:
            if o.type == 'MESH': o.select_set(True)
    out_glb = os.path.join(out_dir, "stryga_atp_city_p1_v4.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED FULL ISLAND CITY GLB] stryga_atp_city_p1_v4.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_p1_v4_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
