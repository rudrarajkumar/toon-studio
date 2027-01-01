"""
Shared Stryga 53-Bone Humanoid UAL Skeleton & Face-Alpha Core (Blender 4.1.1 EEVEE Legacy + glTF).
- Fixes Blender 4.3->4.1 OPAQUE black-face regression on all transparent face/eye/mouth/decal materials.
- Converts legacy 73/80-bone rubber-hose rigs into clean 53-bone Humanoid UAL Rigs with Dual-Quaternion
  Preserve Volume while keeping 100% of exact body meshes, locked hero hair, female 3-lash eyes & outfits.
- Bakes 18 FPS Quaternius UAL actions with outward shoulder clearance (+12 deg) & damped clavicles so
  slim rubber-hose hands swing cleanly beside the hips instead of clipping the pelvis.
"""
import math
from collections import defaultdict
import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

FPS = 18
FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")

FACE_ALPHA_TOKENS = (
    "face", "eye", "mouth", "expr", "decal", "lash", "brow", "blush",
    "pupil", "iris", "transparent", "alpha", "logo", "sticker", "pin",
)

HUMAN_BONE_CHAIN = [
    ("pelvis",     None,         "spine_01",   False),
    ("spine_01",   "pelvis",     "spine_02",   False),
    ("spine_02",   "spine_01",   "spine_03",   False),
    ("spine_03",   "spine_02",   "neck_01",    False),
    ("neck_01",    "spine_03",   "Head",       False),
    ("Head",       "neck_01",    None,         False),
    ("clavicle_l", "spine_03",   "upperarm_l", False),
    ("upperarm_l", "clavicle_l", "lowerarm_l", True),
    ("lowerarm_l", "upperarm_l", "hand_l",     True),
    ("hand_l",     "lowerarm_l", None,         False),
    ("clavicle_r", "spine_03",   "upperarm_r", False),
    ("upperarm_r", "clavicle_r", "lowerarm_r", True),
    ("lowerarm_r", "upperarm_r", "hand_r",     True),
    ("hand_r",     "lowerarm_r", None,         False),
    ("thigh_l",    "pelvis",     "calf_l",     True),
    ("calf_l",     "thigh_l",    "foot_l",     True),
    ("foot_l",     "calf_l",     "ball_l",     False),
    ("ball_l",     "foot_l",     None,         False),
    ("thigh_r",    "pelvis",     "calf_r",     True),
    ("calf_r",     "thigh_r",    "foot_r",     True),
    ("foot_r",     "calf_r",     "ball_r",     False),
    ("ball_r",     "foot_r",     None,         False),
]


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


def fix_all_alpha_face_materials() -> int:
    """
    Fixes the Blender 4.3 -> 4.1.1 EEVEE Legacy OPAQUE alpha bug so every face/eye/mouth/decal material
    renders cleanly with transparent background (zero black square!) in BOTH Blender 4.1 AND exported .glb!
    """
    # Collect materials used by any object whose name hints at face/eye/decal
    face_obj_mats = set()
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        olow = obj.name.lower()
        if any(t in olow for t in ("face", "eye", "mouth", "lash", "brow", "decal", "expr")) and not olow.endswith("_ink"):
            for sl in obj.material_slots:
                if sl.material:
                    face_obj_mats.add(sl.material.name)

    fixed = 0
    for mat in bpy.data.materials:
        if not mat:
            continue
        mlow = mat.name.lower()
        if "ink" in mlow or "outline" in mlow:
            if hasattr(mat, "shadow_method"):
                mat.shadow_method = "NONE"
            continue

        needs_blend = (mat.name in face_obj_mats) or any(t in mlow for t in FACE_ALPHA_TOKENS)
        has_tex_alpha = False
        bsdf = None
        tex_node = None

        if mat.use_nodes and mat.node_tree:
            for n in mat.node_tree.nodes:
                if n.type == "BSDF_TRANSPARENT":
                    needs_blend = True
                elif n.type == "BSDF_PRINCIPLED":
                    bsdf = n
                    al = n.inputs.get("Alpha")
                    if al and (al.is_linked or float(al.default_value) < 0.99):
                        needs_blend = True
                elif n.type == "TEX_IMAGE":
                    tex_node = n
                    if n.outputs.get("Alpha") and n.outputs["Alpha"].is_linked:
                        needs_blend = True
                        has_tex_alpha = True
                    if n.image and any(t in n.image.name.lower() for t in FACE_ALPHA_TOKENS):
                        needs_blend = True

        if not needs_blend:
            continue

        # Wire TexImage.Alpha -> Principled.Alpha if missing on a face/decal material
        if bsdf is not None and tex_node is not None and not has_tex_alpha:
            al_in = bsdf.inputs.get("Alpha")
            if al_in and not al_in.is_linked:
                mat.node_tree.links.new(tex_node.outputs["Alpha"], al_in)

        if bsdf is not None:
            if "Roughness" in bsdf.inputs and not bsdf.inputs["Roughness"].is_linked:
                bsdf.inputs["Roughness"].default_value = 1.0
            for sp_key in ("Specular IOR Level", "Specular"):
                if sp_key in bsdf.inputs and not bsdf.inputs[sp_key].is_linked:
                    bsdf.inputs[sp_key].default_value = 0.0

        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        if hasattr(mat, "shadow_method"):
            mat.shadow_method = "NONE"
        if hasattr(mat, "use_backface_culling"):
            mat.use_backface_culling = False
        fixed += 1
    return fixed


def is_already_human_ual_rig(arm_obj) -> bool:
    if not arm_obj or arm_obj.type != "ARMATURE" or not arm_obj.data:
        return False
    bset = set(arm_obj.data.bones.keys())
    required = {"pelvis", "spine_01", "spine_03", "Head", "upperarm_l", "lowerarm_l", "thigh_l", "calf_l", "foot_l"}
    return required.issubset(bset)


def is_humanoid_armature(arm_obj) -> bool:
    if not arm_obj or arm_obj.type != "ARMATURE" or not arm_obj.data:
        return False
    bnames = [b.name.lower() for b in arm_obj.data.bones]
    if len(bnames) < 8:
        return False
    if any("tail" in b or "paw" in b or "snout" in b for b in bnames):
        return False
    has_spine = any(k in b for b in bnames for k in ("pelvis", "hips", "spine"))
    has_arm = any(k in b for b in bnames for k in ("arm", "hand", "shoulder", "clavicle"))
    has_leg = any(k in b for b in bnames for k in ("leg", "thigh", "calf", "foot", "shin"))
    return has_spine and (has_arm or has_leg)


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


def build_weight_transfer_rules(old_bone_names: list[str]) -> dict[str, list[tuple[str, float]]]:
    """Maps legacy 6-segment rubber-hose (or Mixamo) bones -> 53-bone Humanoid UAL bones with smooth elbow/knee blend."""
    rules = {}
    for bn in old_bone_names:
        low = bn.lower().replace("mixamorig:", "")
        side = None
        if low.endswith(".l") or low.endswith("_l") or "left" in low:
            side = "l"
        elif low.endswith(".r") or low.endswith("_r") or "right" in low:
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
        elif any(k in low for k in ("head", "hair", "face", "eye", "brow", "jaw")):
            rules[bn] = [("Head", 1.0)]
        elif side is not None:
            core = low[:-2] if (low.endswith(".l") or low.endswith("_l") or low.endswith(".r") or low.endswith("_r")) else low
            if any(k in core for k in ("clavicle", "shoulder")):
                rules[bn] = [(f"clavicle_{side}", 1.0)]
            elif core in ("arm_01",) or "upperarm" in core or core == "leftarm" or core == "rightarm":
                rules[bn] = [(f"clavicle_{side}", 0.14), (f"upperarm_{side}", 0.86)]
            elif core in ("arm_02",):
                rules[bn] = [(f"upperarm_{side}", 1.0)]
            elif core in ("arm_03",):
                rules[bn] = [(f"upperarm_{side}", 0.78), (f"lowerarm_{side}", 0.22)]
            elif core in ("arm_04",):
                rules[bn] = [(f"upperarm_{side}", 0.22), (f"lowerarm_{side}", 0.78)]
            elif core in ("arm_05", "arm_06") or "lowerarm" in core or "forearm" in core:
                rules[bn] = [(f"lowerarm_{side}", 1.0)]
            elif core == "hand" or core.startswith("palm") or core.endswith("hand"):
                rules[bn] = [(f"hand_{side}", 1.0)]
            elif core in ("leg_01", "leg_02") or "thigh" in core or "upleg" in core:
                rules[bn] = [(f"thigh_{side}", 1.0)]
            elif core in ("leg_03",):
                rules[bn] = [(f"thigh_{side}", 0.78), (f"calf_{side}", 0.22)]
            elif core in ("leg_04",):
                rules[bn] = [(f"thigh_{side}", 0.22), (f"calf_{side}", 0.78)]
            elif core in ("leg_05", "leg_06") or "calf" in core or "shin" in core or ("leg" in core and "up" not in core):
                rules[bn] = [(f"calf_{side}", 1.0)]
            elif "foot" in core:
                rules[bn] = [(f"foot_{side}", 1.0)]
            elif "toe" in core or "ball" in core:
                rules[bn] = [(f"ball_{side}", 1.0)]
            else:
                matched = False
                for fn in FINGER_NAMES:
                    if fn in core:
                        if "01" in core or core.endswith("1"):
                            rules[bn] = [(f"{fn}_01_{side}", 1.0)]
                        elif "02" in core or core.endswith("2"):
                            rules[bn] = [(f"{fn}_02_{side}", 1.0)]
                        else:
                            rules[bn] = [(f"{fn}_03_{side}", 1.0)]
                        matched = True
                        break
                if not matched:
                    rules[bn] = [("spine_03", 1.0)]
        else:
            rules[bn] = [("pelvis", 1.0)]
    return rules


def remap_mesh_vertex_groups(mesh_obj, rules: dict, valid_bones: set[str]) -> int:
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

    mesh_obj.vertex_groups.clear()
    for bname, vmap in sorted(new_weights.items()):
        vg = mesh_obj.vertex_groups.new(name=bname)
        for vi, w in vmap.items():
            vg.add([vi], w, "REPLACE")
    return len(new_weights)


def convert_armature_to_human_rig(old_arm, rig_name: str, preserve_local_space: bool = False):
    """
    Converts old_arm in-place to the 53-bone Humanoid UAL Rig.
    - preserve_local_space=False: builds new_arm at world identity (best for standalone .blend/.glb models).
    - preserve_local_space=True:  builds new_arm in old_arm's EXACT parent & local space (best for live-city NPCs!).
    """
    if is_already_human_ual_rig(old_arm):
        for o in bpy.data.objects:
            for m in o.modifiers:
                if m.type == "ARMATURE" and m.object == old_arm:
                    m.use_deform_preserve_volume = True
        return old_arm, f"Already 53-bone Humanoid UAL Rig ({len(old_arm.data.bones)} bones)"

    sc = bpy.context.scene
    old_arm.data.pose_position = "REST"
    bpy.context.view_layer.update()

    od = old_arm.data
    old_bone_names = [b.name for b in od.bones]

    def pt_from_local(vec_local: Vector) -> Vector:
        return vec_local.copy() if preserve_local_space else (old_arm.matrix_world @ vec_local)

    def pt_h(cands, fallback):
        b = find_old_bone(od, cands)
        return pt_from_local(b.head_local) if b else Vector(fallback)

    def pt_t(cands, fallback):
        b = find_old_bone(od, cands)
        return pt_from_local(b.tail_local) if b else Vector(fallback)

    # Detect character forward axis from Left/Right shoulder cross Up (most reliable) or Foot.L
    al_b = find_old_bone(od, ["Arm_01.L", "upperarm_l", "LeftArm", "Arm.L"])
    ar_b = find_old_bone(od, ["Arm_01.R", "upperarm_r", "RightArm", "Arm.R"])
    fl_b = find_old_bone(od, ["Foot.L", "foot_l", "LeftFoot"])
    if al_b and ar_b:
        lv = pt_from_local(al_b.head_local) - pt_from_local(ar_b.head_local)
        lv.z = 0.0
        fwd = lv.cross(Vector((0.0, 0.0, 1.0))).normalized() if lv.length > 1e-4 else Vector((0, -1, 0))
    elif fl_b:
        fv = pt_from_local(fl_b.tail_local) - pt_from_local(fl_b.head_local)
        fv.z = 0.0
        fwd = fv.normalized() if fv.length > 1e-4 else Vector((0, -1, 0))
    else:
        fwd = Vector((0, -1, 0))

    p_pelvis = pt_h(["Pelvis", "Hips"], (0, 0, 0.85))
    p_sp1 = pt_h(["Spine_01", "Spine1", "Spine"], p_pelvis + Vector((0, 0, 0.10)))
    p_sp2 = pt_h(["Spine_02", "Spine2"], p_sp1 + Vector((0, 0, 0.12)))
    p_sp3 = pt_h(["Spine_03", "Chest", "Spine3"], p_sp2 + Vector((0, 0, 0.12)))
    p_neck = pt_h(["Neck", "Neck_01"], pt_t(["Chest", "Spine_03"], p_sp3 + Vector((0, 0, 0.15))))
    p_head = pt_h(["Head"], p_neck + Vector((0, 0, 0.08)))
    p_head_top = pt_t(["Head"], p_head + Vector((0, 0, 0.30)))
    p_root = Vector((p_pelvis.x, p_pelvis.y, 0.0))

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

    arm_data = bpy.data.armatures.new(rig_name)
    new_arm = bpy.data.objects.new(rig_name, arm_data)
    for col in old_arm.users_collection:
        col.objects.link(new_arm)
    if not new_arm.users_collection:
        sc.collection.objects.link(new_arm)

    if preserve_local_space:
        new_arm.parent = old_arm.parent
        new_arm.matrix_parent_inverse = old_arm.matrix_parent_inverse.copy()
        new_arm.matrix_basis = old_arm.matrix_basis.copy()
    else:
        new_arm.location = Vector((0, 0, 0))
        new_arm.rotation_euler = Euler((0, 0, 0), "XYZ")
        new_arm.scale = Vector((1, 1, 1))

    new_arm.hide_viewport = False
    new_arm.hide_set(False)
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

    add_bone("root", p_root, p_root + Vector((0, 0, 0.18)), None, False, fwd, deform=False)
    add_bone("pelvis", p_pelvis, p_sp1, "root", False, fwd)
    add_bone("spine_01", p_sp1, p_sp2, "pelvis", True, fwd)
    add_bone("spine_02", p_sp2, p_sp3, "spine_01", True, fwd)
    add_bone("spine_03", p_sp3, p_neck, "spine_02", True, fwd)
    add_bone("neck_01", p_neck, p_head, "spine_03", True, fwd)
    add_bone("Head", p_head, p_head_top, "neck_01", True, fwd)

    for cap, sfx, side_word in (("L", "l", "Left"), ("R", "r", "Right")):
        sign_x = 1.0 if cap == "L" else -1.0
        p_sh = pt_h([f"Arm_01.{cap}", f"upperarm_{sfx}", f"{side_word}Arm"], p_neck + Vector((0.18 * sign_x, 0, -0.05)))
        p_el = pt_h([f"Arm_04.{cap}", f"lowerarm_{sfx}", f"{side_word}ForeArm"], p_sh + Vector((0.20 * sign_x, 0, -0.15)))
        p_wr = pt_h([f"Hand.{cap}", f"hand_{sfx}", f"{side_word}Hand"], pt_t([f"Arm_06.{cap}", f"{side_word}ForeArm"], p_el + Vector((0.18 * sign_x, 0, -0.14))))
        p_ht = pt_t([f"Hand.{cap}", f"hand_{sfx}", f"{side_word}Hand"], p_wr + (p_wr - p_el).normalized() * 0.08)

        p_cl = p_neck.lerp(p_sh, 0.25) + Vector((0, 0, -0.03))
        add_bone(f"clavicle_{sfx}", p_cl, p_sh, "spine_03", False, Vector((0, 0, 1)))
        add_bone(f"upperarm_{sfx}", p_sh, p_el, f"clavicle_{sfx}", True, -fwd)
        add_bone(f"lowerarm_{sfx}", p_el, p_wr, f"upperarm_{sfx}", True, -fwd)
        add_bone(f"hand_{sfx}", p_wr, p_ht, f"lowerarm_{sfx}", True, Vector((0, 0, 1)))

        for fn in FINGER_NAMES:
            fcap = fn.capitalize()
            prev_p = f"hand_{sfx}"
            for seg in ("01", "02", "03"):
                ob = find_old_bone(od, [f"{fcap}_{seg}.{cap}", f"{fn}_{seg}_{sfx}", f"{side_word}Hand{fcap}{int(seg)}"])
                if ob:
                    add_bone(f"{fn}_{seg}_{sfx}", pt_from_local(ob.head_local), pt_from_local(ob.tail_local), prev_p, connect=(seg != "01"), roll_vec=Vector((0, 0, 1)))
                    prev_p = f"{fn}_{seg}_{sfx}"

        p_hip = pt_h([f"Leg_01.{cap}", f"thigh_{sfx}", f"{side_word}UpLeg"], p_pelvis + Vector((0.10 * sign_x, 0, -0.04)))
        p_knee = pt_h([f"Leg_04.{cap}", f"calf_{sfx}", f"{side_word}Leg"], p_hip + Vector((0, 0, -0.40)))
        p_ank = pt_h([f"Foot.{cap}", f"foot_{sfx}", f"{side_word}Foot"], pt_t([f"Leg_06.{cap}", f"{side_word}Leg"], p_knee + Vector((0, 0, -0.38))))
        p_ft_end = pt_t([f"Foot.{cap}", f"foot_{sfx}", f"{side_word}Foot"], p_ank + fwd * 0.18 + Vector((0, 0, -0.05)))
        p_ball = p_ank.lerp(p_ft_end, 0.68)

        add_bone(f"thigh_{sfx}", p_hip, p_knee, "pelvis", False, fwd)
        add_bone(f"calf_{sfx}", p_knee, p_ank, f"thigh_{sfx}", True, fwd)
        add_bone(f"foot_{sfx}", p_ank, p_ball, f"calf_{sfx}", True, Vector((0, 0, 1)))
        add_bone(f"ball_{sfx}", p_ball, p_ft_end, f"foot_{sfx}", True, Vector((0, 0, 1)))

    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()

    valid_bones = set(arm_data.bones.keys())
    rules = build_weight_transfer_rules(old_bone_names)

    rebound_meshes = 0
    reparented_props = 0
    for obj in list(bpy.data.objects):
        uses_old_mod = False
        for mod in obj.modifiers:
            if mod.type == "ARMATURE" and mod.object == old_arm:
                mod.object = new_arm
                mod.use_deform_preserve_volume = True
                uses_old_mod = True

        if obj.parent == old_arm or uses_old_mod:
            mw = obj.matrix_world.copy()
            if obj.parent == old_arm:
                if obj.parent_type == "BONE" and obj.parent_bone:
                    mapped = rules.get(obj.parent_bone, [("Head", 1.0)])[0][0]
                    obj.parent = new_arm
                    obj.parent_type = "BONE"
                    obj.parent_bone = mapped if mapped in valid_bones else "Head"
                    obj.matrix_world = mw
                    reparented_props += 1
                else:
                    obj.parent = new_arm
                    obj.parent_type = "OBJECT"
                    obj.matrix_world = mw
            if obj.type == "MESH" and obj.vertex_groups:
                remap_mesh_vertex_groups(obj, rules, valid_bones)
                rebound_meshes += 1

    if not preserve_local_space and old_arm.parent is not None:
        mw_n = new_arm.matrix_world.copy()
        new_arm.parent = old_arm.parent
        new_arm.matrix_world = mw_n

    bpy.data.objects.remove(old_arm, do_unlink=True)
    for ad in list(bpy.data.armatures):
        if ad.users == 0:
            bpy.data.armatures.remove(ad)

    return new_arm, (
        f"{len(old_bone_names)}b->{len(valid_bones)}b Humanoid UAL Rig "
        f"(rebound {rebound_meshes} meshes, {reparented_props} bone-props, fwd=({fwd.x:.2f},{fwd.y:.2f}))"
    )


def detect_human_forward_world(arm_obj) -> Vector:
    bl = arm_obj.data.bones.get("upperarm_l") or arm_obj.data.bones.get("thigh_l")
    br = arm_obj.data.bones.get("upperarm_r") or arm_obj.data.bones.get("thigh_r")
    if bl and br:
        lv = (arm_obj.matrix_world @ bl.head_local) - (arm_obj.matrix_world @ br.head_local)
        lv.z = 0.0
        if lv.length > 1e-4:
            return lv.cross(Vector((0.0, 0.0, 1.0))).normalized()
    return Vector((0.0, -1.0, 0.0))


def detect_human_forward_local(arm_obj) -> Vector:
    bl = arm_obj.data.bones.get("upperarm_l") or arm_obj.data.bones.get("thigh_l")
    br = arm_obj.data.bones.get("upperarm_r") or arm_obj.data.bones.get("thigh_r")
    if bl and br:
        lv = bl.head_local - br.head_local
        lv.z = 0.0
        if lv.length > 1e-4:
            return lv.cross(Vector((0.0, 0.0, 1.0))).normalized()
    return Vector((0.0, -1.0, 0.0))


def true_anatomical_dir_world(arm_obj, bname: str, child_name: str | None) -> Vector:
    b = arm_obj.data.bones.get(bname)
    if not b:
        return Vector((0, 0, -1))
    p0 = arm_obj.matrix_world @ b.head_local
    if child_name and child_name in arm_obj.data.bones:
        p1 = arm_obj.matrix_world @ arm_obj.data.bones[child_name].head_local
        v = p1 - p0
        if v.length > 1e-4:
            return v.normalized()
    v = (arm_obj.matrix_world @ b.tail_local) - p0
    return v.normalized() if v.length > 1e-4 else Vector((0, 0, -1))


def bake_ual_action_to_human_rig(
    sc,
    src_arm,
    src_act,
    dst_arm,
    out_name: str,
    target_fps: int = FPS,
    arm_outward_deg: float = 12.0,
):
    """
    Exact World-Basis Cancellation Retargeter + Slim-Toon Outward Arm Clearance:
    - Keeps realistic knees, elbows, hips, talking gestures & sitting posture.
    - Damps clavicle shrug (0.35) and adds clean outward shoulder clearance (+arm_outward_deg) so hands
      swing naturally at the sides instead of pulling inward across the front of the hips!
    """
    src_w3 = src_arm.matrix_world.to_3x3().normalized()
    dst_w3 = dst_arm.matrix_world.to_3x3().normalized()

    src_fwd = detect_human_forward_world(src_arm)
    dst_fwd = detect_human_forward_world(dst_arm)
    align = Matrix.Rotation(math.atan2(dst_fwd.y, dst_fwd.x) - math.atan2(src_fwd.y, src_fwd.x), 3, "Z")

    # Compute coordinate-immune outward swing axes for left & right upper arms
    bl = dst_arm.data.bones.get("upperarm_l")
    br = dst_arm.data.bones.get("upperarm_r")
    left_dir = ((dst_arm.matrix_world @ bl.head_local) - (dst_arm.matrix_world @ br.head_local)) if (bl and br) else Vector((1, 0, 0))
    left_dir.z = 0.0
    left_dir = left_dir.normalized() if left_dir.length > 1e-4 else Vector((1, 0, 0))
    down = Vector((0.0, 0.0, -1.0))
    # Rotating 'down' by +theta around (down x left_dir) tilts arm cleanly outward toward +left_dir!
    ax_l = down.cross(left_dir).normalized()
    ax_r = down.cross(-left_dir).normalized()
    out_rot_l = Matrix.Rotation(math.radians(arm_outward_deg), 3, ax_l) if abs(arm_outward_deg) > 0.1 else Matrix.Identity(3)
    out_rot_r = Matrix.Rotation(math.radians(arm_outward_deg), 3, ax_r) if abs(arm_outward_deg) > 0.1 else Matrix.Identity(3)

    src_lookup = {b.name.lower(): b.name for b in src_arm.data.bones}
    dst_lookup = {b.name.lower(): b.name for b in dst_arm.data.bones}

    src_rest_w = {b.name: (src_w3 @ b.matrix_local.to_3x3()) for b in src_arm.data.bones}
    dst_rest_local = {b.name: b.matrix_local.to_3x3().copy() for b in dst_arm.data.bones}

    src_pel = src_lookup.get("pelvis")
    dst_pel = dst_lookup.get("pelvis")
    src_pel_z0 = (src_arm.matrix_world @ src_arm.data.bones[src_pel].head_local).z if src_pel else 0.95
    dst_pel_z0 = (dst_arm.matrix_world @ dst_arm.data.bones[dst_pel].head_local).z if dst_pel else 0.85
    scale_z = max(0.55, min(1.35, dst_pel_z0 / max(abs(src_pel_z0), 0.25)))

    rest_offset = {}
    for bname, _par, child_nm, do_align in HUMAN_BONE_CHAIN:
        sb = src_lookup.get(bname.lower())
        db = dst_lookup.get(bname.lower())
        if not sb or not db:
            continue
        if do_align and child_nm:
            v_src = (align @ true_anatomical_dir_world(src_arm, sb, src_lookup.get(child_nm.lower()))).normalized()
            v_dst = true_anatomical_dir_world(dst_arm, db, dst_lookup.get(child_nm.lower())).normalized()
            rest_offset[bname] = v_dst.rotation_difference(v_src).to_matrix()
        else:
            rest_offset[bname] = Matrix.Identity(3)

    if not src_arm.animation_data:
        src_arm.animation_data_create()
    src_arm.animation_data.action = src_act

    f0, f1 = float(src_act.frame_range[0]), float(src_act.frame_range[1])
    src_span = max(f1 - f0, 1.0)
    n_samples = max(12, int(round(src_span * (target_fps / 30.0))))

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
        sc.frame_set(int(round(f0 + u * src_span)))
        bpy.context.view_layer.update()
        out_fr = 1 + i

        D_target = {}
        for bname, _par, _ch, _al in HUMAN_BONE_CHAIN:
            sb = src_lookup.get(bname.lower())
            if not sb or sb not in src_arm.pose.bones:
                continue
            R_pose_w = src_w3 @ src_arm.pose.bones[sb].matrix.to_3x3()
            D_w = (align @ (R_pose_w @ src_rest_w[sb].inverted()) @ align.inverted()) @ rest_offset.get(bname, Matrix.Identity(3))
            # Apply outward shoulder clearance cleanly to upperarm/lowerarm/hand chains!
            if bname in ("upperarm_l", "lowerarm_l", "hand_l"):
                D_w = out_rot_l @ D_w
            elif bname in ("upperarm_r", "lowerarm_r", "hand_r"):
                D_w = out_rot_r @ D_w
            D_target[bname] = D_w

        for bname, par_nm, _ch, _al in HUMAN_BONE_CHAIN:
            db = dst_lookup.get(bname.lower())
            if not db or bname not in D_target or db not in dst_arm.pose.bones:
                continue
            D_cur = D_target[bname]
            D_par = D_target.get(par_nm, Matrix.Identity(3)) if par_nm else Matrix.Identity(3)
            D_own_arm = dst_w3.inverted() @ (D_par.inverted() @ D_cur) @ dst_w3
            T_r = dst_rest_local[db]
            q_loc = (T_r.inverted() @ D_own_arm @ T_r).to_quaternion()
            # Damp clavicle shrug so slim cartoon shoulders stay balanced
            if bname.startswith("clavicle_"):
                if q_loc.w < 0:
                    q_loc.negate()
                q_loc = Quaternion((1, 0, 0, 0)).slerp(q_loc, 0.35)
            if db in prev_quats and q_loc.dot(prev_quats[db]) < 0.0:
                q_loc.negate()
            prev_quats[db] = q_loc.copy()

            pb = dst_arm.pose.bones[db]
            pb.rotation_quaternion = q_loc
            pb.keyframe_insert(data_path="rotation_quaternion", frame=out_fr)

        if src_pel and dst_pel and src_pel in src_arm.pose.bones and dst_pel in dst_arm.pose.bones:
            cur_z = (src_arm.matrix_world @ src_arm.pose.bones[src_pel].head).z
            dz = max(-0.55, min(0.35, (cur_z - src_pel_z0) * scale_z))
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
        "Walk":        (find(["walk_loop"]), 13.0),
        "Walk_Formal": (find(["walk_formal_loop", "walk_loop"]), 11.0),
        "Jog":         (find(["jog_fwd_loop"]), 12.0),
        "Idle":        (find(["idle_loop"]), 11.0),
        "Talk":        (find(["idle_talking_loop"]), 4.0),
        "Sit":         (find(["sitting_idle_loop"]), 7.0),
        "Sit_Talk":    (find(["sitting_talking_loop", "sitting_idle_loop"]), 5.0),
        "Dance":       (find(["dance_loop"]), 6.0),
        "Interact":    (find(["interact"]), 4.0),
        "Drive":       (find(["driving_loop"]), 6.0),
    }
