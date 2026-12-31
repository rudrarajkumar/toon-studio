import bpy
import bmesh
import math
import os
import sys
import random
import zipfile
import numpy as np
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import weather_engine_v1 as weather

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def srgb(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def get_or_create_col(name, parent=None):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(c)
    return c

def link_only(obj, col):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)

def set_smooth(me):
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()

def make_mat(name, rgb, rough=0.70, spec=0.35, metal=0.0, coat=0.0, alpha=1.0, emit_rgb=None, emit_str=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.12
    if alpha < 0.99:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = 'BLENDED'
        elif hasattr(m, "blend_method"):
            m.blend_method = 'BLEND'
    if emit_rgb is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (srgb(emit_rgb[0]), srgb(emit_rgb[1]), srgb(emit_rgb[2]), 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_str
    return m

def make_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), bevel=0.0):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts:
        v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=2, affect='EDGES')
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    if bevel > 0.0:
        set_smooth(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    return o

def make_cyl(name, center, r, h, mat, col, segs=16, rot_deg=(0, 0, 0), r2=None):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r, radius2=(r if r2 is None else r2), depth=h)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    col.objects.link(o)
    return o

def add_wall_with_openings(name, p0, p1, z_bot, wall_h, thick, mat, col, openings=()):
    d = Vector((p1[0] - p0[0], p1[1] - p0[1], 0.0))
    L = d.length
    ang = math.degrees(math.atan2(d.y, d.x))
    ex = d.normalized()

    def seg_box(s_idx, u0, u1, zb, zt):
        if (u1 - u0) < 0.03 or (zt - zb) < 0.03:
            return
        mid_u = 0.5 * (u0 + u1)
        c = Vector((p0[0], p0[1], 0.0)) + ex * mid_u + Vector((0, 0, z_bot + 0.5 * (zb + zt)))
        make_box(f"{name}_{s_idx}", c, (u1 - u0, thick, zt - zb), mat, col, rot_deg=(0, 0, ang))

    ops = sorted(openings, key=lambda o: o[0])
    cur, idx = 0.0, 0
    for u0, u1, oz0, oz1 in ops:
        seg_box(idx, cur, u0, 0.0, wall_h); idx += 1
        if oz0 > 0.02:
            seg_box(idx, u0, u1, 0.0, oz0); idx += 1
        if oz1 < wall_h - 0.02:
            seg_box(idx, u0, u1, oz1, wall_h); idx += 1
        cur = u1
    seg_box(idx, cur, L, 0.0, wall_h)

def world_bbox(objs):
    mn, mx = Vector((1e9, 1e9, 1e9)), Vector((-1e9, -1e9, -1e9))
    for o in objs:
        if o.type != 'MESH' or len(o.data.vertices) == 0:
            continue
        mw = o.matrix_world
        for c in o.bound_box:
            p = mw @ Vector(c)
            mn.x = min(mn.x, p.x); mn.y = min(mn.y, p.y); mn.z = min(mn.z, p.z)
            mx.x = max(mx.x, p.x); mx.y = max(mx.y, p.y); mx.z = max(mx.z, p.z)
    return mn, mx

def unzip_pack(zip_path, dst_dir):
    if not os.path.exists(zip_path):
        return None
    os.makedirs(dst_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dst_dir)
    return dst_dir

def index_files(root_dir, exts):
    hits = []
    if not root_dir or not os.path.exists(root_dir):
        return hits
    for r, _, fs in os.walk(root_dir):
        for fn in fs:
            if os.path.splitext(fn)[1].lower() in exts:
                hits.append(os.path.join(r, fn))
    hits.sort()
    return hits

def load_normalized_proto(asset_path, proto_name, target_h=None, proto_col=None):
    before = set(bpy.data.objects)
    ext = os.path.splitext(asset_path)[1].lower()
    try:
        if ext in (".gltf", ".glb"):
            bpy.ops.import_scene.gltf(filepath=asset_path)
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=asset_path)
        else:
            return None
    except Exception:
        return None

    added = [o for o in bpy.data.objects if o not in before]
    meshes = []
    for o in added:
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world.copy()
            o.parent = None
            o.matrix_world = mw
            meshes.append(o)
        else:
            bpy.data.objects.remove(o, do_unlink=True)
    if not meshes:
        return None

    bpy.ops.object.select_all(action='DESELECT')
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    mn, mx = world_bbox([obj])
    dz = max(mx.z - mn.z, 1e-4)
    cx, cy = 0.5 * (mn.x + mx.x), 0.5 * (mn.y + mx.y)
    sc = (target_h / dz) if target_h else 1.0
    shift = Vector((-cx, -cy, -mn.z))
    for v in obj.data.vertices:
        v.co = (v.co + shift) * sc
    obj.data.update()
    obj.location = obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)
    obj.name = proto_name
    obj.data.name = f"{proto_name}_Mesh"
    if proto_col:
        link_only(obj, proto_col)
    return obj

def place_inst(proto, name, loc, rot_z=0.0, scale=1.0, col=None):
    inst = bpy.data.objects.new(name, proto.data)
    inst.location = Vector(loc)
    inst.rotation_euler = (0.0, 0.0, math.radians(rot_z))
    inst.scale = (scale, scale, scale) if isinstance(scale, (int, float)) else Vector(scale)
    (col or bpy.context.scene.collection).objects.link(inst)
    return inst

# ==============================================================================
# 0. QUICK MALL MULLION POLISH (SHARPENS PART 2 GLASS ATRIUM MALL!)
# ==============================================================================
def polish_mall_mullions(col_mall):
    mat_mull = make_mat("Mall_Mullion_Slate", (0.18, 0.21, 0.26), rough=0.38, metal=0.70)
    mx, my = 102.0, 112.0
    # Vertical & horizontal architectural mullions across center glass atrium!
    for dx in (-7.8, -3.9, 0.0, 3.9, 7.8):
        make_box(f"Mall_AtriumVMull_{int(dx*10)}", (mx + dx, my - 12.28, 8.4), (0.18, 0.24, 16.0), mat_mull, col_mall)
    for fz in (5.4, 10.4, 15.8):
        make_box(f"Mall_AtriumHMull_{int(fz*10)}", (mx, my - 12.28, fz), (15.8, 0.24, 0.24), mat_mull, col_mall)
    # Wing storefront frames + mullions
    for sx in (-15.0, 15.0):
        for fz in (2.8, 8.0, 13.0):
            for dx in (-6.4, -2.1, 2.1, 6.4):
                make_box(f"Mall_WinVM_{int(sx)}_{int(fz)}_{int(dx*10)}", (mx + sx + dx, my - 12.60, fz), (0.14, 0.18, 3.7), mat_mull, col_mall)
            for dz in (-1.82, 1.82):
                make_box(f"Mall_WinHM_{int(sx)}_{int(fz)}_{int(dz*10)}", (mx + sx, my - 12.60, fz + dz), (13.0, 0.18, 0.16), mat_mull, col_mall)
    slog("  [POLISHED MALL] Added architectural slate curtain-wall mullions across atrium & wings.")

# ==============================================================================
# 1. MODERN 3-STORY SCHOOL CAMPUS + WALK-IN CLASSROOM + FULL PLAYGROUND (PAD C)
# ==============================================================================
def build_school_and_playground(tree_protos, bush_protos, flower_protos):
    slog("=== Building Pad C: Modern 3-Story School Campus, Walk-In Classroom & Full Playground ===")
    pad_c = bpy.data.objects.get("Pad_C_SchoolPlayground_Foundation")
    if pad_c:
        bpy.data.objects.remove(pad_c, do_unlink=True)

    root_col  = get_or_create_col("World_SchoolAndPlayground")
    col_sch1  = get_or_create_col("School_Floor1_Classroom", root_col)
    col_sch23 = get_or_create_col("School_UpperFloors_Roof", root_col)
    col_play  = get_or_create_col("School_Playground_Sports", root_col)

    # Contemporary Cosmopolitan Campus Materials (Zero Japanese Architecture!)
    mat_campus = make_mat("Sch_CampusConcrete", (0.80, 0.80, 0.78), rough=0.76)
    mat_brick  = make_mat("Sch_ModernWarmBrick", (0.66, 0.36, 0.25), rough=0.78)
    mat_white  = make_mat("Sch_PrecastWhite", (0.93, 0.93, 0.91), rough=0.62)
    mat_slate  = make_mat("Sch_SlateSteel", (0.18, 0.21, 0.26), rough=0.38, metal=0.68)
    mat_glass  = make_mat("Sch_Glass_WarmGlow_Window", (0.66, 0.82, 0.94), rough=0.06, coat=1.0, alpha=0.30,
                          emit_rgb=(1.0, 0.90, 0.68), emit_str=0.10)
    mat_flr    = make_mat("Sch_ClassroomTile", (0.86, 0.84, 0.79), rough=0.45)
    mat_wall_i = make_mat("Sch_InteriorCream", (0.95, 0.94, 0.90), rough=0.80)
    mat_board  = make_mat("Sch_ChalkboardGreen", (0.11, 0.28, 0.19), rough=0.65)
    mat_desk_w = make_mat("Sch_DeskMaple", (0.76, 0.58, 0.36), rough=0.50)
    mat_locker = make_mat("Sch_LockerBlue", (0.24, 0.44, 0.66), rough=0.42, metal=0.35)
    mat_court_b= make_mat("Play_CourtTeal", (0.14, 0.44, 0.48), rough=0.78)
    mat_court_r= make_mat("Play_CourtTerracotta", (0.70, 0.32, 0.24), rough=0.78)
    mat_turf   = make_mat("Play_SoccerTurf", (0.20, 0.54, 0.22), rough=0.86)
    mat_line   = make_mat("Play_WhiteLine", (0.96, 0.96, 0.98), rough=0.60)
    mat_orange = make_mat("Play_RimOrange", (0.90, 0.32, 0.10), rough=0.40, metal=0.45)
    mat_yellow = make_mat("Play_SlideYellow", (0.94, 0.72, 0.14), rough=0.36, coat=0.35)
    mat_red    = make_mat("Play_SwingRed", (0.78, 0.18, 0.20), rough=0.42)
    mat_blue   = make_mat("Play_ClimbBlue", (0.18, 0.46, 0.78), rough=0.42)
    mat_sand   = make_mat("Play_SafetySand", (0.86, 0.78, 0.62), rough=0.92)
    mat_wood   = make_mat("Play_BenchWood", (0.56, 0.36, 0.20), rough=0.62)

    # Full Campus Pad: X in [64, 146] (82m wide), Y in [-67, -34] (33m deep, North edge faces South Garden Blvd at Y=-24!)
    # Wait: let's extend campus depth nicely into X=[64..148], Y=[-67..-34] AND soccer/play area seamlessly across X=[104..146]!
    make_box("Sch_CampusGround", (106.0, -50.5, 0.05), (84.0, 34.0, 0.10), mat_campus, col_play)

    # Low campus perimeter wall with wide front entrance gate facing South Garden Blvd (Y=-33.6)!
    make_box("Sch_Wall_FrontL", (72.0, -33.7, 0.65), (15.0, 0.28, 1.30), mat_brick, col_play)
    make_box("Sch_Wall_FrontR", (118.0, -33.7, 0.65), (58.0, 0.28, 1.30), mat_brick, col_play)
    make_box("Sch_Wall_East",   (147.8, -50.5, 0.65), (0.28, 34.0, 1.30), mat_brick, col_play)
    make_box("Sch_Wall_South",  (106.0, -67.3, 0.65), (84.0, 0.28, 1.30), mat_brick, col_play)
    make_box("Sch_Wall_West",   (64.2,  -50.5, 0.65), (0.28, 34.0, 1.30), mat_brick, col_play)

    # ---------------- A) MODERN 3-STORY SCHOOL BUILDING (34m x 14m x 11.4m at X=84, Y=-45) ----------------
    sx, sy = 84.0, -45.0
    Z1 = 0.20
    H_FL = 3.60  # True 3.6m school story height (generous above 1.74m Hero!)

    # Floor 1 Slab + Walk-In Ground-Floor Classroom (West Wing: X=[sx-17..sx-3], Y=[sy-7..sy+7]) + Main Lobby & Hallway!
    make_box("Sch_F1_Slab", (sx, sy, 0.10), (34.4, 14.4, 0.20), mat_slate, col_sch1)
    make_box("Sch_F1_Floor", (sx, sy, Z1 - 0.02), (34.0, 14.0, 0.04), mat_flr, col_sch1)

    # Ground-Floor Exterior Walls (Front Y=sy+7 facing Blvd, Back Y=sy-7 facing yard/court!)
    # Front wall openings: Classroom Panoramic Windows [2.0..11.5], Main Double Entrance [15.0..19.0], East Wing Windows [22.5..32.0]
    add_wall_with_openings("Sch_F1_FrontW", (sx - 17, sy + 7), (sx + 17, sy + 7), Z1, H_FL, 0.26, mat_white, col_sch1,
                           openings=[(2.0, 11.5, 0.90, 3.05), (15.0, 19.0, 0.0, 2.85), (22.5, 32.0, 0.90, 3.05)])
    add_wall_with_openings("Sch_F1_BackW",  (sx - 17, sy - 7), (sx + 17, sy - 7), Z1, H_FL, 0.26, mat_white, col_sch1,
                           openings=[(2.0, 11.5, 0.90, 3.05), (22.5, 32.0, 0.90, 3.05)])
    add_wall_with_openings("Sch_F1_WestW",  (sx - 17, sy - 7), (sx - 17, sy + 7), Z1, H_FL, 0.26, mat_brick, col_sch1,
                           openings=[(3.5, 10.5, 1.00, 3.00)])
    add_wall_with_openings("Sch_F1_EastW",  (sx + 17, sy - 7), (sx + 17, sy + 7), Z1, H_FL, 0.26, mat_brick, col_sch1,
                           openings=[(3.5, 10.5, 1.00, 3.00)])

    # Glass Panes & Mullions on Floor 1 School Windows + Cantilevered Modern Entrance Portico!
    for gx in (sx - 10.25, sx + 10.25):
        make_box(f"Sch_F1_GlassF_{int(gx)}", (gx, sy + 7.0, Z1 + 1.98), (9.5, 0.05, 2.15), mat_glass, col_sch1)
        make_box(f"Sch_F1_GlassB_{int(gx)}", (gx, sy - 7.0, Z1 + 1.98), (9.5, 0.05, 2.15), mat_glass, col_sch1)
        for mx_off in (-4.75, -1.6, 1.6, 4.75):
            make_box(f"Sch_F1_MullF_{int(gx)}_{int(mx_off*10)}", (gx + mx_off, sy + 7.02, Z1 + 1.98), (0.10, 0.28, 2.20), mat_slate, col_sch1)
    make_box("Sch_EntryCanopy", (sx, sy + 8.6, Z1 + 3.25), (6.8, 3.4, 0.28), mat_slate, col_sch1, bevel=0.04)
    for px in (-2.9, 2.9):
        make_cyl(f"Sch_EntryCol_{int(px*10)}", (sx + px, sy + 9.9, Z1 + 1.6), 0.14, 3.2, mat_slate, col_sch1, segs=12)

    # Interior Classroom Partition Walls (West Classroom: X=[sx-17..sx-4], Y=[sy-1.5..sy+7.0] = 13m x 8.5m!)
    add_wall_with_openings("Sch_Class_EastWall", (sx - 4.0, sy - 7.0), (sx - 4.0, sy + 7.0), Z1, H_FL, 0.18, mat_wall_i, col_sch1,
                           openings=[(1.2, 2.4, 0.0, 2.25), (7.0, 8.2, 0.0, 2.25)])
    add_wall_with_openings("Sch_Class_HallWall", (sx - 17.0, sy - 2.0), (sx - 4.0, sy - 2.0), Z1, H_FL, 0.18, mat_wall_i, col_sch1,
                           openings=[(9.2, 10.4, 0.0, 2.25)])

    # FURNISHED WALK-IN CLASSROOM (Teacher Podium, Chalkboard, 9 Real-Scale Student Desks & Chairs, Hallway Lockers!)
    # Chalkboard & Teacher Podium on West Wall (X = sx - 16.75)
    make_box("Sch_Chalkboard", (sx - 16.78, sy + 2.5, Z1 + 1.65), (0.06, 4.4, 1.35), mat_board, col_sch1)
    make_box("Sch_ChalkFrame", (sx - 16.82, sy + 2.5, Z1 + 1.65), (0.04, 4.55, 1.48), mat_desk_w, col_sch1)
    make_box("Sch_TeacherDesk", (sx - 14.8, sy + 2.5, Z1 + 0.42), (0.85, 1.65, 0.80), mat_desk_w, col_sch1, bevel=0.01)
    make_box("Sch_TeacherChair", (sx - 15.5, sy + 2.5, Z1 + 0.46), (0.48, 0.48, 0.88), mat_slate, col_sch1)

    # 3x3 Grid of Real-Scale Student Desks (0.76m tall) + Chairs (0.45m seat) facing West Chalkboard!
    for r_i, dx in enumerate((sx - 12.2, sx - 9.6, sx - 7.0)):
        for c_i, dy in enumerate((sy + 0.2, sy + 2.5, sy + 4.8)):
            tag = f"{r_i}_{c_i}"
            make_box(f"Sch_DeskTop_{tag}", (dx, dy, Z1 + 0.74), (0.68, 1.25, 0.05), mat_desk_w, col_sch1, bevel=0.008)
            for lx in (-0.28, 0.28):
                for ly in (-0.54, 0.54):
                    make_box(f"Sch_DLeg_{tag}_{int(lx*10)}_{int(ly*10)}", (dx + lx, dy + ly, Z1 + 0.36), (0.04, 0.04, 0.72), mat_slate, col_sch1)
            # Student chair
            make_box(f"Sch_ChSeat_{tag}", (dx + 0.52, dy, Z1 + 0.45), (0.44, 0.44, 0.04), mat_desk_w, col_sch1)
            make_box(f"Sch_ChBack_{tag}", (dx + 0.72, dy, Z1 + 0.68), (0.04, 0.44, 0.42), mat_desk_w, col_sch1)
            make_box(f"Sch_ChBase_{tag}", (dx + 0.52, dy, Z1 + 0.22), (0.40, 0.40, 0.42), mat_slate, col_sch1)

    # Row of Modern Blue Student Lockers in the School Corridor!
    for li in range(8):
        make_box(f"Sch_Locker_{li}", (sx - 15.0 + li * 0.65, sy - 2.35, Z1 + 0.95), (0.58, 0.45, 1.90), mat_locker, col_sch1, bevel=0.01)

    # Classroom Ceiling Light
    ld = bpy.data.lights.new("HouseLight_SchoolClass", 'POINT')
    ld.energy = 260.0
    ld.color = (1.0, 0.96, 0.88)
    ld.shadow_soft_size = 0.8
    lo = bpy.data.objects.new("HouseLight_SchoolClass", ld)
    lo.location = (sx - 10.5, sy + 2.5, Z1 + 3.25)
    col_sch1.objects.link(lo)

    # Floors 2 & 3 + Modern Roof & Campus Clock Tower (toggleable `School_UpperFloors_Roof` for classroom filming!)
    for fl in (1, 2):
        zf = Z1 + fl * H_FL
        make_box(f"Sch_FlSlab_{fl}", (sx, sy, zf), (34.6, 14.6, 0.24), mat_slate, col_sch23)
        make_box(f"Sch_FlBody_{fl}", (sx, sy, zf + H_FL * 0.5), (34.0, 14.0, H_FL - 0.10), mat_white if fl == 1 else mat_brick, col_sch23)
        # Continuous Horizontal Window Ribbons + Mullions!
        for wy in (sy + 7.04, sy - 7.04):
            make_box(f"Sch_FlWin_{fl}_{int(wy)}", (sx, wy, zf + 1.95), (31.0, 0.08, 2.05), mat_glass, col_sch23)
            for mx_off in np.linspace(-15.5, 15.5, 11):
                make_box(f"Sch_FlMull_{fl}_{int(wy)}_{int(mx_off*10)}", (sx + float(mx_off), wy, zf + 1.95), (0.14, 0.20, 2.15), mat_slate, col_sch23)
    # Modern Flat Campus Roof + Contemporary Clock/Glass Tower Centerpiece!
    z_roof = Z1 + 3 * H_FL
    make_box("Sch_RoofSlab", (sx, sy, z_roof + 0.18), (35.2, 15.2, 0.36), mat_slate, col_sch23, bevel=0.05)
    make_box("Sch_ClockTower", (sx, sy + 5.2, z_roof + 2.2), (4.6, 3.6, 4.4), mat_brick, col_sch23, bevel=0.08)
    make_cyl("Sch_ClockFace", (sx, sy + 7.05, z_roof + 2.8), 1.05, 0.12, mat_white, col_sch23, segs=24, rot_deg=(90, 0, 0))
    make_box("Sch_ClockHandH", (sx, sy + 7.14, z_roof + 3.05), (0.08, 0.04, 0.55), mat_slate, col_sch23)
    make_box("Sch_ClockHandM", (sx + 0.28, sy + 7.14, z_roof + 2.8), (0.62, 0.04, 0.07), mat_slate, col_sch23)

    # ---------------- B) FULL SCHOOL & COMMUNITY PLAYGROUND (EAST & SOUTH OF SCHOOL!) ----------------
    # 1) Regulation-Style Painted Basketball Court (20m x 12m at X=116, Y=-43)
    bx, by = 116.0, -43.0
    make_box("Play_BballCourt", (bx, by, 0.11), (20.4, 12.4, 0.04), mat_court_b, col_play)
    make_box("Play_BballKeyL",  (bx - 7.8, by, 0.125), (4.6, 4.4, 0.02), mat_court_r, col_play)
    make_box("Play_BballKeyR",  (bx + 7.8, by, 0.125), (4.6, 4.4, 0.02), mat_court_r, col_play)
    # Crisp White Court Lines
    make_box("Play_BballLineC", (bx, by, 0.135), (0.12, 12.0, 0.015), mat_line, col_play)
    for ly in (-6.0, 6.0):
        make_box(f"Play_BballLineH_{int(ly)}", (bx, by + ly, 0.135), (20.0, 0.12, 0.015), mat_line, col_play)
    for lx in (-10.0, 10.0):
        make_box(f"Play_BballLineV_{int(lx)}", (bx + lx, by, 0.135), (0.12, 12.0, 0.015), mat_line, col_play)
    # Twin Modern Basketball Hoops (3.05m real-life rim height!)
    for sgn in (-1.0, 1.0):
        hx = bx + sgn * 10.4
        make_cyl(f"Play_HoopPost_{int(sgn+2)}", (hx, by, 1.75), 0.10, 3.50, mat_slate, col_play, segs=10)
        make_box(f"Play_HoopArm_{int(sgn+2)}",  (hx - sgn * 0.55, by, 3.25), (1.1, 0.14, 0.14), mat_slate, col_play)
        make_box(f"Play_Backboard_{int(sgn+2)}", (hx - sgn * 1.05, by, 3.35), (0.08, 1.80, 1.10), mat_white, col_play)
        make_box(f"Play_Rim_{int(sgn+2)}",       (hx - sgn * 1.38, by, 3.05), (0.50, 0.50, 0.05), mat_orange, col_play)

    # 2) Lush Mini-Soccer Pitch (22m x 13m at X=116, Y=-58.5) with 2 White Goals!
    fx, fy = 116.0, -58.5
    make_box("Play_SoccerTurf", (fx, fy, 0.11), (22.4, 13.4, 0.04), mat_turf, col_play)
    make_box("Play_SocLineC",   (fx, fy, 0.135), (0.12, 12.8, 0.015), mat_line, col_play)
    for ly in (-6.4, 6.4):
        make_box(f"Play_SocLineH_{int(ly)}", (fx, fy + ly, 0.135), (21.6, 0.12, 0.015), mat_line, col_play)
    for lx in (-10.8, 10.8):
        make_box(f"Play_SocLineV_{int(lx)}", (fx + lx, fy, 0.135), (0.12, 12.8, 0.015), mat_line, col_play)
    for sgn in (-1.0, 1.0):
        gx = fx + sgn * 10.9
        make_cyl(f"Play_GoalP1_{int(sgn+2)}", (gx, fy - 2.1, 1.15), 0.06, 2.3, mat_line, col_play, segs=8)
        make_cyl(f"Play_GoalP2_{int(sgn+2)}", (gx, fy + 2.1, 1.15), 0.06, 2.3, mat_line, col_play, segs=8)
        make_box(f"Play_GoalBar_{int(sgn+2)}", (gx, fy, 2.28), (0.12, 4.3, 0.12), mat_line, col_play)
        make_box(f"Play_GoalNet_{int(sgn+2)}", (gx + sgn * 0.65, fy, 1.15), (1.2, 4.1, 2.2), mat_glass, col_play)

    # 3) Kids Play Zone (X=137, Y=-49: Safety Sand Pad, 3-Seat Swing Set, Slide Tower, Monkey Bars & Shaded Benches!)
    px, py = 137.0, -50.0
    make_box("Play_SandPad", (px, py, 0.11), (16.5, 24.0, 0.05), mat_sand, col_play)

    # A-Frame 3-Seat Swing Set (at X=137, Y=-42)
    sw_x, sw_y = 137.0, -42.0
    make_cyl("Play_SwingTop", (sw_x, sw_y, 2.95), 0.065, 5.4, mat_red, col_play, segs=10, rot_deg=(0, 90, 0))
    for end_x in (-2.5, 2.5):
        for dy, ang in ((-0.75, 16), (0.75, -16)):
            make_cyl(f"Play_SwingLeg_{int(end_x)}_{int(dy*10)}", (sw_x + end_x, sw_y + dy, 1.5), 0.055, 3.15, mat_red, col_play, segs=8, rot_deg=(ang, 0, 0))
    for si, sx_o in enumerate((-1.4, 0.0, 1.4)):
        make_box(f"Play_SwingSeat_{si}", (sw_x + sx_o, sw_y, 0.62), (0.52, 0.24, 0.05), mat_slate, col_play)
        for ch_o in (-0.22, 0.22):
            make_cyl(f"Play_SwingChain_{si}_{int(ch_o*10)}", (sw_x + sx_o + ch_o, sw_y, 1.80), 0.015, 2.35, mat_slate, col_play, segs=6)

    # Modern Slide Tower (at X=136, Y=-50)
    sl_x, sl_y = 136.0, -50.0
    for dx in (-0.9, 0.9):
        for dy in (-0.9, 0.9):
            make_cyl(f"Play_SlidePost_{int(dx*10)}_{int(dy*10)}", (sl_x + dx, sl_y + dy, 1.85), 0.075, 3.7, mat_blue, col_play, segs=8)
    make_box("Play_SlideDeck",  (sl_x, sl_y, 2.05), (2.0, 2.0, 0.14), mat_wood, col_play)
    make_box("Play_SlideRoof",  (sl_x, sl_y, 3.65), (2.4, 2.4, 0.18), mat_red, col_play, bevel=0.04)
    make_box("Play_SlideChute", (sl_x, sl_y - 2.35, 1.12), (0.78, 3.2, 0.12), mat_yellow, col_play, rot_deg=(-34, 0, 0), bevel=0.02)

    # Monkey Bars / Climbing Frame (at X=137, Y=-57.5)
    mb_x, mb_y = 137.0, -57.5
    for dx in (-2.4, 2.4):
        for dy in (-0.65, 0.65):
            make_cyl(f"Play_MBPost_{int(dx*10)}_{int(dy*10)}", (mb_x + dx, mb_y + dy, 1.25), 0.055, 2.5, mat_blue, col_play, segs=8)
    for dy in (-0.65, 0.65):
        make_cyl(f"Play_MBRail_{int(dy*10)}", (mb_x, mb_y + dy, 2.45), 0.045, 5.0, mat_blue, col_play, segs=8, rot_deg=(0, 90, 0))
    for ri in range(8):
        make_cyl(f"Play_MBRung_{ri}", (mb_x - 2.1 + ri * 0.60, mb_y, 2.45), 0.030, 1.32, mat_yellow, col_play, segs=6, rot_deg=(90, 0, 0))

    # Campus Trees & Park Benches lining the Schoolyard & Courts!
    for bi, (bench_x, bench_y) in enumerate([(84, -56), (92, -56), (104, -36.5), (126, -36.5)]):
        make_box(f"Play_BenchSeat_{bi}", (bench_x, bench_y, 0.46), (1.8, 0.50, 0.08), mat_wood, col_play)
        make_box(f"Play_BenchBack_{bi}", (bench_x, bench_y - 0.22, 0.78), (1.8, 0.07, 0.42), mat_wood, col_play)
        for lx in (-0.72, 0.72):
            make_box(f"Play_BenchLeg_{bi}_{int(lx*10)}", (bench_x + lx, bench_y, 0.23), (0.08, 0.46, 0.46), mat_slate, col_play)
    if tree_protos:
        for ti, (tx, ty) in enumerate([(68, -37), (101, -37), (132, -36.5), (144, -38), (144, -63), (70, -63), (96, -63)]):
            place_inst(tree_protos[ti % len(tree_protos)], f"SchoolTree_{ti}", (tx, ty, 0.10), rot_z=ti * 57, scale=0.92, col=col_play)

    slog("[PASS SCHOOL & PLAYGROUND] 3-story modern school + walk-in classroom + basketball/soccer/swings/slide/monkey bars built.")
    return root_col, col_sch1, col_sch23, col_play

# ==============================================================================
# 2. LIVED-IN SUBURBAN NEIGHBORHOOD HOUSES & CENTRAL RIVERFRONT PARK
# ==============================================================================
def build_neighborhood_and_riverfront_park(suburban_dir, col_neigh, col_park, col_proto, tree_protos, bush_protos, flower_protos):
    slog("=== Building Lived-In Modern Residential Neighborhood & Central Riverfront Park ===")

    # A) Load CC0 Suburban Houses from kenney_city_suburban.zip + build modern color-varied 2-story neighbor villas!
    sub_files = index_files(suburban_dir, (".glb", ".gltf", ".fbx"))
    sub_protos = []
    for idx, f in enumerate(sub_files):
        bn = os.path.basename(f).lower()
        if "building" in bn and "tree" not in bn and "fence" not in bn and len(sub_protos) < 6:
            p = load_normalized_proto(f, f"Proto_Suburb_{idx}", target_h=6.8 + (idx % 3) * 0.7, proto_col=col_proto)
            if p:
                sub_protos.append(p)
                slog(f"  [SUBURBAN PROTO] {p.name} <- {os.path.basename(f)}")

    # Helper: Modern Custom 2-Story Neighbor Villa matching Hero House's contemporary style!
    mat_w    = make_mat("Neigh_White", (0.94, 0.93, 0.91), rough=0.68)
    mat_sand = make_mat("Neigh_WarmSand", (0.86, 0.80, 0.72), rough=0.72)
    mat_sage = make_mat("Neigh_SageGrey", (0.46, 0.52, 0.50), rough=0.70)
    mat_navy = make_mat("Neigh_SlateNavy", (0.22, 0.27, 0.34), rough=0.66)
    mat_ter  = make_mat("Neigh_Terracotta", (0.72, 0.42, 0.32), rough=0.72)
    mat_win  = make_mat("Neigh_WarmGlow_Window", (0.72, 0.86, 0.96), rough=0.08, coat=0.95, emit_rgb=(1.0, 0.88, 0.64), emit_str=0.10)
    mat_dr   = make_mat("Neigh_Driveway", (0.70, 0.72, 0.74), rough=0.78)
    mat_lwn  = make_mat("Neigh_Lawn", (0.25, 0.54, 0.22), rough=0.88)

    palettes = [(mat_w, mat_navy), (mat_sand, mat_sage), (mat_w, mat_ter), (mat_sand, mat_navy)]

    def build_modern_villa(idx, cx, cy, yaw_deg=0.0):
        m1, m2 = palettes[idx % len(palettes)]
        # Landscaped lot + driveway + sleek 2-story modern contemporary home (11m x 9m x 6.4m)
        make_box(f"NV_Lawn_{idx}", (cx, cy, 0.02), (18.0, 17.0, 0.04), mat_lwn, col_neigh, rot_deg=(0, 0, yaw_deg))
        make_box(f"NV_F1_{idx}",   (cx, cy, 1.60), (11.0, 9.0, 3.10), m1, col_neigh, rot_deg=(0, 0, yaw_deg), bevel=0.06)
        make_box(f"NV_F2_{idx}",   (cx, cy, 4.65), (10.6, 8.6, 3.00), m2, col_neigh, rot_deg=(0, 0, yaw_deg), bevel=0.06)
        make_box(f"NV_Roof_{idx}", (cx, cy, 6.28), (11.8, 9.8, 0.28), mat_navy, col_neigh, rot_deg=(0, 0, yaw_deg), bevel=0.04)
        # Panoramic modern windows (front & back!)
        make_box(f"NV_Win1_{idx}", (cx, cy, 1.65), (8.4, 9.08, 1.75), mat_win, col_neigh, rot_deg=(0, 0, yaw_deg))
        make_box(f"NV_Win2_{idx}", (cx, cy, 4.65), (8.0, 8.68, 1.65), mat_win, col_neigh, rot_deg=(0, 0, yaw_deg))
        if tree_protos:
            place_inst(tree_protos[idx % len(tree_protos)], f"NV_Tree_{idx}", (cx - 6.8, cy + 5.6, 0.0), rot_z=idx * 41, scale=0.85, col=col_neigh)

    # Populate 14 Neighbor Houses cleanly around Hero's House (-60, -45), along South Garden Blvd & South Res Ave!
    villa_plots = [
        # West of Hero's House along South Garden Blvd (Y=-45)
        (-86, -45, 0), (-112, -45, 0),
        # Center-South block between West & East Bridge Aves (X=-14..+36, Y=-45)
        (-12, -45, 0), (12, -45, 0), (34, -45, 0),
        # South side of South Residential Ave (Y=-92, facing North toward Hero's street!)
        (-112, -92, 0), (-86, -92, 0), (-60, -92, 0), (-12, -92, 0), (12, -92, 0), (34, -92, 0),
        (76, -92, 0), (102, -92, 0), (128, -92, 0),
    ]
    for vi, (vx, vy, vyaw) in enumerate(villa_plots):
        if sub_protos and vi % 3 == 2:
            # Mix in real CC0 suburban models with landscaped lawn!
            make_box(f"SubLot_{vi}", (vx, vy, 0.02), (18.0, 17.0, 0.04), mat_lwn, col_neigh)
            place_inst(sub_protos[vi % len(sub_protos)], f"SuburbHouse_{vi}", (vx, vy, 0.04), rot_z=vyaw, col=col_neigh)
        else:
            build_modern_villa(vi, vx, vy, vyaw)

    # B) CENTRAL RIVERFRONT PARK (Between the 2 Bridges on the South Bank: X=-20..+40, Y=-14..+4!)
    mat_path = make_mat("Park_StonePath", (0.82, 0.80, 0.76), rough=0.76)
    mat_fnt  = make_mat("Park_FountainStone", (0.86, 0.87, 0.88), rough=0.48)
    mat_wat  = bpy.data.materials.get("River_Water_Shader") or make_mat("Park_FountainWater", (0.14, 0.56, 0.72), rough=0.06, coat=0.95)
    mat_wood = make_mat("Park_PergolaWood", (0.54, 0.35, 0.19), rough=0.62)
    mat_stl  = make_mat("Park_Metal", (0.20, 0.23, 0.28), rough=0.38, metal=0.70)

    # Park Center Plaza + Stone Crosspaths (X=10, Y=-6)
    px, py = 10.0, -6.0
    make_cyl("Park_CentralPlaza", (px, py, 0.08), 9.5, 0.16, mat_path, col_park, segs=32)
    make_box("Park_PathEW", (px, py, 0.07), (56.0, 3.2, 0.14), mat_path, col_park)
    make_box("Park_PathNS", (px, py + 1.0, 0.07), (3.2, 16.0, 0.14), mat_path, col_park)

    # Decorative Tiered Water Fountain in Park Center!
    make_cyl("Park_FntRim",   (px, py, 0.42), 3.4, 0.65, mat_fnt, col_park, segs=28)
    make_cyl("Park_FntWater", (px, py, 0.58), 3.0, 0.36, mat_wat, col_park, segs=28)
    make_cyl("Park_FntCol",   (px, py, 1.35), 0.55, 1.9, mat_fnt, col_park, segs=18)
    make_cyl("Park_FntBowl",  (px, py, 2.25), 1.45, 0.35, mat_fnt, col_park, segs=24)

    # Modern Timber Shade Pergola + Park Benches!
    for gx in (px - 15.0, px + 15.0):
        for dx in (-2.4, 2.4):
            for dy in (-1.6, 1.6):
                make_cyl(f"Park_PPost_{int(gx)}_{int(dx)}_{int(dy)}", (gx + dx, py - 1.5 + dy, 1.5), 0.10, 3.0, mat_stl, col_park, segs=8)
        for bi in range(7):
            make_box(f"Park_PBeam_{int(gx)}_{bi}", (gx - 2.4 + bi * 0.8, py - 1.5, 3.02), (0.14, 3.8, 0.16), mat_wood, col_park)
        make_box(f"Park_Bench_{int(gx)}", (gx, py - 1.5, 0.45), (2.4, 0.55, 0.09), mat_wood, col_park)

    # Lush Park Trees, Flowering Bushes & Flower Beds!
    if tree_protos:
        for ti, (tx, ty) in enumerate([(-14, -2), (-4, -10), (24, -10), (34, -2), (-12, -11), (32, -11), (2, -11), (18, -11)]):
            place_inst(tree_protos[ti % len(tree_protos)], f"RiverParkTree_{ti}", (tx, ty, 0.0), rot_z=ti * 43, scale=0.95, col=col_park)
    if bush_protos:
        for bi, (bx, by) in enumerate([(px - 7.5, py + 4.0), (px + 7.5, py + 4.0), (px - 7.5, py - 4.0), (px + 7.5, py - 4.0)]):
            place_inst(bush_protos[bi % len(bush_protos)], f"RiverParkBush_{bi}", (bx, by, 0.0), rot_z=bi * 60, scale=0.95, col=col_park)
    if flower_protos:
        for fi, (fx, fy) in enumerate([(px - 5.2, py + 2.5), (px + 5.2, py + 2.5), (px - 5.2, py - 2.5), (px + 5.2, py - 2.5)]):
            place_inst(flower_protos[fi % len(flower_protos)], f"RiverParkFlower_{fi}", (fx, fy, 0.12), rot_z=fi * 50, scale=1.1, col=col_park)

    slog(f"[PASS NEIGHBORHOOD & PARK] Built {len(villa_plots)} residential villas/houses + Riverfront Park w/ fountain & pergolas.")

# ==============================================================================
# 3. FAST FREE-CPU QA RENDERS (SCHOOL/PLAYGROUND + NEIGHBORHOOD/PARK + FULL AERIAL!)
# ==============================================================================
def configure_fast_qa_eevee(rx, ry, samples=3):
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'BLENDER_WORKBENCH'):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    ee = sc.eevee
    for attr, val in (
        ("taa_render_samples", samples),
        ("use_raytracing", False),
        ("use_volumetric_shadows", False),
        ("use_gtao", False),
        ("shadow_ray_count", 1),
        ("shadow_step_count", 2),
        ("shadow_resolution_scale", 0.5),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    sc.view_settings.view_transform = 'AgX' if 'AgX' in [i.identifier for i in sc.view_settings.bl_rna.properties['view_transform'].enum_items] else 'Standard'
    return sc

def aim_cam(cam, loc, target, lens=26.0):
    cam.location = Vector(loc)
    cam.data.lens = lens
    cam.data.clip_end = 2000.0
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def stitch_grid_png(img_paths, cols, out_png):
    imgs = []
    for p in img_paths:
        im = bpy.data.images.load(p, check_existing=False)
        w, h = im.size[0], im.size[1]
        arr = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))
        bpy.data.images.remove(im)
        imgs.append(arr)
    h, w, _ = imgs[0].shape
    rows = math.ceil(len(imgs) / float(cols))
    canvas = np.ones((rows * h, cols * w, 4), dtype=np.float32) * 0.08
    canvas[:, :, 3] = 1.0
    for idx, arr in enumerate(imgs):
        r, c = idx // cols, idx % cols
        y0, x0 = (rows - 1 - r) * h, c * w
        canvas[y0:y0 + h, x0:x0 + w] = arr
    out_im = bpy.data.images.new("_stitch", width=cols * w, height=rows * h, alpha=True)
    out_im.pixels.foreach_set(canvas.ravel())
    out_im.filepath_raw = out_png
    out_im.file_format = 'PNG'
    out_im.save()
    bpy.data.images.remove(out_im)

def append_hero_at(hero_blend, loc, yaw_deg, col):
    with bpy.data.libraries.load(hero_blend, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    for o in objs:
        col.objects.link(o)
        if o.type == 'ARMATURE':
            if o.animation_data:
                o.animation_data.action = None
            o.location = Vector(loc)
            o.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    return objs

def render_part3_qas(out_dir, hero_blend, col_sch23):
    sc = configure_fast_qa_eevee(720, 405, samples=3)
    cam = bpy.data.objects.new("P3_QACam", bpy.data.cameras.new("P3_QACam"))
    bpy.context.scene.collection.objects.link(cam)
    sc.camera = cam

    col_qa_hero = get_or_create_col("QA_TempHero_P3")
    # Put 1.74m Hero inside the Ground-Floor Classroom AND on the Basketball Court!
    h_cls = append_hero_at(hero_blend, (71.5, -42.5, 0.20), 65.0, col_qa_hero)
    h_crt = append_hero_at(hero_blend, (115.0, -43.0, 0.14), -25.0, col_qa_hero)

    weather.set_weather("CLEAR_NOON")

    # 1) School & Playground 2x2 QA Sheet:
    #    TL: Modern 3-Story School Exterior | TR: Basketball & Soccer Courts
    #    BL: Kids Play Zone (Swings/Slide/Monkey Bars) | BR: Walk-In Furnished Classroom w/ Hero!
    sp_imgs = []
    aim_cam(cam, (66.0, -16.0, 14.0), (88.0, -46.0, 5.5), lens=26.0)
    p1 = os.path.join(out_dir, "_p3_sch_ext.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); sp_imgs.append(p1)

    aim_cam(cam, (101.0, -24.0, 16.0), (120.0, -52.0, 1.5), lens=26.0)
    p2 = os.path.join(out_dir, "_p3_courts.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); sp_imgs.append(p2)

    aim_cam(cam, (124.0, -34.0, 8.5), (137.0, -50.0, 1.8), lens=28.0)
    p3 = os.path.join(out_dir, "_p3_playzone.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); sp_imgs.append(p3)

    # Hide Upper Floors & Roof for crisp Walk-In Classroom Cutaway!
    col_sch23.hide_render = True
    aim_cam(cam, (78.8, -39.2, 3.05), (71.0, -42.6, 1.05), lens=24.0)
    p4 = os.path.join(out_dir, "_p3_classroom.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); sp_imgs.append(p4)
    col_sch23.hide_render = False

    stitch_grid_png(sp_imgs, cols=2, out_png=os.path.join(out_dir, "world_p3_school_playground_qa.png"))
    slog("  [QA RENDERED] world_p3_school_playground_qa.png")

    # 2) Residential Neighborhood + Central Riverfront Park (2-Panel HD!)
    np_imgs = []
    aim_cam(cam, (-104.0, -14.0, 20.0), (-50.0, -56.0, 3.0), lens=26.0)
    pn1 = os.path.join(out_dir, "_p3_neigh.png"); sc.render.filepath = pn1; bpy.ops.render.render(write_still=True); np_imgs.append(pn1)

    aim_cam(cam, (-12.0, -24.0, 12.0), (14.0, 2.0, 2.0), lens=26.0)
    pn2 = os.path.join(out_dir, "_p3_park.png"); sc.render.filepath = pn2; bpy.ops.render.render(write_still=True); np_imgs.append(pn2)

    stitch_grid_png(np_imgs, cols=2, out_png=os.path.join(out_dir, "world_p3_neighborhood_park_qa.png"))
    slog("  [QA RENDERED] world_p3_neighborhood_park_qa.png")

    # 3) Full Complete Modern Green Metropolis Aerial Panorama (Day + Sunset + Night!)
    aer_imgs = []
    aim_cam(cam, (-105.0, -108.0, 72.0), (24.0, 32.0, 12.0), lens=24.0)
    for m in ("CLEAR_NOON", "GOLDEN_SUNSET", "NIGHT_NEON"):
        weather.set_weather(m)
        bpy.context.view_layer.update()
        pa = os.path.join(out_dir, f"_p3_aerial_{m}.png")
        sc.render.filepath = pa
        bpy.ops.render.render(write_still=True)
        aer_imgs.append(pa)
        slog(f"  [AERIAL QA] Rendered {m}")
    stitch_grid_png(aer_imgs, cols=3, out_png=os.path.join(out_dir, "world_p3_full_metropolis_aerial_qa.png"))

    for o in h_cls + h_crt:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)
    weather.set_weather("CLEAR_NOON")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_unzipped")

    p2_blend   = os.path.join(in_dir, "stryga_metropolis_p2_v1.blend")
    hero_blend = os.path.join(in_dir, "hero_main_v4.blend")
    sub_dir    = unzip_pack(os.path.join(in_dir, "kenney_city_suburban.zip"), os.path.join(work, "suburban"))

    bpy.ops.wm.open_mainfile(filepath=p2_blend)
    col_mall  = get_or_create_col("World_MallAndMarket")
    col_proto = get_or_create_col("_AssetPrototypes")
    col_neigh = get_or_create_col("World_ResidentialNeighborhood")
    col_park  = get_or_create_col("World_RiverfrontPark")

    tree_protos   = [p for p in (bpy.data.objects.get(f"Proto_Tree_{i}") for i in range(4)) if p is not None]
    bush_protos   = [p for p in (bpy.data.objects.get(f"Proto_Bush_{i}") for i in range(2)) if p is not None]
    flower_protos = [p for p in (bpy.data.objects.get(f"Proto_Flower_{i}") for i in range(3)) if p is not None]

    # 1) Add crisp slate window mullions to Mall
    polish_mall_mullions(col_mall)

    # 2) Build Modern 3-Story School + Walk-In Classroom + Full Playground
    sch_root, col_sch1, col_sch23, col_play = build_school_and_playground(tree_protos, bush_protos, flower_protos)

    # 3) Build 14 Residential Neighbor Villas + Central Riverfront Park
    build_neighborhood_and_riverfront_park(sub_dir, col_neigh, col_park, col_proto, tree_protos, bush_protos, flower_protos)

    col_proto.hide_viewport = True
    col_proto.hide_render = True

    # 4) Render Fast Free-CPU QA Sheets
    render_part3_qas(out_dir, hero_blend, col_sch23)

    # 5) Restore full GPU-ready 24-sample EEVEE defaults & save Final Master Metropolis V1!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

    final_blend = os.path.join(out_dir, "stryga_metropolis_v1.blend")
    bpy.ops.wm.save_as_mainfile(filepath=final_blend, compress=True)
    slog(f"[SAVED FINAL MASTER] stryga_metropolis_v1.blend ({os.path.getsize(final_blend)/1024/1024:.2f} MB)")

    # 6) Export Inspectable School & Playground GLB for tablet 3D viewer!
    bpy.ops.object.select_all(action='DESELECT')
    for c in (col_sch1, col_sch23, col_play):
        for o in c.objects:
            if o.type == 'MESH':
                o.select_set(True)
    sch_glb = os.path.join(out_dir, "school_playground_v1.glb")
    bpy.ops.export_scene.gltf(filepath=sch_glb, export_format='GLB', use_selection=True)
    slog(f"[EXPORTED GLB] school_playground_v1.glb ({os.path.getsize(sch_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "world_p3_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
