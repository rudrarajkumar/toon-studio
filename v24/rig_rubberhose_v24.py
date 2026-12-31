import bpy
import math
import os
import sys
from mathutils import Vector

SUMMARY_LINES = []
def slog(msg):
    print(msg)
    SUMMARY_LINES.append(msg)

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

def import_glb(filepath):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=filepath)
    imported = [o for o in bpy.data.objects if o not in before]
    return imported

def get_descendant_meshes(obj):
    out = []
    stack = [obj]
    while stack:
        cur = stack.pop()
        if cur.type == 'MESH' and len(cur.data.vertices) > 0:
            out.append(cur)
        stack.extend(cur.children)
    return out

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

def cluster_meshes_by_xy(meshes, radius=0.68):
    """Fallback spatial clustering for multi-character GLBs without separate parent Empties."""
    centers = []
    for o in meshes:
        mn, mx = world_bbox([o])
        centers.append((0.5 * (mn.x + mx.x), 0.5 * (mn.y + mx.y)))
    n = len(meshes)
    visited = [False] * n
    groups = []
    for i in range(n):
        if visited[i]:
            continue
        comp = []
        queue = [i]
        visited[i] = True
        while queue:
            u = queue.pop()
            comp.append(meshes[u])
            ux, uy = centers[u]
            for v in range(n):
                if not visited[v]:
                    vx, vy = centers[v]
                    if math.hypot(ux - vx, uy - vy) <= radius:
                        visited[v] = True
                        queue.append(v)
        groups.append(comp)
    # Keep significant groups (>= 15 meshes)
    sig = [g for g in groups if len(g) >= 15]
    return sig if sig else [meshes]

def find_character_groups(imported):
    """Finds distinct character subtrees inside either single-char or multi-char GLBs."""
    roots = [o for o in imported if o.parent is None]
    # Unwrap single wrapper Empty nodes (e.g., Scene / RootNode)
    candidates = roots
    for _ in range(4):
        mesh_carrying = [o for o in candidates if len(get_descendant_meshes(o)) > 0]
        if len(mesh_carrying) == 1 and mesh_carrying[0].type == 'EMPTY':
            child_mc = [c for c in mesh_carrying[0].children if len(get_descendant_meshes(c)) > 0]
            # Only descend if children look like multiple characters (each >= 18 meshes)
            big_children = [c for c in child_mc if len(get_descendant_meshes(c)) >= 18]
            if len(big_children) >= 2:
                candidates = big_children
                continue
            # Or if a single empty wraps another single empty
            if len(child_mc) == 1 and child_mc[0].type == 'EMPTY':
                candidates = child_mc
                continue
        break

    groups = []
    for c in candidates:
        ms = get_descendant_meshes(c)
        if len(ms) >= 15:
            mn, mx = world_bbox(ms)
            # If this node still spans multiple side-by-side characters (>1.6m wide), split spatially
            if (mx.x - mn.x) > 1.65 or (mx.y - mn.y) > 1.65:
                sub = cluster_meshes_by_xy(ms)
                for idx, sg in enumerate(sub):
                    groups.append((f"{c.name}__cluster_{idx}", sg))
            else:
                groups.append((c.name, ms))

    if not groups:
        all_m = [o for o in imported if o.type == 'MESH' and len(o.data.vertices) > 0]
        mn, mx = world_bbox(all_m)
        if (mx.x - mn.x) > 1.65 or (mx.y - mn.y) > 1.65:
            for idx, sg in enumerate(cluster_meshes_by_xy(all_m)):
                groups.append((f"spatial_char_{idx}", sg))
        else:
            groups.append(("single_char", all_m))
    return groups

def analyze_group(name, meshes):
    mn, mx = world_bbox(meshes)
    h = max(mx.z - mn.z, 1e-4)
    z_top_cut = mn.z + h * 0.55
    n_heads = 0
    has_pink = False
    has_dark_hoodie = False
    has_red = False
    has_lash = False
    for o in meshes:
        if is_outline_mesh(o):
            continue
        oname = o.name.lower()
        if "lash" in oname:
            has_lash = True
        c = get_base_color(o)
        omn, omx = world_bbox([o])
        cz = 0.5 * (omn.z + omx.z)
        if len(o.data.vertices) == 693 or (c and c[0] > 0.88 and c[1] > 0.88 and c[2] > 0.88 and (omx.x - omn.x) > 0.30 and cz > z_top_cut):
            if "face" not in oname:
                n_heads += 1
        if c:
            r, g, b = c
            # Pink / magenta / coral feminine outfit colors
            if r > 0.62 and g < 0.52 and b > 0.25:
                has_pink = True
            # Dark charcoal hoodie
            if r < 0.22 and g < 0.22 and b < 0.26 and (omx.z - omn.z) > 0.15:
                has_dark_hoodie = True
            # Red chest pin / cuff / sneaker accent
            if r > 0.62 and g < 0.24 and b < 0.24:
                has_red = True
    return {
        "name": name,
        "meshes": meshes,
        "count": len(meshes),
        "n_heads": n_heads,
        "has_pink": has_pink,
        "has_dark_hoodie": has_dark_hoodie,
        "has_red": has_red,
        "has_lash": has_lash,
        "cx": 0.5 * (mn.x + mx.x),
        "height": h,
    }

def extract_target_character(imported, is_female=False):
    raw_groups = find_character_groups(imported)
    infos = [analyze_group(name, ms) for name, ms in raw_groups]
    # Sort spatially left-to-right for deterministic indexing
    infos.sort(key=lambda d: (round(d["cx"], 1), d["name"]))

    slog(f"[EXTRACT {'FEMALE' if is_female else 'HERO'}] Found {len(infos)} character group(s):")
    best = None
    best_score = -1e9
    for idx, info in enumerate(infos):
        lname = info["name"].lower()
        score = 0.0
        if not is_female:
            if "hero" in lname or "char_00" in lname:
                score += 50
            if info["has_dark_hoodie"]:
                score += 25
            if info["has_red"]:
                score += 20
            if info["n_heads"] == 1:
                score += 15
            if info["has_pink"]:
                score -= 35
            score -= idx * 0.5
        else:
            if "female" in lname or "lily" in lname or "char_06" in lname:
                score += 65
            if info["has_pink"]:
                score += 40
            if info["n_heads"] == 1:
                score += 30
            elif info["n_heads"] > 1:
                score -= 15
            if info["has_lash"]:
                score += 20
            if info["has_dark_hoodie"] and not info["has_pink"]:
                score -= 25
            # Prefer clean ~75..135 mesh single female over 200+ stacked meshes
            if 65 <= info["count"] <= 140:
                score += 15
            score += idx * 0.2

        slog(f"  [{idx}] {info['name']} | meshes={info['count']} heads={info['n_heads']} "
             f"h={info['height']:.2f}m cx={info['cx']:.2f} pink={info['has_pink']} "
             f"dark={info['has_dark_hoodie']} red={info['has_red']} score={score:.1f}")
        if score > best_score:
            best_score = score
            best = info

    slog(f"  -> SELECTED: {best['name']} (meshes={best['count']}, score={best_score:.1f})")
    keep_set = set(best["meshes"])
    for obj in list(bpy.data.objects):
        if obj.type == 'MESH' and obj not in keep_set:
            bpy.data.objects.remove(obj, do_unlink=True)
    return list(keep_set)

def unparent_and_apply(meshes):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in meshes:
        mw = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = mw
    for obj in list(bpy.data.objects):
        if obj.type == 'EMPTY':
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.ops.object.select_all(action='DESELECT')
    for obj in meshes:
        obj.select_set(True)
    if meshes:
        bpy.context.view_layer.objects.active = meshes[0]
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

def deduplicate_female_if_stacked(meshes):
    heads = [o for o in meshes if len(o.data.vertices) == 693 and not is_outline_mesh(o)]
    if len(heads) <= 1:
        return meshes
    pink_idx = None
    for idx, o in enumerate(meshes):
        c = get_base_color(o)
        if c and c[0] > 0.62 and c[1] < 0.52 and c[2] > 0.25:
            pink_idx = idx
            break
    if pink_idx is None:
        return meshes
    keep = []
    for idx, o in enumerate(meshes):
        if 'face_overlay' in o.name.lower() or idx >= pink_idx:
            keep.append(o)
        else:
            bpy.data.objects.remove(o, do_unlink=True)
    slog(f"[DEDUPE] Removed stacked duplicate meshes; kept {len(keep)} clean female meshes.")
    return keep

def find_head_metrics(meshes):
    mins, maxs = world_bbox(meshes)
    z_cut = mins.z + (maxs.z - mins.z) * 0.55
    head_objs = [o for o in meshes if len(o.data.vertices) == 693 and not is_outline_mesh(o)]
    if not head_objs:
        # Fallback: widest bright white sphere in upper 45% (excluding face_overlay)
        cands = []
        for o in meshes:
            if is_outline_mesh(o) or 'face' in o.name.lower():
                continue
            omn, omx = world_bbox([o])
            c = get_base_color(o)
            if c and c[0] > 0.85 and c[1] > 0.85 and c[2] > 0.85 and (0.5*(omn.z+omx.z)) > z_cut:
                cands.append(((omx.x - omn.x) * (omx.z - omn.z), o))
        if cands:
            cands.sort(key=lambda t: t[0], reverse=True)
            head_objs = [cands[0][1]]
    if not head_objs:
        head_objs = [o for o in meshes if world_bbox([o])[0].z >= z_cut and 'face' not in o.name.lower()]
    hmin, hmax = world_bbox(head_objs)
    return hmin, hmax

def normalize_and_unsquash_character(meshes, is_female=False, hero_ref=None):
    mins, maxs = world_bbox(meshes)
    cx = 0.5 * (mins.x + maxs.x)
    cy = 0.5 * (mins.y + maxs.y)
    for o in meshes:
        o.location.x -= cx
        o.location.y -= cy
        o.location.z -= mins.z
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

    hmin, hmax = find_head_metrics(meshes)
    head_w = max(hmax.x - hmin.x, 1e-4)
    head_h = max(hmax.z - hmin.z, 1e-4)
    head_ratio = head_h / head_w
    z_neck = hmin.z
    body_h = z_neck
    total_h = hmax.z

    if not is_female:
        target_total = 1.74
        s_uni = target_total / max(total_h, 1e-4)
        for o in meshes:
            o.scale *= s_uni
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        hmin2, hmax2 = find_head_metrics(meshes)
        info = {
            "head_w": hmax2.x - hmin2.x,
            "head_h": hmax2.z - hmin2.z,
            "head_ratio": (hmax2.z - hmin2.z) / max(hmax2.x - hmin2.x, 1e-4),
            "z_neck": hmin2.z,
            "z_head_top": hmax2.z,
        }
        slog(f"[HERO REF] head_w={info['head_w']:.3f} head_h={info['head_h']:.3f} "
             f"ratio={info['head_ratio']:.3f} z_neck={info['z_neck']:.3f} z_top={info['z_head_top']:.3f}")
        return info

    target_head_ratio = hero_ref["head_ratio"] if hero_ref else 0.935
    target_head_w = (hero_ref["head_w"] if hero_ref else 0.598) * 0.985
    target_head_h = target_head_w * target_head_ratio
    target_z_neck = (hero_ref["z_neck"] if hero_ref else 1.205) * 0.985

    sx_head = target_head_w / head_w
    sz_head = target_head_h / head_h
    sy_head = sx_head

    sz_body = target_z_neck / max(body_h, 1e-4)
    sx_body = target_head_w / head_w
    sy_body = sx_body

    slog(f"[FEMALE UNSQUASH] Raw head_ratio={head_ratio:.3f} -> Target={target_head_ratio:.3f} | "
         f"Body scale=({sx_body:.3f}, {sy_body:.3f}, {sz_body:.3f}) | "
         f"Head scale=({sx_head:.3f}, {sy_head:.3f}, {sz_head:.3f})")

    head_mid_z = 0.5 * (hmin.z + hmax.z)
    for o in meshes:
        me = o.data
        is_head_group = ('face_overlay' in o.name.lower())
        omin, omax = world_bbox([o])
        if omax.z > head_mid_z and omin.z > z_neck - 0.55:
            if omax.z > hmin.z + 0.12:
                is_head_group = True

        inv_mw = o.matrix_world.inverted()
        for v in me.vertices:
            p = o.matrix_world @ v.co
            if is_head_group:
                nx = p.x * sx_head
                ny = p.y * sy_head
                nz = target_z_neck + (p.z - z_neck) * sz_head
            else:
                nx = p.x * sx_body
                ny = p.y * sy_body
                nz = p.z * sz_body
            v.co = inv_mw @ Vector((nx, ny, nz))
        me.update()

    mins2, maxs2 = world_bbox(meshes)
    for o in meshes:
        o.location.z -= mins2.z
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    fhmin, fhmax = find_head_metrics(meshes)
    slog(f"[FEMALE FIXED] head_w={fhmax.x-fhmin.x:.3f} head_h={fhmax.z-fhmin.z:.3f} "
         f"ratio={(fhmax.z-fhmin.z)/(fhmax.x-fhmin.x):.3f} z_neck={fhmin.z:.3f} z_top={fhmax.z:.3f}")
    return {
        "head_w": fhmax.x - fhmin.x,
        "head_h": fhmax.z - fhmin.z,
        "z_neck": fhmin.z,
        "z_head_top": fhmax.z,
    }

def detect_limb_anchors(meshes, z_neck):
    arm_l_pts, arm_r_pts = [], []
    leg_l_pts, leg_r_pts = [], []
    for o in meshes:
        omin, omax = world_bbox([o])
        cx = 0.5 * (omin.x + omax.x)
        h = omax.z - omin.z
        if abs(cx) > 0.14 and h > 0.25 and omax.z < z_neck + 0.05 and omin.z > 0.40:
            if cx > 0:
                arm_l_pts.append((omin, omax, o))
            else:
                arm_r_pts.append((omin, omax, o))
        elif 0.03 < abs(cx) < 0.16 and h > 0.30 and omin.z < 0.30 and omax.z < 0.90:
            if cx > 0:
                leg_l_pts.append((omin, omax, o))
            else:
                leg_r_pts.append((omin, omax, o))

    def get_ends(candidates, default_top, default_bot):
        if not candidates:
            return Vector(default_top), Vector(default_bot)
        cand = sorted(candidates, key=lambda t: len(t[2].data.vertices))[0][2]
        verts = [cand.matrix_world @ v.co for v in cand.data.vertices]
        z_hi = max(v.z for v in verts)
        z_lo = min(v.z for v in verts)
        top_v = [v for v in verts if v.z >= z_hi - 0.05]
        bot_v = [v for v in verts if v.z <= z_lo + 0.05]
        p_top = sum(top_v, Vector((0, 0, 0))) / max(len(top_v), 1)
        p_bot = sum(bot_v, Vector((0, 0, 0))) / max(len(bot_v), 1)
        return p_top, p_bot

    sh_l, wr_l = get_ends(arm_l_pts, (0.21, 0.0, 1.12), (0.28, -0.05, 0.69))
    sh_r, wr_r = get_ends(arm_r_pts, (-0.21, 0.0, 1.12), (-0.28, -0.05, 0.69))
    hp_l, an_l = get_ends(leg_l_pts, (0.09, 0.0, 0.69), (0.09, -0.02, 0.13))
    hp_r, an_r = get_ends(leg_r_pts, (-0.09, 0.0, 0.69), (-0.09, -0.02, 0.13))
    return {
        "sh_l": sh_l, "wr_l": wr_l,
        "sh_r": sh_r, "wr_r": wr_r,
        "hp_l": hp_l, "an_l": an_l,
        "hp_r": hp_r, "an_r": an_r,
    }

def subdivide_deform_tubes(meshes, anchors, z_neck):
    for o in meshes:
        vc = len(o.data.vertices)
        omin, omax = world_bbox([o])
        h = omax.z - omin.z
        if (vc in (236, 327, 1080, 1204)) or (h > 0.30 and omax.z < z_neck + 0.05):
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

def build_rubberhose_armature(name, anchors, z_neck, z_head_top):
    arm_data = bpy.data.armatures.new(f"{name}_ArmatureData")
    arm_data.display_type = 'BBONE'
    arm_obj = bpy.data.objects.new(f"{name}_Rig", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm_data.edit_bones

    def add_bone(bname, head, tail, parent=None, connected=False, deform=True, bbone_segs=4, radius=0.025):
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

    z_pelvis = max(anchors["hp_l"].z, anchors["hp_r"].z)
    z_chest = max(anchors["sh_l"].z, anchors["sh_r"].z)

    root = add_bone("Root", (0, 0, 0), (0, 0, 0.18), deform=False, bbone_segs=1, radius=0.04)
    pelvis = add_bone("Pelvis", (0, 0, z_pelvis - 0.02), (0, 0, z_pelvis + 0.08), parent=root, bbone_segs=2, radius=0.04)

    spine_pts = [
        Vector((0, 0, z_pelvis + 0.08 + (z_chest - (z_pelvis + 0.08)) * (i / 4.0)))
        for i in range(5)
    ]
    prev = pelvis
    spine_bones = []
    for i in range(4):
        bname = f"Spine_0{i+1}" if i < 3 else "Chest"
        b = add_bone(bname, spine_pts[i], spine_pts[i+1], parent=prev, connected=(i > 0), bbone_segs=4, radius=0.035)
        spine_bones.append(b)
        prev = b
    chest = spine_bones[-1]

    neck = add_bone("Neck", (0, 0, z_chest), (0, 0, z_neck), parent=chest, connected=True, bbone_segs=2, radius=0.025)
    add_bone("Head", (0, 0, z_neck), (0, 0, z_head_top), parent=neck, connected=True, bbone_segs=1, radius=0.05)

    for side, sh_k, wr_k, hp_k, an_k in [
        ("L", "sh_l", "wr_l", "hp_l", "an_l"),
        ("R", "sh_r", "wr_r", "hp_r", "an_r"),
    ]:
        sh, wr = anchors[sh_k], anchors[wr_k]
        hp, an = anchors[hp_k], anchors[an_k]

        clav = add_bone(f"Clavicle.{side}", (0, 0, z_chest), sh, parent=chest, connected=False, deform=False, bbone_segs=1, radius=0.02)
        arm_chain = []
        p_prev = clav
        for i in range(6):
            p0 = sh.lerp(wr, i / 6.0)
            p1 = sh.lerp(wr, (i + 1) / 6.0)
            b = add_bone(f"Arm_0{i+1}.{side}", p0, p1, parent=p_prev, connected=(i > 0), bbone_segs=4, radius=0.022)
            arm_chain.append(b)
            p_prev = b
        hand_dir = (wr - sh).normalized() * 0.11
        add_bone(f"Hand.{side}", wr, wr + hand_dir, parent=arm_chain[-1], connected=True, bbone_segs=1, radius=0.028)
        add_bone(f"IK_Hand.{side}", wr, wr + Vector((0, 0, 0.10)), parent=root, deform=False, bbone_segs=1, radius=0.03)

        leg_chain = []
        p_prev = pelvis
        for i in range(6):
            p0 = hp.lerp(an, i / 6.0)
            p1 = hp.lerp(an, (i + 1) / 6.0)
            b = add_bone(f"Leg_0{i+1}.{side}", p0, p1, parent=p_prev, connected=(i > 0), bbone_segs=4, radius=0.024)
            leg_chain.append(b)
            p_prev = b
        add_bone(f"Foot.{side}", an, an + Vector((0, -0.15, -0.05)), parent=leg_chain[-1], connected=True, bbone_segs=1, radius=0.03)
        add_bone(f"IK_Foot.{side}", an, an + Vector((0, 0, 0.10)), parent=root, deform=False, bbone_segs=1, radius=0.035)

    bone_segs = {}
    for b in eb:
        if b.use_deform:
            bone_segs[b.name] = (b.head.copy(), b.tail.copy())

    bpy.ops.object.mode_set(mode='POSE')
    pb = arm_obj.pose.bones
    for side in ("L", "R"):
        for i in range(1, 7):
            pb[f"Arm_0{i}.{side}"].ik_stretch = 0.12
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
    return arm_obj, bone_segs

def dist_to_segment(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-8:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    proj = a + ab * t
    return (p - proj).length

def assign_rubberhose_weights(meshes, arm_obj, bone_segs, anchors, z_neck):
    z_pelvis = max(anchors["hp_l"].z, anchors["hp_r"].z)
    z_chest = max(anchors["sh_l"].z, anchors["sh_r"].z)
    z_an = max(anchors["an_l"].z, anchors["an_r"].z)
    z_wr = max(anchors["wr_l"].z, anchors["wr_r"].z)

    spine_names = ["Pelvis", "Spine_01", "Spine_02", "Spine_03", "Chest"]
    arm_l_names = ["Chest"] + [f"Arm_0{i}.L" for i in range(1, 7)]
    arm_r_names = ["Chest"] + [f"Arm_0{i}.R" for i in range(1, 7)]
    leg_l_names = ["Pelvis"] + [f"Leg_0{i}.L" for i in range(1, 7)]
    leg_r_names = ["Pelvis"] + [f"Leg_0{i}.R" for i in range(1, 7)]

    for obj in meshes:
        obj.vertex_groups.clear()
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", 'ARMATURE')
        mod.object = arm_obj
        mod.use_deform_preserve_volume = True

        omin, omax = world_bbox([obj])
        cx = 0.5 * (omin.x + omax.x)
        lname = obj.name.lower()

        zone = "TORSO"
        if "face_overlay" in lname or (omax.z > z_neck + 0.16):
            zone = "HEAD"
        elif omax.z < z_an + 0.09:
            zone = "FOOT_L" if cx >= 0 else "FOOT_R"
        elif abs(cx) > 0.17 and omax.z < z_wr + 0.09:
            zone = "HAND_L" if cx >= 0 else "HAND_R"
        elif abs(cx) > 0.145 and omin.z > 0.40 and omax.z <= z_neck + 0.05:
            zone = "ARM_L" if cx >= 0 else "ARM_R"
        elif 0.03 < abs(cx) < 0.165 and omin.z < z_pelvis - 0.12 and omax.z < z_pelvis + 0.15:
            zone = "LEG_L" if cx >= 0 else "LEG_R"
        elif omin.z >= z_chest - 0.06 and omax.z <= z_neck + 0.12:
            zone = "CHEST_RIGID"

        vgroups = {}
        def get_vg(bname):
            if bname not in vgroups:
                vgroups[bname] = obj.vertex_groups.new(name=bname)
            return vgroups[bname]

        mw = obj.matrix_world
        if zone == "HEAD":
            get_vg("Head").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
        elif zone == "CHEST_RIGID":
            get_vg("Chest").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
        elif zone == "HAND_L":
            get_vg("Hand.L").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
        elif zone == "HAND_R":
            get_vg("Hand.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
        elif zone == "FOOT_L":
            get_vg("Foot.L").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
        elif zone == "FOOT_R":
            get_vg("Foot.R").add([v.index for v in obj.data.vertices], 1.0, 'REPLACE')
        else:
            if zone == "ARM_L":
                cand_bones, sigma = arm_l_names, 0.055
            elif zone == "ARM_R":
                cand_bones, sigma = arm_r_names, 0.055
            elif zone == "LEG_L":
                cand_bones, sigma = leg_l_names, 0.065
            elif zone == "LEG_R":
                cand_bones, sigma = leg_r_names, 0.065
            else:
                cand_bones, sigma = spine_names, 0.095

            for v in obj.data.vertices:
                p = mw @ v.co
                weights = []
                for bname in cand_bones:
                    a, b = bone_segs[bname]
                    d = dist_to_segment(p, a, b)
                    w = math.exp(-(d * d) / (2.0 * sigma * sigma))
                    weights.append((bname, w))
                weights.sort(key=lambda x: x[1], reverse=True)
                top4 = weights[:4]
                total = sum(w for _, w in top4)
                if total < 1e-8:
                    get_vg(cand_bones[0]).add([v.index], 1.0, 'REPLACE')
                else:
                    for bname, w in top4:
                        nw = w / total
                        if nw > 0.001:
                            get_vg(bname).add([v.index], nw, 'REPLACE')

def create_rubberhose_test_action(arm_obj):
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

    def move_world(bname, world_delta):
        p = pb[bname]
        p.location = p.bone.matrix_local.to_3x3().inverted() @ Vector(world_delta)

    def kf_all(frame):
        for bname in anim_bones:
            if bname in pb:
                pb[bname].keyframe_insert(data_path="location", frame=frame)
                pb[bname].keyframe_insert(data_path="rotation_euler", frame=frame)

    def reset_pose():
        for p in pb:
            p.location = (0, 0, 0)
            p.rotation_euler = (0, 0, 0)

    reset_pose()
    kf_all(1)

    reset_pose()
    move_world("Pelvis", (0.0, 0.0, -0.05))
    pb["Spine_01"].rotation_euler = (math.radians(3), 0, math.radians(-4))
    pb["Spine_02"].rotation_euler = (math.radians(4), 0, math.radians(-5))
    pb["Spine_03"].rotation_euler = (math.radians(4), 0, math.radians(-4))
    pb["Chest"].rotation_euler = (math.radians(3), math.radians(6), math.radians(-3))
    pb["Head"].rotation_euler = (math.radians(-6), math.radians(-8), math.radians(7))

    pb["Arm_01.L"].rotation_euler = (math.radians(-20), 0, math.radians(38))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-8), 0, math.radians(20))

    pb["Arm_01.R"].rotation_euler = (math.radians(-18), 0, math.radians(-24))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-14), 0, math.radians(-18))
    kf_all(24)

    reset_pose()
    move_world("Pelvis", (0.0, 0.0, -0.05))
    pb["Spine_01"].rotation_euler = (math.radians(-2), 0, math.radians(4))
    pb["Spine_02"].rotation_euler = (math.radians(-3), 0, math.radians(5))
    pb["Spine_03"].rotation_euler = (math.radians(-3), 0, math.radians(4))
    pb["Chest"].rotation_euler = (math.radians(-2), math.radians(-6), math.radians(3))
    pb["Head"].rotation_euler = (math.radians(5), math.radians(8), math.radians(-7))

    pb["Arm_01.R"].rotation_euler = (math.radians(-20), 0, math.radians(-38))
    for i in range(2, 7):
        pb[f"Arm_0{i}.R"].rotation_euler = (math.radians(-8), 0, math.radians(-20))

    pb["Arm_01.L"].rotation_euler = (math.radians(-18), 0, math.radians(24))
    for i in range(2, 7):
        pb[f"Arm_0{i}.L"].rotation_euler = (math.radians(-14), 0, math.radians(18))
    kf_all(48)

    reset_pose()
    kf_all(72)

    if arm_obj.animation_data and arm_obj.animation_data.action:
        arm_obj.animation_data.action.name = "RubberHose_Check"
    bpy.ops.object.mode_set(mode='OBJECT')

def process_character(glb_in, blend_out, glb_out, char_name, is_female=False, hero_ref=None):
    clear_scene()
    imported = import_glb(glb_in)
    meshes = extract_target_character(imported, is_female=is_female)
    if is_female:
        meshes = deduplicate_female_if_stacked(meshes)
    unparent_and_apply(meshes)
    ref_info = normalize_and_unsquash_character(meshes, is_female=is_female, hero_ref=hero_ref)
    anchors = detect_limb_anchors(meshes, ref_info["z_neck"])
    subdivide_deform_tubes(meshes, anchors, ref_info["z_neck"])
    arm_obj, bone_segs = build_rubberhose_armature(char_name, anchors, ref_info["z_neck"], ref_info["z_head_top"])
    assign_rubberhose_weights(meshes, arm_obj, bone_segs, anchors, ref_info["z_neck"])
    create_rubberhose_test_action(arm_obj)

    bpy.context.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=blend_out)

    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=glb_out,
        export_format='GLB',
        use_selection=True,
        export_animations=True,
        export_skins=True,
        export_def_bones=True,
        export_bake_animation=True,
        export_force_sampling=True,
        export_apply=False,
    )
    slog(f"[EXPORTED] {os.path.basename(blend_out)} & {os.path.basename(glb_out)}")
    return ref_info

def render_qa_sheet(hero_blend, female_blend, out_png):
    clear_scene()
    scene = bpy.context.scene
    for eng in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT', 'BLENDER_WORKBENCH'):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            pass
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.filepath = out_png
    scene.view_settings.view_transform = 'Standard'

    world = bpy.data.worlds.new("QAWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.78, 0.82, 0.88, 1.0)
        bg.inputs[1].default_value = 1.1

    sun_d = bpy.data.lights.new("Sun", 'SUN')
    sun_d.energy = 2.6
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = (math.radians(50), math.radians(15), math.radians(-30))
    bpy.context.collection.objects.link(sun_o)

    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0))
    gmat = bpy.data.materials.new("Floor")
    gmat.use_nodes = True
    gmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.86, 0.88, 0.92, 1.0)
    bpy.context.active_object.data.materials.append(gmat)

    def append_rig_at(blend_path, offset_x):
        with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
            data_to.objects = data_from.objects
        new_objs = [o for o in data_to.objects if o is not None]
        for o in new_objs:
            bpy.context.collection.objects.link(o)
        rigs = [o for o in new_objs if o.type == 'ARMATURE']
        for r in rigs:
            r.location.x += offset_x
        return rigs

    r1 = append_rig_at(hero_blend, -1.40)
    r2 = append_rig_at(female_blend, -0.50)
    r3 = append_rig_at(hero_blend, 0.50)
    r4 = append_rig_at(female_blend, 1.40)

    scene.frame_set(1)
    bpy.context.view_layer.update()
    for r in r1 + r2:
        if r.animation_data:
            r.animation_data.action = None

    scene.frame_set(24)
    bpy.context.view_layer.update()

    cam_d = bpy.data.cameras.new("QACam")
    cam_d.lens = 42
    cam_o = bpy.data.objects.new("QACam", cam_d)
    cam_o.location = (0.0, -4.6, 1.05)
    cam_o.rotation_euler = (math.radians(87), 0, 0)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    bpy.ops.render.render(write_still=True)
    slog(f"[QA RENDERED] {os.path.basename(out_png)}")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    hero_in, female_in, out_dir = argv[0], argv[1], argv[2]
    os.makedirs(out_dir, exist_ok=True)

    hero_blend = os.path.join(out_dir, "hero_rubberhose_v1.blend")
    hero_glb = os.path.join(out_dir, "hero_rubberhose_v1.glb")
    fem_blend = os.path.join(out_dir, "female_rubberhose_v1.blend")
    fem_glb = os.path.join(out_dir, "female_rubberhose_v1.glb")
    qa_png = os.path.join(out_dir, "rubberhose_qa_sheet.png")

    hero_ref = process_character(hero_in, hero_blend, hero_glb, "Hero", is_female=False)
    process_character(female_in, fem_blend, fem_glb, "Female", is_female=True, hero_ref=hero_ref)
    render_qa_sheet(hero_blend, fem_blend, qa_png)

    with open(os.path.join(out_dir, "rig_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY_LINES) + "\n")

if __name__ == "__main__":
    main()
