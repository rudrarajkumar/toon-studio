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
        except Exception as e:
            slog(f"[WARN] Could not save image {img.name}: {e}")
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
    """
    Draws locked female_base_v1 tapered 3-lash winged eyelashes directly onto the
    detected upper-outer corners of both eyes in the neutral face texture.
    (Note: Blender image array row 0 is BOTTOM, row H-1 is TOP.)
    """
    arr = image_to_rgba_np(male_png)
    h, w, _ = arr.shape

    # Detect dark opaque eye pixels in the eye band (upper-middle of face)
    # In face_engine_12fps: eyeY=0.508 from top -> in bottom-up numpy, y ~ 0.492*h
    y_lo = int(h * 0.34)
    y_hi = int(h * 0.64)
    band = arr[y_lo:y_hi, :, :]
    lum = 0.299 * band[:, :, 0] + 0.587 * band[:, :, 1] + 0.114 * band[:, :, 2]
    dark_mask = (band[:, :, 3] > 0.5) & (lum < 0.28)

    mid_x = w // 2
    left_mask = dark_mask[:, :mid_x]
    right_mask = dark_mask[:, mid_x:]

    def find_eye_box(mask, x_offset):
        ys, xs = np.where(mask)
        if len(xs) < 25:
            return None
        # Filter out eyebrows if they enter top of band: pick largest connected vertical cluster around middle
        y_med = np.median(ys)
        keep = np.abs(ys - y_med) < (h * 0.11)
        ys, xs = ys[keep], xs[keep]
        if len(xs) < 15:
            return None
        return (int(xs.min()) + x_offset, int(xs.max()) + x_offset,
                int(ys.min()) + y_lo, int(ys.max()) + y_lo)

    l_box = find_eye_box(left_mask, 0)
    r_box = find_eye_box(right_mask, mid_x)

    if l_box is None or r_box is None:
        # Exact fallback using locked face_engine_12fps coordinates
        ew = int(w * 0.095)
        eh = int(h * 0.105)
        cy = int(h * (1.0 - 0.508))
        lx = int(w * (0.5 - 0.232))
        rx = int(w * (0.5 + 0.232))
        l_box = (lx - ew // 2, lx + ew // 2, cy - eh // 2, cy + eh // 2)
        r_box = (rx - ew // 2, rx + ew // 2, cy - eh // 2, cy + eh // 2)

    slog(f"[LASH COMP] Detected eye boxes L={l_box}, R={r_box} on {w}x{h} face")

    # Ink color matching locked #2B164A / deep dark eye ink
    ink = np.array([0.07, 0.04, 0.12, 1.0], dtype=np.float32)

    def draw_tapered_curve(p0, p1, p2, r_start, r_end, steps=70):
        for i in range(steps + 1):
            t = i / float(steps)
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            rad = r_start * (1.0 - t) + r_end * t
            ix0 = max(0, int(x - rad - 2))
            ix1 = min(w - 1, int(x + rad + 2))
            iy0 = max(0, int(y - rad - 2))
            iy1 = min(h - 1, int(y + rad + 2))
            yy, xx = np.mgrid[iy0:iy1 + 1, ix0:ix1 + 1]
            dist = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
            cov = np.clip((rad + 1.0 - dist), 0.0, 1.0)
            if cov.size == 0:
                continue
            region = arr[iy0:iy1 + 1, ix0:ix1 + 1]
            # Alpha-over blend
            a_src = cov[:, :, None]
            a_dst = region[:, :, 3:4]
            out_a = a_src + a_dst * (1.0 - a_src)
            safe_a = np.maximum(out_a, 1e-6)
            out_rgb = (ink[:3] * a_src + region[:, :, :3] * a_dst * (1.0 - a_src)) / safe_a
            region[:, :, :3] = out_rgb
            region[:, :, 3:4] = out_a

    # Draw upper eyeliner + 3 graceful tapered winged eyelashes on outer corner of each eye
    for box, side in ((l_box, -1), (r_box, +1)):
        x0, x1, y0, y1 = box
        ew = max(x1 - x0, 20)
        eh = max(y1 - y0, 20)
        # Outer edge is x0 for left eye (side=-1), x1 for right eye (side=+1)
        outer_x = x0 if side == -1 else x1
        inner_x = x1 if side == -1 else x0
        cx = 0.5 * (x0 + x1)
        top_y = y1
        mid_y = 0.5 * (y0 + y1)

        # Subtle upper lash line arch
        draw_tapered_curve(
            (inner_x - side * ew * 0.08, top_y - eh * 0.10),
            (cx, top_y + eh * 0.08),
            (outer_x + side * ew * 0.08, top_y - eh * 0.08),
            r_start=ew * 0.045, r_end=ew * 0.085
        )
        # Lash 1 (main top wing - longest, sweeping outward & up)
        draw_tapered_curve(
            (outer_x - side * ew * 0.06, top_y - eh * 0.08),
            (outer_x + side * ew * 0.28, top_y + eh * 0.04),
            (outer_x + side * ew * 0.52, top_y + eh * 0.24),
            r_start=ew * 0.090, r_end=ew * 0.012
        )
        # Lash 2 (middle wing - medium)
        draw_tapered_curve(
            (outer_x - side * ew * 0.02, top_y - eh * 0.22),
            (outer_x + side * ew * 0.24, top_y - eh * 0.14),
            (outer_x + side * ew * 0.44, top_y + eh * 0.00),
            r_start=ew * 0.075, r_end=ew * 0.010
        )
        # Lash 3 (lower accent flick - delicate)
        draw_tapered_curve(
            (outer_x - side * ew * 0.02, mid_y + eh * 0.06),
            (outer_x + side * ew * 0.18, mid_y + eh * 0.04),
            (outer_x + side * ew * 0.34, mid_y + eh * 0.14),
            r_start=ew * 0.058, r_end=ew * 0.008
        )

    rgba_np_to_png(arr, out_female_png)
    slog(f"[LASH COMP] Generated clean female winged-lash normal face -> {os.path.basename(out_female_png)}")

def extract_faces_from_sources(hero_glb, face12_glb, factory_glb, work_dir):
    os.makedirs(work_dir, exist_ok=True)
    male_png = os.path.join(work_dir, "male_normal_face.png")
    female_png = os.path.join(work_dir, "female_normal_face.png")
    got_male = False
    got_female = False

    # 1) Inspect face_engine_12fps.glb first (Master Face Engine)
    if face12_glb and os.path.exists(face12_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=face12_glb)
        face_meshes = [o for o in bpy.data.objects if o.type == 'MESH' and get_mesh_image(o) is not None]
        slog(f"[FACE ENGINE] Imported {os.path.basename(face12_glb)}: {len(face_meshes)} textured mesh(es), {len(bpy.data.images)} image(s)")
        for idx, o in enumerate(face_meshes):
            img = get_mesh_image(o)
            oname = o.name.lower()
            mname = (o.active_material.name if o.active_material else "").lower()
            iname = img.name.lower()
            combined = f"{oname} {mname} {iname}"
            slog(f"  face[{idx}] obj='{o.name}' mat='{mname}' img='{img.name}' size={list(img.size)}")
            if "neutral" in combined or "normal" in combined:
                if "female" in combined or "fem" in combined or "lash" in combined:
                    if not got_female:
                        got_female = save_bpy_image_png(img, female_png)
                else:
                    if not got_male:
                        got_male = save_bpy_image_png(img, male_png)
        # If face_engine_12fps has panel 0 = neutral (unnamed), grab the first image as male neutral
        if not got_male and face_meshes:
            # Sort left-to-right / top-to-bottom so panel 0 (neutral) is first
            face_meshes.sort(key=lambda o: (round(world_bbox([o])[0].x, 2), -round(world_bbox([o])[0].z, 2)))
            got_male = save_bpy_image_png(get_mesh_image(face_meshes[0]), male_png)
            slog(f"  -> Picked panel 0 '{face_meshes[0].name}' as male normal face")

    # 2) Fallback / verify against Hero GLB face_overlay
    if not got_male and os.path.exists(hero_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=hero_glb)
        for o in bpy.data.objects:
            if o.type == 'MESH':
                img = get_mesh_image(o)
                if img is not None:
                    got_male = save_bpy_image_png(img, male_png)
                    slog(f"[HERO FACE] Extracted male normal face from '{o.name}' ({list(img.size)})")
                    break

    # 3) Check character_factory.glb for a native female normal face texture (differs from male)
    if not got_female and factory_glb and os.path.exists(factory_glb):
        clear_scene()
        bpy.ops.import_scene.gltf(filepath=factory_glb)
        male_arr = image_to_rgba_np(male_png) if got_male else None
        cand_faces = []
        for o in bpy.data.objects:
            if o.type == 'MESH':
                img = get_mesh_image(o)
                if img is not None:
                    tmp_p = os.path.join(work_dir, f"fac_cand_{len(cand_faces)}.png")
                    if save_bpy_image_png(img, tmp_p):
                        diff = 0.0
                        if male_arr is not None:
                            ca = image_to_rgba_np(tmp_p)
                            if ca.shape == male_arr.shape:
                                diff = float(np.mean(np.abs(ca - male_arr)))
                        cand_faces.append((diff, o.name, tmp_p))
        slog(f"[FACTORY FACES] Found {len(cand_faces)} face texture(s) in character_factory.glb")
        for diff, nm, p in cand_faces:
            slog(f"  cand '{nm}' diff_vs_male={diff:.5f}")
        # Prefer a distinct female texture (e.g., eyelashes baked in, diff > 0.0015 and < 0.15 so it's still neutral!)
        neutral_fem = [c for c in cand_faces if 0.0012 < c[0] < 0.08]
        if neutral_fem:
            neutral_fem.sort(key=lambda c: c[0])
            best_p = neutral_fem[0][2]
            arr = image_to_rgba_np(best_p)
            rgba_np_to_png(arr, female_png)
            got_female = True
            slog(f"  -> Selected native female neutral face '{neutral_fem[0][1]}' (diff={neutral_fem[0][0]:.5f})")

    # 4) Guaranteed fallback: composite locked 3-lash winged eyelashes onto neutral face texture
    if not got_female and got_male:
        composite_female_winged_lashes(male_png, female_png)
        got_female = True

    if not got_male or not got_female:
        raise RuntimeError(f"Failed to prepare faces (got_male={got_male}, got_female={got_female})")
    return male_png, female_png

def get_descendant_meshes(obj):
    out = []
    stack = [obj]
    while stack:
        cur = stack.pop()
        if cur.type == 'MESH' and len(cur.data.vertices) > 0:
            out.append(cur)
        stack.extend(cur.children)
    return out

def extract_hero_meshes(hero_glb):
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=hero_glb)
    all_m = [o for o in bpy.data.objects if o.type == 'MESH' and len(o.data.vertices) > 0]

    # Unparent and apply rotation/scale cleanly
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

    # Plant feet at Z=0, center XY
    mins, maxs = world_bbox(all_m)
    cx = 0.5 * (mins.x + maxs.x)
    cy = 0.5 * (mins.y + maxs.y)
    for o in all_m:
        o.location.x -= cx
        o.location.y -= cy
        o.location.z -= mins.z
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

    # Identify Hero Head Sphere + Head Outline + Face Overlay
    head_sphere = None
    for o in all_m:
        if len(o.data.vertices) == 693 and not is_outline_mesh(o):
            head_sphere = o
            break
    if head_sphere is None:
        # Fallback: largest white mesh in upper 45%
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

    # Normalize exact Hero height to locked 1.74m (top of head sphere)
    hmin, hmax = world_bbox([head_sphere])
    s_uni = 1.74 / max(hmax.z, 1e-4)
    for o in all_m:
        o.scale *= s_uni
    bpy.ops.object.select_all(action='DESELECT')
    for o in all_m:
        o.select_set(True)
    bpy.context.view_layer.objects.active = all_m[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Re-measure Hero head & face
    hmin, hmax = world_bbox([head_sphere])
    h_center = 0.5 * (hmin + hmax)
    head_r = 0.25 * ((hmax.x - hmin.x) + (hmax.z - hmin.z))

    # Find matching Head Outline
    head_outline = None
    best_dist = 1e9
    for o in all_m:
        if o == head_sphere:
            continue
        if is_outline_mesh(o) or (len(o.data.vertices) == len(head_sphere.data.vertices)):
            omn, omx = world_bbox([o])
            oc = 0.5 * (omn + omx)
            d = (oc - h_center).length
            if d < 0.05 and (omx.x - omn.x) >= (hmax.x - hmin.x) * 0.98:
                if d < best_dist:
                    best_dist = d
                    head_outline = o

    # Find Face Overlay
    face_overlay = None
    for o in all_m:
        if get_mesh_image(o) is not None or "face" in o.name.lower():
            face_overlay = o
            break

    # Measure exact Hero body proportions BEFORE removing all cloth and hair!
    z_neck = hmin.z
    arm_l_cands, arm_r_cands = [], []
    leg_l_cands, leg_r_cands = [], []
    torso_cands = []
    for o in all_m:
        if o in (head_sphere, head_outline, face_overlay) or is_outline_mesh(o):
            continue
        omn, omx = world_bbox([o])
        ocx = 0.5 * (omn.x + omx.x)
        oh = omx.z - omn.z
        ow = omx.x - omn.x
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
        zhi = max(v.z for v in verts)
        zlo = min(v.z for v in verts)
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

    # Symmetrize L/R anchors cleanly so the universal base is 100% mathematically symmetric!
    sh_x = 0.5 * (abs(sh_l.x) + abs(sh_r.x))
    sh_y = 0.5 * (sh_l.y + sh_r.y)
    sh_z = 0.5 * (sh_l.z + sh_r.z)
    wr_x = 0.5 * (abs(wr_l.x) + abs(wr_r.x))
    wr_y = 0.5 * (wr_l.y + wr_r.y)
    wr_z = 0.5 * (wr_l.z + wr_r.z)
    hp_x = 0.5 * (abs(hp_l.x) + abs(hp_r.x))
    hp_y = 0.5 * (hp_l.y + hp_r.y)
    hp_z = 0.5 * (hp_l.z + hp_r.z)
    an_x = 0.5 * (abs(an_l.x) + abs(an_r.x))
    an_y = 0.5 * (an_l.y + an_r.y)
    an_z = max(0.11, 0.5 * (an_l.z + an_r.z))

    if torso_cands:
        t_obj = sorted(torso_cands, key=lambda x: len(x.data.vertices))[0]
        tmin, tmax = world_bbox([t_obj])
        torso_rx = 0.5 * (tmax.x - tmin.x) * 0.90  # Trim hoodie bulk -> clean base body
        torso_ry = 0.5 * (tmax.y - tmin.y) * 0.90
        z_pelvis = min(hp_z, tmin.z + 0.04)
        z_chest = min(z_neck - 0.03, max(sh_z + 0.02, tmax.z - 0.02))
    else:
        torso_rx, torso_ry = 0.165, 0.125
        z_pelvis, z_chest = hp_z, z_neck - 0.04

    arm_r = max(0.038, min(0.056, 0.5 * (arm_r_l + arm_r_r) * 0.88))
    leg_r = max(0.046, min(0.068, 0.5 * (leg_r_l + leg_r_r) * 0.90))

    metrics = {
        "h_center": h_center,
        "head_r": head_r,
        "z_neck": z_neck,
        "z_head_top": hmax.z,
        "z_pelvis": z_pelvis,
        "z_chest": z_chest,
        "torso_rx": torso_rx,
        "torso_ry": torso_ry,
        "sh_l": Vector((sh_x, sh_y, sh_z)),
        "sh_r": Vector((-sh_x, sh_y, sh_z)),
        "wr_l": Vector((wr_x, wr_y, wr_z)),
        "wr_r": Vector((-wr_x, wr_y, wr_z)),
        "hp_l": Vector((hp_x, hp_y, hp_z)),
        "hp_r": Vector((-hp_x, hp_y, hp_z)),
        "an_l": Vector((an_x, an_y, an_z)),
        "an_r": Vector((-an_x, an_y, an_z)),
        "arm_r": arm_r,
        "leg_r": leg_r,
        "outline_body": head_r * 0.030,
    }
    slog(f"[HERO METRICS] head_r={head_r:.3f} z_neck={z_neck:.3f} z_chest={z_chest:.3f} "
         f"z_pelvis={z_pelvis:.3f} torso_rx={torso_rx:.3f} arm_r={arm_r:.3f} leg_r={leg_r:.3f}")

    # Grab locked materials BEFORE deleting clothing & hair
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

    # DELETE ALL HAIR, ALL CLOTHING, ALL SHOES — keep ONLY Head, Head Outline, Face Overlay!
    keep = {head_sphere, face_overlay}
    if head_outline:
        keep.add(head_outline)
    removed_count = 0
    for o in list(bpy.data.objects):
        if o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
            removed_count += 1
    slog(f"[STRIPPED CLOTH & HAIR] Removed {removed_count} cloth/hair/shoe meshes; kept Hero Head + Face Overlay.")

    head_sphere.name = "Base_Head"
    if head_outline:
        head_outline.name = "Base_Head_Outline"
        head_outline.data.materials.clear()
        head_outline.data.materials.append(outline_mat)
    if face_overlay:
        face_overlay.name = "Base_Face_Overlay"

    return head_sphere, head_outline, face_overlay, skin_mat, outline_mat, metrics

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
    """Creates a watertight smooth revolved mesh around Z from profile_pts=[(r_x, r_y, z), ...]."""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rings = []
    # Bottom pole
    bot_v = bm.verts.new((0.0, 0.0, profile_pts[0][2]))
    for rx, ry, z in profile_pts[1:-1]:
        ring = []
        for i in range(segs_u):
            a = 2.0 * math.pi * i / segs_u
            ring.append(bm.verts.new((rx * math.cos(a), ry * math.sin(a), z)))
        rings.append(ring)
    top_v = bm.verts.new((0.0, 0.0, profile_pts[-1][2]))

    # Bottom cap
    r0 = rings[0]
    for i in range(segs_u):
        bm.faces.new((bot_v, r0[(i + 1) % segs_u], r0[i]))
    # Side quads
    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        for i in range(segs_u):
            ni = (i + 1) % segs_u
            bm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
    # Top cap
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
    """High-loop smooth rubber-hose capsule oriented strictly from p_start to p_end."""
    axis = p_end - p_start
    length = max(axis.length, 1e-4)
    z_dir = axis.normalized()
    ref = Vector((0, 1, 0)) if abs(z_dir.y) < 0.9 else Vector((1, 0, 0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    def to_world(lx, ly, lz):
        return p_start + x_dir * lx + y_dir * ly + z_dir * lz

    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    rings = []

    cap_segs = 5
    bot_v = bm.verts.new(to_world(0, 0, -r_start))
    # Start hemisphere
    for c in range(1, cap_segs):
        phi = -0.5 * math.pi + (0.5 * math.pi) * (c / cap_segs)
        rr = r_start * math.cos(phi)
        zz = r_start * math.sin(phi)
        rings.append([bm.verts.new(to_world(rr * math.cos(2 * math.pi * i / segs_u),
                                            rr * math.sin(2 * math.pi * i / segs_u), zz))
                      for i in range(segs_u)])
    # Smooth tapered cylinder body with high loop count for silky rubber-hose arcs
    for k in range(rings_len + 1):
        t = k / float(rings_len)
        rr = r_start * (1.0 - t) + r_end * t
        zz = length * t
        rings.append([bm.verts.new(to_world(rr * math.cos(2 * math.pi * i / segs_u),
                                            rr * math.sin(2 * math.pi * i / segs_u), zz))
                      for i in range(segs_u)])
    # End hemisphere
    for c in range(1, cap_segs):
        phi = (0.5 * math.pi) * (c / cap_segs)
        rr = r_end * math.cos(phi)
        zz = length + r_end * math.sin(phi)
        rings.append([bm.verts.new(to_world(rr * math.cos(2 * math.pi * i / segs_u),
                                            rr * math.sin(2 * math.pi * i / segs_u), zz))
                      for i in range(segs_u)])
    top_v = bm.verts.new(to_world(0, 0, length + r_end))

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

def make_toon_hand(name, wrist_pos, arm_dir, radius, mat):
    """Clean pure-white rounded toon base hand (symmetric mitten sphere + soft thumb)."""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=14, radius=1.0)
    center = wrist_pos + arm_dir.normalized() * (radius * 0.95)
    for v in bm.verts:
        v.co = Vector((v.co.x * radius * 0.95, v.co.y * radius * 0.85, v.co.z * radius * 1.12)) + center
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

def make_toon_foot(name, ankle_pos, leg_r, mat):
    """Clean pure-white flat-bottomed rounded toon base foot planted strictly at Z=0."""
    me = bpy.data.meshes.new(f"{name}_Mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=22, v_segments=16, radius=1.0)
    fw = leg_r * 1.18
    fl = leg_r * 2.10
    fh = ankle_pos.z * 0.88
    cx = ankle_pos.x
    cy = ankle_pos.y - fl * 0.30  # Toes point toward -Y (front of character)
    for v in bm.verts:
        x = v.co.x * fw + cx
        y = v.co.y * fl + cy
        # Smoothly flatten bottom of sole cleanly at Z=0.0
        z_norm = v.co.z
        if z_norm < 0:
            z = (1.0 + z_norm) * (fh * 0.32)
            z = max(0.0, z * 0.65)
        else:
            z = fh * 0.25 + z_norm * (fh * 0.95)
        v.co = Vector((x, y, max(0.0, z)))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth_shading(me)
    me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj

def build_clean_mannequin_body(metrics, skin_mat, outline_mat):
    """Constructs exact-Hero-proportion cloth-free pure-white body + matched #2B164A outlines."""
    z_pelvis = metrics["z_pelvis"]
    z_chest = metrics["z_chest"]
    z_neck = metrics["z_neck"]
    rx = metrics["torso_rx"]
    ry = metrics["torso_ry"]
    arm_r = metrics["arm_r"]
    leg_r = metrics["leg_r"]
    out_t = metrics["outline_body"]

    body_meshes = []

    # 1) Smooth high-ring Toon Torso (clean bean/pill silhouette matching Hero exact dimensions)
    z0 = z_pelvis - 0.055
    z1 = z_chest + 0.015
    prof = [(0.0, 0.0, z0)]
    n_rings = 22
    for i in range(1, n_rings):
        t = i / float(n_rings)
        z = z0 + (z1 - z0) * t
        # Smooth rounded caps at bottom & top, gently tapered toon torso in middle
        if t < 0.14:
            k = math.sin((t / 0.14) * 0.5 * math.pi)
            sx, sy = rx * 0.95 * k, ry * 0.95 * k
        elif t > 0.86:
            k = math.sin(((1.0 - t) / 0.14) * 0.5 * math.pi)
            sx, sy = rx * 0.96 * k, ry * 0.92 * k
        else:
            u = (t - 0.14) / 0.72
            # Subtle natural chest fullness + clean waist taper (identical Hero toon silhouette)
            taper = 0.95 + 0.06 * math.sin(u * math.pi) + 0.03 * (u - 0.5)
            sx, sy = rx * taper, ry * taper
        prof.append((sx, sy, z))
    prof.append((0.0, 0.0, z1))
    torso = make_lathe_mesh("Base_Torso", prof, segs_u=28, mat=skin_mat)
    body_meshes.extend([torso, create_outline_duplicate(torso, outline_mat, out_t)])

    # 2) Clean Pure-White Neck (tucked inside both torso top & head bottom -> zero gap!)
    neck_r = rx * 0.34
    neck = make_hose_capsule(
        "Base_Neck",
        Vector((0, 0, z_chest - 0.03)),
        Vector((0, 0, z_neck + 0.045)),
        neck_r * 1.05, neck_r * 0.95,
        rings_len=6, segs_u=20, mat=skin_mat
    )
    body_meshes.extend([neck, create_outline_duplicate(neck, outline_mat, out_t * 0.85)])

    # 3) Continuous 24-ring Rubber-Hose Arms + Pure-White Hands (Left & Right)
    for side, sh_k, wr_k, sign in (("L", "sh_l", "wr_l", 1.0), ("R", "sh_r", "wr_r", -1.0)):
        sh = metrics[sh_k].copy()
        wr = metrics[wr_k].copy()
        # Tuck shoulder origin slightly into torso so extreme bends never open a gap
        sh_in = Vector((sh.x - sign * 0.032, sh.y, sh.z))
        arm = make_hose_capsule(
            f"Base_Arm_{side}", sh_in, wr,
            arm_r * 1.02, arm_r * 0.84,
            rings_len=24, segs_u=20, mat=skin_mat
        )
        hand = make_toon_hand(f"Base_Hand_{side}", wr, (wr - sh_in), arm_r * 1.15, skin_mat)
        body_meshes.extend([
            arm, create_outline_duplicate(arm, outline_mat, out_t),
            hand, create_outline_duplicate(hand, outline_mat, out_t * 0.92),
        ])

    # 4) Continuous 24-ring Rubber-Hose Legs + Clean Base Feet (Left & Right)
    for side, hp_k, an_k in (("L", "hp_l", "an_l"), ("R", "hp_r", "an_r")):
        hp = metrics[hp_k].copy()
        an = metrics[an_k].copy()
        hp_in = Vector((hp.x, hp.y, hp.z + 0.035))
        an_in = Vector((an.x, an.y, an.z - 0.015))
        leg = make_hose_capsule(
            f"Base_Leg_{side}", hp_in, an_in,
            leg_r * 1.04, leg_r * 0.82,
            rings_len=24, segs_u=20, mat=skin_mat
        )
        foot = make_toon_foot(f"Base_Foot_{side}", an, leg_r, skin_mat)
        body_meshes.extend([
            leg, create_outline_duplicate(leg, outline_mat, out_t),
            foot, create_outline_duplicate(foot, outline_mat, out_t * 0.95),
        ])

    return body_meshes

def apply_face_texture(face_overlay, face_png_path, label):
    if face_overlay is None:
        return
    img = bpy.data.images.load(face_png_path, check_existing=False)
    img.name = f"Face_{label}_Normal"
    img.pack()

    mat = face_overlay.active_material
    if mat is None:
        mat = bpy.data.materials.new(f"Mat_Face_{label}")
        face_overlay.data.materials.append(mat)
    else:
        mat = mat.copy()
        mat.name = f"Mat_Face_{label}"
        face_overlay.data.materials[0] = mat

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

def build_rubberhose_armature(name, metrics):
    arm_data = bpy.data.armatures.new(f"{name}_ArmatureData")
    arm_data.display_type = 'BBONE'
    arm_obj = bpy.data.objects.new(f"{name}_Rig", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm_data.edit_bones

    def add_bone(bname, head, tail, parent=None, connected=False, deform=True, bbone_segs=4, radius=0.024):
        b = eb.new(bname)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if (b.tail - b.head).length < 0.005:
            b.tail = b.head + Vector((0, 0, 0.05))
        b.roll = 0.0
        if parent:
            b.parent = parent
            b.use_connect = connected
        b.use_deform = deform
        b.bbone_segments = bbone_segs
        b.bbone_x = radius
        b.bbone_z = radius
        return b

    z_pelvis = metrics["z_pelvis"]
    z_chest = metrics["z_chest"]
    z_neck = metrics["z_neck"]
    z_head_top = metrics["z_head_top"]

    root = add_bone("Root", (0, 0, 0), (0, 0, 0.18), deform=False, bbone_segs=1, radius=0.04)
    pelvis = add_bone("Pelvis", (0, 0, z_pelvis - 0.03), (0, 0, z_pelvis + 0.07), parent=root, bbone_segs=2, radius=0.04)

    spine_pts = [
        Vector((0, 0, z_pelvis + 0.07 + (z_chest - (z_pelvis + 0.07)) * (i / 4.0)))
        for i in range(5)
    ]
    prev = pelvis
    for i in range(4):
        bname = f"Spine_0{i+1}" if i < 3 else "Chest"
        prev = add_bone(bname, spine_pts[i], spine_pts[i+1], parent=prev, connected=(i > 0), bbone_segs=4, radius=0.034)
    chest = prev

    neck = add_bone("Neck", (0, 0, z_chest), (0, 0, z_neck), parent=chest, connected=True, bbone_segs=2, radius=0.024)
    add_bone("Head", (0, 0, z_neck), (0, 0, z_head_top), parent=neck, connected=True, bbone_segs=1, radius=0.05)

    for side, sh_k, wr_k, hp_k, an_k in [
        ("L", "sh_l", "wr_l", "hp_l", "an_l"),
        ("R", "sh_r", "wr_r", "hp_r", "an_r"),
    ]:
        sh, wr = metrics[sh_k], metrics[wr_k]
        hp, an = metrics[hp_k], metrics[an_k]

        clav = add_bone(f"Clavicle.{side}", (0, 0, z_chest), sh, parent=chest, connected=False, deform=False, bbone_segs=1, radius=0.02)
        p_prev = clav
        for i in range(6):
            p0 = sh.lerp(wr, i / 6.0)
            p1 = sh.lerp(wr, (i + 1) / 6.0)
            p_prev = add_bone(f"Arm_0{i+1}.{side}", p0, p1, parent=p_prev, connected=(i > 0), bbone_segs=4, radius=0.020)
        hand_dir = (wr - sh).normalized() * 0.11
        add_bone(f"Hand.{side}", wr, wr + hand_dir, parent=p_prev, connected=True, bbone_segs=1, radius=0.026)
        add_bone(f"IK_Hand.{side}", wr, wr + Vector((0, 0, 0.10)), parent=root, deform=False, bbone_segs=1, radius=0.03)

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
    for side in ("L", "R"):
        for i in range(1, 7):
            pb[f"Arm_0{i}.{side}"].ik_stretch = 0.14
        c = pb[f"Arm_06.{side}"].constraints.new('IK')
        c.name = "RubberHose_Arm_IK"
        c.target = arm_obj
        c.subtarget = f"IK_Hand.{side}"
        c.chain_count = 6
        c.use_stretch = True
        c.influence = 0.0  # Flip to 1.0 anytime in Blender for IK hand grabbing

        for i in range(1, 7):
            pb[f"Leg_0{i}.{side}"].ik_stretch = 0.06
        c2 = pb[f"Leg_06.{side}"].constraints.new('IK')
        c2.name = "RubberHose_Leg_IK"
        c2.target = arm_obj
        c2.subtarget = f"IK_Foot.{side}"
        c2.chain_count = 6
        c2.use_stretch = True
        c2.influence = 1.0  # Feet stay grounded during bounce/squash

    bpy.ops.object.mode_set(mode='OBJECT')

    # Add future-character attachment sockets parented directly to Head & Hand bones
    sockets = [
        ("Socket_Hair", "Head", Vector((0, 0, z_head_top))),
        ("Socket_Hat", "Head", Vector((0, 0, z_head_top + 0.01))),
        ("Socket_Glasses", "Head", Vector((0, -metrics["head_r"] * 0.96, metrics["h_center"].z))),
        ("Socket_Hand_L", "Hand.L", metrics["wr_l"] + (metrics["wr_l"] - metrics["sh_l"]).normalized() * 0.06),
        ("Socket_Hand_R", "Hand.R", metrics["wr_r"] + (metrics["wr_r"] - metrics["sh_r"]).normalized() * 0.06),
    ]
    for sname, bname, pos in sockets:
        emp = bpy.data.objects.new(sname, None)
        emp.empty_display_type = 'PLAIN_AXES'
        emp.empty_display_size = 0.06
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

def skin_mannequin(meshes, arm_obj, bone_segs):
    spine_names = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest"]
    neck_names = ["Chest", "Neck", "Head"]
    arm_l_names = ["Chest"] + [f"Arm_0{i}.L" for i in range(1, 7)]
    arm_r_names = ["Chest"] + [f"Arm_0{i}.R" for i in range(1, 7)]
    leg_l_names = ["Pelvis"] + [f"Leg_0{i}.L" for i in range(1, 7)]
    leg_r_names = ["Pelvis"] + [f"Leg_0{i}.R" for i in range(1, 7)]

    for obj in meshes:
        if obj is None or obj.type != 'MESH':
            continue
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

        if n.startswith("Base_Head") or n.startswith("Base_Face"):
            get_vg("Head").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        if n.startswith("Base_Hand_L"):
            get_vg("Hand.L").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
            continue
        if n.startswith("Base_Hand_R"):
            get_vg("Hand.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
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

def create_rubberhose_demo_action(arm_obj):
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 72

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='POSE')
    pb = arm_obj.pose.bones
    for p in pb:
        p.rotation_mode = 'XYZ'

    anim_bones = (
        ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest", "Head"]
        + [f"Arm_0{i}.L" for i in range(1, 7)]
        + [f"Arm_0{i}.R" for i in range(1, 7)]
    )

    def move_world(bname, delta):
        p = pb[bname]
        p.location = p.bone.matrix_local.to_3x3().inverted() @ Vector(delta)

    def reset_pose():
        for p in pb:
            p.location = (0, 0, 0)
            p.rotation_euler = (0, 0, 0)

    def kf(frame):
        for bn in anim_bones:
            pb[bn].keyframe_insert(data_path="location", frame=frame)
            pb[bn].keyframe_insert(data_path="rotation_euler", frame=frame)

    # Frame 1: Clean neutral A-pose
    reset_pose()
    kf(1)

    # Frame 24: Smooth cartoon rubber-hose curve wave
    reset_pose()
    move_world("Pelvis", (0.0, 0.0, -0.05))
    pb["Spine_01"].rotation_euler = (math.radians(3), 0, math.radians(-4))
    pb["Spine_02"].rotation_euler = (math.radians(4), 0, math.radians(-5))
    pb["Spine_03"].rotation_euler = (math.radians(4), 0, math.radians(-4))
    pb["Chest"].rotation_euler = (math.radians(3), math.radians(6), math.radians(-3))
    pb["Head"].rotation_euler = (math.radians(-6), math.radians(-8), math.radians(7))

    pb["Arm_01.L"].rotation_euler = (math.radians(-18), 0, math.radians(38))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-8), 0, math.radians(20))
    pb["Arm_01.R"].rotation_euler = (math.radians(-16), 0, math.radians(-24))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-14), 0, math.radians(-18))
    kf(24)

    # Frame 48: Opposite rubber-hose curve wave
    reset_pose()
    move_world("Pelvis", (0.0, 0.0, -0.05))
    pb["Spine_01"].rotation_euler = (math.radians(-2), 0, math.radians(4))
    pb["Spine_02"].rotation_euler = (math.radians(-3), 0, math.radians(5))
    pb["Spine_03"].rotation_euler = (math.radians(-3), 0, math.radians(4))
    pb["Chest"].rotation_euler = (math.radians(-2), math.radians(-6), math.radians(3))
    pb["Head"].rotation_euler = (math.radians(5), math.radians(8), math.radians(-7))

    pb["Arm_01.R"].rotation_euler = (math.radians(-18), 0, math.radians(-38))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-8), 0, math.radians(-20))
    pb["Arm_01.L"].rotation_euler = (math.radians(-16), 0, math.radians(24))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-14), 0, math.radians(18))
    kf(48)

    # Frame 72: Back to clean neutral
    reset_pose()
    kf(72)

    if arm_obj.animation_data and arm_obj.animation_data.action:
        arm_obj.animation_data.action.name = "RubberHose_Check"
    bpy.ops.object.mode_set(mode='OBJECT')

def build_single_base(hero_glb, face_png, label, out_blend, out_glb):
    head_s, head_o, face_o, skin_mat, outline_mat, metrics = extract_hero_meshes(hero_glb)
    apply_face_texture(face_o, face_png, label)
    body_meshes = build_clean_mannequin_body(metrics, skin_mat, outline_mat)
    all_meshes = [m for m in [head_s, head_o, face_o] if m is not None] + body_meshes

    arm_obj, bone_segs = build_rubberhose_armature(f"{label}_Base", metrics)
    skin_mannequin(all_meshes, arm_obj, bone_segs)
    create_rubberhose_demo_action(arm_obj)

    bpy.context.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)

    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=out_glb,
        export_format='GLB',
        use_selection=True,
        export_animations=True,
        export_skins=True,
        export_def_bones=True,
        export_bake_animation=True,
        export_force_sampling=True,
        export_apply=False,
    )
    slog(f"[BUILT {label.upper()} BASE] {os.path.basename(out_blend)} & {os.path.basename(out_glb)} "
         f"(meshes={len(all_meshes)}, bones={len(arm_obj.data.bones)})")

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
        bg.inputs[0].default_value = (0.76, 0.81, 0.88, 1.0)
        bg.inputs[1].default_value = 1.15

    sun_d = bpy.data.lights.new("Sun", 'SUN')
    sun_d.energy = 2.4
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = (math.radians(48), math.radians(14), math.radians(-26))
    bpy.context.collection.objects.link(sun_o)

    bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 0, 0))
    gmat = bpy.data.materials.new("Floor")
    gmat.use_nodes = True
    gmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.85, 0.87, 0.91, 1.0)
    bpy.context.active_object.data.materials.append(gmat)
    return scene

def append_blend_at(blend_path, offset_x):
    with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
        data_to.objects = data_from.objects
    new_objs = [o for o in data_to.objects if o is not None]
    for o in new_objs:
        bpy.context.collection.objects.link(o)
    rigs = [o for o in new_objs if o.type == 'ARMATURE']
    for r in rigs:
        r.location.x += offset_x
    return rigs

def render_qa_sheets(male_blend, female_blend, full_png, face_png):
    # 1) Full 4-character lineup (Male/Female Neutral + Male/Female Rubber-Hose Bend)
    scene = setup_qa_studio(1600, 900)
    r1 = append_blend_at(male_blend, -1.35)
    r2 = append_blend_at(female_blend, -0.45)
    r3 = append_blend_at(male_blend, 0.45)
    r4 = append_blend_at(female_blend, 1.35)

    scene.frame_set(1)
    bpy.context.view_layer.update()
    for r in r1 + r2:
        if r.animation_data:
            r.animation_data.action = None
    scene.frame_set(24)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("FullCam")
    cam_d.lens = 42
    cam_o = bpy.data.objects.new("FullCam", cam_d)
    cam_o.location = (0.0, -4.55, 1.02)
    cam_o.rotation_euler = (math.radians(87.5), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    scene.render.filepath = full_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(full_png)}")

    # 2) Close-up of Male Base vs Female Base normal faces side-by-side
    scene2 = setup_qa_studio(1280, 720)
    rm = append_blend_at(male_blend, -0.42)
    rf = append_blend_at(female_blend, 0.42)
    scene2.frame_set(1)
    bpy.context.view_layer.update()

    cam2_d = bpy.data.cameras.new("FaceCam")
    cam2_d.lens = 62
    cam2_o = bpy.data.objects.new("FaceCam", cam2_d)
    cam2_o.location = (0.0, -2.05, 1.44)
    cam2_o.rotation_euler = (math.radians(90.0), 0, 0)
    bpy.context.collection.objects.link(cam2_o)
    scene2.camera = cam2_o
    scene2.render.filepath = face_png
    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDER] {os.path.basename(face_png)}")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    hero_glb, face12_glb, factory_glb, out_dir = argv[0], argv[1], argv[2], argv[3]
    os.makedirs(out_dir, exist_ok=True)
    face_work = os.path.join(out_dir, "_faces_extracted")

    male_face, female_face = extract_faces_from_sources(hero_glb, face12_glb, factory_glb, face_work)

    male_blend = os.path.join(out_dir, "male_base_rubberhose_v1.blend")
    male_glb = os.path.join(out_dir, "male_base_rubberhose_v1.glb")
    fem_blend = os.path.join(out_dir, "female_base_rubberhose_v1.blend")
    fem_glb = os.path.join(out_dir, "female_base_rubberhose_v1.glb")
    full_png = os.path.join(out_dir, "universal_bases_qa_sheet.png")
    face_png = os.path.join(out_dir, "universal_bases_faces_closeup.png")

    build_single_base(hero_glb, male_face, "Male", male_blend, male_glb)
    build_single_base(hero_glb, female_face, "Female", fem_blend, fem_glb)
    render_qa_sheets(male_blend, fem_blend, full_png, face_png)

    with open(os.path.join(out_dir, "base_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
