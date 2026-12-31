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
    bsdf.inputs["Base Color"].default_value = (srgb(0.11), srgb(0.09), srgb(0.17), 1.0)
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

def add_box_hull(name, center, size_xyz, thick, col, rot_deg=(0, 0, 0)):
    """Exact mitered inverted-hull comic ink outline box (zero shadow blotches, 24 verts!)."""
    me = bpy.data.meshes.new(f"{name}_InkM")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz[0] + 2.0 * thick, size_xyz[1] + 2.0 * thick, size_xyz[2] + 2.0 * thick
    for v in bm.verts:
        v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(make_ink_mat())
    o = bpy.data.objects.new(f"{name}_Ink", me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    o.visible_shadow = False
    col.objects.link(o)
    return o

def make_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts:
        v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    if ink > 0.0:
        add_box_hull(name, center, size_xyz, ink, col, rot_deg=rot_deg)
    return o

def make_cyl(name, center, r1, h, mat, col, segs=16, rot_deg=(0, 0, 0), r2=None, ink=0.0, smooth=False):
    r2 = r1 if r2 is None else r2
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM")
        bmi = bmesh.new()
        bmesh.ops.create_cone(bmi, cap_ends=True, cap_tris=False, segments=segs, radius1=r1 + ink, radius2=r2 + ink, depth=h + 2.0 * ink)
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces)
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i)
        bmi.free()
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = Vector(center)
        oi.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        oi.visible_shadow = False
        col.objects.link(oi)
    return o

def make_ico(name, center, radius_xyz, mat, col, subdiv=1, ink=0.0):
    """Faceted low-poly cartoon foliage / cloud / sphere with crisp comic ink hull!"""
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    rx, ry, rz = radius_xyz
    for v in bm.verts:
        v.co = Vector((v.co.x * rx, v.co.y * ry, v.co.z * rz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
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
        me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i)
        oi.location = Vector(center)
        oi.visible_shadow = False
        col.objects.link(oi)
    return o

# ==============================================================================
# 1. PROCEDURAL 2D CARTOON TEXTURES (WINDOWS, STRIPED AWNINGS & VECTOR BILLBOARDS!)
# ==============================================================================
def save_rgba_png(arr, path):
    h, w, _ = arr.shape
    img = bpy.data.images.new("_tmp_p", width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.clip(arr, 0.0, 1.0).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def make_tex_mat(name, png_path, rough=0.65, spec=0.22, emit_strength=0.0):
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
    bsdf.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if emit_strength > 0.0 and "Emission Color" in bsdf.inputs:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

def bake_facade_material(tex_dir, name, wall_rgb, win_rgb, frame_rgb, cols=4, rows=6,
                         style="midrise", glow_prob=0.28):
    """Bakes crisp cartoon outlined window grids (matches A ta place colorful buildings & blue glass towers!)."""
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, f"fac_{name}.png")
    W, H = 512, 512
    img = np.ones((H, W, 4), dtype=np.float32)
    img[:, :, :3] = np.array(wall_rgb, dtype=np.float32)
    ink = np.array([0.13, 0.11, 0.20], dtype=np.float32)
    win = np.array(win_rgb, dtype=np.float32)
    win_hi = np.clip(win + 0.16, 0.0, 1.0)
    win_warm = np.array([1.0, 0.88, 0.56], dtype=np.float32)
    frm = np.array(frame_rgb, dtype=np.float32)
    rng = np.random.default_rng(abs(hash(name)) % (2**31))

    if style == "diagrid":
        # Blue Diagrid Glass Tower (exact tower right of Golden Ring in 1000327594.jpg!)
        yy, xx = np.mgrid[0:H, 0:W]
        diag1 = np.abs(((xx + yy) % 64) - 32) < 3
        diag2 = np.abs(((xx - yy) % 64) - 32) < 3
        horiz = (yy % 32) < 3
        # Subtle sky reflection diagonal bands
        refl = 0.08 * np.sin((xx + yy * 0.4) * 0.04)
        img[:, :, :3] = np.clip(win + refl[:, :, None], 0.0, 1.0)
        img[diag1 | diag2 | horiz, :3] = frm
    else:
        cw, ch = W // cols, H // rows
        pad_x = int(cw * (0.12 if style == "glass_tower" else 0.18))
        pad_y = int(ch * (0.12 if style == "glass_tower" else 0.20))
        for r in range(rows):
            for c in range(cols):
                x0, x1 = c * cw + pad_x, (c + 1) * cw - pad_x
                y0, y1 = r * ch + pad_y, (r + 1) * ch - pad_y
                # Crisp dark ink border + window frame
                img[max(0, y0 - 3):min(H, y1 + 3), max(0, x0 - 3):min(W, x1 + 3), :3] = ink
                img[y0:y1, x0:x1, :3] = frm
                ix0, ix1, iy0, iy1 = x0 + 4, x1 - 4, y0 + 4, y1 - 4
                if ix1 > ix0 and iy1 > iy0:
                    is_lit = rng.random() < glow_prob
                    img[iy0:iy1, ix0:ix1, :3] = win_warm if is_lit else win
                    # Crisp cartoon diagonal glass sheen!
                    if not is_lit:
                        for dy in range(iy0, iy1):
                            sx = ix0 + int((dy - iy0) * 0.65)
                            if sx + 5 < ix1:
                                img[dy, sx:sx + 5, :3] = win_hi
                # Subtle horizontal floor ledge line
                ly = r * ch
                img[ly:min(H, ly + 4), :, :3] = np.clip(np.array(wall_rgb) * 0.84, 0.0, 1.0)

    save_rgba_png(img, p)
    return make_tex_mat(f"Mat_Fac_{name}", p, rough=0.58 if style != "midrise" else 0.78, spec=0.28)

def bake_billboard_materials(tex_dir):
    """Bakes 4 vibrant A-ta-place 2D cartoon vector billboards (Burger, Saturn Space, Bar Chart, Cat Icon!)."""
    os.makedirs(tex_dir, exist_ok=True)
    mats = {}
    W, H = 512, 320
    yy, xx = np.mgrid[0:H, 0:W]
    ink = np.array([0.11, 0.09, 0.18], dtype=np.float32)

    def draw_circle(arr, cx, cy, r, col, outline=5):
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        if outline > 0:
            arr[(d <= r + outline) & (d >= r), :3] = ink
        arr[d < r, :3] = np.array(col, dtype=np.float32)

    def draw_rect(arr, x0, y0, x1, y1, col, outline=4):
        if outline > 0:
            arr[max(0, y0 - outline):min(H, y1 + outline), max(0, x0 - outline):min(W, x1 + outline), :3] = ink
        arr[max(0, y0):min(H, y1), max(0, x0):min(W, x1), :3] = np.array(col, dtype=np.float32)

    # 1) BURGER BILLBOARD (Warm Golden-Orange Burst + Layered Cartoon Burger!)
    b1 = np.ones((H, W, 4), dtype=np.float32)
    b1[:, :, :3] = np.array([0.98, 0.74, 0.18], dtype=np.float32)
    draw_circle(b1, 256, 160, 118, (0.99, 0.86, 0.36), outline=0)
    draw_rect(b1, 148, 72, 364, 110, (0.86, 0.56, 0.24), outline=6)   # bottom bun
    draw_rect(b1, 138, 110, 374, 142, (0.42, 0.20, 0.12), outline=6)  # patty
    draw_rect(b1, 144, 142, 368, 160, (0.98, 0.82, 0.14), outline=5)  # cheese
    draw_rect(b1, 140, 160, 372, 178, (0.28, 0.74, 0.28), outline=5)  # lettuce
    draw_circle(b1, 256, 180, 108, (0.90, 0.58, 0.24), outline=6)     # top bun dome
    b1[:180, :, :] = b1[:180, :, :]  # keep bottom layers crisp
    draw_rect(b1, 140, 160, 372, 178, (0.28, 0.74, 0.28), outline=5)
    draw_rect(b1, 144, 142, 368, 160, (0.98, 0.82, 0.14), outline=5)
    draw_rect(b1, 138, 110, 374, 142, (0.42, 0.20, 0.12), outline=6)
    draw_rect(b1, 148, 72, 364, 110, (0.86, 0.56, 0.24), outline=6)
    p1 = os.path.join(tex_dir, "bb_burger.png"); save_rgba_png(b1, p1)
    mats["burger"] = make_tex_mat("Mat_BB_Burger", p1, rough=0.4, emit_strength=0.45)

    # 2) SATURN / SPACE BILLBOARD (Deep Indigo Sky + Coral Planet + Gold Ring + Stars!)
    b2 = np.ones((H, W, 4), dtype=np.float32)
    b2[:, :, :3] = np.array([0.14, 0.16, 0.42], dtype=np.float32)
    for sx, sy, sr in [(64, 250, 8), (430, 260, 10), (96, 80, 6), (420, 95, 7), (355, 240, 5)]:
        draw_circle(b2, sx, sy, sr, (1.0, 0.94, 0.62), outline=0)
    draw_circle(b2, 256, 160, 78, (0.92, 0.42, 0.30), outline=6)
    # Tilted elliptical Saturn ring
    dx, dy = (xx - 256.0), (yy - 160.0)
    rx = dx * math.cos(0.32) + dy * math.sin(0.32)
    ry = -dx * math.sin(0.32) + dy * math.cos(0.32)
    ring_d = np.sqrt((rx / 145.0) ** 2 + (ry / 32.0) ** 2)
    ring_mask = (ring_d > 0.72) & (ring_d < 1.05) & (yy < 178)
    b2[ring_mask, :3] = np.array([0.98, 0.80, 0.28], dtype=np.float32)
    p2 = os.path.join(tex_dir, "bb_space.png"); save_rgba_png(b2, p2)
    mats["space"] = make_tex_mat("Mat_BB_Space", p2, rough=0.4, emit_strength=0.45)

    # 3) LEVEL-UP / FINANCE CHART BILLBOARD (Vibrant Cyan + Colorful Rising Bars + Arrow!)
    b3 = np.ones((H, W, 4), dtype=np.float32)
    b3[:, :, :3] = np.array([0.16, 0.66, 0.86], dtype=np.float32)
    draw_rect(b3, 44, 42, 468, 278, (0.97, 0.97, 0.99), outline=6)
    bars = [(90, 120, (0.94, 0.34, 0.32)), (170, 165, (0.98, 0.72, 0.18)), (250, 205, (0.28, 0.76, 0.42)), (330, 248, (0.56, 0.34, 0.88))]
    for bx, bh, bc in bars:
        draw_rect(b3, bx, 60, bx + 56, bh, bc, outline=5)
    p3 = os.path.join(tex_dir, "bb_chart.png"); save_rgba_png(b3, p3)
    mats["chart"] = make_tex_mat("Mat_BB_Chart", p3, rough=0.4, emit_strength=0.45)

    # 4) CUTE CAT / CAFE BILLBOARD (Soft Mint + Orange Cartoon Cat Face!)
    b4 = np.ones((H, W, 4), dtype=np.float32)
    b4[:, :, :3] = np.array([0.52, 0.86, 0.76], dtype=np.float32)
    draw_circle(b4, 256, 152, 86, (0.98, 0.64, 0.28), outline=6)
    draw_circle(b4, 224, 164, 12, (0.12, 0.10, 0.18), outline=0)
    draw_circle(b4, 288, 164, 12, (0.12, 0.10, 0.18), outline=0)
    draw_circle(b4, 256, 136, 10, (0.95, 0.42, 0.48), outline=0)
    p4 = os.path.join(tex_dir, "bb_cat.png"); save_rgba_png(b4, p4)
    mats["cat"] = make_tex_mat("Mat_BB_Cat", p4, rough=0.4, emit_strength=0.45)

    return mats

def make_uv_quad_panel(name, center, w, h, mat, col, rot_deg=(0, 0, 0)):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    v0 = bm.verts.new((-w * 0.5, 0.0, -h * 0.5))
    v1 = bm.verts.new(( w * 0.5, 0.0, -h * 0.5))
    v2 = bm.verts.new(( w * 0.5, 0.0,  h * 0.5))
    v3 = bm.verts.new((-w * 0.5, 0.0,  h * 0.5))
    f = bm.faces.new((v0, v1, v2, v3))
    f.loops[0][uv].uv = (0, 0); f.loops[1][uv].uv = (1, 0)
    f.loops[2][uv].uv = (1, 1); f.loops[3][uv].uv = (0, 1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    return o

# ==============================================================================
# 2. COASTAL PENINSULA, OCEAN BAY, SAILBOATS, DISTANT SKYLINE & PUFFY 3D CLOUDS
# ==============================================================================
def build_coastal_peninsula_and_bay(col_base, col_sky):
    slog("=== Building A-Ta-Place Coastal Peninsula, Ocean Bay, Sailboats, Port & 3D Clouds ===")
    mat_cream = make_toon_mat("ATP_CreamSidewalk", (0.94, 0.89, 0.78), rough=0.82)
    mat_asph  = make_toon_mat("Road_Asphalt_ATP", (0.40, 0.44, 0.52), rough=0.76, spec=0.22)
    mat_white = make_toon_mat("ATP_RoadWhite", (0.97, 0.97, 0.99), rough=0.65)
    mat_yell  = make_toon_mat("ATP_RoadYellow", (0.98, 0.78, 0.22), rough=0.65)
    mat_sea   = make_toon_mat("ATP_OceanBay", (0.28, 0.64, 0.84), rough=0.14, spec=0.55, coat=0.75)
    mat_mtn   = make_toon_mat("ATP_MistyMountain", (0.58, 0.76, 0.74), rough=0.92, spec=0.05)
    mat_far_b = make_toon_mat("ATP_DistantCity", (0.64, 0.73, 0.82), rough=0.85, spec=0.05)
    mat_cloud = make_toon_mat("ATP_CartoonCloud", (0.99, 0.99, 1.00), rough=0.90, spec=0.05, emit_rgb=(0.98, 0.99, 1.0), emit_str=0.22)
    mat_wall  = make_toon_mat("ATP_Seawall", (0.82, 0.80, 0.76), rough=0.75)

    # 1) Main Sunlit Cream Downtown Peninsula Deck (X=-175..+175, Y=-130..+160 -> ZERO ugly grass gaps!)
    make_box("Peninsula_GroundDeck", (0, 15, -0.50), (350.0, 290.0, 1.0), mat_cream, col_base)
    make_box("Peninsula_Seawall",    (0, 160.5, -0.60), (354.0, 2.2, 2.2), mat_wall, col_base, ink=0.08)

    # 2) Expansive Shimmering Blue Ocean Bay (Y=+160..+900, X=-900..+900!)
    make_box("Ocean_BayWater", (0, 520, -1.45), (1800.0, 740.0, 0.2), mat_sea, col_base)

    # 3) Tiny White Sailboats dotted across the Ocean Bay (exact signature of 1000327594.jpg!)
    mat_hull = make_toon_mat("ATP_BoatHull", (0.96, 0.42, 0.28), rough=0.65)
    for bi, (bx, by, yaw) in enumerate([(-65, 225, 20), (-18, 260, -15), (42, 240, 35), (95, 280, -25), (140, 235, 10), (-110, 275, -10)]):
        make_box(f"Sailboat_Hull_{bi}", (bx, by, -1.10), (3.4, 1.3, 0.75), mat_hull, col_base, rot_deg=(0, 0, yaw), ink=0.05)
        make_box(f"Sailboat_Sail_{bi}", (bx, by,  0.65), (0.12, 1.8, 3.0), mat_white, col_base, rot_deg=(0, 8, yaw), ink=0.04)

    # 4) Shipping Container Port on West Waterfront Edge (X=-162..-122, Y=135..158)
    port_cols = [
        make_toon_mat("ATP_ContRed",   (0.84, 0.26, 0.22)),
        make_toon_mat("ATP_ContBlue",  (0.22, 0.48, 0.80)),
        make_toon_mat("ATP_ContYell",  (0.94, 0.74, 0.20)),
        make_toon_mat("ATP_ContTeal",  (0.18, 0.62, 0.58)),
    ]
    for ci, (cx, cy, cz) in enumerate([
        (-152, 148, 1.3), (-142, 148, 1.3), (-132, 148, 1.3),
        (-152, 148, 3.9), (-142, 142, 1.3), (-132, 142, 1.3),
    ]):
        make_box(f"Port_Container_{ci}", (cx, cy, cz), (7.8, 2.6, 2.6), port_cols[ci % 4], col_base, ink=0.05)

    # 5) Distant Across-the-Bay City Peninsula + Misty Blue-Green Horizon Mountains (Y=+440..+580!)
    make_box("Far_Peninsula", (-20, 445, -0.5), (520.0, 90.0, 2.0), mat_mtn, col_base)
    rng = random.Random(42)
    for fi in range(42):
        fx = -210 + fi * 10.5 + rng.uniform(-2, 2)
        fh = rng.uniform(14.0, 44.0) * math.exp(-((fx + 30.0) / 145.0) ** 2) + 8.0
        make_box(f"Far_Tower_{fi}", (fx, 420 + rng.uniform(-8, 16), fh * 0.5), (rng.uniform(6, 11), rng.uniform(6, 10), fh), mat_far_b, col_base)

    # Soft Layered Misty Blue-Green Horizon Mountain Silhouettes behind the Far Bay!
    for mi, (mx, my, rx, ry, rz) in enumerate([
        (-220, 540, 140, 65, 58), (-60, 560, 160, 75, 86), (110, 550, 145, 70, 64), (250, 540, 130, 60, 48)
    ]):
        make_ico(f"Far_Mountain_{mi}", (mx, my, -10.0), (rx, ry, rz), mat_mtn, col_base, subdiv=2)

    # 6) 3D Puffy Flat-Shaded Cartoon Clouds floating high in the sky!
    cloud_spots = [(-160, 320, 135), (-30, 370, 155), (120, 340, 142), (240, 360, 150), (-110, 120, 148), (150, 80, 140)]
    for ci, (cx, cy, cz) in enumerate(cloud_spots):
        for offx, offy, offz, r in [(0, 0, 0, 18), (-16, 2, -3, 13), (17, -2, -2, 14), (6, 4, 6, 12)]:
            make_ico(f"Cloud_{ci}_{offx}", (cx + offx, cy + offy, cz + offz), (r * 1.25, r * 0.78, r * 0.65), mat_cloud, col_sky, subdiv=1)

    # 7) CLEAN ROAD NETWORK (Main Ave X=0, East/West Aves X=±62, Cross Streets Y=-50, -10, +30, +85, +135!)
    # Asphalt slightly recessed at Z=0.05 above cream sidewalks? Actually sidewalks sit at Z=0.14 (curb), roads at Z=0.02!
    # Raise Cream Sidewalks cleanly by placing asphalt at Z=0.02 and sidewalk curbs as raised 0.14m block pads!
    make_box("Road_MainAve", (0, 15, 0.03), (16.0, 290.0, 0.06), mat_asph, col_base)
    make_box("Road_WestAve", (-62, 15, 0.03), (14.0, 290.0, 0.06), mat_asph, col_base)
    make_box("Road_EastAve", (62, 15, 0.03), (14.0, 290.0, 0.06), mat_asph, col_base)
    for sy in (-50, -10, 30, 85, 135):
        make_box(f"Road_Cross_{sy}", (0, sy, 0.032), (340.0, 14.0, 0.06), mat_asph, col_base)

    # Double Yellow Centerlines down Main Avenue (segmented between intersections!)
    for seg_i, (y0, y1) in enumerate([(-120, -59), (-41, -19), (-1, 21), (39, 76), (94, 126)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for dx in (-0.18, 0.18):
            make_box(f"MainYLine_{seg_i}_{int(dx*100)}", (dx, yc, 0.072), (0.14, L, 0.014), mat_yell, col_base)

    # Standard Zebra Crosswalks at intersections + Signature DIAGONAL X-SCRAMBLE CROSSWALK at Main Junction (0, 30)!
    def add_zebra_h(tag, cx, cy, w=12.0):
        for k, sx in enumerate(np.linspace(cx - w * 0.45, cx + w * 0.45, 7)):
            make_box(f"ZH_{tag}_{k}", (float(sx), cy, 0.074), (0.65, 2.4, 0.014), mat_white, col_base)

    def add_zebra_v(tag, cx, cy, w=11.0):
        for k, sy in enumerate(np.linspace(cy - w * 0.45, cy + w * 0.45, 6)):
            make_box(f"ZV_{tag}_{k}", (cx, float(sy), 0.074), (2.4, 0.65, 0.014), mat_white, col_base)

    for ix in (-62, 0, 62):
        for iy in (-50, -10, 30, 85, 135):
            add_zebra_h(f"{ix}_{iy}_N", ix, iy + 8.6)
            add_zebra_h(f"{ix}_{iy}_S", ix, iy - 8.6)
            add_zebra_v(f"{ix}_{iy}_E", ix + 9.2, iy)
            add_zebra_v(f"{ix}_{iy}_W", ix - 9.2, iy)

    # Signature Diagonal X-Scramble Crosswalk right at Main Junction (0, 30) — exact detail from 1000327597.jpg!
    for ang in (45.0, -45.0):
        rad = math.radians(ang)
        for k, t in enumerate(np.linspace(-6.5, 6.5, 11)):
            px, py = t * math.cos(rad), 30.0 + t * math.sin(rad)
            make_box(f"XScram_{int(ang)}_{k}", (px, py, 0.076), (0.62, 2.1, 0.014), mat_white, col_base, rot_deg=(0, 0, ang))

    # Green Roundabout Island at Upper Times-Square Intersection (0, 85)!
    mat_park_g = make_toon_mat("ATP_ParkGrass", (0.34, 0.72, 0.28), rough=0.84)
    make_cyl("Roundabout_Curb", (0, 85, 0.14), 5.2, 0.24, mat_cream, col_base, segs=24, ink=0.06)
    make_cyl("Roundabout_Turf", (0, 85, 0.26), 4.6, 0.10, mat_park_g, col_base, segs=24)

    # Raised Cream Sidewalk Curbs along Main Avenue blocks!
    for bi, (y0, y1) in enumerate([(-115, -58), (-42, -18), (-2, 22), (38, 77), (93, 127)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for sgn, st in ((-1, "W"), (1, "E")):
            make_box(f"Curb_Main_{bi}_{st}", (sgn * 10.2, yc, 0.09), (4.2, L, 0.18), mat_cream, col_base)

# ==============================================================================
# 3. EXACT A-TA-PLACE ICONIC SKYSCRAPERS (GOLDEN RING HALO TOWER + SKYLINE!)
# ==============================================================================
def build_iconic_skyscrapers(col_sky, tex_dir, tree_mats):
    slog("=== Building Golden Ring Halo Tower & Exact Iconic A-Ta-Place Skyscrapers ===")
    mat_gold   = make_toon_mat("ATP_GoldRing", (0.96, 0.72, 0.16), rough=0.35, spec=0.45, metal=0.35)
    mat_white  = make_toon_mat("ATP_PureWhite", (0.97, 0.96, 0.94), rough=0.65)
    mat_red    = make_toon_mat("ATP_AccentRed", (0.90, 0.26, 0.22), rough=0.55)
    mat_orange = make_toon_mat("ATP_RoofOrange", (0.94, 0.56, 0.28), rough=0.72)
    mat_slate  = make_toon_mat("ATP_SlateDark", (0.24, 0.28, 0.36), rough=0.55)
    mat_glass1 = bake_facade_material(tex_dir, "sky_blue",   (0.28, 0.58, 0.80), (0.50, 0.78, 0.95), (0.20, 0.38, 0.56), cols=6, rows=10, style="glass_tower", glow_prob=0.14)
    mat_glass2 = bake_facade_material(tex_dir, "sky_diag",   (0.24, 0.52, 0.78), (0.44, 0.74, 0.94), (0.16, 0.34, 0.54), cols=6, rows=10, style="diagrid")
    mat_glass3 = bake_facade_material(tex_dir, "sky_silver", (0.76, 0.80, 0.86), (0.42, 0.66, 0.84), (0.34, 0.40, 0.48), cols=6, rows=10, style="glass_tower", glow_prob=0.16)
    mat_glass4 = bake_facade_material(tex_dir, "sky_teal",   (0.26, 0.64, 0.68), (0.46, 0.82, 0.86), (0.18, 0.40, 0.44), cols=5, rows=9,  style="glass_tower", glow_prob=0.18)

    # 1) SIGNATURE CENTERPIECE: THE GOLDEN RING "HALO TOWER" (X=0, Y=110, Total Height = 152m!)
    hx, hy = 0.0, 110.0
    # Tapered 4-sided blue-glass shaft (base 24m -> crown 16m, height 106m) with bold GOLD vertical corner ribs!
    make_box("HaloTower_Podium", (hx, hy, 5.0), (28.0, 24.0, 10.0), mat_white, col_sky, ink=0.18)
    for ti, (z0, z1, tw, td) in enumerate([(10, 48, 22.0, 18.0), (48, 82, 19.2, 15.6), (82, 108, 16.5, 13.5)]):
        cz, th = 0.5 * (z0 + z1), z1 - z0
        make_box(f"HaloTower_Shaft_{ti}", (hx, hy, cz), (tw, td, th), mat_glass1, col_sky, ink=0.22)
        # Bold Gold Vertical Corner Ribs (exact match to 1000327594.jpg!)
        for sx in (-0.5, 0.5):
            for sy in (-0.5, 0.5):
                make_box(f"HaloTower_GoldRib_{ti}_{int(sx*2)}_{int(sy*2)}",
                         (hx + sx * tw, hy + sy * td, cz), (1.35, 1.35, th + 0.5), mat_gold, col_sky, ink=0.10)
    # White sloped roof cap
    make_box("HaloTower_Cap", (hx, hy, 109.2), (17.2, 14.2, 2.4), mat_white, col_sky, ink=0.16)

    # GIANT FACETED GOLDEN RING (24-segment vertical torus, R=10.5m, tube r=1.8m, centered at Z=121m!)
    ring_z = 121.0
    ring_R, ring_r = 10.5, 1.75
    n_seg = 24
    for si in range(n_seg):
        a0 = 2.0 * math.pi * si / n_seg
        a1 = 2.0 * math.pi * (si + 1) / n_seg
        am = 0.5 * (a0 + a1)
        px = hx + ring_R * math.cos(am)
        pz = ring_z + ring_R * math.sin(am)
        seg_len = 2.0 * ring_R * math.sin(math.pi / n_seg) + 0.55
        make_box(f"HaloTower_RingSeg_{si}", (px, hy, pz), (seg_len, ring_r * 1.9, ring_r * 1.9),
                 mat_gold, col_sky, rot_deg=(0, -math.degrees(am) + 90.0, 0), ink=0.10)

    # FLOATING WHITE SPHERE INSIDE THE GOLDEN RING + NEEDLE SPIRE ON TOP!
    make_ico("HaloTower_WhiteOrb", (hx, hy, ring_z), (4.6, 4.6, 4.6), mat_white, col_sky, subdiv=2, ink=0.16)
    make_cyl("HaloTower_TopSpire", (hx, hy, ring_z + ring_R + 14.0), 0.75, 26.0, mat_white, col_sky, segs=10, r2=0.10, ink=0.08)

    # 2) BLUE DIAGRID NEEDLE TOWER WITH RED TOP BAR (Right of Halo Tower: X=+36, Y=+116, H=122m!)
    dx, dy = 36.0, 116.0
    for ti, (z0, z1, w) in enumerate([(0, 38, 18.0), (38, 72, 13.8), (72, 102, 9.6), (102, 120, 5.2)]):
        make_box(f"DiagTower_{ti}", (dx, dy, 0.5 * (z0 + z1)), (w, w, z1 - z0), mat_glass2, col_sky, ink=0.20)
    make_cyl("DiagTower_Spire", (dx, dy, 125.0), 0.45, 11.0, mat_white, col_sky, segs=8, r2=0.10, ink=0.06)
    make_box("DiagTower_RedBar", (dx, dy, 124.0), (6.5, 0.7, 1.1), mat_red, col_sky, ink=0.08)

    # 3) CURVED OVAL BLUE-GLASS SAIL TOWER (X=+58, Y=+118, H=112m — right of Diagrid Tower!)
    make_cyl("OvalTower_Body", (58, 118, 52.0), 9.5, 104.0, mat_glass1, col_sky, segs=18, r2=6.8, ink=0.22)
    make_ico("OvalTower_Dome", (58, 118, 104.0), (6.8, 6.8, 9.5), mat_glass1, col_sky, subdiv=2, ink=0.18)

    # 4) CYLINDRICAL STRIPED TOWERS WITH GOLD/ORANGE CAPS (Left of Halo Tower & Main Ave!)
    for ci, (cx, cy, r, h, cap_m) in enumerate([
        (-36, 114, 9.2, 116.0, mat_orange),
        (-56, 112, 8.2, 104.0, mat_gold),
        ( 26,  64, 9.6,  92.0, mat_orange),   # Prominent cylindrical tower beside Main Ave in 1000327596.jpg!
        (-28,  68, 9.0,  98.0, mat_gold),
    ]):
        make_cyl(f"CylTower_{ci}", (cx, cy, h * 0.5), r, h, mat_glass3 if ci % 2 == 0 else mat_glass1, col_sky, segs=16, ink=0.20)
        make_cyl(f"CylTower_Ring_{ci}", (cx, cy, h * 0.65), r + 0.4, 2.2, mat_gold, col_sky, segs=16, ink=0.08)
        make_cyl(f"CylTower_Cap_{ci}",  (cx, cy, h + 1.4),  r * 0.86, 2.8, cap_m, col_sky, segs=16, ink=0.12)

    # 5) ART-DECO STEPPED TOWERS & ROOFTOP OBSERVATION SKYSCRAPER (With Sun Target Pad & Red Rails!)
    deco_list = [
        (-86, 108, 22, 20, 108, mat_glass3),
        (-108, 82, 20, 18,  86, mat_glass4),
        (-86,  56, 22, 20,  94, mat_glass1),
        ( 84, 112, 22, 20, 104, mat_glass3),
        (112, 106, 20, 18,  88, mat_glass1),
        ( 90,  68, 22, 18,  84, mat_glass4),
        (-42,  14, 20, 18,  72, mat_glass1),
        ( 42,  14, 20, 18,  76, mat_glass3),
    ]
    for di, (tx, ty, tw, td, th, gm) in enumerate(deco_list):
        make_box(f"Deco_Base_{di}", (tx, ty, th * 0.35), (tw, td, th * 0.70), gm, col_sky, ink=0.20)
        make_box(f"Deco_Mid_{di}",  (tx, ty, th * 0.80), (tw * 0.74, td * 0.74, th * 0.24), gm, col_sky, ink=0.18)
        make_box(f"Deco_Top_{di}",  (tx, ty, th * 0.96), (tw * 0.44, td * 0.44, th * 0.12), mat_white, col_sky, ink=0.14)
        make_cyl(f"Deco_Ant_{di}",  (tx, ty, th + 6.5),  0.35, 13.0, mat_red if di % 2 == 0 else mat_white, col_sky, segs=8, r2=0.08)

    # Rooftop Observation Skyscraper (X=-32, Y=112, H=82m — painted concentric sun/target pad + red railing + trees!)
    ox, oy, oh = -32.0, 112.0, 82.0
    make_box("ObsTower_Body", (ox, oy, oh * 0.5), (22.0, 20.0, oh), mat_glass4, col_sky, ink=0.20)
    make_box("ObsTower_Roof", (ox, oy, oh + 0.3), (22.4, 20.4, 0.6), mat_white, col_sky, ink=0.10)
    make_cyl("ObsTower_Pad1", (ox, oy, oh + 0.68), 6.2, 0.12, mat_orange, col_sky, segs=24)
    make_cyl("ObsTower_Pad2", (ox, oy, oh + 0.76), 3.6, 0.12, mat_gold, col_sky, segs=24)
    for rx, ry, sx, sy in [(ox, oy - 9.8, 21.6, 0.25), (ox, oy + 9.8, 21.6, 0.25), (ox - 10.8, oy, 0.25, 19.6), (ox + 10.8, oy, 0.25, 19.6)]:
        make_box(f"ObsTower_Rail_{int(rx)}_{int(ry)}", (rx, ry, oh + 1.35), (sx, sy, 1.3), mat_red, col_sky, ink=0.04)

    slog("[PASS SKYSCRAPERS] Built Golden Ring Halo Tower + Diagrid, Oval, Cylindrical, Art-Deco & Observation Towers.")

# ==============================================================================
# 4. DENSE WALL-TO-WALL COLORFUL MID-RISE BLOCKS + DETAILED ROOFTOPS
# ==============================================================================
def build_dense_midrise_blocks(col_bld, tex_dir, tree_mats):
    slog("=== Building Dense Wall-to-Wall Colorful A-Ta-Place Mid-Rise Blocks & Detailed Rooftops ===")
    palettes = [
        ("terracotta", (0.86, 0.48, 0.34), (0.46, 0.72, 0.90), (0.96, 0.92, 0.86), (0.94, 0.58, 0.30)),
        ("peach",      (0.95, 0.74, 0.56), (0.48, 0.74, 0.92), (0.98, 0.95, 0.90), (0.92, 0.54, 0.28)),
        ("sage",       (0.68, 0.82, 0.72), (0.44, 0.70, 0.88), (0.94, 0.96, 0.94), (0.56, 0.74, 0.62)),
        ("sky_blue",   (0.42, 0.66, 0.84), (0.64, 0.84, 0.96), (0.94, 0.96, 0.98), (0.34, 0.56, 0.76)),
        ("cream",      (0.94, 0.89, 0.78), (0.46, 0.70, 0.88), (0.86, 0.78, 0.66), (0.88, 0.52, 0.30)),
        ("coral",      (0.84, 0.40, 0.36), (0.52, 0.76, 0.92), (0.96, 0.92, 0.88), (0.48, 0.68, 0.62)),
    ]
    fac_mats = [bake_facade_material(tex_dir, n, w, wn, fr, cols=4, rows=6, style="midrise") for n, w, wn, fr, _ in palettes]
    roof_mats = [make_toon_mat(f"ATP_Roof_{n}", rf, rough=0.78) for n, _, _, _, rf in palettes]
    mat_parapet = make_toon_mat("ATP_ParapetCream", (0.92, 0.88, 0.80), rough=0.76)
    mat_hut_red = make_toon_mat("ATP_RoofHutRed", (0.88, 0.26, 0.22), rough=0.65)
    mat_solar   = make_toon_mat("ATP_SolarBlue", (0.14, 0.24, 0.44), rough=0.30, coat=0.65)
    mat_ac      = make_toon_mat("ATP_ACUnit", (0.76, 0.78, 0.82), rough=0.65)
    mat_deck    = make_toon_mat("ATP_RoofDeckWood", (0.74, 0.52, 0.30), rough=0.72)
    mat_awn_r   = make_toon_mat("ATP_AwnRed", (0.90, 0.26, 0.24), rough=0.72)
    mat_awn_b   = make_toon_mat("ATP_AwnBlue", (0.24, 0.56, 0.86), rough=0.72)
    mat_awn_p   = make_toon_mat("ATP_AwnPurple", (0.56, 0.34, 0.78), rough=0.72)
    awn_mats = [mat_awn_r, mat_awn_b, mat_awn_p]

    rng = random.Random(900)
    b_idx = 0

    def spawn_midrise(cx, cy, w, d, h, pal_i=None, face_ave_dir=0):
        nonlocal b_idx
        pi = rng.randrange(len(palettes)) if pal_i is None else (pal_i % len(palettes))
        # Main building mass with crisp comic ink outline!
        make_box(f"MidBld_{b_idx}", (cx, cy, h * 0.5), (w, d, h), fac_mats[pi], col_bld, ink=0.12)
        # Colored flat roof inset + cream parapet trim rim (exact top-down look of 1000327597.jpg!)
        make_box(f"MidRoofRim_{b_idx}", (cx, cy, h + 0.35), (w + 0.35, d + 0.35, 0.70), mat_parapet, col_bld, ink=0.08)
        make_box(f"MidRoofTop_{b_idx}", (cx, cy, h + 0.48), (w - 0.8, d - 0.8, 0.50), roof_mats[pi], col_bld)

        # Rich Rooftop Clutter (stair hut w/ red cap, solar panel rack, wooden deck, AC vents, mini trees!)
        make_box(f"RoofHut_{b_idx}", (cx - w * 0.22, cy + d * 0.18, h + 1.85), (3.2, 2.8, 2.4), mat_parapet, col_bld, ink=0.06)
        make_box(f"RoofHutCap_{b_idx}", (cx - w * 0.22, cy + d * 0.18, h + 3.20), (3.6, 3.2, 0.45), mat_hut_red, col_bld, ink=0.05)
        if b_idx % 2 == 0:
            make_box(f"RoofSolar_{b_idx}", (cx + w * 0.18, cy - d * 0.15, h + 1.15), (4.2, 2.6, 0.16), mat_solar, col_bld, rot_deg=(18, 0, 0), ink=0.04)
        else:
            make_box(f"RoofDeck_{b_idx}", (cx + w * 0.16, cy - d * 0.14, h + 0.85), (4.6, 3.4, 0.22), mat_deck, col_bld, ink=0.04)
        make_box(f"RoofAC_{b_idx}", (cx + w * 0.24, cy + d * 0.22, h + 1.15), (1.6, 1.2, 1.0), mat_ac, col_bld, ink=0.04)
        # Mini green rooftop planter row (exact detail in 1000327598.jpg!)
        if b_idx % 3 == 0:
            for ti in range(3):
                make_ico(f"RoofBush_{b_idx}_{ti}", (cx - w * 0.30 + ti * 2.2, cy - d * 0.34, h + 1.35), (0.85, 0.85, 0.85), tree_mats[0], col_bld, subdiv=1, ink=0.04)

        # Ground-floor shopfront striped awning facing Main Avenue!
        if face_ave_dir != 0:
            ax = cx + face_ave_dir * (w * 0.5 + 1.05)
            make_box(f"ShopAwn_{b_idx}", (ax, cy, 3.8), (2.1, d * 0.78, 0.32), awn_mats[b_idx % 3], col_bld, rot_deg=(0, face_ave_dir * 16, 0), ink=0.04)
        b_idx += 1

    # Dense Wall-to-Wall Mid-Rise Blocks lining BOTH sides of Main Avenue!
    # Reserved empty slots:
    #   - Part 2 Hero Apartment + Back Alley: X = -22, Y = -28 (West side of Main Ave!)
    #   - Part 3 4-Story School + Courtyard:  X = +36, Y = -32 (East side of Main Ave, right south of Central Park!)
    blocks = [
        # West Side of Main Avenue (X = -22, facing East +1 toward Main Ave!)
        (-22, -96, 18, 18, 20, 0, +1), (-22, -76, 18, 18, 26, 3, +1),
        # (-22, -28 reserved for Part 2 Hero Terracotta Apartment + Brick Back Alley!)
        (-22,   6, 18, 16, 22, 1, +1), (-22,  21, 18, 14, 28, 3, +1),
        (-22,  46, 18, 16, 24, 5, +1), (-22,  62, 18, 14, 30, 2, +1),
        (-22, 102, 18, 16, 26, 4, +1),
        # East Side of Main Avenue (X = +22, facing West -1 toward Main Ave!)
        ( 22, -96, 18, 18, 24, 2, -1), ( 22, -76, 18, 18, 20, 1, -1),
        ( 22,   6, 18, 16, 26, 4, -1), ( 22,  21, 18, 14, 22, 0, -1),
        ( 22,  46, 18, 16, 28, 3, -1),
        ( 22, 102, 18, 16, 24, 5, -1),
        # Second-Row Dense Blocks West (X = -42) & Far West (X = -86..-118)
        (-42, -96, 18, 18, 28, 4, 0), (-42, -76, 18, 18, 22, 2, 0),
        (-42, -32, 18, 20, 24, 1, 0), (-42,  46, 18, 16, 32, 0, 0),
        (-42,  62, 18, 14, 26, 4, 0), (-86, -32, 20, 18, 24, 5, 0),
        (-86, -12, 20, 18, 30, 3, 0), (-86,  14, 20, 18, 26, 1, 0),
        (-112, 14, 20, 18, 34, 2, 0), (-112,-32, 20, 18, 22, 0, 0),
        # Second-Row Dense Blocks East (South of School & North of Central Park!)
        ( 42, -96, 18, 18, 26, 0, 0), ( 42, -76, 18, 18, 22, 3, 0),
        ( 42,  46, 18, 16, 30, 1, 0), ( 42,  64, 18, 16, 24, 2, 0),
        ( 86, -76, 20, 18, 26, 4, 0), (112, -76, 20, 18, 22, 5, 0),
        (114,  68, 22, 18, 32, 0, 0), (138,  96, 20, 18, 28, 3, 0),
    ]
    for cx, cy, w, d, h, pi, fdir in blocks:
        spawn_midrise(cx, cy, w, d, h, pal_i=pi, face_ave_dir=fdir)

    slog(f"[PASS MID-RISE BLOCKS] Built {b_idx} dense wall-to-wall colorful cartoon buildings with decorated rooftops.")

# ==============================================================================
# 5. MAIN AVENUE LANDMARKS: RED ARCH OVERPASS, CORNER BILLBOARDS & FACETED TREES
# ==============================================================================
def build_avenue_landmarks_and_trees(col_str, col_trees, bb_mats, tree_mats):
    slog("=== Building Red Arch Overpass, Yellow-Framed Billboards & Alternating Green/Pink Faceted Trees ===")
    mat_red   = make_toon_mat("ATP_OverpassRed", (0.88, 0.24, 0.22), rough=0.52)
    mat_gold  = make_toon_mat("ATP_BillFrameGold", (0.96, 0.76, 0.18), rough=0.45)
    mat_slate = make_toon_mat("ATP_SteelSlate", (0.24, 0.28, 0.34), rough=0.50)
    mat_trunk = make_toon_mat("ATP_TreeTrunk", (0.48, 0.31, 0.18), rough=0.80)
    mat_grate = make_toon_mat("ATP_TreeGrate", (0.34, 0.36, 0.40), rough=0.75)

    # 1) SIGNATURE RED STEEL ARCH PEDESTRIAN OVERPASS BRIDGE over Main Avenue (Y=+50)!
    by = 50.0
    make_box("Overpass_Deck", (0, by, 5.4), (21.0, 3.6, 0.48), mat_slate, col_str, ink=0.06)
    for dy in (-1.75, 1.75):
        make_box(f"Overpass_Rail_{int(dy*10)}", (0, by + dy, 6.2), (21.0, 0.18, 1.15), mat_red, col_str, ink=0.04)
        # Parabolic red steel arch ribs spanning 19m across Main Avenue!
        for k in range(10):
            t0, t1 = -1.0 + 2.0 * (k / 10.0), -1.0 + 2.0 * ((k + 1) / 10.0)
            tm = 0.5 * (t0 + t1)
            x0, x1 = t0 * 9.5, t1 * 9.5
            z0, z1 = 5.6 + 4.8 * (1.0 - t0 * t0), 5.6 + 4.8 * (1.0 - t1 * t1)
            dx, dz = x1 - x0, z1 - z0
            ang_y = -math.degrees(math.atan2(dz, dx))
            make_box(f"Overpass_Arch_{int(dy*10)}_{k}", (0.5 * (x0 + x1), by + dy, 0.5 * (z0 + z1)),
                     (math.hypot(dx, dz) + 0.15, 0.32, 0.36), mat_red, col_str, rot_deg=(0, ang_y, 0), ink=0.04)
    for sx in (-10.0, 10.0):
        make_box(f"Overpass_Pier_{int(sx)}", (sx, by, 2.7), (1.1, 3.4, 5.4), mat_slate, col_str, ink=0.06)

    # 2) GIANT YELLOW-FRAMED CORNER BILLBOARDS (Times-Square style on Main Ave intersections!)
    billboards = [
        ("BB_Corner1", (-12.8, 21.0, 10.5), 11.5, 7.0, (0, 0,  90), "burger"),
        ("BB_Corner2", ( 12.8, 21.0, 11.5), 11.5, 7.0, (0, 0, -90), "space"),
        ("BB_Corner3", (-12.8, 46.0, 12.0), 12.0, 7.2, (0, 0,  90), "chart"),
        ("BB_Corner4", ( 12.8, 46.0, 10.5), 11.0, 6.8, (0, 0, -90), "cat"),
        ("BB_Corner5", (-12.8,  6.0,  9.5), 10.0, 6.2, (0, 0,  90), "cat"),
        ("BB_Corner6", ( 12.8,  6.0,  9.8), 10.0, 6.2, (0, 0, -90), "burger"),
    ]
    for bname, loc, bw, bh, rot, bkey in billboards:
        make_box(f"{bname}_Frame", loc, (bw + 0.9, 0.65, bh + 0.9), mat_gold, col_str, rot_deg=rot, ink=0.08)
        # Offset artwork face cleanly forward (+0.38m along local normal!)
        yaw = math.radians(rot[2])
        nx, ny = math.sin(yaw), -math.cos(yaw)
        p_art = (loc[0] + nx * 0.36, loc[1] + ny * 0.36, loc[2])
        make_uv_quad_panel(f"{bname}_Art", p_art, bw, bh, bb_mats[bkey], col_str, rot_deg=rot)

    # 3) ALTERNATING FACETED LOW-POLY GREEN & PINK CHERRY-BLOSSOM STREET TREES!
    def spawn_faceted_tree(tname, x, y, z, color_idx, sc=1.0):
        make_box(f"{tname}_Grate", (x, y, z + 0.04), (1.8 * sc, 1.8 * sc, 0.08), mat_grate, col_trees)
        make_cyl(f"{tname}_Trunk", (x, y, z + 1.55 * sc), 0.28 * sc, 3.1 * sc, mat_trunk, col_trees, segs=7, r2=0.18 * sc, ink=0.05)
        fmat = tree_mats[color_idx % len(tree_mats)]
        # Iconic 2-lobe chunky faceted cartoon crown (matches 1000327597.jpg & 1000327598.jpg!)
        make_ico(f"{tname}_CrownA", (x, y, z + 3.85 * sc), (1.95 * sc, 1.95 * sc, 1.75 * sc), fmat, col_trees, subdiv=1, ink=0.07)
        make_ico(f"{tname}_CrownB", (x + 0.65 * sc, y + 0.35 * sc, z + 4.45 * sc), (1.25 * sc, 1.25 * sc, 1.15 * sc), fmat, col_trees, subdiv=1, ink=0.06)

    # Line BOTH sidewalks of Main Avenue cleanly (green + occasional bright pink blossom accents!)
    tree_ys = [-108, -94, -80, -66, -38, -24, 2, 10, 18, 42, 58, 68, 98, 112, 124]
    for ti, ty in enumerate(tree_ys):
        for si, sx in enumerate((-9.6, 9.6)):
            c_idx = 1 if (ti % 4 == 1) else 0  # 0=bright green, 1=pink cherry blossom!
            spawn_faceted_tree(f"AveTree_{ti}_{si}", sx, ty, 0.16, c_idx, sc=0.95)
    # Also line cross streets!
    for ci, cx in enumerate([-46, -34, -22, 22, 34, 46]):
        spawn_faceted_tree(f"CrossTreeA_{ci}", cx, 39.2, 0.14, 0 if ci % 3 else 1, sc=0.90)
        spawn_faceted_tree(f"CrossTreeB_{ci}", cx, 20.8, 0.14, 0 if ci % 2 else 2, sc=0.90)

    slog("[PASS AVENUE LANDMARKS] Red arch overpass + 6 vector billboards + faceted green/pink trees built.")
    return spawn_faceted_tree

# ==============================================================================
# 6. CENTRAL PARK (OVAL BLUE LAKE, CURVED PATHS, FOUNTAIN & FESTIVAL PLAZA!)
# ==============================================================================
def build_central_park(col_park, spawn_faceted_tree):
    slog("=== Building A-Ta-Place Central Park (Oval Lake, Curved Paths, Fountain & Festival Plaza) ===")
    mat_grass = make_toon_mat("ATP_CentralParkGrass", (0.34, 0.74, 0.28), rough=0.84)
    mat_path  = make_toon_mat("ATP_ParkPathCream", (0.95, 0.88, 0.72), rough=0.80)
    mat_lake  = make_toon_mat("ATP_ParkLakeBlue", (0.24, 0.68, 0.92), rough=0.12, coat=0.80)
    mat_stone = make_toon_mat("ATP_FountainStone", (0.90, 0.90, 0.92), rough=0.60)
    mat_flag  = [
        make_toon_mat("ATP_FlagRed",  (0.92, 0.26, 0.24)),
        make_toon_mat("ATP_FlagYell", (0.98, 0.80, 0.20)),
        make_toon_mat("ATP_FlagBlue", (0.24, 0.60, 0.92)),
    ]

    # Park Footprint: X = +70..+156 (86m), Y = -42..+48 (90m) — exact position on right of 1000327596.jpg!
    px, py = 113.0, 3.0
    make_box("CPark_GrassPad", (px, py, 0.14), (84.0, 88.0, 0.28), mat_grass, col_park, ink=0.06)

    # Iconic Oval Blue Lake + Warm Cream Curved Perimeter Ring Path!
    lx, ly = 122.0, -4.0
    make_cyl("CPark_LakePathRing", (lx, ly, 0.29), 26.5, 0.08, mat_path, col_park, segs=32)
    make_cyl("CPark_LakeShore",    (lx, ly, 0.31), 22.0, 0.08, mat_grass, col_park, segs=32)
    make_cyl("CPark_OvalLake",     (lx, ly, 0.34), 19.5, 0.08, mat_lake, col_park, segs=32, ink=0.08)
    # Tiny cartoon boats & green islands on the lake!
    make_ico("CPark_Lily1", (lx - 6, ly + 5, 0.42), (2.2, 1.8, 0.35), mat_grass, col_park, subdiv=1, ink=0.04)
    make_ico("CPark_Lily2", (lx + 7, ly - 6, 0.42), (1.8, 1.5, 0.35), mat_grass, col_park, subdiv=1, ink=0.04)

    # Diagonal Cream Walking Paths radiating from Lake to Park Corners & Festival Plaza!
    make_box("CPark_PathDiag1", (96, 18, 0.30), (46.0, 4.2, 0.06), mat_path, col_park, rot_deg=(0, 0, -34))
    make_box("CPark_PathDiag2", (94, -14, 0.30), (44.0, 4.2, 0.06), mat_path, col_park, rot_deg=(0, 0, 22))

    # Round Festival Plaza + Tiered Public Water Fountain (at X=86, Y=18!)
    fx, fy = 86.0, 18.0
    make_cyl("CPark_FestPlaza", (fx, fy, 0.31), 11.5, 0.08, mat_path, col_park, segs=28, ink=0.06)
    make_cyl("CPark_FntBasin",  (fx, fy, 0.72),  3.6, 0.80, mat_stone, col_park, segs=24, ink=0.06)
    make_cyl("CPark_FntWater",  (fx, fy, 0.96),  3.2, 0.36, mat_lake, col_park, segs=24)
    make_cyl("CPark_FntPillar", (fx, fy, 1.85),  0.65, 2.0, mat_stone, col_park, segs=14, ink=0.05)
    make_cyl("CPark_FntBowl",   (fx, fy, 2.85),  1.6, 0.40, mat_stone, col_park, segs=20, ink=0.05)

    # Colorful Pennant Festival Poles around Plaza!
    for pi in range(6):
        ang = math.radians(pi * 60.0)
        ux, uy = fx + 10.2 * math.cos(ang), fy + 10.2 * math.sin(ang)
        make_cyl(f"CPark_FestPole_{pi}", (ux, uy, 2.4), 0.10, 4.4, mat_stone, col_park, segs=8, ink=0.03)
        # Pennant triangle flag banner at top
        make_box(f"CPark_Flag_{pi}", (ux, uy, 4.2), (1.4, 0.12, 0.65), mat_flag[pi % 3], col_park, rot_deg=(0, 0, pi * 60), ink=0.03)

    # Scattered Faceted Green, Autumn-Orange & Pink Blossom Park Trees!
    park_trees = [
        (76, 36, 0), (88, 38, 2), (104, 36, 0), (126, 38, 1), (144, 34, 0),
        (76,  4, 2), (76, -24, 0), (88, -32, 0), (104, -34, 2), (144, -30, 0),
        (146, 12, 1), (98,  2, 0), (102, 26, 2),
    ]
    for ti, (tx, ty, cidx) in enumerate(park_trees):
        spawn_faceted_tree(f"CPark_Tree_{ti}", tx, ty, 0.28, cidx, sc=1.15)

    slog("[PASS CENTRAL PARK] Oval lake, curved cream paths, festival fountain plaza & faceted trees built.")

# ==============================================================================
# 7. WALK-IN BLUE & CREAM ROUTE-12 CITY BUS + OUTLINED TRAFFIC + FREE GLB PROPS!
# ==============================================================================
def build_walkin_route12_bus(col_veh, loc=(4.2, 6.0, 0.08), rot_z_deg=0.0):
    """Exact A-ta-place Walk-In Blue & Cream City Bus (10.8m x 2.6m x 3.2m) w/ orange seats,
       yellow grab poles & rooftop escape hatch!"""
    bx, by, bz = loc
    mat_blue  = make_toon_mat("ATP_BusBlue", (0.20, 0.50, 0.84), rough=0.50)
    mat_cream = make_toon_mat("ATP_BusCream", (0.96, 0.94, 0.88), rough=0.58)
    mat_glass = make_toon_mat("ATP_BusGlass", (0.64, 0.84, 0.96), rough=0.10, alpha=0.38)
    mat_seat  = make_toon_mat("ATP_BusSeatOrange", (0.92, 0.46, 0.18), rough=0.72)
    mat_pole  = make_toon_mat("ATP_BusPoleYellow", (0.98, 0.80, 0.18), rough=0.40)
    mat_tire  = make_toon_mat("ATP_TireBlack", (0.14, 0.14, 0.18), rough=0.82)
    mat_light = make_toon_mat("ATP_BusHeadlight", (1.0, 0.94, 0.72), emit_rgb=(1.0, 0.92, 0.65), emit_str=1.2)

    # Lower Blue Chassis + Upper Cream Band + Panoramic Windows + Roof w/ Escape Hatch!
    make_box("Bus12_LowerBody", (bx, by, bz + 0.95), (2.55, 10.6, 1.10), mat_blue, col_veh, ink=0.05)
    make_box("Bus12_UpperBand", (bx, by, bz + 2.85), (2.55, 10.6, 0.46), mat_cream, col_veh, ink=0.05)
    make_box("Bus12_GlassBelt", (bx, by, bz + 2.08), (2.46, 10.3, 1.12), mat_glass, col_veh)
    # Corner Pillars + Rooftop Escape Hatch (Hero climbs out of this in 00:01:15!)
    for sx in (-1.20, 1.20):
        for sy in (-5.1, -1.6, 1.8, 5.1):
            make_box(f"Bus12_Pil_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 2.08), (0.16, 0.24, 1.15), mat_cream, col_veh)
    make_box("Bus12_RoofHatch", (bx, by + 1.0, bz + 3.16), (1.15, 1.15, 0.16), mat_blue, col_veh, ink=0.04)
    # Interior Orange Seats & Yellow Vertical Grab Poles visible through windows!
    for ri, ry in enumerate((-3.8, -2.4, -1.0, 0.4, 1.8, 3.2)):
        for sx in (-0.82, 0.82):
            make_box(f"Bus12_Seat_{ri}_{int(sx*10)}", (bx + sx, by + ry, bz + 1.25), (0.62, 0.65, 0.72), mat_seat, col_veh)
        make_cyl(f"Bus12_Pole_{ri}", (bx - 0.35, by + ry, bz + 1.95), 0.032, 1.9, mat_pole, col_veh, segs=6)
    # 4 Wheels + Headlights
    for sx in (-1.22, 1.22):
        for sy in (-3.2, 3.2):
            make_cyl(f"Bus12_Wheel_{int(sx*10)}_{int(sy*10)}", (bx + sx, by + sy, bz + 0.46), 0.46, 0.32, mat_tire, col_veh, segs=14, rot_deg=(0, 90, 0), ink=0.04)
    for sx in (-0.85, 0.85):
        make_box(f"Bus12_HL_{int(sx*10)}", (bx + sx, by + 5.32, bz + 0.82), (0.42, 0.08, 0.24), mat_light, col_veh)
    slog("[PASS ROUTE-12 BUS] Built walk-in Blue & Cream City Bus w/ orange seats, yellow poles & escape hatch.")

def build_chunky_cartoon_car(name, loc, color_rgb, col_veh, yaw_deg=0.0, is_taxi=False):
    mat_body = make_toon_mat(f"ATP_Car_{name}", color_rgb, rough=0.45, coat=0.35)
    mat_win  = make_toon_mat("ATP_CarGlass", (0.58, 0.80, 0.94), rough=0.14)
    mat_tire = make_toon_mat("ATP_TireBlack", (0.14, 0.14, 0.18), rough=0.82)
    mat_sign = make_toon_mat("ATP_TaxiSign", (0.98, 0.98, 0.99), emit_rgb=(1.0, 0.96, 0.78), emit_str=0.8)
    cx, cy, cz = loc
    make_box(f"{name}_Base", (cx, cy, cz + 0.62), (1.92, 4.35, 0.76), mat_body, col_veh, rot_deg=(0, 0, yaw_deg), ink=0.045)
    make_box(f"{name}_Cab",  (cx, cy, cz + 1.24), (1.68, 2.35, 0.62), mat_win,  col_veh, rot_deg=(0, 0, yaw_deg), ink=0.04)
    if is_taxi:
        make_box(f"{name}_TaxiTop", (cx, cy, cz + 1.66), (0.68, 0.28, 0.22), mat_sign, col_veh, rot_deg=(0, 0, yaw_deg), ink=0.03)
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    for sx in (-0.95, 0.95):
        for sy in (-1.30, 1.30):
            wx, wy = cx + sx * ca - sy * sa, cy + sx * sa + sy * ca
            make_cyl(f"{name}_W_{int(sx*10)}_{int(sy*10)}", (wx, wy, cz + 0.36), 0.36, 0.26, mat_tire, col_veh, segs=12, rot_deg=(0, 90, yaw_deg), ink=0.03)

def populate_uploaded_atp_glb_props(in_dir, work_dir, col_props, col_proto):
    """Loads & places the user's newly uploaded GLB props (café umbrellas, streetlamps, benches,
       traffic lights, vending machines, hydrants, dumpsters, gazebo, picnic tables, bakery van)."""
    slog("=== Populating Newly Uploaded atp-world-assets-v1 Free GLB Props ===")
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
    slog(f"  Indexed {len(all_glbs)} GLB props across atp-world-assets-v1 zips.")

    def load_glb_proto(key, match_sub, target_h):
        hit = next((p for p in all_glbs if match_sub in os.path.basename(p).lower()), None)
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
                mw = o.matrix_world.copy()
                o.parent = None
                o.matrix_world = mw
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
        # Normalize height & plant at Z=0
        mn = Vector((1e9, 1e9, 1e9)); mx = Vector((-1e9, -1e9, -1e9))
        for c in obj.bound_box:
            p = Vector(c)
            mn.x = min(mn.x, p.x); mn.y = min(mn.y, p.y); mn.z = min(mn.z, p.z)
            mx.x = max(mx.x, p.x); mx.y = max(mx.y, p.y); mx.z = max(mx.z, p.z)
        dz = max(mx.z - mn.z, 1e-4)
        sc = target_h / dz
        shift = Vector((-0.5 * (mn.x + mx.x), -0.5 * (mn.y + mx.y), -mn.z))
        for v in obj.data.vertices:
            v.co = (v.co + shift) * sc
        obj.data.update()
        obj.name = f"Proto_ATP_{key}"
        link_only(obj, col_proto)
        slog(f"  [GLB PROP OK] {key:14s} (h={target_h:.2f}m) <- {os.path.basename(hit)}")
        return obj

    protos = {}
    for k, sub, th in [
        ("cafe_set",   "outdoor_set_green",   2.35),
        ("streetlamp", "prop_streetlamp",     5.40),
        ("traffic_lt", "traffic_light",       4.80),
        ("bench",      "prop_bench",          0.90),
        ("hydrant",    "prop_hydrant",        0.82),
        ("bus_stop",   "town-bus-stop",       2.90),
        ("vending",    "prop_vending_cola",   1.95),
        ("hotdog",     "prop_hotdogcart",     2.25),
        ("gazebo",     "park-gazebo",         4.20),
        ("picnic",     "park-picnic-area",    1.10),
        ("clock",      "town-square-clock",   4.60),
        ("bakery_van", "veh_van_bakery",      2.55),
    ]:
        p = load_glb_proto(k, sub, th)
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

    # Place Sidewalk Café Umbrellas, Streetlamps, Benches, Bus Stop, Vending & Hot-Dog Cart along Main Avenue!
    for i, cy in enumerate([4, 14, 44, 62]):
        put("cafe_set",   f"AveCafeW_{i}",  (-11.2, cy, 0.18), yaw=90)
        put("cafe_set",   f"AveCafeE_{i}",  ( 11.2, cy, 0.18), yaw=-90)
    for i, ly in enumerate([-40, -18, 0, 20, 42, 66, 98]):
        put("streetlamp", f"AveLampW_{i}",  (-8.6, ly, 0.18), yaw=-90)
        put("streetlamp", f"AveLampE_{i}",  ( 8.6, ly, 0.18), yaw=90)
    for i, (tx, ty, yaw) in enumerate([(-8.8, 22.0, 0), (8.8, 38.0, 180), (-8.8, -18.0, 0), (8.8, -2.0, 180)]):
        put("traffic_lt", f"AveTLight_{i}", (tx, ty, 0.18), yaw=yaw)
    put("bus_stop",   "MainBusStop_1",  ( 10.6,  6.0, 0.18), yaw=-90)
    put("vending",    "MainVending_1",  (-11.8, 12.0, 0.18), yaw=90)
    put("hotdog",     "ParkHotDog_1",   ( 78.0, 12.0, 0.30), yaw=-45)
    put("gazebo",     "ParkGazebo_1",   ( 96.0, 32.0, 0.28), yaw=20)
    put("picnic",     "ParkPicnic_1",   ( 88.0, -24.0, 0.28), yaw=15)
    put("clock",      "ParkClock_1",    ( 76.0, 26.0, 0.28), yaw=0)
    put("bakery_van", "AveBakeryVan_1", (-5.5,  14.0, 0.08), yaw=180)
    for i, by in enumerate([8, 48, 66]):
        put("bench",      f"AveBench_{i}",  ( 10.8, by, 0.18), yaw=-90)
        put("hydrant",    f"AveHydr_{i}",   (-8.5, by + 3, 0.18), yaw=0)

    col_proto.hide_viewport = True
    col_proto.hide_render = True

# ==============================================================================
# 8. FAST FREE-CPU QA RENDERER (MATCHES REFERENCE ANGLES!)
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
    # Vibrant Storybook Cartoon Color Transform (Standard = crisp bright A-ta-place colors!)
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = 0.0
    return sc

def aim_cam(cam, loc, target, lens=28.0):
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

def render_all_qas(out_dir, hero_blend):
    sc = configure_fast_qa(1024, 576, samples=3)
    cam = bpy.data.objects.new("ATP_QACam", bpy.data.cameras.new("ATP_QACam"))
    bpy.context.scene.collection.objects.link(cam)
    sc.camera = cam

    col_h = get_col("QA_HeroScale")
    hero_objs = append_hero_at(hero_blend, (8.6, 5.2, 0.18), -110.0, col_h)

    weather.set_weather("CLEAR_NOON")
    bpy.context.scene.view_settings.view_transform = 'Standard'
    bpy.context.scene.view_settings.exposure = -0.15

    # 1) EXACT MATCH TO 1000327594.jpg — Golden Ring Halo Tower, Bay, Sailboats, Far Skyline & Mountains!
    aim_cam(cam, (0.0, 62.0, 128.0), (0.0, 145.0, 114.0), lens=24.0)
    p_halo = os.path.join(out_dir, "atp_p1_golden_ring_vista_qa.png")
    sc.render.filepath = p_halo
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_golden_ring_vista_qa.png")

    # 2) EXACT MATCH TO 1000327596.jpg & 1000327597.jpg — Top-Down Main Avenue, X-Crosswalk, Rooftops & Central Park!
    aim_cam(cam, (14.0, -56.0, 92.0), (14.0, 32.0, 4.0), lens=24.0)
    p_top = os.path.join(out_dir, "atp_p1_avenue_topdown_qa.png")
    sc.render.filepath = p_top
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_p1_avenue_topdown_qa.png")

    # 3) 2x2 Street-Level & Weather Verification Sheet!
    sc.render.resolution_x, sc.render.resolution_y = 720, 405
    panels = []

    # TL: Main Ave Street-Level (Billboards, Red Arch Overpass, Pink/Green Trees & Cafés)
    aim_cam(cam, (0.0, -6.0, 4.8), (0.0, 48.0, 7.5), lens=28.0)
    pa = os.path.join(out_dir, "_p1_street.png"); sc.render.filepath = pa; bpy.ops.render.render(write_still=True); panels.append(pa)

    # TR: Walk-In Blue/Cream Route 12 Bus + 1.74m Hero Scale Proof!
    aim_cam(cam, (13.2, -3.5, 2.4), (4.8, 6.0, 1.7), lens=32.0)
    pb = os.path.join(out_dir, "_p1_bus.png"); sc.render.filepath = pb; bpy.ops.render.render(write_still=True); panels.append(pb)

    # BL: Central Park (Oval Blue Lake, Curved Paths, Fountain & Pennant Festival Plaza!)
    aim_cam(cam, (68.0, -18.0, 22.0), (112.0, 4.0, 2.0), lens=26.0)
    pc = os.path.join(out_dir, "_p1_park.png"); sc.render.filepath = pc; bpy.ops.render.render(write_still=True); panels.append(pc)

    # BR: Golden Sunset Mood Check on the Halo Tower Skyline!
    weather.set_weather("GOLDEN_SUNSET")
    bpy.context.scene.view_settings.view_transform = 'Standard'
    bpy.context.scene.view_settings.exposure = -0.30
    aim_cam(cam, (-18.0, -42.0, 48.0), (6.0, 108.0, 56.0), lens=24.0)
    pd = os.path.join(out_dir, "_p1_sunset.png"); sc.render.filepath = pd; bpy.ops.render.render(write_still=True); panels.append(pd)

    stitch_grid_png(panels, cols=2, out_png=os.path.join(out_dir, "atp_p1_street_bus_park_qa.png"))
    slog("[QA RENDERED] atp_p1_street_bus_park_qa.png")

    for o in hero_objs:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)
    weather.set_weather("CLEAR_NOON")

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
    col_base  = get_col("ATP_PeninsulaBayRoads")
    col_sky_c = get_col("ATP_CartoonClouds")
    col_tow   = get_col("ATP_IconicSkyscrapers")
    col_bld   = get_col("ATP_MidRiseBlocks")
    col_str   = get_col("ATP_AvenueLandmarks")
    col_trees = get_col("ATP_FacetedTrees")
    col_park  = get_col("ATP_CentralPark")
    col_veh   = get_col("ATP_VehiclesAndBus")
    col_props = get_col("ATP_StreetProps")
    col_proto = get_col("_ATP_Prototypes")

    # 1) Setup 5-Mode Weather HDRI System
    weather.setup_weather_system(sky_dir)

    # 2) Tree Foliage Palette (Lush Cartoon Green, Pink Cherry Blossom, Warm Autumn Orange!)
    tree_mats = [
        make_toon_mat("ATP_LeafGreen",  (0.30, 0.72, 0.28), rough=0.82),
        make_toon_mat("ATP_LeafPink",   (0.96, 0.62, 0.78), rough=0.80),
        make_toon_mat("ATP_LeafOrange", (0.94, 0.50, 0.18), rough=0.82),
    ]

    # 3) Build Full Coastal Peninsula, Ocean Bay, Sailboats, Far Skyline, Mountains & Road Grid!
    build_coastal_peninsula_and_bay(col_base, col_sky_c)

    # 4) Build Golden Ring Halo Tower & Iconic Skyscrapers + Dense Wall-to-Wall Mid-Rise Blocks!
    build_iconic_skyscrapers(col_tow, tex_dir, tree_mats)
    build_dense_midrise_blocks(col_bld, tex_dir, tree_mats)

    # 5) Build Red Arch Overpass, 2D Vector Billboards, Alternating Green/Pink Trees & Central Park!
    bb_mats = bake_billboard_materials(tex_dir)
    spawn_tree_fn = build_avenue_landmarks_and_trees(col_str, col_trees, bb_mats, tree_mats)
    build_central_park(col_park, spawn_tree_fn)

    # 6) Build Walk-In Route-12 Bus + Outlined Colorful Street Traffic + Populate Uploaded GLB Props!
    build_walkin_route12_bus(col_veh, loc=(4.2, 6.0, 0.08), rot_z_deg=0.0)
    traffic = [
        ("Taxi1",  (-2.6,  10.0, 0.08), (0.98, 0.78, 0.14), 180, True),
        ("Taxi2",  ( 2.6,  18.0, 0.08), (0.98, 0.78, 0.14),   0, True),
        ("CarR1",  (-2.6,  -2.0, 0.08), (0.88, 0.24, 0.24), 180, False),
        ("CarB1",  (-5.6,   4.0, 0.08), (0.24, 0.48, 0.86), 180, False),
        ("CarG1",  (-2.6, -24.0, 0.08), (0.26, 0.72, 0.42), 180, False),
        ("CarP1",  ( 2.6, -28.0, 0.08), (0.58, 0.34, 0.78),   0, False),
        ("Taxi3",  ( 5.6,  44.0, 0.08), (0.98, 0.78, 0.14),   0, True),
        ("CarO1",  (-2.6,  54.0, 0.08), (0.94, 0.50, 0.18), 180, False),
        ("CarR2",  (24.0,  32.6, 0.08), (0.88, 0.24, 0.24), -90, False),
        ("Taxi4",  (-24.0, 27.4, 0.08), (0.98, 0.78, 0.14),  90, True),
    ]
    for cn, cloc, crgb, cyaw, itax in traffic:
        build_chunky_cartoon_car(cn, cloc, crgb, col_veh, yaw_deg=cyaw, is_taxi=itax)

    populate_uploaded_atp_glb_props(in_dir, work, col_props, col_proto)

    # 7) Render Fast Free-CPU QA Sheets!
    render_all_qas(out_dir, os.path.join(in_dir, "hero_main_v4.blend"))

    # 8) Restore GPU-Ready 24-Sample EEVEE Settings & Archive Master Blend!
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
    out_blend = os.path.join(out_dir, "stryga_atp_city_p1_v1.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED MASTER] stryga_atp_city_p1_v1.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_p1_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
