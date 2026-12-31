import bpy
import bmesh
import math
import os
import sys
import shutil
import numpy as np
from mathutils import Vector, Matrix, Euler

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def set_smooth_shading(me):
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()

def world_bbox(objs):
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for obj in objs:
        if obj.type != 'MESH' or len(obj.data.vertices) == 0:
            continue
        mw = obj.matrix_world
        for c in obj.bound_box:
            p = mw @ Vector(c)
            mins.x = min(mins.x, p.x); mins.y = min(mins.y, p.y); mins.z = min(mins.z, p.z)
            maxs.x = max(maxs.x, p.x); maxs.y = max(maxs.y, p.y); maxs.z = max(maxs.z, p.z)
    return mins, maxs

def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def is_outline_mesh(obj):
    mat = obj.active_material
    mname = (mat.name if mat else "").lower()
    return ("outline" in mname) or ("outline" in obj.name.lower())

# ==============================================================================
# 1. TRUE sRGB->LINEAR LIGHTWEIGHT TOON MATERIALS + BACKSIDE-ONLY KEI TEXTURE
# ==============================================================================
def make_toon_mat(name, srgb, roughness=0.82, specular=0.14, metallic=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (
        srgb_to_linear(srgb[0]), srgb_to_linear(srgb[1]), srgb_to_linear(srgb[2]), 1.0
    )
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.22
    return mat

def load_rgba_np_png(path):
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    return arr

def save_rgba_np_png(arr, path):
    h, w, _ = arr.shape
    img = bpy.data.images.new("_tmp_kei", width=w, height=h, alpha=True)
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

def make_back_kei_patch_mat(name, base_srgb, kei_png, tex_dir):
    """
    Creates a 1024x1024 heather-grey texture whose EXACT sRGB background matches
    make_toon_mat(base_srgb) pixel-for-pixel, with kei_logo.png centered inside
    u,v in [0.14..0.86] and pure solid grey border -> ZERO seams, ZERO chest/sleeve leak!
    """
    os.makedirs(tex_dir, exist_ok=True)
    out_png = os.path.join(tex_dir, f"{name}_back_patch.png")
    size = 1024
    img = np.ones((size, size, 4), dtype=np.float32)
    img[:, :, 0] = base_srgb[0]
    img[:, :, 1] = base_srgb[1]
    img[:, :, 2] = base_srgb[2]

    if kei_png and os.path.exists(kei_png):
        logo = load_rgba_np_png(kei_png)
        if float(logo[:, :, 3].min()) > 0.95:
            corners = np.concatenate([logo[:4, :4, :3].reshape(-1, 3), logo[-4:, -4:, :3].reshape(-1, 3)], axis=0)
            if float(corners.mean()) > 0.90:
                whiteness = np.minimum(np.minimum(logo[:, :, 0], logo[:, :, 1]), logo[:, :, 2])
                logo[:, :, 3] = np.clip((0.95 - whiteness) * 8.0, 0.0, 1.0)
        ys_nz, xs_nz = np.where(logo[:, :, 3] > 0.06)
        if len(xs_nz) > 10:
            logo = logo[int(ys_nz.min()):int(ys_nz.max()) + 1, int(xs_nz.min()):int(xs_nz.max()) + 1, :]
        lh, lw, _ = logo.shape
        max_dim = int(size * 0.72)
        if lw >= lh:
            pw, ph = max_dim, max(32, int(max_dim * lh / float(lw)))
        else:
            ph, pw = max_dim, max(32, int(max_dim * lw / float(lh)))
        res = resize_rgba_bilinear(logo, ph, pw)
        x0 = (size - pw) // 2
        y0 = (size - ph) // 2
        alpha = res[:, :, 3:4]
        img[y0:y0 + ph, x0:x0 + pw, :3] = res[:, :, :3] * alpha + img[y0:y0 + ph, x0:x0 + pw, :3] * (1.0 - alpha)
        slog(f"  [HERO BACK KEI PATCH] Baked crisp {pw}x{ph} logo on exact sRGB {base_srgb} background.")

    save_rgba_np_png(img, out_png)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(out_png, check_existing=False)
    im.pack()
    tex.image = im
    tex.extension = 'EXTEND'
    bsdf.inputs["Roughness"].default_value = 0.82
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

# ==============================================================================
# 2. LOCKED HERO WHITE COWLICK EXTRACTOR (FROM hero_source.glb AT 1.74m)
# ==============================================================================
def extract_hero_cowlick_blend(hero_glb, out_blend):
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=hero_glb)
    raw = [o for o in bpy.data.objects if o.type == 'MESH' and len(o.data.vertices) > 0]
    for o in raw:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    for o in list(bpy.data.objects):
        if o.type == 'EMPTY':
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.ops.object.select_all(action='DESELECT')
    for o in raw:
        o.select_set(True)
    bpy.context.view_layer.objects.active = raw[0]
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    # Spatial cluster to isolate one Hero copy
    cs = [(0.5 * (world_bbox([o])[0].x + world_bbox([o])[1].x), 0.5 * (world_bbox([o])[0].y + world_bbox([o])[1].y)) for o in raw]
    vis, groups = [False] * len(raw), []
    for i in range(len(raw)):
        if vis[i]:
            continue
        comp, q = [], [i]
        vis[i] = True
        while q:
            u = q.pop()
            comp.append(raw[u])
            for v in range(len(raw)):
                if not vis[v] and math.hypot(cs[u][0] - cs[v][0], cs[u][1] - cs[v][1]) <= 0.55:
                    vis[v] = True
                    q.append(v)
        groups.append(comp)
    groups.sort(key=lambda g: (sum(1 for o in g if len(o.data.vertices) == 693 and not is_outline_mesh(o)) == 1, len(g)), reverse=True)
    hero_ms = groups[0]
    head_s = next(o for o in hero_ms if len(o.data.vertices) == 693 and not is_outline_mesh(o))

    mins, _ = world_bbox(hero_ms)
    hmn0, hmx0 = world_bbox([head_s])
    cx, cy = 0.5 * (hmn0.x + hmx0.x), 0.5 * (hmn0.y + hmx0.y)
    for o in hero_ms:
        o.location.x -= cx
        o.location.y -= cy
        o.location.z -= mins.z
    bpy.ops.object.select_all(action='DESELECT')
    for o in hero_ms:
        o.select_set(True)
    bpy.context.view_layer.objects.active = hero_ms[0]
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

    _, hmx = world_bbox([head_s])
    s_uni = 1.74 / max(hmx.z, 1e-4)
    for o in hero_ms:
        o.scale *= s_uni
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    _, hmx = world_bbox([head_s])
    z_top = hmx.z

    keep = []
    for o in hero_ms:
        if o == head_s or len(o.data.vertices) == 693:
            continue
        omn, omx = world_bbox([o])
        if omx.z > z_top + 0.006 and omn.z > z_top - 0.16:
            keep.append(o)

    keep_set = set(keep)
    for o in list(bpy.data.objects):
        if o not in keep_set:
            bpy.data.objects.remove(o, do_unlink=True)
    for i, o in enumerate(keep):
        o.name = f"Hero_WhiteCowlick_{i}"
    assert len(keep) >= 1, "Failed to extract Hero White Cowlick from hero_source.glb!"
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    slog(f"[COWLICK EXTRACTED] Saved {len(keep)} locked white cowlick mesh(es) to {os.path.basename(out_blend)}")

def attach_cowlick_to_head(cowlick_blend, arm_obj, skin_mat, outline_mat):
    with bpy.data.libraries.load(cowlick_blend, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    for o in objs:
        bpy.context.collection.objects.link(o)
        o.parent = arm_obj
        o.modifiers.clear()
        o.vertex_groups.clear()
        o.vertex_groups.new(name="Head").add([v.index for v in o.data.vertices], 1.0, 'REPLACE')
        mod = o.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        o.data.materials.clear()
        o.data.materials.append(outline_mat if is_outline_mesh(o) else skin_mat)
    return objs

# ==============================================================================
# 3. WELDED BASE_BODY GARMENT EXTRACTION & 1:1 WEIGHT-MATCHED OUTLINES
# ==============================================================================
def build_vert_weight_cache(obj):
    vg_names = [vg.name for vg in obj.vertex_groups]
    cache = []
    for v in obj.data.vertices:
        d = {}
        for g in v.groups:
            if g.weight > 0.001:
                d[vg_names[g.group]] = g.weight
        cache.append(d)
    return cache

def group_sum(wdict, prefixes):
    return sum(w for bn, w in wdict.items() if any(bn.startswith(p) for p in prefixes))

def make_1to1_outline_from_obj(base_obj, outline_mat, thickness, name_suffix="_Outline", clamp_z_min=0.001):
    """Duplicates a mesh with 100% IDENTICAL vertex groups, pushes outward along normals, flips faces!"""
    out_obj = base_obj.copy()
    out_obj.name = f"{base_obj.name}{name_suffix}"
    out_obj.data = base_obj.data.copy()
    out_obj.data.name = f"{out_obj.name}_Mesh"
    out_obj.modifiers.clear()
    bpy.context.collection.objects.link(out_obj)

    bm = bmesh.new()
    bm.from_mesh(out_obj.data)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thickness
        if clamp_z_min is not None and v.co.z < clamp_z_min:
            v.co.z = clamp_z_min
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(out_obj.data)
    bm.free()
    set_smooth_shading(out_obj.data)
    out_obj.data.materials.clear()
    out_obj.data.materials.append(outline_mat)
    return out_obj

def extract_welded_garment(body_obj, v_cache, arm_obj, name, keep_face_fn, shape_fn,
                           mat, outline_mat, out_t, solidify_t=0.0045,
                           back_kei_mat=None, back_kei_box=None):
    """
    Extracts a 100% WELDED pure-quad garment directly from Base_Body, preserving exact V4.2
    bone weights! Creates a 1:1 weight-matched ink outline BEFORE applying inward hem solidify!
    """
    g_obj = body_obj.copy()
    g_obj.name = name
    g_obj.data = body_obj.data.copy()
    g_obj.data.name = f"{name}_Mesh"
    g_obj.modifiers.clear()
    bpy.context.collection.objects.link(g_obj)

    bm = bmesh.new()
    bm.from_mesh(g_obj.data)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    del_faces = [f for f in bm.faces if not keep_face_fn(f, f.calc_center_median(), v_cache)]
    if del_faces:
        bmesh.ops.delete(bm, geom=del_faces, context='FACES')
    loose_v = [v for v in bm.verts if len(v.link_faces) == 0]
    if loose_v:
        bmesh.ops.delete(bm, geom=loose_v, context='VERTS')

    bm.normal_update()
    # Apply smooth normal inflation + garment silhouette shaping!
    for v in bm.verts:
        shape_fn(v, v.normal.copy())
    bm.normal_update()

    # Optional Hero Backside-ONLY KEI Logo planar projection strictly on back-facing torso quads!
    g_obj.data.materials.clear()
    g_obj.data.materials.append(mat)
    if back_kei_mat is not None and back_kei_box is not None:
        g_obj.data.materials.append(back_kei_mat)
        uv_layer = bm.loops.layers.uv.verify()
        z_lo, z_hi, x_lim, box_w, box_h, center_z = back_kei_box
        logo_faces = 0
        for f in bm.faces:
            fc = f.calc_center_median()
            # Strictly back-facing (+Y normal), torso width only (never sleeves!), strictly below hood!
            if f.normal.y > 0.30 and fc.y > 0.04 and abs(fc.x) < x_lim and z_lo < fc.z < z_hi:
                f.material_index = 1
                logo_faces += 1
                for lp in f.loops:
                    # Viewer behind character (+Y looking -Y): +X is viewer LEFT -> u = 0.5 - x/box_w!
                    u = 0.5 - (lp.vert.co.x / box_w)
                    v_uv = 0.5 + ((lp.vert.co.z - center_z) / box_h)
                    lp[uv_layer].uv = (u, v_uv)
            else:
                f.material_index = 0
        slog(f"  [BACK KEI ASSIGN] {logo_faces} back-torso faces got KEI material; front & sleeves = 100% solid grey.")

    bm.to_mesh(g_obj.data)
    bm.free()
    set_smooth_shading(g_obj.data)

    # 1:1 exact weight-matched outline shell BEFORE solidify!
    g_out = make_1to1_outline_from_obj(g_obj, outline_mat, out_t)

    # Clean inward rim thickness on garment only (gives crisp cuffs/hems, never pokes outline!)
    if solidify_t > 0.0:
        bpy.ops.object.select_all(action='DESELECT')
        g_obj.select_set(True)
        bpy.context.view_layer.objects.active = g_obj
        sol = g_obj.modifiers.new("HemSolidify", 'SOLIDIFY')
        sol.thickness = solidify_t
        sol.offset = -1.0
        sol.use_rim = True
        bpy.ops.object.modifier_apply(modifier=sol.name)
        set_smooth_shading(g_obj.data)

    for o in (g_obj, g_out):
        o.parent = arm_obj
        mod = o.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        mod.use_deform_preserve_volume = True

    return g_obj, g_out

def trim_base_body_and_rebuild_outline(body_obj, old_outline, v_cache, arm_obj, metrics, spec, outline_mat):
    """Deletes covered skin faces on Base_Body and rebuilds Base_Body_Outline 1:1 from visible skin!"""
    sleeve_frac = spec.get("sleeve_frac", 0.96)
    bot_style = spec["bot_style"]
    z_chest = metrics["z_chest"]
    sh_l, wr_l = metrics["sh_l"], metrics["wr_l"]
    sh_r, wr_r = metrics["sh_r"], metrics["wr_r"]
    el = (wr_l - sh_l).normalized()
    er = (wr_r - sh_r).normalized()
    arm_len = (wr_l - sh_l).length

    z_skirt_hem = 0.38 if bot_style == "pleated_skirt" else (0.28 if bot_style == "midi_skirt" else 0.22)
    is_skirt = bot_style in ("pleated_skirt", "midi_skirt", "party_gown_skirt")

    def keep_skin_face(f, fc):
        ws = [v_cache[v.index] for v in f.verts]
        w_hand = max(group_sum(d, ("Hand.", "Palm_", "Index_", "Middle_", "Ring_", "Pinky_", "Thumb_")) for d in ws)
        w_neck = max(group_sum(d, ("Neck", "Head")) for d in ws)
        w_arm_l = sum(group_sum(d, ("Arm_01.L", "Arm_02.L", "Arm_03.L", "Arm_04.L", "Arm_05.L", "Arm_06.L")) for d in ws) / len(ws)
        w_arm_r = sum(group_sum(d, ("Arm_01.R", "Arm_02.R", "Arm_03.R", "Arm_04.R", "Arm_05.R", "Arm_06.R")) for d in ws) / len(ws)
        w_leg = sum(group_sum(d, ("Leg_", "Foot.")) for d in ws) / len(ws)

        # 1) Always keep neck & fingers/palm!
        if w_neck > 0.25 or fc.z > z_chest + 0.005:
            return True
        w_fin_palm = max(group_sum(d, ("Palm_", "Index_", "Middle_", "Ring_", "Pinky_", "Thumb_")) for d in ws)
        if w_fin_palm > 0.02:
            return True
        # 2) Arms & wrist: for long sleeves keep only 2.6cm tucked cleanly inside the wrist cuff!
        if w_arm_l > 0.30 or w_arm_r > 0.30 or w_hand > 0.02:
            if sleeve_frac <= 0.05:
                return True  # Sleeveless dress keeps entire welded bare arm!
            is_left = (fc.x >= 0.0)
            d_wr = (fc - wr_l).dot(el) if is_left else (fc - wr_r).dot(er)
            if sleeve_frac >= 0.85:
                return d_wr >= -0.026
            t_a = ((fc - sh_l).dot(el) if is_left else (fc - sh_r).dot(er)) / max(arm_len, 1e-4)
            return t_a >= (sleeve_frac - 0.09)
        # 3) Sleeveless dress keeps upper welded shoulder/collarbone region cleanly!
        if sleeve_frac <= 0.05 and fc.z > z_chest - 0.075:
            return True
        # 4) Skirt outfits keep bare calves/ankles strictly below skirt hem & above shoes!
        if is_skirt and w_leg > 0.45 and 0.060 < fc.z < (z_skirt_hem + 0.055):
            return True
        return False

    bm = bmesh.new()
    bm.from_mesh(body_obj.data)
    bm.faces.ensure_lookup_table()
    del_f = [f for f in bm.faces if not keep_skin_face(f, f.calc_center_median())]
    if del_f:
        bmesh.ops.delete(bm, geom=del_f, context='FACES')
    lv = [v for v in bm.verts if len(v.link_faces) == 0]
    if lv:
        bmesh.ops.delete(bm, geom=lv, context='VERTS')
    bm.to_mesh(body_obj.data)
    bm.free()
    set_smooth_shading(body_obj.data)

    # Delete old full-body outline & rebuild exact 1:1 outline from remaining visible skin!
    if old_outline:
        bpy.data.objects.remove(old_outline, do_unlink=True)

    new_out = body_obj.copy()
    new_out.name = "Base_Body_Outline"
    new_out.data = body_obj.data.copy()
    new_out.data.name = "Base_Body_OutlineMesh"
    new_out.modifiers.clear()
    bpy.context.collection.objects.link(new_out)

    out_body_t = metrics["outline_body"] * 0.90
    z_neck = metrics["z_neck"]
    bmo = bmesh.new()
    bmo.from_mesh(new_out.data)
    bmo.normal_update()
    vg_names = [vg.name for vg in new_out.vertex_groups]
    hand_ids = {i for i, n in enumerate(vg_names) if any(k in n for k in ("Hand.", "Palm_", "Index_", "Middle_", "Ring_", "Pinky_", "Thumb_"))}
    fin_ids = {i for i, n in enumerate(vg_names) if any(k in n for k in ("Index_", "Middle_", "Ring_", "Pinky_", "Thumb_"))}
    for vi, v in enumerate(bmo.verts):
        vgs = new_out.data.vertices[vi].groups
        wf = sum(g.weight for g in vgs if g.group in fin_ids)
        wh = sum(g.weight for g in vgs if g.group in hand_ids)
        if wf > 0.15:
            t = out_body_t * (1.0 - wf) + 0.0017 * wf
        elif wh > 0.15:
            t = out_body_t * (1.0 - wh) + 0.0025 * wh
        elif v.co.z > z_neck - 0.015:
            t = out_body_t * 0.55
        else:
            t = out_body_t
        v.co += v.normal * t
    bmesh.ops.reverse_faces(bmo, faces=bmo.faces)
    bmo.to_mesh(new_out.data)
    bmo.free()
    set_smooth_shading(new_out.data)
    new_out.data.materials.clear()
    new_out.data.materials.append(outline_mat)
    new_out.parent = arm_obj
    mod = new_out.modifiers.new("Armature", 'ARMATURE')
    mod.object = arm_obj
    mod.use_deform_preserve_volume = True
    return new_out

# ==============================================================================
# 4. CLEAN ACCESSORY GEOMETRY (HOOD, POCKET, V-NECK PLASTRON, SKIRTS, SHOES)
# ==============================================================================
def make_revolved_mesh(name, prof, segs_u=36, mat=None, cap_bot=False, cap_top=False):
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rings = []
    for rx, ry, z, yo in prof:
        rings.append([bm.verts.new((rx * math.sin(2 * math.pi * i / segs_u), -ry * math.cos(2 * math.pi * i / segs_u) + yo, z)) for i in range(segs_u)])
    for r in range(len(rings) - 1):
        ra, rb = rings[r], rings[r + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
    if cap_bot:
        bv = bm.verts.new((0, prof[0][3], prof[0][2]))
        for i in range(segs_u):
            bm.faces.new((bv, rings[0][(i + 1) % segs_u], rings[0][i]))
    if cap_top:
        tv = bm.verts.new((0, prof[-1][3], prof[-1][2]))
        for i in range(segs_u):
            bm.faces.new((tv, rings[-1][i], rings[-1][(i + 1) % segs_u]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    if mat:
        me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o

def make_smooth_tube(name, p0, p1, r0, r1, rings_len=8, segs_u=16, mat=None, cap0=True, cap1=True):
    ax = p1 - p0
    L = max(ax.length, 1e-4)
    zd = ax.normalized()
    ref = Vector((0, 1, 0)) if abs(zd.y) < 0.9 else Vector((1, 0, 0))
    xd = ref.cross(zd).normalized()
    yd = zd.cross(xd).normalized()
    def tw(lx, ly, lz): return p0 + xd * lx + yd * ly + zd * lz
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rings = []
    if cap0:
        bv = bm.verts.new(tw(0, 0, -r0))
        for c in range(1, 4):
            ph = -0.5 * math.pi + 0.5 * math.pi * c / 4.0
            rings.append([bm.verts.new(tw(r0 * math.cos(ph) * math.cos(2 * math.pi * i / segs_u),
                                          r0 * math.cos(ph) * math.sin(2 * math.pi * i / segs_u), r0 * math.sin(ph))) for i in range(segs_u)])
    for k in range(rings_len + 1):
        t = k / float(rings_len)
        rr = r0 * (1.0 - t) + r1 * t
        rings.append([bm.verts.new(tw(rr * math.cos(2 * math.pi * i / segs_u), rr * math.sin(2 * math.pi * i / segs_u), L * t)) for i in range(segs_u)])
    if cap1:
        for c in range(1, 4):
            ph = 0.5 * math.pi * c / 4.0
            rings.append([bm.verts.new(tw(r1 * math.cos(ph) * math.cos(2 * math.pi * i / segs_u),
                                          r1 * math.cos(ph) * math.sin(2 * math.pi * i / segs_u), L + r1 * math.sin(ph))) for i in range(segs_u)])
        tv = bm.verts.new(tw(0, 0, L + r1))
    if cap0:
        for i in range(segs_u):
            bm.faces.new((bv, rings[0][(i + 1) % segs_u], rings[0][i]))
    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
    if cap1:
        for i in range(segs_u):
            bm.faces.new((tv, rings[-1][i], rings[-1][(i + 1) % segs_u]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    if mat:
        me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o

def make_pill_box(name, center, half_size, mat, rot_euler=(0, 0, 0), bevel_w=0.0035):
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * half_size[0], v.co.y * half_size[1], v.co.z * half_size[2]))
    if bevel_w > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel_w, segments=2, affect='EDGES')
    bmesh.ops.transform(bm, matrix=Matrix.Translation(center) @ Euler(rot_euler, 'XYZ').to_matrix().to_4x4(), verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    if mat:
        me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o

def make_plump_hood(name, z_chest, rx, ry, mat):
    """Smooth rounded cartoon hood behind neck matching hero_rubberhose_v1.glb, clear of back KEI logo!"""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=26, v_segments=18, radius=1.0)
    cx, cy, cz = 0.0, ry * 0.96, z_chest - 0.015
    for v in bm.verts:
        x = v.co.x * (rx * 0.76)
        y = v.co.y * (ry * 0.84)
        z = v.co.z * 0.086
        if v.co.z < 0:
            y += (-v.co.z) * 0.020
        v.co = Vector((cx + x, cy + y, cz + z))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o

def make_curved_pocket(name, rx_surf, ry_surf, z_bot, z_top, mat):
    """Sleek contoured trapezoidal kangaroo pocket hugging front hoodie surface."""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rows, cols = 7, 12
    go, gi = [], []
    for r in range(rows):
        tv = r / float(rows - 1)
        z = z_bot + (z_top - z_bot) * tv
        ang_s = math.radians(38.0 * (1.0 - 0.28 * tv))
        th = 0.014 * math.sin(tv * math.pi * 0.85 + 0.15)
        ro, ri = [], []
        for c in range(cols):
            tu = c / float(cols - 1)
            a = -ang_s + 2.0 * ang_s * tu
            ef = math.sin(tu * math.pi)
            ri.append(bm.verts.new((rx_surf * 0.98 * math.sin(a), -ry_surf * 0.98 * math.cos(a), z)))
            ro.append(bm.verts.new(((rx_surf + th * ef) * math.sin(a), -(ry_surf + th * ef) * math.cos(a), z)))
        gi.append(ri); go.append(ro)
    for r in range(rows - 1):
        for c in range(cols - 1):
            bm.faces.new((go[r][c], go[r][c+1], go[r+1][c+1], go[r+1][c]))
            bm.faces.new((gi[r][c+1], gi[r][c], gi[r+1][c], gi[r+1][c+1]))
    for c in range(cols - 1):
        bm.faces.new((gi[0][c], gi[0][c+1], go[0][c+1], go[0][c]))
        bm.faces.new((go[-1][c], go[-1][c+1], gi[-1][c+1], gi[-1][c]))
    for r in range(rows - 1):
        bm.faces.new((go[r][0], go[r+1][0], gi[r+1][0], gi[r][0]))
        bm.faces.new((gi[r][-1], gi[r+1][-1], go[r+1][-1], go[r][-1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o

def make_smooth_vneck_plastron(name, rx_surf, ry_surf, z_v_bot, z_v_top, mat, max_ang_deg=26.0, thick=0.005):
    """Crisp smooth contoured V-neck shirt insert hugging front chest (ZERO jagged stairsteps!)."""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rows, cols = 8, 9
    go, gi = [], []
    for r in range(rows):
        tv = r / float(rows - 1)
        z = z_v_bot + (z_v_top - z_v_bot) * tv
        ang_s = math.radians(2.0 + (max_ang_deg - 2.0) * (tv ** 0.85))
        # Taper slightly inward near top collarbone
        top_t = 1.0 - 0.14 * max(0.0, (tv - 0.72) / 0.28)
        ro, ri = [], []
        for c in range(cols):
            tu = c / float(cols - 1)
            a = -ang_s + 2.0 * ang_s * tu
            ri.append(bm.verts.new((rx_surf * 0.96 * top_t * math.sin(a), -ry_surf * 0.96 * top_t * math.cos(a), z)))
            ro.append(bm.verts.new(((rx_surf * top_t + thick) * math.sin(a), -(ry_surf * top_t + thick) * math.cos(a), z)))
        gi.append(ri); go.append(ro)
    for r in range(rows - 1):
        for c in range(cols - 1):
            bm.faces.new((go[r][c], go[r][c+1], go[r+1][c+1], go[r+1][c]))
            bm.faces.new((gi[r][c+1], gi[r][c], gi[r+1][c], gi[r+1][c+1]))
    for c in range(cols - 1):
        bm.faces.new((gi[0][c], gi[0][c+1], go[0][c+1], go[0][c]))
        bm.faces.new((go[-1][c], go[-1][c+1], gi[-1][c+1], gi[-1][c]))
    for r in range(rows - 1):
        bm.faces.new((go[r][0], go[r+1][0], gi[r+1][0], gi[r][0]))
        bm.faces.new((gi[r][-1], gi[r+1][-1], go[r+1][-1], go[r][-1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o

def make_tailored_lapel(name, side_sign, rx_surf, ry_surf, z_bot, z_top, mat):
    """Smooth contoured blazer lapel hugging the outer edge of the V-neck plastron."""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rows = 8
    go, gi = [], []
    for r in range(rows):
        tv = r / float(rows - 1)
        z = z_bot + (z_top - z_bot) * tv
        top_t = 1.0 - 0.14 * max(0.0, (tv - 0.72) / 0.28)
        a_in = side_sign * math.radians(2.0 + 23.0 * (tv ** 0.85))
        lap_w = math.radians(7.0 + 11.0 * math.sin(tv * math.pi * 0.85))
        a_out = a_in + side_sign * lap_w
        angs = (a_in, a_out) if side_sign > 0 else (a_out, a_in)
        ro, ri = [], []
        for a in angs:
            ri.append(bm.verts.new((rx_surf * 0.98 * top_t * math.sin(a), -ry_surf * 0.98 * top_t * math.cos(a), z)))
            ro.append(bm.verts.new(((rx_surf * top_t + 0.009) * math.sin(a), -(ry_surf * top_t + 0.009) * math.cos(a), z)))
        gi.append(ri); go.append(ro)
    for r in range(rows - 1):
        bm.faces.new((go[r][0], go[r][1], go[r+1][1], go[r+1][0]))
        bm.faces.new((gi[r][1], gi[r][0], gi[r+1][0], gi[r+1][1]))
        bm.faces.new((go[r][0], go[r+1][0], gi[r+1][0], gi[r][0]))
        bm.faces.new((gi[r][1], gi[r+1][1], go[r+1][1], go[r][1]))
    bm.faces.new((gi[0][0], gi[0][1], go[0][1], go[0][0]))
    bm.faces.new((go[-1][0], go[-1][1], gi[-1][1], gi[-1][0]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o

# ==============================================================================
# 5. ZERO-Z-FIGHTING SHOE BUILDER (ALL-STAR HIGH-TOPS, OXFORDS, PUMPS, BOOTS)
# ==============================================================================
def build_shoe_pair(prefix, style, metrics, primary_srgb, accent_srgb, outline_mat):
    objs = []
    out_t = 0.0038
    leg_r = metrics["leg_r"]  # 0.052m in V4!

    mat_upper  = make_toon_mat(f"{prefix}_ShoeUp", primary_srgb,
                               roughness=(0.34 if style in ("dress_oxford", "party_heel") else 0.78),
                               coat=(0.35 if style in ("dress_oxford", "party_heel") else 0.0))
    mat_white  = make_toon_mat(f"{prefix}_ShoeWht", (0.96, 0.96, 0.98), roughness=0.58)
    mat_black  = make_toon_mat(f"{prefix}_ShoeBlk", (0.05, 0.05, 0.07), roughness=0.65)
    mat_accent = make_toon_mat(f"{prefix}_ShoeAcc", accent_srgb, roughness=0.72)
    mat_gold   = make_toon_mat(f"{prefix}_ShoeGld", (0.88, 0.72, 0.24), roughness=0.26, metallic=0.85)
    mat_silver = make_toon_mat(f"{prefix}_ShoeSlv", (0.82, 0.84, 0.88), roughness=0.26, metallic=0.85)

    for side, an_k, sign in (("L", "an_l", 1.0), ("R", "an_r", -1.0)):
        an = metrics[an_k]
        cx, cy = an.x, an.y
        fw = leg_r * 1.24
        fl = leg_r * 2.28
        foot_cy = cy - fl * 0.34

        def make_shell(sname, zb, zt, ws, ls, ysh, m, rtop=True):
            me = bpy.data.meshes.new(f"{sname}_Mesh")
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=1.0)
            fh = zt - zb
            for v in bm.verts:
                tt = 0.88 if v.co.y < -0.3 else 1.0
                x = cx + v.co.x * (fw * ws) * tt
                y = foot_cy + ysh + v.co.y * (fl * ls)
                zn = v.co.z
                if zn < 0:
                    z = zb + (1.0 + zn) * (fh * 0.18)
                elif not rtop and zn > 0.35:
                    z = zt
                else:
                    z = zb + 0.5 * (zn + 1.0) * fh
                v.co = Vector((x, y, max(zb, z)))
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(me)
            bm.free()
            set_smooth_shading(me)
            me.materials.append(m)
            o = bpy.data.objects.new(sname, me)
            bpy.context.collection.objects.link(o)
            return o

        if style == "allstar_hightop":
            # All-Star High-Tops: shaft ends cleanly at z=0.180 (strictly below jeans cuff at 0.182)
            # and laces sit at z=0.095..0.162 -> ZERO Z-fighting & ZERO laces poking through jeans!
            outsole = make_shell(f"Cloth_Foot_{side}_Outsole", 0.000, 0.010, 1.03, 1.02, 0.0, mat_black, rtop=False)
            foxing  = make_shell(f"Cloth_Foot_{side}_Foxing",  0.008, 0.038, 1.02, 1.01, 0.0, mat_white, rtop=False)
            stripe  = make_shell(f"Cloth_Foot_{side}_Stripe",  0.029, 0.034, 1.035, 1.022, 0.0, mat_black, rtop=False)
            vamp    = make_shell(f"Cloth_Foot_{side}_Vamp",    0.031, 0.106, 0.96, 0.94, 0.008, mat_upper, rtop=True)
            toecap  = make_shell(f"Cloth_Foot_{side}_ToeCap",  0.029, 0.084, 0.84, 0.40, -fl * 0.62, mat_white, rtop=True)
            shaft   = make_smooth_tube(
                f"Cloth_Foot_{side}_HiTopShaft",
                Vector((cx, cy + 0.002, 0.068)), Vector((cx, cy + 0.002, 0.180)),
                leg_r * 0.96, leg_r * 0.93, rings_len=8, segs_u=22, mat=mat_upper, cap0=False, cap1=False
            )
            tongue = make_pill_box(
                f"Cloth_Foot_{side}_Tongue",
                Vector((cx, cy - leg_r * 0.94, 0.132)), (0.020, 0.008, 0.044),
                mat_white, rot_euler=(math.radians(-10), 0, 0), bevel_w=0.003
            )
            laces = []
            for li, (ly, lz, lw) in enumerate([
                (foot_cy - fl * 0.26, 0.096, 0.027),
                (foot_cy - fl * 0.08, 0.106, 0.028),
                (cy - leg_r * 0.95,   0.124, 0.025),
                (cy - leg_r * 0.96,   0.142, 0.024),
                (cy - leg_r * 0.95,   0.160, 0.023),
            ]):
                laces.append(make_pill_box(f"Cloth_Foot_{side}_Lace_{li}", Vector((cx, ly, lz)), (lw, 0.0045, 0.0035), mat_white, bevel_w=0.0018))
                for es in (-1.0, 1.0):
                    laces.append(make_pill_box(f"Cloth_Foot_{side}_Eye_{li}_{int(es+2)}", Vector((cx + es * (lw + 0.002), ly + 0.002, lz)), (0.003, 0.003, 0.003), mat_silver, bevel_w=0.001))
            patch = make_smooth_tube(
                f"Cloth_Foot_{side}_AnklePatch",
                Vector((cx - sign * (leg_r * 0.93), cy + 0.003, 0.144)),
                Vector((cx - sign * (leg_r * 1.00), cy + 0.003, 0.144)),
                0.019, 0.019, rings_len=1, segs_u=18, mat=mat_white, cap0=False, cap1=True
            )
            star = make_smooth_tube(
                f"Cloth_Foot_{side}_PatchStar",
                Vector((cx - sign * (leg_r * 1.00), cy + 0.003, 0.144)),
                Vector((cx - sign * (leg_r * 1.025), cy + 0.003, 0.144)),
                0.007, 0.007, rings_len=1, segs_u=10, mat=mat_black, cap0=False, cap1=True
            )
            objs.extend([outsole, foxing, stripe, vamp, toecap, shaft, tongue, patch, star] + laces)
            objs.extend([make_1to1_outline_from_obj(foxing, outline_mat, out_t),
                         make_1to1_outline_from_obj(vamp, outline_mat, out_t),
                         make_1to1_outline_from_obj(shaft, outline_mat, out_t)])

        elif style == "party_heel":
            sole  = make_shell(f"Cloth_Foot_{side}_PumpSole", 0.000, 0.014, 0.84, 0.86, -0.012, mat_black, rtop=False)
            vamp  = make_shell(f"Cloth_Foot_{side}_PumpUpper", 0.012, 0.068, 0.84, 0.84, -0.010, mat_upper, rtop=True)
            heel  = make_pill_box(f"Cloth_Foot_{side}_Heel", Vector((cx, cy + 0.030, 0.034)), (0.010, 0.011, 0.034), mat_gold, bevel_w=0.003)
            strap = make_smooth_tube(f"Cloth_Foot_{side}_Strap", Vector((cx, cy, 0.092)), Vector((cx, cy, 0.108)), leg_r * 0.88, leg_r * 0.88, rings_len=2, segs_u=18, mat=mat_gold, cap0=False, cap1=False)
            objs.extend([sole, vamp, heel, strap, make_1to1_outline_from_obj(vamp, outline_mat, out_t * 0.85)])

        elif style == "dress_oxford":
            sole = make_shell(f"Cloth_Foot_{side}_OxSole", 0.000, 0.020, 0.96, 1.00, 0.0, mat_black, rtop=False)
            vamp = make_shell(f"Cloth_Foot_{side}_OxUpper", 0.016, 0.098, 0.94, 0.97, 0.0, mat_upper, rtop=True)
            objs.extend([sole, vamp, make_1to1_outline_from_obj(vamp, outline_mat, out_t)])

        elif style == "boot":
            # Boot shaft clearly WIDER (leg_r * 1.18) than tucked pant leg -> ZERO sawtooth Z-fighting!
            sole  = make_shell(f"Cloth_Foot_{side}_BootSole", 0.000, 0.024, 1.00, 1.00, 0.0, mat_black, rtop=False)
            vamp  = make_shell(f"Cloth_Foot_{side}_BootUpper", 0.018, 0.102, 0.97, 0.96, 0.004, mat_upper, rtop=True)
            shaft = make_smooth_tube(
                f"Cloth_Foot_{side}_BootShaft",
                Vector((cx, cy, 0.072)), Vector((cx, cy, 0.212)),
                leg_r * 1.18, leg_r * 1.16, rings_len=6, segs_u=22, mat=mat_upper, cap0=False, cap1=False
            )
            objs.extend([sole, vamp, shaft,
                         make_1to1_outline_from_obj(vamp, outline_mat, out_t),
                         make_1to1_outline_from_obj(shaft, outline_mat, out_t)])

        elif style == "loafer":
            sole = make_shell(f"Cloth_Foot_{side}_LoafSole", 0.000, 0.018, 0.95, 0.97, 0.0, mat_black, rtop=False)
            vamp = make_shell(f"Cloth_Foot_{side}_LoafUpper", 0.014, 0.088, 0.93, 0.94, 0.0, mat_upper, rtop=True)
            bar  = make_pill_box(f"Cloth_Foot_{side}_GoldBar", Vector((cx, foot_cy - 0.010, 0.088)), (0.026, 0.007, 0.005), mat_gold, bevel_w=0.002)
            objs.extend([sole, vamp, bar, make_1to1_outline_from_obj(vamp, outline_mat, out_t)])

        else:  # chunky clean toon sneaker
            sole = make_shell(f"Cloth_Foot_{side}_SnkSole", 0.000, 0.030, 1.02, 1.01, 0.0, mat_white, rtop=False)
            vamp = make_shell(f"Cloth_Foot_{side}_SnkUpper", 0.024, 0.106, 0.97, 0.95, 0.005, mat_upper, rtop=True)
            for li, (ly, lz) in enumerate([(foot_cy - fl * 0.20, 0.098), (foot_cy - fl * 0.03, 0.108)]):
                objs.append(make_pill_box(f"Cloth_Foot_{side}_SLace_{li}", Vector((cx, ly, lz)), (0.026, 0.0055, 0.0045), mat_accent, bevel_w=0.002))
            objs.extend([sole, vamp,
                         make_1to1_outline_from_obj(sole, outline_mat, out_t),
                         make_1to1_outline_from_obj(vamp, outline_mat, out_t)])

    return objs

# ==============================================================================
# 6. ACCESSORY SKINNING & FULL WELDED OUTFIT BUILDER
# ==============================================================================
def dist_seg(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length

def skin_accessories(acc_objs, arm_obj):
    bone_segs = {
        b.name: (arm_obj.matrix_world @ b.head_local, arm_obj.matrix_world @ b.tail_local)
        for b in arm_obj.data.bones if b.use_deform
    }
    spine_b = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest"]
    skirt_b = ["Pelvis", "Leg_01.L", "Leg_02.L", "Leg_03.L", "Leg_01.R", "Leg_02.R", "Leg_03.R"]

    for obj in acc_objs:
        obj.vertex_groups.clear()
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        mod.use_deform_preserve_volume = True
        n = obj.name
        if n.startswith("Cloth_Foot_L"):
            obj.vertex_groups.new(name="Foot.L").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        if n.startswith("Cloth_Foot_R"):
            obj.vertex_groups.new(name="Foot.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        if n.startswith("Cloth_Chest_"):
            obj.vertex_groups.new(name="Chest").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        cands, sigma = (skirt_b, 0.140) if n.startswith("Cloth_Skirt_") else (spine_b, 0.088)
        vgs = {bn: obj.vertex_groups.new(name=bn) for bn in cands}
        mw = obj.matrix_world
        for v in obj.data.vertices:
            p = mw @ v.co
            ws = [(bn, math.exp(-(dist_seg(p, *bone_segs[bn]) ** 2) / (2.0 * sigma * sigma))) for bn in cands]
            ws.sort(key=lambda x: x[1], reverse=True)
            top4 = ws[:4]
            tot = sum(w for _, w in top4)
            if tot < 1e-8:
                vgs[cands[0]].add([v.index], 1.0, 'REPLACE')
            else:
                for bn, w in top4:
                    if (w / tot) > 0.001:
                        vgs[bn].add([v.index], w / tot, 'REPLACE')

def build_outfit_v4(body_obj, old_outline, arm_obj, metrics, spec, tex_dir, outline_mat, kei_png=None):
    prefix = spec["id"]
    v_cache = build_vert_weight_cache(body_obj)

    z_pelvis = metrics["z_pelvis"]
    z_chest = metrics["z_chest"]
    z_neck = metrics["z_neck"]
    rx, ry = metrics["torso_rx"], metrics["torso_ry"]
    sh_l, wr_l = metrics["sh_l"], metrics["wr_l"]
    sh_r, wr_r = metrics["sh_r"], metrics["wr_r"]
    el = (wr_l - sh_l).normalized()
    er = (wr_r - sh_r).normalized()
    arm_len = (wr_l - sh_l).length
    out_t = metrics["outline_body"] * 0.90

    top_style = spec["top_style"]
    bot_style = spec["bot_style"]
    sleeve_frac = spec.get("sleeve_frac", 0.96)

    # Materials (100% sRGB->Linear converted!)
    mat_top   = make_toon_mat(f"{prefix}_Top", spec["top_rgb"], roughness=spec.get("top_rough", 0.82), coat=spec.get("top_coat", 0.0))
    mat_trim  = make_toon_mat(f"{prefix}_Trim", spec.get("trim_rgb", tuple(max(0.0, c * 0.84) for c in spec["top_rgb"])), roughness=0.84)
    mat_bot   = make_toon_mat(f"{prefix}_Bot", spec["bot_rgb"], roughness=spec.get("bot_rough", 0.84), coat=spec.get("bot_coat", 0.0))
    mat_inner = make_toon_mat(f"{prefix}_Inner", spec.get("inner_rgb", (0.96, 0.96, 0.98)), roughness=0.76)
    mat_acc   = make_toon_mat(f"{prefix}_Acc", spec.get("accent_rgb", (0.64, 0.11, 0.16)), roughness=0.45, coat=0.22)
    mat_gold  = make_toon_mat(f"{prefix}_Gold", (0.88, 0.72, 0.24), roughness=0.26, metallic=0.85)
    mat_dark  = make_toon_mat(f"{prefix}_DarkBtn", (0.10, 0.10, 0.13), roughness=0.45)

    back_kei_mat = None
    back_kei_box = None
    if spec.get("back_kei_only") and kei_png:
        back_kei_mat = make_back_kei_patch_mat(f"{prefix}_BackKEI", spec["top_rgb"], kei_png, tex_dir)
        # Box strictly on back torso below teardrop hood (z=0.66..1.03, logo ~21cm centered at z=0.845!)
        back_kei_box = (0.66, 1.03, 0.148, 0.295, 0.295, 0.845)

    garments = []
    accessories = []

    # ------------------------------------------------------------------
    # A) WELDED PANTS / JEANS / TROUSERS / JOGGERS (OR FLOWING A-LINE SKIRT)
    # ------------------------------------------------------------------
    if bot_style in ("jeans", "trousers", "chinos", "joggers", "flared_suit_pants"):
        shoe_st = spec["shoe_style"]
        if shoe_st == "allstar_hightop":
            z_hem = 0.184
            r_inf = 0.0085
        elif shoe_st == "boot":
            # Tucked cleanly INSIDE boot shaft (boot r = 0.061m; pant r = 0.055m -> ZERO Z-fighting!)
            z_hem = 0.190
            r_inf = 0.0035
        elif bot_style == "flared_suit_pants":
            z_hem = 0.085
            r_inf = 0.0080
        elif bot_style == "joggers":
            z_hem = 0.118
            r_inf = 0.0085
        else:
            z_hem = 0.116
            r_inf = 0.0075

        z_waist = z_pelvis + 0.085

        def keep_pant_face(f, fc, vc):
            ws = [vc[v.index] for v in f.verts]
            if max(group_sum(d, ("Arm_", "Hand.", "Palm_", "Thumb_", "Index_", "Middle_", "Ring_", "Pinky_")) for d in ws) > 0.15:
                return False
            return (z_hem <= fc.z <= z_waist)

        def shape_pant(v, n):
            inf = r_inf
            if bot_style == "flared_suit_pants" and v.co.z < 0.45:
                t_fl = (0.45 - v.co.z) / (0.45 - z_hem)
                inf += 0.014 * (t_fl ** 1.4)
            elif bot_style == "joggers" and v.co.z < 0.24:
                t_jg = (0.24 - v.co.z) / (0.24 - z_hem)
                inf *= (1.0 - 0.55 * t_jg)
            v.co += n * inf

        pg, po = extract_welded_garment(
            body_obj, v_cache, arm_obj, f"Cloth_Pants_{prefix}",
            keep_pant_face, shape_pant, mat_bot, outline_mat, out_t, solidify_t=0.004
        )
        garments.extend([pg, po])

    elif bot_style in ("pleated_skirt", "midi_skirt", "party_gown_skirt"):
        z_hem = 0.38 if bot_style == "pleated_skirt" else (0.28 if bot_style == "midi_skirt" else 0.20)
        z_w = z_pelvis + 0.090
        flx = rx * (1.62 if bot_style != "party_gown_skirt" else 1.88)
        fly = ry * (1.58 if bot_style != "party_gown_skirt" else 1.84)
        sk_prof = []
        for i in range(18):
            t = i / 17.0
            z = z_hem + (z_w - z_hem) * t
            k = (1.0 - t) ** 1.22
            sk_prof.append((rx * 1.12 * (1.0 - k) + flx * k, ry * 1.12 * (1.0 - k) + fly * k, z, 0.0))
        sk = make_revolved_mesh(f"Cloth_Skirt_{prefix}", sk_prof, segs_u=38, mat=mat_bot, cap_bot=False, cap_top=True)
        accessories.extend([sk, make_1to1_outline_from_obj(sk, outline_mat, out_t)])
        if bot_style == "party_gown_skirt":
            sash = make_revolved_mesh(
                f"Cloth_Torso_Sash_{prefix}",
                [(rx * 1.16, ry * 1.16, z_w - 0.014, 0.0), (rx * 1.16, ry * 1.16, z_w + 0.022, 0.0)],
                segs_u=34, mat=mat_acc
            )
            accessories.append(sash)

    # ------------------------------------------------------------------
    # B) WELDED TOP + SHOULDERS + SLEEVES (EXTRACTED 1:1 FROM V4.2 BASE_BODY!)
    # ------------------------------------------------------------------
    z_top_bot = z_pelvis - (0.042 if top_style in ("hoodie", "suit_blazer", "trench_coat") else 0.005)
    if top_style == "cropped_hoodie":
        z_top_bot = z_pelvis + 0.072
    elif top_style == "evening_bodice":
        z_top_bot = z_pelvis + 0.045
    z_top_hi = z_chest + (0.022 if top_style != "evening_bodice" else -0.055)

    def keep_top_face(f, fc, vc):
        ws = [vc[v.index] for v in f.verts]
        # Reject fingers & palm past the wrist crease, while letting long sleeves reach the ACTUAL wrist!
        if max(group_sum(d, ("Palm_", "Thumb_", "Index_", "Middle_", "Ring_", "Pinky_")) for d in ws) > 0.06:
            return False
        if max(group_sum(d, ("Neck", "Head")) for d in ws) > 0.45 or fc.z > z_top_hi:
            return False
        w_al = sum(group_sum(d, ("Arm_01.L", "Arm_02.L", "Arm_03.L", "Arm_04.L", "Arm_05.L", "Arm_06.L", "Hand.L")) for d in ws) / len(ws)
        w_ar = sum(group_sum(d, ("Arm_01.R", "Arm_02.R", "Arm_03.R", "Arm_04.R", "Arm_05.R", "Arm_06.R", "Hand.R")) for d in ws) / len(ws)
        if w_al > 0.36 or w_ar > 0.36:
            if sleeve_frac <= 0.05:
                return False
            is_left = (fc.x >= 0.0)
            if sleeve_frac >= 0.85:
                d_wr = (fc - wr_l).dot(el) if is_left else (fc - wr_r).dot(er)
                return d_wr <= 0.004  # Reaches right to the exact wrist joint!
            t_a = ((fc - sh_l).dot(el) if is_left else (fc - sh_r).dot(er)) / max(arm_len, 1e-4)
            return t_a <= sleeve_frac
        if max(group_sum(d, ("Leg_", "Foot.")) for d in ws) > 0.35:
            return False
        return fc.z >= z_top_bot

    top_inf_base = 0.0165 if top_style in ("hoodie", "cropped_hoodie", "bomber_jacket", "trench_coat") else 0.0125

    def sleeve_inf_at(co):
        t_w = max(0.0, min(1.0, (z_chest - co.z) / 0.48))
        return top_inf_base * (1.0 - 0.34 * t_w)

    def shape_top(v, n):
        inf = top_inf_base
        if abs(v.co.x) > rx * 1.04:
            inf = sleeve_inf_at(v.co)
        elif top_style == "party_suit_blazer":
            t_z = max(0.0, min(1.0, (v.co.z - z_top_bot) / max(z_top_hi - z_top_bot, 0.1)))
            inf -= 0.005 * math.exp(-((t_z - 0.35) / 0.22) ** 2)
        elif top_style == "hoodie":
            t_z = max(0.0, min(1.0, (v.co.z - z_top_bot) / max(z_top_hi - z_top_bot, 0.1)))
            inf += 0.0035 * math.sin(t_z * math.pi)
        v.co += n * inf

    tg, to = extract_welded_garment(
        body_obj, v_cache, arm_obj, f"Cloth_Top_{prefix}",
        keep_top_face, shape_top, mat_top, outline_mat, out_t,
        solidify_t=0.0045, back_kei_mat=back_kei_mat, back_kei_box=back_kei_box
    )
    garments.extend([tg, to])

    # Welded Sleeve Ending Cuffs (1:1 V4.2 weights + crisp #2B164A outline on EVERY sleeved outfit!)
    if sleeve_frac > 0.05:
        cuff_mat = mat_trim
        if top_style == "party_suit_blazer":
            cuff_mat = make_toon_mat(f"{prefix}_SatinCuff", spec.get("lapel_rgb", spec["top_rgb"]), roughness=0.34, coat=0.35)
        elif top_style == "suit_blazer":
            cuff_mat = mat_trim

        if sleeve_frac >= 0.85:
            cuff_lo, cuff_hi = -0.044, 0.006  # 5.0cm cuff right at the wrist ending!
            def keep_cuff_face(f, fc, vc):
                ws = [vc[v.index] for v in f.verts]
                if max(group_sum(d, ("Palm_", "Thumb_", "Index_", "Middle_", "Ring_", "Pinky_")) for d in ws) > 0.06:
                    return False
                w_arm = sum(group_sum(d, ("Arm_04.L", "Arm_05.L", "Arm_06.L", "Hand.L", "Arm_04.R", "Arm_05.R", "Arm_06.R", "Hand.R")) for d in ws) / len(ws)
                if w_arm < 0.40:
                    return False
                d_wr = (fc - wr_l).dot(el) if fc.x >= 0.0 else (fc - wr_r).dot(er)
                return (cuff_lo <= d_wr <= cuff_hi)

            def shape_cuff(v, n):
                d_wr = (v.co - wr_l).dot(el) if v.co.x >= 0.0 else (v.co - wr_r).dot(er)
                u_c = max(0.0, min(1.0, (d_wr - cuff_lo) / (cuff_hi - cuff_lo)))
                # Smooth proud cartoon cuff band that gently rounds at both rims!
                bump = 0.0044 - 0.0018 * ((2.0 * u_c - 1.0) ** 2)
                v.co += n * (sleeve_inf_at(v.co) + bump)
        else:
            # Short-sleeve cuff band right at the short-sleeve ending (e.g. Polo)
            c_t0, c_t1 = sleeve_frac - 0.095, sleeve_frac + 0.005
            def keep_cuff_face(f, fc, vc):
                ws = [vc[v.index] for v in f.verts]
                w_arm = sum(group_sum(d, ("Arm_01.L", "Arm_02.L", "Arm_03.L", "Arm_04.L", "Arm_01.R", "Arm_02.R", "Arm_03.R", "Arm_04.R")) for d in ws) / len(ws)
                if w_arm < 0.45:
                    return False
                t_a = ((fc - sh_l).dot(el) if fc.x >= 0.0 else (fc - sh_r).dot(er)) / max(arm_len, 1e-4)
                return (c_t0 <= t_a <= c_t1)

            def shape_cuff(v, n):
                t_a = ((v.co - sh_l).dot(el) if v.co.x >= 0.0 else (v.co - sh_r).dot(er)) / max(arm_len, 1e-4)
                u_c = max(0.0, min(1.0, (t_a - c_t0) / (c_t1 - c_t0)))
                bump = 0.0038 - 0.0015 * ((2.0 * u_c - 1.0) ** 2)
                v.co += n * (sleeve_inf_at(v.co) + bump)

        cg, co = extract_welded_garment(
            body_obj, v_cache, arm_obj, f"Cloth_Cuffs_{prefix}",
            keep_cuff_face, shape_cuff, cuff_mat, outline_mat, out_t * 0.86,
            solidify_t=0.0040
        )
        garments.extend([cg, co])

    # ------------------------------------------------------------------
    # C) CLEAN GARMENT DETAILS (HOOD, POCKET, V-NECK LAPELS, TRENCH SKIRT)
    # ------------------------------------------------------------------
    rx_s, ry_s = rx + top_inf_base, ry + top_inf_base

    if top_style in ("hoodie", "cropped_hoodie"):
        hood = make_plump_hood(f"Cloth_Chest_Hood_{prefix}", z_chest, rx, ry, mat_top)
        pkt = make_curved_pocket(f"Cloth_Torso_Pkt_{prefix}", rx_s, ry_s, z_top_bot + 0.045, z_top_bot + 0.165, mat_trim)
        str_mat = make_toon_mat(f"{prefix}_Drawstring", (0.96, 0.96, 0.98), roughness=0.70)
        for ds in (-1.0, 1.0):
            d_obj = make_smooth_tube(
                f"Cloth_Chest_Str_{int(ds+2)}_{prefix}",
                Vector((ds * 0.032, -(ry_s * 0.95), z_chest - 0.002)),
                Vector((ds * 0.035, -(ry_s * 1.02), z_chest - 0.125)),
                0.0055, 0.0055, rings_len=6, segs_u=12, mat=str_mat
            )
            accessories.extend([d_obj, make_1to1_outline_from_obj(d_obj, outline_mat, 0.0022)])
        accessories.extend([
            hood, make_1to1_outline_from_obj(hood, outline_mat, out_t * 0.88),
            pkt, make_1to1_outline_from_obj(pkt, outline_mat, out_t * 0.62),
        ])

    elif top_style in ("suit_blazer", "party_suit_blazer", "denim_jacket", "bomber_jacket", "trench_coat"):
        z_vb = z_chest - (0.21 if top_style in ("suit_blazer", "party_suit_blazer", "trench_coat") else 0.18)
        z_vt = z_chest + 0.008
        plast = make_smooth_vneck_plastron(
            f"Cloth_Chest_VShirt_{prefix}", rx_s, ry_s, z_vb, z_vt, mat_inner,
            max_ang_deg=(24.0 if top_style != "bomber_jacket" else 18.0), thick=0.0055
        )
        accessories.append(plast)

        if top_style in ("suit_blazer", "party_suit_blazer", "denim_jacket", "trench_coat"):
            lmat = make_toon_mat(f"{prefix}_Lapel", spec.get("lapel_rgb", spec["top_rgb"]),
                                 roughness=0.34, coat=0.35) if top_style == "party_suit_blazer" else mat_trim
            for ls in (-1.0, 1.0):
                lap = make_tailored_lapel(f"Cloth_Chest_Lapel_{int(ls+2)}_{prefix}", ls, rx_s, ry_s, z_vb - 0.010, z_vt, lmat)
                accessories.extend([lap, make_1to1_outline_from_obj(lap, outline_mat, out_t * 0.50)])

        if top_style == "suit_blazer":
            tk = make_pill_box(f"Cloth_Chest_TieKnot_{prefix}", Vector((0, -(ry_s * 0.96), z_chest - 0.012)), (0.014, 0.009, 0.013), mat_acc, bevel_w=0.003)
            tb = make_pill_box(f"Cloth_Chest_TieBlade_{prefix}", Vector((0, -(ry_s * 1.04), z_chest - 0.105)), (0.018, 0.006, 0.088), mat_acc, bevel_w=0.003)
            accessories.extend([tk, tb])

        bmat = mat_gold if top_style in ("party_suit_blazer", "trench_coat") else mat_dark
        for bz in (z_vb - 0.045, z_vb - 0.115):
            if bz > z_top_bot + 0.03:
                accessories.append(make_pill_box(f"Cloth_Torso_Btn_{int(bz*100)}", Vector((0.018, -(ry_s + 0.004), bz)), (0.0075, 0.005, 0.0075), bmat, bevel_w=0.002))

        if top_style == "trench_coat":
            # Flowing lower trench coat skirt from waist down to knee (z=0.38m)
            tc_prof = []
            for i in range(12):
                t = i / 11.0
                z = 0.38 + (z_pelvis + 0.03 - 0.38) * t
                k = (1.0 - t) ** 1.25
                tc_prof.append((rx_s * (1.00 * (1.0 - k) + 1.36 * k), ry_s * (1.00 * (1.0 - k) + 1.34 * k), z, 0.0))
            tcs = make_revolved_mesh(f"Cloth_Skirt_Trench_{prefix}", tc_prof, segs_u=36, mat=mat_top)
            accessories.extend([tcs, make_1to1_outline_from_obj(tcs, outline_mat, out_t)])

    elif top_style == "knit_turtleneck":
        tn = make_revolved_mesh(
            f"Cloth_Chest_TNeck_{prefix}",
            [(rx * 0.44, ry * 0.44, z_chest - 0.005, 0.0), (rx * 0.42, ry * 0.42, z_neck + 0.025, 0.0)],
            segs_u=24, mat=mat_trim
        )
        accessories.extend([tn, make_1to1_outline_from_obj(tn, outline_mat, out_t * 0.70)])

    # ------------------------------------------------------------------
    # D) SHOES PAIR + TRIM COVERED BASE_BODY SKIN + SKIN ACCESSORIES
    # ------------------------------------------------------------------
    accessories.extend(build_shoe_pair(
        prefix, spec["shoe_style"], metrics,
        spec["shoe_rgb"], spec.get("shoe_accent_rgb", (0.96, 0.96, 0.98)), outline_mat
    ))
    skin_accessories(accessories, arm_obj)
    new_body_out = trim_base_body_and_rebuild_outline(body_obj, old_outline, v_cache, arm_obj, metrics, spec, outline_mat)
    return garments + accessories + [body_obj, new_body_out]

# ==============================================================================
# 7. FULL OUTFIT CATALOGS (DEFAULT HERO V4 + 8 MALE + 8 FEMALE — TRUE sRGB!)
# ==============================================================================
HERO_DEFAULT_V4 = {
    "id": "hero_main_v4",
    "label": "Default Hero V4 (Olive Green Back-KEI Hoodie + Charcoal Jeans + Sneakers)",
    "top_style": "hoodie",
    "top_rgb": (0.24, 0.37, 0.27),      # Olive Green Street Hoodie (exact m_02_street_hoodie!)
    "trim_rgb": (0.18, 0.29, 0.21),     # Dark Olive Pocket & Wrist Cuffs!
    "back_kei_only": True,              # BACKSIDE KEI LOGO EMBEDDED!
    "sleeve_frac": 1.00,                # Full wrist-length cuffed sleeves!
    "bot_style": "jeans",
    "bot_rgb": (0.17, 0.19, 0.23),      # Charcoal Jeans!
    "shoe_style": "sneaker",            # White Sneakers w/ Olive Green Laces!
    "shoe_rgb": (0.94, 0.95, 0.97),
    "shoe_accent_rgb": (0.24, 0.37, 0.27),
}

MALE_OUTFITS = [
    {   # 1) TAILORED MALE DRESS SUIT
        "id": "m_01_dress_suit", "label": "Male Dress Suit",
        "top_style": "suit_blazer", "top_rgb": (0.15, 0.17, 0.24), "trim_rgb": (0.11, 0.13, 0.19),
        "inner_rgb": (0.97, 0.97, 0.99), "accent_rgb": (0.72, 0.12, 0.18), "sleeve_frac": 1.00,
        "bot_style": "trousers", "bot_rgb": (0.15, 0.17, 0.24),
        "shoe_style": "dress_oxford", "shoe_rgb": (0.06, 0.06, 0.08),
    },
    {   # 2) HEATHER GREY HOODIE + NAVY JEANS + BLACK & WHITE HIGH-TOP ALL-STARS
        "id": "m_02_grey_allstar", "label": "Grey Hoodie & Navy Jeans",
        "top_style": "hoodie", "top_rgb": (0.58, 0.60, 0.64), "trim_rgb": (0.49, 0.51, 0.55), "sleeve_frac": 1.00,
        "bot_style": "jeans", "bot_rgb": (0.13, 0.22, 0.40),
        "shoe_style": "allstar_hightop", "shoe_rgb": (0.07, 0.07, 0.09), "shoe_accent_rgb": (0.96, 0.96, 0.98),
    },
    {   # 3) NAVY BOMBER + KHAKI CHINOS + BOOTS
        "id": "m_03_bomber_chinos", "label": "Navy Bomber & Chinos",
        "top_style": "bomber_jacket", "top_rgb": (0.16, 0.25, 0.42), "trim_rgb": (0.11, 0.18, 0.32),
        "inner_rgb": (0.96, 0.96, 0.98), "sleeve_frac": 1.00,
        "bot_style": "chinos", "bot_rgb": (0.72, 0.62, 0.46),
        "shoe_style": "boot", "shoe_rgb": (0.34, 0.20, 0.12),
    },
    {   # 4) DENIM JACKET + BLACK JEANS + BURGUNDY ALL-STARS
        "id": "m_04_denim_trucker", "label": "Denim Jacket & Black Jeans",
        "top_style": "denim_jacket", "top_rgb": (0.24, 0.41, 0.65), "trim_rgb": (0.19, 0.33, 0.54),
        "inner_rgb": (0.92, 0.92, 0.94), "sleeve_frac": 1.00,
        "bot_style": "jeans", "bot_rgb": (0.12, 0.12, 0.15),
        "shoe_style": "allstar_hightop", "shoe_rgb": (0.56, 0.11, 0.17), "shoe_accent_rgb": (0.96, 0.96, 0.98),
    },
    {   # 5) SKY OXFORD SHIRT + NAVY CHINOS + LOAFERS
        "id": "m_05_oxford_smart", "label": "Sky Oxford & Loafers",
        "top_style": "oxford_shirt", "top_rgb": (0.58, 0.77, 0.94), "trim_rgb": (0.48, 0.68, 0.86), "sleeve_frac": 1.00,
        "bot_style": "chinos", "bot_rgb": (0.15, 0.22, 0.36),
        "shoe_style": "loafer", "shoe_rgb": (0.46, 0.27, 0.14),
    },
    {   # 6) CREAM KNIT TURTLENECK + ESPRESSO TROUSERS + BOOTS
        "id": "m_06_knit_winter", "label": "Cream Knit & Trousers",
        "top_style": "knit_turtleneck", "top_rgb": (0.90, 0.86, 0.78), "trim_rgb": (0.82, 0.78, 0.70), "sleeve_frac": 1.00,
        "bot_style": "trousers", "bot_rgb": (0.27, 0.21, 0.18),
        "shoe_style": "boot", "shoe_rgb": (0.17, 0.12, 0.10),
    },
    {   # 7) COBALT ATHLETIC PULLOVER + CHARCOAL JOGGERS + SNEAKERS
        "id": "m_07_athletic_track", "label": "Cobalt Tracksuit",
        "top_style": "athleisure", "top_rgb": (0.18, 0.40, 0.76), "trim_rgb": (0.94, 0.95, 0.98), "sleeve_frac": 1.00,
        "bot_style": "joggers", "bot_rgb": (0.16, 0.19, 0.26),
        "shoe_style": "sneaker", "shoe_rgb": (0.18, 0.40, 0.76), "shoe_accent_rgb": (0.96, 0.96, 0.98),
    },
    {   # 8) TERRACOTTA SHORT-SLEEVE POLO + STONE CHINOS + WHITE SNEAKERS
        "id": "m_08_casual_polo", "label": "Terracotta Polo & Chinos",
        "top_style": "polo_shirt", "top_rgb": (0.78, 0.35, 0.25), "trim_rgb": (0.64, 0.28, 0.20), "sleeve_frac": 0.44,
        "bot_style": "chinos", "bot_rgb": (0.80, 0.77, 0.70),
        "shoe_style": "sneaker", "shoe_rgb": (0.95, 0.95, 0.97), "shoe_accent_rgb": (0.78, 0.35, 0.25),
    },
]

FEMALE_OUTFITS = [
    {   # 1) FEMALE PARTY DRESS SUIT (DEEP CRIMSON TAILORED BLAZER + DARK SATIN LAPELS + FLARED PANTS + PUMPS)
        "id": "f_01_party_dress_suit", "label": "Female Party Dress Suit",
        "top_style": "party_suit_blazer", "top_rgb": (0.66, 0.10, 0.20), "lapel_rgb": (0.18, 0.05, 0.10),
        "inner_rgb": (0.97, 0.92, 0.84), "top_rough": 0.42, "top_coat": 0.32, "sleeve_frac": 1.00,
        "bot_style": "flared_suit_pants", "bot_rgb": (0.66, 0.10, 0.20), "bot_rough": 0.44, "bot_coat": 0.25,
        "shoe_style": "party_heel", "shoe_rgb": (0.10, 0.08, 0.12),
    },
    {   # 2) SLEEVELESS MIDNIGHT SATIN PARTY DRESS (SHOWS WELDED V4.2 SHOULDERS!)
        "id": "f_02_cocktail_party_dress", "label": "Midnight Party Dress",
        "top_style": "evening_bodice", "top_rgb": (0.12, 0.20, 0.46), "accent_rgb": (0.90, 0.74, 0.28),
        "top_rough": 0.38, "top_coat": 0.38, "sleeve_frac": 0.0,
        "bot_style": "party_gown_skirt", "bot_rgb": (0.12, 0.20, 0.46), "bot_rough": 0.38, "bot_coat": 0.38,
        "shoe_style": "party_heel", "shoe_rgb": (0.88, 0.72, 0.28),
    },
    {   # 3) LAVENDER CROPPED HOODIE + BLUE JEANS + SNEAKERS
        "id": "f_03_lavender_hoodie_jeans", "label": "Lavender Hoodie & Jeans",
        "top_style": "cropped_hoodie", "top_rgb": (0.68, 0.56, 0.88), "trim_rgb": (0.58, 0.46, 0.78), "sleeve_frac": 1.00,
        "bot_style": "jeans", "bot_rgb": (0.20, 0.36, 0.62),
        "shoe_style": "sneaker", "shoe_rgb": (0.95, 0.94, 0.98), "shoe_accent_rgb": (0.68, 0.56, 0.88),
    },
    {   # 4) PARISIAN CAMEL TRENCH COAT + BLACK TROUSERS + BOOTS
        "id": "f_04_camel_trench", "label": "Camel Trench & Boots",
        "top_style": "trench_coat", "top_rgb": (0.76, 0.58, 0.38), "trim_rgb": (0.64, 0.47, 0.30),
        "inner_rgb": (0.96, 0.94, 0.89), "sleeve_frac": 1.00,
        "bot_style": "trousers", "bot_rgb": (0.11, 0.11, 0.14),
        "shoe_style": "boot", "shoe_rgb": (0.20, 0.12, 0.09),
    },
    {   # 5) DENIM JACKET + CORAL-ROSE MIDI DRESS + WHITE ALL-STARS
        "id": "f_05_denim_sundress", "label": "Denim Jacket & Rose Dress",
        "top_style": "denim_jacket", "top_rgb": (0.24, 0.42, 0.68), "trim_rgb": (0.18, 0.34, 0.58),
        "inner_rgb": (0.90, 0.44, 0.52), "sleeve_frac": 1.00,
        "bot_style": "midi_skirt", "bot_rgb": (0.90, 0.44, 0.52),
        "shoe_style": "allstar_hightop", "shoe_rgb": (0.94, 0.95, 0.97), "shoe_accent_rgb": (0.10, 0.10, 0.14),
    },
    {   # 6) IVORY SILK BLOUSE + NAVY PLEATED SKIRT + LOAFERS
        "id": "f_06_office_blouse_skirt", "label": "Ivory Blouse & Navy Skirt",
        "top_style": "oxford_shirt", "top_rgb": (0.96, 0.94, 0.89), "trim_rgb": (0.89, 0.87, 0.81), "sleeve_frac": 1.00,
        "bot_style": "pleated_skirt", "bot_rgb": (0.14, 0.21, 0.38),
        "shoe_style": "loafer", "shoe_rgb": (0.14, 0.12, 0.13),
    },
    {   # 7) DUSTY-ROSE KNIT TURTLENECK + NAVY JEANS + CHESTNUT BOOTS
        "id": "f_07_rose_knit_jeans", "label": "Rose Knit & Navy Jeans",
        "top_style": "knit_turtleneck", "top_rgb": (0.84, 0.48, 0.55), "trim_rgb": (0.72, 0.39, 0.46), "sleeve_frac": 1.00,
        "bot_style": "jeans", "bot_rgb": (0.13, 0.22, 0.40),
        "shoe_style": "boot", "shoe_rgb": (0.50, 0.32, 0.20),
    },
    {   # 8) MINT ATHLEISURE PULLOVER + CHARCOAL JOGGERS + SNEAKERS
        "id": "f_08_mint_athleisure", "label": "Mint Athleisure Set",
        "top_style": "athleisure", "top_rgb": (0.26, 0.72, 0.65), "trim_rgb": (0.20, 0.58, 0.52), "sleeve_frac": 1.00,
        "bot_style": "joggers", "bot_rgb": (0.18, 0.20, 0.25),
        "shoe_style": "sneaker", "shoe_rgb": (0.95, 0.97, 0.97), "shoe_accent_rgb": (0.26, 0.72, 0.65),
    },
]

# ==============================================================================
# 8. METRICS, DEFORMED-FRAME SPIKE AUDIT & EXPORT PIPELINE
# ==============================================================================
def extract_metrics_v4(arm_obj):
    bs, mw = arm_obj.data.bones, arm_obj.matrix_world
    def bh(n): return mw @ bs[n].head_local
    def bt(n): return mw @ bs[n].tail_local
    zn, zt = bh("Head").z, bt("Head").z
    hr = 0.5 * (zt - zn)
    return {
        "z_pelvis": bh("Pelvis").z + 0.03,
        "z_chest": bh("Neck").z,
        "z_neck": zn, "z_head_top": zt, "head_r": hr,
        "torso_rx": 0.148, "torso_ry": 0.112,
        "sh_l": bh("Arm_01.L"), "sh_r": bh("Arm_01.R"),
        "wr_l": bh("Hand.L"),   "wr_r": bh("Hand.R"),
        "hp_l": bh("Leg_01.L"), "hp_r": bh("Leg_01.R"),
        "an_l": bh("Foot.L"),   "an_r": bh("Foot.R"),
        "arm_r": 0.040, "leg_r": 0.052,
        "outline_body": hr * 0.030,
    }

def audit_outfit_frames(label, objs, arm_obj):
    rest_edges = {}
    for o in objs:
        if o.type != 'MESH' or len(o.data.vertices) == 0:
            continue
        vs = o.data.vertices
        rest_edges[o.name] = [(vs[e.vertices[0]].co - vs[e.vertices[1]].co).length for e in o.data.edges]

    deps = bpy.context.evaluated_depsgraph_get()
    for fr in (1, 32, 64):
        bpy.context.scene.frame_set(fr)
        deps.update()
        for o in objs:
            if o.name not in rest_edges:
                continue
            eo = o.evaluated_get(deps)
            em = eo.to_mesh()
            r_lens = rest_edges[o.name]
            evs = em.vertices
            if len(em.edges) == len(r_lens):
                max_stretch = max(
                    ((evs[e.vertices[0]].co - evs[e.vertices[1]].co).length - r_lens[i] for i, e in enumerate(em.edges)),
                    default=0.0,
                )
            else:
                max_stretch = max(
                    ((evs[e.vertices[0]].co - evs[e.vertices[1]].co).length for e in em.edges),
                    default=0.0,
                ) - max(r_lens, default=0.0)
            eo.to_mesh_clear()
            assert max_stretch < 0.045, f"[{label}] SPIKE in {o.name} F{fr}: stretch={max_stretch:.4f}m"
        if fr in (32, 64):
            a_ev = arm_obj.evaluated_get(deps)
            hl_y = (a_ev.matrix_world @ a_ev.pose.bones["Hand.L"].head).y
            hr_y = (a_ev.matrix_world @ a_ev.pose.bones["Hand.R"].head).y
            assert hl_y < -0.06 and hr_y < -0.06, f"[{label}] Backward hand F{fr}: L={hl_y:.3f}, R={hr_y:.3f}"
    bpy.context.scene.frame_set(1)

def dress_and_export_v4(base_blend, spec, out_dir, tex_dir, kei_png=None, cowlick_blend=None):
    bpy.ops.wm.open_mainfile(filepath=base_blend)
    bpy.context.scene.frame_set(1)
    arm_obj = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    body_obj = bpy.data.objects["Base_Body"]
    old_outline = bpy.data.objects.get("Base_Body_Outline")
    metrics = extract_metrics_v4(arm_obj)

    skin_mat = bpy.data.materials.get("Stryga_PureWhite_Skin_v4") or body_obj.active_material
    outline_mat = bpy.data.materials.get("Stryga_Ink_Outline_2B164A")
    if outline_mat is None:
        outline_mat = make_toon_mat("Stryga_Ink_Outline_2B164A", (0.169, 0.086, 0.290), roughness=1.0, specular=0.0)
        outline_mat.use_backface_culling = True

    if cowlick_blend:
        attach_cowlick_to_head(cowlick_blend, arm_obj, skin_mat, outline_mat)

    built_objs = build_outfit_v4(body_obj, old_outline, arm_obj, metrics, spec, tex_dir, outline_mat, kei_png=kei_png)
    audit_outfit_frames(spec["id"], built_objs, arm_obj)

    bpy.context.scene.frame_set(1)
    b_out = os.path.join(out_dir, f"{spec['id']}.blend")
    g_out = os.path.join(out_dir, f"{spec['id']}.glb")
    bpy.ops.wm.save_as_mainfile(filepath=b_out)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=g_out, export_format='GLB', use_selection=True,
        export_animations=True, export_skins=True, export_def_bones=True,
        export_bake_animation=True, export_force_sampling=True, export_apply=False,
    )
    slog(f"[PASS & EXPORTED] {spec['id']}.glb ({os.path.getsize(g_out)/1024/1024:.2f} MB)")
    return b_out, g_out

# ==============================================================================
# 9. FULL HEAD-TO-TOE QA STUDIO RENDERS (ZERO CROPPING!)
# ==============================================================================
def setup_studio(rx, ry):
    clear_scene()
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT', 'BLENDER_WORKBENCH'):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    sc.view_settings.view_transform = 'Standard'
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.82, 0.86, 0.92, 1.0)
    w.node_tree.nodes["Background"].inputs[1].default_value = 1.15
    s1 = bpy.data.objects.new("S1", bpy.data.lights.new("S1", 'SUN'))
    s1.data.energy = 2.4
    s1.rotation_euler = (math.radians(46), math.radians(16), math.radians(-26))
    bpy.context.collection.objects.link(s1)
    s2 = bpy.data.objects.new("S2", bpy.data.lights.new("S2", 'SUN'))
    s2.data.energy = 1.0
    s2.rotation_euler = (math.radians(55), math.radians(-18), math.radians(150))
    bpy.context.collection.objects.link(s2)
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, -0.002))
    fm = bpy.data.materials.new("F")
    fm.use_nodes = True
    fm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.89, 0.91, 0.95, 1.0)
    bpy.context.active_object.data.materials.append(fm)
    return sc

def append_at(bp, loc, yaw=0.0, keep_anim=False):
    with bpy.data.libraries.load(bp, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    for o in objs:
        bpy.context.collection.objects.link(o)
    for o in objs:
        if o.type == 'ARMATURE':
            if not keep_anim and o.animation_data:
                o.animation_data.action = None
            o.location = Vector(loc)
            o.rotation_euler = (0, 0, math.radians(yaw))
    return objs

def render_hero_qa(hero_blend, out_png):
    sc = setup_studio(2000, 1000)
    append_at(hero_blend, (-1.40, 0, 0), yaw=0,   keep_anim=False)   # Front (Zero logo on chest/sleeves!)
    append_at(hero_blend, (-0.47, 0, 0), yaw=-24, keep_anim=False)   # 3/4 Turn
    append_at(hero_blend, (+0.47, 0, 0), yaw=180, keep_anim=False)   # Back (Crisp KEI Logo ONLY!)
    append_at(hero_blend, (+1.40, 0, 0), yaw=-22, keep_anim=True)    # Forward Wave (Frame 32!)
    sc.frame_set(32)
    bpy.context.view_layer.update()
    cam = bpy.data.objects.new("C", bpy.data.cameras.new("C"))
    cam.data.lens = 46
    cam.location = (0, -5.2, 0.94)
    cam.rotation_euler = (math.radians(89.0), 0, 0)
    bpy.context.collection.objects.link(cam)
    sc.camera = cam
    sc.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDERED] {os.path.basename(out_png)}")

def render_catalog_8(blends, out_png):
    sc = setup_studio(2000, 1300)
    xs = [-1.50, -0.50, +0.50, +1.50]
    for idx, bp in enumerate(blends):
        row, col = idx // 4, idx % 4
        z_off = 2.08 if row == 0 else 0.0
        append_at(bp, (xs[col], 0.0, z_off), yaw=-12, keep_anim=(idx % 2 == 1))
        if row == 0:
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(xs[col], 0.0, z_off - 0.02))
            bpy.context.active_object.scale = (0.86, 0.65, 0.03)
    sc.frame_set(32)
    bpy.context.view_layer.update()
    cam = bpy.data.objects.new("CatCam", bpy.data.cameras.new("CatCam"))
    cam.data.lens = 48
    cam.location = (0.0, -9.2, 1.98)
    cam.rotation_euler = (math.radians(90.0), 0, 0)
    bpy.context.collection.objects.link(cam)
    sc.camera = cam
    sc.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDERED] {os.path.basename(out_png)}")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    male_v4, female_v4, hero_src_glb, kei_png, out_dir = argv[0], argv[1], argv[2], argv[3], argv[4]
    os.makedirs(out_dir, exist_ok=True)
    tex_dir = os.path.join(out_dir, "_textures")
    cowlick_b = os.path.join(out_dir, "_hero_cowlick.blend")
    extract_hero_cowlick_blend(hero_src_glb, cowlick_b)

    # 1) Default Main Character (hero_main_v4)
    hero_b, _ = dress_and_export_v4(male_v4, HERO_DEFAULT_V4, out_dir, tex_dir, kei_png=kei_png, cowlick_blend=cowlick_b)
    render_hero_qa(hero_b, os.path.join(out_dir, "hero_main_v4_qa.png"))

    # 2) All 8 Male Outfits
    m_blends = [dress_and_export_v4(male_v4, sp, out_dir, tex_dir)[0] for sp in MALE_OUTFITS]
    render_catalog_8(m_blends, os.path.join(out_dir, "male_outfits_v4_catalog.png"))

    # 3) All 8 Female Outfits
    f_blends = [dress_and_export_v4(female_v4, sp, out_dir, tex_dir)[0] for sp in FEMALE_OUTFITS]
    render_catalog_8(f_blends, os.path.join(out_dir, "female_outfits_v4_catalog.png"))

    with open(os.path.join(out_dir, "outfit_v4_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
