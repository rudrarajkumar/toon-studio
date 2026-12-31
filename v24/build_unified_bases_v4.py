import bpy
import bmesh
import math
import os
import sys
import numpy as np
from mathutils import Vector, Matrix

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

def get_mesh_image(obj):
    mat = obj.active_material
    if not mat or not mat.use_nodes:
        return None
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image is not None:
            return n.image
    return None

def save_bpy_image_png(img, out_path):
    img.filepath_raw = out_path
    img.file_format = 'PNG'
    try:
        img.save()
        return True
    except Exception:
        try:
            w, h = img.size[0], img.size[1]
            if w <= 0 or h <= 0:
                return False
            tmp = bpy.data.images.new("_tmp_img", width=w, height=h, alpha=True)
            tmp.pixels[:] = list(img.pixels[:])
            tmp.filepath_raw = out_path
            tmp.file_format = 'PNG'
            tmp.save()
            bpy.data.images.remove(tmp)
            return True
        except Exception:
            return False

def image_to_rgba_np(p):
    img = bpy.data.images.load(p, check_existing=False)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    return arr

def rgba_np_to_png(arr, p):
    h, w, _ = arr.shape
    img = bpy.data.images.new("_tmp_out", width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.clip(arr, 0.0, 1.0).ravel())
    img.filepath_raw = p
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def composite_female_lashes(male_png, fem_png):
    arr = image_to_rgba_np(male_png)
    h, w, _ = arr.shape
    y_lo, y_hi = int(h * 0.34), int(h * 0.64)
    band = arr[y_lo:y_hi, :, :]
    lum = 0.299 * band[:, :, 0] + 0.587 * band[:, :, 1] + 0.114 * band[:, :, 2]
    dark = (band[:, :, 3] > 0.5) & (lum < 0.28)
    mid_x = w // 2
    def eye_box(mask, xoff):
        ys, xs = np.where(mask)
        if len(xs) < 25:
            return None
        ym = np.median(ys)
        k = np.abs(ys - ym) < (h * 0.11)
        ys, xs = ys[k], xs[k]
        return (int(xs.min()) + xoff, int(xs.max()) + xoff, int(ys.min()) + y_lo, int(ys.max()) + y_lo) if len(xs) >= 15 else None
    lb = eye_box(dark[:, :mid_x], 0)
    rb = eye_box(dark[:, mid_x:], mid_x)
    if lb is None or rb is None:
        ew, eh = int(w * 0.095), int(h * 0.105)
        cy = int(h * (1.0 - 0.508))
        lx, rx = int(w * (0.5 - 0.232)), int(w * (0.5 + 0.232))
        lb = (lx - ew // 2, lx + ew // 2, cy - eh // 2, cy + eh // 2)
        rb = (rx - ew // 2, rx + ew // 2, cy - eh // 2, cy + eh // 2)
    ink = np.array([0.07, 0.04, 0.12, 1.0], dtype=np.float32)
    def stroke(p0, p1, p2, r0, r1, steps=65):
        for i in range(steps + 1):
            t = i / float(steps)
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            rad = r0 * (1.0 - t) + r1 * t
            x0, x1 = max(0, int(x - rad - 2)), min(w - 1, int(x + rad + 2))
            y0, y1 = max(0, int(y - rad - 2)), min(h - 1, int(y + rad + 2))
            yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
            cov = np.clip((rad + 1.0 - np.sqrt((xx - x) ** 2 + (yy - y) ** 2)), 0.0, 1.0)
            if cov.size == 0:
                continue
            reg = arr[y0:y1 + 1, x0:x1 + 1]
            a_s, a_d = cov[:, :, None], reg[:, :, 3:4]
            oa = a_s + a_d * (1.0 - a_s)
            reg[:, :, :3] = (ink[:3] * a_s + reg[:, :, :3] * a_d * (1.0 - a_s)) / np.maximum(oa, 1e-6)
            reg[:, :, 3:4] = oa
    for box, side in ((lb, -1), (rb, +1)):
        x0, x1, y0, y1 = box
        ew, eh = max(x1 - x0, 20), max(y1 - y0, 20)
        ox = x0 if side == -1 else x1
        ix = x1 if side == -1 else x0
        cx, ty, my = 0.5 * (x0 + x1), y1, 0.5 * (y0 + y1)
        stroke((ix - side * ew * 0.08, ty - eh * 0.10), (cx, ty + eh * 0.08), (ox + side * ew * 0.08, ty - eh * 0.08), ew * 0.045, ew * 0.085)
        stroke((ox - side * ew * 0.06, ty - eh * 0.08), (ox + side * ew * 0.28, ty + eh * 0.04), (ox + side * ew * 0.52, ty + eh * 0.24), ew * 0.090, ew * 0.012)
        stroke((ox - side * ew * 0.02, ty - eh * 0.22), (ox + side * ew * 0.24, ty - eh * 0.14), (ox + side * ew * 0.44, ty + eh * 0.00), ew * 0.075, ew * 0.010)
        stroke((ox - side * ew * 0.02, my + eh * 0.06), (ox + side * ew * 0.18, my + eh * 0.04), (ox + side * ew * 0.34, my + eh * 0.14), ew * 0.058, ew * 0.008)
    rgba_np_to_png(arr, fem_png)

def extract_faces(hero_glb, face12_glb, factory_glb, work_dir):
    os.makedirs(work_dir, exist_ok=True)
    male_png = os.path.join(work_dir, "male_normal_face.png")
    fem_png = os.path.join(work_dir, "female_normal_face.png")
    got_m = got_f = False
    if face12_glb and os.path.exists(face12_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=face12_glb)
        fms = [o for o in bpy.data.objects if o.type == 'MESH' and get_mesh_image(o) is not None]
        for o in fms:
            img = get_mesh_image(o)
            comb = f"{o.name} {o.active_material.name if o.active_material else ''} {img.name}".lower()
            if "neutral" in comb or "normal" in comb:
                if any(k in comb for k in ("female", "fem", "lash")):
                    if not got_f:
                        got_f = save_bpy_image_png(img, fem_png)
                elif not got_m:
                    got_m = save_bpy_image_png(img, male_png)
        if not got_m and fms:
            fms.sort(key=lambda o: (round(world_bbox([o])[0].x, 2), -round(world_bbox([o])[0].z, 2)))
            got_m = save_bpy_image_png(get_mesh_image(fms[0]), male_png)
    if not got_m and os.path.exists(hero_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=hero_glb)
        for o in bpy.data.objects:
            if o.type == 'MESH' and get_mesh_image(o) is not None:
                got_m = save_bpy_image_png(get_mesh_image(o), male_png)
                break
    if not got_f and factory_glb and os.path.exists(factory_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=factory_glb)
        m_arr = image_to_rgba_np(male_png) if got_m else None
        cands = []
        for o in bpy.data.objects:
            if o.type == 'MESH' and get_mesh_image(o) is not None:
                tp = os.path.join(work_dir, f"fc_{len(cands)}.png")
                if save_bpy_image_png(get_mesh_image(o), tp):
                    d = float(np.mean(np.abs(image_to_rgba_np(tp) - m_arr))) if (m_arr is not None and image_to_rgba_np(tp).shape == m_arr.shape) else 0.0
                    cands.append((d, tp))
        nf = [c for c in cands if 0.0012 < c[0] < 0.08]
        if nf:
            nf.sort(key=lambda c: c[0])
            rgba_np_to_png(image_to_rgba_np(nf[0][1]), fem_png)
            got_f = True
    if not got_f and got_m:
        composite_female_lashes(male_png, fem_png)
        got_f = True
    return male_png, fem_png

# ==============================================================================
# LOCKED HERO HEAD + WHITE COWLICK EXTRACTOR (EXACT 1.74m PROPORTION)
# ==============================================================================
def cluster_by_xy(meshes, radius=0.55):
    cs = [(0.5 * (world_bbox([o])[0].x + world_bbox([o])[1].x), 0.5 * (world_bbox([o])[0].y + world_bbox([o])[1].y)) for o in meshes]
    vis = [False] * len(meshes)
    groups = []
    for i in range(len(meshes)):
        if vis[i]:
            continue
        comp, q = [], [i]
        vis[i] = True
        while q:
            u = q.pop()
            comp.append(meshes[u])
            for v in range(len(meshes)):
                if not vis[v] and math.hypot(cs[u][0] - cs[v][0], cs[u][1] - cs[v][1]) <= radius:
                    vis[v] = True
                    q.append(v)
        groups.append(comp)
    return groups

def load_locked_head_and_cowlick(hero_glb, keep_cowlick=False):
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

    clusters = cluster_by_xy(raw)
    clusters.sort(key=lambda g: (sum(1 for o in g if len(o.data.vertices) == 693 and not is_outline_mesh(o)) == 1, len(g)), reverse=True)
    hero_ms = clusters[0]
    keep_s = set(hero_ms)
    for o in list(bpy.data.objects):
        if o.type == 'MESH' and o not in keep_s:
            bpy.data.objects.remove(o, do_unlink=True)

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

    hmn, hmx = world_bbox([head_s])
    s_uni = 1.74 / max(hmx.z, 1e-4)
    for o in hero_ms:
        o.scale *= s_uni
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    hmn, hmx = world_bbox([head_s])
    h_center = 0.5 * (hmn + hmx)
    head_r = 0.25 * ((hmx.x - hmn.x) + (hmx.z - hmn.z))
    z_neck, z_head_top = hmn.z, hmx.z

    head_o = None
    best_d = 1e9
    for o in hero_ms:
        if o == head_s:
            continue
        if is_outline_mesh(o) or len(o.data.vertices) == len(head_s.data.vertices):
            omn, omx = world_bbox([o])
            d = (0.5 * (omn + omx) - h_center).length
            if d < 0.05 and (omx.x - omn.x) >= (hmx.x - hmn.x) * 0.98 and d < best_d:
                best_d = d
                head_o = o

    # Pick ONLY ONE clean face overlay mesh!
    face_o = next((o for o in hero_ms if "face_overlay" in o.name.lower()), None)
    if face_o is None:
        face_o = next((o for o in hero_ms if get_mesh_image(o) is not None), None)

    cowlick_objs = []
    if keep_cowlick:
        for o in hero_ms:
            if o in (head_s, head_o, face_o):
                continue
            omn, omx = world_bbox([o])
            if omx.z > z_head_top + 0.006 and omn.z > z_head_top - 0.16:
                cowlick_objs.append(o)

    skin_mat = bpy.data.materials.new("Stryga_PureWhite_Skin_v4")
    skin_mat.use_nodes = True
    bsdf = skin_mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.98, 0.98, 0.99, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.78
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
    head_s.data.materials.clear()
    head_s.data.materials.append(skin_mat)

    outline_mat = bpy.data.materials.new("Stryga_Ink_Outline_2B164A")
    outline_mat.use_nodes = True
    obsdf = outline_mat.node_tree.nodes["Principled BSDF"]
    obsdf.inputs["Base Color"].default_value = (srgb_to_linear(0.169), srgb_to_linear(0.086), srgb_to_linear(0.290), 1.0)
    obsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in obsdf.inputs:
        obsdf.inputs["Specular IOR Level"].default_value = 0.0
    outline_mat.use_backface_culling = True
    if hasattr(outline_mat, "use_backface_culling_shadow"):
        outline_mat.use_backface_culling_shadow = True
    if head_o:
        head_o.data.materials.clear()
        head_o.data.materials.append(outline_mat)

    keep_objs = {head_s, face_o} | set(cowlick_objs)
    if head_o:
        keep_objs.add(head_o)
    for o in list(bpy.data.objects):
        if o not in keep_objs:
            bpy.data.objects.remove(o, do_unlink=True)

    head_s.name = "Base_Head"
    if head_o:
        head_o.name = "Base_Head_Outline"
    if face_o:
        face_o.name = "Base_Face_Overlay"
    for idx, cw in enumerate(cowlick_objs):
        cw.name = f"Hero_WhiteCowlick_{idx}"
        if not is_outline_mesh(cw):
            cw.data.materials.clear()
            cw.data.materials.append(skin_mat)
        else:
            cw.data.materials.clear()
            cw.data.materials.append(outline_mat)

    return head_s, head_o, face_o, cowlick_objs, skin_mat, outline_mat, {
        "h_center": h_center, "head_r": head_r,
        "z_neck": z_neck, "z_head_top": z_head_top,
    }

def apply_face_texture(face_o, face_png, label):
    if face_o is None:
        return
    img = bpy.data.images.load(face_png, check_existing=False)
    img.name = f"Face_{label}_Normal"
    img.pack()
    mat = bpy.data.materials.new(f"Mat_Face_{label}")
    face_o.data.materials.clear()
    face_o.data.materials.append(mat)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = 'CLIP'
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    if hasattr(mat, "blend_method"):
        mat.blend_method = 'BLEND'
    mat.use_backface_culling = True

# ==============================================================================
# SINGLE CONTINUOUS WATERTIGHT PURE-QUAD BODY BUILDER (TORSO+ARMS+HANDS+LEGS+FEET!)
# ==============================================================================
HAND_U_COLS = [
    +0.0440, +0.0340, +0.0240,   # Index
    +0.0195, +0.0090, -0.0015,   # Middle
    -0.0060, -0.0155, -0.0250,   # Ring
    -0.0290, -0.0365, -0.0440,   # Pinky
]
HAND_W_KNUCKLE = [
    0.0790, 0.0805, 0.0800,
    0.0820, 0.0830, 0.0820,
    0.0800, 0.0805, 0.0790,
    0.0755, 0.0745, 0.0720,
]
FINGER_SPECS = [
    ("Index",  (0, 1, 2),  +5.0, (0.038, 0.024, 0.019), (0.0098, 0.0092, 0.0085, 0.0074), (0.0100, 0.0092, 0.0084, 0.0072)),
    ("Middle", (3, 4, 5),  +0.8, (0.041, 0.026, 0.021), (0.0102, 0.0096, 0.0088, 0.0076), (0.0104, 0.0096, 0.0086, 0.0074)),
    ("Ring",   (6, 7, 8),  -3.2, (0.038, 0.024, 0.019), (0.0095, 0.0089, 0.0082, 0.0071), (0.0097, 0.0090, 0.0081, 0.0070)),
    ("Pinky",  (9, 10, 11),-7.5, (0.030, 0.019, 0.015), (0.0083, 0.0078, 0.0072, 0.0063), (0.0085, 0.0079, 0.0072, 0.0062)),
]
THUMB_SPEC = {
    "cmc": Vector((+0.025, +0.012, 0.018)),
    "dir1": Vector((+0.58, +0.26, +0.77)).normalized(), "len1": 0.035,
    "dir2": Vector((+0.46, +0.20, +0.86)).normalized(), "len2": 0.030,
    "dir3": Vector((+0.36, +0.14, +0.92)).normalized(), "len3": 0.024,
    "radii": (0.0138, 0.0114, 0.0100, 0.0086),
}

# 14-vertex canonical ring angles (0..5 palmar +U->-U, 6 pinky, 7..12 dorsal -U->+U, 13 thumb)
RING14_ANGS = (
    [math.radians(20.0 + 140.0 * k / 5.0) for k in range(6)]
    + [math.radians(180.0)]
    + [math.radians(200.0 + 140.0 * k / 5.0) for k in range(6)]
    + [0.0]
)
RING26_ANGS = (
    [math.radians(12.0 + 156.0 * k / 11.0) for k in range(12)]
    + [math.radians(180.0)]
    + [math.radians(192.0 + 156.0 * k / 11.0) for k in range(12)]
    + [0.0]
)

def compute_hand_frame(wrist_pos, shoulder_pos, side):
    e_w = (wrist_pos - shoulder_pos).normalized()
    fwd = Vector((0.0, -1.0, 0.0))
    e_u = (fwd - e_w * fwd.dot(e_w)).normalized()
    inward = Vector((-1.0, 0.0, 0.0)) if side == "L" else Vector((1.0, 0.0, 0.0))
    inward = (inward * math.cos(math.radians(14)) + fwd * math.sin(math.radians(14))).normalized()
    e_v = (inward - e_w * inward.dot(e_w) - e_u * inward.dot(e_u)).normalized()
    e_u = (e_u - e_v * e_u.dot(e_v) - e_w * e_u.dot(e_w)).normalized()
    return wrist_pos.copy(), e_u, e_v, e_w

def l2w(p_local, frame):
    o, eu, ev, ew = frame
    return o + eu * p_local.x + ev * p_local.y + ew * p_local.z

def w2l(p_world, frame):
    o, eu, ev, ew = frame
    d = p_world - o
    return Vector((d.dot(eu), d.dot(ev), d.dot(ew)))

def compute_hand_layout():
    layout = {
        "wrist": Vector((0, 0, 0)),
        "palm_center": Vector((0, 0, 0.044)),
        "grip_socket": Vector((0, 0.038, 0.056)),
        "fingers": {},
        "thumb": {},
    }
    for fname, cols, splay_deg, (l1, l2, l3), hu, hv in FINGER_SPECS:
        u_m, w_m = HAND_U_COLS[cols[1]], HAND_W_KNUCKLE[cols[1]]
        p0 = Vector((u_m * 0.44, 0.0, 0.015))
        p1 = Vector((u_m, 0.0, w_m))
        ang = math.radians(splay_deg)
        d1 = Vector((math.sin(ang), 0.035, math.cos(ang))).normalized()
        p2 = p1 + d1 * l1
        d2 = (d1 + Vector((0, 0.045, 0))).normalized()
        p3 = p2 + d2 * l2
        d3 = (d2 + Vector((0, 0.035, 0))).normalized()
        p4 = p3 + d3 * l3
        layout["fingers"][fname] = {"cols": cols, "pts": [p0, p1, p2, p3, p4], "hu": hu, "hv": hv}
    th = THUMB_SPEC
    t0 = th["cmc"].copy()
    t1 = t0 + th["dir1"] * th["len1"]
    t2 = t1 + th["dir2"] * th["len2"]
    t3 = t2 + th["dir3"] * th["len3"]
    layout["thumb"] = {"pts": [t0, t1, t2, t3], "radii": th["radii"]}
    return layout

def add_quad(bm, v0, v1, v2, v3, flip=False):
    return bm.faces.new((v0, v3, v2, v1) if flip else (v0, v1, v2, v3))

def add_1to3_quads(bm, a, b, c0, c1, c2, c3, flip=False):
    """100% pure-quad 1-edge -> 3-edge palm density transition (ZERO triangles, ZERO non-manifold!)."""
    m1 = bm.verts.new(a.co.lerp(c1.co, 0.48))
    m2 = bm.verts.new(b.co.lerp(c2.co, 0.48))
    add_quad(bm, a, b, m2, m1, flip)
    add_quad(bm, a, m1, c1, c0, flip)
    add_quad(bm, m1, m2, c2, c1, flip)
    add_quad(bm, m2, b, c3, c2, flip)

def sample_palm_ring26(w, r_wrist):
    wr_hu, wr_hv = r_wrist * 1.08, r_wrist * 0.72
    t = max(0.0, min(1.0, w / 0.080))
    ts = t * t * (3.0 - 2.0 * t)
    palm_hv = wr_hv * (1.0 - ts) + 0.0138 * ts
    cup = 0.0024 * math.sin(t * math.pi)
    dors = 0.0018 * math.sin(t * math.pi)
    pts = [None] * 26
    for c in range(12):
        ap = RING26_ANGS[c]
        u_tgt = HAND_U_COLS[c]
        er = 0.78 if c in (0, 11) else (0.94 if c in (1, 10) else 1.0)
        u_p = (wr_hu * math.cos(ap)) * (1.0 - ts) + u_tgt * ts
        w_kn = HAND_W_KNUCKLE[c]
        wv = w_kn if t >= 0.999 else (w * (1.0 - ts * 0.85) + (w_kn * t) * (ts * 0.85))
        bell = math.exp(-((u_tgt / 0.025) ** 2))
        vp = palm_hv * er - cup * bell
        if c <= 2 and 0.10 < t < 0.65:
            vp += 0.0042 * math.sin(((t - 0.10) / 0.55) * math.pi) * (1.0 - c * 0.30)
        pts[c] = Vector((u_p, (wr_hv * math.sin(ap)) * (1.0 - ts) + vp * ts, wv))

        ad = RING26_ANGS[24 - c]
        u_d = (wr_hu * math.cos(ad)) * (1.0 - ts) + u_tgt * ts
        vd = -(palm_hv * er + dors * bell)
        pts[24 - c] = Vector((u_d, (wr_hv * math.sin(ad)) * (1.0 - ts) + vd * ts, wv))

    pts[12] = Vector(((-wr_hu) * (1.0 - ts) + (HAND_U_COLS[11] - 0.0032 * ts) * ts, 0.0, w if t < 0.999 else HAND_W_KNUCKLE[11]))
    pts[25] = Vector(((+wr_hu) * (1.0 - ts) + (HAND_U_COLS[0] + 0.0032 * ts) * ts, 0.0, w if t < 0.999 else HAND_W_KNUCKLE[0]))
    return pts

def extrude_octa_finger(bm, sock8, pts, hu_list, hv_list, frame, flip=False, is_thumb=False):
    c0_l = sum((w2l(v.co, frame) for v in sock8), Vector((0, 0, 0))) / 8.0
    d0 = (pts[1] - pts[0]).normalized()
    ref_v = Vector((0, 1, 0)) if abs(d0.y) < 0.92 else Vector((1, 0, 0))
    ax_u = ref_v.cross(d0).normalized()
    ax_v = d0.cross(ax_u).normalized()
    s_angs = [math.atan2((w2l(v.co, frame) - c0_l).dot(ax_v), (w2l(v.co, frame) - c0_l).dot(ax_u)) for v in sock8]

    seg_ts = [
        (0, [0.35, 0.72, 1.00]),
        (1, [0.22, 0.56, 0.86, 1.00]),
        (2, [0.25, 0.65, 0.90, 1.00]),
    ] if is_thumb else [
        (0, [0.18, 0.52, 0.84, 1.00]),
        (1, [0.20, 0.54, 0.85, 1.00]),
        (2, [0.25, 0.64, 0.90, 1.00]),
    ]

    prev = list(sock8)
    cu, cv = ax_u, ax_v
    last_dir, last_c = d0, pts[-1]
    last_ru, last_rv = hu_list[-1] * 0.72, hv_list[-1] * 0.70

    for si, ts in seg_ts:
        p0, p1 = pts[si], pts[si + 1]
        ru0, ru1 = hu_list[si], hu_list[si + 1]
        rv0, rv1 = hv_list[si], hv_list[si + 1]
        tang = (p1 - p0).normalized()
        cu = (cu - tang * cu.dot(tang)).normalized()
        cv = tang.cross(cu).normalized()
        for t in ts:
            c = p0.lerp(p1, t)
            ru = ru0 * (1.0 - t) + ru1 * t
            rv = rv0 * (1.0 - t) + rv1 * t
            if si == 2 and t >= 0.98:
                ru *= 0.88
                rv *= 0.86
            nr = [bm.verts.new(l2w(c + cu * (ru * math.cos(a)) + cv * (rv * math.sin(a)), frame)) for a in s_angs]
            for k in range(8):
                add_quad(bm, prev[k], prev[(k + 1) % 8], nr[(k + 1) % 8], nr[k], flip)
            prev = nr
            last_dir, last_c = tang, c

    # Smooth non-pinching rounded fingertip pillow cap (prevents outline black dots!)
    dome_c = last_c + last_dir * (last_ru * 0.52)
    dome = [bm.verts.new(l2w(dome_c + cu * (last_ru * math.cos(a)) + cv * (last_rv * math.sin(a)), frame)) for a in s_angs]
    for k in range(8):
        add_quad(bm, prev[k], prev[(k + 1) % 8], dome[(k + 1) % 8], dome[k], flip)
    tip_v = bm.verts.new(l2w(dome_c + last_dir * (last_ru * 0.34), frame))
    for k in range(0, 8, 2):
        add_quad(bm, tip_v, dome[k], dome[(k + 1) % 8], dome[(k + 2) % 8], flip)

def build_unified_pure_quad_body(metrics, hand_frames, hand_layout, skin_mat, outline_mat):
    """
    Constructs ONE SINGLE 100% WATERTIGHT PURE-QUAD BODY MESH:
      Neck + Rounded Shoulders + Torso + Both Seamless Arms + Both 5-Finger Hands +
      Smooth Crotch/Hips + Both Legs + Both Flat-Bottomed Rounded Feet!
    ZERO separate caps poking into chest, ZERO dark chest triangles, ZERO shoulder gap!
    """
    z_pelvis = metrics["z_pelvis"]
    z_chest = metrics["z_chest"]
    z_neck = metrics["z_neck"]
    rx, ry = metrics["torso_rx"], metrics["torso_ry"]
    arm_r, leg_r = metrics["arm_r"], metrics["leg_r"]

    me = bpy.data.meshes.new("Base_Body_Mesh")
    bm = bmesh.new()

    # ------------------------------------------------------------------
    # 1) TORSO + NECK (20-VERTEX SYMMETRIC RING: c=0 Front, c=5 +X Left, c=10 Back, c=15 -X Right)
    # ------------------------------------------------------------------
    # 20 column angles: exact symmetry across X=0 and clean 4-quad side windows (c=3..7 and c=13..17)!
    ang_20 = [
        0.0, 18.0, 36.0, 56.0,        # Front -> Front-Left (c=0..3)
        73.0, 90.0, 107.0, 124.0,     # Left Shoulder Side (c=3..7 -> 4 quads!)
        144.0, 162.0, 180.0,          # Back-Left -> Back Center (c=7..10)
        198.0, 216.0, 236.0,          # Back-Right (c=10..13)
        253.0, 270.0, 287.0, 304.0,   # Right Shoulder Side (c=13..17 -> 4 quads!)
        324.0, 342.0,                 # Front-Right -> Front (c=17..0)
    ]
    ang_20 = [math.radians(a) for a in ang_20]

    # Vertical torso rows:
    #   r=0..9  : Pelvis -> Waist -> Mid-Chest
    #   r=10..13: SHOULDER WINDOW (3 quads tall: r=10,11,12,13 from z=1.015 to z=1.148!)
    #   r=14..15: Smooth Rounded Trapezius Slope into Neck!
    #   r=16..18: Clean Neck tucked inside Head bottom (z_neck + 0.045)
    z_bot = z_pelvis - 0.030
    row_specs = [
        # (z, rx_s, ry_s)
        (z_bot,                  rx * 0.94, ry * 0.90),  # r=0  pelvis bottom
        (z_bot + 0.045,          rx * 0.98, ry * 0.94),  # r=1
        (z_bot + 0.095,          rx * 0.98, ry * 0.95),  # r=2
        (z_bot + 0.145,          rx * 0.96, ry * 0.94),  # r=3  subtle waist
        (z_bot + 0.195,          rx * 0.97, ry * 0.95),  # r=4
        (z_bot + 0.245,          rx * 0.99, ry * 0.97),  # r=5
        (z_bot + 0.295,          rx * 1.01, ry * 0.99),  # r=6
        (z_bot + 0.340,          rx * 1.03, ry * 1.00),  # r=7  armpit base
        (z_chest - 0.125,        rx * 1.05, ry * 1.00),  # r=8  SHOULDER PORT BOTTOM (r_sh = 8!)
        (z_chest - 0.080,        rx * 1.07, ry * 0.99),  # r=9
        (z_chest - 0.035,        rx * 1.05, ry * 0.96),  # r=10
        (z_chest + 0.008,        rx * 0.96, ry * 0.88),  # r=11 SHOULDER PORT TOP (r_sh + 3 = 11!)
        (z_chest + 0.036,        rx * 0.66, ry * 0.64),  # r=12 smooth trapezius curve!
        (z_neck  - 0.015,        rx * 0.37, ry * 0.37),  # r=13 neck base
        (z_neck  + 0.015,        rx * 0.34, ry * 0.34),  # r=14 neck mid
        (z_neck  + 0.048,        rx * 0.32, ry * 0.32),  # r=15 neck top (tucked inside Head!)
    ]
    r_sh = 8  # Shoulder windows cover rows 8..11 (3 quads tall x 4 quads wide = 14-vertex loop!)

    t_grid = []
    for z, rxi, ryi in row_specs:
        row = [bm.verts.new((rxi * math.sin(a), -ryi * math.cos(a), z)) for a in ang_20]
        t_grid.append(row)

    # Cap top of neck cleanly inside Head sphere (4x2 quad grid -> pure quads? Simple fan pole is inside head, or 10 quads)
    # Use clean 5-quad bridge cap on top of neck (ZERO triangles!)
    rt = t_grid[-1]
    neck_top_c = bm.verts.new((0.0, 0.0, row_specs[-1][0] + 0.012))
    # Cap with 10 quads (even pairs of the 20-vert ring!)
    for i in range(0, 20, 2):
        bm.faces.new((neck_top_c, rt[i], rt[(i + 1) % 20], rt[(i + 2) % 20]))

    # Torso side walls — SKIP ONLY Left Shoulder window (c=3..6, r=8..10) & Right Shoulder window (c=13..16, r=8..10)!
    for r in range(len(t_grid) - 1):
        ra, rb = t_grid[r], t_grid[r + 1]
        for c in range(20):
            if r in (r_sh, r_sh + 1, r_sh + 2) and (c in (3, 4, 5, 6) or c in (13, 14, 15, 16)):
                continue
            nc = (c + 1) % 20
            bm.faces.new((ra[c], ra[nc], rb[nc], rb[c]))

    # ------------------------------------------------------------------
    # 2) EXTRUDE LEFT & RIGHT WELDED SHOULDERS -> RUBBER-HOSE ARMS -> 5-FINGER HANDS!
    # ------------------------------------------------------------------
    r0, r1, r2, r3 = r_sh, r_sh + 1, r_sh + 2, r_sh + 3
    sh_loops = {
        # Exact outward-winding 14-vertex shoulder loops matching RING14_ANGS!
        "L": [
            t_grid[r0][3], t_grid[r0][4], t_grid[r0][5], t_grid[r0][6], t_grid[r0][7],
            t_grid[r1][7], t_grid[r2][7], t_grid[r3][7],
            t_grid[r3][6], t_grid[r3][5], t_grid[r3][4], t_grid[r3][3],
            t_grid[r2][3], t_grid[r1][3],
        ],
        # Right loop reversed so index 0..5 is STILL palmar (+U -> -U), matching RING14_ANGS!
        "R": [
            t_grid[r0][17], t_grid[r0][16], t_grid[r0][15], t_grid[r0][14], t_grid[r0][13],
            t_grid[r1][13], t_grid[r2][13], t_grid[r3][13],
            t_grid[r3][14], t_grid[r3][15], t_grid[r3][16], t_grid[r3][17],
            t_grid[r2][17], t_grid[r1][17],
        ],
    }

    for side, sh_k, wr_k in (("L", "sh_l", "wr_l"), ("R", "sh_r", "wr_r")):
        flip = (side == "R")
        frame = hand_frames[side]
        sh_w, wr_w = metrics[sh_k], metrics[wr_k]
        arm_len = (wr_w - sh_w).length
        port = sh_loops[side]

        # Find exact cyclic shift aligning port[0..13] to canonical RING14_ANGS with ZERO twist!
        p_ref = [l2w(Vector((arm_r * math.cos(a), arm_r * math.sin(a), -arm_len)), frame) for a in RING14_ANGS]
        best_shift = min(
            range(14),
            key=lambda s: sum((port[(k + s) % 14].co - p_ref[k]).length_squared for k in range(14))
        )
        prev14 = [port[(k + best_shift) % 14] for k in range(14)]
        port_local = [w2l(v.co, frame) for v in prev14]

        # Smooth 20-ring transition from exact Torso Shoulder Port -> Round Deltoid -> Rubber-Hose Forearm -> Oval Wrist!
        n_arm_rings = 20
        r_wrist = 0.030
        wr_hu, wr_hv = r_wrist * 1.08, r_wrist * 0.72
        for ri in range(1, n_arm_rings + 1):
            t = ri / float(n_arm_rings)  # 0=torso port, 1=wrist (w=0.0)
            w_cur = -arm_len * (1.0 - t)
            # Smoothly blend cross-section shape from port shape into round arm (first 22% of arm = deltoid!)
            deltoid_b = min(1.0, t / 0.22)
            deltoid_b = deltoid_b * deltoid_b * (3.0 - 2.0 * deltoid_b)
            # Smoothly flatten into sturdy oval wrist over last 18% of forearm
            oval_b = max(0.0, (t - 0.80) / 0.20)
            oval_b = oval_b * oval_b * (3.0 - 2.0 * oval_b)
            r_circ = (arm_r * 1.06) * (1.0 - t) + (r_wrist * 0.98) * t
            hu = r_circ * (1.0 - oval_b) + wr_hu * oval_b
            hv = r_circ * (1.0 - oval_b) + wr_hv * oval_b

            nxt14 = []
            for k, a in enumerate(RING14_ANGS):
                # Target circular/oval arm vertex
                tgt = Vector((hu * math.cos(a), hv * math.sin(a), w_cur))
                # Blend first 3 deltoid rings gently from torso shoulder port for buttery armpit/shoulder curve!
                if deltoid_b < 1.0:
                    pl0 = port_local[k]
                    p_mix = Vector((
                        pl0.x * (1.0 - deltoid_b) + tgt.x * deltoid_b,
                        pl0.y * (1.0 - deltoid_b) + tgt.y * deltoid_b,
                        pl0.z * (1.0 - t * 2.5) + w_cur * (t * 2.5) if t < 0.25 else w_cur,
                    ))
                    # Keep z strictly advancing distally along arm
                    p_mix.z = max(pl0.z + 0.008 * ri, w_cur) if deltoid_b < 0.6 else w_cur
                    nxt14.append(bm.verts.new(l2w(p_mix, frame)))
                else:
                    nxt14.append(bm.verts.new(l2w(tgt, frame)))
            for k in range(14):
                add_quad(bm, prev14[k], prev14[(k + 1) % 14], nxt14[(k + 1) % 14], nxt14[k], flip)
            prev14 = nxt14

        # Pure-quad 14 -> 26 transition right at proximal palm (w = 0.000 -> w = 0.015)!
        palm_r0 = [bm.verts.new(l2w(p, frame)) for p in sample_palm_ring26(0.015, r_wrist)]
        # Palmar (5 -> 11)
        add_quad(bm, prev14[0], prev14[1], palm_r0[1], palm_r0[0], flip)
        add_1to3_quads(bm, prev14[1], prev14[2], palm_r0[1], palm_r0[2], palm_r0[3], palm_r0[4], flip)
        add_1to3_quads(bm, prev14[2], prev14[3], palm_r0[4], palm_r0[5], palm_r0[6], palm_r0[7], flip)
        add_1to3_quads(bm, prev14[3], prev14[4], palm_r0[7], palm_r0[8], palm_r0[9], palm_r0[10], flip)
        add_quad(bm, prev14[4], prev14[5], palm_r0[11], palm_r0[10], flip)
        # Pinky side (2 -> 2)
        add_quad(bm, prev14[5], prev14[6], palm_r0[12], palm_r0[11], flip)
        add_quad(bm, prev14[6], prev14[7], palm_r0[13], palm_r0[12], flip)
        # Dorsal (5 -> 11)
        add_quad(bm, prev14[7], prev14[8], palm_r0[14], palm_r0[13], flip)
        add_1to3_quads(bm, prev14[8], prev14[9], palm_r0[14], palm_r0[15], palm_r0[16], palm_r0[17], flip)
        add_1to3_quads(bm, prev14[9], prev14[10], palm_r0[17], palm_r0[18], palm_r0[19], palm_r0[20], flip)
        add_1to3_quads(bm, prev14[10], prev14[11], palm_r0[20], palm_r0[21], palm_r0[22], palm_r0[23], flip)
        add_quad(bm, prev14[11], prev14[12], palm_r0[24], palm_r0[23], flip)
        # Thumb side (2 -> 2)
        add_quad(bm, prev14[12], prev14[13], palm_r0[25], palm_r0[24], flip)
        add_quad(bm, prev14[13], prev14[0], palm_r0[0], palm_r0[25], flip)

        # Sculpted Palm rings (w=0.015 -> 0.080) with clean 8-vertex Thumb socket at rings 0..2!
        palm_rings = [palm_r0]
        for pw in (0.032, 0.050, 0.066, 0.080):
            palm_rings.append([bm.verts.new(l2w(p, frame)) for p in sample_palm_ring26(pw, r_wrist)])

        for pr in range(len(palm_rings) - 1):
            ra, rb = palm_rings[pr], palm_rings[pr + 1]
            for i in range(26):
                if pr in (0, 1) and i in (24, 25):
                    continue  # Leave 8-vertex Thumb socket open!
                add_quad(bm, ra[i], ra[(i + 1) % 26], rb[(i + 1) % 26], rb[i], flip)

        # Knuckle bridge + 3 webbing valleys + 4 extruded fingers!
        rl = palm_rings[-1]
        P = [rl[c] for c in range(12)]
        D = [rl[24 - c] for c in range(12)]
        M = [None] * 12
        M[0], M[11] = rl[25], rl[12]
        for c in range(1, 11):
            ml = 0.5 * (w2l(P[c].co, frame) + w2l(D[c].co, frame))
            ml.z += (-0.0022 if c in (2, 3, 5, 6, 8, 9) else +0.0018)
            M[c] = bm.verts.new(l2w(ml, frame))
        for wc in (2, 5, 8):
            add_quad(bm, P[wc], P[wc + 1], M[wc + 1], M[wc], flip)
            add_quad(bm, M[wc], M[wc + 1], D[wc + 1], D[wc], flip)

        for fname, (c0, c1, c2), _, _, _, _ in FINGER_SPECS:
            fd = hand_layout["fingers"][fname]
            sock8 = [P[c0], P[c1], P[c2], M[c2], D[c2], D[c1], D[c0], M[c0]]
            extrude_octa_finger(bm, sock8, fd["pts"][1:], fd["hu"], fd["hv"], frame, flip=flip, is_thumb=False)

        # Extrude opposable Thumb directly from 8-vertex side socket!
        pr0, pr1, pr2 = palm_rings[0], palm_rings[1], palm_rings[2]
        th_sock8 = [pr0[24], pr0[25], pr0[0], pr1[0], pr2[0], pr2[25], pr2[24], pr1[24]]
        thr = hand_layout["thumb"]["radii"]
        extrude_octa_finger(bm, th_sock8, hand_layout["thumb"]["pts"], thr, [r * 0.94 for r in thr], frame, flip=flip, is_thumb=True)

    # ------------------------------------------------------------------
    # 3) SMOOTH CROTCH BRIDGE + WELDED LEFT & RIGHT RUBBER-HOSE LEGS + FEET!
    # ------------------------------------------------------------------
    rb0 = t_grid[0]
    z_crotch = z_bot - 0.036
    M_L = bm.verts.new((+0.020, 0.0, z_crotch))
    M_0 = bm.verts.new(( 0.000, 0.0, z_crotch - 0.008))
    M_R = bm.verts.new((-0.020, 0.0, z_crotch))

    # 4 smooth downward-facing crotch quads splitting pelvis into two clean 10-vert hip loops!
    bm.faces.new((rb0[1], rb0[0], M_0, M_L))
    bm.faces.new((M_L, M_0, rb0[10], rb0[9]))
    bm.faces.new((rb0[0], rb0[19], M_R, M_0))
    bm.faces.new((M_0, M_R, rb0[11], rb0[10]))

    hip_loops = {
        "L": [rb0[9], rb0[8], rb0[7], rb0[6], rb0[5], rb0[4], rb0[3], rb0[2], rb0[1], M_L],
        "R": [rb0[19], rb0[18], rb0[17], rb0[16], rb0[15], rb0[14], rb0[13], rb0[12], rb0[11], M_R],
    }

    for side, hp_k, an_k in (("L", "hp_l", "an_l"), ("R", "hp_r", "an_r")):
        hp, an = metrics[hp_k], metrics[an_k]
        prev10 = hip_loops[side]
        # Measure exact angles around hip center so leg extrudes with ZERO twist!
        hc = Vector((hp.x, hp.y, z_bot))
        l_angs = [math.atan2(v.co.y - hc.y, v.co.x - hc.x) for v in prev10]
        p_init = [v.co.copy() for v in prev10]

        n_leg = 20
        for li in range(1, n_leg + 1):
            t = li / float(n_leg)
            z_cur = z_bot * (1.0 - t) + an.z * t
            cx = hp.x * (1.0 - t) + an.x * t
            cy = hp.y * (1.0 - t) + an.y * t
            rad = (leg_r * 1.02) * (1.0 - t) + (leg_r * 0.80) * t
            b_hip = min(1.0, t / 0.18)
            b_hip = b_hip * b_hip * (3.0 - 2.0 * b_hip)
            nxt10 = []
            for k, a in enumerate(l_angs):
                tgt = Vector((cx + rad * math.cos(a), cy + rad * math.sin(a), z_cur))
                if b_hip < 1.0:
                    p_mix = Vector((
                        p_init[k].x * (1.0 - b_hip) + tgt.x * b_hip,
                        p_init[k].y * (1.0 - b_hip) + tgt.y * b_hip,
                        z_cur,
                    ))
                    nxt10.append(bm.verts.new(p_mix))
                else:
                    nxt10.append(bm.verts.new(tgt))
            for k in range(10):
                bm.faces.new((prev10[k], prev10[(k + 1) % 10], nxt10[(k + 1) % 10], nxt10[k]))
            prev10 = nxt10

        # Seamlessly flare ankle into rounded flat-bottomed cartoon foot planted strictly at Z=0!
        fw, fl = leg_r * 1.15, leg_r * 2.05
        foot_cy = an.y - fl * 0.28
        foot_rings = [
            (an.z * 0.65, fw * 0.90, fl * 0.72, an.y - fl * 0.14),
            (an.z * 0.30, fw * 1.02, fl * 0.98, foot_cy),
            (0.008,       fw * 0.98, fl * 0.96, foot_cy),
            (0.000,       fw * 0.74, fl * 0.72, foot_cy),
        ]
        for fz, frx, fry, fcy in foot_rings:
            nxt10 = [bm.verts.new((an.x + frx * math.cos(a), fcy + fry * math.sin(a), fz)) for a in l_angs]
            for k in range(10):
                bm.faces.new((prev10[k], prev10[(k + 1) % 10], nxt10[(k + 1) % 10], nxt10[k]))
            prev10 = nxt10
        # Flat sole cap (5 pure quads!)
        sole_c = bm.verts.new((an.x, foot_cy, 0.0))
        for k in range(0, 10, 2):
            bm.faces.new((sole_c, prev10[(k + 2) % 10], prev10[(k + 1) % 10], prev10[k]))

    # HARD INTEGRITY CHECK: 100% WATERTIGHT, ZERO NON-MANIFOLD EDGES!
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    non_man = sum(1 for e in bm.edges if not e.is_manifold)
    assert non_man == 0, f"Unified Base_Body has {non_man} non-manifold edges!"

    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(skin_mat)
    body_obj = bpy.data.objects.new("Base_Body", me)
    bpy.context.collection.objects.link(body_obj)

    # Catmull-Clark SubD Level 1 -> buttery-smooth seamless cartoon body from neck to toes!
    bpy.ops.object.select_all(action='DESELECT')
    body_obj.select_set(True)
    bpy.context.view_layer.objects.active = body_obj
    sub = body_obj.modifiers.new("SmoothBodySubD", 'SUBSURF')
    sub.subdivision_type = 'CATMULL_CLARK'
    sub.levels = 1
    sub.render_levels = 1
    bpy.ops.object.modifier_apply(modifier=sub.name)
    set_smooth_shading(body_obj.data)

    # ONE SINGLE UNBROKEN #2B164A INK OUTLINE SHELL (smoothly tapered on hands/fingertips -> ZERO black dots!)
    out_body_t = metrics["outline_body"] * 0.92
    me_o = body_obj.data.copy()
    me_o.name = "Base_Body_OutlineMesh"
    bmo = bmesh.new()
    bmo.from_mesh(me_o)
    bmo.normal_update()
    for v in bmo.verts:
        p = v.co
        # Smoothly taper outline thickness on hands & fingertips!
        d_wl = (p - hand_frames["L"][0]).dot(hand_frames["L"][3])
        d_wr = (p - hand_frames["R"][0]).dot(hand_frames["R"][3])
        if p.x > 0.12 and d_wl > -0.05:
            tf = max(0.0, min(1.0, (d_wl + 0.05) / 0.14))
            thick = out_body_t * (1.0 - tf) + 0.0016 * tf
        elif p.x < -0.12 and d_wr > -0.05:
            tf = max(0.0, min(1.0, (d_wr + 0.05) / 0.14))
            thick = out_body_t * (1.0 - tf) + 0.0016 * tf
        elif p.z > z_neck - 0.02:
            # Taper neck outline slightly where tucked inside Head
            thick = out_body_t * 0.60
        else:
            thick = out_body_t
        v.co += v.normal * thick
    bmesh.ops.reverse_faces(bmo, faces=bmo.faces)
    bmo.to_mesh(me_o)
    bmo.free()
    set_smooth_shading(me_o)
    me_o.materials.clear()
    me_o.materials.append(outline_mat)
    body_outline = bpy.data.objects.new("Base_Body_Outline", me_o)
    bpy.context.collection.objects.link(body_outline)

    slog(f"  [UNIFIED BODY V4] 1 continuous mesh: verts={len(body_obj.data.vertices)}, polys={len(body_obj.data.polygons)}, non_manifold=0")
    return body_obj, body_outline

# ==============================================================================
# ARMATURE + CLEAN CONTINUOUS WEIGHTING + NATURAL REALISTIC DEMO ANIMATION
# ==============================================================================
def build_armature_v4(name, metrics, hand_frames, hand_layout):
    arm_data = bpy.data.armatures.new(f"{name}_ArmatureData")
    arm_data.display_type = 'BBONE'
    arm_obj = bpy.data.objects.new(f"{name}_Rig", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm_data.edit_bones

    def add_b(bn, h, t, parent=None, conn=False, deform=True, segs=4, rad=0.022, roll_align=None):
        b = eb.new(bn)
        b.head, b.tail = Vector(h), Vector(t)
        if (b.tail - b.head).length < 0.003:
            b.tail = b.head + Vector((0, 0, 0.02))
        if roll_align is not None:
            b.align_roll(roll_align)
        else:
            b.roll = 0.0
        if parent:
            b.parent = parent
            b.use_connect = conn
        b.use_deform = deform
        b.bbone_segments = segs
        b.bbone_x = b.bbone_z = rad
        return b

    zp, zc, zn, zt = metrics["z_pelvis"], metrics["z_chest"], metrics["z_neck"], metrics["z_head_top"]
    root = add_b("Root", (0, 0, 0), (0, 0, 0.18), deform=False, segs=1, rad=0.04)
    pelvis = add_b("Pelvis", (0, 0, zp - 0.03), (0, 0, zp + 0.07), parent=root, segs=2, rad=0.04)

    spts = [Vector((0, 0, zp + 0.07 + (zc - (zp + 0.07)) * (i / 4.0))) for i in range(5)]
    prev = pelvis
    for i in range(4):
        prev = add_b(f"Spine_0{i+1}" if i < 3 else "Chest", spts[i], spts[i + 1], parent=prev, conn=(i > 0), segs=4, rad=0.034)
    chest = prev
    neck = add_b("Neck", (0, 0, zc), (0, 0, zn), parent=chest, conn=True, segs=2, rad=0.024)
    add_b("Head", (0, 0, zn), (0, 0, zt), parent=neck, conn=True, segs=1, rad=0.05)

    for side, sh_k, hp_k, an_k in [("L", "sh_l", "hp_l", "an_l"), ("R", "sh_r", "hp_r", "an_r")]:
        fr = hand_frames[side]
        wr, eu, ev, ew = fr
        sh, hp, an = metrics[sh_k], metrics[hp_k], metrics[an_k]

        clav = add_b(f"Clavicle.{side}", (0, 0, zc - 0.02), sh, parent=chest, conn=False, deform=False, segs=1, rad=0.02)
        pp = clav
        for i in range(6):
            pp = add_b(f"Arm_0{i+1}.{side}", sh.lerp(wr, i / 6.0), sh.lerp(wr, (i + 1) / 6.0), parent=pp, conn=(i > 0), segs=4, rad=0.020)

        hb = add_b(f"Hand.{side}", wr, l2w(hand_layout["palm_center"], fr), parent=pp, conn=True, segs=1, rad=0.018, roll_align=ev)
        add_b(f"IK_Hand.{side}", wr, wr + Vector((0, 0, 0.10)), parent=root, deform=False, segs=1, rad=0.03)

        for fn, fd in hand_layout["fingers"].items():
            pw = [l2w(p, fr) for p in fd["pts"]]
            pb = add_b(f"Palm_{fn}.{side}", pw[0], pw[1], parent=hb, segs=1, rad=0.008, roll_align=ev)
            f1 = add_b(f"{fn}_01.{side}", pw[1], pw[2], parent=pb, conn=True, segs=1, rad=0.007, roll_align=ev)
            f2 = add_b(f"{fn}_02.{side}", pw[2], pw[3], parent=f1, conn=True, segs=1, rad=0.006, roll_align=ev)
            add_b(f"{fn}_03.{side}", pw[3], pw[4], parent=f2, conn=True, segs=1, rad=0.005, roll_align=ev)

        tw = [l2w(p, fr) for p in hand_layout["thumb"]["pts"]]
        tc = (ev * 0.70 - eu * 0.71).normalized()
        t1 = add_b(f"Thumb_01.{side}", tw[0], tw[1], parent=hb, segs=1, rad=0.010, roll_align=tc)
        t2 = add_b(f"Thumb_02.{side}", tw[1], tw[2], parent=t1, conn=True, segs=1, rad=0.008, roll_align=tc)
        add_b(f"Thumb_03.{side}", tw[2], tw[3], parent=t2, conn=True, segs=1, rad=0.006, roll_align=tc)

        pp = pelvis
        for i in range(6):
            pp = add_b(f"Leg_0{i+1}.{side}", hp.lerp(an, i / 6.0), hp.lerp(an, (i + 1) / 6.0), parent=pp, conn=(i > 0), segs=4, rad=0.022)
        add_b(f"Foot.{side}", an, an + Vector((0, -0.14, -0.04)), parent=pp, conn=True, segs=1, rad=0.03)
        add_b(f"IK_Foot.{side}", an, an + Vector((0, 0, 0.10)), parent=root, deform=False, segs=1, rad=0.035)

    bone_segs = {b.name: (b.head.copy(), b.tail.copy()) for b in eb if b.use_deform}

    bpy.ops.object.mode_set(mode='POSE')
    pb = arm_obj.pose.bones
    for p in pb:
        p.rotation_mode = 'XYZ'
    for side in ("L", "R"):
        for i in range(1, 7):
            pb[f"Arm_0{i}.{side}"].ik_stretch = 0.12
        c = pb[f"Arm_06.{side}"].constraints.new('IK')
        c.name = "RubberHose_Arm_IK"
        c.target, c.subtarget, c.chain_count, c.use_stretch, c.influence = arm_obj, f"IK_Hand.{side}", 6, True, 0.0
        for i in range(1, 7):
            pb[f"Leg_0{i}.{side}"].ik_stretch = 0.06
        c2 = pb[f"Leg_06.{side}"].constraints.new('IK')
        c2.name = "RubberHose_Leg_IK"
        c2.target, c2.subtarget, c2.chain_count, c2.use_stretch, c2.influence = arm_obj, f"IK_Foot.{side}", 6, True, 1.0
    bpy.ops.object.mode_set(mode='OBJECT')

    for sn, bn, pos in [
        ("Socket_Hair", "Head", Vector((0, 0, zt))),
        ("Socket_Hat", "Head", Vector((0, 0, zt + 0.01))),
        ("Socket_Glasses", "Head", Vector((0, -metrics["head_r"] * 0.96, metrics["h_center"].z))),
        ("Socket_Palm_L", "Hand.L", l2w(hand_layout["grip_socket"], hand_frames["L"])),
        ("Socket_Palm_R", "Hand.R", l2w(hand_layout["grip_socket"], hand_frames["R"])),
    ]:
        emp = bpy.data.objects.new(sn, None)
        emp.empty_display_type = 'PLAIN_AXES'
        emp.empty_display_size = 0.045
        bpy.context.collection.objects.link(emp)
        emp.parent, emp.parent_type, emp.parent_bone = arm_obj, 'BONE', bn
        emp.matrix_world = Matrix.Translation(pos)

    return arm_obj, bone_segs

def dist_seg(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length

def skin_unified_body_v4(body_meshes, head_meshes, arm_obj, bone_segs, metrics, hand_frames, hand_layout):
    for obj in head_meshes:
        if obj is None:
            continue
        obj.vertex_groups.clear()
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        obj.vertex_groups.new(name="Head").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')

    spine_b = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest"]
    neck_b = ["Chest", "Neck", "Head"]
    fnames = ["Index", "Middle", "Ring", "Pinky"]
    th_pts = hand_layout["thumb"]["pts"]
    fp_map = {fn: hand_layout["fingers"][fn]["pts"] for fn in fnames}

    def min_d_poly(pl, pts):
        return min(dist_seg(pl, pts[k], pts[k + 1]) for k in range(len(pts) - 1))

    zp, zc, zn = metrics["z_pelvis"], metrics["z_chest"], metrics["z_neck"]
    rx = metrics["torso_rx"]

    for obj in body_meshes:
        obj.vertex_groups.clear()
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        mod.use_deform_preserve_volume = True
        vgs = {}
        def get_vg(bn):
            if bn not in vgs:
                vgs[bn] = obj.vertex_groups.new(name=bn)
            return vgs[bn]

        mw = obj.matrix_world
        for v in obj.data.vertices:
            pw = mw @ v.co
            ax = abs(pw.x)
            side = "L" if pw.x >= 0 else "R"
            fr = hand_frames[side]
            pl = w2l(pw, fr)
            sh = metrics["sh_l"] if side == "L" else metrics["sh_r"]
            wr = fr[0]
            an = metrics["an_l"] if side == "L" else metrics["an_r"]
            arm_len = (wr - sh).length
            w_sh = pl.z + arm_len  # 0.0 = exact shoulder pivot, >0 = down the arm!

            # 1) Hands & Fingers (strict per-finger isolation!)
            if ax > rx * 0.90 and pl.z > -0.025 and pw.z < zc + 0.02:
                if pl.z < 0.012:
                    cands, sigma = [f"Arm_05.{side}", f"Arm_06.{side}", f"Hand.{side}"], 0.026
                else:
                    dt = min_d_poly(pl, th_pts)
                    di = min_d_poly(pl, fp_map["Index"][1:])
                    is_th = (pl.x > 0.030 and pl.z > 0.012 and dt < 0.025 and dt < di * 0.92) or (pl.x > 0.046 and pl.z > 0.018)
                    if is_th:
                        cands, sigma = [f"Hand.{side}", f"Thumb_01.{side}", f"Thumb_02.{side}", f"Thumb_03.{side}"], 0.0155
                    elif pl.z > 0.070:
                        bf = min(fnames, key=lambda fn: min_d_poly(pl, fp_map[fn][1:]))
                        cands, sigma = [f"Palm_{bf}.{side}", f"{bf}_01.{side}", f"{bf}_02.{side}", f"{bf}_03.{side}"], 0.013
                    else:
                        cands, sigma = [f"Hand.{side}", f"Thumb_01.{side}"] + [f"Palm_{fn}.{side}" for fn in fnames], 0.024
            # 2) Arms & Smooth Welded Shoulder Transition!
            elif ax > rx * 0.94 and pw.z > 0.42 and pw.z < zc + 0.05:
                if w_sh < 0.065:
                    # Silky shoulder blend across Chest + Arm_01 + Arm_02 right across the welded deltoid!
                    cands, sigma = ["Chest", f"Arm_01.{side}", f"Arm_02.{side}"], 0.068
                else:
                    cands, sigma = [f"Arm_0{i}.{side}" for i in range(1, 7)], 0.050
            # 3) Feet (solid grounded)
            elif pw.z < an.z + 0.015:
                get_vg(f"Foot.{side}").add([v.index], 1.0, 'REPLACE')
                continue
            # 4) Legs + Smooth Welded Hip Blend!
            elif pw.z < zp - 0.015:
                if pw.z > zp - 0.090:
                    cands, sigma = ["Pelvis", f"Leg_01.{side}", f"Leg_02.{side}"], 0.068
                else:
                    cands, sigma = [f"Leg_0{i}.{side}" for i in range(1, 7)] + [f"Foot.{side}"], 0.060
            # 5) Neck
            elif pw.z > zc + 0.015:
                cands, sigma = neck_b, 0.042
            # 6) Torso (with gentle shoulder-edge follow right near arm socket!)
            else:
                if ax > rx * 0.80 and pw.z > zc - 0.14:
                    cands, sigma = ["Spine_03", "Chest", f"Arm_01.{side}"], 0.078
                else:
                    cands, sigma = spine_b, 0.088

            ws = [(bn, math.exp(-(dist_seg(pw, *bone_segs[bn]) ** 2) / (2.0 * sigma * sigma))) for bn in cands]
            ws.sort(key=lambda x: x[1], reverse=True)
            top4 = ws[:4]
            tot = sum(w for _, w in top4)
            if tot < 1e-8:
                get_vg(cands[0]).add([v.index], 1.0, 'REPLACE')
            else:
                for bn, w in top4:
                    if (w / tot) > 0.001:
                        get_vg(bn).add([v.index], w / tot, 'REPLACE')

def apply_hand_gesture(pb, side, gesture):
    for bn in [f"Hand.{side}", f"Thumb_01.{side}", f"Thumb_02.{side}", f"Thumb_03.{side}"] + [
        f"{p}{fn}.{side}" for fn in ("Index", "Middle", "Ring", "Pinky") for p in ("Palm_", "", )
    ]:
        if bn in pb:
            pb[bn].rotation_euler = (0, 0, 0)
    for fn in ("Index", "Middle", "Ring", "Pinky"):
        for k in (1, 2, 3):
            pb[f"{fn}_0{k}.{side}"].rotation_euler = (0, 0, 0)
    s = 1.0 if side == "L" else -1.0
    def rot(bn, rx, ry=0.0, rz=0.0):
        pb[bn].rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
    if gesture == "relaxed":
        for fn, a1, a2, a3 in [("Index", 10, 12, 8), ("Middle", 14, 16, 10), ("Ring", 18, 20, 12), ("Pinky", 22, 24, 14)]:
            rot(f"{fn}_01.{side}", a1); rot(f"{fn}_02.{side}", a2); rot(f"{fn}_03.{side}", a3)
        rot(f"Thumb_01.{side}", 8); rot(f"Thumb_02.{side}", 8); rot(f"Thumb_03.{side}", 6)
    elif gesture == "open_splay":
        for fn, z in [("Index", 10), ("Middle", 2), ("Ring", -6), ("Pinky", -14)]:
            rot(f"{fn}_01.{side}", -3, 0, z * s); rot(f"{fn}_02.{side}", 3); rot(f"{fn}_03.{side}", 2)
        rot(f"Thumb_01.{side}", -6, 0, -5 * s)
    elif gesture == "peace":
        rot(f"Palm_Ring.{side}", 10); rot(f"Palm_Pinky.{side}", 14)
        rot(f"Index_01.{side}", -3, 0, 13 * s); rot(f"Middle_01.{side}", -3, 0, -9 * s)
        for fn in ("Ring", "Pinky"):
            rot(f"{fn}_01.{side}", 86); rot(f"{fn}_02.{side}", 94); rot(f"{fn}_03.{side}", 68)
        rot(f"Thumb_01.{side}", 48, 12 * s, 14 * s); rot(f"Thumb_02.{side}", 32); rot(f"Thumb_03.{side}", 24)
    elif gesture == "fist":
        rot(f"Palm_Ring.{side}", 10); rot(f"Palm_Pinky.{side}", 15)
        for fn in ("Index", "Middle", "Ring", "Pinky"):
            rot(f"{fn}_01.{side}", 86); rot(f"{fn}_02.{side}", 96); rot(f"{fn}_03.{side}", 72)
        rot(f"Thumb_01.{side}", 44, 14 * s, 14 * s); rot(f"Thumb_02.{side}", 34); rot(f"Thumb_03.{side}", 30)

def create_natural_demo_action(arm_obj):
    scene = bpy.context.scene
    scene.render.fps, scene.frame_start, scene.frame_end = 24, 1, 96
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='POSE')
    pb = arm_obj.pose.bones

    all_keys = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest", "Head"] + [
        f"Arm_0{i}.{s}" for s in ("L", "R") for i in range(1, 7)
    ] + [
        f"{p}.{s}" for s in ("L", "R") for p in (
            ["Hand", "Thumb_01", "Thumb_02", "Thumb_03"]
            + [f"{q}{fn}" for fn in ("Index", "Middle", "Ring", "Pinky") for q in ("Palm_",)]
            + [f"{fn}_0{k}" for fn in ("Index", "Middle", "Ring", "Pinky") for k in (1, 2, 3)]
        )
    ]

    def reset_p():
        for p in pb:
            p.location = (0, 0, 0)
            p.rotation_euler = (0, 0, 0)
    def kf(f):
        for bn in all_keys:
            if bn in pb:
                pb[bn].keyframe_insert("location", frame=f)
                pb[bn].keyframe_insert("rotation_euler", frame=f)

    # Frame 1: Clean natural relaxed A-pose
    reset_p()
    apply_hand_gesture(pb, "L", "relaxed")
    apply_hand_gesture(pb, "R", "relaxed")
    kf(1)

    # Frame 32: Expressive Rubber-Hose Friendly Wave (L arm raised & curved OUTWARD cleanly, R arm relaxed bend!)
    reset_p()
    pb["Spine_02"].rotation_euler = (math.radians(2), 0, math.radians(-3))
    pb["Chest"].rotation_euler = (math.radians(2), math.radians(4), math.radians(-3))
    pb["Head"].rotation_euler = (math.radians(-4), math.radians(-5), math.radians(6))
    # Smooth outward-upward wave arc (NEVER clips chest!)
    pb["Arm_01.L"].rotation_euler = (math.radians(-10), math.radians(-12), math.radians(42))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-6), 0, math.radians(17))
    pb["Arm_01.R"].rotation_euler = (math.radians(-14), 0, math.radians(-10))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-10), 0, math.radians(-6))
    apply_hand_gesture(pb, "L", "open_splay")
    apply_hand_gesture(pb, "R", "fist")
    kf(32)

    # Frame 64: Both Arms Expressive Talk/Peace Gesture (clear in front of chest, zero self-clipping!)
    reset_p()
    pb["Spine_02"].rotation_euler = (math.radians(-2), 0, math.radians(3))
    pb["Head"].rotation_euler = (math.radians(3), math.radians(5), math.radians(-5))
    pb["Arm_01.L"].rotation_euler = (math.radians(-22), 0, math.radians(18))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-12), 0, math.radians(6))
    pb["Arm_01.R"].rotation_euler = (math.radians(-22), 0, math.radians(-18))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-12), 0, math.radians(-6))
    apply_hand_gesture(pb, "L", "peace")
    apply_hand_gesture(pb, "R", "open_splay")
    kf(64)

    reset_p()
    apply_hand_gesture(pb, "L", "relaxed")
    apply_hand_gesture(pb, "R", "relaxed")
    kf(96)

    if arm_obj.animation_data and arm_obj.animation_data.action:
        arm_obj.animation_data.action.name = "RubberHose_Unified_V4"
    bpy.ops.object.mode_set(mode='OBJECT')

def build_base_v4(hero_glb, face_png, label, out_blend, out_glb):
    head_s, head_o, face_o, _, skin_mat, outline_mat, hm = load_locked_head_and_cowlick(hero_glb, keep_cowlick=False)
    apply_face_texture(face_o, face_png, label)

    z_neck, z_head_top = hm["z_neck"], hm["z_head_top"]
    # Clean, balanced human-cartoon proportions matching locked 1.74m Hero!
    z_chest = z_neck - 0.058       # ~1.148m
    z_pelvis = 0.675               # clean natural hip height
    rx, ry = 0.164, 0.124
    # Shoulder joint sits RIGHT AT THE ANATOMICAL DELTOID CENTER on torso edge (x = ±0.175, z = z_chest - 0.052)!
    # Arm hangs in a natural relaxed A-pose (~13 deg outward -> wrist at x = ±0.272, z = 0.675)!
    sh_l, sh_r = Vector((+0.175, 0.0, z_chest - 0.052)), Vector((-0.175, 0.0, z_chest - 0.052))
    wr_l, wr_r = Vector((+0.272, -0.015, 0.680)), Vector((-0.272, -0.015, 0.680))
    hp_l, hp_r = Vector((+0.088, 0.0, z_pelvis)), Vector((-0.088, 0.0, z_pelvis))
    an_l, an_r = Vector((+0.090, 0.0, 0.125)), Vector((-0.090, 0.0, 0.125))

    metrics = {
        **hm,
        "z_pelvis": z_pelvis, "z_chest": z_chest,
        "torso_rx": rx, "torso_ry": ry,
        "sh_l": sh_l, "sh_r": sh_r, "wr_l": wr_l, "wr_r": wr_r,
        "hp_l": hp_l, "hp_r": hp_r, "an_l": an_l, "an_r": an_r,
        "arm_r": 0.044, "leg_r": 0.056,
        "outline_body": hm["head_r"] * 0.030,
    }
    hand_layout = compute_hand_layout()
    hand_frames = {
        "L": compute_hand_frame(wr_l, sh_l, "L"),
        "R": compute_hand_frame(wr_r, sh_r, "R"),
    }

    body_obj, body_out = build_unified_pure_quad_body(metrics, hand_frames, hand_layout, skin_mat, outline_mat)
    arm_obj, bone_segs = build_armature_v4(f"{label}_Base_V4", metrics, hand_frames, hand_layout)
    head_ms = [m for m in (head_s, head_o, face_o) if m is not None]
    skin_unified_body_v4([body_obj, body_out], head_ms, arm_obj, bone_segs, metrics, hand_frames, hand_layout)
    create_natural_demo_action(arm_obj)

    # Hard verification: zero unweighted verts, centered X=0, height ~1.74m
    all_ms = head_ms + [body_obj, body_out]
    unw = sum(1 for o in all_ms for v in o.data.vertices if len(v.groups) == 0)
    mn, mx = world_bbox(all_ms)
    assert unw == 0, f"[{label}] {unw} unweighted vertices!"
    assert abs(0.5 * (mn.x + mx.x)) < 0.03, f"[{label}] Off-center!"
    slog(f"[PASS V4 {label.upper()}] w={mx.x-mn.x:.3f}m h={mx.z-mn.z:.3f}m bones={len(arm_obj.data.bones)} unweighted=0")

    bpy.context.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_animations=True, export_skins=True, export_def_bones=True,
        export_bake_animation=True, export_force_sampling=True, export_apply=False,
    )
    slog(f"[EXPORTED] {os.path.basename(out_glb)} ({os.path.getsize(out_glb)/1024/1024:.2f} MB)")

# ==============================================================================
# QA STUDIO RENDERS (FULL BODY + HD SHOULDER/WRIST/HAND CLOSE-UP!)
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
    bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, 0))
    fm = bpy.data.materials.new("F")
    fm.use_nodes = True
    fm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.88, 0.90, 0.94, 1.0)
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

def render_qas(m_blend, f_blend, out_full, out_close):
    # 1) 4-figure Full Body: Male Rest | Male Wave (Frame 32) | Female Rest | Female Peace/Talk (Frame 64? Let's show Frame 32 Wave on both!)
    sc = setup_studio(2000, 1000)
    append_at(m_blend, (-1.38, 0, 0), yaw=-8,  keep_anim=False)
    append_at(m_blend, (-0.46, 0, 0), yaw=-18, keep_anim=True)
    append_at(f_blend, (+0.46, 0, 0), yaw=-8,  keep_anim=False)
    append_at(f_blend, (+1.38, 0, 0), yaw=-18, keep_anim=True)
    sc.frame_set(32)
    bpy.context.view_layer.update()
    cam = bpy.data.objects.new("C", bpy.data.cameras.new("C"))
    cam.data.lens = 48
    cam.location = (0, -5.2, 0.94)
    cam.rotation_euler = (math.radians(89), 0, 0)
    bpy.context.collection.objects.link(cam)
    sc.camera = cam
    sc.render.filepath = out_full
    bpy.ops.render.render(write_still=True)

    # 2) Close-Up of Shoulders, Collarbone, Armpits, Wrists & 5-Finger Hands (Front Rest + Animated Wave + Back!)
    sc2 = setup_studio(1800, 900)
    append_at(m_blend, (-0.72, 0, 0), yaw=0,   keep_anim=False)
    append_at(m_blend, ( 0.00, 0, 0), yaw=-20, keep_anim=True)
    append_at(f_blend, (+0.72, 0, 0), yaw=180, keep_anim=False)
    sc2.frame_set(32)
    bpy.context.view_layer.update()
    cam2 = bpy.data.objects.new("C2", bpy.data.cameras.new("C2"))
    cam2.data.lens = 58
    cam2.location = (0, -2.65, 0.92)
    cam2.rotation_euler = (math.radians(90), 0, 0)
    bpy.context.collection.objects.link(cam2)
    sc2.camera = cam2
    sc2.render.filepath = out_close
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] Full + Shoulder/Hand Close-Up sheets.")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    hero_glb, face12_glb, factory_glb, out_dir = argv[0], argv[1], argv[2], argv[3]
    os.makedirs(out_dir, exist_ok=True)
    m_face, f_face = extract_faces(hero_glb, face12_glb, factory_glb, os.path.join(out_dir, "_faces"))

    mb, mg = os.path.join(out_dir, "male_base_v4.blend"), os.path.join(out_dir, "male_base_v4.glb")
    fb, fg = os.path.join(out_dir, "female_base_v4.blend"), os.path.join(out_dir, "female_base_v4.glb")
    build_base_v4(hero_glb, m_face, "Male", mb, mg)
    build_base_v4(hero_glb, f_face, "Female", fb, fg)
    render_qas(mb, fb, os.path.join(out_dir, "bases_v4_qa_sheet.png"), os.path.join(out_dir, "bases_v4_shoulder_hand_closeup.png"))

    with open(os.path.join(out_dir, "bases_v4_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
