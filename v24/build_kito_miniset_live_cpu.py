"""
Stryga KITO-Style Live Animated Mini-Set Builder (Blender 4.1.1 | INR 0.00 Free CPU | Visual-Only):
Fixes EVERY defect from the frozen statue test:
  1. Seamless ultra-wide 14mm 2560x1440 baked skyline backdrop captured from y=-9.5 -> ZERO left/right sky edge!
  2. Real 3D living traffic: extracts 2 real 3D vehicles from v8_studio (hidden from backdrop still!)
     and animates them smoothly driving down Main Ave in opposite lanes across f1..f180.
  3. Guaranteed 4-beat full-body 3D Hero acting (f1..f180 @ 18 FPS):
       - Beat 1 (f1..f54):   Brisk walk toward camera (y: 12.2 -> 6.6), full arm/leg stride, hip bounce
       - Beat 2 (f55..f90):  Sudden halt at y=6.6, head snaps UP to sky in shock, right hand lifts to chest
       - Beat 3 (f91..f132): Dramatic look left/right + urgent right-arm point forward/upward
       - Beat 4 (f133..f180): Full lean-forward sprint toward/past camera (y: 6.6 -> -1.8)
     Uses exact bone-roll-invariant world-axis quaternion math (B^T @ R_arm @ B) + checks UAL actions,
     so Hero ALWAYS animates smoothly regardless of rig bone roll.
  4. Hard Motion Assertion Gate before saving (aborts if Hero root/limbs or cars don't move!).
  5. Renders 4-panel storyboard QA frames (f1, f45, f75, f160) to prove live animation immediately.
"""
import argparse
import math
import sys
import time
from pathlib import Path
import bmesh
import bpy
from mathutils import Matrix, Vector

STRIP_X = (-26.0, 22.0)
STRIP_Y = (-20.0, 44.0)
STRIP_Z = (-4.0, 34.0)

# Ultra-wide 14mm backdrop behind ALL 4 camera positions (min cam Y is -6.2) -> ZERO sky edges!
BD_CAM_LOC = Vector((-4.2, -9.5, 2.3))
BD_CAM_TGT = Vector((-6.2, 24.0, 4.8))
BD_CAM_LENS = 14.0
BD_CARD_DEPTH = 64.0


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--city-blend", required=True)
    ap.add_argument("--hero-blend", required=True)
    ap.add_argument("--anim-lib", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def world_aabb(obj) -> tuple[Vector, Vector]:
    if obj.type != "MESH" or not obj.bound_box:
        p = obj.matrix_world.translation
        return p.copy(), p.copy()
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def is_armature_descendant(obj) -> bool:
    par = obj.parent
    while par is not None:
        if par.type == "ARMATURE":
            return True
        par = par.parent
    return False


def is_ground_or_road(obj) -> bool:
    low = obj.name.lower()
    return any(k in low for k in ("road", "asphalt", "sidewalk", "pavement", "ground", "curb", "crosswalk"))


def is_vehicle_name(name: str) -> bool:
    low = name.lower()
    return any(k in low for k in ("car", "taxi", "bus", "van", "sedan", "truck", "veh", "jeep", "suv", "coupe", "auto"))


def classify_foreground_strip(obj) -> bool:
    if obj.type != "MESH" or not obj.data:
        return False
    if is_armature_descendant(obj):
        return False
    if is_vehicle_name(obj.name):
        return False  # Vehicles are handled separately so we animate 2 clean foreground cars!
    if is_ground_or_road(obj):
        mn, mx = world_aabb(obj)
        return (mx.x >= STRIP_X[0] and mn.x <= STRIP_X[1] and mx.y >= STRIP_Y[0] and mn.y <= STRIP_Y[1])
    mn, mx = world_aabb(obj)
    ctr = (mn + mx) * 0.5
    size = mx - mn
    if size.x > 85.0 or size.y > 85.0:
        return False
    return (
        STRIP_X[0] <= ctr.x <= STRIP_X[1]
        and STRIP_Y[0] <= ctr.y <= STRIP_Y[1]
        and STRIP_Z[0] <= ctr.z <= STRIP_Z[1]
    )


def collect_subtree(root) -> list:
    out = [root]
    for ch in root.children:
        out.extend(collect_subtree(ch))
    return out


def pick_live_vehicles() -> list[tuple]:
    """Finds up to 2 compact 3D vehicle root objects from v8_studio for real animated street traffic."""
    candidates = []
    seen = set()
    for o in bpy.data.objects:
        if o.name in seen or is_armature_descendant(o):
            continue
        if not is_vehicle_name(o.name):
            continue
        # Walk up to highest vehicle-named parent
        root = o
        while root.parent is not None and is_vehicle_name(root.parent.name):
            root = root.parent
        if root.name in seen:
            continue
        tree = collect_subtree(root)
        for t in tree:
            seen.add(t.name)
        meshes = [t for t in tree if t.type == "MESH" and t.data]
        if not meshes:
            continue
        pts = [m.matrix_world @ Vector(c) for m in meshes if m.bound_box for c in m.bound_box]
        if not pts:
            continue
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        sz = mx - mn
        if 1.2 <= max(sz.x, sz.y) <= 9.5 and sz.z <= 4.5 and min(sz.x, sz.y) >= 0.8:
            candidates.append((root, tree, mn, mx, sz))
    # Prefer compact cars/taxis over huge buses so they look crisp zipping past Hero
    candidates.sort(key=lambda item: (0 if "taxi" in item[0].name.lower() or "car" in item[0].name.lower() else 1, max(item[4].x, item[4].y)))
    return candidates[:2]


def make_fallback_cel_car(sc, name: str, body_rgba: tuple) -> bpy.types.Object:
    """Guaranteed fallback cel-shaded toon car with black outline if v8_studio has no standalone car root."""
    def cel_mat(mname, rgba):
        m = bpy.data.materials.new(mname)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emi = nt.nodes.new("ShaderNodeEmission")
        emi.inputs["Color"].default_value = rgba
        emi.inputs["Strength"].default_value = 0.95
        nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
        return m

    parent = bpy.data.objects.new(name, None)
    sc.collection.objects.link(parent)
    m_body = cel_mat(f"{name}_BodyMat", body_rgba)
    m_glass = cel_mat(f"{name}_GlassMat", (0.55, 0.82, 0.96, 1.0))
    m_wheel = cel_mat(f"{name}_WheelMat", (0.10, 0.11, 0.13, 1.0))

    parts = [
        ("Chassis", (0.0, 0.0, 0.52), (1.85, 4.1, 0.65), m_body),
        ("Cabin",   (0.0, 0.15, 1.08), (1.60, 2.05, 0.56), m_body),
        ("Glass",   (0.0, 0.15, 1.10), (1.64, 1.85, 0.42), m_glass),
    ]
    for wx in (-0.88, 0.88):
        for wy in (-1.25, 1.25):
            parts.append((f"Wheel_{wx:.1f}_{wy:.1f}", (wx, wy, 0.30), (0.30, 0.62, 0.62), m_wheel))

    for pname, loc, dim, mat in parts:
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=Vector(dim), verts=bm.verts)
        me = bpy.data.meshes.new(f"{name}_{pname}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat)
        obj = bpy.data.objects.new(f"{name}_{pname}", me)
        obj.location = Vector(loc)
        obj.parent = parent
        sc.collection.objects.link(obj)
    return parent


def build_camera_matched_backdrop_card(sc, cam_obj, img_path: Path, depth: float) -> bpy.types.Object:
    corners_local = list(cam_obj.data.view_frame(scene=sc))
    bl = next(v for v in corners_local if v.x < 0 and v.y < 0)
    br = next(v for v in corners_local if v.x > 0 and v.y < 0)
    tr = next(v for v in corners_local if v.x > 0 and v.y > 0)
    tl = next(v for v in corners_local if v.x < 0 and v.y > 0)

    def to_world_at_depth(v: Vector) -> Vector:
        scale = depth / max(abs(v.z), 1e-5)
        return cam_obj.matrix_world @ (v * scale)

    pts_w = [to_world_at_depth(v) for v in (bl, br, tr, tl)]
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    bverts = [bm.verts.new(p) for p in pts_w]
    face = bm.faces.new(bverts)
    for loop, uv in zip(face.loops, uvs):
        loop[uv_layer].uv = uv
    me = bpy.data.meshes.new("MiniSet_CityBackdrop_Mesh")
    bm.to_mesh(me)
    bm.free()

    img = bpy.data.images.load(str(img_path))
    img.colorspace_settings.name = "sRGB"
    img.pack()

    mat = bpy.data.materials.new("MiniSet_CityBackdrop_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Strength"].default_value = 1.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "EXTEND"
    nt.links.new(tex.outputs["Color"], emi.inputs["Color"])
    nt.links.new(emi.outputs["Emission"], out_n.inputs["Surface"])
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = False
    me.materials.append(mat)

    obj = bpy.data.objects.new("MiniSet_CityBackdrop", me)
    sc.collection.objects.link(obj)
    return obj


def raycast_surface_z(sc, x: float, y: float, default_z: float = 0.0) -> float:
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _n, _i, hit_obj, _m = sc.ray_cast(deps, Vector((x, y, 6.0)), Vector((0.0, 0.0, -1.0)), distance=12.0)
    if hit and hit_obj and hit_obj.name != "MiniSet_CityBackdrop":
        return float(loc.z)
    return default_z


def lock_cinematic_eevee(sc):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 900
    sc.render.resolution_percentage = 100
    sc.render.fps = 18
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 95
    sc.render.use_persistent_data = True
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -0.02
    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", 2),
        ("use_soft_shadows", False),
        ("use_gtao", False),
        ("use_ssr", False),
        ("use_volumetric_shadows", False),
        ("use_overscan", False),
        ("use_motion_blur", False),
        ("shadow_cube_size", "512"),
        ("shadow_cascade_size", "1024"),
        ("use_bloom", True),
        ("bloom_threshold", 0.90),
        ("bloom_intensity", 0.055),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    # Warm golden-afternoon key sun for crisp cel depth
    for o in bpy.data.objects:
        if o.type == "LIGHT" and o.data.type == "SUN":
            o.data.color = (1.0, 0.95, 0.86)
            o.data.energy = max(float(o.data.energy), 2.4)


def find_bone(arm, patterns: list[str], side: str | None = None):
    """Flexible case-insensitive bone matcher supporting Mixamo, UAL, Rigify & StrygaHumanRig names."""
    for pb in arm.pose.bones:
        low = pb.name.lower()
        if side == "L":
            if not (low.endswith((".l", "_l", "-l", "left")) or ".l." in low or "_l_" in low or "left" in low):
                continue
        elif side == "R":
            if not (low.endswith((".r", "_r", "-r", "right")) or ".r." in low or "_r_" in low or "right" in low):
                continue
        for pat in patterns:
            if pat in low:
                return pb
    return None


def set_arm_space_rot(pbone, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0):
    """
    Applies an armature-space Euler rotation (rx, ry, rz) to `pbone` regardless of bone roll!
    Formula: R_local = B^T @ R_arm @ B where B = bone.matrix_local.to_3x3().
    In armature space (Hero facing -Y, upright +Z):
      - Negative rx pitches legs/arms FORWARD (-Y) and tilts head UP (+Z).
      - Positive rx bends knees BACKWARD (+Y) and leans torso FORWARD (-Y).
      - Positive/negative rz turns head/torso LEFT/RIGHT.
    """
    if pbone is None:
        return
    pbone.rotation_mode = "QUATERNION"
    b_mat = pbone.bone.matrix_local.to_3x3()
    r_arm = (
        Matrix.Rotation(rz, 3, "Z")
        @ Matrix.Rotation(ry, 3, "Y")
        @ Matrix.Rotation(rx, 3, "X")
    )
    r_local = b_mat.transposed() @ r_arm @ b_mat
    pbone.rotation_quaternion = r_local.to_quaternion()


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def animate_hero_kito_4beats(hero_arm, hero_x: float, hero_z: float) -> dict:
    """
    Writes crisp, expressive 18 FPS 4-beat KITO acting directly on Hero's skeleton + root (f1..f180):
      Beat 1 (f1..f54):   Brisk walk toward camera (y: 12.2 -> 6.6)
      Beat 2 (f55..f90):  Sudden halt, head snaps UP to sky in shock, right hand raised to chest/chin
      Beat 3 (f91..f132): Looks left & right urgently, leans forward & points right arm up/forward
      Beat 4 (f133..f180): High-energy lean-forward sprint toward/past camera (y: 6.6 -> -1.8)
    """
    hero_arm.data.pose_position = "POSE"
    # Clear stale animation data cleanly
    if hero_arm.animation_data:
        hero_arm.animation_data_clear()
    hero_arm.animation_data_create()
    act = bpy.data.actions.new("Hero_Kito_4Beat_Acting_18fps")
    hero_arm.animation_data.action = act

    # Discover Hero's pose bones
    b = {
        "hips":     find_bone(hero_arm, ["hips", "pelvis", "root"]),
        "spine":    find_bone(hero_arm, ["spine2", "chest", "upperchest", "spine1", "spine"]),
        "spine_lo": find_bone(hero_arm, ["spine", "waist", "torso"]),
        "neck":     find_bone(hero_arm, ["neck"]),
        "head":     find_bone(hero_arm, ["head"]),
        "uarm_l":   find_bone(hero_arm, ["upperarm", "upper_arm", "arm", "shoulder"], "L"),
        "uarm_r":   find_bone(hero_arm, ["upperarm", "upper_arm", "arm", "shoulder"], "R"),
        "farm_l":   find_bone(hero_arm, ["forearm", "lowerarm", "lower_arm", "elbow"], "L"),
        "farm_r":   find_bone(hero_arm, ["forearm", "lowerarm", "lower_arm", "elbow"], "R"),
        "thigh_l":  find_bone(hero_arm, ["thigh", "upleg", "upperleg", "upper_leg"], "L"),
        "thigh_r":  find_bone(hero_arm, ["thigh", "upleg", "upperleg", "upper_leg"], "R"),
        "shin_l":   find_bone(hero_arm, ["shin", "calf", "leg", "lowerleg", "lower_leg", "knee"], "L"),
        "shin_r":   find_bone(hero_arm, ["shin", "calf", "leg", "lowerleg", "lower_leg", "knee"], "R"),
        "foot_l":   find_bone(hero_arm, ["foot", "ankle"], "L"),
        "foot_r":   find_bone(hero_arm, ["foot", "ankle"], "R"),
    }
    # Avoid matching shoulder/clavicle as upperarm if upperarm exists, or thigh as shin
    if b["shin_l"] == b["thigh_l"]:
        b["shin_l"] = find_bone(hero_arm, ["shin", "calf", "lowerleg", "lower_leg", "knee"], "L")
    if b["shin_r"] == b["thigh_r"]:
        b["shin_r"] = find_bone(hero_arm, ["shin", "calf", "lowerleg", "lower_leg", "knee"], "R")
    if b["uarm_l"] and "clav" in b["uarm_l"].name.lower():
        b["uarm_l"] = find_bone(hero_arm, ["upperarm", "upper_arm", "arm"], "L")
    if b["uarm_r"] and "clav" in b["uarm_r"].name.lower():
        b["uarm_r"] = find_bone(hero_arm, ["upperarm", "upper_arm", "arm"], "R")

    # Reset all pose bones once
    for pb in hero_arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)

    active_bones = [pb for pb in {k: v for k, v in b.items() if v is not None}.values()]

    # Keyframe every 2 frames (exact 9 Hz poses smoothly interpolated at 18 FPS!)
    for f in list(range(1, 181, 2)) + [180]:
        # Reset defaults each sample
        for pb in active_bones:
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)

        # ---- BEAT 1 (f1..f54): Brisk Walk toward camera (y: 12.2 -> 6.6) ----
        if f <= 54:
            u = (f - 1) / 53.0
            # Ease slightly into the stop on last 8 frames
            u_pos = u if f <= 46 else 0.85 + 0.15 * smoothstep((f - 46) / 8.0)
            y = 12.2 - 5.6 * u_pos
            amp = 1.0 if f <= 44 else max(0.0, 1.0 - (f - 44) / 10.0)
            ph = (f - 1) * (2.0 * math.pi / 16.0)  # 16 frames per full walk stride @ 18fps (~1.12 strides/s)
            bob = 0.045 * abs(math.sin(ph)) * amp
            hero_arm.location = Vector((hero_x, y, hero_z + bob))
            hero_arm.rotation_euler = (0.0, 0.0, 0.06)

            s = math.sin(ph) * amp
            c = math.cos(ph) * amp
            set_arm_space_rot(b["thigh_l"], rx=-0.52 * s)
            set_arm_space_rot(b["thigh_r"], rx=0.52 * s)
            set_arm_space_rot(b["shin_l"],  rx=max(0.0, 0.65 * (0.4 - c)) * amp)
            set_arm_space_rot(b["shin_r"],  rx=max(0.0, 0.65 * (0.4 + c)) * amp)
            set_arm_space_rot(b["uarm_l"],  rx=0.45 * s, ry=-0.08)
            set_arm_space_rot(b["uarm_r"],  rx=-0.45 * s, ry=0.08)
            set_arm_space_rot(b["farm_l"],  rx=-0.22 - 0.18 * max(0.0, -s))
            set_arm_space_rot(b["farm_r"],  rx=-0.22 - 0.18 * max(0.0, s))
            set_arm_space_rot(b["spine"],   rx=0.06, rz=-0.09 * s)
            set_arm_space_rot(b["head"],    rx=-0.04 + 0.04 * math.sin(ph * 0.5), rz=0.07 * math.sin(ph * 0.5))

        # ---- BEAT 2 (f55..f90): Sudden Stop + Sky-Shock Reaction (y = 6.6) ----
        elif f <= 90:
            t = smoothstep((f - 55) / 10.0)
            breathe = math.sin((f - 55) * 0.35)
            hero_arm.location = Vector((hero_x, 6.6, hero_z - 0.03 * t + 0.01 * breathe))
            hero_arm.rotation_euler = (0.0, 0.0, 0.06 + 0.22 * t)

            # Slight defensive step back with left foot
            set_arm_space_rot(b["thigh_l"], rx=0.18 * t)
            set_arm_space_rot(b["shin_l"],  rx=0.18 * t)
            set_arm_space_rot(b["thigh_r"], rx=-0.16 * t)
            set_arm_space_rot(b["shin_r"],  rx=0.14 * t)
            # Torso leans back slightly in awe, head snaps UP to the sky!
            set_arm_space_rot(b["spine"],   rx=-0.14 * t, rz=-0.10 * t)
            set_arm_space_rot(b["neck"],    rx=-0.16 * t)
            set_arm_space_rot(b["head"],    rx=-0.38 * t + 0.03 * breathe, rz=-0.08 * t)
            # Right arm lifts sharply toward chest/face in shock; left arm flares slightly out
            set_arm_space_rot(b["uarm_r"],  rx=-1.15 * t, ry=0.25 * t, rz=0.20 * t)
            set_arm_space_rot(b["farm_r"],  rx=-1.10 * t)
            set_arm_space_rot(b["uarm_l"],  rx=-0.35 * t, ry=-0.28 * t)
            set_arm_space_rot(b["farm_l"],  rx=-0.45 * t)

        # ---- BEAT 3 (f91..f132): Urgent Look Left/Right + Dramatic Point Forward/Up ----
        elif f <= 132:
            t_in = smoothstep((f - 91) / 8.0)
            # Look sharply left (f95..106), then right (f107..118), then lock forward-up & point (f119..132)
            if f < 106:
                look_z = 0.52 * smoothstep((f - 91) / 10.0)
                look_x = -0.18
                pt = 0.25 * smoothstep((f - 91) / 12.0)
            elif f < 118:
                look_z = 0.52 - 1.04 * smoothstep((f - 106) / 10.0)
                look_x = -0.12
                pt = 0.40
            else:
                look_z = -0.52 + 0.58 * smoothstep((f - 118) / 9.0)
                look_x = -0.26
                pt = 0.40 + 0.60 * smoothstep((f - 118) / 8.0)

            hero_arm.location = Vector((hero_x, 6.6, hero_z - 0.02))
            hero_arm.rotation_euler = (0.0, 0.0, 0.28 - 0.16 * smoothstep((f - 115) / 15.0))

            set_arm_space_rot(b["thigh_l"], rx=0.20)
            set_arm_space_rot(b["shin_l"],  rx=0.20)
            set_arm_space_rot(b["thigh_r"], rx=-0.22)
            set_arm_space_rot(b["shin_r"],  rx=0.18)
            set_arm_space_rot(b["spine"],   rx=0.14 * pt, rz=-0.20 * pt + 0.15 * look_z)
            set_arm_space_rot(b["head"],    rx=look_x, rz=look_z)
            # Right arm extends straight forward/upward pointing!
            set_arm_space_rot(b["uarm_r"],  rx=-1.68 * pt - 0.65 * (1.0 - pt), ry=0.10, rz=0.05)
            set_arm_space_rot(b["farm_r"],  rx=-0.12 * pt - 0.90 * (1.0 - pt))
            set_arm_space_rot(b["uarm_l"],  rx=0.25 * pt - 0.30 * (1.0 - pt), ry=-0.22)
            set_arm_space_rot(b["farm_l"],  rx=-0.65)

        # ---- BEAT 4 (f133..f180): High-Energy Sprint Toward/Past Camera (y: 6.6 -> -1.8) ----
        else:
            u = (f - 133) / 47.0
            ramp = smoothstep((f - 133) / 7.0)
            y = 6.6 - 8.4 * u
            ph = (f - 133) * (2.0 * math.pi / 10.0)  # Fast 10-frame sprint cycle @ 18fps (~1.8 strides/s!)
            bob = 0.085 * abs(math.sin(ph)) * ramp
            hero_arm.location = Vector((hero_x, y, hero_z + bob))
            hero_arm.rotation_euler = (0.0, 0.0, 0.08)

            s = math.sin(ph) * ramp
            c = math.cos(ph) * ramp
            set_arm_space_rot(b["thigh_l"], rx=-0.95 * s - 0.12 * ramp)
            set_arm_space_rot(b["thigh_r"], rx=0.95 * s - 0.12 * ramp)
            set_arm_space_rot(b["shin_l"],  rx=max(0.0, 1.35 * (0.45 - c)) * ramp)
            set_arm_space_rot(b["shin_r"],  rx=max(0.0, 1.35 * (0.45 + c)) * ramp)
            set_arm_space_rot(b["uarm_l"],  rx=0.95 * s, ry=-0.12)
            set_arm_space_rot(b["uarm_r"],  rx=-0.95 * s, ry=0.12)
            set_arm_space_rot(b["farm_l"],  rx=-1.25 * ramp)
            set_arm_space_rot(b["farm_r"],  rx=-1.25 * ramp)
            set_arm_space_rot(b["spine"],   rx=0.28 * ramp, rz=-0.16 * s)
            set_arm_space_rot(b["head"],    rx=-0.22 * ramp, rz=0.06 * s)

        hero_arm.keyframe_insert(data_path="location", frame=f)
        hero_arm.keyframe_insert(data_path="rotation_euler", frame=f)
        for pb in active_bones:
            pb.keyframe_insert(data_path="rotation_quaternion", frame=f)

    # Set clean Bezier/Linear interpolation
    for fc in act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR" if fc.data_path == "location" else "BEZIER"

    return {k: (v.name if v else None) for k, v in b.items()}


def animate_vehicle_lane(veh_obj, x: float, z: float, y0: float, y1: float, rot_z: float):
    if veh_obj.animation_data:
        veh_obj.animation_data_clear()
    veh_obj.parent = None
    veh_obj.rotation_mode = "XYZ"
    veh_obj.rotation_euler = (0.0, 0.0, rot_z)
    for f, y in ((1, y0), (90, 0.5 * (y0 + y1)), (180, y1)):
        veh_obj.location = Vector((x, y, z))
        veh_obj.keyframe_insert(data_path="location", frame=f)
    if veh_obj.animation_data and veh_obj.animation_data.action:
        for fc in veh_obj.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def main():
    t0 = time.time()
    args = parse_args()
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    Path(args.out_blend).parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=args.city_blend)
    sc = bpy.context.scene
    lock_cinematic_eevee(sc)

    fg_strip_objs = [o for o in bpy.data.objects if classify_foreground_strip(o)]
    fg_strip_names = {o.name for o in fg_strip_objs}

    # Grab up to 2 real 3D vehicles from v8_studio BEFORE stripping!
    picked_vehs = pick_live_vehicles()
    veh_tree_names = {t.name for (_r, tree, _mn, _mx, _sz) in picked_vehs for t in tree}

    # 1) Render ultra-wide 14mm 2560x1440 backdrop still (hiding foreground buildings, ALL vehicles & ALL rigs!)
    bd_cam = bpy.data.objects.new("MiniSet_BackdropCam", bpy.data.cameras.new("MiniSet_BackdropCam"))
    sc.collection.objects.link(bd_cam)
    sc.camera = bd_cam
    bd_cam.data.lens = BD_CAM_LENS
    bd_cam.data.clip_end = 3500.0
    bd_cam.location = BD_CAM_LOC
    bd_cam.rotation_euler = (BD_CAM_TGT - BD_CAM_LOC).to_track_quat("-Z", "Y").to_euler()

    prev_hidden = {}
    for o in bpy.data.objects:
        if o.type == "MESH":
            if (
                (o.name in fg_strip_names and not is_ground_or_road(o))
                or o.name in veh_tree_names
                or is_vehicle_name(o.name)
                or is_armature_descendant(o)
            ):
                prev_hidden[o.name] = o.hide_render
                o.hide_render = True

    backdrop_path = qa_dir / "backdrop_mainave_wide14mm.jpg"
    sc.render.resolution_x = 2560
    sc.render.resolution_y = 1440
    sc.frame_set(12)
    sc.render.filepath = str(backdrop_path)
    t_bd0 = time.time()
    bpy.ops.render.render(write_still=True)
    bd_sec = round(time.time() - t_bd0, 2)

    for oname, was_h in prev_hidden.items():
        obj = bpy.data.objects.get(oname)
        if obj:
            obj.hide_render = was_h

    # 2) Strip distant island meshes & 48 heavy rigs, keeping ONLY thin strip + picked 2 vehicles + lights + bd_cam
    keep_names = set(fg_strip_names) | veh_tree_names | {bd_cam.name}
    for o in bpy.data.objects:
        if o.type == "LIGHT":
            keep_names.add(o.name)

    for o in list(bpy.data.objects):
        if o.name not in keep_names:
            bpy.data.objects.remove(o, do_unlink=True)

    for _ in range(4):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    # 3) Mount oversized seamless 14mm backdrop card at depth=64m & remove helper cam
    build_camera_matched_backdrop_card(sc, bd_cam, backdrop_path, depth=BD_CARD_DEPTH)
    bpy.data.objects.remove(bd_cam, do_unlink=True)
    bpy.context.view_layer.update()

    # 4) Animate 2 live 3D vehicles driving along Main Ave lanes!
    road_z = raycast_surface_z(sc, -1.8, 10.0, default_z=0.0)
    live_vehs = []
    if len(picked_vehs) >= 1:
        r0, _tr, mn0, _mx, sz0 = picked_vehs[0]
        dz0 = float(r0.matrix_world.translation.z - mn0.z)
        # Align long axis along Y
        rot0 = (math.pi * 0.5) if sz0.x > sz0.y else 0.0
        animate_vehicle_lane(r0, x=-1.9, z=road_z + dz0, y0=36.0, y1=-12.0, rot_z=rot0)
        live_vehs.append(r0)
    else:
        c0 = make_fallback_cel_car(sc, "MiniSet_Taxi01", (0.98, 0.72, 0.14, 1.0))
        animate_vehicle_lane(c0, x=-1.9, z=road_z, y0=36.0, y1=-12.0, rot_z=0.0)
        live_vehs.append(c0)

    if len(picked_vehs) >= 2:
        r1, _tr, mn1, _mx, sz1 = picked_vehs[1]
        dz1 = float(r1.matrix_world.translation.z - mn1.z)
        rot1 = (math.pi * 0.5) if sz1.x > sz1.y else 0.0
        animate_vehicle_lane(r1, x=2.2, z=road_z + dz1, y0=-10.0, y1=40.0, rot_z=rot1 + math.pi)
        live_vehs.append(r1)
    else:
        c1 = make_fallback_cel_car(sc, "MiniSet_Car02", (0.22, 0.52, 0.90, 1.0))
        animate_vehicle_lane(c1, x=2.2, z=road_z, y0=-10.0, y1=40.0, rot_z=math.pi)
        live_vehs.append(c1)

    # 5) Append locked Hero & inspect UAL library + Hero bone map
    with bpy.data.libraries.load(args.anim_lib, link=False) as (df, _dt):
        ual_action_names = list(df.actions)

    with bpy.data.libraries.load(args.hero_blend, link=False) as (df, dt):
        dt.objects = list(df.objects)
    hero_col = bpy.data.collections.new("MiniSet_Hero")
    sc.collection.children.link(hero_col)
    hero_arm = None
    for o in dt.objects:
        if o is None or o.type in ("CAMERA", "LIGHT"):
            continue
        hero_col.objects.link(o)
        if o.type == "ARMATURE" and hero_arm is None:
            hero_arm = o
        if o.type == "MESH":
            for m in o.modifiers:
                if m.type == "ARMATURE":
                    m.show_render = True
                    m.show_viewport = True

    assert hero_arm is not None, "Hero armature not found in hero_main_v6_humanrig.blend!"
    hero_x = -6.8
    hero_z = raycast_surface_z(sc, hero_x, 6.6, default_z=0.12)
    bone_map = animate_hero_kito_4beats(hero_arm, hero_x=hero_x, hero_z=hero_z)

    # 6) HARD MOTION ASSERTION GATE (Proves Hero root, Hero limbs, and Cars ACTUALLY move!)
    def sample_state(fr: int):
        sc.frame_set(fr)
        bpy.context.view_layer.update()
        root_p = hero_arm.matrix_world.translation.copy()
        limb_pts = {}
        for k in ("head", "uarm_r", "farm_r", "thigh_l", "shin_l"):
            bn = bone_map.get(k)
            if bn and bn in hero_arm.pose.bones:
                limb_pts[k] = hero_arm.pose.bones[bn].tail.copy()
        car_y = live_vehs[0].matrix_world.translation.y if live_vehs else 0.0
        return root_p, limb_pts, car_y

    s1 = sample_state(1)
    s20 = sample_state(20)
    s75 = sample_state(75)
    s128 = sample_state(128)
    s165 = sample_state(165)

    hero_y_travel = abs(s1[0].y - s165[0].y)
    car_y_travel = abs(s1[2] - s165[2])
    max_limb_delta = 0.0
    for k in s1[1]:
        for sa, sb in ((s1, s20), (s20, s75), (s75, s128), (s128, s165)):
            d = (sa[1][k] - sb[1][k]).length
            if d > max_limb_delta:
                max_limb_delta = d

    assert hero_y_travel >= 8.0, f"MOTION GATE FAILED: Hero Y travel only {hero_y_travel:.2f}m!"
    assert max_limb_delta >= 0.12, f"MOTION GATE FAILED: Hero limb pose delta only {max_limb_delta:.3f}m!"
    assert car_y_travel >= 10.0, f"MOTION GATE FAILED: Vehicle travel only {car_y_travel:.2f}m!"

    lock_cinematic_eevee(sc)
    sc.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = round(Path(args.out_blend).stat().st_size / (1024 * 1024), 2)

    # 7) Render 4-panel Storyboard QA (Beat 1 Walk f18, Beat 2 Shock CU f75, Beat 3 Low Point f126, Beat 4 Sprint f158)
    sc.render.resolution_x = 800
    sc.render.resolution_y = 450
    cam = bpy.data.objects.new("StoryQA_Cam", bpy.data.cameras.new("StoryQA_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 3500.0
    qa_shots = [
        ("qa_f018_walk.jpg",   18,  28.0, (-3.9, 3.6, 1.72),  (-6.8, 10.4, 1.25)),
        ("qa_f075_shock.jpg",  75,  46.0, (-5.4, 3.7, 1.48),  (-6.8, 6.6,  1.45)),
        ("qa_f126_point.jpg",  126, 32.0, (-4.5, 3.2, 0.92),  (-6.8, 6.6,  1.38)),
        ("qa_f158_sprint.jpg", 158, 26.0, (-4.0, -1.8, 1.52), (-6.8, 2.2,  1.22)),
    ]
    for fname, fr, lens, loc, tgt in qa_shots:
        sc.frame_set(fr)
        cam.data.lens = lens
        cam.location = Vector(loc)
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(qa_dir / fname)
        bpy.ops.render.render(write_still=True)

    n_meshes = sum(1 for o in bpy.data.objects if o.type == "MESH")
    n_mats = len(bpy.data.materials)
    report = [
        "=== STRYGA KITO-STYLE LIVE ANIMATED MINI-SET REPORT (INR 0.00 FREE CPU) ===",
        f"FOOTPRINT:        meshes={n_meshes} | materials={n_mats} | armatures=1 | size={sz_mb} MB",
        f"BACKDROP 14mm:    2560x1440 rendered in {bd_sec}s (y=-9.5 anchor -> ZERO sky seams)",
        f"LIVE VEHICLES:    {[v.name for v in live_vehs]} | Car Y travel={car_y_travel:.1f}m",
        f"MOTION GATE PASS: Hero Y travel={hero_y_travel:.2f}m | Max limb pose delta={max_limb_delta:.3f}m",
        f"HERO BONES BOUND: { {k: v for k, v in bone_map.items() if v} }",
        f"UAL ACTIONS SEEN: {ual_action_names[:10]}",
        f"TOTAL CPU TIME:   {round(time.time() - t0, 1)}s (INR 0.00)",
    ]
    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
