import bpy
import bmesh
import math
import os
import sys
import random
import zipfile
import numpy as np
from mathutils import Vector, Matrix, Euler

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
import weather_engine_v1 as weather

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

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

def make_mat(name, rgb, rough=0.72, spec=0.35, metal=0.0, coat=0.0, alpha=1.0, emit_rgb=None, emit_str=0.0):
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
        bsdf.inputs["Coat Roughness"].default_value = 0.14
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

def make_cyl(name, center, r, h, mat, col, segs=16, rot_deg=(0, 0, 0)):
    me = bpy.data.meshes.new(f"{name}_M")
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r, radius2=r, depth=h)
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

# ==============================================================================
# 1. SMART CC0 ASSET EXTRACTOR & REAL-METRIC NORMALIZER
# ==============================================================================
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

def load_normalized_prototype(asset_path, proto_name, target_h=None, target_max_xy=None, proto_col=None):
    """Imports a .blend / .gltf / .glb asset cleanly, joins its meshes, normalizes to real-world
       meters, centers XY at (0,0) and plants bottom at Z=0 -> returns single reusable mesh Object."""
    before = set(bpy.data.objects)
    ext = os.path.splitext(asset_path)[1].lower()
    if ext == ".blend":
        with bpy.data.libraries.load(asset_path, link=False) as (df, dt):
            dt.objects = df.objects
        for o in dt.objects:
            if o is not None:
                bpy.context.scene.collection.objects.link(o)
    elif ext in (".gltf", ".glb"):
        bpy.ops.import_scene.gltf(filepath=asset_path)
    else:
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
    # Shift vertices so origin is bottom-center (0, 0, 0)
    shift = Vector((-cx, -cy, -mn.z))
    if target_h is not None:
        sc = target_h / dz
    elif target_max_xy is not None:
        sc = target_max_xy / max(dx, dy)
    else:
        sc = 1.0

    for v in obj.data.vertices:
        v.co = (v.co + shift) * sc
    obj.data.update()
    obj.location = (0, 0, 0)
    obj.rotation_euler = (0, 0, 0)
    obj.scale = (1, 1, 1)
    obj.name = proto_name
    obj.data.name = f"{proto_name}_Mesh"

    if proto_col is not None:
        link_only(obj, proto_col)
    return obj

def place_instance(proto_obj, name, loc, rot_z_deg=0.0, scale=1.0, col=None):
    inst = bpy.data.objects.new(name, proto_obj.data)
    inst.location = Vector(loc)
    inst.rotation_euler = (0.0, 0.0, math.radians(rot_z_deg))
    if isinstance(scale, (tuple, list)):
        inst.scale = Vector(scale)
    else:
        inst.scale = (scale, scale, scale)
    (col or bpy.context.scene.collection).objects.link(inst)
    return inst

# ==============================================================================
# 2. METROPOLIS TERRAIN, CURVING RIVER, BRIDGES, BOULEVARDS & MOUNTAIN RING
# ==============================================================================
def river_center_y(x):
    """Gentle natural S-curve across the East-West city basin (river channel width = 28m)."""
    return 18.0 + 16.0 * math.sin(x * 0.0155)

def build_terrain_river_mountains(col_land, col_water, col_roads):
    slog("=== Building 680m Terraced Green Mountain Ring, 28m River & City Boulevards ===")
    mat_grass = make_mat("Land_LushGrass", (0.24, 0.48, 0.22), rough=0.88, spec=0.15)
    mat_hill  = make_mat("Land_MountainForest", (0.16, 0.36, 0.17), rough=0.90, spec=0.12)
    mat_rock  = make_mat("Land_MountainPeak", (0.34, 0.37, 0.36), rough=0.88, spec=0.18)
    mat_bed   = make_mat("Land_RiverBed", (0.14, 0.20, 0.18), rough=0.92, spec=0.10)

    # 1) Sculpted 680m x 680m Terrain Mesh:
    #    - Flat city basin inside radius ~155m at Z = 0.0m (except carved river trench Z = -3.8m)
    #    - Rolling lush green hills + dramatic mountain peaks outside radius 165m..340m (up to 105m tall!)
    me = bpy.data.meshes.new("Metropolis_Terrain_M")
    bm = bmesh.new()
    nx, ny = 96, 96
    span = 680.0
    xs = np.linspace(-span * 0.5, span * 0.5, nx)
    ys = np.linspace(-span * 0.5, span * 0.5, ny)

    grid = []
    for j, y in enumerate(ys):
        row = []
        for i, x in enumerate(xs):
            rcy = river_center_y(x)
            dist_riv = abs(y - rcy)
            r_city = math.hypot(x * 0.96, (y - 5.0) * 1.02)

            z = 0.0
            # Mountain & lush hills ring around the city basin!
            if r_city > 162.0:
                t_m = min(1.0, (r_city - 162.0) / 165.0)
                ang = math.atan2(y, x)
                ridge = (
                    0.55 + 0.28 * math.sin(ang * 3.0 + 0.6)
                    + 0.22 * math.cos(ang * 5.0 - 0.9)
                    + 0.16 * math.sin(x * 0.025) * math.cos(y * 0.023)
                    + 0.08 * math.sin(x * 0.06 + y * 0.05)
                )
                # Keep subtle valley opening where river enters/exits East & West
                riv_gap = 1.0 - 0.72 * math.exp(-((dist_riv / 34.0) ** 2))
                z = (t_m ** 1.45) * 112.0 * max(0.25, ridge) * riv_gap

            # Carve clean stepped river channel (28m wide: 14m half-width water + embankment transition)
            if dist_riv < 16.5:
                t_c = max(0.0, min(1.0, (16.5 - dist_riv) / 3.0))
                t_c = t_c * t_c * (3.0 - 2.0 * t_c)
                z = z * (1.0 - t_c) + (-3.8) * t_c

            row.append(bm.verts.new((float(x), float(y), float(z))))
        grid.append(row)

    for j in range(ny - 1):
        for i in range(nx - 1):
            f = bm.faces.new((grid[j][i], grid[j][i+1], grid[j+1][i+1], grid[j+1][i]))
            fc = f.calc_center_median()
            if fc.z < -0.8:
                f.material_index = 3
            elif fc.z > 48.0:
                f.material_index = 2
            elif fc.z > 7.5:
                f.material_index = 1
            else:
                f.material_index = 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    set_smooth(me)
    for m in (mat_grass, mat_hill, mat_rock, mat_bed):
        me.materials.append(m)
    terr_obj = bpy.data.objects.new("Metropolis_Terrain", me)
    col_land.objects.link(terr_obj)

    # 2) Reflective Flowing River Water Ribbon (Z = -1.65m) with procedural micro-ripple normal!
    mat_water = bpy.data.materials.new("River_Water_Shader")
    mat_water.use_nodes = True
    nt = mat_water.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (srgb(0.08), srgb(0.28), srgb(0.36), 1.0)
    bsdf.inputs["Roughness"].default_value = 0.08
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.85
        bsdf.inputs["Coat Roughness"].default_value = 0.06
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 38.0
    noise.inputs["Detail"].default_value = 6.0
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    bump.inputs["Distance"].default_value = 0.04
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    wme = bpy.data.meshes.new("Metropolis_RiverWater_M")
    wbm = bmesh.new()
    wxs = np.linspace(-330.0, 330.0, 88)
    w_rows = []
    for x in wxs:
        rcy = river_center_y(x)
        w_rows.append([wbm.verts.new((float(x), float(rcy + dy), -1.65)) for dy in (-16.0, 0.0, 16.0)])
    for k in range(len(w_rows) - 1):
        for s in range(2):
            wbm.faces.new((w_rows[k][s], w_rows[k+1][s], w_rows[k+1][s+1], w_rows[k][s+1]))
    bmesh.ops.recalc_face_normals(wbm, faces=wbm.faces)
    wbm.to_mesh(wme)
    wbm.free()
    set_smooth(wme)
    wme.materials.append(mat_water)
    col_water.objects.link(bpy.data.objects.new("Metropolis_RiverWater", wme))

    # 3) Stepped Modern Concrete Riverfront Embankments + Green Promenade + Sleek Metal Railings
    mat_conc = make_mat("River_Embankment_Concrete", (0.76, 0.78, 0.80), rough=0.72)
    mat_prom = make_mat("Sidewalk_RiverPromenade", (0.82, 0.81, 0.78), rough=0.75)
    mat_rail = make_mat("Metal_BrushedSteel", (0.34, 0.37, 0.42), rough=0.35, metal=0.80)

    def build_bank_strip(name, dy_inner, dy_outer, z_bot, z_top, mat):
        bme = bpy.data.meshes.new(f"{name}_M")
        bbm = bmesh.new()
        bxs = np.linspace(-162.0, 162.0, 64)
        rings = []
        for x in bxs:
            rcy = river_center_y(x)
            rings.append([
                bbm.verts.new((float(x), float(rcy + dy_inner), z_bot)),
                bbm.verts.new((float(x), float(rcy + dy_inner), z_top)),
                bbm.verts.new((float(x), float(rcy + dy_outer), z_top)),
                bbm.verts.new((float(x), float(rcy + dy_outer), z_bot)),
            ])
        for k in range(len(rings) - 1):
            ra, rb = rings[k], rings[k+1]
            for s in range(4):
                ns = (s + 1) % 4
                bbm.faces.new((ra[s], rb[s], rb[ns], ra[ns]))
        bmesh.ops.recalc_face_normals(bbm, faces=bbm.faces)
        bbm.to_mesh(bme)
        bbm.free()
        bme.materials.append(mat)
        col_water.objects.link(bpy.data.objects.new(name, bme))

    # North & South Embankment Walls + 4.5m Riverwalk Promenades + Safety Handrails
    for tag, sgn in (("North", 1.0), ("South", -1.0)):
        build_bank_strip(f"RiverWall_{tag}", sgn * 14.0, sgn * 15.6, -3.5, 0.22, mat_conc)
        build_bank_strip(f"RiverPromenade_{tag}", sgn * 15.5, sgn * 20.5, -0.10, 0.16, mat_prom)
        build_bank_strip(f"RiverRailTop_{tag}", sgn * 14.5, sgn * 14.66, 1.02, 1.12, mat_rail)
        for px in range(-150, 155, 8):
            py = river_center_y(px) + sgn * 14.58
            make_cyl(f"RailPost_{tag}_{px}", (px, py, 0.62), 0.055, 0.90, mat_rail, col_water, segs=8)

    # 4) Modern City Road Grid (14m Wide 4-Lane Boulevards + Raised Sidewalks + Crosswalks + Streetlamps)
    mat_asph = make_mat("Road_Asphalt_Main", (0.16, 0.17, 0.19), rough=0.78, spec=0.40)
    mat_line = make_mat("Road_Line_White", (0.94, 0.94, 0.96), rough=0.65)
    mat_yell = make_mat("Road_Line_Yellow", (0.94, 0.74, 0.18), rough=0.65)
    mat_walk = make_mat("Sidewalk_Granite", (0.78, 0.79, 0.81), rough=0.75)
    mat_lamp_pole = make_mat("StreetLamp_Pole", (0.22, 0.25, 0.30), rough=0.38, metal=0.78)
    mat_lamp_glow = make_mat("StreetLamp_Glow", (1.0, 0.93, 0.76), rough=0.25, emit_rgb=(1.0, 0.86, 0.56), emit_str=0.15)

    def add_road_segment(name, x0, y0, x1, y1, width=14.0, is_bridge=False):
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        ang = math.degrees(math.atan2(dy, dx))
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        z_road = 0.04 if not is_bridge else 0.36
        # Asphalt deck
        make_box(f"Road_{name}", (cx, cy, z_road), (L, width, 0.08 if not is_bridge else 0.65), mat_asph, col_roads, rot_deg=(0, 0, ang))
        # Raised Granite Sidewalks on both sides (2.4m wide each!)
        nx_v, ny_v = -dy / L, dx / L
        sw_off = width * 0.5 + 1.2
        for sgn, st in ((1.0, "L"), (-1.0, "R")):
            make_box(f"Walk_{name}_{st}", (cx + nx_v * sw_off * sgn, cy + ny_v * sw_off * sgn, z_road + 0.10),
                     (L, 2.4, 0.22 if not is_bridge else 0.75), mat_walk, col_roads, rot_deg=(0, 0, ang))
        # Double yellow centerline
        for cy_off in (-0.18, 0.18):
            make_box(f"YLine_{name}_{int(cy_off*100)}",
                     (cx + nx_v * cy_off, cy + ny_v * cy_off, z_road + (0.045 if not is_bridge else 0.335)),
                     (L - 4.0, 0.14, 0.015), mat_yell, col_roads, rot_deg=(0, 0, ang))

    # East-West Boulevards: North Financial Blvd (Y=+62), South Garden Blvd (Y=-24), Residential Lane (Y=-74)
    add_road_segment("North_Financial_Blvd", -150, 62, 150, 62, width=14.0)
    add_road_segment("South_Garden_Blvd",    -150, -24, 150, -24, width=14.0)
    add_road_segment("South_Res_Ave",        -140, -74, 140, -74, width=10.0)
    # North-South Avenues crossing River via 2 Modern Bridges (at X=-32 and X=+52)!
    add_road_segment("West_Bridge_Ave",  -32, -110, -32, 130, width=14.0, is_bridge=False)
    add_road_segment("East_Bridge_Ave",   52, -110,  52, 130, width=14.0, is_bridge=False)

    # Modern Cable-Stayed / Arch Bridge Superstructures over the River at X=-32 and X=+52!
    mat_bridge_w = make_mat("Bridge_WhiteArch", (0.94, 0.95, 0.97), rough=0.38, coat=0.35)
    for bi, bx in enumerate((-32.0, 52.0)):
        ry_c = river_center_y(bx)
        # Reinforced bridge deck spanning 38m over river channel
        make_box(f"BridgeDeck_{bi}", (bx, ry_c, 0.14), (19.6, 38.0, 0.56), mat_conc, col_roads)
        make_box(f"BridgeAsph_{bi}", (bx, ry_c, 0.44), (14.0, 38.4, 0.08), mat_asph, col_roads)
        # Sleek twin Shanghai-style white modern bridge pylons + tension cables!
        for sgn in (-1.0, 1.0):
            px = bx + sgn * 9.2
            # Twin angled pylon legs
            make_box(f"BridgePylon_{bi}_{int(sgn+2)}", (px, ry_c, 9.0), (0.9, 1.1, 18.0), mat_bridge_w, col_roads, bevel=0.08)
            make_box(f"BridgeRail_{bi}_{int(sgn+2)}", (px, ry_c, 1.05), (0.28, 38.0, 1.05), mat_rail, col_roads)
            for dy_c in (-14, -10, -6, 6, 10, 14):
                p0 = Vector((px, ry_c, 16.5))
                p1 = Vector((px, ry_c + dy_c, 0.9))
                mid = 0.5 * (p0 + p1)
                d = p1 - p0
                rot_x = math.degrees(math.atan2(d.y, -d.z))
                make_cyl(f"Cable_{bi}_{int(sgn+2)}_{dy_c}", mid, 0.065, d.length, mat_rail, col_roads, segs=6, rot_deg=(rot_x, 0, 0))
        # Bridge top cross-beam connecting pylons
        make_box(f"BridgeArchBeam_{bi}", (bx, ry_c, 15.8), (19.4, 0.9, 0.85), mat_bridge_w, col_roads, bevel=0.08)

    # Modern Boulevard Streetlamps along South Garden Blvd & Hero's Street (with NightLamp point lights!)
    lamp_positions = [
        (-82, -15.5), (-58, -15.5), (-40, -15.5), (-14, -15.5), (16, -15.5), (42, -15.5),
        (-82, -32.5), (-56, -32.5), (-22, -32.5), (10, -32.5), (42, -32.5),
        (-56,  53.5), (-10,  53.5), ( 32,  53.5), (76,  53.5),
    ]
    for li, (lx, ly) in enumerate(lamp_positions):
        make_cyl(f"StreetLampPole_{li}", (lx, ly, 3.2), 0.11, 6.4, mat_lamp_pole, col_roads, segs=10)
        arm_dir = 1.0 if ly < -24.0 else -1.0
        make_box(f"StreetLampArm_{li}", (lx, ly + arm_dir * 0.7, 6.25), (0.14, 1.5, 0.12), mat_lamp_pole, col_roads)
        make_box(f"StreetLampHead_{li}", (lx, ly + arm_dir * 1.35, 6.14), (0.34, 0.52, 0.12), mat_lamp_glow, col_roads)
        if li % 2 == 0:
            ld = bpy.data.lights.new(f"NightLamp_{li}", 'POINT')
            ld.energy = 0.0
            ld.color = (1.0, 0.84, 0.58)
            ld.shadow_soft_size = 0.8
            lo = bpy.data.objects.new(f"NightLamp_{li}", ld)
            lo.location = (lx, ly + arm_dir * 1.35, 5.7)
            col_roads.objects.link(lo)

    # Subtle Modern Placeholder Horizon Pads (clearly showing Pads A/B/C for Part 1 vista; replaced in Parts 2 & 3!)
    mat_pad = make_mat("District_Pad_Stone", (0.72, 0.74, 0.76), rough=0.80)
    make_box("Pad_A_Skyline_Foundation", (-15, 95, 0.03), (120, 48, 0.06), mat_pad, col_land)
    make_box("Pad_B_MallMarket_Foundation", (96, 95, 0.03), (72, 48, 0.06), mat_pad, col_land)
    make_box("Pad_C_SchoolPlayground_Foundation", (96, -54, 0.03), (72, 44, 0.06), mat_pad, col_land)
    slog("[PASS TERRAIN] 680m green mountains + 28m river + 2 cable-stayed bridges + boulevards built.")

# ==============================================================================
# 3. LUSH URBAN & MOUNTAIN GREENERY (INSTANCED FROM QUATERNIUS + KAYKIT CC0!)
# ==============================================================================
def populate_lush_greenery(nature_dir, forest_dir, col_green, col_proto):
    slog("=== Loading & Instancing Lush CC0 Greenery (Quaternius + KayKit) ===")
    nat_gltfs = index_files(nature_dir, (".gltf", ".glb"))
    for_gltfs = index_files(forest_dir, (".gltf", ".glb"))
    slog(f"  Found {len(nat_gltfs)} Stylized Nature glTFs & {len(for_gltfs)} KayKit Forest glTFs.")

    tree_protos = []
    bush_protos = []
    flower_protos = []

    # Load 4 distinct broad lush trees (normalized to 7.0m–9.2m real boulevard tree height!)
    for idx, kw in enumerate(("commontree_1", "commontree_2", "commontree_3", "commontree_4", "tree_1_a", "tree_2_a")):
        src = find_asset(nat_gltfs, (kw,), exclude_any=("dead",)) or find_asset(for_gltfs, (kw,))
        if src:
            p = load_normalized_prototype(src, f"Proto_Tree_{idx}", target_h=7.8 + (idx % 3) * 0.8, proto_col=col_proto)
            if p:
                tree_protos.append(p)
                slog(f"  [TREE PROTO] {p.name} <- {os.path.basename(src)}")

    for idx, kw in enumerate(("bush_common_flowers", "bush_common", "bush_1_a", "bush_2_a")):
        src = find_asset(nat_gltfs, (kw,)) or find_asset(for_gltfs, (kw,))
        if src:
            p = load_normalized_prototype(src, f"Proto_Bush_{idx}", target_h=1.35 + (idx % 2) * 0.35, proto_col=col_proto)
            if p:
                bush_protos.append(p)
                slog(f"  [BUSH PROTO] {p.name} <- {os.path.basename(src)}")

    for idx, kw in enumerate(("flower_3_group", "flower_4_group", "fern_1")):
        src = find_asset(nat_gltfs, (kw,))
        if src:
            p = load_normalized_prototype(src, f"Proto_Flower_{idx}", target_h=0.55, proto_col=col_proto)
            if p:
                flower_protos.append(p)

    # Hide prototypes from render & viewport
    col_proto.hide_viewport = True
    col_proto.hide_render = True

    rng = random.Random(2027)
    count = 0

    def spawn_tree(x, y, z=0.0, sc=1.0):
        nonlocal count
        if not tree_protos:
            return
        p = rng.choice(tree_protos)
        place_instance(p, f"CityTree_{count}", (x, y, z), rot_z_deg=rng.uniform(0, 360), scale=sc, col=col_green)
        count += 1

    def spawn_bush(x, y, z=0.0, sc=1.0):
        nonlocal count
        if not bush_protos:
            return
        p = rng.choice(bush_protos)
        place_instance(p, f"CityBush_{count}", (x, y, z), rot_z_deg=rng.uniform(0, 360), scale=sc, col=col_green)
        count += 1

    # 1) Lush Riverwalk Tree-Lined Promenade (both North & South banks!)
    for tx in range(-146, 152, 13):
        if abs(tx + 32) < 13 or abs(tx - 52) < 13:
            continue
        rcy = river_center_y(tx)
        for sgn in (-1.0, 1.0):
            ty = rcy + sgn * 22.8
            spawn_tree(tx + rng.uniform(-1.5, 1.5), ty, 0.0, sc=rng.uniform(0.88, 1.18))
            spawn_bush(tx + 4.5, rcy + sgn * 20.8, 0.0, sc=rng.uniform(0.8, 1.15))

    # 2) Shanghai-Style Boulevard Median & Sidewalk Planter Trees!
    for tx in range(-140, 145, 18):
        if abs(tx + 32) < 12 or abs(tx - 52) < 12:
            continue
        spawn_tree(tx, 51.8, 0.0, sc=rng.uniform(0.85, 1.08))
        spawn_tree(tx, -13.8, 0.0, sc=rng.uniform(0.85, 1.08))
        # Clear Hero's front driveway (-68..-52)
        if not (-72 <= tx <= -48):
            spawn_tree(tx, -34.2, 0.0, sc=rng.uniform(0.85, 1.08))

    # 3) Lush Mountain Foothill Forest Clusters around the scenic basin!
    for k in range(180):
        ang = rng.uniform(0, 2.0 * math.pi)
        rad = rng.uniform(168.0, 245.0)
        fx, fy = rad * math.cos(ang), 5.0 + rad * math.sin(ang)
        if abs(fy - river_center_y(fx)) < 22.0:
            continue
        t_m = min(1.0, (rad - 162.0) / 165.0)
        ridge = (
            0.55 + 0.28 * math.sin(ang * 3.0 + 0.6)
            + 0.22 * math.cos(ang * 5.0 - 0.9)
            + 0.16 * math.sin(fx * 0.025) * math.cos(fy * 0.023)
            + 0.08 * math.sin(fx * 0.06 + fy * 0.05)
        )
        fz = max(0.0, (t_m ** 1.45) * 112.0 * max(0.25, ridge) - 0.6)
        spawn_tree(fx, fy, fz, sc=rng.uniform(1.15, 1.85))

    slog(f"[PASS GREENERY] Instanced {count} lush CC0 trees & bushes (shared mesh data).")
    return tree_protos, bush_protos, flower_protos

# ==============================================================================
# 4. HERO'S 2-STORY MODERN 6-ROOM HOUSE (EXACT 1.74m CHARACTER SCALE!)
# ==============================================================================
def add_wall_with_openings(name, p0, p1, z_bot, wall_h, thick, mat, col, openings=()):
    """
    Builds a crisp solid architectural wall segment from p0 to p1 with real physical
    doorways and windows (openings = [(u0, u1, z0_rel, z1_rel), ...] in meters along wall).
    """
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
    cur = 0.0
    idx = 0
    for u0, u1, oz0, oz1 in ops:
        seg_box(idx, cur, u0, 0.0, wall_h); idx += 1
        # Sill below window (if any)
        if oz0 > 0.02:
            seg_box(idx, u0, u1, 0.0, oz0); idx += 1
        # Header lintel above door/window
        if oz1 < wall_h - 0.02:
            seg_box(idx, u0, u1, oz1, wall_h); idx += 1
        cur = u1
    seg_box(idx, cur, L, 0.0, wall_h)

def build_hero_modern_house(anchor_xy, interior_dir, kaykit_furn_dir, tree_protos, bush_protos, flower_protos, col_proto):
    """
    Hero's 2-Story Contemporary Modern House (12.0m x 10.0m, 2.9m ceilings, real metric scale!)
    Placed at anchor_xy (e.g. (-60, -45)) facing North toward South Garden Blvd (+Y = front street!).
    Wait: facing +Y means front door faces the boulevard at Y=-24! Let's orient local +Y = Front (Street)
    and local -Y = Back Garden so exterior street cameras look cleanly at the facade!
    Collections:
      - HeroHouse_Floor1       (Ground floor slab, walls, 4 rooms, furniture, stairs)
      - HeroHouse_Floor2       (2nd floor slab, walls, Hero Bedroom, Master Bed, Bath, Balcony)
      - HeroHouse_Roof         (Modern overhanging flat roof + skylight — hide for cutaway shots!)
      - HeroHouse_ExteriorYard (Driveway, stone walkway, low modern fence, lush garden trees & flowers)
    """
    slog("=== Building Hero's 2-Story Modern 6-Room House (12m x 10m, 2.9m ceilings) ===")
    ax, ay = anchor_xy
    root_col = get_or_create_col("HeroHouse_Root")
    col_f1   = get_or_create_col("HeroHouse_Floor1", root_col)
    col_f2   = get_or_create_col("HeroHouse_Floor2", root_col)
    col_roof = get_or_create_col("HeroHouse_Roof", root_col)
    col_yard = get_or_create_col("HeroHouse_ExteriorYard", root_col)

    # Modern Contemporary Architectural Materials
    mat_stucco_w = make_mat("House_Stucco_White", (0.94, 0.94, 0.92), rough=0.72)
    mat_stucco_g = make_mat("House_Accent_Slate", (0.28, 0.31, 0.36), rough=0.68)
    mat_cedar    = make_mat("House_WarmCedar_Wood", (0.58, 0.38, 0.22), rough=0.58)
    mat_oak_flr  = make_mat("House_OakFloor", (0.66, 0.48, 0.30), rough=0.44, coat=0.22)
    mat_tile_flr = make_mat("House_PorcelainTile", (0.88, 0.89, 0.90), rough=0.32, coat=0.30)
    mat_int_wall = make_mat("House_InteriorWall_Cream", (0.95, 0.93, 0.89), rough=0.78)
    mat_int_acc  = make_mat("House_AccentWall_Sage", (0.58, 0.67, 0.62), rough=0.78)
    mat_frame    = make_mat("House_WindowFrame_Charcoal", (0.14, 0.16, 0.19), rough=0.36, metal=0.65)
    mat_glass    = make_mat("House_Glass_WarmGlow_Window", (0.76, 0.88, 0.96), rough=0.06, coat=1.0, alpha=0.28,
                            emit_rgb=(1.0, 0.88, 0.66), emit_str=0.10)
    mat_door     = make_mat("House_FrontDoor_Walnut", (0.34, 0.21, 0.12), rough=0.48, coat=0.20)
    mat_stone    = make_mat("House_Driveway_Stone", (0.68, 0.70, 0.72), rough=0.78)
    mat_lawn     = make_mat("House_ManicuredLawn", (0.26, 0.56, 0.23), rough=0.88)

    def W(lx, ly, lz=0.0):
        return (ax + lx, ay + ly, lz)

    # Local coordinates: X in [-6.0, +6.0] (12m wide), Y in [-5.0, +5.0] (10m deep, +5 = Front facing Blvd!)
    H1 = 2.95   # Floor 1 clear height (2.95m -> generous above 1.74m Hero!)
    Z1 = 0.20   # Floor 1 finished floor level
    Z2 = Z1 + H1 + 0.22  # Floor 2 finished floor level (3.37m)
    H2 = 2.85   # Floor 2 clear height
    ZR = Z2 + H2         # Roof level (6.22m)

    # ---------------- FLOOR 1 ARCHITECTURE ----------------
    # Foundation + Floors (Oak in Living/Foyer, Porcelain Tile in Kitchen & Bath!)
    make_box("HH_Foundation", W(0, 0, 0.08), (12.4, 10.4, 0.22), mat_stucco_g, col_f1)
    make_box("HH_F1_OakFloor", W(-1.2, 0.0, Z1 - 0.02), (9.6, 9.8, 0.04), mat_oak_flr, col_f1)
    make_box("HH_F1_TileFloor", W(4.0, 0.0, Z1 - 0.015), (4.0, 9.8, 0.04), mat_tile_flr, col_f1)

    # Exterior Walls Floor 1 (with panoramic windows & 1.2m x 2.18m modern front entry door!)
    # Front Wall (Y=+5.0, X=-6..+6): Living Window [1.0..4.4], Entry Door [5.4..6.6], Kitchen Window [8.0..11.0]
    add_wall_with_openings("HH_F1_FrontW", W(-6, 5), W(6, 5), Z1, H1, 0.22, mat_stucco_w, col_f1,
                           openings=[(0.9, 4.3, 0.45, 2.55), (5.3, 6.6, 0.0, 2.18), (8.0, 11.1, 0.95, 2.55)])
    # Back Wall (Y=-5.0, X=-6..+6): Garden Patio Glass Slider [1.0..4.6], Dining Window [7.8..10.8]
    add_wall_with_openings("HH_F1_BackW", W(-6, -5), W(6, -5), Z1, H1, 0.22, mat_stucco_w, col_f1,
                           openings=[(1.0, 4.6, 0.05, 2.55), (7.8, 10.8, 0.60, 2.55)])
    # West Wall (X=-6.0, Y=-5..+5): Living Side Window [2.8..7.2]
    add_wall_with_openings("HH_F1_WestW", W(-6, -5), W(-6, 5), Z1, H1, 0.22, mat_stucco_w, col_f1,
                           openings=[(2.8, 7.2, 0.55, 2.50)])
    # East Wall (X=+6.0, Y=-5..+5): Kitchen Window [1.5..4.2], Bath Frosted Window [6.8..8.5]
    add_wall_with_openings("HH_F1_EastW", W(6, -5), W(6, 5), Z1, H1, 0.22, mat_stucco_w, col_f1,
                           openings=[(1.5, 4.2, 1.00, 2.40), (6.8, 8.5, 1.40, 2.45)])

    # Modern Front Entry Door + Porch Canopy + Glass Panes
    make_box("HH_FrontDoor", W(-0.05, 5.02, Z1 + 1.09), (1.22, 0.08, 2.16), mat_door, col_f1)
    make_box("HH_EntryCanopy", W(0.0, 5.75, Z1 + 2.52), (3.4, 1.5, 0.16), mat_stucco_g, col_f1, bevel=0.02)
    make_box("HH_CedarAccentPanel", W(0.0, 5.14, Z1 + 1.5), (2.2, 0.06, 2.8), mat_cedar, col_f1)
    # Glass panes in F1 exterior openings
    make_box("HH_Glass_F1_FrontL", W(-3.4, 5.0, Z1 + 1.50), (3.4, 0.04, 2.10), mat_glass, col_f1)
    make_box("HH_Glass_F1_FrontR", W(3.55, 5.0, Z1 + 1.75), (3.1, 0.04, 1.60), mat_glass, col_f1)
    make_box("HH_Glass_F1_BackL",  W(-3.2, -5.0, Z1 + 1.30), (3.6, 0.04, 2.50), mat_glass, col_f1)
    make_box("HH_Glass_F1_BackR",  W(3.3, -5.0, Z1 + 1.58), (3.0, 0.04, 1.95), mat_glass, col_f1)

    # Interior Partition Walls Floor 1 (Separating: Living Room [-6..-0.8], Foyer/Stairs [-0.8..+2.0], Kitchen/Dining [+2.0..+6.0, Y=-5..+1.5], Ground Bath [+2.0..+6.0, Y=+1.5..+5.0])
    # Wall between Foyer & Kitchen/Bath (X=+2.0) with open arch into Kitchen [1.2..3.6] & Bath door [7.0..7.95]
    add_wall_with_openings("HH_F1_PartEast", W(2.0, -5.0), W(2.0, 5.0), Z1, H1, 0.15, mat_int_wall, col_f1,
                           openings=[(1.2, 3.8, 0.0, 2.40), (7.0, 7.95, 0.0, 2.12)])
    # Wall between Kitchen (South) & Ground Bath (North) at Y=+1.5, X=+2.0..+6.0
    add_wall_with_openings("HH_F1_BathDiv", W(2.0, 1.5), W(6.0, 1.5), Z1, H1, 0.15, mat_int_wall, col_f1)
    # Accent partial feature wall between Living Room & Foyer (X=-0.8, Y=+1.2..+5.0)
    add_wall_with_openings("HH_F1_LivAccent", W(-0.8, 1.2), W(-0.8, 5.0), Z1, H1, 0.15, mat_int_acc, col_f1)

    # Real-Scale Modern Open-Riser Wood Staircase (14 steps from Z1=0.20m -> Z2=3.37m along X=+0.95, Y=+0.5..-3.9)
    n_steps = 15
    for si in range(n_steps):
        sz = Z1 + (Z2 - Z1) * ((si + 0.5) / n_steps)
        sy = 0.8 - si * 0.30
        make_box(f"HH_StairStep_{si}", W(1.15, sy, sz), (1.25, 0.28, 0.065), mat_cedar, col_f1, bevel=0.008)
    make_box("HH_StairStringer", W(1.15, -1.35, 0.5 * (Z1 + Z2) - 0.12), (0.14, 4.9, 0.18), mat_frame, col_f1, rot_deg=(35, 0, 0))

    # ---------------- FLOOR 2 ARCHITECTURE (HERO BEDROOM + MASTER BEDROOM + UPSTAIRS BATH + BALCONY) ----------------
    # Floor 2 Slab (with clean rectangular stairwell cutout at X=[0.4..1.9], Y=[-4.2..+1.0]!)
    make_box("HH_F2_SlabWest",  W(-2.8, 0.0, Z2 - 0.11), (6.4, 10.2, 0.22), mat_oak_flr, col_f2)
    make_box("HH_F2_SlabEast",  W(4.0,  0.0, Z2 - 0.11), (4.2, 10.2, 0.22), mat_oak_flr, col_f2)
    make_box("HH_F2_SlabFront", W(1.15, 3.0, Z2 - 0.11), (1.7, 4.2,  0.22), mat_oak_flr, col_f2)
    # Front Modern Cantilevered Balcony overlooking River & City Skyline (Y=+5.0..+6.8, X=-6.0..+1.5)
    make_box("HH_F2_BalconySlab", W(-2.25, 5.9, Z2 - 0.10), (7.6, 1.8, 0.20), mat_stucco_g, col_f2)
    make_box("HH_F2_BalconyGlass", W(-2.25, 6.75, Z2 + 0.55), (7.5, 0.05, 1.05), mat_glass, col_f2)
    make_box("HH_F2_BalconyRail",  W(-2.25, 6.75, Z2 + 1.08), (7.6, 0.09, 0.07), mat_frame, col_f2)

    # Exterior Walls Floor 2 (Dark Slate modern accent cladding + White Stucco!)
    add_wall_with_openings("HH_F2_FrontW", W(-6, 5), W(6, 5), Z2, H2, 0.22, mat_stucco_g, col_f2,
                           openings=[(1.0, 4.4, 0.05, 2.40), (7.8, 10.8, 0.65, 2.40)])
    add_wall_with_openings("HH_F2_BackW", W(-6, -5), W(6, -5), Z2, H2, 0.22, mat_stucco_w, col_f2,
                           openings=[(1.2, 4.5, 0.65, 2.40), (7.8, 10.5, 1.10, 2.35)])
    add_wall_with_openings("HH_F2_WestW", W(-6, -5), W(-6, 5), Z2, H2, 0.22, mat_stucco_w, col_f2,
                           openings=[(2.6, 6.8, 0.65, 2.40)])
    add_wall_with_openings("HH_F2_EastW", W(6, -5), W(6, 5), Z2, H2, 0.22, mat_stucco_w, col_f2,
                           openings=[(2.2, 5.2, 0.70, 2.40)])
    make_box("HH_Glass_F2_FrontL", W(-3.3, 5.0, Z2 + 1.22), (3.4, 0.04, 2.35), mat_glass, col_f2)
    make_box("HH_Glass_F2_FrontR", W(3.3, 5.0, Z2 + 1.52), (3.0, 0.04, 1.75), mat_glass, col_f2)

    # Interior Partitions Floor 2:
    #   - Hero's Bedroom (West-Front: X=-6.0..0.0, Y=-0.4..+5.0 -> 6.0m x 5.4m, balcony access!)
    #   - Guest/Master Bedroom (East-Front: X=+2.0..+6.0, Y=-0.4..+5.0)
    #   - Upstairs Full Bathroom (East-Back: X=+2.0..+6.0, Y=-5.0..-0.4)
    #   - Study / Media Lounge (West-Back: X=-6.0..0.0, Y=-5.0..-0.4)
    add_wall_with_openings("HH_F2_HallWest", W(0.0, -5.0), W(0.0, 5.0), Z2, H2, 0.15, mat_int_wall, col_f2,
                           openings=[(1.8, 2.75, 0.0, 2.12), (6.5, 7.45, 0.0, 2.12)])
    add_wall_with_openings("HH_F2_HallEast", W(2.0, -5.0), W(2.0, 5.0), Z2, H2, 0.15, mat_int_wall, col_f2,
                           openings=[(1.8, 2.75, 0.0, 2.12), (6.5, 7.45, 0.0, 2.12)])
    add_wall_with_openings("HH_F2_MidWest", W(-6.0, -0.4), W(0.0, -0.4), Z2, H2, 0.15, mat_int_acc, col_f2)
    add_wall_with_openings("HH_F2_MidEast", W(2.0, -0.4), W(6.0, -0.4), Z2, H2, 0.15, mat_int_wall, col_f2)

    # ---------------- ROOF (SEPARATE TOGGLEABLE COLLECTION FOR CUTAWAY FILMING!) ----------------
    make_box("HH_Roof_MainSlab", W(0.0, 0.2, ZR + 0.16), (13.4, 11.4, 0.32), mat_stucco_g, col_roof, bevel=0.04)
    make_box("HH_Roof_ParapetTrim", W(0.0, 0.2, ZR + 0.36), (13.6, 11.6, 0.12), mat_cedar, col_roof, bevel=0.02)

    # ---------------- EXTERIOR FRONT YARD, DRIVEWAY & GARDEN FENCE ----------------
    make_box("HH_Yard_Lawn", W(0.0, 0.5, 0.01), (20.0, 19.0, 0.04), mat_lawn, col_yard)
    make_box("HH_Yard_Walkway", W(0.0, 7.6, 0.04), (2.2, 5.2, 0.08), mat_stone, col_yard)
    make_box("HH_Yard_Driveway", W(6.8, 4.5, 0.04), (4.4, 11.2, 0.08), mat_stone, col_yard)
    # Modern low perimeter garden wall + cedar slats (leaves front gate & driveway open!)
    make_box("HH_Fence_FL", W(-5.6, 10.0, 0.55), (8.4, 0.24, 1.10), mat_stucco_w, col_yard)
    make_box("HH_Fence_FR", W(2.6, 10.0, 0.55), (3.0, 0.24, 1.10), mat_stucco_w, col_yard)
    make_box("HH_Fence_W",  W(-9.8, 0.5, 0.55), (0.24, 19.0, 1.10), mat_stucco_w, col_yard)
    make_box("HH_Fence_E",  W(9.8, 0.5, 0.55), (0.24, 19.0, 1.10), mat_stucco_w, col_yard)
    make_box("HH_Fence_B",  W(0.0, -8.9, 0.55), (19.6, 0.24, 1.10), mat_stucco_w, col_yard)

    # Lush front yard trees, bushes & flower beds!
    if tree_protos:
        place_instance(tree_protos[0], "HH_YardTree_L", W(-8.2, 7.8, 0.0), rot_z_deg=25, scale=0.88, col=col_yard)
        place_instance(tree_protos[-1], "HH_YardTree_B", W(-8.0, -6.8, 0.0), rot_z_deg=110, scale=0.95, col=col_yard)
    if bush_protos:
        for bi, (bx, by) in enumerate([(-4.6, 6.2), (-2.6, 6.2), (2.4, 6.2), (-7.6, 2.0), (-7.6, -2.5), (7.8, -5.5)]):
            place_instance(bush_protos[bi % len(bush_protos)], f"HH_YardBush_{bi}", W(bx, by, 0.0), rot_z_deg=bi * 55, scale=0.82, col=col_yard)
    if flower_protos:
        for fi, (fx, fy) in enumerate([(-3.6, 6.8), (-1.9, 6.8), (1.9, 6.8), (3.4, 6.8)]):
            place_instance(flower_protos[fi % len(flower_protos)], f"HH_YardFlower_{fi}", W(fx, fy, 0.0), rot_z_deg=fi * 40, scale=0.95, col=col_yard)

    # ---------------- FURNISH ALL 6 ROOMS WITH REAL CC0 INTERIOR MODELS! ----------------
    int_blends = index_files(interior_dir, (".blend",))
    kk_gltfs = index_files(kaykit_furn_dir, (".gltf", ".glb"))
    slog(f"  Indexed {len(int_blends)} Quaternius House Interior .blends & {len(kk_gltfs)} KayKit Furniture glTFs.")

    furn_cache = {}
    def get_furn(key, kws, target_h, ex=()):
        if key in furn_cache:
            return furn_cache[key]
        src = find_asset(int_blends, kws, exclude_any=ex) or find_asset(kk_gltfs, kws, exclude_any=ex)
        if src:
            p = load_normalized_prototype(src, f"Proto_Furn_{key}", target_h=target_h, proto_col=col_proto)
            if p:
                furn_cache[key] = p
                slog(f"  [INTERIOR ASSET] {key:14s} (h={target_h:.2f}m) <- {os.path.basename(src)}")
                return p
        slog(f"  [INTERIOR FALLBACK] {key} (procedural metric piece)")
        return None

    def put_furn(key, kws, target_h, loc, rot_z, col, sc=1.0, ex=(), fallback_size=(1.0, 0.6, 0.8), fallback_rgb=(0.55, 0.42, 0.30)):
        p = get_furn(key, kws, target_h, ex=ex)
        if p:
            return place_instance(p, f"HH_{key}_{int(loc[0]*10)}_{int(loc[1]*10)}", loc, rot_z_deg=rot_z, scale=sc, col=col)
        fm = make_mat(f"Fallback_{key}", fallback_rgb, rough=0.65)
        return make_box(f"HH_FB_{key}", (loc[0], loc[1], loc[2] + fallback_size[2] * 0.5), fallback_size, fm, col, rot_deg=(0, 0, rot_z), bevel=0.02)

    # ROOM 1: LIVING ROOM (Floor 1 West: X=-5.8..-0.9, Y=-4.8..+4.8)
    put_furn("Couch_L",    ("couch_l", "couch_large"), 0.86, W(-3.4, -0.5, Z1), 90,  col_f1, fallback_size=(2.4, 1.0, 0.85))
    put_furn("Rug_Liv",    ("carpet_1", "carpet_2"),   0.03, W(-3.3,  1.2, Z1), 0,   col_f1, sc=1.4, fallback_size=(2.6, 1.9, 0.03), fallback_rgb=(0.76, 0.72, 0.66))
    put_furn("CoffeeTbl",  ("table_coffee", "table_small", "table_1"), 0.46, W(-3.3, 1.1, Z1), 0, col_f1, fallback_size=(1.2, 0.65, 0.45))
    put_furn("TV_Stand",   ("tv", "cabinet", "shelf"), 0.75, W(-3.3,  3.8, Z1), 180, col_f1, fallback_size=(1.8, 0.50, 0.65))
    put_furn("Bookshelf",  ("bookshelf",),             1.95, W(-1.3,  3.2, Z1), -90, col_f1, fallback_size=(1.2, 0.40, 1.95))
    put_furn("Plant_Liv",  ("plant", "houseplant"),    1.15, W(-5.3,  4.2, Z1), 20,  col_f1, fallback_size=(0.5, 0.5, 1.1), fallback_rgb=(0.22, 0.52, 0.25))
    put_furn("Lamp_Liv",   ("lamp_floor", "lamp"),     1.60, W(-5.3, -3.8, Z1), 0,   col_f1, fallback_size=(0.35, 0.35, 1.6))

    # ROOM 2: MODERN KITCHEN & DINING (Floor 1 East-South: X=+2.2..+5.8, Y=-4.8..+1.3)
    put_furn("Fridge",     ("fridge", "refrigerator"), 1.88, W(5.3,  0.6, Z1), -90, col_f1, fallback_size=(0.8, 0.75, 1.88), fallback_rgb=(0.84, 0.86, 0.88))
    put_furn("Stove",      ("stove", "oven", "kitchen_stove"), 0.92, W(5.3, -0.7, Z1), -90, col_f1, fallback_size=(0.8, 0.70, 0.92))
    put_furn("KitchenSink",("kitchen_sink", "sink"),   0.92, W(5.3, -2.0, Z1), -90, col_f1, fallback_size=(1.1, 0.70, 0.92))
    put_furn("DiningTbl",  ("table_large", "table_dining", "table_2", "table_1"), 0.76, W(3.6, -3.3, Z1), 0, col_f1, fallback_size=(1.6, 0.95, 0.76))
    for ci, (cx, cy, cr) in enumerate([(3.1, -2.4, 180), (4.1, -2.4, 180), (3.1, -4.2, 0), (4.1, -4.2, 0)]):
        put_furn("DinChair", ("chair_1", "chair_2"), 0.88, W(cx, cy, Z1), cr, col_f1, fallback_size=(0.48, 0.48, 0.88))

    # ROOM 3: GROUND BATHROOM / LAUNDRY (Floor 1 East-North: X=+2.2..+5.8, Y=+1.7..+4.8)
    put_furn("Toilet_G",   ("bathroom_toilet",),       0.80, W(5.2, 4.1, Z1), -90, col_f1, fallback_size=(0.45, 0.65, 0.80), fallback_rgb=(0.96, 0.96, 0.98))
    put_furn("BathSink_G", ("bathroom_sink",),         0.86, W(5.2, 2.5, Z1), -90, col_f1, fallback_size=(0.65, 0.50, 0.86), fallback_rgb=(0.95, 0.95, 0.97))
    put_furn("Washer_G",   ("washingmachine",),        0.88, W(3.4, 4.3, Z1), 180, col_f1, fallback_size=(0.65, 0.65, 0.88), fallback_rgb=(0.92, 0.93, 0.95))

    # ROOM 4: HERO'S UPSTAIRS BEDROOM (Floor 2 West-Front: X=-5.8..-0.2, Y=-0.2..+4.8 -> Balcony View!)
    put_furn("HeroBed",    ("bed_king", "bed_single"), 0.92, W(-4.2, 1.4, Z2), 90,  col_f2, fallback_size=(2.05, 1.65, 0.88), fallback_rgb=(0.30, 0.44, 0.58))
    put_furn("HeroRug",    ("carpet_round", "carpet_1"), 0.03, W(-2.6, 2.2, Z2), 0, col_f2, sc=1.2, fallback_size=(2.0, 1.6, 0.03), fallback_rgb=(0.74, 0.78, 0.80))
    put_furn("HeroDesk",   ("desk", "table_2", "table_1"), 0.76, W(-1.2, 3.9, Z2), 180, col_f2, fallback_size=(1.4, 0.70, 0.76))
    put_furn("HeroChair",  ("chair_3", "chair_4", "chair_1"), 0.88, W(-1.2, 3.1, Z2), 0, col_f2, fallback_size=(0.50, 0.50, 0.88))
    put_furn("HeroShelf",  ("bookshelf",),             1.95, W(-5.4, 4.1, Z2), 90,  col_f2, fallback_size=(1.2, 0.40, 1.95))
    put_furn("HeroPlant",  ("plant", "houseplant"),    1.05, W(-5.4, 0.3, Z2), 45,  col_f2, fallback_size=(0.45, 0.45, 1.0))

    # ROOM 5: MASTER / GUEST BEDROOM (Floor 2 East-Front: X=+2.2..+5.8, Y=-0.2..+4.8)
    put_furn("GuestBed",   ("bed_single", "bed_king"), 0.88, W(4.4, 2.5, Z2), -90, col_f2, fallback_size=(2.0, 1.35, 0.85))
    put_furn("GuestShelf", ("bookshelf", "closet", "wardrobe"), 1.95, W(2.6, 4.3, Z2), 180, col_f2, fallback_size=(1.2, 0.5, 1.95))

    # ROOM 6: UPSTAIRS FULL BATHROOM (Floor 2 East-Back: X=+2.2..+5.8, Y=-4.8..-0.6)
    put_furn("Bathtub_U",  ("bathroom_bathtub",),      0.66, W(4.6, -3.9, Z2), 0,   col_f2, fallback_size=(1.65, 0.80, 0.65), fallback_rgb=(0.96, 0.97, 0.98))
    put_furn("Toilet_U",   ("bathroom_toilet",),       0.80, W(5.2, -1.6, Z2), -90, col_f2, fallback_size=(0.45, 0.65, 0.80), fallback_rgb=(0.96, 0.96, 0.98))
    put_furn("Sink_U",     ("bathroom_sink",),         0.86, W(2.8, -4.3, Z2), 0,   col_f2, fallback_size=(0.70, 0.50, 0.86), fallback_rgb=(0.95, 0.95, 0.97))

    # ROOM 7 (Bonus): UPSTAIRS LOUNGE / STUDY (Floor 2 West-Back: X=-5.8..-0.2, Y=-4.8..-0.6)
    put_furn("StudyCouch", ("couch_medium1", "couch_small1"), 0.84, W(-3.4, -4.0, Z2), 0, col_f2, fallback_size=(1.7, 0.9, 0.84))
    put_furn("StudyDesk",  ("desk", "table_1"),        0.76, W(-5.2, -2.0, Z2), 90, col_f2, fallback_size=(1.3, 0.65, 0.76))

    # Warm Architectural Ceiling Lights inside every room (for rich interior renders + night window glow!)
    for lidx, (lx, ly, lz) in enumerate([
        (-3.2, 0.6, Z1 + 2.65), (3.8, -2.4, Z1 + 2.65), (3.8, 3.2, Z1 + 2.65),
        (-3.0, 2.2, Z2 + 2.55), (4.0,  2.2, Z2 + 2.55), (4.0, -2.8, Z2 + 2.55),
    ]):
        ld = bpy.data.lights.new(f"HouseLight_{lidx}", 'POINT')
        ld.energy = 110.0
        ld.color = (1.0, 0.91, 0.78)
        ld.shadow_soft_size = 0.6
        lo = bpy.data.objects.new(f"HouseLight_{lidx}", ld)
        lo.location = W(lx, ly, lz)
        (col_f1 if lidx < 3 else col_f2).objects.link(lo)

    slog("[PASS HERO HOUSE] 2-story 12m x 10m modern home + 6 furnished rooms + landscaped yard built.")
    return root_col, col_f1, col_f2, col_roof, col_yard, {"Z1": Z1, "Z2": Z2, "ZR": ZR, "anchor": anchor_xy}

# ==============================================================================
# 5. RAIN STREAKS FX + HERO SCALE CHECK APPEND + QA RENDERS
# ==============================================================================
def build_rain_fx(col_rain, center_xy=(-60.0, -45.0)):
    mat_rain = make_mat("Weather_RainStreak", (0.82, 0.88, 0.96), rough=0.1, alpha=0.22)
    me = bpy.data.meshes.new("RainStreaks_M")
    bm = bmesh.new()
    rng = random.Random(99)
    cx, cy = center_xy
    for _ in range(360):
        rx = cx + rng.uniform(-70, 90)
        ry = cy + rng.uniform(-40, 120)
        rz = rng.uniform(1.0, 32.0)
        # Thin diagonal rain streak quad
        v0 = bm.verts.new((rx, ry, rz))
        v1 = bm.verts.new((rx + 0.025, ry, rz))
        v2 = bm.verts.new((rx - 0.16, ry, rz - 1.45))
        v3 = bm.verts.new((rx - 0.185, ry, rz - 1.45))
        bm.faces.new((v0, v1, v2, v3))
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat_rain)
    o = bpy.data.objects.new("Weather_RainMesh", me)
    col_rain.objects.link(o)
    col_rain.hide_viewport = True
    col_rain.hide_render = True

def append_hero_at(hero_blend, loc, yaw_deg, col):
    with bpy.data.libraries.load(hero_blend, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    arm = None
    for o in objs:
        col.objects.link(o)
        if o.type == 'ARMATURE':
            arm = o
            if o.animation_data:
                o.animation_data.action = None
            o.location = Vector(loc)
            o.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    return objs, arm

def aim_camera(cam_obj, loc, target, lens=32.0):
    cam_obj.location = Vector(loc)
    cam_obj.data.lens = lens
    cam_obj.data.clip_end = 1500.0
    direction = Vector(target) - Vector(loc)
    cam_obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()

def configure_eevee(rx, ry, samples=3):
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'BLENDER_WORKBENCH'):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass
    sc.render.resolution_x = rx
    sc.render.resolution_y = ry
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
    sc.view_settings.exposure = 0.0
    return sc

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
        r = idx // cols
        c = idx % cols
        # Image array Y=0 is bottom in Blender! Place row 0 at TOP!
        y0 = (rows - 1 - r) * h
        x0 = c * w
        canvas[y0:y0 + h, x0:x0 + w] = arr
    out_im = bpy.data.images.new("_stitch", width=cols * w, height=rows * h, alpha=True)
    out_im.pixels.foreach_set(canvas.ravel())
    out_im.filepath_raw = out_png
    out_im.file_format = 'PNG'
    out_im.save()
    bpy.data.images.remove(out_im)

def render_all_part1_qas(out_dir, hero_blend, hh_info, col_f2, col_roof):
    sc = configure_eevee(640, 360, samples=3)
    cam_d = bpy.data.cameras.new("WorldQA_Cam")
    cam_o = bpy.data.objects.new("WorldQA_Cam", cam_d)
    bpy.context.scene.collection.objects.link(cam_o)
    sc.camera = cam_o

    ax, ay = hh_info["anchor"]
    Z1, Z2 = hh_info["Z1"], hh_info["Z2"]
    col_hero_qa = get_or_create_col("ScaleCheck_Hero")

    # Place Hero (1.74m) outside his front door AND a second Hero inside his upstairs bedroom!
    h_ext_objs, _ = append_hero_at(hero_blend, (ax + 0.0, ay + 6.4, 0.08), 165.0, col_hero_qa)
    h_bed_objs, _ = append_hero_at(hero_blend, (ax - 2.3, ay + 2.4, Z2), -35.0, col_hero_qa)

    # 1) 5-Mode Dynamic Weather Strip on the Modern City / River / Bridges / Mountain Vista!
    weather_imgs = []
    modes = ["CLEAR_NOON", "PARTLY_CLOUDY", "GOLDEN_SUNSET", "OVERCAST_RAIN", "NIGHT_NEON"]
    aim_camera(cam_o, (ax - 24.0, ay - 36.0, 26.0), (15.0, 25.0, 6.0), lens=26.0)
    for m in modes:
        weather.set_weather(m)
        bpy.context.view_layer.update()
        p = os.path.join(out_dir, f"_w_{m}.png")
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        weather_imgs.append(p)
        slog(f"  [WEATHER QA] Rendered {m}")
    stitch_grid_png(weather_imgs, cols=5, out_png=os.path.join(out_dir, "world_p1_weather_strip_qa.png"))

    # Reset to crisp sunny Clear Noon for Hero House Exterior & Interior QAs!
    weather.set_weather("CLEAR_NOON")

    # 2) Hero House Exterior + 1.74m Hero Standing Scale Proof!
    sc.render.resolution_x, sc.render.resolution_y = 1024, 576
    aim_camera(cam_o, (ax + 8.5, ay + 19.5, 4.2), (ax - 0.5, ay + 1.5, 2.6), lens=32.0)
    sc.render.filepath = os.path.join(out_dir, "hero_house_exterior_scale_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("  [HOUSE EXTERIOR QA] Rendered hero_house_exterior_scale_qa.png")

    # 3) 4-Panel Cutaway Interior QA (Living Room, Kitchen/Dining, Hero Bedroom w/ Hero, Upstairs Bath!)
    sc.render.resolution_x, sc.render.resolution_y = 640, 360
    int_imgs = []

    # Hide Roof + Floor 2 to shoot crisp Ground-Floor Living Room & Kitchen/Dining!
    col_roof.hide_render = True
    col_f2.hide_render = True

    aim_camera(cam_o, (ax - 5.2, ay - 4.2, Z1 + 2.55), (ax - 2.6, ay + 2.2, Z1 + 0.85), lens=24.0)
    p1 = os.path.join(out_dir, "_int_1_living.png")
    sc.render.filepath = p1; bpy.ops.render.render(write_still=True); int_imgs.append(p1)

    aim_camera(cam_o, (ax + 2.3, ay + 0.9, Z1 + 2.55), (ax + 4.4, ay - 3.0, Z1 + 0.80), lens=24.0)
    p2 = os.path.join(out_dir, "_int_2_kitchen.png")
    sc.render.filepath = p2; bpy.ops.render.render(write_still=True); int_imgs.append(p2)

    # Restore Floor 2 (keep Roof hidden) to shoot Hero's Upstairs Bedroom & Full Bath!
    col_f2.hide_render = False

    aim_camera(cam_o, (ax - 0.4, ay + 0.2, Z2 + 2.35), (ax - 3.4, ay + 2.2, Z2 + 0.95), lens=24.0)
    p3 = os.path.join(out_dir, "_int_3_hero_bedroom.png")
    sc.render.filepath = p3; bpy.ops.render.render(write_still=True); int_imgs.append(p3)

    aim_camera(cam_o, (ax + 2.3, ay - 0.9, Z2 + 2.40), (ax + 4.6, ay - 3.5, Z2 + 0.75), lens=24.0)
    p4 = os.path.join(out_dir, "_int_4_bathroom.png")
    sc.render.filepath = p4; bpy.ops.render.render(write_still=True); int_imgs.append(p4)

    stitch_grid_png(int_imgs, cols=2, out_png=os.path.join(out_dir, "hero_house_interiors_qa.png"))
    slog("  [HOUSE INTERIORS QA] Rendered 4-room cutaway hero_house_interiors_qa.png")

    # Restore Roof & remove temporary QA camera before saving master world .blend!
    col_roof.hide_render = False
    for o in h_ext_objs + h_bed_objs:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam_o, do_unlink=True)
    weather.set_weather("CLEAR_NOON")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_unzipped")

    sky_dir  = unzip_pack(os.path.join(in_dir, "polyhaven_weather_skies_5pack_2k.zip"), os.path.join(work, "skies"))
    nat_dir  = unzip_pack(os.path.join(in_dir, "quaternius_stylized_nature_megakit.zip"), os.path.join(work, "nature"))
    for_dir  = unzip_pack(os.path.join(in_dir, "kaykit_forest_nature_free.zip"), os.path.join(work, "forest"))
    int_dir  = unzip_pack(os.path.join(in_dir, "quaternius_ultimate_house_interior.zip"), os.path.join(work, "interior"))
    kkf_dir  = unzip_pack(os.path.join(in_dir, "kaykit_furniture_bits.zip"), os.path.join(work, "kaykit_furn"))
    hero_b   = os.path.join(in_dir, "hero_main_v4.blend")

    clear_scene()
    col_land  = get_or_create_col("World_TerrainAndMountains")
    col_water = get_or_create_col("World_RiverAndBridges")
    col_roads = get_or_create_col("World_BoulevardsAndLamps")
    col_green = get_or_create_col("World_LushGreenery")
    col_rain  = get_or_create_col("Weather_RainFX")
    col_proto = get_or_create_col("_AssetPrototypes")

    # 1) Setup 5-Mode Dynamic Weather & Realistic Sky Rig
    loaded_skies = weather.setup_weather_system(sky_dir)
    slog(f"[WEATHER RIG] Packed {len(loaded_skies)} Poly Haven 2K Pure-Sky HDRIs: {sorted(loaded_skies.keys())}")

    # 2) Build Terrain, 28m River, 2 Cable-Stayed Bridges, Boulevards & Terraced Green Mountains
    build_terrain_river_mountains(col_land, col_water, col_roads)
    build_rain_fx(col_rain, center_xy=(-60.0, -45.0))

    # 3) Populate Lush Urban & Mountain Greenery
    tree_p, bush_p, flower_p = populate_lush_greenery(nat_dir, for_dir, col_green, col_proto)

    # 4) Build Hero's 2-Story Contemporary 6-Room House at Pad D (-60, -45, 0)
    hh_root, col_f1, col_f2, col_roof, col_yard, hh_info = build_hero_modern_house(
        (-60.0, -45.0), int_dir, kkf_dir, tree_p, bush_p, flower_p, col_proto
    )

    # 5) Render All Visual QA Sheets (5-Weather Strip, Exterior Scale w/ Hero, 4-Room Interior Cutaway!)
    render_all_part1_qas(out_dir, hero_b, hh_info, col_f2, col_roof)

    # 6) Pack all images & save Master World Core V1 (.blend) for Parts 2 & 3!
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    world_blend = os.path.join(out_dir, "stryga_world_core_v1.blend")
    bpy.ops.wm.save_as_mainfile(filepath=world_blend, compress=True)
    slog(f"[SAVED MASTER] stryga_world_core_v1.blend ({os.path.getsize(world_blend)/1024/1024:.2f} MB)")

    # 7) Export Inspectable Hero House GLB (for tablet 3D viewer inspection!)
    bpy.ops.object.select_all(action='DESELECT')
    for c in (col_f1, col_f2, col_roof, col_yard):
        for o in c.objects:
            if o.type == 'MESH':
                o.select_set(True)
    hh_glb = os.path.join(out_dir, "hero_house_v1.glb")
    bpy.ops.export_scene.gltf(filepath=hh_glb, export_format='GLB', use_selection=True)
    slog(f"[EXPORTED GLB] hero_house_v1.glb ({os.path.getsize(hh_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "world_p1_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
