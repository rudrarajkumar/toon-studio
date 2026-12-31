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

def srgb(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def srgb_to_linear_np(arr):
    a = np.clip(arr, 0.0, 1.0).astype(np.float32)
    return np.where(a <= 0.04045, a / 12.92, np.power((a + 0.055) / 1.055, 2.4))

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
    h, w, _ = srgb_arr.shape
    lin = np.empty_like(srgb_arr, dtype=np.float32)
    lin[:, :, :3] = srgb_to_linear_np(srgb_arr[:, :, :3])
    lin[:, :, 3]  = np.clip(srgb_arr[:, :, 3], 0.0, 1.0)
    img = bpy.data.images.new("_tmp_p2", width=w, height=h, alpha=True)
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
    nt = m.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (srgb(0.12), srgb(0.13), srgb(0.21), 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "use_backface_culling_shadow"):
        m.use_backface_culling_shadow = True
    return m

def make_toon_mat(name, rgb, rough=0.84, spec=0.08, metal=0.0, coat=0.0, alpha=1.0, emit_rgb=None, emit_str=0.0):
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

def make_tex_mat(name, png_path, rough=0.82, spec=0.08, emit_str=0.0, repeat=True):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(png_path, check_existing=False)
    im.pack()
    tex.image = im
    tex.extension = 'REPEAT' if repeat else 'EXTEND'
    bsdf.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if emit_str > 0.0 and "Emission Color" in bsdf.inputs:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_str
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

def add_ink_hull(base_obj, thick, col, weld_dist=0.002):
    me = base_obj.data.copy(); me.name = f"{base_obj.name}_InkM"
    bm = bmesh.new(); bm.from_mesh(me)
    if weld_dist > 0.0:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
    bm.normal_update()
    for v in bm.verts: v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.clear(); me.materials.append(make_ink_mat())
    o = bpy.data.objects.new(f"{base_obj.name}_Ink", me)
    o.location = base_obj.location.copy(); o.rotation_euler = base_obj.rotation_euler.copy()
    o.scale = base_obj.scale.copy(); o.visible_shadow = False
    col.objects.link(o)
    return o

def make_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0,
             tile_w=2.5, tile_h=2.5, top_mat=None, bevel=0.0):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts: v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=2, affect='EDGES')
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        n = f.normal
        if abs(n.z) > 0.7:
            f.material_index = 1 if top_mat is not None else 0
            for lp in f.loops:
                lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / tile_w, (lp.vert.co.y + sy * 0.5) / tile_w)
        elif abs(n.x) > 0.7:
            f.material_index = 0
            for lp in f.loops:
                lp[uv].uv = ((lp.vert.co.y + sy * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
        else:
            f.material_index = 0
            for lp in f.loops:
                lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
    bm.to_mesh(me); bm.free()
    if bevel > 0.0: set_smooth(me)
    me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0:
        if bevel > 0.0:
            add_ink_hull(o, ink, col)
        else:
            me_i = bpy.data.meshes.new(f"{name}_InkM"); bmi = bmesh.new(); bmesh.ops.create_cube(bmi, size=1.0)
            for v in bmi.verts: v.co = Vector((v.co.x * (sx + 2 * ink), v.co.y * (sy + 2 * ink), v.co.z * (sz + 2 * ink)))
            bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces); bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
            bmi.to_mesh(me_i); bmi.free(); me_i.materials.append(make_ink_mat())
            oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = o.location.copy()
            oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False; col.objects.link(oi)
    return o

def make_cyl(name, center, r1, h, mat, col, segs=18, rot_deg=(0, 0, 0), r2=None, ink=0.0, smooth=True):
    r2 = r1 if r2 is None else r2
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        for lp in f.loops:
            lp[uv].uv = (lp.vert.co.x / max(2 * r1, 1e-4) + 0.5, lp.vert.co.y / max(2 * r1, 1e-4) + 0.5)
    bm.to_mesh(me); bm.free()
    if smooth: set_smooth(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0: add_ink_hull(o, ink, col)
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

def add_wall_with_openings(name, p0, p1, z_bot, wall_h, thick, mat, col, openings=(), tile_w=2.4, tile_h=2.4):
    d = Vector((p1[0] - p0[0], p1[1] - p0[1], 0.0))
    L = d.length
    ang = math.degrees(math.atan2(d.y, d.x))
    ex = d.normalized()

    def seg(si, u0, u1, zb, zt):
        if (u1 - u0) < 0.03 or (zt - zb) < 0.03: return
        c = Vector((p0[0], p0[1], 0.0)) + ex * (0.5 * (u0 + u1)) + Vector((0, 0, z_bot + 0.5 * (zb + zt)))
        make_box(f"{name}_{si}", c, (u1 - u0, thick, zt - zb), mat, col, rot_deg=(0, 0, ang), tile_w=tile_w, tile_h=tile_h)

    ops = sorted(openings, key=lambda o: o[0])
    cur, idx = 0.0, 0
    for u0, u1, oz0, oz1 in ops:
        seg(idx, cur, u0, 0.0, wall_h); idx += 1
        if oz0 > 0.02: seg(idx, u0, u1, 0.0, oz0); idx += 1
        if oz1 < wall_h - 0.02: seg(idx, u0, u1, oz1, wall_h); idx += 1
        cur = u1
    seg(idx, cur, L, 0.0, wall_h)

# ==============================================================================
# 1. EXACT 2D CARTOON INTERIOR & EXTERIOR TEXTURES (POSTERS, RUGS, BRICK, WOOD!)
# ==============================================================================
def bake_part2_textures(tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    mats = {}
    ink = np.array([0.13, 0.13, 0.22], dtype=np.float32)

    # A) Warm Storybook Terracotta Brick & Mortar (Building Exterior & Back Alley!)
    W, H = 512, 512
    br = np.ones((H, W, 4), dtype=np.float32)
    br[:, :, :3] = [0.89, 0.84, 0.76]  # warm cream mortar
    rng = np.random.default_rng(2026)
    rows, cols = 16, 8
    rh, cw = H // rows, W // cols
    for r in range(rows):
        off = (cw // 2) if (r % 2 == 1) else 0
        for c in range(-1, cols + 1):
            x0, x1 = max(0, c * cw + off + 3), min(W, (c + 1) * cw + off - 3)
            y0, y1 = r * rh + 3, (r + 1) * rh - 3
            if x1 > x0 and y1 > y0:
                tone = rng.uniform(-0.045, 0.045)
                br[y0:y1, x0:x1, :3] = np.clip(np.array([0.85 + tone, 0.50 + tone * 0.8, 0.37 + tone * 0.6]), 0.0, 1.0)
    p_br = os.path.join(tex_dir, "p2_terracotta_brick.png"); save_rgba_png(br, p_br)
    mats["brick_warm"] = make_tex_mat("P2_TerracottaBrick", p_br, rough=0.86, spec=0.06, repeat=True)

    # B) Slightly Deeper Urban Brick for Back Alley Wall!
    br2 = br.copy()
    br2[:, :, :3] = np.clip(br2[:, :, :3] * np.array([0.86, 0.78, 0.76], dtype=np.float32), 0.0, 1.0)
    p_br2 = os.path.join(tex_dir, "p2_alley_brick.png"); save_rgba_png(br2, p_br2)
    mats["brick_alley"] = make_tex_mat("P2_AlleyBrick", p_br2, rough=0.88, spec=0.05, repeat=True)

    # C) Warm Oak Hardwood Plank Floor (Hero Bedroom & Hallway!)
    fl = np.ones((512, 512, 4), dtype=np.float32)
    fl[:, :, :3] = [0.78, 0.59, 0.38]
    for r in range(8):
        y0, y1 = r * 64, (r + 1) * 64
        v = rng.uniform(-0.04, 0.04)
        fl[y0 + 2:y1, :, :3] = np.clip(np.array([0.80 + v, 0.61 + v, 0.40 + v]), 0.0, 1.0)
        fl[y0:y0 + 2, :, :3] = [0.56, 0.40, 0.25]
        # Staggered vertical plank seams
        sx = (r * 192 + 64) % 512
        fl[y0:y1, sx:min(512, sx + 2), :3] = [0.56, 0.40, 0.25]
    p_fl = os.path.join(tex_dir, "p2_oak_planks.png"); save_rgba_png(fl, p_fl)
    mats["oak_floor"] = make_tex_mat("P2_OakPlankFloor", p_fl, rough=0.68, spec=0.12, repeat=True)

    # D) Red & White Striped Entry Awning!
    aw = np.ones((128, 512, 4), dtype=np.float32)
    for x in range(512):
        aw[:, x, :3] = [0.88, 0.28, 0.24] if ((x // 32) % 2 == 0) else [0.97, 0.96, 0.93]
    p_aw = os.path.join(tex_dir, "p2_red_white_awning.png"); save_rgba_png(aw, p_aw)
    mats["awning_red"] = make_tex_mat("P2_AwningRedWhite", p_aw, rough=0.78, spec=0.06, repeat=True)

    aw2 = np.ones((128, 512, 4), dtype=np.float32)
    for x in range(512):
        aw2[:, x, :3] = [0.22, 0.62, 0.60] if ((x // 32) % 2 == 0) else [0.97, 0.96, 0.93]
    p_aw2 = os.path.join(tex_dir, "p2_teal_white_awning.png"); save_rgba_png(aw2, p_aw2)
    mats["awning_teal"] = make_tex_mat("P2_AwningTealWhite", p_aw2, rough=0.78, spec=0.06, repeat=True)

    # E) Round Red/Orange/Cream Bullseye Bedroom Rug (exact A-ta-place Hero bedroom rug!)
    rg = np.ones((512, 512, 4), dtype=np.float32)
    yy, xx = np.mgrid[0:512, 0:512]
    rr = np.sqrt((xx - 256.0) ** 2 + (yy - 256.0) ** 2) / 256.0
    rg[:, :, :3] = [0.86, 0.30, 0.24]
    rg[rr < 0.78, :3] = [0.96, 0.88, 0.74]
    rg[rr < 0.56, :3] = [0.92, 0.54, 0.22]
    rg[rr < 0.34, :3] = [0.97, 0.92, 0.80]
    rg[rr < 0.16, :3] = [0.86, 0.30, 0.24]
    # Crisp thin dark ring outlines
    for rad_c in (0.97, 0.78, 0.56, 0.34, 0.16):
        rg[np.abs(rr - rad_c) < 0.012, :3] = ink
    p_rg = os.path.join(tex_dir, "p2_bullseye_rug.png"); save_rgba_png(rg, p_rg)
    mats["rug_bullseye"] = make_tex_mat("P2_RugBullseye", p_rg, rough=0.92, spec=0.03, repeat=False)

    # F) Geometric Red/Orange/Gold Hallway Runner Rug!
    rn = np.ones((512, 256, 4), dtype=np.float32)
    rn[:, :, :3] = [0.86, 0.34, 0.26]
    rn[:, 24:232, :3] = [0.95, 0.76, 0.32]
    rn[:, 38:218, :3] = [0.88, 0.42, 0.26]
    ry, rx = np.mgrid[0:512, 0:256]
    diam = (np.abs(((ry % 96) - 48)) + np.abs(rx - 128)) < 36
    rn[diam, :3] = [0.97, 0.90, 0.74]
    diam_in = (np.abs(((ry % 96) - 48)) + np.abs(rx - 128)) < 18
    rn[diam_in, :3] = [0.24, 0.58, 0.62]
    p_rn = os.path.join(tex_dir, "p2_hall_runner.png"); save_rgba_png(rn, p_rn)
    mats["rug_runner"] = make_tex_mat("P2_HallRunner", p_rn, rough=0.92, spec=0.03, repeat=False)

    # G) Blue-Striped Bed Comforter Texture!
    bd = np.ones((256, 256, 4), dtype=np.float32)
    for y in range(256):
        bd[y, :, :3] = [0.30, 0.56, 0.84] if ((y // 24) % 2 == 0) else [0.54, 0.76, 0.92]
    bd[190:, :, :3] = [0.96, 0.95, 0.92]  # folded crisp white top sheet!
    bd[188:192, :, :3] = ink
    p_bd = os.path.join(tex_dir, "p2_bed_stripes.png"); save_rgba_png(bd, p_bd)
    mats["bed_sheet"] = make_tex_mat("P2_BedStripes", p_bd, rough=0.88, spec=0.04, repeat=False)

    # H) Framed Poster 1: Space / Saturn & Rocket (Hero's Bedroom!)
    def make_poster(fname, mname, fn_draw):
        ar = np.ones((384, 288, 4), dtype=np.float32)
        py, px = np.mgrid[0:384, 0:288]
        fn_draw(ar, px, py)
        # Cream inner mat + crisp ink border
        ar[:10, :, :3] = ink; ar[-10:, :, :3] = ink; ar[:, :10, :3] = ink; ar[:, -10:, :3] = ink
        pp = os.path.join(tex_dir, fname); save_rgba_png(ar, pp)
        mats[mname] = make_tex_mat(f"P2_Art_{mname}", pp, rough=0.72, spec=0.06, repeat=False)

    def draw_space(a, x, y):
        a[:, :, :3] = [0.16, 0.20, 0.42]
        for sx, sy, sr in [(52, 310, 7), (235, 325, 8), (64, 90, 5), (220, 120, 6), (145, 340, 5)]:
            a[((x - sx) ** 2 + (y - sy) ** 2) < sr * sr, :3] = [0.99, 0.92, 0.56]
        # Planet
        d = np.sqrt((x - 144.0) ** 2 + (y - 210.0) ** 2)
        a[d < 64, :3] = [0.90, 0.44, 0.30]
        a[(d >= 64) & (d <= 69), :3] = ink
        # Ring
        dx, dy = x - 144.0, y - 210.0
        rx = dx * math.cos(0.35) + dy * math.sin(0.35)
        ry = -dx * math.sin(0.35) + dy * math.cos(0.35)
        rd = np.sqrt((rx / 108.0) ** 2 + (ry / 22.0) ** 2)
        a[(rd > 0.72) & (rd < 1.04) & (y < 222), :3] = [0.96, 0.80, 0.30]
        # Mini Cartoon Rocket below planet
        a[(np.abs(x - 144) < 16) & (y > 60) & (y < 120), :3] = [0.95, 0.95, 0.97]
        a[(np.abs(x - 144) < (140 - y) * 0.65) & (y >= 115) & (y < 142), :3] = [0.88, 0.28, 0.26]
        a[((x - 144) ** 2 + (y - 96) ** 2) < 64, :3] = [0.36, 0.72, 0.92]
        a[(np.abs(x - 144) < 12) & (y > 32) & (y <= 60), :3] = [0.98, 0.66, 0.18]
    make_poster("p2_poster_space.png", "poster_space", draw_space)

    def draw_dragon(a, x, y):
        a[:, :, :3] = [0.95, 0.82, 0.34]
        # Action burst circle
        d = np.sqrt((x - 144.0) ** 2 + (y - 195.0) ** 2)
        a[d < 105, :3] = [0.98, 0.92, 0.62]
        # Stylized cute blue dragon silhouette / mascot emblem!
        a[((x - 144) ** 2 + (y - 210) ** 2) < 58 ** 2, :3] = [0.22, 0.56, 0.86]
        a[((x - 144) ** 2 + (y - 130) ** 2) < 42 ** 2, :3] = [0.26, 0.64, 0.90]
        a[((x - 144) ** 2 + (y - 125) ** 2) < 24 ** 2, :3] = [0.95, 0.92, 0.72]
        # Expressive cartoon dragon eyes & crest
        a[((x - 122) ** 2 + (y - 222) ** 2) < 11 ** 2, :3] = [0.99, 0.99, 0.99]
        a[((x - 166) ** 2 + (y - 222) ** 2) < 11 ** 2, :3] = [0.99, 0.99, 0.99]
        a[((x - 124) ** 2 + (y - 222) ** 2) < 5 ** 2, :3] = ink
        a[((x - 164) ** 2 + (y - 222) ** 2) < 5 ** 2, :3] = ink
        # Bold "900" / star badge stripe at bottom
        a[(y > 32) & (y < 68) & (x > 44) & (x < 244), :3] = [0.88, 0.30, 0.24]
    make_poster("p2_poster_dragon.png", "poster_dragon", draw_dragon)

    # I) Family Portrait + Height-Chart Ruler for Hallway!
    def draw_portrait(a, x, y):
        a[:, :, :3] = [0.82, 0.92, 0.96]
        a[y < 95, :3] = [0.46, 0.76, 0.42]
        # Two cute toon silhouettes (Mom & Hero!)
        for cx_p, cy_p, r_h, shirt in [(108, 228, 34, (0.88, 0.44, 0.38)), (182, 198, 28, (0.28, 0.56, 0.36))]:
            a[(np.abs(x - cx_p) < r_h * 0.85) & (y > 60) & (y < cy_p - r_h * 0.7), :3] = shirt
            d = np.sqrt((x - cx_p) ** 2 + (y - cy_p) ** 2)
            a[d < r_h, :3] = [0.98, 0.97, 0.95]
            a[(d >= r_h) & (d <= r_h + 4), :3] = ink
            a[((x - (cx_p - 9)) ** 2 + (y - (cy_p + 2)) ** 2) < 16, :3] = ink
            a[((x - (cx_p + 9)) ** 2 + (y - (cy_p + 2)) ** 2) < 16, :3] = ink
    make_poster("p2_family_portrait.png", "family_portrait", draw_portrait)

    # Height-Chart Ruler Texture!
    ht = np.ones((512, 96, 4), dtype=np.float32)
    ht[:, :, :3] = [0.96, 0.88, 0.62]
    ht[:, :6, :3] = ink; ht[:, -6:, :3] = ink
    for y in range(16, 496, 16):
        tick_w = 44 if (y % 64 == 0) else 24
        ht[y:y + 4, 6:6 + tick_w, :3] = ink
    # Cute red & blue pencil growth marks!
    for my, mc in [(180, (0.88, 0.28, 0.24)), (250, (0.24, 0.56, 0.86)), (335, (0.88, 0.28, 0.24)), (410, (0.24, 0.68, 0.36))]:
        ht[my:my + 5, 10:86, :3] = mc
    p_ht = os.path.join(tex_dir, "p2_height_chart.png"); save_rgba_png(ht, p_ht)
    mats["height_chart"] = make_tex_mat("P2_HeightChart", p_ht, rough=0.78, spec=0.05, repeat=False)

    # J) Polaroid Photo String Card Texture
    pol = np.ones((128, 128, 4), dtype=np.float32)
    pol[:, :, :3] = [0.98, 0.97, 0.95]
    pol[32:114, 14:114, :3] = [0.56, 0.82, 0.94]
    pol[32:64, 14:114, :3] = [0.42, 0.74, 0.44]
    pol[:4, :, :3] = ink; pol[-4:, :, :3] = ink; pol[:, :4, :3] = ink; pol[:, -4:, :3] = ink
    p_pol = os.path.join(tex_dir, "p2_polaroid.png"); save_rgba_png(pol, p_pol)
    mats["polaroid"] = make_tex_mat("P2_Polaroid", p_pol, rough=0.75, spec=0.05, repeat=False)

    slog("[PASS TEXTURES P2] Baked terracotta/alley bricks, oak planks, bullseye & runner rugs, posters, portrait & height chart.")
    return mats

# ==============================================================================
# 2. BUILD HERO'S 4-STORY TERRACOTTA APARTMENT, WALK-IN INTERIORS & BRICK ALLEY
# ==============================================================================
def build_hero_apartment_and_alley(in_dir, work_dir, tex_mats):
    slog("=== Building Hero's Exact 4-Story Terracotta Apartment, Floor-2 Interiors & Brick Back Alley ===")

    # Remove Part 1 placeholder pad cleanly!
    for nm in ("Reserved_P2_HeroApt_Pad", "Reserved_P2_HeroApt_Pad_Ink"):
        o = bpy.data.objects.get(nm)
        if o:
            bpy.data.objects.remove(o, do_unlink=True)

    root_col   = get_col("ATP_HeroApartment_Complex")
    col_ext_f1 = get_col("HeroApt_F1_StreetAndShops", root_col)
    col_f2     = get_col("HeroApt_F2_WalkInInteriors", root_col)
    col_upper  = get_col("HeroApt_UpperFloors_Roof", root_col)
    col_alley  = get_col("HeroApt_BrickBackAlley", root_col)
    col_proto  = get_col("_ATP_P2_Prototypes")

    # Palette (exact A-ta-place warm storybook interior/exterior tones!)
    m_brick    = tex_mats["brick_warm"]
    m_al_brick = tex_mats["brick_alley"]
    m_oak      = tex_mats["oak_floor"]
    m_awn_r    = tex_mats["awning_red"]
    m_awn_t    = tex_mats["awning_teal"]
    m_cream    = make_toon_mat("P2_CreamTrim",      (0.95, 0.91, 0.83), rough=0.80)
    m_stone    = make_toon_mat("P2_StoneStep",      (0.84, 0.82, 0.78), rough=0.82)
    m_teal_d   = make_toon_mat("P2_TealEntryDoor",  (0.20, 0.56, 0.60), rough=0.60)
    m_teal_w   = make_toon_mat("P2_TealWainscot",   (0.26, 0.60, 0.64), rough=0.74)
    m_butter   = make_toon_mat("P2_ButterYellow",   (0.97, 0.87, 0.56), rough=0.82)
    m_lavend   = make_toon_mat("P2_LavenderWall",   (0.76, 0.68, 0.88), rough=0.82)
    m_peach_w  = make_toon_mat("P2_KitchenPeach",   (0.96, 0.82, 0.68), rough=0.82)
    m_brass    = make_toon_mat("P2_BrassGold",      (0.94, 0.74, 0.22), rough=0.38, metal=0.45)
    m_glass    = make_toon_mat("P2_ClearGlass",     (0.62, 0.84, 0.96), rough=0.10, alpha=0.34)
    m_curt_o   = make_toon_mat("P2_CurtainOrange",  (0.92, 0.52, 0.24), rough=0.86)
    m_wood_m   = make_toon_mat("P2_WoodMaple",      (0.82, 0.62, 0.36), rough=0.68)
    m_wood_d   = make_toon_mat("P2_WoodWalnut",     (0.46, 0.30, 0.18), rough=0.68)
    m_desk_y   = make_toon_mat("P2_DeskTopYellow",  (0.96, 0.80, 0.34), rough=0.62)
    m_lamp_r   = make_toon_mat("P2_RedLamp",        (0.88, 0.26, 0.22), rough=0.48)
    m_white_p  = make_toon_mat("P2_PillowWhite",    (0.97, 0.97, 0.95), rough=0.86)
    m_steel    = make_toon_mat("P2_BlackSteel",     (0.20, 0.22, 0.28), rough=0.52, metal=0.55)
    m_shutt    = make_toon_mat("P2_ShutterSlate",   (0.26, 0.36, 0.48), rough=0.72)
    m_glow_w   = make_toon_mat("P2_WarmLantern",    (1.00, 0.90, 0.62), emit_rgb=(1.0, 0.88, 0.54), emit_str=2.2)
    m_mirror   = make_toon_mat("P2_OvalMirror",     (0.84, 0.91, 0.96), rough=0.06, metal=0.88)
    m_alley_fl = make_toon_mat("P2_AlleyCobble",    (0.36, 0.39, 0.46), rough=0.84)
    m_puddle   = make_toon_mat("P2_AlleyPuddle",    (0.42, 0.66, 0.84), rough=0.08, coat=0.95)
    m_roof_t   = make_toon_mat("P2_RoofTerracotta", (0.90, 0.60, 0.36), rough=0.84)
    m_green_p  = make_toon_mat("P2_PlantGreen",     (0.30, 0.68, 0.30), rough=0.84)
    m_tom_r    = make_toon_mat("P2_TomatoRed",      (0.88, 0.24, 0.20), rough=0.45)
    m_pot_t    = make_toon_mat("P2_TerraPot",       (0.76, 0.40, 0.26), rough=0.80)
    m_cab_w    = make_toon_mat("P2_KitchenCab",     (0.95, 0.94, 0.90), rough=0.65)
    m_count_q  = make_toon_mat("P2_CounterStone",   (0.84, 0.85, 0.87), rough=0.45)

    # Footprint: X in [-22.5, -12.5] (10.0m deep E-W!), Y in [-39.0, -17.0] (22.0m long N-S!)
    X0, X1 = -22.5, -12.5
    Y0, Y1 = -39.0, -17.0
    CX, CY = 0.5 * (X0 + X1), 0.5 * (Y0 + Y1)
    Z1, H1 = 0.18, 3.50   # Ground floor (Z = 0.18..3.68)
    Z2, H2 = 3.68, 3.30   # Hero's Walk-In Floor 2 Apartment (Z = 3.68..6.98)
    Z3, H3 = 6.98, 3.20   # Floor 3 (Upstairs Neighbor!)
    Z4, H4 = 10.18, 3.20  # Floor 4 + Decorated Roof (Z_roof = 13.38)

    # ==========================================================================
    # A) FLOOR 1: STREET FRONT ENTRANCE (TEAL DOUBLE DOOR + RED/WHITE AWNING + SHOPS!)
    # ==========================================================================
    make_box("HA_F1_Slab", (CX, CY, 0.09), (10.2, 22.2, 0.18), m_stone, col_ext_f1)
    make_box("HA_F1_Body", (CX, CY, Z1 + H1 * 0.5), (10.0, 22.0, H1), m_brick, col_ext_f1, ink=0.065, tile_w=2.4, tile_h=2.4)
    # Horizontal Stone Cornice Belt above Floor 1
    make_box("HA_Cornice_1", (CX, CY, Z2 + 0.04), (10.45, 22.45, 0.28), m_cream, col_ext_f1, ink=0.04)

    # Center Street Entrance (Y = -28.0, X = -12.5 facing Main Ave +X!) — Exact [00:16:34] shot!
    EY = -28.0
    make_box("HA_Entry_Surround", (X1 + 0.06, EY, Z1 + 1.55), (0.28, 2.85, 3.10), m_cream, col_ext_f1, ink=0.03)
    make_box("HA_Entry_Step1",    (X1 + 0.55, EY, Z1 + 0.10), (1.10, 3.10, 0.20), m_stone, col_ext_f1, ink=0.025)
    make_box("HA_Entry_Step2",    (X1 + 0.30, EY, Z1 + 0.26), (0.62, 2.90, 0.16), m_stone, col_ext_f1, ink=0.025)
    # Teal Double Glass-Paned Street Door w/ Brass Ring Handles!
    for dy_d in (-0.54, 0.54):
        tag = "L" if dy_d < 0 else "R"
        make_box(f"HA_DoorLeaf_{tag}", (X1 + 0.14, EY + dy_d, Z1 + 1.50), (0.14, 1.04, 2.48), m_teal_d, col_ext_f1, ink=0.025)
        make_box(f"HA_DoorGlass_{tag}", (X1 + 0.20, EY + dy_d, Z1 + 1.92), (0.06, 0.68, 1.10), m_glass, col_ext_f1)
        make_cyl(f"HA_DoorRing_{tag}",  (X1 + 0.24, EY + dy_d * 0.25, Z1 + 1.28), 0.075, 0.04, m_brass, col_ext_f1, segs=12, rot_deg=(0, 90, 0), ink=0.012)
    # Red & White Striped Awning over Teal Front Door!
    make_box("HA_Entry_Awning", (X1 + 0.95, EY, Z1 + 3.06), (1.95, 3.35, 0.22), m_awn_r, col_ext_f1,
             rot_deg=(0, 18, 0), ink=0.03, tile_w=1.8, tile_h=1.8, top_mat=m_awn_r)
    # Twin Glowing Brass Wall Lanterns flanking Front Door!
    for sgn_l in (-1.0, 1.0):
        ly = EY + sgn_l * 1.62
        make_box(f"HA_LanternBrk_{int(sgn_l+2)}", (X1 + 0.18, ly, Z1 + 2.15), (0.28, 0.12, 0.12), m_steel, col_ext_f1)
        make_box(f"HA_LanternGlw_{int(sgn_l+2)}", (X1 + 0.28, ly, Z1 + 2.02), (0.22, 0.22, 0.34), m_glow_w, col_ext_f1, ink=0.018)
        make_box(f"HA_LanternCap_{int(sgn_l+2)}", (X1 + 0.28, ly, Z1 + 2.24), (0.28, 0.28, 0.10), m_steel, col_ext_f1, ink=0.015)

    # Flanking Neighboring Street-Level Shops (North Café at Y=-21.0, South Corner Shop at Y=-34.8!)
    for sy_s, aw_m, st_tag in [(-21.2, m_awn_t, "NorthCafe"), (-34.8, m_awn_r, "SouthShop")]:
        make_box(f"HA_ShopFrm_{st_tag}",  (X1 + 0.05, sy_s, Z1 + 1.60), (0.22, 6.4, 3.15), m_cream, col_ext_f1, ink=0.025)
        make_box(f"HA_ShopGlass_{st_tag}",(X1 + 0.14, sy_s, Z1 + 1.65), (0.10, 5.4, 2.05), m_glass, col_ext_f1)
        make_box(f"HA_ShopAwn_{st_tag}",  (X1 + 0.92, sy_s, Z1 + 3.02), (1.88, 6.5, 0.22), aw_m, col_ext_f1,
                 rot_deg=(0, 18, 0), ink=0.03, tile_w=2.0, tile_h=2.0, top_mat=aw_m)

    # ==========================================================================
    # B) FLOOR 2 WALK-IN APARTMENT (BEDROOM + HALLWAY + KITCHEN/LIVING NOOK!)
    #    Room layout (X in [-22.5, -12.5], Y in [-39.0, -17.0], Z = 3.68..6.98):
    #      - North Room (Y = -24.8..-17.0, 7.8m x 10.0m): HERO'S LAVENDER BEDROOM
    #        (Front casement window on Main Ave + Rear casement window on Back Alley!)
    #      - Middle Room (Y = -32.2..-24.8, 7.4m x 10.0m): BUTTER-YELLOW & TEAL HALLWAY
    #      - South Room (Y = -39.0..-32.2, 6.8m x 10.0m): COZY FAMILY KITCHEN/LIVING NOOK
    # ==========================================================================
    # Full Warm Oak Plank Floor across Floor 2!
    make_box("HA_F2_Floor", (CX, CY, Z2 - 0.08), (10.0, 22.0, 0.16), m_oak, col_f2, tile_w=2.6, tile_h=2.6)

    # Exterior Walls of Floor 2 with REAL OPENINGS for Front & Back Casement Windows!
    # East Wall (X = -12.5, Y from -39 to -17, L=22.0):
    #   Kitchen window [2.0..5.0], Hallway balcony door/window [9.5..12.2], Hero Front Casement Window [16.5..19.7]!
    add_wall_with_openings("HA_F2_EastW", (X1 - 0.12, Y0), (X1 - 0.12, Y1), Z2, H2, 0.24, m_brick, col_f2,
                           openings=[(2.0, 5.0, 0.90, 2.55), (9.6, 12.0, 0.0, 2.50), (16.5, 19.7, 0.88, 2.58)])
    # West Wall (X = -22.5, Y from -39 to -17, L=22.0) overlooking Brick Back Alley!
    #   Kitchen rear win [2.2..4.8], Hallway rear win [9.8..12.0], HERO BACK BEDROOM WINDOW [16.8..19.4] (jump-out window!)
    add_wall_with_openings("HA_F2_WestW", (X0 + 0.12, Y0), (X0 + 0.12, Y1), Z2, H2, 0.24, m_brick, col_f2,
                           openings=[(2.2, 4.8, 0.95, 2.50), (9.8, 12.0, 0.95, 2.50), (16.8, 19.4, 0.85, 2.55)])
    # North & South Exterior Gable Walls
    make_box("HA_F2_NorthW", (CX, Y1 - 0.12, Z2 + H2 * 0.5), (10.0, 0.24, H2), m_brick, col_f2, tile_w=2.4, tile_h=2.4)
    make_box("HA_F2_SouthW", (CX, Y0 + 0.12, Z2 + H2 * 0.5), (10.0, 0.24, H2), m_brick, col_f2, tile_w=2.4, tile_h=2.4)

    # Interior Room Wall Linings (exact room colors!) + Partition Walls!
    # Partition 1: Bedroom / Hallway wall at Y = -24.8 (open doorway u=[3.6..5.0] -> X=-18.9..-17.5!)
    add_wall_with_openings("HA_Part_BedHall", (X0 + 0.24, -24.8), (X1 - 0.24, -24.8), Z2, H2, 0.18, m_lavend, col_f2,
                           openings=[(3.6, 5.0, 0.0, 2.28)])
    # Partition 2: Hallway / Kitchen wall at Y = -32.2 (wide kitchen arch u=[4.2..6.2] -> X=-18.3..-16.3!)
    add_wall_with_openings("HA_Part_HallKit", (X0 + 0.24, -32.2), (X1 - 0.24, -32.2), Z2, H2, 0.18, m_butter, col_f2,
                           openings=[(4.2, 6.2, 0.0, 2.38)])

    # ---- B1) HERO'S LAVENDER BEDROOM (X=[-22.2..-12.8], Y=[-24.7..-17.3], Z=3.68) ----
    # Lavender interior lining + crisp cream baseboard & crown molding!
    make_box("Bed_WallN_Lav",  (CX, Y1 - 0.26, Z2 + H2 * 0.5), (9.5, 0.06, H2), m_lavend, col_f2)
    add_wall_with_openings("Bed_WallE_Lav", (X1 - 0.26, -24.7), (X1 - 0.26, Y1 - 0.24), Z2, H2, 0.06, m_lavend, col_f2,
                           openings=[(2.2, 5.4, 0.88, 2.58)])
    add_wall_with_openings("Bed_WallW_Lav", (X0 + 0.26, -24.7), (X0 + 0.26, Y1 - 0.24), Z2, H2, 0.06, m_lavend, col_f2,
                           openings=[(2.5, 5.1, 0.85, 2.55)])
    # Cream Crown & Baseboard Molding!
    for mz in (Z2 + 0.08, Z2 + H2 - 0.08):
        make_box(f"Bed_MoldN_{int(mz*10)}", (CX, Y1 - 0.30, mz), (9.4, 0.06, 0.14), m_cream, col_f2)
        make_box(f"Bed_MoldS_{int(mz*10)}", (CX, -24.68, mz),    (9.4, 0.06, 0.14), m_cream, col_f2)

    # Front & Back Double Casement Windows w/ Cream Frames, Orange Curtains & Hanging Polaroid String!
    def add_casement_window(tag, wx, wy_c, w_span, side_in):
        # Cream window frame + center mullion + subtle glass pane
        make_box(f"Win_{tag}_T", (wx, wy_c, Z2 + 2.58), (0.30, w_span + 0.16, 0.10), m_cream, col_f2, ink=0.015)
        make_box(f"Win_{tag}_B", (wx, wy_c, Z2 + 0.88), (0.36, w_span + 0.22, 0.10), m_cream, col_f2, ink=0.015)
        for dy_m in (-w_span * 0.5, 0.0, w_span * 0.5):
            make_box(f"Win_{tag}_M_{int(dy_m*10)}", (wx, wy_c + dy_m, Z2 + 1.73), (0.28, 0.09, 1.72), m_cream, col_f2, ink=0.012)
        make_box(f"Win_{tag}_Gl", (wx, wy_c, Z2 + 1.73), (0.04, w_span, 1.66), m_glass, col_f2)
        # Exterior dark-slate shutters + flower box outside!
        out_x = wx - side_in * 0.18
        for sgn_s in (-1.0, 1.0):
            make_box(f"Win_{tag}_Sh_{int(sgn_s+2)}", (out_x, wy_c + sgn_s * (w_span * 0.5 + 0.36), Z2 + 1.73),
                     (0.08, 0.62, 1.68), m_shutt, col_f2, ink=0.015)
        # Curtain rod + soft orange draped curtains inside!
        in_x = wx + side_in * 0.24
        make_cyl(f"Win_{tag}_Rod", (in_x, wy_c, Z2 + 2.74), 0.025, w_span + 0.90, m_wood_d, col_f2, segs=8, rot_deg=(90, 0, 0))
        for sgn_c in (-1.0, 1.0):
            make_box(f"Win_{tag}_Curt_{int(sgn_c+2)}", (in_x, wy_c + sgn_c * (w_span * 0.5 + 0.18), Z2 + 1.62),
                     (0.14, 0.58, 2.25), m_curt_o, col_f2, ink=0.018, bevel=0.03)

    add_casement_window("BedFront", X1 - 0.12, -20.9, 3.2, side_in=-1.0)
    add_casement_window("BedBack",  X0 + 0.12, -20.9, 2.6, side_in=+1.0)
    # Hanging Polaroid String across Hero's Front Casement Window!
    make_cyl("Bed_PolaroidString", (X1 - 0.42, -20.9, Z2 + 2.38), 0.008, 3.1, m_steel, col_f2, segs=6, rot_deg=(90, 0, 0))
    for pi, py_o in enumerate((-1.0, -0.5, 0.0, 0.5, 1.0)):
        make_uv_panel(f"Bed_Polaroid_{pi}", (X1 - 0.43, -20.9 + py_o, Z2 + 2.22 - abs(py_o) * 0.05),
                      0.22, 0.26, tex_mats["polaroid"], col_f2, rot_deg=(0, (pi - 2) * 5, -90))

    # Round Red/Orange/Cream Bullseye Rug (center of bedroom floor!)
    make_cyl("Bed_BullseyeRug", (-17.5, -20.9, Z2 + 0.015), 1.85, 0.03, tex_mats["rug_bullseye"], col_f2, segs=32, ink=0.012)

    # Blue-Striped Bed w/ Wooden Headboard & White Pillows (against North Wall, X = -19.8, Y = -18.6!)
    bx_bed, by_bed = -20.2, -18.8
    make_box("Bed_Frame",    (bx_bed, by_bed, Z2 + 0.24), (1.75, 2.35, 0.34), m_wood_m, col_f2, ink=0.02, bevel=0.03)
    make_box("Bed_Headbrd",  (bx_bed, by_bed + 1.18, Z2 + 0.78), (1.82, 0.14, 1.10), m_wood_m, col_f2, ink=0.02, bevel=0.02)
    make_box("Bed_Mattress", (bx_bed, by_bed - 0.02, Z2 + 0.52), (1.65, 2.22, 0.30), tex_mats["bed_sheet"], col_f2, ink=0.02, bevel=0.05, tile_w=2.2, tile_h=2.2, top_mat=tex_mats["bed_sheet"])
    for px_p in (-0.42, 0.42):
        make_box(f"Bed_Pillow_{int(px_p*10)}", (bx_bed + px_p, by_bed + 0.80, Z2 + 0.76), (0.68, 0.42, 0.18), m_white_p, col_f2, rot_deg=(12, 0, 0), ink=0.016, bevel=0.05)
    # Nightstand + Alarm Clock beside bed
    make_box("Bed_Nightstand", (-18.7, -17.85, Z2 + 0.32), (0.60, 0.55, 0.62), m_wood_m, col_f2, ink=0.018, bevel=0.02)
    make_cyl("Bed_AlarmClock", (-18.7, -17.85, Z2 + 0.74), 0.10, 0.09, m_lamp_r, col_f2, segs=12, rot_deg=(90, 0, 0), ink=0.012)

    # Yellow-Top Study Desk + Teal Chair + Red Articulated Desk Lamp + Pencil Cup (North-East wall, X = -15.4, Y = -17.85!)
    dx_d, dy_d = -15.6, -17.95
    make_box("Bed_DeskTop", (dx_d, dy_d, Z2 + 0.75), (1.85, 0.82, 0.07), m_desk_y, col_f2, ink=0.018, bevel=0.015)
    for lx in (-0.82, 0.82):
        make_box(f"Bed_DeskLeg_{int(lx*10)}", (dx_d + lx, dy_d, Z2 + 0.37), (0.08, 0.74, 0.74), m_wood_m, col_f2, ink=0.015)
    make_box("Bed_DeskDrawer", (dx_d + 0.52, dy_d, Z2 + 0.42), (0.58, 0.72, 0.58), m_wood_m, col_f2, ink=0.015)
    # Teal Study Chair
    make_box("Bed_ChairSeat", (dx_d - 0.15, dy_d - 0.68, Z2 + 0.46), (0.54, 0.52, 0.07), m_teal_w, col_f2, ink=0.016, bevel=0.02)
    make_box("Bed_ChairBack", (dx_d - 0.15, dy_d - 0.92, Z2 + 0.82), (0.54, 0.07, 0.68), m_teal_w, col_f2, ink=0.016, bevel=0.02)
    for lx in (-0.22, 0.22):
        for ly in (-0.20, 0.20):
            make_cyl(f"Bed_ChLeg_{int(lx*10)}_{int(ly*10)}", (dx_d - 0.15 + lx, dy_d - 0.68 + ly, Z2 + 0.23), 0.025, 0.46, m_wood_d, col_f2, segs=6)
    # Iconic Red Articulated Desk Lamp + Pencil Cup + Notebook!
    make_cyl("Bed_LampBase",  (dx_d - 0.68, dy_d + 0.18, Z2 + 0.81), 0.11, 0.04, m_lamp_r, col_f2, segs=12, ink=0.012)
    make_cyl("Bed_LampArm1",  (dx_d - 0.72, dy_d + 0.18, Z2 + 1.00), 0.02, 0.36, m_steel, col_f2, segs=8, rot_deg=(0, -18, 0))
    make_cyl("Bed_LampArm2",  (dx_d - 0.60, dy_d + 0.18, Z2 + 1.20), 0.02, 0.34, m_steel, col_f2, segs=8, rot_deg=(0, 48, 0))
    make_cyl("Bed_LampShade", (dx_d - 0.45, dy_d + 0.18, Z2 + 1.22), 0.13, 0.18, m_lamp_r, col_f2, segs=14, r2=0.05, rot_deg=(0, 32, 0), ink=0.014)
    make_cyl("Bed_PencilCup", (dx_d + 0.58, dy_d + 0.20, Z2 + 0.86), 0.06, 0.14, m_teal_d, col_f2, segs=10, ink=0.01)
    make_box("Bed_Notebook",  (dx_d - 0.05, dy_d - 0.05, Z2 + 0.80), (0.36, 0.28, 0.03), m_white_p, col_f2, rot_deg=(0, 0, 8), ink=0.01)

    # Framed Rocket/Saturn Poster & Blue Dragon Poster on North Lavender Wall!
    for p_tag, px_o, py_o, art_m in [
        ("Space",  -18.3, Y1 - 0.32, tex_mats["poster_space"]),
        ("Dragon", -16.2, Y1 - 0.32, tex_mats["poster_dragon"]),
    ]:
        make_box(f"Bed_PostFrm_{p_tag}", (px_o, py_o, Z2 + 1.98), (1.06, 0.06, 1.38), m_wood_d, col_f2, ink=0.015)
        make_uv_panel(f"Bed_PostArt_{p_tag}", (px_o, py_o - 0.04, Z2 + 1.98), 0.94, 1.24, art_m, col_f2, rot_deg=(0, 0, 0))

    # Wall Trophy Shelf + Gold Championship Belt + Wooden Wardrobe on South Bedroom Wall (Y = -24.6)!
    make_box("Bed_TrophyShelf", (-15.0, -24.48, Z2 + 1.78), (2.10, 0.32, 0.08), m_wood_m, col_f2, ink=0.015)
    # Gold Championship Belt (from [00:00:12]!) + Mini Trophy Cup on shelf!
    make_box("Bed_ChampBelt",   (-15.3, -24.42, Z2 + 1.96), (0.78, 0.14, 0.28), m_wood_d, col_f2, ink=0.014)
    make_cyl("Bed_BeltPlate",   (-15.3, -24.33, Z2 + 1.96), 0.16, 0.06, m_brass, col_f2, segs=16, rot_deg=(90, 0, 0), ink=0.012)
    make_cyl("Bed_TrophyCup",   (-14.4, -24.44, Z2 + 2.00), 0.10, 0.32, m_brass, col_f2, segs=12, r2=0.14, ink=0.012)
    # Wooden Bedroom Wardrobe (South-West corner, X = -20.8, Y = -24.15)
    make_box("Bed_Wardrobe",    (-20.8, -24.18, Z2 + 1.08), (1.65, 0.68, 2.12), m_wood_m, col_f2, ink=0.02, bevel=0.02)
    for hx_w in (-20.92, -20.68):
        make_cyl(f"Bed_WardKnob_{int(hx_w*100)}", (hx_w, -23.81, Z2 + 1.12), 0.035, 0.05, m_brass, col_f2, segs=10, rot_deg=(90, 0, 0))

    # ---- B2) BUTTER-YELLOW & TEAL WAINSCOTING ENTRYWAY HALLWAY (Y = -32.2..-24.8, Z = 3.68) ----
    # Butter-yellow upper walls + teal paneled wainscoting (Z = 0..1.18m) + crisp cream chair rail!
    for w_tag, wc, ws in [
        ("N_L", (-20.7, -24.92, Z2 + H2 * 0.5), (3.1, 0.06, H2)),
        ("N_R", (-15.1, -24.92, Z2 + H2 * 0.5), (4.6, 0.06, H2)),
        ("S_L", (-20.4, -32.08, Z2 + H2 * 0.5), (3.8, 0.06, H2)),
        ("S_R", (-14.5, -32.08, Z2 + H2 * 0.5), (3.4, 0.06, H2)),
    ]:
        make_box(f"Hall_Upper_{w_tag}", wc, ws, m_butter, col_f2)
        make_box(f"Hall_Wains_{w_tag}", (wc[0], wc[1] + (0.02 if "S" in w_tag else -0.02), Z2 + 0.58),
                 (ws[0], 0.06, 1.16), m_teal_w, col_f2)
        make_box(f"Hall_Rail_{w_tag}",  (wc[0], wc[1] + (0.03 if "S" in w_tag else -0.03), Z2 + 1.18),
                 (ws[0], 0.09, 0.09), m_cream, col_f2)

    # Interior Teal Apartment Front Door on West-South Hallway corner (X = -22.2, Y = -29.8)
    make_box("Hall_TealFrontDoor", (-22.18, -29.8, Z2 + 1.16), (0.12, 1.12, 2.28), m_teal_d, col_f2, ink=0.02)
    make_box("Hall_DoorFrame",     (-22.16, -29.8, Z2 + 2.34), (0.18, 1.28, 0.10), m_cream, col_f2)
    make_cyl("Hall_DoorKnob",      (-22.08, -29.38, Z2 + 1.06), 0.05, 0.06, m_brass, col_f2, segs=10, rot_deg=(0, 90, 0))
    # Geometric Red/Orange/Gold Runner Rug!
    make_box("Hall_RunnerRug",     (-17.4, -28.5, Z2 + 0.015), (1.75, 5.4, 0.025), tex_mats["rug_runner"], col_f2, ink=0.01, tile_w=1.75, tile_h=5.4, top_mat=tex_mats["rug_runner"])
    # Wooden Console Table + Oval Mirror + 3 Framed Family Portraits on North Hallway Wall!
    make_box("Hall_ConsoleTop",    (-15.0, -25.35, Z2 + 0.84), (1.65, 0.48, 0.06), m_wood_d, col_f2, ink=0.016)
    for lx_c in (-0.72, 0.72):
        for ly_c in (-0.18, 0.18):
            make_box(f"Hall_CLeg_{int(lx_c*10)}_{int(ly_c*10)}", (-15.0 + lx_c, -25.35 + ly_c, Z2 + 0.42), (0.06, 0.06, 0.82), m_wood_d, col_f2)
    # Oval Mirror above Console!
    make_cyl("Hall_MirrorFrame",   (-15.0, -25.00, Z2 + 1.72), 0.48, 0.06, m_brass, col_f2, segs=24, rot_deg=(90, 0, 0), ink=0.016)
    make_cyl("Hall_MirrorGlass",   (-15.0, -25.04, Z2 + 1.72), 0.42, 0.04, m_mirror, col_f2, segs=24, rot_deg=(90, 0, 0))
    # 3 Framed Family Portraits Gallery!
    for gi, gx_o in enumerate((-20.8, -19.8, -20.3)):
        gz_o = Z2 + (1.88 if gi < 2 else 1.42)
        make_box(f"Hall_PortFrm_{gi}", (gx_o, -25.00, gz_o), (0.58, 0.05, 0.68), m_wood_d, col_f2, ink=0.012)
        make_uv_panel(f"Hall_PortArt_{gi}", (gx_o, -25.04, gz_o), 0.48, 0.58, tex_mats["family_portrait"], col_f2, rot_deg=(0, 0, 180))
    # Coat & Shoe Rack beside Teal Door!
    make_box("Hall_ShoeBench",     (-21.65, -27.2, Z2 + 0.28), (0.52, 1.45, 0.52), m_wood_m, col_f2, ink=0.016)
    make_box("Hall_CoatRackBar",   (-22.12, -27.2, Z2 + 1.65), (0.08, 1.35, 0.14), m_wood_d, col_f2, ink=0.012)
    # Height-Chart Ruler mounted vertically right next to the Kitchen Arch (South Wall, X=-15.8)!
    make_uv_panel("Hall_HeightChart", (-15.75, -32.02, Z2 + 1.18), 0.34, 1.92, tex_mats["height_chart"], col_f2, rot_deg=(0, 0, 0))

    # Grandpa's 2nd-Floor Front Balcony w/ Wrought-Iron Railing & Terracotta Tomato Pots ([00:00:33]!)
    bal_x, bal_y = X1 + 0.85, -28.2
    make_box("HA_Balcony_Deck", (bal_x, bal_y, Z2 - 0.06), (1.75, 3.60, 0.18), m_stone, col_f2, ink=0.03)
    make_box("HA_Balcony_RailF",(bal_x + 0.82, bal_y, Z2 + 0.96), (0.08, 3.56, 0.08), m_steel, col_f2)
    for pi in range(9):
        make_cyl(f"HA_BalPicket_{pi}", (bal_x + 0.82, bal_y - 1.6 + pi * 0.40, Z2 + 0.48), 0.025, 0.96, m_steel, col_f2, segs=6)
    for ti, ty_p in enumerate((-29.2, -28.2, -27.2)):
        make_cyl(f"HA_TomPot_{ti}", (bal_x + 0.35, ty_p, Z2 + 0.22), 0.22, 0.36, m_pot_t, col_f2, segs=12, r2=0.28, ink=0.015)
        make_cyl(f"HA_TomBush_{ti}",(bal_x + 0.35, ty_p, Z2 + 0.56), 0.28, 0.45, m_green_p, col_f2, segs=8, r2=0.14, ink=0.015)
        make_cyl(f"HA_TomRed_{ti}", (bal_x + 0.52, ty_p, Z2 + 0.58), 0.07, 0.12, m_tom_r, col_f2, segs=8)

    # ---- B3) COZY FAMILY KITCHEN & DINING NOOK (Through Kitchen Arch: Y = -38.7..-32.3, Z = 3.68) ----
    make_box("Kit_WallS_Peach", (CX, Y0 + 0.26, Z2 + H2 * 0.5), (9.5, 0.06, H2), m_peach_w, col_f2)
    make_box("Kit_CounterBase", (-17.5, -38.25, Z2 + 0.44), (5.2, 0.72, 0.86), m_cab_w, col_f2, ink=0.018)
    make_box("Kit_CounterTop",  (-17.5, -38.25, Z2 + 0.90), (5.3, 0.78, 0.06), m_count_q, col_f2, ink=0.015)
    make_box("Kit_UpperCabs",   (-17.5, -38.45, Z2 + 2.18), (4.6, 0.42, 0.74), m_cab_w, col_f2, ink=0.016)
    make_box("Kit_Fridge",      (-21.3, -38.15, Z2 + 1.02), (0.95, 0.88, 2.02), m_teal_w, col_f2, ink=0.02, bevel=0.04)
    # Cozy Round Family Dining Table & 3 Chairs!
    make_cyl("Kit_DinTableTop", (-17.2, -35.2, Z2 + 0.75), 0.82, 0.07, m_wood_m, col_f2, segs=22, ink=0.018)
    make_cyl("Kit_DinTablePed", (-17.2, -35.2, Z2 + 0.37), 0.12, 0.72, m_wood_d, col_f2, segs=12, ink=0.014)
    for ci, ang_c in enumerate((0, 120, 240)):
        rad = math.radians(ang_c)
        chx, chy = -17.2 + 1.05 * math.cos(rad), -35.2 + 1.05 * math.sin(rad)
        make_box(f"Kit_Chair_{ci}", (chx, chy, Z2 + 0.45), (0.46, 0.46, 0.06), m_wood_m, col_f2, rot_deg=(0, 0, ang_c), ink=0.014)
        make_box(f"Kit_ChairB_{ci}", (chx + 0.20 * math.cos(rad), chy + 0.20 * math.sin(rad), Z2 + 0.76), (0.06, 0.46, 0.56), m_wood_m, col_f2, rot_deg=(0, 0, ang_c), ink=0.014)

    # Interior Warm Ceiling Lights (Bedroom, Hallway, Kitchen!)
    for l_nm, l_loc in [("HeroApt_Light_Bed", (-17.5, -20.9, Z2 + 2.95)),
                        ("HeroApt_Light_Hall",(-17.5, -28.5, Z2 + 2.95)),
                        ("HeroApt_Light_Kit", (-17.5, -35.5, Z2 + 2.95))]:
        ld = bpy.data.lights.new(l_nm, 'POINT'); ld.energy = 160.0; ld.color = (1.0, 0.95, 0.86); ld.shadow_soft_size = 0.6
        lo = bpy.data.objects.new(l_nm, ld); lo.location = l_loc; col_f2.objects.link(lo)

    # ==========================================================================
    # C) FLOORS 3 & 4 + DECORATED ROOF (TOGGLEABLE `HeroApt_UpperFloors_Roof`!)
    # ==========================================================================
    make_box("HA_Cornice_2", (CX, CY, Z3 + 0.04), (10.45, 22.45, 0.28), m_cream, col_upper, ink=0.04)
    make_box("HA_Upper_Body",(CX, CY, Z3 + (H3 + H4) * 0.5), (10.0, 22.0, H3 + H4), m_brick, col_upper, ink=0.065, tile_w=2.4, tile_h=2.4)
    # Upper floor shuttered windows on East (Main Ave) & West (Alley) facades!
    for fz in (Z3 + 1.65, Z4 + 1.65):
        for wy in (-35.2, -28.2, -21.0):
            for wx, s_out in ((X1 + 0.04, +1.0), (X0 - 0.04, -1.0)):
                make_box(f"HA_UpWinF_{int(fz)}_{int(wy)}_{int(s_out+2)}", (wx, wy, fz), (0.14, 2.35, 1.75), m_cream, col_upper, ink=0.02)
                make_box(f"HA_UpWinG_{int(fz)}_{int(wy)}_{int(s_out+2)}", (wx + s_out * 0.04, wy, fz), (0.06, 2.05, 1.48), m_glass, col_upper)
                for sgn_s in (-1.0, 1.0):
                    make_box(f"HA_UpShut_{int(fz)}_{int(wy)}_{int(s_out+2)}_{int(sgn_s+2)}",
                             (wx + s_out * 0.04, wy + sgn_s * 1.46, fz), (0.08, 0.56, 1.66), m_shutt, col_upper, ink=0.015)

    # Decorated Rooftop (Parapet, Terracotta Roof, Wooden Water Tower, Red-Cap Stair Hut & Planter!)
    Z_ROOF = Z4 + H4
    make_box("HA_Roof_Rim",  (CX, CY, Z_ROOF + 0.36), (10.40, 22.40, 0.72), m_cream, col_upper, ink=0.045, top_mat=m_roof_t)
    make_box("HA_Roof_Hut",  (CX - 1.2, CY + 4.8, Z_ROOF + 1.85), (3.0, 2.8, 2.3), m_cream, col_upper, ink=0.04)
    make_box("HA_Roof_HCap", (CX - 1.2, CY + 4.8, Z_ROOF + 3.15), (3.4, 3.2, 0.42), m_lamp_r, col_upper, ink=0.035)
    # Classic Wooden Water Tower on Stilts on Hero's Roof!
    wx_r, wy_r = CX + 1.4, CY - 5.2
    for lx in (-0.75, 0.75):
        for ly in (-0.75, 0.75):
            make_box(f"HA_WLeg_{int(lx*10)}_{int(ly*10)}", (wx_r + lx, wy_r + ly, Z_ROOF + 1.3), (0.22, 0.22, 1.5), m_steel, col_upper)
    make_cyl("HA_WTank", (wx_r, wy_r, Z_ROOF + 3.0), 1.35, 2.1, m_wood_m, col_upper, segs=14, ink=0.04)
    make_cyl("HA_WCap",  (wx_r, wy_r, Z_ROOF + 4.55), 1.55, 1.0, m_lamp_r, col_upper, segs=14, r2=0.08, ink=0.035)

    # ==========================================================================
    # D) ATMOSPHERIC BRICK BACK ALLEY CANYON (X = -31.5..-22.5, Y = -40..-16!)
    #    Directly below Hero's rear bedroom window (-22.5, -20.9) — Exact [00:00:26]!
    # ==========================================================================
    # Cobblestone Alley Pavement + Brick Annex Wall framing tight 5.5m canyon (-28.0..-22.5)!
    make_box("Alley_Pavement",   (-27.0, CY, 0.08), (9.0, 24.5, 0.16), m_alley_fl, col_alley)
    make_box("Alley_WestAnnex",  (-29.75, CY, 5.2), (3.5, 22.0, 10.4), m_al_brick, col_alley, ink=0.055, tile_w=2.4, tile_h=2.4)
    make_box("Alley_AnnexRim",   (-29.75, CY, 10.65), (3.7, 22.2, 0.50), m_cream, col_alley, ink=0.035)
    # Reflective Rain Puddles on Alley Ground!
    make_cyl("Alley_Puddle1", (-25.2, -21.5, 0.175), 1.35, 0.02, m_puddle, col_alley, segs=18)
    make_cyl("Alley_Puddle2", (-24.6, -29.0, 0.175), 1.05, 0.02, m_puddle, col_alley, segs=16)

    # Black Steel Zigzag Fire-Escape Balconies & Stairs on BOTH Brick Alley Walls!
    for s_tag, fex, sgn_f, y_c in [("HeroBack", X0 - 0.65, -1.0, -25.8), ("OppWall", -27.35, +1.0, -22.5)]:
        for fi, fz in enumerate((3.55, 6.85, 10.05)):
            if s_tag == "OppWall" and fi == 2: continue
            make_box(f"Alley_FEPlat_{s_tag}_{fi}", (fex, y_c, fz), (1.25, 4.2, 0.14), m_steel, col_alley, ink=0.025)
            make_box(f"Alley_FERail_{s_tag}_{fi}", (fex + sgn_f * 0.58, y_c, fz + 0.54), (0.08, 4.2, 0.96), m_steel, col_alley)
            if fi < (2 if s_tag == "HeroBack" else 1):
                make_box(f"Alley_FEStair_{s_tag}_{fi}", (fex, y_c, fz + 1.65), (0.46, 3.6, 0.10), m_steel, col_alley,
                         rot_deg=(42 if fi % 2 == 0 else -42, 0, 0))
        # Drop-down ladder from 2nd floor to alley floor!
        make_box(f"Alley_FELadL_{s_tag}", (fex + sgn_f * 0.45, y_c - 1.5, 1.9), (0.06, 0.06, 3.3), m_steel, col_alley)
        make_box(f"Alley_FELadR_{s_tag}", (fex + sgn_f * 0.45, y_c - 1.0, 1.9), (0.06, 0.06, 3.3), m_steel, col_alley)

    # Wall-Mounted AC Condensers + Overhead Warm Glowing String Lights zigzagging across the Alley!
    for ai, (ax_u, ay_u, az_u) in enumerate([(-22.8, -18.5, 4.2), (-22.8, -31.5, 4.2), (-27.7, -27.5, 4.6), (-27.7, -19.2, 7.2)]):
        make_box(f"Alley_AC_{ai}", (ax_u, ay_u, az_u), (0.58, 0.95, 0.68), m_stone, col_alley, ink=0.02)
    for si, (sy0, sy1) in enumerate([(-18.5, -21.5), (-21.5, -25.5), (-25.5, -29.5), (-29.5, -34.5)]):
        pA, pB = Vector((-22.5, sy0, 5.85)), Vector((-28.0, sy1, 5.85))
        mid = 0.5 * (pA + pB); dv = pB - pA
        make_cyl(f"Alley_Wire_{si}", mid, 0.014, dv.length, m_steel, col_alley, segs=6,
                 rot_deg=(0, 90, math.degrees(math.atan2(dv.y, dv.x))))
        for bi in range(1, 6):
            bp = pA.lerp(pB, bi / 6.0)
            bp.z -= 0.25 * math.sin(math.pi * bi / 6.0)
            make_cyl(f"Alley_Bulb_{si}_{bi}", bp, 0.09, 0.14, m_glow_w, col_alley, segs=8)

    # Populate Real Uploaded Free GLB Alley & Neighboring Café Props!
    all_glbs = []
    for zname in ("atp_mehpoly_cafe_props.zip", "atp_mehpoly_shipping_props.zip", "atp_mehpoly_street_props.zip", "atp_street_50_glb.zip"):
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
        obj.data.update(); obj.name = f"Proto_P2_{key}"; link_only(obj, col_proto)
        return obj

    p2_props = {}
    for k, sub, th in [
        ("dump_blue",  "prop_dumpster_blue", 1.38),
        ("dump_green", "dumpster_green",     1.38),
        ("trash_bags", "prop_trashbags",     0.72),
        ("crates",     "prop_crates",        1.05),
        ("elec_box",   "prop_electricbox",   1.55),
        ("cafe_set",   "outdoor_set_green",  2.20),
        ("a_frame",    "a_frame_sign",       1.05),
        ("plant_flr",  "plant_floor",        1.30),
        ("fruit_st",   "prop_fruitstand",    2.05),
    ]:
        p = load_p(k, sub, th)
        if p:
            p2_props[k] = p
            slog(f"  [P2 PROP OK] {k:12s} (h={th:.2f}m)")

    def put_p(k, name, loc, yaw, col):
        p = p2_props.get(k)
        if not p: return
        o = bpy.data.objects.new(name, p.data); o.location = Vector(loc); o.rotation_euler = (0, 0, math.radians(yaw))
        col.objects.link(o)

    # Alley Dumpsters, Crates, Trash Bags & Electric Box!
    put_p("dump_blue",  "Alley_DumpBlue_1",  (-23.4, -23.5, 0.16), -90, col_alley)
    put_p("dump_green", "Alley_DumpGreen_1", (-27.1, -30.5, 0.16),  90, col_alley)
    put_p("trash_bags", "Alley_Trash_1",     (-23.5, -25.2, 0.16),  20, col_alley)
    put_p("trash_bags", "Alley_Trash_2",     (-26.9, -28.8, 0.16), -40, col_alley)
    put_p("crates",     "Alley_Crates_1",    (-27.0, -20.5, 0.16),  10, col_alley)
    put_p("elec_box",   "Alley_ElecBox_1",   (-23.1, -34.2, 0.16), -90, col_alley)
    # Street-Front Neighboring Café Set, A-Frame Menu & Fruit Stand!
    put_p("cafe_set",   "HA_SideCafe_1",     (-10.8, -20.8, 0.18),  90, col_ext_f1)
    put_p("a_frame",    "HA_CafeMenu_1",     (-11.2, -23.2, 0.18),  65, col_ext_f1)
    put_p("fruit_st",   "HA_ShopFruit_1",    (-11.4, -34.8, 0.18),  90, col_ext_f1)
    # Potted Plant in Hero's Hallway & Bedroom!
    put_p("plant_flr",  "Hall_CornerPlant",  (-13.4, -25.5, Z2),     0, col_f2)
    put_p("plant_flr",  "Bed_CornerPlant",   (-13.4, -24.1, Z2),    45, col_f2)

    col_proto.hide_viewport = True
    col_proto.hide_render = True
    slog("[PASS HERO APARTMENT & ALLEY] Built exact 4-story terracotta apt, Floor-2 interiors & brick back alley.")
    return root_col, col_ext_f1, col_f2, col_upper, col_alley

# ==============================================================================
# 3. FAST FREE-CPU QA RENDERER (2 HIGH-RES 2x2 SHEETS W/ 1.74m HERO SCALE!)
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
    sc.view_settings.exposure = -0.05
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

def render_part2_qas(out_dir, hero_blend, col_upper):
    sc = configure_fast_qa(720, 405, samples=3)
    cam = bpy.data.objects.new("P2_QACam", bpy.data.cameras.new("P2_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    col_h = get_col("QA_P2_TempHero")
    Z2 = 3.68
    h_ext   = append_hero_at(hero_blend, (-11.0, -28.0, 0.18),  -95.0, col_h)
    h_alley = append_hero_at(hero_blend, (-24.8, -22.2, 0.16),  165.0, col_h)
    h_bed   = append_hero_at(hero_blend, (-16.8, -20.8, Z2),    145.0, col_h)
    h_hall  = append_hero_at(hero_blend, (-18.4, -28.4, Z2),    -40.0, col_h)

    # SHEET 1: EXTERIOR, STREET INTEGRATION, BRICK BACK ALLEY & TOP-DOWN!
    ext_panels = []
    # TL: Hero's Street Entrance (Teal Double Door, Red/White Awning, Twin Lanterns, Grandpa's Tomato Balcony & 1.74m Hero!)
    aim_cam(cam, (-2.8, -32.0, 2.8), (-12.8, -27.5, 2.6), lens=30.0)
    p1 = os.path.join(out_dir, "_p2_door.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); ext_panels.append(p1)

    # TR: Full 4-Story Terracotta Apartment Building sitting seamlessly on Main Avenue!
    aim_cam(cam, (6.5, -45.0, 8.5), (-16.5, -26.5, 6.2), lens=26.0)
    p2 = os.path.join(out_dir, "_p2_street.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); ext_panels.append(p2)

    # BL: Atmospheric Brick Back Alley Canyon (Fire Escapes, String Lights, Puddles, Dumpsters & Hero!)
    aim_cam(cam, (-25.2, -37.2, 2.6), (-25.2, -20.5, 3.2), lens=24.0)
    p3 = os.path.join(out_dir, "_p2_alley.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); ext_panels.append(p3)

    # BR: Updated Main Avenue Top-Down (Hero's Building + Back Alley Integrated!)
    aim_cam(cam, (4.0, -68.0, 62.0), (-8.0, -14.0, 6.0), lens=24.0)
    p4 = os.path.join(out_dir, "_p2_topdown.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); ext_panels.append(p4)

    stitch_grid_png(ext_panels, cols=2, out_png=os.path.join(out_dir, "atp_p2_hero_apt_exterior_alley_qa.png"))
    slog("[QA RENDERED] atp_p2_hero_apt_exterior_alley_qa.png")

    # SHEET 2: WALK-IN FLOOR 2 INTERIORS (Hide Upper Floors & Roof cleanly!)
    col_upper.hide_render = True
    int_panels = []

    # TL: Hero's Lavender Bedroom Angle 1 (Striped Bed, Bullseye Rug, Space & Dragon Posters, Yellow Desk & Red Lamp!)
    aim_cam(cam, (-14.2, -23.6, Z2 + 2.35), (-19.2, -18.5, Z2 + 1.05), lens=22.0)
    i1 = os.path.join(out_dir, "_p2_bed1.png"); sc.render.filepath = i1; bpy.ops.render.render(write_still=True); int_panels.append(i1)

    # TR: Hero's Lavender Bedroom Angle 2 (Front Casement Window w/ Orange Curtains & Polaroids, Trophy Shelf/Belt & Hero!)
    aim_cam(cam, (-20.8, -19.2, Z2 + 2.25), (-14.5, -22.2, Z2 + 1.15), lens=22.0)
    i2 = os.path.join(out_dir, "_p2_bed2.png"); sc.render.filepath = i2; bpy.ops.render.render(write_still=True); int_panels.append(i2)

    # BL: Butter-Yellow & Teal Wainscoting Hallway (Teal Door, Console, Oval Mirror, Portraits, Runner Rug, Height Chart & Hero!)
    aim_cam(cam, (-14.2, -31.2, Z2 + 2.25), (-20.2, -26.8, Z2 + 1.15), lens=22.0)
    i3 = os.path.join(out_dir, "_p2_hall.png"); sc.render.filepath = i3; bpy.ops.render.render(write_still=True); int_panels.append(i3)

    # BR: Full Floor-2 Cutaway Bird's-Eye Plan (Bedroom + Hallway + Kitchen Nook + Balcony + Alley!)
    aim_cam(cam, (-4.5, -30.5, Z2 + 14.5), (-18.0, -28.0, Z2 + 0.6), lens=28.0)
    i4 = os.path.join(out_dir, "_p2_plan.png"); sc.render.filepath = i4; bpy.ops.render.render(write_still=True); int_panels.append(i4)

    stitch_grid_png(int_panels, cols=2, out_png=os.path.join(out_dir, "atp_p2_hero_apt_interiors_qa.png"))
    slog("[QA RENDERED] atp_p2_hero_apt_interiors_qa.png")

    col_upper.hide_render = False
    for o in h_ext + h_alley + h_bed + h_hall:
        if o and o.name in bpy.data.objects: bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_work")
    tex_dir = os.path.join(out_dir, "_tex")

    p1_blend   = os.path.join(in_dir, "stryga_atp_city_p1_final.blend")
    hero_blend = os.path.join(in_dir, "hero_main_v4.blend")

    bpy.ops.wm.open_mainfile(filepath=p1_blend)
    tex_mats = bake_part2_textures(tex_dir)
    root_col, col_f1, col_f2, col_upper, col_alley = build_hero_apartment_and_alley(in_dir, work, tex_mats)

    # Render Fast Free-CPU QA Sheets
    render_part2_qas(out_dir, hero_blend, col_upper)

    # Restore full GPU-ready 24-sample EEVEE settings & save Master Blend!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    out_blend = os.path.join(out_dir, "stryga_atp_city_p2_final.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED P2 MASTER BLEND] stryga_atp_city_p2_final.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    # 1) Export ENTIRE COMBINED CITY + PART 2 .GLB (excluding hidden prototype stashes!)
    hidden_cols = {bpy.data.collections.get("_ATP_Prototypes"), bpy.data.collections.get("_ATP_P2_Prototypes")}
    bpy.ops.object.select_all(action='DESELECT')
    for o in bpy.data.objects:
        if o.type != 'MESH': continue
        if any(c in hidden_cols for c in o.users_collection): continue
        o.select_set(True)
    full_glb = os.path.join(out_dir, "stryga_atp_city_p2_final.glb")
    bpy.ops.export_scene.gltf(
        filepath=full_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED FULL CITY P2 GLB] stryga_atp_city_p2_final.glb ({os.path.getsize(full_glb)/1024/1024:.2f} MB)")

    # 2) Export STANDALONE CLOSE-UP HERO APARTMENT & ALLEY .GLB (with Floor 2 cutaway open for fast interior 3D orbit!)
    bpy.ops.object.select_all(action='DESELECT')
    for c in (col_f1, col_f2, col_alley):
        for o in c.objects:
            if o.type == 'MESH': o.select_set(True)
    close_glb = os.path.join(out_dir, "hero_apartment_p2_closeup.glb")
    bpy.ops.export_scene.gltf(
        filepath=close_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED CLOSEUP APT GLB] hero_apartment_p2_closeup.glb ({os.path.getsize(close_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_p2_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
