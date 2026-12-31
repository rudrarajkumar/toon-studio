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

def set_smooth_shading(mesh_data):
    mesh_data.polygons.foreach_set("use_smooth", [True] * len(mesh_data.polygons))
    mesh_data.update()

# ==============================================================================
# FACE EXTRACTION (LOCKED MALE & FEMALE NORMAL FACES)
# ==============================================================================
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

# ==============================================================================
# SINGLE-HERO ISOLATION (FIXES THE 3-HERO MULTI-COPY & X=±2.16m BUG!)
# ==============================================================================
def cluster_meshes_by_xy(meshes, radius=0.55):
    centers = []
    for o in meshes:
        mn, mx = world_bbox([o])
        centers.append((0.5 * (mn.x + mx.x), 0.5 * (mn.y + mx.y)))
    n = len(meshes)
    vis = [False] * n
    groups = []
    for i in range(n):
        if vis[i]:
            continue
        comp = []
        q = [i]
        vis[i] = True
        while q:
            u = q.pop()
            comp.append(meshes[u])
            ux, uy = centers[u]
            for v in range(n):
                if not vis[v]:
                    vx, vy = centers[v]
                    if math.hypot(ux - vx, uy - vy) <= radius:
                        vis[v] = True
                        q.append(v)
        groups.append(comp)
    return groups

def load_and_isolate_single_hero(hero_glb):
    """
    Imports character_rig.glb, isolates ONLY ONE complete Hero character (eliminating any
    side-by-side pose copies), centers that ONE Hero strictly at (0, 0, 0) with height=1.74m,
    and measures exact symmetric shoulder, cuff, wrist, hip, and ankle anchors.
    """
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=hero_glb)
    all_raw = [o for o in bpy.data.objects if o.type == 'MESH' and len(o.data.vertices) > 0]

    for obj in all_raw:
        mw = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = mw
    for obj in list(bpy.data.objects):
        if obj.type == 'EMPTY':
            bpy.data.objects.remove(obj, do_unlink=True)

    bpy.ops.object.select_all(action='DESELECT')
    for obj in all_raw:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = all_raw[0]
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    # Spatially isolate individual character copies (e.g. 3 Heroes in character_rig.glb!)
    clusters = cluster_meshes_by_xy(all_raw, radius=0.55)
    scored = []
    for idx, grp in enumerate(clusters):
        mn, mx = world_bbox(grp)
        cx = 0.5 * (mn.x + mx.x)
        w = mx.x - mn.x
        h = mx.z - mn.z
        n_heads = sum(1 for o in grp if len(o.data.vertices) == 693 and not is_outline_mesh(o))
        n_faces = sum(1 for o in grp if "face" in o.name.lower() or get_mesh_image(o) is not None)
        # Complete single Hero has ~55-100 meshes, 1 head, 1+ face overlay, height > 1.2m
        score = len(grp) + (40 if n_heads == 1 else -50) + (25 if n_faces >= 1 else 0) + (30 if h > 1.1 else -40)
        # Prefer leftmost/default A-pose copy (closest to neutral) when tied
        score -= abs(cx + 3.14) * 0.05
        scored.append((score, cx, len(grp), h, w, n_heads, grp))
        slog(f"  [HERO CLUSTER {idx}] meshes={len(grp)} heads={n_heads} cx={cx:.2f} w={w:.2f} h={h:.2f} score={score:.1f}")

    scored.sort(key=lambda t: t[0], reverse=True)
    hero_meshes = scored[0][6]
    keep_set = set(hero_meshes)
    for o in list(bpy.data.objects):
        if o.type == 'MESH' and o not in keep_set:
            bpy.data.objects.remove(o, do_unlink=True)
    slog(f"[ISOLATED SINGLE HERO] Kept {len(hero_meshes)} meshes from cluster cx={scored[0][1]:.2f}; deleted {len(all_raw)-len(hero_meshes)} extra-copy meshes.")

    # Locate Hero Head Sphere
    head_sphere = next((o for o in hero_meshes if len(o.data.vertices) == 693 and not is_outline_mesh(o)), None)
    if head_sphere is None:
        raise RuntimeError("Could not find Hero Head sphere (693 verts) in isolated Hero cluster!")

    # Center strictly on Head XY and plant lowest foot point at Z=0!
    mins, maxs = world_bbox(hero_meshes)
    hmn0, hmx0 = world_bbox([head_sphere])
    cx = 0.5 * (hmn0.x + hmx0.x)
    cy = 0.5 * (hmn0.y + hmx0.y)
    for o in hero_meshes:
        o.location.x -= cx
        o.location.y -= cy
        o.location.z -= mins.z
    bpy.ops.object.select_all(action='DESELECT')
    for o in hero_meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = hero_meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

    # Normalize standing height (top of head sphere) to locked 1.74m
    hmin, hmax = world_bbox([head_sphere])
    s_uni = 1.74 / max(hmax.z, 1e-4)
    for o in hero_meshes:
        o.scale *= s_uni
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Re-measure Hero head & outline & face overlay
    hmin, hmax = world_bbox([head_sphere])
    h_center = 0.5 * (hmin + hmax)
    head_r = 0.25 * ((hmax.x - hmin.x) + (hmax.z - hmin.z))
    z_neck = hmin.z

    # HARD ASSERTION: Hero head MUST be centered at X ≈ 0!
    assert abs(h_center.x) < 0.02, f"Head not centered! h_center.x={h_center.x}"

    head_outline = None
    best_d = 1e9
    for o in hero_meshes:
        if o == head_sphere:
            continue
        if is_outline_mesh(o) or len(o.data.vertices) == len(head_sphere.data.vertices):
            omn, omx = world_bbox([o])
            d = (0.5 * (omn + omx) - h_center).length
            if d < 0.05 and (omx.x - omn.x) >= (hmax.x - hmin.x) * 0.98 and d < best_d:
                best_d = d
                head_outline = o

    # Pick the primary face overlay (prefer hero_face_overlay_12fps)
    face_overlays = [o for o in hero_meshes if "face" in o.name.lower()]
    face_overlay = face_overlays[0] if face_overlays else next((o for o in hero_meshes if get_mesh_image(o) is not None), None)

    # Measure arms, sleeve cuffs, old mitten hands, legs, and torso inside this ONE centered Hero!
    arm_l_cands, arm_r_cands = [], []
    leg_l_cands, leg_r_cands = [], []
    torso_cands = []
    cuff_l_cands, cuff_r_cands = [], []
    old_hand_bases = []

    for o in hero_meshes:
        if o in (head_sphere, head_outline, face_overlay) or is_outline_mesh(o):
            continue
        omn, omx = world_bbox([o])
        ocx = 0.5 * (omn.x + omx.x)
        ocy = 0.5 * (omn.y + omx.y)
        oh, ow = omx.z - omn.z, omx.x - omn.x
        c = get_base_color(o)
        # Arm sleeves: off-center X (0.14..0.38), upper body, tall tube (>0.25m)
        if 0.14 < abs(ocx) < 0.42 and oh > 0.25 and omx.z < z_neck + 0.05 and omn.z > 0.50:
            (arm_l_cands if ocx > 0 else arm_r_cands).append(o)
        # Leg tubes: hip X (0.04..0.16), lower body
        elif 0.03 < abs(ocx) < 0.17 and oh > 0.30 and omn.z < 0.30 and omx.z < 0.90:
            (leg_l_cands if ocx > 0 else leg_r_cands).append(o)
        # Torso hoodie: centered X, mid body
        elif abs(ocx) < 0.06 and oh > 0.28 and ow > 0.20 and omx.z < z_neck + 0.06 and omn.z > 0.50:
            torso_cands.append(o)
        # Sleeve cuffs: near wrist (abs X > 0.18, small height 0.03..0.13, z ~ 0.65..0.82)
        elif 0.17 < abs(ocx) < 0.42 and 0.025 < oh < 0.13 and 0.64 < omn.z < 0.80:
            is_white = (c is not None and c[0] > 0.85 and c[1] > 0.85 and c[2] > 0.85)
            if not is_white:
                (cuff_l_cands if ocx > 0 else cuff_r_cands).append(o)
        # Old mitten hands: pure white skin spheres below wrist (z_min > 0.45, z_max < 0.78, abs X > 0.17)
        if c is not None and c[0] > 0.85 and c[1] > 0.85 and c[2] > 0.85:
            if 0.17 < abs(ocx) < 0.45 and 0.48 < omn.z < 0.72 and omx.z < 0.78 and oh < 0.18 and ow < 0.16:
                old_hand_bases.append(o)

    def tube_ends(cands, def_top, def_bot, def_rad):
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

    sh_l, wr_l, arm_r_l = tube_ends(arm_l_cands, (0.20, 0.0, 1.12), (0.27, -0.02, 0.70), 0.050)
    sh_r, wr_r, arm_r_r = tube_ends(arm_r_cands, (-0.20, 0.0, 1.12), (-0.27, -0.02, 0.70), 0.050)
    hp_l, an_l, leg_r_l = tube_ends(leg_l_cands, (0.09, 0.0, 0.69), (0.09, 0.0, 0.13), 0.060)
    hp_r, an_r, leg_r_r = tube_ends(leg_r_cands, (-0.09, 0.0, 0.69), (-0.09, 0.0, 0.13), 0.060)

    # Refine Hero wrist exit point directly from the actual sleeve cuff bottom if present!
    def cuff_bottom(cands, fallback_wr):
        if not cands:
            return fallback_wr
        mn, mx = world_bbox(cands)
        # Wrist joint sits cleanly at the lower rim of the sleeve cuff!
        return Vector((0.5 * (mn.x + mx.x), 0.5 * (mn.y + mx.y), mn.z + 0.008))

    wr_l_cuff = cuff_bottom(cuff_l_cands, wr_l)
    wr_r_cuff = cuff_bottom(cuff_r_cands, wr_r)

    # Symmetrize cleanly around X=0
    sh_x = min(0.5 * (abs(sh_l.x) + abs(sh_r.x)), 0.162)
    sh_y = 0.5 * (sh_l.y + sh_r.y)
    sh_z = 0.5 * (sh_l.z + sh_r.z)
    wr_x = 0.5 * (abs(wr_l_cuff.x) + abs(wr_r_cuff.x))
    wr_y = 0.5 * (wr_l_cuff.y + wr_r_cuff.y)
    wr_z = 0.5 * (wr_l_cuff.z + wr_r_cuff.z)
    hp_x = 0.5 * (abs(hp_l.x) + abs(hp_r.x))
    hp_y = 0.5 * (hp_l.y + hp_r.y)
    hp_z = 0.5 * (hp_l.z + hp_r.z)
    an_x = 0.5 * (abs(an_l.x) + abs(an_r.x))
    an_y = 0.5 * (an_l.y + an_r.y)
    an_z = max(0.11, 0.5 * (an_l.z + an_r.z))

    # HARD ASSERTION: Shoulder & Wrist MUST be physically attached to the centered torso!
    assert 0.14 < sh_x < 0.34, f"Invalid shoulder X={sh_x}!"
    assert 0.16 < wr_x < 0.42, f"Invalid wrist X={wr_x}!"
    assert 0.55 < wr_z < 0.85, f"Invalid wrist Z={wr_z}!"

    if torso_cands:
        tmin, tmax = world_bbox([sorted(torso_cands, key=lambda x: len(x.data.vertices))[0]])
        torso_rx = 0.5 * (tmax.x - tmin.x) * 0.90
        torso_ry = 0.5 * (tmax.y - tmin.y) * 0.90
        z_pelvis = min(hp_z, tmin.z + 0.04)
        z_chest = min(z_neck - 0.03, max(sh_z + 0.02, tmax.z - 0.02))
    else:
        torso_rx, torso_ry = 0.165, 0.125
        z_pelvis, z_chest = hp_z, z_neck - 0.04

    arm_r = max(0.040, min(0.054, 0.5 * (arm_r_l + arm_r_r) * 0.92))
    leg_r = max(0.048, min(0.066, 0.5 * (leg_r_l + leg_r_r) * 0.92))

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
        "old_hand_bases": old_hand_bases,
    }
    slog(f"[CENTERED HERO METRICS] head_x={h_center.x:.3f} sh_l=({sh_x:.3f},{sh_y:.3f},{sh_z:.3f}) "
         f"wr_l=({wr_x:.3f},{wr_y:.3f},{wr_z:.3f}) arm_r={arm_r:.3f} leg_r={leg_r:.3f} old_hands={len(old_hand_bases)}")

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

    return hero_meshes, head_sphere, head_outline, face_overlay, skin_mat, outline_mat, metrics

# ==============================================================================
# PURE-QUAD SEAMLESS FOREARM + WRIST + PALM + 5-FINGER ARTICULATED HAND SYSTEM
# ==============================================================================
# Real-life hand proportions for 1.74m body (hand length = 17.5cm = 10.0% of standing height):
#   Palm length (wrist -> middle knuckle MCP):  0.084m (48%)
#   Middle finger length (MCP -> tip):          0.091m (52%)  -> Total hand = 0.175m!
#   Palm width across knuckles:                 0.092m (solid cartoon-real palm, zero fragility!)
#   Palm thickness:                             0.036m at wrist -> 0.028m at knuckles
#   Wrist radius:                               0.031m (matches tapered forearm seamlessly!)
#   26-vertex continuous ring topology: ZERO seams, ZERO voxel remesh, ZERO decimation lumps!

HAND_U_COLS = [
    +0.0460, +0.0355, +0.0250,   # Index  (c=0,1,2 | width=21.0mm, center=+35.5mm)
    +0.0205, +0.0095, -0.0015,   # Middle (c=3,4,5 | width=22.0mm, center=+9.5mm)  [4.5mm web gap]
    -0.0060, -0.0160, -0.0260,   # Ring   (c=6,7,8 | width=20.0mm, center=-16.0mm) [4.5mm web gap]
    -0.0300, -0.0380, -0.0460,   # Pinky  (c=9,10,11| width=16.0mm, center=-38.0mm) [4.0mm web gap]
]

# Natural arched knuckle W profile (Middle highest, Pinky lowest like a real human hand!)
HAND_W_KNUCKLE = [
    0.0805, 0.0820, 0.0815,      # Index
    0.0835, 0.0845, 0.0835,      # Middle
    0.0815, 0.0820, 0.0805,      # Ring
    0.0770, 0.0760, 0.0735,      # Pinky
]

FINGER_SPECS = [
    # (name, (c0,c1,c2), splay_deg, lengths=(L1,L2,L3), half_u_r=(base,pip,dip,tip), half_v_r=(base,pip,dip,tip))
    ("Index",  (0, 1, 2),  +5.0, (0.039, 0.025, 0.020), (0.0102, 0.0096, 0.0088, 0.0074), (0.0104, 0.0096, 0.0086, 0.0072)),
    ("Middle", (3, 4, 5),  +0.8, (0.042, 0.027, 0.022), (0.0106, 0.0100, 0.0092, 0.0078), (0.0108, 0.0100, 0.0090, 0.0075)),
    ("Ring",   (6, 7, 8),  -3.2, (0.039, 0.025, 0.020), (0.0098, 0.0092, 0.0085, 0.0072), (0.0100, 0.0093, 0.0084, 0.0070)),
    ("Pinky",  (9, 10, 11),-7.5, (0.031, 0.020, 0.016), (0.0086, 0.0081, 0.0074, 0.0064), (0.0089, 0.0082, 0.0074, 0.0062)),
]

THUMB_SPEC = {
    "cmc": Vector((+0.026, +0.012, 0.018)),
    "dir1": Vector((+0.58, +0.26, +0.77)).normalized(), "len1": 0.036,
    "dir2": Vector((+0.46, +0.20, +0.86)).normalized(), "len2": 0.031,
    "dir3": Vector((+0.36, +0.14, +0.92)).normalized(), "len3": 0.025,
    "radii": (0.0145, 0.0118, 0.0104, 0.0088),
}

def compute_hand_frame(wrist_pos, shoulder_pos, side):
    e_w = (wrist_pos - shoulder_pos).normalized()
    fwd = Vector((0.0, -1.0, 0.0))
    e_u = (fwd - e_w * fwd.dot(e_w)).normalized()
    inward = Vector((-1.0, 0.0, 0.0)) if side == "L" else Vector((1.0, 0.0, 0.0))
    inward = (inward * math.cos(math.radians(15)) + fwd * math.sin(math.radians(15))).normalized()
    e_v = (inward - e_w * inward.dot(e_w) - e_u * inward.dot(e_u)).normalized()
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
    layout = {
        "wrist": Vector((0.0, 0.0, 0.0)),
        "palm_center": Vector((0.0, 0.0, 0.046)),
        "grip_socket": Vector((0.0, 0.040, 0.058)),
        "fingers": {},
        "thumb": {},
    }
    for fname, (c0, c1, c2), splay_deg, (l1, l2, l3), hu, hv in FINGER_SPECS:
        u_mcp = HAND_U_COLS[c1]
        w_mcp = HAND_W_KNUCKLE[c1]
        p_carp = Vector((u_mcp * 0.44, 0.0, 0.015))
        p_mcp = Vector((u_mcp, 0.0, w_mcp))
        ang = math.radians(splay_deg)
        d1 = Vector((math.sin(ang), 0.035, math.cos(ang))).normalized()
        p_pip = p_mcp + d1 * l1
        d2 = (d1 + Vector((0.0, 0.045, 0.0))).normalized()
        p_dip = p_pip + d2 * l2
        d3 = (d2 + Vector((0.0, 0.035, 0.0))).normalized()
        p_tip = p_dip + d3 * l3
        layout["fingers"][fname] = {
            "cols": (c0, c1, c2),
            "pts": [p_carp, p_mcp, p_pip, p_dip, p_tip],
            "hu": hu, "hv": hv,
        }
    th = THUMB_SPEC
    t0 = th["cmc"].copy()
    t1 = t0 + th["dir1"] * th["len1"]
    t2 = t1 + th["dir2"] * th["len2"]
    t3 = t2 + th["dir3"] * th["len3"]
    layout["thumb"] = {"pts": [t0, t1, t2, t3], "radii": th["radii"]}
    return layout

def ring26_angles():
    """26 smoothly distributed angles around 0..2pi matching our exact 26-vert palm order:
       idx 0..11 = palmar (+V, u=+1 -> -1), idx 12 = pinky (-U, v=0),
       idx 13..24 = dorsal (-V, u=-1 -> +1), idx 25 = thumb (+U, v=0)."""
    angs = []
    # Palmar: 12 points from +12 deg to +168 deg
    for c in range(12):
        angs.append(math.radians(12.0 + (156.0 * c / 11.0)))
    # Pinky edge
    angs.append(math.radians(180.0))
    # Dorsal: 12 points from +192 deg to +348 deg
    for c in range(12):
        angs.append(math.radians(192.0 + (156.0 * c / 11.0)))
    # Thumb edge
    angs.append(0.0)
    return angs

RING26_ANGS = ring26_angles()

def sample_ring26_local(w, arm_len, r_shoulder, r_wrist, include_full_arm=True):
    """
    Returns 26 local (u, v, w) points for a continuous cross-section ring:
      w < 0.0:  Circular/elliptical forearm-to-shoulder rubber-hose tube!
      w = 0.0:  Sturdy anatomical oval wrist (width ~6.4cm, thickness ~4.2cm)!
      w > 0.0:  Smoothly flared sculpted cartoon palm -> arched knuckle ridge!
    """
    # Wrist anatomical oval at w=0
    wr_hu = r_wrist * 1.06   # ~3.3cm half-width -> 6.6cm wrist width
    wr_hv = r_wrist * 0.72   # ~2.2cm half-thickness -> 4.4cm wrist thickness

    if w <= 0.0:
        # Blend smoothly from circular arm (r_shoulder -> r_wrist*0.95) to oval wrist!
        t_arm = max(0.0, min(1.0, (w + arm_len) / max(arm_len, 1e-4)))  # 0=shoulder, 1=wrist
        r_circ = r_shoulder * (1.0 - t_arm) + (r_wrist * 0.98) * t_arm
        # Only flatten to wrist oval in the last 7cm before wrist
        oval_blend = max(0.0, min(1.0, (w + 0.075) / 0.075))
        oval_blend = oval_blend * oval_blend * (3.0 - 2.0 * oval_blend)
        hu = r_circ * (1.0 - oval_blend) + wr_hu * oval_blend
        hv = r_circ * (1.0 - oval_blend) + wr_hv * oval_blend
        pts = []
        for a in RING26_ANGS:
            pts.append(Vector((hu * math.cos(a), hv * math.sin(a), w)))
        return pts

    # Palm zone (w from 0.0 -> 0.084): smoothstep flare from wrist oval into sculpted knuckle grid!
    t = max(0.0, min(1.0, w / 0.082))
    ts = t * t * (3.0 - 2.0 * t)
    # Thickness tapers cleanly from wrist (2.2cm half-t) to knuckles (1.42cm half-t -> 2.84cm thick!)
    palm_hv = wr_hv * (1.0 - ts) + 0.0142 * ts
    # Slight dorsal fullness at mid-palm, gentle palmar cup hollow
    cup_depth = 0.0028 * math.sin(t * math.pi)
    dorsal_arch = 0.0020 * math.sin(t * math.pi)

    pts = [None] * 26
    for c in range(12):
        # Circular wrist coordinate for this palmar index
        a_p = RING26_ANGS[c]
        u_wr_p = wr_hu * math.cos(a_p)
        v_wr_p = wr_hv * math.sin(a_p)
        # Target palm column U & thickness profile (rounded at outer edges c=0 and c=11)
        u_tgt = HAND_U_COLS[c]
        edge_round = 0.78 if c in (0, 11) else (0.94 if c in (1, 10) else 1.0)
        u_val = u_wr_p * (1.0 - ts) + u_tgt * ts

        # Arched W only applies smoothly toward knuckles
        w_kn = HAND_W_KNUCKLE[c]
        w_val = w * (1.0 - ts * 0.85) + (w_kn * t) * (ts * 0.85)
        if t >= 0.999:
            w_val = w_kn

        # Palmar (+V) with gentle hollow in center of palm
        center_bell = math.exp(-((u_tgt / 0.026) ** 2))
        v_palm = palm_hv * edge_round - cup_depth * center_bell
        # Slight thenar pad bulge near thumb side (c=0,1,2, t=0.15..0.55)
        if c <= 2 and 0.10 < t < 0.65:
            v_palm += 0.0045 * math.sin(((t - 0.10) / 0.55) * math.pi) * (1.0 - c * 0.30)
        v_p = v_wr_p * (1.0 - ts) + v_palm * ts
        pts[c] = Vector((u_val, v_p, w_val))

        # Dorsal (-V) at index 24 - c
        a_d = RING26_ANGS[24 - c]
        u_wr_d = wr_hu * math.cos(a_d)
        v_wr_d = wr_hv * math.sin(a_d)
        v_dors = -(palm_hv * edge_round + dorsal_arch * center_bell)
        v_d = v_wr_d * (1.0 - ts) + v_dors * ts
        u_val_d = u_wr_d * (1.0 - ts) + u_tgt * ts
        pts[24 - c] = Vector((u_val_d, v_d, w_val))

    # Pinky mid-edge (idx 12, c=11, v=0)
    u_pk = (-wr_hu) * (1.0 - ts) + (HAND_U_COLS[11] - 0.0035 * ts) * ts
    w_pk = w if t < 0.999 else HAND_W_KNUCKLE[11]
    pts[12] = Vector((u_pk, 0.0, w_pk))

    # Thumb mid-edge (idx 25, c=0, v=0)
    u_th = (+wr_hu) * (1.0 - ts) + (HAND_U_COLS[0] + 0.0035 * ts) * ts
    w_th = w if t < 0.999 else HAND_W_KNUCKLE[0]
    pts[25] = Vector((u_th, 0.0, w_th))
    return pts

def extrude_octa_finger(bm, start_ring8, pts, hu_list, hv_list, frame, is_thumb=False):
    """
    Extrudes a 100% pure-quad, joint-looped finger from an existing 8-vertex octagon socket
    and closes the fingertip with a smooth 4-quad pillow cap (ZERO triangles, ZERO pinch poles!).
    """
    # Compute 8-gon canonical directions (matching start_ring8 winding!)
    # Check local coordinates of start_ring8 to determine exact angular alignment so ZERO twist occurs!
    c0_local = sum((hand_world_to_local(v.co, frame) for v in start_ring8), Vector((0, 0, 0))) / 8.0
    d_init = (pts[1] - pts[0]).normalized()
    # Orthogonal frame at socket
    ref_v = Vector((0.0, 1.0, 0.0)) if abs(d_init.y) < 0.92 else Vector((1.0, 0.0, 0.0))
    ax_u = ref_v.cross(d_init).normalized()
    ax_v = d_init.cross(ax_u).normalized()

    # Measure exact angle of each of the 8 starting socket vertices around d_init -> guarantees ZERO twist!
    start_angs = []
    for v in start_ring8:
        rel = hand_world_to_local(v.co, frame) - c0_local
        start_angs.append(math.atan2(rel.dot(ax_v), rel.dot(ax_u)))

    # Build dense ring samples along the 3 phalanges with triple loops right around every joint!
    ring_specs = []
    if not is_thumb:
        # pts = [p_mcp, p_pip, p_dip, p_tip]
        seg_ts = [
            (0, [0.16, 0.50, 0.84, 1.00]),          # Proximal + PIP collar
            (1, [0.18, 0.52, 0.84, 1.00]),          # Intermediate + DIP collar
            (2, [0.22, 0.62, 0.90, 1.00]),          # Distal + rounded tip taper
        ]
    else:
        # Thumb pts = [t0, t1, t2, t3] (t0->t1 is metacarpal/thenar pad, t1->t2 prox, t2->t3 distal)
        seg_ts = [
            (0, [0.35, 0.72, 1.00]),                # Thenar pad -> MCP
            (1, [0.20, 0.55, 0.86, 1.00]),          # Proximal -> IP
            (2, [0.22, 0.62, 0.90, 1.00]),          # Distal -> thumb tip
        ]

    for seg_i, t_list in seg_ts:
        p0, p1 = pts[seg_i], pts[seg_i + 1]
        ru0, ru1 = hu_list[seg_i], hu_list[seg_i + 1]
        rv0, rv1 = hv_list[seg_i], hv_list[seg_i + 1]
        seg_dir = (p1 - p0).normalized()
        for t in t_list:
            center = p0.lerp(p1, t)
            ru = ru0 * (1.0 - t) + ru1 * t
            rv = rv0 * (1.0 - t) + rv1 * t
            # Slight anatomical rounding right at the fingertip
            if seg_i == 2 and t >= 0.98:
                ru *= 0.82
                rv *= 0.80
            ring_specs.append((center, seg_dir, ru, rv))

    prev_ring = list(start_ring8)
    cur_u, cur_v = ax_u, ax_v
    last_dir = d_init
    last_center = pts[-1]
    last_ru, last_rv = hu_list[-1] * 0.52, hv_list[-1] * 0.50

    for center, tang, ru, rv in ring_specs:
        # Parallel transport frame cleanly along finger curve
        cur_u = (cur_u - tang * cur_u.dot(tang)).normalized()
        cur_v = tang.cross(cur_u).normalized()
        new_ring = []
        for ang in start_angs:
            lp = center + cur_u * (ru * math.cos(ang)) + cur_v * (rv * math.sin(ang))
            new_ring.append(bm.verts.new(hand_local_to_world(lp, frame)))
        for k in range(8):
            nk = (k + 1) % 8
            bm.faces.new((prev_ring[k], prev_ring[nk], new_ring[nk], new_ring[k]))
        prev_ring = new_ring
        last_dir = tang
        last_center = center

    # Rounded dome ring + 4-quad pillow cap (100% pure quads!)
    dome_c = last_center + last_dir * (last_ru * 0.58)
    dome_ring = []
    for ang in start_angs:
        lp = dome_c + cur_u * (last_ru * math.cos(ang)) + cur_v * (last_rv * math.sin(ang))
        dome_ring.append(bm.verts.new(hand_local_to_world(lp, frame)))
    for k in range(8):
        nk = (k + 1) % 8
        bm.faces.new((prev_ring[k], prev_ring[nk], dome_ring[nk], dome_ring[k]))

    tip_v = bm.verts.new(hand_local_to_world(dome_c + last_dir * (last_ru * 0.45), frame))
    for k in range(0, 8, 2):
        bm.faces.new((tip_v, dome_ring[k], dome_ring[(k + 1) % 8], dome_ring[(k + 2) % 8]))

def build_seamless_arm_hand_mesh(name, frame, layout, arm_len, r_shoulder, r_wrist,
                                 skin_mat, outline_mat, outline_body_t,
                                 include_full_arm=True):
    """
    Builds ONE SINGLE CONTINUOUS SEAMLESS PURE-QUAD MESH:
      - If include_full_arm=True (Male & Female Bases): Shoulder -> Forearm -> Wrist -> Palm -> 5 Fingers!
      - If include_full_arm=False (Hero Main): 5.5cm Tucked Cuff Collar -> Wrist -> Palm -> 5 Fingers!
    Applies Catmull-Clark Subdivision Level 1 -> silky, solid, watertight cartoon hand!
    """
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()

    if include_full_arm:
        # 18 smooth rings from shoulder tuck (-arm_len - 0.025) to wrist (0.0)
        arm_ws = list(np.linspace(-arm_len - 0.048, -0.015, 22))
    else:
        # 4 snug wrist-collar rings tucked 5.5cm inside Hero's sleeve cuff!
        arm_ws = [-0.055, -0.036, -0.020, -0.008]

    # 6 sculpted palm rings from wrist (0.0) to knuckle ridge (0.082)
    # Rings idx_palm+1 .. idx_palm+3 span w=0.014..0.048 -> exact anatomical thumb socket!
    palm_ws = [0.000, 0.014, 0.030, 0.048, 0.066, 0.082]
    thumb_ring_idx = len(arm_ws) + 1  # spans [thumb_ring_idx, thumb_ring_idx+1, thumb_ring_idx+2]
    all_ws = arm_ws + palm_ws

    rings = []
    for w in all_ws:
        pts_l = sample_ring26_local(w, arm_len if include_full_arm else 0.06, r_shoulder, r_wrist, include_full_arm)
        rings.append([bm.verts.new(hand_local_to_world(p, frame)) for p in pts_l])

    # Cap proximal end cleanly (shoulder dome or tucked cuff cap)
    w_start = all_ws[0]
    cap_r = r_shoulder if include_full_arm else r_wrist * 0.90
    cap_ring1 = [bm.verts.new(hand_local_to_world(
        Vector((cap_r * 0.65 * math.cos(a), cap_r * 0.65 * math.sin(a), w_start - cap_r * 0.45)), frame))
        for a in RING26_ANGS]
    cap_pole = bm.verts.new(hand_local_to_world(Vector((0.0, 0.0, w_start - cap_r * 0.72)), frame))
    for i in range(26):
        ni = (i + 1) % 26
        bm.faces.new((cap_ring1[i], cap_ring1[ni], rings[0][ni], rings[0][i]))
        bm.faces.new((cap_pole, cap_ring1[ni], cap_ring1[i]))

    # Connect all cross-section rings with quads, SKIPPING ONLY the 4 quads of the Thumb 8-gon socket!
    for r in range(len(rings) - 1):
        ra, rb = rings[r], rings[r + 1]
        is_thumb_span = (r in (thumb_ring_idx, thumb_ring_idx + 1))
        for i in range(26):
            ni = (i + 1) % 26
            if is_thumb_span and i in (24, 25):
                continue  # Leave clean 8-vertex Thumb socket open!
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))

    # Build distal knuckle cap: interior mid-row M[1..10] + 3 webbing valleys + 4 finger 8-gon sockets!
    r_last = rings[-1]
    P = [r_last[c] for c in range(12)]
    D = [r_last[24 - c] for c in range(12)]
    M = [None] * 12
    M[0] = r_last[25]
    M[11] = r_last[12]
    for c in range(1, 11):
        p_l = hand_world_to_local(P[c].co, frame)
        d_l = hand_world_to_local(D[c].co, frame)
        mid_l = 0.5 * (p_l + d_l)
        # Tuck webbing corners slightly back (-3mm) so webbing slopes naturally
        if c in (2, 3, 5, 6, 8, 9):
            mid_l.z -= 0.0025
        else:
            mid_l.z += 0.0020
        M[c] = bm.verts.new(hand_local_to_world(mid_l, frame))

    # Fill the 3 clean webbing valleys (2 quads each)
    for wc in (2, 5, 8):
        bm.faces.new((P[wc], P[wc + 1], M[wc + 1], M[wc]))
        bm.faces.new((M[wc], M[wc + 1], D[wc + 1], D[wc]))

    # Extrude all 4 fingers directly out of their 8-vertex palm sockets!
    for fname, (c0, c1, c2), _, _, _, _ in FINGER_SPECS:
        fdata = layout["fingers"][fname]
        sock8 = [P[c0], P[c1], P[c2], M[c2], D[c2], D[c1], D[c0], M[c0]]
        extrude_octa_finger(bm, sock8, fdata["pts"][1:], fdata["hu"], fdata["hv"], frame, is_thumb=False)

    # Extrude opposable Thumb directly out of its 8-vertex +U palm socket!
    r0, r1, r2 = rings[thumb_ring_idx], rings[thumb_ring_idx + 1], rings[thumb_ring_idx + 2]
    thumb_sock8 = [r0[24], r0[25], r0[0], r1[0], r2[0], r2[25], r2[24], r1[24]]
    th_r = layout["thumb"]["radii"]
    extrude_octa_finger(bm, thumb_sock8, layout["thumb"]["pts"], th_r, [r * 0.94 for r in th_r], frame, is_thumb=True)

    # Enforce 100% watertight outward normals & verify ZERO non-manifold edges!
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    non_man = sum(1 for e in bm.edges if not e.is_manifold)
    assert non_man == 0, f"{name} has {non_man} non-manifold edges!"

    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(skin_mat)

    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)

    # Catmull-Clark Subdivision Level 1 -> buttery-smooth, solid, clean quad topology!
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    sub = obj.modifiers.new("SmoothQuadSubD", 'SUBSURF')
    sub.subdivision_type = 'CATMULL_CLARK'
    sub.levels = 1
    sub.render_levels = 1
    bpy.ops.object.modifier_apply(modifier=sub.name)
    set_smooth_shading(obj.data)

    # Adaptive smooth outline shell: full body thickness on arm, tapering seamlessly to crisp finger ink!
    me_o = obj.data.copy()
    me_o.name = f"{name}_OutlineMesh"
    bmo = bmesh.new()
    bmo.from_mesh(me_o)
    bmo.normal_update()
    for v in bmo.verts:
        pl = hand_world_to_local(v.co, frame)
        if not include_full_arm:
            # Hero tucked wrist + hand: crisp 3.4mm at cuff/palm -> 2.3mm on fingers
            tf = max(0.0, min(1.0, (pl.z - 0.055) / 0.045))
            if pl.x > 0.046:
                tf = max(tf, min(1.0, (pl.x - 0.046) / 0.025))
            thick = 0.0034 * (1.0 - tf) + 0.0022 * tf
        else:
            # Full seamless arm+hand: full outline_body_t on arm -> 0.0035 on palm -> 0.0022 on fingers!
            if pl.z < -0.045:
                thick = outline_body_t * 0.92
            elif pl.z < 0.020:
                tw = (pl.z + 0.045) / 0.065
                tw = tw * tw * (3.0 - 2.0 * tw)
                thick = (outline_body_t * 0.92) * (1.0 - tw) + 0.0035 * tw
            else:
                tf = max(0.0, min(1.0, (pl.z - 0.055) / 0.045))
                if pl.x > 0.046:
                    tf = max(tf, min(1.0, (pl.x - 0.046) / 0.025))
                thick = 0.0035 * (1.0 - tf) + 0.0022 * tf
        v.co += v.normal * thick
    bmesh.ops.reverse_faces(bmo, faces=bmo.faces)
    bmo.to_mesh(me_o)
    bmo.free()
    set_smooth_shading(me_o)
    me_o.materials.clear()
    me_o.materials.append(outline_mat)
    out_obj = bpy.data.objects.new(f"{name}_Outline", me_o)
    bpy.context.collection.objects.link(out_obj)

    slog(f"  [SEAMLESS QUAD MESH] {name}: verts={len(obj.data.vertices)}, polys={len(obj.data.polygons)}, non_manifold=0")
    return obj, out_obj

# ==============================================================================
# TORSO, NECK, LEGS, FEET (FOR MALE & FEMALE UNIVERSAL BASES)
# ==============================================================================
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

def build_base_torso_neck_legs(metrics, skin_mat, outline_mat):
    z_pelvis, z_chest, z_neck = metrics["z_pelvis"], metrics["z_chest"], metrics["z_neck"]
    rx, ry = metrics["torso_rx"], metrics["torso_ry"]
    leg_r, out_t = metrics["leg_r"], metrics["outline_body"]
    body_meshes = []

    z0, z1 = z_pelvis - 0.055, z_chest + 0.015
    prof = [(0.0, 0.0, z0)]
    for i in range(1, 22):
        t = i / 22.0
        z = z0 + (z1 - z0) * t
        if t < 0.14:
            k = math.sin((t / 0.14) * 0.5 * math.pi)
            sx, sy = rx * 0.95 * k, ry * 0.95 * k
        elif t > 0.88:
            k = math.sin(((1.0 - t) / 0.12) * 0.5 * math.pi)
            sx, sy = rx * 1.02 * k, ry * 0.96 * k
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

    for side, hp_k, an_k in (("L", "hp_l", "an_l"), ("R", "hp_r", "an_r")):
        hp, an = metrics[hp_k].copy(), metrics[an_k].copy()
        leg = make_hose_capsule(f"Base_Leg_{side}", Vector((hp.x, hp.y, hp.z + 0.035)),
                                Vector((an.x, an.y, an.z - 0.015)),
                                leg_r * 1.04, leg_r * 0.82, rings_len=24, segs_u=20, mat=skin_mat)
        foot = make_toon_foot(f"Base_Foot_{side}", an, leg_r, skin_mat)
        body_meshes.extend([leg, create_outline_duplicate(leg, outline_mat, out_t),
                            foot, create_outline_duplicate(foot, outline_mat, out_t * 0.95)])
    return body_meshes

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

# ==============================================================================
# FULL RUBBER-HOSE + 20-BONE-PER-HAND REAL-LIFE ARMATURE & ISOLATED SKINNING
# ==============================================================================
def build_full_armature(name, metrics, hand_frames, hand_layout):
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

        # Full 20-bone real-life articulated hand skeleton (roll aligned to palmar +V -> +X ALWAYS curls inward!)
        hand_tail = hand_local_to_world(hand_layout["palm_center"], frame)
        hand_b = add_bone(f"Hand.{side}", wr, hand_tail, parent=p_prev, connected=True,
                          bbone_segs=1, radius=0.018, roll_align=e_v)
        add_bone(f"IK_Hand.{side}", wr, wr + Vector((0, 0, 0.10)), parent=root, deform=False, bbone_segs=1, radius=0.03)

        for fname, fdata in hand_layout["fingers"].items():
            pts_w = [hand_local_to_world(p, frame) for p in fdata["pts"]]
            palm_b = add_bone(f"Palm_{fname}.{side}", pts_w[0], pts_w[1], parent=hand_b, connected=False,
                              bbone_segs=1, radius=0.009, roll_align=e_v)
            f1 = add_bone(f"{fname}_01.{side}", pts_w[1], pts_w[2], parent=palm_b, connected=True,
                          bbone_segs=1, radius=0.008, roll_align=e_v)
            f2 = add_bone(f"{fname}_02.{side}", pts_w[2], pts_w[3], parent=f1, connected=True,
                          bbone_segs=1, radius=0.007, roll_align=e_v)
            add_bone(f"{fname}_03.{side}", pts_w[3], pts_w[4], parent=f2, connected=True,
                     bbone_segs=1, radius=0.006, roll_align=e_v)

        th_pts_w = [hand_local_to_world(p, frame) for p in hand_layout["thumb"]["pts"]]
        thumb_curl_dir = (e_v * 0.70 - e_u * 0.71).normalized()
        t1 = add_bone(f"Thumb_01.{side}", th_pts_w[0], th_pts_w[1], parent=hand_b, connected=False,
                      bbone_segs=1, radius=0.011, roll_align=thumb_curl_dir)
        t2 = add_bone(f"Thumb_02.{side}", th_pts_w[1], th_pts_w[2], parent=t1, connected=True,
                      bbone_segs=1, radius=0.009, roll_align=thumb_curl_dir)
        add_bone(f"Thumb_03.{side}", th_pts_w[2], th_pts_w[3], parent=t2, connected=True,
                 bbone_segs=1, radius=0.007, roll_align=thumb_curl_dir)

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

def skin_seamless_arm_hand(obj, arm_obj, bone_segs, frame, layout, side):
    """
    Smooth seamless skinning across Shoulder -> Arm_01..06 -> Wrist -> Palm -> Isolated 5 Fingers!
    - Arm (w < -0.020): smooth rubber-hose falloff across Chest + Arm_01..06
    - Wrist transition (-0.020 <= w <= 0.014): seamless blend between Arm_05, Arm_06, Hand (ZERO pinch!)
    - Palm (0.014 < w <= 0.072): smooth cupping across Hand + 4 Palm_* + Thumb_01
    - Each Finger & Thumb: STRICTLY isolated to its own 3-bone chain + metacarpal -> ZERO cross-finger pulling!
    """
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

    arm_bones = ["Chest"] + [f"Arm_0{i}.{side}" for i in range(1, 7)]
    wrist_bones = [f"Arm_05.{side}", f"Arm_06.{side}", f"Hand.{side}"]
    finger_names = ["Index", "Middle", "Ring", "Pinky"]
    finger_chains = {
        fn: [f"Palm_{fn}.{side}", f"{fn}_01.{side}", f"{fn}_02.{side}", f"{fn}_03.{side}"]
        for fn in finger_names
    }
    thumb_chain = [f"Hand.{side}", f"Thumb_01.{side}", f"Thumb_02.{side}", f"Thumb_03.{side}"]
    palm_bones = [f"Hand.{side}", f"Thumb_01.{side}"] + [f"Palm_{fn}.{side}" for fn in finger_names]

    th_pts = layout["thumb"]["pts"]
    f_pts_map = {fn: layout["fingers"][fn]["pts"] for fn in finger_names}
    def min_dist_poly(pl, pts):
        return min(dist_to_segment(pl, pts[k], pts[k + 1]) for k in range(len(pts) - 1))

    mw = obj.matrix_world
    for v in obj.data.vertices:
        pw = mw @ v.co
        pl = hand_world_to_local(pw, frame)

        arm_len_est = (bone_segs[f"Hand.{side}"][0] - bone_segs[f"Arm_01.{side}"][0]).length
        w_from_sh = pl.z + arm_len_est
        if pl.z < -0.022 and w_from_sh < 0.055:
            # Smooth ball-and-socket Hermite blend: locked 100% to Chest inside torso -> Arm_01 outside shoulder!
            if w_from_sh <= -0.016:
                get_vg("Chest").add([v.index], 1.0, 'REPLACE')
            else:
                t_sh = max(0.0, min(1.0, (w_from_sh + 0.016) / 0.071))
                t_sh = t_sh * t_sh * (3.0 - 2.0 * t_sh)
                w_chest = 1.0 - t_sh
                w_arm1 = t_sh * 0.88
                w_arm2 = t_sh * 0.12
                if w_chest > 0.002:
                    get_vg("Chest").add([v.index], w_chest, 'REPLACE')
                if w_arm1 > 0.002:
                    get_vg(f"Arm_01.{side}").add([v.index], w_arm1, 'REPLACE')
                if w_arm2 > 0.002:
                    get_vg(f"Arm_02.{side}").add([v.index], w_arm2, 'REPLACE')
            continue
        if pl.z < -0.022:
            cands, sigma = [f"Arm_0{i}.{side}" for i in range(1, 7)], 0.052
        elif pl.z < 0.012:
            cands, sigma = wrist_bones, 0.026
        else:
            d_thumb = min_dist_poly(pl, th_pts)
            d_index = min_dist_poly(pl, f_pts_map["Index"][1:])
            is_thumb = (pl.x > 0.032 and pl.z > 0.012 and d_thumb < 0.026 and d_thumb < d_index * 0.92)
            if pl.x > 0.048 and pl.z > 0.018:
                is_thumb = True

            if is_thumb:
                cands, sigma = thumb_chain, 0.016
            elif pl.z > 0.072:
                best_fn = min(finger_names, key=lambda fn: min_dist_poly(pl, f_pts_map[fn][1:]))
                cands, sigma = finger_chains[best_fn], 0.0135
            else:
                cands, sigma = palm_bones, 0.025

        ws = []
        for bn in cands:
            a, b = bone_segs[bn]
            d = dist_to_segment(pw, a, b)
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

def skin_all_meshes(meshes, arm_obj, bone_segs, metrics, hand_frames, hand_layout, is_hero=False):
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
        if n.startswith("Base_ArmHand_L") or n.startswith("Hero_Hand_L"):
            skin_seamless_arm_hand(obj, arm_obj, bone_segs, hand_frames["L"], hand_layout, "L")
            continue
        if n.startswith("Base_ArmHand_R") or n.startswith("Hero_Hand_R"):
            skin_seamless_arm_hand(obj, arm_obj, bone_segs, hand_frames["R"], hand_layout, "R")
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
            elif n.startswith("Base_Leg_L"):
                cands, sigma = leg_l_names, 0.062
            elif n.startswith("Base_Leg_R"):
                cands, sigma = leg_r_names, 0.062
            else:
                cands, sigma = spine_names, 0.088
        else:
            omin, omax = world_bbox([obj])
            cx = 0.5 * (omin.x + omax.x)
            lname = n.lower()
            if "face" in lname or (omax.z > z_neck + 0.14):
                get_vg("Head").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            if omax.z < z_an + 0.09:
                get_vg("Foot.L" if cx >= 0 else "Foot.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            # Sleeve cuffs around wrist -> follow Arm_06 cleanly!
            if abs(cx) > 0.16 and omin.z >= z_wr - 0.04 and omax.z <= z_wr + 0.15 and (omax.z - omin.z) < 0.16:
                get_vg("Arm_06.L" if cx >= 0 else "Arm_06.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
                continue
            if abs(cx) > 0.14 and omin.z > 0.45 and omax.z <= z_neck + 0.05:
                cands, sigma = (arm_l_names, 0.055) if cx >= 0 else (arm_r_names, 0.055)
            elif 0.03 < abs(cx) < 0.17 and omin.z < z_pelvis - 0.10 and omax.z < z_pelvis + 0.15:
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
# REAL-LIFE HAND GESTURES & TEST ANIMATION
# ==============================================================================
def reset_hand_pose(pb, side):
    bnames = [f"Hand.{side}", f"Thumb_01.{side}", f"Thumb_02.{side}", f"Thumb_03.{side}"]
    for fn in ("Index", "Middle", "Ring", "Pinky"):
        bnames.extend([f"Palm_{fn}.{side}", f"{fn}_01.{side}", f"{fn}_02.{side}", f"{fn}_03.{side}"])
    for bn in bnames:
        if bn in pb:
            pb[bn].rotation_euler = (0.0, 0.0, 0.0)

def apply_hand_gesture(pb, side, gesture):
    reset_hand_pose(pb, side)
    s = 1.0 if side == "L" else -1.0
    def rot(bn, rx_deg, ry_deg=0.0, rz_deg=0.0):
        if bn in pb:
            pb[bn].rotation_euler = (math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg))

    if gesture == "open_splay":
        rot(f"Index_01.{side}",  -3, 0,  10 * s); rot(f"Index_02.{side}",  4); rot(f"Index_03.{side}",  3)
        rot(f"Middle_01.{side}", -3, 0,   2 * s); rot(f"Middle_02.{side}", 4); rot(f"Middle_03.{side}", 3)
        rot(f"Ring_01.{side}",   -3, 0,  -6 * s); rot(f"Ring_02.{side}",   4); rot(f"Ring_03.{side}",   3)
        rot(f"Pinky_01.{side}",  -3, 0, -14 * s); rot(f"Pinky_02.{side}",  4); rot(f"Pinky_03.{side}",  3)
        rot(f"Thumb_01.{side}",  -6, 0,  -5 * s); rot(f"Thumb_02.{side}", -3); rot(f"Thumb_03.{side}", -2)

    elif gesture == "relaxed":
        rot(f"Index_01.{side}",  12); rot(f"Index_02.{side}",  14); rot(f"Index_03.{side}",  10)
        rot(f"Middle_01.{side}", 16); rot(f"Middle_02.{side}", 18); rot(f"Middle_03.{side}", 12)
        rot(f"Ring_01.{side}",   20); rot(f"Ring_02.{side}",   22); rot(f"Ring_03.{side}",   14)
        rot(f"Pinky_01.{side}",  24); rot(f"Pinky_02.{side}",  26); rot(f"Pinky_03.{side}",  16)
        rot(f"Thumb_01.{side}",   8); rot(f"Thumb_02.{side}",   8); rot(f"Thumb_03.{side}",   6)

    elif gesture == "fist":
        rot(f"Palm_Ring.{side}",  10)
        rot(f"Palm_Pinky.{side}", 16)
        for fn, c1, c2, c3 in [
            ("Index",  86, 98, 72),
            ("Middle", 88, 98, 74),
            ("Ring",   90, 98, 74),
            ("Pinky",  90, 96, 72),
        ]:
            rot(f"{fn}_01.{side}", c1)
            rot(f"{fn}_02.{side}", c2)
            rot(f"{fn}_03.{side}", c3)
        rot(f"Thumb_01.{side}", 46, 14 * s, 14 * s)
        rot(f"Thumb_02.{side}", 36)
        rot(f"Thumb_03.{side}", 32)

    elif gesture == "peace":
        rot(f"Palm_Ring.{side}",  10)
        rot(f"Palm_Pinky.{side}", 15)
        rot(f"Index_01.{side}",  -3, 0,  14 * s); rot(f"Index_02.{side}",  2); rot(f"Index_03.{side}",  2)
        rot(f"Middle_01.{side}", -3, 0, -10 * s); rot(f"Middle_02.{side}", 2); rot(f"Middle_03.{side}", 2)
        rot(f"Ring_01.{side}",   86); rot(f"Ring_02.{side}",   94); rot(f"Ring_03.{side}",   68)
        rot(f"Pinky_01.{side}",  88); rot(f"Pinky_02.{side}",  92); rot(f"Pinky_03.{side}",  68)
        rot(f"Thumb_01.{side}",  50, 12 * s, 14 * s)
        rot(f"Thumb_02.{side}",  34)
        rot(f"Thumb_03.{side}",  26)

    elif gesture == "ok_pinch":
        rot(f"Index_01.{side}",  52, 0, -6 * s)
        rot(f"Index_02.{side}",  58)
        rot(f"Index_03.{side}",  44)
        rot(f"Thumb_01.{side}",  46, 10 * s, 18 * s)
        rot(f"Thumb_02.{side}",  34)
        rot(f"Thumb_03.{side}",  36)
        rot(f"Middle_01.{side}",  6, 0,  -4 * s); rot(f"Middle_02.{side}", 8); rot(f"Middle_03.{side}", 6)
        rot(f"Ring_01.{side}",   10, 0, -10 * s); rot(f"Ring_02.{side}",  12); rot(f"Ring_03.{side}",   8)
        rot(f"Pinky_01.{side}",  14, 0, -16 * s); rot(f"Pinky_02.{side}", 16); rot(f"Pinky_03.{side}", 10)

def create_demo_action(arm_obj):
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

    reset_all()
    apply_hand_gesture(pb, "L", "relaxed")
    apply_hand_gesture(pb, "R", "relaxed")
    kf(1)

    reset_all()
    move_world("Pelvis", (0.0, 0.0, -0.04))
    pb["Spine_02"].rotation_euler = (math.radians(3), 0, math.radians(-4))
    pb["Chest"].rotation_euler = (math.radians(3), math.radians(5), math.radians(-3))
    pb["Head"].rotation_euler = (math.radians(-5), math.radians(-6), math.radians(6))
    pb["Arm_01.L"].rotation_euler = (math.radians(-18), 0, math.radians(34))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-8), 0, math.radians(17))
    pb["Arm_01.R"].rotation_euler = (math.radians(-14), 0, math.radians(-20))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-12), 0, math.radians(-14))
    apply_hand_gesture(pb, "L", "open_splay")
    apply_hand_gesture(pb, "R", "fist")
    kf(24)

    reset_all()
    move_world("Pelvis", (0.0, 0.0, -0.04))
    pb["Spine_02"].rotation_euler = (math.radians(-2), 0, math.radians(4))
    pb["Chest"].rotation_euler = (math.radians(-2), math.radians(-5), math.radians(3))
    pb["Head"].rotation_euler = (math.radians(4), math.radians(6), math.radians(-6))
    pb["Arm_01.L"].rotation_euler = (math.radians(-20), 0, math.radians(24))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-12), 0, math.radians(14))
    pb["Arm_01.R"].rotation_euler = (math.radians(-20), 0, math.radians(-30))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-10), 0, math.radians(-16))
    apply_hand_gesture(pb, "L", "peace")
    apply_hand_gesture(pb, "R", "ok_pinch")
    kf(48)

    reset_all()
    pb["Arm_01.L"].rotation_euler = (math.radians(-16), 0, math.radians(22))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-12), 0, math.radians(14))
    pb["Arm_01.R"].rotation_euler = (math.radians(-18), 0, math.radians(-34))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-8), 0, math.radians(-17))
    apply_hand_gesture(pb, "L", "fist")
    apply_hand_gesture(pb, "R", "open_splay")
    kf(72)

    reset_all()
    apply_hand_gesture(pb, "L", "relaxed")
    apply_hand_gesture(pb, "R", "relaxed")
    kf(96)

    if arm_obj.animation_data and arm_obj.animation_data.action:
        arm_obj.animation_data.action.name = "RubberHose_SeamlessHands_V3"
    bpy.ops.object.mode_set(mode='OBJECT')

# ==============================================================================
# SELF-VERIFICATION ASSERTIONS (ZERO FLOATING PARTS ALLOWED!)
# ==============================================================================
def verify_model_integrity(label, meshes, arm_obj):
    mn, mx = world_bbox(meshes)
    cx = 0.5 * (mn.x + mx.x)
    w = mx.x - mn.x
    h = mx.z - mn.z
    assert abs(cx) < 0.04, f"[{label}] Model off-center! cx={cx:.3f}"
    assert 0.55 < w < 1.25, f"[{label}] Abnormal width w={w:.3f} (floating parts?!)"
    assert 1.65 < h < 1.98, f"[{label}] Abnormal height h={h:.3f}"
    # Verify zero unweighted vertices across all meshes
    unweighted = 0
    for o in meshes:
        if o.type != 'MESH':
            continue
        for v in o.data.vertices:
            if len(v.groups) == 0:
                unweighted += 1
    assert unweighted == 0, f"[{label}] Found {unweighted} unweighted vertices!"
    slog(f"[PASS AUDIT {label}] center_x={cx:.4f} w={w:.3f}m h={h:.3f}m bones={len(arm_obj.data.bones)} unweighted=0")

# ==============================================================================
# BUILD ALL 3 MODELS (MALE BASE, FEMALE BASE, AND MAIN HERO)
# ==============================================================================
def build_universal_base(hero_glb, face_png, label, out_blend, out_glb):
    hero_meshes, head_s, head_o, face_o, skin_mat, outline_mat, metrics = load_and_isolate_single_hero(hero_glb)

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

    body_meshes = build_base_torso_neck_legs(metrics, skin_mat, outline_mat)
    hand_layout = compute_hand_joint_layout()
    hand_frames = {
        "L": compute_hand_frame(metrics["wr_l"], metrics["sh_l"], "L"),
        "R": compute_hand_frame(metrics["wr_r"], metrics["sh_r"], "R"),
    }
    arm_len_l = (metrics["wr_l"] - metrics["sh_l"]).length + 0.025
    arm_len_r = (metrics["wr_r"] - metrics["sh_r"]).length + 0.025

    al, alo = build_seamless_arm_hand_mesh("Base_ArmHand_L", hand_frames["L"], hand_layout,
                                           arm_len_l, metrics["arm_r"] * 1.00, 0.031,
                                           skin_mat, outline_mat, metrics["outline_body"],
                                           include_full_arm=True)
    ar, aro = build_seamless_arm_hand_mesh("Base_ArmHand_R", hand_frames["R"], hand_layout,
                                           arm_len_r, metrics["arm_r"] * 1.00, 0.031,
                                           skin_mat, outline_mat, metrics["outline_body"],
                                           include_full_arm=True)

    all_meshes = [m for m in [head_s, head_o, face_o] if m is not None] + body_meshes + [al, alo, ar, aro]
    arm_obj, bone_segs = build_full_armature(f"{label}_Base", metrics, hand_frames, hand_layout)
    skin_all_meshes(all_meshes, arm_obj, bone_segs, metrics, hand_frames, hand_layout, is_hero=False)
    create_demo_action(arm_obj)
    verify_model_integrity(f"{label}_Base", all_meshes, arm_obj)

    bpy.context.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_animations=True, export_skins=True, export_def_bones=True,
        export_bake_animation=True, export_force_sampling=True, export_apply=False,
    )
    slog(f"[EXPORTED] {os.path.basename(out_glb)}")

def build_hero_with_seamless_hands(hero_glb, out_blend, out_glb):
    hero_meshes, head_s, head_o, face_o, skin_mat, outline_mat, metrics = load_and_isolate_single_hero(hero_glb)

    # Remove ONLY Hero's old white mitten hands (+ their outline duplicates)
    to_remove = set(metrics["old_hand_bases"])
    for hb in metrics["old_hand_bases"]:
        hmn, hmx = world_bbox([hb])
        hc = 0.5 * (hmn + hmx)
        for o in hero_meshes:
            if o in to_remove:
                continue
            omn, omx = world_bbox([o])
            oc = 0.5 * (omn + omx)
            if (oc - hc).length < 0.025 and (omx.z - omn.z) < 0.22:
                to_remove.add(o)

    for o in to_remove:
        bpy.data.objects.remove(o, do_unlink=True)
    kept_meshes = [o for o in hero_meshes if o not in to_remove]
    slog(f"[HERO CUFF SWAP] Removed {len(to_remove)} old mitten mesh(es); kept {len(kept_meshes)} clean single-Hero meshes.")

    # Subdivide Hero's arm/leg/torso tubes smoothly for rubber-hose curves
    for o in kept_meshes:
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

    hand_layout = compute_hand_joint_layout()
    hand_frames = {
        "L": compute_hand_frame(metrics["wr_l"], metrics["sh_l"], "L"),
        "R": compute_hand_frame(metrics["wr_r"], metrics["sh_r"], "R"),
    }
    hl, hlo = build_seamless_arm_hand_mesh("Hero_Hand_L", hand_frames["L"], hand_layout,
                                           0.055, 0.031, 0.031,
                                           skin_mat, outline_mat, metrics["outline_body"],
                                           include_full_arm=False)
    hr, hro = build_seamless_arm_hand_mesh("Hero_Hand_R", hand_frames["R"], hand_layout,
                                           0.055, 0.031, 0.031,
                                           skin_mat, outline_mat, metrics["outline_body"],
                                           include_full_arm=False)

    all_meshes = kept_meshes + [hl, hlo, hr, hro]
    arm_obj, bone_segs = build_full_armature("Hero_Main", metrics, hand_frames, hand_layout)
    skin_all_meshes(all_meshes, arm_obj, bone_segs, metrics, hand_frames, hand_layout, is_hero=True)
    create_demo_action(arm_obj)
    verify_model_integrity("Hero_Main", all_meshes, arm_obj)

    bpy.context.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_animations=True, export_skins=True, export_def_bones=True,
        export_bake_animation=True, export_force_sampling=True, export_apply=False,
    )
    slog(f"[EXPORTED] {os.path.basename(out_glb)}")

# ==============================================================================
# QA RENDERS: 1) FULL-BODY LINEUP  2) WRIST CONNECTION + HERO CUFF + 3 GESTURES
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
    sun_o.rotation_euler = (math.radians(46), math.radians(18), math.radians(-28))
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("Fill", 'SUN')
    fill_d.energy = 0.85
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
                apply_hand_gesture(pb, "L", "open_splay")
                apply_hand_gesture(pb, "R", "relaxed")
                bpy.ops.object.mode_set(mode='OBJECT')

    scene.frame_set(1)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("FullCam")
    cam_d.lens = 45
    cam_o = bpy.data.objects.new("FullCam", cam_d)
    cam_o.location = (0.0, -4.15, 0.98)
    cam_o.rotation_euler = (math.radians(88), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(out_png)}")

def orient_arm_for_closeup(arm, ox, oz, yaw_deg, pitch_deg=0.0):
    b_hand = arm.data.bones["Hand.L"]
    sh_rest = arm.data.bones["Arm_01.L"].head_local.copy()
    wr_rest = b_hand.head_local.copy()
    _, e_u, e_v, e_w = compute_hand_frame(wr_rest, sh_rest, "L")
    e_right = e_v.cross(e_w).normalized()
    R_rest = Matrix(((e_right.x, e_v.x, e_w.x), (e_right.y, e_v.y, e_w.y), (e_right.z, e_v.z, e_w.z)))
    if R_rest.determinant() < 0:
        e_right = -e_right
        R_rest = Matrix(((e_right.x, e_v.x, e_w.x), (e_right.y, e_v.y, e_w.y), (e_right.z, e_v.z, e_w.z)))
    R_disp = Matrix(((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)))
    R_rot = Matrix.Rotation(math.radians(yaw_deg), 3, 'Z') @ Matrix.Rotation(math.radians(pitch_deg), 3, 'X')
    R_total = R_rot @ R_disp @ R_rest.transposed()
    T_mat = R_total.to_4x4()
    T_mat.translation = Vector((ox, 0.0, oz)) - (R_total @ wr_rest)
    arm.matrix_world = T_mat

def render_wrist_and_gestures_qa(male_blend, hero_blend, out_png):
    """2x3 HD Close-Up Grid:
       Top Row:    Base Palm+Forearm (front) | Base Back+Forearm (dorsal) | Hero Sleeve Cuff+Hand Join
       Bottom Row: Tight Fist                | Peace Sign                 | Precision OK/Pinch"""
    scene = setup_qa_studio(1800, 1080, floor=False)

    panels = [
        # (blend_path, keep_hero_arm, gesture, ox, oz, yaw_deg)
        (male_blend, False, "open_splay", -0.34, +0.16,  14),
        (male_blend, False, "open_splay",  0.00, +0.16, 194),
        (hero_blend, True,  "open_splay", +0.34, +0.16,  18),
        (male_blend, False, "fist",       -0.34, -0.24,  24),
        (male_blend, False, "peace",       0.00, -0.24,  15),
        (male_blend, False, "ok_pinch",   +0.34, -0.24,  34),
    ]

    for bpath, keep_hero_arm, gname, ox, oz, yaw in panels:
        objs = append_blend_objects(bpath)
        arm = next(o for o in objs if o.type == 'ARMATURE')
        for o in objs:
            if o.type == 'EMPTY':
                bpy.data.objects.remove(o, do_unlink=True)
            elif o.type == 'MESH':
                if not keep_hero_arm:
                    if not o.name.startswith("Base_ArmHand_L"):
                        bpy.data.objects.remove(o, do_unlink=True)
                else:
                    # Keep Hero's Left Hand + Left Sleeve + Left Red Cuff ONLY!
                    omn, omx = world_bbox([o])
                    ocx = 0.5 * (omn.x + omx.x)
                    keep_it = o.name.startswith("Hero_Hand_L") or (ocx > 0.14 and omn.z > 0.55 and omx.z < 1.20)
                    if not keep_it:
                        bpy.data.objects.remove(o, do_unlink=True)

        if arm.animation_data:
            arm.animation_data.action = None
        orient_arm_for_closeup(arm, ox, oz, yaw)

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

    cam_d = bpy.data.cameras.new("HandGridCam")
    cam_d.lens = 56
    cam_o = bpy.data.objects.new("HandGridCam", cam_d)
    cam_o.location = (0.0, -1.65, 0.02)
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

    male_blend = os.path.join(out_dir, "male_base_rubberhose_v3.blend")
    male_glb   = os.path.join(out_dir, "male_base_rubberhose_v3.glb")
    fem_blend  = os.path.join(out_dir, "female_base_rubberhose_v3.blend")
    fem_glb    = os.path.join(out_dir, "female_base_rubberhose_v3.glb")
    hero_blend = os.path.join(out_dir, "hero_main_rubberhose_v3.blend")
    hero_glb_o = os.path.join(out_dir, "hero_main_rubberhose_v3.glb")

    full_png  = os.path.join(out_dir, "hands_v3_fullbody_qa.png")
    close_png = os.path.join(out_dir, "hands_v3_wrist_and_gestures_qa.png")

    build_universal_base(hero_glb, male_face, "Male", male_blend, male_glb)
    build_universal_base(hero_glb, female_face, "Female", fem_blend, fem_glb)
    build_hero_with_seamless_hands(hero_glb, hero_blend, hero_glb_o)

    render_fullbody_qa(male_blend, fem_blend, hero_blend, full_png)
    render_wrist_and_gestures_qa(male_blend, hero_blend, close_png)

    with open(os.path.join(out_dir, "hands_v3_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
