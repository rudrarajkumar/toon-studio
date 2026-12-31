import bpy
import bmesh
import math
import os
import sys
import random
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

def set_smooth(me):
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()

def save_rgba_png(srgb_arr, path):
    h, w, _ = srgb_arr.shape
    lin = np.empty_like(srgb_arr, dtype=np.float32)
    lin[:, :, :3] = srgb_to_linear_np(srgb_arr[:, :, :3])
    lin[:, :, 3]  = np.clip(srgb_arr[:, :, 3], 0.0, 1.0)
    img = bpy.data.images.new("_tmp_p3", width=w, height=h, alpha=True)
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

def make_toon_mat(name, rgb, rough=0.84, spec=0.07, metal=0.0, alpha=1.0, emit_rgb=None, emit_str=0.0):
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

def make_tex_mat(name, png_path, rough=0.82, spec=0.07, emit_str=0.0, repeat=True):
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
             tile_w=2.4, tile_h=2.4, top_mat=None, bevel=0.0):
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
    L = d.length; ang = math.degrees(math.atan2(d.y, d.x)); ex = d.normalized()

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
# 0. QUICK PART 2 INTERIOR POLISH (BALANCED LIGHTS + HALLWAY WEST WALL LINING!)
# ==============================================================================
def polish_part2_hero_apartment():
    for l_nm in ("HeroApt_Light_Bed", "HeroApt_Light_Hall", "HeroApt_Light_Kit"):
        lo = bpy.data.objects.get(l_nm)
        if lo and lo.type == 'LIGHT':
            lo.data.energy = 42.0  # Rich warm floor/rugs without white clipping!
    # Line West Hallway wall inside Hero's apartment with Butter-Yellow + Teal Wainscoting!
    col_f2 = bpy.data.collections.get("HeroApt_F2_WalkInInteriors")
    m_butter = bpy.data.materials.get("P2_ButterYellow")
    m_teal_w = bpy.data.materials.get("P2_TealWainscot")
    m_cream  = bpy.data.materials.get("P2_CreamTrim")
    if col_f2 and m_butter and m_teal_w and m_cream:
        Z2, H2 = 3.68, 3.30
        # West wall of hallway (X = -22.24, Y in [-32.1..-24.9], window opening at [-29.2..-27.0]!)
        add_wall_with_openings("Hall_WestLin_Up", (-22.24, -32.1), (-22.24, -24.9), Z2, H2, 0.05, m_butter, col_f2,
                               openings=[(2.9, 5.1, 0.95, 2.50)])
        make_box("Hall_WestLin_Wains", (-22.21, -28.5, Z2 + 0.50), (0.05, 7.1, 0.95), m_teal_w, col_f2)
        make_box("Hall_WestLin_Rail",  (-22.20, -28.5, Z2 + 0.98), (0.08, 7.1, 0.08), m_cream, col_f2)
        # Cream frame on West hallway window
        make_box("Hall_WWin_T", (-22.36, -28.1, Z2 + 2.52), (0.28, 2.30, 0.08), m_cream, col_f2)
        make_box("Hall_WWin_B", (-22.36, -28.1, Z2 + 0.94), (0.32, 2.36, 0.08), m_cream, col_f2)
    slog("  [POLISHED P2] Balanced Hero Apartment interior lights (42W) & added West hallway wainscoting.")

# ==============================================================================
# 1. EXACT 2D CARTOON SCHOOL TEXTURES (SUN CLOCK, CHALKBOARD, SPACE MURAL, HEART TILES!)
# ==============================================================================
def bake_school_textures(tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    mats = {}
    ink = np.array([0.13, 0.13, 0.22], dtype=np.float32)

    # A) Giant Blue & Yellow Sun Clock Face!
    W = 512
    yy, xx = np.mgrid[0:W, 0:W]
    dx, dy = (xx - 256.0) / 256.0, (yy - 256.0) / 256.0
    rr = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)
    clk = np.ones((W, W, 4), dtype=np.float32)
    clk[:, :, :3] = [0.96, 0.78, 0.22]  # golden sunburst outer ring
    # Sunburst ray ticks around outer rim
    ray = (rr > 0.74) & (rr < 0.96) & (np.abs(np.sin(ang * 12.0)) < 0.16)
    clk[ray, :3] = [0.92, 0.56, 0.18]
    clk[rr < 0.74, :3] = [0.24, 0.54, 0.84]  # signature royal-sky blue clock face!
    clk[rr < 0.64, :3] = [0.96, 0.95, 0.90]  # bright cream inner dial
    clk[np.abs(rr - 0.74) < 0.025, :3] = ink
    clk[np.abs(rr - 0.64) < 0.018, :3] = ink
    # 12 Hour ticks
    for k in range(12):
        ta = k * math.pi / 6.0
        tx, ty = 256 + 132 * math.cos(ta), 256 + 132 * math.sin(ta)
        clk[((xx - tx) ** 2 + (yy - ty) ** 2) < 9 ** 2, :3] = ink
    # Clock hands (8:10 morning school bell!)
    clk[(np.abs(dx) < 0.028) & (dy > -0.04) & (dy < 0.44), :3] = ink
    clk[(np.abs(dy - dx * 0.5) < 0.032) & (dx > -0.04) & (dx < 0.34), :3] = [0.88, 0.28, 0.22]
    clk[rr < 0.06, :3] = [0.94, 0.74, 0.20]
    p_clk = os.path.join(tex_dir, "p3_sun_clock.png"); save_rgba_png(clk, p_clk)
    mats["sun_clock"] = make_tex_mat("P3_SunClockFace", p_clk, rough=0.65, spec=0.10, emit_str=0.15, repeat=False)

    # B) Glowing Yellow-Grid Stairwell Glass Tower Texture!
    gl = np.ones((512, 256, 4), dtype=np.float32)
    gl[:, :, :3] = [0.98, 0.88, 0.44]
    # Soft sunlit vertical gradient inside stairwell glass
    gy_g = np.linspace(-0.08, 0.08, 512, dtype=np.float32)[:, None, None]
    gl[:, :, :3] = np.clip(gl[:, :, :3] + gy_g, 0.0, 1.0)
    # Crisp dark-slate window grid bars
    gl[::64, :, :3] = ink; gl[1::64, :, :3] = ink; gl[2::64, :, :3] = ink; gl[3::64, :, :3] = ink
    gl[:, ::64, :3] = ink; gl[:, 1::64, :3] = ink; gl[:, 2::64, :3] = ink; gl[:, 3::64, :3] = ink
    p_gl = os.path.join(tex_dir, "p3_yellow_stair_glass.png"); save_rgba_png(gl, p_gl)
    mats["stair_yellow"] = make_tex_mat("P3_StairYellowGrid", p_gl, rough=0.40, spec=0.15, emit_str=0.22, repeat=True)

    # C) Green Chalkboard w/ Crisp White Chalk Geometry & "2 + 2 = 4" Equations!
    cb = np.ones((256, 512, 4), dtype=np.float32)
    cb[:, :, :3] = [0.14, 0.34, 0.24]
    chalk = np.array([0.94, 0.96, 0.94], dtype=np.float32)
    chalk_y = np.array([0.98, 0.88, 0.48], dtype=np.float32)
    cy_b, cx_b = np.mgrid[0:256, 0:512]
    # Geometry triangle + right-angle square on left
    tri1 = (cx_b > 42) & (cx_b < 156) & (np.abs(cy_b - 68) < 3)
    tri2 = (cy_b > 68) & (cy_b < 182) & (np.abs(cx_b - 42) < 3)
    tri3 = (cx_b > 42) & (cx_b < 156) & (np.abs((cy_b - 182) + (cx_b - 42)) < 3)
    cb[tri1 | tri2 | tri3, :3] = chalk_y
    # Clean chalk equation bars & fraction lines on center/right (reads cleanly at any camera distance!)
    for ry, x0, x1, col_l in [
        (195, 195, 330, chalk), (160, 195, 445, chalk), (125, 205, 390, chalk_y),
        (92,  195, 460, chalk), (60,  210, 340, chalk),
    ]:
        cb[ry:ry + 6, x0:x1, :3] = col_l
    # Circle geometry diagram on far right
    d_c = np.sqrt((cx_b - 432.0) ** 2 + (cy_b - 156.0) ** 2)
    cb[np.abs(d_c - 34.0) < 3.0, :3] = chalk_y
    cb[(np.abs(cy_b - 156) < 2) & (cx_b > 398) & (cx_b < 466), :3] = chalk
    p_cb = os.path.join(tex_dir, "p3_chalkboard.png"); save_rgba_png(cb, p_cb)
    mats["chalkboard"] = make_tex_mat("P3_Chalkboard", p_cb, rough=0.82, spec=0.04, repeat=False)

    # D) Large Back-Wall Space & Planets Classroom Mural (exact A-ta-place classroom detail!)
    sp = np.ones((320, 640, 4), dtype=np.float32)
    sp[:, :, :3] = [0.16, 0.21, 0.44]
    sy, sx = np.mgrid[0:320, 0:640]
    rng = np.random.default_rng(77)
    for _ in range(42):
        stx, sty, str_r = rng.integers(14, 626), rng.integers(14, 306), rng.integers(2, 6)
        sp[((sx - stx) ** 2 + (sy - sty) ** 2) < str_r ** 2, :3] = [0.99, 0.94, 0.64]
    # Sun + 4 colorful cartoon planets across mural!
    for px_p, py_p, pr, pcol in [
        ( 78, 175, 58, (0.98, 0.76, 0.22)),  # Golden Sun
        (215, 195, 34, (0.34, 0.72, 0.88)),  # Earth blue
        (345, 155, 50, (0.90, 0.44, 0.30)),  # Saturn red-orange
        (495, 198, 36, (0.58, 0.46, 0.86)),  # Purple planet
        (580, 125, 24, (0.42, 0.80, 0.56)),  # Mint moon
    ]:
        d = np.sqrt((sx - px_p) ** 2 + (sy - py_p) ** 2)
        sp[d < pr, :3] = pcol
        sp[(d >= pr) & (d <= pr + 4), :3] = ink
    # Saturn tilted ring
    dx_s, dy_s = sx - 345.0, sy - 155.0
    rx_s = dx_s * math.cos(0.28) + dy_s * math.sin(0.28)
    ry_s = -dx_s * math.sin(0.28) + dy_s * math.cos(0.28)
    rd_s = np.sqrt((rx_s / 94.0) ** 2 + (ry_s / 20.0) ** 2)
    sp[(rd_s > 0.72) & (rd_s < 1.05) & (sy < 168), :3] = [0.96, 0.82, 0.34]
    p_sp = os.path.join(tex_dir, "p3_space_mural.png"); save_rgba_png(sp, p_sp)
    mats["space_mural"] = make_tex_mat("P3_SpaceMural", p_sp, rough=0.78, spec=0.05, repeat=False)

    # E) Cream Checkerboard Locker Hallway Floor Tile!
    ck = np.ones((256, 256, 4), dtype=np.float32)
    for r in range(4):
        for c in range(4):
            ck[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64, :3] = [0.95, 0.92, 0.84] if ((r + c) % 2 == 0) else [0.85, 0.82, 0.75]
    ck[::64, :, :3] = [0.68, 0.65, 0.60]; ck[:, ::64, :3] = [0.68, 0.65, 0.60]
    p_ck = os.path.join(tex_dir, "p3_hall_checker.png"); save_rgba_png(ck, p_ck)
    mats["hall_checker"] = make_tex_mat("P3_HallCheckerTile", p_ck, rough=0.68, spec=0.10, repeat=True)

    # F) Nurse's Office Pale-Blue Square Wall Tiles w/ Cute Tiny Red Hearts ([00:04:58]!)
    ht = np.ones((256, 256, 4), dtype=np.float32)
    ht[:, :, :3] = [0.82, 0.91, 0.96]
    ht[::64, :, :3] = [0.68, 0.80, 0.88]; ht[1::64, :, :3] = [0.68, 0.80, 0.88]
    ht[:, ::64, :3] = [0.68, 0.80, 0.88]; ht[:, 1::64, :3] = [0.68, 0.80, 0.88]
    hy, hx = np.mgrid[0:256, 0:256]
    for hr in range(4):
        for hc in range(4):
            if (hr + hc) % 2 == 0:
                cx_h, cy_h = hc * 64 + 32, hr * 64 + 32
                # Tiny cute red heart motif!
                lh = ((hx - (cx_h - 4)) ** 2 + (hy - (cy_h + 3)) ** 2) < 25
                rh = ((hx - (cx_h + 4)) ** 2 + (hy - (cy_h + 3)) ** 2) < 25
                bh = (np.abs(hx - cx_h) < (hy - (cy_h - 9)) * 0.85) & (hy >= cy_h - 9) & (hy <= cy_h + 3)
                ht[lh | rh | bh, :3] = [0.90, 0.42, 0.46]
    p_ht = os.path.join(tex_dir, "p3_nurse_hearts.png"); save_rgba_png(ht, p_ht)
    mats["nurse_tiles"] = make_tex_mat("P3_NurseHeartTiles", p_ht, rough=0.65, spec=0.12, repeat=True)

    # G) Eye-Chart Poster for Nurse's Office!
    ec = np.ones((320, 224, 4), dtype=np.float32)
    ec[:, :, :3] = [0.97, 0.97, 0.95]
    ec[:8, :, :3] = ink; ec[-8:, :, :3] = ink; ec[:, :8, :3] = ink; ec[:, -8:, :3] = ink
    for y_row, h_ch, n_ch, col_r in [(240, 32, 1, ink), (195, 22, 2, ink), (156, 16, 3, ink),
                                     (120, 12, 4, (0.24, 0.66, 0.36)), (90, 10, 5, ink), (60, 8, 6, (0.88, 0.28, 0.24))]:
        span = 150
        for k in range(n_ch):
            x_c = int(112 + (k - 0.5 * (n_ch - 1)) * (span / max(n_ch, 1)))
            ec[y_row:y_row + h_ch, max(16, x_c - h_ch // 2):min(208, x_c + h_ch // 2), :3] = col_r
    p_ec = os.path.join(tex_dir, "p3_eye_chart.png"); save_rgba_png(ec, p_ec)
    mats["eye_chart"] = make_tex_mat("P3_EyeChart", p_ec, rough=0.78, spec=0.05, repeat=False)

    # H) Courtyard Giant Concentric Red/Orange/White Target Circle ([00:12:03]!)
    tg = np.ones((512, 512, 4), dtype=np.float32)
    tg[:, :, :3] = [0.88, 0.32, 0.26]
    tg[rr < 0.80, :3] = [0.96, 0.93, 0.85]
    tg[rr < 0.60, :3] = [0.94, 0.58, 0.24]
    tg[rr < 0.40, :3] = [0.96, 0.93, 0.85]
    tg[rr < 0.20, :3] = [0.88, 0.32, 0.26]
    for rc in (0.98, 0.80, 0.60, 0.40, 0.20):
        tg[np.abs(rr - rc) < 0.012, :3] = ink
    p_tg = os.path.join(tex_dir, "p3_courtyard_target.png"); save_rgba_png(tg, p_tg)
    mats["yard_target"] = make_tex_mat("P3_CourtyardTarget", p_tg, rough=0.84, spec=0.05, repeat=False)

    slog("[PASS TEXTURES P3] Baked sun clock, yellow stairwell glass, chalkboard, space mural, checker tiles, heart tiles, eye chart & target.")
    return mats

# ==============================================================================
# 2. BUILD EXACT 1:1 A-TA-PLACE 4-STORY SCHOOL, COURTYARD & ALL INTERIORS!
# ==============================================================================
def build_atp_school_campus(tex_mats):
    slog("=== Building Exact 1:1 A-Ta-Place 4-Story School, Courtyard, Classroom, Lockers & Nurse's Office ===")

    # Remove Part 1 school placeholder cleanly!
    for nm in ("Reserved_P3_School_Pad", "Reserved_P3_School_Pad_Ink"):
        o = bpy.data.objects.get(nm)
        if o:
            bpy.data.objects.remove(o, do_unlink=True)

    root_col   = get_col("ATP_SchoolCampus_Complex")
    col_yard   = get_col("School_Courtyard_Sports", root_col)
    col_f1     = get_col("School_F1_WalkInInteriors", root_col)
    col_upper  = get_col("School_UpperFloors_Roof", root_col)

    # Reuse oak floor & brick from Part 2 if present
    m_oak    = bpy.data.materials.get("P2_OakPlankFloor") or make_toon_mat("P3_OakFloor", (0.78, 0.59, 0.38))
    m_terra  = make_toon_mat("P3_SchoolTerracotta", (0.87, 0.52, 0.36), rough=0.84)
    m_cream  = make_toon_mat("P3_SchoolCream",      (0.95, 0.91, 0.83), rough=0.80)
    m_yard_c = make_toon_mat("P3_YardPaving",       (0.92, 0.88, 0.78), rough=0.84)
    m_peach  = make_toon_mat("P3_ClassPeachWain",   (0.94, 0.76, 0.62), rough=0.82)
    m_must   = make_toon_mat("P3_MustardTrim",      (0.90, 0.70, 0.24), rough=0.72)
    m_glass  = make_toon_mat("P3_SchoolGlass",      (0.56, 0.80, 0.94), rough=0.14, alpha=0.36)
    m_steel  = make_toon_mat("P3_DarkSteel",        (0.22, 0.25, 0.32), rough=0.52, metal=0.55)
    m_vault  = make_toon_mat("P3_VaultSteel",       (0.42, 0.46, 0.54), rough=0.45, metal=0.65)
    m_desk_y = make_toon_mat("P3_DeskTopYellow",    (0.96, 0.80, 0.34), rough=0.64)
    m_teal   = make_toon_mat("P3_SchoolTeal",       (0.22, 0.58, 0.64), rough=0.68)
    m_coral  = make_toon_mat("P3_ShutCoral",        (0.88, 0.42, 0.36), rough=0.74)
    m_yell   = make_toon_mat("P3_ShutYellow",       (0.95, 0.78, 0.26), rough=0.74)
    m_purp   = make_toon_mat("P3_LockerPurple",     (0.56, 0.40, 0.78), rough=0.62)
    m_orng   = make_toon_mat("P3_LockerOrange",     (0.92, 0.54, 0.24), rough=0.62)
    m_red    = make_toon_mat("P3_SchoolRed",        (0.86, 0.28, 0.24), rough=0.62)
    m_white  = make_toon_mat("P3_CleanWhite",       (0.96, 0.96, 0.95), rough=0.74)
    m_solar  = make_toon_mat("P3_SolarBlue",        (0.18, 0.30, 0.50), rough=0.38)
    m_wood   = make_toon_mat("P3_SchoolWood",       (0.76, 0.54, 0.30), rough=0.72)
    m_court  = make_toon_mat("P3_BballCourtOrng",   (0.86, 0.44, 0.28), rough=0.82)
    m_key_t  = make_toon_mat("P3_BballKeyTeal",     (0.22, 0.56, 0.62), rough=0.82)
    m_turf   = make_toon_mat("P3_SoccerTurf",       (0.30, 0.68, 0.30), rough=0.86)
    m_beam_b = make_toon_mat("P3_CeilingBlue",      (0.46, 0.62, 0.78), rough=0.80)
    m_bed_b  = make_toon_mat("P3_NurseBlanket",     (0.44, 0.74, 0.88), rough=0.82)
    m_green  = make_toon_mat("P3_FlowerGreen",      (0.32, 0.70, 0.30), rough=0.82)

    # Full Campus Block: X in [12.5, 56.5] (44.0m), Y in [-40.5, -15.5] (25.0m)
    make_box("Sch_CampusPad", (34.5, -28.0, 0.08), (44.0, 25.0, 0.16), m_yard_c, col_yard, ink=0.04)

    # Low Terracotta Brick & Steel Picket Campus Fence with Wide Main Entrance Gate on West (facing Main Ave)!
    make_box("Sch_Fence_N",   (34.5, -15.65, 0.45), (43.8, 0.24, 0.90), m_terra, col_yard, ink=0.03)
    make_box("Sch_Fence_E",   (56.35, -28.0, 0.45), (0.24, 24.8, 0.90), m_terra, col_yard, ink=0.03)
    make_box("Sch_Fence_S",   (34.5, -40.35, 0.45), (43.8, 0.24, 0.90), m_terra, col_yard, ink=0.03)
    make_box("Sch_Fence_W1",  (12.65, -34.2, 0.45), (0.24, 12.2, 0.90), m_terra, col_yard, ink=0.03)
    make_box("Sch_Fence_W2",  (12.65, -18.5, 0.45), (0.24,  5.8, 0.90), m_terra, col_yard, ink=0.03)
    # Gate Pillars flanking the Main Campus Entrance (X = 12.65, Y = -24.75)!
    for gy in (-28.1, -21.4):
        make_box(f"Sch_GatePil_{int(abs(gy)*10)}", (12.65, gy, 1.15), (0.68, 0.68, 2.30), m_cream, col_yard, ink=0.03)
        make_box(f"Sch_GateCap_{int(abs(gy)*10)}", (12.65, gy, 2.38), (0.82, 0.82, 0.20), m_terra, col_yard, ink=0.025)

    # ==========================================================================
    # A) 4-STORY SCHOOL BUILDING: X in [14.0, 41.0] (27m), Y in [-39.5, -28.5] (11m)
    #    Facing NORTH (+Y) directly onto the sunny Courtyard!
    # ==========================================================================
    SX0, SX1 = 14.0, 41.0
    SY0, SY1 = -39.5, -28.5
    SCX, SCY = 0.5 * (SX0 + SX1), 0.5 * (SY0 + SY1)
    Z1, H_FL = 0.22, 3.30

    # ---- A1) GROUND FLOOR WALK-IN INTERIORS (`School_F1_WalkInInteriors`) ----
    # Floor Slabs: Oak planks in Classroom (East), Cream Checkerboard in Locker Hallway (North), White tile in Nurse's Office (West)!
    make_box("Sch_F1_SubSlab",   (SCX, SCY, 0.11), (27.2, 11.2, 0.22), m_steel, col_f1)
    make_box("Sch_Class_Floor",  (34.5, -35.5, Z1 - 0.02), (12.8, 7.6, 0.04), m_oak, col_f1, tile_w=2.4, tile_h=2.4)
    make_box("Sch_Hall_Floor",   (SCX,  -30.1, Z1 - 0.02), (26.6, 3.0, 0.04), tex_mats["hall_checker"], col_f1, tile_w=1.8, tile_h=1.8)
    make_box("Sch_Nurse_Floor",  (20.9, -35.5, Z1 - 0.02), (13.6, 7.6, 0.04), m_white, col_f1)

    # Ground-Floor Exterior Walls with real window & front-portico door openings!
    # North Courtyard Wall (Y = -28.5, X=14..41, L=27.0):
    #   Nurse hallway wins [2.0..6.5], Main School Portico Entrance [11.0..15.5], Classroom hall wins [18.5..24.5]
    add_wall_with_openings("Sch_F1_NorthW", (SX0, SY1 - 0.13), (SX1, SY1 - 0.13), Z1, H_FL, 0.26, m_terra, col_f1,
                           openings=[(2.0, 6.5, 0.90, 2.55), (11.2, 15.8, 0.0, 2.65), (18.5, 25.0, 0.90, 2.55)])
    # South Wall (Y = -39.5, X=14..41, L=27.0): Nurse win [2.5..6.5], Classroom panoramic tall windows [16.5..25.0]!
    add_wall_with_openings("Sch_F1_SouthW", (SX0, SY0 + 0.13), (SX1, SY0 + 0.13), Z1, H_FL, 0.26, m_terra, col_f1,
                           openings=[(2.5, 6.5, 0.95, 2.55), (16.5, 20.3, 0.85, 2.65), (21.2, 25.0, 0.85, 2.65)])
    # West Wall (X = 14.0, Y=-39.5..-28.5, L=11.0) & East Wall (X = 41.0)
    add_wall_with_openings("Sch_F1_WestW",  (SX0 + 0.13, SY0), (SX0 + 0.13, SY1), Z1, H_FL, 0.26, m_terra, col_f1,
                           openings=[(2.2, 5.4, 0.95, 2.55)])
    add_wall_with_openings("Sch_F1_EastW",  (SX1 - 0.13, SY0), (SX1 - 0.13, SY1), Z1, H_FL, 0.26, m_terra, col_f1,
                           openings=[(8.2, 10.2, 0.95, 2.55)])

    # Front School Entrance Portico Canopy & Double Glass Doors (Center North Face: X=27.5, Y=-28.5)
    make_box("Sch_EntryCanopy", (27.5, SY1 + 1.25, Z1 + 2.85), (5.6, 2.6, 0.26), m_cream, col_f1, ink=0.035)
    for px_c in (25.0, 30.0):
        make_cyl(f"Sch_PortCol_{int(px_c)}", (px_c, SY1 + 2.35, Z1 + 1.40), 0.14, 2.8, m_cream, col_f1, segs=12, ink=0.02)
    make_box("Sch_PortStep", (27.5, SY1 + 0.9, 0.12), (5.2, 2.0, 0.22), m_cream, col_f1, ink=0.025)

    # Interior Partitions separating Hallway (Y = -31.7), Nurse's Office (X = 14.2..24.4), Lobby (24.4..28.0) & Classroom (28.0..40.8)!
    # Corridor Wall at Y = -31.7: Nurse door [6.0..7.3], Lobby open [10.4..14.0], HEAVY VAULT CLASSROOM DOOR [15.4..16.8]!
    add_wall_with_openings("Sch_CorrWall", (SX0 + 0.26, -31.7), (SX1 - 0.26, -31.7), Z1, H_FL, 0.20, m_cream, col_f1,
                           openings=[(6.0, 7.3, 0.0, 2.25), (10.4, 14.0, 0.0, 2.65), (15.4, 16.8, 0.0, 2.30)])
    # Classroom West Back Wall (X = 28.0, Y = -39.3..-31.7) & Nurse East Wall (X = 24.4)
    make_box("Sch_Class_WestWall", (28.0, -35.5, Z1 + H_FL * 0.5), (0.20, 7.6, H_FL), m_cream, col_f1)
    make_box("Sch_Nurse_EastWall", (24.4, -35.5, Z1 + H_FL * 0.5), (0.20, 7.6, H_FL), m_white, col_f1)

    # ---- A2) HERO & SAMI'S EXACT CLASSROOM (X = 28.1..40.7, Y = -39.3..-31.8, Z = 0.22) ----
    # Cream upper wall + Peach Wainscoting + Mustard Trim Rail around Classroom walls!
    for tag, wc, ws in [
        ("E", (40.70, -35.5, Z1 + 0.58), (0.06, 7.5, 1.16)),
        ("W", (28.12, -35.5, Z1 + 0.58), (0.06, 7.5, 1.16)),
        ("N1",(29.00, -31.82, Z1 + 0.58), (1.7, 0.06, 1.16)),
        ("N2",(36.00, -31.82, Z1 + 0.58), (9.4, 0.06, 1.16)),
    ]:
        make_box(f"Cls_Wains_{tag}", wc, ws, m_peach, col_f1)
        make_box(f"Cls_Rail_{tag}",  (wc[0], wc[1], Z1 + 1.18), (ws[0] + 0.03, ws[1] + 0.03, 0.09), m_must, col_f1)
    # Interior Cream Wall above wainscoting on East Wall
    make_box("Cls_EastUpper", (40.72, -35.5, Z1 + 2.25), (0.05, 7.5, 2.08), m_cream, col_f1)

    # Large Green Chalkboard w/ Chalk Math Equations on East Wall (X = 40.62, Y = -35.5)!
    make_box("Cls_BoardFrame", (40.66, -35.5, Z1 + 1.72), (0.08, 4.65, 1.52), m_wood, col_f1, ink=0.018)
    make_uv_panel("Cls_Chalkboard", (40.60, -35.5, Z1 + 1.72), 4.45, 1.36, tex_mats["chalkboard"], col_f1, rot_deg=(0, 0, -90))
    make_box("Cls_ChalkTray",  (40.54, -35.5, Z1 + 0.96), (0.18, 4.55, 0.06), m_wood, col_f1, ink=0.012)
    # Round Classroom Wall Clock above Chalkboard!
    make_cyl("Cls_WallClock",  (40.62, -35.5, Z1 + 2.86), 0.34, 0.06, tex_mats["sun_clock"], col_f1, segs=22, rot_deg=(0, 90, 0), ink=0.015)

    # Teacher Podium & Desk (X = 38.6, Y = -35.5) facing West toward the Students!
    make_box("Cls_TeachDesk",  (38.6, -35.5, Z1 + 0.42), (0.88, 1.75, 0.80), m_wood, col_f1, ink=0.02, bevel=0.02)
    make_box("Cls_TeachChair", (39.3, -35.5, Z1 + 0.48), (0.50, 0.50, 0.92), m_teal, col_f1, ink=0.018, bevel=0.02)

    # 3x3 Grid of Exact Yellow-Top / Teal-Frame Student Desks & Matching Chairs (Facing East Chalkboard!)
    # Back Row (X = 30.8) = Hero & Sami's iconic "two chairs at the very back"!
    for ri, dx_s in enumerate((36.2, 33.5, 30.8)):
        for ci, dy_s in enumerate((-33.4, -35.5, -37.6)):
            # Leave middle back-row slot open so ONLY Hero & Sami's 2 desks/chairs sit at the back ([00:04:40]!)
            if ri == 2 and ci == 1:
                continue
            tag = f"{ri}_{ci}"
            make_box(f"Cls_DeskTop_{tag}", (dx_s, dy_s, Z1 + 0.74), (0.68, 1.25, 0.055), m_desk_y, col_f1, ink=0.016, bevel=0.012)
            make_box(f"Cls_DeskBox_{tag}", (dx_s, dy_s, Z1 + 0.62), (0.58, 1.12, 0.16), m_teal, col_f1, ink=0.012)
            for lx in (-0.28, 0.28):
                for ly in (-0.54, 0.54):
                    make_cyl(f"Cls_DLeg_{tag}_{int(lx*10)}_{int(ly*10)}", (dx_s + lx, dy_s + ly, Z1 + 0.36), 0.024, 0.72, m_teal, col_f1, segs=6)
            # Matching Teal-Frame Student Chair (on West side of desk facing East!)
            make_box(f"Cls_ChSeat_{tag}", (dx_s - 0.52, dy_s, Z1 + 0.45), (0.44, 0.44, 0.045), m_desk_y, col_f1, ink=0.014)
            make_box(f"Cls_ChBack_{tag}", (dx_s - 0.72, dy_s, Z1 + 0.70), (0.045, 0.44, 0.42), m_desk_y, col_f1, ink=0.014)
            for lx in (-0.18, 0.18):
                for ly in (-0.18, 0.18):
                    make_cyl(f"Cls_CLeg_{tag}_{int(lx*10)}_{int(ly*10)}", (dx_s - 0.52 + lx, dy_s + ly, Z1 + 0.22), 0.020, 0.44, m_teal, col_f1, segs=6)

    # Large Colorful SPACE & PLANETS MURAL on the West Back Wall (X = 28.18, Y = -35.5)!
    make_box("Cls_MuralFrm", (28.14, -35.5, Z1 + 2.02), (0.06, 4.95, 1.72), m_wood, col_f1, ink=0.015)
    make_uv_panel("Cls_SpaceMural", (28.20, -35.5, Z1 + 2.02), 4.80, 1.58, tex_mats["space_mural"], col_f1, rot_deg=(0, 0, 90))

    # Tall Classroom South Windows w/ Cream Frames
    for wx_c in (32.4, 37.1):
        make_box(f"Cls_SWinT_{int(wx_c)}", (wx_c, SY0 + 0.13, Z1 + 2.65), (3.9, 0.28, 0.10), m_cream, col_f1, ink=0.015)
        make_box(f"Cls_SWinB_{int(wx_c)}", (wx_c, SY0 + 0.13, Z1 + 0.85), (3.9, 0.32, 0.10), m_cream, col_f1, ink=0.015)
        make_box(f"Cls_SWinG_{int(wx_c)}", (wx_c, SY0 + 0.13, Z1 + 1.75), (3.8, 0.05, 1.76), m_glass, col_f1)

    # ---- A3) LOCKER HALLWAY + HEAVY RIVETED VAULT CLASSROOM DOOR (Y = -31.7..-28.6)! ----
    # Rows of Purple, Orange & Yellow Student Lockers along the North & South Corridor Walls!
    lck_mats = [m_purp, m_orng, m_yell]
    for li in range(12):
        lx = 32.0 + li * 0.68
        lm = lck_mats[li % 3]
        make_box(f"Hall_Locker_{li}", (lx, -31.32, Z1 + 0.96), (0.62, 0.50, 1.92), lm, col_f1, ink=0.018)
        make_box(f"Hall_LckVent_{li}", (lx, -31.05, Z1 + 1.62), (0.38, 0.04, 0.24), m_steel, col_f1)
        make_box(f"Hall_LckHdl_{li}",  (lx + 0.18, -31.05, Z1 + 1.05), (0.06, 0.06, 0.20), m_white, col_f1)
    # West side corridor lockers (near Nurse's Office!)
    for li in range(6):
        lx = 15.2 + li * 0.68
        make_box(f"Hall_LockerW_{li}", (lx, -31.32, Z1 + 0.96), (0.62, 0.50, 1.92), lck_mats[(li + 1) % 3], col_f1, ink=0.018)

    # ICONIC HEAVY RIVETED STEEL VAULT CLASSROOM DOOR ([00:04:01]!) at X = 30.1, Y = -31.7!
    vx, vy = 30.1, -31.70
    make_box("Vault_DoorFrame", (vx, vy, Z1 + 1.18), (1.56, 0.28, 2.36), m_steel, col_f1, ink=0.02)
    make_box("Vault_DoorSlab",  (vx, vy, Z1 + 1.15), (1.36, 0.20, 2.26), m_vault, col_f1, ink=0.022)
    # Small square viewing window + heavy steel handle + perimeter bolts/rivets!
    make_box("Vault_WinFrame",  (vx, vy, Z1 + 1.68), (0.48, 0.24, 0.48), m_steel, col_f1, ink=0.012)
    make_box("Vault_WinGlass",  (vx, vy, Z1 + 1.68), (0.36, 0.26, 0.36), m_glass, col_f1)
    make_box("Vault_Handle",    (vx + 0.44, vy + 0.14, Z1 + 1.06), (0.24, 0.12, 0.08), m_steel, col_f1, ink=0.012)
    for rx_b in (-0.54, 0.54):
        for rz_b in (0.25, 0.85, 1.45, 2.05):
            make_cyl(f"Vault_Rivet_{int(rx_b*10)}_{int(rz_b*10)}", (vx + rx_b, vy + 0.11, Z1 + rz_b), 0.04, 0.05, m_steel, col_f1, segs=8, rot_deg=(90, 0, 0))

    # ---- A4) SCHOOL NURSE'S OFFICE (X = 14.3..24.3, Y = -39.3..-31.8, Z = 0.22) ----
    # Pale-blue square wall tiles with red hearts lining Nurse's Office!
    make_box("Nurse_TileW_E", (24.28, -35.5, Z1 + H_FL * 0.5), (0.05, 7.4, H_FL), tex_mats["nurse_tiles"], col_f1, tile_w=1.6, tile_h=1.6)
    make_box("Nurse_TileW_N", (19.3, -31.82, Z1 + H_FL * 0.5), (9.8, 0.05, H_FL), tex_mats["nurse_tiles"], col_f1, tile_w=1.6, tile_h=1.6)
    # Exam Bed (South-West corner X = 16.0, Y = -37.8) + Folding Teal Privacy Screen!
    make_box("Nurse_BedFrame", (16.0, -37.8, Z1 + 0.40), (1.15, 2.15, 0.42), m_white, col_f1, ink=0.018, bevel=0.02)
    make_box("Nurse_BedMatt",  (16.0, -37.8, Z1 + 0.68), (1.08, 2.05, 0.24), m_bed_b, col_f1, ink=0.016, bevel=0.04)
    make_box("Nurse_Pillow",   (16.0, -38.55, Z1 + 0.86), (0.72, 0.36, 0.16), m_white, col_f1, ink=0.012, bevel=0.04)
    for si, (sx_sc, sy_sc, yaw_sc) in enumerate([(17.6, -37.4, 15), (17.6, -36.5, -18), (17.6, -35.6, 15)]):
        make_box(f"Nurse_Screen_{si}", (sx_sc, sy_sc, Z1 + 0.96), (0.06, 0.86, 1.88), m_teal, col_f1, rot_deg=(0, 0, yaw_sc), ink=0.015)
    # Nurse Wooden Desk + Yellow Lamp + Chair (East side X = 22.4, Y = -35.0)
    make_box("Nurse_Desk",  (22.4, -35.0, Z1 + 0.40), (1.10, 1.85, 0.78), m_wood, col_f1, ink=0.018, bevel=0.02)
    make_box("Nurse_Chair", (23.2, -35.0, Z1 + 0.48), (0.50, 0.50, 0.92), m_teal, col_f1, ink=0.016)
    make_cyl("Nurse_LampB", (22.3, -34.35, Z1 + 0.82), 0.10, 0.05, m_yell, col_f1, segs=12, ink=0.01)
    make_cyl("Nurse_LampS", (22.3, -34.35, Z1 + 1.12), 0.14, 0.22, m_yell, col_f1, segs=14, r2=0.06, ink=0.012)
    # Teal Medicine Cabinet w/ Red Cross + Eye-Chart Poster + Cartoon Anatomy Skeleton Stand!
    make_box("Nurse_MedCab",  (24.0, -33.2, Z1 + 1.48), (0.45, 1.05, 1.35), m_teal, col_f1, ink=0.018)
    make_box("Nurse_CrossV",  (23.75, -33.2, Z1 + 1.56), (0.05, 0.14, 0.48), m_red, col_f1)
    make_box("Nurse_CrossH",  (23.75, -33.2, Z1 + 1.56), (0.05, 0.48, 0.14), m_red, col_f1)
    make_uv_panel("Nurse_EyeChart", (24.22, -36.8, Z1 + 1.65), 0.74, 1.06, tex_mats["eye_chart"], col_f1, rot_deg=(0, 0, -90))
    # Stylized Cartoon Skeleton Stand (X = 19.6, Y = -32.3)!
    make_cyl("Skel_Base",  (19.6, -32.3, Z1 + 0.04), 0.28, 0.06, m_steel, col_f1, segs=14)
    make_cyl("Skel_Pole",  (19.6, -32.3, Z1 + 0.90), 0.025, 1.72, m_steel, col_f1, segs=8)
    make_cyl("Skel_Skull", (19.6, -32.3, Z1 + 1.68), 0.15, 0.26, m_white, col_f1, segs=12, ink=0.012)
    make_box("Skel_Ribs",  (19.6, -32.3, Z1 + 1.24), (0.34, 0.18, 0.42), m_white, col_f1, ink=0.012, bevel=0.04)
    for lx_s in (-0.11, 0.11):
        make_cyl(f"Skel_Leg_{int(lx_s*100)}", (19.6 + lx_s, -32.3, Z1 + 0.56), 0.035, 0.82, m_white, col_f1, segs=8, ink=0.01)

    # Balanced Warm Interior Point Lights (48W -> Zero blown-out white floors!)
    for l_nm, l_loc in [("Sch_Light_Class", (34.5, -35.5, Z1 + 2.95)),
                        ("Sch_Light_Hall",  (30.5, -30.1, Z1 + 2.95)),
                        ("Sch_Light_Nurse", (19.2, -35.5, Z1 + 2.95))]:
        ld = bpy.data.lights.new(l_nm, 'POINT'); ld.energy = 48.0; ld.color = (1.0, 0.96, 0.88); ld.shadow_soft_size = 0.7
        lo = bpy.data.objects.new(l_nm, ld); lo.location = l_loc; col_f1.objects.link(lo)

    # ---- A5) FLOORS 2, 3, 4 + GLOWING YELLOW STAIRWELL TOWER + SUN CLOCK + TV ANTENNA (`School_UpperFloors_Roof`) ----
    # Blue-grey classroom ceiling slab + wooden cross-beams hidden cleanly with upper floors!
    make_box("Sch_F1_Ceil", (SCX, SCY, Z1 + H_FL + 0.06), (27.2, 11.2, 0.16), m_beam_b, col_upper)
    for bi in range(4):
        make_box(f"Cls_CeilBeam_{bi}", (29.8 + bi * 3.1, -35.5, Z1 + H_FL - 0.12), (0.24, 7.4, 0.24), m_wood, col_upper, ink=0.012)

    shutt_mats = [m_coral, m_teal, m_yell]
    for fl in (1, 2, 3):
        zf = Z1 + fl * H_FL
        # Cream floor cornice band + Terracotta/Cream alternating architectural massing!
        make_box(f"Sch_Cornice_{fl}", (SCX, SCY, zf + 0.08), (27.6, 11.6, 0.26), m_cream, col_upper, ink=0.04)
        fl_m = m_cream if fl == 2 else m_terra
        make_box(f"Sch_Body_{fl}", (SCX, SCY, zf + H_FL * 0.5), (27.0, 11.0, H_FL - 0.08), fl_m, col_upper, ink=0.065)
        # Shuttered Windows w/ Flower Boxes along North Courtyard & South Street faces!
        for wi, wx_w in enumerate((17.2, 21.6, 33.4, 37.8)):
            sm = shutt_mats[(wi + fl) % 3]
            for wy_w, s_out in ((SY1 + 0.04, +1.0), (SY0 - 0.04, -1.0)):
                make_box(f"Sch_WinF_{fl}_{wi}_{int(s_out+2)}", (wx_w, wy_w, zf + 1.65), (2.45, 0.14, 1.75), m_cream, col_upper, ink=0.02)
                make_box(f"Sch_WinG_{fl}_{wi}_{int(s_out+2)}", (wx_w, wy_w + s_out * 0.04, zf + 1.65), (2.15, 0.06, 1.48), m_glass, col_upper)
                # Colorful Coral / Teal / Yellow Shutters + Flower Box!
                for sgn_s in (-1.0, 1.0):
                    make_box(f"Sch_Shut_{fl}_{wi}_{int(s_out+2)}_{int(sgn_s+2)}",
                             (wx_w + sgn_s * 1.48, wy_w + s_out * 0.04, zf + 1.65), (0.54, 0.08, 1.68), sm, col_upper, ink=0.015)
                if s_out > 0:
                    make_box(f"Sch_FBox_{fl}_{wi}", (wx_w, wy_w + 0.24, zf + 0.72), (2.20, 0.34, 0.28), m_wood, col_upper, ink=0.015)
                    make_box(f"Sch_Flwr_{fl}_{wi}", (wx_w, wy_w + 0.24, zf + 0.94), (2.05, 0.26, 0.22), m_green, col_upper, ink=0.012)

    # ICONIC CENTRAL GLOWING YELLOW-GRID STAIRWELL TOWER + GIANT ROUND BLUE/YELLOW SUN CLOCK (X = 27.5, Y = -28.0)!
    Z_ROOF = Z1 + 4 * H_FL  # 13.42m!
    make_box("Sch_StairTower",  (27.5, SY1 + 0.55, Z1 + 2.0 + (Z_ROOF - Z1) * 0.5), (5.4, 2.2, Z_ROOF - Z1 + 2.6),
             m_cream, col_upper, ink=0.055)
    make_box("Sch_StairYellow", (27.5, SY1 + 1.66, Z1 + 2.4 + (Z_ROOF - Z1 - 2.2) * 0.5), (4.2, 0.12, Z_ROOF - Z1 - 1.8),
             tex_mats["stair_yellow"], col_upper, ink=0.025, tile_w=2.2, tile_h=2.8)
    # Giant Round Blue-and-Yellow Sun Clock crowning the Stairwell Tower (Z = 15.1m!)
    make_cyl("Sch_SunClockRim",  (27.5, SY1 + 1.72, Z_ROOF + 1.55), 1.68, 0.24, m_yell, col_upper, segs=32, rot_deg=(90, 0, 0), ink=0.04)
    make_cyl("Sch_SunClockFace", (27.5, SY1 + 1.86, Z_ROOF + 1.55), 1.56, 0.06, tex_mats["sun_clock"], col_upper, segs=32, rot_deg=(90, 0, 0))

    # Decorated Flat School Roof: Parapet, 3 Solar Panel Rows, Wooden Water Tower, Red Access Hut & ICONIC TV ANTENNA!
    make_box("Sch_RoofParapet", (SCX, SCY, Z_ROOF + 0.36), (27.5, 11.5, 0.72), m_cream, col_upper, ink=0.045, top_mat=m_terra)
    for si in range(3):
        make_box(f"Sch_RoofSolar_{si}", (18.5 + si * 2.8, -34.2, Z_ROOF + 1.15), (2.2, 4.2, 0.14), m_solar, col_upper, rot_deg=(20, 0, 0), ink=0.03)
    make_box("Sch_RoofHut",  (33.5, -35.8, Z_ROOF + 1.85), (3.2, 2.8, 2.3), m_cream, col_upper, ink=0.04)
    make_box("Sch_RoofHCap", (33.5, -35.8, Z_ROOF + 3.15), (3.6, 3.2, 0.42), m_red, col_upper, ink=0.035)
    # Wooden Water Tower on East Roof
    for lx in (-0.75, 0.75):
        for ly in (-0.75, 0.75):
            make_box(f"Sch_WLeg_{int(lx*10)}_{int(ly*10)}", (38.2 + lx, -35.5 + ly, Z_ROOF + 1.3), (0.22, 0.22, 1.5), m_steel, col_upper)
    make_cyl("Sch_WTank", (38.2, -35.5, Z_ROOF + 3.0), 1.35, 2.1, m_wood, col_upper, segs=14, ink=0.04)
    make_cyl("Sch_WCap",  (38.2, -35.5, Z_ROOF + 4.55), 1.55, 1.0, m_red, col_upper, segs=14, r2=0.08, ink=0.035)
    # ICONIC ROOFTOP TV ANTENNA overhanging North Edge above 4th-Floor Classroom Window ([00:01:34]!)
    ax_t, ay_t = 35.5, SY1 + 0.15
    make_cyl("Sch_AntMast",  (ax_t, ay_t, Z_ROOF + 2.2), 0.06, 3.6, m_steel, col_upper, segs=8, ink=0.015)
    make_cyl("Sch_AntBoom",  (ax_t, ay_t + 0.85, Z_ROOF + 3.6), 0.04, 2.2, m_steel, col_upper, segs=8, rot_deg=(90, 0, 0), ink=0.012)
    for ki, dy_e in enumerate((0.4, 0.95, 1.50, 1.90)):
        make_cyl(f"Sch_AntCross_{ki}", (ax_t, ay_t + dy_e, Z_ROOF + 3.6), 0.025, 1.65 - ki * 0.22, m_steel, col_upper, segs=6, rot_deg=(0, 90, 0))

    # ==========================================================================
    # B) COURTYARD PLAZA (TARGET CIRCLE + 1-9 HOPSCOTCH) & EAST SPORTS COURTS!
    # ==========================================================================
    # 1) Giant Painted Red/Orange/White Concentric Target Circle (Right in front of School Entrance!)
    make_cyl("Yard_TargetCircle", (27.5, -21.8, 0.175), 4.4, 0.03, tex_mats["yard_target"], col_yard, segs=36, ink=0.02)

    # 2) Colorful 1–9 Hopscotch Grid (West Courtyard: X = 17.8, Y = -22.5!)
    hop_cols = [m_coral, m_yell, m_teal, m_purp, m_orng]
    hop_squares = [
        (0.0, 0.0), (0.0, 0.95), (0.0, 1.90), (-0.48, 2.85), (0.48, 2.85),
        (0.0, 3.80), (-0.48, 4.75), (0.48, 4.75), (0.0, 5.70),
    ]
    for hi, (hx_o, hy_o) in enumerate(hop_squares):
        make_box(f"Yard_Hop_{hi+1}", (17.8 + hx_o, -25.2 + hy_o, 0.175), (0.86, 0.86, 0.03), hop_cols[hi % 5], col_yard, ink=0.015)

    # School Flagpole + Benches in Courtyard!
    make_cyl("Yard_Flagpole", (21.5, -26.4, 4.2), 0.08, 8.0, m_white, col_yard, segs=10, ink=0.02)
    make_box("Yard_Flag",     (22.4, -26.4, 7.6), (1.75, 0.08, 1.05), m_teal, col_yard, ink=0.02)
    for bi, (bx_b, by_b) in enumerate([(16.0, -17.4), (24.0, -17.4), (34.5, -17.4)]):
        make_box(f"Yard_BenchS_{bi}", (bx_b, by_b, 0.56), (2.0, 0.52, 0.08), m_wood, col_yard, ink=0.018)
        make_box(f"Yard_BenchB_{bi}", (bx_b, by_b + 0.22, 0.88), (2.0, 0.08, 0.42), m_wood, col_yard, ink=0.016)
        for lx in (-0.8, 0.8):
            make_box(f"Yard_BenchL_{bi}_{int(lx*10)}", (bx_b + lx, by_b, 0.34), (0.08, 0.48, 0.44), m_steel, col_yard)

    # 3) Orange/Red Painted Basketball Court (East-North Yard: X = 48.8, Y = -21.8, 12.6m x 9.6m!)
    bx_c, by_c = 48.8, -21.8
    make_box("Yard_BballPad",   (bx_c, by_c, 0.175), (12.6, 9.6, 0.03), m_court, col_yard, ink=0.025)
    make_box("Yard_BballKey",   (bx_c + 4.1, by_c, 0.188), (4.2, 3.8, 0.018), m_key_t, col_yard)
    for ly_l in (-4.6, 4.6):
        make_box(f"Yard_BbLineH_{int(ly_l)}", (bx_c, by_c + ly_l, 0.195), (12.2, 0.12, 0.014), m_white, col_yard)
    for lx_l in (-6.1, 0.0, 6.1):
        make_box(f"Yard_BbLineV_{int(lx_l)}", (bx_c + lx_l, by_c, 0.195), (0.12, 9.2, 0.014), m_white, col_yard)
    # Basketball Hoop (3.05m rim!)
    hx_h = bx_c + 6.4
    make_cyl("Yard_HoopPost", (hx_h, by_c, 1.85), 0.10, 3.4, m_steel, col_yard, segs=10, ink=0.02)
    make_box("Yard_HoopArm",  (hx_h - 0.55, by_c, 3.28), (1.1, 0.14, 0.14), m_steel, col_yard)
    make_box("Yard_Backbrd",  (hx_h - 1.05, by_c, 3.38), (0.08, 1.80, 1.10), m_white, col_yard, ink=0.02)
    make_box("Yard_Rim",      (hx_h - 1.38, by_c, 3.08), (0.48, 0.48, 0.06), m_red, col_yard, ink=0.012)

    # 4) Lush Green Mini-Soccer Pitch (East-South Yard: X = 48.8, Y = -33.8, 12.6m x 10.6m!) w/ White Goals!
    fx_s, fy_s = 48.8, -33.8
    make_box("Yard_SoccerPad", (fx_s, fy_s, 0.175), (12.6, 10.6, 0.03), m_turf, col_yard, ink=0.025)
    for ly_l in (-5.0, 0.0, 5.0):
        make_box(f"Yard_ScLineH_{int(ly_l)}", (fx_s, fy_s + ly_l, 0.192), (12.2, 0.12, 0.014), m_white, col_yard)
    for lx_l in (-6.1, 6.1):
        make_box(f"Yard_ScLineV_{int(lx_l)}", (fx_s + lx_l, fy_s, 0.192), (0.12, 10.0, 0.014), m_white, col_yard)
    for sgn_g in (-1.0, 1.0):
        gy_g = fy_s + sgn_g * 5.0
        make_cyl(f"Yard_GoalP1_{int(sgn_g+2)}", (fx_s - 1.7, gy_g, 1.18), 0.055, 2.1, m_white, col_yard, segs=8, ink=0.012)
        make_cyl(f"Yard_GoalP2_{int(sgn_g+2)}", (fx_s + 1.7, gy_g, 1.18), 0.055, 2.1, m_white, col_yard, segs=8, ink=0.012)
        make_box(f"Yard_GoalBar_{int(sgn_g+2)}", (fx_s, gy_g, 2.22), (3.5, 0.10, 0.10), m_white, col_yard, ink=0.012)
        make_box(f"Yard_GoalNet_{int(sgn_g+2)}", (fx_s, gy_g + sgn_g * 0.45, 1.18), (3.35, 0.85, 2.0), m_glass, col_yard)

    # Reuse Part 1's Rounded 3-Puff Storybook Trees along Courtyard Perimeter!
    t_green = bpy.data.objects.get("Proto_ATPTree_Green")
    t_pink  = bpy.data.objects.get("Proto_ATPTree_Pink")
    t_g_ink = bpy.data.objects.get("Proto_ATPTree_Green_Ink")
    t_p_ink = bpy.data.objects.get("Proto_ATPTree_Pink_Ink")
    if t_green and t_g_ink:
        for ti, (tx, ty, is_pk) in enumerate([(14.8, -17.6, True), (39.5, -17.6, False), (54.5, -17.4, True), (54.5, -28.0, False), (14.8, -26.8, False)]):
            md = t_pink.data if (is_pk and t_pink) else t_green.data
            id_m = t_p_ink.data if (is_pk and t_p_ink) else t_g_ink.data
            o = bpy.data.objects.new(f"Yard_Tree_{ti}", md); oi = bpy.data.objects.new(f"Yard_Tree_{ti}_Ink", id_m)
            for obj in (o, oi):
                obj.location = (tx, ty, 0.16); obj.rotation_euler = (0, 0, math.radians(ti * 52)); obj.scale = (0.95, 0.95, 0.95)
                col_yard.objects.link(obj)
            oi.visible_shadow = False

    slog("[PASS SCHOOL CAMPUS] Built 4-story school, sun clock, classroom, locker hallway, vault door, nurse's office & courtyard.")
    return root_col, col_yard, col_f1, col_upper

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

def render_part3_qas(out_dir, hero_blend, col_upper):
    sc = configure_fast_qa(720, 405, samples=3)
    cam = bpy.data.objects.new("P3_QACam", bpy.data.cameras.new("P3_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    col_h = get_col("QA_P3_TempHero")
    Z1 = 0.22
    h_yard  = append_hero_at(hero_blend, (27.5, -21.8, 0.19),   10.0, col_h)
    h_cls   = append_hero_at(hero_blend, (31.5, -33.6, Z1),    -75.0, col_h)
    h_hall  = append_hero_at(hero_blend, (30.1, -30.2, Z1),    180.0, col_h)
    h_nurse = append_hero_at(hero_blend, (20.4, -35.2, Z1),    -80.0, col_h)

    # SHEET 1: 4-STORY SCHOOL EXTERIOR, COURTYARD, HERO-TO-SCHOOL VIEW & COMPLETE ISLAND CITY!
    ext_panels = []
    # TL: 4-Story School Exterior (Glowing Yellow Stairwell, Giant Sun Clock, Colorful Shutters & Target Courtyard!)
    aim_cam(cam, (16.5, -7.5, 11.5), (30.5, -31.5, 6.2), lens=26.0)
    p1 = os.path.join(out_dir, "_p3_sch_ext.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); ext_panels.append(p1)

    # TR: Courtyard Target Circle, 1-9 Hopscotch, Orange Basketball Court & Green Soccer Pitch!
    aim_cam(cam, (26.0, -5.0, 22.0), (36.5, -27.5, 1.5), lens=24.0)
    p2 = os.path.join(out_dir, "_p3_courtyard.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); ext_panels.append(p2)

    # BL: Main Avenue Panorama showing Hero's Apartment (Left) AND 4-Story School Campus (Right) together!
    aim_cam(cam, (0.0, -68.0, 34.0), (6.0, -24.0, 6.0), lens=22.0)
    p3 = os.path.join(out_dir, "_p3_hero_school_ave.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); ext_panels.append(p3)

    # BR: Complete 100% Finished Island City Aerial Overview!
    aim_cam(cam, (-245.0, -255.0, 215.0), (0.0, 18.0, 14.0), lens=24.0)
    p4 = os.path.join(out_dir, "_p3_complete_city.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); ext_panels.append(p4)

    stitch_grid_png(ext_panels, cols=2, out_png=os.path.join(out_dir, "atp_p3_school_courtyard_qa.png"))
    slog("[QA RENDERED] atp_p3_school_courtyard_qa.png")

    # SHEET 2: ALL WALK-IN SCHOOL INTERIORS (Hide Upper Floors & Roof cleanly!)
    col_upper.hide_render = True
    int_panels = []

    # TL: Classroom Front View (Chalkboard w/ Equations, Teacher Desk, 3x3 Yellow/Teal Desks & 1.74m Hero!)
    aim_cam(cam, (29.2, -37.2, Z1 + 2.35), (39.5, -35.0, Z1 + 1.15), lens=22.0)
    i1 = os.path.join(out_dir, "_p3_cls_front.png"); sc.render.filepath = i1; bpy.ops.render.render(write_still=True); int_panels.append(i1)

    # TR: Classroom Back View (Space/Planets Mural & Back-Row 2 Desks for Hero & Sami!)
    aim_cam(cam, (38.8, -33.2, Z1 + 2.25), (28.5, -35.6, Z1 + 1.25), lens=22.0)
    i2 = os.path.join(out_dir, "_p3_cls_back.png"); sc.render.filepath = i2; bpy.ops.render.render(write_still=True); int_panels.append(i2)

    # BL: Locker Hallway (Checkerboard Floor, Purple/Orange/Yellow Lockers, Heavy Riveted Vault Door & Hero!)
    aim_cam(cam, (37.2, -29.8, Z1 + 2.15), (29.8, -31.5, Z1 + 1.15), lens=22.0)
    i3 = os.path.join(out_dir, "_p3_lockers.png"); sc.render.filepath = i3; bpy.ops.render.render(write_still=True); int_panels.append(i3)

    # BR: School Nurse's Office (Heart-Motif Blue Tiles, Exam Bed, Privacy Screen, Eye Chart, Skeleton & Desk!)
    aim_cam(cam, (15.4, -33.0, Z1 + 2.30), (23.6, -36.2, Z1 + 1.05), lens=21.0)
    i4 = os.path.join(out_dir, "_p3_nurse.png"); sc.render.filepath = i4; bpy.ops.render.render(write_still=True); int_panels.append(i4)

    stitch_grid_png(int_panels, cols=2, out_png=os.path.join(out_dir, "atp_p3_school_interiors_qa.png"))
    slog("[QA RENDERED] atp_p3_school_interiors_qa.png")

    col_upper.hide_render = False
    for o in h_yard + h_cls + h_hall + h_nurse:
        if o and o.name in bpy.data.objects: bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    tex_dir = os.path.join(out_dir, "_tex")

    p2_blend   = os.path.join(in_dir, "stryga_atp_city_p2_final.blend")
    hero_blend = os.path.join(in_dir, "hero_main_v4.blend")

    bpy.ops.wm.open_mainfile(filepath=p2_blend)
    polish_part2_hero_apartment()
    tex_mats = bake_school_textures(tex_dir)
    root_col, col_yard, col_f1, col_upper = build_atp_school_campus(tex_mats)

    render_part3_qas(out_dir, hero_blend, col_upper)

    # Restore full GPU-ready 24-sample EEVEE settings & Archive FINAL MASTER .blend!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    master_blend = os.path.join(out_dir, "stryga_atp_city_master_v1.blend")
    bpy.ops.wm.save_as_mainfile(filepath=master_blend, compress=True)
    slog(f"[SAVED MASTER BLEND] stryga_atp_city_master_v1.blend ({os.path.getsize(master_blend)/1024/1024:.2f} MB)")

    # 1) Export COMPLETE 100% FINISHED ISLAND CITY .GLB (excluding hidden prototype stashes!)
    hidden_cols = {bpy.data.collections.get("_ATP_Prototypes"), bpy.data.collections.get("_ATP_P2_Prototypes")}
    bpy.ops.object.select_all(action='DESELECT')
    for o in bpy.data.objects:
        if o.type != 'MESH': continue
        if any(c in hidden_cols for c in o.users_collection): continue
        o.select_set(True)
    master_glb = os.path.join(out_dir, "stryga_atp_city_master_v1.glb")
    bpy.ops.export_scene.gltf(
        filepath=master_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED FULL MASTER CITY GLB] stryga_atp_city_master_v1.glb ({os.path.getsize(master_glb)/1024/1024:.2f} MB)")

    # 2) Export STANDALONE CUTAWAY SCHOOL CAMPUS & INTERIORS .GLB (easy interior inspection on tablet!)
    bpy.ops.object.select_all(action='DESELECT')
    for c in (col_yard, col_f1):
        for o in c.objects:
            if o.type == 'MESH': o.select_set(True)
    school_glb = os.path.join(out_dir, "school_campus_p3_closeup.glb")
    bpy.ops.export_scene.gltf(
        filepath=school_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED SCHOOL CLOSEUP GLB] school_campus_p3_closeup.glb ({os.path.getsize(school_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_p3_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
