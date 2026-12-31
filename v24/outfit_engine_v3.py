import bpy
import bmesh
import math
import os
import sys
import numpy as np
from mathutils import Vector, Matrix, Euler

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def set_smooth_shading(mesh_data):
    mesh_data.polygons.foreach_set("use_smooth", [True] * len(mesh_data.polygons))
    mesh_data.update()

def world_bbox(objs):
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for obj in objs:
        if obj.type != 'MESH' or len(obj.data.vertices) == 0:
            continue
        mw = obj.matrix_world
        for corner in obj.bound_box:
            p = mw @ Vector(corner)
            mins.x = min(mins.x, p.x); mins.y = min(mins.y, p.y); mins.z = min(mins.z, p.z)
            maxs.x = max(maxs.x, p.x); maxs.y = max(maxs.y, p.y); maxs.z = max(maxs.z, p.z)
    return mins, maxs

# ==============================================================================
# 1. CLEAN LIGHTWEIGHT ANIMATED TOON MATERIALS (ZERO NOISE / ZERO STATIC!)
#    Matches hero_rubberhose_v1.glb smooth matte stylized cartoon finish!
# ==============================================================================
def make_toon_mat(name, rgb, roughness=0.82, specular=0.14, metallic=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.25
    return mat

def load_rgba_np_png(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    return arr

def save_rgba_np_png(arr, path):
    h, w, _ = arr.shape
    img = bpy.data.images.new("_tmp_logo", width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.clip(arr, 0.0, 1.0).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def resize_rgba_bilinear(src, out_h, out_w):
    sh, sw, _ = src.shape
    ys = np.linspace(0, sh - 1, out_h)
    xs = np.linspace(0, sw - 1, out_w)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    y1 = np.minimum(y0 + 1, sh - 1)
    x1 = np.minimum(x0 + 1, sw - 1)
    wy = (ys - y0)[:, None, None]
    wx = (xs - x0)[None, :, None]
    top = src[y0[:, None], x0[None, :]] * (1.0 - wx) + src[y0[:, None], x1[None, :]] * wx
    bot = src[y1[:, None], x0[None, :]] * (1.0 - wx) + src[y1[:, None], x1[None, :]] * wx
    return top * (1.0 - wy) + bot * wy

def make_hero_back_kei_mat(name, base_rgb, kei_png, tex_dir, torso_circ, torso_h):
    """
    Pure smooth animated heather-grey toon material with ONLY the crisp BACKSIDE KEI LOGO!
    - ZERO noise, ZERO bump map, ZERO chest logo, ZERO sleeve logo!
    - Sleeves, hood, pocket & cuffs use a separate pure solid grey material so logo NEVER wraps onto them!
    """
    os.makedirs(tex_dir, exist_ok=True)
    out_png = os.path.join(tex_dir, f"{name}_back_only.png")
    size = 1024
    img = np.ones((size, size, 4), dtype=np.float32)
    img[:, :, 0] = base_rgb[0]
    img[:, :, 1] = base_rgb[1]
    img[:, :, 2] = base_rgb[2]

    if kei_png and os.path.exists(kei_png):
        logo = load_rgba_np_png(kei_png)
        # Key out pure white background if PNG wasn't already transparent
        if float(logo[:, :, 3].min()) > 0.95:
            corners = np.concatenate([logo[:4, :4, :3].reshape(-1, 3), logo[-4:, -4:, :3].reshape(-1, 3)], axis=0)
            if float(corners.mean()) > 0.90:
                whiteness = np.minimum(np.minimum(logo[:, :, 0], logo[:, :, 1]), logo[:, :, 2])
                logo[:, :, 3] = np.clip((0.95 - whiteness) * 8.0, 0.0, 1.0)
        ys_nz, xs_nz = np.where(logo[:, :, 3] > 0.06)
        if len(xs_nz) > 10:
            logo = logo[int(ys_nz.min()):int(ys_nz.max()) + 1, int(xs_nz.min()):int(xs_nz.max()) + 1, :]
        lh, lw, _ = logo.shape
        aspect = lw / float(max(lh, 1))

        # Back center ONLY (u=0.750, v=0.49 below teardrop hood, generous 23cm sharp print!)
        phys_h = 0.230
        phys_w = phys_h * aspect
        px_w = max(32, int((phys_w / torso_circ) * size))
        px_h = max(32, int((phys_h / torso_h) * size))
        res = resize_rgba_bilinear(logo, px_h, px_w)
        cx, cy = int(0.750 * size), int(0.490 * size)
        x0, y0 = max(0, cx - px_w // 2), max(0, cy - px_h // 2)
        x1, y1 = min(size, x0 + px_w), min(size, y0 + px_h)
        sub = res[:(y1 - y0), :(x1 - x0), :]
        alpha = sub[:, :, 3:4]
        img[y0:y1, x0:x1, :3] = sub[:, :, :3] * alpha + img[y0:y1, x0:x1, :3] * (1.0 - alpha)
        slog(f"  [HERO BACK KEI ONLY] uv=(0.750,0.490) phys={phys_w*100:.1f}x{phys_h*100:.1f}cm px={px_w}x{px_h}")

    save_rgba_np_png(img, out_png)

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex_d = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(out_png, check_existing=False)
    im.pack()
    tex_d.image = im
    bsdf.inputs["Roughness"].default_value = 0.84
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
    nt.links.new(tex_d.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

# ==============================================================================
# 2. CLEAN ROUNDED TOON GARMENT GEOMETRY (MATCHING hero_rubberhose_v1.glb!)
# ==============================================================================
def create_outline_shell(base_obj, outline_mat, thickness=0.0052):
    me = base_obj.data.copy()
    me.name = f"{base_obj.name}_OutlineMesh"
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thickness
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.clear()
    me.materials.append(outline_mat)
    out_obj = bpy.data.objects.new(f"{base_obj.name}_Outline", me)
    out_obj.matrix_world = base_obj.matrix_world.copy()
    bpy.context.collection.objects.link(out_obj)
    return out_obj

def make_uv_torso_garment(name, profile_rings, segs_u=36, mat=None, cap_bot=True, cap_top=True,
                          v_neck_depth=0.0, v_neck_half_u=0.0):
    """
    Smooth rounded pill/capsule torso garment matching hero_rubberhose_v1.glb!
    Optional V-neck cutout strictly on upper front chest (never slicing full torso -> zero poke-through!).
    """
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    n_rings = len(profile_rings)
    grid = []
    for r_i, ring_spec in enumerate(profile_rings):
        rx, ry, z = ring_spec[0], ring_spec[1], ring_spec[2]
        y_off = ring_spec[3] if len(ring_spec) > 3 else 0.0
        v_coord = r_i / float(max(n_rings - 1, 1))
        row = []
        for i in range(segs_u + 1):
            u = i / float(segs_u)
            a = -0.5 * math.pi + 2.0 * math.pi * u
            x = rx * math.sin(a)
            y = -ry * math.cos(a) + y_off
            row.append((bm.verts.new((x, y, z)), u, v_coord))
        grid.append(row)

    for r_i in range(n_rings - 1):
        ra, rb = grid[r_i], grid[r_i + 1]
        v_mid = 0.5 * (ra[0][2] + rb[0][2])
        for i in range(segs_u):
            u_mid = 0.5 * (ra[i][1] + ra[i + 1][1])
            if v_neck_depth > 0.0 and v_mid > (1.0 - v_neck_depth):
                frac = (v_mid - (1.0 - v_neck_depth)) / v_neck_depth
                if abs(u_mid - 0.25) < (v_neck_half_u * frac):
                    continue
            v00, u00, v_0 = ra[i]
            v10, u10, _   = ra[i + 1]
            v11, u11, v_1 = rb[i + 1]
            v01, u01, _   = rb[i]
            f = bm.faces.new((v00, v10, v11, v01))
            f.loops[0][uv_layer].uv = (u00, v_0)
            f.loops[1][uv_layer].uv = (u10, v_0)
            f.loops[2][uv_layer].uv = (u11, v_1)
            f.loops[3][uv_layer].uv = (u01, v_1)

    if cap_bot:
        z0 = profile_rings[0][2]
        y0 = profile_rings[0][3] if len(profile_rings[0]) > 3 else 0.0
        bot_v = bm.verts.new((0.0, y0, z0))
        r0 = grid[0]
        for i in range(segs_u):
            f = bm.faces.new((bot_v, r0[i + 1][0], r0[i][0]))
            for lp in f.loops:
                lp[uv_layer].uv = (0.05, 0.02)

    if cap_top and v_neck_depth == 0.0:
        z1 = profile_rings[-1][2]
        y1 = profile_rings[-1][3] if len(profile_rings[-1]) > 3 else 0.0
        top_v = bm.verts.new((0.0, y1, z1))
        rl = grid[-1]
        for i in range(segs_u):
            f = bm.faces.new((top_v, rl[i][0], rl[i + 1][0]))
            for lp in f.loops:
                lp[uv_layer].uv = (0.05, 0.98)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    if mat:
        me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

def make_smooth_tube(name, p_start, p_end, r_start, r_end, rings_len=20, segs_u=22,
                     mat=None, cap_start_dome=True, cap_end_dome=False):
    axis = p_end - p_start
    length = max(axis.length, 1e-4)
    z_dir = axis.normalized()
    ref = Vector((0, 1, 0)) if abs(z_dir.y) < 0.9 else Vector((1, 0, 0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()
    def to_w(lx, ly, lz):
        return p_start + x_dir * lx + y_dir * ly + z_dir * lz

    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rings = []

    if cap_start_dome:
        bot_v = bm.verts.new(to_w(0, 0, -r_start))
        for c in range(1, 5):
            phi = -0.5 * math.pi + (0.5 * math.pi) * (c / 5.0)
            rr, zz = r_start * math.cos(phi), r_start * math.sin(phi)
            rings.append([bm.verts.new(to_w(rr * math.cos(2 * math.pi * i / segs_u),
                                            rr * math.sin(2 * math.pi * i / segs_u), zz))
                          for i in range(segs_u)])
    for k in range(rings_len + 1):
        t = k / float(rings_len)
        rr = r_start * (1.0 - t) + r_end * t
        zz = length * t
        rings.append([bm.verts.new(to_w(rr * math.cos(2 * math.pi * i / segs_u),
                                        rr * math.sin(2 * math.pi * i / segs_u), zz))
                      for i in range(segs_u)])
    if cap_end_dome:
        for c in range(1, 5):
            phi = (0.5 * math.pi) * (c / 5.0)
            rr, zz = r_end * math.cos(phi), length + r_end * math.sin(phi)
            rings.append([bm.verts.new(to_w(rr * math.cos(2 * math.pi * i / segs_u),
                                            rr * math.sin(2 * math.pi * i / segs_u), zz))
                          for i in range(segs_u)])
        top_v = bm.verts.new(to_w(0, 0, length + r_end))

    if cap_start_dome:
        r0 = rings[0]
        for i in range(segs_u):
            bm.faces.new((bot_v, r0[(i + 1) % segs_u], r0[i]))
    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
    if cap_end_dome:
        rl = rings[-1]
        for i in range(segs_u):
            bm.faces.new((top_v, rl[i], rl[(i + 1) % segs_u]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    if mat:
        me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

def make_curved_pocket(name, rx, ry, z_bot, z_top, mat):
    """Sleek contoured kangaroo pocket hugging the front curve of the hoodie (NOT a flat brick!)."""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rows = 7
    cols = 12
    grid_out, grid_in = [], []
    for r in range(rows):
        tv = r / float(rows - 1)
        z = z_bot + (z_top - z_bot) * tv
        # Classic trapezoidal kangaroo pocket (wider at bottom, sloped side entries!)
        ang_span = math.radians(40.0 * (1.0 - 0.30 * tv))
        thick = 0.016 * math.sin(tv * math.pi * 0.85 + 0.15)
        ro, ri = [], []
        for c in range(cols):
            tu = c / float(cols - 1)
            a = -ang_span + 2.0 * ang_span * tu
            edge_fade = math.sin(tu * math.pi)
            r_x_in = rx * 1.00
            r_y_in = ry * 1.00
            r_x_out = rx + thick * edge_fade
            r_y_out = ry + thick * edge_fade
            ri.append(bm.verts.new((r_x_in * math.sin(a), -r_y_in * math.cos(a), z)))
            ro.append(bm.verts.new((r_x_out * math.sin(a), -r_y_out * math.cos(a), z)))
        grid_in.append(ri)
        grid_out.append(ro)
    for r in range(rows - 1):
        for c in range(cols - 1):
            bm.faces.new((grid_out[r][c], grid_out[r][c+1], grid_out[r+1][c+1], grid_out[r+1][c]))
            bm.faces.new((grid_in[r][c+1], grid_in[r][c], grid_in[r+1][c], grid_in[r+1][c+1]))
    # Stitch perimeter cleanly
    for c in range(cols - 1):
        bm.faces.new((grid_in[0][c], grid_in[0][c+1], grid_out[0][c+1], grid_out[0][c]))
        bm.faces.new((grid_out[-1][c], grid_out[-1][c+1], grid_in[-1][c+1], grid_in[-1][c]))
    for r in range(rows - 1):
        bm.faces.new((grid_out[r][0], grid_out[r+1][0], grid_in[r+1][0], grid_in[r][0]))
        bm.faces.new((grid_in[r][-1], grid_in[r+1][-1], grid_out[r+1][-1], grid_out[r][-1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

def make_plump_teardrop_hood(name, z_chest, rx, ry, mat):
    """Smooth plump rounded cartoon hood behind neck matching hero_rubberhose_v1.glb!"""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=26, v_segments=18, radius=1.0)
    cx, cy, cz = 0.0, ry * 0.92, z_chest - 0.015
    for v in bm.verts:
        x = v.co.x * (rx * 0.72)
        y = v.co.y * (ry * 0.88)
        z = v.co.z * 0.095
        # Soft teardrop droop toward bottom-back
        if v.co.z < 0:
            y += (-v.co.z) * 0.025
        v.co = Vector((cx + x, cy + y, cz + z))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

def make_pill_box(name, center, half_size, mat, rot_euler=(0, 0, 0), bevel_w=0.004):
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * half_size[0], v.co.y * half_size[1], v.co.z * half_size[2]))
    if bevel_w > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel_w, segments=2, affect='EDGES')
    rot_m = Euler(rot_euler, 'XYZ').to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ rot_m, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    if mat:
        me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

# ==============================================================================
# 3. CLEAN ANIMATED TOON SHOES (ALL-STAR HIGH-TOPS, OXFORDS, HEELS, BOOTS, SNEAKERS)
# ==============================================================================
def build_shoe_pair(prefix, style, metrics, primary_rgb, accent_rgb, outline_mat):
    objs = []
    out_t = 0.0040
    leg_r = metrics["leg_r"]

    mat_upper = make_toon_mat(f"{prefix}_ShoeUpper", primary_rgb,
                              roughness=(0.35 if style in ("dress_oxford", "party_heel") else 0.78),
                              coat=(0.35 if style in ("dress_oxford", "party_heel") else 0.0))
    mat_white = make_toon_mat(f"{prefix}_ShoeWhite", (0.96, 0.96, 0.97), roughness=0.58)
    mat_black = make_toon_mat(f"{prefix}_ShoeDark", (0.04, 0.04, 0.06), roughness=0.65)
    mat_accent = make_toon_mat(f"{prefix}_ShoeAccent", accent_rgb, roughness=0.72)
    mat_gold = make_toon_mat(f"{prefix}_ShoeGold", (0.88, 0.70, 0.24), roughness=0.28, metallic=0.85)
    mat_silver = make_toon_mat(f"{prefix}_ShoeSilver", (0.80, 0.82, 0.86), roughness=0.28, metallic=0.85)

    for side, an_k, sign in (("L", "an_l", 1.0), ("R", "an_r", -1.0)):
        an = metrics[an_k]
        cx, cy = an.x, an.y
        fw = leg_r * 1.24
        fl = leg_r * 2.26
        foot_cy = cy - fl * 0.34

        def make_shell(sname, z_bot, z_top, ws, ls, y_sh, mat_use, round_top=True):
            me = bpy.data.meshes.new(f"{sname}_Mesh")
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=1.0)
            fh = z_top - z_bot
            for v in bm.verts:
                toe_t = 0.88 if v.co.y < -0.3 else 1.0
                x = cx + v.co.x * (fw * ws) * toe_t
                y = foot_cy + y_sh + v.co.y * (fl * ls)
                zn = v.co.z
                if zn < 0:
                    z = z_bot + (1.0 + zn) * (fh * 0.18)
                elif not round_top and zn > 0.35:
                    z = z_top
                else:
                    z = z_bot + 0.5 * (zn + 1.0) * fh
                v.co = Vector((x, y, max(z_bot, z)))
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(me)
            bm.free()
            set_smooth_shading(me)
            me.materials.append(mat_use)
            obj = bpy.data.objects.new(sname, me)
            bpy.context.collection.objects.link(obj)
            return obj

        if style == "allstar_hightop":
            # Clean iconic Black & White High-Top All-Stars in crisp cartoon style!
            outsole = make_shell(f"Cloth_Foot_{side}_Outsole", 0.000, 0.011, 1.03, 1.02, 0.0, mat_black, round_top=False)
            foxing  = make_shell(f"Cloth_Foot_{side}_Foxing",  0.008, 0.040, 1.02, 1.01, 0.0, mat_white, round_top=False)
            stripe  = make_shell(f"Cloth_Foot_{side}_Stripe",  0.031, 0.036, 1.035, 1.022, 0.0, mat_black, round_top=False)
            vamp    = make_shell(f"Cloth_Foot_{side}_Vamp",    0.033, 0.114, 0.96, 0.94, 0.008, mat_upper, round_top=True)
            toecap  = make_shell(f"Cloth_Foot_{side}_ToeCap",  0.031, 0.088, 0.84, 0.40, -fl * 0.62, mat_white, round_top=True)
            shaft   = make_smooth_tube(
                f"Cloth_Foot_{side}_HiTopShaft",
                Vector((cx, cy + 0.003, 0.072)), Vector((cx, cy + 0.002, 0.188)),
                leg_r * 1.06, leg_r * 1.00, rings_len=8, segs_u=22, mat=mat_upper,
                cap_start_dome=False, cap_end_dome=False
            )
            tongue = make_pill_box(
                f"Cloth_Foot_{side}_Tongue",
                Vector((cx, cy - leg_r * 1.01, 0.140)), (0.022, 0.009, 0.055),
                mat_white, rot_euler=(math.radians(-10), 0, 0), bevel_w=0.004
            )
            laces = []
            for li, (ly, lz, lw) in enumerate([
                (foot_cy - fl * 0.28, 0.100, 0.029),
                (foot_cy - fl * 0.11, 0.110, 0.031),
                (cy - leg_r * 1.01,   0.128, 0.028),
                (cy - leg_r * 1.03,   0.148, 0.027),
                (cy - leg_r * 1.02,   0.168, 0.026),
            ]):
                laces.append(make_pill_box(f"Cloth_Foot_{side}_Lace_{li}", Vector((cx, ly, lz)), (lw, 0.005, 0.004), mat_white, bevel_w=0.002))
                for es in (-1.0, 1.0):
                    laces.append(make_pill_box(f"Cloth_Foot_{side}_Eye_{li}_{int(es+2)}", Vector((cx + es * (lw + 0.002), ly + 0.002, lz)), (0.0035, 0.0035, 0.0035), mat_silver, bevel_w=0.001))
            # Iconic Circular White Ankle Patch on inner ankle
            patch = make_smooth_tube(
                f"Cloth_Foot_{side}_AnklePatch",
                Vector((cx - sign * (leg_r * 1.00), cy + 0.004, 0.148)),
                Vector((cx - sign * (leg_r * 1.07), cy + 0.004, 0.148)),
                0.021, 0.021, rings_len=1, segs_u=18, mat=mat_white, cap_start_dome=False, cap_end_dome=True
            )
            dot = make_smooth_tube(
                f"Cloth_Foot_{side}_PatchStar",
                Vector((cx - sign * (leg_r * 1.07), cy + 0.004, 0.148)),
                Vector((cx - sign * (leg_r * 1.095), cy + 0.004, 0.148)),
                0.008, 0.008, rings_len=1, segs_u=10, mat=mat_black, cap_start_dome=False, cap_end_dome=True
            )
            objs.extend([outsole, foxing, stripe, vamp, toecap, shaft, tongue, patch, dot] + laces)
            objs.extend([create_outline_shell(foxing, outline_mat, out_t),
                         create_outline_shell(vamp, outline_mat, out_t),
                         create_outline_shell(shaft, outline_mat, out_t)])

        elif style == "party_heel":
            sole  = make_shell(f"Cloth_Foot_{side}_PumpSole", 0.000, 0.014, 0.84, 0.86, -0.012, mat_black, round_top=False)
            vamp  = make_shell(f"Cloth_Foot_{side}_PumpUpper", 0.012, 0.070, 0.84, 0.84, -0.010, mat_upper, round_top=True)
            heel  = make_pill_box(f"Cloth_Foot_{side}_Heel", Vector((cx, cy + 0.032, 0.034)), (0.010, 0.011, 0.034), mat_gold, bevel_w=0.003)
            strap = make_smooth_tube(f"Cloth_Foot_{side}_Strap", Vector((cx, cy, 0.092)), Vector((cx, cy, 0.110)), leg_r * 0.88, leg_r * 0.88, rings_len=2, segs_u=18, mat=mat_gold, cap_start_dome=False)
            objs.extend([sole, vamp, heel, strap, create_outline_shell(vamp, outline_mat, out_t * 0.85)])

        elif style == "dress_oxford":
            sole = make_shell(f"Cloth_Foot_{side}_OxSole", 0.000, 0.022, 0.96, 1.00, 0.0, mat_black, round_top=False)
            vamp = make_shell(f"Cloth_Foot_{side}_OxUpper", 0.018, 0.104, 0.94, 0.97, 0.0, mat_upper, round_top=True)
            objs.extend([sole, vamp, create_outline_shell(vamp, outline_mat, out_t)])

        elif style == "boot":
            sole  = make_shell(f"Cloth_Foot_{side}_BootSole", 0.000, 0.026, 1.00, 1.00, 0.0, mat_black, round_top=False)
            vamp  = make_shell(f"Cloth_Foot_{side}_BootUpper", 0.020, 0.108, 0.97, 0.96, 0.004, mat_upper, round_top=True)
            shaft = make_smooth_tube(f"Cloth_Foot_{side}_BootShaft", Vector((cx, cy, 0.075)), Vector((cx, cy, 0.205)), leg_r * 1.10, leg_r * 1.06, rings_len=6, segs_u=20, mat=mat_upper, cap_start_dome=False)
            objs.extend([sole, vamp, shaft, create_outline_shell(vamp, outline_mat, out_t), create_outline_shell(shaft, outline_mat, out_t)])

        elif style == "loafer":
            sole = make_shell(f"Cloth_Foot_{side}_LoafSole", 0.000, 0.020, 0.95, 0.97, 0.0, mat_black, round_top=False)
            vamp = make_shell(f"Cloth_Foot_{side}_LoafUpper", 0.016, 0.090, 0.93, 0.94, 0.0, mat_upper, round_top=True)
            bar  = make_pill_box(f"Cloth_Foot_{side}_GoldBar", Vector((cx, foot_cy - 0.010, 0.090)), (0.028, 0.007, 0.005), mat_gold, bevel_w=0.002)
            objs.extend([sole, vamp, bar, create_outline_shell(vamp, outline_mat, out_t)])

        else:  # chunky clean toon sneaker (matches hero_rubberhose_v1.glb!)
            sole = make_shell(f"Cloth_Foot_{side}_SnkSole", 0.000, 0.032, 1.02, 1.01, 0.0, mat_white, round_top=False)
            vamp = make_shell(f"Cloth_Foot_{side}_SnkUpper", 0.026, 0.112, 0.97, 0.95, 0.005, mat_upper, round_top=True)
            for li, (ly, lz) in enumerate([(foot_cy - fl * 0.20, 0.104), (foot_cy - fl * 0.03, 0.114)]):
                objs.append(make_pill_box(f"Cloth_Foot_{side}_SLace_{li}", Vector((cx, ly, lz)), (0.028, 0.006, 0.005), mat_accent, bevel_w=0.002))
            objs.extend([sole, vamp, create_outline_shell(sole, outline_mat, out_t), create_outline_shell(vamp, outline_mat, out_t)])

    return objs

# ==============================================================================
# 4. TRIM COVERED UNDER-BODY GEOMETRY (100% IMPOSSIBLE FOR BODY TO POKE OUT!)
# ==============================================================================
def trim_bare_arm_above_cutoff(arm_obj_mesh, wrist_pos, shoulder_pos, w_cutoff):
    """Deletes only the covered upper/forearm vertices (w < w_cutoff) while preserving
       the seamless tucked wrist + 5-finger articulated hand 100% intact!"""
    e_w = (wrist_pos - shoulder_pos).normalized()
    me = arm_obj_mesh.data
    bm = bmesh.new()
    bm.from_mesh(me)
    mw = arm_obj_mesh.matrix_world
    del_verts = [v for v in bm.verts if (mw @ v.co - wrist_pos).dot(e_w) < w_cutoff]
    if del_verts and len(del_verts) < len(bm.verts) - 20:
        bmesh.ops.delete(bm, geom=del_verts, context='VERTS')
        bm.to_mesh(me)
        set_smooth_shading(me)
    bm.free()

def clean_covered_underbody(metrics, spec):
    """Removes every bare body mesh hidden under clothes so NOTHING can ever poke out during animation!"""
    sleeve_frac = spec.get("sleeve_frac", 0.96)
    bot_style = spec["bot_style"]
    arm_len = (metrics["wr_l"] - metrics["sh_l"]).length

    for o in list(bpy.data.objects):
        if o.type != 'MESH':
            continue
        n = o.name
        # Always remove hidden bare torso & bare feet (covered by top & shoes!)
        if n.startswith("Base_Torso") or n.startswith("Base_Foot_"):
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        # Remove bare legs whenever wearing pants/jeans/trousers/chinos/joggers!
        if n.startswith("Base_Leg_") and bot_style in ("jeans", "trousers", "chinos", "joggers", "flared_suit_pants"):
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        # Trim covered upper/forearm inside sleeves!
        if n.startswith("Base_ArmHand_L") or n.startswith("Base_ArmHand_R"):
            side = "L" if "_L" in n else "R"
            wr = metrics["wr_l"] if side == "L" else metrics["wr_r"]
            sh = metrics["sh_l"] if side == "L" else metrics["sh_r"]
            if sleeve_frac >= 0.85:
                # Long sleeves: keep ONLY hand + 4.5cm tucked wrist collar inside cuff!
                trim_bare_arm_above_cutoff(o, wr, sh, w_cutoff=-0.045)
            elif sleeve_frac >= 0.30:
                # Short sleeves (Polo): trim only inside the upper sleeve!
                trim_bare_arm_above_cutoff(o, wr, sh, w_cutoff=-arm_len * (1.0 - sleeve_frac + 0.10))

# ==============================================================================
# 5. COMPLETE CLEAN LIGHTWEIGHT TOON GARMENT BUILDER (ZERO POKE-THROUGH!)
# ==============================================================================
def build_outfit_on_rig(arm_obj, metrics, spec, tex_dir, outline_mat, kei_png=None):
    prefix = spec["id"]
    z_pelvis = metrics["z_pelvis"]
    z_chest = metrics["z_chest"]
    z_neck = metrics["z_neck"]
    rx = metrics["torso_rx"]
    ry = metrics["torso_ry"]
    arm_r = metrics["arm_r"]
    leg_r = metrics["leg_r"]
    out_t = metrics["outline_body"] * 0.94

    top_style = spec["top_style"]
    bot_style = spec["bot_style"]
    z_top_bot = z_pelvis - (0.055 if top_style in ("hoodie", "suit_blazer", "trench_coat") else 0.015)
    if top_style == "cropped_hoodie":
        z_top_bot = z_pelvis + 0.075
    elif top_style == "trench_coat":
        z_top_bot = 0.38
    z_top_hi = z_chest + 0.028

    torso_circ = math.pi * (rx * 1.18 + ry * 1.18)
    torso_h = z_top_hi - z_top_bot

    # Materials (100% clean lightweight animated toon shaders!)
    mat_top_clean = make_toon_mat(
        f"{prefix}_TopClean", spec["top_rgb"],
        roughness=spec.get("top_rough", 0.82), coat=spec.get("top_coat", 0.0)
    )
    if spec.get("back_kei_only") and kei_png:
        # Backside KEI Logo ONLY on hoodie torso; sleeves/hood/pocket use pure solid grey!
        mat_top_torso = make_hero_back_kei_mat(
            f"{prefix}_TorsoBackKEI", spec["top_rgb"], kei_png, tex_dir, torso_circ, torso_h
        )
    else:
        mat_top_torso = mat_top_clean

    mat_trim = make_toon_mat(f"{prefix}_Trim", spec.get("trim_rgb", tuple(max(0.0, c * 0.88) for c in spec["top_rgb"])), roughness=0.84)
    mat_bot = make_toon_mat(f"{prefix}_Bot", spec["bot_rgb"], roughness=spec.get("bot_rough", 0.84), coat=spec.get("bot_coat", 0.0))
    mat_inner = make_toon_mat(f"{prefix}_Inner", spec.get("inner_rgb", (0.96, 0.96, 0.98)), roughness=0.76)
    mat_accent = make_toon_mat(f"{prefix}_Accent", spec.get("accent_rgb", (0.62, 0.10, 0.16)), roughness=0.45, coat=0.20)
    mat_gold = make_toon_mat(f"{prefix}_Gold", (0.88, 0.70, 0.24), roughness=0.28, metallic=0.85)
    mat_belt = make_toon_mat(f"{prefix}_Belt", (0.08, 0.07, 0.08), roughness=0.45)

    created = []

    # ------------------------------------------------------------------
    # A) BOTTOMS (JEANS, TROUSERS, CHINOS, JOGGERS, SKIRTS)
    # ------------------------------------------------------------------
    z_waist = z_pelvis + 0.082
    z_hip_bot = z_pelvis - 0.075

    if bot_style in ("jeans", "trousers", "chinos", "joggers", "flared_suit_pants"):
        pel_prof = []
        for i in range(10):
            t = i / 9.0
            z = z_hip_bot + (z_waist - z_hip_bot) * t
            s = 1.05 + 0.03 * math.sin(t * math.pi)
            pel_prof.append((rx * s, ry * s, z, 0.0))
        pel = make_uv_torso_garment(f"Cloth_Pelvis_{prefix}", pel_prof, segs_u=32, mat=mat_bot, cap_bot=True, cap_top=True)
        created.extend([pel, create_outline_shell(pel, outline_mat, out_t)])

        if bot_style in ("trousers", "chinos") and top_style not in ("hoodie", "suit_blazer", "trench_coat", "knit_turtleneck"):
            belt_p = [(rx * 1.10, ry * 1.10, z_waist - 0.022, 0.0), (rx * 1.10, ry * 1.10, z_waist + 0.012, 0.0)]
            bm = make_uv_torso_garment(f"Cloth_Pelvis_Belt_{prefix}", belt_p, segs_u=32, mat=mat_belt, cap_bot=False, cap_top=False)
            bk = make_pill_box(f"Cloth_Pelvis_Buckle_{prefix}", Vector((0, -(ry * 1.12), z_waist - 0.005)), (0.020, 0.006, 0.015), mat_gold, bevel_w=0.002)
            created.extend([bm, bk])

        for side, hp_k, an_k in (("L", "hp_l", "an_l"), ("R", "hp_r", "an_r")):
            hp, an = metrics[hp_k].copy(), metrics[an_k].copy()
            r_top = leg_r * (1.16 if bot_style in ("jeans", "joggers") else 1.14)
            if bot_style == "flared_suit_pants":
                r_bot, z_hem = leg_r * 1.24, an.z - 0.028
            elif bot_style == "joggers":
                r_bot, z_hem = leg_r * 0.94, an.z + 0.015
            else:
                r_bot, z_hem = leg_r * (1.06 if bot_style == "jeans" else 1.03), an.z + 0.004
            leg = make_smooth_tube(
                f"Cloth_Leg_{side}_{prefix}",
                Vector((hp.x, hp.y, hp.z + 0.060)), Vector((an.x, an.y, z_hem)),
                r_top, r_bot, rings_len=24, segs_u=24, mat=mat_bot,
                cap_start_dome=True, cap_end_dome=False
            )
            created.extend([leg, create_outline_shell(leg, outline_mat, out_t)])
            if bot_style == "joggers":
                cuff = make_smooth_tube(
                    f"Cloth_Leg_{side}_Cuff_{prefix}",
                    Vector((an.x, an.y, z_hem - 0.025)), Vector((an.x, an.y, z_hem + 0.012)),
                    leg_r * 0.92, leg_r * 0.94, rings_len=4, segs_u=20, mat=mat_trim, cap_start_dome=False
                )
                created.append(cuff)

    elif bot_style in ("pleated_skirt", "midi_skirt", "party_gown_skirt"):
        z_hem = 0.36 if bot_style == "pleated_skirt" else (0.28 if bot_style == "midi_skirt" else 0.16)
        flare_x = rx * (1.58 if bot_style != "party_gown_skirt" else 1.85)
        flare_y = ry * (1.55 if bot_style != "party_gown_skirt" else 1.82)
        sk_prof = []
        for i in range(18):
            t = i / 17.0
            z = z_hem + (z_waist + 0.025 - z_hem) * t
            k = (1.0 - t) ** 1.22
            sk_prof.append((rx * 1.05 * (1.0 - k) + flare_x * k, ry * 1.05 * (1.0 - k) + flare_y * k, z, 0.0))
        skirt = make_uv_torso_garment(f"Cloth_Skirt_{prefix}", sk_prof, segs_u=38, mat=mat_bot, cap_bot=False, cap_top=True)
        sash_p = [(rx * 1.11, ry * 1.11, z_waist - 0.014, 0.0), (rx * 1.11, ry * 1.11, z_waist + 0.026, 0.0)]
        sash = make_uv_torso_garment(f"Cloth_Torso_Sash_{prefix}", sash_p, segs_u=32, mat=mat_accent, cap_bot=False, cap_top=False)
        bk = make_pill_box(f"Cloth_Torso_Buckle_{prefix}", Vector((0, -(ry * 1.13), z_waist + 0.006)), (0.020, 0.006, 0.016), mat_gold, bevel_w=0.002)
        created.extend([skirt, create_outline_shell(skirt, outline_mat, out_t), sash, bk])

    # ------------------------------------------------------------------
    # B) TOPS (SMOOTH ROUNDED HERO HOODIE, SUITS, PARTY BLAZER, COATS, DRESSES)
    # ------------------------------------------------------------------
    is_jacket = top_style in ("suit_blazer", "party_suit_blazer", "denim_jacket", "bomber_jacket", "trench_coat")

    # Smooth rounded pill-capsule silhouette matching hero_rubberhose_v1.glb!
    top_prof = []
    n_tp = 24
    for i in range(n_tp):
        t = i / float(n_tp - 1)
        z = z_top_bot + (z_top_hi - z_top_bot) * t
        if top_style == "trench_coat":
            k = (1.0 - t) ** 1.35
            sx, sy = rx * (1.16 * (1.0 - k) + 1.50 * k), ry * (1.16 * (1.0 - k) + 1.48 * k)
        elif top_style == "party_suit_blazer":
            cinch = 1.0 - 0.08 * math.exp(-((t - 0.36) / 0.22) ** 2)
            base_s = 1.16 if t > 0.08 else (1.10 + 0.06 * (t / 0.08))
            if t > 0.88:
                base_s *= math.cos(((t - 0.88) / 0.12) * 0.40 * math.pi)
            sx, sy = rx * base_s * cinch, ry * base_s * cinch
        elif top_style in ("hoodie", "cropped_hoodie"):
            # Exact smooth rounded capsule hoodie of hero_rubberhose_v1.glb!
            if t < 0.10:
                k = math.sin((t / 0.10) * 0.5 * math.pi)
                s = 0.88 + 0.30 * k
            elif t > 0.88:
                k = math.cos(((t - 0.88) / 0.12) * 0.42 * math.pi)
                s = 1.18 * k
            else:
                s = 1.18 + 0.03 * math.sin(((t - 0.10) / 0.78) * math.pi)
            sx, sy = rx * s, ry * s
        else:
            if t < 0.08:
                s = 1.08 + 0.06 * (t / 0.08)
            elif t > 0.88:
                s = 1.14 * math.cos(((t - 0.88) / 0.12) * 0.40 * math.pi)
            else:
                s = 1.14 + 0.03 * math.sin(t * math.pi)
            sx, sy = rx * s, ry * s
        top_prof.append((sx, sy, z, 0.0))

    if is_jacket:
        # Clean SINGLE-SHELL tailored blazer/jacket with crisp V-neck upper opening + cleanly seated inner shirt V-insert (ZERO layer fighting!)
        v_depth = 0.44 if top_style in ("suit_blazer", "party_suit_blazer") else 0.36
        v_hu = 0.062 if top_style in ("suit_blazer", "party_suit_blazer") else 0.048
        jacket = make_uv_torso_garment(
            f"Cloth_Torso_Jacket_{prefix}", top_prof, segs_u=36, mat=mat_top_torso,
            cap_bot=True, cap_top=False, v_neck_depth=v_depth, v_neck_half_u=v_hu
        )
        created.extend([jacket, create_outline_shell(jacket, outline_mat, out_t)])

        # Clean inner shirt chest insert ONLY across the upper V-neck (zero back/side overlap!)
        z_v_lo = z_top_bot + (z_top_hi - z_top_bot) * (1.0 - v_depth - 0.08)
        in_prof = [
            (rx * 1.05, ry * 1.05, z_v_lo, 0.0),
            (rx * 1.08, ry * 1.08, 0.5 * (z_v_lo + z_top_hi), 0.0),
            (rx * 0.82, ry * 0.82, z_top_hi, 0.0),
        ]
        inner = make_uv_torso_garment(f"Cloth_Chest_InnerV_{prefix}", in_prof, segs_u=28, mat=mat_inner, cap_bot=True, cap_top=True)
        created.append(inner)

        # Crisp tailored lapels framing the V-neck!
        lap_mat = make_toon_mat(f"{prefix}_Lapel", spec.get("lapel_rgb", spec["top_rgb"]),
                                roughness=0.35, coat=0.35) if top_style == "party_suit_blazer" else mat_trim
        for lsign in (-1.0, 1.0):
            lap = make_pill_box(
                f"Cloth_Chest_Lapel_{int(lsign+2)}_{prefix}",
                Vector((lsign * 0.052, -(ry * 1.15), z_top_hi - 0.105)),
                (0.022, 0.008, 0.115), lap_mat,
                rot_euler=(math.radians(-6), math.radians(lsign * 18), math.radians(-lsign * 18)),
                bevel_w=0.003
            )
            created.append(lap)

        # Male Dress Suit Collar + Silk Tie
        if top_style == "suit_blazer":
            col_p = [(rx * 0.42, ry * 0.46, z_chest - 0.005, 0.0), (rx * 0.46, ry * 0.50, z_neck + 0.022, 0.0)]
            col = make_uv_torso_garment(f"Cloth_Chest_Collar_{prefix}", col_p, segs_u=24, mat=mat_inner, cap_bot=False, cap_top=False)
            tk = make_pill_box(f"Cloth_Chest_TieKnot_{prefix}", Vector((0, -(ry * 0.85), z_chest - 0.005)), (0.015, 0.010, 0.014), mat_accent, bevel_w=0.003)
            tb = make_pill_box(f"Cloth_Chest_TieBlade_{prefix}", Vector((0, -(ry * 1.10), z_chest - 0.105)), (0.020, 0.007, 0.095), mat_accent, bevel_w=0.003)
            created.extend([col, tk, tb])

        # Clean Front Jacket Buttons
        bmat = mat_gold if top_style in ("party_suit_blazer", "trench_coat") else mat_belt
        for bz in (z_pelvis + 0.14, z_pelvis + 0.06):
            created.append(make_pill_box(f"Cloth_Torso_Btn_{int(bz*100)}", Vector((0.022, -(ry * 1.16), bz)), (0.008, 0.005, 0.008), bmat, bevel_w=0.002))

    else:
        torso_g = make_uv_torso_garment(f"Cloth_Torso_{prefix}", top_prof, segs_u=36, mat=mat_top_torso, cap_bot=True, cap_top=True)
        created.extend([torso_g, create_outline_shell(torso_g, outline_mat, out_t)])

        if top_style in ("hoodie", "cropped_hoodie"):
            # Smooth collar rim + plump rounded teardrop hood behind neck (exact hero_rubberhose_v1 look!)
            col_p = [(rx * 0.62, ry * 0.65, z_chest - 0.020, 0.0), (rx * 0.56, ry * 0.60, z_chest + 0.036, 0.0)]
            collar = make_uv_torso_garment(f"Cloth_Chest_HoodCollar_{prefix}", col_p, segs_u=28, mat=mat_trim, cap_bot=False, cap_top=True)
            hood = make_plump_teardrop_hood(f"Cloth_Chest_Hood_{prefix}", z_chest, rx, ry, mat_top_clean)
            # Sleek contoured kangaroo pocket hugging the front hoodie curve!
            pkt = make_curved_pocket(f"Cloth_Torso_KangarooPkt_{prefix}", rx * 1.18, ry * 1.18, z_top_bot + 0.045, z_top_bot + 0.175, mat_trim)
            # Crisp vertical white hoodie drawstrings with dark outline (just like hero_rubberhose_v1.glb!)
            str_mat = make_toon_mat(f"{prefix}_Drawstring", (0.96, 0.96, 0.98), roughness=0.70)
            for ds in (-1.0, 1.0):
                d_obj = make_smooth_tube(
                    f"Cloth_Chest_Drawstring_{int(ds+2)}_{prefix}",
                    Vector((ds * 0.034, -(ry * 1.15), z_chest + 0.008)),
                    Vector((ds * 0.038, -(ry * 1.22), z_chest - 0.125)),
                    0.0060, 0.0060, rings_len=6, segs_u=12, mat=str_mat,
                    cap_start_dome=True, cap_end_dome=True
                )
                created.extend([d_obj, create_outline_shell(d_obj, outline_mat, 0.0025)])
            created.extend([
                collar, create_outline_shell(collar, outline_mat, out_t * 0.85),
                hood, create_outline_shell(hood, outline_mat, out_t * 0.90),
                pkt, create_outline_shell(pkt, outline_mat, out_t * 0.65),
            ])
        elif top_style in ("oxford_shirt", "polo_shirt", "knit_turtleneck"):
            col_h = 0.062 if top_style == "knit_turtleneck" else 0.032
            col_p = [(rx * 0.44, ry * 0.48, z_chest - 0.010, 0.0), (rx * 0.46, ry * 0.50, z_chest + col_h, 0.0)]
            col = make_uv_torso_garment(f"Cloth_Chest_Collar_{prefix}", col_p, segs_u=24, mat=mat_trim if top_style == "knit_turtleneck" else mat_top_clean, cap_bot=False, cap_top=False)
            created.append(col)

    # ------------------------------------------------------------------
    # C) SLEEVES (BALL-AND-SOCKET SHOULDER TUCKED INTO TORSO + ZERO LOGO!)
    # ------------------------------------------------------------------
    sleeve_frac = spec.get("sleeve_frac", 0.96)
    if sleeve_frac > 0.05:
        for side, sh_k, wr_k in (("L", "sh_l", "wr_l"), ("R", "sh_r", "wr_r")):
            sh = metrics[sh_k].copy()
            wr = metrics[wr_k].copy()
            e_arm = (wr - sh).normalized()
            # Embed sleeve 4.5cm smoothly into upper chest -> seamless shoulder curve at ALL poses!
            p_start = sh - e_arm * 0.045
            p_end = sh.lerp(wr, sleeve_frac)
            r_sh = arm_r * (1.28 if top_style in ("hoodie", "cropped_hoodie", "bomber_jacket", "trench_coat") else 1.20)
            r_en = (0.043 if sleeve_frac > 0.80 else arm_r * 1.12)
            # ALWAYS uses mat_top_clean (NEVER mat_top_torso -> KEI logo NEVER appears on sleeves!)
            slv = make_smooth_tube(
                f"Cloth_Arm_{side}_{prefix}", p_start, p_end, r_sh, r_en,
                rings_len=22, segs_u=22, mat=mat_top_clean,
                cap_start_dome=True, cap_end_dome=False
            )
            created.extend([slv, create_outline_shell(slv, outline_mat, out_t)])
            if sleeve_frac > 0.85 and top_style in ("hoodie", "cropped_hoodie", "bomber_jacket", "knit_turtleneck", "athleisure"):
                c_end = sh.lerp(wr, 0.995)
                cuff = make_smooth_tube(
                    f"Cloth_Arm_{side}_Cuff_{prefix}", p_end, c_end,
                    r_en * 0.96, 0.036, rings_len=6, segs_u=20, mat=mat_trim,
                    cap_start_dome=False, cap_end_dome=False
                )
                created.extend([cuff, create_outline_shell(cuff, outline_mat, out_t * 0.85)])

    # ------------------------------------------------------------------
    # D) SHOES PAIR
    # ------------------------------------------------------------------
    created.extend(build_shoe_pair(
        prefix, spec["shoe_style"], metrics,
        spec["shoe_rgb"], spec.get("shoe_accent_rgb", (0.96, 0.96, 0.97)), outline_mat
    ))

    # ------------------------------------------------------------------
    # E) SKIN ALL CLOTHING WITH MATCHED HERMITE SHOULDER BLEND!
    # ------------------------------------------------------------------
    skin_clothes_to_rig(created, arm_obj, metrics)
    return created

def dist_to_segment(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length

def skin_clothes_to_rig(cloth_objs, arm_obj, metrics):
    bone_segs = {
        b.name: (arm_obj.matrix_world @ b.head_local, arm_obj.matrix_world @ b.tail_local)
        for b in arm_obj.data.bones if b.use_deform
    }
    spine_names = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest"]
    leg_l_names = ["Pelvis"] + [f"Leg_0{i}.L" for i in range(1, 7)]
    leg_r_names = ["Pelvis"] + [f"Leg_0{i}.R" for i in range(1, 7)]
    skirt_names = ["Pelvis", "Leg_01.L", "Leg_02.L", "Leg_03.L", "Leg_01.R", "Leg_02.R", "Leg_03.R"]

    for obj in cloth_objs:
        obj.vertex_groups.clear()
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        mod.use_deform_preserve_volume = True

        n = obj.name
        vgroups = {}
        def get_vg(bn):
            if bn not in vgroups:
                vgroups[bn] = obj.vertex_groups.new(name=bn)
            return vgroups[bn]

        if n.startswith("Cloth_Foot_L"):
            get_vg("Foot.L").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        if n.startswith("Cloth_Foot_R"):
            get_vg("Foot.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        if n.startswith("Cloth_Chest_"):
            get_vg("Chest").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        if n.startswith("Cloth_Pelvis_"):
            get_vg("Pelvis").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue

        # Sleeves use the EXACT SAME Hermite Chest->Arm_01 shoulder socket blend as the fixed Base!
        if n.startswith("Cloth_Arm_L") or n.startswith("Cloth_Arm_R"):
            side = "L" if n.startswith("Cloth_Arm_L") else "R"
            sh = metrics["sh_l"] if side == "L" else metrics["sh_r"]
            wr = metrics["wr_l"] if side == "L" else metrics["wr_r"]
            e_arm = (wr - sh).normalized()
            arm_chain = [f"Arm_0{i}.{side}" for i in range(1, 7)]
            mw = obj.matrix_world
            for v in obj.data.vertices:
                p = mw @ v.co
                w_from_sh = (p - sh).dot(e_arm)
                if w_from_sh <= -0.016:
                    get_vg("Chest").add([v.index], 1.0, 'REPLACE')
                    continue
                if w_from_sh < 0.055:
                    t_sh = max(0.0, min(1.0, (w_from_sh + 0.016) / 0.071))
                    t_sh = t_sh * t_sh * (3.0 - 2.0 * t_sh)
                    if (1.0 - t_sh) > 0.002:
                        get_vg("Chest").add([v.index], 1.0 - t_sh, 'REPLACE')
                    if t_sh * 0.88 > 0.002:
                        get_vg(f"Arm_01.{side}").add([v.index], t_sh * 0.88, 'REPLACE')
                    if t_sh * 0.12 > 0.002:
                        get_vg(f"Arm_02.{side}").add([v.index], t_sh * 0.12, 'REPLACE')
                    continue
                ws = [(bn, math.exp(-(dist_to_segment(p, *bone_segs[bn]) ** 2) / (2.0 * 0.054 * 0.054))) for bn in arm_chain]
                ws.sort(key=lambda x: x[1], reverse=True)
                top4 = ws[:4]
                tot = sum(w for _, w in top4)
                for bn, w in top4:
                    if tot > 1e-8 and (w / tot) > 0.001:
                        get_vg(bn).add([v.index], w / tot, 'REPLACE')
            continue

        if n.startswith("Cloth_Leg_L"):
            cands, sigma = leg_l_names, 0.068
        elif n.startswith("Cloth_Leg_R"):
            cands, sigma = leg_r_names, 0.068
        elif n.startswith("Cloth_Skirt_"):
            cands, sigma = skirt_names, 0.145
        else:
            cands, sigma = spine_names, 0.095

        mw = obj.matrix_world
        for v in obj.data.vertices:
            p = mw @ v.co
            ws = [(bn, math.exp(-(dist_to_segment(p, *bone_segs[bn]) ** 2) / (2.0 * sigma * sigma))) for bn in cands]
            ws.sort(key=lambda x: x[1], reverse=True)
            top4 = ws[:4]
            tot = sum(w for _, w in top4)
            if tot < 1e-8:
                get_vg(cands[0]).add([v.index], 1.0, 'REPLACE')
            else:
                for bn, w in top4:
                    if (w / tot) > 0.001:
                        get_vg(bn).add([v.index], w / tot, 'REPLACE')

# ==============================================================================
# 6. CATALOGS: DEFAULT HERO (BACKSIDE KEI ONLY) + 8 MALE + 8 FEMALE
# ==============================================================================
HERO_DEFAULT_SPEC = {
    "id": "hero_main_v3",
    "label": "Default Hero — Smooth Grey Hoodie (Back KEI Only) + Navy Jeans + All-Stars",
    "top_style": "hoodie",
    "top_rgb": (0.56, 0.59, 0.63),      # Smooth Animated Heather Grey Hoodie!
    "trim_rgb": (0.47, 0.50, 0.54),
    "back_kei_only": True,              # BACKSIDE KEI LOGO ONLY! (Zero chest/sleeve logo!)
    "sleeve_frac": 0.96,
    "bot_style": "jeans",
    "bot_rgb": (0.12, 0.21, 0.38),      # Smooth Animated Navy Blue Jeans!
    "shoe_style": "allstar_hightop",    # Clean Black & White High-Top All-Stars!
    "shoe_rgb": (0.06, 0.06, 0.08),
    "shoe_accent_rgb": (0.96, 0.96, 0.98),
}

MALE_OUTFITS = [
    {   # 1) TAILORED MALE DRESS SUIT
        "id": "m_01_dress_suit", "label": "Male Dress Suit",
        "top_style": "suit_blazer", "top_rgb": (0.12, 0.14, 0.21), "trim_rgb": (0.09, 0.11, 0.17),
        "inner_rgb": (0.97, 0.97, 0.99), "accent_rgb": (0.64, 0.11, 0.16), "sleeve_frac": 0.95,
        "bot_style": "trousers", "bot_rgb": (0.12, 0.14, 0.21),
        "shoe_style": "dress_oxford", "shoe_rgb": (0.05, 0.05, 0.06),
    },
    {   # 2) OLIVE HOODIE + CHARCOAL JEANS
        "id": "m_02_street_hoodie", "label": "Olive Hoodie & Jeans",
        "top_style": "hoodie", "top_rgb": (0.22, 0.34, 0.25), "trim_rgb": (0.17, 0.27, 0.20), "sleeve_frac": 0.96,
        "bot_style": "jeans", "bot_rgb": (0.16, 0.18, 0.22),
        "shoe_style": "sneaker", "shoe_rgb": (0.94, 0.95, 0.97), "shoe_accent_rgb": (0.22, 0.34, 0.25),
    },
    {   # 3) NAVY BOMBER + KHAKI CHINOS + BOOTS
        "id": "m_03_bomber_chinos", "label": "Navy Bomber & Chinos",
        "top_style": "bomber_jacket", "top_rgb": (0.14, 0.22, 0.36), "trim_rgb": (0.10, 0.16, 0.28),
        "inner_rgb": (0.96, 0.96, 0.98), "sleeve_frac": 0.95,
        "bot_style": "chinos", "bot_rgb": (0.68, 0.59, 0.44),
        "shoe_style": "boot", "shoe_rgb": (0.30, 0.18, 0.11),
    },
    {   # 4) BLUE DENIM JACKET + BLACK JEANS + ALL-STARS
        "id": "m_04_denim_trucker", "label": "Denim Jacket & Black Jeans",
        "top_style": "denim_jacket", "top_rgb": (0.23, 0.39, 0.62), "trim_rgb": (0.18, 0.31, 0.52),
        "inner_rgb": (0.86, 0.87, 0.90), "sleeve_frac": 0.95,
        "bot_style": "jeans", "bot_rgb": (0.11, 0.11, 0.14),
        "shoe_style": "allstar_hightop", "shoe_rgb": (0.48, 0.10, 0.15), "shoe_accent_rgb": (0.96, 0.96, 0.98),
    },
    {   # 5) SKY OXFORD SHIRT + NAVY CHINOS + LOAFERS
        "id": "m_05_oxford_smart", "label": "Sky Oxford & Loafers",
        "top_style": "oxford_shirt", "top_rgb": (0.58, 0.75, 0.91), "trim_rgb": (0.48, 0.66, 0.84), "sleeve_frac": 0.94,
        "bot_style": "chinos", "bot_rgb": (0.14, 0.20, 0.33),
        "shoe_style": "loafer", "shoe_rgb": (0.44, 0.26, 0.14),
    },
    {   # 6) CREAM KNIT TURTLENECK + ESPRESSO TROUSERS + BOOTS
        "id": "m_06_knit_winter", "label": "Cream Knit & Trousers",
        "top_style": "knit_turtleneck", "top_rgb": (0.88, 0.84, 0.76), "trim_rgb": (0.80, 0.76, 0.68), "sleeve_frac": 0.96,
        "bot_style": "trousers", "bot_rgb": (0.25, 0.20, 0.18),
        "shoe_style": "boot", "shoe_rgb": (0.15, 0.11, 0.09),
    },
    {   # 7) COBALT TRACKSUIT + RUNNING SNEAKERS
        "id": "m_07_athletic_track", "label": "Cobalt Tracksuit",
        "top_style": "athleisure", "top_rgb": (0.16, 0.36, 0.70), "trim_rgb": (0.94, 0.95, 0.98), "sleeve_frac": 0.95,
        "bot_style": "joggers", "bot_rgb": (0.14, 0.17, 0.24),
        "shoe_style": "sneaker", "shoe_rgb": (0.18, 0.38, 0.74), "shoe_accent_rgb": (0.96, 0.96, 0.98),
    },
    {   # 8) TERRACOTTA SHORT-SLEEVE POLO + STONE CHINOS + SNEAKERS
        "id": "m_08_casual_polo", "label": "Terracotta Polo & Chinos",
        "top_style": "polo_shirt", "top_rgb": (0.74, 0.33, 0.24), "trim_rgb": (0.62, 0.26, 0.19), "sleeve_frac": 0.42,
        "bot_style": "chinos", "bot_rgb": (0.78, 0.75, 0.68),
        "shoe_style": "sneaker", "shoe_rgb": (0.95, 0.95, 0.97), "shoe_accent_rgb": (0.74, 0.33, 0.24),
    },
]

FEMALE_OUTFITS = [
    {   # 1) FEMALE PARTY DRESS SUIT (TAILORED CRIMSON BLAZER + SATIN LAPELS + FLARED SUIT PANTS + PUMPS)
        "id": "f_01_party_dress_suit", "label": "Female Party Dress Suit",
        "top_style": "party_suit_blazer", "top_rgb": (0.68, 0.11, 0.21), "lapel_rgb": (0.16, 0.05, 0.10),
        "inner_rgb": (0.96, 0.90, 0.80), "top_rough": 0.42, "top_coat": 0.32, "sleeve_frac": 0.95,
        "bot_style": "flared_suit_pants", "bot_rgb": (0.68, 0.11, 0.21), "bot_rough": 0.44, "bot_coat": 0.25,
        "shoe_style": "party_heel", "shoe_rgb": (0.10, 0.08, 0.11),
    },
    {   # 2) MIDNIGHT SATIN PARTY DRESS (SLEEVELESS WITH FIXED SHOULDERS!)
        "id": "f_02_cocktail_party_dress", "label": "Midnight Party Dress",
        "top_style": "evening_bodice", "top_rgb": (0.11, 0.18, 0.42), "accent_rgb": (0.88, 0.72, 0.28),
        "top_rough": 0.38, "top_coat": 0.38, "sleeve_frac": 0.0,
        "bot_style": "party_gown_skirt", "bot_rgb": (0.11, 0.18, 0.42), "bot_rough": 0.38, "bot_coat": 0.38,
        "shoe_style": "party_heel", "shoe_rgb": (0.86, 0.70, 0.28),
    },
    {   # 3) LAVENDER CROPPED HOODIE + BLUE JEANS + SNEAKERS
        "id": "f_03_lavender_hoodie_jeans", "label": "Lavender Hoodie & Jeans",
        "top_style": "cropped_hoodie", "top_rgb": (0.68, 0.58, 0.86), "trim_rgb": (0.58, 0.48, 0.76), "sleeve_frac": 0.95,
        "bot_style": "jeans", "bot_rgb": (0.22, 0.38, 0.62),
        "shoe_style": "sneaker", "shoe_rgb": (0.95, 0.94, 0.98), "shoe_accent_rgb": (0.68, 0.58, 0.86),
    },
    {   # 4) PARISIAN CAMEL TRENCH COAT + BLACK TROUSERS + ANKLE BOOTS
        "id": "f_04_camel_trench", "label": "Camel Trench & Boots",
        "top_style": "trench_coat", "top_rgb": (0.74, 0.58, 0.40), "trim_rgb": (0.64, 0.48, 0.32),
        "inner_rgb": (0.96, 0.93, 0.88), "sleeve_frac": 0.95,
        "bot_style": "trousers", "bot_rgb": (0.10, 0.10, 0.13),
        "shoe_style": "boot", "shoe_rgb": (0.18, 0.11, 0.09),
    },
    {   # 5) DENIM JACKET + CORAL-ROSE MIDI DRESS + WHITE ALL-STARS
        "id": "f_05_denim_sundress", "label": "Denim Jacket & Rose Dress",
        "top_style": "denim_jacket", "top_rgb": (0.26, 0.44, 0.68), "trim_rgb": (0.20, 0.36, 0.58),
        "inner_rgb": (0.88, 0.44, 0.50), "accent_rgb": (0.96, 0.94, 0.92), "sleeve_frac": 0.94,
        "bot_style": "midi_skirt", "bot_rgb": (0.88, 0.44, 0.50),
        "shoe_style": "allstar_hightop", "shoe_rgb": (0.94, 0.95, 0.97), "shoe_accent_rgb": (0.10, 0.10, 0.14),
    },
    {   # 6) IVORY OFFICE BLOUSE + NAVY PLEATED SKIRT + LOAFERS
        "id": "f_06_office_blouse_skirt", "label": "Ivory Blouse & Navy Skirt",
        "top_style": "oxford_shirt", "top_rgb": (0.96, 0.94, 0.89), "trim_rgb": (0.90, 0.88, 0.82),
        "accent_rgb": (0.14, 0.18, 0.34), "sleeve_frac": 0.94,
        "bot_style": "pleated_skirt", "bot_rgb": (0.13, 0.19, 0.35),
        "shoe_style": "loafer", "shoe_rgb": (0.13, 0.11, 0.12),
    },
    {   # 7) DUSTY-ROSE KNIT SWEATER + NAVY JEANS + CHESTNUT BOOTS
        "id": "f_07_rose_knit_jeans", "label": "Rose Knit & Navy Jeans",
        "top_style": "knit_turtleneck", "top_rgb": (0.82, 0.48, 0.54), "trim_rgb": (0.72, 0.40, 0.46), "sleeve_frac": 0.96,
        "bot_style": "jeans", "bot_rgb": (0.12, 0.21, 0.38),
        "shoe_style": "boot", "shoe_rgb": (0.50, 0.32, 0.20),
    },
    {   # 8) MINT ATHLEISURE PULLOVER + CHARCOAL JOGGERS + SNEAKERS
        "id": "f_08_mint_athleisure", "label": "Mint Athleisure Set",
        "top_style": "athleisure", "top_rgb": (0.28, 0.70, 0.64), "trim_rgb": (0.22, 0.58, 0.52), "sleeve_frac": 0.95,
        "bot_style": "joggers", "bot_rgb": (0.19, 0.20, 0.24),
        "shoe_style": "sneaker", "shoe_rgb": (0.95, 0.97, 0.97), "shoe_accent_rgb": (0.28, 0.70, 0.64),
    },
]

# ==============================================================================
# 7. RIG HELPERS + DEFAULT HERO BUILDER (EXACT MALE BASE FACE + WHITE COWLICK!)
# ==============================================================================
def extract_metrics_from_v3_blend(arm_obj):
    bones = arm_obj.data.bones
    mw = arm_obj.matrix_world
    def bhead(n): return mw @ bones[n].head_local
    def btail(n): return mw @ bones[n].tail_local

    z_pelvis = bhead("Pelvis").z + 0.03
    z_chest = bhead("Neck").z
    z_neck = bhead("Head").z
    z_head_top = btail("Head").z
    sh_l, wr_l = bhead("Arm_01.L"), bhead("Hand.L")
    sh_r, wr_r = bhead("Arm_01.R"), bhead("Hand.R")
    hp_l, an_l = bhead("Leg_01.L"), bhead("Foot.L")
    hp_r, an_r = bhead("Leg_01.R"), bhead("Foot.R")
    head_r = 0.5 * (z_head_top - z_neck)
    return {
        "z_pelvis": z_pelvis, "z_chest": z_chest, "z_neck": z_neck, "z_head_top": z_head_top,
        "head_r": head_r,
        "torso_rx": 0.165, "torso_ry": 0.125,
        "sh_l": sh_l, "sh_r": sh_r, "wr_l": wr_l, "wr_r": wr_r,
        "hp_l": hp_l, "hp_r": hp_r, "an_l": an_l, "an_r": an_r,
        "arm_r": 0.044, "leg_r": 0.058,
        "outline_body": head_r * 0.030,
    }

def get_or_create_outline_mat():
    for m in bpy.data.materials:
        if "outline" in m.name.lower() or "2b164a" in m.name.lower():
            m.use_backface_culling = True
            return m
    mat = bpy.data.materials.new("Stryga_Ink_Outline_2B164A")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.024, 0.008, 0.068, 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    mat.use_backface_culling = True
    return mat

def append_hero_white_cowlick(old_hero_blend, arm_obj, z_head_top, outline_mat):
    """
    Copies ONLY Hero's locked White Cowlick Hair Tuft (+ its ink outline) from old_hero_blend
    onto the clean Universal Base Male Head bone -> guarantees 100% IDENTICAL crisp Male Face!
    """
    with bpy.data.libraries.load(old_hero_blend, link=False) as (df, dt):
        dt.objects = [n for n in df.objects]
    imported = [o for o in dt.objects if o is not None]
    for o in imported:
        bpy.context.collection.objects.link(o)

    # Clear animation on imported rig temporarily so cowlick is read at exact rest pose
    for o in imported:
        if o.type == 'ARMATURE' and o.animation_data:
            o.animation_data.action = None
    bpy.context.view_layer.update()

    kept_cowlick = []
    for o in imported:
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            omn, omx = world_bbox([o])
            # White cowlick tuft sits strictly at the top crown of the head (rising above z_head_top!)
            is_cowlick = (omx.z > z_head_top + 0.006) and (omn.z > z_head_top - 0.16) and (len(o.data.vertices) != 693)
            if is_cowlick:
                mw = o.matrix_world.copy()
                o.parent = None
                o.modifiers.clear()
                o.vertex_groups.clear()
                o.matrix_world = mw
                o.parent = arm_obj
                mod = o.modifiers.new("Armature", 'ARMATURE')
                mod.object = arm_obj
                vg = o.vertex_groups.new(name="Head")
                vg.add([v.index for v in o.data.vertices], 1.0, 'REPLACE')
                o.name = f"Hero_WhiteCowlick_{len(kept_cowlick)}"
                kept_cowlick.append(o)
                continue
        bpy.data.objects.remove(o, do_unlink=True)

    slog(f"[HERO FACE & COWLICK] Built on exact clean Universal Base Male Face; attached {len(kept_cowlick)} locked White Cowlick mesh(es).")
    assert len(kept_cowlick) >= 1, "Failed to transfer Hero White Cowlick hair tuft!"
    return kept_cowlick

def dress_and_export(base_blend, spec, out_dir, tex_dir, kei_png=None, old_hero_blend=None, extra_glb_alias=None):
    bpy.ops.wm.open_mainfile(filepath=base_blend)
    bpy.context.scene.frame_set(1)
    arm_obj = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    metrics = extract_metrics_from_v3_blend(arm_obj)
    outline_mat = get_or_create_outline_mat()

    # If building Default Hero: attach locked White Cowlick onto clean Universal Base Male head!
    if old_hero_blend:
        append_hero_white_cowlick(old_hero_blend, arm_obj, metrics["z_head_top"], outline_mat)

    # Trim/remove ALL covered under-body parts -> ZERO poke-through at ANY pose!
    clean_covered_underbody(metrics, spec)

    # Build clean lightweight animated toon outfit!
    build_outfit_on_rig(arm_obj, metrics, spec, tex_dir, outline_mat, kei_png=kei_png)

    bpy.context.scene.frame_set(1)
    blend_out = os.path.join(out_dir, f"{spec['id']}.blend")
    glb_out = os.path.join(out_dir, f"{spec['id']}.glb")
    bpy.ops.wm.save_as_mainfile(filepath=blend_out)

    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=glb_out, export_format='GLB', use_selection=True,
        export_animations=True, export_skins=True, export_def_bones=True,
        export_bake_animation=True, export_force_sampling=True, export_apply=False,
    )
    if extra_glb_alias:
        import shutil
        shutil.copy2(glb_out, os.path.join(out_dir, extra_glb_alias))
    sz_mb = os.path.getsize(glb_out) / (1024 * 1024)
    slog(f"[EXPORTED] {os.path.basename(glb_out)} ({sz_mb:.2f} MB)")
    return blend_out, glb_out

# ==============================================================================
# 8. QA RENDERS (DEFAULT HERO + FIXED BASES SHOULDER CHECK + 8M & 8F CATALOGS!)
# ==============================================================================
def setup_qa_studio(res_x, res_y):
    clear_scene()
    scene = bpy.context.scene
    for eng in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT', 'BLENDER_WORKBENCH'):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            pass
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.view_settings.view_transform = 'Standard'

    world = bpy.data.worlds.new("QAWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.80, 0.84, 0.90, 1.0)
        bg.inputs[1].default_value = 1.15

    sun1 = bpy.data.lights.new("KeySun", 'SUN')
    sun1.energy = 2.4
    s1 = bpy.data.objects.new("KeySun", sun1)
    s1.rotation_euler = (math.radians(46), math.radians(16), math.radians(-26))
    bpy.context.collection.objects.link(s1)

    sun2 = bpy.data.lights.new("FillSun", 'SUN')
    sun2.energy = 1.05
    s2 = bpy.data.objects.new("FillSun", sun2)
    s2.rotation_euler = (math.radians(55), math.radians(-18), math.radians(150))
    bpy.context.collection.objects.link(s2)

    bpy.ops.mesh.primitive_plane_add(size=26, location=(0, 0, 0))
    gmat = bpy.data.materials.new("Floor")
    gmat.use_nodes = True
    gmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.87, 0.89, 0.93, 1.0)
    bpy.context.active_object.data.materials.append(gmat)
    return scene

def append_rig_at(blend_path, loc, yaw_deg=0.0, keep_anim=False, eval_frame=1):
    with bpy.data.libraries.load(blend_path, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    for o in objs:
        bpy.context.collection.objects.link(o)
    for o in objs:
        if o.type == 'ARMATURE':
            if not keep_anim and o.animation_data:
                o.animation_data.action = None
            o.location = Vector(loc)
            o.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    if keep_anim:
        bpy.context.scene.frame_set(eval_frame)
    return objs

def render_hero_qa(hero_blend, out_png):
    """4-view Default Hero QA: Front | 3/4 | Back (Crisp KEI Logo ONLY!) | Animated Pose (Zero Poke-Through!)"""
    scene = setup_qa_studio(2000, 1000)
    append_rig_at(hero_blend, (-1.35, 0.0, 0.0), yaw_deg=0.0,   keep_anim=False)
    append_rig_at(hero_blend, (-0.45, 0.0, 0.0), yaw_deg=-26.0, keep_anim=False)
    append_rig_at(hero_blend, (+0.45, 0.0, 0.0), yaw_deg=180.0, keep_anim=False)
    append_rig_at(hero_blend, (+1.35, 0.0, 0.0), yaw_deg=-18.0, keep_anim=True, eval_frame=48)

    scene.frame_set(48)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("HeroCam")
    cam_d.lens = 50
    cam_o = bpy.data.objects.new("HeroCam", cam_d)
    cam_o.location = (0.0, -5.0, 0.96)
    cam_o.rotation_euler = (math.radians(88.8), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(out_png)}")

def render_bases_shoulder_qa(male_blend, female_blend, out_png):
    """4-figure QA proving Universal Male & Female Shoulders stay 100% attached in Rest AND Animated Poses!"""
    scene = setup_qa_studio(2000, 1000)
    append_rig_at(male_blend,   (-1.35, 0.0, 0.0), yaw_deg=-15.0, keep_anim=False)
    append_rig_at(male_blend,   (-0.45, 0.0, 0.0), yaw_deg=-28.0, keep_anim=True, eval_frame=48)
    append_rig_at(female_blend, (+0.45, 0.0, 0.0), yaw_deg=-15.0, keep_anim=False)
    append_rig_at(female_blend, (+1.35, 0.0, 0.0), yaw_deg=-28.0, keep_anim=True, eval_frame=48)

    scene.frame_set(48)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("BaseCam")
    cam_d.lens = 50
    cam_o = bpy.data.objects.new("BaseCam", cam_d)
    cam_o.location = (0.0, -5.0, 0.96)
    cam_o.rotation_euler = (math.radians(88.8), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(out_png)}")

def render_catalog_8(blend_paths, out_png):
    scene = setup_qa_studio(2000, 1200)
    xs = [-1.44, -0.48, +0.48, +1.44]
    for idx, bpath in enumerate(blend_paths):
        row = idx // 4
        col = idx % 4
        z_off = 2.02 if row == 0 else 0.0
        # Render half in clean rest pose and alternating ones in animated gesture pose to verify ZERO poke-through!
        append_rig_at(bpath, (xs[col], 0.0, z_off), yaw_deg=-12.0, keep_anim=(idx % 2 == 1), eval_frame=48)
        if row == 0:
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(xs[col], 0.0, z_off - 0.02))
            bpy.context.active_object.scale = (0.90, 0.70, 0.04)

    scene.frame_set(48)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("CatCam")
    cam_d.lens = 58
    cam_o = bpy.data.objects.new("CatCam", cam_d)
    cam_o.location = (0.0, -7.8, 1.92)
    cam_o.rotation_euler = (math.radians(90.0), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(out_png)}")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    male_base, female_base, old_hero_base, kei_png, out_dir = argv[0], argv[1], argv[2], argv[3], argv[4]
    os.makedirs(out_dir, exist_ok=True)
    tex_dir = os.path.join(out_dir, "_toon_textures")

    # 1) QA Check of Fixed Universal Bases (Rest + Animated Shoulder Attachment!)
    render_bases_shoulder_qa(male_base, female_base, os.path.join(out_dir, "bases_shoulder_fix_qa.png"))

    # 2) Default Main Character (Exact Universal Male Base Face + White Cowlick + Smooth Grey Back-KEI Hoodie + Navy Jeans + All-Stars)
    hero_b, _ = dress_and_export(
        male_base, HERO_DEFAULT_SPEC, out_dir, tex_dir,
        kei_png=kei_png, old_hero_blend=old_hero_base, extra_glb_alias="hero_kei_v3.glb"
    )
    render_hero_qa(hero_b, os.path.join(out_dir, "hero_main_v3_qa.png"))

    # 3) All 8 Male Outfits (Smooth Animated Toon Style, Zero Poke-Through)
    male_blends = [dress_and_export(male_base, sp, out_dir, tex_dir)[0] for sp in MALE_OUTFITS]
    render_catalog_8(male_blends, os.path.join(out_dir, "male_outfits_v3_catalog.png"))

    # 4) All 8 Female Outfits (Smooth Animated Toon Style, Zero Poke-Through)
    fem_blends = [dress_and_export(female_base, sp, out_dir, tex_dir)[0] for sp in FEMALE_OUTFITS]
    render_catalog_8(fem_blends, os.path.join(out_dir, "female_outfits_v3_catalog.png"))

    with open(os.path.join(out_dir, "outfit_v3_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
