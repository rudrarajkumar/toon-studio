import bpy
import bmesh
import math
import os
import sys
import random
import zipfile
import numpy as np
from mathutils import Vector, Matrix

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import weather_engine_v1 as weather

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def srgb(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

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
    bsdf.inputs["Base Color"].default_value = (srgb(0.11), srgb(0.10), srgb(0.18), 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "use_backface_culling_shadow"):
        m.use_backface_culling_shadow = True
    return m

def make_toon_mat(name, rgb, rough=0.82, spec=0.14, metal=0.0, coat=0.0, alpha=1.0, emit_rgb=None, emit_str=0.0):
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
        bsdf.inputs["Coat Roughness"].default_value = 0.14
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

# ==============================================================================
# 1. METRIC UV-MAPPED PRIMITIVES (GUARANTEES SHARP WINDOWS ON EVERY STRUCTURE!)
# ==============================================================================
def add_ink_hull_from_mesh(base_obj, thick, col):
    """Creates a clean inverted-hull ink outline shell that never casts shadow blotches."""
    me = base_obj.data.copy()
    me.name = f"{base_obj.name}_InkM"
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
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
    """Box with true metric wall UVs (u = horiz/tile_w, v = z/tile_h) + optional roof material!"""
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
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    if top_mat is not None:
        me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    if ink > 0.0:
        # Crisp uniform box hull (avoids diagonal normal skew on sharp cube corners)
        me_i = bpy.data.meshes.new(f"{name}_InkM")
        bmi = bmesh.new()
        bmesh.ops.create_cube(bmi, size=1.0)
        for v in bmi.verts:
            v.co = Vector((v.co.x * (sx + 2 * ink), v.co.y * (sy + 2 * ink), v.co.z * (sz + 2 * ink)))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces)
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i)
        bmi.free()
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy()
        oi.visible_shadow = False
        col.objects.link(oi)
    return o

def make_uv_taper(name, center_bot, bot_wh, top_wh, h, mat, col, rot_z=0.0, ink=0.0,
                  tile_w=14.0, tile_h=18.0, top_mat=None):
    """True continuous 4-sided tapered skyscraper frustum with metric wall UVs + matched tapered ink hull!"""
    bw, bd = bot_wh
    tw, td = top_wh
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    vb = [
        bm.verts.new((-bw * 0.5, -bd * 0.5, 0.0)),
        bm.verts.new(( bw * 0.5, -bd * 0.5, 0.0)),
        bm.verts.new(( bw * 0.5,  bd * 0.5, 0.0)),
        bm.verts.new((-bw * 0.5,  bd * 0.5, 0.0)),
    ]
    vt = [
        bm.verts.new((-tw * 0.5, -td * 0.5, h)),
        bm.verts.new(( tw * 0.5, -td * 0.5, h)),
        bm.verts.new(( tw * 0.5,  td * 0.5, h)),
        bm.verts.new((-tw * 0.5,  td * 0.5, h)),
    ]
    # 4 sloped side faces with clean non-distorted metric UVs
    spans = [bw, bd, bw, bd]
    for i in range(4):
        ni = (i + 1) % 4
        f = bm.faces.new((vb[i], vb[ni], vt[ni], vt[i]))
        f.material_index = 0
        u_span = spans[i] / tile_w
        v_span = h / tile_h
        f.loops[0][uv].uv = (0.0, 0.0)
        f.loops[1][uv].uv = (u_span, 0.0)
        f.loops[2][uv].uv = (u_span, v_span)
        f.loops[3][uv].uv = (0.0, v_span)
    ft = bm.faces.new((vt[0], vt[1], vt[2], vt[3]))
    ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops:
        lp[uv].uv = (0.5, 0.5)
    fb = bm.faces.new((vb[3], vb[2], vb[1], vb[0]))
    fb.material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    if top_mat is not None:
        me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center_bot)
    o.rotation_euler = (0.0, 0.0, math.radians(rot_z))
    col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM")
        bmi = bmesh.new()
        vbi = [bmi.verts.new(((-bw * 0.5 - ink if sx < 0 else bw * 0.5 + ink), (-bd * 0.5 - ink if sy < 0 else bd * 0.5 + ink), -ink))
               for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        vti = [bmi.verts.new(((-tw * 0.5 - ink if sx < 0 else tw * 0.5 + ink), (-td * 0.5 - ink if sy < 0 else td * 0.5 + ink), h + ink))
               for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for i in range(4):
            ni = (i + 1) % 4
            bmi.faces.new((vbi[i], vbi[ni], vti[ni], vti[i]))
        bmi.faces.new((vti[0], vti[1], vti[2], vti[3]))
        bmi.faces.new((vbi[3], vbi[2], vbi[1], vbi[0]))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces)
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i)
        bmi.free()
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy()
        oi.visible_shadow = False
        col.objects.link(oi)
    return o

def make_uv_cyl(name, center, r1, h, mat, col, segs=20, rot_deg=(0, 0, 0), r2=None,
                ink=0.0, smooth=False, tile_w=14.0, tile_h=16.0, top_mat=None, sx_scale=1.0, sy_scale=1.0):
    """Cylinder/Elliptical Tower with true cylindrical metric UVs (for striped & oval glass towers!)."""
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
        f.loops[0][uv].uv = (u0, 0.0); f.loops[1][uv].uv = (u1, 0.0)
        f.loops[2][uv].uv = (u1, v_tot); f.loops[3][uv].uv = (u0, v_tot)
    ft = bm.faces.new(rt)
    ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops:
        lp[uv].uv = (0.5, 0.5)
    fb = bm.faces.new(list(reversed(rb)))
    fb.material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        set_smooth(me)
    me.materials.append(mat)
    if top_mat is not None:
        me.materials.append(top_mat)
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
    bm.to_mesh(me)
    bm.free()
    if smooth:
        set_smooth(me)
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
        bmi.to_mesh(me_i)
        bmi.free()
        if smooth:
            set_smooth(me_i)
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = Vector(center)
        oi.visible_shadow = False
        col.objects.link(oi)
    return o

# ==============================================================================
# 2. STORYBOOK DAYLIGHT SKY + CRISP PROCEDURAL FACADE, WATER & BILLBOARD TEXTURES
# ==============================================================================
def setup_storybook_day_sky():
    """Exact A-ta-place luminous sunlit sky (cerulean zenith -> pastel cyan -> warm cream-peach horizon!)
       while preserving all 5 packed Poly Haven weather HDRIs for weather switching!"""
    sc = bpy.context.scene
    w = sc.world or bpy.data.worlds.new("ATP_StorybookWorld")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.name = "Weather_BG"
    bg.inputs["Strength"].default_value = 1.25

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -0.02
    mr.inputs["From Max"].default_value = 0.48
    mr.clamp = True

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = 'LINEAR'
    cr.elements[0].position = 0.00
    cr.elements[0].color = (srgb(0.99), srgb(0.94), srgb(0.84), 1.0)  # warm creamy sunlit horizon!
    cr.elements[1].position = 0.30
    cr.elements[1].color = (srgb(0.76), srgb(0.91), srgb(0.98), 1.0)  # bright pastel cyan!
    e2 = cr.elements.new(0.72)
    e2.color = (srgb(0.46), srgb(0.76), srgb(0.95), 1.0)              # vivid cartoon sky blue!
    e3 = cr.elements.new(1.00)
    e3.color = (srgb(0.32), srgb(0.62), srgb(0.90), 1.0)              # rich cerulean zenith!

    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out_n.inputs["Surface"])

    # Warm crisp comic-book sunlight matching 1000327594.jpg & 1000327597.jpg!
    sun = bpy.data.objects.get("Weather_KeySun")
    if sun is None:
        sd = bpy.data.lights.new("Weather_KeySun", 'SUN')
        sun = bpy.data.objects.new("Weather_KeySun", sd)
        bpy.context.collection.objects.link(sun)
    sun.data.energy = 2.65
    sun.data.color = (1.00, 0.96, 0.88)
    sun.data.angle = math.radians(1.2)
    sun.rotation_euler = (math.radians(42.0), math.radians(14.0), math.radians(-42.0))

def save_rgba_png(arr, path):
    h, w, _ = arr.shape
    img = bpy.data.images.new("_tmp_p", width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.clip(arr, 0.0, 1.0).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def make_tex_mat(name, png_path, rough=0.68, spec=0.22, emit_str=0.0, repeat=True):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(png_path, check_existing=False)
    im.pack()
    tex.image = im
    tex.extension = 'REPEAT' if repeat else 'CLIP'
    bsdf.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if emit_str > 0.0 and "Emission Color" in bsdf.inputs:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_str
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

def bake_facade_mat(tex_dir, name, wall_rgb, win_rgb, frame_rgb, cols=4, rows=5,
                    style="midrise", glow_prob=0.22):
    """Bakes sharp cartoon outlined architectural facades with diagonal sky sheen & warm lit rooms!"""
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, f"fac_{name}.png")
    W, H = 512, 512
    img = np.ones((H, W, 4), dtype=np.float32)
    img[:, :, :3] = np.array(wall_rgb, dtype=np.float32)
    ink = np.array([0.13, 0.12, 0.21], dtype=np.float32)
    win = np.array(win_rgb, dtype=np.float32)
    win_hi = np.clip(win + 0.20, 0.0, 1.0)
    win_dk = np.clip(win * 0.78, 0.0, 1.0)
    win_warm = np.array([1.00, 0.87, 0.54], dtype=np.float32)
    frm = np.array(frame_rgb, dtype=np.float32)
    rng = np.random.default_rng(abs(hash(name)) % (2**31))
    yy, xx = np.mgrid[0:H, 0:W]

    if style == "diagrid":
        # Exact Blue Diagrid Glass Tower (right of Golden Ring in 1000327594.jpg!)
        sheen = 0.12 * np.sin((xx * 0.8 + yy * 0.45) * 0.035)
        img[:, :, :3] = np.clip(win + sheen[:, :, None], 0.0, 1.0)
        d1 = np.abs(((xx + yy) % 64) - 32) < 4
        d2 = np.abs(((xx - yy) % 64) - 32) < 4
        hz = (yy % 32) < 3
        img[d1 | d2 | hz, :3] = frm
        d1i = np.abs(((xx + yy) % 64) - 32) == 4
        d2i = np.abs(((xx - yy) % 64) - 32) == 4
        img[d1i | d2i, :3] = ink
    elif style == "halo_glass":
        # Signature Halo Tower Blue Glass with bold diagonal sky sheen & horizontal floor dividers!
        sheen = 0.14 * np.sin((xx * 0.7 + yy * 0.5) * 0.03)
        img[:, :, :3] = np.clip(win + sheen[:, :, None], 0.0, 1.0)
        img[(yy % 64) < 5, :3] = frm
        img[(yy % 64) == 5, :3] = ink
        img[(xx % 128) < 4, :3] = frm
    elif style == "vertical_deco":
        # Classic Stepped Art-Deco vertical stone ribs + recessed blue glass columns (left of Halo Tower!)
        cw, ch = W // cols, H // rows
        for r in range(rows):
            for c in range(cols):
                x0, x1 = c * cw + 14, (c + 1) * cw - 14
                y0, y1 = r * ch + 10, (r + 1) * ch - 10
                img[y0 - 3:y1 + 3, x0 - 3:x1 + 3, :3] = ink
                img[y0:y1, x0:x1, :3] = win_warm if rng.random() < 0.14 else win
                img[y0:y0 + 12, x0:x1, :3] = win_hi
    else:
        # Mid-Rise Colorful Apartment/Office & Blue Curtain-Wall Towers (1000327597.jpg & 1000327598.jpg!)
        cw, ch = W // cols, H // rows
        pad_x = int(cw * (0.10 if style == "glass_tower" else 0.16))
        pad_y = int(ch * (0.12 if style == "glass_tower" else 0.20))
        for r in range(rows):
            ly = r * ch
            img[ly:min(H, ly + 6), :, :3] = np.clip(np.array(wall_rgb) * 0.80, 0.0, 1.0)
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
                        # Crisp lower reflection & diagonal cartoon gloss stripe
                        mid_y = (iy0 + iy1) // 2
                        img[iy0:mid_y, ix0:ix1, :3] = win_dk
                        for dy in range(iy0, iy1):
                            sx = ix0 + int((dy - iy0) * 0.6)
                            if sx + 7 < ix1:
                                img[dy, sx:sx + 7, :3] = win_hi
                # Crisp 2-pane center divider bar
                mx = (x0 + x1) // 2
                img[y0:y1, mx - 2:mx + 2, :3] = frm

    save_rgba_png(img, p)
    return make_tex_mat(f"Mat_Fac_{name}", p, rough=0.52 if style != "midrise" else 0.76, spec=0.26, repeat=True)

def bake_ocean_mat(tex_dir):
    """Sparkling stylized cerulean ocean bay texture with crisp white sun-glint ripples (1000327594.jpg!)."""
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, "atp_ocean_waves.png")
    W, H = 512, 512
    yy, xx = np.mgrid[0:H, 0:W]
    base = np.array([0.30, 0.66, 0.86], dtype=np.float32)
    wave = 0.06 * np.sin(yy * 0.19 + np.sin(xx * 0.05) * 2.2) + 0.04 * np.cos(yy * 0.37 - xx * 0.04)
    img = np.ones((H, W, 4), dtype=np.float32)
    img[:, :, :3] = np.clip(base + wave[:, :, None], 0.0, 1.0)
    # Crisp sunlit white wave glints
    glint = (np.sin(yy * 0.42 + xx * 0.02) > 0.92) & (np.sin(xx * 0.14 + yy * 0.03) > 0.25)
    img[glint, :3] = np.array([0.88, 0.96, 1.00], dtype=np.float32)
    save_rgba_png(img, p)
    return make_tex_mat("ATP_OceanBay", p, rough=0.24, spec=0.45, repeat=True)

def bake_billboard_mats(tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    mats = {}
    W, H = 512, 320
    yy, xx = np.mgrid[0:H, 0:W]
    ink = np.array([0.11, 0.10, 0.18], dtype=np.float32)

    def circ(arr, cx, cy, r, col, out=5):
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        if out > 0:
            arr[(d <= r + out) & (d >= r), :3] = ink
        arr[d < r, :3] = np.array(col, dtype=np.float32)

    def rect(arr, x0, y0, x1, y1, col, out=4):
        if out > 0:
            arr[max(0, y0 - out):min(H, y1 + out), max(0, x0 - out):min(W, x1 + out), :3] = ink
        arr[max(0, y0):min(H, y1), max(0, x0):min(W, x1), :3] = np.array(col, dtype=np.float32)

    b1 = np.ones((H, W, 4), dtype=np.float32); b1[:, :, :3] = [0.98, 0.74, 0.18]
    circ(b1, 256, 160, 118, (0.99, 0.87, 0.40), 0)
    circ(b1, 256, 180, 108, (0.90, 0.58, 0.24), 6)
    rect(b1, 140, 160, 372, 178, (0.28, 0.74, 0.28), 5)
    rect(b1, 144, 142, 368, 160, (0.98, 0.82, 0.14), 5)
    rect(b1, 138, 110, 374, 142, (0.42, 0.20, 0.12), 6)
    rect(b1, 148, 72, 364, 110, (0.86, 0.56, 0.24), 6)
    p1 = os.path.join(tex_dir, "bb_burger.png"); save_rgba_png(b1, p1)
    mats["burger"] = make_tex_mat("Mat_BB_Burger", p1, rough=0.4, emit_str=0.35, repeat=False)

    b2 = np.ones((H, W, 4), dtype=np.float32); b2[:, :, :3] = [0.14, 0.16, 0.42]
    for sx, sy, sr in [(64, 250, 8), (430, 260, 10), (96, 80, 6), (420, 95, 7)]:
        circ(b2, sx, sy, sr, (1.0, 0.94, 0.62), 0)
    circ(b2, 256, 160, 78, (0.92, 0.42, 0.30), 6)
    dx, dy = xx - 256.0, yy - 160.0
    rx, ry = dx * math.cos(0.32) + dy * math.sin(0.32), -dx * math.sin(0.32) + dy * math.cos(0.32)
    rd = np.sqrt((rx / 145.0) ** 2 + (ry / 32.0) ** 2)
    b2[(rd > 0.72) & (rd < 1.05) & (yy < 178), :3] = [0.98, 0.80, 0.28]
    p2 = os.path.join(tex_dir, "bb_space.png"); save_rgba_png(b2, p2)
    mats["space"] = make_tex_mat("Mat_BB_Space", p2, rough=0.4, emit_str=0.35, repeat=False)

    b3 = np.ones((H, W, 4), dtype=np.float32); b3[:, :, :3] = [0.16, 0.66, 0.86]
    rect(b3, 44, 42, 468, 278, (0.97, 0.97, 0.99), 6)
    for bx, bh, bc in [(90, 120, (0.94, 0.34, 0.32)), (170, 165, (0.98, 0.72, 0.18)), (250, 205, (0.28, 0.76, 0.42)), (330, 248, (0.56, 0.34, 0.88))]:
        rect(b3, bx, 60, bx + 56, bh, bc, 5)
    p3 = os.path.join(tex_dir, "bb_chart.png"); save_rgba_png(b3, p3)
    mats["chart"] = make_tex_mat("Mat_BB_Chart", p3, rough=0.4, emit_str=0.35, repeat=False)

    b4 = np.ones((H, W, 4), dtype=np.float32); b4[:, :, :3] = [0.52, 0.86, 0.76]
    circ(b4, 256, 152, 86, (0.98, 0.64, 0.28), 6)
    circ(b4, 224, 164, 12, (0.12, 0.10, 0.18), 0)
    circ(b4, 288, 164, 12, (0.12, 0.10, 0.18), 0)
    circ(b4, 256, 136, 10, (0.95, 0.42, 0.48), 0)
    p4 = os.path.join(tex_dir, "bb_cat.png"); save_rgba_png(b4, p4)
    mats["cat"] = make_tex_mat("Mat_BB_Cat", p4, rough=0.4, emit_str=0.35, repeat=False)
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
# 3. COASTAL PENINSULA, SPARKLING BAY, DISTANT SKYLINE, CLOUDS & MAIN AVENUE
# ==============================================================================
def build_peninsula_bay_and_roads(col_base, col_clouds, tex_dir):
    slog("=== Building Sunlit Cream Peninsula, Sparkling Ocean Bay, Far Horizon & Roads ===")
    mat_cream = make_toon_mat("ATP_CreamSidewalk", (0.94, 0.89, 0.78), rough=0.82)
    mat_asph  = make_toon_mat("Road_Asphalt_ATP", (0.42, 0.46, 0.54), rough=0.76, spec=0.20)
    mat_white = make_toon_mat("ATP_RoadWhite", (0.97, 0.97, 0.99), rough=0.65)
    mat_yell  = make_toon_mat("ATP_RoadYellow", (0.98, 0.78, 0.22), rough=0.65)
    mat_sea   = bake_ocean_mat(tex_dir)
    mat_mtn   = make_toon_mat("ATP_MistyMountain", (0.56, 0.74, 0.68), rough=0.92, spec=0.04)
    mat_mtn2  = make_toon_mat("ATP_MistyMountainFar", (0.64, 0.79, 0.78), rough=0.92, spec=0.04)
    mat_far_b = make_toon_mat("ATP_DistantCity", (0.66, 0.75, 0.84), rough=0.85, spec=0.05)
    mat_cloud = make_toon_mat("ATP_CartoonCloud", (0.99, 0.99, 1.00), rough=0.90, spec=0.04, emit_rgb=(0.99, 0.99, 1.0), emit_str=0.25)
    mat_wall  = make_toon_mat("ATP_Seawall", (0.84, 0.82, 0.78), rough=0.75)

    # 1) Main Sunlit Cream Downtown Island (X=-170..+170, Y=-110..+164) wrapped by 4-Sided Seawall!
    CX_SET, CY_SET = 0.0, 27.0
    make_uv_box("Peninsula_Deck", (CX_SET, CY_SET, -0.50), (340.0, 274.0, 1.0), mat_cream, col_base)
    make_uv_box("Seawall_North", (0.0,    164.6, -0.60), (344.0, 2.2, 2.2), mat_wall, col_base, ink=0.08)
    make_uv_box("Seawall_South", (0.0,   -110.6, -0.60), (344.0, 2.2, 2.2), mat_wall, col_base, ink=0.08)
    make_uv_box("Seawall_West",  (-170.6,  27.0, -0.60), (2.2, 276.0, 2.2), mat_wall, col_base, ink=0.08)
    make_uv_box("Seawall_East",  ( 170.6,  27.0, -0.60), (2.2, 276.0, 2.2), mat_wall, col_base, ink=0.08)

    # 2) FULL 360-DEGREE SPARKLING OCEAN RING (R = 548m circular disc surrounding ALL 4 sides of city!)
    wme = bpy.data.meshes.new("Ocean_360Ring_M")
    wbm = bmesh.new()
    wuv = wbm.loops.layers.uv.new("UVMap")
    w_segs = 64
    w_rad = 548.0
    wc = wbm.verts.new((CX_SET, CY_SET, -1.45))
    w_ring = [wbm.verts.new((CX_SET + w_rad * math.cos(2.0 * math.pi * i / w_segs),
                             CY_SET + w_rad * math.sin(2.0 * math.pi * i / w_segs), -1.45)) for i in range(w_segs)]
    for i in range(w_segs):
        ni = (i + 1) % w_segs
        f = wbm.faces.new((wc, w_ring[i], w_ring[ni]))
        for lp in f.loops:
            lp[wuv].uv = (lp.vert.co.x / 46.0, lp.vert.co.y / 46.0)
    bmesh.ops.recalc_face_normals(wbm, faces=wbm.faces)
    wbm.to_mesh(wme); wbm.free()
    wme.materials.append(mat_sea)
    col_base.objects.link(bpy.data.objects.new("Ocean_360Ring", wme))

    # 18 Sailboats dotted across the full 360-degree bay (North, East, South, West!)
    mat_hull = make_toon_mat("ATP_BoatHull", (0.94, 0.42, 0.28), rough=0.65)
    rng = random.Random(42)
    for bi in range(18):
        ang = 2.0 * math.pi * (bi / 18.0) + rng.uniform(-0.10, 0.10)
        dist = rng.uniform(255.0, 345.0)
        bx = CX_SET + dist * math.cos(ang)
        by = CY_SET + dist * math.sin(ang)
        yaw = rng.uniform(-45.0, 45.0)
        make_uv_box(f"Sailboat_Hull_{bi}", (bx, by, -1.12), (3.4, 1.3, 0.75), mat_hull, col_base, rot_deg=(0, 0, yaw), ink=0.05)
        make_uv_box(f"Sailboat_Sail_{bi}", (bx, by,  0.65), (0.12, 1.8, 3.0), mat_white, col_base, rot_deg=(0, 8, yaw), ink=0.04)

    # Shipping Container Port on West Waterfront Edge
    port_cols = [make_toon_mat("ATP_CR", (0.86, 0.28, 0.24)), make_toon_mat("ATP_CB", (0.24, 0.50, 0.82)),
                 make_toon_mat("ATP_CY", (0.96, 0.76, 0.20)), make_toon_mat("ATP_CT", (0.20, 0.64, 0.60))]
    for ci, (cx, cy, cz) in enumerate([(-150, 152, 1.3), (-140, 152, 1.3), (-130, 152, 1.3), (-150, 152, 3.9), (-140, 146, 1.3)]):
        make_uv_box(f"Port_Cont_{ci}", (cx, cy, cz), (7.8, 2.6, 2.6), port_cols[ci % 4], col_base, ink=0.05)

    # 3) FULL 360-DEGREE ENCLOSING HILL & SHORELINE RING (Baked smooth elevation gradient -> works in Blender AND GLB!)
    hill_grad_p = os.path.join(tex_dir, "atp_hill_ring_grad.png")
    gh = np.ones((256, 32, 4), dtype=np.float32)
    stops = [
        (0.00, (0.76, 0.82, 0.70)),  # soft sandy-sage shore edge
        (0.08, (0.50, 0.74, 0.56)),  # warm storybook green foothills
        (0.35, (0.48, 0.70, 0.62)),  # lush mid-slope sage
        (0.72, (0.56, 0.75, 0.72)),  # misty blue-green ridges (exact 1000327594.jpg!)
        (1.00, (0.68, 0.82, 0.82)),  # soft pastel haze peaks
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
    mat_hill_ring = make_tex_mat("ATP_360_HillRing_Mat", hill_grad_p, rough=0.90, spec=0.04, repeat=False)

    hme = bpy.data.meshes.new("Horizon_360HillRing_M")
    hbm = bmesh.new()
    huv = hbm.loops.layers.uv.new("UVMap")
    h_segs = 96
    # Radial profile from inner shoreline (382m) -> coastal terrace (408m) -> rolling hills (450..520m) -> outer skirt (550m)
    rad_profile = [
        (380.0, -2.0, 0.00),   # submerged inner shore lip
        (392.0,  1.2, 0.00),   # flat coastal town shore terrace
        (414.0,  2.4, 0.05),   # inner town back edge
        (445.0, 26.0, 0.48),   # lower hill rise
        (482.0, 62.0, 1.00),   # main scenic mountain ridge crest (55-88m tall!)
        (518.0, 42.0, 0.72),   # outer hill shoulder
        (548.0, -2.2, 0.00),   # crisp outer diorama skirt meeting ocean rim
    ]
    h_rings = []
    for r_val, z_base, amp in rad_profile:
        row = []
        for i in range(h_segs):
            a = 2.0 * math.pi * i / h_segs
            # Smooth natural harmonic peaks around all 360 degrees (extra dramatic peak behind North Halo vista!)
            mod = (
                1.00
                + 0.24 * math.sin(3.0 * a - 0.5)
                + 0.18 * math.cos(5.0 * a + 0.8)
                + 0.12 * math.sin(7.0 * a + 1.4)
                + 0.16 * math.exp(-(((math.sin(a) - 1.0) ** 2 + math.cos(a) ** 2) / 0.45))
            )
            z = z_base * (1.0 + amp * (mod - 1.0)) if amp > 0.0 else z_base
            x = CX_SET + r_val * math.cos(a)
            y = CY_SET + r_val * math.sin(a)
            row.append(hbm.verts.new((x, y, z)))
        h_rings.append(row)

    for ri in range(len(h_rings) - 1):
        ra, rb = h_rings[ri], h_rings[ri + 1]
        for i in range(h_segs):
            ni = (i + 1) % h_segs
            f = hbm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
            for lp in f.loops:
                v_uv = max(0.01, min(0.99, (lp.vert.co.z + 2.0) / 86.0))
                lp[huv].uv = (0.5, v_uv)
    bmesh.ops.recalc_face_normals(hbm, faces=hbm.faces)
    hbm.to_mesh(hme); hbm.free()
    set_smooth(hme)
    hme.materials.append(mat_hill_ring)
    col_base.objects.link(bpy.data.objects.new("Horizon_360HillRing", hme))

    # 360-Degree Distant Coastal Skyline Silhouettes sitting on the inner shore shelf (R=396..412m)!
    # Single shared cube mesh instanced around the entire ring (dense North bay + scenic E/S/W coastal towns!)
    far_me = bpy.data.meshes.new("FarSkyline_UnitBox_M")
    fbm = bmesh.new()
    bmesh.ops.create_cube(fbm, size=1.0)
    for v in fbm.verts:
        v.co.z += 0.5
    bmesh.ops.recalc_face_normals(fbm, faces=fbm.faces)
    fbm.to_mesh(far_me); fbm.free()
    far_me.materials.append(mat_far_b)

    for fi in range(110):
        ang = 2.0 * math.pi * (fi / 110.0) + rng.uniform(-0.015, 0.015)
        # Tallest silhouette cluster across North Bay (ang ~ pi/2), charming mid-rise clusters on E/S/W!
        north_boost = math.exp(-((math.sin(ang) - 1.0) ** 2) / 0.35)
        cluster = 0.55 + 0.45 * math.sin(4.0 * ang + 0.4)
        fh = rng.uniform(9.0, 22.0) * cluster + north_boost * rng.uniform(8.0, 24.0)
        fr = rng.uniform(394.0, 411.0)
        fo = bpy.data.objects.new(f"Far_RingBld_{fi}", far_me)
        fo.location = (CX_SET + fr * math.cos(ang), CY_SET + fr * math.sin(ang), 1.0)
        fo.rotation_euler = (0.0, 0.0, ang)
        fo.scale = (rng.uniform(5.5, 9.5), rng.uniform(5.5, 9.5), fh)
        col_base.objects.link(fo)

    # 4) 360-Degree Ring of 12 Soft Smooth Puffy White Cartoon Clouds around the entire sky!
    for ci in range(12):
        ang = 2.0 * math.pi * (ci / 12.0) + 0.18
        crad = 310.0 + (ci % 3) * 32.0
        cx = CX_SET + crad * math.cos(ang)
        cy = CY_SET + crad * math.sin(ang)
        cz = 136.0 + (ci % 3) * 11.0
        for ox, oy, oz, r in [(0, 0, 0, 17), (-15, 2, -3, 12), (16, -2, -2, 13), (5, 3, 5, 11)]:
            make_ico(f"Cloud_{ci}_{ox}", (cx + ox, cy + oy, cz + oz), (r * 1.3, r * 0.78, r * 0.62), mat_cloud, col_clouds, subdiv=2, smooth=True)

    # 5) Main Avenue (X=0), Side Avenues (X=±64), Cross Streets (Y=-48, -8, +32, +88, +144)
    make_uv_box("Road_MainAve", (0, 27, 0.03), (15.6, 274.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_WestAve", (-64, 27, 0.03), (13.6, 274.0, 0.06), mat_asph, col_base)
    make_uv_box("Road_EastAve", (64, 27, 0.03), (13.6, 274.0, 0.06), mat_asph, col_base)
    for sy in (-48, -8, 32, 88, 144):
        make_uv_box(f"Road_Cross_{sy}", (0, sy, 0.032), (336.0, 13.6, 0.06), mat_asph, col_base)

    # Double Yellow Centerlines down Main Avenue
    for si, (y0, y1) in enumerate([(-106, -57), (-39, -17), (1, 23), (41, 79), (97, 135)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for dx in (-0.18, 0.18):
            make_uv_box(f"MainYLine_{si}_{int(dx*100)}", (dx, yc, 0.072), (0.14, L, 0.014), mat_yell, col_base)

    # Zebra Crosswalks + Exact Diagonal X-Scramble Crosswalk at Main Shopping Junction (0, 32)!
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

    # Green Roundabout Island at Upper Times-Square Intersection (0, 88)
    mat_park_g = make_toon_mat("ATP_ParkGrass", (0.36, 0.74, 0.28), rough=0.84)
    make_uv_cyl("Roundabout_Curb", (0, 88, 0.14), 5.0, 0.24, mat_cream, col_base, segs=24, ink=0.05)
    make_uv_cyl("Roundabout_Turf", (0, 88, 0.26), 4.4, 0.10, mat_park_g, col_base, segs=24)

    # Raised Cream Sidewalk Curbs along Main Avenue blocks
    for bi, (y0, y1) in enumerate([(-105, -56), (-40, -16), (0, 24), (40, 80), (96, 136)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for sgn, st in ((-1, "W"), (1, "E")):
            make_uv_box(f"Curb_Main_{bi}_{st}", (sgn * 9.9, yc, 0.09), (4.2, L, 0.18), mat_cream, col_base)

# ==============================================================================
# 4. EXACT 1:1 HALO TOWER + TAPERED DIAGRID/SAIL/ART-DECO SKYLINE (WITH REAL UVS!)
# ==============================================================================
def build_exact_golden_ring_torus(name, center, R, r_tube, segs_u, segs_v, mat, col, ink=0.14):
    """True continuous 32-segment bevelled Golden Ring Torus w/ subtle radial notches (1000327594.jpg!)."""
    cx, cy, cz = center
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    rings = []
    for i in range(segs_u):
        a = 2.0 * math.pi * i / segs_u
        ca, sa = math.cos(a), math.sin(a)
        row = []
        # Subtle radial rib accent every segment
        r_mod = r_tube * (1.03 if i % 2 == 0 else 0.98)
        for j in range(segs_v):
            b = 2.0 * math.pi * j / segs_v
            cb, sb = math.cos(b), math.sin(b)
            rad = R + r_mod * cb
            x = cx + rad * ca
            y = cy + r_mod * sb * 0.78
            z = cz + rad * sa
            row.append(bm.verts.new((x, y, z)))
        rings.append(row)
    for i in range(segs_u):
        ni = (i + 1) % segs_u
        for j in range(segs_v):
            nj = (j + 1) % segs_v
            bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    col.objects.link(o)
    if ink > 0.0:
        add_ink_hull_from_mesh(o, ink, col)
    return o

def build_iconic_skyscrapers(col_sky, tex_dir):
    slog("=== Building 1:1 Golden Ring Halo Tower & UV-Mapped Iconic Skyline ===")
    mat_gold   = make_toon_mat("ATP_GoldRing", (0.97, 0.73, 0.16), rough=0.35, spec=0.45, metal=0.30)
    mat_white  = make_toon_mat("ATP_PureWhite", (0.96, 0.95, 0.92), rough=0.65)
    mat_red    = make_toon_mat("ATP_AccentRed", (0.90, 0.25, 0.22), rough=0.52)
    mat_orange = make_toon_mat("ATP_RoofOrange", (0.95, 0.56, 0.22), rough=0.70)

    mat_halo_g = bake_facade_mat(tex_dir, "halo_glass", (0.34, 0.66, 0.88), (0.42, 0.74, 0.94), (0.24, 0.46, 0.68), style="halo_glass")
    mat_diag_g = bake_facade_mat(tex_dir, "diag_glass", (0.26, 0.56, 0.82), (0.38, 0.70, 0.92), (0.76, 0.88, 0.96), style="diagrid")
    mat_blue_t = bake_facade_mat(tex_dir, "sky_blue",   (0.28, 0.56, 0.78), (0.48, 0.76, 0.94), (0.82, 0.88, 0.94), cols=5, rows=6, style="glass_tower", glow_prob=0.14)
    mat_silv_t = bake_facade_mat(tex_dir, "sky_silver", (0.84, 0.86, 0.88), (0.44, 0.68, 0.86), (0.68, 0.72, 0.78), cols=5, rows=6, style="glass_tower", glow_prob=0.14)
    mat_teal_t = bake_facade_mat(tex_dir, "sky_teal",   (0.24, 0.60, 0.68), (0.46, 0.80, 0.88), (0.78, 0.88, 0.90), cols=5, rows=6, style="glass_tower", glow_prob=0.16)
    mat_deco_w = bake_facade_mat(tex_dir, "deco_white", (0.90, 0.88, 0.84), (0.42, 0.68, 0.86), (0.82, 0.80, 0.76), cols=4, rows=6, style="vertical_deco")

    # 1) EXACT GOLDEN RING "HALO TOWER" (X=0, Y=118, Total H=162m — matches 1000327594.jpg!)
    hx, hy = 0.0, 118.0
    make_uv_box("HaloTower_Podium", (hx, hy, 5.0), (26.0, 22.0, 10.0), mat_white, col_sky, ink=0.16)
    # Continuous tapered blue-glass shaft (base 22x18 -> top 14.5x12.0, height 98m -> top at Z=108m!)
    make_uv_taper("HaloTower_Shaft", (hx, hy, 10.0), (22.0, 18.0), (14.6, 12.2), 98.0,
                  mat_halo_g, col_sky, ink=0.22, tile_w=14.0, tile_h=16.0, top_mat=mat_white)
    # Bold tapered vertical gold corner trim ribs running from Z=10 to Z=108!
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p0 = Vector((hx + sx * 11.0, hy + sy * 9.0, 10.0))
            p1 = Vector((hx + sx * 7.3,  hy + sy * 6.1, 108.0))
            mid = 0.5 * (p0 + p1)
            d = p1 - p0
            rx = -math.degrees(math.atan2(d.y, d.z))
            ry = math.degrees(math.atan2(d.x, d.z))
            make_uv_box(f"Halo_GoldRib_{int(sx+2)}_{int(sy+2)}", mid, (1.45, 1.45, d.length),
                        mat_gold, col_sky, rot_deg=(rx, ry, 0), ink=0.08)
    # White bevelled crown cap + 32-segment Continuous Golden Ring + Smooth White Floating Orb + Spire!
    make_uv_taper("HaloTower_Cap", (hx, hy, 108.0), (15.4, 13.0), (13.6, 11.2), 2.8, mat_white, col_sky, ink=0.14, top_mat=mat_white)
    ring_z, ring_R = 122.0, 10.8
    build_exact_golden_ring_torus("HaloTower_GoldenRing", (hx, hy, ring_z), ring_R, 1.85, 32, 10, mat_gold, col_sky, ink=0.15)
    make_ico("HaloTower_WhiteOrb", (hx, hy, ring_z), (4.6, 4.6, 4.6), mat_white, col_sky, subdiv=3, ink=0.16, smooth=True)
    make_uv_cyl("HaloTower_TopSpire", (hx, hy, ring_z + ring_R + 15.0), 0.72, 28.0, mat_white, col_sky, segs=12, r2=0.10, ink=0.08, smooth=True)

    # 2) TRUE TAPERED PYRAMID BLUE DIAGRID NEEDLE TOWER (Right of Halo Tower: X=+36, Y=+122, H=124m!)
    dx, dy = 36.0, 122.0
    make_uv_taper("DiagPyramid_Tower", (dx, dy, 0.0), (19.0, 19.0), (2.8, 2.8), 114.0,
                  mat_diag_g, col_sky, ink=0.20, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    make_uv_cyl("DiagPyramid_Spire", (dx, dy, 120.5), 0.45, 13.0, mat_white, col_sky, segs=10, r2=0.08, ink=0.06)
    make_uv_box("DiagPyramid_RedBar", (dx, dy, 122.0), (6.4, 0.75, 1.05), mat_red, col_sky, ink=0.07)

    # 3) CURVED OVAL BLUE-GLASS SAIL TOWER (X=+56, Y=+126, H=114m — right of Diagrid Tower!)
    make_uv_cyl("OvalSail_Body", (56, 126, 51.0), 10.2, 102.0, mat_blue_t, col_sky, segs=22, r2=6.6,
                ink=0.20, smooth=True, tile_w=14.0, tile_h=14.0, sx_scale=0.82, sy_scale=1.18)
    make_ico("OvalSail_Dome", (56, 126, 102.0), (6.6 * 0.82, 6.6 * 1.18, 10.5), mat_blue_t, col_sky, subdiv=2, ink=0.16, smooth=True)

    # 4) EXACT LEFT-OF-HALO CYLINDRICAL & BLUE-GOLD TOWERS (Matches 1000327594.jpg left side!)
    # Cylindrical white/blue ribbed tower with gold rings & orange cap
    for ci, (cx, cy, r, h, mat_c, cap_m) in enumerate([
        (-28, 120, 8.6, 114.0, mat_silv_t, mat_orange),
        (-54, 122, 8.2, 118.0, mat_teal_t, mat_orange),
        ( 26,  64, 9.2,  86.0, mat_blue_t, mat_orange),  # Cylindrical striped tower right beside Main Ave (1000327596.jpg!)
    ]):
        make_uv_cyl(f"CylTower_{ci}", (cx, cy, h * 0.5), r, h, mat_c, col_sky, segs=20, ink=0.18, tile_w=12.0, tile_h=14.0)
        for zf in (0.58, 0.82):
            make_uv_cyl(f"CylRing_{ci}_{int(zf*100)}", (cx, cy, h * zf), r + 0.35, 1.8, mat_gold, col_sky, segs=20, ink=0.06)
        make_uv_cyl(f"CylCap_{ci}", (cx, cy, h + 1.4), r * 0.88, 2.8, cap_m, col_sky, segs=20, ink=0.10)

    # Tall Rectangular Blue-Glass Slab with Gold Horizontal Accent Bands (X=-41, Y=118, H=110m)
    make_uv_box("BlueGoldSlab_Body", (-41, 118, 55.0), (16.5, 14.5, 110.0), mat_blue_t, col_sky, ink=0.20, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    for gz in (42.0, 74.0, 102.0):
        make_uv_box(f"BlueGoldSlab_Band_{int(gz)}", (-41, 118, gz), (17.1, 15.1, 1.5), mat_gold, col_sky, ink=0.06)

    # 5) TWIN STEPPED ART-DECO TOWERS + MASSIVE BACKGROUND CURTAIN-WALL TOWERS FLANKING MAIN AVE!
    # Placed strictly behind Y=+58 so foreground Main Ave stays wide-open like 1000327596.jpg & 1000327597.jpg!
    big_towers = [
        # (cx, cy, w, d, h, mat, is_deco)
        (-28,  66, 22, 20, 106, mat_deco_w, True),    # Tall stepped Art-Deco flanking left of Main Ave (1000327596.jpg!)
        ( 30,  94, 24, 20, 112, mat_blue_t, False),   # Massive blue-glass curtain wall right of Main Ave!
        (-78, 122, 18, 16, 116, mat_deco_w, True),    # Left Empire-State style stepped spire!
        (-96, 118, 16, 16,  98, mat_deco_w, True),    # Far-left stepped spire!
        ( 76, 126, 18, 18, 106, mat_deco_w, True),    # Right stepped Art-Deco spire!
        ( 96, 116, 22, 18,  92, mat_blue_t, False),   # Far-right angled blue glass tower!
        (-84,  66, 22, 20,  94, mat_teal_t, False),
        ( 86,  68, 22, 20,  88, mat_silv_t, False),
        (-114, 96, 22, 20,  86, mat_blue_t, False),
        ( 116, 98, 20, 18,  84, mat_teal_t, False),
    ]
    for bi, (tx, ty, tw, td, th, tm, is_deco) in enumerate(big_towers):
        if is_deco:
            make_uv_box(f"DecoB_{bi}", (tx, ty, th * 0.36), (tw, td, th * 0.72), tm, col_sky, ink=0.18, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"DecoM_{bi}", (tx, ty, th * 0.80), (tw * 0.72, td * 0.72, th * 0.22), tm, col_sky, ink=0.16, tile_w=10.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"DecoT_{bi}", (tx, ty, th * 0.96), (tw * 0.42, td * 0.42, th * 0.12), mat_white, col_sky, ink=0.12)
            make_uv_cyl(f"DecoA_{bi}", (tx, ty, th + 7.5), 0.35, 15.0, mat_red if bi % 2 == 0 else mat_white, col_sky, segs=8, r2=0.08)
        else:
            make_uv_box(f"GlassB_{bi}", (tx, ty, th * 0.50), (tw, td, th), tm, col_sky, ink=0.18, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
            make_uv_box(f"GlassCap_{bi}", (tx, ty, th + 0.8), (tw + 0.4, td + 0.4, 1.6), mat_orange if bi % 2 else mat_white, col_sky, ink=0.10)

    # Rooftop Observation Skyscraper (X=-42, Y=96, H=76m — concentric sun pad + red safety rails!)
    ox, oy, oh = -42.0, 96.0, 76.0
    make_uv_box("ObsTower_Body", (ox, oy, oh * 0.5), (20.0, 18.0, oh), mat_teal_t, col_sky, ink=0.18, tile_w=12.0, tile_h=14.0, top_mat=mat_white)
    make_uv_cyl("ObsTower_Pad1", (ox, oy, oh + 0.16), 5.8, 0.12, mat_orange, col_sky, segs=24)
    make_uv_cyl("ObsTower_Pad2", (ox, oy, oh + 0.24), 3.4, 0.12, mat_gold, col_sky, segs=24)
    for rx, ry, sx, sy in [(ox, oy - 8.8, 19.6, 0.24), (ox, oy + 8.8, 19.6, 0.24), (ox - 9.8, oy, 0.24, 17.6), (ox + 9.8, oy, 0.24, 17.6)]:
        make_uv_box(f"Obs_Rail_{int(rx)}_{int(ry)}", (rx, ry, oh + 0.85), (sx, sy, 1.25), mat_red, col_sky, ink=0.04)

    slog("[PASS SKYSCRAPERS V2] UV-mapped Halo Tower, Tapered Diagrid, Oval Sail & Art-Deco skyline built.")

# ==============================================================================
# 5. DENSE WALL-TO-WALL COASTAL CARPET OF 95+ UV-MAPPED MID-RISES + FIRE ESCAPES!
# ==============================================================================
def build_dense_midrises_and_rooftops(col_bld, tex_dir, tree_mats):
    slog("=== Building 95+ Dense Wall-to-Wall UV-Mapped Mid-Rises, Fire Escapes & Cluttered Rooftops ===")
    palettes = [
        ("terracotta", (0.86, 0.46, 0.32), (0.46, 0.72, 0.90), (0.96, 0.92, 0.86), (0.94, 0.58, 0.30)),
        ("peach",      (0.95, 0.72, 0.52), (0.48, 0.74, 0.92), (0.98, 0.95, 0.90), (0.92, 0.54, 0.28)),
        ("sage",       (0.68, 0.82, 0.72), (0.44, 0.70, 0.88), (0.94, 0.96, 0.94), (0.58, 0.76, 0.64)),
        ("sky_blue",   (0.40, 0.64, 0.84), (0.64, 0.84, 0.96), (0.94, 0.96, 0.98), (0.42, 0.62, 0.80)),
        ("cream",      (0.94, 0.88, 0.76), (0.46, 0.70, 0.88), (0.84, 0.76, 0.64), (0.90, 0.54, 0.30)),
        ("coral",      (0.84, 0.38, 0.34), (0.52, 0.76, 0.92), (0.96, 0.92, 0.88), (0.48, 0.68, 0.62)),
        ("slate_blue", (0.48, 0.56, 0.68), (0.62, 0.82, 0.94), (0.90, 0.92, 0.95), (0.54, 0.60, 0.70)),
    ]
    fac_mats  = [bake_facade_mat(tex_dir, f"mr_{n}", w, wn, fr, cols=4, rows=5, style="midrise", glow_prob=0.20) for n, w, wn, fr, _ in palettes]
    roof_mats = [make_toon_mat(f"ATP_Roof_{n}", rf, rough=0.78) for n, _, _, _, rf in palettes]
    mat_rim   = make_toon_mat("ATP_ParapetCream", (0.93, 0.89, 0.82), rough=0.76)
    mat_red   = make_toon_mat("ATP_RoofHutRed", (0.88, 0.24, 0.22), rough=0.62)
    mat_solar = make_toon_mat("ATP_SolarBlue", (0.14, 0.24, 0.44), rough=0.28, coat=0.60)
    mat_ac    = make_toon_mat("ATP_ACUnit", (0.76, 0.78, 0.82), rough=0.65)
    mat_deck  = make_toon_mat("ATP_RoofDeckWood", (0.76, 0.52, 0.28), rough=0.72)
    mat_metal = make_toon_mat("ATP_FireEscapeSteel", (0.28, 0.31, 0.38), rough=0.45, metal=0.65)
    awn_mats  = [
        make_toon_mat("ATP_AwnRed", (0.90, 0.26, 0.24), rough=0.70),
        make_toon_mat("ATP_AwnBlue", (0.24, 0.56, 0.86), rough=0.70),
        make_toon_mat("ATP_AwnPurple", (0.56, 0.34, 0.78), rough=0.70),
        make_toon_mat("ATP_AwnTeal", (0.18, 0.66, 0.64), rough=0.70),
    ]

    # Shared rooftop mini-bush mesh for zero GLB bloat!
    b_me = bpy.data.meshes.new("Shared_RoofBush_M")
    bbm = bmesh.new(); bmesh.ops.create_icosphere(bbm, subdivisions=1, radius=0.75)
    bmesh.ops.recalc_face_normals(bbm, faces=bbm.faces); bbm.to_mesh(b_me); bbm.free()
    b_me.materials.append(tree_mats[0])

    rng = random.Random(901)
    idx = 0

    def spawn_midrise(cx, cy, w, d, h, pi=None, ave_dir=0, add_fire_escape=False):
        nonlocal idx
        p = rng.randrange(len(palettes)) if pi is None else (pi % len(palettes))
        # Main UV-mapped mid-rise mass (1 tile = 11m wide x 15m tall -> realistic 3.0m floors!)
        make_uv_box(f"MB_{idx}", (cx, cy, h * 0.5), (w, d, h), fac_mats[p], col_bld,
                    ink=0.11, tile_w=11.0, tile_h=15.0, top_mat=roof_mats[p])
        # Crisp parapet wall rim + colored roof inset (exact 1000327597.jpg look!)
        make_uv_box(f"MRim_{idx}", (cx, cy, h + 0.38), (w + 0.30, d + 0.30, 0.76), mat_rim, col_bld, ink=0.07, top_mat=roof_mats[p])

        # Rich Rooftop Clutter: Red-capped stair hut + black/blue solar rack + wooden deck + AC vents + 4-tree roof garden!
        hx, hy = cx - w * 0.22, cy + d * 0.16
        make_uv_box(f"MHut_{idx}", (hx, hy, h + 1.85), (3.0, 2.6, 2.3), mat_rim, col_bld, ink=0.05)
        make_uv_box(f"MHutCap_{idx}", (hx, hy, h + 3.15), (3.4, 3.0, 0.42), mat_red, col_bld, ink=0.04)
        make_uv_box(f"MAC_{idx}", (cx + w * 0.24, cy + d * 0.20, h + 1.15), (1.5, 1.2, 0.95), mat_ac, col_bld, ink=0.04)
        if idx % 2 == 0:
            make_uv_box(f"MSol_{idx}", (cx + w * 0.16, cy - d * 0.14, h + 1.15), (4.0, 2.4, 0.16), mat_solar, col_bld, rot_deg=(18, 0, 0), ink=0.04)
        else:
            make_uv_box(f"MDeck_{idx}", (cx + w * 0.14, cy - d * 0.14, h + 0.85), (4.4, 3.0, 0.20), mat_deck, col_bld, ink=0.04)
        # Signature rooftop planter border with 4 tiny green bushes (exact detail in 1000327598.jpg!)
        if idx % 2 == 0 and w >= 14.0:
            for ti in range(4):
                bo = bpy.data.objects.new(f"MRBush_{idx}_{ti}", b_me)
                bo.location = (cx - w * 0.34 + ti * (w * 0.22), cy - d * 0.34, h + 1.25)
                col_bld.objects.link(bo)

        # Shopfront striped awning facing Main Avenue!
        if ave_dir != 0:
            ax = cx + ave_dir * (w * 0.5 + 1.05)
            make_uv_box(f"MAwn_{idx}", (ax, cy, 3.7), (2.1, d * 0.82, 0.30), awn_mats[idx % 4], col_bld,
                        rot_deg=(0, ave_dir * 16, 0), ink=0.04)

        # 3D Exterior Metal Fire-Escape Balconies & Diagonal Stairs (exact detail in 1000327598.jpg!)
        if add_fire_escape:
            fex = cx + (ave_dir if ave_dir != 0 else -1) * (w * 0.5 + 0.65)
            n_fl = max(2, int(h // 3.4) - 1)
            for fi in range(1, n_fl + 1):
                fz = fi * 3.4
                make_uv_box(f"MFE_Plat_{idx}_{fi}", (fex, cy - d * 0.22, fz), (1.2, 3.8, 0.14), mat_metal, col_bld, ink=0.03)
                make_uv_box(f"MFE_Rail_{idx}_{fi}", (fex + (ave_dir if ave_dir != 0 else -1) * 0.55, cy - d * 0.22, fz + 0.55),
                            (0.10, 3.8, 0.95), mat_metal, col_bld)
                if fi < n_fl:
                    make_uv_box(f"MFE_Stair_{idx}_{fi}", (fex, cy - d * 0.22, fz + 1.7),
                                (0.45, 3.2, 0.12), mat_metal, col_bld, rot_deg=(44 if fi % 2 else -44, 0, 0))
        idx += 1

    # 1) WALL-TO-WALL FOREGROUND & MIDGROUND MAIN AVENUE BLOCKS (Matches 1000327596.jpg & 1000327597.jpg!)
    #    Reserved empty downtown lots:
    #      - Part 2 Hero Apartment + Brick Back Alley: X = -22, Y = -26 (West side of Main Ave)
    #      - Part 3 4-Story School + Target Courtyard: X = +36, Y = -28 (East side of Main Ave)
    ave_blocks = [
        # West Side Main Ave (X=-21.5, tightly packed wall-to-wall!)
        (-21.5, -92, 18, 22, 21, 0, +1, False), (-21.5, -69, 18, 22, 25, 3, +1, True),
        # (-21.5, -26 RESERVED FOR PART 2 HERO APARTMENT + BACK ALLEY!)
        (-21.5,   6, 18, 14, 20, 1, +1, False), (-21.5,  19, 18, 12, 26, 3, +1, False),
        (-21.5,  46, 18, 14, 22, 5, +1, False), (-21.5,  59, 18, 12, 28, 2, +1, True),
        (-21.5, 102, 18, 14, 24, 4, +1, True),  (-21.5, 130, 18, 16, 20, 0, +1, False),
        # East Side Main Ave (X=+21.5, tightly packed wall-to-wall!)
        ( 21.5, -92, 18, 22, 22, 2, -1, True),  ( 21.5, -69, 18, 22, 19, 1, -1, False),
        ( 21.5,   6, 18, 14, 24, 4, -1, False), ( 21.5,  19, 18, 12, 21, 0, -1, False),
        ( 21.5,  46, 18, 14, 26, 6, -1, False),
        ( 21.5, 102, 18, 14, 22, 5, -1, False), ( 21.5, 130, 18, 16, 24, 1, -1, False),
    ]
    for b in ave_blocks:
        spawn_midrise(*b)

    # 2) SECOND-ROW WALL-TO-WALL BLOCKS (X = ±41) — Packed tight right behind Main Ave buildings!
    row2 = [
        (-41, -92, 19, 22, 24, 4), (-41, -69, 19, 22, 20, 2),
        (-41, -28, 19, 22, 23, 6), (-41,   6, 19, 14, 27, 0),
        (-41,  19, 19, 12, 21, 2), (-41,  46, 19, 14, 30, 1),
        (-41,  59, 19, 12, 25, 3), (-41, 130, 19, 16, 22, 5),
        ( 41, -92, 19, 22, 25, 0), ( 41, -69, 19, 22, 21, 3),
        ( 41,   6, 19, 14, 22, 1), ( 41,  19, 19, 12, 28, 4),
        ( 41,  46, 19, 14, 24, 2), ( 41,  62, 19, 14, 26, 5),
        ( 41, 130, 19, 16, 20, 3),
    ]
    for cx, cy, w, d, h, pi in row2:
        spawn_midrise(cx, cy, w, d, h, pi=pi)

    # 3) VAST COASTAL CARPET OF COLORFUL MID-RISES (West Districts + East Waterfront + Shoreline -> ZERO empty gaps!)
    coastal_grid = []
    # West Peninsula Blocks (X=-84..-150, Y=-92..+152)
    for gx in (-84, -106, -128, -150):
        for gy in (-92, -68, -28, 10, 48, 106, 134):
            # Skip overlapping our West Skyscrapers at (-84, 66), (-78, 122), (-96, 118), (-114, 96) & Port (-150, 150)
            if (gx == -84 and gy in (48, 106)) or (gx == -106 and gy in (106,)) or (gx == -150 and gy == 134):
                continue
            coastal_grid.append((gx, gy, 19.0, 18.0, rng.choice([16, 20, 24, 28, 32])))
    # East Peninsula Blocks (North & South of Central Park: X=+84..+150)
    for gx in (84, 106, 128, 150):
        for gy in (-92, -68, 66, 134):
            if gx == 84 and gy == 66:
                continue
            coastal_grid.append((gx, gy, 19.0, 18.0, rng.choice([16, 20, 24, 28])))
    # Waterfront Coastal Row right along the Ocean Seawall (Y=+154) so 1000327594.jpg vista is 100% dense to the water!
    for gx in (-112, -88, -64, -40, -18, 18, 40, 64, 88, 112, 136):
        coastal_grid.append((gx, 154, 19.0, 14.0, rng.choice([15, 19, 23, 27])))

    for cx, cy, w, d, h in coastal_grid:
        spawn_midrise(cx, cy, w, d, h)

    slog(f"[PASS MID-RISES V2] Built {idx} UV-mapped wall-to-wall buildings with cluttered rooftops & fire escapes.")

# ==============================================================================
# 6. OVERPASS, BILLBOARDS, NEAT SHARED-MESH TREES & ORGANIC CENTRAL PARK
# ==============================================================================
def build_avenue_landmarks_park_and_trees(col_str, col_trees, col_park, col_proto, bb_mats, tree_mats):
    slog("=== Building Red Arch Overpass, Corner Billboards, Shared-Mesh Faceted Trees & Central Park ===")
    mat_red   = make_toon_mat("ATP_OverpassRed", (0.88, 0.24, 0.22), rough=0.52)
    mat_gold  = make_toon_mat("ATP_BillFrameGold", (0.96, 0.76, 0.18), rough=0.45)
    mat_slate = make_toon_mat("ATP_SteelSlate", (0.24, 0.28, 0.34), rough=0.50)
    mat_trunk = make_toon_mat("ATP_TreeTrunk", (0.48, 0.31, 0.18), rough=0.80)
    mat_grate = make_toon_mat("ATP_TreeGrate", (0.34, 0.36, 0.40), rough=0.75)

    # 1) RED STEEL ARCH PEDESTRIAN OVERPASS BRIDGE over Main Avenue (Y=+50)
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

    # 2) GIANT YELLOW-FRAMED CORNER BILLBOARDS (Facing cleanly onto Main Avenue!)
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
        nx, ny = math.sin(yaw), -math.cos(yaw)
        make_uv_quad_panel(f"{bname}_Art", (loc[0] + nx * 0.34, loc[1] + ny * 0.34, loc[2]), bw, bh, bb_mats[bkey], col_str, rot_deg=rot)

    # 3) NEAT COMPACT SHARED-MESH FACETED TREES (3 prototypes: Green, Pink Blossom, Autumn Orange -> tiny GLB!)
    tree_protos = []
    for ci, cname in enumerate(("Green", "Pink", "Orange")):
        # Build single combined trunk + 2-lobe tidy crown mesh (radius ~1.25m, total H ~4.5m -> never swallows sidewalk!)
        t_parts = [
            make_uv_cyl(f"_tp_tr_{ci}", (0, 0, 1.35), 0.20, 2.7, mat_trunk, col_proto, segs=7, r2=0.14),
            make_ico(f"_tp_c1_{ci}", (0, 0, 3.15), (1.32, 1.32, 1.18), tree_mats[ci], col_proto, subdiv=1),
            make_ico(f"_tp_c2_{ci}", (0.45, 0.22, 3.65), (0.85, 0.85, 0.78), tree_mats[ci], col_proto, subdiv=1),
        ]
        bpy.ops.object.select_all(action='DESELECT')
        for o in t_parts:
            o.select_set(True)
        bpy.context.view_layer.objects.active = t_parts[0]
        bpy.ops.object.join()
        tp = bpy.context.view_layer.objects.active
        tp.name = f"Proto_ATPTree_{cname}"
        tp_ink = add_ink_hull_from_mesh(tp, 0.055, col_proto)
        tree_protos.append((tp.data, tp_ink.data))

    t_cnt = 0
    def put_tree(x, y, z, ci, sc=1.0, yaw=0.0, col=col_trees):
        nonlocal t_cnt
        md, idata = tree_protos[ci % 3]
        o = bpy.data.objects.new(f"Tree_{t_cnt}", md)
        oi = bpy.data.objects.new(f"Tree_{t_cnt}_Ink", idata)
        for obj in (o, oi):
            obj.location = (x, y, z)
            obj.rotation_euler = (0, 0, math.radians(yaw))
            obj.scale = (sc, sc, sc)
            col.objects.link(obj)
        oi.visible_shadow = False
        t_cnt += 1

    # Tidy curb trees lining BOTH sides of Main Avenue (Green + Pink Blossom accents — clear of bus stop!)
    for ti, ty in enumerate([-98, -86, -74, -62, -36, -24, 1, 13, 21, 43, 57, 67, 75, 100, 114, 128]):
        c_idx = 1 if (ti % 4 == 1) else 0
        put_tree(-8.9, ty, 0.18, c_idx, sc=0.92, yaw=ti * 47)
        if abs(ty - 6) > 4:  # Keep Main Bus Stop at (10.5, 6) cleanly open!
            put_tree(8.9, ty, 0.18, c_idx, sc=0.92, yaw=ti * 63)

    # 4) ORGANIC CENTRAL PARK (X=72..156, Y=-40..+48 — exact right side of 1000327596.jpg!)
    mat_grass = make_toon_mat("ATP_CParkGrass", (0.35, 0.75, 0.28), rough=0.84)
    mat_path  = make_toon_mat("ATP_CParkPath", (0.95, 0.89, 0.74), rough=0.80)
    mat_lake  = make_toon_mat("ATP_CParkLake", (0.24, 0.68, 0.92), rough=0.14, coat=0.75)
    mat_stone = make_toon_mat("ATP_CParkStone", (0.91, 0.91, 0.93), rough=0.60)
    flag_mats = [make_toon_mat("ATP_FR", (0.92, 0.26, 0.24)), make_toon_mat("ATP_FY", (0.98, 0.80, 0.20)), make_toon_mat("ATP_FB", (0.24, 0.60, 0.92))]

    make_uv_box("CPark_Lawn", (114, 4, 0.14), (84.0, 88.0, 0.28), mat_grass, col_park, ink=0.06)

    # Organic Multi-Lobe Blue Pond + Curved Cream Shore Ring (no rigid flat circle!)
    for li, (lx, ly, lr, sx, sy) in enumerate([(120, -4, 18.0, 1.15, 0.95), (132, 6, 12.5, 1.0, 1.15)]):
        make_uv_cyl(f"CPark_PathRing_{li}", (lx, ly, 0.29), lr + 6.5, 0.06, mat_path, col_park, segs=28, sx_scale=sx, sy_scale=sy)
        make_uv_cyl(f"CPark_Shore_{li}",    (lx, ly, 0.31), lr + 2.4, 0.06, mat_grass, col_park, segs=28, sx_scale=sx, sy_scale=sy)
        make_uv_cyl(f"CPark_Lake_{li}",     (lx, ly, 0.34), lr,       0.06, mat_lake, col_park, segs=28, sx_scale=sx, sy_scale=sy, ink=0.07)

    # Winding Cream Walking Paths + Round Festival Fountain Plaza (X=86, Y=18)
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

    # 38 Lush Green, Autumn-Orange & Pink Blossom Park Trees clustered around lake & paths!
    rng = random.Random(303)
    park_spots = [
        (76, 38, 0), (82, 42, 0), (90, 39, 2), (98, 41, 0), (108, 38, 0), (118, 40, 1), (130, 39, 0), (144, 36, 2), (149, 28, 0),
        (76, 26, 2), (76,  4, 0), (77, -8, 2), (76, -22, 0), (78, -33, 0), (88, -34, 2), (98, -35, 0), (108, -34, 0), (118, -35, 2),
        (132, -33, 0), (146, -28, 0), (150, -14, 1), (150, 2, 0), (148, 16, 2), (100, 26, 0), (106, 22, 2), (96, 3, 0),
        (98, -4, 0), (94, -22, 2), (112, 26, 0), (124, 26, 1), (136, 26, 0), (142, -16, 2), (104, 8, 0), (84, -26, 0),
    ]
    for ti, (tx, ty, ci) in enumerate(park_spots):
        put_tree(tx, ty, 0.28, ci, sc=rng.uniform(0.95, 1.38), yaw=rng.uniform(0, 360), col=col_park)

    slog(f"[PASS LANDMARKS & PARK V2] Instanced {t_cnt} neat shared-mesh trees + organic park lake & billboards.")

# ==============================================================================
# 7. FIXED WALK-IN ROUTE-12 BUS + ALIGNED 2+2 LANE TRAFFIC + GLB STREET PROPS
# ==============================================================================
def build_fixed_route12_bus(col_veh, loc=(4.4, 5.5, 0.07)):
    """Zero-wheel-clipping Walk-In Blue & Cream Route 12 City Bus w/ orange seats, yellow poles & roof hatch!"""
    bx, by, bz = loc
    mat_blue  = make_toon_mat("ATP_BusBlue", (0.20, 0.50, 0.84), rough=0.48)
    mat_cream = make_toon_mat("ATP_BusCream", (0.96, 0.94, 0.88), rough=0.58)
    mat_glass = make_toon_mat("ATP_BusGlass", (0.64, 0.84, 0.96), rough=0.10, alpha=0.36)
    mat_seat  = make_toon_mat("ATP_BusSeatOrange", (0.92, 0.46, 0.18), rough=0.72)
    mat_pole  = make_toon_mat("ATP_BusPoleYellow", (0.98, 0.80, 0.18), rough=0.40)
    mat_tire  = make_toon_mat("ATP_TireBlack", (0.14, 0.14, 0.18), rough=0.82)
    mat_hub   = make_toon_mat("ATP_HubWhite", (0.86, 0.88, 0.90), rough=0.40)
    mat_light = make_toon_mat("ATP_BusHeadlight", (1.0, 0.94, 0.72), emit_rgb=(1.0, 0.92, 0.65), emit_str=1.2)
    mat_sign  = make_toon_mat("ATP_BusSignAmber", (0.98, 0.76, 0.16), emit_rgb=(1.0, 0.78, 0.18), emit_str=1.4)

    # Raised chassis floor (bottom at bz + 0.56m -> completely clears 0.44m tires!)
    make_uv_box("Bus12_Lower", (bx, by, bz + 1.06), (2.44, 10.4, 1.00), mat_blue, col_veh, ink=0.045)
    make_uv_box("Bus12_BumperF", (bx, by + 5.25, bz + 0.64), (2.52, 0.24, 0.28), mat_cream, col_veh, ink=0.03)
    make_uv_box("Bus12_BumperB", (bx, by - 5.25, bz + 0.64), (2.52, 0.24, 0.28), mat_cream, col_veh, ink=0.03)
    make_uv_box("Bus12_Upper", (bx, by, bz + 2.90), (2.48, 10.4, 0.46), mat_cream, col_veh, ink=0.045)
    make_uv_box("Bus12_Glass", (bx, by, bz + 2.12), (2.38, 10.1, 1.12), mat_glass, col_veh)
    make_uv_box("Bus12_Route12", (bx, by + 5.22, bz + 2.88), (1.30, 0.08, 0.28), mat_sign, col_veh, ink=0.02)
    for sx in (-1.16, 1.16):
        for sy in (-5.0, -1.7, 1.7, 5.0):
            make_uv_box(f"Bus12_Pil_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 2.12), (0.16, 0.24, 1.15), mat_cream, col_veh)
    make_uv_box("Bus12_RoofHatch", (bx, by + 1.0, bz + 3.20), (1.15, 1.15, 0.16), mat_blue, col_veh, ink=0.04)
    for ri, ry in enumerate((-3.8, -2.4, -1.0, 0.4, 1.8, 3.2)):
        for sx in (-0.80, 0.80):
            make_uv_box(f"Bus12_Seat_{ri}_{int(sx*10)}", (bx + sx, by + ry, bz + 1.32), (0.60, 0.62, 0.70), mat_seat, col_veh)
        make_uv_cyl(f"Bus12_Pole_{ri}", (bx - 0.34, by + ry, bz + 2.02), 0.032, 1.85, mat_pole, col_veh, segs=6)
    # 4 Cleanly Positioned Wheels w/ White Hubcaps (axle X, tucked cleanly beneath chassis!)
    for sx in (-1.18, 1.18):
        for sy in (-3.1, 3.1):
            make_uv_cyl(f"Bus12_W_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 0.44), 0.44, 0.30, mat_tire, col_veh, segs=16, rot_deg=(0, 90, 0), ink=0.035)
            make_uv_cyl(f"Bus12_Hub_{int(sx*10)}_{int(sy*10)}", (bx + sx + (0.04 if sx > 0 else -0.04), by + sy, bz + 0.44), 0.22, 0.28, mat_hub, col_veh, segs=12, rot_deg=(0, 90, 0))
    for sx in (-0.82, 0.82):
        make_uv_box(f"Bus12_HL_{int(sx*10)}", (bx + sx, by + 5.24, bz + 0.90), (0.40, 0.08, 0.22), mat_light, col_veh)

def build_shared_cartoon_cars(col_veh, col_proto):
    """Creates 6 shared low-poly outlined cartoon car prototypes (Taxi + 5 colors) & places 18 cars in neat 2+2 lanes!"""
    mat_win  = make_toon_mat("ATP_CarGlass", (0.58, 0.82, 0.96), rough=0.14)
    mat_tire = make_toon_mat("ATP_TireBlack", (0.14, 0.14, 0.18), rough=0.82)
    mat_sign = make_toon_mat("ATP_TaxiSign", (0.98, 0.98, 0.99), emit_rgb=(1.0, 0.96, 0.78), emit_str=0.8)

    car_defs = {
        "taxi":   ((0.98, 0.78, 0.14), True),
        "red":    ((0.90, 0.25, 0.24), False),
        "blue":   ((0.26, 0.50, 0.88), False),
        "green":  ((0.26, 0.74, 0.42), False),
        "purple": ((0.58, 0.34, 0.80), False),
        "orange": ((0.96, 0.52, 0.18), False),
    }
    protos = {}
    for k, (rgb, is_t) in car_defs.items():
        mb = make_toon_mat(f"ATP_Car_{k}", rgb, rough=0.45, coat=0.30)
        parts = [
            make_uv_box(f"_cp_b_{k}", (0, 0, 0.64), (1.88, 4.30, 0.66), mb, col_proto),
            make_uv_box(f"_cp_c_{k}", (0, -0.1, 1.24), (1.64, 2.30, 0.56), mat_win, col_proto),
        ]
        if is_t:
            parts.append(make_uv_box(f"_cp_t_{k}", (0, -0.1, 1.62), (0.64, 0.26, 0.20), mat_sign, col_proto))
        for sx in (-0.90, 0.90):
            for sy in (-1.28, 1.28):
                parts.append(make_uv_cyl(f"_cp_w_{k}_{int(sx*10)}_{int(sy*10)}", (sx, sy, 0.34), 0.34, 0.24, mat_tire, col_proto, segs=12, rot_deg=(0, 90, 0)))
        bpy.ops.object.select_all(action='DESELECT')
        for o in parts:
            o.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]
        bpy.ops.object.join()
        cp = bpy.context.view_layer.objects.active
        cp.name = f"Proto_ATPCar_{k}"
        cp_ink = add_ink_hull_from_mesh(cp, 0.04, col_proto)
        protos[k] = (cp.data, cp_ink.data)

    # Neat 2+2 parallel lanes matching 1000327597.jpg & 1000327598.jpg (Northbound X=+2.2,+5.4; Southbound X=-2.2,-5.4)!
    spawns = [
        ("taxi",   ( 2.2, 16.0, 0.07),   0), ("red",    (-2.2,  14.0, 0.07), 180),
        ("blue",   (-5.4,  8.0, 0.07), 180), ("taxi",   (-2.2,   4.0, 0.07), 180),
        ("green",  (-2.2, -16.0, 0.07), 180),("purple", (-5.4, -22.0, 0.07), 180),
        ("orange", ( 2.2, -18.0, 0.07),  0), ("taxi",   ( 5.4, -26.0, 0.07),   0),
        ("red",    ( 2.2, -32.0, 0.07),  0), ("blue",   ( 5.4,  44.0, 0.07),   0),
        ("taxi",   ( 2.2,  52.0, 0.07),  0), ("green",  ( 5.4,  62.0, 0.07),   0),
        ("orange", (-2.2,  48.0, 0.07), 180),("purple", (-5.4,  58.0, 0.07), 180),
        ("taxi",   (-2.2,  72.0, 0.07), 180),("red",    (22.0,  34.8, 0.07), -90),
        ("taxi",   (-24.0, 29.2, 0.07),  90),("blue",   (36.0,  29.2, 0.07),  90),
    ]
    for si, (k, loc, yaw) in enumerate(spawns):
        md, idata = protos[k]
        o = bpy.data.objects.new(f"TrafficCar_{si}", md)
        oi = bpy.data.objects.new(f"TrafficCar_{si}_Ink", idata)
        for obj in (o, oi):
            obj.location = Vector(loc)
            obj.rotation_euler = (0, 0, math.radians(yaw))
            col_veh.objects.link(obj)
        oi.visible_shadow = False

def populate_uploaded_glb_props(in_dir, work_dir, col_props, col_proto):
    slog("=== Loading & Placing Uploaded atp-world-assets-v1 GLB Street/Cafe/Park Props ===")
    all_glbs = []
    for zname in (
        "atp_mehpoly_cafe_props.zip", "atp_mehpoly_street_props.zip",
        "atp_mehpoly_shipping_props.zip", "atp_shuriken_town_park_kit.zip",
        "atp_street_50_glb.zip",
    ):
        zp = os.path.join(in_dir, zname)
        if os.path.exists(zp):
            dst = os.path.join(work_dir, zname[:-4])
            os.makedirs(dst, exist_ok=True)
            with zipfile.ZipFile(zp) as zf:
                zf.extractall(dst)
            for r, _, fs in os.walk(dst):
                for fn in fs:
                    if fn.lower().endswith(".glb"):
                        all_glbs.append(os.path.join(r, fn))
    all_glbs.sort()

    def load_p(key, sub, th):
        hit = next((p for p in all_glbs if sub in os.path.basename(p).lower()), None)
        if not hit:
            return None
        before = set(bpy.data.objects)
        try:
            bpy.ops.import_scene.gltf(filepath=hit)
        except Exception:
            return None
        added = [o for o in bpy.data.objects if o not in before]
        ms = []
        for o in added:
            if o.type == 'MESH' and len(o.data.vertices) > 0:
                mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw
                ms.append(o)
            else:
                bpy.data.objects.remove(o, do_unlink=True)
        if not ms:
            return None
        bpy.ops.object.select_all(action='DESELECT')
        for m in ms:
            m.select_set(True)
        bpy.context.view_layer.objects.active = ms[0]
        if len(ms) > 1:
            bpy.ops.object.join()
        obj = bpy.context.view_layer.objects.active
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        mn = Vector((1e9, 1e9, 1e9)); mx = Vector((-1e9, -1e9, -1e9))
        for c in obj.bound_box:
            p = Vector(c)
            mn.x = min(mn.x, p.x); mn.y = min(mn.y, p.y); mn.z = min(mn.z, p.z)
            mx.x = max(mx.x, p.x); mx.y = max(mx.y, p.y); mx.z = max(mx.z, p.z)
        sc = th / max(mx.z - mn.z, 1e-4)
        shift = Vector((-0.5 * (mn.x + mx.x), -0.5 * (mn.y + mx.y), -mn.z))
        for v in obj.data.vertices:
            v.co = (v.co + shift) * sc
        obj.data.update()
        obj.name = f"Proto_ATP_{key}"
        link_only(obj, col_proto)
        return obj

    protos = {}
    for k, sub, th in [
        ("cafe_set",   "outdoor_set_green",   2.25),
        ("streetlamp", "prop_streetlamp",     5.20),
        ("traffic_lt", "traffic_light",       4.70),
        ("bench",      "prop_bench",          0.88),
        ("hydrant",    "prop_hydrant",        0.80),
        ("bus_stop",   "town-bus-stop",       2.85),
        ("vending",    "prop_vending_cola",   1.90),
        ("hotdog",     "prop_hotdogcart",     2.20),
        ("gazebo",     "park-gazebo",         4.20),
        ("picnic",     "park-picnic-area",    1.10),
        ("clock",      "town-square-clock",   4.50),
        ("bakery_van", "veh_van_bakery",      2.45),
    ]:
        p = load_p(k, sub, th)
        if p:
            protos[k] = p

    def put(k, name, loc, yaw=0.0):
        p = protos.get(k)
        if not p:
            return
        o = bpy.data.objects.new(name, p.data)
        o.location = Vector(loc)
        o.rotation_euler = (0, 0, math.radians(yaw))
        col_props.objects.link(o)

    for i, cy in enumerate([5, 16, 46, 62]):
        put("cafe_set",   f"AveCafeW_{i}",  (-10.8, cy, 0.18), yaw=90)
        put("cafe_set",   f"AveCafeE_{i}",  ( 10.8, cy, 0.18), yaw=-90)
    for i, ly in enumerate([-38, -18, 2, 22, 42, 68, 98]):
        put("streetlamp", f"AveLampW_{i}",  (-8.4, ly, 0.18), yaw=-90)
        put("streetlamp", f"AveLampE_{i}",  ( 8.4, ly, 0.18), yaw=90)
    for i, (tx, ty, yaw) in enumerate([(-8.6, 24.0, 0), (8.6, 40.0, 180), (-8.6, -16.0, 0), (8.6, 0.0, 180)]):
        put("traffic_lt", f"AveTLight_{i}", (tx, ty, 0.18), yaw=yaw)
    put("bus_stop",   "MainBusStop_1",  ( 10.6,  5.5, 0.18), yaw=-90)
    put("vending",    "MainVending_1",  (-11.4, 10.0, 0.18), yaw=90)
    put("hotdog",     "ParkHotDog_1",   ( 79.0, 13.0, 0.30), yaw=-45)
    put("gazebo",     "ParkGazebo_1",   ( 96.0, 32.0, 0.28), yaw=20)
    put("picnic",     "ParkPicnic_1",   ( 88.0, -22.0, 0.28), yaw=15)
    put("clock",      "ParkClock_1",    ( 76.0, 26.0, 0.28), yaw=0)
    # Properly align Bakery Van parallel to Southbound lane (inspect long axis dx vs dy -> ZERO sideways blocking!)
    if "bakery_van" in protos:
        vp = protos["bakery_van"]
        xs = [c[0] for c in vp.bound_box]; ys = [c[1] for c in vp.bound_box]
        v_yaw = 90.0 if (max(xs) - min(xs)) > (max(ys) - min(ys)) else 0.0
        put("bakery_van", "AveBakeryVan_1", (-5.4, 18.0, 0.07), yaw=v_yaw + 180.0)
    for i, by in enumerate([10, 48, 66]):
        put("bench",   f"AveBench_{i}", ( 10.8, by, 0.18), yaw=-90)
        put("hydrant", f"AveHydr_{i}",  (-8.3, by + 3, 0.18), yaw=0)

    col_proto.hide_viewport = True
    col_proto.hide_render = True

# ==============================================================================
# 8. FAST FREE-CPU QA RENDERER + FULL CITY .GLB EXPORTER!
# ==============================================================================
def configure_fast_qa(rx, ry, samples=3):
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'BLENDER_WORKBENCH'):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", samples), ("use_raytracing", False),
        ("use_volumetric_shadows", False), ("use_gtao", False),
        ("shadow_ray_count", 1), ("shadow_step_count", 2), ("shadow_resolution_scale", 0.5),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = -0.10
    return sc

def aim_cam(cam, loc, target, lens=26.0):
    cam.location = Vector(loc)
    cam.data.lens = lens
    cam.data.clip_end = 2500.0
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def stitch_grid_png(img_paths, cols, out_png):
    imgs = []
    for p in img_paths:
        im = bpy.data.images.load(p, check_existing=False)
        w, h = im.size[0], im.size[1]
        arr = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))
        bpy.data.images.remove(im)
        imgs.append(arr)
    h, w, _ = imgs[0].shape
    rows = math.ceil(len(imgs) / float(cols))
    canvas = np.ones((rows * h, cols * w, 4), dtype=np.float32) * 0.08
    canvas[:, :, 3] = 1.0
    for idx, arr in enumerate(imgs):
        r, c = idx // cols, idx % cols
        y0, x0 = (rows - 1 - r) * h, c * w
        canvas[y0:y0 + h, x0:x0 + w] = arr
    out_im = bpy.data.images.new("_st", width=cols * w, height=rows * h, alpha=True)
    out_im.pixels.foreach_set(canvas.ravel())
    out_im.filepath_raw = out_png
    out_im.file_format = 'PNG'
    out_im.save()
    bpy.data.images.remove(out_im)

def append_hero_at(hero_blend, loc, yaw_deg, col):
    with bpy.data.libraries.load(hero_blend, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    for o in objs:
        col.objects.link(o)
        if o.type == 'ARMATURE':
            if o.animation_data:
                o.animation_data.action = None
            o.location = Vector(loc)
            o.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    return objs

def render_v2_qas(out_dir, hero_blend):
    sc = configure_fast_qa(1024, 576, samples=3)
    cam = bpy.data.objects.new("ATP_QACam", bpy.data.cameras.new("ATP_QACam"))
    bpy.context.scene.collection.objects.link(cam)
    sc.camera = cam

    col_h = get_col("QA_HeroScale")
    hero_objs = append_hero_at(hero_blend, (8.5, 5.2, 0.18), -110.0, col_h)

    # 1) EXACT 1000327594.jpg ANGLE: Golden Ring Halo Tower, Tapered Diagrid, Bay, Sailboats & Misty Mountains!
    aim_cam(cam, (0.0, 74.0, 130.0), (0.0, 155.0, 114.0), lens=22.0)
    sc.render.filepath = os.path.join(out_dir, "atp_p1_v2_golden_ring_vista_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_v2_golden_ring_vista_qa.png")

    # 2) EXACT 1000327596.jpg / 1000327597.jpg ANGLE: Unobstructed Main Avenue, Wall-to-Wall Mid-Rises, X-Crosswalk & Park!
    aim_cam(cam, (10.0, -56.0, 76.0), (10.0, 34.0, 6.0), lens=24.0)
    sc.render.filepath = os.path.join(out_dir, "atp_p1_v2_avenue_topdown_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_v2_avenue_topdown_qa.png")

    # 3) 2x2 Street-Level, Bus+Hero, Central Park & Golden Sunset Check!
    sc.render.resolution_x, sc.render.resolution_y = 720, 405
    panels = []

    aim_cam(cam, (0.0, -4.0, 4.6), (0.0, 48.0, 7.5), lens=28.0)
    pa = os.path.join(out_dir, "_v2_street.png"); sc.render.filepath = pa; bpy.ops.render.render(write_still=True); panels.append(pa)

    aim_cam(cam, (12.8, -2.5, 2.2), (5.2, 5.5, 1.5), lens=32.0)
    pb = os.path.join(out_dir, "_v2_bus.png"); sc.render.filepath = pb; bpy.ops.render.render(write_still=True); panels.append(pb)

    aim_cam(cam, (68.0, -24.0, 26.0), (114.0, 4.0, 2.0), lens=26.0)
    pc = os.path.join(out_dir, "_v2_park.png"); sc.render.filepath = pc; bpy.ops.render.render(write_still=True); panels.append(pc)

    aim_cam(cam, (-245.0, -235.0, 220.0), (0.0, 27.0, 12.0), lens=26.0)
    pd = os.path.join(out_dir, "_v2_skyline.png"); sc.render.filepath = pd; bpy.ops.render.render(write_still=True); panels.append(pd)

    stitch_grid_png(panels, cols=2, out_png=os.path.join(out_dir, "atp_p1_v2_street_bus_park_qa.png"))
    slog("[QA RENDERED] atp_p1_v2_street_bus_park_qa.png")

    for o in hero_objs:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_work")
    tex_dir = os.path.join(out_dir, "_tex")

    sky_dir = os.path.join(work, "skies")
    os.makedirs(sky_dir, exist_ok=True)
    with zipfile.ZipFile(os.path.join(in_dir, "polyhaven_weather_skies_5pack_2k.zip")) as zf:
        zf.extractall(sky_dir)

    clear_scene()
    col_base   = get_col("ATP_PeninsulaBayRoads")
    col_clouds = get_col("ATP_CartoonClouds")
    col_sky    = get_col("ATP_IconicSkyscrapers")
    col_bld    = get_col("ATP_MidRiseBlocks")
    col_str    = get_col("ATP_AvenueLandmarks")
    col_trees  = get_col("ATP_FacetedTrees")
    col_park   = get_col("ATP_CentralPark")
    col_veh    = get_col("ATP_VehiclesAndBus")
    col_props  = get_col("ATP_StreetProps")
    col_proto  = get_col("_ATP_Prototypes")

    # 1) Pack all 5 weather HDRIs AND activate crisp A-ta-place Storybook Daylight Sky!
    weather.setup_weather_system(sky_dir)
    setup_storybook_day_sky()

    tree_mats = [
        make_toon_mat("ATP_LeafGreen",  (0.32, 0.74, 0.28), rough=0.82),
        make_toon_mat("ATP_LeafPink",   (0.96, 0.62, 0.78), rough=0.80),
        make_toon_mat("ATP_LeafOrange", (0.94, 0.50, 0.18), rough=0.82),
    ]

    # 2) Build All City Layers with Real Metric UVs & Crisp Ink Outlines
    build_peninsula_bay_and_roads(col_base, col_clouds, tex_dir)
    build_iconic_skyscrapers(col_sky, tex_dir)
    build_dense_midrises_and_rooftops(col_bld, tex_dir, tree_mats)
    bb_mats = bake_billboard_mats(tex_dir)
    build_avenue_landmarks_park_and_trees(col_str, col_trees, col_park, col_proto, bb_mats, tree_mats)
    build_fixed_route12_bus(col_veh, loc=(4.4, 5.5, 0.07))
    build_shared_cartoon_cars(col_veh, col_proto)
    populate_uploaded_glb_props(in_dir, work, col_props, col_proto)

    # 3) Render Fast Free-CPU QA Sheets
    render_v2_qas(out_dir, os.path.join(in_dir, "hero_main_v4.blend"))

    # 4) Restore GPU-Ready 24-Sample EEVEE Settings & Save Master .blend
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
    out_blend = os.path.join(out_dir, "stryga_atp_city_p1_v2.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED MASTER BLEND] stryga_atp_city_p1_v2.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    # 5) Export Complete Inspectable City .GLB (excluding hidden prototype stash!)
    bpy.ops.object.select_all(action='DESELECT')
    for c in (col_base, col_clouds, col_sky, col_bld, col_str, col_trees, col_park, col_veh, col_props):
        for o in c.objects:
            if o.type == 'MESH':
                o.select_set(True)
    out_glb = os.path.join(out_dir, "stryga_atp_city_p1_v2.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED FULL CITY GLB] stryga_atp_city_p1_v2.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_p1_v2_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
