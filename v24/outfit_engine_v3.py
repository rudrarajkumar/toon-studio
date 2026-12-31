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
# 1. REAL-FABRIC PROCEDURAL TEXTURE SYNTHESIZER (BAKED PNGs FOR BLENDER + GLB!)
# ==============================================================================
TEX_CACHE = {}

def save_rgba_np_png(arr, path):
    h, w, _ = arr.shape
    img = bpy.data.images.new("_tmp_tex", width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.clip(arr, 0.0, 1.0).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def load_rgba_np_png(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    return arr

def resize_rgba_nearest_bilinear(src, out_h, out_w):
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

def make_fabric_maps(tex_dir, key, fabric_type, base_rgb, accent_rgb=None, size=512,
                     stitch_rgb=None, kei_png=None, torso_circ=0.98, torso_h=0.52):
    """
    Synthesizes real-fabric diffuse + bump PNG textures (packed into .blend and .glb):
      - fleece:   heather marled cotton fleece knit + micro-pile grain (+ optional KEI logos!)
      - denim:    45-deg indigo diagonal twill weave + whiskering fade + contrast topstitching
      - wool:     fine diagonal worsted suiting weave
      - satin:    smooth lustrous evening fabric with subtle directional sheen
      - oxford:   crisp woven basket-weave dress shirt cotton
      - rib_knit: chunky vertical ribbed sweater/cuff knit
      - leather:  fine pebbled grain leather
      - canvas:   duck-canvas weave for All-Star sneakers
      - chino:    fine matte cotton twill
    """
    cache_key = (key, fabric_type, tuple(round(c, 3) for c in base_rgb), size, bool(kei_png))
    if cache_key in TEX_CACHE:
        return TEX_CACHE[cache_key]

    os.makedirs(tex_dir, exist_ok=True)
    diff_path = os.path.join(tex_dir, f"tex_{key}_diff.png")
    bump_path = os.path.join(tex_dir, f"tex_{key}_bump.png")

    rng = np.random.default_rng(abs(hash(cache_key)) % (2**31))
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    u = xx / float(size)
    v = yy / float(size)

    base = np.array(base_rgb, dtype=np.float32)[None, None, :]
    img = np.ones((size, size, 4), dtype=np.float32)
    img[:, :, :3] = base
    bump = np.full((size, size), 0.5, dtype=np.float32)

    if fabric_type == "fleece":
        # Real Heather Cotton Fleece: multi-scale knitted loop grain + soft marled fibers!
        fine = rng.normal(0.0, 0.032, (size, size)).astype(np.float32)
        # Soft horizontal knit courses & vertical wales
        wales = 0.018 * np.sin(xx * (2.0 * math.pi / 4.0))
        courses = 0.014 * np.sin(yy * (2.0 * math.pi / 5.5))
        # Subtle heather marl streaks (longer horizontally like spun cotton yarn)
        marl_low = rng.normal(0.0, 0.038, (size // 2, size // 8)).astype(np.float32)
        marl = np.repeat(np.repeat(marl_low, 2, axis=0), 8, axis=1)[:size, :size]
        grain = fine + wales + courses + marl
        # Subtle soft garment shading (slightly darker near bottom hem & side seams)
        seam_shade = 1.0 - 0.05 * np.exp(-((u - 0.0) / 0.04) ** 2) - 0.05 * np.exp(-((u - 0.5) / 0.04) ** 2)
        img[:, :, :3] = np.clip(base * seam_shade[:, :, None] + grain[:, :, None], 0.02, 0.98)
        bump = np.clip(0.5 + (fine * 4.5 + wales * 5.0 + courses * 4.0), 0.0, 1.0)

    elif fabric_type == "denim":
        # Real 45-degree Indigo Denim Twill + white weft flecks + subtle thigh fade + ochre seams!
        twill = np.sin((xx + yy) * (2.0 * math.pi / 4.2))
        warp = np.sin(xx * (2.0 * math.pi / 3.0))
        weft_fleck = (rng.random((size, size)) > 0.91).astype(np.float32) * 0.085
        slub = rng.normal(0.0, 0.022, (size, size)).astype(np.float32)
        # Subtle realistic denim wash fade along front/back center of leg
        wash = 0.055 * np.exp(-((v - 0.55) / 0.30) ** 2) * (0.5 + 0.5 * np.cos(u * 4.0 * math.pi))
        img[:, :, 0] = base[0, 0, 0] + twill * 0.018 + weft_fleck * 0.85 + slub + wash * 0.70
        img[:, :, 1] = base[0, 0, 1] + twill * 0.022 + weft_fleck * 0.92 + slub + wash * 0.85
        img[:, :, 2] = base[0, 0, 2] + twill * 0.032 + weft_fleck * 1.00 + slub + wash * 1.10
        # Double golden-ochre denim topstitching along outer & inner seams!
        st_col = np.array(stitch_rgb if stitch_rgb else (0.78, 0.56, 0.22), dtype=np.float32)
        dash = (np.sin(yy * (2.0 * math.pi / 12.0)) > 0.0)
        for seam_u in (0.015, 0.026, 0.495, 0.506):
            mask = (np.abs(u - seam_u) < 0.004) & dash
            img[mask, :3] = st_col
        bump = np.clip(0.5 + twill * 0.22 + warp * 0.08 + slub * 3.0, 0.0, 1.0)

    elif fabric_type == "wool":
        # Fine diagonal worsted suiting wool (for Male Dress Suit & Coats)
        diag = 0.015 * np.sin((xx * 1.2 + yy) * (2.0 * math.pi / 3.5))
        micro = rng.normal(0.0, 0.012, (size, size)).astype(np.float32)
        img[:, :, :3] = np.clip(base + (diag + micro)[:, :, None], 0.01, 0.98)
        bump = np.clip(0.5 + diag * 6.0 + micro * 5.0, 0.0, 1.0)

    elif fabric_type == "satin":
        # Lustrous Party Suit / Evening Dress Satin with soft directional sheen
        sheen = 0.045 * np.sin(u * 4.0 * math.pi + v * 1.5 * math.pi)
        fine = rng.normal(0.0, 0.006, (size, size)).astype(np.float32)
        img[:, :, :3] = np.clip(base + (sheen + fine)[:, :, None], 0.02, 0.99)
        bump = np.clip(0.5 + fine * 3.0, 0.0, 1.0)

    elif fabric_type == "oxford":
        # Crisp Oxford Basket-Weave Cotton Shirt
        bw = 0.016 * np.sin(xx * (2.0 * math.pi / 3.0)) * np.sin(yy * (2.0 * math.pi / 3.0))
        micro = rng.normal(0.0, 0.009, (size, size)).astype(np.float32)
        img[:, :, :3] = np.clip(base + (bw + micro)[:, :, None], 0.02, 0.99)
        bump = np.clip(0.5 + bw * 8.0 + micro * 4.0, 0.0, 1.0)

    elif fabric_type == "rib_knit":
        # Vertical Ribbed Knit (sweaters, hoodie cuffs & waistband!)
        rib = np.sin(xx * (2.0 * math.pi / 10.0))
        loop = 0.014 * np.sin(yy * (2.0 * math.pi / 5.0))
        micro = rng.normal(0.0, 0.015, (size, size)).astype(np.float32)
        img[:, :, :3] = np.clip(base + (rib * 0.032 + loop + micro)[:, :, None], 0.01, 0.98)
        bump = np.clip(0.5 + rib * 0.30 + loop * 4.0, 0.0, 1.0)

    elif fabric_type == "canvas":
        # Heavy Woven Duck Canvas (All-Star Sneakers!)
        wx = np.sin(xx * (2.0 * math.pi / 3.2))
        wy = np.sin(yy * (2.0 * math.pi / 3.2))
        weave = 0.022 * (wx + wy) * 0.5
        micro = rng.normal(0.0, 0.018, (size, size)).astype(np.float32)
        img[:, :, :3] = np.clip(base + (weave + micro)[:, :, None], 0.01, 0.98)
        bump = np.clip(0.5 + weave * 9.0 + micro * 4.0, 0.0, 1.0)

    elif fabric_type == "leather":
        # Fine Pebbled Leather (Dress Oxfords, Boots, Heels, Belts)
        peb = 0.018 * np.sin(xx * 0.7) * np.cos(yy * 0.7) + rng.normal(0.0, 0.014, (size, size)).astype(np.float32)
        img[:, :, :3] = np.clip(base + peb[:, :, None] * 0.65, 0.01, 0.98)
        bump = np.clip(0.5 + peb * 5.0, 0.0, 1.0)

    else:  # chino
        tw = 0.014 * np.sin((xx + yy * 0.7) * (2.0 * math.pi / 4.0))
        micro = rng.normal(0.0, 0.012, (size, size)).astype(np.float32)
        img[:, :, :3] = np.clip(base + (tw + micro)[:, :, None], 0.01, 0.98)
        bump = np.clip(0.5 + tw * 7.0 + micro * 4.0, 0.0, 1.0)

    # Embed KEI Logo PNG directly onto Hero's Heather Grey Hoodie (LARGE on Back + SMALL on Left Chest Heart!)
    if kei_png and os.path.exists(kei_png):
        logo = load_rgba_np_png(kei_png)
        # Auto-key white background ONLY if PNG has no transparency
        if float(logo[:, :, 3].min()) > 0.95:
            corners = np.concatenate([logo[:4, :4, :3].reshape(-1, 3), logo[-4:, -4:, :3].reshape(-1, 3)], axis=0)
            if float(corners.mean()) > 0.90:
                whiteness = np.minimum(np.minimum(logo[:, :, 0], logo[:, :, 1]), logo[:, :, 2])
                logo[:, :, 3] = np.clip((0.95 - whiteness) * 8.0, 0.0, 1.0)
        # Crop tight to non-transparent logo bounds so physical sizing is exact!
        ys_nz, xs_nz = np.where(logo[:, :, 3] > 0.08)
        if len(xs_nz) > 10:
            logo = logo[int(ys_nz.min()):int(ys_nz.max()) + 1, int(xs_nz.min()):int(xs_nz.max()) + 1, :]
        lh, lw, _ = logo.shape
        aspect = lw / float(max(lh, 1))

        def stamp_logo(center_u, center_v, phys_h_m):
            phys_w_m = phys_h_m * aspect
            px_w = max(16, int((phys_w_m / torso_circ) * size))
            px_h = max(16, int((phys_h_m / torso_h) * size))
            res = resize_rgba_nearest_bilinear(logo, px_h, px_w)
            cx = int(center_u * size)
            cy = int(center_v * size)
            x0 = max(0, cx - px_w // 2)
            y0 = max(0, cy - px_h // 2)
            x1 = min(size, x0 + px_w)
            y1 = min(size, y0 + px_h)
            sub = res[:(y1 - y0), :(x1 - x0), :]
            alpha = sub[:, :, 3:4]
            # Blend subtle 10% underlying cotton fleece grain into the printed ink so it looks real!
            bg_patch = img[y0:y1, x0:x1, :3]
            fleece_mod = np.clip(0.90 + 0.20 * (bg_patch.mean(axis=2, keepdims=True) / max(float(base.mean()), 0.1) - 0.5), 0.82, 1.08)
            ink_rgb = np.clip(sub[:, :, :3] * fleece_mod, 0.0, 1.0)
            img[y0:y1, x0:x1, :3] = ink_rgb * alpha + bg_patch * (1.0 - alpha)
            slog(f"  [KEI LOGO STAMP] uv=({center_u:.3f},{center_v:.3f}) phys={phys_w_m*100:.1f}x{phys_h_m*100:.1f}cm px={px_w}x{px_h}")

        # 1) LARGE KEI Logo centered on BACK of hoodie (u=0.75 = center back, v=0.60 = upper-mid back)
        stamp_logo(center_u=0.750, center_v=0.525, phys_h_m=0.215)
        # 2) SMALLER KEI Logo on LEFT CHEST right over the heart (u=0.318 = left chest, v=0.73 = heart height)
        stamp_logo(center_u=0.336, center_v=0.715, phys_h_m=0.066)

    bump_rgba = np.ones((size, size, 4), dtype=np.float32)
    bump_rgba[:, :, 0] = bump
    bump_rgba[:, :, 1] = bump
    bump_rgba[:, :, 2] = bump

    save_rgba_np_png(img, diff_path)
    save_rgba_np_png(bump_rgba, bump_path)
    TEX_CACHE[cache_key] = (diff_path, bump_path)
    return diff_path, bump_path

def make_fabric_material(name, tex_dir, fabric_type, base_rgb, roughness=0.82,
                         bump_strength=0.22, coat=0.0, metallic=0.0,
                         stitch_rgb=None, kei_png=None, size=512,
                         torso_circ=0.98, torso_h=0.52):
    diff_p, bump_p = make_fabric_maps(
        tex_dir, name, fabric_type, base_rgb, size=size,
        stitch_rgb=stitch_rgb, kei_png=kei_png, torso_circ=torso_circ, torso_h=torso_h
    )
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    tex_d = nt.nodes.new("ShaderNodeTexImage")
    img_d = bpy.data.images.load(diff_p, check_existing=False)
    img_d.pack()
    tex_d.image = img_d

    tex_b = nt.nodes.new("ShaderNodeTexImage")
    img_b = bpy.data.images.load(bump_p, check_existing=False)
    img_b.colorspace_settings.name = 'Non-Color'
    img_b.pack()
    tex_b.image = img_b

    bump_n = nt.nodes.new("ShaderNodeBump")
    bump_n.inputs["Strength"].default_value = bump_strength
    bump_n.inputs["Distance"].default_value = 0.004

    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.28 if fabric_type not in ("satin", "leather") else 0.55
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.22

    nt.links.new(tex_d.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_b.outputs["Color"], bump_n.inputs["Height"])
    nt.links.new(bump_n.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

def make_solid_mat(name, rgba, roughness=0.55, metallic=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    return mat

# ==============================================================================
# 2. SEAMLESS UV-MAPPED GARMENT GEOMETRY BUILDERS (REAL CLOTHING SILHOUETTES!)
# ==============================================================================
def create_outline_shell(base_obj, outline_mat, thickness=0.0055):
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

def make_uv_torso_garment(name, profile_rings, segs_u=36, mat=None, cap_bot=False, cap_top=False,
                          front_opening_width=0.0):
    """
    Revolved garment with SEAM AT CHARACTER RIGHT SIDE (a=-pi/2) so:
      u=0.25 = FRONT CENTER (-Y), u=0.318 = LEFT CHEST HEART (+X, -Y),
      u=0.75 = BACK CENTER (+Y), BOTH reading left-to-right with ZERO UV distortion!
    profile_rings = [(rx, ry, z, y_shift), ...]
    """
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    n_rings = len(profile_rings)
    grid = []
    for r_i, ring_spec in enumerate(profile_rings):
        rx, ry, z = ring_spec[0], ring_spec[1], ring_spec[2]
        y_off = ring_spec[3] if len(ring_spec) > 3 else 0.0
        row = []
        for i in range(segs_u + 1):
            u = i / float(segs_u)
            a = -0.5 * math.pi + 2.0 * math.pi * u
            x = rx * math.sin(a)
            y = -ry * math.cos(a) + y_off
            # Optional open-front blazer/jacket V-cut at front center (u ~ 0.25)
            row.append((bm.verts.new((x, y, z)), u, r_i / float(max(n_rings - 1, 1))))
        grid.append(row)

    for r_i in range(n_rings - 1):
        ra, rb = grid[r_i], grid[r_i + 1]
        for i in range(segs_u):
            u_mid = 0.5 * (ra[i][1] + ra[i + 1][1])
            if front_opening_width > 0.0 and abs(u_mid - 0.25) < front_opening_width:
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

    if cap_bot and front_opening_width == 0.0:
        z0 = profile_rings[0][2]
        y0 = profile_rings[0][3] if len(profile_rings[0]) > 3 else 0.0
        bot_v = bm.verts.new((0.0, y0, z0))
        r0 = grid[0]
        for i in range(segs_u):
            f = bm.faces.new((bot_v, r0[i + 1][0], r0[i][0]))
            for lp in f.loops:
                lp[uv_layer].uv = (0.05, 0.02)

    if cap_top and front_opening_width == 0.0:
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

def make_uv_tube_garment(name, p_start, p_end, r_start, r_end, rings_len=20, segs_u=22,
                         mat=None, uv_scale_v=1.5, cap_start=True, cap_end=False):
    """UV-mapped sleeve or pant-leg tube with seamless outer/inner seam UV layout."""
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
    uv_layer = bm.loops.layers.uv.new("UVMap")

    grid = []
    for k in range(rings_len + 1):
        t = k / float(rings_len)
        rr = r_start * (1.0 - t) + r_end * t
        zz = length * t
        row = []
        for i in range(segs_u + 1):
            u = i / float(segs_u)
            a = 2.0 * math.pi * u
            row.append((bm.verts.new(to_w(rr * math.cos(a), rr * math.sin(a), zz)), u, t * uv_scale_v))
        grid.append(row)

    for k in range(rings_len):
        ra, rb = grid[k], grid[k + 1]
        for i in range(segs_u):
            f = bm.faces.new((ra[i][0], ra[i + 1][0], rb[i + 1][0], rb[i][0]))
            f.loops[0][uv_layer].uv = (ra[i][1], ra[i][2])
            f.loops[1][uv_layer].uv = (ra[i + 1][1], ra[i + 1][2])
            f.loops[2][uv_layer].uv = (rb[i + 1][1], rb[i + 1][2])
            f.loops[3][uv_layer].uv = (rb[i][1], rb[i][2])

    if cap_start:
        c0 = bm.verts.new(to_w(0, 0, -r_start * 0.45))
        r0 = grid[0]
        for i in range(segs_u):
            f = bm.faces.new((c0, r0[i + 1][0], r0[i][0]))
            for lp in f.loops:
                lp[uv_layer].uv = (0.5, 0.0)
    if cap_end:
        c1 = bm.verts.new(to_w(0, 0, length + r_end * 0.25))
        rl = grid[-1]
        for i in range(segs_u):
            f = bm.faces.new((c1, rl[i][0], rl[i + 1][0]))
            for lp in f.loops:
                lp[uv_layer].uv = (0.5, 1.0)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    if mat:
        me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

def make_box_uv(name, center, half_size, mat, rot_euler=(0, 0, 0), bevel_w=0.004):
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * half_size[0], v.co.y * half_size[1], v.co.z * half_size[2]))
    if bevel_w > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel_w, segments=2, affect='EDGES')
    rot_m = Euler(rot_euler, 'XYZ').to_matrix().to_4x4()
    trans_m = Matrix.Translation(center)
    bmesh.ops.transform(bm, matrix=trans_m @ rot_m, verts=bm.verts)
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for lp in f.loops:
            lp[uv_layer].uv = (0.5 + lp.vert.co.x * 2.0, 0.5 + lp.vert.co.z * 2.0)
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
# 3. REALISTIC SCULPTED SHOE LIBRARY (ALL-STAR HIGH-TOPS, OXFORDS, HEELS, BOOTS)
# ==============================================================================
def build_shoe_pair(prefix, style, metrics, tex_dir, primary_rgb, accent_rgb, outline_mat):
    """
    Styles:
      - 'allstar_hightop': Black & White Converse All-Star High-Top (canvas shaft, white rubber
                           toe cap, white foxing midsole + black pinstripe, white laces, eyelets, ankle patch!)
      - 'dress_oxford':    Sleek polished leather dress Oxford shoe with stacked heel & sole
      - 'party_heel':      Sculpted pointed-toe dress pump / stiletto heel for female party suit & dresses
      - 'sneaker':         Modern court / athletic sneaker with chunky white midsole & laces
      - 'boot':            Tailored ankle / Chelsea leather boot with stacked heel
      - 'loafer':          Smart leather/suede slip-on loafer with gold bar accent
    """
    objs = []
    out_t = 0.0038
    leg_r = metrics["leg_r"]

    mat_sole_dark = make_solid_mat(f"{prefix}_SoleDark", (0.05, 0.05, 0.06, 1.0), roughness=0.78)
    mat_white_rub = make_solid_mat(f"{prefix}_WhiteRubber", (0.95, 0.95, 0.96, 1.0), roughness=0.45)
    mat_stripe_blk = make_solid_mat(f"{prefix}_FoxStripe", (0.03, 0.03, 0.04, 1.0), roughness=0.55)
    mat_metal = make_solid_mat(f"{prefix}_Eyelet", (0.78, 0.80, 0.84, 1.0), roughness=0.25, metallic=0.88)
    mat_gold = make_solid_mat(f"{prefix}_Gold", (0.86, 0.68, 0.24, 1.0), roughness=0.25, metallic=0.88)

    if style == "allstar_hightop":
        mat_upper = make_fabric_material(f"{prefix}_Canvas", tex_dir, "canvas", primary_rgb, roughness=0.86, bump_strength=0.30)
        mat_lace = make_fabric_material(f"{prefix}_Lace", tex_dir, "oxford", accent_rgb, roughness=0.88, bump_strength=0.15, size=256)
    elif style in ("dress_oxford", "party_heel", "boot", "loafer"):
        mat_upper = make_fabric_material(f"{prefix}_Leather", tex_dir, "leather", primary_rgb,
                                         roughness=0.28 if style in ("dress_oxford", "party_heel") else 0.48,
                                         bump_strength=0.14, coat=0.45 if style in ("dress_oxford", "party_heel") else 0.15)
        mat_lace = mat_sole_dark
    else:  # sneaker
        mat_upper = make_fabric_material(f"{prefix}_SnkUpper", tex_dir, "leather", primary_rgb, roughness=0.52, bump_strength=0.18)
        mat_lace = make_solid_mat(f"{prefix}_SnkAccent", (*accent_rgb, 1.0), roughness=0.55)

    for side, an_k, sign in (("L", "an_l", 1.0), ("R", "an_r", -1.0)):
        an = metrics[an_k]
        cx, cy = an.x, an.y
        fw = leg_r * 1.24     # ~0.075m half-width
        fl = leg_r * 2.28     # ~0.138m half-length (~27cm sneaker length on 1.74m body!)
        foot_cy = cy - fl * 0.34

        def build_shoe_shell(sname, z_bot, z_top, w_scale, l_scale, y_shift, mat_use, round_top=True, flat_bot=True):
            me = bpy.data.meshes.new(f"{sname}_Mesh")
            bm = bmesh.new()
            uv_layer = bm.loops.layers.uv.new("UVMap")
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=1.0)
            fh = z_top - z_bot
            for v in bm.verts:
                x = v.co.x * (fw * w_scale) + cx
                # Gently taper toe box toward front (-Y)
                toe_taper = 0.88 if v.co.y < -0.3 else 1.0
                x = cx + (x - cx) * toe_taper
                y = v.co.y * (fl * l_scale) + foot_cy + y_shift
                zn = v.co.z
                if flat_bot and zn < 0:
                    z = z_bot + (1.0 + zn) * (fh * 0.20)
                elif not round_top and zn > 0.35:
                    z = z_top
                else:
                    z = z_bot + (0.5 * (zn + 1.0)) * fh
                v.co = Vector((x, y, max(z_bot, z)))
            for f in bm.faces:
                for lp in f.loops:
                    lp[uv_layer].uv = (0.5 + (lp.vert.co.x - cx) * 4.5, 0.5 + (lp.vert.co.y - foot_cy) * 3.5)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(me)
            bm.free()
            set_smooth_shading(me)
            me.materials.append(mat_use)
            obj = bpy.data.objects.new(sname, me)
            bpy.context.collection.objects.link(obj)
            return obj

        if style == "allstar_hightop":
            # 1) Dark rubber outsole (Z=0.000..0.012)
            outsole = build_shoe_shell(f"Cloth_Foot_{side}_Outsole", 0.000, 0.012, 1.03, 1.02, 0.0, mat_sole_dark, round_top=False)
            # 2) Signature thick WHITE vulcanized foxing midsole (Z=0.009..0.042)
            midsole = build_shoe_shell(f"Cloth_Foot_{side}_Foxing", 0.009, 0.042, 1.02, 1.01, 0.0, mat_white_rub, round_top=False)
            # 3) Signature crisp BLACK pinstripe line wrapping the white foxing!
            pinstripe = build_shoe_shell(f"Cloth_Foot_{side}_Stripe", 0.032, 0.037, 1.035, 1.022, 0.0, mat_stripe_blk, round_top=False)
            # 4) Black woven canvas vamp/upper body
            vamp = build_shoe_shell(f"Cloth_Foot_{side}_Vamp", 0.034, 0.118, 0.96, 0.94, 0.008, mat_upper, round_top=True)
            # 5) Iconic rounded WHITE rubber toe cap at front of shoe!
            toecap = build_shoe_shell(f"Cloth_Foot_{side}_ToeCap", 0.032, 0.092, 0.84, 0.40, -fl * 0.62, mat_white_rub, round_top=True)
            # 6) High-top black woven canvas ankle shaft rising cleanly to Z=0.195m!
            shaft = make_uv_tube_garment(
                f"Cloth_Foot_{side}_HiTopShaft",
                Vector((cx, cy + 0.004, 0.075)),
                Vector((cx, cy + 0.002, 0.192)),
                leg_r * 1.08, leg_r * 1.02,
                rings_len=10, segs_u=22, mat=mat_upper, uv_scale_v=1.2, cap_start=False, cap_end=False
            )
            # 7) White canvas tongue tucked along front of high-top shaft
            tongue = make_box_uv(
                f"Cloth_Foot_{side}_Tongue",
                Vector((cx, cy - leg_r * 1.02, 0.145)),
                (0.024, 0.010, 0.058), mat_lace, rot_euler=(math.radians(-12), 0, 0), bevel_w=0.004
            )
            # 8) 6 Criss-Cross WHITE Laces + Metallic Eyelets down vamp & high-top collar!
            lace_objs = []
            lace_coords = [
                (foot_cy - fl * 0.28, 0.104, 0.030),
                (foot_cy - fl * 0.12, 0.114, 0.032),
                (cy - leg_r * 1.02,   0.130, 0.030),
                (cy - leg_r * 1.04,   0.148, 0.029),
                (cy - leg_r * 1.04,   0.166, 0.028),
                (cy - leg_r * 1.03,   0.182, 0.027),
            ]
            for li, (ly, lz, lw) in enumerate(lace_coords):
                lace_objs.append(make_box_uv(
                    f"Cloth_Foot_{side}_Lace_{li}",
                    Vector((cx, ly, lz)), (lw, 0.0055, 0.0045), mat_lace, bevel_w=0.002
                ))
                for esign in (-1.0, 1.0):
                    lace_objs.append(make_box_uv(
                        f"Cloth_Foot_{side}_Eye_{li}_{int(esign+2)}",
                        Vector((cx + esign * (lw + 0.003), ly + 0.002, lz)),
                        (0.004, 0.004, 0.004), mat_metal, bevel_w=0.0015
                    ))
            # 9) Iconic Circular White All-Star Ankle Patch on inner (medial) ankle!
            patch = make_box_uv(
                f"Cloth_Foot_{side}_StarPatch",
                Vector((cx - sign * (leg_r * 1.05), cy + 0.005, 0.152)),
                (0.004, 0.020, 0.020), mat_white_rub, bevel_w=0.003
            )
            patch_star = make_box_uv(
                f"Cloth_Foot_{side}_StarDot",
                Vector((cx - sign * (leg_r * 1.08), cy + 0.005, 0.152)),
                (0.002, 0.008, 0.008), mat_stripe_blk, rot_euler=(math.radians(45), 0, 0), bevel_w=0.001
            )
            parts = [outsole, midsole, pinstripe, vamp, toecap, shaft, tongue, patch, patch_star] + lace_objs
            objs.extend(parts)
            objs.append(create_outline_shell(midsole, outline_mat, out_t))
            objs.append(create_outline_shell(vamp, outline_mat, out_t))
            objs.append(create_outline_shell(shaft, outline_mat, out_t))

        elif style == "party_heel":
            # Elegant Female Pointed-Toe Dress Pump with Sculpted Stiletto Heel
            sole = build_shoe_shell(f"Cloth_Foot_{side}_PumpSole", 0.000, 0.014, 0.84, 0.86, -0.012, mat_sole_dark, round_top=False)
            vamp = build_shoe_shell(f"Cloth_Foot_{side}_PumpUpper", 0.012, 0.072, 0.84, 0.84, -0.010, mat_upper, round_top=True)
            heel = make_box_uv(f"Cloth_Foot_{side}_Stiletto",
                               Vector((cx, cy + 0.032, 0.034)), (0.011, 0.012, 0.034), mat_gold, bevel_w=0.003)
            strap = make_uv_tube_garment(
                f"Cloth_Foot_{side}_AnkleStrap",
                Vector((cx, cy, 0.095)), Vector((cx, cy, 0.114)),
                leg_r * 0.90, leg_r * 0.90, rings_len=4, segs_u=18, mat=mat_gold
            )
            objs.extend([sole, vamp, heel, strap, create_outline_shell(vamp, outline_mat, out_t * 0.85)])

        elif style == "dress_oxford":
            sole = build_shoe_shell(f"Cloth_Foot_{side}_OxSole", 0.000, 0.022, 0.96, 1.00, 0.0, mat_sole_dark, round_top=False)
            heel = make_box_uv(f"Cloth_Foot_{side}_OxHeel",
                               Vector((cx, cy + 0.034, 0.016)), (fw * 0.84, 0.038, 0.016), mat_sole_dark, bevel_w=0.003)
            vamp = build_shoe_shell(f"Cloth_Foot_{side}_OxUpper", 0.018, 0.105, 0.94, 0.97, 0.0, mat_upper, round_top=True)
            objs.extend([sole, heel, vamp, create_outline_shell(vamp, outline_mat, out_t)])

        elif style == "boot":
            sole = build_shoe_shell(f"Cloth_Foot_{side}_BootSole", 0.000, 0.028, 1.00, 1.00, 0.0, mat_sole_dark, round_top=False)
            vamp = build_shoe_shell(f"Cloth_Foot_{side}_BootUpper", 0.022, 0.110, 0.97, 0.96, 0.005, mat_upper, round_top=True)
            shaft = make_uv_tube_garment(
                f"Cloth_Foot_{side}_BootShaft",
                Vector((cx, cy, 0.078)), Vector((cx, cy, 0.215)),
                leg_r * 1.12, leg_r * 1.08, rings_len=8, segs_u=20, mat=mat_upper
            )
            objs.extend([sole, vamp, shaft,
                         create_outline_shell(vamp, outline_mat, out_t),
                         create_outline_shell(shaft, outline_mat, out_t)])

        elif style == "loafer":
            sole = build_shoe_shell(f"Cloth_Foot_{side}_LoafSole", 0.000, 0.020, 0.95, 0.97, 0.0, mat_sole_dark, round_top=False)
            vamp = build_shoe_shell(f"Cloth_Foot_{side}_LoafUpper", 0.016, 0.092, 0.93, 0.94, 0.0, mat_upper, round_top=True)
            bar = make_box_uv(f"Cloth_Foot_{side}_GoldBar",
                              Vector((cx, foot_cy - 0.010, 0.092)), (0.030, 0.008, 0.006), mat_gold, bevel_w=0.002)
            objs.extend([sole, vamp, bar, create_outline_shell(vamp, outline_mat, out_t)])

        else:  # modern sneaker
            midsole = build_shoe_shell(f"Cloth_Foot_{side}_SnkMid", 0.000, 0.034, 1.02, 1.01, 0.0, mat_white_rub, round_top=False)
            vamp = build_shoe_shell(f"Cloth_Foot_{side}_SnkUpper", 0.028, 0.114, 0.97, 0.95, 0.005, mat_upper, round_top=True)
            for li, (ly, lz) in enumerate([(foot_cy - fl * 0.22, 0.106), (foot_cy - fl * 0.04, 0.116)]):
                objs.append(make_box_uv(f"Cloth_Foot_{side}_SLace_{li}", Vector((cx, ly, lz)), (0.028, 0.006, 0.005), mat_lace, bevel_w=0.002))
            objs.extend([midsole, vamp,
                         create_outline_shell(midsole, outline_mat, out_t),
                         create_outline_shell(vamp, outline_mat, out_t)])

    return objs

# ==============================================================================
# 4. COMPLETE REAL-FABRIC GARMENT GENERATOR (TOPS, SUITS, DRESSES, JEANS, PANTS)
# ==============================================================================
def build_outfit_on_rig(arm_obj, metrics, spec, tex_dir, outline_mat, kei_png=None):
    """
    Generates a full real-fabric outfit (Top/Jacket/Dress + Bottom/Jeans/Skirt + Shoes)
    directly around the locked V3 armature coordinates and skins every piece cleanly!
    """
    prefix = spec["id"]
    z_pelvis = metrics["z_pelvis"]
    z_chest = metrics["z_chest"]
    z_neck = metrics["z_neck"]
    rx = metrics["torso_rx"]
    ry = metrics["torso_ry"]
    arm_r = metrics["arm_r"]
    leg_r = metrics["leg_r"]
    out_t = metrics["outline_body"] * 0.92
    torso_circ = math.pi * (rx * 1.19 + ry * 1.19)
    torso_h = (z_chest + 0.025) - (z_pelvis - 0.055)

    created = []
    top_style = spec["top_style"]
    bot_style = spec["bot_style"]

    # --- Materials ---
    mat_top = make_fabric_material(
        f"{prefix}_Top", tex_dir, spec["top_fabric"], spec["top_rgb"],
        roughness=spec.get("top_rough", 0.84),
        bump_strength=spec.get("top_bump", 0.24),
        coat=spec.get("top_coat", 0.0),
        kei_png=(kei_png if spec.get("embed_kei") else None),
        size=(1024 if spec.get("embed_kei") else 512),
        torso_circ=torso_circ, torso_h=torso_h
    )
    mat_rib = make_fabric_material(
        f"{prefix}_Rib", tex_dir, "rib_knit",
        spec.get("rib_rgb", tuple(c * 0.92 for c in spec["top_rgb"])),
        roughness=0.88, bump_strength=0.28, size=256
    )
    mat_bot = make_fabric_material(
        f"{prefix}_Bot", tex_dir, spec["bot_fabric"], spec["bot_rgb"],
        roughness=spec.get("bot_rough", 0.86),
        bump_strength=spec.get("bot_bump", 0.28),
        coat=spec.get("bot_coat", 0.0),
        stitch_rgb=spec.get("stitch_rgb", (0.78, 0.56, 0.22)),
        size=512
    )
    mat_inner = make_fabric_material(
        f"{prefix}_Inner", tex_dir, spec.get("inner_fabric", "oxford"),
        spec.get("inner_rgb", (0.95, 0.95, 0.97)),
        roughness=0.72, bump_strength=0.14, size=256
    )
    mat_accent = make_solid_mat(
        f"{prefix}_Accent", (*spec.get("accent_rgb", (0.65, 0.12, 0.18)), 1.0),
        roughness=0.35, coat=0.3
    )
    mat_gold = make_solid_mat(f"{prefix}_Gold", (0.88, 0.70, 0.24, 1.0), roughness=0.24, metallic=0.88)
    mat_belt = make_fabric_material(f"{prefix}_Belt", tex_dir, "leather", (0.09, 0.07, 0.06), roughness=0.38, bump_strength=0.15, size=256)

    # ------------------------------------------------------------------
    # A) BOTTOM GARMENT (JEANS, TROUSERS, JOGGERS, A-LINE SKIRT)
    # ------------------------------------------------------------------
    z_waist = z_pelvis + 0.085
    z_hip_bot = z_pelvis - 0.075

    if bot_style in ("jeans", "trousers", "chinos", "joggers", "flared_suit_pants"):
        # Sculpted pelvic seat + waistband
        pel_prof = []
        for i in range(10):
            t = i / 9.0
            z = z_hip_bot + (z_waist - z_hip_bot) * t
            s = 1.06 + 0.04 * math.sin(t * math.pi)
            pel_prof.append((rx * s, ry * s, z, 0.0))
        pelvis_mesh = make_uv_torso_garment(f"Cloth_Pelvis_{prefix}", pel_prof, segs_u=32, mat=mat_bot, cap_bot=True, cap_top=True)
        created.extend([pelvis_mesh, create_outline_shell(pelvis_mesh, outline_mat, out_t)])

        # Belt + Gold Buckle (for jeans, suits, chinos!)
        if bot_style in ("jeans", "trousers", "chinos"):
            belt_prof = [(rx * 1.11, ry * 1.11, z_waist - 0.025, 0.0), (rx * 1.11, ry * 1.11, z_waist + 0.015, 0.0)]
            belt_m = make_uv_torso_garment(f"Cloth_Pelvis_Belt_{prefix}", belt_prof, segs_u=32, mat=mat_belt)
            buckle = make_box_uv(f"Cloth_Pelvis_Buckle_{prefix}",
                                 Vector((0.0, -(ry * 1.13), z_waist - 0.005)), (0.024, 0.008, 0.018), mat_gold, bevel_w=0.002)
            created.extend([belt_m, buckle])

        # Jeans front pockets + back pockets + metallic button detail!
        if bot_style == "jeans":
            btn = make_box_uv(f"Cloth_Pelvis_JeanBtn_{prefix}",
                              Vector((0.0, -(ry * 1.135), z_waist - 0.005)), (0.010, 0.005, 0.010), mat_gold, bevel_w=0.002)
            created.append(btn)
            for psign in (-1.0, 1.0):
                bp = make_box_uv(
                    f"Cloth_Pelvis_BackPkt_{int(psign+2)}",
                    Vector((psign * rx * 0.45, ry * 1.06, z_pelvis + 0.005)),
                    (0.046, 0.008, 0.048), mat_bot, rot_euler=(0, 0, math.radians(-psign * 12)), bevel_w=0.003
                )
                created.append(bp)

        # Left & Right Pant Legs with tailored fit & hem cuff!
        for side, hp_k, an_k in (("L", "hp_l", "an_l"), ("R", "hp_r", "an_r")):
            hp, an = metrics[hp_k].copy(), metrics[an_k].copy()
            r_top = leg_r * (1.18 if bot_style in ("jeans", "joggers") else 1.16)
            if bot_style == "flared_suit_pants":
                r_bot = leg_r * 1.24
                z_hem = an.z - 0.03
            elif bot_style == "joggers":
                r_bot = leg_r * 0.94
                z_hem = an.z + 0.02
            else:  # jeans / trousers / chinos -> hem rests cleanly over shoe collar!
                r_bot = leg_r * (1.08 if bot_style == "jeans" else 1.04)
                z_hem = an.z + 0.005
            p0 = Vector((hp.x, hp.y, hp.z + 0.055))
            p1 = Vector((an.x, an.y, z_hem))
            leg_m = make_uv_tube_garment(
                f"Cloth_Leg_{side}_{prefix}", p0, p1, r_top, r_bot,
                rings_len=24, segs_u=24, mat=mat_bot, uv_scale_v=1.8, cap_start=True, cap_end=False
            )
            created.extend([leg_m, create_outline_shell(leg_m, outline_mat, out_t)])
            if bot_style == "joggers":
                cuff = make_uv_tube_garment(
                    f"Cloth_Leg_{side}_Cuff_{prefix}",
                    Vector((an.x, an.y, z_hem - 0.025)), Vector((an.x, an.y, z_hem + 0.015)),
                    leg_r * 0.92, leg_r * 0.95, rings_len=4, segs_u=20, mat=mat_rib
                )
                created.append(cuff)

    elif bot_style in ("pleated_skirt", "midi_skirt", "party_gown_skirt"):
        z_hem = 0.34 if bot_style == "pleated_skirt" else (0.28 if bot_style == "midi_skirt" else 0.16)
        flare_x = rx * (1.58 if bot_style != "party_gown_skirt" else 1.85)
        flare_y = ry * (1.55 if bot_style != "party_gown_skirt" else 1.82)
        sk_prof = []
        n_sk = 18
        for i in range(n_sk):
            t = i / float(n_sk - 1)
            z = z_hem + (z_waist + 0.02 - z_hem) * t
            # Graceful A-line bell flare from waist down to hem
            k = (1.0 - t) ** 1.25
            sx = rx * 1.04 * (1.0 - k) + flare_x * k
            sy = ry * 1.04 * (1.0 - k) + flare_y * k
            sk_prof.append((sx, sy, z, 0.0))
        skirt = make_uv_torso_garment(f"Cloth_Skirt_{prefix}", sk_prof, segs_u=40, mat=mat_bot, cap_bot=False, cap_top=True)
        # Sculpted waist sash / gold buckle belt
        sash_prof = [(rx * 1.09, ry * 1.09, z_waist - 0.015, 0.0), (rx * 1.09, ry * 1.09, z_waist + 0.028, 0.0)]
        sash = make_uv_torso_garment(f"Cloth_Torso_Sash_{prefix}", sash_prof, segs_u=32, mat=mat_accent)
        buckle = make_box_uv(f"Cloth_Torso_Buckle_{prefix}",
                             Vector((0.0, -(ry * 1.12), z_waist + 0.006)), (0.022, 0.008, 0.018), mat_gold, bevel_w=0.002)
        created.extend([skirt, create_outline_shell(skirt, outline_mat, out_t), sash, buckle])

    # ------------------------------------------------------------------
    # B) TOP GARMENT (HOODIE, SUIT BLAZER, PARTY BLAZER, BOMBER, DENIM JACKET, OXFORD, KNIT, DRESS BODICE)
    # ------------------------------------------------------------------
    z_top_bot = z_pelvis - (0.055 if top_style in ("hoodie", "suit_blazer", "trench_coat") else 0.015)
    if top_style == "cropped_hoodie":
        z_top_bot = z_pelvis + 0.075
    elif top_style == "trench_coat":
        z_top_bot = 0.36  # Long flowing coat down to knees!
    z_top_hi = z_chest + 0.025

    if top_style in ("suit_blazer", "party_suit_blazer", "denim_jacket", "bomber_jacket", "trench_coat"):
        # Inner shirt/blouse/camisole layer underneath open jacket!
        in_prof = []
        for i in range(14):
            t = i / 13.0
            z = (z_pelvis + 0.02) + (z_top_hi - (z_pelvis + 0.02)) * t
            w_mod = 1.04 + 0.04 * math.sin(t * math.pi)
            in_prof.append((rx * w_mod, ry * w_mod, z, 0.0))
        inner_shirt = make_uv_torso_garment(f"Cloth_Torso_Inner_{prefix}", in_prof, segs_u=32, mat=mat_inner, cap_bot=True, cap_top=True)
        created.append(inner_shirt)

        # Formal Shirt Collar + Silk Necktie for Male Dress Suit!
        if top_style == "suit_blazer":
            col_prof = [(rx * 0.42, ry * 0.46, z_chest - 0.01, 0.0), (rx * 0.46, ry * 0.50, z_neck + 0.025, 0.0)]
            collar = make_uv_torso_garment(f"Cloth_Chest_Collar_{prefix}", col_prof, segs_u=24, mat=mat_inner)
            tie_knot = make_box_uv(f"Cloth_Chest_TieKnot_{prefix}",
                                   Vector((0.0, -(ry * 0.56), z_chest + 0.002)), (0.016, 0.012, 0.016), mat_accent, bevel_w=0.003)
            tie_blade = make_box_uv(f"Cloth_Torso_TieBlade_{prefix}",
                                    Vector((0.0, -(ry * 1.12), z_pelvis + 0.25)), (0.022, 0.008, 0.145), mat_accent, bevel_w=0.003)
            created.extend([collar, tie_knot, tie_blade])

        # Outer Jacket / Tailored Blazer / Coat Shell (with structured V-lapel front opening!)
        jk_prof = []
        n_jk = 20
        for i in range(n_jk):
            t = i / float(n_jk - 1)
            z = z_top_bot + (z_top_hi - z_top_bot) * t
            # Tailored waist cinch for Female Party Suit Blazer!
            if top_style == "party_suit_blazer":
                cinch = 1.0 - 0.09 * math.exp(-((t - 0.38) / 0.22) ** 2)
                flare = 1.18 * (1.0 - t) + 1.15 * t
                sx, sy = rx * flare * cinch, ry * flare * cinch
            elif top_style == "trench_coat":
                flare = 1.48 * ((1.0 - t) ** 1.3) + 1.16 * (1.0 - ((1.0 - t) ** 1.3))
                sx, sy = rx * flare, ry * flare
            else:
                bulge = 1.16 + 0.05 * math.sin(t * math.pi)
                sx, sy = rx * bulge, ry * bulge
            jk_prof.append((sx, sy, z, 0.0))
        jacket = make_uv_torso_garment(
            f"Cloth_Torso_Jacket_{prefix}", jk_prof, segs_u=36, mat=mat_top,
            front_opening_width=0.055 if top_style != "bomber_jacket" else 0.025
        )
        created.extend([jacket, create_outline_shell(jacket, outline_mat, out_t)])

        # Sculpted Left & Right Suit Lapels (Satin lapels for Female Party Suit, Wool lapels for Male Dress Suit!)
        if top_style in ("suit_blazer", "party_suit_blazer", "denim_jacket", "trench_coat"):
            lap_mat = make_fabric_material(f"{prefix}_Lapel", tex_dir, "satin",
                                           spec.get("lapel_rgb", spec["top_rgb"]),
                                           roughness=0.28, bump_strength=0.06, coat=0.45, size=256) if top_style == "party_suit_blazer" else mat_top
            for lsign in (-1.0, 1.0):
                lap = make_box_uv(
                    f"Cloth_Chest_Lapel_{int(lsign+2)}_{prefix}",
                    Vector((lsign * 0.062, -(ry * 1.18), z_chest - 0.11)),
                    (0.026, 0.010, 0.125), lap_mat,
                    rot_euler=(math.radians(-6), math.radians(lsign * 15), math.radians(-lsign * 18)),
                    bevel_w=0.003
                )
                created.append(lap)
            # Jacket buttons (gold for party suit, dark horn for male suit)
            btn_mat = mat_gold if top_style in ("party_suit_blazer", "trench_coat") else mat_belt
            for bz in (z_pelvis + 0.15, z_pelvis + 0.07):
                created.append(make_box_uv(f"Cloth_Torso_Btn_{int(bz*100)}",
                                           Vector((0.028, -(ry * 1.20), bz)), (0.009, 0.006, 0.009), btn_mat, bevel_w=0.002))

    else:
        # Continuous Pullover Top / Hoodie / Oxford Shirt / Knit Sweater / Evening Bodice!
        top_prof = []
        n_tp = 22
        for i in range(n_tp):
            t = i / float(n_tp - 1)
            z = z_top_bot + (z_top_hi - z_top_bot) * t
            if top_style in ("hoodie", "cropped_hoodie"):
                # Real relaxed cotton fleece hoodie drape (slight gentle puff above ribbed waist hem!)
                drape = 1.15 + 0.06 * math.sin(t * math.pi)
                if t < 0.12:
                    drape = 1.09 + 0.06 * (t / 0.12)
                elif t > 0.90:
                    drape = 1.15 * (1.0 - 0.18 * ((t - 0.90) / 0.10))
                sx, sy = rx * drape, ry * drape
            elif top_style == "evening_bodice":
                cinch = 1.03 + 0.05 * math.sin(t * math.pi)
                sx, sy = rx * cinch, ry * cinch
            else:
                sx, sy = rx * (1.10 + 0.05 * math.sin(t * math.pi)), ry * (1.10 + 0.05 * math.sin(t * math.pi))
            top_prof.append((sx, sy, z, 0.0))

        torso_garment = make_uv_torso_garment(
            f"Cloth_Torso_{prefix}", top_prof, segs_u=36, mat=mat_top, cap_bot=True, cap_top=True
        )
        created.extend([torso_garment, create_outline_shell(torso_garment, outline_mat, out_t)])

        if top_style in ("hoodie", "cropped_hoodie"):
            # Rib-knit bottom hem band
            hem_prof = [(rx * 1.10, ry * 1.10, z_top_bot - 0.015, 0.0), (rx * 1.12, ry * 1.12, z_top_bot + 0.042, 0.0)]
            hem = make_uv_torso_garment(f"Cloth_Torso_RibHem_{prefix}", hem_prof, segs_u=36, mat=mat_rib)
            # Sculpted fleece Hood draped naturally behind the neck!
            hood_prof = []
            for hi in range(10):
                ht = hi / 9.0
                hz = (z_chest - 0.06) + 0.15 * ht
                hrx = rx * (0.76 - 0.10 * ht)
                hry = ry * (0.64 + 0.14 * math.sin(ht * math.pi))
                hood_prof.append((hrx, hry, hz, ry * (0.58 + 0.25 * math.sin(ht * math.pi))))
            hood = make_uv_torso_garment(f"Cloth_Chest_Hood_{prefix}", hood_prof, segs_u=28, mat=mat_rib, cap_bot=True, cap_top=True)
            # Sculpted front Kangaroo Pocket!
            pkt = make_box_uv(
                f"Cloth_Torso_KangarooPkt_{prefix}",
                Vector((0.0, -(ry * 1.16), z_top_bot + 0.105)),
                (rx * 0.62, 0.024, 0.065), mat_rib, rot_euler=(math.radians(5), 0, 0), bevel_w=0.012
            )
            # Woven hoodie drawstrings with metallic aglet tips!
            str_mat = make_solid_mat(f"{prefix}_Drawstring", (0.90, 0.90, 0.92, 1.0), roughness=0.75)
            for dsign in (-1.0, 1.0):
                ds = make_uv_tube_garment(
                    f"Cloth_Chest_Drawstring_{int(dsign+2)}_{prefix}",
                    Vector((dsign * 0.036, -(ry * 0.85), z_chest + 0.015)),
                    Vector((dsign * 0.042, -(ry * 1.22), z_chest - 0.145)),
                    0.0055, 0.0055, rings_len=6, segs_u=10, mat=str_mat, cap_start=True, cap_end=True
                )
                created.append(ds)
            created.extend([hem, hood, create_outline_shell(hood, outline_mat, out_t * 0.85), pkt, create_outline_shell(pkt, outline_mat, out_t * 0.7)])

        elif top_style in ("oxford_shirt", "polo_shirt", "knit_turtleneck"):
            col_h = 0.065 if top_style == "knit_turtleneck" else 0.035
            col_prof = [(rx * 0.44, ry * 0.48, z_chest - 0.01, 0.0), (rx * 0.46, ry * 0.50, z_chest + col_h, 0.0)]
            col = make_uv_torso_garment(f"Cloth_Chest_Collar_{prefix}", col_prof, segs_u=24, mat=mat_rib if top_style == "knit_turtleneck" else mat_top)
            created.append(col)

    # ------------------------------------------------------------------
    # C) SLEEVES (LONG, 3/4, OR SHORT SLEEVES JOINING CLEANLY ABOVE V3 HANDS!)
    # ------------------------------------------------------------------
    sleeve_len_frac = spec.get("sleeve_frac", 0.96)  # 0.96 = full wrist cuff, 0.42 = short sleeve, 0.0 = sleeveless
    if sleeve_len_frac > 0.05:
        for side, sh_k, wr_k, sign in (("L", "sh_l", "wr_l", 1.0), ("R", "sh_r", "wr_r", -1.0)):
            sh = metrics[sh_k].copy()
            wr = metrics[wr_k].copy()
            sh_in = Vector((sh.x - sign * 0.025, sh.y, sh.z + 0.008))
            p_end = sh_in.lerp(wr, sleeve_len_frac)
            # Sleeve radius clears arm cleanly and narrows neatly to ribbed wrist cuff!
            r_sh = arm_r * (1.28 if top_style in ("hoodie", "cropped_hoodie", "bomber_jacket", "trench_coat") else 1.18)
            r_en = (0.044 if sleeve_len_frac > 0.80 else arm_r * 1.10)
            slv = make_uv_tube_garment(
                f"Cloth_Arm_{side}_{prefix}", sh_in, p_end, r_sh, r_en,
                rings_len=20, segs_u=22, mat=mat_top, uv_scale_v=1.5, cap_start=True, cap_end=False
            )
            created.extend([slv, create_outline_shell(slv, outline_mat, out_t)])
            if sleeve_len_frac > 0.85 and top_style in ("hoodie", "cropped_hoodie", "bomber_jacket", "knit_turtleneck", "athleisure"):
                c_end = sh_in.lerp(wr, 0.995)
                cuff = make_uv_tube_garment(
                    f"Cloth_Arm_{side}_Cuff_{prefix}", p_end, c_end,
                    r_en * 0.94, 0.036, rings_len=6, segs_u=20, mat=mat_rib, cap_start=False, cap_end=False
                )
                created.extend([cuff, create_outline_shell(cuff, outline_mat, out_t * 0.85)])

    # ------------------------------------------------------------------
    # D) SHOES PAIR
    # ------------------------------------------------------------------
    shoes = build_shoe_pair(
        prefix, spec["shoe_style"], metrics, tex_dir,
        spec["shoe_rgb"], spec.get("shoe_accent_rgb", (0.95, 0.95, 0.96)), outline_mat
    )
    created.extend(shoes)

    # ------------------------------------------------------------------
    # E) SKIN ALL CLOTHING TO LOCKED V3 RUBBER-HOSE ARMATURE!
    # ------------------------------------------------------------------
    skin_clothes_to_rig(created, arm_obj)
    return created

def dist_to_segment(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length

def skin_clothes_to_rig(cloth_objs, arm_obj):
    bone_segs = {
        b.name: (arm_obj.matrix_world @ b.head_local, arm_obj.matrix_world @ b.tail_local)
        for b in arm_obj.data.bones if b.use_deform
    }
    spine_names = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest"]
    arm_l_names = ["Chest"] + [f"Arm_0{i}.L" for i in range(1, 7)]
    arm_r_names = ["Chest"] + [f"Arm_0{i}.R" for i in range(1, 7)]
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

        if n.startswith("Cloth_Arm_L"):
            cands, sigma = arm_l_names, 0.056
        elif n.startswith("Cloth_Arm_R"):
            cands, sigma = arm_r_names, 0.056
        elif n.startswith("Cloth_Leg_L"):
            cands, sigma = leg_l_names, 0.068
        elif n.startswith("Cloth_Leg_R"):
            cands, sigma = leg_r_names, 0.068
        elif n.startswith("Cloth_Skirt_"):
            cands, sigma = skirt_names, 0.140
        else:
            cands, sigma = spine_names, 0.095

        mw = obj.matrix_world
        for v in obj.data.vertices:
            p = mw @ v.co
            ws = []
            for bn in cands:
                a, b = bone_segs[bn]
                d = dist_to_segment(p, a, b)
                ws.append((bn, math.exp(-(d * d) / (2.0 * sigma * sigma))))
            ws.sort(key=lambda x: x[1], reverse=True)
            top4 = ws[:4]
            tot = sum(w for _, w in top4)
            if tot < 1e-8:
                get_vg(cands[0]).add([v.index], 1.0, 'REPLACE')
            else:
                for bn, w in top4:
                    nw = w / tot
                    if nw > 0.001:
                        get_vg(bn).add([v.index], nw, 'REPLACE')

# ==============================================================================
# 5. COMPLETE OUTFIT CATALOGS (HERO KEI + 8 MALE + 8 FEMALE!)
# ==============================================================================
HERO_KEI_SPEC = {
    "id": "hero_kei_v3",
    "label": "Hero KEI Grey Hoodie + Navy Jeans + All-Star",
    "top_style": "hoodie",
    "top_fabric": "fleece",
    "top_rgb": (0.56, 0.58, 0.61),      # Heather Grey Cotton Fleece!
    "rib_rgb": (0.48, 0.50, 0.53),
    "top_rough": 0.88, "top_bump": 0.30,
    "embed_kei": True,                  # Embeds GitHub KEI PNG on BACK (large) + LEFT CHEST HEART (small)!
    "sleeve_frac": 0.96,
    "bot_style": "jeans",
    "bot_fabric": "denim",
    "bot_rgb": (0.09, 0.16, 0.31),      # Real Navy Blue Denim Jeans!
    "stitch_rgb": (0.82, 0.60, 0.24),
    "bot_rough": 0.88, "bot_bump": 0.34,
    "shoe_style": "allstar_hightop",    # Black & White High-Top All-Star Shoes!
    "shoe_rgb": (0.05, 0.05, 0.06),
    "shoe_accent_rgb": (0.96, 0.96, 0.97),
}

MALE_OUTFITS = [
    {   # 1) TAILORED MALE DRESS SUIT
        "id": "m_01_dress_suit", "label": "Male Dress Suit",
        "top_style": "suit_blazer", "top_fabric": "wool", "top_rgb": (0.10, 0.12, 0.18),
        "inner_fabric": "oxford", "inner_rgb": (0.96, 0.97, 0.99), "accent_rgb": (0.58, 0.09, 0.14),
        "top_rough": 0.68, "sleeve_frac": 0.95,
        "bot_style": "trousers", "bot_fabric": "wool", "bot_rgb": (0.10, 0.12, 0.18), "bot_rough": 0.68,
        "shoe_style": "dress_oxford", "shoe_rgb": (0.04, 0.04, 0.05),
    },
    {   # 2) STREETWEAR HOODIE + SLIM JEANS
        "id": "m_02_street_hoodie", "label": "Olive Hoodie & Charcoal Jeans",
        "top_style": "hoodie", "top_fabric": "fleece", "top_rgb": (0.18, 0.28, 0.20),
        "rib_rgb": (0.14, 0.22, 0.16), "top_rough": 0.88, "sleeve_frac": 0.96,
        "bot_style": "jeans", "bot_fabric": "denim", "bot_rgb": (0.13, 0.14, 0.17),
        "shoe_style": "sneaker", "shoe_rgb": (0.92, 0.93, 0.95), "shoe_accent_rgb": (0.14, 0.15, 0.18),
    },
    {   # 3) NAVY BOMBER + KHAKI CHINOS + BOOTS
        "id": "m_03_bomber_chinos", "label": "Navy Bomber & Khaki Chinos",
        "top_style": "bomber_jacket", "top_fabric": "chino", "top_rgb": (0.11, 0.18, 0.30),
        "rib_rgb": (0.08, 0.13, 0.22), "inner_rgb": (0.95, 0.95, 0.96), "sleeve_frac": 0.95,
        "bot_style": "chinos", "bot_fabric": "chino", "bot_rgb": (0.64, 0.55, 0.40),
        "shoe_style": "boot", "shoe_rgb": (0.28, 0.16, 0.09),
    },
    {   # 4) DENIM TRUCKER JACKET + BLACK JEANS + ALL-STARS
        "id": "m_04_denim_trucker", "label": "Denim Jacket & Black Jeans",
        "top_style": "denim_jacket", "top_fabric": "denim", "top_rgb": (0.19, 0.34, 0.55),
        "inner_rgb": (0.76, 0.78, 0.81), "sleeve_frac": 0.95,
        "bot_style": "jeans", "bot_fabric": "denim", "bot_rgb": (0.09, 0.09, 0.11),
        "shoe_style": "allstar_hightop", "shoe_rgb": (0.42, 0.08, 0.12), "shoe_accent_rgb": (0.96, 0.96, 0.97),
    },
    {   # 5) OXFORD BUTTON-DOWN + NAVY CHINOS + LOAFERS
        "id": "m_05_oxford_smart", "label": "Sky Oxford & Loafers",
        "top_style": "oxford_shirt", "top_fabric": "oxford", "top_rgb": (0.56, 0.73, 0.88),
        "sleeve_frac": 0.94,
        "bot_style": "chinos", "bot_fabric": "chino", "bot_rgb": (0.12, 0.17, 0.28),
        "shoe_style": "loafer", "shoe_rgb": (0.42, 0.25, 0.13),
    },
    {   # 6) CHUNKY KNIT TURTLENECK + WOOL TROUSERS + CHELSEA BOOTS
        "id": "m_06_knit_winter", "label": "Cream Knit & Wool Trousers",
        "top_style": "knit_turtleneck", "top_fabric": "rib_knit", "top_rgb": (0.86, 0.82, 0.74),
        "rib_rgb": (0.80, 0.76, 0.68), "sleeve_frac": 0.96,
        "bot_style": "trousers", "bot_fabric": "wool", "bot_rgb": (0.22, 0.18, 0.16),
        "shoe_style": "boot", "shoe_rgb": (0.14, 0.10, 0.08),
    },
    {   # 7) ATHLETIC TRACKSUIT + RUNNING SNEAKERS
        "id": "m_07_athletic_track", "label": "Cobalt Tracksuit",
        "top_style": "athleisure", "top_fabric": "fleece", "top_rgb": (0.12, 0.30, 0.62),
        "rib_rgb": (0.92, 0.94, 0.97), "sleeve_frac": 0.95,
        "bot_style": "joggers", "bot_fabric": "fleece", "bot_rgb": (0.12, 0.15, 0.22),
        "shoe_style": "sneaker", "shoe_rgb": (0.16, 0.36, 0.70), "shoe_accent_rgb": (0.96, 0.96, 0.97),
    },
    {   # 8) TERRACOTTA POLO + STONE CHINOS + WHITE SNEAKERS
        "id": "m_08_casual_polo", "label": "Terracotta Polo & Chinos",
        "top_style": "polo_shirt", "top_fabric": "oxford", "top_rgb": (0.68, 0.30, 0.22),
        "sleeve_frac": 0.42,
        "bot_style": "chinos", "bot_fabric": "chino", "bot_rgb": (0.76, 0.73, 0.66),
        "shoe_style": "sneaker", "shoe_rgb": (0.94, 0.94, 0.95), "shoe_accent_rgb": (0.68, 0.30, 0.22),
    },
]

FEMALE_OUTFITS = [
    {   # 1) FEMALE PARTY DRESS SUIT (TAILORED SATIN-LAPEL PARTY BLAZER + FLARED SUIT PANTS + PUMPS!)
        "id": "f_01_party_dress_suit", "label": "Female Party Dress Suit",
        "top_style": "party_suit_blazer", "top_fabric": "satin", "top_rgb": (0.62, 0.08, 0.18),
        "lapel_rgb": (0.14, 0.04, 0.08), "inner_fabric": "satin", "inner_rgb": (0.94, 0.86, 0.74),
        "top_rough": 0.32, "top_coat": 0.45, "sleeve_frac": 0.95,
        "bot_style": "flared_suit_pants", "bot_fabric": "satin", "bot_rgb": (0.62, 0.08, 0.18),
        "bot_rough": 0.34, "bot_coat": 0.35,
        "shoe_style": "party_heel", "shoe_rgb": (0.10, 0.08, 0.10),
    },
    {   # 2) EVENING COCKTAIL PARTY GOWN / DRESS
        "id": "f_02_cocktail_party_dress", "label": "Midnight Satin Party Dress",
        "top_style": "evening_bodice", "top_fabric": "satin", "top_rgb": (0.08, 0.14, 0.34),
        "accent_rgb": (0.86, 0.70, 0.28), "top_rough": 0.30, "top_coat": 0.48, "sleeve_frac": 0.0,
        "bot_style": "party_gown_skirt", "bot_fabric": "satin", "bot_rgb": (0.08, 0.14, 0.34),
        "bot_rough": 0.30, "bot_coat": 0.48,
        "shoe_style": "party_heel", "shoe_rgb": (0.85, 0.70, 0.30),
    },
    {   # 3) LAVENDER CROPPED HOODIE + BLUE DENIM JEANS + SNEAKERS
        "id": "f_03_lavender_hoodie_jeans", "label": "Lavender Hoodie & Jeans",
        "top_style": "cropped_hoodie", "top_fabric": "fleece", "top_rgb": (0.66, 0.56, 0.82),
        "rib_rgb": (0.58, 0.48, 0.74), "sleeve_frac": 0.95,
        "bot_style": "jeans", "bot_fabric": "denim", "bot_rgb": (0.20, 0.36, 0.58),
        "shoe_style": "sneaker", "shoe_rgb": (0.94, 0.93, 0.96), "shoe_accent_rgb": (0.66, 0.56, 0.82),
    },
    {   # 4) PARISIAN CAMEL TRENCH COAT + BLACK TROUSERS + ANKLE BOOTS
        "id": "f_04_camel_trench", "label": "Camel Trench & Boots",
        "top_style": "trench_coat", "top_fabric": "wool", "top_rgb": (0.70, 0.54, 0.36),
        "inner_rgb": (0.94, 0.91, 0.86), "sleeve_frac": 0.95,
        "bot_style": "trousers", "bot_fabric": "wool", "bot_rgb": (0.09, 0.09, 0.11),
        "shoe_style": "boot", "shoe_rgb": (0.16, 0.10, 0.08),
    },
    {   # 5) DENIM JACKET + CORAL-ROSE MIDI DRESS + WHITE ALL-STARS
        "id": "f_05_denim_sundress", "label": "Denim Jacket & Rose Dress",
        "top_style": "denim_jacket", "top_fabric": "denim", "top_rgb": (0.24, 0.42, 0.66),
        "inner_rgb": (0.86, 0.42, 0.48), "accent_rgb": (0.95, 0.93, 0.90), "sleeve_frac": 0.94,
        "bot_style": "midi_skirt", "bot_fabric": "oxford", "bot_rgb": (0.86, 0.42, 0.48),
        "shoe_style": "allstar_hightop", "shoe_rgb": (0.94, 0.94, 0.95), "shoe_accent_rgb": (0.10, 0.10, 0.12),
    },
    {   # 6) OFFICE SILK BLOUSE + NAVY PLEATED SKIRT + LOAFERS
        "id": "f_06_office_blouse_skirt", "label": "Ivory Blouse & Navy Skirt",
        "top_style": "oxford_shirt", "top_fabric": "satin", "top_rgb": (0.95, 0.93, 0.88),
        "accent_rgb": (0.12, 0.16, 0.28), "top_rough": 0.45, "sleeve_frac": 0.94,
        "bot_style": "pleated_skirt", "bot_fabric": "wool", "bot_rgb": (0.11, 0.16, 0.30),
        "shoe_style": "loafer", "shoe_rgb": (0.12, 0.10, 0.10),
    },
    {   # 7) COZY DUSTY-ROSE KNIT SWEATER + NAVY JEANS + SUEDE BOOTS
        "id": "f_07_rose_knit_jeans", "label": "Rose Knit & Navy Jeans",
        "top_style": "knit_turtleneck", "top_fabric": "rib_knit", "top_rgb": (0.78, 0.46, 0.52),
        "rib_rgb": (0.70, 0.39, 0.45), "sleeve_frac": 0.96,
        "bot_style": "jeans", "bot_fabric": "denim", "bot_rgb": (0.10, 0.18, 0.34),
        "shoe_style": "boot", "shoe_rgb": (0.48, 0.31, 0.19),
    },
    {   # 8) MODERN MINT ATHLEISURE + CHARCOAL JOGGERS + SNEAKERS
        "id": "f_08_mint_athleisure", "label": "Mint Athleisure Set",
        "top_style": "athleisure", "top_fabric": "fleece", "top_rgb": (0.28, 0.68, 0.62),
        "rib_rgb": (0.22, 0.56, 0.50), "sleeve_frac": 0.95,
        "bot_style": "joggers", "bot_fabric": "fleece", "bot_rgb": (0.18, 0.19, 0.22),
        "shoe_style": "sneaker", "shoe_rgb": (0.94, 0.96, 0.96), "shoe_accent_rgb": (0.28, 0.68, 0.62),
    },
]

# ==============================================================================
# 6. RIG METRIC READER & MODEL BUILDERS (HERO KEI + 8 MALE + 8 FEMALE)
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

def dress_and_export(base_blend, spec, out_dir, tex_dir, kei_png=None, is_hero=False):
    bpy.ops.wm.open_mainfile(filepath=base_blend)
    bpy.context.scene.frame_set(1)
    arm_obj = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    metrics = extract_metrics_from_v3_blend(arm_obj)
    outline_mat = get_or_create_outline_mat()

    if is_hero:
        # Strip Hero's OLD dark hoodie, old joggers & old sneakers; KEEP locked Head, Face, White Cowlick Hair & V3 5-Finger Hands!
        removed = 0
        for o in list(bpy.data.objects):
            if o.type != 'MESH':
                continue
            if o.name.startswith("Hero_Hand_"):
                continue
            # Check if weighted to Head bone -> KEEP (Head, Face Overlay, Locked White Cowlick Hair!)
            vg_names = {vg.name for vg in o.vertex_groups}
            if "Head" in vg_names and len(vg_names) == 1:
                continue
            # Also keep any upper-head mesh strictly above neck
            omn, omx = world_bbox([o])
            if omn.z > metrics["z_neck"] + 0.06:
                continue
            bpy.data.objects.remove(o, do_unlink=True)
            removed += 1
        slog(f"[HERO RE-DRESS] Removed {removed} old Hero cloth/shoe meshes; preserved Head, Face, White Cowlick & V3 5-Finger Hands.")
    else:
        # For Universal Bases: hide base feet under sculpted shoes so bare soles never poke through shoes!
        for o in list(bpy.data.objects):
            if o.type == 'MESH' and o.name.startswith("Base_Foot_"):
                bpy.data.objects.remove(o, do_unlink=True)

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
    slog(f"[EXPORTED OUTFIT] {spec['id']} -> {os.path.basename(glb_out)}")
    return blend_out, glb_out

# ==============================================================================
# 7. STUDIO QA RENDERS (HERO FRONT/BACK/CLOSEUP + 8 MALE + 8 FEMALE CATALOGS!)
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
    sun1.energy = 2.5
    s1 = bpy.data.objects.new("KeySun", sun1)
    s1.rotation_euler = (math.radians(46), math.radians(16), math.radians(-26))
    bpy.context.collection.objects.link(s1)

    sun2 = bpy.data.lights.new("FillSun", 'SUN')
    sun2.energy = 1.1
    s2 = bpy.data.objects.new("FillSun", sun2)
    s2.rotation_euler = (math.radians(55), math.radians(-18), math.radians(150))
    bpy.context.collection.objects.link(s2)

    bpy.ops.mesh.primitive_plane_add(size=24, location=(0, 0, 0))
    gmat = bpy.data.materials.new("Floor")
    gmat.use_nodes = True
    gmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.87, 0.89, 0.93, 1.0)
    bpy.context.active_object.data.materials.append(gmat)
    return scene

def append_rig_at(blend_path, loc, yaw_deg=0.0):
    with bpy.data.libraries.load(blend_path, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    for o in objs:
        bpy.context.collection.objects.link(o)
    for o in objs:
        if o.type == 'ARMATURE':
            if o.animation_data:
                o.animation_data.action = None
            o.location = Vector(loc)
            o.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    return objs

def render_hero_kei_qa(hero_blend, out_png):
    """3-view showcase: Front (Left Chest Heart KEI + Navy Jeans + All-Stars) | 3/4 Turn | Back (Large KEI Logo)!"""
    scene = setup_qa_studio(1800, 1000)
    append_rig_at(hero_blend, (-0.98, 0.0, 0.0), yaw_deg=0.0)     # Full Front
    append_rig_at(hero_blend, ( 0.00, 0.0, 0.0), yaw_deg=-26.0)   # 3/4 View (Chest KEI + Shoe Profile!)
    append_rig_at(hero_blend, (+0.98, 0.0, 0.0), yaw_deg=180.0)   # Full Back (Large KEI Logo!)

    scene.frame_set(1)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("HeroCam")
    cam_d.lens = 48
    cam_o = bpy.data.objects.new("HeroCam", cam_d)
    cam_o.location = (0.0, -4.15, 0.96)
    cam_o.rotation_euler = (math.radians(88.5), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(out_png)}")

def render_catalog_8(blend_paths, out_png):
    """Clean 2-row x 4-column studio catalog render of all 8 outfits!"""
    scene = setup_qa_studio(2000, 1200)
    xs = [-1.44, -0.48, +0.48, +1.44]
    # Front row (4 outfits at z=0, y=-0.35), Raised back row (4 outfits on clean studio riser at z=0.0, y=+1.1) -> OR side-by-side 4x2 vertical camera!
    # Actually 2 clean shelves (bottom shelf z=0.0, top shelf z=2.05) with orthographic-feel 65mm camera shows ALL 8 outfits head-to-toe with ZERO overlap!
    for idx, bpath in enumerate(blend_paths):
        row = idx // 4  # 0 = top row, 1 = bottom row
        col = idx % 4
        z_off = 2.02 if row == 0 else 0.0
        append_rig_at(bpath, (xs[col], 0.0, z_off), yaw_deg=-10.0)
        if row == 0:
            # Subtle clean studio shelf strip under top row
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(xs[col], 0.0, z_off - 0.02))
            shelf = bpy.context.active_object
            shelf.scale = (0.90, 0.70, 0.04)

    scene.frame_set(1)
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
    male_base, female_base, hero_base, kei_png, out_dir = argv[0], argv[1], argv[2], argv[3], argv[4]
    os.makedirs(out_dir, exist_ok=True)
    tex_dir = os.path.join(out_dir, "_fabric_textures")

    # 1) Hero Main KEI Hoodie + Navy Blue Jeans + Black/White High-Top All-Stars
    hero_b, _ = dress_and_export(hero_base, HERO_KEI_SPEC, out_dir, tex_dir, kei_png=kei_png, is_hero=True)
    render_hero_kei_qa(hero_b, os.path.join(out_dir, "hero_kei_v3_qa.png"))

    # 2) All 8 Male Outfits (incl. Tailored Dress Suit)
    male_blends = []
    for sp in MALE_OUTFITS:
        mb, _ = dress_and_export(male_base, sp, out_dir, tex_dir, is_hero=False)
        male_blends.append(mb)
    render_catalog_8(male_blends, os.path.join(out_dir, "male_outfits_v3_catalog.png"))

    # 3) All 8 Female Outfits (incl. Party Dress Suit + Evening Gown)
    fem_blends = []
    for sp in FEMALE_OUTFITS:
        fb, _ = dress_and_export(female_base, sp, out_dir, tex_dir, is_hero=False)
        fem_blends.append(fb)
    render_catalog_8(fem_blends, os.path.join(out_dir, "female_outfits_v3_catalog.png"))

    with open(os.path.join(out_dir, "outfit_v3_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
