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
    """EXACT vectorized sRGB -> Linear conversion (eliminates double-gamma white-wash!)."""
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
    """Saves an sRGB float [0..1] RGBA array to PNG with ZERO double-gamma bleaching!"""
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
    m = bpy.data.materials.get("ATP_InkOutline")
    if m:
        return m
    m = bpy.data.materials.new("ATP_InkOutline")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (srgb(0.08), srgb(0.07), srgb(0.14), 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "use_backface_culling_shadow"):
        m.use_backface_culling_shadow = True
    return m

def make_toon_mat(name, rgb, rough=0.88, spec=0.06, metal=0.0, coat=0.0, alpha=1.0, emit_rgb=None, emit_str=0.0):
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
        bsdf.inputs["Coat Roughness"].default_value = 0.18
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

def make_tex_mat(name, png_path, rough=0.86, spec=0.08, emit_str=0.0, repeat=True, unlit=False, backface_cull=False):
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
        # Exports cleanly as KHR_materials_unlit in GLB -> crisp cel sky bowl with zero specular washout!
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
# 1. CEL-SHADED + COMIC-OUTLINE SKY BOWL GENERATOR (FROM USER'S 3 SELECTED HDRIS!)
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

def bake_cel_comic_sky_from_hdr(hdr_path, out_png, mat_name, exposure=0.65, sat_boost=1.28, bands=6):
    """
    Converts a real Poly Haven 2K .hdr sky into a crisp CEL-SHADED + COMIC-OUTLINE dome texture:
      - Upper hemisphere equirectangular slice (with horizon overlap)
      - Filmic tone-mapping (zero white-out!)
      - Crisp quantized cel-shading luminance bands on clouds & sky
      - Subtle dark-indigo comic ink contour lines around cloud rims!
    """
    im = bpy.data.images.load(hdr_path, check_existing=False)
    w, h = im.size[0], im.size[1]
    raw = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))[:, :, :3]
    bpy.data.images.remove(im)

    # Slice upper hemisphere (from slightly below horizon up to zenith!)
    y_start = max(0, h // 2 - int(h * 0.03))
    hemi = resize_rgb_bilinear(raw[y_start:, :, :], 512, 1024)

    # Filmic tone map (prevents sun/clouds from ever blowing out!)
    lin = np.maximum(hemi * exposure, 0.0)
    mapped = (lin * (2.51 * lin + 0.03)) / (lin * (2.43 * lin + 0.59) + 0.14)
    srgb_img = linear_to_srgb_np(np.clip(mapped, 0.0, 1.0))

    # Boost storybook saturation cleanly
    lum = 0.299 * srgb_img[:, :, 0] + 0.587 * srgb_img[:, :, 1] + 0.114 * srgb_img[:, :, 2]
    srgb_img = np.clip(lum[:, :, None] + (srgb_img - lum[:, :, None]) * sat_boost, 0.0, 1.0)

    # Compute cloud mask (brighter, lower-saturation fluffy puffs vs deep blue sky!)
    c_max = np.max(srgb_img, axis=2)
    c_min = np.min(srgb_img, axis=2)
    sat = (c_max - c_min) / np.maximum(c_max, 1e-4)
    cloud_mask = np.clip((lum - 0.42) * 3.0, 0.0, 1.0) * np.clip((0.38 - sat) * 4.0, 0.0, 1.0)

    # Cel-Shading Posterization (crisp smooth-stepped 2D anime/comic bands on clouds + gentle banding on sky!)
    q_lum = np.floor(lum * bands + 0.35) / float(bands)
    # Softly blend quantized cel steps stronger on clouds (0.78) and smoother on sky gradient (0.35)
    blend_w = 0.35 + 0.48 * cloud_mask
    cel_lum = lum * (1.0 - blend_w) + q_lum * blend_w
    scale_l = cel_lum / np.maximum(lum, 1e-3)
    cel_rgb = np.clip(srgb_img * np.clip(scale_l[:, :, None], 0.55, 1.35), 0.0, 1.0)

    # Comic Ink Outlines along cloud rims & strong cel-band edges (via fast NumPy Sobel gradient!)
    # Smooth cloud_mask slightly first (3x3 box blur) so ink lines look clean & hand-drawn, never noisy!
    cm = cloud_mask
    cm_s = (
        np.roll(cm, -1, 0) + np.roll(cm, 1, 0) + np.roll(cm, -1, 1) + np.roll(cm, 1, 1) + 2.0 * cm
    ) / 6.0
    gx = np.roll(cm_s, -1, 1) - np.roll(cm_s, 1, 1)
    gy = np.roll(cm_s, -1, 0) - np.roll(cm_s, 1, 0)
    grad = np.sqrt(gx * gx + gy * gy)
    # Also detect sharp cel-shadow step inside clouds
    cl_g = np.sqrt((np.roll(cel_lum, -1, 1) - np.roll(cel_lum, 1, 1)) ** 2 + (np.roll(cel_lum, -1, 0) - np.roll(cel_lum, 1, 0)) ** 2)
    edge = np.clip((grad - 0.055) * 6.5, 0.0, 0.78) + np.clip((cl_g - 0.08) * 3.5, 0.0, 0.45) * cloud_mask
    edge = np.clip(edge, 0.0, 0.78)
    # Fade edges near very bottom horizon band so sky meets hills smoothly
    edge[:24, :] *= np.linspace(0.0, 1.0, 24)[:, None]

    ink_col = np.array([0.18, 0.21, 0.36], dtype=np.float32)  # crisp storybook navy-indigo comic ink!
    final_rgb = cel_rgb * (1.0 - edge[:, :, None]) + ink_col * edge[:, :, None]

    rgba = np.ones((512, 1024, 4), dtype=np.float32)
    rgba[:, :, :3] = final_rgb
    save_rgba_png(rgba, out_png)
    slog(f"  [CEL SKY BOWL] Baked comic-outlined cel sky <- {os.path.basename(hdr_path)}")
    return make_tex_mat(mat_name, out_png, unlit=True, repeat=True, backface_cull=True)

def build_sky_bowl_dome(col_sky, sky_dir, tex_dir, center_xy=(0.0, 27.0), radius=548.0):
    """
    Builds a 360-degree Hemisphere Sky Bowl covering the ENTIRE island city, ocean & hill ring!
    - Inward-facing normals + single-sided backface culling:
      * Orbiting OUTSIDE the bowl in 3D viewer = backfaces culled -> crystal-clear full diorama view!
      * Inside the city / looking across skyline & horizon = full 360° cel-shaded comic sky bowl!
    - Bakes & attaches ALL 3 of the user's selected skies as switchable materials!
    """
    slog("=== Building 360° Cel-Shaded Comic-Outline Sky Bowl from Your 3 Selected HDRIs ===")
    sky_specs = [
        ("SkyBowl_PartlyCloudy", "kloofendal_48d_partly_cloudy_puresky_2k.hdr", 0.58, 1.32, 6),
        ("SkyBowl_Kloppenheim",  "kloppenheim_06_puresky_2k.hdr",              0.68, 1.28, 6),
        ("SkyBowl_Overcast",     "overcast_soil_puresky_2k.hdr",               0.70, 1.18, 5),
    ]
    sky_mats = []
    for mname, hfile, exp, sat, bnds in sky_specs:
        hp = os.path.join(sky_dir, hfile)
        if os.path.exists(hp):
            png_p = os.path.join(tex_dir, f"{mname}.png")
            sky_mats.append(bake_cel_comic_sky_from_hdr(hp, png_p, mname, exposure=exp, sat_boost=sat, bands=bnds))

    # Build Hemisphere Bowl (radius=548m, base tucked cleanly to Z=-8m below ocean rim, apex at Z=+430m!)
    cx, cy = center_xy
    me = bpy.data.meshes.new("ATP_SkyBowl_Dome_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    segs_u, segs_v = 48, 20
    grid = []
    for j in range(segs_v + 1):
        vf = j / float(segs_v)  # 0=horizon rim (-8m), 1=zenith apex (+430m)
        elev = vf * (0.5 * math.pi)
        r_ring = radius * math.cos(elev)
        z_ring = -8.0 + (radius * 0.80) * math.sin(elev)
        row = []
        for i in range(segs_u + 1):
            uf = i / float(segs_u)
            ang = 2.0 * math.pi * uf
            x = cx + r_ring * math.cos(ang)
            y = cy + r_ring * math.sin(ang)
            row.append((bm.verts.new((x, y, z_ring)), uf, vf))
        grid.append(row)

    for j in range(segs_v):
        ra, rb = grid[j], grid[j + 1]
        for i in range(segs_u):
            # Inward-facing winding so normals point INTO the city bowl!
            v00, u00, v0 = ra[i]
            v10, u10, _  = ra[i + 1]
            v11, u11, v1 = rb[i + 1]
            v01, u01, _  = rb[i]
            f = bm.faces.new((v00, v01, v11, v10))
            f.loops[0][uv].uv = (u00, v0)
            f.loops[1][uv].uv = (u01, v1)
            f.loops[2][uv].uv = (u11, v1)
            f.loops[3][uv].uv = (u10, v0)
    bm.to_mesh(me); bm.free()
    set_smooth(me)
    for m in sky_mats:
        me.materials.append(m)
    dome = bpy.data.objects.new("ATP_SkyBowl_Dome", me)
    dome.visible_shadow = False  # NEVER blocks directional sun shadows!
    col_sky.objects.link(dome)

    # Also configure Blender's World & Key Sun using the default Partly Cloudy HDRI at balanced non-bleaching energy!
    sc = bpy.context.scene
    w = sc.world or bpy.data.worlds.new("ATP_IslandWorld")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.name = "Weather_BG"
    bg.inputs["Strength"].default_value = 0.62  # Balanced fill -> rich colors, zero white wash!
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.name = "Weather_EnvTex"
    hp0 = os.path.join(sky_dir, "kloofendal_48d_partly_cloudy_puresky_2k.hdr")
    if os.path.exists(hp0):
        hi = bpy.data.images.load(hp0, check_existing=True)
        hi.name = "HDR_PARTLY_CLOUDY"
        hi.pack()
        env.image = hi
    # Pack the other 2 HDRs into the .blend for instant weather switching later!
    for key_h, fn_h in (("HDR_KLOPPENHEIM", "kloppenheim_06_puresky_2k.hdr"), ("HDR_OVERCAST", "overcast_soil_puresky_2k.hdr")):
        p_h = os.path.join(sky_dir, fn_h)
        if os.path.exists(p_h):
            h_im = bpy.data.images.load(p_h, check_existing=True)
            h_im.name = key_h
            h_im.pack()
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out_n.inputs["Surface"])

    sun = bpy.data.objects.new("Weather_KeySun", bpy.data.lights.new("Weather_KeySun", 'SUN'))
    sun.data.energy = 2.10  # Crisp warm storybook shadows without blowing out highlights!
    sun.data.color = (1.00, 0.95, 0.86)
    sun.data.angle = math.radians(0.8)  # Sharp cel-like shadows!
    sun.rotation_euler = (math.radians(44.0), math.radians(14.0), math.radians(-42.0))
    bpy.context.scene.collection.objects.link(sun)

    slog(f"[PASS SKY BOWL] 360° Hemisphere Cel-Shaded Comic Sky Bowl built with {len(sky_mats)} switchable skies.")
    return dome, sky_mats

# ==============================================================================
# 2. METRIC UV-MAPPED PRIMITIVES (SHARP WINDOWS + CRISP INK OUTLINES!)
# ==============================================================================
def add_ink_hull_from_mesh(base_obj, thick, col):
    me = base_obj.data.copy()
    me.name = f"{base_obj.name}_InkM"
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.clear()
    me.materials.append(make_ink_mat())
    o = bpy.data.objects.new(f"{base_obj.name}_Ink", me)
    o.location = base_obj.location.copy()
    o.rotation_euler = base_obj.rotation_euler.copy()
    o.scale = base_obj.scale.copy()
    o.visible_shadow = False
    col.objects.link(o)
    return o

def make_uv_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0,
                tile_w=12.0, tile_h=16.0, top_mat=None):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts:
        v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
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
    bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    if top_mat is not None:
        me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM")
        bmi = bmesh.new()
        bmesh.ops.create_cube(bmi, size=1.0)
        for v in bmi.verts:
            v.co = Vector((v.co.x * (sx + 2 * ink), v.co.y * (sy + 2 * ink), v.co.z * (sz + 2 * ink)))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces)
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free()
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy()
        oi.visible_shadow = False
        col.objects.link(oi)
    return o

def make_uv_taper(name, center_bot, bot_wh, top_wh, h, mat, col, rot_z=0.0, ink=0.0,
                  tile_w=14.0, tile_h=18.0, top_mat=None):
    bw, bd = bot_wh; tw, td = top_wh
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    vb = [bm.verts.new((-bw * 0.5, -bd * 0.5, 0)), bm.verts.new((bw * 0.5, -bd * 0.5, 0)),
          bm.verts.new((bw * 0.5, bd * 0.5, 0)), bm.verts.new((-bw * 0.5, bd * 0.5, 0))]
    vt = [bm.verts.new((-tw * 0.5, -td * 0.5, h)), bm.verts.new((tw * 0.5, -td * 0.5, h)),
          bm.verts.new((tw * 0.5, td * 0.5, h)), bm.verts.new((-tw * 0.5, td * 0.5, h))]
    spans = [bw, bd, bw, bd]
    for i in range(4):
        ni = (i + 1) % 4
        f = bm.faces.new((vb[i], vb[ni], vt[ni], vt[i]))
        f.material_index = 0
        u_s, v_s = spans[i] / tile_w, h / tile_h
        f.loops[0][uv].uv = (0, 0); f.loops[1][uv].uv = (u_s, 0)
        f.loops[2][uv].uv = (u_s, v_s); f.loops[3][uv].uv = (0, v_s)
    ft = bm.faces.new((vt[0], vt[1], vt[2], vt[3]))
    ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops: lp[uv].uv = (0.5, 0.5)
    bm.faces.new((vb[3], vb[2], vb[1], vb[0])).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center_bot)
    o.rotation_euler = (0, 0, math.radians(rot_z))
    col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM")
        bmi = bmesh.new()
        vbi = [bmi.verts.new(((-bw * 0.5 - ink if sx < 0 else bw * 0.5 + ink), (-bd * 0.5 - ink if sy < 0 else bd * 0.5 + ink), -ink)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        vti = [bmi.verts.new(((-tw * 0.5 - ink if sx < 0 else tw * 0.5 + ink), (-td * 0.5 - ink if sy < 0 else td * 0.5 + ink), h + ink)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for i in range(4):
            ni = (i + 1) % 4
            bmi.faces.new((vbi[i], vbi[ni], vti[ni], vti[i]))
        bmi.faces.new((vti[0], vti[1], vti[2], vti[3]))
        bmi.faces.new((vbi[3], vbi[2], vbi[1], vbi[0]))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces)
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free()
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = o.location.copy(); oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False
        col.objects.link(oi)
    return o

def make_uv_cyl(name, center, r1, h, mat, col, segs=20, rot_deg=(0, 0, 0), r2=None,
                ink=0.0, smooth=False, tile_w=14.0, tile_h=16.0, top_mat=None, sx_scale=1.0, sy_scale=1.0):
    r2 = r1 if r2 is None else r2
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    rb, rt = [], []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs
        ca, sa = math.cos(a), math.sin(a)
        rb.append(bm.verts.new((r1 * ca * sx_scale, r1 * sa * sy_scale, -h * 0.5)))
        rt.append(bm.verts.new((r2 * ca * sx_scale, r2 * sa * sy_scale,  h * 0.5)))
    circ = 2.0 * math.pi * 0.5 * (r1 + r2) * 0.5 * (sx_scale + sy_scale)
    u_tot = max(1.0, round(circ / tile_w))
    v_tot = h / tile_h
    for i in range(segs):
        ni = (i + 1) % segs
        f = bm.faces.new((rb[i], rb[ni], rt[ni], rt[i]))
        f.material_index = 0
        u0, u1 = u_tot * (i / float(segs)), u_tot * ((i + 1) / float(segs))
        f.loops[0][uv].uv = (u0, 0); f.loops[1][uv].uv = (u1, 0)
        f.loops[2][uv].uv = (u1, v_tot); f.loops[3][uv].uv = (u0, v_tot)
    ft = bm.faces.new(rt)
    ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops: lp[uv].uv = (0.5, 0.5)
    bm.faces.new(list(reversed(rb))).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    if smooth: set_smooth(me)
    me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    if ink > 0.0:
        add_ink_hull_from_mesh(o, ink, col)
    return o

def make_ico(name, center, radius_xyz, mat, col, subdiv=2, ink=0.0, smooth=False):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    rx, ry, rz = radius_xyz
    for v in bm.verts:
        v.co = Vector((v.co.x * rx, v.co.y * ry, v.co.z * rz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    if smooth: set_smooth(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM")
        bmi = bmesh.new()
        bmesh.ops.create_icosphere(bmi, subdivisions=subdiv, radius=1.0)
        for v in bmi.verts:
            v.co = Vector((v.co.x * (rx + ink), v.co.y * (ry + ink), v.co.z * (rz + ink)))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces)
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free()
        if smooth: set_smooth(me_i)
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = Vector(center); oi.visible_shadow = False
        col.objects.link(oi)
    return o

# ==============================================================================
# 3. RICH NON-WASHED-OUT FACADE, BILLBOARD & SINGLE-SHEET ISLAND OCEAN TEXTURES
# ==============================================================================
def bake_facade_mat(tex_dir, name, wall_rgb, win_rgb, frame_rgb, cols=4, rows=5,
                    style="midrise", glow_prob=0.22):
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, f"fac_{name}.png")
    W, H = 512, 512
    img = np.ones((H, W, 4), dtype=np.float32)
    img[:, :, :3] = np.array(wall_rgb, dtype=np.float32)
    ink = np.array([0.10, 0.09, 0.16], dtype=np.float32)
    win = np.array(win_rgb, dtype=np.float32)
    win_hi = np.clip(win + 0.18, 0.0, 1.0)
    win_dk = np.clip(win * 0.72, 0.0, 1.0)
    win_warm = np.array([0.98, 0.80, 0.36], dtype=np.float32)
    frm = np.array(frame_rgb, dtype=np.float32)
    rng = np.random.default_rng(abs(hash(name)) % (2**31))
    yy, xx = np.mgrid[0:H, 0:W]

    if style == "diagrid":
        sheen = 0.10 * np.sin((xx * 0.8 + yy * 0.45) * 0.035)
        img[:, :, :3] = np.clip(win + sheen[:, :, None], 0.0, 1.0)
        d1 = np.abs(((xx + yy) % 64) - 32) < 4
        d2 = np.abs(((xx - yy) % 64) - 32) < 4
        hz = (yy % 32) < 3
        img[d1 | d2 | hz, :3] = frm
        img[(np.abs(((xx + yy) % 64) - 32) == 4) | (np.abs(((xx - yy) % 64) - 32) == 4), :3] = ink
    elif style == "halo_glass":
        sheen = 0.12 * np.sin((xx * 0.7 + yy * 0.5) * 0.03)
        img[:, :, :3] = np.clip(win + sheen[:, :, None], 0.0, 1.0)
        img[(yy % 64) < 5, :3] = frm
        img[(yy % 64) == 5, :3] = ink
        img[(xx % 128) < 4, :3] = frm
    elif style == "vertical_deco":
        cw, ch = W // cols, H // rows
        for r in range(rows):
            for c in range(cols):
                x0, x1 = c * cw + 14, (c + 1) * cw - 14
                y0, y1 = r * ch + 10, (r + 1) * ch - 10
                img[y0 - 3:y1 + 3, x0 - 3:x1 + 3, :3] = ink
                img[y0:y1, x0:x1, :3] = win_warm if rng.random() < 0.14 else win
                img[y0:y0 + 12, x0:x1, :3] = win_hi
    else:
        cw, ch = W // cols, H // rows
        pad_x = int(cw * (0.10 if style == "glass_tower" else 0.16))
        pad_y = int(ch * (0.12 if style == "glass_tower" else 0.20))
        for r in range(rows):
            ly = r * ch
            img[ly:min(H, ly + 6), :, :3] = np.clip(np.array(wall_rgb) * 0.76, 0.0, 1.0)
            img[min(H - 1, ly + 6):min(H, ly + 8), :, :3] = ink
            for c in range(cols):
                x0, x1 = c * cw + pad_x, (c + 1) * cw - pad_x
                y0, y1 = r * ch + pad_y, (r + 1) * ch - pad_y
                img[max(0, y0 - 4):min(H, y1 + 4), max(0, x0 - 4):min(W, x1 + 4), :3] = ink
                img[y0:y1, x0:x1, :3] = frm
                ix0, ix1, iy0, iy1 = x0 + 5, x1 - 5, y0 + 5, y1 - 5
                if ix1 > ix0 and iy1 > iy0:
                    lit = rng.random() < glow_prob
                    img[iy0:iy1, ix0:ix1, :3] = win_warm if lit else win
                    if not lit:
                        mid_y = (iy0 + iy1) // 2
                        img[iy0:mid_y, ix0:ix1, :3] = win_dk
                        for dy in range(iy0, iy1):
                            sx = ix0 + int((dy - iy0) * 0.6)
                            if sx + 7 < ix1:
                                img[dy, sx:sx + 7, :3] = win_hi
                mx = (x0 + x1) // 2
                img[y0:y1, mx - 2:mx + 2, :3] = frm

    save_rgba_png(img, p)
    return make_tex_mat(f"Mat_Fac_{name}", p, rough=0.72 if style != "midrise" else 0.86, spec=0.10, repeat=True)

def bake_island_ocean_single_sheet(tex_dir, cx_set, cy_set, ocean_r, half_w, half_d, chamfer):
    """
    Bakes ONE unified 1024x1024 cel-shaded Island Ocean texture mapped 1:1 across the entire bay:
      - ZERO repetitive stripe tiling!
      - Crisp white cartoon surf-foam ring hugging the chamfered Island City coastline & outer hill shore!
      - Vibrant turquoise coastal shallows -> rich storybook cerulean deep bay!
      - Clean sparse stylized comic wave arcs!
    """
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, "atp_island_ocean_1024.png")
    S = 1024
    # World coordinates corresponding to UV [0..1] across [-ocean_r, +ocean_r] around (cx_set, cy_set)
    lin = np.linspace(-ocean_r, ocean_r, S, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)  # relative to island center (cx_set, cy_set)

    # Exact signed distance outside the chamfered rectangular island!
    ax = np.abs(xx)
    ay = np.abs(yy)
    d_box = np.maximum(ax - half_w, ay - half_d)
    # Chamfer diagonal planes (|x| + |y| <= half_w + half_d - chamfer)
    d_diag = (ax + ay - (half_w + half_d - chamfer)) * 0.70710678
    d_island = np.maximum(d_box, d_diag)  # 0 at seawall, >0 outward in ocean!
    # Also distance from outer hill shoreline (r = 390m)
    r_dist = np.sqrt(xx * xx + yy * yy)
    d_outer = np.maximum(0.0, 390.0 - r_dist)
    d_coast = np.minimum(np.maximum(d_island, 0.0), d_outer)

    # 3-Tone Cel-Shaded Storybook Water Palette (Rich Saturated Blues — Zero White Wash!)
    col_deep  = np.array([0.11, 0.42, 0.72], dtype=np.float32)  # rich cerulean deep bay
    col_mid   = np.array([0.16, 0.54, 0.80], dtype=np.float32)  # vibrant mid-bay blue
    col_shal  = np.array([0.22, 0.68, 0.82], dtype=np.float32)  # turquoise coastal shallows
    col_foam  = np.array([0.92, 0.97, 0.99], dtype=np.float32)  # crisp comic surf foam
    col_glint = np.array([0.52, 0.82, 0.95], dtype=np.float32)  # soft stylized wave streaks
    col_ink_w = np.array([0.08, 0.30, 0.58], dtype=np.float32)  # subtle cartoon wave shadow

    # Smooth organic wobble on shoreline distance for painterly foam!
    wob = 3.2 * np.sin(xx * 0.045 + yy * 0.035) + 2.0 * np.cos(xx * 0.09 - yy * 0.07)
    dc = d_coast + wob

    img = np.ones((S, S, 4), dtype=np.float32)
    img[:, :, :3] = col_deep

    # Mid-bay cel tone band
    mid_mask = (dc < 95.0) | (np.sin(xx * 0.015 + yy * 0.012) > 0.25)
    img[mid_mask, :3] = col_mid
    # Turquoise coastal shallow band (0..34m from island & outer shore!)
    img[dc < 34.0, :3] = col_shal
    # Secondary foam ripple band (11..15m from coast)
    img[(dc > 11.0) & (dc < 14.5), :3] = col_glint
    # Crisp white cartoon shoreline foam band (0..6.5m from seawall & shore!)
    img[dc < 6.8, :3] = col_foam

    # Sparse, clean horizontal comic wave strokes (large painterly spacing -> ZERO moiré!)
    wave_y = np.sin(yy * 0.16 + np.sin(xx * 0.04) * 1.4)
    wave_x = np.sin(xx * 0.075 + np.cos(yy * 0.05) * 1.8)
    stroke_hi = (dc > 16.0) & (wave_y > 0.955) & (wave_x > 0.35)
    stroke_dk = (dc > 18.0) & (wave_y < -0.965) & (wave_x < -0.35)
    img[stroke_hi, :3] = col_glint
    img[stroke_dk, :3] = col_ink_w

    save_rgba_png(img, p)
    slog("  [ISLAND OCEAN] Baked 1024x1024 single-sheet cel-shaded ocean w/ island foam ring & turquoise shallows.")
    return make_tex_mat("ATP_IslandOcean_Mat", p, rough=0.45, spec=0.14, repeat=False)

def bake_billboard_mats(tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    mats = {}
    W, H = 512, 320
    yy, xx = np.mgrid[0:H, 0:W]
    ink = np.array([0.08, 0.07, 0.15], dtype=np.float32)

    def circ(arr, cx, cy, r, col, out=6):
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        if out > 0: arr[(d <= r + out) & (d >= r), :3] = ink
        arr[d < r, :3] = np.array(col, dtype=np.float32)

    def rect(arr, x0, y0, x1, y1, col, out=5):
        if out > 0: arr[max(0, y0 - out):min(H, y1 + out), max(0, x0 - out):min(W, x1 + out), :3] = ink
        arr[max(0, y0):min(H, y1), max(0, x0):min(W, x1), :3] = np.array(col, dtype=np.float32)

    b1 = np.ones((H, W, 4), dtype=np.float32); b1[:, :, :3] = [0.95, 0.65, 0.12]
    circ(b1, 256, 160, 118, (0.98, 0.80, 0.28), 0)
    circ(b1, 256, 180, 108, (0.86, 0.50, 0.18), 7)
    rect(b1, 140, 160, 372, 178, (0.20, 0.68, 0.24), 6)
    rect(b1, 144, 142, 368, 160, (0.98, 0.78, 0.10), 6)
    rect(b1, 138, 110, 374, 142, (0.38, 0.16, 0.10), 7)
    rect(b1, 148, 72, 364, 110, (0.84, 0.48, 0.18), 7)
    p1 = os.path.join(tex_dir, "bb_burger.png"); save_rgba_png(b1, p1)
    mats["burger"] = make_tex_mat("Mat_BB_Burger", p1, rough=0.72, spec=0.06, emit_str=0.06, repeat=False)

    b2 = np.ones((H, W, 4), dtype=np.float32); b2[:, :, :3] = [0.11, 0.13, 0.36]
    for sx, sy, sr in [(64, 250, 9), (430, 260, 11), (96, 80, 7), (420, 95, 8)]:
        circ(b2, sx, sy, sr, (1.0, 0.90, 0.46), 0)
    circ(b2, 256, 160, 78, (0.88, 0.34, 0.24), 7)
    dx, dy = xx - 256.0, yy - 160.0
    rx, ry = dx * math.cos(0.32) + dy * math.sin(0.32), -dx * math.sin(0.32) + dy * math.cos(0.32)
    rd = np.sqrt((rx / 145.0) ** 2 + (ry / 32.0) ** 2)
    b2[(rd > 0.72) & (rd < 1.05) & (yy < 178), :3] = [0.96, 0.74, 0.20]
    p2 = os.path.join(tex_dir, "bb_space.png"); save_rgba_png(b2, p2)
    mats["space"] = make_tex_mat("Mat_BB_Space", p2, rough=0.72, spec=0.06, emit_str=0.06, repeat=False)

    b3 = np.ones((H, W, 4), dtype=np.float32); b3[:, :, :3] = [0.12, 0.56, 0.80]
    rect(b3, 44, 42, 468, 278, (0.94, 0.94, 0.96), 7)
    for bx, bh, bc in [(90, 120, (0.88, 0.24, 0.24)), (170, 165, (0.95, 0.64, 0.14)), (250, 205, (0.20, 0.68, 0.34)), (330, 248, (0.48, 0.26, 0.80))]:
        rect(b3, bx, 60, bx + 56, bh, bc, 6)
    p3 = os.path.join(tex_dir, "bb_chart.png"); save_rgba_png(b3, p3)
    mats["chart"] = make_tex_mat("Mat_BB_Chart", p3, rough=0.72, spec=0.06, emit_str=0.06, repeat=False)

    b4 = np.ones((H, W, 4), dtype=np.float32); b4[:, :, :3] = [0.24, 0.72, 0.62]
    circ(b4, 256, 152, 86, (0.94, 0.54, 0.20), 7)
    circ(b4, 224, 164, 13, (0.09, 0.08, 0.14), 0)
    circ(b4, 288, 164, 13, (0.09, 0.08, 0.14), 0)
    circ(b4, 256, 136, 11, (0.90, 0.32, 0.38), 0)
    p4 = os.path.join(tex_dir, "bb_cat.png"); save_rgba_png(b4, p4)
    mats["cat"] = make_tex_mat("Mat_BB_Cat", p4, rough=0.72, spec=0.06, emit_str=0.06, repeat=False)
    return mats

def make_uv_quad_panel(name, center, w, h, mat, col, rot_deg=(0, 0, 0)):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    vs = [bm.verts.new((-w * 0.5, 0, -h * 0.5)), bm.verts.new((w * 0.5, 0, -h * 0.5)),
          bm.verts.new((w * 0.5, 0, h * 0.5)), bm.verts.new((-w * 0.5, 0, h * 0.5))]
    f = bm.faces.new(vs)
    for lp, tc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        lp[uv].uv = tc
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    return o

# ==============================================================================
# 4. TRUE ISLAND CITY COASTLINE, RING ROAD, BEACH COVE, HARBOR, BRIDGE & 360 HILLS
# ==============================================================================
def build_island_city_foundation(col_base, col_clouds, tex_dir):
    slog("=== Building True Chamfered Island City, Coastal Ring Blvd, Beach Cove, Harbor & 360° Hills ===")
    CX, CY = 0.0, 27.0
    HW, HD, CH = 178.0, 144.0, 24.0  # Chamfered Island footprint (356m x 288m!)

    mat_sand_w = make_toon_mat("ATP_WarmSidewalk", (0.86, 0.80, 0.68), rough=0.88)
    mat_asph   = make_toon_mat("Road_Asphalt_ATP", (0.31, 0.35, 0.43), rough=0.84)
    mat_white  = make_toon_mat("ATP_RoadWhite", (0.94, 0.94, 0.96), rough=0.72)
    mat_yell   = make_toon_mat("ATP_RoadYellow", (0.94, 0.72, 0.16), rough=0.72)
    mat_wall   = make_toon_mat("ATP_IslandSeawall", (0.68, 0.66, 0.62), rough=0.82)
    mat_beach  = make_toon_mat("ATP_BeachSand", (0.92, 0.81, 0.56), rough=0.90)
    mat_pier   = make_toon_mat("ATP_HarborPier", (0.58, 0.42, 0.28), rough=0.82)
    mat_red    = make_toon_mat("ATP_BridgeRed", (0.84, 0.22, 0.20), rough=0.60)
    mat_far_b  = make_toon_mat("ATP_DistantCity", (0.48, 0.58, 0.70), rough=0.88)
    mat_cloud  = make_toon_mat("ATP_CartoonCloud", (0.95, 0.96, 0.98), rough=0.92, spec=0.02)
    mat_park_g = make_toon_mat("ATP_ParkGrass", (0.28, 0.64, 0.24), rough=0.86)

    # 1) Chamfered Octagonal Island Deck + Stepped Concrete Seawall (Zero raw cut edges!)
    pts_2d = [
        (CX - HW + CH, CY - HD), (CX + HW - CH, CY - HD),
        (CX + HW,      CY - HD + CH), (CX + HW, CY + HD - CH),
        (CX + HW - CH, CY + HD), (CX - HW + CH, CY + HD),
        (CX - HW,      CY + HD - CH), (CX - HW, CY - HD + CH),
    ]
    def make_extruded_poly(name, pts, z0, z1, mat, col, ink=0.0):
        me = bpy.data.meshes.new(f"{name}_M")
        bm = bmesh.new()
        vb = [bm.verts.new((px, py, z0)) for px, py in pts]
        vt = [bm.verts.new((px, py, z1)) for px, py in pts]
        n = len(pts)
        for i in range(n):
            ni = (i + 1) % n
            bm.faces.new((vb[i], vb[ni], vt[ni], vt[i]))
        bm.faces.new(vt)
        bm.faces.new(list(reversed(vb)))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me); bm.free()
        me.materials.append(mat)
        o = bpy.data.objects.new(name, me)
        col.objects.link(o)
        if ink > 0.0:
            add_ink_hull_from_mesh(o, ink, col)
        return o

    # Lower seawall base + upper warm sandstone island deck!
    pts_sw = [(px * 1.012, CY + (py - CY) * 1.012) for px, py in pts_2d]
    make_extruded_poly("Island_SeawallBase", pts_sw, -2.4, -0.15, mat_wall, col_base, ink=0.10)
    make_extruded_poly("Island_MainDeck",    pts_2d, -0.25, 0.00, mat_sand_w, col_base, ink=0.08)

    # 2) SINGLE-SHEET 360° CEL-SHADED ISLAND OCEAN (R = 548m, ZERO repeating stripes!)
    ocean_r = 548.0
    mat_sea = bake_island_ocean_single_sheet(tex_dir, CX, CY, ocean_r, HW + 2.0, HD + 2.0, CH)
    wme = bpy.data.meshes.new("Island_Ocean360_M")
    wbm = bmesh.new()
    wuv = wbm.loops.layers.uv.new("UVMap")
    segs_o = 64
    wc = wbm.verts.new((CX, CY, -1.45))
    w_ring = [wbm.verts.new((CX + ocean_r * math.cos(2.0 * math.pi * i / segs_o),
                             CY + ocean_r * math.sin(2.0 * math.pi * i / segs_o), -1.45)) for i in range(segs_o)]
    for i in range(segs_o):
        ni = (i + 1) % segs_o
        f = wbm.faces.new((wc, w_ring[i], w_ring[ni]))
        for lp in f.loops:
            u = (lp.vert.co.x - CX) / (2.0 * ocean_r) + 0.5
            v = (lp.vert.co.y - CY) / (2.0 * ocean_r) + 0.5
            lp[wuv].uv = (u, v)
    bmesh.ops.recalc_face_normals(wbm, faces=wbm.faces)
    wbm.to_mesh(wme); wbm.free()
    wme.materials.append(mat_sea)
    col_base.objects.link(bpy.data.objects.new("Island_Ocean360", wme))

    # 3) EAST SANDY BEACH COVE (beside Central Park) + WEST HARBOR DOCK & GANTRY CRANE!
    make_uv_cyl("Island_EastBeach", (184.0, 6.0, -1.10), 26.0, 0.90, mat_beach, col_base, segs=22, sx_scale=0.68, sy_scale=1.65, ink=0.06)
    umb_cols = [make_toon_mat("ATP_UmbR", (0.88, 0.24, 0.24)), make_toon_mat("ATP_UmbB", (0.20, 0.56, 0.86)), make_toon_mat("ATP_UmbY", (0.94, 0.74, 0.16))]
    for ui, (ux, uy) in enumerate([(184, -12), (186, 2), (185, 16), (183, 28)]):
        make_uv_cyl(f"BeachUmbP_{ui}", (ux, uy, 0.2), 0.08, 2.2, mat_white, col_base, segs=6)
        make_uv_cyl(f"BeachUmbT_{ui}", (ux, uy, 1.35), 1.7, 0.55, umb_cols[ui % 3], col_base, segs=10, r2=0.1, ink=0.04)

    # West Harbor Shipping Pier + Stacked Containers + Red Gantry Crane!
    make_uv_box("Harbor_PierMain", (-188, 128, -0.45), (22.0, 44.0, 1.4), mat_pier, col_base, ink=0.08)
    port_cols = [make_toon_mat("ATP_CR", (0.82, 0.24, 0.20)), make_toon_mat("ATP_CB", (0.20, 0.46, 0.78)),
                 make_toon_mat("ATP_CY", (0.92, 0.70, 0.16)), make_toon_mat("ATP_CT", (0.16, 0.58, 0.54))]
    for ci, (cx, cy, cz) in enumerate([(-184, 138, 1.5), (-184, 128, 1.5), (-184, 118, 1.5), (-184, 138, 4.1), (-175, 132, 1.5)]):
        make_uv_box(f"Harbor_Cont_{ci}", (cx, cy, cz), (2.8, 7.6, 2.6), port_cols[ci % 4], col_base, ink=0.05)
    # Iconic Red Port Gantry Crane
    for gy in (112, 122):
        make_uv_box(f"Crane_Leg_{gy}", (-192, gy, 7.5), (1.0, 1.0, 14.0), mat_red, col_base, ink=0.05)
    make_uv_box("Crane_Boom", (-195, 117, 14.5), (22.0, 1.4, 1.4), mat_red, col_base, ink=0.06)

    # 4) SCENIC SOUTH RED-ARCH ISLAND CONNECTOR BRIDGE (Links Island City South across the Bay to Mainland Hills!)
    # Runs along X=0 from Y=-117 (South Island Edge) to Y=-370 (South Mainland Hill Terrace)!
    br_y0, br_y1 = -117.0, -370.0
    br_yc, br_len = 0.5 * (br_y0 + br_y1), abs(br_y1 - br_y0)
    make_uv_box("IslandBridge_Deck", (0.0, br_yc, 0.40), (15.6, br_len, 1.10), mat_wall, col_base, ink=0.08)
    make_uv_box("IslandBridge_Road", (0.0, br_yc, 0.98), (13.6, br_len, 0.08), mat_asph, col_base)
    for dy_p in (-160, -210, -260, -310):
        make_uv_box(f"IslandBridge_Pier_{abs(dy_p)}", (0.0, float(dy_p), -2.2), (14.4, 2.6, 5.2), mat_wall, col_base, ink=0.06)
    # Twin iconic Red Suspension Arches on the bridge center span!
    for sx in (-7.4, 7.4):
        for k in range(12):
            t0, t1 = -1.0 + 2.0 * (k / 12.0), -1.0 + 2.0 * ((k + 1) / 12.0)
            y0, y1 = -235.0 + t0 * 52.0, -235.0 + t1 * 52.0
            z0, z1 = 1.2 + 22.0 * (1.0 - t0 * t0), 1.2 + 22.0 * (1.0 - t1 * t1)
            dy, dz = y1 - y0, z1 - z0
            make_uv_box(f"IslandBridge_Arch_{int(sx)}_{k}", (sx, 0.5 * (y0 + y1), 0.5 * (z0 + z1)),
                        (0.95, math.hypot(dy, dz) + 0.3, 1.1), mat_red, col_base,
                        rot_deg=(math.degrees(math.atan2(dz, dy)), 0, 0), ink=0.06)

    # 18 Sailboats dotted across the rich cerulean bay!
    mat_hull = make_toon_mat("ATP_BoatHull", (0.90, 0.34, 0.22), rough=0.70)
    rng = random.Random(42)
    for bi in range(18):
        ang = 2.0 * math.pi * (bi / 18.0) + rng.uniform(-0.10, 0.10)
        dist = rng.uniform(250.0, 345.0)
        bx, by = CX + dist * math.cos(ang), CY + dist * math.sin(ang)
        if abs(bx) < 28.0 and by < -110.0:
            continue  # Keep clear of South Island Bridge!
        yaw = rng.uniform(-45.0, 45.0)
        make_uv_box(f"Sailboat_Hull_{bi}", (bx, by, -1.10), (3.6, 1.4, 0.78), mat_hull, col_base, rot_deg=(0, 0, yaw), ink=0.05)
        make_uv_box(f"Sailboat_Sail_{bi}", (bx, by,  0.70), (0.12, 1.9, 3.1), mat_white, col_base, rot_deg=(0, 8, yaw), ink=0.04)

    # 5) 360° LUSH GREEN SCENIC HILL RING (Rich non-washed-out Storybook Greens & Misty Teal Peaks!)
    hill_grad_p = os.path.join(tex_dir, "atp_hill_ring_grad_v3.png")
    gh = np.ones((256, 32, 4), dtype=np.float32)
    stops = [
        (0.00, (0.76, 0.74, 0.54)),  # warm sandy coastal edge
        (0.07, (0.28, 0.58, 0.34)),  # lush green lower shore
        (0.32, (0.24, 0.52, 0.38)),  # rich hillside forest
        (0.68, (0.34, 0.56, 0.54)),  # muted sage-teal upper ridges (matches 1000327594.jpg!)
        (1.00, (0.48, 0.66, 0.68)),  # misty coastal mountain crests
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
    mat_hill = make_tex_mat("ATP_360_HillRing_Mat", hill_grad_p, rough=0.92, spec=0.02, repeat=False)

    hme = bpy.data.meshes.new("Horizon_360HillRing_M")
    hbm = bmesh.new()
    huv = hbm.loops.layers.uv.new("UVMap")
    h_segs = 96
    rad_profile = [
        (380.0, -2.2, 0.00), (394.0, 1.4, 0.00), (416.0, 2.8, 0.05),
        (448.0, 28.0, 0.48), (484.0, 66.0, 1.00), (520.0, 44.0, 0.72), (548.0, -3.5, 0.00),
    ]
    h_rings = []
    for r_val, z_base, amp in rad_profile:
        row = []
        for i in range(h_segs):
            a = 2.0 * math.pi * i / h_segs
            mod = (
                1.00 + 0.24 * math.sin(3.0 * a - 0.5) + 0.18 * math.cos(5.0 * a + 0.8)
                + 0.12 * math.sin(7.0 * a + 1.4)
                + 0.16 * math.exp(-(((math.sin(a) - 1.0) ** 2 + math.cos(a) ** 2) / 0.45))
            )
            z = z_base * (1.0 + amp * (mod - 1.0)) if amp > 0.0 else z_base
            row.append(hbm.verts.new((CX + r_val * math.cos(a), CY + r_val * math.sin(a), z)))
        h_rings.append(row)
    for ri in range(len(h_rings) - 1):
        ra, rb = h_rings[ri], h_rings[ri + 1]
        for i in range(h_segs):
            ni = (i + 1) % h_segs
            f = hbm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
            for lp in f.loops:
                lp[huv].uv = (0.5, max(0.01, min(0.99, (lp.vert.co.z + 2.2) / 90.0)))
    bmesh.ops.recalc_face_normals(hbm, faces=hbm.faces)
    hbm.to_mesh(hme); hbm.free()
    set_smooth(hme)
    hme.materials.append(mat_hill)
    col_base.objects.link(bpy.data.objects.new("Horizon_360HillRing", hme))

    # 360° Distant Shoreline Skyline Silhouettes on the inner coastal shelf (R=396..412m)
    far_me = bpy.data.meshes.new("FarSkyline_UnitBox_M")
    fbm = bmesh.new(); bmesh.ops.create_cube(fbm, size=1.0)
    for v in fbm.verts: v.co.z += 0.5
    bmesh.ops.recalc_face_normals(fbm, faces=fbm.faces)
    fbm.to_mesh(far_me); fbm.free(); far_me.materials.append(mat_far_b)
    for fi in range(110):
        ang = 2.0 * math.pi * (fi / 110.0) + rng.uniform(-0.015, 0.015)
        north_b = math.exp(-((math.sin(ang) - 1.0) ** 2) / 0.35)
        fh = rng.uniform(9.0, 22.0) * (0.55 + 0.45 * math.sin(4.0 * ang + 0.4)) + north_b * rng.uniform(8.0, 24.0)
        fr = rng.uniform(394.0, 412.0)
        fo = bpy.data.objects.new(f"Far_RingBld_{fi}", far_me)
        fo.location = (CX + fr * math.cos(ang), CY + fr * math.sin(ang), 1.0)
        fo.rotation_euler = (0, 0, ang)
        fo.scale = (rng.uniform(5.5, 9.5), rng.uniform(5.5, 9.5), fh)
        col_base.objects.link(fo)

    # 6) HIGH OUTER-RING 3D PUFFY CARTOON CLOUDS (Z=195..230m at R=350..420m -> NEVER blocks top-down view!)
    for ci in range(10):
        ang = 2.0 * math.pi * (ci / 10.0) + 0.22
        crad = 365.0 + (ci % 3) * 24.0
        cx_c, cy_c, cz_c = CX + crad * math.cos(ang), CY + crad * math.sin(ang), 196.0 + (ci % 3) * 14.0
        for ox, oy, oz, r in [(0, 0, 0, 17), (-15, 2, -3, 12), (16, -2, -2, 13), (5, 3, 5, 11)]:
            make_ico(f"Cloud_{ci}_{ox}", (cx_c + ox, cy_c + oy, cz_c + oz), (r * 1.3, r * 0.78, r * 0.62), mat_cloud, col_clouds, subdiv=2, smooth=True)

    # 7) CLOSED ISLAND ROAD NETWORK (Every Avenue Connects into the Coastal Perimeter Ring Road — ZERO dead-ends!)
    # Coastal Perimeter Ring Road: West X=-164, East X=+164, South Y=-104, North Y=+156!
    make_uv_box("Road_RingNorth", (0,  156, 0.03), (326.0, 11.5, 0.06), mat_asph, col_base)
    make_uv_box("Road_RingSouth", (0, -104, 0.03), (326.0, 11.5, 0.06), mat_asph, col_base)
    make_uv_box("Road_RingWest",  (-164, 26, 0.03), (11.5, 268.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_RingEast",  ( 164, 26, 0.03), (11.5, 268.0, 0.06), mat_asph, col_base)
    # Interior Grid connecting strictly INSIDE the Ring Road (never poking off seawall!)
    make_uv_box("Road_MainAve", (0, 26, 0.032), (15.6, 262.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_WestAve", (-64, 26, 0.032), (13.6, 262.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_EastAve", ( 64, 26, 0.032), (13.6, 262.0, 0.06), mat_asph, col_base)
    for sy in (-48, -8, 32, 88, 144):
        make_uv_box(f"Road_Cross_{sy}", (0, sy, 0.034), (328.0, 13.6, 0.06), mat_asph, col_base)

    # Double Yellow Centerlines down Main Avenue
    for si, (y0, y1) in enumerate([(-97, -57), (-39, -17), (1, 23), (41, 79), (97, 135)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for dx in (-0.18, 0.18):
            make_uv_box(f"MainYLine_{si}_{int(dx*100)}", (dx, yc, 0.072), (0.14, L, 0.014), mat_yell, col_base)

    # Zebra Crosswalks + Signature Diagonal X-Scramble Crosswalk at Main Shopping Junction (0, 32)!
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

    # Green Roundabout Island at Upper Intersection (0, 88) + Main Ave Raised Sidewalk Curbs
    make_uv_cyl("Roundabout_Curb", (0, 88, 0.14), 5.0, 0.24, mat_sand_w, col_base, segs=24, ink=0.05)
    make_uv_cyl("Roundabout_Turf", (0, 88, 0.26), 4.4, 0.10, mat_park_g, col_base, segs=24)
    for bi, (y0, y1) in enumerate([(-97, -56), (-40, -16), (0, 24), (40, 80), (96, 136)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for sgn, st in ((-1, "W"), (1, "E")):
            make_uv_box(f"Curb_Main_{bi}_{st}", (sgn * 9.9, yc, 0.09), (4.2, L, 0.18), mat_sand_w, col_base)

    # Tidy Landscaped Park-Lots on the 2 Reserved Slots (Part 2 Hero Apt & Part 3 School) -> zero blank white holes!
    make_uv_box("Reserved_P2_HeroApt_Pad", (-21.5, -28.0, 0.10), (18.5, 22.0, 0.16), mat_park_g, col_base, ink=0.04)
    make_uv_box("Reserved_P3_School_Pad",  ( 36.0, -28.0, 0.10), (42.0, 24.0, 0.16), mat_park_g, col_base, ink=0.04)

# ==============================================================================
# 5. ICONIC HALO TOWER + RICH NON-WASHED-OUT SKYLINE + WALL-TO-WALL MID-RISES
# ==============================================================================
def build_exact_golden_ring_torus(name, center, R, r_tube, segs_u, segs_v, mat, col, ink=0.14):
    cx, cy, cz = center
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    rings = []
    for i in range(segs_u):
        a = 2.0 * math.pi * i / segs_u
        ca, sa = math.cos(a), math.sin(a)
        r_mod = r_tube * (1.03 if i % 2 == 0 else 0.98)
        row = []
        for j in range(segs_v):
            b = 2.0 * math.pi * j / segs_v
            cb, sb = math.cos(b), math.sin(b)
            rad = R + r_mod * cb
            row.append(bm.verts.new((cx + rad * ca, cy + r_mod * sb * 0.78, cz + rad * sa)))
        rings.append(row)
    for i in range(segs_u):
        ni = (i + 1) % segs_u
        for j in range(segs_v):
            nj = (j + 1) % segs_v
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); col.objects.link(o)
    if ink > 0.0: add_ink_hull_from_mesh(o, ink, col)
    return o

def build_iconic_skyscrapers(col_sky, tex_dir):
    slog("=== Building Richly Saturated Halo Tower & Iconic Skyscrapers ===")
    mat_gold   = make_toon_mat("ATP_GoldRing", (0.94, 0.66, 0.12), rough=0.42, spec=0.35, metal=0.25)
    mat_white  = make_toon_mat("ATP_PureWhite", (0.92, 0.90, 0.86), rough=0.80)
    mat_red    = make_toon_mat("ATP_AccentRed", (0.86, 0.22, 0.20), rough=0.60)
    mat_orange = make_toon_mat("ATP_RoofOrange", (0.90, 0.48, 0.18), rough=0.76)

    mat_halo_g = bake_facade_mat(tex_dir, "halo_glass", (0.24, 0.56, 0.80), (0.30, 0.64, 0.88), (0.18, 0.40, 0.62), style="halo_glass")
    mat_diag_g = bake_facade_mat(tex_dir, "diag_glass", (0.18, 0.48, 0.76), (0.26, 0.60, 0.86), (0.68, 0.82, 0.92), style="diagrid")
    mat_blue_t = bake_facade_mat(tex_dir, "sky_blue",   (0.22, 0.48, 0.72), (0.38, 0.68, 0.88), (0.74, 0.82, 0.90), cols=5, rows=6, style="glass_tower", glow_prob=0.14)
    mat_silv_t = bake_facade_mat(tex_dir, "sky_silver", (0.72, 0.75, 0.80), (0.34, 0.58, 0.78), (0.58, 0.62, 0.70), cols=5, rows=6, style="glass_tower", glow_prob=0.14)
    mat_teal_t = bake_facade_mat(tex_dir, "sky_teal",   (0.18, 0.52, 0.60), (0.36, 0.72, 0.82), (0.68, 0.80, 0.84), cols=5, rows=6, style="glass_tower", glow_prob=0.16)
    mat_deco_w = bake_facade_mat(tex_dir, "deco_white", (0.82, 0.78, 0.72), (0.34, 0.58, 0.78), (0.72, 0.68, 0.62), cols=4, rows=6, style="vertical_deco")

    hx, hy = 0.0, 118.0
    make_uv_box("HaloTower_Podium", (hx, hy, 5.0), (26.0, 22.0, 10.0), mat_white, col_sky, ink=0.16)
    make_uv_taper("HaloTower_Shaft", (hx, hy, 10.0), (22.0, 18.0), (14.6, 12.2), 98.0,
                  mat_halo_g, col_sky, ink=0.22, tile_w=14.0, tile_h=16.0, top_mat=mat_white)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p0 = Vector((hx + sx * 11.0, hy + sy * 9.0, 10.0))
            p1 = Vector((hx + sx * 7.3,  hy + sy * 6.1, 108.0))
            d = p1 - p0
            make_uv_box(f"Halo_GoldRib_{int(sx+2)}_{int(sy+2)}", 0.5 * (p0 + p1), (1.45, 1.45, d.length),
                        mat_gold, col_sky, rot_deg=(-math.degrees(math.atan2(d.y, d.z)), math.degrees(math.atan2(d.x, d.z)), 0), ink=0.08)
    make_uv_taper("HaloTower_Cap", (hx, hy, 108.0), (15.4, 13.0), (13.6, 11.2), 2.8, mat_white, col_sky, ink=0.14, top_mat=mat_white)
    ring_z, ring_R = 122.0, 10.8
    build_exact_golden_ring_torus("HaloTower_GoldenRing", (hx, hy, ring_z), ring_R, 1.85, 32, 10, mat_gold, col_sky, ink=0.15)
    make_ico("HaloTower_WhiteOrb", (hx, hy, ring_z), (4.6, 4.6, 4.6), mat_white, col_sky, subdiv=3, ink=0.16, smooth=True)
    make_uv_cyl("HaloTower_TopSpire", (hx, hy, ring_z + ring_R + 15.0), 0.72, 28.0, mat_white, col_sky, segs=12, r2=0.10, ink=0.08, smooth=True)

    dx, dy = 36.0, 122.0
    make_uv_taper("DiagPyramid_Tower", (dx, dy, 0.0), (19.0, 19.0), (2.8, 2.8), 114.0,
                  mat_diag_g, col_sky, ink=0.20, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    make_uv_cyl("DiagPyramid_Spire", (dx, dy, 120.5), 0.45, 13.0, mat_white, col_sky, segs=10, r2=0.08, ink=0.06)
    make_uv_box("DiagPyramid_RedBar", (dx, dy, 122.0), (6.4, 0.75, 1.05), mat_red, col_sky, ink=0.07)

    make_uv_cyl("OvalSail_Body", (56, 126, 51.0), 10.2, 102.0, mat_blue_t, col_sky, segs=22, r2=6.6,
                ink=0.20, smooth=True, tile_w=14.0, tile_h=14.0, sx_scale=0.82, sy_scale=1.18)
    make_ico("OvalSail_Dome", (56, 126, 102.0), (6.6 * 0.82, 6.6 * 1.18, 10.5), mat_blue_t, col_sky, subdiv=2, ink=0.16, smooth=True)

    for ci, (cx, cy, r, h, mat_c, cap_m) in enumerate([
        (-28, 120, 8.6, 114.0, mat_silv_t, mat_orange),
        (-54, 122, 8.2, 118.0, mat_teal_t, mat_orange),
        ( 26,  64, 9.2,  86.0, mat_blue_t, mat_orange),
    ]):
        make_uv_cyl(f"CylTower_{ci}", (cx, cy, h * 0.5), r, h, mat_c, col_sky, segs=20, ink=0.18, tile_w=12.0, tile_h=14.0)
        for zf in (0.58, 0.82):
            make_uv_cyl(f"CylRing_{ci}_{int(zf*100)}", (cx, cy, h * zf), r + 0.35, 1.8, mat_gold, col_sky, segs=20, ink=0.06)
        make_uv_cyl(f"CylCap_{ci}", (cx, cy, h + 1.4), r * 0.88, 2.8, cap_m, col_sky, segs=20, ink=0.10)

    make_uv_box("BlueGoldSlab_Body", (-41, 118, 55.0), (16.5, 14.5, 110.0), mat_blue_t, col_sky, ink=0.20, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    for gz in (42.0, 74.0, 102.0):
        make_uv_box(f"BlueGoldSlab_Band_{int(gz)}", (-41, 118, gz), (17.1, 15.1, 1.5), mat_gold, col_sky, ink=0.06)

    for bi, (tx, ty, tw, td, th, tm, is_deco) in enumerate([
        (-28, 66, 22, 20, 106, mat_deco_w, True),  (30, 94, 24, 20, 112, mat_blue_t, False),
        (-78, 122, 18, 16, 116, mat_deco_w, True), (-96, 118, 16, 16, 98, mat_deco_w, True),
        ( 76, 126, 18, 18, 106, mat_deco_w, True), (96, 116, 22, 18, 92, mat_blue_t, False),
        (-84, 66, 22, 20, 94, mat_teal_t, False),  (86, 68, 22, 20, 88, mat_silv_t, False),
        (-114, 96, 22, 20, 86, mat_blue_t, False), (116, 98, 20, 18, 84, mat_teal_t, False),
    ]):
        if is_deco:
            make_uv_box(f"DecoB_{bi}", (tx, ty, th * 0.36), (tw, td, th * 0.72), tm, col_sky, ink=0.18, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"DecoM_{bi}", (tx, ty, th * 0.80), (tw * 0.72, td * 0.72, th * 0.22), tm, col_sky, ink=0.16, tile_w=10.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"DecoT_{bi}", (tx, ty, th * 0.96), (tw * 0.42, td * 0.42, th * 0.12), mat_white, col_sky, ink=0.12)
            make_uv_cyl(f"DecoA_{bi}", (tx, ty, th + 7.5), 0.35, 15.0, mat_red if bi % 2 == 0 else mat_white, col_sky, segs=8, r2=0.08)
        else:
            make_uv_box(f"GlassB_{bi}", (tx, ty, th * 0.50), (tw, td, th), tm, col_sky, ink=0.18, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"GlassCap_{bi}", (tx, ty, th + 0.8), (tw + 0.4, td + 0.4, 1.6), mat_orange if bi % 2 else mat_white, col_sky, ink=0.10)

    ox, oy, oh = -42.0, 96.0, 76.0
    make_uv_box("ObsTower_Body", (ox, oy, oh * 0.5), (20.0, 18.0, oh), mat_teal_t, col_sky, ink=0.18, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    make_uv_cyl("ObsTower_Pad1", (ox, oy, oh + 0.16), 5.8, 0.12, mat_orange, col_sky, segs=24)
    make_uv_cyl("ObsTower_Pad2", (ox, oy, oh + 0.24), 3.4, 0.12, mat_gold, col_sky, segs=24)
    for rx, ry, sx, sy in [(ox, oy - 8.8, 19.6, 0.24), (ox, oy + 8.8, 19.6, 0.24), (ox - 9.8, oy, 0.24, 17.6), (ox + 9.8, oy, 0.24, 17.6)]:
        make_uv_box(f"Obs_Rail_{int(rx)}_{int(ry)}", (rx, ry, oh + 0.85), (sx, sy, 1.25), mat_red, col_sky, ink=0.04)

def build_dense_midrises(col_bld, tex_dir, tree_mats):
    slog("=== Building Richly Saturated Wall-to-Wall Mid-Rises, Fire Escapes & Rooftops ===")
    palettes = [
        ("terracotta", (0.78, 0.36, 0.24), (0.34, 0.62, 0.84), (0.92, 0.88, 0.80), (0.86, 0.48, 0.22)),
        ("peach",      (0.88, 0.60, 0.40), (0.36, 0.64, 0.86), (0.94, 0.90, 0.84), (0.84, 0.44, 0.20)),
        ("sage",       (0.48, 0.68, 0.56), (0.34, 0.60, 0.80), (0.88, 0.92, 0.88), (0.40, 0.62, 0.48)),
        ("sky_blue",   (0.28, 0.54, 0.78), (0.50, 0.76, 0.92), (0.88, 0.92, 0.96), (0.28, 0.50, 0.72)),
        ("cream",      (0.86, 0.78, 0.64), (0.34, 0.60, 0.80), (0.76, 0.68, 0.54), (0.82, 0.46, 0.24)),
        ("coral",      (0.76, 0.30, 0.26), (0.40, 0.66, 0.86), (0.92, 0.86, 0.82), (0.38, 0.58, 0.52)),
        ("slate_blue", (0.36, 0.44, 0.58), (0.50, 0.74, 0.90), (0.82, 0.86, 0.90), (0.42, 0.48, 0.60)),
    ]
    fac_mats  = [bake_facade_mat(tex_dir, f"mr_{n}", w, wn, fr, cols=4, rows=5, style="midrise", glow_prob=0.20) for n, w, wn, fr, _ in palettes]
    roof_mats = [make_toon_mat(f"ATP_Roof_{n}", rf, rough=0.84) for n, _, _, _, rf in palettes]
    mat_rim   = make_toon_mat("ATP_ParapetCream", (0.86, 0.82, 0.74), rough=0.84)
    mat_red   = make_toon_mat("ATP_RoofHutRed", (0.84, 0.20, 0.18), rough=0.68)
    mat_solar = make_toon_mat("ATP_SolarBlue", (0.10, 0.20, 0.40), rough=0.35, coat=0.40)
    mat_ac    = make_toon_mat("ATP_ACUnit", (0.66, 0.68, 0.74), rough=0.72)
    mat_deck  = make_toon_mat("ATP_RoofDeckWood", (0.68, 0.44, 0.22), rough=0.78)
    mat_metal = make_toon_mat("ATP_FireEscapeSteel", (0.22, 0.25, 0.32), rough=0.52, metal=0.55)
    awn_mats  = [
        make_toon_mat("ATP_AwnRed", (0.84, 0.22, 0.20), rough=0.76),
        make_toon_mat("ATP_AwnBlue", (0.18, 0.48, 0.80), rough=0.76),
        make_toon_mat("ATP_AwnPurple", (0.48, 0.26, 0.72), rough=0.76),
        make_toon_mat("ATP_AwnTeal", (0.14, 0.58, 0.56), rough=0.76),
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
                    ink=0.11, tile_w=11.0, tile_h=15.0, top_mat=roof_mats[p])
        make_uv_box(f"MRim_{idx}", (cx, cy, h + 0.38), (w + 0.30, d + 0.30, 0.76), mat_rim, col_bld, ink=0.07, top_mat=roof_mats[p])
        hx, hy = cx - w * 0.22, cy + d * 0.16
        make_uv_box(f"MHut_{idx}", (hx, hy, h + 1.85), (3.0, 2.6, 2.3), mat_rim, col_bld, ink=0.05)
        make_uv_box(f"MHutCap_{idx}", (hx, hy, h + 3.15), (3.4, 3.0, 0.42), mat_red, col_bld, ink=0.04)
        make_uv_box(f"MAC_{idx}", (cx + w * 0.24, cy + d * 0.20, h + 1.15), (1.5, 1.2, 0.95), mat_ac, col_bld, ink=0.04)
        if idx % 2 == 0:
            make_uv_box(f"MSol_{idx}", (cx + w * 0.16, cy - d * 0.14, h + 1.15), (4.0, 2.4, 0.16), mat_solar, col_bld, rot_deg=(18, 0, 0), ink=0.04)
        else:
            make_uv_box(f"MDeck_{idx}", (cx + w * 0.14, cy - d * 0.14, h + 0.85), (4.4, 3.0, 0.20), mat_deck, col_bld, ink=0.04)
        if idx % 2 == 0 and w >= 14.0:
            for ti in range(4):
                bo = bpy.data.objects.new(f"MRBush_{idx}_{ti}", b_me)
                bo.location = (cx - w * 0.34 + ti * (w * 0.22), cy - d * 0.34, h + 1.25)
                col_bld.objects.link(bo)
        if ave_dir != 0:
            ax = cx + ave_dir * (w * 0.5 + 1.05)
            make_uv_box(f"MAwn_{idx}", (ax, cy, 3.7), (2.1, d * 0.82, 0.30), awn_mats[idx % 4], col_bld, rot_deg=(0, ave_dir * 16, 0), ink=0.04)
        if add_fe:
            fex = cx + (ave_dir if ave_dir != 0 else -1) * (w * 0.5 + 0.65)
            n_fl = max(2, int(h // 3.4) - 1)
            for fi in range(1, n_fl + 1):
                fz = fi * 3.4
                make_uv_box(f"MFE_P_{idx}_{fi}", (fex, cy - d * 0.22, fz), (1.2, 3.8, 0.14), mat_metal, col_bld, ink=0.03)
                make_uv_box(f"MFE_R_{idx}_{fi}", (fex + (ave_dir if ave_dir != 0 else -1) * 0.55, cy - d * 0.22, fz + 0.55), (0.10, 3.8, 0.95), mat_metal, col_bld)
                if fi < n_fl:
                    make_uv_box(f"MFE_S_{idx}_{fi}", (fex, cy - d * 0.22, fz + 1.7), (0.45, 3.2, 0.12), mat_metal, col_bld, rot_deg=(44 if fi % 2 else -44, 0, 0))
        idx += 1

    # Main Ave blocks (clean billboard clearance; (-21.5,-28) & (36,-28) reserved for Parts 2 & 3!)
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

    # Dense Outer Island Districts (kept strictly inside Coastal Ring Road X=±154, Y=-94..+146!)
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

    slog(f"[PASS MID-RISES V3] Built {idx} richly saturated UV-mapped wall-to-wall buildings.")

# ==============================================================================
# 6. OVERPASS, BILLBOARDS, TREES, CENTRAL PARK, ROUTE-12 BUS, TRAFFIC & GLB PROPS
# ==============================================================================
def build_landmarks_park_bus_traffic(col_str, col_trees, col_park, col_veh, col_props, col_proto, bb_mats, tree_mats, in_dir, work_dir):
    mat_red   = make_toon_mat("ATP_OverpassRed", (0.84, 0.20, 0.18), rough=0.58)
    mat_gold  = make_toon_mat("ATP_BillFrameGold", (0.94, 0.70, 0.14), rough=0.52)
    mat_slate = make_toon_mat("ATP_SteelSlate", (0.20, 0.24, 0.30), rough=0.55)
    mat_trunk = make_toon_mat("ATP_TreeTrunk", (0.42, 0.26, 0.14), rough=0.84)

    # Red Arch Pedestrian Overpass (Y=+50)
    by = 50.0
    make_uv_box("Overpass_Deck", (0, by, 5.4), (20.4, 3.4, 0.46), mat_slate, col_str, ink=0.05)
    for dy in (-1.65, 1.65):
        make_uv_box(f"Overpass_Rail_{int(dy*10)}", (0, by + dy, 6.15), (20.4, 0.18, 1.1), mat_red, col_str, ink=0.04)
        for k in range(10):
            t0, t1 = -1.0 + 2.0 * (k / 10.0), -1.0 + 2.0 * ((k + 1) / 10.0)
            x0, x1 = t0 * 9.2, t1 * 9.2
            z0, z1 = 5.6 + 4.6 * (1.0 - t0 * t0), 5.6 + 4.6 * (1.0 - t1 * t1)
            dx, dz = x1 - x0, z1 - z0
            make_uv_box(f"Overpass_Arch_{int(dy*10)}_{k}", (0.5 * (x0 + x1), by + dy, 0.5 * (z0 + z1)),
                        (math.hypot(dx, dz) + 0.15, 0.30, 0.34), mat_red, col_str,
                        rot_deg=(0, -math.degrees(math.atan2(dz, dx)), 0), ink=0.04)
    for sx in (-9.8, 9.8):
        make_uv_box(f"Overpass_Pier_{int(sx)}", (sx, by, 2.7), (1.0, 3.2, 5.4), mat_slate, col_str, ink=0.05)

    # Corner Vector Billboards
    for bname, loc, bw, bh, rot, bkey in [
        ("BB_1", (-12.2, 19.0, 10.2), 10.5, 6.4, (0, 0,  90), "burger"),
        ("BB_2", ( 12.2, 19.0, 10.8), 10.5, 6.4, (0, 0, -90), "space"),
        ("BB_3", (-12.2, 46.0, 11.4), 11.0, 6.6, (0, 0,  90), "chart"),
        ("BB_4", ( 12.2, 46.0, 10.4), 10.5, 6.4, (0, 0, -90), "cat"),
        ("BB_5", (-12.2,  6.0,  9.4),  9.8, 6.0, (0, 0,  90), "cat"),
        ("BB_6", ( 12.2,  6.0,  9.6),  9.8, 6.0, (0, 0, -90), "burger"),
    ]:
        make_uv_box(f"{bname}_Frm", loc, (bw + 0.85, 0.60, bh + 0.85), mat_gold, col_str, rot_deg=rot, ink=0.07)
        yaw = math.radians(rot[2])
        make_uv_quad_panel(f"{bname}_Art", (loc[0] + math.sin(yaw) * 0.34, loc[1] - math.cos(yaw) * 0.34, loc[2]), bw, bh, bb_mats[bkey], col_str, rot_deg=rot)

    # Shared-Mesh Faceted Trees (rich green, sakura pink, warm autumn orange!)
    tree_protos = []
    for ci, cname in enumerate(("Green", "Pink", "Orange")):
        t_parts = [
            make_uv_cyl(f"_tp_tr_{ci}", (0, 0, 1.35), 0.22, 2.7, mat_trunk, col_proto, segs=7, r2=0.15),
            make_ico(f"_tp_c1_{ci}", (0, 0, 3.25), (1.42, 1.42, 1.26), tree_mats[ci], col_proto, subdiv=1),
            make_ico(f"_tp_c2_{ci}", (0.48, 0.24, 3.78), (0.92, 0.92, 0.84), tree_mats[ci], col_proto, subdiv=1),
        ]
        bpy.ops.object.select_all(action='DESELECT')
        for o in t_parts: o.select_set(True)
        bpy.context.view_layer.objects.active = t_parts[0]
        bpy.ops.object.join()
        tp = bpy.context.view_layer.objects.active; tp.name = f"Proto_ATPTree_{cname}"
        tp_ink = add_ink_hull_from_mesh(tp, 0.055, col_proto)
        tree_protos.append((tp.data, tp_ink.data))

    t_cnt = 0
    def put_tree(x, y, z, ci, sc=1.0, yaw=0.0, col=col_trees):
        nonlocal t_cnt
        md, idata = tree_protos[ci % 3]
        o = bpy.data.objects.new(f"Tree_{t_cnt}", md)
        oi = bpy.data.objects.new(f"Tree_{t_cnt}_Ink", idata)
        for obj in (o, oi):
            obj.location = (x, y, z); obj.rotation_euler = (0, 0, math.radians(yaw)); obj.scale = (sc, sc, sc)
            col.objects.link(obj)
        oi.visible_shadow = False
        t_cnt += 1

    for ti, ty in enumerate([-90, -78, -66, -36, -24, 1, 13, 21, 43, 57, 67, 75, 100, 114, 128]):
        c_idx = 1 if (ti % 4 == 1) else 0
        put_tree(-8.9, ty, 0.18, c_idx, sc=0.92, yaw=ti * 47)
        if abs(ty - 6) > 4:
            put_tree(8.9, ty, 0.18, c_idx, sc=0.92, yaw=ti * 63)

    # Organic Central Park (rich emerald turf, sandstone paths, vibrant lake, fountain & 34 trees!)
    mat_grass = make_toon_mat("ATP_CParkGrass", (0.28, 0.66, 0.24), rough=0.86)
    mat_path  = make_toon_mat("ATP_CParkPath",  (0.88, 0.80, 0.64), rough=0.84)
    mat_lake  = make_toon_mat("ATP_CParkLake",  (0.16, 0.58, 0.84), rough=0.35, spec=0.18)
    mat_stone = make_toon_mat("ATP_CParkStone", (0.86, 0.86, 0.88), rough=0.72)
    flag_mats = [make_toon_mat("ATP_FR", (0.88, 0.22, 0.20)), make_toon_mat("ATP_FY", (0.94, 0.74, 0.16)), make_toon_mat("ATP_FB", (0.20, 0.52, 0.86))]

    make_uv_box("CPark_Lawn", (114, 4, 0.14), (84.0, 88.0, 0.28), mat_grass, col_park, ink=0.06)
    for li, (lx, ly, lr, sx, sy) in enumerate([(120, -4, 18.0, 1.15, 0.95), (132, 6, 12.5, 1.0, 1.15)]):
        make_uv_cyl(f"CPark_PathR_{li}", (lx, ly, 0.29), lr + 6.5, 0.06, mat_path, col_park, segs=28, sx_scale=sx, sy_scale=sy)
        make_uv_cyl(f"CPark_Shore_{li}", (lx, ly, 0.31), lr + 2.4, 0.06, mat_grass, col_park, segs=28, sx_scale=sx, sy_scale=sy)
        make_uv_cyl(f"CPark_Lake_{li}",  (lx, ly, 0.34), lr,       0.06, mat_lake, col_park, segs=28, sx_scale=sx, sy_scale=sy, ink=0.07)
    make_uv_box("CPark_Path1", (96, 18, 0.30), (46.0, 4.0, 0.06), mat_path, col_park, rot_deg=(0, 0, -32))
    make_uv_box("CPark_Path2", (94, -14, 0.30), (44.0, 4.0, 0.06), mat_path, col_park, rot_deg=(0, 0, 22))
    fx, fy = 86.0, 18.0
    make_uv_cyl("CPark_FestPlaza", (fx, fy, 0.31), 11.2, 0.08, mat_path, col_park, segs=28, ink=0.06)
    make_uv_cyl("CPark_FntBasin",  (fx, fy, 0.72),  3.5, 0.80, mat_stone, col_park, segs=24, ink=0.06)
    make_uv_cyl("CPark_FntWater",  (fx, fy, 0.96),  3.1, 0.36, mat_lake, col_park, segs=24)
    make_uv_cyl("CPark_FntCol",    (fx, fy, 1.85),  0.62, 2.0, mat_stone, col_park, segs=14, ink=0.05)
    make_uv_cyl("CPark_FntBowl",   (fx, fy, 2.85),  1.55, 0.38, mat_stone, col_park, segs=20, ink=0.05)
    for pi in range(6):
        ang = math.radians(pi * 60.0)
        ux, uy = fx + 9.8 * math.cos(ang), fy + 9.8 * math.sin(ang)
        make_uv_cyl(f"CPark_Pole_{pi}", (ux, uy, 2.3), 0.09, 4.2, mat_stone, col_park, segs=8, ink=0.03)
        make_uv_box(f"CPark_Flag_{pi}", (ux, uy, 4.1), (1.3, 0.10, 0.60), flag_mats[pi % 3], col_park, rot_deg=(0, 0, pi * 60), ink=0.03)

    rng = random.Random(303)
    for ti, (tx, ty, ci) in enumerate([
        (76, 38, 0), (82, 42, 0), (90, 39, 2), (98, 41, 0), (108, 38, 0), (118, 40, 1), (130, 39, 0), (144, 36, 2), (149, 28, 0),
        (76, 26, 2), (76,  4, 0), (77, -8, 2), (76, -22, 0), (78, -33, 0), (88, -34, 2), (98, -35, 0), (108, -34, 0), (118, -35, 2),
        (132, -33, 0), (146, -28, 0), (150, -14, 1), (150, 2, 0), (148, 16, 2), (100, 26, 0), (106, 22, 2), (96, 3, 0),
        (98, -4, 0), (94, -22, 2), (112, 26, 0), (124, 26, 1), (136, 26, 0), (142, -16, 2), (104, 8, 0), (84, -26, 0),
    ]):
        put_tree(tx, ty, 0.28, ci, sc=rng.uniform(0.95, 1.38), yaw=rng.uniform(0, 360), col=col_park)

    # Walk-In Blue & Cream Route 12 City Bus (clean wheels, rich blue/cream!)
    bx, by, bz = 4.4, 5.5, 0.07
    mat_b_bl = make_toon_mat("ATP_BusBlue", (0.16, 0.44, 0.78), rough=0.62)
    mat_b_cr = make_toon_mat("ATP_BusCream", (0.92, 0.89, 0.82), rough=0.72)
    mat_b_gl = make_toon_mat("ATP_BusGlass", (0.48, 0.74, 0.90), rough=0.16, alpha=0.40)
    mat_b_st = make_toon_mat("ATP_BusSeatOrange", (0.88, 0.40, 0.14), rough=0.78)
    mat_b_pl = make_toon_mat("ATP_BusPoleYellow", (0.94, 0.74, 0.14), rough=0.48)
    mat_tire = make_toon_mat("ATP_TireBlack", (0.12, 0.12, 0.16), rough=0.86)
    mat_hub  = make_toon_mat("ATP_HubWhite", (0.84, 0.86, 0.88), rough=0.45)
    mat_hl   = make_toon_mat("ATP_BusHL", (1.0, 0.92, 0.68), emit_rgb=(1.0, 0.90, 0.60), emit_str=0.8)
    mat_sgn  = make_toon_mat("ATP_BusSign", (0.96, 0.72, 0.14), emit_rgb=(0.98, 0.74, 0.16), emit_str=0.9)

    make_uv_box("Bus12_Lower", (bx, by, bz + 1.06), (2.44, 10.4, 1.00), mat_b_bl, col_veh, ink=0.045)
    make_uv_box("Bus12_BumF",  (bx, by + 5.25, bz + 0.64), (2.52, 0.24, 0.28), mat_b_cr, col_veh, ink=0.03)
    make_uv_box("Bus12_BumB",  (bx, by - 5.25, bz + 0.64), (2.52, 0.24, 0.28), mat_b_cr, col_veh, ink=0.03)
    make_uv_box("Bus12_Upper", (bx, by, bz + 2.90), (2.48, 10.4, 0.46), mat_b_cr, col_veh, ink=0.045)
    make_uv_box("Bus12_Glass", (bx, by, bz + 2.12), (2.38, 10.1, 1.12), mat_b_gl, col_veh)
    make_uv_box("Bus12_R12",   (bx, by + 5.22, bz + 2.88), (1.30, 0.08, 0.28), mat_sgn, col_veh, ink=0.02)
    for sx in (-1.16, 1.16):
        for sy in (-5.0, -1.7, 1.7, 5.0):
            make_uv_box(f"Bus12_Pil_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 2.12), (0.16, 0.24, 1.15), mat_b_cr, col_veh)
    make_uv_box("Bus12_Hatch", (bx, by + 1.0, bz + 3.20), (1.15, 1.15, 0.16), mat_b_bl, col_veh, ink=0.04)
    for ri, ry in enumerate((-3.8, -2.4, -1.0, 0.4, 1.8, 3.2)):
        for sx in (-0.80, 0.80):
            make_uv_box(f"Bus12_Seat_{ri}_{int(sx*10)}", (bx + sx, by + ry, bz + 1.32), (0.60, 0.62, 0.70), mat_b_st, col_veh)
        make_uv_cyl(f"Bus12_Pole_{ri}", (bx - 0.34, by + ry, bz + 2.02), 0.032, 1.85, mat_b_pl, col_veh, segs=6)
    for sx in (-1.18, 1.18):
        for sy in (-3.1, 3.1):
            make_uv_cyl(f"Bus12_W_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 0.44), 0.44, 0.30, mat_tire, col_veh, segs=16, rot_deg=(0, 90, 0), ink=0.035)
            make_uv_cyl(f"Bus12_H_{int(sx*10)}_{int(sy*10)}", (bx + sx + (0.04 if sx > 0 else -0.04), by + sy, bz + 0.44), 0.22, 0.28, mat_hub, col_veh, segs=12, rot_deg=(0, 90, 0))
    for sx in (-0.82, 0.82):
        make_uv_box(f"Bus12_HL_{int(sx*10)}", (bx + sx, by + 5.24, bz + 0.90), (0.40, 0.08, 0.22), mat_hl, col_veh)

    # Shared Low-Poly Outlined Cars in Neat 2+2 Lanes + On South Connector Bridge!
    mat_c_gl = make_toon_mat("ATP_CarGlass", (0.44, 0.70, 0.88), rough=0.22)
    mat_tsgn = make_toon_mat("ATP_TaxiSign", (0.96, 0.96, 0.98), emit_rgb=(1.0, 0.94, 0.70), emit_str=0.5)
    c_protos = {}
    for k, (rgb, is_t) in {
        "taxi": ((0.94, 0.72, 0.10), True), "red": ((0.84, 0.20, 0.20), False),
        "blue": ((0.20, 0.44, 0.82), False), "green": ((0.20, 0.66, 0.34), False),
        "purple": ((0.50, 0.26, 0.74), False), "orange": ((0.92, 0.44, 0.14), False),
    }.items():
        mb = make_toon_mat(f"ATP_Car_{k}", rgb, rough=0.60, spec=0.14)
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
        c_protos[k] = (cp.data, add_ink_hull_from_mesh(cp, 0.04, col_proto).data)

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
# 7. FAST FREE-CPU QA RENDERER + FULL ISLAND CITY .GLB EXPORT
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
    sc.view_settings.exposure = -0.15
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

def render_v3_qas(out_dir, hero_blend, sky_dome, sky_mats):
    sc = configure_fast_qa(1024, 576, samples=3)
    cam = bpy.data.objects.new("ATP_QACam", bpy.data.cameras.new("ATP_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    col_h = get_col("QA_HeroScale")
    hero_objs = append_hero_at(hero_blend, (8.5, 5.2, 0.18), -110.0, col_h)

    # 1) Golden Ring Halo Tower Vista with Your Cel-Shaded Comic Sky Bowl + Rich Blue Ocean + Green Hills!
    aim_cam(cam, (0.0, 74.0, 130.0), (0.0, 155.0, 118.0), lens=22.0)
    sc.render.filepath = os.path.join(out_dir, "atp_p1_v3_golden_ring_vista_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_v3_golden_ring_vista_qa.png")

    # 2) Top-Down Main Avenue + Rich Saturated Rooftops + Clear Billboards + Central Park!
    aim_cam(cam, (10.0, -56.0, 76.0), (10.0, 34.0, 6.0), lens=24.0)
    sc.render.filepath = os.path.join(out_dir, "atp_p1_v3_avenue_topdown_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_v3_avenue_topdown_qa.png")

    # 3) 2x2 Sheet: Street Level (Rich Colors & Sky Bowl) | Island Aerial Overview (Ocean+Bridge+Hills) | Kloppenheim Sky Bowl | Overcast Sky Bowl!
    sc.render.resolution_x, sc.render.resolution_y = 720, 405
    panels = []

    aim_cam(cam, (0.0, -4.0, 4.8), (0.0, 48.0, 8.5), lens=28.0)
    p1 = os.path.join(out_dir, "_v3_street.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); panels.append(p1)

    # Full Island City + South Bridge + East Beach + West Harbor + 360 Ocean & Green Hill Ring!
    aim_cam(cam, (-240.0, -250.0, 210.0), (0.0, 10.0, 10.0), lens=24.0)
    p2 = os.path.join(out_dir, "_v3_island_full.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); panels.append(p2)

    # Switch Sky Bowl to Kloppenheim Golden Sky!
    if len(sky_mats) >= 2:
        sky_dome.active_material = sky_mats[1]
        for poly in sky_dome.data.polygons: poly.material_index = 1
    aim_cam(cam, (-24.0, -42.0, 48.0), (4.0, 114.0, 68.0), lens=24.0)
    p3 = os.path.join(out_dir, "_v3_kloppenheim.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); panels.append(p3)

    # Switch Sky Bowl to Overcast Sky!
    if len(sky_mats) >= 3:
        sky_dome.active_material = sky_mats[2]
        for poly in sky_dome.data.polygons: poly.material_index = 2
    aim_cam(cam, (68.0, -24.0, 26.0), (118.0, 6.0, 6.0), lens=26.0)
    p4 = os.path.join(out_dir, "_v3_overcast.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); panels.append(p4)

    # Restore default Sunny Partly Cloudy Sky Bowl (kloofendal_48d)
    if sky_mats:
        sky_dome.active_material = sky_mats[0]
        for poly in sky_dome.data.polygons: poly.material_index = 0

    stitch_grid_png(panels, cols=2, out_png=os.path.join(out_dir, "atp_p1_v3_island_skybowl_qa.png"))
    slog("[QA RENDERED] atp_p1_v3_island_skybowl_qa.png")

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
    col_clouds  = get_col("ATP_CartoonClouds")
    col_sky     = get_col("ATP_IconicSkyscrapers")
    col_bld     = get_col("ATP_MidRiseBlocks")
    col_str     = get_col("ATP_AvenueLandmarks")
    col_trees   = get_col("ATP_FacetedTrees")
    col_park    = get_col("ATP_CentralPark")
    col_veh     = get_col("ATP_VehiclesAndBus")
    col_props   = get_col("ATP_StreetProps")
    col_proto   = get_col("_ATP_Prototypes")

    # 1) Build 360° Cel-Shaded Comic-Outline Sky Bowl from Your 3 Selected HDRIs!
    sky_dome, sky_mats = build_sky_bowl_dome(col_skybowl, sky_dir, tex_dir, center_xy=(0.0, 27.0), radius=548.0)

    # Rich Saturated Foliage Palette (Zero White-Wash!)
    tree_mats = [
        make_toon_mat("ATP_LeafGreen",  (0.22, 0.62, 0.22), rough=0.88),
        make_toon_mat("ATP_LeafPink",   (0.92, 0.48, 0.66), rough=0.86),
        make_toon_mat("ATP_LeafOrange", (0.90, 0.42, 0.14), rough=0.88),
    ]

    # 2) Build True Island City + Cel Ocean + Green Hill Ring + Skyline + Mid-Rises + Park + Bus + Props!
    build_island_city_foundation(col_base, col_clouds, tex_dir)
    build_iconic_skyscrapers(col_sky, tex_dir)
    build_dense_midrises(col_bld, tex_dir, tree_mats)
    bb_mats = bake_billboard_mats(tex_dir)
    build_landmarks_park_bus_traffic(col_str, col_trees, col_park, col_veh, col_props, col_proto, bb_mats, tree_mats, in_dir, work)

    # 3) Fast Free-CPU QA Sheets!
    render_v3_qas(out_dir, os.path.join(in_dir, "hero_main_v4.blend"), sky_dome, sky_mats)

    # 4) Restore Full GPU-Ready 24-Sample Settings & Archive Master .blend!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass
    out_blend = os.path.join(out_dir, "stryga_atp_city_p1_v3.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED MASTER BLEND] stryga_atp_city_p1_v3.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    # 5) Export Complete Island City + Cel-Shaded Sky Bowl .GLB!
    bpy.ops.object.select_all(action='DESELECT')
    for c in (col_skybowl, col_base, col_clouds, col_sky, col_bld, col_str, col_trees, col_park, col_veh, col_props):
        for o in c.objects:
            if o.type == 'MESH': o.select_set(True)
    out_glb = os.path.join(out_dir, "stryga_atp_city_p1_v3.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED FULL ISLAND CITY GLB] stryga_atp_city_p1_v3.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_p1_v3_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
