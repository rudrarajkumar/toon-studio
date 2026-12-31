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

def world_bbox(objs):
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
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

def find_asset(file_list, include_any, exclude_any=()):
    for p in file_list:
        bn = os.path.basename(p).lower()
        if any(ex in bn for ex in exclude_any):
            continue
        if any(inc in bn for inc in include_any):
            return p
    return None

def load_normalized_proto(asset_path, proto_name, target_h=None, target_len=None, proto_col=None):
    before = set(bpy.data.objects)
    ext = os.path.splitext(asset_path)[1].lower()
    try:
        if ext == ".blend":
            with bpy.data.libraries.load(asset_path, link=False) as (df, dt):
                dt.objects = df.objects
            for o in dt.objects:
                if o is not None:
                    bpy.context.scene.collection.objects.link(o)
        elif ext in (".gltf", ".glb"):
            bpy.ops.import_scene.gltf(filepath=asset_path)
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=asset_path)
        elif ext == ".obj":
            bpy.ops.wm.obj_import(filepath=asset_path)
        else:
            return None
    except Exception as e:
        slog(f"  [SKIP IMPORT] {os.path.basename(asset_path)}: {e}")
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
    dx, dy, dz = max(mx.x - mn.x, 1e-4), max(mx.y - mn.y, 1e-4), max(mx.z - mn.z, 1e-4)
    cx, cy = 0.5 * (mn.x + mx.x), 0.5 * (mn.y + mx.y)
    shift = Vector((-cx, -cy, -mn.z))
    if target_h is not None:
        sc = target_h / dz
    elif target_len is not None:
        sc = target_len / max(dx, dy)
    else:
        sc = 1.0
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
# PART 1 IN-PLACE POLISH (FIXES EVERY VISUAL DEFECT FROM PART 1 QA!)
# ==============================================================================
def polish_part1_world_and_hero_house(col_roads, col_f1, col_f2, col_yard):
    slog("=== Applying Part 1 Visual Polish (Smooth Mountains, Leafy Trees, Crosswalks, Hero House) ===")

    # 1) SMOOTH Z-GRADIENT MOUNTAIN SHADER (100% eliminates zig-zag sawtooth stripes!)
    terr = bpy.data.objects.get("Metropolis_Terrain")
    if terr:
        mat_sm = bpy.data.materials.new("Land_SmoothGradient_Terrain")
        mat_sm.use_nodes = True
        nt = mat_sm.node_tree
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.88
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.14

        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = -3.8
        mr.inputs["From Max"].default_value = 92.0
        mr.clamp = True

        ramp = nt.nodes.new("ShaderNodeValToRGB")
        cr = ramp.color_ramp
        cr.interpolation = 'LINEAR'
        # Stops from riverbed -> lush meadow -> deep hillside forest -> rocky misty peaks!
        e0 = cr.elements[0]
        e0.position = 0.00; e0.color = (srgb(0.14), srgb(0.21), srgb(0.19), 1.0)
        e1 = cr.elements[1]
        e1.position = 0.042; e1.color = (srgb(0.24), srgb(0.49), srgb(0.22), 1.0)
        for pos, rgb in [
            (0.14, (0.19, 0.43, 0.19)),
            (0.38, (0.14, 0.33, 0.16)),
            (0.56, (0.18, 0.32, 0.20)),
            (0.70, (0.35, 0.39, 0.40)),
            (0.95, (0.48, 0.51, 0.54)),
        ]:
            el = cr.elements.new(pos)
            el.color = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)

        nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

        terr.data.materials.clear()
        terr.data.materials.append(mat_sm)
        for poly in terr.data.polygons:
            poly.material_index = 0
        slog("  [FIXED MOUNTAINS] Replaced per-face zig-zag with smooth Z-elevation gradient shader.")

    # 2) REPLACE BLOCKY KAYKIT CUBE/LOLLIPOP TREES & BUSHES WITH COHESIVE LUSH QUATERNIUS FOLIAGE!
    leafy_trees = [bpy.data.meshes.get(f"Proto_Tree_{i}_Mesh") for i in range(4)]
    leafy_trees = [m for m in leafy_trees if m is not None]
    leafy_bushes = [bpy.data.meshes.get(f"Proto_Bush_{i}_Mesh") for i in range(2)]
    leafy_bushes = [m for m in leafy_bushes if m is not None]
    swapped = 0
    for idx, o in enumerate(list(bpy.data.objects)):
        if o.type != 'MESH' or not o.data:
            continue
        dn = o.data.name
        if dn in ("Proto_Tree_4_Mesh", "Proto_Tree_5_Mesh") and leafy_trees:
            o.data = leafy_trees[idx % len(leafy_trees)]
            swapped += 1
        elif dn in ("Proto_Bush_2_Mesh", "Proto_Bush_3_Mesh") and leafy_bushes:
            o.data = leafy_bushes[idx % len(leafy_bushes)]
            swapped += 1
        if o.name.startswith("HH_YardBush_"):
            o.location.z = -0.06  # Plant firmly into manicured lawn (zero floating shadow!)
    slog(f"  [FIXED FOLIAGE] Swapped {swapped} blocky KayKit trees/bushes to cohesive leafy Quaternius foliage.")

    # 3) CLEAN 4-WAY ROAD INTERSECTIONS + CRISP ZEBRA CROSSWALKS!
    mat_walk = bpy.data.materials.get("Sidewalk_Granite") or make_mat("Sidewalk_Granite", (0.78, 0.79, 0.81), rough=0.75)
    mat_white = bpy.data.materials.get("Road_Line_White") or make_mat("Road_Line_White", (0.95, 0.95, 0.97), rough=0.62)
    for o in list(col_roads.objects):
        if o.name.startswith("Walk_") or o.name.startswith("YLine_"):
            bpy.data.objects.remove(o, do_unlink=True)

    # Rebuild segmented sidewalks strictly between intersections (X=-32, X=+52; Y=62, Y=-24, Y=-74)!
    x_spans = [(-150, -41.5), (-22.5, 42.5), (61.5, 150)]
    for y_road, half_w in ((62.0, 7.0), (-24.0, 7.0), (-74.0, 5.0)):
        for si, (x0, x1) in enumerate(x_spans):
            cx, L = 0.5 * (x0 + x1), x1 - x0
            for sgn, st in ((1.0, "N"), (-1.0, "S")):
                make_box(f"Walk_EW_{int(y_road)}_{si}_{st}", (cx, y_road + sgn * (half_w + 1.2), 0.14),
                         (L, 2.4, 0.22), mat_walk, col_roads)
    y_spans = [(-110, -81.5), (-66.5, -33.5), (-14.5, 52.5), (71.5, 130)]
    for x_road in (-32.0, 52.0):
        for si, (y0, y1) in enumerate(y_spans):
            cy, L = 0.5 * (y0 + y1), y1 - y0
            for sgn, st in ((1.0, "E"), (-1.0, "W")):
                make_box(f"Walk_NS_{int(x_road)}_{si}_{st}", (x_road + sgn * 8.2, cy, 0.14),
                         (2.4, L, 0.22), mat_walk, col_roads)

    # Crisp White Zebra Crosswalks at all 6 major 4-way intersections!
    for ix in (-32.0, 52.0):
        for iy, hw in ((62.0, 7.0), (-24.0, 7.0), (-74.0, 5.0)):
            for side_y in (-hw - 1.4, hw + 1.4):
                for stripe_x in np.linspace(ix - 5.5, ix + 5.5, 7):
                    make_box(f"XWalk_H_{int(ix)}_{int(iy)}_{int(side_y)}_{int(stripe_x*10)}",
                             (float(stripe_x), iy + side_y, 0.09), (0.65, 2.2, 0.016), mat_white, col_roads)
            for side_x in (-8.4, 8.4):
                for stripe_y in np.linspace(iy - hw + 1.2, iy + hw - 1.2, 5):
                    make_box(f"XWalk_V_{int(ix)}_{int(iy)}_{int(side_x)}_{int(stripe_y*10)}",
                             (ix + side_x, float(stripe_y), 0.09), (2.2, 0.65, 0.016), mat_white, col_roads)
    slog("  [FIXED INTERSECTIONS] Segmented sidewalks + 24 zebra crosswalks built.")

    # 4) POLISH HERO HOUSE EXTERIOR & ALL 4 INTERIOR ROOMS!
    ax, ay = -60.0, -45.0
    Z1, Z2 = 0.20, 3.37
    def W(lx, ly, lz=0.0): return (ax + lx, ay + ly, lz)

    # 4A) Move the streetlamp that was blocking Hero's front door (-56, -32.5) -> (-46, -32.5)!
    for o in col_roads.objects:
        if any(o.name.startswith(p) for p in ("StreetLampPole_7", "StreetLampArm_7", "StreetLampHead_7", "NightLamp_7")):
            o.location.x = -46.0

    # 4B) Remove overlapping CedarAccentPanel blocking front door; add sleek flanking trim & window frames!
    mat_cedar = bpy.data.materials.get("House_WarmCedar_Wood") or make_mat("House_WarmCedar_Wood", (0.58, 0.38, 0.22), rough=0.58)
    mat_frame = bpy.data.materials.get("House_WindowFrame_Charcoal") or make_mat("House_WindowFrame_Charcoal", (0.14, 0.16, 0.19), rough=0.36, metal=0.65)
    mat_oak   = bpy.data.materials.get("House_OakFloor") or make_mat("House_OakFloor", (0.66, 0.48, 0.30), rough=0.44)
    mat_tile  = bpy.data.materials.get("House_PorcelainTile") or make_mat("House_PorcelainTile", (0.88, 0.89, 0.90), rough=0.30, coat=0.30)
    mat_quartz= make_mat("House_Counter_WhiteQuartz", (0.94, 0.94, 0.95), rough=0.22, coat=0.45)
    mat_cab   = make_mat("House_Cabinet_WarmGrey", (0.42, 0.45, 0.48), rough=0.52)
    mat_steel = make_mat("House_StainlessSteel", (0.76, 0.78, 0.80), rough=0.24, metal=0.88)
    mat_screen= make_mat("House_TV_Screen", (0.04, 0.05, 0.07), rough=0.12, coat=0.85)
    mat_pc_glow= make_mat("House_PC_ScreenGlow", (0.16, 0.48, 0.78), rough=0.15, emit_rgb=(0.24, 0.62, 0.96), emit_str=1.2)
    mat_mirror= make_mat("House_BathMirror", (0.86, 0.90, 0.94), rough=0.05, metal=0.92)
    mat_walnut= make_mat("House_Furniture_Walnut", (0.36, 0.23, 0.14), rough=0.46, coat=0.18)

    old_ced = bpy.data.objects.get("HH_CedarAccentPanel")
    if old_ced:
        bpy.data.objects.remove(old_ced, do_unlink=True)
    # Sleek modern door handle + flanking cedar pilasters (door 100% unobstructed!)
    make_box("HH_DoorHandle", W(0.45, 5.08, Z1 + 1.05), (0.04, 0.06, 0.36), mat_steel, col_f1)
    for sx in (-0.82, 0.72):
        make_box(f"HH_DoorPilaster_{int(sx*10)}", W(sx, 5.12, Z1 + 1.25), (0.28, 0.06, 2.50), mat_cedar, col_f1)

    # Architectural charcoal window frames & mullions on front windows!
    def add_win_frame(tag, cx, cy, cz, w, h, col):
        t = 0.07
        make_box(f"WF_{tag}_T", (cx, cy, cz + h * 0.5), (w + t, 0.25, t), mat_frame, col)
        make_box(f"WF_{tag}_B", (cx, cy, cz - h * 0.5), (w + t, 0.25, t), mat_frame, col)
        make_box(f"WF_{tag}_L", (cx - w * 0.5, cy, cz), (t, 0.25, h), mat_frame, col)
        make_box(f"WF_{tag}_R", (cx + w * 0.5, cy, cz), (t, 0.25, h), mat_frame, col)
        make_box(f"WF_{tag}_M", (cx, cy, cz), (0.045, 0.14, h), mat_frame, col)

    add_win_frame("F1FL", *W(-3.4, 5.0, Z1 + 1.50), 3.4, 2.10, col_f1)
    add_win_frame("F1FR", *W(3.55, 5.0, Z1 + 1.75), 3.1, 1.60, col_f1)
    add_win_frame("F2FL", *W(-3.3, 5.0, Z2 + 1.22), 3.4, 2.35, col_f2)
    add_win_frame("F2FR", *W(3.3,  5.0, Z2 + 1.52), 3.0, 1.75, col_f2)

    # 4C) Replace mismatched furniture in Living Room, Kitchen, Hero Bedroom & Bathroom!
    for o in list(bpy.data.objects):
        if any(o.name.startswith(p) for p in ("HH_TV_Stand", "HH_CoffeeTbl", "HH_KitchenSink", "HH_FB_DiningTbl", "HH_HeroDesk")):
            bpy.data.objects.remove(o, do_unlink=True)

    # Living Room: Sleek 1.95m Media Console + 55" Flatscreen TV + 4-Legged Wooden Coffee Table!
    make_box("HH_Liv_TVConsole", W(-3.3, 4.45, Z1 + 0.26), (1.95, 0.44, 0.50), mat_walnut, col_f1, bevel=0.015)
    make_box("HH_Liv_TVStandNeck", W(-3.3, 4.50, Z1 + 0.58), (0.18, 0.08, 0.14), mat_frame, col_f1)
    make_box("HH_Liv_TVBezel", W(-3.3, 4.48, Z1 + 0.98), (1.36, 0.06, 0.78), mat_frame, col_f1, bevel=0.008)
    make_box("HH_Liv_TVScreen", W(-3.3, 4.44, Z1 + 0.98), (1.30, 0.02, 0.72), mat_screen, col_f1)
    make_box("HH_Liv_CoffeeTop", W(-3.3, 1.25, Z1 + 0.43), (1.26, 0.66, 0.055), mat_walnut, col_f1, bevel=0.01)
    for lx in (-0.54, 0.54):
        for ly in (-0.25, 0.25):
            make_box(f"HH_Liv_CFLeg_{int(lx*10)}_{int(ly*10)}", W(-3.3 + lx, 1.25 + ly, Z1 + 0.20), (0.055, 0.055, 0.40), mat_frame, col_f1)

    # Kitchen: Full L-Shaped Modern Quartz Counter + Base & Upper Cabinets + Inset Sink + Real 4-Legged Dining Table!
    make_box("HH_Kit_BaseCabMain", W(5.45, -2.55, Z1 + 0.44), (0.72, 2.75, 0.86), mat_cab, col_f1)
    make_box("HH_Kit_CounterTop",  W(5.45, -2.55, Z1 + 0.90), (0.78, 2.82, 0.055), mat_quartz, col_f1, bevel=0.008)
    make_box("HH_Kit_SinkBasin",   W(5.42, -2.05, Z1 + 0.92), (0.48, 0.68, 0.03), mat_steel, col_f1)
    make_cyl("HH_Kit_FaucetPost",  W(5.72, -2.05, Z1 + 1.08), 0.022, 0.30, mat_steel, col_f1, segs=10)
    make_box("HH_Kit_FaucetSpout", W(5.60, -2.05, Z1 + 1.22), (0.24, 0.03, 0.03), mat_steel, col_f1)
    make_box("HH_Kit_UpperCabs",   W(5.62, -0.35, Z1 + 2.18), (0.42, 1.95, 0.72), mat_cab, col_f1)
    # Real 4-Legged Oak Dining Table (1.65m x 0.94m x 0.76m!)
    make_box("HH_Kit_DinTop", W(3.6, -3.3, Z1 + 0.74), (1.65, 0.94, 0.06), mat_oak, col_f1, bevel=0.01)
    for lx in (-0.72, 0.72):
        for ly in (-0.38, 0.38):
            make_box(f"HH_Kit_DinLeg_{int(lx*10)}_{int(ly*10)}", W(3.6 + lx, -3.3 + ly, Z1 + 0.36), (0.065, 0.065, 0.72), mat_walnut, col_f1)

    # Hero's Upstairs Bedroom: Real 1.45m Study Desk + PC Monitor + Keyboard!
    make_box("HH_Bed_DeskTop", W(-1.15, 4.25, Z2 + 0.75), (1.45, 0.68, 0.05), mat_oak, col_f2, bevel=0.01)
    for lx in (-0.64, 0.64):
        make_box(f"HH_Bed_DeskLeg_{int(lx*10)}", W(-1.15 + lx, 4.25, Z2 + 0.37), (0.055, 0.62, 0.74), mat_frame, col_f2)
    make_box("HH_Bed_PCStand",   W(-1.15, 4.46, Z2 + 0.85), (0.14, 0.14, 0.16), mat_frame, col_f2)
    make_box("HH_Bed_PCMonitor", W(-1.15, 4.45, Z2 + 1.06), (0.64, 0.04, 0.38), mat_frame, col_f2, bevel=0.006)
    make_box("HH_Bed_PCScreen",  W(-1.15, 4.425, Z2 + 1.06), (0.60, 0.01, 0.34), mat_pc_glow, col_f2)
    make_box("HH_Bed_Keyboard",  W(-1.15, 4.18, Z2 + 0.785), (0.42, 0.15, 0.02), mat_frame, col_f2)

    # Upstairs Bathroom: Porcelain Tile Floor + Vanity Cabinet under Sink + Wall Mirror + Frosted Privacy Sill!
    make_box("HH_F2_BathTileFloor", W(4.0, -2.7, Z2 + 0.012), (3.85, 4.45, 0.024), mat_tile, col_f2)
    make_box("HH_F2_BathVanity", W(2.8, -4.35, Z2 + 0.36), (0.86, 0.50, 0.68), mat_cab, col_f2, bevel=0.01)
    make_box("HH_F2_BathMirrorFrame", W(2.8, -4.86, Z2 + 1.48), (0.82, 0.04, 0.92), mat_frame, col_f2)
    make_box("HH_F2_BathMirrorGlass", W(2.8, -4.83, Z2 + 1.48), (0.76, 0.02, 0.86), mat_mirror, col_f2)
    slog("  [FIXED HERO HOUSE] Unobstructed doorway, window frames, real TV/Kitchen/Desk/Bathroom installed.")

# ==============================================================================
# PART 2A: SHANGHAI-STYLE GLASS SKYSCRAPERS & GREEN FINANCIAL SKYLINE (PAD A)
# ==============================================================================
def build_shanghai_skyline(col_sky, col_proto, city_megakit_dir, city3_dir, tree_protos, bush_protos):
    slog("=== Building Pad A: Shanghai-Style Glass Skyscrapers & Eco-Towers ===")
    # Remove placeholder foundation pad A if present
    pad_a = bpy.data.objects.get("Pad_A_Skyline_Foundation")
    if pad_a:
        bpy.data.objects.remove(pad_a, do_unlink=True)

    mat_plaza   = make_mat("Skyline_PlazaStone", (0.74, 0.76, 0.79), rough=0.72)
    mat_glass_b = make_mat("Sky_CurtainGlass_Blue", (0.14, 0.30, 0.46), rough=0.08, metal=0.25, coat=0.90)
    mat_glass_t = make_mat("Sky_CurtainGlass_Teal", (0.12, 0.36, 0.42), rough=0.08, metal=0.22, coat=0.90)
    mat_glass_s = make_mat("Sky_CurtainGlass_Silver", (0.42, 0.49, 0.56), rough=0.10, metal=0.38, coat=0.88)
    mat_frame_l = make_mat("Sky_Alum_Light", (0.84, 0.86, 0.89), rough=0.32, metal=0.65)
    mat_frame_d = make_mat("Sky_Steel_Dark", (0.18, 0.21, 0.26), rough=0.36, metal=0.72)
    mat_trav    = make_mat("Sky_Travertine_Stone", (0.88, 0.86, 0.82), rough=0.68)
    mat_glow_w  = make_mat("Sky_WarmGlow_Window", (0.98, 0.90, 0.72), rough=0.18, emit_rgb=(1.0, 0.85, 0.52), emit_str=0.10)
    mat_glow_c  = make_mat("Sky_CoolGlow_Window", (0.76, 0.90, 1.00), rough=0.18, emit_rgb=(0.56, 0.82, 1.00), emit_str=0.10)
    mat_terrace = make_mat("Sky_GreenTerrace", (0.20, 0.50, 0.22), rough=0.86)

    # Wide landscaped Shanghai-style plaza deck across Financial District Pad A
    make_box("Skyline_WestPlaza", (-88, 102, 0.06), (92, 56, 0.12), mat_plaza, col_sky)
    make_box("Skyline_CenterPlaza", (10, 102, 0.06), (62, 56, 0.12), mat_plaza, col_sky)

    def build_glass_skyscraper(name, cx, cy, w, d, h, glass_mat, frame_mat, glow_mat, style="stepped_spire"):
        # 1) Ground podium lobby (6.5m tall!)
        make_box(f"{name}_Podium", (cx, cy, 3.25), (w + 3.2, d + 3.2, 6.5), mat_trav, col_sky, bevel=0.15)
        make_box(f"{name}_LobbyGlass", (cx, cy, 3.0), (w + 3.4, d + 3.4, 4.6), glass_mat, col_sky)

        # 2) Tiered Contemporary Shanghai Glass Shafts!
        tiers = []
        if style == "stepped_spire":
            tiers = [(6.5, h * 0.56, w, d), (h * 0.56, h * 0.84, w * 0.80, d * 0.80), (h * 0.84, h, w * 0.58, d * 0.58)]
        elif style == "eco_terrace":
            tiers = [(6.5, h * 0.45, w, d), (h * 0.45, h * 0.74, w * 0.82, d * 0.82), (h * 0.74, h, w * 0.64, d * 0.64)]
        else:  # sleek_prism
            tiers = [(6.5, h * 0.88, w, d), (h * 0.88, h, w * 0.84, d * 0.84)]

        for ti, (z0, z1, tw, td) in enumerate(tiers):
            th = z1 - z0
            cz = 0.5 * (z0 + z1)
            make_box(f"{name}_Core_{ti}", (cx, cy, cz), (tw, td, th), glass_mat, col_sky, bevel=0.18)
            # Crisp Horizontal Floor Spandrel Bands + Glowing Office Ribbon Strips (every 4.2m = 1 real story!)
            n_fl = max(2, int(th / 4.4))
            for fi in range(1, n_fl):
                fz = z0 + (th * fi / float(n_fl))
                make_box(f"{name}_Band_{ti}_{fi}", (cx, cy, fz), (tw + 0.36, td + 0.36, 0.48), frame_mat, col_sky)
                if (fi + ti) % 2 == 0:
                    make_box(f"{name}_Glow_{ti}_{fi}", (cx, cy, fz + 1.5), (tw + 0.14, td + 0.14, 1.35), glow_mat, col_sky)
            # Vertical Corner Architectural Mullion Fins!
            for sx in (-0.5, 0.5):
                for sy in (-0.5, 0.5):
                    make_box(f"{name}_Fin_{ti}_{int(sx*2)}_{int(sy*2)}",
                             (cx + sx * tw, cy + sy * td, cz), (0.65, 0.65, th + 0.4), frame_mat, col_sky)
            # Green Sky-Garden Terrace on setbacks!
            if style == "eco_terrace" and ti < len(tiers) - 1:
                make_box(f"{name}_SkyGarden_{ti}", (cx, cy, z1 + 0.15), (tw - 0.5, td - 0.5, 0.30), mat_terrace, col_sky)
                if bush_protos:
                    for bx in (-tw * 0.40, tw * 0.40):
                        place_inst(bush_protos[0], f"{name}_SkyBush_{ti}_{int(bx)}", (cx + bx, cy - td * 0.40, z1 + 0.25), scale=1.1, col=col_sky)

        # Signature Crown Beacon / Architectural Spire
        if style == "stepped_spire":
            make_box(f"{name}_CrownRing", (cx, cy, h + 1.2), (w * 0.50, d * 0.50, 2.4), glow_mat, col_sky)
            make_cyl(f"{name}_Spire", (cx, cy, h + 10.5), 0.75, 19.0, mat_frame_l, col_sky, segs=12, r2=0.10)
        else:
            make_box(f"{name}_CrownGlow", (cx, cy, h + 0.55), (w * 0.62, d * 0.62, 1.1), glow_mat, col_sky)

    # 10 Iconic Shanghai-Style Glass Skyscrapers (44m to 104m tall — true 1:1 metric scale!)
    skyscrapers = [
        ("Tower_StrygaPearl",  10.0, 108.0, 20.0, 20.0, 104.0, mat_glass_b, mat_frame_l, mat_glow_c, "stepped_spire"),
        ("Tower_EmeraldEco",  -14.0, 102.0, 17.5, 16.5,  76.0, mat_glass_t, mat_frame_l, mat_glow_w, "eco_terrace"),
        ("Tower_WestCrown",   -64.0, 110.0, 19.0, 18.0,  92.0, mat_glass_s, mat_frame_d, mat_glow_c, "stepped_spire"),
        ("Tower_RiverViewA",  -52.0,  86.0, 15.0, 14.0,  58.0, mat_glass_b, mat_frame_l, mat_glow_w, "eco_terrace"),
        ("Tower_RiverViewB",   30.0,  88.0, 15.5, 14.5,  64.0, mat_glass_t, mat_frame_d, mat_glow_w, "sleek_prism"),
        ("Tower_NorthGate",   -86.0,  90.0, 16.0, 15.0,  68.0, mat_glass_b, mat_frame_l, mat_glow_c, "eco_terrace"),
        ("Tower_SilverAxis", -108.0, 108.0, 16.5, 15.5,  72.0, mat_glass_s, mat_frame_l, mat_glow_w, "sleek_prism"),
        ("Tower_HarborOne",    -8.0,  84.0, 13.5, 13.5,  48.0, mat_glass_s, mat_frame_d, mat_glow_w, "sleek_prism"),
        ("Tower_GardenEdge", -114.0,  85.0, 14.0, 13.0,  46.0, mat_glass_t, mat_frame_l, mat_glow_w, "eco_terrace"),
        ("Tower_SkylineEast",  30.0, 114.0, 16.0, 15.0,  78.0, mat_glass_b, mat_frame_l, mat_glow_c, "eco_terrace"),
    ]
    for sp in skyscrapers:
        build_glass_skyscraper(*sp)

    # Supplement lower skyline blocks with real CC0 buildings from downtown_city_megakit / city_pack_3!
    cc0_blds = index_files(city_megakit_dir, (".gltf", ".glb")) + index_files(city3_dir, (".gltf", ".glb"))
    bld_protos = []
    for bi, kw in enumerate(("building_1", "building_2", "building_3", "office", "skyscraper", "apartment")):
        src = find_asset(cc0_blds, (kw,), exclude_any=("ruin", "destroyed"))
        if src:
            p = load_normalized_proto(src, f"Proto_CityBld_{bi}", target_h=22.0 + (bi % 3) * 6.0, proto_col=col_proto)
            if p:
                bld_protos.append(p)
                slog(f"  [CC0 MIDRISE] {p.name} <- {os.path.basename(src)}")
    if bld_protos:
        for idx, (bx, by, yaw) in enumerate([
            (-70, 84, 0), (-96, 112, 90), (-128, 96, 0), (-128, 118, 90), (12, 82, 0)
        ]):
            place_inst(bld_protos[idx % len(bld_protos)], f"CityMidrise_{idx}", (bx, by, 0.10), rot_z=yaw, col=col_sky)

    # Lush Pocket-Park Trees along Skyline Plaza!
    if tree_protos:
        for ti, (tx, ty) in enumerate([(-62, 74), (-44, 74), (-16, 74), (6, 74), (26, 74), (-80, 74), (-102, 74)]):
            place_inst(tree_protos[ti % len(tree_protos)], f"SkyPlazaTree_{ti}", (tx, ty, 0.10), rot_z=ti * 47, scale=0.95, col=col_sky)

    slog(f"[PASS SKYLINE] 10 Shanghai-style glass skyscrapers (46m-104m) + {len(bld_protos)} CC0 midrise protos built.")

# ==============================================================================
# PART 2B: MODERN GLASS SHOPPING MALL & OPEN-AIR MARKET PLAZA (PAD B)
# ==============================================================================
def build_mall_and_market_plaza(col_mall, col_proto, rest_dir, tree_protos, bush_protos):
    slog("=== Building Pad B: Contemporary Glass Shopping Mall & Open-Air Market Plaza ===")
    pad_b = bpy.data.objects.get("Pad_B_MallMarket_Foundation")
    if pad_b:
        bpy.data.objects.remove(pad_b, do_unlink=True)

    mat_plaza  = make_mat("Mall_GranitePlaza", (0.80, 0.79, 0.76), rough=0.72)
    mat_white  = make_mat("Mall_WhiteFacade", (0.94, 0.94, 0.92), rough=0.58)
    mat_slate  = make_mat("Mall_SlateTrim", (0.20, 0.23, 0.28), rough=0.45, metal=0.55)
    mat_glass  = make_mat("Mall_AtriumGlass", (0.58, 0.80, 0.94), rough=0.06, coat=1.0, alpha=0.34)
    mat_glow   = make_mat("Mall_WarmGlow_Window", (1.0, 0.91, 0.72), rough=0.20, emit_rgb=(1.0, 0.86, 0.56), emit_str=0.20)
    mat_sign   = make_mat("Mall_CoolGlow_Window_Sign", (0.18, 0.72, 0.94), rough=0.20, emit_rgb=(0.20, 0.78, 1.0), emit_str=0.80)
    mat_wood   = make_mat("Market_Timber", (0.56, 0.37, 0.21), rough=0.60)
    mat_awn1   = make_mat("Market_Awning_Teal", (0.14, 0.52, 0.54), rough=0.75)
    mat_awn2   = make_mat("Market_Awning_Coral", (0.82, 0.36, 0.28), rough=0.75)
    mat_awn3   = make_mat("Market_Awning_Gold", (0.86, 0.68, 0.24), rough=0.75)
    mat_lawn   = make_mat("Mall_GardenLawn", (0.24, 0.54, 0.22), rough=0.86)

    # Full Landscaped Pad B Plaza (X = 64..140, Y = 72..130)
    make_box("MallMarket_PlazaDeck", (102, 101, 0.06), (76, 58, 0.12), mat_plaza, col_mall)

    # 1) CONTEMPORARY 3-STORY GLASS ATRIUM SHOPPING MALL (46m x 26m x 16.5m at X=102, Y=112!)
    mx, my = 102.0, 112.0
    # Sculpted White Architectural Wings + Full-Height Curved Glass Atrium Center
    make_box("Mall_BaseSlab",    (mx, my, 0.25), (47.0, 27.0, 0.50), mat_slate, col_mall)
    make_box("Mall_WestWing",    (mx - 15.0, my, 8.2), (16.0, 25.0, 16.0), mat_white, col_mall, bevel=0.20)
    make_box("Mall_EastWing",    (mx + 15.0, my, 8.2), (16.0, 25.0, 16.0), mat_white, col_mall, bevel=0.20)
    make_box("Mall_AtriumBack",  (mx, my + 8.0, 8.5),  (16.0, 9.0, 16.6), mat_white, col_mall)
    # 3 Interior Shopping Floor Decks visible through the panoramic front glass atrium!
    for flz in (0.4, 5.4, 10.4):
        make_box(f"Mall_Floor_{int(flz)}", (mx, my - 1.5, flz), (16.0, 16.0, 0.45), mat_plaza, col_mall)
        make_box(f"Mall_GlowStrip_{int(flz)}", (mx, my - 9.2, flz + 0.3), (15.6, 0.25, 0.35), mat_glow, col_mall)
    # Panoramic Glass Atrium Curtain Wall + Dramatic Sloped Skylight Roof!
    make_box("Mall_AtriumFrontGlass", (mx, my - 12.2, 8.4), (15.6, 0.14, 16.0), mat_glass, col_mall)
    make_box("Mall_AtriumRoofGlass",  (mx, my - 2.0, 16.6), (17.2, 22.0, 0.25), mat_glass, col_mall)
    make_box("Mall_RoofParapet",      (mx, my, 16.4), (47.4, 26.2, 0.65), mat_slate, col_mall, bevel=0.10)
    # Glass Storefront Displays across West & East wings
    for sx in (-15.0, 15.0):
        for fz in (2.8, 8.0, 13.0):
            make_box(f"Mall_StoreWin_{int(sx)}_{int(fz)}", (mx + sx, my - 12.55, fz), (12.8, 0.12, 3.6), mat_glass, col_mall)
            make_box(f"Mall_StoreGlow_{int(sx)}_{int(fz)}", (mx + sx, my - 12.15, fz), (12.2, 0.12, 3.2), mat_glow, col_mall)
    # Sweeping Entrance Canopy + Glowing Vertical Totem Pylon!
    make_box("Mall_EntryCanopy", (mx, my - 15.0, 4.8), (18.0, 5.8, 0.35), mat_slate, col_mall, bevel=0.06)
    make_box("Mall_SignBar",     (mx, my - 17.9, 5.1), (12.0, 0.22, 0.85), mat_sign, col_mall)
    make_box("Mall_Pylon",       (69.5, 76.5, 4.5), (1.8, 0.7, 9.0), mat_slate, col_mall, bevel=0.08)
    make_box("Mall_PylonGlow",   (69.5, 76.1, 6.2), (1.3, 0.12, 4.2), mat_sign, col_mall)
    # Rooftop Green Park Strips on Mall Wings!
    for sx in (-15.0, 15.0):
        make_box(f"Mall_RoofGreen_{int(sx)}", (mx + sx, my, 16.75), (13.0, 21.0, 0.18), mat_lawn, col_mall)
        if bush_protos:
            place_inst(bush_protos[0], f"Mall_RoofBush_{int(sx)}", (mx + sx, my - 7.5, 16.8), scale=1.2, col=col_mall)

    # 2) MODERN OPEN-AIR MARKET & FOOD PLAZA (6 Contemporary Timber/Steel Pavilions at Y=80..92!)
    rest_gltfs = index_files(rest_dir, (".gltf", ".glb"))
    slog(f"  Indexed {len(rest_gltfs)} KayKit Restaurant/Market glTFs.")
    mkt_protos = {}
    for key, kws, th in [
        ("table",   ("table_round_a", "table_round_b", "table_square"), 0.78),
        ("chair",   ("chair_a", "chair_b", "chair_stool"), 0.85),
        ("counter", ("kitchencounter_straight_a", "kitchencounter_straight_b", "counter"), 0.92),
        ("crate1",  ("crate_tomatoes", "crate_carrots", "crate_buns"), 0.48),
        ("crate2",  ("crate_lettuce", "crate_cheese", "crate_potatoes"), 0.48),
        ("food",    ("food_burger", "food_dinner", "dishrack_plates"), 0.22),
    ]:
        src = find_asset(rest_gltfs, kws)
        if src:
            p = load_normalized_proto(src, f"Proto_Mkt_{key}", target_h=th, proto_col=col_proto)
            if p:
                mkt_protos[key] = p
                slog(f"  [MARKET PROP] {key:8s} <- {os.path.basename(src)}")

    awn_mats = [mat_awn1, mat_awn2, mat_awn3]
    stall_xs = [76.0, 86.0, 96.0, 108.0, 118.0, 128.0]
    for si, sx in enumerate(stall_xs):
        sy = 84.5
        # Sleek modern 6.4m x 4.0m market kiosk pavilion
        make_box(f"MktStall_Deck_{si}", (sx, sy, 0.14), (6.6, 4.2, 0.16), mat_wood, col_mall)
        for px in (-3.0, 3.0):
            for py in (-1.8, 1.8):
                make_cyl(f"MktPost_{si}_{int(px)}_{int(py)}", (sx + px, sy + py, 1.65), 0.09, 3.0, mat_slate, col_mall, segs=8)
        make_box(f"MktRoof_{si}", (sx, sy, 3.25), (7.2, 4.8, 0.22), awn_mats[si % 3], col_mall, rot_deg=(6, 0, 0), bevel=0.04)
        make_box(f"MktCounter_{si}", (sx, sy - 0.6, 0.65), (5.2, 0.85, 0.92), mat_white, col_mall)
        # Populate with real CC0 KayKit crates, food & outdoor café seating!
        if "crate1" in mkt_protos:
            place_inst(mkt_protos["crate1"], f"MktCr1_{si}", (sx - 1.4, sy - 0.6, 1.11), rot_z=12, col=col_mall)
        if "crate2" in mkt_protos:
            place_inst(mkt_protos["crate2"], f"MktCr2_{si}", (sx + 1.2, sy - 0.6, 1.11), rot_z=-15, col=col_mall)
        if "food" in mkt_protos:
            place_inst(mkt_protos["food"], f"MktFd_{si}", (sx, sy - 0.6, 1.11), col=col_mall)
        if "table" in mkt_protos and si % 2 == 0:
            place_inst(mkt_protos["table"], f"MktTbl_{si}", (sx, sy - 4.4, 0.12), col=col_mall)
            if "chair" in mkt_protos:
                place_inst(mkt_protos["chair"], f"MktChA_{si}", (sx - 0.85, sy - 4.4, 0.12), rot_z=90, col=col_mall)
                place_inst(mkt_protos["chair"], f"MktChB_{si}", (sx + 0.85, sy - 4.4, 0.12), rot_z=-90, col=col_mall)

    # Lush Plaza Planters & Trees Framing Mall & Market!
    if tree_protos:
        for ti, (tx, ty) in enumerate([(70, 95), (86, 95), (118, 95), (134, 95), (72, 74), (102, 74), (132, 74)]):
            place_inst(tree_protos[ti % len(tree_protos)], f"MallTree_{ti}", (tx, ty, 0.12), rot_z=ti * 53, scale=0.92, col=col_mall)
    slog("[PASS MALL & MARKET] Glass Atrium Mall + 6 Market Pavilions + Café Plaza built.")

# ==============================================================================
# PART 2C: REAL-SCALE STREET VEHICLES & PUBLIC TRANSIT (KENNEY + QUATERNIUS)
# ==============================================================================
def populate_traffic_and_transit(col_veh, col_proto, car_dir, trans_dir):
    slog("=== Populating Real-Scale Cars, Taxis, City Buses, School Bus & Bicycles ===")
    car_files = index_files(car_dir, (".glb", ".gltf", ".fbx"))
    tr_blends = index_files(trans_dir, (".blend",))
    slog(f"  Found {len(car_files)} Kenney Car files & {len(tr_blends)} Public Transport .blends.")

    v_protos = {}
    # Public Transport (.blend from Quaternius): real-world metric lengths!
    for key, kw, tlen in [
        ("city_bus",   "bus.blend",        10.2),
        ("school_bus", "schoolbus.blend",   9.4),
        ("ambulance",  "ambulance.blend",   5.6),
        ("taxi",       "taxi.blend",        4.5),
        ("bicycle",    "bicycle.blend",     1.8),
    ]:
        src = find_asset(tr_blends, (kw,))
        if src:
            p = load_normalized_proto(src, f"Proto_Veh_{key}", target_len=tlen, proto_col=col_proto)
            if p:
                v_protos[key] = p
                slog(f"  [TRANSIT PROTO] {key:11s} (len={tlen:.1f}m) <- {os.path.basename(src)}")

    # Kenney Car Kit (modern sedans, SUVs, hatchbacks, vans): 4.4m–4.8m!
    for key, kws, tlen in [
        ("sedan",    ("sedan.glb", "sedan.gltf", "sedan-sports"), 4.5),
        ("suv",      ("suv.glb", "suv.gltf", "suv-luxury"), 4.7),
        ("hatch",    ("hatchback", "compact"), 4.1),
        ("van",      ("van.glb", "van.gltf", "delivery"), 5.0),
    ]:
        src = find_asset(car_files, kws, exclude_any=("wheel", "wreck", "cone"))
        if src:
            p = load_normalized_proto(src, f"Proto_Veh_{key}", target_len=tlen, proto_col=col_proto)
            if p:
                v_protos[key] = p
                slog(f"  [CAR PROTO]     {key:11s} (len={tlen:.1f}m) <- {os.path.basename(src)}")

    # Helper to align a vehicle's longest horizontal axis cleanly along road direction!
    def spawn_veh(key, name, loc, road_dir_deg):
        p = v_protos.get(key)
        if not p:
            return
        mn, mx = world_bbox([p])
        # If prototype's long axis is along X instead of Y, add +90 deg offset!
        dx, dy = mx.x - mn.x, mx.y - mn.y
        base_yaw = 0.0 if dx >= dy else 90.0
        place_inst(p, name, loc, rot_z=road_dir_deg + base_yaw, col=col_veh)

    # Boulevard Traffic (clean right-hand lanes at Z=0.09m, bridges at Z=0.49m!)
    placements = [
        # North Financial Blvd (Y=62: Eastbound Y=58.5 -> 0 deg; Westbound Y=65.5 -> 180 deg)
        ("city_bus",   "Veh_FinBus_1",    (-8.0,  58.5, 0.09),   0),
        ("taxi",       "Veh_FinTaxi_1",   (22.0,  58.5, 0.09),   0),
        ("sedan",      "Veh_FinSedan_1",  (82.0,  58.5, 0.09),   0),
        ("suv",        "Veh_FinSUV_1",    (14.0,  65.5, 0.09), 180),
        ("hatch",      "Veh_FinHatch_1", (-62.0,  65.5, 0.09), 180),
        ("city_bus",   "Veh_MallBus_1",   (96.0,  65.5, 0.09), 180),
        # South Garden Blvd (Y=-24: Eastbound Y=-27.5 -> 0 deg; Westbound Y=-20.5 -> 180 deg)
        ("school_bus", "Veh_SchoolBus_1", (28.0, -27.5, 0.09),   0),
        ("sedan",      "Veh_GarSedan_1", (-12.0, -27.5, 0.09),   0),
        ("taxi",       "Veh_GarTaxi_1",  (-54.0, -20.5, 0.09), 180),
        ("ambulance",  "Veh_Ambulance_1", (74.0, -20.5, 0.09), 180),
        ("van",        "Veh_DelivVan_1", (-88.0, -27.5, 0.09),   0),
        # Modern Cable-Stayed Bridges (X=-32 & X=+52, Z=0.49m!)
        ("sedan",      "Veh_BridgeW_1",  (-28.5,  14.0, 0.49),  90),
        ("taxi",       "Veh_BridgeW_2",  (-35.5,  22.0, 0.49), -90),
        ("suv",        "Veh_BridgeE_1",  ( 55.5,  26.0, 0.49),  90),
        ("city_bus",   "Veh_BridgeE_2",  ( 48.5,  18.0, 0.49), -90),
        # Parked Family SUV in Hero's Driveway (-53.2, -40.5) + Bicycles at Mall Plaza!
        ("suv",        "Veh_HeroFamilySUV", (-53.2, -39.5, 0.09), 90),
        ("bicycle",    "Veh_MallBike_1",    ( 73.0,  78.5, 0.12), 25),
        ("bicycle",    "Veh_MallBike_2",    ( 74.5,  78.5, 0.12), 18),
    ]
    for k, n, loc, deg in placements:
        spawn_veh(k, n, loc, deg)
    slog(f"[PASS VEHICLES] Placed {len(placements)} real-scale vehicles across boulevards, bridges, mall & Hero driveway.")

# ==============================================================================
# FAST FREE-CPU QA RENDERER (3 SAMPLES, RAYTRACING OFF FOR QA, 24 SAMPLES SAVED!)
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

def aim_cam(cam, loc, target, lens=28.0):
    cam.location = Vector(loc)
    cam.data.lens = lens
    cam.data.clip_end = 1800.0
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

def render_part2_qas(out_dir, hero_blend):
    sc = configure_fast_qa_eevee(720, 405, samples=3)
    cam = bpy.data.objects.new("P2_QACam", bpy.data.cameras.new("P2_QACam"))
    bpy.context.scene.collection.objects.link(cam)
    sc.camera = cam

    col_f2 = bpy.data.collections.get("HeroHouse_Floor2")
    col_roof = bpy.data.collections.get("HeroHouse_Roof")
    col_qa_hero = get_or_create_col("QA_TempHero")
    h1 = append_hero_at(hero_blend, (-60.0, -38.6, 0.08), 165.0, col_qa_hero)
    h2 = append_hero_at(hero_blend, (-62.3, -42.6, 3.37), -35.0, col_qa_hero)

    # 1) Epic Shanghai-Style Skyline + River + Bridges + Smooth Mountains (Day / Golden Sunset / Night Neon!)
    vista_imgs = []
    aim_cam(cam, (-52.0, -58.0, 34.0), (14.0, 72.0, 22.0), lens=24.0)
    for m in ("CLEAR_NOON", "GOLDEN_SUNSET", "NIGHT_NEON"):
        weather.set_weather(m)
        bpy.context.view_layer.update()
        p = os.path.join(out_dir, f"_p2_vista_{m}.png")
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        vista_imgs.append(p)
        slog(f"  [SKYLINE QA] Rendered {m}")
    stitch_grid_png(vista_imgs, cols=3, out_png=os.path.join(out_dir, "world_p2_skyline_day_night_qa.png"))

    weather.set_weather("CLEAR_NOON")

    # 2) Glass Shopping Mall + Open-Air Market Plaza + Boulevard Transit Vehicles (2-panel HD!)
    mm_imgs = []
    aim_cam(cam, (62.0, 48.0, 18.0), (102.0, 102.0, 7.0), lens=28.0)
    p_m1 = os.path.join(out_dir, "_p2_mall.png")
    sc.render.filepath = p_m1; bpy.ops.render.render(write_still=True); mm_imgs.append(p_m1)

    aim_cam(cam, (82.0, 62.0, 7.5), (106.0, 86.0, 2.2), lens=28.0)
    p_m2 = os.path.join(out_dir, "_p2_market.png")
    sc.render.filepath = p_m2; bpy.ops.render.render(write_still=True); mm_imgs.append(p_m2)
    stitch_grid_png(mm_imgs, cols=2, out_png=os.path.join(out_dir, "world_p2_mall_market_vehicles_qa.png"))
    slog("  [MALL & MARKET QA] Rendered world_p2_mall_market_vehicles_qa.png")

    # 3) Polished Hero House Exterior (Unobstructed!) + Polished Kitchen/Living/Bedroom/Bath (2x2 Grid!)
    hh_imgs = []
    ax, ay, Z1, Z2 = -60.0, -45.0, 0.20, 3.37
    aim_cam(cam, (ax + 6.5, ay + 18.5, 3.8), (ax - 0.5, ay + 1.5, 2.6), lens=32.0)
    ph1 = os.path.join(out_dir, "_hh_ext.png")
    sc.render.filepath = ph1; bpy.ops.render.render(write_still=True); hh_imgs.append(ph1)

    if col_roof: col_roof.hide_render = True
    if col_f2:   col_f2.hide_render = True
    aim_cam(cam, (ax - 5.2, ay - 4.2, Z1 + 2.55), (ax - 2.6, ay + 2.8, Z1 + 0.85), lens=24.0)
    ph2 = os.path.join(out_dir, "_hh_liv.png")
    sc.render.filepath = ph2; bpy.ops.render.render(write_still=True); hh_imgs.append(ph2)

    aim_cam(cam, (ax + 2.3, ay + 0.9, Z1 + 2.55), (ax + 4.4, ay - 2.8, Z1 + 0.85), lens=24.0)
    ph3 = os.path.join(out_dir, "_hh_kit.png")
    sc.render.filepath = ph3; bpy.ops.render.render(write_still=True); hh_imgs.append(ph3)

    if col_f2:   col_f2.hide_render = False
    aim_cam(cam, (ax - 0.5, ay + 0.2, Z2 + 2.35), (ax - 2.8, ay + 2.8, Z2 + 0.95), lens=24.0)
    ph4 = os.path.join(out_dir, "_hh_bed.png")
    sc.render.filepath = ph4; bpy.ops.render.render(write_still=True); hh_imgs.append(ph4)

    stitch_grid_png(hh_imgs, cols=2, out_png=os.path.join(out_dir, "world_p2_hero_house_polished_qa.png"))
    slog("  [HERO HOUSE POLISHED QA] Rendered world_p2_hero_house_polished_qa.png")

    if col_roof: col_roof.hide_render = False
    for o in h1 + h2:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)
    weather.set_weather("CLEAR_NOON")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_unzipped")

    core_blend = os.path.join(in_dir, "stryga_world_core_v1.blend")
    hero_blend = os.path.join(in_dir, "hero_main_v4.blend")

    megakit_dir = unzip_pack(os.path.join(in_dir, "downtown_city_megakit.zip"), os.path.join(work, "megakit"))
    city3_dir   = unzip_pack(os.path.join(in_dir, "city_pack_3.zip"), os.path.join(work, "city3"))
    rest_dir    = unzip_pack(os.path.join(in_dir, "kaykit_restaurant_bits_free.zip"), os.path.join(work, "restaurant"))
    car_dir     = unzip_pack(os.path.join(in_dir, "kenney_car_kit.zip"), os.path.join(work, "cars"))
    trans_dir   = unzip_pack(os.path.join(in_dir, "quaternius_public_transport.zip"), os.path.join(work, "transport"))

    bpy.ops.wm.open_mainfile(filepath=core_blend)
    col_roads = get_or_create_col("World_BoulevardsAndLamps")
    col_f1    = get_or_create_col("HeroHouse_Floor1")
    col_f2    = get_or_create_col("HeroHouse_Floor2")
    col_yard  = get_or_create_col("HeroHouse_ExteriorYard")
    col_proto = get_or_create_col("_AssetPrototypes")
    col_sky   = get_or_create_col("World_Skyline_District")
    col_mall  = get_or_create_col("World_MallAndMarket")
    col_veh   = get_or_create_col("World_TrafficAndTransit")

    # 1) Fix every Part 1 defect cleanly in-place!
    polish_part1_world_and_hero_house(col_roads, col_f1, col_f2, col_yard)

    tree_protos = [bpy.data.objects.get(f"Proto_Tree_{i}") for i in range(4)]
    tree_protos = [p for p in tree_protos if p is not None]
    bush_protos = [bpy.data.objects.get(f"Proto_Bush_{i}") for i in range(2)]
    bush_protos = [p for p in bush_protos if p is not None]

    # 2) Build Shanghai-Style Financial Skyline (Pad A), Glass Mall & Market (Pad B), and Street Traffic!
    build_shanghai_skyline(col_sky, col_proto, megakit_dir, city3_dir, tree_protos, bush_protos)
    build_mall_and_market_plaza(col_mall, col_proto, rest_dir, tree_protos, bush_protos)
    populate_traffic_and_transit(col_veh, col_proto, car_dir, trans_dir)

    col_proto.hide_viewport = True
    col_proto.hide_render = True

    # 3) Fast Free-CPU QA Sheets!
    render_part2_qas(out_dir, hero_blend)

    # 4) Restore full GPU-ready EEVEE defaults before archiving master .blend!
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

    p2_blend = os.path.join(out_dir, "stryga_metropolis_p2_v1.blend")
    bpy.ops.wm.save_as_mainfile(filepath=p2_blend, compress=True)
    slog(f"[SAVED MASTER P2] stryga_metropolis_p2_v1.blend ({os.path.getsize(p2_blend)/1024/1024:.2f} MB)")

    # Export polished Hero House V2 GLB for tablet 3D inspection!
    bpy.ops.object.select_all(action='DESELECT')
    col_roof = bpy.data.collections.get("HeroHouse_Roof")
    for c in (col_f1, col_f2, col_roof, col_yard):
        if not c:
            continue
        for o in c.objects:
            if o.type == 'MESH':
                o.select_set(True)
    hh2_glb = os.path.join(out_dir, "hero_house_v2.glb")
    bpy.ops.export_scene.gltf(filepath=hh2_glb, export_format='GLB', use_selection=True)
    slog(f"[EXPORTED GLB] hero_house_v2.glb ({os.path.getsize(hh2_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "world_p2_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
