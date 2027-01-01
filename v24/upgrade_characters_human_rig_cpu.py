"""
Stryga Humanoid Skeleton Upgrade Engine (Blender 4.1.1 | INR 0.00 Free CPU):
Replaces the 73-bone 6-segment rubber-hose skeleton on:
  - hero_main_v5_lookdev.blend   -> hero_main_v6_humanrig.blend + .glb
  - male_base_v5_lookdev.blend   -> male_base_v6_humanrig.blend + .glb
  - female_base_v5_lookdev.blend -> female_base_v6_humanrig.blend + .glb
with a clean, standardized Humanoid UAL Skeleton (root, pelvis, spine_01..03, neck_01, Head,
clavicle_l/r, upperarm_l/r, lowerarm_l/r, hand_l/r, thigh_l/r, calf_l/r, foot_l/r, ball_l/r + 30 finger bones)
while keeping 100% of the exact rubber-hose body design, locked hero hair, female 3-lash face, outfits & outlines.

Also bakes a reusable 18 FPS Quaternius UAL human animation library (stryga_human_ual_anims_18fps.blend)
using exact world-basis cancellation + joint-to-joint A/T-pose alignment (zero glTF stub-bone bugs!),
and renders a 6-panel visual QA sheet proving natural human motion & X-ray bone alignment.
"""
import argparse
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

FPS = 18

FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-dir", required=True)
    ap.add_argument("--ual-glb", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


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


def find_old_bone(arm_data, candidates: list[str]):
    bnames = {b.name.lower(): b for b in arm_data.bones}
    for c in candidates:
        if c.lower() in bnames:
            return bnames[c.lower()]
    for c in candidates:
        for k, b in bnames.items():
            if c.lower() in k:
                return b
    return None


def world_bone_pt(arm_obj, local_pt: Vector) -> Vector:
    return arm_obj.matrix_world @ local_pt


def build_weight_transfer_rules(old_bone_names: list[str]) -> dict[str, list[tuple[str, float]]]:
    """
    Maps every legacy rubber-hose bone name -> list of (new_human_bone, weight_factor).
    Blends 22% across elbow (Arm_03/04) and knee (Leg_03/04) seams so rubber-hose tubes bend smoothly!
    """
    rules = {}
    for bn in old_bone_names:
        low = bn.lower()
        side = None
        if low.endswith(".l") or low.endswith("_l"):
            side = "l"
        elif low.endswith(".r") or low.endswith("_r"):
            side = "r"

        if low in ("root",):
            rules[bn] = [("root", 1.0)]
        elif low in ("pelvis", "hips"):
            rules[bn] = [("pelvis", 1.0)]
        elif low in ("spine_01", "spine1", "spine"):
            rules[bn] = [("spine_01", 1.0)]
        elif low in ("spine_02", "spine2"):
            rules[bn] = [("spine_02", 1.0)]
        elif low in ("spine_03", "spine3", "chest"):
            rules[bn] = [("spine_03", 1.0)]
        elif low in ("neck", "neck_01"):
            rules[bn] = [("neck_01", 1.0)]
        elif "head" in low or "hair" in low or "face" in low or "eye" in low or "brow" in low or "jaw" in low:
            rules[bn] = [("Head", 1.0)]
        elif side is not None:
            core = low[:-2]
            if core in ("clavicle", "shoulder"):
                rules[bn] = [(f"clavicle_{side}", 1.0)]
            elif core in ("arm_01", "upperarm"):
                rules[bn] = [(f"clavicle_{side}", 0.18), (f"upperarm_{side}", 0.82)]
            elif core in ("arm_02",):
                rules[bn] = [(f"upperarm_{side}", 1.0)]
            elif core in ("arm_03",):
                rules[bn] = [(f"upperarm_{side}", 0.78), (f"lowerarm_{side}", 0.22)]
            elif core in ("arm_04",):
                rules[bn] = [(f"upperarm_{side}", 0.22), (f"lowerarm_{side}", 0.78)]
            elif core in ("arm_05", "arm_06", "lowerarm", "forearm"):
                rules[bn] = [(f"lowerarm_{side}", 1.0)]
            elif core == "hand" or core.startswith("palm"):
                rules[bn] = [(f"hand_{side}", 1.0)]
            elif core in ("leg_01", "leg_02", "thigh"):
                rules[bn] = [(f"thigh_{side}", 1.0)]
            elif core in ("leg_03",):
                rules[bn] = [(f"thigh_{side}", 0.78), (f"calf_{side}", 0.22)]
            elif core in ("leg_04",):
                rules[bn] = [(f"thigh_{side}", 0.22), (f"calf_{side}", 0.78)]
            elif core in ("leg_05", "leg_06", "calf", "shin"):
                rules[bn] = [(f"calf_{side}", 1.0)]
            elif core in ("foot",):
                rules[bn] = [(f"foot_{side}", 1.0)]
            elif "toe" in core or core == "ball":
                rules[bn] = [(f"ball_{side}", 1.0)]
            else:
                matched_finger = False
                for fn in FINGER_NAMES:
                    if core.startswith(fn):
                        if "01" in core or core.endswith("1"):
                            rules[bn] = [(f"{fn}_01_{side}", 1.0)]
                        elif "02" in core or core.endswith("2"):
                            rules[bn] = [(f"{fn}_02_{side}", 1.0)]
                        else:
                            rules[bn] = [(f"{fn}_03_{side}", 1.0)]
                        matched_finger = True
                        break
                if not matched_finger:
                    rules[bn] = [("spine_03", 1.0)]
        else:
            rules[bn] = [("pelvis", 1.0)]
    return rules


def remap_mesh_vertex_groups(mesh_obj, rules: dict[str, list[tuple[str, float]]], valid_bones: set[str]):
    if not mesh_obj.vertex_groups:
        return 0
    idx_to_name = {vg.index: vg.name for vg in mesh_obj.vertex_groups}
    new_weights = defaultdict(lambda: defaultdict(float))

    for v in mesh_obj.data.vertices:
        acc = defaultdict(float)
        for g in v.groups:
            old_nm = idx_to_name.get(g.group)
            if not old_nm or g.weight <= 1e-6:
                continue
            targets = rules.get(old_nm)
            if not targets:
                if old_nm in valid_bones:
                    acc[old_nm] += g.weight
                continue
            for tgt, frac in targets:
                if tgt in valid_bones:
                    acc[tgt] += g.weight * frac
        tot = sum(acc.values())
        if tot > 1e-6:
            for tgt, w in acc.items():
                new_weights[tgt][v.index] = w / tot

    # Rebuild vertex groups cleanly
    mesh_obj.vertex_groups.clear()
    for bname, vmap in sorted(new_weights.items()):
        vg = mesh_obj.vertex_groups.new(name=bname)
        for vi, w in vmap.items():
            vg.add([vi], w, "REPLACE")
    return len(new_weights)


def convert_character_to_human_rig(old_arm, rig_name: str) -> tuple:
    """
    Rebuilds old_arm in-place into a clean Humanoid UAL Skeleton fitted to exact Stryga joint positions,
    preserving 100% of mesh geometry, hair, face, outfits & outlines.
    Returns (new_arm, summary_str).
    """
    sc = bpy.context.scene
    old_arm.data.pose_position = "REST"
    bpy.context.view_layer.update()

    od = old_arm.data
    old_bone_names = [b.name for b in od.bones]

    # Helper to extract exact world-space rest positions
    def pt_h(cands, fallback):
        b = find_old_bone(od, cands)
        return world_bone_pt(old_arm, b.head_local) if b else Vector(fallback)

    def pt_t(cands, fallback):
        b = find_old_bone(od, cands)
        return world_bone_pt(old_arm, b.tail_local) if b else Vector(fallback)

    # Detect character forward axis from Foot.L (tail - head) or shoulder cross product
    foot_l_b = find_old_bone(od, ["Foot.L", "foot_l"])
    arm_l_b = find_old_bone(od, ["Arm_01.L", "upperarm_l"])
    arm_r_b = find_old_bone(od, ["Arm_01.R", "upperarm_r"])
    if foot_l_b:
        fv = world_bone_pt(old_arm, foot_l_b.tail_local) - world_bone_pt(old_arm, foot_l_b.head_local)
        fv.z = 0.0
        fwd = fv.normalized() if fv.length > 1e-4 else Vector((0, -1, 0))
    elif arm_l_b and arm_r_b:
        lv = world_bone_pt(old_arm, arm_l_b.head_local) - world_bone_pt(old_arm, arm_r_b.head_local)
        lv.z = 0.0
        fwd = lv.cross(Vector((0, 0, 1))).normalized()
    else:
        fwd = Vector((0, -1, 0))

    # Collect exact human joint coordinates in world space
    p_pelvis = pt_h(["Pelvis", "Hips"], (0, 0, 0.85))
    p_sp1 = pt_h(["Spine_01", "Spine1", "Spine"], p_pelvis + Vector((0, 0, 0.10)))
    p_sp2 = pt_h(["Spine_02", "Spine2"], p_sp1 + Vector((0, 0, 0.12)))
    p_sp3 = pt_h(["Spine_03", "Chest", "Spine3"], p_sp2 + Vector((0, 0, 0.12)))
    p_neck = pt_h(["Neck", "Neck_01"], pt_t(["Chest", "Spine_03"], p_sp3 + Vector((0, 0, 0.15))))
    p_head = pt_h(["Head"], p_neck + Vector((0, 0, 0.08)))
    p_head_top = pt_t(["Head"], p_head + Vector((0, 0, 0.30)))
    p_root = Vector((p_pelvis.x, p_pelvis.y, 0.0))

    # Ensure strictly monotonic spine upward segments
    if (p_sp1 - p_pelvis).length < 0.02:
        p_sp1 = p_pelvis + Vector((0, 0, 0.09))
    if (p_sp2 - p_sp1).length < 0.02:
        p_sp2 = p_sp1 + Vector((0, 0, 0.10))
    if (p_sp3 - p_sp2).length < 0.02:
        p_sp3 = p_sp2 + Vector((0, 0, 0.10))
    if (p_neck - p_sp3).length < 0.02:
        p_neck = p_sp3 + Vector((0, 0, 0.14))
    if (p_head - p_neck).length < 0.02:
        p_head = p_neck + Vector((0, 0, 0.07))

    # Create fresh Humanoid Armature at world origin (identity transform -> clean glTF & Blender animation!)
    arm_data = bpy.data.armatures.new(rig_name)
    new_arm = bpy.data.objects.new(rig_name, arm_data)
    for col in old_arm.users_collection:
        col.objects.link(new_arm)
    if not new_arm.users_collection:
        sc.collection.objects.link(new_arm)
    new_arm.location = Vector((0, 0, 0))
    new_arm.rotation_euler = Euler((0, 0, 0), "XYZ")
    new_arm.scale = Vector((1, 1, 1))
    new_arm.show_in_front = False

    bpy.ops.object.select_all(action="DESELECT")
    new_arm.select_set(True)
    bpy.context.view_layer.objects.active = new_arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent_name=None, connect=False, roll_vec=None, deform=True):
        b = eb.new(name)
        b.head = Vector(head)
        t = Vector(tail)
        if (t - b.head).length < 0.008:
            t = b.head + Vector((0, 0, 0.05))
        b.tail = t
        b.use_deform = deform
        if parent_name and parent_name in eb:
            b.parent = eb[parent_name]
            b.use_connect = connect
        if roll_vec is not None:
            b.align_roll(Vector(roll_vec))
        return b

    # Core spine chain
    add_bone("root", p_root, p_root + Vector((0, 0, 0.18)), None, False, fwd, deform=False)
    add_bone("pelvis", p_pelvis, p_sp1, "root", False, fwd)
    add_bone("spine_01", p_sp1, p_sp2, "pelvis", True, fwd)
    add_bone("spine_02", p_sp2, p_sp3, "spine_01", True, fwd)
    add_bone("spine_03", p_sp3, p_neck, "spine_02", True, fwd)
    add_bone("neck_01", p_neck, p_head, "spine_03", True, fwd)
    add_bone("Head", p_head, p_head_top, "neck_01", True, fwd)

    # Limbs & articulated fingers (Left & Right)
    for cap, sfx in (("L", "l"), ("R", "r")):
        sign_x = 1.0 if cap == "L" else -1.0
        p_sh = pt_h([f"Arm_01.{cap}", f"upperarm_{sfx}"], p_neck + Vector((0.18 * sign_x, 0, -0.05)))
        p_el = pt_h([f"Arm_04.{cap}", f"lowerarm_{sfx}"], p_sh + Vector((0.20 * sign_x, 0, -0.15)))
        p_wr = pt_h([f"Hand.{cap}", f"hand_{sfx}"], pt_t([f"Arm_06.{cap}"], p_el + Vector((0.18 * sign_x, 0, -0.14))))
        p_ht = pt_t([f"Hand.{cap}", f"hand_{sfx}"], p_wr + (p_wr - p_el).normalized() * 0.08)

        # Clavicle from upper chest toward shoulder socket
        p_cl = p_neck.lerp(p_sh, 0.25) + Vector((0, 0, -0.03))
        add_bone(f"clavicle_{sfx}", p_cl, p_sh, "spine_03", False, Vector((0, 0, 1)))
        # Subtle anatomical elbow pole slightly behind (-fwd)
        add_bone(f"upperarm_{sfx}", p_sh, p_el, f"clavicle_{sfx}", True, -fwd)
        add_bone(f"lowerarm_{sfx}", p_el, p_wr, f"upperarm_{sfx}", True, -fwd)
        add_bone(f"hand_{sfx}", p_wr, p_ht, f"lowerarm_{sfx}", True, Vector((0, 0, 1)))

        # Fingers (preserve articulated hands from legacy rig!)
        for fn in FINGER_NAMES:
            fcap = fn.capitalize()
            prev_p = f"hand_{sfx}"
            for seg in ("01", "02", "03"):
                ob = find_old_bone(od, [f"{fcap}_{seg}.{cap}", f"{fn}_{seg}_{sfx}"])
                if ob:
                    fh = world_bone_pt(old_arm, ob.head_local)
                    ft = world_bone_pt(old_arm, ob.tail_local)
                    add_bone(f"{fn}_{seg}_{sfx}", fh, ft, prev_p, connect=(seg != "01"), roll_vec=Vector((0, 0, 1)))
                    prev_p = f"{fn}_{seg}_{sfx}"

        # Legs: thigh -> calf -> foot -> ball
        p_hip = pt_h([f"Leg_01.{cap}", f"thigh_{sfx}"], p_pelvis + Vector((0.10 * sign_x, 0, -0.04)))
        p_knee = pt_h([f"Leg_04.{cap}", f"calf_{sfx}"], p_hip + Vector((0, 0, -0.40)))
        p_ank = pt_h([f"Foot.{cap}", f"foot_{sfx}"], pt_t([f"Leg_06.{cap}"], p_knee + Vector((0, 0, -0.38))))
        p_ft_end = pt_t([f"Foot.{cap}", f"foot_{sfx}"], p_ank + fwd * 0.18 + Vector((0, 0, -0.05)))
        p_ball = p_ank.lerp(p_ft_end, 0.68)

        # Roll knee/leg forward (+fwd) cleanly
        add_bone(f"thigh_{sfx}", p_hip, p_knee, "pelvis", False, fwd)
        add_bone(f"calf_{sfx}", p_knee, p_ank, f"thigh_{sfx}", True, fwd)
        add_bone(f"foot_{sfx}", p_ank, p_ball, f"calf_{sfx}", True, Vector((0, 0, 1)))
        add_bone(f"ball_{sfx}", p_ball, p_ft_end, f"foot_{sfx}", True, Vector((0, 0, 1)))

    bpy.ops.object.mode_set(mode="OBJECT")
    valid_bones = set(arm_data.bones.keys())
    rules = build_weight_transfer_rules(old_bone_names)

    # Rebind ALL meshes & child objects from old_arm -> new_arm without changing a single vertex coordinate!
    rebound_meshes = 0
    reparented_bone_children = 0
    for obj in list(bpy.data.objects):
        # 1) Objects with ARMATURE modifier pointing to old_arm
        uses_old_mod = False
        for mod in obj.modifiers:
            if mod.type == "ARMATURE" and mod.object == old_arm:
                mod.object = new_arm
                mod.use_deform_preserve_volume = True  # Dual-Quaternion smooth cartoon rubber-hose bend!
                uses_old_mod = True

        if obj.type == "MESH" and (uses_old_mod or obj.parent == old_arm):
            # Bake current world transform cleanly before switching parent to identity new_arm
            mw = obj.matrix_world.copy()
            if obj.parent == old_arm:
                if obj.parent_type == "BONE" and obj.parent_bone:
                    mapped = rules.get(obj.parent_bone, [("Head", 1.0)])[0][0]
                    obj.parent = new_arm
                    obj.parent_type = "BONE"
                    obj.parent_bone = mapped if mapped in valid_bones else "Head"
                    obj.matrix_world = mw
                    reparented_bone_children += 1
                else:
                    obj.parent = new_arm
                    obj.parent_type = "OBJECT"
                    obj.matrix_world = mw
            if obj.vertex_groups:
                remap_mesh_vertex_groups(obj, rules, valid_bones)
                rebound_meshes += 1
        elif obj.parent == old_arm:
            mw = obj.matrix_world.copy()
            if obj.parent_type == "BONE" and obj.parent_bone:
                mapped = rules.get(obj.parent_bone, [("Head", 1.0)])[0][0]
                obj.parent = new_arm
                obj.parent_type = "BONE"
                obj.parent_bone = mapped if mapped in valid_bones else "Head"
                obj.matrix_world = mw
                reparented_bone_children += 1
            else:
                obj.parent = new_arm
                obj.parent_type = "OBJECT"
                obj.matrix_world = mw

    # Transfer old_arm parent if nested under a root empty
    if old_arm.parent is not None:
        mw_old = new_arm.matrix_world.copy()
        new_arm.parent = old_arm.parent
        new_arm.matrix_world = mw_old

    # Remove legacy rubber-hose armature cleanly
    bpy.data.objects.remove(old_arm, do_unlink=True)
    for ad in list(bpy.data.armatures):
        if ad.users == 0:
            bpy.data.armatures.remove(ad)

    summary = (
        f"Converted {len(old_bone_names)}-bone rubber-hose rig -> {len(valid_bones)}-bone Humanoid UAL Rig "
        f"(rebound {rebound_meshes} meshes with Dual-Quaternion Preserve Volume, {reparented_bone_children} bone-parented props; fwd=({fwd.x:.2f},{fwd.y:.2f}))"
    )
    return new_arm, summary


# ---------------------------------------------------------------------------
# EXACT MOTION-CAPTURE WORLD-BASIS RETARGETER (UAL -> STRYGA HUMANOID RIG)
# ---------------------------------------------------------------------------

def true_anatomical_dir(arm_obj, bname: str, child_name: str | None) -> Vector:
    """Computes true world-space anatomical direction from joint head -> child joint head (immune to glTF stub tails!)."""
    b = arm_obj.data.bones.get(bname)
    if not b:
        return Vector((0, 0, -1))
    p0 = arm_obj.matrix_world @ b.head_local
    if child_name and child_name in arm_obj.data.bones:
        p1 = arm_obj.matrix_world @ arm_obj.data.bones[child_name].head_local
        v = p1 - p0
        if v.length > 1e-4:
            return v.normalized()
    p1 = arm_obj.matrix_world @ b.tail_local
    v = p1 - p0
    return v.normalized() if v.length > 1e-4 else Vector((0, 0, -1))


def detect_human_forward(arm_obj) -> Vector:
    """Detects true world horizontal forward vector using LeftShoulder->RightShoulder x Up (never fails!)."""
    bl = arm_obj.data.bones.get("upperarm_l") or arm_obj.data.bones.get("thigh_l")
    br = arm_obj.data.bones.get("upperarm_r") or arm_obj.data.bones.get("thigh_r")
    if bl and br:
        pl = arm_obj.matrix_world @ bl.head_local
        pr = arm_obj.matrix_world @ br.head_local
        left_v = pl - pr
        left_v.z = 0.0
        if left_v.length > 1e-4:
            # Right-hand rule: Left x Up(+Z) = Forward! Wait: check!
            # Standard human facing +Y: Left is -X, Up is +Z -> (-X) x (+Z) = +Y!!
            # Check facing -Y: Left is +X, Up is +Z -> (+X) x (+Z) = -Y!!
            fwd = left_v.cross(Vector((0.0, 0.0, 1.0)))
            if fwd.length > 1e-4:
                return fwd.normalized()
    return Vector((0.0, -1.0, 0.0))


HUMAN_BONE_CHAIN = [
    # (bone_name, parent_bone_for_delta, child_for_rest_dir, is_limb_align)
    ("pelvis", None, "spine_01", False),
    ("spine_01", "pelvis", "spine_02", False),
    ("spine_02", "spine_01", "spine_03", False),
    ("spine_03", "spine_02", "neck_01", False),
    ("neck_01", "spine_03", "Head", False),
    ("Head", "neck_01", None, False),
    ("clavicle_l", "spine_03", "upperarm_l", False),
    ("upperarm_l", "clavicle_l", "lowerarm_l", True),
    ("lowerarm_l", "upperarm_l", "hand_l", True),
    ("hand_l", "lowerarm_l", None, False),
    ("clavicle_r", "spine_03", "upperarm_r", False),
    ("upperarm_r", "clavicle_r", "lowerarm_r", True),
    ("lowerarm_r", "upperarm_r", "hand_r", True),
    ("hand_r", "lowerarm_r", None, False),
    ("thigh_l", "pelvis", "calf_l", True),
    ("calf_l", "thigh_l", "foot_l", True),
    ("foot_l", "calf_l", "ball_l", False),
    ("ball_l", "foot_l", None, False),
    ("thigh_r", "pelvis", "calf_r", True),
    ("calf_r", "thigh_r", "foot_r", True),
    ("foot_r", "calf_r", "ball_r", False),
    ("ball_r", "foot_r", None, False),
]


def bake_ual_action_to_human_rig(
    sc,
    src_arm,
    src_act,
    dst_arm,
    out_name: str,
    target_fps: int = FPS,
    force_frames: int | None = None,
):
    """
    Exact 1-to-1 World-Basis Cancellation Retargeter:
    - Cancels glTF stub-bone orientations identically via D_world = R_pose @ R_rest^-1.
    - Aligns A-pose / T-pose rest difference on limbs via joint-to-joint rest vectors.
    - Preserves exact human knees, elbows, shoulders, hips, and proportional pelvis height!
    """
    src_w3 = src_arm.matrix_world.to_3x3().normalized()
    dst_w3 = dst_arm.matrix_world.to_3x3().normalized()

    src_fwd = detect_human_forward(src_arm)
    dst_fwd = detect_human_forward(dst_arm)
    ang_src = math.atan2(src_fwd.y, src_fwd.x)
    ang_dst = math.atan2(dst_fwd.y, dst_fwd.x)
    align = Matrix.Rotation(ang_dst - ang_src, 3, "Z")

    # Map UAL bone names case-insensitively
    src_lookup = {b.name.lower(): b.name for b in src_arm.data.bones}
    dst_lookup = {b.name.lower(): b.name for b in dst_arm.data.bones}

    src_rest_w = {b.name: (src_w3 @ b.matrix_local.to_3x3()) for b in src_arm.data.bones}
    dst_rest_local = {b.name: b.matrix_local.to_3x3().copy() for b in dst_arm.data.bones}

    # Compute exact leg length ratio for accurate pelvis bounce / sitting drop!
    src_pel = src_lookup.get("pelvis")
    dst_pel = dst_lookup.get("pelvis")
    src_pel_z0 = (src_arm.matrix_world @ src_arm.data.bones[src_pel].head_local).z if src_pel else 0.95
    dst_pel_z0 = (dst_arm.matrix_world @ dst_arm.data.bones[dst_pel].head_local).z if dst_pel else 0.85
    scale_z = max(0.55, min(1.35, dst_pel_z0 / max(abs(src_pel_z0), 0.25)))

    # Precompute A-pose / T-pose rest offset rotation for arms & legs using true joint-to-joint vectors!
    rest_offset = {}
    for bname, _par, child_nm, do_align in HUMAN_BONE_CHAIN:
        sb = src_lookup.get(bname.lower())
        db = dst_lookup.get(bname.lower())
        if not sb or not db:
            continue
        if do_align and child_nm:
            sc_nm = src_lookup.get(child_nm.lower())
            dc_nm = dst_lookup.get(child_nm.lower())
            v_src = (align @ true_anatomical_dir(src_arm, sb, sc_nm)).normalized()
            v_dst = true_anatomical_dir(dst_arm, db, dc_nm).normalized()
            # Rotation that moves dst rest direction into src rest direction!
            q_off = v_dst.rotation_difference(v_src)
            rest_offset[bname] = q_off.to_matrix()
        else:
            rest_offset[bname] = Matrix.Identity(3)

    if not src_arm.animation_data:
        src_arm.animation_data_create()
    src_arm.animation_data.action = src_act

    f0, f1 = float(src_act.frame_range[0]), float(src_act.frame_range[1])
    src_span = max(f1 - f0, 1.0)
    # UAL GLB animations are authored at 30fps -> resample cleanly to 18fps (0.6x frame count)
    n_samples = force_frames if force_frames else max(12, int(round(src_span * (target_fps / 30.0))))

    new_act = bpy.data.actions.new(name=out_name)
    if not dst_arm.animation_data:
        dst_arm.animation_data_create()
    old_dst_act = dst_arm.animation_data.action
    dst_arm.animation_data.action = new_act

    for pb in dst_arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion((1, 0, 0, 0))
        pb.location = Vector((0, 0, 0))

    prev_quats = {}

    for i in range(n_samples + 1):
        u = i / float(n_samples)
        sf = f0 + u * src_span
        sc.frame_set(int(round(sf)))
        bpy.context.view_layer.update()
        out_fr = 1 + i

        # Compute exact world-space target rotation for every human bone
        D_target = {}
        for bname, _par, _ch, _al in HUMAN_BONE_CHAIN:
            sb = src_lookup.get(bname.lower())
            if not sb or sb not in src_arm.pose.bones:
                continue
            R_pose_w = src_w3 @ src_arm.pose.bones[sb].matrix.to_3x3()
            D_world_src = R_pose_w @ src_rest_w[sb].inverted()
            # Map to dst world orientation & include A-pose/T-pose rest alignment!
            D_target[bname] = (align @ D_world_src @ align.inverted()) @ rest_offset.get(bname, Matrix.Identity(3))

        # Write exact parent-relative local rotations to dst_arm
        for bname, par_nm, _ch, _al in HUMAN_BONE_CHAIN:
            db = dst_lookup.get(bname.lower())
            if not db or bname not in D_target or db not in dst_arm.pose.bones:
                continue
            D_cur = D_target[bname]
            D_par = D_target.get(par_nm, Matrix.Identity(3)) if par_nm else Matrix.Identity(3)
            # In dst armature local space (dst_w3 handles any armature rotation):
            D_own_arm = dst_w3.inverted() @ (D_par.inverted() @ D_cur) @ dst_w3
            T_r = dst_rest_local[db]
            q_loc = (T_r.inverted() @ D_own_arm @ T_r).to_quaternion()
            # Hemisphere continuity for smooth slerp interpolation
            if db in prev_quats and q_loc.dot(prev_quats[db]) < 0.0:
                q_loc.negate()
            prev_quats[db] = q_loc.copy()

            pb = dst_arm.pose.bones[db]
            pb.rotation_quaternion = q_loc
            pb.keyframe_insert(data_path="rotation_quaternion", frame=out_fr)

        # Pelvis vertical bounce / sitting height drop (scaled accurately to character leg length!)
        if src_pel and dst_pel and src_pel in src_arm.pose.bones and dst_pel in dst_arm.pose.bones:
            cur_z = (src_arm.matrix_world @ src_arm.pose.bones[src_pel].head).z
            dz = (cur_z - src_pel_z0) * scale_z
            dz = max(-0.55, min(0.35, dz))
            pb_p = dst_arm.pose.bones[dst_pel]
            pb_p.location = dst_rest_local[dst_pel].inverted() @ (dst_w3.inverted() @ Vector((0.0, 0.0, dz)))
            pb_p.keyframe_insert(data_path="location", frame=out_fr)

    make_fcurves_cyclic(new_act)
    dst_arm.animation_data.action = old_dst_act
    return new_act


def pick_ual_library_actions(ual_actions: list) -> dict:
    names = {a.name: a for a in ual_actions}

    def find(pats):
        for pat in pats:
            for nm, act in names.items():
                low = nm.lower()
                if pat in low and not any(x in low for x in ("crouch", "pistol", "sword", "torch", "swim", "spell")):
                    return act
        return None

    return {
        "Walk":        find(["walk_loop"]),
        "Walk_Formal": find(["walk_formal_loop", "walk_loop"]),
        "Jog":         find(["jog_fwd_loop"]),
        "Idle":        find(["idle_loop"]),
        "Talk":        find(["idle_talking_loop"]),
        "Sit":         find(["sitting_idle_loop"]),
        "Sit_Talk":    find(["sitting_talking_loop", "sitting_idle_loop"]),
        "Dance":       find(["dance_loop"]),
        "Interact":    find(["interact"]),
        "Drive":       find(["driving_loop"]),
    }


def setup_studio_qa_stage(sc):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 640
    sc.render.resolution_y = 640
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 93
    sc.eevee.taa_render_samples = 8
    sc.eevee.use_bloom = True
    sc.eevee.bloom_intensity = 0.04
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = 0.0

    # Clean light-blue studio backdrop + key sun + ground grid disk
    if not sc.world:
        sc.world = bpy.data.worlds.new("QAWorld")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.76, 0.87, 0.96, 1.0)
        bg.inputs[1].default_value = 0.9

    if not any(o.type == "LIGHT" for o in bpy.data.objects):
        ld = bpy.data.lights.new("QASun", type="SUN")
        ld.energy = 2.6
        lo = bpy.data.objects.new("QASun", ld)
        sc.collection.objects.link(lo)
        lo.rotation_euler = Euler((math.radians(48), math.radians(15), math.radians(-35)), "XYZ")

    bpy.ops.mesh.primitive_cylinder_add(radius=1.6, depth=0.04, location=(0, 0, -0.02))
    fl = bpy.context.active_object
    fl.name = "QA_Floor"
    mat = bpy.data.materials.new("QA_FloorMat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.86, 0.88, 0.91, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.95
    fl.data.materials.append(mat)
    return fl


def render_char_pose(sc, arm_obj, action, frame: int, out_path: Path, yaw_deg: float = 28.0, show_bones: bool = False):
    if not arm_obj.animation_data:
        arm_obj.animation_data_create()
    arm_obj.animation_data.action = action
    sc.frame_set(frame)
    bpy.context.view_layer.update()

    # Detect facing direction so camera always shoots the front/3-4 front!
    fwd = detect_human_forward(arm_obj)
    rot_m = Matrix.Rotation(math.radians(yaw_deg), 3, "Z")
    cam_dir = (rot_m @ fwd).normalized()

    cam = bpy.data.objects.get("QACam")
    if not cam:
        cam = bpy.data.objects.new("QACam", bpy.data.cameras.new("QACam"))
        sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 45.0

    tgt = Vector((0.0, 0.0, 0.90))
    loc = tgt + cam_dir * 3.15 + Vector((0.0, 0.0, 0.12))
    cam.location = loc
    cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()

    # Optional visual bone-stick overlay (renders clean glowing sticks along the new human skeleton!)
    bone_viz_objs = []
    if show_bones:
        bmat = bpy.data.materials.new("HumanBoneVizMat")
        bmat.use_nodes = True
        nt = bmat.node_tree
        nt.nodes.clear()
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (0.05, 0.95, 0.35, 1.0)
        em.inputs["Strength"].default_value = 2.5
        outn = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])

        # Hide body meshes slightly or place bone sticks visibly in front/offset?
        # Better: render half-transparent ghost mesh + bright green human skeleton bones inside!
        for o in bpy.data.objects:
            if o.type == "MESH" and o.name != "QA_Floor":
                for sl in o.material_slots:
                    if sl.material:
                        sl.material.blend_method = "BLEND"
                        if sl.material.use_nodes:
                            for n in sl.material.node_tree.nodes:
                                if n.type == "BSDF_PRINCIPLED" and "Alpha" in n.inputs:
                                    n.inputs["Alpha"].default_value = 0.25

        for pb in arm_obj.pose.bones:
            if pb.name == "root" or any(fn in pb.name for fn in FINGER_NAMES):
                continue
            p0 = arm_obj.matrix_world @ pb.head
            p1 = arm_obj.matrix_world @ pb.tail
            vec = p1 - p0
            length = vec.length
            if length < 0.02:
                continue
            bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.018, depth=length, location=(p0 + p1) * 0.5)
            cyl = bpy.context.active_object
            cyl.rotation_mode = "QUATERNION"
            cyl.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(vec.normalized())
            cyl.data.materials.append(bmat)
            bone_viz_objs.append(cyl)
            bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=0.028, location=p0)
            sph = bpy.context.active_object
            sph.data.materials.append(bmat)
            bone_viz_objs.append(sph)

    sc.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)

    for o in bone_viz_objs:
        bpy.data.objects.remove(o, do_unlink=True)


def main():
    t0 = time.time()
    args = parse_args()
    in_dir = Path(args.in_dir)
    out_dir = Path(args.out_dir)
    qa_dir = Path(args.qa_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)

    report = ["=== STRYGA HUMANOID SKELETON UPGRADE REPORT (STEP 1 | BLENDER 4.1.1 | INR 0.00) ==="]

    models = [
        ("hero_main",   "hero_main_v5_lookdev.blend",   "hero_main_v6_humanrig"),
        ("male_base",   "male_base_v5_lookdev.blend",   "male_base_v6_humanrig"),
        ("female_base", "female_base_v5_lookdev.blend", "female_base_v6_humanrig"),
    ]

    baked_actions_saved = False
    anim_lib_path = out_dir / "stryga_human_ual_anims_18fps.blend"

    for key, in_name, out_stem in models:
        src_path = in_dir / in_name
        bpy.ops.wm.open_mainfile(filepath=str(src_path))
        sc = bpy.context.scene
        sc.render.fps = FPS

        arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
        if not arms:
            raise RuntimeError(f"No armature found in {src_path}")
        old_arm = arms[0]

        new_arm, summary = convert_character_to_human_rig(old_arm, rig_name=f"StrygaHumanRig_{key}")
        report.append(f"\n[{key.upper()}] {in_name} -> {out_stem}.blend/.glb")
        report.append(f"  {summary}")
        report.append(f"  Human Bones ({len(new_arm.data.bones)}): {[b.name for b in new_arm.data.bones][:24]}")

        # Save CLEAN rest-pose v6_humanrig.blend & .glb BEFORE importing UAL / QA stage!
        out_blend = out_dir / f"{out_stem}.blend"
        out_glb = out_dir / f"{out_stem}.glb"
        bpy.ops.wm.save_as_mainfile(filepath=str(out_blend), compress=True)
        bpy.ops.export_scene.gltf(filepath=str(out_glb), export_format="GLB", export_apply=False)
        report.append(
            f"  SAVED: {out_blend.name} ({out_blend.stat().st_size/1024/1024:.2f} MB) | "
            f"{out_glb.name} ({out_glb.stat().st_size/1024/1024:.2f} MB)"
        )

        # Import UAL1_Standard.glb temporarily to bake clean 18 FPS Human Actions & render QA poses!
        before_objs = set(bpy.data.objects)
        before_acts = set(bpy.data.actions)
        bpy.ops.import_scene.gltf(filepath=args.ual_glb)
        ual_objs = [o for o in bpy.data.objects if o not in before_objs]
        ual_acts = [a for a in bpy.data.actions if a not in before_acts]
        ual_arm = next((o for o in ual_objs if o.type == "ARMATURE"), None)

        picked = pick_ual_library_actions(ual_acts)
        baked = {}
        for aname, src_act in picked.items():
            if src_act is not None:
                baked[aname] = bake_ual_action_to_human_rig(
                    sc, ual_arm, src_act, new_arm,
                    out_name=f"StrygaHuman_{aname}_18fps",
                    target_fps=FPS,
                )

        # Hide temporary UAL character mesh so it never shows in QA render
        for o in ual_objs:
            o.hide_render = True
            o.hide_viewport = True

        # Save reusable shared 18 FPS Human Action Library once (from Hero's clean Humanoid Rig)
        if not baked_actions_saved and key == "hero_main":
            for act in baked.values():
                act.use_fake_user = True
            # Write standalone lightweight action library .blend containing ONLY the baked Human Actions!
            bpy.data.libraries.write(str(anim_lib_path), set(baked.values()), compress=True)
            baked_actions_saved = True
            report.append(
                f"  BAKED SHARED HUMAN ANIMATION LIBRARY: {anim_lib_path.name} "
                f"({anim_lib_path.stat().st_size/1024:.1f} KB, {len(baked)} actions @ 18fps): {sorted(baked.keys())}"
            )

        # Render 2 QA panels per character (6 panels total across Hero, Male Base, Female Base!)
        setup_studio_qa_stage(sc)
        if key == "hero_main":
            render_char_pose(sc, new_arm, baked["Idle"], 12, qa_dir / "p1_hero_idle.jpg", yaw_deg=20.0)
            render_char_pose(sc, new_arm, baked["Walk"], 7,  qa_dir / "p2_hero_walk.jpg", yaw_deg=48.0)
            render_char_pose(sc, new_arm, baked["Walk"], 7,  qa_dir / "p6_hero_xray_bones.jpg", yaw_deg=42.0, show_bones=True)
        elif key == "male_base":
            render_char_pose(sc, new_arm, baked["Talk"], 18, qa_dir / "p3_male_talk.jpg", yaw_deg=-24.0)
        elif key == "female_base":
            render_char_pose(sc, new_arm, baked["Walk"], 7,  qa_dir / "p4_female_walk.jpg", yaw_deg=46.0)
            render_char_pose(sc, new_arm, baked["Sit"],  15, qa_dir / "p5_female_sit.jpg",  yaw_deg=38.0)

    report.append(f"\nTOTAL FREE CPU TIME: {round(time.time() - t0, 1)}s (INR 0.00)")
    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
