"""
Stryga Real-3D KITO Street Mini-Set Builder (Blender 4.1.1 | 15 FPS | INR 0.00 Free CPU):
100% REAL 3D WORLD PHYSICS & LOGIC:
  1. Face-AABB 3D bmesh Corridor Slicer: preserves every building, sidewalk, curb, crosswalk, tree,
     lamppost, and long spanning road quad overlapping (X in [-44, 44], Y in [-30, 92]), while
     stripping distant island geometry and all 48 heavy city NPC/pet rigs.
  2. Seamless 360-degree Anime Sky World (ZERO flat 2D backdrop card seams).
  3. Environment-Only Raycast Grounding (hides Hero & cars during every ground probe -> ZERO self-hits!)
     + Obstacle-Clear Sidewalk Lane Scanner.
  4. Real UAL Mocap (15 FPS real-time scale=15/18) on clean stacked NLA tracks + stride-matched root
     motion + facing-aware additive head acting.
  5. Nose-First 3D Street Traffic (span_y > span_x * 1.25 verified) driving on real asphalt lanes.
  6. Hard Physics, Ground & Mocap Limb-Motion Gate before saving + 4-panel Storyboard QA.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path
import bmesh
import bpy
from mathutils import Matrix, Vector

CORR_X = (-44.0, 44.0)
CORR_Y = (-30.0, 92.0)
CORR_Z = (-5.0, 65.0)
FPS = 15
TOTAL_FRAMES = 150


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--city-blend", required=True)
    ap.add_argument("--hero-blend", required=True)
    ap.add_argument("--anim-lib", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--out-shotlist", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def world_aabb(obj) -> tuple[Vector, Vector]:
    if obj.type != "MESH" or not obj.bound_box:
        p = obj.matrix_world.translation
        return p.copy(), p.copy()
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return (
        Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
        Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))),
    )


def is_armature_descendant(obj) -> bool:
    par = obj.parent
    while par is not None:
        if par.type == "ARMATURE":
            return True
        par = par.parent
    return False


def is_vehicle_name(name: str) -> bool:
    low = name.lower()
    return any(k in low for k in ("car", "taxi", "bus", "van", "sedan", "truck", "veh", "jeep", "suv", "coupe", "auto", "loopcar"))


def is_sky_or_dome(name: str, size: Vector) -> bool:
    low = name.lower()
    if any(k in low for k in ("sky", "cloud", "dome", "backdrop", "horizon")):
        return True
    return size.z > 90.0 and (size.x > 160.0 or size.y > 160.0)


def collect_subtree(root) -> list:
    out = [root]
    for ch in root.children:
        out.extend(collect_subtree(ch))
    return out


def extract_clean_3d_cars(sc) -> list[bpy.types.Object]:
    """Extracts up to 2 compact real 3D cars, baked to (0,0,min_z=0) with long axis strictly along +Y."""
    candidates = []
    seen = set()
    for o in list(bpy.data.objects):
        if o.name in seen or is_armature_descendant(o) or not is_vehicle_name(o.name):
            continue
        root = o
        while root.parent is not None and is_vehicle_name(root.parent.name):
            root = root.parent
        if root.name in seen:
            continue
        tree = collect_subtree(root)
        for t in tree:
            seen.add(t.name)
        meshes = [t for t in tree if t.type == "MESH" and t.data and len(t.data.polygons) > 0]
        if not meshes:
            continue
        pts = [m.matrix_world @ Vector(c) for m in meshes if m.bound_box for c in m.bound_box]
        if not pts:
            continue
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        sz = mx - mn
        h_max = max(sz.x, sz.y)
        h_min = min(sz.x, sz.y)
        if 2.4 <= h_max <= 6.2 and 1.2 <= h_min <= 2.7 and 1.0 <= sz.z <= 2.6 and (h_max / max(h_min, 0.1)) >= 1.30:
            score = 0 if any(k in root.name.lower() for k in ("sedan", "taxi", "hatch", "coupe")) else 1
            candidates.append((score, h_max, root, meshes))

    candidates.sort(key=lambda item: (item[0], item[1]))
    baked_cars = []
    for idx, (_sc_v, _hm, root, meshes) in enumerate(candidates[:2]):
        copies = []
        for m in meshes:
            cp = m.copy()
            cp.data = m.data.copy()
            cp.animation_data_clear()
            cp.parent = None
            cp.matrix_world = m.matrix_world.copy()
            sc.collection.objects.link(cp)
            copies.append(cp)
        bpy.ops.object.select_all(action="DESELECT")
        for cp in copies:
            cp.select_set(True)
        bpy.context.view_layer.objects.active = copies[0]
        if len(copies) > 1:
            bpy.ops.object.join()
        car = bpy.context.view_layer.objects.active
        car.name = f"LiveCar_0{idx+1}_{root.name[:24]}"
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

        me = car.data
        verts = [v.co.copy() for v in me.vertices]
        cx = 0.5 * (min(v.x for v in verts) + max(v.x for v in verts))
        cy = 0.5 * (min(v.y for v in verts) + max(v.y for v in verts))
        mz = min(v.z for v in verts)
        for v in me.vertices:
            v.co -= Vector((cx, cy, mz))
        me.update()

        span_x = max(v.co.x for v in me.vertices) - min(v.co.x for v in me.vertices)
        span_y = max(v.co.y for v in me.vertices) - min(v.co.y for v in me.vertices)
        if span_x > span_y:
            rot90 = Matrix.Rotation(math.pi * 0.5, 4, "Z")
            for v in me.vertices:
                v.co = rot90 @ v.co
            me.update()
            span_x, span_y = span_y, span_x

        max_y = max(v.co.y for v in me.vertices)
        min_y = min(v.co.y for v in me.vertices)
        pos_z = [v.co.z for v in me.vertices if v.co.y > max_y * 0.55]
        neg_z = [v.co.z for v in me.vertices if v.co.y < min_y * 0.55]
        if pos_z and neg_z and (sum(pos_z) / len(pos_z)) > (sum(neg_z) / len(neg_z)) + 0.04:
            rot180 = Matrix.Rotation(math.pi, 4, "Z")
            for v in me.vertices:
                v.co = rot180 @ v.co
            me.update()

        assert span_y > span_x * 1.25, f"CAR PHYSICS FAIL: {car.name} span_y={span_y:.2f} <= span_x={span_x:.2f}"
        baked_cars.append(car)

    bpy.ops.object.select_all(action="DESELECT")
    return baked_cars


def slice_city_to_real3d_corridor(sc, keep_car_names: set[str]) -> tuple[int, int]:
    """
    Slices v8_studio into a real 3D street corridor using FACE-AABB OVERLAP so long spanning
    asphalt roads, sidewalks, curbs, and building walls are NEVER accidentally dropped!
    """
    objs_kept = 0
    faces_kept = 0

    for obj in list(bpy.data.objects):
        if obj.name in keep_car_names or obj.type == "LIGHT":
            continue
        if obj.type in ("CAMERA", "ARMATURE") or is_armature_descendant(obj) or is_vehicle_name(obj.name):
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        if obj.type != "MESH" or not obj.data or len(obj.data.polygons) == 0:
            bpy.data.objects.remove(obj, do_unlink=True)
            continue

        mn, mx = world_aabb(obj)
        sz = mx - mn
        if is_sky_or_dome(obj.name, sz):
            bpy.data.objects.remove(obj, do_unlink=True)
            continue

        if mx.x < CORR_X[0] or mn.x > CORR_X[1] or mx.y < CORR_Y[0] or mn.y > CORR_Y[1]:
            bpy.data.objects.remove(obj, do_unlink=True)
            continue

        if mn.x >= CORR_X[0] and mx.x <= CORR_X[1] and mn.y >= CORR_Y[0] and mx.y <= CORR_Y[1]:
            objs_kept += 1
            faces_kept += len(obj.data.polygons)
            continue

        if obj.data.users > 1:
            obj.data = obj.data.copy()
        mw = obj.matrix_world.copy()
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        out_faces = []
        for f in bm.faces:
            pts = [mw @ v.co for v in f.verts]
            fx0 = min(p.x for p in pts); fx1 = max(p.x for p in pts)
            fy0 = min(p.y for p in pts); fy1 = max(p.y for p in pts)
            fz0 = min(p.z for p in pts); fz1 = max(p.z for p in pts)
            if not (
                fx1 >= CORR_X[0] and fx0 <= CORR_X[1]
                and fy1 >= CORR_Y[0] and fy0 <= CORR_Y[1]
                and fz1 >= CORR_Z[0] and fz0 <= CORR_Z[1]
            ):
                out_faces.append(f)

        if len(out_faces) == len(bm.faces):
            bm.free()
            bpy.data.objects.remove(obj, do_unlink=True)
            continue

        if out_faces:
            bmesh.ops.delete(bm, geom=out_faces, context="FACES")
            loose_e = [e for e in bm.edges if not e.link_faces]
            if loose_e:
                bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
            loose_v = [v for v in bm.verts if not v.link_faces]
            if loose_v:
                bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
            bm.to_mesh(obj.data)
            obj.data.update()
        n_f = len(bm.faces)
        bm.free()
        if n_f == 0:
            bpy.data.objects.remove(obj, do_unlink=True)
        else:
            objs_kept += 1
            faces_kept += n_f

    return objs_kept, faces_kept


def setup_360_anime_sky_world(sc):
    w = sc.world or bpy.data.worlds.new("Stryga_360_AnimeSky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.05
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.76, 0.90, 0.99, 1.0)
    ramp.color_ramp.elements[1].position = 0.38
    ramp.color_ramp.elements[1].color = (0.28, 0.62, 0.96, 1.0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def lock_cinematic_eevee_15fps(sc):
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
        ("bloom_intensity", 0.05),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    suns = [o for o in bpy.data.objects if o.type == "LIGHT" and o.data.type == "SUN"]
    if not suns:
        ld = bpy.data.lights.new("Stryga_KeySun", type="SUN")
        lo = bpy.data.objects.new("Stryga_KeySun", ld)
        sc.collection.objects.link(lo)
        lo.rotation_euler = (math.radians(52), math.radians(18), math.radians(32))
        suns = [lo]
    for s in suns[:1]:
        s.data.color = (1.0, 0.95, 0.87)
        s.data.energy = max(float(s.data.energy), 2.5)
        if hasattr(s.data, "use_shadow"):
            s.data.use_shadow = True


def hide_dynamic_objects(dyn_objs: list) -> list[tuple]:
    saved = []
    for o in dyn_objs:
        if o is not None:
            saved.append((o, o.hide_viewport))
            o.hide_viewport = True
    bpy.context.view_layer.update()
    return saved


def restore_dynamic_objects(saved: list[tuple]):
    for o, prev in saved:
        if o is not None:
            o.hide_viewport = prev
    bpy.context.view_layer.update()


def raycast_env_z(sc, x: float, y: float, z_top: float = 1.65) -> tuple[bool, float, str]:
    """Raycasts downward strictly against static environment geometry (call with dynamic objects hidden!)."""
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _n, _i, obj, _m = sc.ray_cast(deps, Vector((x, y, z_top)), Vector((0.0, 0.0, -1.0)), distance=z_top + 4.0)
    if hit and obj:
        return True, float(loc.z), obj.name
    return False, 0.0, ""


def scan_clear_sidewalk_lane(sc, dyn_objs: list, y_min: float = -1.5, y_max: float = 15.5) -> tuple[float, float, str, float]:
    """
    Scans west sidewalk (x in [-10.8 .. -5.6]) with Hero & cars hidden so ONLY static street
    geometry is probed. Returns (best_x, best_z, hit_obj_name, road_z).
    """
    saved = hide_dynamic_objects(dyn_objs)
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        ok_rd, road_z, rd_name = raycast_env_z(sc, -2.0, 8.0, z_top=1.8)
        if not ok_rd:
            road_z = 0.0

        best_score = -1e9
        best_x = -7.6
        best_z = road_z + 0.12
        best_hit = rd_name

        for xi in range(25):
            x = -5.6 - xi * 0.22  # -5.60 .. -10.88
            z_samples = []
            hit_names = []
            blocked = 0
            for yi in range(35):
                y = y_min + (y_max - y_min) * (yi / 34.0)
                ok, gz, hname = raycast_env_z(sc, x, y, z_top=1.55)
                if not ok or gz > road_z + 0.65 or gz < road_z - 0.35:
                    blocked += 3
                    continue
                z_samples.append(gz)
                hit_names.append(hname)
                for dx, dy in ((0.60, 0.0), (-0.60, 0.0), (0.0, 0.60), (0.0, -0.60)):
                    h, _l, _n, _i, _ho, _m = sc.ray_cast(
                        deps, Vector((x, y, gz + 0.90)), Vector((dx, dy, 0.0)).normalized(), distance=0.68
                    )
                    if h:
                        blocked += 2
                h_up, _lu, _n, _i, _hu, _m = sc.ray_cast(
                    deps, Vector((x, y, gz + 0.45)), Vector((0.0, 0.0, 1.0)), distance=1.50
                )
                if h_up:
                    blocked += 2

            if len(z_samples) < 20:
                continue
            med_z = sorted(z_samples)[len(z_samples) // 2]
            pref_x = -abs(x - (-7.8)) * 1.4
            # Reward sidewalk elevation (typically 0.05..0.35m above asphalt road_z)
            elev_bonus = 6.0 if (road_z + 0.03) <= med_z <= (road_z + 0.45) else 0.0
            score = elev_bonus + pref_x - blocked * 5.0
            if score > best_score:
                best_score = score
                best_x = round(x, 3)
                best_z = round(med_z, 4)
                best_hit = hit_names[len(hit_names) // 2]

        return best_x, best_z, best_hit, round(road_z, 4)
    finally:
        restore_dynamic_objects(saved)


def measure_hero_foot_offset_and_facing(sc, hero_arm, hero_meshes: list, frame: int = 1) -> tuple[float, float]:
    sc.frame_set(frame)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    min_z = 1e9
    face_y = None
    head_y = None
    for o in hero_meshes:
        eo = o.evaluated_get(deps)
        me = eo.to_mesh()
        if not me or len(me.vertices) == 0:
            eo.to_mesh_clear()
            continue
        mw = eo.matrix_world
        zs = [(mw @ v.co).z for v in me.vertices]
        if zs:
            mz = min(zs)
            if mz < min_z:
                min_z = mz
        low = o.name.lower()
        if "face" in low:
            ys = [(mw @ v.co).y for v in me.vertices]
            face_y = sum(ys) / len(ys)
        elif low == "base_head" or ("head" in low and "outline" not in low):
            ys = [(mw @ v.co).y for v in me.vertices]
            head_y = sum(ys) / len(ys)
        eo.to_mesh_clear()

    foot_offset = (min_z - hero_arm.matrix_world.translation.z) if min_z < 1e8 else 0.0
    face_dir_y = -1.0
    if face_y is not None and head_y is not None:
        face_dir_y = -1.0 if (face_y < head_y) else 1.0
    return foot_offset, face_dir_y


def strip_horizontal_root_drift(act):
    for fc in act.fcurves:
        if fc.data_path.endswith(".location") and fc.array_index in (0, 1):
            dp = fc.data_path.lower()
            if '"root"' in dp or '"pelvis"' in dp or '"hips"' in dp:
                for kp in fc.keyframe_points:
                    kp.co.y = 0.0
                    kp.handle_left.y = 0.0
                    kp.handle_right.y = 0.0


def set_arm_space_rot(pbone, rx: float = 0.0, ry: float = 0.0, rz: float = 0.0):
    if pbone is None:
        return
    pbone.rotation_mode = "QUATERNION"
    b_mat = pbone.bone.matrix_local.to_3x3()
    r_arm = Matrix.Rotation(rz, 3, "Z") @ Matrix.Rotation(ry, 3, "Y") @ Matrix.Rotation(rx, 3, "X")
    pbone.rotation_quaternion = (b_mat.transposed() @ r_arm @ b_mat).to_quaternion()


def bind_hero_ual_mocap_15fps(sc, hero_arm, hero_meshes: list, live_cars: list, anim_lib: str, hero_x: float, sidewalk_z: float) -> dict:
    wanted = {
        "walk": "StrygaHuman_Walk_18fps",
        "idle": "StrygaHuman_Idle_18fps",
        "interact": "StrygaHuman_Interact_18fps",
        "jog": "StrygaHuman_Jog_18fps",
    }
    loaded = {}
    with bpy.data.libraries.load(anim_lib, link=False) as (df, dt):
        avail = set(df.actions)
        dt.actions = [name for name in wanted.values() if name in avail]
    for k, name in wanted.items():
        act = bpy.data.actions.get(name)
        if act:
            strip_horizontal_root_drift(act)
            loaded[k] = act

    hero_arm.data.pose_position = "POSE"
    if hero_arm.animation_data:
        hero_arm.animation_data_clear()
    hero_arm.animation_data_create()

    hero_arm.location = Vector((hero_x, 14.0, sidewalk_z))
    hero_arm.rotation_mode = "XYZ"
    hero_arm.rotation_euler = (0.0, 0.0, 0.0)
    _fo, face_dir_y = measure_hero_foot_offset_and_facing(sc, hero_arm, hero_meshes, frame=1)
    base_rot_z = 0.0 if face_dir_y < 0.0 else math.pi
    hero_arm.rotation_euler = (0.0, 0.0, base_rot_z)

    # Stacked NLA Tracks: 1 track per cross-fading UAL mocap beat (15/18 real-time scale!)
    rt_scale = FPS / 18.0

    def add_nla_segment(act_key: str, f_start: int, f_end: int, blend_in: int = 4):
        act = loaded.get(act_key) or loaded.get("idle") or next(iter(loaded.values()), None)
        if not act:
            return
        trk = hero_arm.animation_data.nla_tracks.new()
        trk.name = f"UAL_{act_key}_{f_start}_{f_end}"
        a0, a1 = act.frame_range
        act_span = max(1.0, a1 - a0)
        one_rep = act_span * rt_scale
        dur = float(f_end - f_start + 1)
        st = trk.strips.new(f"{act_key}_{f_start}_{f_end}", f_start, act)
        st.scale = rt_scale
        st.action_frame_start = a0
        if dur >= one_rep:
            st.action_frame_end = a1
            st.repeat = dur / one_rep
        else:
            st.repeat = 1.0
            st.action_frame_end = a0 + max(1.0, dur / rt_scale)
        st.blend_type = "REPLACE"
        st.blend_in = float(blend_in)
        st.extrapolation = "NOTHING"

    add_nla_segment("walk", 1, 45, blend_in=0)
    add_nla_segment("idle", 42, 75, blend_in=5)
    add_nla_segment("interact", 72, 107, blend_in=5)
    add_nla_segment("jog", 104, TOTAL_FRAMES, blend_in=5)

    # Measure exact mocap shoe offset at Frame 1 BEFORE placing root keyframes
    foot_off_mocap, _ = measure_hero_foot_offset_and_facing(sc, hero_arm, hero_meshes, frame=1)

    # Facing-aware additive head/neck acting NLA track (rx_up = 0.35 * face_dir_y tilts face UP!)
    head_pb = hero_arm.pose.bones.get("Head") or next((pb for pb in hero_arm.pose.bones if "head" in pb.name.lower()), None)
    neck_pb = hero_arm.pose.bones.get("neck_01") or next((pb for pb in hero_arm.pose.bones if "neck" in pb.name.lower()), None)
    if head_pb is not None:
        up_sign = face_dir_y  # -1.0 if facing -Y, +1.0 if facing +Y
        head_act = bpy.data.actions.new("Hero_HeadActing_Overlay_15fps")
        hero_arm.animation_data.action = head_act
        head_poses = [
            (1,   0.00,  0.00),
            (40,  0.00,  0.04),
            (52,  0.34 * up_sign, -0.22),
            (72,  0.36 * up_sign, -0.18),
            (84,  0.10 * up_sign,  0.42),
            (96,  0.16 * up_sign, -0.38),
            (106, 0.05 * up_sign,  0.00),
            (150, 0.06 * up_sign,  0.00),
        ]
        for fr, rx, rz in head_poses:
            set_arm_space_rot(head_pb, rx=rx, rz=rz)
            head_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
            if neck_pb is not None:
                set_arm_space_rot(neck_pb, rx=rx * 0.45, rz=rz * 0.35)
                neck_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
        t_head = hero_arm.animation_data.nla_tracks.new()
        t_head.name = "Hero_HeadActing_Overlay"
        st_h = t_head.strips.new("HeadActing", 1, head_act)
        st_h.blend_type = "REPLACE"
        st_h.extrapolation = "HOLD"
        hero_arm.animation_data.action = None

    # Sample exact static sidewalk Z along Hero's path with ALL dynamic objects (Hero + cars) hidden!
    root_keys = [
        (1,   14.00, base_rot_z),
        (42,   9.94, base_rot_z),
        (47,   9.60, base_rot_z + 0.18),
        (72,   9.60, base_rot_z + 0.22),
        (103,  9.60, base_rot_z + 0.06),
        (107,  9.20, base_rot_z),
        (150,  0.00, base_rot_z),
    ]
    saved = hide_dynamic_objects(hero_meshes + [hero_arm] + live_cars)
    sampled_gz = {}
    try:
        for fr, y_pos, _rz in root_keys:
            ok, gz, _ = raycast_env_z(sc, hero_x, y_pos, z_top=1.55)
            sampled_gz[fr] = gz if ok else sidewalk_z
    finally:
        restore_dynamic_objects(saved)

    root_act = bpy.data.actions.new("Hero_RootMotion_15fps")
    hero_arm.animation_data.action = root_act
    for fr, y_pos, rz in root_keys:
        cur_z = sampled_gz[fr] - foot_off_mocap
        hero_arm.location = Vector((hero_x, y_pos, cur_z))
        hero_arm.rotation_euler = (0.0, 0.0, rz)
        hero_arm.keyframe_insert(data_path="location", frame=fr)
        hero_arm.keyframe_insert(data_path="rotation_euler", frame=fr)

    for fc in root_act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR" if fc.data_path == "location" else "BEZIER"

    # Push root_act to its own explicit NLA track so ALL tracks evaluate deterministically
    t_root = hero_arm.animation_data.nla_tracks.new()
    t_root.name = "Hero_RootMotion_15fps"
    st_r = t_root.strips.new("RootMotion", 1, root_act)
    st_r.blend_type = "REPLACE"
    st_r.extrapolation = "HOLD"
    hero_arm.animation_data.action = None

    return {
        "ual_loaded": sorted(loaded.keys()),
        "foot_offset": round(foot_off_mocap, 4),
        "face_dir_y": face_dir_y,
        "gz_f1": round(sampled_gz[1], 4),
    }


def animate_real3d_cars(sc, cars: list[bpy.types.Object]) -> list[str]:
    saved = hide_dynamic_objects(cars)
    try:
        ok_l, road_z_l, _ = raycast_env_z(sc, -2.1, 10.0, z_top=1.8)
        ok_r, road_z_r, _ = raycast_env_z(sc,  2.2, 10.0, z_top=1.8)
    finally:
        restore_dynamic_objects(saved)
    rz_l = road_z_l if ok_l else 0.0
    rz_r = road_z_r if ok_r else 0.0

    lane_cfgs = [
        (-2.1, rz_l, 44.0, -28.0, math.pi),
        ( 2.2, rz_r, -24.0, 56.0, 0.0),
    ]
    names = []
    for car, (lx, lz, y0, y1, rot_z) in zip(cars, lane_cfgs):
        if car.animation_data:
            car.animation_data_clear()
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rot_z)
        for fr, yy in ((1, y0), (75, 0.5 * (y0 + y1)), (TOTAL_FRAMES, y1)):
            car.location = Vector((lx, yy, lz))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
        names.append(car.name)
    return names


def build_kito_5shot_15fps_list(hero_x: float, sidewalk_z: float) -> dict:
    z = sidewalk_z
    cx_near = hero_x + 2.4
    cx_mid  = hero_x + 3.0
    cx_cu   = hero_x + 1.65
    return {
        "fps": FPS,
        "total_frames": TOTAL_FRAMES,
        "shots": [
            {
                "name": "shot1_low34_walk_track",
                "type": "animated",
                "start": 1,
                "end": 42,
                "lens": 30.0,
                "loc_start": [cx_mid, 8.8, z + 1.38],
                "loc_end":   [cx_mid, 4.9, z + 1.32],
                "tgt_start": [hero_x, 14.0, z + 1.08],
                "tgt_end":   [hero_x,  9.9, z + 1.08],
                "skip_step": 1,
                "hide_collections": []
            },
            {
                "name": "shot2_side_stop_sky_look",
                "type": "animated",
                "start": 43,
                "end": 72,
                "lens": 42.0,
                "loc_start": [hero_x + 2.8, 7.6, z + 1.35],
                "loc_end":   [hero_x + 2.4, 7.9, z + 1.28],
                "tgt_start": [hero_x, 9.6, z + 1.28],
                "tgt_end":   [hero_x, 9.6, z + 1.42],
                "skip_step": 1,
                "hide_collections": []
            },
            {
                "name": "shot3_dramatic_low_closeup",
                "type": "animated",
                "start": 73,
                "end": 104,
                "lens": 38.0,
                "loc_start": [cx_cu, 7.2, z + 0.88],
                "loc_end":   [cx_cu - 0.15, 7.55, z + 0.84],
                "tgt_start": [hero_x, 9.6, z + 1.32],
                "tgt_end":   [hero_x, 9.6, z + 1.36],
                "skip_step": 1,
                "hide_collections": []
            },
            {
                "name": "shot4_sprint_launch_over_shoulder",
                "type": "animated",
                "start": 105,
                "end": 124,
                "lens": 28.0,
                "loc_start": [hero_x + 2.1, 11.4, z + 1.48],
                "loc_end":   [hero_x + 2.3,  8.6, z + 1.36],
                "tgt_start": [hero_x, 9.2, z + 1.12],
                "tgt_end":   [hero_x, 5.2, z + 1.12],
                "skip_step": 1,
                "hide_collections": []
            },
            {
                "name": "shot5_low_chase_sprint_parallax",
                "type": "animated",
                "start": 125,
                "end": 150,
                "lens": 26.0,
                "loc_start": [cx_near, 1.8, z + 1.18],
                "loc_end":   [cx_near + 0.3, -4.6, z + 1.12],
                "tgt_start": [hero_x, 5.2, z + 1.05],
                "tgt_end":   [hero_x, 0.0, z + 1.05],
                "skip_step": 1,
                "hide_collections": []
            }
        ]
    }


def main():
    t0 = time.time()
    args = parse_args()
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    Path(args.out_blend).parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=args.city_blend)
    sc = bpy.context.scene
    lock_cinematic_eevee_15fps(sc)

    live_cars = extract_clean_3d_cars(sc)
    keep_car_names = {c.name for c in live_cars}

    env_objs_kept, env_faces_kept = slice_city_to_real3d_corridor(sc, keep_car_names)
    assert env_objs_kept >= 6 and env_faces_kept >= 1500, (
        f"REAL-3D GATE FAILED: only {env_objs_kept} env meshes / {env_faces_kept} faces kept!"
    )

    for _ in range(4):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    setup_360_anime_sky_world(sc)
    bpy.context.view_layer.update()

    car_names = animate_real3d_cars(sc, live_cars)
    hero_x, sidewalk_z, sw_mesh_name, road_z = scan_clear_sidewalk_lane(sc, live_cars, y_min=-1.5, y_max=15.5)

    with bpy.data.libraries.load(args.hero_blend, link=False) as (df, dt):
        dt.objects = list(df.objects)
    hero_col = bpy.data.collections.new("MiniSet_Hero")
    sc.collection.children.link(hero_col)
    hero_arm = None
    hero_meshes = []
    for o in dt.objects:
        if o is None or o.type in ("CAMERA", "LIGHT"):
            continue
        hero_col.objects.link(o)
        if o.type == "ARMATURE" and hero_arm is None:
            hero_arm = o
        elif o.type == "MESH":
            hero_meshes.append(o)
            for m in o.modifiers:
                if m.type == "ARMATURE":
                    m.show_render = True
                    m.show_viewport = True

    assert hero_arm is not None, "Hero armature missing!"
    mocap_info = bind_hero_ual_mocap_15fps(sc, hero_arm, hero_meshes, live_cars, args.anim_lib, hero_x, sidewalk_z)

    # HARD PHYSICS, GROUNDING & MOCAP MOTION GATE (with env-only ground probe!)
    sc.frame_set(1)
    bpy.context.view_layer.update()
    p1 = hero_arm.matrix_world.translation.copy()
    foot_off_f1, _ = measure_hero_foot_offset_and_facing(sc, hero_arm, hero_meshes, frame=1)
    shoe_z_f1 = p1.z + foot_off_f1

    saved = hide_dynamic_objects(hero_meshes + [hero_arm] + live_cars)
    try:
        ok_g1, gz_f1, g1_name = raycast_env_z(sc, hero_x, p1.y, z_top=1.55)
    finally:
        restore_dynamic_objects(saved)
    target_z_f1 = gz_f1 if ok_g1 else sidewalk_z

    # Check limb pose delta across Walk / Idle / Interact / Jog
    bone_names = [b for b in ("foot_l", "foot_r", "lowerarm_r", "Head") if b in hero_arm.pose.bones]
    pose_pts = {}
    for fr in (1, 12, 60, 90, 135):
        sc.frame_set(fr)
        bpy.context.view_layer.update()
        pose_pts[fr] = {bn: hero_arm.pose.bones[bn].tail.copy() for bn in bone_names}
    max_limb_delta = 0.0
    for bn in bone_names:
        for fa, fb in ((1, 12), (12, 60), (60, 90), (90, 135)):
            d = (pose_pts[fa][bn] - pose_pts[fb][bn]).length
            if d > max_limb_delta:
                max_limb_delta = d

    sc.frame_set(145)
    bpy.context.view_layer.update()
    p145 = hero_arm.matrix_world.translation.copy()
    hero_travel = abs(p1.y - p145.y)

    assert hero_travel >= 10.0, f"MOTION GATE FAILED: Hero travel only {hero_travel:.2f}m"
    assert max_limb_delta >= 0.08, f"MOCAP GATE FAILED: Hero limb delta only {max_limb_delta:.3f}m"
    assert abs(shoe_z_f1 - target_z_f1) <= 0.10, (
        f"GROUND GATE FAILED: shoe_z={shoe_z_f1:.3f} vs env_ground_z={target_z_f1:.3f} (hit={g1_name})"
    )

    shotlist = build_kito_5shot_15fps_list(hero_x, sidewalk_z)
    Path(args.out_shotlist).write_text(json.dumps(shotlist, indent=2) + "\n", encoding="utf-8")

    lock_cinematic_eevee_15fps(sc)
    sc.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = round(Path(args.out_blend).stat().st_size / (1024 * 1024), 2)

    sc.render.resolution_x = 800
    sc.render.resolution_y = 450
    cam = bpy.data.objects.new("StoryQA_Cam", bpy.data.cameras.new("StoryQA_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 2500.0

    qa_pick = [
        ("qa_s1_walk.jpg",   shotlist["shots"][0], 20),
        ("qa_s2_stop.jpg",   shotlist["shots"][1], 60),
        ("qa_s3_cu.jpg",     shotlist["shots"][2], 88),
        ("qa_s5_sprint.jpg", shotlist["shots"][4], 140),
    ]
    for fname, sh, fr in qa_pick:
        u = max(0.0, min(1.0, (fr - sh["start"]) / max(float(sh["end"] - sh["start"]), 1.0)))
        loc = Vector(sh["loc_start"]).lerp(Vector(sh["loc_end"]), u)
        tgt = Vector(sh["tgt_start"]).lerp(Vector(sh["tgt_end"]), u)
        sc.frame_set(fr)
        cam.data.lens = float(sh["lens"])
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(qa_dir / fname)
        bpy.ops.render.render(write_still=True)

    n_meshes = sum(1 for o in bpy.data.objects if o.type == "MESH")
    n_mats = len(bpy.data.materials)
    report = [
        "=== STRYGA REAL-3D KITO 15 FPS MINI-SET PHYSICS REPORT (INR 0.00 FREE CPU) ===",
        f"REAL 3D CORRIDOR: env_meshes={env_objs_kept} ({env_faces_kept} real 3D faces) | total_meshes={n_meshes} | materials={n_mats} | size={sz_mb} MB",
        f"SKY / BACKDROP:   360-deg seamless anime World sky (ZERO flat 2D poster card!)",
        f"SIDEWALK SCANNER: hero_x={hero_x:.2f} | road_z={road_z:.3f} | sidewalk_z={sidewalk_z:.3f} ({sw_mesh_name}) | shoe_z_f1={shoe_z_f1:.3f} (err={abs(shoe_z_f1-target_z_f1)*100:.1f} cm)",
        f"REAL UAL MOCAP:   actions={mocap_info['ual_loaded']} @ 15 FPS | Hero travel={hero_travel:.2f}m | max_limb_delta={max_limb_delta:.3f}m",
        f"NOSE-FIRST CARS:  {car_names} (length > 1.25x width verified!)",
        f"TOTAL CPU TIME:   {round(time.time() - t0, 1)}s (INR 0.00)",
    ]
    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
