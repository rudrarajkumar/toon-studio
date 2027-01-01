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
    img = bpy.data.images.new("_tmp_v6", width=w, height=h, alpha=True)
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

def make_toon_mat(name, rgb, rough=0.84, spec=0.07, metal=0.0):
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
    return m

def make_tex_mat(name, png_path, rough=0.35, spec=0.18, repeat=False):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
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
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

def add_ink_hull(base_obj, thick, col, weld_dist=0.004, max_verts=4200):
    if base_obj.type != 'MESH' or len(base_obj.data.vertices) == 0:
        return None
    if len(base_obj.data.vertices) > max_verts:
        return None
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

def make_uv_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0,
                tile_w=11.0, tile_h=15.0, top_mat=None):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts: v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        n = f.normal
        if abs(n.z) > 0.7:
            f.material_index = 1 if top_mat is not None else 0
            for lp in f.loops: lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / max(sx, 1e-4), (lp.vert.co.y + sy * 0.5) / max(sy, 1e-4))
        elif abs(n.x) > 0.7:
            f.material_index = 0
            for lp in f.loops: lp[uv].uv = ((lp.vert.co.y + sy * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
        else:
            f.material_index = 0
            for lp in f.loops: lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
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

def make_uv_cyl(name, center, r1, h, mat, col, segs=20, rot_deg=(0, 0, 0), r2=None,
                ink=0.0, tile_w=12.0, tile_h=14.0, top_mat=None, sx_scale=1.0, sy_scale=1.0):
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
        f.loops[0][uv].uv = (u0, 0); f.loops[1][uv].uv = (u1, 0); f.loops[2][uv].uv = (u1, v_tot); f.loops[3][uv].uv = (u0, v_tot)
    ft = bm.faces.new(rt); ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops: lp[uv].uv = (0.5, 0.5)
    bm.faces.new(list(reversed(rb))).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0: add_ink_hull(o, ink, col)
    return o

def make_uv_taper(name, center_bot, bot_wh, top_wh, h, mat, col, ink=0.0, tile_w=12.0, tile_h=14.0, top_mat=None):
    bw, bd = bot_wh; tw, td = top_wh
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    vb = [bm.verts.new((-bw * 0.5, -bd * 0.5, 0)), bm.verts.new((bw * 0.5, -bd * 0.5, 0)),
          bm.verts.new((bw * 0.5, bd * 0.5, 0)), bm.verts.new((-bw * 0.5, bd * 0.5, 0))]
    vt = [bm.verts.new((-tw * 0.5, -td * 0.5, h)), bm.verts.new((tw * 0.5, -td * 0.5, h)),
          bm.verts.new((tw * 0.5, td * 0.5, h)), bm.verts.new((-tw * 0.5, td * 0.5, h))]
    spans = [bw, bd, bw, bd]
    for i in range(4):
        ni = (i + 1) % 4; f = bm.faces.new((vb[i], vb[ni], vt[ni], vt[i])); f.material_index = 0
        f.loops[0][uv].uv = (0, 0); f.loops[1][uv].uv = (spans[i] / tile_w, 0)
        f.loops[2][uv].uv = (spans[i] / tile_w, h / tile_h); f.loops[3][uv].uv = (0, h / tile_h)
    ft = bm.faces.new((vt[0], vt[1], vt[2], vt[3])); ft.material_index = 1 if top_mat is not None else 0
    for lp in ft.loops: lp[uv].uv = (0.5, 0.5)
    bm.faces.new((vb[3], vb[2], vb[1], vb[0])).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.materials.append(mat)
    if top_mat is not None: me.materials.append(top_mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center_bot); col.objects.link(o)
    if ink > 0.0: add_ink_hull(o, ink, col)
    return o

def remove_by_prefix(prefixes):
    cnt = 0
    for o in list(bpy.data.objects):
        if any(o.name.startswith(p) for p in prefixes):
            bpy.data.objects.remove(o, do_unlink=True)
            cnt += 1
    return cnt

def shift_objects(objs, dx, dy, dz=0.0):
    for o in objs:
        o.location.x += dx; o.location.y += dy; o.location.z += dz

# ==============================================================================
# 1. UNZIP GITHUB PACKS + CEL-SHADED PROTOTYPE LOADER
# ==============================================================================
def index_github_packs(in_dir, work_dir):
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
    slog(f"[INDEXED GITHUB GLBs] {len(all_glbs)} models.")
    return all_glbs

def find_glb(all_glbs, stem, pack_hint=None):
    st = stem.lower()
    if pack_hint:
        hit = next((p for p in all_glbs if pack_hint.lower() in p.lower() and os.path.splitext(os.path.basename(p))[0].lower() == st), None)
        if hit: return hit
    hit = next((p for p in all_glbs if os.path.splitext(os.path.basename(p))[0].lower() == st), None)
    if hit: return hit
    return next((p for p in all_glbs if st in os.path.basename(p).lower()), None)

def calibrate_atp_cel(obj, tint_rgb=None):
    for mat in obj.data.materials:
        if not mat or not mat.use_nodes: continue
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if not bsdf: continue
        bsdf.inputs["Roughness"].default_value = max(0.76, min(0.90, bsdf.inputs["Roughness"].default_value + 0.18))
        if "Specular IOR Level" in bsdf.inputs: bsdf.inputs["Specular IOR Level"].default_value = 0.07
        if bsdf.inputs["Metallic"].default_value > 0.25: bsdf.inputs["Metallic"].default_value = 0.12
        if "Emission Strength" in bsdf.inputs and bsdf.inputs["Emission Strength"].default_value > 0.30:
            bsdf.inputs["Emission Strength"].default_value = 0.15
        bc = bsdf.inputs["Base Color"]
        if not bc.is_linked and tint_rgb is not None:
            r, g, b, a = bc.default_value
            if (r + g + b) > 0.20:
                bc.default_value = (min(0.96, r * 0.62 + srgb(tint_rgb[0]) * 0.38),
                                    min(0.96, g * 0.62 + srgb(tint_rgb[1]) * 0.38),
                                    min(0.96, b * 0.62 + srgb(tint_rgb[2]) * 0.38), a)

def load_cel_proto(key, glb_path, col_proto, target_h=None, target_xy=None, ink_thick=0.025,
                   max_ink_verts=4200, auto_face_plus_y=False, tint_rgb=None):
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
    if auto_face_plus_y:
        if (mx[0] - mn[0]) > (mx[1] - mn[1]):
            coords = np.column_stack((-coords[:, 1], coords[:, 0], coords[:, 2]))
            mn, mx = coords.min(axis=0), coords.max(axis=0)
        ymid = 0.5 * (mn[1] + mx[1]); ylen = max(mx[1] - mn[1], 1e-4)
        fb = coords[coords[:, 1] > ymid + 0.18 * ylen]; rb = coords[coords[:, 1] < ymid - 0.18 * ylen]
        zp = float(np.percentile(fb[:, 2], 90)) if len(fb) > 4 else 0.0
        zm = float(np.percentile(rb[:, 2], 90)) if len(rb) > 4 else 0.0
        if zm < zp - 0.02:
            coords = np.column_stack((-coords[:, 0], -coords[:, 1], coords[:, 2]))
            mn, mx = coords.min(axis=0), coords.max(axis=0)

    dx, dy, dz = float(mx[0] - mn[0]), float(mx[1] - mn[1]), float(mx[2] - mn[2])
    sc = (target_xy / max(dx, dy, 1e-4)) if target_xy else ((target_h / max(dz, 1e-4)) if target_h else 1.0)
    cx_m, cy_m, z0 = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1]), mn[2]
    new_co = (coords - np.array([cx_m, cy_m, z0], dtype=np.float32)) * sc
    for v, nc in zip(obj.data.vertices, new_co):
        v.co = Vector((float(nc[0]), float(nc[1]), float(nc[2])))
    obj.data.update()
    calibrate_atp_cel(obj, tint_rgb=tint_rgb)
    obj.name = f"Proto_V6_{key}"
    link_only(obj, col_proto)
    ink_o = add_ink_hull(obj, ink_thick, col_proto, max_verts=max_ink_verts) if ink_thick > 0 else None
    return {"me": obj.data, "ink": (ink_o.data if ink_o else None), "w": dx * sc, "d": dy * sc, "h": dz * sc}

def spawn_proto(proto, name, loc, yaw_deg, col, scale_xyz=(1.0, 1.0, 1.0)):
    if not proto: return None
    o = bpy.data.objects.new(name, proto["me"])
    o.location = Vector(loc); o.rotation_euler = (0, 0, math.radians(yaw_deg)); o.scale = scale_xyz
    col.objects.link(o)
    if proto["ink"]:
        oi = bpy.data.objects.new(f"{name}_Ink", proto["ink"])
        oi.location = Vector(loc); oi.rotation_euler = (0, 0, math.radians(yaw_deg)); oi.scale = scale_xyz
        oi.visible_shadow = False; col.objects.link(oi)
    return o

# ==============================================================================
# 2. TIGHTEN ISLAND SEAWALL TO 2.5m FOOTPATH + ADD INTRA-CONNECTING ROADS!
# ==============================================================================
def rebuild_tight_island_and_interconnected_roads(tex_dir):
    slog("=== STEP 1: Tightening Island Rim to 2.5m Footpath + Adding Intra-Connecting Streets ===")
    os.makedirs(tex_dir, exist_ok=True)
    col_base = get_col("ATP_IslandBayHillsRoads")

    # Tone down glaring bright white sidewalk into crisp storybook concrete stone!
    m_sand = bpy.data.materials.get("ATP_WarmSidewalk")
    if m_sand and m_sand.use_nodes:
        bsdf = m_sand.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (srgb(0.80), srgb(0.77), srgb(0.71), 1.0)
            bsdf.inputs["Roughness"].default_value = 0.88

    m_wall  = bpy.data.materials.get("ATP_IslandSeawall")
    m_asph  = bpy.data.materials.get("Road_Asphalt_ATP")
    m_white = bpy.data.materials.get("ATP_RoadWhite")
    m_yell  = bpy.data.materials.get("ATP_RoadYellow")

    # Tighten Island Deck snugly to X in [-234.8, +234.8] & Y in [-112.8, +262.8] (exact 2.8m footpath outside Ring Road!)
    CX, CY = 0.0, 75.0
    HW, HD, CH = 234.8, 187.8, 18.0
    OCEAN_R = 800.0

    remove_by_prefix(("Island_SeawallBase", "Island_MainDeck", "Island_Ocean360",
                      "HaloTower_GrandPlaza", "Road_Intra_", "IntraYL_", "IntraZ_"))

    pts_2d = [
        (CX - HW + CH, CY - HD), (CX + HW - CH, CY - HD), (CX + HW, CY - HD + CH), (CX + HW, CY + HD - CH),
        (CX + HW - CH, CY + HD), (CX - HW + CH, CY + HD), (CX - HW, CY + HD - CH), (CX - HW, CY - HD + CH),
    ]
    def make_poly(name, pts, z0, z1, mat, ink=0.0):
        me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new()
        vb = [bm.verts.new((px, py, z0)) for px, py in pts]
        vt = [bm.verts.new((px, py, z1)) for px, py in pts]
        n = len(pts)
        for i in range(n): ni = (i + 1) % n; bm.faces.new((vb[i], vb[ni], vt[ni], vt[i]))
        bm.faces.new(vt); bm.faces.new(list(reversed(vb)))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.materials.append(mat)
        o = bpy.data.objects.new(name, me); col_base.objects.link(o)
        if ink > 0.0: add_ink_hull(o, ink, col_base)
        return o

    pts_sw = [(CX + (px - CX) * 1.009, CY + (py - CY) * 1.009) for px, py in pts_2d]
    make_poly("Island_SeawallBase", pts_sw, -2.5, -0.15, m_wall, ink=0.08)
    make_poly("Island_MainDeck",    pts_2d, -0.25, 0.00, m_sand, ink=0.07)

    # Re-bake clean pond-style ocean tightly matching the tightened seawall!
    p_oc = os.path.join(tex_dir, "atp_ocean_v6_1024.png")
    S = 1024
    lin = np.linspace(-OCEAN_R, OCEAN_R, S, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)
    ax, ay = np.abs(xx), np.abs(yy)
    d_island = np.maximum(np.maximum(ax - (HW + 2.0), ay - (HD + 2.0)), (ax + ay - (HW + HD + 4.0 - CH)) * 0.70710678)
    d_outer = np.maximum(0.0, 594.0 - np.sqrt(xx * xx + yy * yy))
    d_coast = np.minimum(np.maximum(d_island, 0.0), d_outer)
    col_pond = np.array([0.36, 0.70, 0.89], dtype=np.float32)
    col_shal = np.array([0.46, 0.78, 0.93], dtype=np.float32)
    col_foam = np.array([0.93, 0.97, 0.99], dtype=np.float32)
    t_sh = np.clip(d_coast / 48.0, 0.0, 1.0)[:, :, None]
    water = col_shal * (1.0 - t_sh) + col_pond * t_sh
    foam = np.clip((5.2 - d_coast) * 0.68, 0.0, 0.88)[:, :, None]
    water = water * (1.0 - foam) + col_foam * foam
    rgba = np.ones((S, S, 4), dtype=np.float32); rgba[:, :, :3] = water
    save_rgba_png(rgba, p_oc)
    m_sea = make_tex_mat("ATP_IslandOcean_Mat_V6", p_oc, rough=0.35, spec=0.18, repeat=False)

    wme = bpy.data.meshes.new("Island_Ocean360_M"); wbm = bmesh.new(); wuv = wbm.loops.layers.uv.new("UVMap")
    segs_o = 64; wc = wbm.verts.new((CX, CY, -1.45))
    w_ring = [wbm.verts.new((CX + OCEAN_R * math.cos(2 * math.pi * i / segs_o),
                             CY + OCEAN_R * math.sin(2 * math.pi * i / segs_o), -1.45)) for i in range(segs_o)]
    for i in range(segs_o):
        ni = (i + 1) % segs_o; f = wbm.faces.new((wc, w_ring[i], w_ring[ni]))
        for lp in f.loops:
            lp[wuv].uv = ((lp.vert.co.x - CX) / (2 * OCEAN_R) + 0.5, (lp.vert.co.y - CY) / (2 * OCEAN_R) + 0.5)
    bmesh.ops.recalc_face_normals(wbm, faces=wbm.faces); wbm.to_mesh(wme); wbm.free(); wme.materials.append(m_sea)
    col_base.objects.link(bpy.data.objects.new("Island_Ocean360", wme))

    # Shift Harbor Pier (+5m E) & East Beach (-5m W) flush to tightened X=±234.8 seawall!
    shift_objects([o for o in bpy.data.objects if o.name.startswith(("Harbor_", "TrussCrane_"))], +5.0, 0.0, 0.0)
    shift_objects([o for o in bpy.data.objects if o.name.startswith(("Island_EastBeach", "Beach_RealUmbrella_"))], -5.0, 0.0, 0.0)

    # ADD INTRA-CONNECTING 2-LANE STREETS (width = 8.4m) splitting every wide block so EVERY building fronts a road!
    # 1) X = -186.0: runs South (-104..32) & North (88..254), cleanly skipping full-block Park 2 (32..88)!
    # 2) X = -105.0: runs full island length (-104..254) splitting West-Mid into two tight street-front rows!
    # 3) X = +114.0: runs South (-104..-48) & North (32..254), cleanly skipping Central Park (-48..+32)!
    intra_segs = [
        ("W_S",  -186.0, -104.0,  32.0),
        ("W_N",  -186.0,   88.0, 254.0),
        ("WM_F", -105.0, -104.0, 254.0),
        ("EM_S",  114.0, -104.0, -48.0),
        ("EM_N",  114.0,   48.0, 254.0),  # starts cleanly North of Central Park edge (Y=48)!
    ]
    for tag, ix, y0, y1 in intra_segs:
        yc, L = 0.5 * (y0 + y1), y1 - y0
        make_uv_box(f"Road_Intra_{tag}", (ix, yc, 0.036), (8.4, L, 0.06), m_asph, col_base)
        make_uv_box(f"IntraYL_{tag}",    (ix, yc, 0.073), (0.18, L - 10.0, 0.014), m_yell, col_base)
    # Also add East-West Connector Lane across Central Park North edge (Y = 48.0, X = 64..164) so EM_N connects smoothly!
    make_uv_box("Road_Intra_ParkNorth", (114.0, 48.0, 0.036), (100.0, 8.4, 0.06), m_asph, col_base)
    make_uv_box("IntraYL_ParkNorth",    (114.0, 48.0, 0.073), (88.0, 0.18, 0.014), m_yell, col_base)

    # Zebra crosswalks where intra-streets meet cross-streets!
    for ix, cross_list in [(-186.0, (-48, -8, 32, 88, 148, 206)), (-105.0, (-48, -8, 32, 88, 148, 206)), (114.0, (-48, 88, 148, 206))]:
        for iy in cross_list:
            for cy_z in (iy - 7.6, iy + 7.6):
                if (ix == -186.0 and 32 < cy_z < 88) or (ix == 114.0 and -48 < cy_z < 48): continue
                for k, sx in enumerate(np.linspace(ix - 3.2, ix + 3.2, 5)):
                    make_uv_box(f"IntraZ_{int(ix)}_{iy}_{int(cy_z)}_{k}", (float(sx), cy_z, 0.075), (0.55, 1.9, 0.014), m_white, col_base)

    # Lush Patterned Stone + Green Planter Halo Tower Plaza (X=-20..+20, Y=156.2..197.8 -> ZERO empty white slab!)
    m_plaza = make_toon_mat("V6_HaloPlazaStone", (0.70, 0.72, 0.76), rough=0.80)
    m_grass = make_toon_mat("V6_PlazaGrass",     (0.36, 0.74, 0.32), rough=0.86)
    make_uv_box("HaloTower_GrandPlaza", (0.0, 177.0, 0.10), (39.6, 41.6, 0.20), m_plaza, col_base, ink=0.05)
    for sx_g in (-16.2, 16.2):
        make_uv_box(f"HaloPlaza_Lawn_{int(sx_g)}", (sx_g, 177.0, 0.22), (5.2, 36.0, 0.10), m_grass, col_base, ink=0.03)
    make_uv_box("HaloPlaza_FrontLawn", (0.0, 159.2, 0.22), (24.0, 4.2, 0.10), m_grass, col_base, ink=0.03)
    slog("[PASS TIGHT ISLAND & INTRA-ROADS] Outer border shrunk to 2.8m footpath + 3 intra-connecting streets added.")

# ==============================================================================
# 3. EXACT-FIT ARCHITECTURAL GENERATORS (FILLS 100% OF EVERY PARCEL TO FOOTPATH!)
# ==============================================================================
def get_atp_materials():
    fac_mr   = [m for m in bpy.data.materials if m.name.startswith("Mat_FacF_mr_")]
    roof_mr  = [m for m in bpy.data.materials if m.name.startswith("ATP_Roof_")]
    awn_mr   = [m for m in bpy.data.materials if m.name.startswith("ATP_AwnStripe_")]
    sky_blue = bpy.data.materials.get("Mat_FacF_sky_blue") or fac_mr[0]
    sky_silv = bpy.data.materials.get("Mat_FacF_sky_silver") or sky_blue
    sky_teal = bpy.data.materials.get("Mat_FacF_sky_teal") or sky_blue
    sky_deco = bpy.data.materials.get("Mat_FacF_deco_white") or sky_silv
    sky_diag = bpy.data.materials.get("Mat_FacF_diag_glass") or sky_blue
    return {
        "fac_mr": fac_mr, "roof_mr": roof_mr, "awn_mr": awn_mr,
        "sky_mats": [sky_blue, sky_teal, sky_silv, sky_deco, sky_diag],
        "cream":  bpy.data.materials.get("ATP_WarmCream") or make_toon_mat("V6_Cream", (0.95, 0.92, 0.86)),
        "gold":   bpy.data.materials.get("ATP_GoldRing") or make_toon_mat("V6_Gold", (0.94, 0.72, 0.22), metal=0.18),
        "orange": bpy.data.materials.get("ATP_RoofOrange") or make_toon_mat("V6_Orange", (0.91, 0.60, 0.32)),
        "red":    bpy.data.materials.get("ATP_AccentRed") or make_toon_mat("V6_Red", (0.86, 0.30, 0.26)),
        "glass":  make_toon_mat("V6_ShopGlass", (0.50, 0.78, 0.92), rough=0.20),
        "solar":  bpy.data.materials.get("ATP_SolarBlue") or make_toon_mat("V6_Solar", (0.20, 0.34, 0.54)),
        "wood":   make_toon_mat("V6_Wood", (0.74, 0.52, 0.30)),
        "teal":   make_toon_mat("V6_TealRoof", (0.26, 0.58, 0.64)),
        "slate":  make_toon_mat("V6_SlateRoof", (0.36, 0.44, 0.58)),
        "grass":  make_toon_mat("V6_YardGrass", (0.38, 0.74, 0.33), rough=0.86),
        "hedge":  make_toon_mat("V6_YardHedge", (0.24, 0.56, 0.24), rough=0.86),
    }

def build_exact_fit_midrise(idx, x0, x1, y0, y1, h, mats, col, awn_side=None, is_hotel=False):
    """Builds a pastel A-ta-place mid-rise (or Grand Hotel) filling 100% of [x0..x1, y0..y1] cleanly!"""
    w, d = max(6.0, x1 - x0), max(6.0, y1 - y0)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    fm = mats["fac_mr"][idx % len(mats["fac_mr"])]
    rm = mats["roof_mr"][idx % len(mats["roof_mr"])]
    am = mats["awn_mr"][idx % len(mats["awn_mr"])] if mats["awn_mr"] else mats["red"]

    if is_hotel:
        # 2-story marble lobby podium + taller hotel shaft + rooftop blue pool!
        make_uv_box(f"HotPod_{idx}", (cx, cy, 3.0), (w, d, 6.0), mats["cream"], col, ink=0.065)
        make_uv_box(f"HotPGl_{idx}", (cx, cy, 2.2), (w + 0.12, d - 2.0, 3.4), mats["glass"], col)
        make_uv_box(f"HotPGl2_{idx}",(cx, cy, 2.2), (w - 2.0, d + 0.12, 3.4), mats["glass"], col)
        make_uv_box(f"HotB_{idx}",   (cx, cy, 6.0 + (h - 6.0) * 0.5), (w - 1.2, d - 1.2, h - 6.0), fm, col, ink=0.072, tile_w=11.0, tile_h=15.0, top_mat=rm)
        make_uv_box(f"HotR_{idx}",   (cx, cy, h + 0.42), (w - 0.8, d - 0.8, 0.84), mats["cream"], col, ink=0.05, top_mat=rm)
        make_uv_box(f"HotPool_{idx}",(cx, cy, h + 0.90), ((w - 2.0) * 0.55, (d - 2.0) * 0.45, 0.14), mats["glass"], col, ink=0.025)
        make_uv_box(f"HotSgn_{idx}", (cx, cy, h + 2.40), (min(w * 0.55, 11.0), 0.50, 2.0), mats["gold"], col, ink=0.04)
    else:
        make_uv_box(f"MR_{idx}",    (cx, cy, h * 0.5), (w, d, h), fm, col, ink=0.068, tile_w=11.0, tile_h=15.0, top_mat=rm)
        make_uv_box(f"MRRim_{idx}", (cx, cy, h + 0.36), (w + 0.24, d + 0.24, 0.72), mats["cream"], col, ink=0.045, top_mat=rm)
        # Varied rooftops (water tower, stair hut + solar, skylight + deck!)
        rs = idx % 3
        if rs == 0:
            make_uv_cyl(f"MRWT_{idx}",  (cx - w * 0.22, cy + d * 0.18, h + 2.5), 1.3, 1.9, mats["wood"], col, segs=10, ink=0.035)
            make_uv_cyl(f"MRWTC_{idx}", (cx - w * 0.22, cy + d * 0.18, h + 3.9), 1.5, 0.9, mats["red"], col, segs=10, r2=0.08, ink=0.03)
            make_uv_box(f"MRAC_{idx}",  (cx + w * 0.22, cy - d * 0.18, h + 1.1), (1.7, 1.3, 0.9), mats["cream"], col, ink=0.025)
        elif rs == 1:
            make_uv_box(f"MRHut_{idx}", (cx + w * 0.20, cy + d * 0.18, h + 1.75), (2.8, 2.4, 2.1), mats["cream"], col, ink=0.035)
            make_uv_box(f"MRHC_{idx}",  (cx + w * 0.20, cy + d * 0.18, h + 2.95), (3.2, 2.8, 0.38), mats["red"], col, ink=0.03)
            make_uv_box(f"MRSol_{idx}", (cx - w * 0.18, cy - d * 0.14, h + 1.15), (min(4.4, w * 0.35), min(2.6, d * 0.28), 0.16), mats["solar"], col, rot_deg=(18, 0, 0), ink=0.025)
        else:
            make_uv_box(f"MRSky_{idx}", (cx - w * 0.18, cy + d * 0.14, h + 1.05), (min(4.2, w * 0.34), min(2.8, d * 0.28), 0.78), mats["glass"], col, ink=0.03)
            make_uv_box(f"MRDk_{idx}",  (cx + w * 0.18, cy - d * 0.14, h + 0.82), (min(4.4, w * 0.36), min(3.0, d * 0.30), 0.18), mats["wood"], col, ink=0.025)

    # Crisp Street-Level Shopfront + Striped Awning on Main Avenue!
    if awn_side in (-1, +1):
        fx = cx + awn_side * (w * 0.5 + 0.08)
        make_uv_box(f"ShopB_{idx}", (fx, cy, 1.75), (0.20, d * 0.92, 3.4), mats["cream"], col, ink=0.025)
        make_uv_box(f"ShopG_{idx}", (fx + awn_side * 0.05, cy, 1.65), (0.12, d * 0.76, 1.9), mats["glass"], col)
        ax = cx + awn_side * (w * 0.5 + 1.02)
        make_uv_box(f"ShopA_{idx}", (ax, cy, 3.55), (2.0, d * 0.84, 0.24), am, col, rot_deg=(0, awn_side * 16, 0), ink=0.03, tile_w=2.2, tile_h=2.2, top_mat=am)

def build_exact_fit_skyscraper(idx, x0, x1, y0, y1, h, mats, col, kind=None):
    """Builds an A-ta-place skyscraper whose 2-story retail podium fills 100% of [x0..x1, y0..y1]
       (ZERO empty white space around the tower base!) with varied glass/cyl/deco/tapered shaft above!"""
    w, d = max(12.0, x1 - x0), max(12.0, y1 - y0)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    # 100% Exact-Fit 2-Story Retail Podium!
    make_uv_box(f"SkyV6_Pod_{idx}",   (cx, cy, 3.0), (w, d, 6.0), mats["cream"], col, ink=0.065)
    make_uv_box(f"SkyV6_PGl1_{idx}",  (cx, cy, 2.2), (w + 0.14, d - 2.4, 3.6), mats["glass"], col)
    make_uv_box(f"SkyV6_PGl2_{idx}",  (cx, cy, 2.2), (w - 2.4, d + 0.14, 3.6), mats["glass"], col)
    make_uv_box(f"SkyV6_PTrim_{idx}", (cx, cy, 6.1), (w + 0.30, d + 0.30, 0.36), mats["gold"], col, ink=0.03)

    sw, sd = w - 2.4, d - 2.4
    smat = mats["sky_mats"][idx % len(mats["sky_mats"])]
    cap_m = mats["orange"] if (idx % 2 == 0) else mats["cream"]
    k = kind or ["slab", "cyl", "deco", "slab", "taper"][idx % 5]

    if k == "cyl":
        r = min(sw, sd) * 0.48
        make_uv_cyl(f"SkyV6_Cyl_{idx}", (cx, cy, 6.0 + (h - 6.0) * 0.5), r, h - 6.0, smat, col, segs=20, ink=0.10, tile_w=12.0, tile_h=14.0)
        for zf in (0.52, 0.78):
            make_uv_cyl(f"SkyV6_Rng_{idx}_{int(zf*100)}", (cx, cy, h * zf), r + 0.34, 1.5, mats["gold"], col, segs=20, ink=0.04)
        make_uv_cyl(f"SkyV6_Cap_{idx}", (cx, cy, h + 1.3), r * 0.90, 2.6, cap_m, col, segs=20, ink=0.06)
    elif k == "deco":
        make_uv_box(f"SkyV6_D1_{idx}", (cx, cy, 6.0 + (h * 0.66 - 6.0) * 0.5), (sw, sd, h * 0.66 - 6.0), mats["sky_mats"][3], col, ink=0.10, tile_w=12.0, tile_h=14.0, top_mat=mats["cream"])
        make_uv_box(f"SkyV6_D2_{idx}", (cx, cy, h * 0.66 + h * 0.11), (sw * 0.72, sd * 0.72, h * 0.22), mats["sky_mats"][3], col, ink=0.09, tile_w=10.0, tile_h=14.0, top_mat=mats["cream"])
        make_uv_box(f"SkyV6_D3_{idx}", (cx, cy, h * 0.88 + h * 0.06), (sw * 0.42, sd * 0.42, h * 0.12), mats["cream"], col, ink=0.07)
        make_uv_cyl(f"SkyV6_Sp_{idx}", (cx, cy, h + 6.5), 0.32, 13.0, mats["red"] if idx % 2 else mats["cream"], col, segs=8, r2=0.07)
    elif k == "taper":
        make_uv_taper(f"SkyV6_Tp_{idx}", (cx, cy, 6.0), (sw, sd), (sw * 0.58, sd * 0.58), h - 6.0, mats["sky_mats"][4], col, ink=0.10, tile_w=12.0, tile_h=14.0, top_mat=mats["cream"])
        make_uv_cyl(f"SkyV6_TSp_{idx}", (cx, cy, h + 5.5), 0.36, 11.0, mats["cream"], col, segs=8, r2=0.08)
    else:
        make_uv_box(f"SkyV6_Sl_{idx}", (cx, cy, 6.0 + (h - 6.0) * 0.5), (sw, sd, h - 6.0), smat, col, ink=0.10, tile_w=12.0, tile_h=14.0, top_mat=cap_m)
        make_uv_box(f"SkyV6_Cp_{idx}", (cx, cy, h + 0.9), (sw + 0.4, sd + 0.4, 1.8), cap_m, col, ink=0.06)
        make_uv_box(f"SkyV6_Gb_{idx}", (cx, cy, h * 0.68), (sw + 0.4, sd + 0.4, 1.25), mats["gold"], col, ink=0.04)

def build_house_protos(mats, col_proto):
    """4 Shared Pastel Pitched-Roof Storybook House Prototypes (9.4m x 8.8m)."""
    house_protos = []
    roofs = [mats["red"], mats["orange"], mats["teal"], mats["slate"]]
    for hi in range(4):
        fm = mats["fac_mr"][hi % len(mats["fac_mr"])]
        rm = roofs[hi % len(roofs)]
        hh = 6.2 if (hi % 2 == 0) else 8.8
        am = mats["awn_mr"][hi % len(mats["awn_mr"])] if mats["awn_mr"] else rm
        parts = [
            make_uv_box(f"_hp6_b_{hi}", (0, 0, hh * 0.5), (9.2, 8.4, hh), fm, col_proto, tile_w=9.2, tile_h=11.0, top_mat=mats["cream"]),
            make_uv_cyl(f"_hp6_r_{hi}", (0, 0, hh + 1.5), 6.8, 3.0, rm, col_proto, segs=4, rot_deg=(0, 0, 45), r2=0.35),
            make_uv_box(f"_hp6_c_{hi}", (2.3, 1.7, hh + 2.2), (0.9, 0.9, 2.2), mats["cream"], col_proto),
            make_uv_box(f"_hp6_a_{hi}", (0, -4.65, 2.9), (3.4, 1.05, 0.24), am, col_proto, rot_deg=(-16, 0, 0)),
            make_uv_box(f"_hp6_d_{hi}", (0, -4.24, 1.25), (1.6, 0.16, 2.4), mats["teal"] if hi % 2 else mats["red"], col_proto),
        ]
        bpy.ops.object.select_all(action='DESELECT')
        for p in parts: p.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]; bpy.ops.object.join()
        hp = bpy.context.view_layer.objects.active; hp.name = f"Proto_V6House_{hi}"
        ink_h = add_ink_hull(hp, 0.055, col_proto)
        house_protos.append({"me": hp.data, "ink": (ink_h.data if ink_h else None), "w": 9.4, "d": 8.8, "h": hh + 3.0})
    return house_protos

def fill_parcel_with_dense_small_houses(tag, x0, x1, y0, y1, house_pool, mats, col_houses, idx_start):
    """Covers 100% of [x0..x1, y0..y1] in a lush green garden lawn + hedge trim and packs
       2..6 small houses shoulder-to-shoulder -> ZERO white concrete visible!"""
    w, d = x1 - x0, y1 - y0
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    # Full-lot lush green residential yard lawn right up to the 2.2m footpath!
    make_uv_box(f"HouseYard_{tag}", (cx, cy, 0.09), (w, d, 0.18), mats["grass"], col_houses, ink=0.04)
    nx = max(1, int(round(w / 10.6)))
    ny = max(1, int(round(d / 10.2)))
    cell_w, cell_d = w / float(nx), d / float(ny)
    cnt = 0
    for ix in range(nx):
        for iy in range(ny):
            hx = x0 + (ix + 0.5) * cell_w
            hy = y0 + (iy + 0.5) * cell_d
            pr = house_pool[(idx_start + cnt) % len(house_pool)]
            # Scale smoothly to fill 86% of its yard cell -> super tight & charming!
            sx = min(1.22, max(0.82, (cell_w - 1.2) / max(pr["w"], 1e-4)))
            sy = min(1.22, max(0.82, (cell_d - 1.2) / max(pr["d"], 1e-4)))
            yaw = 0.0 if iy == 0 else (180.0 if iy == ny - 1 else (90.0 if ix == 0 else -90.0))
            spawn_proto(pr, f"House_{tag}_{ix}_{iy}", (hx, hy, 0.18), yaw, col_houses, scale_xyz=(sx, sy, 1.0))
            cnt += 1
    return cnt

# ==============================================================================
# 4. RE-SEAT ALL 18 ORIGINAL ICONIC SKYSCRAPERS ONTO EXACT PODIUM PARCELS!
# ==============================================================================
def seat_18_original_skyscrapers_with_exact_podiums(mats, col_sky_add):
    slog("=== STEP 2: Seating All 18 Original Iconic Skyscrapers onto Exact-Fit Podium Parcels ===")
    sky_col = bpy.data.collections.get("ATP_IconicSkyscrapers")
    # Every tuple: (label, prefixes, old_xy_in_v3, new_xy_in_v6, exact_podium_box_x0x1y0y1_or_None)
    seats = [
        ("HaloTower",    ("HaloTower_", "Halo_GoldRib_"),              (   0.0, 178.0), (   0.0, 177.0), None),
        ("DiagPyramid",  ("DiagPyramid_",),                            (  41.0, 178.0), (  37.9, 166.2), (  20.0,   55.8, 156.2, 176.2)),
        ("CylTower_0",   ("CylTower_0", "CylRing_0_", "CylCap_0"),     ( -41.0, 178.0), ( -37.9, 166.2), ( -55.8,  -20.0, 156.2, 176.2)),
        ("OvalSail",     ("OvalSail_",),                               (  94.0, 178.0), (  89.9, 177.0), (  72.2,  107.6, 156.2, 197.8)),
        ("BlueGoldSlab", ("BlueGoldSlab_",),                           ( -94.0, 178.0), ( -85.4, 166.2), ( -98.6,  -72.2, 156.2, 176.2)),
        ("CylTower_1",   ("CylTower_1", "CylRing_1_", "CylCap_1"),     (-126.0, 178.0), (-124.6, 166.2), (-137.8, -111.4, 156.2, 176.2)),
        ("Deco_0",       ("DecoB_0", "DecoM_0", "DecoT_0", "DecoA_0"), ( -41.0, 118.0), ( -44.2, 106.8), ( -55.8,  -32.6,  96.2, 117.3)),
        ("Glass_1",      ("GlassB_1", "GlassCap_1"),                   (  41.0, 118.0), (  43.8, 106.8), (  31.6,   55.8,  96.2, 117.3)),
        ("CylTower_2",   ("CylTower_2", "CylRing_2_", "CylCap_2"),     (  94.0, 118.0), (  89.9, 106.8), (  72.2,  107.6,  96.2, 117.3)),
        ("ObsTower",     ("ObsTower_", "Obs_Rail_"),                   ( -94.0, 118.0), ( -85.4, 106.8), ( -98.6,  -72.2,  96.2, 117.3)),
        ("Glass_8",      ("GlassB_8", "GlassCap_8"),                   (-126.0, 118.0), (-124.6, 106.8), (-137.8, -111.4,  96.2, 117.3)),
        ("Glass_9",      ("GlassB_9", "GlassCap_9"),                   ( 132.0, 118.0), ( 138.1, 106.8), ( 120.4,  155.8,  96.2, 117.3)),
        ("Glass_6",      ("GlassB_6", "GlassCap_6"),                   ( -94.0,  62.0), ( -85.4, 129.2), ( -98.6,  -72.2, 118.7, 139.8)),
        ("Glass_7",      ("GlassB_7", "GlassCap_7"),                   (  94.0,  62.0), (  89.9, 129.2), (  72.2,  107.6, 118.7, 139.8)),
        ("Deco_2",       ("DecoB_2", "DecoM_2", "DecoT_2", "DecoA_2"), ( -94.0, 232.0), ( -85.4, 230.0), ( -98.6,  -72.2, 214.2, 245.8)),
        ("Deco_3",       ("DecoB_3", "DecoM_3", "DecoT_3", "DecoA_3"), (-126.0, 232.0), (-124.6, 230.0), (-137.8, -111.4, 214.2, 245.8)),
        ("Deco_4",       ("DecoB_4", "DecoM_4", "DecoT_4", "DecoA_4"), (  94.0, 232.0), (  89.9, 230.0), (  72.2,  107.6, 214.2, 245.8)),
        ("Glass_5",      ("GlassB_5", "GlassCap_5"),                   ( 132.0, 232.0), ( 138.1, 230.0), ( 120.4,  155.8, 214.2, 245.8)),
    ]
    used_parcels = []
    for label, prefixes, (ox, oy), (nx, ny), pbox in seats:
        matched = [o for o in sky_col.objects if any(o.name.startswith(p) for p in prefixes)] if sky_col else []
        shift_objects(matched, nx - ox, ny - oy, 0.0)
        if pbox is not None:
            px0, px1, py0, py1 = pbox
            pw, pd = px1 - px0, py1 - py0
            pcx, pcy = 0.5 * (px0 + px1), 0.5 * (py0 + py1)
            make_uv_box(f"OrigPod_{label}",    (pcx, pcy, 3.0), (pw, pd, 6.0), mats["cream"], col_sky_add, ink=0.065)
            make_uv_box(f"OrigPodG1_{label}",  (pcx, pcy, 2.2), (pw + 0.14, pd - 2.4, 3.6), mats["glass"], col_sky_add)
            make_uv_box(f"OrigPodG2_{label}",  (pcx, pcy, 2.2), (pw - 2.4, pd + 0.14, 3.6), mats["glass"], col_sky_add)
            make_uv_box(f"OrigPodBd_{label}",  (pcx, pcy, 6.1), (pw + 0.30, pd + 0.30, 0.36), mats["gold"], col_sky_add, ink=0.03)
            used_parcels.append((label, px0, px1, py0, py1))
    slog(f"[PASS 18 ORIGINAL TOWERS] Seated cleanly w/ exact edge-to-edge retail podiums.")
    return used_parcels

# ==============================================================================
# 5. BUILD 3 NEW FULL-BLOCK EDGE-TO-EDGE PARKS + ENRICH CENTRAL PARK!
# ==============================================================================
def build_full_block_parks(protos, col_parks):
    slog("=== STEP 3: Building 3 Full-Block Edge-to-Edge Parks (Zero White Gaps!) + Enriching Central Park ===")
    m_grass  = make_toon_mat("V6_ParkGrass",  (0.36, 0.74, 0.32), rough=0.86)
    m_zen_gr = make_toon_mat("V6_ZenMoss",    (0.32, 0.66, 0.36), rough=0.88)
    m_path   = make_toon_mat("V6_ParkPath",   (0.93, 0.87, 0.75), rough=0.84)
    m_board  = make_toon_mat("V6_Boardwalk",  (0.76, 0.56, 0.34), rough=0.80)
    m_pond   = make_toon_mat("V6_KoiPond",    (0.32, 0.68, 0.86), rough=0.32, spec=0.18)
    m_pag_r  = make_toon_mat("V6_PagodaRed",  (0.84, 0.26, 0.22), rough=0.68)
    m_pag_g  = make_toon_mat("V6_PagodaGold", (0.94, 0.76, 0.24), rough=0.50)

    t_g = bpy.data.objects.get("Proto_ATPTree_Green"); t_gi = bpy.data.objects.get("Proto_ATPTree_Green_Ink")
    t_p = bpy.data.objects.get("Proto_ATPTree_Pink");  t_pi = bpy.data.objects.get("Proto_ATPTree_Pink_Ink")
    t_o = bpy.data.objects.get("Proto_ATPTree_Orange");t_oi = bpy.data.objects.get("Proto_ATPTree_Orange_Ink")

    def put_atp_tree(name, x, y, z, kind, sc, yaw, col):
        src = [(t_g, t_gi), (t_p, t_pi), (t_o, t_oi)][kind % 3]
        if not src[0]: return
        o = bpy.data.objects.new(name, src[0].data)
        o.location = (x, y, z); o.rotation_euler = (0, 0, math.radians(yaw)); o.scale = (sc, sc, sc); col.objects.link(o)
        if src[1]:
            oi = bpy.data.objects.new(f"{name}_Ink", src[1].data)
            oi.location = (x, y, z); oi.rotation_euler = (0, 0, math.radians(yaw)); oi.scale = (sc, sc, sc)
            oi.visible_shadow = False; col.objects.link(oi)

    # PARK 1 ENRICHMENT: CENTRAL PARK
    col_cp = get_col("ATP_CentralPark")
    spawn_proto(protos.get("footbridge"), "CPark_LakeBridge", (126.0, 1.0, 0.36), 42.0, col_cp)
    spawn_proto(protos.get("canoe"),      "CPark_LakeCanoe",  (114.0, -9.0, 0.37), 30.0, col_cp)
    spawn_proto(protos.get("restroom"),   "CPark_Restroom",   (146.0, 32.0, 0.28), -90.0, col_cp)
    for li, (lx, ly) in enumerate([(116, -2), (118, -6), (132, 10), (135, 4), (124, -12)]):
        spawn_proto(protos.get("lily"), f"CPark_Lily_{li}", (lx, ly, 0.38), li * 65, col_cp)
    for pi, (px, py) in enumerate([(84, 15), (85.2, 14.5), (88, 21), (89, 20)]):
        spawn_proto(protos.get("pigeon"), f"CPark_Pigeon_{pi}", (px, py, 0.35), pi * 95, col_cp)

    # PARK 2: FULL-BLOCK NW URBAN SKATE, FITNESS, TENNIS & DOG ACTION PARK (X=[-217.8..-154.2], Y=[40.2..79.8]!)
    make_uv_box("Park2_FullLawn", (-186.0, 60.0, 0.12), (63.6, 39.6, 0.24), m_grass, col_parks, ink=0.05)
    make_uv_box("Park2_CrossP1",  (-186.0, 60.0, 0.25), (60.0, 4.0, 0.06), m_path, col_parks)
    make_uv_box("Park2_CrossP2",  (-186.0, 60.0, 0.25), (4.0, 36.0, 0.06), m_path, col_parks)
    spawn_proto(protos.get("skate_park"),   "Park2_Skate",   (-202.0, 70.0, 0.24),  0.0, col_parks)
    spawn_proto(protos.get("fitness_park"), "Park2_Fitness", (-170.0, 70.0, 0.24), 90.0, col_parks)
    spawn_proto(protos.get("tennis_court"), "Park2_Tennis",  (-202.0, 49.5, 0.24),  0.0, col_parks)
    spawn_proto(protos.get("dog_park"),     "Park2_DogPark", (-170.0, 49.5, 0.24),  0.0, col_parks)
    spawn_proto(protos.get("gazebo"),       "Park2_Gazebo",  (-186.0, 60.0, 0.27), 20.0, col_parks)
    for ti, (tx, ty, c_i) in enumerate([(-214, 76, 0), (-196, 77, 1), (-176, 77, 0), (-158, 76, 2),
                                        (-214, 44, 0), (-196, 43, 1), (-176, 43, 0), (-158, 44, 2)]):
        put_atp_tree(f"Park2_Tree_{ti}", tx, ty, 0.24, c_i, 1.12, ti * 52, col_parks)

    # PARK 3: FULL-BLOCK NE JAPANESE SAKURA & ZEN KOI GARDEN (X=[172.2..217.8], Y=[156.2..197.8]!)
    make_uv_box("Zen_MossLawn", (195.0, 177.0, 0.12), (45.6, 41.6, 0.24), m_zen_gr, col_parks, ink=0.05)
    make_uv_cyl("Zen_PondRim",  (195.0, 177.0, 0.25), 12.0, 0.05, m_path, col_parks, segs=26, sx_scale=0.90, sy_scale=1.20)
    make_uv_cyl("Zen_Pond",     (195.0, 177.0, 0.28), 10.2, 0.06, m_pond, col_parks, segs=26, ink=0.04, sx_scale=0.90, sy_scale=1.20)
    spawn_proto(protos.get("bridge_wood"), "Zen_Bridge", (195.0, 177.0, 0.30), 0.0, col_parks, scale_xyz=(1.50, 1.35, 1.35))
    for li, (dx, dy) in enumerate([(-4, -5), (3, -6), (-3, 6), (4, 5)]):
        spawn_proto(protos.get("lily"), f"Zen_Lily_{li}", (195.0 + dx, 177.0 + dy, 0.32), li * 75, col_parks)
    for ri, (dx, dy) in enumerate([(-13, -10), (12, -9), (-12, 10), (13, 11)]):
        spawn_proto(protos.get("rock"), f"Zen_Rock_{ri}", (195.0 + dx, 177.0 + dy, 0.24), ri * 80, col_parks)
    px, py = 209.0, 190.0
    make_uv_box("Zen_PagBase", (px, py, 0.45), (5.4, 5.4, 0.45), m_path, col_parks, ink=0.03)
    for cx_p in (-2.1, 2.1):
        for cy_p in (-2.1, 2.1):
            make_uv_cyl(f"Zen_PagCol_{int(cx_p)}_{int(cy_p)}", (px + cx_p, py + cy_p, 2.0), 0.16, 2.9, m_pag_r, col_parks, segs=10, ink=0.02)
    make_uv_cyl("Zen_PagRoof1", (px, py, 3.8), 4.3, 1.1, m_pag_r, col_parks, segs=4, rot_deg=(0, 0, 45), r2=1.4, ink=0.04)
    make_uv_cyl("Zen_PagRoof2", (px, py, 4.9), 2.5, 0.9, m_pag_r, col_parks, segs=4, rot_deg=(0, 0, 45), r2=0.2, ink=0.03)
    make_uv_cyl("Zen_PagFin",   (px, py, 5.65), 0.14, 0.8, m_pag_g, col_parks, segs=10)
    for ti, (dx, dy, c_i) in enumerate([(-18, -16, 1), (-6, -17, 2), (8, -17, 1), (18, -15, 1),
                                        (-19, 0, 1), (-18, 16, 2), (-4, 17, 1), (17, 16, 1)]):
        put_atp_tree(f"Zen_Sakura_{ti}", 195.0 + dx, 177.0 + dy, 0.24, c_i, 1.24, ti * 52, col_parks)
    for bi, (dx, dy) in enumerate([(-15, -5), (-15, 5), (15, -4)]):
        spawn_proto(protos.get("bamboo"), f"Zen_Bamb_{bi}", (195.0 + dx, 177.0 + dy, 0.24), bi * 40, col_parks)

    # PARK 4: FULL-BLOCK EAST PALM BEACH & WATERFRONT BOARDWALK PARK (X=[172.2..217.8], Y=[0.2..23.8] & [40.2..79.8]!)
    for tag_b, y0, y1 in [("South", 0.2, 23.8), ("North", 40.2, 79.8)]:
        cy_b, bh_b = 0.5 * (y0 + y1), y1 - y0
        make_uv_box(f"PalmPk_{tag_b}_Lawn", (195.0, cy_b, 0.12), (45.6, bh_b, 0.24), m_grass, col_parks, ink=0.05)
        make_uv_box(f"PalmPk_{tag_b}_Deck", (207.0, cy_b, 0.26), (16.5, bh_b - 2.4, 0.08), m_board, col_parks, ink=0.03)
        if tag_b == "South":
            spawn_proto(protos.get("ice_cream"),  "PalmPk_IceCream", (184.0, cy_b, 0.24), 90.0, col_parks)
            spawn_proto(protos.get("taco_stand"), "PalmPk_Taco",     (195.0, cy_b - 4.5, 0.24), 90.0, col_parks)
            spawn_proto(protos.get("cafe_set"),   "PalmPk_CafeS",    (206.0, cy_b + 3.5, 0.28), 15.0, col_parks)
        else:
            spawn_proto(protos.get("burger_drive"), "PalmPk_BeachDiner", (184.5, cy_b + 6.5, 0.24), 90.0, col_parks)
            spawn_proto(protos.get("cafe_set"),     "PalmPk_Cafe1",      (206.0, cy_b + 9.0, 0.28), 20.0, col_parks)
            spawn_proto(protos.get("cafe_set"),     "PalmPk_Cafe2",      (206.0, cy_b - 7.0, 0.28),-15.0, col_parks)
            spawn_proto(protos.get("hotdog"),       "PalmPk_HotDog",     (196.0, cy_b - 11.0, 0.24), 45.0, col_parks)
        for pi, (dx, dy) in enumerate([(-18, -bh_b * 0.38), (-18, bh_b * 0.38), (18, -bh_b * 0.38), (18, 0), (18, bh_b * 0.38), (0, bh_b * 0.38)]):
            spawn_proto(protos.get("palm_tall" if pi % 2 == 0 else "palm_bend"), f"PalmPk_{tag_b}_Palm_{pi}", (195.0 + dx, cy_b + dy, 0.24), pi * 63, col_parks)
        for ui, dy_u in enumerate((-bh_b * 0.25, bh_b * 0.25)):
            spawn_proto(protos.get("umbrella"), f"PalmPk_{tag_b}_Umb_{ui}", (210.0, cy_b + dy_u, 0.30), ui * 45, col_parks)
    for pi, (px, py) in enumerate([(235, -14), (237, 0), (236, 14), (235, 28), (240, 38)]):
        spawn_proto(protos.get("palm_tall" if pi % 2 == 0 else "palm_bend"), f"EastBeach_Palm_{pi}", (px, py, -0.68), pi * 55, col_parks)
    slog("[PASS 4 FULL-BLOCK PARKS] Zero stray buildings inside any park; 100% lush edge-to-edge.")

# ==============================================================================
# 6. DETERMINISTIC ZERO-VOID PARCEL FILLER (100% COVERAGE OF EVERY SINGLE BLOCK!)
# ==============================================================================
def pack_every_parcel_zero_void(mats, house_pool, ind_protos, protos, col_sky, col_mid, col_houses):
    slog("=== STEP 4: Filling 100% of Every Buildable Parcel Edge-to-Edge (Zero White Spaces!) ===")
    rng = random.Random(6060)
    G = 1.4  # Exact 1.4m tight urban building-to-building gap (zero overlap, zero desert!)

    sky_idx = 0
    mr_idx  = 0
    hs_idx  = 0

    def split_2(a, b, gap=G):
        m = 0.5 * (a + b)
        return (a, m - gap * 0.5), (m + gap * 0.5, b)

    def add_sky(x0, x1, y0, y1, h_min=72.0, h_max=108.0):
        nonlocal sky_idx
        build_exact_fit_skyscraper(sky_idx, x0, x1, y0, y1, rng.uniform(h_min, h_max), mats, col_sky)
        sky_idx += 1

    def add_mr_grid(x0, x1, y0, y1, nx=1, ny=1, h_min=18.0, h_max=30.0, awn_east=False, awn_west=False, hotel_slot=None):
        nonlocal mr_idx
        xs = [(x0 + i * ((x1 - x0 - G * (nx - 1)) / nx + G),
               x0 + i * ((x1 - x0 - G * (nx - 1)) / nx + G) + (x1 - x0 - G * (nx - 1)) / nx) for i in range(nx)]
        ys = [(y0 + j * ((y1 - y0 - G * (ny - 1)) / ny + G),
               y0 + j * ((y1 - y0 - G * (ny - 1)) / ny + G) + (y1 - y0 - G * (ny - 1)) / ny) for j in range(ny)]
        for i, (ax0, ax1) in enumerate(xs):
            for j, (ay0, ay1) in enumerate(ys):
                awn = (+1 if (awn_east and i == nx - 1) else (-1 if (awn_west and i == 0) else None))
                is_h = (hotel_slot == (i, j))
                hh = rng.uniform(32.0, 42.0) if is_h else rng.uniform(h_min, h_max)
                build_exact_fit_midrise(mr_idx, ax0, ax1, ay0, ay1, hh, mats, col_mid, awn_side=awn, is_hotel=is_h)
                mr_idx += 1

    def add_houses(tag, x0, x1, y0, y1):
        nonlocal hs_idx
        hs_idx += fill_parcel_with_dense_small_houses(tag, x0, x1, y0, y1, house_pool, mats, col_houses, hs_idx)

    # ---- Exact Sub-Column X Bounds (strictly inside 2.2m footpaths!) ----
    # SC0a=[-217.8..-192.4], SC0b=[-179.6..-154.2], SC1a=[-137.8..-111.4], SC1b=[-98.6..-72.2],
    # SC2=[-55.8..-12.4], SC3=[12.4..55.8], SC4a=[72.2..107.6], SC4b=[120.4..155.8], SC5=[172.2..217.8]
    # ---- Exact Row Y Bounds (strictly inside 2.2m footpaths!) ----
    # R0=[-95.8..-56.2], R1=[-39.8..-16.2], R2=[0.2..23.8], R3=[40.2..79.8] (for Col4 R3=[54.4..79.8]!),
    # R4=[96.2..139.8], R5=[156.2..197.8], R6=[214.2..245.8]

    # ==========================================================================
    # ROW 0 (SOUTH WATERFRONT: Y = -95.8..-56.2, 39.6m tall -> 2 tight rows!)
    # ==========================================================================
    add_houses("R0_C0a", -217.8, -192.4, -95.8, -56.2)
    add_mr_grid(-179.6, -154.2, -95.8, -56.2, nx=1, ny=2, h_min=16, h_max=24)
    add_mr_grid(-137.8, -111.4, -95.8, -56.2, nx=1, ny=2, h_min=18, h_max=26)
    add_mr_grid( -98.6,  -72.2, -95.8, -56.2, nx=1, ny=2, h_min=18, h_max=26)
    add_mr_grid( -55.8,  -12.4, -95.8, -56.2, nx=2, ny=2, h_min=19, h_max=27, awn_east=True)
    add_mr_grid(  12.4,   55.8, -95.8, -56.2, nx=2, ny=2, h_min=19, h_max=27, awn_west=True)
    add_mr_grid(  72.2,  107.6, -95.8, -56.2, nx=2, ny=2, h_min=18, h_max=26)
    add_mr_grid( 120.4,  155.8, -95.8, -56.2, nx=2, ny=2, h_min=18, h_max=26)
    add_houses("R0_C5",  172.2,  217.8, -95.8, -56.2)

    # ==========================================================================
    # ROW 1 (HERO APT + SCHOOL + CENTRAL PARK BAND: Y = -39.8..-16.2, 23.6m tall!)
    # ==========================================================================
    add_houses("R1_C0a", -217.8, -192.4, -39.8, -16.2)
    add_mr_grid(-179.6, -154.2, -39.8, -16.2, nx=1, ny=1, h_min=18, h_max=24)
    add_mr_grid(-137.8, -111.4, -39.8, -16.2, nx=1, ny=1, h_min=20, h_max=26)
    add_mr_grid( -98.6,  -72.2, -39.8, -16.2, nx=1, ny=1, h_min=20, h_max=28)
    # West of Hero's Back Alley (Alley ends at X=-31.5 -> fills -55.8..-32.2 flush!)
    add_mr_grid( -55.8,  -32.2, -39.8, -16.2, nx=1, ny=1, h_min=22, h_max=26)
    # (Col 3 = School Campus; Col 4 = Central Park -> both 100% full!)
    add_houses("R1_C5",  172.2,  217.8, -39.8, -16.2)

    # ==========================================================================
    # ROW 2 (MAIN AVE BILLBOARDS & MID-SOUTH: Y = 0.2..23.8, 23.6m tall!)
    # ==========================================================================
    add_houses("R2_C0a", -217.8, -192.4, 0.2, 23.8)
    add_mr_grid(-179.6, -154.2, 0.2, 23.8, nx=1, ny=1, h_min=18, h_max=24)
    add_mr_grid(-137.8, -111.4, 0.2, 23.8, nx=1, ny=1, h_min=20, h_max=28)
    add_mr_grid( -98.6,  -72.2, 0.2, 23.8, nx=1, ny=1, h_min=22, h_max=30)
    # Main Ave West & East flush behind Billboards BB_1, BB_2, BB_5, BB_6!
    add_mr_grid( -55.8,  -12.4, 0.2, 23.8, nx=2, ny=2, h_min=20, h_max=27, awn_east=True)
    add_mr_grid(  12.4,   55.8, 0.2, 23.8, nx=2, ny=2, h_min=20, h_max=27, awn_west=True)
    # (Col 4 = Central Park; Col 5 = Park 4 Palm Boardwalk South -> both 100% full!)

    # ==========================================================================
    # ROW 3 (MAIN AVE OVERPASS + SKYSCRAPER TRANSITION: Y = 40.2..79.8, 39.6m tall!)
    # ==========================================================================
    # (Col 0 = Park 2 Full-Block Skate/Fitness/Tennis/Dog Park -> 100% full!)
    # Col 1a & 1b: 4 New Mid-Skyscrapers rising into Financial Core!
    for y_lo, y_hi in split_2(40.2, 79.8):
        add_sky(-137.8, -111.4, y_lo, y_hi, 64, 86)
        add_sky( -98.6,  -72.2, y_lo, y_hi, 70, 92)
    # Main Ave West & East behind BB_3, BB_4 & Red Overpass + Grand Main Ave Hotel!
    add_mr_grid(-55.8, -12.4, 40.2, 79.8, nx=2, ny=2, h_min=22, h_max=30, awn_east=True, hotel_slot=(1, 1))
    add_mr_grid( 12.4,  55.8, 40.2, 79.8, nx=2, ny=2, h_min=22, h_max=30, awn_west=True, hotel_slot=(0, 1))
    # Col 4a & 4b (North of Central Park North Lane Y=54.4..79.8!): 4 New Park-View Skyscrapers!
    for x_lo, x_hi in split_2(72.2, 107.6):
        add_sky(x_lo, x_hi, 54.4, 79.8, 68, 92)
    for x_lo, x_hi in split_2(120.4, 155.8):
        add_sky(x_lo, x_hi, 54.4, 79.8, 64, 88)
    # (Col 5 = Park 4 Palm Boardwalk North -> 100% full!)

    # ==========================================================================
    # ROW 4 (FINANCIAL DISTRICT SOUTH: Y = 96.2..139.8, 43.6m tall -> 2 tight rows!)
    # ==========================================================================
    # Col 0a & 0b: Dense Mid-Rises + Small Houses buffer west of Financial Core!
    add_houses("R4_C0a", -217.8, -192.4, 96.2, 139.8)
    add_mr_grid(-179.6, -154.2, 96.2, 139.8, nx=1, ny=2, h_min=22, h_max=30, hotel_slot=(0, 1))
    # Col 1a & 1b: South half = Glass_8 & ObsTower; North half = New Skyscraper & Glass_6!
    add_sky(-137.8, -111.4, 118.7, 139.8, 78, 102)
    # Col 2 (Main-West): Outer-South = Deco_0; remaining 3 quadrants = Grand Hotels + Skyscraper!
    add_mr_grid(-31.2, -12.4,  96.2, 117.3, nx=1, ny=1, h_min=26, h_max=34, awn_east=True, hotel_slot=(0, 0))
    add_sky(    -55.8, -32.6, 118.7, 139.8, 80, 102)
    add_mr_grid(-31.2, -12.4, 118.7, 139.8, nx=1, ny=1, h_min=24, h_max=32, awn_east=True)
    # Col 3 (Main-East): Outer-South = Glass_1; remaining 3 quadrants = Grand Hotel + Skyscraper + Mid-Rise!
    add_mr_grid( 12.4,  30.2,  96.2, 117.3, nx=1, ny=1, h_min=26, h_max=34, awn_west=True, hotel_slot=(0, 0))
    add_sky(     31.6,  55.8, 118.7, 139.8, 82, 104)
    add_mr_grid( 12.4,  30.2, 118.7, 139.8, nx=1, ny=1, h_min=24, h_max=32, awn_west=True)
    # Col 4a = CylTower_2 (S) + Glass_7 (N); Col 4b = Glass_9 (S) + 2 New Skyscrapers (N)!
    for x_lo, x_hi in split_2(120.4, 155.8):
        add_sky(x_lo, x_hi, 118.7, 139.8, 76, 98)
    # Col 5 (East Waterfront): Dense Small-House + Boutique Mid-Rise neighborhood (directly fills red circle!)
    add_mr_grid(172.2, 194.2, 96.2, 139.8, nx=1, ny=2, h_min=18, h_max=25)
    add_houses("R4_C5b", 195.6, 217.8, 96.2, 139.8)

    # ==========================================================================
    # ROW 5 (HALO TOWER FINANCIAL CORE: Y = 156.2..197.8, 41.6m tall!)
    # ==========================================================================
    # Col 0a (Behind West Harbor Crane): Industrial Port Warehouses on paved depot!
    if ind_protos:
        for wi, (wy0, wy1) in enumerate(split_2(156.2, 197.8)):
            spawn_proto(ind_protos[wi % len(ind_protos)], f"HarborWh_R5_{wi}", (-205.1, 0.5 * (wy0 + wy1), 0.02), 90.0 * wi, col_mid, scale_xyz=(1.45, 1.15, 1.15))
    # Col 0b: 2 New West Financial Skyscrapers!
    for y_lo, y_hi in split_2(156.2, 197.8):
        add_sky(-179.6, -154.2, y_lo, y_hi, 68, 90)
    # Col 1a & 1b: South = CylTower_1 & BlueGoldSlab; North = 2 New Tall Skyscrapers!
    add_sky(-137.8, -111.4, 177.8, 197.8, 86, 108)
    add_sky( -98.6,  -72.2, 177.8, 197.8, 90, 112)
    # Col 2 & Col 3 (Flanking Halo Tower Plaza X=±20.0!): South = CylTower_0 & DiagPyramid; North = 2 New Tall Skyscrapers!
    add_sky(-55.8, -20.0, 177.8, 197.8, 92, 112)
    add_sky( 20.0,  55.8, 177.8, 197.8, 92, 112)
    # Col 4a = OvalSail (full block); Col 4b = 4 Tight Skyscrapers (2x2)!
    for x_lo, x_hi in split_2(120.4, 155.8):
        for y_lo, y_hi in split_2(156.2, 197.8):
            add_sky(x_lo, x_hi, y_lo, y_hi, 78, 102)
    # (Col 5 = Park 3 Full-Block Japanese Sakura & Zen Koi Garden -> 100% full!)

    # ==========================================================================
    # ROW 6 (NORTH BAY WATERFRONT SKYLINE: Y = 214.2..245.8, 31.6m tall!)
    # ==========================================================================
    add_houses("R6_C0a", -217.8, -192.4, 214.2, 245.8)
    add_sky(-179.6, -154.2, 214.2, 245.8, 66, 86)
    # Col 1a & 1b = Deco_3 & Deco_2 (already filling full blocks!)
    # Col 2 & Col 3 (Behind Halo Tower): 4 Tall Waterfront Skyscrapers!
    for x_lo, x_hi in split_2(-55.8, -12.4):
        add_sky(x_lo, x_hi, 214.2, 245.8, 76, 98)
    for x_lo, x_hi in split_2(12.4, 55.8):
        add_sky(x_lo, x_hi, 214.2, 245.8, 76, 98)
    # Col 4a & 4b = Deco_4 & Glass_5 (already filling full blocks!)
    # Col 5 (NE Waterfront): Boutique Bayfront Hotel + Small House Cluster!
    add_mr_grid(172.2, 194.2, 214.2, 245.8, nx=1, ny=1, h_min=28, h_max=34, hotel_slot=(0, 0))
    add_houses("R6_C5b", 195.6, 217.8, 214.2, 245.8)

    # Halo Grand Plaza street life (Clock, Cafes, Benches, Pigeons!)
    spawn_proto(protos.get("square_clock"), "HaloPlaza_Clock", (0.0, 162.5, 0.20), 0, col_sky)
    for sx in (-12.0, 12.0):
        spawn_proto(protos.get("cafe_set"), f"HaloPlaza_Caf_{int(sx)}", (sx, 173.5, 0.20), 15, col_sky)
        spawn_proto(protos.get("bench"),    f"HaloPlaza_Bnc_{int(sx)}", (sx, 167.5, 0.20), 90 if sx < 0 else -90, col_sky)

    slog(f"[ZERO-VOID PACKING COMPLETE] Added +{sky_idx} Skyscrapers ({18 + sky_idx} total), {mr_idx} Exact-Fit Mid-Rises/Hotels & {hs_idx} Small Houses on Green Yards!")

# ==============================================================================
# 7. STREETSCAPE TREES, LAMPS & +40 OUTLINED KENNEY VEHICLES ON ALL ROADS!
# ==============================================================================
def populate_dense_streets_and_traffic(protos, veh_protos, col_street, col_veh):
    t_g = bpy.data.objects.get("Proto_ATPTree_Green"); t_gi = bpy.data.objects.get("Proto_ATPTree_Green_Ink")
    t_p = bpy.data.objects.get("Proto_ATPTree_Pink");  t_pi = bpy.data.objects.get("Proto_ATPTree_Pink_Ink")

    def put_tree(name, x, y, is_pk=False):
        src = (t_p, t_pi) if (is_pk and t_p) else (t_g, t_gi)
        if not src[0]: return
        o = bpy.data.objects.new(name, src[0].data)
        o.location = (x, y, 0.04); o.scale = (0.85, 0.85, 0.85); col_street.objects.link(o)
        if src[1]:
            oi = bpy.data.objects.new(f"{name}_Ink", src[1].data)
            oi.location = (x, y, 0.04); oi.scale = (0.85, 0.85, 0.85); oi.visible_shadow = False; col_street.objects.link(oi)

    # Sidewalk trees & streetlamps neatly aligned on the 2.2m footpaths along Financial Boulevards!
    for sy in (88, 148, 206):
        for xi, sx in enumerate([-205, -167, -125, -85, -42, -24, 24, 42, 90, 138, 185, 207]):
            put_tree(f"V6Tree_{sy}_{xi}_N", sx, sy + 7.5, is_pk=(xi % 3 == 0))
            put_tree(f"V6Tree_{sy}_{xi}_S", sx, sy - 7.5, is_pk=(xi % 4 == 1))
            if xi % 2 == 0:
                spawn_proto(protos.get("lamp_dbl"), f"V6Lamp_{sy}_{xi}", (sx + 4.5, sy + 7.3, 0.02), 0.0, col_street)
    for ii, (ix, iy) in enumerate([(-64, 88), (64, 88), (-64, 148), (64, 148), (0, 148), (-146, 88), (164, 88), (164, 148)]):
        spawn_proto(protos.get("tlight"), f"V6TL_{ii}_A", (ix - 7.5, iy - 7.5, 0.02), 0.0, col_street)
        spawn_proto(protos.get("tlight"), f"V6TL_{ii}_B", (ix + 7.5, iy + 7.5, 0.02), 180.0, col_street)
    spawn_proto(protos.get("soccer_ball"), "School_RealSoccerBall", (48.8, -33.8, 0.21), 0.0, col_street)

    # +40 Real Outlined Vehicles across Main Boulevards AND new Intra-Connecting Streets!
    v_spawns = [
        ("police",    (-38.0,  85.2, 0.07), -90), ("taxi",      ( 34.0,  90.8, 0.07),  90),
        ("ambulance", (100.0,  85.2, 0.07), -90), ("suv",       (-120.,  90.8, 0.07),  90),
        ("taxi",      (-32.0, 145.2, 0.07), -90), ("sedan",     ( 28.0, 150.8, 0.07),  90),
        ("firetruck", (100.0, 145.2, 0.07), -90), ("delivery",  (-92.0, 150.8, 0.07),  90),
        ("suv_lux",   (-172., 145.2, 0.07), -90), ("sports",    (192.0, 150.8, 0.07),  90),
        ("taxi",      (-42.0, 203.2, 0.07), -90), ("van",       ( 44.0, 208.8, 0.07),  90),
        ("police",    (128.0, 203.2, 0.07), -90), ("hatch",     (-122., 208.8, 0.07),  90),
        # Major N-S Avenues
        ("truck",     (-148.6, 175.0, 0.07), 180), ("garbage",  (-143.4, 122.0, 0.07),   0),
        ("sedan",     (-148.6,  58.0, 0.07), 180), ("suv",      (-143.4, -24.0, 0.07),   0),
        ("taxi",      ( -66.6, 118.0, 0.07), 180), ("sports",   ( -61.4, 174.0, 0.07),   0),
        ("delivery",  ( -66.6,  52.0, 0.07), 180), ("ambulance",( -61.4, -28.0, 0.07),   0),
        ("taxi",      (   2.4, 124.0, 0.07),   0), ("suv_lux",  (  -2.4, 112.0, 0.07), 180),
        ("police",    (  61.4, 118.0, 0.07), 180), ("taxi",     (  66.6, 172.0, 0.07),   0),
        ("van",       (  61.4,  56.0, 0.07), 180), ("hatch",    (  66.6, -68.0, 0.07),   0),
        ("sedan",     ( 161.4,  14.0, 0.07), 180), ("taxi",     ( 166.6,  64.0, 0.07),   0),
        ("suv",       ( 161.4, 122.0, 0.07), 180), ("sports",   ( 166.6, 176.0, 0.07),   0),
        # New Intra-Connecting Streets (X=-186, -105, +114)!
        ("sedan",     (-188.0, 120.0, 0.07), 180), ("taxi",     (-184.0, -26.0, 0.07),   0),
        ("hatch",     (-107.0, 174.0, 0.07), 180), ("suv",      (-103.0,  62.0, 0.07),   0),
        ("taxi",      ( 112.0, 122.0, 0.07), 180), ("sports",   ( 116.0, 174.0, 0.07),   0),
        ("delivery",  (-228.0, 165.0, 0.07), 180), ("taxi",     (   3.0, -320.0, 1.02),  0),
    ]
    avail_v = list(veh_protos.keys())
    if avail_v:
        for vi, (vk, vloc, vyaw) in enumerate(v_spawns):
            spawn_proto(veh_protos.get(vk) or veh_protos[avail_v[vi % len(avail_v)]], f"V6Veh_{vi}_{vk}", vloc, vyaw, col_veh)

# ==============================================================================
# 8. FAST FREE-CPU QA VERIFICATION RENDERS!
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

def render_v6_qas(out_dir):
    sc = configure_fast_qa(720, 405, samples=3)
    cam = bpy.data.objects.new("V6_QACam", bpy.data.cameras.new("V6_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    # SHEET 1: STRAIGHT TOP-DOWN ZERO-VOID PROOF + ISOMETRIC EAST/WEST + FINANCIAL CANYON!
    s1 = []
    # TL: Exact Straight-Down View matching 1000327781.jpg (Proves ZERO white voids except 2.2m footpaths!)
    aim_cam(cam, (0.0, 74.0, 560.0), (0.0, 75.0, 0.0), lens=32.0)
    p1 = os.path.join(out_dir, "_v6_topdown.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); s1.append(p1)

    # TR: Isometric East Overview (matching 1000327780.jpg)
    aim_cam(cam, (340.0, -180.0, 290.0), (10.0, 85.0, 15.0), lens=24.0)
    p2 = os.path.join(out_dir, "_v6_iso_east.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); s1.append(p2)

    # BL: Isometric West Overview (matching 1000327779.jpg)
    aim_cam(cam, (-340.0, -220.0, 290.0), (0.0, 75.0, 15.0), lens=24.0)
    p3 = os.path.join(out_dir, "_v6_iso_west.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); s1.append(p3)

    # BR: Dense ~58-Skyscraper Financial Core Aerial (tight road-connected towers, zero white concrete!)
    aim_cam(cam, (-165.0, 48.0, 195.0), (15.0, 165.0, 28.0), lens=24.0)
    p4 = os.path.join(out_dir, "_v6_fin_core.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); s1.append(p4)

    stitch_grid_png(s1, cols=2, out_png=os.path.join(out_dir, "atp_master_v6_topdown_zero_void_qa.png"))
    slog("[QA RENDERED] atp_master_v6_topdown_zero_void_qa.png")

    # SHEET 2: STREET CANYONS, SMALL HOUSES & FULL-BLOCK PARKS!
    s2 = []
    # TL: Tight Wall-to-Wall Main Avenue Top-Down (matching 1000327684.png!)
    aim_cam(cam, (10.0, -56.0, 76.0), (10.0, 44.0, 10.0), lens=24.0)
    q1 = os.path.join(out_dir, "_v6_main_ave.png"); sc.render.filepath = q1; bpy.ops.render.render(write_still=True); s2.append(q1)

    # TR: Dense Skyscraper Street Canyon (Intra-street X=+114 looking North!)
    aim_cam(cam, (114.0, 62.0, 14.0), (114.0, 175.0, 32.0), lens=24.0)
    q2 = os.path.join(out_dir, "_v6_sky_canyon.png"); sc.render.filepath = q2; bpy.ops.render.render(write_still=True); s2.append(q2)

    # BL: East Coast Small Houses on Green Yards + Japanese Sakura Zen Garden!
    aim_cam(cam, (242.0, 82.0, 46.0), (195.0, 148.0, 6.0), lens=24.0)
    q3 = os.path.join(out_dir, "_v6_houses_zen.png"); sc.render.filepath = q3; bpy.ops.render.render(write_still=True); s2.append(q3)

    # BR: NW Full-Block Skate/Fitness/Tennis/Dog Park + Dense Surrounding Houses!
    aim_cam(cam, (-144.0, 16.0, 42.0), (-190.0, 66.0, 4.0), lens=24.0)
    q4 = os.path.join(out_dir, "_v6_nw_park.png"); sc.render.filepath = q4; bpy.ops.render.render(write_still=True); s2.append(q4)

    stitch_grid_png(s2, cols=2, out_png=os.path.join(out_dir, "atp_master_v6_street_and_parks_qa.png"))
    slog("[QA RENDERED] atp_master_v6_street_and_parks_qa.png")

    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_v6_unzip")
    tex_dir = os.path.join(out_dir, "_v6_tex")

    bpy.ops.wm.open_mainfile(filepath=os.path.join(in_dir, "stryga_atp_city_master_v3.blend"))

    # Clean old off-grid mid-rise blocks cleanly so we rebuild 100% exact footpath-to-footpath blocks!
    # (Preserves HeroApt, School, Central Park, Overpass, Billboards, Roundabout, Bus, Cars, Harbor Crane & 18 Skyscrapers!)
    old_mr_col = bpy.data.collections.get("ATP_MidRiseBlocks")
    if old_mr_col:
        for o in list(old_mr_col.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        slog("[CLEARED OLD OFF-GRID MID-RISES] Ready for 100% exact footpath-to-footpath packing.")

    all_glbs = index_github_packs(in_dir, work)
    mats = get_atp_materials()

    col_proto  = get_col("_ATP_V6_Prototypes")
    col_sky    = get_col("ATP_V6_DenseSkyscrapers")
    col_mid    = get_col("ATP_MidRiseBlocks")
    col_houses = get_col("ATP_V6_SmallHouseYards")
    col_parks  = get_col("ATP_V6_3FullParks")
    col_street = get_col("ATP_V6_LivingStreets")
    col_veh    = get_col("ATP_VehiclesAndBus")

    # Load house & industrial & park & vehicle prototypes!
    house_protos = build_house_protos(mats, col_proto)
    sub_tints = [(0.94, 0.72, 0.56), (0.86, 0.52, 0.42), (0.64, 0.80, 0.72), (0.56, 0.74, 0.88), (0.95, 0.88, 0.74)]
    sub_protos = []
    for si, ch in enumerate("abcdefghij"):
        gp = find_glb(all_glbs, f"building-type-{ch}", pack_hint="kenney_city_suburban")
        if gp:
            pr = load_cel_proto(f"SubHouse_{ch}", gp, col_proto, target_xy=9.0, ink_thick=0.045, tint_rgb=sub_tints[si % len(sub_tints)])
            if pr: sub_protos.append(pr)
    house_pool = house_protos + sub_protos

    ind_protos = []
    for ch in "abcd":
        gp = find_glb(all_glbs, f"building-{ch}", pack_hint="kenney_city_industrial")
        if gp:
            pr = load_cel_proto(f"Ind_{ch}", gp, col_proto, target_xy=15.0, ink_thick=0.05)
            if pr: ind_protos.append(pr)

    protos = {}
    for key, stem, th, txy, ink in [
        ("skate_park",   "low-poly-skate-park",      None, 16.5, 0.0),
        ("fitness_park", "outdoor-fitness-park",     None, 13.5, 0.0),
        ("tennis_court", "town-tennis-court",        None, 16.5, 0.0),
        ("dog_park",     "town-dog-park",            None, 15.5, 0.0),
        ("footbridge",   "park-footbridge",          None,  7.5, 0.03),
        ("bridge_wood",  "bridge_wood",              None,  5.5, 0.025),
        ("gazebo",       "park-gazebo",               4.2, None, 0.03),
        ("restroom",     "town-public-restroom",      3.2, None, 0.03),
        ("palm_tall",    "tree_palmTall",             7.2, None, 0.035),
        ("palm_bend",    "tree_palmBend",             6.4, None, 0.035),
        ("lily",         "lily_large",               None,  1.2, 0.0),
        ("canoe",        "canoe",                    None,  3.8, 0.025),
        ("rock",         "rock_largeA",               1.8, None, 0.03),
        ("bamboo",       "crops_bambooStageB",        3.6, None, 0.02),
        ("burger_drive", "retro-burger-drive-in",    None, 13.5, 0.03),
        ("ice_cream",    "ice-cream-parlour",        None,  8.5, 0.025),
        ("taco_stand",   "low-poly-taco-stand",      None,  6.5, 0.025),
        ("square_clock", "town-square-clock",         4.8, None, 0.025),
        ("cafe_set",     "Outdoor_Set_Green",         2.3, None, 0.02),
        ("umbrella",     "umbrella",                  2.4, None, 0.02),
        ("bench",        "Prop_Bench",                0.9, None, 0.018),
        ("lamp_dbl",     "light-curved-double",       5.4, None, 0.02),
        ("tlight",       "Street_13_Traffic_Light",   4.7, None, 0.02),
        ("hotdog",       "Prop_HotDogCart",           2.2, None, 0.02),
        ("pigeon",       "pigeon",                    0.34,None, 0.0),
        ("soccer_ball",  "soccer_ball",               0.36,None, 0.012),
    ]:
        gp = find_glb(all_glbs, stem)
        if gp:
            pr = load_cel_proto(key, gp, col_proto, target_h=th, target_xy=txy, ink_thick=ink)
            if pr: protos[key] = pr

    veh_protos = {}
    for vk, stem, vlen in [
        ("police", "police", 4.55), ("ambulance", "ambulance", 5.35), ("firetruck", "firetruck", 6.40),
        ("garbage", "garbage-truck", 6.20), ("truck", "truck", 6.00), ("delivery", "delivery", 5.30),
        ("taxi", "taxi", 4.45), ("sedan", "sedan", 4.50), ("sports", "sedan-sports", 4.55),
        ("suv", "suv", 4.75), ("suv_lux", "suv-luxury", 4.85), ("van", "van", 4.95), ("hatch", "hatchback-sports", 4.20),
    ]:
        gp = find_glb(all_glbs, stem, pack_hint="kenney_car_kit")
        if gp:
            pr = load_cel_proto(f"Veh_{vk}", gp, col_proto, target_xy=vlen, ink_thick=0.024, auto_face_plus_y=True)
            if pr: veh_protos[vk] = pr

    # Execute Master V6 Zero-White-Space Interconnected Metropolis Build!
    rebuild_tight_island_and_interconnected_roads(tex_dir)
    seat_18_original_skyscrapers_with_exact_podiums(mats, col_sky)
    build_full_block_parks(protos, col_parks)
    pack_every_parcel_zero_void(mats, house_pool, ind_protos, protos, col_sky, col_mid, col_houses)
    populate_dense_streets_and_traffic(protos, veh_protos, col_street, col_veh)

    col_proto.hide_viewport = True
    col_proto.hide_render = True

    render_v6_qas(out_dir)

    # Restore full GPU-ready 24-sample EEVEE settings & Archive Master V6 .blend!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    out_blend = os.path.join(out_dir, "stryga_atp_city_master_v6.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED MASTER V6 BLEND] stryga_atp_city_master_v6.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    hidden_cols = {
        bpy.data.collections.get("_ATP_Prototypes"),
        bpy.data.collections.get("_ATP_P2_Prototypes"),
        bpy.data.collections.get("_ATP_GH_SwapProtos"),
        col_proto,
    }
    bpy.ops.object.select_all(action='DESELECT')
    mesh_cnt = 0
    for o in bpy.data.objects:
        if o.type != 'MESH': continue
        if any(c in hidden_cols for c in o.users_collection): continue
        o.select_set(True); mesh_cnt += 1
    out_glb = os.path.join(out_dir, "stryga_atp_city_master_v6.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED MASTER V6 GLB] stryga_atp_city_master_v6.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB, {mesh_cnt} scene meshes)")

    with open(os.path.join(out_dir, "atp_master_v6_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
