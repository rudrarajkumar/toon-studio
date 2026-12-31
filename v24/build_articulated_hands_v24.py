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

def get_base_color(obj):
    mat = obj.active_material
    if not mat or not mat.use_nodes:
        return None
    for n in mat.node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            c = n.inputs['Base Color'].default_value
            return (c[0], c[1], c[2])
    return None

def is_outline_mesh(obj):
    mat = obj.active_material
    mname = (mat.name if mat else "").lower()
    oname = obj.name.lower()
    return ("outline" in mname) or ("outline" in oname)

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
            tmp = bpy.data.images.new("TmpSave", width=w, height=h, alpha=True)
            tmp.pixels[:] = list(img.pixels[:])
            tmp.filepath_raw = out_path
            tmp.file_format = 'PNG'
            tmp.save()
            bpy.data.images.remove(tmp)
            return True
        except Exception:
            return False

def image_to_rgba_np(png_path):
    img = bpy.data.images.load(png_path, check_existing=False)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    return arr

def rgba_np_to_png(arr, out_path):
    h, w, _ = arr.shape
    img = bpy.data.images.new("CompOut", width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.clip(arr, 0.0, 1.0).ravel())
    img.filepath_raw = out_path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def composite_female_winged_lashes(male_png, out_female_png):
    arr = image_to_rgba_np(male_png)
    h, w, _ = arr.shape
    y_lo, y_hi = int(h * 0.34), int(h * 0.64)
    band = arr[y_lo:y_hi, :, :]
    lum = 0.299 * band[:, :, 0] + 0.587 * band[:, :, 1] + 0.114 * band[:, :, 2]
    dark_mask = (band[:, :, 3] > 0.5) & (lum < 0.28)
    mid_x = w // 2

    def find_eye_box(mask, x_offset):
        ys, xs = np.where(mask)
        if len(xs) < 25:
            return None
        y_med = np.median(ys)
        keep = np.abs(ys - y_med) < (h * 0.11)
        ys, xs = ys[keep], xs[keep]
        if len(xs) < 15:
            return None
        return (int(xs.min()) + x_offset, int(xs.max()) + x_offset,
                int(ys.min()) + y_lo, int(ys.max()) + y_lo)

    l_box = find_eye_box(dark_mask[:, :mid_x], 0)
    r_box = find_eye_box(dark_mask[:, mid_x:], mid_x)
    if l_box is None or r_box is None:
        ew, eh = int(w * 0.095), int(h * 0.105)
        cy = int(h * (1.0 - 0.508))
        lx, rx = int(w * (0.5 - 0.232)), int(w * (0.5 + 0.232))
        l_box = (lx - ew // 2, lx + ew // 2, cy - eh // 2, cy + eh // 2)
        r_box = (rx - ew // 2, rx + ew // 2, cy - eh // 2, cy + eh // 2)

    ink = np.array([0.07, 0.04, 0.12, 1.0], dtype=np.float32)

    def draw_tapered_curve(p0, p1, p2, r_start, r_end, steps=70):
        for i in range(steps + 1):
            t = i / float(steps)
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            rad = r_start * (1.0 - t) + r_end * t
            ix0, ix1 = max(0, int(x - rad - 2)), min(w - 1, int(x + rad + 2))
            iy0, iy1 = max(0, int(y - rad - 2)), min(h - 1, int(y + rad + 2))
            yy, xx = np.mgrid[iy0:iy1 + 1, ix0:ix1 + 1]
            dist = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
            cov = np.clip((rad + 1.0 - dist), 0.0, 1.0)
            if cov.size == 0:
                continue
            region = arr[iy0:iy1 + 1, ix0:ix1 + 1]
            a_src = cov[:, :, None]
            a_dst = region[:, :, 3:4]
            out_a = a_src + a_dst * (1.0 - a_src)
            safe_a = np.maximum(out_a, 1e-6)
            region[:, :, :3] = (ink[:3] * a_src + region[:, :, :3] * a_dst * (1.0 - a_src)) / safe_a
            region[:, :, 3:4] = out_a

    for box, side in ((l_box, -1), (r_box, +1)):
        x0, x1, y0, y1 = box
        ew, eh = max(x1 - x0, 20), max(y1 - y0, 20)
        outer_x = x0 if side == -1 else x1
        inner_x = x1 if side == -1 else x0
        cx, top_y, mid_y = 0.5 * (x0 + x1), y1, 0.5 * (y0 + y1)
        draw_tapered_curve((inner_x - side * ew * 0.08, top_y - eh * 0.10),
                           (cx, top_y + eh * 0.08),
                           (outer_x + side * ew * 0.08, top_y - eh * 0.08),
                           ew * 0.045, ew * 0.085)
        draw_tapered_curve((outer_x - side * ew * 0.06, top_y - eh * 0.08),
                           (outer_x + side * ew * 0.28, top_y + eh * 0.04),
                           (outer_x + side * ew * 0.52, top_y + eh * 0.24),
                           ew * 0.090, ew * 0.012)
        draw_tapered_curve((outer_x - side * ew * 0.02, top_y - eh * 0.22),
                           (outer_x + side * ew * 0.24, top_y - eh * 0.14),
                           (outer_x + side * ew * 0.44, top_y + eh * 0.00),
                           ew * 0.075, ew * 0.010)
        draw_tapered_curve((outer_x - side * ew * 0.02, mid_y + eh * 0.06),
                           (outer_x + side * ew * 0.18, mid_y + eh * 0.04),
                           (outer_x + side * ew * 0.34, mid_y + eh * 0.14),
                           ew * 0.058, ew * 0.008)

    rgba_np_to_png(arr, out_female_png)

def extract_faces(hero_glb, face12_glb, factory_glb, work_dir):
    os.makedirs(work_dir, exist_ok=True)
    male_png = os.path.join(work_dir, "male_normal_face.png")
    female_png = os.path.join(work_dir, "female_normal_face.png")
    got_male = False
    got_female = False

    if face12_glb and os.path.exists(face12_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=face12_glb)
        face_meshes = [o for o in bpy.data.objects if o.type == 'MESH' and get_mesh_image(o) is not None]
        for o in face_meshes:
            img = get_mesh_image(o)
            comb = f"{o.name} {o.active_material.name if o.active_material else ''} {img.name}".lower()
            if "neutral" in comb or "normal" in comb:
                if any(k in comb for k in ("female", "fem", "lash")):
                    if not got_female:
                        got_female = save_bpy_image_png(img, female_png)
                elif not got_male:
                    got_male = save_bpy_image_png(img, male_png)
        if not got_male and face_meshes:
            face_meshes.sort(key=lambda o: (round(world_bbox([o])[0].x, 2), -round(world_bbox([o])[0].z, 2)))
            got_male = save_bpy_image_png(get_mesh_image(face_meshes[0]), male_png)

    if not got_male and os.path.exists(hero_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=hero_glb)
        for o in bpy.data.objects:
            if o.type == 'MESH' and get_mesh_image(o) is not None:
                got_male = save_bpy_image_png(get_mesh_image(o), male_png)
                break

    if not got_female and factory_glb and os.path.exists(factory_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=factory_glb)
        male_arr = image_to_rgba_np(male_png) if got_male else None
        cands = []
        for o in bpy.data.objects:
            if o.type == 'MESH' and get_mesh_image(o) is not None:
                tp = os.path.join(work_dir, f"fc_{len(cands)}.png")
                if save_bpy_image_png(get_mesh_image(o), tp):
                    diff = 0.0
                    if male_arr is not None:
                        ca = image_to_rgba_np(tp)
                        if ca.shape == male_arr.shape:
                            diff = float(np.mean(np.abs(ca - male_arr)))
                    cands.append((diff, tp))
        neutral_fem = [c for c in cands if 0.0012 < c[0] < 0.08]
        if neutral_fem:
            neutral_fem.sort(key=lambda c: c[0])
            rgba_np_to_png(image_to_rgba_np(neutral_fem[0][1]), female_png)
            got_female = True

    if not got_female and got_male:
        composite_female_winged_lashes(male_png, female_png)
        got_female = True
    return male_png, female_png

def set_smooth_shading(mesh_data):
    mesh_data.polygons.foreach_set("use_smooth", [True] * len(mesh_data.polygons))
    mesh_data.update()

def create_outline_duplicate(base_obj, outline_mat, thickness):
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

def make_lathe_mesh(name, profile_pts, segs_u=28, mat=None):
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rings = []
    bot_v = bm.verts.new((0.0, 0.0, profile_pts[0][2]))
    for rx, ry, z in profile_pts[1:-1]:
        rings.append([bm.verts.new((rx * math.cos(2 * math.pi * i / segs_u),
                                    ry * math.sin(2 * math.pi * i / segs_u), z))
                      for i in range(segs_u)])
    top_v = bm.verts.new((0.0, 0.0, profile_pts[-1][2]))
    r0 = rings[0]
    for i in range(segs_u):
        bm.faces.new((bot_v, r0[(i + 1) % segs_u], r0[i]))
    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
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

def make_hose_capsule(name, p_start, p_end, r_start, r_end, rings_len=24, segs_u=20, mat=None):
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
    cap_segs = 5
    bot_v = bm.verts.new(to_w(0, 0, -r_start))
    for c in range(1, cap_segs):
        phi = -0.5 * math.pi + (0.5 * math.pi) * (c / cap_segs)
        rr, zz = r_start * math.cos(phi), r_start * math.sin(phi)
        rings.append([bm.verts.new(to_w(rr * math.cos(2 * math.pi * i / segs_u),
                                        rr * math.sin(2 * math.pi * i / segs_u), zz))
                      for i in range(segs_u)])
    for k in range(rings_len + 1):
        t = k / float(rings_len)
        rr, zz = r_start * (1.0 - t) + r_end * t, length * t
        rings.append([bm.verts.new(to_w(rr * math.cos(2 * math.pi * i / segs_u),
                                        rr * math.sin(2 * math.pi * i / segs_u), zz))
                      for i in range(segs_u)])
    for c in range(1, cap_segs):
        phi = (0.5 * math.pi) * (c / cap_segs)
        rr, zz = r_end * math.cos(phi), length + r_end * math.sin(phi)
        rings.append([bm.verts.new(to_w(rr * math.cos(2 * math.pi * i / segs_u),
                                        rr * math.sin(2 * math.pi * i / segs_u), zz))
                      for i in range(segs_u)])
    top_v = bm.verts.new(to_w(0, 0, length + r_end))

    r0 = rings[0]
    for i in range(segs_u):
        bm.faces.new((bot_v, r0[(i + 1) % segs_u], r0[i]))
    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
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

def make_toon_foot(name, ankle_pos, leg_r, mat):
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=22, v_segments=16, radius=1.0)
    fw, fl, fh = leg_r * 1.18, leg_r * 2.10, ankle_pos.z * 0.88
    cx, cy = ankle_pos.x, ankle_pos.y - fl * 0.30
    for v in bm.verts:
        x = v.co.x * fw + cx
        y = v.co.y * fl + cy
        z_norm = v.co.z
        z = max(0.0, (1.0 + z_norm) * (fh * 0.32) * 0.65) if z_norm < 0 else (fh * 0.25 + z_norm * (fh * 0.95))
        v.co = Vector((x, y, max(0.0, z)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

# ==============================================================================
# REAL-LIFE PROPORTIONAL 5-FINGER ARTICULATED HAND SYSTEM (EXACT SAME STYLE FOR ALL 3 MODELS)
# ==============================================================================
# Local Hand Coordinate System (identical spec for both Left & Right hands!):
#   Origin (0, 0, 0) = Wrist joint center
#   +U (local X) = Toward Thumb side (anterior / forward -Y in natural A-pose)
#   +V (local Y) = Out of the Palm (palmar normal — faces inward toward body in A-pose)
#   +W (local Z) = Distal along arm toward fingertips
#
# Real-Life Proportions for 1.74m body (~16.8cm total hand length = 9.7% of standing height):
#   Palm length (wrist -> middle knuckle MCP): 0.080m (48% of hand length)
#   Middle finger length (MCP -> tip):         0.088m (52% of hand length) -> Total = 0.168m
#   Palm width across 4 knuckles:              0.084m (natural 1:2 palm-width to hand-length ratio)
#   Index / Middle / Ring / Pinky ratios:      0.92 / 1.00 / 0.94 / 0.74
#   Phalanx ratios (Prox : Inter : Distal):    0.47 : 0.30 : 0.23
#   Thumb: 3 bones (Metacarpal CMC, Proximal MCP, Distal IP) with true anatomical opposition!

HAND_SPEC = {
    "palm_len": 0.080,
    "palm_w_wrist": 0.056,
    "palm_w_knuckle": 0.084,
    "palm_t_wrist": 0.036,
    "palm_t_knuckle": 0.025,
    "fingers": [
        # (name, u_mcp, w_mcp, splay_deg, lengths=(L1,L2,L3), radii=(r_base,r_pip,r_dip,r_tip))
        ("Index",  +0.0315, 0.0775, +5.5, (0.038, 0.024, 0.019), (0.0079, 0.0074, 0.0067, 0.0056)),
        ("Middle", +0.0105, 0.0805, +1.0, (0.041, 0.026, 0.021), (0.0081, 0.0076, 0.0069, 0.0058)),
        ("Ring",   -0.0105, 0.0770, -3.5, (0.039, 0.025, 0.019), (0.0077, 0.0072, 0.0065, 0.0055)),
        ("Pinky",  -0.0315, 0.0700, -8.0, (0.031, 0.019, 0.015), (0.0068, 0.0063, 0.0057, 0.0049)),
    ],
    "thumb": {
        "cmc": Vector((+0.024, +0.011, 0.016)),
        # Natural relaxed thumb pointing distally, outward (+U), and palmar (+V)
        "dir1": Vector((+0.56, +0.26, +0.79)).normalized(), "len1": 0.034,
        "dir2": Vector((+0.44, +0.22, +0.87)).normalized(), "len2": 0.029,
        "dir3": Vector((+0.34, +0.16, +0.93)).normalized(), "len3": 0.024,
        "radii": (0.0115, 0.0094, 0.0082, 0.0069),
    },
}

def compute_hand_frame(wrist_pos, shoulder_pos, side):
    """
    Returns world basis (origin, e_u_thumb, e_v_palm, e_w_distal) for Left or Right hand.
    In natural A-pose:
      e_w_distal = along arm from shoulder to wrist
      e_u_thumb  = forward (-Y, where human thumbs point!)
      e_v_palm   = inward toward thighs (-X for L, +X for R), tilted ~14 deg forward for natural appeal
    """
    e_w = (wrist_pos - shoulder_pos).normalized()
    fwd = Vector((0.0, -1.0, 0.0))
    # Orthogonalize forward against e_w -> thumb side
    e_u = (fwd - e_w * fwd.dot(e_w)).normalized()
    inward = Vector((-1.0, 0.0, 0.0)) if side == "L" else Vector((1.0, 0.0, 0.0))
    # Slight natural 14 deg supination so palms softly angle toward viewer
    inward = (inward * math.cos(math.radians(14)) + fwd * math.sin(math.radians(14))).normalized()
    e_v = (inward - e_w * inward.dot(e_w) - e_u * inward.dot(e_u)).normalized()
    # Re-orthogonalize e_u cleanly
    e_u = (e_u - e_v * e_u.dot(e_v) - e_w * e_u.dot(e_w)).normalized()
    return wrist_pos.copy(), e_u, e_v, e_w

def hand_local_to_world(p_local, frame):
    origin, e_u, e_v, e_w = frame
    return origin + e_u * p_local.x + e_v * p_local.y + e_w * p_local.z

def hand_world_to_local(p_world, frame):
    origin, e_u, e_v, e_w = frame
    d = p_world - origin
    return Vector((d.dot(e_u), d.dot(e_v), d.dot(e_w)))

def compute_hand_joint_layout():
    """Computes exact canonical local coordinates for every metacarpal, thumb, and finger joint."""
    layout = {
        "wrist": Vector((0.0, 0.0, 0.0)),
        "palm_center": Vector((0.0, 0.0, HAND_SPEC["palm_len"] * 0.55)),
        "grip_socket": Vector((0.0, 0.036, HAND_SPEC["palm_len"] * 0.72)),
        "fingers": {},
        "thumb": [],
    }
    for fname, u_mcp, w_mcp, splay_deg, (l1, l2, l3), radii in HAND_SPEC["fingers"]:
        # Metacarpal starts near wrist carpus & fans out to MCP knuckle
        p_carp = Vector((u_mcp * 0.42, 0.0, 0.014))
        p_mcp = Vector((u_mcp, 0.0, w_mcp))
        ang = math.radians(splay_deg)
        # Subtle natural 3-degree relaxed curve toward palm (+V)
        fdir = Vector((math.sin(ang), 0.04, math.cos(ang))).normalized()
        p_pip = p_mcp + fdir * l1
        fdir2 = (fdir + Vector((0.0, 0.05, 0.0))).normalized()
        p_dip = p_pip + fdir2 * l2
        fdir3 = (fdir2 + Vector((0.0, 0.04, 0.0))).normalized()
        p_tip = p_dip + fdir3 * l3
        layout["fingers"][fname] = {
            "pts": [p_carp, p_mcp, p_pip, p_dip, p_tip],
            "radii": radii,
        }

    th = HAND_SPEC["thumb"]
    t0 = th["cmc"].copy()
    t1 = t0 + th["dir1"] * th["len1"]
    t2 = t1 + th["dir2"] * th["len2"]
    t3 = t2 + th["dir3"] * th["len3"]
    layout["thumb"] = {
        "pts": [t0, t1, t2, t3],
        "radii": th["radii"],
    }
    return layout

def add_sculpted_tube_to_bm(bm, pts, radii, frame, segs_u=16, sub_per_seg=8):
    """Adds a smooth rounded capsule chain through pts[] with smoothly interpolated radii + slight joint swells."""
    # Sample dense spine points
    spine_pts = []
    spine_r = []
    for s in range(len(pts) - 1):
        p0, p1 = pts[s], pts[s + 1]
        r0, r1 = radii[s], radii[s + 1]
        n_sub = sub_per_seg
        start_k = 0 if s == 0 else 1
        for k in range(start_k, n_sub + 1):
            t = k / float(n_sub)
            p = p0.lerp(p1, t)
            r = r0 * (1.0 - t) + r1 * t
            # Subtle organic knuckle contour at joints
            if s > 0 and t < 0.22:
                r *= (1.0 + 0.04 * (1.0 - t / 0.22))
            spine_pts.append(p)
            spine_r.append(r)

    rings = []
    # Start hemisphere cap
    d0 = (spine_pts[1] - spine_pts[0]).normalized()
    ref = Vector((0, 1, 0)) if abs(d0.y) < 0.9 else Vector((1, 0, 0))
    ax = ref.cross(d0).normalized()
    ay = d0.cross(ax).normalized()
    r_start = spine_r[0]
    bot_v = bm.verts.new(hand_local_to_world(spine_pts[0] - d0 * r_start, frame))
    for c in range(1, 4):
        phi = -0.5 * math.pi + 0.5 * math.pi * (c / 4.0)
        rr = r_start * math.cos(phi)
        zz = r_start * math.sin(phi)
        ring = []
        for i in range(segs_u):
            a = 2.0 * math.pi * i / segs_u
            lp = spine_pts[0] + ax * (rr * math.cos(a)) + ay * (rr * math.sin(a)) + d0 * zz
            ring.append(bm.verts.new(hand_local_to_world(lp, frame)))
        rings.append(ring)

    # Parallel transport frames along finger
    cur_x, cur_y, cur_t = ax, ay, d0
    for idx, (pt, rad) in enumerate(zip(spine_pts, spine_r)):
        if idx == 0:
            tang = (spine_pts[1] - spine_pts[0]).normalized()
        elif idx == len(spine_pts) - 1:
            tang = (spine_pts[-1] - spine_pts[-2]).normalized()
        else:
            tang = (spine_pts[idx + 1] - spine_pts[idx - 1]).normalized()
        cur_x = (cur_x - tang * cur_x.dot(tang)).normalized()
        cur_y = tang.cross(cur_x).normalized()
        ring = []
        for i in range(segs_u):
            a = 2.0 * math.pi * i / segs_u
            # Slightly flattened dorsal-palmar oval (more realistic cartoon finger cross-section!)
            lp = pt + cur_x * (rad * 1.02 * math.cos(a)) + cur_y * (rad * 0.94 * math.sin(a))
            ring.append(bm.verts.new(hand_local_to_world(lp, frame)))
        rings.append(ring)
        cur_t = tang

    # End fingertip rounded cap
    r_end = spine_r[-1]
    p_end = spine_pts[-1]
    for c in range(1, 4):
        phi = 0.5 * math.pi * (c / 4.0)
        rr = r_end * math.cos(phi)
        zz = r_end * math.sin(phi)
        ring = []
        for i in range(segs_u):
            a = 2.0 * math.pi * i / segs_u
            lp = p_end + cur_x * (rr * 1.02 * math.cos(a)) + cur_y * (rr * 0.94 * math.sin(a)) + cur_t * zz
            ring.append(bm.verts.new(hand_local_to_world(lp, frame)))
        rings.append(ring)
    top_v = bm.verts.new(hand_local_to_world(p_end + cur_t * r_end, frame))

    r0_ring = rings[0]
    for i in range(segs_u):
        bm.faces.new((bot_v, r0_ring[(i + 1) % segs_u], r0_ring[i]))
    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
    rl_ring = rings[-1]
    for i in range(segs_u):
        bm.faces.new((top_v, rl_ring[i], rl_ring[(i + 1) % segs_u]))

def build_articulated_hand_mesh(name, frame, layout, skin_mat, outline_mat, outline_t=0.0023):
    """
    Builds a single watertight, organically blended 5-finger cartoon hand + matched crisp #2B164A outline.
    Uses smooth super-ellipse palm + sculpted thenar thumb pad + 5 anatomical fingers fused via
    fine Voxel Remesh (1.8mm) + Smooth + Decimate -> ZERO knuckle seam lines, ZERO finger fusion!
    """
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()

    # 1) Sculpted Palm (super-ellipse loft from wrist tuck w=-0.016 to knuckle arch w=+0.082)
    segs_u = 32
    rings = []
    w_samples = np.linspace(-0.016, 0.083, 18)
    bot_v = bm.verts.new(hand_local_to_world(Vector((0.0, 0.0, -0.022)), frame))

    for w in w_samples:
        t = max(0.0, min(1.0, (w + 0.010) / 0.090))
        # Taper smoothly from rounded wrist to wide sculpted knuckle ridge
        half_u = 0.5 * (HAND_SPEC["palm_w_wrist"] * (1.0 - t) + (HAND_SPEC["palm_w_knuckle"] * 0.98) * t)
        half_v = 0.5 * (HAND_SPEC["palm_t_wrist"] * (1.0 - t) + HAND_SPEC["palm_t_knuckle"] * t)
        # Round off distal knuckle edge cleanly
        if w > 0.072:
            cap_k = math.cos(((w - 0.072) / 0.012) * 0.48 * math.pi)
            half_u *= max(0.35, cap_k)
            half_v *= max(0.35, cap_k)
        # Super-ellipse exponent: circular at wrist (p=2.0), softly squared cartoon palm at knuckles (p=2.6)
        exp_p = 2.0 + 0.65 * t
        ring = []
        for i in range(segs_u):
            a = 2.0 * math.pi * i / segs_u
            ca, sa = math.cos(a), math.sin(a)
            su = math.copysign(abs(ca) ** (2.0 / exp_p), ca) * half_u
            sv = math.copysign(abs(sa) ** (2.0 / exp_p), sa) * half_v
            # Subtle arched knuckle profile along W (pinky side slightly lower than middle!)
            w_mod = w - 0.006 * max(0.0, (-su / max(half_u, 1e-4))) * t
            # Slight hollow in center of palm (+V face) for expressive cartoon cupped look
            if sv > 0 and 0.25 < t < 0.85:
                sv -= 0.0022 * math.exp(-((su / 0.022) ** 2)) * math.sin((t - 0.25) / 0.60 * math.pi)
            ring.append(bm.verts.new(hand_local_to_world(Vector((su, sv, w_mod)), frame)))
        rings.append(ring)
    top_v = bm.verts.new(hand_local_to_world(Vector((0.0, 0.0, 0.085)), frame))

    r0 = rings[0]
    for i in range(segs_u):
        bm.faces.new((bot_v, r0[(i + 1) % segs_u], r0[i]))
    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
    rl = rings[-1]
    for i in range(segs_u):
        bm.faces.new((top_v, rl[i], rl[(i + 1) % segs_u]))

    # 2) Sculpted Thenar Thumb-Base Muscle Pad (connects palm & thumb smoothly!)
    th_pts = layout["thumb"]["pts"]
    pad_start = Vector((+0.012, +0.007, 0.008))
    pad_end = th_pts[0].lerp(th_pts[1], 0.72)
    add_sculpted_tube_to_bm(bm, [pad_start, pad_end], [0.0145, 0.0122], frame, segs_u=14, sub_per_seg=5)

    # 3) Thumb (3 phalanges with rounded thumb tip)
    add_sculpted_tube_to_bm(bm, th_pts, layout["thumb"]["radii"], frame, segs_u=16, sub_per_seg=7)

    # 4) All 4 Fingers (tucked 8mm inside knuckle ridge so voxel remesh creates clean organic webbing)
    for fname, fdata in layout["fingers"].items():
        pts = fdata["pts"]
        # Start tube slightly inside knuckle so palm-to-finger blend is seamless
        p_in = pts[1] - (pts[2] - pts[1]).normalized() * 0.009
        f_pts = [p_in, pts[1], pts[2], pts[3], pts[4]]
        r = fdata["radii"]
        f_rad = [r[0] * 1.06, r[0], r[1], r[2], r[3]]
        add_sculpted_tube_to_bm(bm, f_pts, f_rad, frame, segs_u=16, sub_per_seg=7)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(skin_mat)

    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)

    # Watertight organic fusion + smooth cartoon surface + lightweight decimation
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    rem = obj.modifiers.new("HandVoxel", 'REMESH')
    rem.mode = 'VOXEL'
    rem.voxel_size = 0.0018
    rem.use_smooth_shade = True
    bpy.ops.object.modifier_apply(modifier=rem.name)

    sm = obj.modifiers.new("HandSmooth", 'SMOOTH')
    sm.factor = 0.5
    sm.iterations = 4
    bpy.ops.object.modifier_apply(modifier=sm.name)

    dec = obj.modifiers.new("HandDecimate", 'DECIMATE')
    dec.decimate_type = 'COLLAPSE'
    dec.ratio = 0.30
    bpy.ops.object.modifier_apply(modifier=dec.name)

    set_smooth_shading(obj.data)
    outline_obj = create_outline_duplicate(obj, outline_mat, outline_t)
    slog(f"  [HAND MESH] {name}: verts={len(obj.data.vertices)}, outline_t={outline_t*1000:.1f}mm")
    return obj, outline_obj

# ==============================================================================
# HERO EXTRACTION & BODY BUILDERS
# ==============================================================================
def load_and_normalize_hero(hero_glb):
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=hero_glb)
    all_m = [o for o in bpy.data.objects if o.type == 'MESH' and len(o.data.vertices) > 0]

    for obj in all_m:
        mw = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = mw
    for obj in list(bpy.data.objects):
        if obj.type == 'EMPTY':
            bpy.data.objects.remove(obj, do_unlink=True)

    bpy.ops.object.select_all(action='DESELECT')
    for obj in all_m:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = all_m[0]
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    mins, maxs = world_bbox(all_m)
    cx, cy = 0.5 * (mins.x + maxs.x), 0.5 * (mins.y + maxs.y)
    for o in all_m:
        o.location.x -= cx
        o.location.y -= cy
        o.location.z -= mins.z
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

    head_sphere = None
    for o in all_m:
        if len(o.data.vertices) == 693 and not is_outline_mesh(o):
            head_sphere = o
            break
    if head_sphere is None:
        z_cut = (maxs.z - mins.z) * 0.55
        cands = []
        for o in all_m:
            if is_outline_mesh(o) or get_mesh_image(o) is not None:
                continue
            omn, omx = world_bbox([o])
            c = get_base_color(o)
            if c and c[0] > 0.85 and c[1] > 0.85 and c[2] > 0.85 and 0.5 * (omn.z + omx.z) > z_cut:
                cands.append(((omx.x - omn.x) * (omx.z - omn.z), o))
        cands.sort(key=lambda t: t[0], reverse=True)
        head_sphere = cands[0][1]

    # Normalize exact Hero standing height to locked 1.74m
    hmin, hmax = world_bbox([head_sphere])
    s_uni = 1.74 / max(hmax.z, 1e-4)
    for o in all_m:
        o.scale *= s_uni
    bpy.ops.object.select_all(action='DESELECT')
    for o in all_m:
        o.select_set(True)
    bpy.context.view_layer.objects.active = all_m[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    hmin, hmax = world_bbox([head_sphere])
    h_center = 0.5 * (hmin + hmax)
    head_r = 0.25 * ((hmax.x - hmin.x) + (hmax.z - hmin.z))

    head_outline = None
    best_dist = 1e9
    for o in all_m:
        if o == head_sphere:
            continue
        if is_outline_mesh(o) or (len(o.data.vertices) == len(head_sphere.data.vertices)):
            omn, omx = world_bbox([o])
            oc = 0.5 * (omn + omx)
            d = (oc - h_center).length
            if d < 0.05 and (omx.x - omn.x) >= (hmax.x - hmin.x) * 0.98 and d < best_dist:
                best_dist = d
                head_outline = o

    face_overlay = None
    for o in all_m:
        if get_mesh_image(o) is not None or "face" in o.name.lower():
            face_overlay = o
            break

    z_neck = hmin.z
    arm_l_cands, arm_r_cands, leg_l_cands, leg_r_cands, torso_cands = [], [], [], [], []
    for o in all_m:
        if o in (head_sphere, head_outline, face_overlay) or is_outline_mesh(o):
            continue
        omn, omx = world_bbox([o])
        ocx = 0.5 * (omn.x + omx.x)
        oh, ow = omx.z - omn.z, omx.x - omn.x
        if abs(ocx) > 0.14 and oh > 0.25 and omx.z < z_neck + 0.05 and omn.z > 0.40:
            (arm_l_cands if ocx > 0 else arm_r_cands).append(o)
        elif 0.03 < abs(ocx) < 0.16 and oh > 0.30 and omn.z < 0.30 and omx.z < 0.90:
            (leg_l_cands if ocx > 0 else leg_r_cands).append(o)
        elif abs(ocx) < 0.06 and oh > 0.28 and ow > 0.20 and omx.z < z_neck + 0.06 and omn.z > 0.50:
            torso_cands.append(o)

    def limb_ends(cands, def_top, def_bot, def_rad):
        if not cands:
            return Vector(def_top), Vector(def_bot), def_rad
        obj = sorted(cands, key=lambda x: len(x.data.vertices))[0]
        verts = [obj.matrix_world @ v.co for v in obj.data.vertices]
        zhi, zlo = max(v.z for v in verts), min(v.z for v in verts)
        top_v = [v for v in verts if v.z >= zhi - 0.045]
        bot_v = [v for v in verts if v.z <= zlo + 0.045]
        mid_v = [v for v in verts if abs(v.z - 0.5 * (zhi + zlo)) < 0.05]
        p_top = sum(top_v, Vector((0, 0, 0))) / max(len(top_v), 1)
        p_bot = sum(bot_v, Vector((0, 0, 0))) / max(len(bot_v), 1)
        if mid_v:
            mc = sum(mid_v, Vector((0, 0, 0))) / len(mid_v)
            rad = sum(math.hypot(v.x - mc.x, v.y - mc.y) for v in mid_v) / len(mid_v)
        else:
            rad = def_rad
        return p_top, p_bot, rad

    sh_l, wr_l, arm_r_l = limb_ends(arm_l_cands, (0.20, 0.0, 1.11), (0.28, -0.04, 0.69), 0.052)
    sh_r, wr_r, arm_r_r = limb_ends(arm_r_cands, (-0.20, 0.0, 1.11), (-0.28, -0.04, 0.69), 0.052)
    hp_l, an_l, leg_r_l = limb_ends(leg_l_cands, (0.09, 0.0, 0.69), (0.09, -0.01, 0.13), 0.062)
    hp_r, an_r, leg_r_r = limb_ends(leg_r_cands, (-0.09, 0.0, 0.69), (-0.09, -0.01, 0.13), 0.062)

    sh_x, sh_y, sh_z = 0.5 * (abs(sh_l.x) + abs(sh_r.x)), 0.5 * (sh_l.y + sh_r.y), 0.5 * (sh_l.z + sh_r.z)
    wr_x, wr_y, wr_z = 0.5 * (abs(wr_l.x) + abs(wr_r.x)), 0.5 * (wr_l.y + wr_r.y), 0.5 * (wr_l.z + wr_r.z)
    hp_x, hp_y, hp_z = 0.5 * (abs(hp_l.x) + abs(hp_r.x)), 0.5 * (hp_l.y + hp_r.y), 0.5 * (hp_l.z + hp_r.z)
    an_x, an_y, an_z = 0.5 * (abs(an_l.x) + abs(an_r.x)), 0.5 * (an_l.y + an_r.y), max(0.11, 0.5 * (an_l.z + an_r.z))

    if torso_cands:
        tmin, tmax = world_bbox([sorted(torso_cands, key=lambda x: len(x.data.vertices))[0]])
        torso_rx, torso_ry = 0.5 * (tmax.x - tmin.x) * 0.90, 0.5 * (tmax.y - tmin.y) * 0.90
        z_pelvis = min(hp_z, tmin.z + 0.04)
        z_chest = min(z_neck - 0.03, max(sh_z + 0.02, tmax.z - 0.02))
    else:
        torso_rx, torso_ry = 0.165, 0.125
        z_pelvis, z_chest = hp_z, z_neck - 0.04

    arm_r = max(0.038, min(0.056, 0.5 * (arm_r_l + arm_r_r) * 0.88))
    leg_r = max(0.046, min(0.068, 0.5 * (leg_r_l + leg_r_r) * 0.90))

    metrics = {
        "h_center": h_center, "head_r": head_r,
        "z_neck": z_neck, "z_head_top": hmax.z,
        "z_pelvis": z_pelvis, "z_chest": z_chest,
        "torso_rx": torso_rx, "torso_ry": torso_ry,
        "sh_l": Vector((sh_x, sh_y, sh_z)), "sh_r": Vector((-sh_x, sh_y, sh_z)),
        "wr_l": Vector((wr_x, wr_y, wr_z)), "wr_r": Vector((-wr_x, wr_y, wr_z)),
        "hp_l": Vector((hp_x, hp_y, hp_z)), "hp_r": Vector((-hp_x, hp_y, hp_z)),
        "an_l": Vector((an_x, an_y, an_z)), "an_r": Vector((-an_x, an_y, an_z)),
        "arm_r": arm_r, "leg_r": leg_r,
        "outline_body": head_r * 0.030,
    }

    skin_mat = head_sphere.active_material
    if skin_mat is None:
        skin_mat = bpy.data.materials.new("Stryga_PureWhite_Skin_v3")
        skin_mat.use_nodes = True
        skin_mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.98, 0.98, 0.99, 1.0)
    skin_mat.name = "Stryga_PureWhite_Skin_v3"

    outline_mat = head_outline.active_material if head_outline else None
    if outline_mat is None:
        outline_mat = bpy.data.materials.new("Stryga_Ink_Outline_2B164A")
        outline_mat.use_nodes = True
        bsdf = outline_mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (0.024, 0.008, 0.068, 1.0)
        bsdf.inputs["Roughness"].default_value = 1.0
    outline_mat.name = "Stryga_Ink_Outline_2B164A"
    outline_mat.use_backface_culling = True
    if hasattr(outline_mat, "use_backface_culling_shadow"):
        outline_mat.use_backface_culling_shadow = True

    return all_m, head_sphere, head_outline, face_overlay, skin_mat, outline_mat, metrics

def apply_face_texture(face_overlay, face_png_path, label):
    if face_overlay is None:
        return
    img = bpy.data.images.load(face_png_path, check_existing=False)
    img.name = f"Face_{label}_Normal"
    img.pack()
    mat = face_overlay.active_material.copy() if face_overlay.active_material else bpy.data.materials.new(f"Mat_Face_{label}")
    mat.name = f"Mat_Face_{label}"
    face_overlay.data.materials.clear()
    face_overlay.data.materials.append(mat)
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

def build_clean_mannequin_body_no_hands(metrics, skin_mat, outline_mat):
    z_pelvis, z_chest, z_neck = metrics["z_pelvis"], metrics["z_chest"], metrics["z_neck"]
    rx, ry = metrics["torso_rx"], metrics["torso_ry"]
    arm_r, leg_r, out_t = metrics["arm_r"], metrics["leg_r"], metrics["outline_body"]
    body_meshes = []

    z0, z1 = z_pelvis - 0.055, z_chest + 0.015
    prof = [(0.0, 0.0, z0)]
    for i in range(1, 22):
        t = i / 22.0
        z = z0 + (z1 - z0) * t
        if t < 0.14:
            k = math.sin((t / 0.14) * 0.5 * math.pi)
            sx, sy = rx * 0.95 * k, ry * 0.95 * k
        elif t > 0.86:
            k = math.sin(((1.0 - t) / 0.14) * 0.5 * math.pi)
            sx, sy = rx * 0.96 * k, ry * 0.92 * k
        else:
            u = (t - 0.14) / 0.72
            taper = 0.95 + 0.06 * math.sin(u * math.pi) + 0.03 * (u - 0.5)
            sx, sy = rx * taper, ry * taper
        prof.append((sx, sy, z))
    prof.append((0.0, 0.0, z1))
    torso = make_lathe_mesh("Base_Torso", prof, segs_u=28, mat=skin_mat)
    body_meshes.extend([torso, create_outline_duplicate(torso, outline_mat, out_t)])

    neck_r = rx * 0.34
    neck = make_hose_capsule("Base_Neck", Vector((0, 0, z_chest - 0.03)), Vector((0, 0, z_neck + 0.045)),
                             neck_r * 1.05, neck_r * 0.95, rings_len=6, segs_u=20, mat=skin_mat)
    body_meshes.extend([neck, create_outline_duplicate(neck, outline_mat, out_t * 0.85)])

    # Arms taper cleanly down to wrist diameter matching the new articulated hand wrist (~0.026m radius)!
    for side, sh_k, wr_k, sign in (("L", "sh_l", "wr_l", 1.0), ("R", "sh_r", "wr_r", -1.0)):
        sh, wr = metrics[sh_k].copy(), metrics[wr_k].copy()
        sh_in = Vector((sh.x - sign * 0.032, sh.y, sh.z))
        arm = make_hose_capsule(f"Base_Arm_{side}", sh_in, wr, arm_r * 1.00, 0.027,
                                rings_len=24, segs_u=20, mat=skin_mat)
        body_meshes.extend([arm, create_outline_duplicate(arm, outline_mat, out_t * 0.92)])

    for side, hp_k, an_k in (("L", "hp_l", "an_l"), ("R", "hp_r", "an_r")):
        hp, an = metrics[hp_k].copy(), metrics[an_k].copy()
        leg = make_hose_capsule(f"Base_Leg_{side}", Vector((hp.x, hp.y, hp.z + 0.035)),
                                Vector((an.x, an.y, an.z - 0.015)),
                                leg_r * 1.04, leg_r * 0.82, rings_len=24, segs_u=20, mat=skin_mat)
        foot = make_toon_foot(f"Base_Foot_{side}", an, leg_r, skin_mat)
        body_meshes.extend([leg, create_outline_duplicate(leg, outline_mat, out_t),
                            foot, create_outline_duplicate(foot, outline_mat, out_t * 0.95)])
    return body_meshes

# ==============================================================================
# FULL RUBBER-HOSE + REAL-LIFE 20-BONE-PER-HAND ARMATURE
# ==============================================================================
def build_full_armature_with_hands(name, metrics, hand_frames, hand_layout):
    arm_data = bpy.data.armatures.new(f"{name}_ArmatureData")
    arm_data.display_type = 'BBONE'
    arm_obj = bpy.data.objects.new(f"{name}_Rig", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm_data.edit_bones

    def add_bone(bname, head, tail, parent=None, connected=False, deform=True, bbone_segs=4, radius=0.022, roll_align=None):
        b = eb.new(bname)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if (b.tail - b.head).length < 0.003:
            b.tail = b.head + Vector((0, 0, 0.02))
        if roll_align is not None:
            b.align_roll(roll_align)
        else:
            b.roll = 0.0
        if parent:
            b.parent = parent
            b.use_connect = connected
        b.use_deform = deform
        b.bbone_segments = bbone_segs
        b.bbone_x = radius
        b.bbone_z = radius
        return b

    z_pelvis, z_chest, z_neck, z_head_top = metrics["z_pelvis"], metrics["z_chest"], metrics["z_neck"], metrics["z_head_top"]

    root = add_bone("Root", (0, 0, 0), (0, 0, 0.18), deform=False, bbone_segs=1, radius=0.04)
    pelvis = add_bone("Pelvis", (0, 0, z_pelvis - 0.03), (0, 0, z_pelvis + 0.07), parent=root, bbone_segs=2, radius=0.04)

    spine_pts = [Vector((0, 0, z_pelvis + 0.07 + (z_chest - (z_pelvis + 0.07)) * (i / 4.0))) for i in range(5)]
    prev = pelvis
    for i in range(4):
        bn = f"Spine_0{i+1}" if i < 3 else "Chest"
        prev = add_bone(bn, spine_pts[i], spine_pts[i+1], parent=prev, connected=(i > 0), bbone_segs=4, radius=0.034)
    chest = prev

    neck = add_bone("Neck", (0, 0, z_chest), (0, 0, z_neck), parent=chest, connected=True, bbone_segs=2, radius=0.024)
    add_bone("Head", (0, 0, z_neck), (0, 0, z_head_top), parent=neck, connected=True, bbone_segs=1, radius=0.05)

    for side, sh_k, hp_k, an_k in [("L", "sh_l", "hp_l", "an_l"), ("R", "sh_r", "hp_r", "an_r")]:
        frame = hand_frames[side]
        origin, e_u, e_v, e_w = frame
        sh, wr = metrics[sh_k], origin
        hp, an = metrics[hp_k], metrics[an_k]

        clav = add_bone(f"Clavicle.{side}", (0, 0, z_chest), sh, parent=chest, connected=False, deform=False, bbone_segs=1, radius=0.02)
        p_prev = clav
        for i in range(6):
            p0 = sh.lerp(wr, i / 6.0)
            p1 = sh.lerp(wr, (i + 1) / 6.0)
            p_prev = add_bone(f"Arm_0{i+1}.{side}", p0, p1, parent=p_prev, connected=(i > 0), bbone_segs=4, radius=0.020)

        # ---- FULL 20-BONE REAL-LIFE ARTICULATED HAND SKELETON ----
        # Roll aligned to e_v (palmar normal!) -> POSITIVE local X ALWAYS flexes/curls toward palm!
        hand_tail = hand_local_to_world(hand_layout["palm_center"], frame)
        hand_b = add_bone(f"Hand.{side}", wr, hand_tail, parent=p_prev, connected=True,
                          bbone_segs=1, radius=0.018, roll_align=e_v)
        add_bone(f"IK_Hand.{side}", wr, wr + Vector((0, 0, 0.10)), parent=root, deform=False, bbone_segs=1, radius=0.03)

        # 4 Cupping Metacarpals + 12 Phalanges (Index, Middle, Ring, Pinky)
        for fname, fdata in hand_layout["fingers"].items():
            pts_w = [hand_local_to_world(p, frame) for p in fdata["pts"]]
            palm_b = add_bone(f"Palm_{fname}.{side}", pts_w[0], pts_w[1], parent=hand_b, connected=False,
                              bbone_segs=1, radius=0.008, roll_align=e_v)
            f1 = add_bone(f"{fname}_01.{side}", pts_w[1], pts_w[2], parent=palm_b, connected=True,
                          bbone_segs=1, radius=0.007, roll_align=e_v)
            f2 = add_bone(f"{fname}_02.{side}", pts_w[2], pts_w[3], parent=f1, connected=True,
                          bbone_segs=1, radius=0.006, roll_align=e_v)
            add_bone(f"{fname}_03.{side}", pts_w[3], pts_w[4], parent=f2, connected=True,
                     bbone_segs=1, radius=0.005, roll_align=e_v)

        # 3-Bone Opposable Thumb (roll aligned diagonally toward palm + pinky so +X opposes across palm!)
        th_pts_w = [hand_local_to_world(p, frame) for p in hand_layout["thumb"]["pts"]]
        thumb_curl_dir = (e_v * 0.62 - e_u * 0.78).normalized()
        t1 = add_bone(f"Thumb_01.{side}", th_pts_w[0], th_pts_w[1], parent=hand_b, connected=False,
                      bbone_segs=1, radius=0.010, roll_align=thumb_curl_dir)
        t2 = add_bone(f"Thumb_02.{side}", th_pts_w[1], th_pts_w[2], parent=t1, connected=True,
                      bbone_segs=1, radius=0.008, roll_align=thumb_curl_dir)
        add_bone(f"Thumb_03.{side}", th_pts_w[2], th_pts_w[3], parent=t2, connected=True,
                 bbone_segs=1, radius=0.006, roll_align=thumb_curl_dir)

        # 6-bone Rubber-Hose Leg + Foot
        p_prev = pelvis
        for i in range(6):
            p0 = hp.lerp(an, i / 6.0)
            p1 = hp.lerp(an, (i + 1) / 6.0)
            p_prev = add_bone(f"Leg_0{i+1}.{side}", p0, p1, parent=p_prev, connected=(i > 0), bbone_segs=4, radius=0.022)
        add_bone(f"Foot.{side}", an, an + Vector((0, -0.14, -0.04)), parent=p_prev, connected=True, bbone_segs=1, radius=0.03)
        add_bone(f"IK_Foot.{side}", an, an + Vector((0, 0, 0.10)), parent=root, deform=False, bbone_segs=1, radius=0.035)

    bone_segs = {b.name: (b.head.copy(), b.tail.copy()) for b in eb if b.use_deform}

    bpy.ops.object.mode_set(mode='POSE')
    pb = arm_obj.pose.bones
    for p in pb:
        p.rotation_mode = 'XYZ'
    for side in ("L", "R"):
        for i in range(1, 7):
            pb[f"Arm_0{i}.{side}"].ik_stretch = 0.14
        c = pb[f"Arm_06.{side}"].constraints.new('IK')
        c.name = "RubberHose_Arm_IK"
        c.target = arm_obj
        c.subtarget = f"IK_Hand.{side}"
        c.chain_count = 6
        c.use_stretch = True
        c.influence = 0.0

        for i in range(1, 7):
            pb[f"Leg_0{i}.{side}"].ik_stretch = 0.06
        c2 = pb[f"Leg_06.{side}"].constraints.new('IK')
        c2.name = "RubberHose_Leg_IK"
        c2.target = arm_obj
        c2.subtarget = f"IK_Foot.{side}"
        c2.chain_count = 6
        c2.use_stretch = True
        c2.influence = 1.0

    bpy.ops.object.mode_set(mode='OBJECT')

    # Prop & accessory sockets
    sockets = [
        ("Socket_Hair", "Head", Vector((0, 0, z_head_top))),
        ("Socket_Hat", "Head", Vector((0, 0, z_head_top + 0.01))),
        ("Socket_Glasses", "Head", Vector((0, -metrics["head_r"] * 0.96, metrics["h_center"].z))),
        ("Socket_Palm_L", "Hand.L", hand_local_to_world(hand_layout["grip_socket"], hand_frames["L"])),
        ("Socket_Palm_R", "Hand.R", hand_local_to_world(hand_layout["grip_socket"], hand_frames["R"])),
    ]
    for sname, bname, pos in sockets:
        emp = bpy.data.objects.new(sname, None)
        emp.empty_display_type = 'PLAIN_AXES'
        emp.empty_display_size = 0.045
        bpy.context.collection.objects.link(emp)
        emp.parent = arm_obj
        emp.parent_type = 'BONE'
        emp.parent_bone = bname
        emp.matrix_world = Matrix.Translation(pos)

    return arm_obj, bone_segs

def dist_to_segment(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length

def skin_articulated_hand_mesh(hand_obj, arm_obj, bone_segs, frame, layout, side):
    """
    Isolated per-finger + smooth palm-cupping Gaussian capsule skinning.
    Guarantees ZERO cross-finger pulling (e.g. Peace sign & Pinch deform cleanly!).
    """
    hand_obj.vertex_groups.clear()
    hand_obj.parent = arm_obj
    mod = hand_obj.modifiers.new("Armature", 'ARMATURE')
    mod.object = arm_obj
    mod.use_deform_preserve_volume = True

    vgroups = {}
    def get_vg(bn):
        if bn not in vgroups:
            vgroups[bn] = hand_obj.vertex_groups.new(name=bn)
        return vgroups[bn]

    finger_names = ["Index", "Middle", "Ring", "Pinky"]
    finger_chains = {
        fn: [f"Palm_{fn}.{side}", f"{fn}_01.{side}", f"{fn}_02.{side}", f"{fn}_03.{side}"]
        for fn in finger_names
    }
    thumb_chain = [f"Hand.{side}", f"Thumb_01.{side}", f"Thumb_02.{side}", f"Thumb_03.{side}"]
    palm_bones = [f"Hand.{side}", f"Thumb_01.{side}"] + [f"Palm_{fn}.{side}" for fn in finger_names]

    # Precompute local finger polylines for fast exact finger classification
    th_pts = layout["thumb"]["pts"]
    f_pts_map = {fn: layout["fingers"][fn]["pts"] for fn in finger_names}

    def min_dist_chain_local(pl, pts):
        return min(dist_to_segment(pl, pts[k], pts[k + 1]) for k in range(len(pts) - 1))

    mw = hand_obj.matrix_world
    for v in hand_obj.data.vertices:
        pw = mw @ v.co
        pl = hand_world_to_local(pw, frame)

        # 1) Check Thumb isolation first (outside palm U boundary or closest to thumb chain past CMC)
        d_thumb = min_dist_chain_local(pl, th_pts)
        d_index = min_dist_chain_local(pl, f_pts_map["Index"][1:])
        is_thumb = (pl.x > 0.024 and pl.z > 0.012 and d_thumb < 0.022 and d_thumb < d_index * 0.95)
        if pl.x > 0.040 and pl.z > 0.020:
            is_thumb = True

        if is_thumb:
            cand_bones, sigma = thumb_chain, 0.015
        elif pl.z > 0.066:
            # Finger zone: assign STRICTLY to the single nearest finger chain -> ZERO cross-finger pulling!
            best_fn = min(finger_names, key=lambda fn: min_dist_chain_local(pl, f_pts_map[fn][1:]))
            cand_bones, sigma = finger_chains[best_fn], 0.0125
        elif pl.z < 0.004:
            # Wrist collar blends gently with Arm_06 so wrist bends smoothly without tearing
            cand_bones, sigma = [f"Arm_06.{side}", f"Hand.{side}"], 0.018
        else:
            # Sculpted palm cups cleanly using Hand + 4 Palm_* metacarpals + Thumb_01 pad
            cand_bones, sigma = palm_bones, 0.024

        ws = []
        for bn in cand_bones:
            a, b = bone_segs[bn]
            d = dist_to_segment(pw, a, b)
            ws.append((bn, math.exp(-(d * d) / (2.0 * sigma * sigma))))
        ws.sort(key=lambda x: x[1], reverse=True)
        top4 = ws[:4]
        tot = sum(w for _, w in top4)
        if tot < 1e-8:
            get_vg(cand_bones[0]).add([v.index], 1.0, 'REPLACE')
        else:
            for bn, w in top4:
                nw = w / tot
                if nw > 0.001:
                    get_vg(bn).add([v.index], nw, 'REPLACE')

def skin_character_meshes(meshes, arm_obj, bone_segs, metrics, hand_frames, hand_layout, is_hero=False):
    spine_names = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest"]
    neck_names = ["Chest", "Neck", "Head"]
    arm_l_names = ["Chest"] + [f"Arm_0{i}.L" for i in range(1, 7)]
    arm_r_names = ["Chest"] + [f"Arm_0{i}.R" for i in range(1, 7)]
    leg_l_names = ["Pelvis"] + [f"Leg_0{i}.L" for i in range(1, 7)]
    leg_r_names = ["Pelvis"] + [f"Leg_0{i}.R" for i in range(1, 7)]

    z_pelvis, z_chest, z_neck = metrics["z_pelvis"], metrics["z_chest"], metrics["z_neck"]
    z_an = max(metrics["an_l"].z, metrics["an_r"].z)
    z_wr = max(hand_frames["L"][0].z, hand_frames["R"][0].z)

    for obj in meshes:
        if obj is None or obj.type != 'MESH':
            continue
        n = obj.name
        if n.startswith("Base_Hand_L"):
            skin_articulated_hand_mesh(obj, arm_obj, bone_segs, hand_frames["L"], hand_layout, "L")
            continue
        if n.startswith("Base_Hand_R"):
            skin_articulated_hand_mesh(obj, arm_obj, bone_segs, hand_frames["R"], hand_layout, "R")
            continue

        obj.vertex_groups.clear()
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        mod.use_deform_preserve_volume = True

        vgroups = {}
        def get_vg(bn):
            if bn not in vgroups:
                vgroups[bn] = obj.vertex_groups.new(name=bn)
            return vgroups[bn]

        if not is_hero:
            if n.startswith("Base_Head") or n.startswith("Base_Face"):
                get_vg("Head").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            if n.startswith("Base_Foot_L"):
                get_vg("Foot.L").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            if n.startswith("Base_Foot_R"):
                get_vg("Foot.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            if n.startswith("Base_Neck"):
                cands, sigma = neck_names, 0.045
            elif n.startswith("Base_Arm_L"):
                cands, sigma = arm_l_names, 0.052
            elif n.startswith("Base_Arm_R"):
                cands, sigma = arm_r_names, 0.052
            elif n.startswith("Base_Leg_L"):
                cands, sigma = leg_l_names, 0.062
            elif n.startswith("Base_Leg_R"):
                cands, sigma = leg_r_names, 0.062
            else:
                cands, sigma = spine_names, 0.088
        else:
            # Hero mesh zone classification (preserves cowlick hair, hoodie, cuffs, red pin, sneakers!)
            omin, omax = world_bbox([obj])
            cx = 0.5 * (omin.x + omax.x)
            lname = n.lower()
            if "face" in lname or get_mesh_image(obj) is not None or (omax.z > z_neck + 0.14):
                get_vg("Head").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            if omax.z < z_an + 0.09:
                get_vg("Foot.L" if cx >= 0 else "Foot.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            # Hoodie sleeve cuffs right around wrist -> lock cleanly to Arm_06.L/R!
            if abs(cx) > 0.18 and omin.z >= z_wr - 0.04 and omax.z <= z_wr + 0.14 and (omax.z - omin.z) < 0.16:
                get_vg("Arm_06.L" if cx >= 0 else "Arm_06.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            if abs(cx) > 0.145 and omin.z > 0.40 and omax.z <= z_neck + 0.05:
                cands, sigma = (arm_l_names, 0.055) if cx >= 0 else (arm_r_names, 0.055)
            elif 0.03 < abs(cx) < 0.165 and omin.z < z_pelvis - 0.10 and omax.z < z_pelvis + 0.15:
                cands, sigma = (leg_l_names, 0.065) if cx >= 0 else (leg_r_names, 0.065)
            elif omin.z >= z_chest - 0.06 and omax.z <= z_neck + 0.12:
                get_vg("Chest").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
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
# REAL-LIFE HAND GESTURE LIBRARY (WORKS IDENTICALLY ON L & R HANDS!)
# ==============================================================================
def reset_hand_pose(pb, side):
    bnames = [f"Hand.{side}", f"Thumb_01.{side}", f"Thumb_02.{side}", f"Thumb_03.{side}"]
    for fn in ("Index", "Middle", "Ring", "Pinky"):
        bnames.extend([f"Palm_{fn}.{side}", f"{fn}_01.{side}", f"{fn}_02.{side}", f"{fn}_03.{side}"])
    for bn in bnames:
        if bn in pb:
            pb[bn].rotation_euler = (0.0, 0.0, 0.0)

def apply_hand_gesture(pb, side, gesture):
    """
    Because all finger bones have local +Z = palmar normal, POSITIVE rotation_euler.x ALWAYS curls
    fingers inward toward the palm on both L and R hands!
    s_sign flips Z splay symmetrically between Left (+1) and Right (-1).
    """
    reset_hand_pose(pb, side)
    s = 1.0 if side == "L" else -1.0

    def rot(bn, rx_deg, ry_deg=0.0, rz_deg=0.0):
        if bn in pb:
            pb[bn].rotation_euler = (math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg))

    if gesture == "open_splay":
        # Natural expressive open hand with clean fanned fingers
        rot(f"Palm_Pinky.{side}", -4)
        rot(f"Index_01.{side}",  -4, 0,  10 * s); rot(f"Index_02.{side}",  4); rot(f"Index_03.{side}",  3)
        rot(f"Middle_01.{side}", -4, 0,   2 * s); rot(f"Middle_02.{side}", 4); rot(f"Middle_03.{side}", 3)
        rot(f"Ring_01.{side}",   -4, 0,  -6 * s); rot(f"Ring_02.{side}",   4); rot(f"Ring_03.{side}",   3)
        rot(f"Pinky_01.{side}",  -4, 0, -14 * s); rot(f"Pinky_02.{side}",  4); rot(f"Pinky_03.{side}",  3)
        rot(f"Thumb_01.{side}",  -8, 0,  -6 * s); rot(f"Thumb_02.{side}", -4); rot(f"Thumb_03.{side}", -2)

    elif gesture == "relaxed":
        # Natural relaxed standing hand (gentle anatomical cascade from index to pinky)
        rot(f"Index_01.{side}",  14); rot(f"Index_02.{side}",  16); rot(f"Index_03.{side}",  10)
        rot(f"Middle_01.{side}", 18); rot(f"Middle_02.{side}", 20); rot(f"Middle_03.{side}", 12)
        rot(f"Ring_01.{side}",   22); rot(f"Ring_02.{side}",   24); rot(f"Ring_03.{side}",   14)
        rot(f"Pinky_01.{side}",  26); rot(f"Pinky_02.{side}",  28); rot(f"Pinky_03.{side}",  16)
        rot(f"Thumb_01.{side}",  10); rot(f"Thumb_02.{side}",  10); rot(f"Thumb_03.{side}",   8)

    elif gesture == "fist":
        # Full tight fist: palm cups, all 4 fingers curl into palm, thumb locks over middle/index!
        rot(f"Palm_Ring.{side}",  10)
        rot(f"Palm_Pinky.{side}", 16)
        for fn, c1, c2, c3 in [
            ("Index",  84, 96, 72),
            ("Middle", 86, 98, 74),
            ("Ring",   88, 98, 74),
            ("Pinky",  90, 96, 72),
        ]:
            rot(f"{fn}_01.{side}", c1)
            rot(f"{fn}_02.{side}", c2)
            rot(f"{fn}_03.{side}", c3)
        rot(f"Thumb_01.{side}", 44, 16 * s, 12 * s)
        rot(f"Thumb_02.{side}", 36)
        rot(f"Thumb_03.{side}", 32)

    elif gesture == "peace":
        # Victory / Peace Sign: Index & Middle crisp V, Ring & Pinky tightly curled, Thumb holding Ring!
        rot(f"Palm_Ring.{side}",  10)
        rot(f"Palm_Pinky.{side}", 15)
        rot(f"Index_01.{side}",  -4, 0,  14 * s); rot(f"Index_02.{side}",  2); rot(f"Index_03.{side}",  2)
        rot(f"Middle_01.{side}", -4, 0, -10 * s); rot(f"Middle_02.{side}", 2); rot(f"Middle_03.{side}", 2)
        rot(f"Ring_01.{side}",   86); rot(f"Ring_02.{side}",   94); rot(f"Ring_03.{side}",   68)
        rot(f"Pinky_01.{side}",  88); rot(f"Pinky_02.{side}",  92); rot(f"Pinky_03.{side}",  68)
        rot(f"Thumb_01.{side}",  50, 12 * s, 14 * s)
        rot(f"Thumb_02.{side}",  34)
        rot(f"Thumb_03.{side}",  26)

    elif gesture == "ok_pinch":
        # Precision OK / Pinch: Thumb opposes Index tip cleanly, Middle/Ring/Pinky fan gracefully!
        rot(f"Index_01.{side}",  48, 0, -6 * s)
        rot(f"Index_02.{side}",  58)
        rot(f"Index_03.{side}",  42)
        rot(f"Thumb_01.{side}",  44, 10 * s, 18 * s)
        rot(f"Thumb_02.{side}",  32)
        rot(f"Thumb_03.{side}",  34)
        rot(f"Middle_01.{side}",  6, 0,  -4 * s); rot(f"Middle_02.{side}", 8); rot(f"Middle_03.{side}", 6)
        rot(f"Ring_01.{side}",   10, 0, -10 * s); rot(f"Ring_02.{side}",  12); rot(f"Ring_03.{side}",   8)
        rot(f"Pinky_01.{side}",  14, 0, -16 * s); rot(f"Pinky_02.{side}", 16); rot(f"Pinky_03.{side}", 10)

def create_hand_and_rubberhose_demo_action(arm_obj):
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 96

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='POSE')
    pb = arm_obj.pose.bones

    hand_bones = []
    for side in ("L", "R"):
        hand_bones.extend([f"Hand.{side}", f"Thumb_01.{side}", f"Thumb_02.{side}", f"Thumb_03.{side}"])
        for fn in ("Index", "Middle", "Ring", "Pinky"):
            hand_bones.extend([f"Palm_{fn}.{side}", f"{fn}_01.{side}", f"{fn}_02.{side}", f"{fn}_03.{side}"])

    body_bones = (
        ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest", "Head"]
        + [f"Arm_0{i}.L" for i in range(1, 7)]
        + [f"Arm_0{i}.R" for i in range(1, 7)]
    )

    def move_world(bname, delta):
        p = pb[bname]
        p.location = p.bone.matrix_local.to_3x3().inverted() @ Vector(delta)

    def reset_all():
        for p in pb:
            p.location = (0, 0, 0)
            p.rotation_euler = (0, 0, 0)

    def kf(frame):
        for bn in body_bones + hand_bones:
            if bn in pb:
                pb[bn].keyframe_insert(data_path="location", frame=frame)
                pb[bn].keyframe_insert(data_path="rotation_euler", frame=frame)

    # Frame 1: Clean A-pose with natural relaxed fingers
    reset_all()
    apply_hand_gesture(pb, "L", "relaxed")
    apply_hand_gesture(pb, "R", "relaxed")
    kf(1)

    # Frame 24: Rubber-hose wave (L open splay wave, R tight fist!)
    reset_all()
    move_world("Pelvis", (0.0, 0.0, -0.04))
    pb["Spine_02"].rotation_euler = (math.radians(3), 0, math.radians(-4))
    pb["Chest"].rotation_euler = (math.radians(3), math.radians(5), math.radians(-3))
    pb["Head"].rotation_euler = (math.radians(-5), math.radians(-6), math.radians(6))
    pb["Arm_01.L"].rotation_euler = (math.radians(-18), 0, math.radians(36))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-8), 0, math.radians(18))
    pb["Arm_01.R"].rotation_euler = (math.radians(-14), 0, math.radians(-20))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-12), 0, math.radians(-14))
    apply_hand_gesture(pb, "L", "open_splay")
    apply_hand_gesture(pb, "R", "fist")
    kf(24)

    # Frame 48: Peace sign on L, OK pinch on R!
    reset_all()
    move_world("Pelvis", (0.0, 0.0, -0.04))
    pb["Spine_02"].rotation_euler = (math.radians(-2), 0, math.radians(4))
    pb["Chest"].rotation_euler = (math.radians(-2), math.radians(-5), math.radians(3))
    pb["Head"].rotation_euler = (math.radians(4), math.radians(6), math.radians(-6))
    pb["Arm_01.L"].rotation_euler = (math.radians(-20), 0, math.radians(26))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-12), 0, math.radians(14))
    pb["Arm_01.R"].rotation_euler = (math.radians(-20), 0, math.radians(-32))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-10), 0, math.radians(-18))
    apply_hand_gesture(pb, "L", "peace")
    apply_hand_gesture(pb, "R", "ok_pinch")
    kf(48)

    # Frame 72: Opposite fist & open splay
    reset_all()
    pb["Arm_01.L"].rotation_euler = (math.radians(-16), 0, math.radians(22))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-12), 0, math.radians(14))
    pb["Arm_01.R"].rotation_euler = (math.radians(-18), 0, math.radians(-36))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-8), 0, math.radians(-18))
    apply_hand_gesture(pb, "L", "fist")
    apply_hand_gesture(pb, "R", "open_splay")
    kf(72)

    # Frame 96: Back to clean relaxed A-pose
    reset_all()
    apply_hand_gesture(pb, "L", "relaxed")
    apply_hand_gesture(pb, "R", "relaxed")
    kf(96)

    if arm_obj.animation_data and arm_obj.animation_data.action:
        arm_obj.animation_data.action.name = "RubberHose_FullHands_Check"
    bpy.ops.object.mode_set(mode='OBJECT')

# ==============================================================================
# BUILD ALL 3 CHARACTERS (MALE BASE, FEMALE BASE, AND MAIN HERO)
# ==============================================================================
def build_universal_base(hero_glb, face_png, label, out_blend, out_glb):
    all_m, head_s, head_o, face_o, skin_mat, outline_mat, metrics = load_and_normalize_hero(hero_glb)

    # Strip all cloth & hair -> keep only Hero Head + Outline + Face Overlay
    keep = {head_s, face_o}
    if head_o:
        keep.add(head_o)
    for o in list(bpy.data.objects):
        if o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    head_s.name = "Base_Head"
    if head_o:
        head_o.name = "Base_Head_Outline"
        head_o.data.materials.clear()
        head_o.data.materials.append(outline_mat)
    if face_o:
        face_o.name = "Base_Face_Overlay"
        apply_face_texture(face_o, face_png, label)

    body_meshes = build_clean_mannequin_body_no_hands(metrics, skin_mat, outline_mat)
    hand_layout = compute_hand_joint_layout()
    hand_frames = {
        "L": compute_hand_frame(metrics["wr_l"], metrics["sh_l"], "L"),
        "R": compute_hand_frame(metrics["wr_r"], metrics["sh_r"], "R"),
    }
    hl, hlo = build_articulated_hand_mesh("Base_Hand_L", hand_frames["L"], hand_layout, skin_mat, outline_mat)
    hr, hro = build_articulated_hand_mesh("Base_Hand_R", hand_frames["R"], hand_layout, skin_mat, outline_mat)

    all_meshes = [m for m in [head_s, head_o, face_o] if m is not None] + body_meshes + [hl, hlo, hr, hro]
    arm_obj, bone_segs = build_full_armature_with_hands(f"{label}_Base", metrics, hand_frames, hand_layout)
    skin_character_meshes(all_meshes, arm_obj, bone_segs, metrics, hand_frames, hand_layout, is_hero=False)
    create_hand_and_rubberhose_demo_action(arm_obj)

    bpy.context.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_animations=True, export_skins=True, export_def_bones=True,
        export_bake_animation=True, export_force_sampling=True, export_apply=False,
    )
    slog(f"[BUILT {label.upper()} BASE v2] bones={len(arm_obj.data.bones)} -> {os.path.basename(out_glb)}")

def build_hero_with_new_hands(hero_glb, out_blend, out_glb):
    """Keeps 100% of Hero (cowlick hair, hoodie, red cuffs, pin, sneakers) & swaps ONLY old mitten hands!"""
    all_m, head_s, head_o, face_o, skin_mat, outline_mat, metrics = load_and_normalize_hero(hero_glb)
    wr_l_orig, wr_r_orig = metrics["wr_l"].copy(), metrics["wr_r"].copy()

    # Surgically find Hero's old pure-white mitten hand meshes (NEVER touch dark sleeves or red cuffs!)
    old_hand_bases = []
    hand_top_l, hand_top_r = None, None
    for o in all_m:
        if is_outline_mesh(o) or o in (head_s, head_o, face_o):
            continue
        omn, omx = world_bbox([o])
        ocx = 0.5 * (omn.x + omx.x)
        oh = omx.z - omn.z
        ow = omx.x - omn.x
        c = get_base_color(o)
        is_white_skin = (c is not None and c[0] > 0.85 and c[1] > 0.85 and c[2] > 0.85)
        if is_white_skin and abs(ocx) > 0.17 and omn.z > 0.40 and omx.z < max(wr_l_orig.z, wr_r_orig.z) + 0.09 and oh < 0.20 and ow < 0.20:
            old_hand_bases.append(o)
            top_pt = Vector((ocx, 0.5 * (omn.y + omx.y), omx.z - 0.008))
            if ocx > 0:
                hand_top_l = top_pt
            else:
                hand_top_r = top_pt

    # Find matching outline duplicates of those exact old mitten hands
    to_remove = set(old_hand_bases)
    for hb in old_hand_bases:
        hmn, hmx = world_bbox([hb])
        hc = 0.5 * (hmn + hmx)
        for o in all_m:
            if o in to_remove:
                continue
            omn, omx = world_bbox([o])
            oc = 0.5 * (omn + omx)
            if (oc - hc).length < 0.025 and (omx.z - omn.z) < 0.22:
                to_remove.add(o)

    for o in to_remove:
        bpy.data.objects.remove(o, do_unlink=True)
    kept_hero_meshes = [o for o in all_m if o not in to_remove]
    slog(f"[HERO HAND SWAP] Removed {len(to_remove)} old mitten hand mesh(es); preserved {len(kept_hero_meshes)} locked Hero meshes.")

    # Use exact wrist-cuff exit point from Hero's old hands (symmetrized cleanly!)
    if hand_top_l is not None and hand_top_r is not None:
        wx = 0.5 * (abs(hand_top_l.x) + abs(hand_top_r.x))
        wy = 0.5 * (hand_top_l.y + hand_top_r.y)
        wz = 0.5 * (hand_top_l.z + hand_top_r.z)
        wr_l = Vector((wx, wy, wz))
        wr_r = Vector((-wx, wy, wz))
    else:
        wr_l, wr_r = wr_l_orig, wr_r_orig
    metrics["wr_l"], metrics["wr_r"] = wr_l, wr_r

    # Attach exact same articulated 5-finger hands!
    hand_layout = compute_hand_joint_layout()
    hand_frames = {
        "L": compute_hand_frame(wr_l, metrics["sh_l"], "L"),
        "R": compute_hand_frame(wr_r, metrics["sh_r"], "R"),
    }
    hl, hlo = build_articulated_hand_mesh("Base_Hand_L", hand_frames["L"], hand_layout, skin_mat, outline_mat)
    hr, hro = build_articulated_hand_mesh("Base_Hand_R", hand_frames["R"], hand_layout, skin_mat, outline_mat)

    # Subdivide Hero's arm/leg/torso tubes slightly for smooth rubber-hose bends
    for o in kept_hero_meshes:
        vc = len(o.data.vertices)
        omn, omx = world_bbox([o])
        if (vc in (236, 327, 1080, 1204)) or ((omx.z - omn.z) > 0.30 and omx.z < metrics["z_neck"] + 0.05):
            mod = o.modifiers.new("HoseLoops", 'SUBSURF')
            mod.subdivision_type = 'SIMPLE'
            mod.levels = 1
            mod.render_levels = 1
            bpy.ops.object.select_all(action='DESELECT')
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            try:
                bpy.ops.object.modifier_apply(modifier=mod.name)
            except Exception:
                o.modifiers.remove(mod)

    all_meshes = kept_hero_meshes + [hl, hlo, hr, hro]
    arm_obj, bone_segs = build_full_armature_with_hands("Hero_Main", metrics, hand_frames, hand_layout)
    skin_character_meshes(all_meshes, arm_obj, bone_segs, metrics, hand_frames, hand_layout, is_hero=True)
    create_hand_and_rubberhose_demo_action(arm_obj)

    bpy.context.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_animations=True, export_skins=True, export_def_bones=True,
        export_bake_animation=True, export_force_sampling=True, export_apply=False,
    )
    slog(f"[BUILT HERO MAIN v2] bones={len(arm_obj.data.bones)} -> {os.path.basename(out_glb)}")

# ==============================================================================
# QA RENDERS: 1) FULL-BODY PROPORTION LINEUP   2) 4-GESTURE HAND CLOSE-UP
# ==============================================================================
def setup_qa_studio(res_x, res_y, floor=True):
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
        bg.inputs[0].default_value = (0.76, 0.81, 0.88, 1.0)
        bg.inputs[1].default_value = 1.15

    sun_d = bpy.data.lights.new("Sun", 'SUN')
    sun_d.energy = 2.4
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = (math.radians(45), math.radians(18), math.radians(-28))
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("Fill", 'SUN')
    fill_d.energy = 0.9
    fill_o = bpy.data.objects.new("Fill", fill_d)
    fill_o.rotation_euler = (math.radians(60), math.radians(-20), math.radians(150))
    bpy.context.collection.objects.link(fill_o)

    if floor:
        bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 0, 0))
        gmat = bpy.data.materials.new("Floor")
        gmat.use_nodes = True
        gmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.85, 0.87, 0.91, 1.0)
        bpy.context.active_object.data.materials.append(gmat)
    return scene

def append_blend_objects(blend_path):
    with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
        data_to.objects = data_from.objects
    new_objs = [o for o in data_to.objects if o is not None]
    for o in new_objs:
        bpy.context.collection.objects.link(o)
    return new_objs

def render_fullbody_qa(male_blend, female_blend, hero_blend, out_png):
    scene = setup_qa_studio(1600, 900, floor=True)
    for bpath, ox in [(male_blend, -1.05), (hero_blend, 0.0), (female_blend, 1.05)]:
        objs = append_blend_objects(bpath)
        for o in objs:
            if o.type == 'ARMATURE':
                o.location.x += ox
                if o.animation_data:
                    o.animation_data.action = None
                bpy.context.view_layer.objects.active = o
                bpy.ops.object.mode_set(mode='POSE')
                pb = o.pose.bones
                # Show natural open-splay hands so user can inspect real-life hand-to-body proportions!
                apply_hand_gesture(pb, "L", "open_splay")
                apply_hand_gesture(pb, "R", "relaxed")
                bpy.ops.object.mode_set(mode='OBJECT')

    scene.frame_set(1)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("FullCam")
    cam_d.lens = 45
    cam_o = bpy.data.objects.new("FullCam", cam_d)
    cam_o.location = (0.0, -4.10, 0.98)
    cam_o.rotation_euler = (math.radians(88), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(out_png)}")

def render_gestures_closeup(male_blend, out_png):
    """4-pose HD close-up of the exact same hand: Open Splay | Tight Fist | Peace Sign | OK/Pinch."""
    scene = setup_qa_studio(1600, 720, floor=False)
    gestures = [
        ("open_splay", -0.39, 12),
        ("fist",       -0.13, 22),
        ("peace",      +0.13, 15),
        ("ok_pinch",   +0.39, 32),
    ]

    for gname, ox, yaw_deg in gestures:
        objs = append_blend_objects(male_blend)
        arm = next(o for o in objs if o.type == 'ARMATURE')
        # Keep ONLY Left Hand + Left Forearm stub so the close-up is clean and unobstructed
        for o in objs:
            if o.type == 'MESH' and not (o.name.startswith("Base_Hand_L") or o.name.startswith("Base_Arm_L")):
                bpy.data.objects.remove(o, do_unlink=True)
            elif o.type == 'EMPTY':
                bpy.data.objects.remove(o, do_unlink=True)

        if arm.animation_data:
            arm.animation_data.action = None

        # Read exact rest wrist & forearm direction to stand the hand upright, palm facing camera!
        b_hand = arm.data.bones["Hand.L"]
        b_arm6 = arm.data.bones["Arm_06.L"]
        wr_rest = b_hand.head_local.copy()
        sh_rest = arm.data.bones["Arm_01.L"].head_local.copy()
        _, e_u, e_v, e_w = compute_hand_frame(wr_rest, sh_rest, "L")

        # Map hand basis -> upright camera-facing display basis:
        #   e_w (distal fingers) -> +Z (UP)
        #   e_v (palm normal)    -> -Y (TOWARD CAMERA)
        #   e_u (thumb side)     -> -X (or +X, right-handed)
        e_right = e_v.cross(e_w).normalized()
        R_rest = Matrix((
            (e_right.x, e_v.x, e_w.x),
            (e_right.y, e_v.y, e_w.y),
            (e_right.z, e_v.z, e_w.z),
        ))
        # Target display axes: right=+X, palm=-Y, fingers=+Z (note: (+X) x (-Y) = -Z, so use (-X, -Y, +Z) -> det=+1!)
        # Wait: ensure determinant +1 (pure rotation, no mirror!):
        if R_rest.determinant() < 0:
            e_right = -e_right
            R_rest = Matrix((
                (e_right.x, e_v.x, e_w.x),
                (e_right.y, e_v.y, e_w.y),
                (e_right.z, e_v.z, e_w.z),
            ))
        # Target matrix with columns (t_x, t_y, t_z) where t_y = -Y (palm faces camera), t_z = +Z (fingers UP), t_x = t_y x t_z = (-1,0,0)
        R_disp = Matrix((
            (-1.0,  0.0, 0.0),
            ( 0.0, -1.0, 0.0),
            ( 0.0,  0.0, 1.0),
        ))
        R_yaw = Matrix.Rotation(math.radians(yaw_deg), 3, 'Z')
        R_total = R_yaw @ R_disp @ R_rest.transposed()
        T_mat = R_total.to_4x4()
        wr_rot = R_total @ wr_rest
        T_mat.translation = Vector((ox, 0.0, -0.07)) - wr_rot
        arm.matrix_world = T_mat

        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='POSE')
        pb = arm.pose.bones
        for p in pb:
            p.rotation_mode = 'XYZ'
            p.location = (0, 0, 0)
            p.rotation_euler = (0, 0, 0)
        apply_hand_gesture(pb, "L", gname)
        bpy.ops.object.mode_set(mode='OBJECT')

    scene.frame_set(1)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("HandCam")
    cam_d.lens = 58
    cam_o = bpy.data.objects.new("HandCam", cam_d)
    cam_o.location = (0.0, -1.28, 0.02)
    cam_o.rotation_euler = (math.radians(90), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(out_png)}")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    hero_glb, face12_glb, factory_glb, out_dir = argv[0], argv[1], argv[2], argv[3]
    os.makedirs(out_dir, exist_ok=True)
    face_work = os.path.join(out_dir, "_faces")

    male_face, female_face = extract_faces(hero_glb, face12_glb, factory_glb, face_work)

    male_blend = os.path.join(out_dir, "male_base_rubberhose_v2.blend")
    male_glb   = os.path.join(out_dir, "male_base_rubberhose_v2.glb")
    fem_blend  = os.path.join(out_dir, "female_base_rubberhose_v2.blend")
    fem_glb    = os.path.join(out_dir, "female_base_rubberhose_v2.glb")
    hero_blend = os.path.join(out_dir, "hero_main_rubberhose_v2.blend")
    hero_glb_o = os.path.join(out_dir, "hero_main_rubberhose_v2.glb")

    full_png  = os.path.join(out_dir, "hands_fullbody_qa_sheet.png")
    close_png = os.path.join(out_dir, "hands_gestures_closeup.png")

    build_universal_base(hero_glb, male_face, "Male", male_blend, male_glb)
    build_universal_base(hero_glb, female_face, "Female", fem_blend, fem_glb)
    build_hero_with_new_hands(hero_glb, hero_blend, hero_glb_o)

    render_fullbody_qa(male_blend, fem_blend, hero_blend, full_png)
    render_gestures_closeup(male_blend, close_png)

    with open(os.path.join(out_dir, "hands_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
