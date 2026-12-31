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
    img = bpy.data.images.new("_tmp_v4", width=w, height=h, alpha=True)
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

def make_tex_mat(name, png_path, rough=0.80, spec=0.07, emit_str=0.0, repeat=True):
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

def make_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0, tile_w=10.0, tile_h=14.0, top_mat=None):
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

def make_cyl(name, center, r1, h, mat, col, segs=22, rot_deg=(0, 0, 0), r2=None, ink=0.0, sx_scale=1.0, sy_scale=1.0):
    r2 = r1 if r2 is None else r2
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h)
    for v in bm.verts:
        v.co.x *= sx_scale; v.co.y *= sy_scale
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); set_smooth(me)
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

def world_xy_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [p.x for p in pts]; ys = [p.y for p in pts]
    return min(xs), max(xs), min(ys), max(ys)

# ==============================================================================
# 1. UNZIP & INDEX GITHUB 3D PACKS + UNIFIED A-TA-PLACE CEL-SHADING CONVERTER!
# ==============================================================================
def index_github_packs(in_dir, work_dir):
    os.makedirs(work_dir, exist_ok=True)
    for fn in sorted(os.listdir(in_dir)):
        if fn.lower().endswith(".zip"):
            zp = os.path.join(in_dir, fn)
            dst = os.path.join(work_dir, os.path.splitext(fn)[0])
            os.makedirs(dst, exist_ok=True)
            try:
                with zipfile.ZipFile(zp) as zf: zf.extractall(dst)
            except Exception as e:
                slog(f"  [WARN ZIP] {fn}: {e}")
    by_pack = {}
    all_glbs = []
    for root, _, fs in os.walk(work_dir):
        for fn in fs:
            if fn.lower().endswith(".glb"):
                p = os.path.join(root, fn)
                all_glbs.append(p)
                rel = os.path.relpath(p, work_dir).split(os.sep)[0]
                by_pack.setdefault(rel, []).append(p)
    all_glbs.sort()
    for k in by_pack: by_pack[k].sort()
    slog(f"[INDEXED GITHUB GLBs] {len(all_glbs)} clean GLBs across {len(by_pack)} packs.")
    return by_pack, all_glbs

def find_glb(all_glbs, stem, pack_hint=None):
    st = stem.lower()
    if pack_hint:
        hit = next((p for p in all_glbs if pack_hint.lower() in p.lower() and os.path.splitext(os.path.basename(p))[0].lower() == st), None)
        if hit: return hit
    hit = next((p for p in all_glbs if os.path.splitext(os.path.basename(p))[0].lower() == st), None)
    if hit: return hit
    return next((p for p in all_glbs if st in os.path.basename(p).lower()), None)

def apply_atp_cel_material_calibration(obj, tint_rgb=None):
    """Calibrates imported GLB materials to exact A-ta-place matte storybook cel look
       (works identically in Blender EEVEE AND Android GLB 3D viewer — zero dark muddy or shiny plastic!)"""
    for mat in obj.data.materials:
        if not mat or not mat.use_nodes: continue
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if not bsdf: continue
        # Matte storybook cel shading (high roughness, low specular, low metallic)
        bsdf.inputs["Roughness"].default_value = max(0.76, min(0.90, bsdf.inputs["Roughness"].default_value + 0.20))
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.08
        if bsdf.inputs["Metallic"].default_value > 0.3:
            bsdf.inputs["Metallic"].default_value = 0.15
        # Soften overly harsh emissive if present on Shuriken/Mehpoly palettes
        if "Emission Strength" in bsdf.inputs and bsdf.inputs["Emission Strength"].default_value > 0.35:
            bsdf.inputs["Emission Strength"].default_value = 0.18
        # Lift overly dark untextured base colors into airy storybook tones (plus optional warm tint!)
        bc = bsdf.inputs["Base Color"]
        if not bc.is_linked:
            r, g, b, a = bc.default_value
            if tint_rgb is not None and (r + g + b) > 0.18:
                r = r * 0.65 + srgb(tint_rgb[0]) * 0.35
                g = g * 0.65 + srgb(tint_rgb[1]) * 0.35
                b = b * 0.65 + srgb(tint_rgb[2]) * 0.35
            bc.default_value = (min(0.96, r), min(0.96, g), min(0.96, b), a)

def load_cel_proto(key, glb_path, col_proto, target_h=None, target_xy=None, ink_thick=0.025,
                   max_ink_verts=4200, auto_face_plus_y=False, tint_rgb=None):
    if not glb_path or not os.path.exists(glb_path):
        return None
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=glb_path)
    except Exception as e:
        slog(f"  [SKIP] {key}: {e}")
        return None
    ms = []
    for o in [x for x in bpy.data.objects if x not in before]:
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw; ms.append(o)
        else:
            bpy.data.objects.remove(o, do_unlink=True)
    if not ms:
        return None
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
    if target_xy is not None:
        sc = target_xy / max(dx, dy, 1e-4)
    elif target_h is not None:
        sc = target_h / max(dz, 1e-4)
    else:
        sc = 1.0
    cx_m, cy_m, z0 = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1]), mn[2]
    new_co = (coords - np.array([cx_m, cy_m, z0], dtype=np.float32)) * sc
    for v, nc in zip(obj.data.vertices, new_co):
        v.co = Vector((float(nc[0]), float(nc[1]), float(nc[2])))
    obj.data.update()

    apply_atp_cel_material_calibration(obj, tint_rgb=tint_rgb)
    obj.name = f"Proto_V4_{key}"
    link_only(obj, col_proto)
    ink_o = add_ink_hull(obj, ink_thick, col_proto, max_verts=max_ink_verts) if ink_thick > 0 else None
    final_dx, final_dy, final_dz = dx * sc, dy * sc, dz * sc
    return {"me": obj.data, "ink": (ink_o.data if ink_o else None), "w": final_dx, "d": final_dy, "h": final_dz}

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
# 2. STRICT 2D ZERO-OVERLAP OCCUPANCY ENGINE (ROADS + ALL EXISTING BUILDINGS!)
# ==============================================================================
class CityOccupancy:
    def __init__(self):
        self.boxes = []  # (label, x0, x1, y0, y1)
        # Road bands (asphalt + 2.2m sidewalk clearance on both sides!)
        self.road_xs = [(-234.0, -218.0), (-154.5, -137.5), (-72.5, -55.5), (-9.8, 9.8), (55.5, 72.5), (155.5, 172.5), (218.0, 234.0)]
        self.road_ys = [(-111.5, -96.5), (-56.5, -39.5), (-16.5, 0.5), (23.5, 40.5), (79.5, 96.5), (139.5, 156.5), (197.5, 214.5), (246.5, 261.5)]
        # Hard-protected landmark zones (Hero Apt + Alley, School Campus, Central Park, Halo Grand Plaza!)
        self.add("HeroApt_Alley", -32.5, -11.5, -40.5, -16.0)
        self.add("SchoolCampus",   12.0,  56.8, -40.8, -15.2)
        self.add("CentralPark",    71.5, 156.5, -41.0,  49.0)
        self.add("HaloGrandPlaza",-23.5,  23.5, 155.0, 199.5)
        self._scan_existing_scene()

    def _scan_existing_scene(self):
        for cname in ("ATP_IconicSkyscrapers", "ATP_MidRiseBlocks"):
            c = bpy.data.collections.get(cname)
            if not c: continue
            for o in c.objects:
                if o.type != 'MESH' or o.name.endswith("_Ink"): continue
                if any(o.name.startswith(p) for p in ("MB_", "ExpMR_", "HaloTower_Podium", "DiagPyramid_Tower",
                                                      "OvalSail_Body", "CylTower_", "BlueGoldSlab_Body",
                                                      "DecoB_", "GlassB_", "ObsTower_Body")):
                    x0, x1, y0, y1 = world_xy_bbox(o)
                    self.add(o.name, x0, x1, y0, y1)
        slog(f"[OCCUPANCY LOCKED] Registered {len(self.boxes)} protected buildings/zones + all avenues/cross-streets.")

    def add(self, label, x0, x1, y0, y1):
        self.boxes.append((label, x0, x1, y0, y1))

    def hits_road(self, x0, x1, y0, y1):
        # Allow Halo Plaza middle gap (X in [-9.8, 9.8] only blocked south of Y=155 and north of Y=199!)
        for rx0, rx1 in self.road_xs:
            if x1 > rx0 and x0 < rx1:
                return True
        for ry0, ry1 in self.road_ys:
            if y1 > ry0 and y0 < ry1:
                return True
        return False

    def is_free(self, x0, x1, y0, y1, pad=1.6):
        if x0 < -218.0 or x1 > 218.0 or y0 < -96.0 or y1 > 246.0:
            return False
        if self.hits_road(x0, x1, y0, y1):
            return False
        for _, bx0, bx1, by0, by1 in self.boxes:
            if (x1 + pad > bx0) and (x0 - pad < bx1) and (y1 + pad > by0) and (y0 - pad < by1):
                return False
        return True

    def reserve(self, label, cx, cy, w, d, pad=1.4):
        x0, x1 = cx - w * 0.5, cx + w * 0.5
        y0, y1 = cy - d * 0.5, cy + d * 0.5
        if not self.is_free(x0, x1, y0, y1, pad=pad):
            return False
        self.add(label, x0, x1, y0, y1)
        return True

# ==============================================================================
# 3. CUSTOM STORYBOOK HOTELS, RESTAURANT SIGNS & SKYSCRAPER RETAIL PODIUMS!
# ==============================================================================
def bake_sign_mat(tex_dir, name, bg_rgb, accent_rgb, pattern="hotel"):
    os.makedirs(tex_dir, exist_ok=True)
    p = os.path.join(tex_dir, f"sign_v4_{name}.png")
    W, H = 512, 160
    arr = np.ones((H, W, 4), dtype=np.float32)
    arr[:, :, :3] = bg_rgb
    ink = np.array([0.12, 0.13, 0.22], dtype=np.float32)
    arr[:10, :, :3] = ink; arr[-10:, :, :3] = ink; arr[:, :10, :3] = ink; arr[:, -10:, :3] = ink
    arr[14:22, 14:-14, :3] = accent_rgb; arr[-22:-14, 14:-14, :3] = accent_rgb
    # Bold graphic icon + stylized block bars (crisp & readable at 1080p!)
    yy, xx = np.mgrid[0:H, 0:W]
    if pattern == "hotel":
        # 5 glowing golden stars + bold "H" emblem!
        for sx in (100, 178, 256, 334, 412):
            d = np.sqrt((xx - sx) ** 2 + (yy - 80) ** 2)
            arr[d < 24, :3] = accent_rgb
            arr[(d >= 24) & (d <= 29), :3] = ink
    elif pattern == "diner":
        arr[44:116, 40:472, :3] = [0.98, 0.94, 0.80]
        for bx in (80, 180, 280, 380):
            arr[((xx - bx) ** 2 + (yy - 80) ** 2) < 22 ** 2, :3] = accent_rgb
    else:
        for bx in range(44, 468, 56):
            arr[44:116, bx:bx + 36, :3] = accent_rgb
    save_rgba_png(arr, p)
    return make_tex_mat(f"ATP_Sign_{name}", p, rough=0.55, spec=0.10, emit_str=0.25, repeat=False)

def build_grand_hotel(name, cx, cy, w, d, h, yaw_deg, col, fac_mat, sign_mat, awn_mat, roof_mat):
    """Builds a classic A-ta-place Grand Downtown Hotel w/ 2-story marble lobby podium,
       cantilevered porte-cochère canopy, glowing marquee sign, striped shop awnings & rooftop pool/deck!"""
    m_cream = make_toon_mat("V4_HotelCream", (0.95, 0.92, 0.85), rough=0.78)
    m_gold  = make_toon_mat("V4_HotelGold",  (0.95, 0.76, 0.22), rough=0.42, metal=0.28)
    m_glass = make_toon_mat("V4_HotelGlass", (0.50, 0.78, 0.93), rough=0.18)
    m_pool  = make_toon_mat("V4_RoofPool",   (0.34, 0.74, 0.92), rough=0.28)
    m_red   = make_toon_mat("V4_HotelRed",   (0.86, 0.30, 0.26), rough=0.68)

    # 2-Story Grand Lobby Podium + Main Hotel Tower Shaft + Parapet Crown
    make_box(f"{name}_Podium", (cx, cy, 3.2), (w + 1.2, d + 1.2, 6.4), m_cream, col, rot_deg=(0, 0, yaw_deg), ink=0.07)
    make_box(f"{name}_GlassL", (cx, cy, 2.4), (w + 1.32, d * 0.76, 3.6), m_glass, col, rot_deg=(0, 0, yaw_deg))
    make_box(f"{name}_Shaft",  (cx, cy, 6.4 + (h - 6.4) * 0.5), (w, d, h - 6.4), fac_mat, col,
             rot_deg=(0, 0, yaw_deg), ink=0.075, tile_w=10.5, tile_h=14.0, top_mat=roof_mat)
    make_box(f"{name}_Crown",  (cx, cy, h + 0.55), (w + 0.6, d + 0.6, 1.1), m_cream, col, rot_deg=(0, 0, yaw_deg), ink=0.055, top_mat=roof_mat)
    # Rooftop Swimming Pool + Sun Deck!
    make_box(f"{name}_RoofPool", (cx, cy, h + 1.14), (w * 0.56, d * 0.42, 0.14), m_pool, col, rot_deg=(0, 0, yaw_deg), ink=0.03)
    # Glowing Rooftop HOTEL Marquee Signboard!
    make_box(f"{name}_SignFrm", (cx, cy, h + 2.85), (w * 0.64, 0.55, 2.3), m_gold, col, rot_deg=(0, 0, yaw_deg), ink=0.04)
    rad = math.radians(yaw_deg)
    make_uv_panel(f"{name}_SignF", (cx + math.sin(rad) * 0.30, cy - math.cos(rad) * 0.30, h + 2.85), w * 0.60, 2.0, sign_mat, col, rot_deg=(0, 0, yaw_deg))
    make_uv_panel(f"{name}_SignB", (cx - math.sin(rad) * 0.30, cy + math.cos(rad) * 0.30, h + 2.85), w * 0.60, 2.0, sign_mat, col, rot_deg=(0, 0, yaw_deg + 180))
    # Cantilevered Porte-Cochère Entrance Canopy facing street!
    fx, fy = cx + math.sin(rad) * (d * 0.5 + 1.9), cy - math.cos(rad) * (d * 0.5 + 1.9)
    make_box(f"{name}_Canopy", (fx, fy, 4.4), (7.6, 3.2, 0.46), m_red, col, rot_deg=(0, 0, yaw_deg), ink=0.035)
    make_box(f"{name}_CanTrim",(fx, fy, 4.68), (7.8, 3.4, 0.16), m_gold, col, rot_deg=(0, 0, yaw_deg))
    for sgn in (-3.2, 3.2):
        px = fx + math.cos(rad) * sgn; py = fy + math.sin(rad) * sgn
        make_cyl(f"{name}_Col_{int(sgn)}", (px, py, 2.2), 0.24, 4.4, m_cream, col, segs=12, ink=0.025)

def add_skyscraper_retail_podiums(col_pod, protos):
    """Wraps downtown skyscrapers with active 2-story retail/lobby podiums, glass canopies,
       outdoor cafés & street planters so NO skyscraper sits naked on flat concrete!"""
    m_cream = make_toon_mat("V4_PodCream", (0.94, 0.91, 0.84), rough=0.80)
    m_glass = make_toon_mat("V4_PodGlass", (0.50, 0.78, 0.92), rough=0.20)
    m_gold  = make_toon_mat("V4_PodGold",  (0.94, 0.74, 0.22), rough=0.45, metal=0.25)

    podium_specs = [
        ("DiagPyramid",  ( 41.0, 178.0), 23.0, 23.0),
        ("CylTower_0",   (-41.0, 178.0), 21.5, 21.5),
        ("OvalSail",     ( 94.0, 178.0), 22.0, 26.0),
        ("BlueGoldSlab", (-94.0, 178.0), 21.5, 19.5),
        ("CylTower_1",   (-126., 178.0), 20.5, 20.5),
        ("Deco_0",       (-41.0, 118.0), 25.5, 23.5),
        ("Glass_1",      ( 41.0, 118.0), 27.5, 23.5),
        ("CylTower_2",   ( 94.0, 118.0), 22.5, 22.5),
        ("ObsTower",     (-94.0, 118.0), 23.5, 21.5),
        ("Glass_6",      (-94.0,  62.0), 25.5, 23.5),
        ("Glass_7",      ( 94.0,  62.0), 25.5, 23.5),
        ("Glass_8",      (-126., 118.0), 25.5, 23.5),
        ("Glass_9",      ( 132., 118.0), 24.0, 22.0),
    ]
    for tag, (tx, ty), pw, pd in podium_specs:
        make_box(f"SkyPod_{tag}",    (tx, ty, 3.0), (pw, pd, 6.0), m_cream, col_pod, ink=0.06)
        make_box(f"SkyPodGl_{tag}",  (tx, ty, 2.2), (pw + 0.16, pd - 2.4, 3.6), m_glass, col_pod)
        make_box(f"SkyPodGl2_{tag}", (tx, ty, 2.2), (pw - 2.4, pd + 0.16, 3.6), m_glass, col_pod)
        make_box(f"SkyPodBand_{tag}",(tx, ty, 6.1), (pw + 0.4, pd + 0.4, 0.35), m_gold, col_pod, ink=0.03)
        # Outdoor cafe umbrellas & tree planters hugging each skyscraper podium!
        for sgn_x in (-1, 1):
            spawn_proto(protos.get("planter"), f"PodPlanter_{tag}_{sgn_x}", (tx + sgn_x * (pw * 0.5 + 1.4), ty - pd * 0.35, 0.02), 0, col_pod)
        spawn_proto(protos.get("cafe_set"), f"PodCafe_{tag}", (tx + pw * 0.5 + 2.2, ty + pd * 0.20, 0.02), 25, col_pod)

    # Grand Halo Tower Plaza Dressing (0, 177): Clock, Flower Beds, Outdoor Cafés, Benches & Pigeons!
    spawn_proto(protos.get("square_clock"), "HaloPlaza_Clock", (0.0, 160.5, 0.20), 0, col_pod)
    for sx in (-14.5, 14.5):
        spawn_proto(protos.get("flower_bed"), f"HaloPlaza_Flw_{int(sx)}", (sx, 162.0, 0.20), 0, col_pod)
        spawn_proto(protos.get("cafe_set"),   f"HaloPlaza_Cafe_{int(sx)}", (sx, 174.0, 0.20), 15, col_pod)
        spawn_proto(protos.get("bench"),      f"HaloPlaza_Bench_{int(sx)}", (sx, 167.5, 0.20), 90 if sx < 0 else -90, col_pod)
        spawn_proto(protos.get("lamp_classic"),f"HaloPlaza_Lamp_{int(sx)}", (sx * 0.85, 159.0, 0.20), 0, col_pod)
    for pi, (px, py) in enumerate([(-4, 163), (-2.5, 164), (3.5, 162.5), (5, 163.5)]):
        spawn_proto(protos.get("pigeon"), f"HaloPlaza_Pigeon_{pi}", (px, py, 0.20), pi * 85, col_pod)
    slog(f"[PASS SKYSCRAPER PODIUMS] Anchored {len(podium_specs)} skyscrapers + Halo Grand Plaza w/ retail bases & cafes.")

# ==============================================================================
# 4. BUILD 3 NEW DISTINCT PARKS + ENRICH CENTRAL PARK (4 UNIQUE PARKS TOTAL!)
# ==============================================================================
def build_3_new_parks_and_enrich_central(occ, protos, col_parks):
    slog("=== Building 3 New Distinct Park Designs + Enriching Central Park (4 Unique Parks!) ===")
    m_grass  = make_toon_mat("V4_ParkGrass",  (0.36, 0.74, 0.32), rough=0.86)
    m_zen_gr = make_toon_mat("V4_ZenMoss",    (0.32, 0.66, 0.36), rough=0.88)
    m_path   = make_toon_mat("V4_ParkPath",   (0.93, 0.87, 0.75), rough=0.84)
    m_board  = make_toon_mat("V4_Boardwalk",  (0.76, 0.56, 0.34), rough=0.80)
    m_pond   = make_toon_mat("V4_KoiPond",    (0.32, 0.68, 0.86), rough=0.32, spec=0.18)
    m_pag_r  = make_toon_mat("V4_PagodaRed",  (0.84, 0.26, 0.22), rough=0.68)
    m_pag_g  = make_toon_mat("V4_PagodaGold", (0.94, 0.76, 0.24), rough=0.50)

    # Reuse Part 1 rounded 3-puff cel trees (Green, Pink Sakura, Orange Autumn!)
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

    # --------------------------------------------------------------------------
    # PARK 1 ENRICHMENT: CENTRAL PARK (Bridge, Lily Pads, Canoe, Flowers, Restroom & Pigeons!)
    # --------------------------------------------------------------------------
    col_cp = get_col("ATP_CentralPark")
    spawn_proto(protos.get("footbridge"), "CPark_LakeBridge", (126.0, 1.0, 0.36), 42.0, col_cp)
    spawn_proto(protos.get("canoe"),      "CPark_LakeCanoe",  (114.0, -9.0, 0.37), 30.0, col_cp)
    spawn_proto(protos.get("restroom"),   "CPark_Restroom",   (146.0, 32.0, 0.28), -90.0, col_cp)
    for li, (lx, ly) in enumerate([(116, -2), (118, -6), (132, 10), (135, 4), (124, -12)]):
        spawn_proto(protos.get("lily"), f"CPark_Lily_{li}", (lx, ly, 0.38), li * 65, col_cp)
    for fi, (fx, fy) in enumerate([(80, 26), (94, 26), (82, 8), (104, -22), (136, -24)]):
        spawn_proto(protos.get("flower_r" if fi % 2 == 0 else "flower_y"), f"CPark_Flw_{fi}", (fx, fy, 0.28), fi * 40, col_cp)
    for pi, (px, py) in enumerate([(84, 15), (85.2, 14.5), (88, 21), (89, 20)]):
        spawn_proto(protos.get("pigeon"), f"CPark_Pigeon_{pi}", (px, py, 0.35), pi * 95, col_cp)

    # --------------------------------------------------------------------------
    # PARK 2: URBAN SKATE, FITNESS, TENNIS & DOG ACTION PARK (NW: X=-215..-157, Y=42..138!)
    # --------------------------------------------------------------------------
    if occ.reserve("Park2_ActionSouth", -186.0, 60.0, 56.0, 36.0, pad=0.5):
        make_box("Park2S_Lawn", (-186.0, 60.0, 0.12), (56.0, 36.0, 0.24), m_grass, col_parks, ink=0.05)
        make_box("Park2S_Path", (-186.0, 60.0, 0.25), (52.0, 4.2, 0.06), m_path, col_parks)
        spawn_proto(protos.get("skate_park"),   "Park2_SkatePark",   (-200.0, 68.0, 0.24),   0.0, col_parks)
        spawn_proto(protos.get("fitness_park"), "Park2_FitnessPark", (-172.0, 68.0, 0.24),  90.0, col_parks)
        spawn_proto(protos.get("tennis_court"), "Park2_TennisCourt", (-196.0, 49.5, 0.24),   0.0, col_parks)
        spawn_proto(protos.get("picnic_area"),  "Park2_Picnic",      (-170.0, 49.5, 0.24),  15.0, col_parks)
        spawn_proto(protos.get("vend_water"),   "Park2_WaterVend",   (-160.0, 58.0, 0.24), -90.0, col_parks)
        for bi, (bx, by) in enumerate([(-184, 57), (-184, 63), (-164, 63)]):
            spawn_proto(protos.get("bench"), f"Park2S_Bench_{bi}", (bx, by, 0.24), 0 if by < 60 else 180, col_parks)
        for ti, (tx, ty, c_i) in enumerate([(-211, 74, 0), (-198, 75, 1), (-182, 75, 0), (-162, 74, 2),
                                            (-211, 45, 0), (-180, 44, 1), (-162, 45, 0)]):
            put_atp_tree(f"Park2S_Tree_{ti}", tx, ty, 0.24, c_i, 1.08, ti * 50, col_parks)
        slog("  [PARK 2A OK] Urban Skate, Fitness & Tennis Action Park built at (-186, 60).")

    if occ.reserve("Park2_DogLawnNorth", -186.0, 118.0, 56.0, 40.0, pad=0.5):
        make_box("Park2N_Lawn", (-186.0, 118.0, 0.12), (56.0, 40.0, 0.24), m_grass, col_parks, ink=0.05)
        make_cyl("Park2N_Plaza",(-186.0, 118.0, 0.25), 9.0, 0.06, m_path, col_parks, segs=24)
        spawn_proto(protos.get("dog_park"),   "Park2_DogPark",   (-199.0, 124.0, 0.24),  0.0, col_parks)
        spawn_proto(protos.get("gazebo"),     "Park2_Gazebo",    (-186.0, 118.0, 0.27), 20.0, col_parks)
        spawn_proto(protos.get("flower_bed"), "Park2_Flower1",   (-174.0, 124.0, 0.24), 45.0, col_parks)
        spawn_proto(protos.get("flower_bed"), "Park2_Flower2",   (-174.0, 110.0, 0.24),-30.0, col_parks)
        spawn_proto(protos.get("hotdog"),     "Park2_HotDog",    (-165.0, 118.0, 0.24),-90.0, col_parks)
        for ti, (tx, ty, c_i) in enumerate([(-210, 134, 0), (-190, 135, 2), (-164, 134, 0),
                                            (-210, 102, 1), (-190, 101, 0), (-164, 102, 2)]):
            put_atp_tree(f"Park2N_Tree_{ti}", tx, ty, 0.24, c_i, 1.12, ti * 65, col_parks)
        slog("  [PARK 2B OK] Dog Park & Gazebo Lawn built at (-186, 118).")

    # --------------------------------------------------------------------------
    # PARK 3: JAPANESE SAKURA & ZEN KOI GARDEN (NE Waterfront next to Skyscrapers: X=174..216, Y=98..196!)
    # --------------------------------------------------------------------------
    for tag_z, cy_z in [("South", 118.0), ("North", 177.0)]:
        if occ.reserve(f"Park3_SakuraZen_{tag_z}", 195.0, cy_z, 40.0, 38.0, pad=0.5):
            make_box(f"Zen_{tag_z}_Moss", (195.0, cy_z, 0.12), (40.0, 38.0, 0.24), m_zen_gr, col_parks, ink=0.05)
            # Organic Koi Pond + Curved Wooden Footbridge + Lily Pads + Zen Boulders!
            make_cyl(f"Zen_{tag_z}_PondRim", (195.0, cy_z, 0.25), 11.2, 0.05, m_path, col_parks, segs=26, sx_scale=0.85, sy_scale=1.18)
            make_cyl(f"Zen_{tag_z}_Pond",    (195.0, cy_z, 0.28),  9.6, 0.06, m_pond, col_parks, segs=26, ink=0.04, sx_scale=0.85, sy_scale=1.18)
            spawn_proto(protos.get("bridge_wood"), f"Zen_{tag_z}_Bridge", (195.0, cy_z, 0.30), 0.0, col_parks, scale_xyz=(1.45, 1.35, 1.35))
            for li, (dx, dy) in enumerate([(-4, -5), (3, -6), (-3, 6), (4, 5)]):
                spawn_proto(protos.get("lily"), f"Zen_{tag_z}_Lily_{li}", (195.0 + dx, cy_z + dy, 0.32), li * 75, col_parks)
            for ri, (dx, dy) in enumerate([(-11, -9), (10, -8), (-10, 9), (11, 10)]):
                spawn_proto(protos.get("rock"), f"Zen_{tag_z}_Rock_{ri}", (195.0 + dx, cy_z + dy, 0.24), ri * 80, col_parks)
            # Iconic Red-Roof Japanese Pagoda Viewing Pavilion on South Garden, Ring Sculpture on North Garden!
            if tag_z == "South":
                px, py = 207.5, cy_z + 11.5
                make_box("Zen_PagBase", (px, py, 0.45), (5.2, 5.2, 0.45), m_path, col_parks, ink=0.03)
                for cx_p in (-2.0, 2.0):
                    for cy_p in (-2.0, 2.0):
                        make_cyl(f"Zen_PagCol_{int(cx_p)}_{int(cy_p)}", (px + cx_p, py + cy_p, 2.0), 0.16, 2.9, m_pag_r, col_parks, segs=10, ink=0.02)
                make_cyl("Zen_PagRoof1", (px, py, 3.8), 4.2, 1.1, m_pag_r, col_parks, segs=4, rot_deg=(0, 0, 45), r2=1.4, ink=0.04)
                make_cyl("Zen_PagRoof2", (px, py, 4.9), 2.5, 0.9, m_pag_r, col_parks, segs=4, rot_deg=(0, 0, 45), r2=0.2, ink=0.03)
                make_cyl("Zen_PagFin",   (px, py, 5.65), 0.14, 0.8, m_pag_g, col_parks, segs=10)
            else:
                spawn_proto(protos.get("statue_ring"), "Zen_NorthSculpture", (207.5, cy_z + 10.0, 0.24), 35.0, col_parks)
            # Lush Sakura Pink & Autumn Maple Canopy encircling the Koi Pond!
            for ti, (dx, dy, c_i) in enumerate([(-15, -14, 1), (-6, -15, 2), (8, -15, 1), (15, -12, 1),
                                                (-16, 0, 1), (-15, 14, 2), (-4, 15, 1), (14, 14, 1)]):
                put_atp_tree(f"Zen_{tag_z}_Sakura_{ti}", 195.0 + dx, cy_z + dy, 0.24, c_i, 1.18, ti * 52, col_parks)
            for bi, (dx, dy) in enumerate([(-13, -5), (-13, 5), (13, -4)]):
                spawn_proto(protos.get("bamboo"), f"Zen_{tag_z}_Bamb_{bi}", (195.0 + dx, cy_z + dy, 0.24), bi * 40, col_parks)
            slog(f"  [PARK 3 OK] Japanese Sakura & Zen Koi Garden ({tag_z}) built at (195, {cy_z}).")

    # --------------------------------------------------------------------------
    # PARK 4: PALM BEACH & WATERFRONT BOARDWALK PARK (East Coast next to Beach: X=174..216, Y=2..78!)
    # --------------------------------------------------------------------------
    for tag_b, cy_b, bh_b in [("South", 12.0, 21.0), ("North", 60.0, 36.0)]:
        if occ.reserve(f"Park4_PalmBoardwalk_{tag_b}", 195.0, cy_b, 40.0, bh_b, pad=0.5):
            make_box(f"PalmPk_{tag_b}_Lawn",  (195.0, cy_b, 0.12), (40.0, bh_b, 0.24), m_grass, col_parks, ink=0.05)
            make_box(f"PalmPk_{tag_b}_Deck",  (205.0, cy_b, 0.26), (14.0, bh_b - 3.0, 0.08), m_board, col_parks, ink=0.03)
            if tag_b == "South":
                spawn_proto(protos.get("ice_cream"), "PalmPk_IceCream", (184.0, cy_b, 0.24), 90.0, col_parks)
                spawn_proto(protos.get("taco_stand"),"PalmPk_Taco",     (194.0, cy_b - 5.0, 0.24), 90.0, col_parks)
            else:
                spawn_proto(protos.get("burger_drive"), "PalmPk_BeachDiner", (185.0, cy_b + 6.0, 0.24), 90.0, col_parks)
                spawn_proto(protos.get("cafe_set"),     "PalmPk_Cafe1",      (204.0, cy_b + 8.0, 0.28), 20.0, col_parks)
                spawn_proto(protos.get("cafe_set"),     "PalmPk_Cafe2",      (204.0, cy_b - 6.0, 0.28),-15.0, col_parks)
                spawn_proto(protos.get("hotdog"),       "PalmPk_HotDog",     (196.0, cy_b - 10.0, 0.24), 45.0, col_parks)
            # Tropical Palm Trees + Beach Umbrellas!
            for pi, (dx, dy) in enumerate([(-15, -bh_b * 0.35), (-15, bh_b * 0.35), (15, -bh_b * 0.35), (15, 0), (15, bh_b * 0.35), (0, bh_b * 0.36)]):
                spawn_proto(protos.get("palm_tall" if pi % 2 == 0 else "palm_bend"), f"PalmPk_{tag_b}_Palm_{pi}", (195.0 + dx, cy_b + dy, 0.24), pi * 63, col_parks)
            for ui, dy_u in enumerate((-bh_b * 0.25, bh_b * 0.25)):
                spawn_proto(protos.get("umbrella"), f"PalmPk_{tag_b}_Umb_{ui}", (208.0, cy_b + dy_u, 0.30), ui * 45, col_parks)
            slog(f"  [PARK 4 OK] Palm Beach & Waterfront Boardwalk Park ({tag_b}) built at (195, {cy_b}).")

    # Also add Tropical Palm Groves onto the East Sandy Beach Cove (X=246, Y=12)!
    for pi, (px, py) in enumerate([(240, -14), (242, 0), (241, 14), (240, 28), (245, 38)]):
        spawn_proto(protos.get("palm_tall" if pi % 2 == 0 else "palm_bend"), f"EastBeach_Palm_{pi}", (px, py, -0.68), pi * 55, col_parks)

# ==============================================================================
# 5. FILL EVERY HOLLOW LOT WITH HOTELS, RESTAURANTS, MALLS, CIVIC & COMMERCIAL INFILL!
# ==============================================================================
def populate_dense_hotels_restaurants_and_infill(occ, protos, comm_protos, ind_protos, tex_dir, col_dense):
    slog("=== Populating Grand Hotels, Restaurants, Malls, Civic Landmarks & Dense Commercial Infill ===")
    rng = random.Random(2027)

    # Reuse Part 1 airy pastel facade & roof materials so Grand Hotels match A-ta-place 100%!
    fac_pool = [m for m in bpy.data.materials if m.name.startswith("Mat_FacF_mr_")]
    roof_pool = [m for m in bpy.data.materials if m.name.startswith("ATP_Roof_")]
    awn_pool = [m for m in bpy.data.materials if m.name.startswith("ATP_AwnStripe_")]
    if not fac_pool:
        fac_pool = [make_toon_mat("V4_HotF_Fallback", (0.93, 0.72, 0.55))]
    if not roof_pool:
        roof_pool = [make_toon_mat("V4_HotR_Fallback", (0.90, 0.60, 0.38))]
    if not awn_pool:
        awn_pool = [make_toon_mat("V4_HotA_Fallback", (0.86, 0.30, 0.26))]

    sign_hotel  = bake_sign_mat(tex_dir, "hotel_gold", (0.20, 0.28, 0.48), (0.97, 0.78, 0.22), "hotel")
    sign_hotel2 = bake_sign_mat(tex_dir, "hotel_red",  (0.84, 0.28, 0.24), (0.98, 0.88, 0.46), "hotel")
    sign_diner  = bake_sign_mat(tex_dir, "diner",      (0.22, 0.60, 0.64), (0.92, 0.32, 0.26), "diner")

    # A) 5 GRAND DOWNTOWN HOTELS (Anchoring Main Ave, Park-View, Financial Core & Bayfront!)
    hotel_specs = [
        ("Hotel_GrandMainE",   (  22.0,  62.0), 19.0, 22.0, 34.0,  90.0, 0, sign_hotel),   # Fills prime Main Ave East gap!
        ("Hotel_ParkView",     ( 128.0,  62.0), 22.0, 22.0, 38.0,   0.0, 1, sign_hotel2),  # Overlooking Central Park & Skyscrapers!
        ("Hotel_FinancialW",   ( -22.0, 118.0), 18.0, 24.0, 36.0, -90.0, 2, sign_hotel),   # Main Ave North-West facing Roundabout!
        ("Hotel_BayfrontNE",   ( 195.0, 230.0), 24.0, 20.0, 32.0, 180.0, 3, sign_hotel2),  # NE Oceanfront Resort Hotel!
        ("Hotel_BeachResortS", ( 195.0, -76.0), 24.0, 22.0, 28.0,  90.0, 4, sign_hotel),   # SE Beachfront Hotel!
    ]
    hotels_placed = 0
    for hname, (hx, hy), hw, hd, hh, hyaw, fi, smat in hotel_specs:
        if occ.reserve(hname, hx, hy, hw + 2.5, hd + 2.5, pad=1.2):
            build_grand_hotel(hname, hx, hy, hw, hd, hh, hyaw, col_dense,
                              fac_pool[fi % len(fac_pool)], smat, awn_pool[fi % len(awn_pool)], roof_pool[fi % len(roof_pool)])
            hotels_placed += 1
    slog(f"  [GRAND HOTELS OK] Built {hotels_placed} signature multi-story Hotels w/ porte-cochère & rooftop pools.")

    # B) REAL GITHUB RESTAURANTS, CINEMA, MALLS, CIVIC HALL, LIBRARY, AUTO & HARBOR LANDMARKS!
    landmark_specs = [
        # Prime Main Avenue & Mid-Town Dining/Entertainment Blocks (Eliminates every hollow Main Ave lot!)
        ("cinema_front",   "City_ClassicCinema",     (  22.0,  12.0), -90.0, 16.0, 16.0),
        ("retro_diner",    "City_RetroDiner_Main",   (  42.0,  12.0),   0.0, 15.0, 15.0),
        ("burger_drive",   "City_BurgerDriveIn",     (  42.0,  62.0), 180.0, 16.0, 16.0),
        ("mall_entrance",  "City_GrandMall",         (  22.0, 118.0), -90.0, 18.0, 22.0),
        ("strip_mall",     "City_StripMall_West",    (-186.0, -28.0),  90.0, 26.0, 16.0),
        ("coffee_kiosk",   "City_CoffeeDriveThru",   (-168.0,  12.0),  90.0, 14.0, 14.0),
        ("town_hall",      "City_CivicTownHall",     ( -22.0, 230.0), 180.0, 20.0, 20.0),
        ("public_library", "City_PublicLibrary",     (  22.0, 230.0), 180.0, 20.0, 20.0),
        ("courthouse",     "City_Courthouse",        ( -42.0, 230.0), 180.0, 18.0, 20.0),
        ("car_dealer",     "City_CarDealership",     ( 118.0, -76.0),   0.0, 22.0, 18.0),
        ("parking_garage", "City_ParkingGarage_E",   (  90.0, -76.0),   0.0, 20.0, 18.0),
        ("gas_station",    "City_GasStation",        (-114.0, -28.0),  90.0, 18.0, 16.0),
        ("ev_charging",    "City_EVCharging",        ( -92.0, -28.0),  90.0, 14.0, 14.0),
        ("car_wash",       "City_CarWash",           (-196.0,  12.0),   0.0, 16.0, 16.0),
        ("train_platform", "City_MetroStation_W",    ( -42.0, 178.0),  90.0, 14.0, 22.0),
        ("fashion_shop",   "City_FashionBoutique",   (  42.0, 230.0), 180.0, 15.0, 15.0),
        ("bakery_set",     "City_CornerBakery",      ( -22.0,  12.0),  90.0, 14.0, 14.0),
        ("donut_shop",     "City_DonutShop",         ( 132.0, 178.0), -90.0, 15.0, 15.0),
        ("flower_shop",    "City_FlowerShop",        ( 146.0,  62.0), -90.0, 14.0, 14.0),
        ("bookstore",      "City_Bookstore",         ( -62.0, 230.0), 180.0, 14.0, 14.0),
        ("retro_diner",    "City_WaterfrontDiner",   ( 195.0, -28.0), -90.0, 16.0, 16.0),
    ]
    lm_placed = 0
    for pkey, lname, (lx, ly), lyaw, rw, rd in landmark_specs:
        pr = protos.get(pkey)
        if not pr: continue
        if occ.reserve(lname, lx, ly, rw, rd, pad=1.2):
            spawn_proto(pr, lname, (lx, ly, 0.02), lyaw, col_dense)
            lm_placed += 1
    slog(f"  [LANDMARK RESTAURANTS/MALLS/CIVIC OK] Placed {lm_placed} real GitHub venues cleanly.")

    # C) HARBOR INDUSTRIAL WAREHOUSES & TANKS (Right behind West Harbor Crane at X=-214..-158, Y=158..196!)
    ind_cnt = 0
    if ind_protos:
        for gx in (-202.0, -174.0):
            for gy in (167.0, 187.0):
                if occ.reserve(f"HarborWh_{ind_cnt}", gx, gy, 22.0, 16.0, pad=1.4):
                    pr = ind_protos[ind_cnt % len(ind_protos)]
                    spawn_proto(pr, f"Harbor_Warehouse_{ind_cnt}", (gx, gy, 0.02), 90.0 * (ind_cnt % 4), col_dense)
                    ind_cnt += 1
        slog(f"  [HARBOR INDUSTRIAL OK] Placed {ind_cnt} cel-shaded port warehouses behind West Crane.")

    # D) AUTOMATIC ZERO-OVERLAP DENSE CITY INFILL ACROSS EVERY REMAINING HOLLOW BLOCK!
    #    Scans clean urban parcel blocks across the entire 480m x 390m island and fills empty concrete
    #    with cel-shaded & comic-outlined Kenney Commercial Buildings (scaled 10m..26m tall for realistic
    #    stepped city density around the skyscrapers!) + outdoor cafe tables & awnings!
    infill_cnt = 0
    if comm_protos:
        # Clean parcel grid centers aligned neatly inside every block between avenues & cross-streets!
        x_bands = [
            -205, -186, -167,          # Far-West strip (-218..-155)
            -128, -110,  -92,  -79,    # West-Mid strip (-137..-73)
             -46,  -28,                # Main Ave West (-55..-11)
              28,   46,                # Main Ave East (+11..+55)
              82,  102,  122,  144,    # East-Mid strip (+73..+155)
             184,  206,                # Far-East strip (+173..+218)
        ]
        y_bands = [
             -86,  -66,                # South strip (-96..-57)
             -28,                      # Apt/School band (-39..-17)
              12,                      # Cross -8..+32 band
              50,   70,                # Cross 32..88 band
             106,  128,                # Financial South band (97..139)
             166,  188,                # Financial Core band (157..197)
             222,  238,                # North Waterfront band (215..246)
        ]
        for gy in y_bands:
            for gx in x_bands:
                pw, pd = 14.5, 14.5
                if occ.reserve(f"Infill_{infill_cnt}", float(gx), float(gy), pw, pd, pad=1.6):
                    pr = comm_protos[infill_cnt % len(comm_protos)]
                    # Taller commercial buildings (1.4x-2.1x Z) near the North skyscraper core -> natural skyline stepping!
                    z_sc = rng.uniform(1.35, 2.05) if gy >= 96 else rng.uniform(0.95, 1.45)
                    yaw = rng.choice((0.0, 90.0, 180.0, 270.0))
                    spawn_proto(pr, f"DenseComm_{infill_cnt}", (float(gx), float(gy), 0.02), yaw, col_dense, scale_xyz=(1.0, 1.0, z_sc))
                    infill_cnt += 1
        slog(f"  [ZERO-OVERLAP INFILL OK] Filled {infill_cnt} hollow lots with cel-shaded outlined commercial buildings!")

# ==============================================================================
# 6. LIVING STREETSCAPE PROPS & +34 REAL OUTLINED KENNEY VEHICLES ON ALL NEW ROADS!
# ==============================================================================
def populate_living_streets_and_traffic(protos, veh_protos, col_street, col_veh):
    slog("=== Populating Expanded Boulevards w/ Streetlamps, Trees, Sidewalk Life & +34 Real Outlined Vehicles ===")
    t_g = bpy.data.objects.get("Proto_ATPTree_Green"); t_gi = bpy.data.objects.get("Proto_ATPTree_Green_Ink")
    t_p = bpy.data.objects.get("Proto_ATPTree_Pink");  t_pi = bpy.data.objects.get("Proto_ATPTree_Pink_Ink")

    def put_tree(name, x, y, is_pk=False):
        src = (t_p, t_pi) if (is_pk and t_p) else (t_g, t_gi)
        if not src[0]: return
        o = bpy.data.objects.new(name, src[0].data)
        o.location = (x, y, 0.04); o.scale = (0.94, 0.94, 0.94); col_street.objects.link(o)
        if src[1]:
            oi = bpy.data.objects.new(f"{name}_Ink", src[1].data)
            oi.location = (x, y, 0.04); oi.scale = (0.94, 0.94, 0.94); oi.visible_shadow = False; col_street.objects.link(oi)

    # A) Symmetrical Trees, Double Streetlamps, Bus Shelters, Taxi Stands & Street Furniture along Expanded Financial Boulevards!
    prop_cnt = 0
    for sy in (88, 148, 206):
        for xi, sx in enumerate([-195, -175, -120, -95, -42, -24, 24, 42, 95, 125, 185, 205]):
            put_tree(f"FinTree_{sy}_{xi}_N", sx, sy + 8.6, is_pk=(xi % 3 == 0))
            put_tree(f"FinTree_{sy}_{xi}_S", sx, sy - 8.6, is_pk=(xi % 4 == 1))
            if xi % 2 == 0:
                spawn_proto(protos.get("lamp_dbl"), f"FinLamp_{sy}_{xi}", (sx + 4.0, sy + 8.0, 0.02), 0.0, col_street)
                spawn_proto(protos.get("bench"),    f"FinBench_{sy}_{xi}",(sx - 3.5, sy - 8.5, 0.02), 0.0, col_street)
                prop_cnt += 2
            if xi in (3, 8):
                spawn_proto(protos.get("bus_stop"), f"FinBusStop_{sy}_{xi}", (sx, sy + 9.2, 0.02), 180.0, col_street)
                spawn_proto(protos.get("atm"),      f"FinATM_{sy}_{xi}",     (sx + 5.0, sy - 9.2, 0.02), 0.0, col_street)
                prop_cnt += 2

    # Key intersections: Traffic Lights, Taxi Stands, Phone Booths, Vending Machines & Hotdog Stands!
    for ii, (ix, iy) in enumerate([(-64, 88), (64, 88), (-64, 148), (64, 148), (0, 148), (-146, 88), (164, 88), (164, 148)]):
        spawn_proto(protos.get("tlight"),   f"ExpTL_{ii}_A", (ix - 8.4, iy - 8.4, 0.02),   0.0, col_street)
        spawn_proto(protos.get("tlight"),   f"ExpTL_{ii}_B", (ix + 8.4, iy + 8.4, 0.02), 180.0, col_street)
        prop_cnt += 2
    for ti, (tx, ty, tyaw) in enumerate([(-11.0, 118.0, 90), (11.0, 118.0, -90), (54.0, 140.0, 180)]):
        spawn_proto(protos.get("taxi_stand"), f"FinTaxiStand_{ti}", (tx, ty, 0.02), tyaw, col_street)
        spawn_proto(protos.get("phone_red"),  f"FinPhone_{ti}",     (tx, ty + 4.5, 0.02), tyaw, col_street)
        spawn_proto(protos.get("vend_cola"),  f"FinVend_{ti}",      (tx, ty - 4.5, 0.02), tyaw, col_street)
        prop_cnt += 3

    # Add real soccer ball onto the School Campus soccer pitch!
    spawn_proto(protos.get("soccer_ball"), "School_RealSoccerBall", (48.8, -33.8, 0.21), 0.0, col_street)

    # B) +34 Real Outlined Kenney Vehicles (Police, Ambulance, Firetruck, Garbage Truck, Delivery, Taxis, Sedans & SUVs!)
    v_spawns = [
        # Financial Boulevards (Y=88, 148, 206)
        ("police",    (-38.0,  85.2, 0.07), -90), ("taxi",      ( 34.0,  90.8, 0.07),  90),
        ("ambulance", (112.0,  85.2, 0.07), -90), ("suv",       (-108.,  90.8, 0.07),  90),
        ("taxi",      (-32.0, 145.2, 0.07), -90), ("sedan",     ( 28.0, 150.8, 0.07),  90),
        ("firetruck", (105.0, 145.2, 0.07), -90), ("delivery",  (-98.0, 150.8, 0.07),  90),
        ("suv_lux",   (-185., 145.2, 0.07), -90), ("sports",    (188.0, 150.8, 0.07),  90),
        ("taxi",      (-42.0, 203.2, 0.07), -90), ("van",       ( 44.0, 208.8, 0.07),  90),
        ("police",    (118.0, 203.2, 0.07), -90), ("hatch",     (-115., 208.8, 0.07),  90),
        # North-South Avenues (FarWest -146, West -64, Main 0, East +64, ParkEast +164!)
        ("truck",     (-148.8, 175.0, 0.07), 180), ("garbage",  (-143.2, 122.0, 0.07),   0),
        ("sedan",     (-148.8,  58.0, 0.07), 180), ("suv",      (-143.2, -24.0, 0.07),   0),
        ("taxi",      ( -66.8, 118.0, 0.07), 180), ("sports",   ( -61.2, 174.0, 0.07),   0),
        ("delivery",  ( -66.8,  52.0, 0.07), 180), ("ambulance",( -61.2, -28.0, 0.07),   0),
        ("taxi",      (   2.4, 124.0, 0.07),   0), ("suv_lux",  (  -2.4, 112.0, 0.07), 180),
        ("police",    (  61.2, 118.0, 0.07), 180), ("taxi",     (  66.8, 172.0, 0.07),   0),
        ("van",       (  61.2,  56.0, 0.07), 180), ("hatch",    (  66.8, -68.0, 0.07),   0),
        ("sedan",     ( 161.2,  14.0, 0.07), 180), ("taxi",     ( 166.8,  64.0, 0.07),   0),
        ("suv",       ( 161.2, 122.0, 0.07), 180), ("sports",   ( 166.8, 176.0, 0.07),   0),
        # Coastal Ring Roads & South Bridge!
        ("truck",     (-228.5, 165.0, 0.07), 180), ("taxi",     (   3.0, -320.0, 1.02),  0),
    ]
    v_cnt = 0
    avail_v = list(veh_protos.keys())
    if avail_v:
        for vi, (vk, vloc, vyaw) in enumerate(v_spawns):
            pr = veh_protos.get(vk) or veh_protos[avail_v[vi % len(avail_v)]]
            spawn_proto(pr, f"V4Veh_{vi}_{vk}", vloc, vyaw, col_veh)
            v_cnt += 1
    slog(f"[PASS LIVING STREETS] Added {prop_cnt} street props + {v_cnt} real outlined Kenney vehicles.")

# ==============================================================================
# 7. FAST FREE-CPU QA RENDERER (2 HIGH-RES 2x2 SHEETS SHOWING FULL DENSE CITY!)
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

def aim_cam(cam, loc, target, lens=25.0):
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

def render_v4_qas(out_dir):
    sc = configure_fast_qa(720, 405, samples=3)
    cam = bpy.data.objects.new("V4_QACam", bpy.data.cameras.new("V4_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    # SHEET 1: DENSE CITY OVERVIEW (Replacing hollow V3 angles directly!)
    s1 = []
    # TL: Main Avenue looking North (now densely packed w/ Cinema, Diner, Grand Hotel, Mall & Roundabout!)
    aim_cam(cam, (0.0, -58.0, 56.0), (4.0, 52.0, 12.0), lens=24.0)
    p1 = os.path.join(out_dir, "_v4_main_dense.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); s1.append(p1)

    # TR: Financial District Skyscrapers + Podiums + Grand Hotels + Commercial Infill (ZERO hollow concrete!)
    aim_cam(cam, (260.0, -30.0, 165.0), (20.0, 130.0, 22.0), lens=24.0)
    p2 = os.path.join(out_dir, "_v4_fin_dense.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); s1.append(p2)

    # BL: Complete Dense 480m x 390m Island City Aerial Overview!
    aim_cam(cam, (-340.0, -310.0, 300.0), (0.0, 72.0, 15.0), lens=24.0)
    p3 = os.path.join(out_dir, "_v4_island_full.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); s1.append(p3)

    # BR: West Harbor Crane + Industrial Depot + Northwest Action Park!
    aim_cam(cam, (-275.0, 15.0, 88.0), (-175.0, 125.0, 10.0), lens=24.0)
    p4 = os.path.join(out_dir, "_v4_harbor_nw.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); s1.append(p4)

    stitch_grid_png(s1, cols=2, out_png=os.path.join(out_dir, "atp_master_v4_dense_overview_qa.png"))
    slog("[QA RENDERED] atp_master_v4_dense_overview_qa.png")

    # SHEET 2: ALL 3 NEW PARKS + DOWNTOWN STREET-LEVEL HOTELS & RESTAURANTS!
    s2 = []
    # TL: PARK 3 — Japanese Sakura & Zen Koi Garden right beside the glass skyscrapers!
    aim_cam(cam, (232.0, 82.0, 28.0), (192.0, 128.0, 4.0), lens=24.0)
    q1 = os.path.join(out_dir, "_v4_zen_park.png"); sc.render.filepath = q1; bpy.ops.render.render(write_still=True); s2.append(q1)

    # TR: PARK 2 — Urban Skate, Fitness, Tennis & Dog Action Park!
    aim_cam(cam, (-148.0, 26.0, 32.0), (-188.0, 72.0, 3.0), lens=24.0)
    q2 = os.path.join(out_dir, "_v4_action_park.png"); sc.render.filepath = q2; bpy.ops.render.render(write_still=True); s2.append(q2)

    # BL: PARK 4 — Palm Beach & Waterfront Boardwalk Park + Central Park Bridge!
    aim_cam(cam, (238.0, -18.0, 28.0), (185.0, 42.0, 4.0), lens=24.0)
    q3 = os.path.join(out_dir, "_v4_palm_park.png"); sc.render.filepath = q3; bpy.ops.render.render(write_still=True); s2.append(q3)

    # BR: Downtown Street Level — Grand Hotel, Skyscraper Podiums, Halo Plaza & Busy Traffic!
    aim_cam(cam, (0.0, 96.0, 12.0), (12.0, 168.0, 14.0), lens=24.0)
    q4 = os.path.join(out_dir, "_v4_downtown_st.png"); sc.render.filepath = q4; bpy.ops.render.render(write_still=True); s2.append(q4)

    stitch_grid_png(s2, cols=2, out_png=os.path.join(out_dir, "atp_master_v4_4parks_streets_qa.png"))
    slog("[QA RENDERED] atp_master_v4_4parks_streets_qa.png")

    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_v4_unzip")
    tex_dir = os.path.join(out_dir, "_v4_tex")

    bpy.ops.wm.open_mainfile(filepath=os.path.join(in_dir, "stryga_atp_city_master_v3.blend"))
    by_pack, all_glbs = index_github_packs(in_dir, work)

    col_proto  = get_col("_ATP_V4_Prototypes")
    col_pod    = get_col("ATP_V4_SkyscraperPodiums")
    col_parks  = get_col("ATP_V4_DistinctParks")
    col_dense  = get_col("ATP_V4_HotelsRestaurantsInfill")
    col_street = get_col("ATP_V4_LivingStreetProps")
    col_veh    = get_col("ATP_VehiclesAndBus")

    # Load all key Cel-Shaded & Outlined GitHub 3D Prototypes (Shared Mesh Instancing -> 60 FPS!)
    protos = {}
    proto_defs = [
        # Parks & Nature
        ("skate_park",   "low-poly-skate-park",      None, 16.0, 0.0,  None),
        ("fitness_park", "outdoor-fitness-park",     None, 13.0, 0.0,  None),
        ("tennis_court", "town-tennis-court",        None, 16.0, 0.0,  None),
        ("dog_park",     "town-dog-park",            None, 15.0, 0.0,  None),
        ("footbridge",   "park-footbridge",          None,  7.5, 0.03, None),
        ("bridge_wood",  "bridge_wood",              None,  5.5, 0.025,None),
        ("gazebo",       "park-gazebo",               4.2, None, 0.03, None),
        ("picnic_area",  "park-picnic-area",         None,  8.5, 0.02, None),
        ("flower_bed",   "town-flower-bed-set",       0.9, None, 0.02, None),
        ("restroom",     "town-public-restroom",      3.2, None, 0.03, None),
        ("palm_tall",    "tree_palmTall",             7.2, None, 0.035,None),
        ("palm_bend",    "tree_palmBend",             6.4, None, 0.035,None),
        ("lily",         "lily_large",               None,  1.2, 0.0,  None),
        ("canoe",        "canoe",                    None,  3.8, 0.025,None),
        ("rock",         "rock_largeA",               1.8, None, 0.03, None),
        ("bamboo",       "crops_bambooStageB",        3.6, None, 0.02, None),
        ("statue_ring",  "statue_ring",               5.5, None, 0.035,None),
        ("flower_r",     "flower_redA",               0.7, None, 0.0,  None),
        ("flower_y",     "flower_yellowA",            0.7, None, 0.0,  None),
        # Restaurants, Shops, Mall, Civic & Auto Venues
        ("cinema_front", "classic-cinema-front",     None, 14.0, 0.035,None),
        ("retro_diner",  "retro-diner-kit",          None, 13.5, 0.03, None),
        ("burger_drive", "retro-burger-drive-in",    None, 14.0, 0.03, None),
        ("coffee_kiosk", "coffee-drive-thru-kiosk",  None, 10.5, 0.03, None),
        ("ice_cream",    "ice-cream-parlour",        None,  8.5, 0.025,None),
        ("taco_stand",   "low-poly-taco-stand",      None,  6.5, 0.025,None),
        ("donut_shop",   "low-poly-donut-shop",      None, 11.5, 0.03, None),
        ("flower_shop",  "low-poly-flower-shop",     None, 11.0, 0.03, None),
        ("bookstore",    "low-poly-bookstore-set",   None, 11.0, 0.03, None),
        ("fashion_shop", "pink-fashion-boutique",    None, 12.0, 0.03, None),
        ("bakery_set",   "bakery-display-set",       None, 11.0, 0.03, None),
        ("mall_entrance","shopping-mall-entrance",   None, 16.5, 0.04, None),
        ("strip_mall",   "town-strip-mall-plaza",    None, 22.0, 0.04, None),
        ("town_hall",    "civic-town-hall",          None, 18.0, 0.04, None),
        ("public_library","modern-public-library",   None, 17.5, 0.04, None),
        ("courthouse",   "low-poly-courthouse",      None, 16.5, 0.04, None),
        ("car_dealer",   "car-dealership-showroom",  None, 18.0, 0.04, None),
        ("parking_garage","parking-garage-entrance", None, 17.0, 0.04, None),
        ("gas_station",  "gas-station-pump-island",  None, 15.0, 0.03, None),
        ("ev_charging",  "ev-charging-station",      None, 10.5, 0.025,None),
        ("car_wash",     "town-car-wash",            None, 13.5, 0.03, None),
        ("train_platform","modern-train-platform",   None, 18.0, 0.035,None),
        # Streetscape & Plazas
        ("square_clock", "town-square-clock",         4.8, None, 0.025,None),
        ("taxi_stand",   "low-poly-taxi-stand",       3.2, None, 0.025,None),
        ("bus_stop",     "town-bus-stop",             2.9, None, 0.02, None),
        ("atm",          "town-atm-booth",            2.4, None, 0.02, None),
        ("cafe_set",     "Outdoor_Set_Green",         2.3, None, 0.02, None),
        ("umbrella",     "umbrella",                  2.4, None, 0.02, None),
        ("planter",      "Prop_Planter",              1.1, None, 0.02, None),
        ("bench",        "Prop_Bench",                0.9, None, 0.018,None),
        ("lamp_dbl",     "light-curved-double",       5.4, None, 0.02, None),
        ("lamp_classic", "Prop_LampClassic",          4.8, None, 0.02, None),
        ("tlight",       "Street_13_Traffic_Light",   4.7, None, 0.02, None),
        ("phone_red",    "Street_26_Phone_Booth_Red", 2.35,None, 0.02, None),
        ("vend_cola",    "Prop_Vending_Cola",         1.95,None, 0.018,None),
        ("vend_water",   "Prop_Vending_Water",        1.95,None, 0.018,None),
        ("hotdog",       "Prop_HotDogCart",           2.2, None, 0.02, None),
        ("pigeon",       "pigeon",                    0.34,None, 0.0,  None),
        ("soccer_ball",  "soccer_ball",               0.36,None, 0.012,None),
    ]
    for key, stem, th, txy, ink, tint in proto_defs:
        gp = find_glb(all_glbs, stem)
        if gp:
            pr = load_cel_proto(key, gp, col_proto, target_h=th, target_xy=txy, ink_thick=ink, tint_rgb=tint)
            if pr: protos[key] = pr
    slog(f"[LOADED CEL PROTOS] {len(protos)}/{len(proto_defs)} unique GitHub venue/park/prop prototypes calibrated.")

    # Load 12 Kenney Commercial Buildings (building-a..l) w/ warm A-ta-place pastel cel tints & comic outlines!
    comm_tints = [(0.92, 0.68, 0.52), (0.86, 0.54, 0.42), (0.64, 0.80, 0.72), (0.56, 0.74, 0.88),
                  (0.95, 0.88, 0.76), (0.88, 0.56, 0.52)]
    comm_protos = []
    for ci, ch in enumerate("abcdefghijkl"):
        gp = find_glb(all_glbs, f"building-{ch}", pack_hint="kenney_city_commercial")
        if gp:
            pr = load_cel_proto(f"Comm_{ch}", gp, col_proto, target_xy=12.8, ink_thick=0.055, tint_rgb=comm_tints[ci % len(comm_tints)])
            if pr: comm_protos.append(pr)
    slog(f"[LOADED COMMERCIAL INFILL] {len(comm_protos)} cel-shaded outlined Kenney commercial building prototypes.")

    # Load 4 Kenney Industrial Harbor Warehouses (building-a..d)!
    ind_protos = []
    for ch in "abcd":
        gp = find_glb(all_glbs, f"building-{ch}", pack_hint="kenney_city_industrial")
        if gp:
            pr = load_cel_proto(f"Ind_{ch}", gp, col_proto, target_xy=18.5, ink_thick=0.055)
            if pr: ind_protos.append(pr)

    # Load Outlined Kenney Traffic Fleet (Police, Ambulance, Firetruck, Garbage, Truck, Delivery, Taxi, Sedan, SUV, Van, Hatch, Sports!)
    veh_protos = {}
    for vk, stem, vlen in [
        ("police",    "police",           4.55), ("ambulance", "ambulance",        5.35),
        ("firetruck", "firetruck",        6.40), ("garbage",   "garbage-truck",    6.20),
        ("truck",     "truck",            6.00), ("delivery",  "delivery",         5.30),
        ("taxi",      "taxi",             4.45), ("sedan",     "sedan",            4.50),
        ("sports",    "sedan-sports",     4.55), ("suv",       "suv",              4.75),
        ("suv_lux",   "suv-luxury",       4.85), ("van",       "van",              4.95),
        ("hatch",     "hatchback-sports", 4.20),
    ]:
        gp = find_glb(all_glbs, stem, pack_hint="kenney_car_kit")
        if gp:
            pr = load_cel_proto(f"Veh_{vk}", gp, col_proto, target_xy=vlen, ink_thick=0.024, auto_face_plus_y=True)
            if pr: veh_protos[vk] = pr

    # Build Complete Dense Zero-Overlap City!
    occ = CityOccupancy()
    add_skyscraper_retail_podiums(col_pod, protos)
    build_3_new_parks_and_enrich_central(occ, protos, col_parks)
    populate_dense_hotels_restaurants_and_infill(occ, protos, comm_protos, ind_protos, tex_dir, col_dense)
    populate_living_streets_and_traffic(protos, veh_protos, col_street, col_veh)

    col_proto.hide_viewport = True
    col_proto.hide_render = True

    # Render Fast Free-CPU Verification QAs!
    render_v4_qas(out_dir)

    # Restore full GPU-ready 24-sample EEVEE settings & Archive FINAL MASTER V4 .blend!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    out_blend = os.path.join(out_dir, "stryga_atp_city_master_v4.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED MASTER V4 BLEND] stryga_atp_city_master_v4.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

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
    out_glb = os.path.join(out_dir, "stryga_atp_city_master_v4.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED MASTER V4 GLB] stryga_atp_city_master_v4.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB, {mesh_cnt} scene meshes)")

    with open(os.path.join(out_dir, "atp_master_v4_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
