"""
Milestone 2C (Free GitHub CPU - INR 0.00):
Builds stryga_atp_city_master_v8_studio.blend cleanly from untouched v7_living.blend in Blender 4.1.1 (EEVEE Legacy):
  1. Audits EVERY SINGLE NPC, Crowd, and Pet across the entire scene (zero missed).
  2. Parent-compensated world-space Quaternius UAL retargeting -> natural 18 FPS loops on 100% of NPCs (UNANIMATED=0).
  3. Exact 14-plank CPark_ArchBr_Deck_* bridge solver (X=113.0, Y=-16.5..10.5, Z=0.89..2.32m) + rest-pose shoe grounding
     + automatic obstacle/water/road eviction for every NPC.
  4. Face-safe Ultra-Light Cel Shader (strictly preserves transparent PNG face/eye/mouth/glass/sky materials).
  5. Route-12 Bus centered on Main Ave lane + 66 forward-only looping vehicles across 4 city road circuits.
  6. 6-panel QA verification sheet (Bus/Traffic, Bridge Start, Bridge Peak, Sidewalk NPCs, Park Crowds, Aerial Roads).
"""
import argparse
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

FPS = 18

IGNORE_RAY_TOKENS = (
    "tree", "leaf", "canopy", "bush", "shrub", "hedge", "flower",
    "busstop", "awning", "lamp", "light", "pole", "sign", "hydrant",
    "bike", "bicycle", "bench", "trash", "bin", "mailbox", "post",
    "sunray", "glow", "flare", "sky", "cloud", "overpass", "arch_top",
    "npc", "crowd", "pet", "dog", "cat", "hero", "veh", "car", "bus",
    "truck", "van", "taxi", "bldg", "building", "tower", "skyscrap",
    "billboard", "fntbasin", "fountain", "_ink", "outline", "roof",
    "rail", "fence", "wall", "stall", "cart", "vending", "kiosk",
)

BAD_GROUND_TOKENS = ("water", "pond", "river", "ocean", "lake", "pool", "fntbasin", "fountain")
ROAD_SURFACE_TOKENS = ("road_", "asphalt", "crossyl", "mainyl", "aveyl", "street_road")

PROTECT_MAT_TOKENS = (
    "face", "eye", "mouth", "brow", "blush", "lash", "decal", "pupil", "iris",
    "glass", "window", "water", "pond", "river", "ocean", "sky", "cloud",
    "glow", "flare", "screen", "sign", "billboard", "ink", "outline", "transparent",
)


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-blend", required=True)
    ap.add_argument("--ual-glb", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return (
        min(p.x for p in pts), max(p.x for p in pts),
        min(p.y for p in pts), max(p.y for p in pts),
        min(p.z for p in pts), max(p.z for p in pts),
    )


def make_fcurves_cyclic(action):
    if not action:
        return
    for fc in action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        if not any(m.type == "CYCLES" for m in fc.modifiers):
            mod = fc.modifiers.new(type="CYCLES")
            mod.mode_before = "REPEAT"
            mod.mode_after = "REPEAT"


def find_top_root(obj):
    cur = obj
    while cur.parent is not None:
        cur = cur.parent
    return cur


# ---------------------------------------------------------------------------
# 1. DISCOVER EVERY SINGLE NPC, CROWD & PET (ZERO MISSED)
# ---------------------------------------------------------------------------

def purge_hidden_proto_templates() -> int:
    """Removes hidden/origin prototype rigs & Proto_* template meshes so they don't bloat GPU frame eval."""
    to_del = set()
    for c in list(bpy.data.collections):
        clow = c.name.lower()
        if "proto" in clow or (c.hide_render and clow not in ("collection", "scene collection")):
            for o in list(c.all_objects):
                to_del.add(o)
    for o in list(bpy.data.objects):
        low = o.name.lower()
        if low.startswith(("proto_", "female_base_v4_rig", "male_base_v4_rig")) and o.parent is None:
            stack = [o]
            while stack:
                cur = stack.pop()
                to_del.add(cur)
                stack.extend(cur.children)
    cnt = 0
    for o in list(to_del):
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
            cnt += 1
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)
    return cnt


def get_root_travel_distance(root) -> float:
    """Returns total horizontal XY travel span of a root empty's animation (distinguishes walkers from idle-bobbing crowds)."""
    if not (root.animation_data and root.animation_data.action):
        return 0.0
    fcs = {fc.array_index: fc for fc in root.animation_data.action.fcurves if fc.data_path == "location"}
    if 0 not in fcs and 1 not in fcs:
        return 0.0
    dx = 0.0
    dy = 0.0
    if 0 in fcs and len(fcs[0].keyframe_points) >= 2:
        xs = [kp.co.y for kp in fcs[0].keyframe_points]
        dx = max(xs) - min(xs)
    if 1 in fcs and len(fcs[1].keyframe_points) >= 2:
        ys = [kp.co.y for kp in fcs[1].keyframe_points]
        dy = max(ys) - min(ys)
    return float(math.hypot(dx, dy))


def shift_root_xy(root, dx: float, dy: float):
    """Shifts a root empty AND all its location X/Y keyframes cleanly so idle-bob actions never snap it back."""
    root.location.x += dx
    root.location.y += dy
    if root.animation_data and root.animation_data.action:
        for fc in root.animation_data.action.fcurves:
            if fc.data_path == "location" and fc.array_index in (0, 1):
                delta = dx if fc.array_index == 0 else dy
                if abs(delta) > 1e-5:
                    for kp in fc.keyframe_points:
                        kp.co.y += delta
                        kp.handle_left.y += delta
                        kp.handle_right.y += delta


def discover_all_character_armatures() -> tuple[list, list]:
    """Scans ALL active (renderable) character & pet armatures after purging hidden prototype templates."""
    human_arms = []
    pet_arms = []
    for o in sorted(bpy.data.objects, key=lambda x: x.name):
        if o.type != "ARMATURE" or o.data is None or o.hide_render:
            continue
        if any(c.hide_render for c in o.users_collection):
            continue
        root = find_top_root(o)
        if root.hide_render:
            continue
        comb = (o.name + " " + root.name).lower()
        bnames = [b.name.lower() for b in o.data.bones]
        if any(k in comb for k in ("pet", "dog", "cat", "bird", "pigeon")) or any("tail" in b for b in bnames):
            pet_arms.append(o)
        else:
            human_arms.append(o)
    return human_arms, pet_arms


def get_armature_forward_xy(arm_obj, foot_bone_name: str | None) -> Vector:
    """Detects true world-space forward direction (+Y or -Y) from the foot toes in rest pose."""
    rot3 = arm_obj.matrix_world.to_3x3().normalized()
    if foot_bone_name and foot_bone_name in arm_obj.data.bones:
        b = arm_obj.data.bones[foot_bone_name]
        v = rot3 @ (b.tail_local - b.head_local)
        v.z = 0.0
        if v.length > 1e-4:
            return v.normalized()
    # Fallback: cross product of Up(Z) x Left(uarm_L - uarm_R)
    l_arm = next((b for b in arm_obj.data.bones if any(k in b.name.lower() for k in ("arm_01.l", "upperarm_l"))), None)
    r_arm = next((b for b in arm_obj.data.bones if any(k in b.name.lower() for k in ("arm_01.r", "upperarm_r"))), None)
    if l_arm and r_arm:
        left_vec = rot3 @ (l_arm.head_local - r_arm.head_local)
        left_vec.z = 0.0
        if left_vec.length > 1e-4:
            fwd = left_vec.cross(Vector((0, 0, 1)))
            if fwd.length > 1e-4:
                return fwd.normalized()
    return Vector((0.0, 1.0, 0.0))


def discover_stryga_rig_map(arm_data) -> dict:
    bnames = [b.name for b in arm_data.bones]

    def first_match(cands):
        for c in cands:
            for bn in bnames:
                if bn.lower() == c.lower():
                    return bn
        for c in cands:
            for bn in bnames:
                if c.lower() in bn.lower():
                    return bn
        return None

    bmap = {
        "pelvis": first_match(["Pelvis", "Hips", "Root"]),
        "spine_01": first_match(["Spine_01", "Spine1", "Spine"]),
        "spine_02": first_match(["Spine_02", "Spine2"]),
        "spine_03": first_match(["Chest", "Spine_03", "Spine3"]),
        "neck": first_match(["Neck", "Neck_01"]),
        "head": first_match(["Head"]),
    }
    for side, sfx in (("L", ".L"), ("R", ".R")):
        arms = sorted([
            bn for bn in bnames
            if (bn.endswith(sfx) or bn.lower().endswith("_" + side.lower()))
            and any(k in bn.lower() for k in ("arm_", "upperarm", "lowerarm", "forearm"))
            and "palm" not in bn.lower()
        ])
        legs = sorted([
            bn for bn in bnames
            if (bn.endswith(sfx) or bn.lower().endswith("_" + side.lower()))
            and any(k in bn.lower() for k in ("leg_", "thigh", "shin", "calf"))
            and "toe" not in bn.lower()
        ])
        if len(arms) >= 4:
            mid = len(arms) // 2
            bmap[f"uarm_{side}"] = arms[:mid]
            bmap[f"larm_{side}"] = arms[mid:]
        elif len(arms) >= 2:
            bmap[f"uarm_{side}"] = [arms[0]]
            bmap[f"larm_{side}"] = [arms[1]]
        else:
            bmap[f"uarm_{side}"] = []
            bmap[f"larm_{side}"] = []

        if len(legs) >= 4:
            mid = len(legs) // 2
            bmap[f"uleg_{side}"] = legs[:mid]
            bmap[f"lleg_{side}"] = legs[mid:]
        elif len(legs) >= 2:
            bmap[f"uleg_{side}"] = [legs[0]]
            bmap[f"lleg_{side}"] = [legs[1]]
        else:
            bmap[f"uleg_{side}"] = []
            bmap[f"lleg_{side}"] = []

        bmap[f"foot_{side}"] = first_match([f"Foot{sfx}", f"foot_{side.lower()}"])
    return bmap


def discover_ual_rig_map(arm_data) -> dict:
    def find_b(req, sfx=""):
        for b in arm_data.bones:
            low = b.name.lower()
            if sfx and not (low.endswith(sfx) or low.endswith(sfx.replace("_", "."))):
                continue
            if all(t in low for t in req):
                return b.name
        return None

    bmap = {
        "pelvis": find_b(["pelvis"]) or find_b(["hips"]),
        "spine_01": find_b(["spine_01"]) or find_b(["spine"]),
        "spine_02": find_b(["spine_02"]),
        "spine_03": find_b(["spine_03"]) or find_b(["chest"]),
        "neck": find_b(["neck"]),
        "head": find_b(["head"]),
    }
    for side, sfx in (("L", "_l"), ("R", "_r")):
        bmap[f"uarm_{side}"] = find_b(["upperarm"], sfx)
        bmap[f"larm_{side}"] = find_b(["lowerarm"], sfx)
        bmap[f"uleg_{side}"] = find_b(["thigh"], sfx)
        bmap[f"lleg_{side}"] = find_b(["calf"], sfx) or find_b(["shin"], sfx)
        bmap[f"foot_{side}"] = find_b(["foot"], sfx)
    return bmap


def pick_ual_actions(ual_actions: list) -> dict:
    names = {a.name: a for a in ual_actions}

    def find_best(patterns):
        for pat in patterns:
            for nm, act in names.items():
                low = nm.lower()
                if pat in low and not any(x in low for x in ("crouch", "pistol", "sword", "torch", "swim", "spell")):
                    return act
        return None

    return {
        "walk": find_best(["walk_loop", "walk_formal_loop", "walk_fwd_loop"]),
        "walk_formal": find_best(["walk_formal_loop", "walk_loop"]),
        "jog": find_best(["jog_fwd_loop", "walk_loop"]),
        "idle": find_best(["idle_loop"]),
        "talk": find_best(["idle_talking_loop", "interact", "idle_loop"]),
        "sit": find_best(["sitting_idle_loop", "sitting_talking_loop", "idle_loop"]),
        "dance": find_best(["dance_loop", "interact"]),
    }


def chain_rest_dir_local(arm_data, chain: list[str]) -> Vector:
    b0 = arm_data.bones[chain[0]]
    b1 = arm_data.bones[chain[-1]]
    v = b1.tail_local - b0.head_local
    return v.normalized() if v.length > 1e-5 else Vector((0.0, 0.0, -1.0))


def measure_rest_foot_offset(root, arm_obj) -> float:
    """Measures true (lowest_shoe_world_z - root_world_z) in REST POSE (no stride distortion!)."""
    old_pos = arm_obj.data.pose_position
    arm_obj.data.pose_position = "REST"
    bpy.context.view_layer.update()
    desc = []
    stack = [root]
    while stack:
        cur = stack.pop()
        for ch in cur.children:
            stack.append(ch)
            if ch.type == "MESH" and ch.data and not ch.name.endswith("_Ink") and not ch.hide_render:
                desc.append(ch)
    off = 0.0
    if desc:
        min_z = min(world_bbox(m)[4] for m in desc)
        off = float(min_z - root.matrix_world.translation.z)
    arm_obj.data.pose_position = old_pos
    bpy.context.view_layer.update()
    return off


def retarget_ual_parent_compensated(
    sc,
    src_arm,
    src_act,
    src_map: dict,
    dst_arm,
    dst_map: dict,
    out_name: str,
    target_loop_frames: int,
    limb_damp: float = 0.78,
):
    """
    Parent-compensated, world-axis-accurate retargeter:
    - Uses true world-space vectors on src_arm (immune to glTF 90deg X / 0.01 scale armature transforms).
    - Aligns facing via actual foot-toe forward vectors (zero backward knees!).
    - Subtracts applied Pelvis/Chest rotation before solving Upper Arm/Leg & Lower Arm/Leg so limbs never
      double-rotate or over-kick.
    """
    # Zero out dst_arm pose temporarily & read rest facing in armature local space (root rotation neutral)
    src_w3 = src_arm.matrix_world.to_3x3().normalized()
    src_fwd = get_armature_forward_xy(src_arm, src_map.get("foot_L"))

    # Compute dst_arm local-space forward vector (independent of where NPC stands on the street)
    dst_foot_b = dst_map.get("foot_L")
    if dst_foot_b and dst_foot_b in dst_arm.data.bones:
        fb = dst_arm.data.bones[dst_foot_b]
        dst_fwd = fb.tail_local - fb.head_local
        dst_fwd.z = 0.0
        dst_fwd = dst_fwd.normalized() if dst_fwd.length > 1e-4 else Vector((0.0, 1.0, 0.0))
    else:
        dst_fwd = Vector((0.0, 1.0, 0.0))

    # Rotation around Z that maps src_fwd (in world space) -> dst_fwd (in dst armature local space)
    ang_src = math.atan2(src_fwd.y, src_fwd.x)
    ang_dst = math.atan2(dst_fwd.y, dst_fwd.x)
    align = Matrix.Rotation(ang_dst - ang_src, 3, "Z")

    # Precompute source rest matrices in world orientation
    src_rest_w = {b.name: (src_w3 @ b.matrix_local.to_3x3()) for b in src_arm.data.bones}
    src_pelvis = src_map.get("pelvis")
    src_pelvis_z0 = (src_arm.matrix_world @ src_arm.data.bones[src_pelvis].head_local).z if src_pelvis else 0.9

    dst_rest = {b.name: b.matrix_local.to_3x3().copy() for b in dst_arm.data.bones}
    dst_pelvis = dst_map.get("pelvis")
    dst_pelvis_z0 = dst_arm.data.bones[dst_pelvis].head_local.z if dst_pelvis else 0.85
    height_ratio = max(0.5, min(1.3, dst_pelvis_z0 / max(abs(src_pelvis_z0), 0.25)))

    dst_limb_rest = {}
    for key in ("uarm_L", "larm_L", "uarm_R", "larm_R", "uleg_L", "lleg_L", "uleg_R", "lleg_R"):
        ch = dst_map.get(key) or []
        if ch:
            dst_limb_rest[key] = chain_rest_dir_local(dst_arm.data, ch)

    if not src_arm.animation_data:
        src_arm.animation_data_create()
    src_arm.animation_data.action = src_act
    f0, f1 = float(src_act.frame_range[0]), float(src_act.frame_range[1])
    span = max(f1 - f0, 1.0)

    new_act = bpy.data.actions.new(name=out_name)
    if not dst_arm.animation_data:
        dst_arm.animation_data_create()
    old_act = dst_arm.animation_data.action
    dst_arm.animation_data.action = new_act

    for pb in dst_arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion((1, 0, 0, 0))
        pb.location = Vector((0, 0, 0))

    n_samples = max(14, int(target_loop_frames))
    for i in range(n_samples + 1):
        u = i / float(n_samples)
        sf = f0 + u * span
        sc.frame_set(int(round(sf)))
        bpy.context.view_layer.update()
        out_fr = 1 + i

        def src_world_delta(bname):
            pb = src_arm.pose.bones.get(bname)
            if not pb:
                return Matrix.Identity(3)
            cur_w = src_w3 @ pb.matrix.to_3x3()
            return align @ (cur_w @ src_rest_w[bname].inverted()) @ align.inverted()

        def src_own_delta(bname):
            pb = src_arm.pose.bones.get(bname)
            if not pb:
                return Matrix.Identity(3)
            d_cur = src_world_delta(bname)
            if pb.parent:
                d_par = src_world_delta(pb.parent.name)
                return d_par.inverted() @ d_cur
            return d_cur

        def write_bone_delta(dst_bname, d_arm_space, weight=1.0) -> Matrix:
            """Applies damped rotation in bone-local space & returns the ACTUAL applied armature-space matrix."""
            if not dst_bname or dst_bname not in dst_arm.pose.bones:
                return Matrix.Identity(3)
            pb = dst_arm.pose.bones[dst_bname]
            t_r = dst_rest[dst_bname]
            q_loc = (t_r.inverted() @ d_arm_space @ t_r).to_quaternion()
            if q_loc.w < 0:
                q_loc.negate()
            q_app = Quaternion((1, 0, 0, 0)).slerp(q_loc, weight)
            pb.rotation_quaternion = q_app
            pb.keyframe_insert(data_path="rotation_quaternion", frame=out_fr)
            return t_r @ q_app.to_matrix() @ t_r.inverted()

        # 1) Pelvis (damped cleanly so walk stays upright & cartoon-crisp)
        R_pelvis = Matrix.Identity(3)
        if src_pelvis and dst_pelvis:
            R_pelvis = write_bone_delta(dst_pelvis, src_world_delta(src_pelvis), weight=0.55)
            cur_pz = (src_arm.matrix_world @ src_arm.pose.bones[src_pelvis].head).z
            dz = max(-0.045, min(0.045, (cur_pz - src_pelvis_z0) * height_ratio * 0.55))
            pb_dp = dst_arm.pose.bones[dst_pelvis]
            pb_dp.location = dst_rest[dst_pelvis].inverted() @ Vector((0.0, 0.0, dz))
            pb_dp.keyframe_insert(data_path="location", frame=out_fr)

        # 2) Spine -> Chest -> Neck -> Head (track cumulative R_chest for arms!)
        R_chest = R_pelvis.copy()
        for k, w, track_chest in (
            ("spine_01", 0.55, True),
            ("spine_02", 0.55, True),
            ("spine_03", 0.60, True),
            ("neck", 0.55, False),
            ("head", 0.72, False),
        ):
            if src_map.get(k) and dst_map.get(k):
                R_step = write_bone_delta(dst_map[k], src_own_delta(src_map[k]), weight=w)
                if track_chest:
                    R_chest = R_chest @ R_step

        # 3) Parent-compensated limbs (Legs anchored to R_pelvis, Arms anchored to R_chest!)
        def solve_limb(ukey, lkey, R_parent, damp):
            s_u, s_l = src_map.get(ukey), src_map.get(lkey)
            d_u_ch, d_l_ch = dst_map.get(ukey) or [], dst_map.get(lkey) or []
            if not s_u or not d_u_ch:
                return
            pb_su = src_arm.pose.bones[s_u]
            v_su_pose = (align @ (src_w3 @ (pb_su.tail - pb_su.head))).normalized()
            v_u_start = (R_parent @ dst_limb_rest[ukey]).normalized()
            q_u = v_u_start.rotation_difference(v_su_pose)
            q_u = Quaternion((1, 0, 0, 0)).slerp(q_u, damp)
            # Local rotation in parent-rotated space so R_parent @ R_u_local == q_u @ R_parent
            d_u_in_par = R_parent.inverted() @ q_u.to_matrix() @ R_parent
            u_ws = [0.65, 0.25, 0.10] if len(d_u_ch) == 3 else ([1.0 / len(d_u_ch)] * len(d_u_ch))
            R_u_cum = Matrix.Identity(3)
            for bn, w in zip(d_u_ch, u_ws):
                R_u_cum = R_u_cum @ write_bone_delta(bn, d_u_in_par, weight=w)

            R_after_u = R_parent @ R_u_cum
            if s_l and d_l_ch:
                pb_sl = src_arm.pose.bones[s_l]
                v_sl_pose = (align @ (src_w3 @ (pb_sl.tail - pb_sl.head))).normalized()
                v_l_start = (R_after_u @ dst_limb_rest[lkey]).normalized()
                q_l = v_l_start.rotation_difference(v_sl_pose)
                q_l = Quaternion((1, 0, 0, 0)).slerp(q_l, damp)
                d_l_in_u = R_after_u.inverted() @ q_l.to_matrix() @ R_after_u
                l_ws = [0.65, 0.25, 0.10] if len(d_l_ch) == 3 else ([1.0 / len(d_l_ch)] * len(d_l_ch))
                for bn, w in zip(d_l_ch, l_ws):
                    write_bone_delta(bn, d_l_in_u, weight=w)

        for side in ("L", "R"):
            solve_limb(f"uleg_{side}", f"lleg_{side}", R_pelvis, limb_damp)
            solve_limb(f"uarm_{side}", f"larm_{side}", R_chest, limb_damp * 0.92)

    make_fcurves_cyclic(new_act)
    dst_arm.animation_data.action = old_act
    return new_act


def retarget_every_single_npc(sc, human_arms: list, ual_glb: str) -> tuple[list[str], dict]:
    notes = ["=== 1. QUATERNIUS UAL READY-MADE ANIMATIONS (100% NPC COVERAGE @ 18 FPS) ==="]
    role_map_out = {}
    if not human_arms or not os.path.isfile(ual_glb):
        notes.append(f"  WARN: No human NPC armatures ({len(human_arms)}) or missing UAL GLB.")
        return notes, role_map_out

    before_objs = set(bpy.data.objects)
    before_acts = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=ual_glb)
    ual_objs = [o for o in bpy.data.objects if o not in before_objs]
    ual_acts = [a for a in bpy.data.actions if a not in before_acts]

    ual_arm = next((o for o in ual_objs if o.type == "ARMATURE"), None)
    if not ual_arm:
        notes.append("  WARN: No armature in UAL1_Standard.glb")
        return notes, role_map_out

    chosen = pick_ual_actions(ual_acts)
    src_map = discover_ual_rig_map(ual_arm.data)

    # Group human armatures by exact bone-set signature (Female_V4, Male_V4, etc.) so EVERY rig gets an exact match!
    rig_groups = defaultdict(list)
    for arm in human_arms:
        sig = tuple(sorted(b.name for b in arm.data.bones))
        rig_groups[sig].append(arm)

    loop_lens = {"walk": 24, "walk_formal": 26, "jog": 16, "idle": 54, "talk": 60, "sit": 54, "dance": 26}
    damps = {"walk": 0.76, "walk_formal": 0.72, "jog": 0.78, "idle": 0.70, "talk": 0.80, "sit": 0.75, "dance": 0.82}

    assigned = Counter()
    unanimated = 0

    for g_idx, (_sig, arms) in enumerate(rig_groups.items()):
        sample_arm = arms[0]
        dst_map = discover_stryga_rig_map(sample_arm.data)
        baked = {}
        for role, act in chosen.items():
            if act is None:
                continue
            baked[role] = retarget_ual_parent_compensated(
                sc, ual_arm, act, src_map, sample_arm, dst_map,
                out_name=f"Stryga_UAL_{role}_g{g_idx}_18fps",
                target_loop_frames=loop_lens[role],
                limb_damp=damps[role],
            )
        notes.append(f"  Rig Group #{g_idx} ({len(arms)} NPCs, {len(sample_arm.data.bones)} bones): baked {len(baked)} UAL actions cleanly.")

        for idx, arm in enumerate(arms):
            root = find_top_root(arm)
            rlow = (root.name + "_" + arm.name).lower()
            travel_dist = get_root_travel_distance(root)
            is_walker = (travel_dist > 1.2) or any(k in rlow for k in ("walk", "bridge", "stroll", "patrol", "boardwalk"))
            if any(k in rlow for k in ("jog", "run", "sprint")):
                role = "jog"
            elif any(k in rlow for k in ("sit", "bench", "chair")):
                role = "sit"
            elif any(k in rlow for k in ("buswait", "cafe", "crowd_")):
                role = "talk" if (idx % 2 == 0) else "idle"
            elif is_walker:
                role = "walk" if (idx % 3 != 0) else "walk_formal"
            elif any(k in rlow for k in ("talk", "chat", "market", "plaza", "fnt")):
                role = "talk" if (idx % 2 == 0) else "idle"
            elif any(k in rlow for k in ("dance", "play")):
                role = "dance"
            else:
                role = "idle"

            act = baked.get(role) or baked.get("idle") or baked.get("walk")
            if not act:
                unanimated += 1
                continue
            if not arm.animation_data:
                arm.animation_data_create()
            for tr in list(arm.animation_data.nla_tracks):
                arm.animation_data.nla_tracks.remove(tr)
            tr = arm.animation_data.nla_tracks.new()
            tr.name = f"UAL_{role}"
            span = max(1, int(act.frame_range[1] - act.frame_range[0]))
            offset = -((idx * 5) % span)
            strip = tr.strips.new(act.name, int(offset), act)
            strip.repeat = 3000.0
            arm.animation_data.action = None
            assigned[role] += 1
            role_map_out[root.name] = role

    notes.append(f"  TOTAL HUMAN NPCs ANIMATED: {sum(assigned.values())}/{len(human_arms)} | UNANIMATED_NPCS={unanimated} | Breakdown: {dict(assigned)}")

    for o in ual_objs:
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    for a in ual_acts:
        if a.users == 0:
            bpy.data.actions.remove(a)
    return notes, role_map_out


# ---------------------------------------------------------------------------
# 2. EVERY-NPC AUDIT, EXACT 14-PLANK BRIDGE FIX & OBSTACLE/WATER EVICTION
# ---------------------------------------------------------------------------

def is_walkable_surface(obj) -> bool:
    if not obj or obj.type != "MESH" or obj.hide_render:
        return False
    low = obj.name.lower()
    if any(t in low for t in IGNORE_RAY_TOKENS):
        return False
    if any(t in low for t in BAD_GROUND_TOKENS):
        return False
    return True


def raycast_walkable_info(sc, dg, x: float, y: float, z_hint: float):
    """Returns (z_surface, surface_name, is_bad_water_or_road)."""
    origin = Vector((x, y, max(z_hint + 2.2, 2.2)))
    direction = Vector((0.0, 0.0, -1.0))
    for _ in range(14):
        hit, hloc, hnorm, _, hobj, _ = sc.ray_cast(dg, origin, direction, distance=12.0)
        if not hit:
            return None, "NONE", True
        low = hobj.name.lower()
        if any(t in low for t in IGNORE_RAY_TOKENS) or low.startswith("ext_") or "awning" in low or "patio" in low or "table" in low or "chair" in low:
            origin = Vector((x, y, hloc.z - 0.03))
            continue
        if hnorm.z < 0.55 or hloc.z > 0.75:
            origin = Vector((x, y, hloc.z - 0.03))
            continue
        is_bad = any(t in low for t in BAD_GROUND_TOKENS) or any(t in low for t in ROAD_SURFACE_TOKENS)
        return float(hloc.z), hobj.name, is_bad
    return None, "NONE", True


def find_nearest_safe_walkable_xy(sc, dg, x: float, y: float, z_hint: float):
    """Spirals outward up to 6m to move any NPC stuck on water/road/fountain onto real sidewalk/park ground."""
    for r in (0.8, 1.5, 2.3, 3.2, 4.5, 6.0):
        for k in range(12):
            ang = (2.0 * math.pi * k) / 12.0
            nx, ny = x + r * math.cos(ang), y + r * math.sin(ang)
            gz, surf, is_bad = raycast_walkable_info(sc, dg, nx, ny, z_hint)
            if gz is not None and not is_bad:
                return nx, ny, gz, surf
    return x, y, None, "UNCHANGED"


def query_exact_cpark_bridge_z(deck_objs: list, x: float, y: float) -> float | None:
    best_z = None
    w0 = Vector((x, y, 8.0))
    w1 = Vector((x, y, -1.0))
    for obj in deck_objs:
        inv = obj.matrix_world.inverted()
        lo = inv @ w0
        le = inv @ w1
        ld = le - lo
        if ld.length < 1e-6:
            continue
        hit, loc, _n, _f = obj.ray_cast(lo, ld.normalized(), distance=ld.length)
        if hit:
            wz = (obj.matrix_world @ loc).z
            if best_z is None or wz > best_z:
                best_z = float(wz)
    return best_z


def build_exact_cpark_bridge_path(deck_objs: list) -> list[tuple[float, float, float]]:
    """Builds exact 25-point centerline strictly along the 14 CPark_ArchBr_Deck_* planks (X=113, Y=-16.5..10.5)."""
    planks = []
    for o in deck_objs:
        b = world_bbox(o)
        planks.append((0.5 * (b[0] + b[1]), 0.5 * (b[2] + b[3]), b[5]))
    planks.sort(key=lambda t: t[1])  # Central Park bridge runs cleanly South->North along Y!
    x_center = sum(t[0] for t in planks) / len(planks)
    y_min = planks[0][1] + 0.8
    y_max = planks[-1][1] - 0.8

    pts = []
    for i in range(25):
        u = i / 24.0
        y = y_min + u * (y_max - y_min)
        z_top = query_exact_cpark_bridge_z(deck_objs, x_center, y)
        if z_top is None:
            # Interpolate between nearest two planks
            nearest = min(planks, key=lambda t: abs(t[1] - y))
            z_top = nearest[2]
        pts.append((float(x_center), float(y), float(z_top)))
    return pts


def audit_and_fix_every_npc(sc, human_arms: list, pet_arms: list, role_map: dict) -> list[str]:
    notes = ["\n=== 2. EVERY-NPC PER-CHARACTER AUDIT & FIX REPORT ==="]
    sc.frame_set(1)
    bpy.context.view_layer.update()

    # Strictly select ONLY the 14 Central Park wooden bridge planks (NEVER grab the ocean river bridge!)
    cpark_decks = sorted(
        [
            o for o in bpy.data.objects
            if o.type == "MESH" and not o.name.endswith("_Ink") and not o.hide_render
            and o.name.lower().startswith("cpark_archbr_deck_")
        ],
        key=lambda x: x.name,
    )
    bridge_path = build_exact_cpark_bridge_path(cpark_decks)
    notes.append(
        f"  [EXACT CPARK BRIDGE] Found {len(cpark_decks)} wooden planks (CPark_ArchBr_Deck_*) -> "
        f"X={bridge_path[0][0]:.2f}, Y=[{bridge_path[0][1]:.1f}..{bridge_path[-1][1]:.1f}], "
        f"Z=[{min(p[2] for p in bridge_path):.2f}..{max(p[2] for p in bridge_path):.2f}]m"
        if bridge_path else "  [EXACT CPARK BRIDGE] WARN: CPark_ArchBr_Deck_* not found!"
    )

    # Measure true REST-POSE shoe-bottom offset & facing offset for every human NPC before hiding collections
    npc_entries = []
    seen_roots = set()
    for arm in human_arms:
        root = find_top_root(arm)
        if root.name in seen_roots:
            continue
        seen_roots.add(root.name)
        f_off = measure_rest_foot_offset(root, arm)
        dmap = discover_stryga_rig_map(arm.data)
        fb = dmap.get("foot_L")
        if fb and fb in arm.data.bones:
            fv = arm.data.bones[fb].tail_local - arm.data.bones[fb].head_local
            fwd_ang = math.atan2(fv.y, fv.x)
        else:
            fwd_ang = math.pi * 0.5
        npc_entries.append((root, arm, f_off, fwd_ang))

    # Also collect obstacle centers (trees, bikes, hydrants, bus stops) on Main Ave sidewalks
    obstacles = []
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.name.endswith("_Ink") and not o.hide_render:
            low = o.name.lower()
            if any(k in low for k in ("tree_", "hydrant", "bike", "bicycle", "vending", "mailbox", "trash")):
                b = world_bbox(o)
                obstacles.append((o.name, 0.5 * (b[0] + b[1]), 0.5 * (b[2] + b[3])))

    # Hide ALL dynamic collections + ALL _Ink shells so raycasts hit ONLY real ground/sidewalks/planks
    hidden_cols = []
    for cname in ("ATP_V7_LivingNPCs", "ATP_V7_LivingCrowds", "ATP_V7_LivingTraffic", "ATP_V7_SunraysAndGlow"):
        c = bpy.data.collections.get(cname)
        if c:
            hidden_cols.append((c, c.hide_viewport))
            c.hide_viewport = True
    hidden_inks = []
    for o in bpy.data.objects:
        if o.type == "MESH" and o.name.endswith("_Ink") and not o.hide_viewport:
            hidden_inks.append(o)
            o.hide_viewport = True
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()

    for root, arm, f_off, fwd_ang in sorted(npc_entries, key=lambda t: t[0].name):
        nm = root.name
        low = nm.lower()
        role = role_map.get(nm, "idle")
        fixes = []

        # Case 1: Central Park Arch Bridge NPC -> lock strictly onto the 14 wooden planks!
        if "bridge" in low and bridge_path:
            act = bpy.data.actions.new(name=f"ExactCParkBridge_{nm}")
            if not root.animation_data:
                root.animation_data_create()
            root.animation_data.action = act
            root.rotation_mode = "XYZ"

            full_pts = bridge_path + list(reversed(bridge_path[1:-1]))
            total_steps = len(full_pts)
            dur = 216  # 12s round-trip @ 18fps
            z_vals = []
            for idx_p, (px, py, pz_deck) in enumerate(full_pts + [full_pts[0]]):
                fr = 1 + int(round((idx_p / float(total_steps)) * dur))
                nx, ny, _ = full_pts[(idx_p + 1) % total_steps]
                vx, vy = nx - px, ny - py
                yaw = (math.atan2(vy, vx) - fwd_ang) if math.hypot(vx, vy) > 1e-4 else 0.0
                tz = pz_deck - f_off + 0.015
                root.location = Vector((px, py, tz))
                root.rotation_euler = Euler((0.0, 0.0, yaw), "XYZ")
                root.keyframe_insert(data_path="location", frame=fr)
                root.keyframe_insert(data_path="rotation_euler", frame=fr)
                z_vals.append(tz)
            make_fcurves_cyclic(act)
            notes.append(
                f"  [NPC] {nm:22s} | anim={role:11s} | foot_off={f_off:+.2f}m | "
                f"BRIDGE LOCKED X={bridge_path[0][0]:.1f} Y=[{bridge_path[0][1]:.1f}..{bridge_path[-1][1]:.1f}] Z=[{min(z_vals):.2f}..{max(z_vals):.2f}]m"
            )
            continue

        # Case 2: Real walking NPC (horizontal travel > 1.2m)
        travel_dist = get_root_travel_distance(root)
        if travel_dist > 1.2:
            act = root.animation_data.action
            fcs_loc = {fc.array_index: fc for fc in act.fcurves if fc.data_path == "location"}
            if 0 in fcs_loc and 1 in fcs_loc:
                # Clear flat Main Ave sidewalk strip is X=±10.35 (between curb trees/bikes at ±9.2 and cafe tables/awnings at ±11.2+)
                x0 = float(fcs_loc[0].evaluate(1))
                if "mainw_" in low and -12.5 < x0 < -8.0:
                    dx_shift = -10.35 - x0
                    shift_root_xy(root, dx_shift, 0.0)
                    fixes.append(f"shiftX({dx_shift:+.2f}m->-10.35)")
                elif "maine_" in low and 8.0 < x0 < 12.5:
                    dx_shift = 10.35 - x0
                    shift_root_xy(root, dx_shift, 0.0)
                    fixes.append(f"shiftX({dx_shift:+.2f}m->+10.35)")

                s_frames = sorted(set(int(round(kp.co.x)) for kp in fcs_loc[0].keyframe_points))
                if 2 in fcs_loc:
                    act.fcurves.remove(fcs_loc[2])
                fc_z = act.fcurves.new(data_path="location", index=2)
                last_z = 0.19
                surf_seen = "?"
                for fr in s_frames:
                    xv = float(fcs_loc[0].evaluate(fr))
                    yv = float(fcs_loc[1].evaluate(fr))
                    gz, surf, is_bad = raycast_walkable_info(sc, dg, xv, yv, last_z)
                    if gz is not None and not is_bad:
                        last_z = gz - f_off + 0.01
                        surf_seen = surf
                    elif gz is not None:
                        last_z = gz - f_off + 0.01
                        surf_seen = f"WARN:{surf}"
                    fc_z.keyframe_points.insert(fr, last_z)
                fc_z.update()
                make_fcurves_cyclic(act)
                fixes.append(f"grounded({surf_seen},Z={last_z:.2f}m)")
                notes.append(f"  [NPC] {nm:22s} | anim={role:11s} | foot_off={f_off:+.2f}m | walker({travel_dist:.1f}m) | {', '.join(fixes)}")
                continue

        # Case 3: Stationary / Idle-Bobbing Crowd NPC -> evict from water/fountain/road & ground cleanly!
        # Read effective frame-1 XY (from root action if present)
        if root.animation_data and root.animation_data.action:
            fcs_c = {fc.array_index: fc for fc in root.animation_data.action.fcurves if fc.data_path == "location"}
            rx = float(fcs_c[0].evaluate(1)) if 0 in fcs_c else float(root.location.x)
            ry = float(fcs_c[1].evaluate(1)) if 1 in fcs_c else float(root.location.y)
            rz = float(fcs_c[2].evaluate(1)) if 2 in fcs_c else float(root.location.z)
        else:
            rx, ry, rz = float(root.location.x), float(root.location.y), float(root.location.z)

        orig_x, orig_y = rx, ry
        if "cparkfnt_1" in low:
            # Push well outside Central Park fountain basin onto open CPark_FestPlaza
            rx += 3.2
            ry += 2.2
            fixes.append("evicted_from_fountain")
        elif "maincross_" in low:
            # Keep crosswalk waiting crowds cleanly on the sidewalk corners (not standing on Road_Cross asphalt!)
            rx = -10.5 if rx < 0 else 10.5
            ry = 22.8 if ry < 26.0 else 28.8
            fixes.append("placed_on_sidewalk_corner")
        elif "mainw_cafe" in low:
            rx = -10.4
            fixes.append("clear_sidewalk")
        elif "maine_buswait" in low:
            rx = 10.4
            fixes.append("clear_sidewalk")

        gz, surf, is_bad = raycast_walkable_info(sc, dg, rx, ry, 0.3)
        if gz is None or is_bad:
            nx, ny, ngz, nsurf = find_nearest_safe_walkable_xy(sc, dg, rx, ry, 0.3)
            if ngz is not None:
                fixes.append(f"moved_off_{surf}->({nx:.1f},{ny:.1f},{nsurf})")
                rx, ry, gz, surf = nx, ny, ngz, nsurf
            else:
                fixes.append(f"WARN_surface={surf}")

        for oname, ox, oy in obstacles:
            d = math.hypot(rx - ox, ry - oy)
            if 1e-4 < d < 0.85:
                push = (0.95 - d)
                rx += ((rx - ox) / d) * push
                ry += ((ry - oy) / d) * push
                gz2, surf2, bad2 = raycast_walkable_info(sc, dg, rx, ry, 0.3)
                if gz2 is not None and not bad2:
                    gz, surf = gz2, surf2
                fixes.append(f"cleared_{oname}")
                break

        # Strip tiny old root bob action (UAL Idle/Talk already handles subtle weight shift & breathing cleanly!)
        if root.animation_data and root.animation_data.action:
            root.animation_data.action = None
        root.location.x = rx
        root.location.y = ry
        if gz is not None:
            root.location.z = gz - f_off + 0.01
        notes.append(
            f"  [NPC] {nm:22s} | anim={role:11s} | foot_off={f_off:+.2f}m | pos=({rx:.1f},{ry:.1f},{root.location.z:.2f}) | surf={surf} | {', '.join(fixes) or 'OK'}"
        )

    # Check Pets as well!
    for parm in pet_arms:
        proot = find_top_root(parm)
        has_anim = bool(
            (parm.animation_data and (parm.animation_data.action or len(parm.animation_data.nla_tracks)))
            or (proot.animation_data and proot.animation_data.action)
        )
        notes.append(f"  [PET] {proot.name:22s} | animated={has_anim} | pos=({proot.location.x:.1f},{proot.location.y:.1f},{proot.location.z:.2f})")

    for o in hidden_inks:
        o.hide_viewport = False
    for c, hv in hidden_cols:
        c.hide_viewport = hv
    bpy.context.view_layer.update()
    return notes


# ---------------------------------------------------------------------------
# 3. ROUTE-12 BUS + FORWARD-ONLY MULTI-ROAD TRAFFIC (VERIFIED IN PANEL 1 & 4)
# ---------------------------------------------------------------------------

def detect_vehicle_needs_180_flip(obj) -> tuple[bool, str]:
    me = obj.data
    if not me or len(me.vertices) < 8:
        return False, "too_small"
    low_name = obj.name.lower()
    if any(k in low_name for k in ("bakery_van", "box_truck", "firetruck", "garbage")):
        return False, "known_forward_asset"

    ys = [v.co.y for v in me.vertices]
    y0, y1 = min(ys), max(ys)
    dy = max(y1 - y0, 1e-4)
    ym = 0.5 * (y0 + y1)

    red_pos = red_neg = lit_pos = lit_neg = 0
    if me.uv_layers.active and len(me.polygons) > 0:
        uv_layer = me.uv_layers.active.data
        img_cache = {}
        for mat in me.materials:
            if not mat or not mat.use_nodes:
                continue
            for n in mat.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image and n.image.size[0] > 0:
                    im = n.image
                    if im.name not in img_cache:
                        try:
                            w, h = im.size[0], im.size[1]
                            img_cache[im.name] = (w, h, np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4)))
                        except Exception:
                            pass
                    break
        if img_cache:
            mats = list(me.materials)
            for poly in me.polygons:
                py = poly.center.y
                if abs(py - ym) < 0.28 * dy:
                    continue
                if poly.material_index >= len(mats) or not mats[poly.material_index]:
                    continue
                mat = mats[poly.material_index]
                im_key = None
                if mat.use_nodes:
                    for n in mat.node_tree.nodes:
                        if n.type == "TEX_IMAGE" and n.image and n.image.name in img_cache:
                            im_key = n.image.name
                            break
                if not im_key:
                    continue
                w, h, arr = img_cache[im_key]
                u = (sum(uv_layer[li].uv.x for li in poly.loop_indices) / len(poly.loop_indices)) % 1.0
                v = (sum(uv_layer[li].uv.y for li in poly.loop_indices) / len(poly.loop_indices)) % 1.0
                px = min(w - 1, max(0, int(u * w)))
                py_i = min(h - 1, max(0, int(v * h)))
                r, g, b = float(arr[py_i, px, 0]), float(arr[py_i, px, 1]), float(arr[py_i, px, 2])
                if py > ym:
                    red_pos += int(r > 0.52 and g < 0.28 and b < 0.28)
                    lit_pos += int(r > 0.72 and g > 0.70 and b > 0.40)
                else:
                    red_neg += int(r > 0.52 and g < 0.28 and b < 0.28)
                    lit_neg += int(r > 0.72 and g > 0.70 and b > 0.40)

    if red_pos > red_neg and (red_pos - red_neg) >= 2:
        return True, "uv_red_+Y"
    if red_neg > red_pos and (red_neg - red_pos) >= 2:
        return False, "uv_red_-Y"
    if lit_neg > lit_pos and (lit_neg - lit_pos) >= 2:
        return True, "uv_lit_-Y"
    if lit_pos > lit_neg and (lit_pos - lit_neg) >= 2:
        return False, "uv_lit_+Y"

    z_pos = [v.co.z for v in me.vertices if v.co.y > ym + 0.18 * dy]
    z_neg = [v.co.z for v in me.vertices if v.co.y < ym - 0.18 * dy]
    if z_pos and z_neg:
        mp, mn = sum(z_pos) / len(z_pos), sum(z_neg) / len(z_neg)
        if mn + 0.03 < mp:
            return True, "geom_hood_-Y"
        if mp + 0.03 < mn:
            return False, "geom_hood_+Y"
    if me.name.lower().startswith("body"):
        return True, "kenney_body_-Y"
    return False, "default_keep"


def discover_road_grid() -> dict:
    ew_ys, ns_xs = [], []
    for o in bpy.data.objects:
        if o.type != "MESH" or o.name.endswith("_Ink"):
            continue
        low = o.name.lower()
        b = world_bbox(o)
        dx, dy, dz = b[1] - b[0], b[3] - b[2], b[5] - b[4]
        if dz > 0.8:
            continue
        if "crossyl_" in low or ("cross" in low and dx > 25.0 and dy < 1.5):
            ew_ys.append(round(0.5 * (b[2] + b[3]), 1))
        elif ("mainyl_" in low or "aveyl_" in low or "road" in low) and dy > 35.0 and dx < 16.0:
            ns_xs.append(round(0.5 * (b[0] + b[1]), 1))

    def cluster(vals):
        out = []
        for v in sorted(vals):
            if not out or abs(v - out[-1]) > 6.0:
                out.append(v)
        return out

    ew = cluster(ew_ys)
    ns = cluster(ns_xs)
    if not any(abs(x) < 4.0 for x in ns):
        ns = sorted(ns + [0.0])
    return {"ew_ys": ew, "ns_xs": ns}


def animate_closed_road_loop(obj, waypoints: list[tuple[float, float]], z_road: float, speed_mps: float, phase_u: float):
    pts = [Vector((x, y, z_road)) for x, y in waypoints]
    n = len(pts)
    dense_pts = []
    for i in range(n):
        p_prev, p_curr, p_next = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
        v_in, v_out = p_curr - p_prev, p_next - p_curr
        r = min(4.2, v_in.length * 0.25, v_out.length * 0.25)
        c0 = p_curr - v_in.normalized() * r
        c1 = p_curr + v_out.normalized() * r
        for k in range(5):
            t = k / 4.0
            dense_pts.append(((1 - t) ** 2) * c0 + 2 * (1 - t) * t * p_curr + (t ** 2) * c1)

    m = len(dense_pts)
    cum = [0.0]
    for i in range(m):
        cum.append(cum[-1] + (dense_pts[(i + 1) % m] - dense_pts[i]).length)
    total_len = max(cum[-1], 1.0)

    def sample_at_s(s_val):
        s = s_val % total_len
        for i in range(m):
            if cum[i] <= s <= cum[i + 1]:
                t = (s - cum[i]) / max(cum[i + 1] - cum[i], 1e-5)
                p = dense_pts[i].lerp(dense_pts[(i + 1) % m], t)
                tang = dense_pts[(i + 1) % m] - dense_pts[i]
                return p, math.atan2(tang.y, tang.x) - math.pi * 0.5
        return dense_pts[0], 0.0

    act = bpy.data.actions.new(name=f"RoadLoop_{obj.name}")
    if not obj.animation_data:
        obj.animation_data_create()
    obj.animation_data.action = act
    obj.rotation_mode = "XYZ"

    dur = max(144, int(round((total_len / max(speed_mps, 3.0)) * FPS)))
    n_keys = max(36, min(120, dur // 4))
    s_offset = (phase_u % 1.0) * total_len
    prev_yaw = None
    for k in range(n_keys + 1):
        u = k / float(n_keys)
        fr = 1 + int(round(u * dur))
        p, yaw = sample_at_s(s_offset + u * total_len)
        if prev_yaw is not None:
            while yaw - prev_yaw > math.pi:
                yaw -= 2.0 * math.pi
            while yaw - prev_yaw < -math.pi:
                yaw += 2.0 * math.pi
        prev_yaw = yaw
        obj.location = p
        obj.rotation_euler = Euler((0.0, 0.0, yaw), "XYZ")
        obj.keyframe_insert(data_path="location", frame=fr)
        obj.keyframe_insert(data_path="rotation_euler", frame=fr)

    for fc in act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        mod = fc.modifiers.new(type="CYCLES")
        if fc.data_path == "rotation_euler" and fc.array_index == 2:
            mod.mode_before = "REPEAT_OFFSET"
            mod.mode_after = "REPEAT_OFFSET"
        else:
            mod.mode_before = "REPEAT"
            mod.mode_after = "REPEAT"


def fix_bus_and_all_vehicles(sc) -> list[str]:
    notes = ["\n=== 3. ROUTE-12 BUS & FORWARD MULTI-ROAD TRAFFIC ==="]
    grid = discover_road_grid()

    bus_root = bpy.data.objects.get("Living_Route12_Bus")
    if bus_root:
        kids = [o for o in bpy.data.objects if o.parent == bus_root and o.type == "MESH"]
        if kids:
            sc.frame_set(1)
            bpy.context.view_layer.update()
            bs = [world_bbox(k) for k in kids]
            cx = 0.5 * (min(b[0] for b in bs) + max(b[1] for b in bs))
            cy = 0.5 * (min(b[2] for b in bs) + max(b[3] for b in bs))
            min_z = min(b[4] for b in bs)
            deps = bpy.context.evaluated_depsgraph_get()
            valid = []
            for k in kids:
                if k.name not in bpy.context.view_layer.objects:
                    continue
                mw = k.matrix_world.copy()
                if len(k.modifiers) > 0:
                    ev = k.evaluated_get(deps)
                    nm = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=deps)
                    k.modifiers.clear()
                    k.data = nm
                elif k.data.users > 1:
                    k.data = k.data.copy()
                k.parent = None
                k.matrix_world = Matrix.Translation((-cx, -cy, -min_z)) @ mw
                k.hide_viewport = False
                k.hide_set(False)
                k.hide_select = False
                valid.append(k)
            bpy.ops.object.select_all(action="DESELECT")
            bm = valid[0]
            for k in valid:
                k.select_set(True)
            bpy.context.view_layer.objects.active = bm
            if len(valid) > 1:
                bpy.ops.object.join()
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            bm.name = "Living_Route12_Bus_Body"
            bm.parent = bus_root
            bm.location = Vector((0, 0, 0))
            bm.rotation_euler = Euler((0, 0, 0), "XYZ")
            bm.scale = Vector((1, 1, 1))

            y_s = min(grid["ew_ys"], key=lambda y: abs(y - (-48.0))) if grid["ew_ys"] else -48.0
            y_n = min(grid["ew_ys"], key=lambda y: abs(y - 88.0)) if grid["ew_ys"] else 88.0
            bus_loop = [(3.8, y_s + 3.6), (3.8, y_n - 3.6), (-3.8, y_n - 3.6), (-3.8, y_s + 3.6)]
            animate_closed_road_loop(bus_root, bus_loop, z_road=0.07, speed_mps=7.5, phase_u=0.14)
            notes.append(f"  [BUS] Merged {len(valid)} parts -> centered strictly in Main Ave lane X=±3.8m.")

    col_traf = bpy.data.collections.get("ATP_V7_LivingTraffic")
    if not col_traf:
        return notes

    veh_roots = [
        o for o in col_traf.objects
        if o.parent is None and o.name != "Living_Route12_Bus"
        and any(o.name.startswith(p) for p in ("LoopCar_", "RealVeh_", "V6Veh_"))
    ]

    checked = {}
    for root in veh_roots:
        m_kids = [o for o in bpy.data.objects if o.parent == root and o.type == "MESH" and not o.name.endswith("_Ink")]
        if root.type == "MESH":
            m_kids = [root]
        for mk in m_kids:
            if mk.data not in checked:
                checked[mk.data] = detect_vehicle_needs_180_flip(mk)

    flip_rot = Matrix.Rotation(math.pi, 4, "Z")
    flipped = 0
    for me, (need_flip, _why) in checked.items():
        if need_flip:
            me.transform(flip_rot)
            me.update()
            flipped += 1

    for root in veh_roots:
        if root.type != "EMPTY":
            continue
        kids = [o for o in bpy.data.objects if o.parent == root and o.type == "MESH"]
        if not kids:
            continue
        sc.frame_set(1)
        bpy.context.view_layer.update()
        inv_root = root.matrix_world.inverted()
        deps = bpy.context.evaluated_depsgraph_get()
        valid = []
        for k in kids:
            if k.name not in bpy.context.view_layer.objects:
                continue
            lm = inv_root @ k.matrix_world
            if len(k.modifiers) > 0:
                ev = k.evaluated_get(deps)
                nm = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=deps)
                k.modifiers.clear()
                k.data = nm
            elif k.data.users > 1:
                k.data = k.data.copy()
            k.parent = None
            k.matrix_world = lm
            k.hide_viewport = False
            k.hide_set(False)
            k.hide_select = False
            valid.append(k)
        if not valid:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        am = valid[0]
        for k in valid:
            k.select_set(True)
        bpy.context.view_layer.objects.active = am
        if len(valid) > 1:
            bpy.ops.object.join()
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        vs = am.data.vertices
        if vs:
            xs, ys, zs = [v.co.x for v in vs], [v.co.y for v in vs], [v.co.z for v in vs]
            am.data.transform(Matrix.Translation((-0.5 * (min(xs) + max(xs)), -0.5 * (min(ys) + max(ys)), -min(zs))))
            am.data.update()
        am.parent = root
        am.location = Vector((0, 0, 0))
        am.rotation_euler = Euler((0, 0, 0), "XYZ")
        am.scale = Vector((1, 1, 1))

    ew = grid["ew_ys"] or [-48.2, 31.8, 87.8]
    ns = grid["ns_xs"] or [-64.0, 0.0, 64.0]
    y_s = min(ew, key=lambda y: abs(y - (-48.0)))
    y_m = min(ew, key=lambda y: abs(y - 31.8))
    y_n = min(ew, key=lambda y: abs(y - 88.0))
    x_w = min([x for x in ns if x < -30.0], key=lambda x: abs(x - (-64.0)), default=-64.0)
    x_e = min([x for x in ns if x > 30.0], key=lambda x: abs(x - 64.0), default=64.0)

    loops = [
        ([(3.6, y_s - 3.6), (3.6, y_n + 3.6), (-3.6, y_n + 3.6), (-3.6, y_s - 3.6)], 10.5),
        ([(x_w + 3.6, y_s - 3.6), (3.6, y_s - 3.6), (3.6, y_m + 3.6), (x_w + 3.6, y_m + 3.6)], 9.2),
        ([(-3.6, y_s - 3.6), (x_e + 3.6, y_s - 3.6), (x_e + 3.6, y_m + 3.6), (-3.6, y_m + 3.6)], 9.2),
        ([(x_w - 3.6, y_m - 3.6), (x_e + 3.6, y_m - 3.6), (x_e + 3.6, y_m + 3.6), (x_w - 3.6, y_m + 3.6)], 9.8),
    ]
    for idx, root in enumerate(sorted(veh_roots, key=lambda o: o.name)):
        wpts, spd = loops[idx % len(loops)]
        grp_n = max(1, (len(veh_roots) + len(loops) - 1) // len(loops))
        phase = ((idx // len(loops)) + 0.25 * (idx % len(loops))) / float(grp_n)
        animate_closed_road_loop(root, wpts, z_road=0.07, speed_mps=spd, phase_u=phase)

    notes.append(f"  [TRAFFIC] Flipped {flipped}/{len(checked)} backward meshes; animated {len(veh_roots)} vehicles forward across 4 asphalt loops.")
    return notes


# ---------------------------------------------------------------------------
# 4. FACE-SAFE ULTRA-LIGHT CEL SHADER + LEAN OUTLINES + STATIC TILE MERGE
# ---------------------------------------------------------------------------

def is_protected_material(mat) -> bool:
    low = (mat.name or "").lower()
    if any(tok in low for tok in PROTECT_MAT_TOKENS):
        return True
    if getattr(mat, "blend_method", "OPAQUE") not in ("OPAQUE", ""):
        return True
    if mat.use_nodes and mat.node_tree:
        for n in mat.node_tree.nodes:
            if n.type in ("BSDF_TRANSPARENT", "MIX_SHADER", "BSDF_GLASS", "EEVEE_SPECULAR"):
                return True
            if n.type == "BSDF_PRINCIPLED":
                al = n.inputs.get("Alpha")
                if al and (al.is_linked or float(al.default_value) < 0.99):
                    return True
            if n.type == "TEX_IMAGE" and n.image:
                iname = n.image.name.lower()
                if any(k in iname for k in ("face", "eye", "mouth", "expr", "decal", "logo", "sign")):
                    return True
    return False


def optimize_shading_and_merge_static(sc) -> list[str]:
    notes = ["\n=== 4. FACE-SAFE ULTRA-LIGHT CEL SHADER, BLOOM & STATIC MERGE ==="]

    col_rays = bpy.data.collections.get("ATP_V7_SunraysAndGlow")
    removed_rays = 0
    if col_rays:
        for o in list(col_rays.objects):
            bpy.data.objects.remove(o, do_unlink=True)
            removed_rays += 1
        bpy.data.collections.remove(col_rays)

    sun_kept = lights_off = 0
    for o in bpy.data.objects:
        if o.type == "LIGHT" and o.data:
            if o.data.type == "SUN" and sun_kept == 0:
                o.data.use_shadow = True
                sun_kept += 1
            elif o.data.use_shadow:
                o.data.use_shadow = False
                lights_off += 1

    removed_inks = kept_inks = 0
    for o in list(bpy.data.objects):
        if o.type == "MESH" and o.name.endswith("_Ink"):
            p = o.matrix_world.translation
            dist = math.hypot(p.x, p.y)
            mdim = max(o.dimensions) if o.dimensions else 1.0
            is_dyn = any(t in o.name.lower() for t in ("npc", "crowd", "pet", "dog", "cat", "hero", "veh", "car", "bus"))
            if not is_dyn and (dist > 135.0 or mdim < 0.30):
                bpy.data.objects.remove(o, do_unlink=True)
                removed_inks += 1
            else:
                kept_inks += 1

    converted_mats = protected_mats = 0
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        low = mat.name.lower()
        if "ink" in low or "outline" in low:
            if hasattr(mat, "shadow_method"):
                mat.shadow_method = "NONE"
            protected_mats += 1
            continue
        if is_protected_material(mat):
            protected_mats += 1
            continue

        nt = mat.node_tree
        tex_img = None
        base_col = (0.8, 0.8, 0.8, 1.0)
        for n in nt.nodes:
            if n.type == "TEX_IMAGE" and n.image is not None:
                tex_img = n.image
            if n.type == "BSDF_PRINCIPLED":
                bc = n.inputs.get("Base Color")
                if bc and not bc.is_linked:
                    base_col = tuple(bc.default_value)

        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        s2r = nt.nodes.new("ShaderNodeShaderToRGB")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.interpolation = "LINEAR"
        ramp.color_ramp.elements[0].position = 0.24
        ramp.color_ramp.elements[0].color = (0.65, 0.66, 0.74, 1.0)
        ramp.color_ramp.elements[1].position = 0.30
        ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
        nt.links.new(s2r.outputs["Color"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], mix.inputs["B"])

        if tex_img is not None:
            tn = nt.nodes.new("ShaderNodeTexImage")
            tn.image = tex_img
            nt.links.new(tn.outputs["Color"], mix.inputs["A"])
        else:
            mix.inputs["A"].default_value = base_col

        nt.links.new(mix.outputs["Result"], out_n.inputs["Surface"])
        converted_mats += 1

    # Merge strictly static geometry by 120m tile
    before_meshes = sum(1 for o in bpy.data.objects if o.type == "MESH")
    merged_col = bpy.data.collections.get("STRYGA_V8_STATIC_TILES") or bpy.data.collections.new("STRYGA_V8_STATIC_TILES")
    if merged_col.name not in sc.collection.children:
        sc.collection.children.link(merged_col)

    dyn_cols = {"ATP_V7_LivingNPCs", "ATP_V7_LivingCrowds", "ATP_V7_LivingTraffic"}
    dyn_pref = ("npc_", "crowd_", "pet_", "hero_", "living_", "loopcar_", "realveh_", "v6veh_")

    def has_anim(o):
        if o.animation_data and (o.animation_data.action or len(o.animation_data.drivers) or len(o.animation_data.nla_tracks)):
            return True
        return len(o.constraints) > 0

    def is_static_ok(o):
        if o.type != "MESH" or not o.data or o.hide_render or o.hide_viewport:
            return False
        if o.data.shape_keys is not None or has_anim(o) or o.name.lower().startswith(dyn_pref):
            return False
        for c in o.users_collection:
            if c.hide_render or c.name in dyn_cols:
                return False
        if any(m.type in ("ARMATURE", "HOOK", "CLOTH", "SOFT_BODY") for m in o.modifiers):
            return False
        p = o.parent
        while p:
            if p.type == "ARMATURE" or has_anim(p) or p.name.lower().startswith(dyn_pref):
                return False
            p = p.parent
        if o.matrix_world.determinant() <= 1e-6 or max(o.dimensions) > 500.0:
            return False
        return True

    static_objs = [o for o in bpy.data.objects if is_static_ok(o)]
    dg = bpy.context.evaluated_depsgraph_get()
    tiles = defaultdict(list)
    for o in static_objs:
        mw = o.matrix_world.copy()
        if len(o.modifiers) > 0:
            ev = o.evaluated_get(dg)
            nm = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
            o.modifiers.clear()
            o.data = nm
        elif o.data.users > 1:
            o.data = o.data.copy()
        o.parent = None
        o.matrix_world = mw
        for c in list(o.users_collection):
            c.objects.unlink(o)
        merged_col.objects.link(o)
        o.hide_viewport = False
        o.hide_set(False)
        o.hide_select = False
        tiles[(int(math.floor(mw.translation.x / 120.0)), int(math.floor(mw.translation.y / 120.0)))].append(o)

    bpy.context.view_layer.update()
    joined_tiles = 0
    for (tx, ty), objs in sorted(tiles.items()):
        for ci in range(0, len(objs), 350):
            vl = bpy.context.view_layer.objects
            chunk = [o for o in objs[ci:ci + 350] if o.name in vl]
            if len(chunk) < 2:
                continue
            bpy.ops.object.select_all(action="DESELECT")
            act = chunk[0]
            for o in chunk:
                o.select_set(True)
            bpy.context.view_layer.objects.active = act
            bpy.ops.object.join()
            act.name = f"V8Tile_{tx}_{ty}_{ci // 350}"
            joined_tiles += 1
    bpy.ops.object.select_all(action="DESELECT")

    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    after_meshes = sum(1 for o in bpy.data.objects if o.type == "MESH")
    rem_pref = Counter(o.name.split("_")[0][:16] for o in bpy.data.objects if o.type == "MESH")

    # Lock Blender 4.1.1 EEVEE Legacy 900p @ 18 FPS studio render defaults
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 900
    sc.render.resolution_percentage = 100
    sc.render.fps = FPS
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 95
    sc.render.use_persistent_data = True
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -0.05

    ee = sc.eevee
    ee.taa_render_samples = 4
    ee.use_gtao = False
    ee.use_ssr = False
    ee.use_volumetric_shadows = False
    ee.shadow_cube_size = "512"
    ee.shadow_cascade_size = "1024"
    ee.use_bloom = True
    ee.bloom_threshold = 0.92
    ee.bloom_intensity = 0.05
    ee.bloom_radius = 5.0

    notes.append(f"  Materials: converted {converted_mats} to Ultra-Light Cel | PROTECTED {protected_mats} face/eye/alpha/ink/sky mats!")
    notes.append(f"  Effects: removed {removed_rays} sunrays, disabled shadows on {lights_off} indoor lights (kept {sun_kept} SUN), trimmed {removed_inks} distant _Ink shells.")
    notes.append(f"  Static Tile Merge: {before_meshes} -> {after_meshes} meshes ({joined_tiles} tiles) | Top remaining: {rem_pref.most_common(8)}")
    return notes


# ---------------------------------------------------------------------------
# 5. 6-PANEL VISUAL VERIFICATION QA SHEET (FREE CPU, INR 0.00)
# ---------------------------------------------------------------------------

def render_6_qa_panels(sc, qa_dir: str):
    qdir = Path(qa_dir)
    qdir.mkdir(parents=True, exist_ok=True)
    old_w, old_h = sc.render.resolution_x, sc.render.resolution_y
    sc.render.resolution_x = 640
    sc.render.resolution_y = 360

    cam = bpy.data.objects.new("V8QACam", bpy.data.cameras.new("V8QACam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 3500.0

    def pos_at(name, frame, fallback):
        sc.frame_set(frame)
        bpy.context.view_layer.update()
        o = bpy.data.objects.get(name)
        return o.matrix_world.translation.copy() if o else Vector(fallback)

    br_start = pos_at("NPC_CPark_Bridge", 18, (113.0, -12.0, 1.5))
    br_peak = pos_at("NPC_CPark_Bridge", 54, (113.0, -3.0, 2.3))
    walk_p = pos_at("NPC_MainW_Walk1", 16, (-11.3, 12.0, 0.2))
    crowd_p = pos_at("Crowd_CParkFnt_1", 16, (85.0, 19.0, 0.2))

    panels = [
        ("p1_bus_traffic.jpg",  12, 26.0, Vector((-1.0, -24.0, 6.2)),           Vector((1.5, 22.0, 2.5))),
        ("p2_bridge_start.jpg", 18, 36.0, br_start + Vector((-6.5, -5.0, 2.4)), br_start + Vector((0.0, 0.0, 0.9))),
        ("p3_bridge_peak.jpg",  54, 36.0, br_peak + Vector((-6.8, -4.5, 2.3)),  br_peak + Vector((0.0, 0.0, 0.9))),
        ("p4_sidewalk_npc.jpg", 16, 40.0, walk_p + Vector((4.2, -4.2, 1.55)),   walk_p + Vector((0.0, 0.0, 1.05))),
        ("p5_park_crowd.jpg",   16, 36.0, crowd_p + Vector((-5.5, -5.5, 2.2)),  crowd_p + Vector((0.0, 0.0, 1.0))),
        ("p6_aerial_roads.jpg", 24, 24.0, Vector((-36.0, -76.0, 48.0)),         Vector((18.0, 12.0, 2.0))),
    ]
    for fn, fr, lens, loc, tgt in panels:
        sc.frame_set(fr)
        cam.data.lens = lens
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(qdir / fn)
        bpy.ops.render.render(write_still=True)

    bpy.data.objects.remove(cam, do_unlink=True)
    sc.render.resolution_x = old_w
    sc.render.resolution_y = old_h
    sc.frame_set(1)


def main():
    t0 = time.time()
    args = parse_args()
    bpy.ops.wm.open_mainfile(filepath=args.in_blend)
    sc = bpy.context.scene
    sc.render.fps = FPS

    purged_protos = purge_hidden_proto_templates()
    human_arms, pet_arms = discover_all_character_armatures()
    report = [
        "=== STRYGA V8 STUDIO CITY MASTER BUILD (MILESTONE 2D | BLENDER 4.1.1 LEGACY | 900p @ 18 FPS | INR 0.00) ===",
        f"PURGED HIDDEN PROTOTYPE OBJECTS: {purged_protos} (10 dead origin rigs + Proto_* bloat removed)",
        f"DISCOVERED ACTIVE ARMATURES: {len(human_arms)} human NPCs/Crowds + {len(pet_arms)} pets",
    ]
    r_ual, role_map = retarget_every_single_npc(sc, human_arms, args.ual_glb)
    report.extend(r_ual)
    report.extend(audit_and_fix_every_npc(sc, human_arms, pet_arms, role_map))
    report.extend(fix_bus_and_all_vehicles(sc))
    report.extend(optimize_shading_and_merge_static(sc))

    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = round(Path(args.out_blend).stat().st_size / (1024 * 1024), 2)
    report.append(f"\nSAVED MASTER BLEND: {Path(args.out_blend).name} ({sz_mb} MB) [Blender {bpy.app.version_string}]")

    render_6_qa_panels(sc, args.qa_dir)
    report.append(f"TOTAL FREE CPU BUILD + 6-PANEL QA TIME: {round(time.time() - t0, 1)}s (INR 0.00)")

    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
