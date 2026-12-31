import bpy
import bmesh
import math
import os
import re
import sys
import random
import numpy as np
from mathutils import Vector

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def srgb(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def srgb_to_linear_np(arr):
    a = np.clip(arr, 0.0, 1.0).astype(np.float32)
    return np.where(a <= 0.04045, a / 12.92, np.power((a + 0.055) / 1.055, 2.4))

def get_col(name, parent=None):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(c)
    return c

def set_smooth(me):
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()

def save_rgba_png(srgb_arr, path):
    h, w, _ = srgb_arr.shape
    lin = np.empty_like(srgb_arr, dtype=np.float32)
    lin[:, :, :3] = srgb_to_linear_np(srgb_arr[:, :, :3])
    lin[:, :, 3]  = np.clip(srgb_arr[:, :, 3], 0.0, 1.0)
    img = bpy.data.images.new("_tmp_v3", width=w, height=h, alpha=True)
    img.pixels.foreach_set(lin.ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)

def make_ink_mat():
    return bpy.data.materials.get("ATP_InkOutline")

def make_tex_mat(name, png_path, rough=0.35, spec=0.18, repeat=False):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(png_path, check_existing=False)
    im.pack()
    tex.image = im
    tex.extension = 'REPEAT' if repeat else 'EXTEND'
    bsdf.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat

def add_ink_hull(base_obj, thick, col):
    me = base_obj.data.copy(); me.name = f"{base_obj.name}_InkM"
    bm = bmesh.new(); bm.from_mesh(me); bm.normal_update()
    for v in bm.verts: v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.clear(); me.materials.append(make_ink_mat())
    o = bpy.data.objects.new(f"{base_obj.name}_Ink", me)
    o.location = base_obj.location.copy(); o.rotation_euler = base_obj.rotation_euler.copy()
    o.scale = base_obj.scale.copy(); o.visible_shadow = False
    col.objects.link(o)
    return o

def make_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts: v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        for lp in f.loops: lp[uv].uv = (0.5, 0.5)
    bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0:
        me_i = bpy.data.meshes.new(f"{name}_InkM"); bmi = bmesh.new(); bmesh.ops.create_cube(bmi, size=1.0)
        for v in bmi.verts: v.co = Vector((v.co.x * (sx + 2 * ink), v.co.y * (sy + 2 * ink), v.co.z * (sz + 2 * ink)))
        bmesh.ops.recalc_face_normals(bmi, faces=bmi.faces); bmesh.ops.reverse_faces(bmi, faces=bmi.faces)
        bmi.to_mesh(me_i); bmi.free(); me_i.materials.append(make_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False; col.objects.link(oi)
    return o

def remove_by_prefix(prefixes):
    cnt = 0
    for o in list(bpy.data.objects):
        if any(o.name.startswith(p) for p in prefixes):
            bpy.data.objects.remove(o, do_unlink=True)
            cnt += 1
    return cnt

def world_xy_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [p.x for p in pts]; ys = [p.y for p in pts]
    return min(xs), max(xs), min(ys), max(ys)

def shift_objects(objs, dx, dy, dz=0.0):
    for o in objs:
        o.location.x += dx
        o.location.y += dy
        o.location.z += dz

# ==============================================================================
# 1. EXPAND ISLAND CITY (480m x 390m) + ENTIRE 360° OCEAN/HILLS/SKY BOWL (R=800m)!
# ==============================================================================
def expand_island_ocean_hills_sky_and_roads(tex_dir):
    slog("=== STEP 1: Expanding Island City (480m x 390m) & Entire Set Ring (R = 800m / 1.6km) ===")
    os.makedirs(tex_dir, exist_ok=True)
    col_base = get_col("ATP_IslandBayHillsRoads")

    CX, CY = 0.0, 73.0
    HW, HD, CH = 240.0, 195.0, 30.0   # X in [-240, +240] (480m), Y in [-122, +268] (390m)!
    OCEAN_R = 800.0                   # 1.6 km overall place diameter!

    m_wall  = bpy.data.materials.get("ATP_IslandSeawall")
    m_sand  = bpy.data.materials.get("ATP_WarmSidewalk")
    m_asph  = bpy.data.materials.get("Road_Asphalt_ATP")
    m_white = bpy.data.materials.get("ATP_RoadWhite")
    m_yell  = bpy.data.materials.get("ATP_RoadYellow")
    m_red   = bpy.data.materials.get("ATP_BridgeRed")
    m_hill  = bpy.data.materials.get("ATP_360_HillRing_Mat")
    m_far1  = bpy.data.materials.get("ATP_DistantCityA")
    m_far2  = bpy.data.materials.get("ATP_DistantCityB")

    # 1A) Rebuild Expanded Chamfered Island Seawall & Main Deck!
    remove_by_prefix(("Island_SeawallBase", "Island_MainDeck", "Island_Ocean360",
                      "Horizon_360HillRing", "Far_ClusterBld_", "IslandBridge_"))

    pts_2d = [
        (CX - HW + CH, CY - HD), (CX + HW - CH, CY - HD), (CX + HW, CY - HD + CH), (CX + HW, CY + HD - CH),
        (CX + HW - CH, CY + HD), (CX - HW + CH, CY + HD), (CX - HW, CY + HD - CH), (CX - HW, CY - HD + CH),
    ]
    def make_extruded_poly(name, pts, z0, z1, mat, ink=0.0):
        me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new()
        vb = [bm.verts.new((px, py, z0)) for px, py in pts]
        vt = [bm.verts.new((px, py, z1)) for px, py in pts]
        n = len(pts)
        for i in range(n): ni = (i + 1) % n; bm.faces.new((vb[i], vb[ni], vt[ni], vt[i]))
        bm.faces.new(vt); bm.faces.new(list(reversed(vb)))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); me.materials.append(mat)
        o = bpy.data.objects.new(name, me); col_base.objects.link(o)
        if ink > 0.0: add_ink_hull(o, ink, col_base)
        return o

    pts_sw = [(CX + (px - CX) * 1.010, CY + (py - CY) * 1.010) for px, py in pts_2d]
    make_extruded_poly("Island_SeawallBase", pts_sw, -2.5, -0.15, m_wall, ink=0.08)
    make_extruded_poly("Island_MainDeck",    pts_2d, -0.25, 0.00, m_sand, ink=0.07)

    # 1B) Re-bake Clean Smooth Pond-Style Ocean (1024x1024) matching Expanded Island & R=800m Ring!
    p_oc = os.path.join(tex_dir, "atp_ocean_v3_expanded_1024.png")
    S = 1024
    lin = np.linspace(-OCEAN_R, OCEAN_R, S, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)
    ax, ay = np.abs(xx), np.abs(yy)
    d_island = np.maximum(np.maximum(ax - (HW + 2.5), ay - (HD + 2.5)), (ax + ay - (HW + HD + 5.0 - CH)) * 0.70710678)
    d_outer = np.maximum(0.0, 594.0 - np.sqrt(xx * xx + yy * yy))
    d_coast = np.minimum(np.maximum(d_island, 0.0), d_outer)
    col_pond = np.array([0.36, 0.70, 0.89], dtype=np.float32)
    col_shal = np.array([0.46, 0.78, 0.93], dtype=np.float32)
    col_foam = np.array([0.93, 0.97, 0.99], dtype=np.float32)
    t_sh = np.clip(d_coast / 54.0, 0.0, 1.0)[:, :, None]
    water = col_shal * (1.0 - t_sh) + col_pond * t_sh
    foam = np.clip((5.8 - d_coast) * 0.65, 0.0, 0.88)[:, :, None]
    water = water * (1.0 - foam) + col_foam * foam
    rgba = np.ones((S, S, 4), dtype=np.float32); rgba[:, :, :3] = water
    save_rgba_png(rgba, p_oc)
    m_sea = make_tex_mat("ATP_IslandOcean_Mat_V3", p_oc, rough=0.35, spec=0.18, repeat=False)

    wme = bpy.data.meshes.new("Island_Ocean360_M"); wbm = bmesh.new(); wuv = wbm.loops.layers.uv.new("UVMap")
    segs_o = 64; wc = wbm.verts.new((CX, CY, -1.45))
    w_ring = [wbm.verts.new((CX + OCEAN_R * math.cos(2 * math.pi * i / segs_o),
                             CY + OCEAN_R * math.sin(2 * math.pi * i / segs_o), -1.45)) for i in range(segs_o)]
    for i in range(segs_o):
        ni = (i + 1) % segs_o; f = wbm.faces.new((wc, w_ring[i], w_ring[ni]))
        for lp in f.loops:
            lp[wuv].uv = ((lp.vert.co.x - CX) / (2 * OCEAN_R) + 0.5, (lp.vert.co.y - CY) / (2 * OCEAN_R) + 0.5)
    bmesh.ops.recalc_face_normals(wbm, faces=wbm.faces); wbm.to_mesh(wme); wbm.free(); wme.materials.append(m_sea)
    col_base.objects.link(bpy.data.objects.new("Island_Ocean360", wme))

    # 1C) Rebuild Expanded 360° Misty Sage-Green Horizon Hill Ring (R = 582m..800m, Peaks up to 98m!)
    hme = bpy.data.meshes.new("Horizon_360HillRing_M"); hbm = bmesh.new(); huv = hbm.loops.layers.uv.new("UVMap")
    h_segs = 96
    rad_profile = [(580, -2.5, 0), (596, 1.8, 0), (624, 3.6, 0.05),
                   (668, 38.0, 0.48), (716, 92.0, 1.0), (762, 58.0, 0.72), (800, -4.0, 0)]
    h_rings = []
    for r_val, z_base, amp in rad_profile:
        row = []
        for i in range(h_segs):
            a = 2.0 * math.pi * i / h_segs
            mod = (1.00 + 0.24 * math.sin(3 * a - 0.5) + 0.18 * math.cos(5 * a + 0.8) + 0.12 * math.sin(7 * a + 1.4)
                   + 0.16 * math.exp(-(((math.sin(a) - 1.0) ** 2 + math.cos(a) ** 2) / 0.45)))
            z = z_base * (1.0 + amp * (mod - 1.0)) if amp > 0.0 else z_base
            row.append(hbm.verts.new((CX + r_val * math.cos(a), CY + r_val * math.sin(a), z)))
        h_rings.append(row)
    for ri in range(len(h_rings) - 1):
        ra, rb = h_rings[ri], h_rings[ri + 1]
        for i in range(h_segs):
            ni = (i + 1) % h_segs; f = hbm.faces.new((ra[i], ra[ni], rb[ni], rb[i]))
            for lp in f.loops: lp[huv].uv = (0.5, max(0.01, min(0.99, (lp.vert.co.z + 2.5) / 124.0)))
    bmesh.ops.recalc_face_normals(hbm, faces=hbm.faces); hbm.to_mesh(hme); hbm.free(); set_smooth(hme)
    hme.materials.append(m_hill); col_base.objects.link(bpy.data.objects.new("Horizon_360HillRing", hme))

    # 1D) Re-place Clustered Far-Bay Skylines along Expanded Inner Shore Shelf (R = 598..620m)!
    rng = random.Random(42)
    far_me_a = bpy.data.meshes.get("FarSkyA_M")
    far_me_b = bpy.data.meshes.get("FarSkyA_M.001") or far_me_a
    if far_me_a:
        fi = 0
        for a0, a1, count, h_mult in [(math.radians(56), math.radians(126), 115, 1.15),
                                      (math.radians(186), math.radians(228), 42, 0.65),
                                      (math.radians(256), math.radians(296), 42, 0.60),
                                      (math.radians(332), math.radians(18),  42, 0.65)]:
            span = (a1 - a0) % (2.0 * math.pi)
            for k in range(count):
                t = (k + rng.uniform(-0.3, 0.3)) / float(count); ang = a0 + span * t
                bell = math.sin(max(0.05, min(0.95, t)) * math.pi)
                fh = (9.0 + rng.uniform(10.0, 36.0) * (bell ** 0.7)) * h_mult; fr = rng.uniform(598.0, 620.0)
                fo = bpy.data.objects.new(f"Far_ClusterBld_{fi}", far_me_a if fi % 2 == 0 else far_me_b)
                fo.location = (CX + fr * math.cos(ang), CY + fr * math.sin(ang), 1.4)
                fo.rotation_euler = (0, 0, ang); fo.scale = (rng.uniform(9.5, 16.0), rng.uniform(9.5, 16.0), fh)
                col_base.objects.link(fo); fi += 1

    # 1E) Scale & Recenter 360° Cloud-Free Sky Bowl Dome (R = 548 -> 800m around (0, 73)) + 3D Clouds!
    dome = bpy.data.objects.get("ATP_SkyBowl_Dome")
    if dome and dome.type == 'MESH':
        sc_d = OCEAN_R / 548.0
        for v in dome.data.vertices:
            v.co.x = CX + (v.co.x - 0.0) * sc_d
            v.co.y = CY + (v.co.y - 27.0) * sc_d
            v.co.z = -10.0 + (v.co.z + 8.0) * sc_d
        dome.data.update()
        slog("  [EXPANDED SKY BOWL] Scaled 360° Cloud-Free Sky Bowl Dome to R=800m (apex Z=630m).")

    col_clouds = bpy.data.collections.get("ATP_3DCelClouds")
    if col_clouds:
        for o in col_clouds.objects:
            o.location.x = CX + (o.location.x - 0.0) * 1.44
            o.location.y = CY + (o.location.y - 27.0) * 1.44
            o.location.z = o.location.z * 1.32
            o.scale = (o.scale.x * 1.25, o.scale.y * 1.25, o.scale.z * 1.25)

    # 1F) Shift West Harbor Pier + Real Crane + Containers -> New West Seawall (X=-240, dx=-62, dy=+46)!
    harbor_objs = [o for o in bpy.data.objects if o.name.startswith(("Harbor_", "TrussCrane_"))]
    shift_objects(harbor_objs, -62.0, 46.0, 0.0)
    # Shift East Sandy Beach + Real Umbrellas -> New East Seawall (X=+240, dx=+62, dy=+6)!
    beach_objs = [o for o in bpy.data.objects if o.name.startswith(("Island_EastBeach", "Beach_RealUmbrella_"))]
    shift_objects(beach_objs, +62.0, 6.0, 0.0)

    # Redistribute 18 Sculpted Sailboats cleanly across the Expanded R=365..535m Bay!
    boats = [o for o in bpy.data.objects if o.name.startswith("BaySailboat_") and not o.name.endswith("_Ink")]
    for bi, bo in enumerate(boats):
        ang = 2.0 * math.pi * (bi / max(len(boats), 1)) + 0.14
        dist = 375.0 + (bi % 4) * 42.0
        nx, ny = CX + dist * math.cos(ang), CY + dist * math.sin(ang)
        if abs(nx) < 34.0 and ny < -118.0:
            nx += 45.0
        dx_b, dy_b = nx - bo.location.x, ny - bo.location.y
        bo.location.x = nx; bo.location.y = ny
        ink_b = bpy.data.objects.get(f"{bo.name}_Ink")
        if ink_b:
            ink_b.location.x += dx_b; ink_b.location.y += dy_b

    # 1G) Rebuild Extended South Red-Arch Island Connector Bridge (Y = -122 to -526)!
    br_y0, br_y1 = -122.0, -526.0
    br_yc, br_len = 0.5 * (br_y0 + br_y1), abs(br_y1 - br_y0)
    make_box("IslandBridge_Deck", (0.0, br_yc, 0.40), (15.6, br_len, 1.10), m_wall, col_base, ink=0.06)
    make_box("IslandBridge_Road", (0.0, br_yc, 0.98), (13.6, br_len, 0.08), m_asph, col_base)
    for dx in (-0.16, 0.16):
        make_box(f"IslandBridge_YL_{int(dx*100)}", (dx, br_yc, 1.03), (0.14, br_len - 10, 0.015), m_yell, col_base)
    for dy_p in (-175, -245, -315, -385, -455):
        make_box(f"IslandBridge_Pier_{abs(dy_p)}", (0.0, float(dy_p), -2.2), (14.4, 2.8, 5.2), m_wall, col_base, ink=0.05)
    for sx in (-7.4, 7.4):
        for k in range(14):
            t0, t1 = -1.0 + 2.0 * (k / 14.0), -1.0 + 2.0 * ((k + 1) / 14.0)
            y0, y1 = -320.0 + t0 * 74.0, -320.0 + t1 * 74.0
            z0, z1 = 1.2 + 28.0 * (1.0 - t0 * t0), 1.2 + 28.0 * (1.0 - t1 * t1)
            dy, dz = y1 - y0, z1 - z0
            make_box(f"IslandBridge_Arch_{int(sx)}_{k}", (sx, 0.5 * (y0 + y1), 0.5 * (z0 + z1)),
                     (0.95, math.hypot(dy, dz) + 0.3, 1.15), m_red, col_base,
                     rot_deg=(math.degrees(math.atan2(dz, dy)), 0, 0), ink=0.05)

    # 1H) Rebuild Clean Expanded Grid Road Network (ZERO dead-ends, ZERO collisions!)
    remove_by_prefix(("Road_", "MainYLine_", "CrossYL_", "ZH_", "ZV_", "Curb_Main_"))

    # Outer Coastal Ring Road: X = ±226, Y = -104 & +254!
    make_box("Road_RingSouth", (0.0, -104.0, 0.03), (454.0, 12.0, 0.06), m_asph, col_base)
    make_box("Road_RingNorth", (0.0,  254.0, 0.03), (454.0, 12.0, 0.06), m_asph, col_base)
    make_box("Road_RingWest",  (-226.0, 75.0, 0.03), (12.0, 366.0, 0.06), m_asph, col_base)
    make_box("Road_RingEast",  ( 226.0, 75.0, 0.03), (12.0, 366.0, 0.06), m_asph, col_base)

    # North-South Avenues: Far-West (-146), West (-64), Main Ave (0, stops cleanly at Halo Plaza Y=148 & resumes Y=206..254!), East (+64), Park-East (+164)!
    make_box("Road_FarWestAve", (-146.0, 75.0, 0.032), (13.6, 360.0, 0.06), m_asph, col_base)
    make_box("Road_WestAve",    ( -64.0, 75.0, 0.032), (13.6, 360.0, 0.06), m_asph, col_base)
    make_box("Road_MainAve_S",  (   0.0, 22.0, 0.032), (15.6, 256.0, 0.06), m_asph, col_base)   # Y = -106..+150 (leads straight into Halo Grand Plaza!)
    make_box("Road_MainAve_N",  (   0.0, 230.0, 0.032),(15.6,  52.0, 0.06), m_asph, col_base)   # Y = +204..+256 (North of Halo Grand Plaza!)
    make_box("Road_EastAve",    (  64.0, 75.0, 0.032), (13.6, 360.0, 0.06), m_asph, col_base)
    make_box("Road_ParkEastAve",( 164.0, 75.0, 0.032), (13.6, 360.0, 0.06), m_asph, col_base)

    # East-West Cross Streets: Y = -48, -8, +32, +88, +148 (Financial S Blvd), +206 (Financial N Blvd)!
    cross_ys = (-48, -8, 32, 88, 148, 206)
    for sy in cross_ys:
        make_box(f"Road_Cross_{sy}", (0.0, float(sy), 0.034), (452.0, 13.6, 0.06), m_asph, col_base)
        for sx_i, (x0, x1) in enumerate([(-218, -155), (-137, -73), (-55, -10), (10, 55), (73, 155), (173, 218)]):
            xc, Lx = 0.5 * (x0 + x1), x1 - x0
            for dy in (-0.16, 0.16):
                make_box(f"CrossYL_{sy}_{sx_i}_{int(dy*100)}", (xc, sy + dy, 0.072), (Lx, 0.13, 0.014), m_yell, col_base)

    # Main Ave Double Yellow Lines + Raised Sidewalk Curbs (all the way to Y = +148!)
    for si, (y0, y1) in enumerate([(-97, -57), (-39, -17), (1, 23), (41, 79), (97, 139)]):
        yc, L = 0.5 * (y0 + y1), y1 - y0
        for dx in (-0.18, 0.18):
            make_box(f"MainYLine_{si}_{int(dx*100)}", (dx, yc, 0.072), (0.14, L, 0.014), m_yell, col_base)
        for sgn, st in ((-1, "W"), (1, "E")):
            make_box(f"Curb_Main_{si}_{st}", (sgn * 9.9, yc, 0.09), (4.2, L, 0.18), m_sand, col_base)

    # Zebra Crosswalks at all primary avenues x cross streets!
    for ix in (-146, -64, 0, 64, 164):
        for iy in cross_ys:
            for cy_z in (iy - 8.4, iy + 8.4):
                if ix == 0 and ((iy == 148 and cy_z > 148) or (iy == 206 and cy_z < 206)):
                    continue  # Clean open Halo Tower Grand Plaza between Y=155..199!
                for k, sx in enumerate(np.linspace(ix - 5.4, ix + 5.4, 7)):
                    make_box(f"ZH_{ix}_{iy}_{int(cy_z)}_{k}", (float(sx), cy_z, 0.074), (0.64, 2.3, 0.014), m_white, col_base)
            for cx_z in (ix - 9.0, ix + 9.0):
                for k, sy in enumerate(np.linspace(iy - 4.8, iy + 4.8, 6)):
                    make_box(f"ZV_{ix}_{iy}_{int(cx_z)}_{k}", (cx_z, float(sy), 0.074), (2.3, 0.64, 0.014), m_white, col_base)

    # Grand Sunlit Stone Plaza Pad under the Golden Ring Halo Tower (X=-22..+22, Y=156..198)!
    m_stone = bpy.data.materials.get("P2_StoneStep") or m_sand
    make_box("HaloTower_GrandPlaza", (0.0, 177.0, 0.10), (42.0, 42.0, 0.20), m_stone, col_base, ink=0.05)

# ==============================================================================
# 2. RELOCATE ALL 18 SKYSCRAPERS ONTO DEDICATED ZERO-OVERLAP FINANCIAL BLOCKS!
# ==============================================================================
def space_out_all_skyscrapers_and_midrises():
    slog("=== STEP 2: Moving All 18 Skyscrapers to Spacious Zero-Overlap Dedicated Blocks ===")

    # Exact (old_xy -> new_xy) mapping for every single skyscraper group!
    # Minimum 12m..24m breathing room between every tower & ZERO road/mid-rise overlap!
    sky_moves = [
        ("HaloTower",     ("HaloTower_", "Halo_GoldRib_"),                       (   0.0, 118.0), (   0.0, 178.0)),
        ("DiagPyramid",   ("DiagPyramid_",),                                     (  36.0, 122.0), (  41.0, 178.0)),
        ("CylTower_0",    ("CylTower_0", "CylRing_0_", "CylCap_0"),              ( -28.0, 120.0), ( -41.0, 178.0)),
        ("OvalSail",      ("OvalSail_",),                                        (  56.0, 126.0), (  94.0, 178.0)),
        ("BlueGoldSlab",  ("BlueGoldSlab_",),                                    ( -41.0, 118.0), ( -94.0, 178.0)),
        ("CylTower_1",    ("CylTower_1", "CylRing_1_", "CylCap_1"),              ( -54.0, 122.0), (-126.0, 178.0)),
        ("Deco_0",        ("DecoB_0", "DecoM_0", "DecoT_0", "DecoA_0"),          ( -28.0,  66.0), ( -41.0, 118.0)),
        ("Glass_1",       ("GlassB_1", "GlassCap_1"),                            (  30.0,  94.0), (  41.0, 118.0)),
        ("CylTower_2",    ("CylTower_2", "CylRing_2_", "CylCap_2"),              (  26.0,  64.0), (  94.0, 118.0)),
        ("ObsTower",      ("ObsTower_", "Obs_Rail_"),                            ( -42.0,  96.0), ( -94.0, 118.0)),
        ("Deco_2",        ("DecoB_2", "DecoM_2", "DecoT_2", "DecoA_2"),          ( -78.0, 122.0), ( -94.0, 232.0)),
        ("Deco_3",        ("DecoB_3", "DecoM_3", "DecoT_3", "DecoA_3"),          ( -96.0, 118.0), (-126.0, 232.0)),
        ("Deco_4",        ("DecoB_4", "DecoM_4", "DecoT_4", "DecoA_4"),          (  76.0, 126.0), (  94.0, 232.0)),
        ("Glass_5",       ("GlassB_5", "GlassCap_5"),                            (  96.0, 116.0), ( 132.0, 232.0)),
        ("Glass_6",       ("GlassB_6", "GlassCap_6"),                            ( -84.0,  66.0), ( -94.0,  62.0)),
        ("Glass_7",       ("GlassB_7", "GlassCap_7"),                            (  86.0,  68.0), (  94.0,  62.0)),
        ("Glass_8",       ("GlassB_8", "GlassCap_8"),                            (-114.0,  96.0), (-126.0, 118.0)),
        ("Glass_9",       ("GlassB_9", "GlassCap_9"),                            ( 116.0,  98.0), ( 132.0, 118.0)),
    ]

    sky_col = bpy.data.collections.get("ATP_IconicSkyscrapers")
    sky_boxes = []
    for label, prefixes, (ox, oy), (nx, ny) in sky_moves:
        dx, dy = nx - ox, ny - oy
        matched = [o for o in sky_col.objects if any(o.name.startswith(p) for p in prefixes)] if sky_col else []
        shift_objects(matched, dx, dy, 0.0)
        bpy.context.view_layer.update()
        # Measure primary body footprint for collision verification!
        non_ink = [o for o in matched if not o.name.endswith("_Ink") and "Rail" not in o.name and "Spire" not in o.name and "Ring" not in o.name and "Orb" not in o.name and "Tick" not in o.name and "RedBar" not in o.name and "Ant" not in o.name and "DecoA_" not in o.name]
        if non_ink:
            xs0, xs1, ys0, ys1 = [], [], [], []
            for o in non_ink:
                x0, x1, y0, y1 = world_xy_bbox(o)
                xs0.append(x0); xs1.append(x1); ys0.append(y0); ys1.append(y1)
            sky_boxes.append((label, min(xs0), max(xs1), min(ys0), max(ys1)))
        slog(f"  [MOVED TOWER] {label:14s}: ({ox:6.1f},{oy:6.1f}) -> ({nx:6.1f},{ny:6.1f}) [{len(matched)} objs]")

    # ---- AUTO-RELOCATE ANY MID-RISE THAT TOUCHES A SKYSCRAPER OR ROAD BAND! ----
    bld_col = bpy.data.collections.get("ATP_MidRiseBlocks")
    mr_groups = {}
    if bld_col:
        pat = re.compile(r"^(?:MB|MRim|MHut|MHutCap|MAC|MSol|MDeck|MRBush|MAwn|ShopBase|ShopDoor|ShopWin|MFE_P|MFE_R|MFE_S|MWLeg|MWTank|MWCap|MSky)_(\d+)(?:_|$)")
        for o in bld_col.objects:
            m = pat.match(o.name)
            if m:
                mr_groups.setdefault(int(m.group(1)), []).append(o)

    # Road X & Y forbidden bands (asphalt + 1.5m sidewalk buffer!)
    road_xs = [(-233.5, -218.5), (-154.5, -137.5), (-72.5, -55.5), (-9.3, 9.3), (55.5, 72.5), (155.5, 172.5), (218.5, 233.5)]
    road_ys = [(-111.5, -96.5), (-56.3, -39.7), (-16.3, 0.3), (23.7, 40.3), (79.7, 96.3), (139.7, 156.3), (197.7, 214.3), (246.5, 261.5)]

    def hits_any_road(x0, x1, y0, y1):
        for rx0, rx1 in road_xs:
            if x1 > rx0 and x0 < rx1:
                return True
        for ry0, ry1 in road_ys:
            if y1 > ry0 and y0 < ry1:
                return True
        return False

    def boxes_overlap(a, b, pad=2.0):
        return (a[1] + pad > b[0]) and (a[0] - pad < b[1]) and (a[3] + pad > b[2]) and (a[2] - pad < b[3])

    # Pre-verified open non-overlapping lots across the Expanded Island (West, East & North Waterfront!)
    open_lots = [
        # West Expanded Strip (X=-186 & X=-206, between FarWestAve -146 and RingWest -226!)
        (-176, -84), (-200, -84), (-176, -64), (-200, -64),
        (-176, -28), (-200, -28), (-176,  12), (-200,  12),
        (-176,  62), (-200,  62), (-176, 118), (-200, 118),
        (-176, 178), (-200, 178), (-176, 232), (-200, 232),
        # East Expanded Strip (X=+194, between ParkEastAve +164 and RingEast +226!)
        ( 194, -84), ( 194, -64), ( 194, -28), ( 194,  12),
        ( 194,  62), ( 194, 118), ( 194, 178), ( 194, 232),
        # North Waterfront Mid-Rise Row (flanking Halo Tower & Financial District at Y=232!)
        ( -41, 232), ( -20, 232), (  20, 232), (  41, 232),
        # Clean Main Ave North Fill (X=±21.5, Y=126) & Mid-West/East Fill
        (-126,  62), ( 132,  62), ( 132, 178),
    ]

    placed_mr_boxes = []
    reloc_cnt = 0
    lot_idx = 0

    for idx in sorted(mr_groups.keys()):
        objs = mr_groups[idx]
        mb = bpy.data.objects.get(f"MB_{idx}")
        if not mb:
            continue
        x0, x1, y0, y1 = world_xy_bbox(mb)
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        hw, hd = 0.5 * (x1 - x0), 0.5 * (y1 - y0)

        conflict = hits_any_road(x0, x1, y0, y1)
        if not conflict:
            for _, sx0, sx1, sy0, sy1 in sky_boxes:
                if boxes_overlap((x0, x1, y0, y1), (sx0, sx1, sy0, sy1), pad=3.5):
                    conflict = True
                    break
        if not conflict:
            # Also check Halo Grand Plaza (-22..22, 155..199)!
            if boxes_overlap((x0, x1, y0, y1), (-22.0, 22.0, 155.0, 199.0), pad=2.0):
                conflict = True

        if conflict:
            # Find next clean open lot!
            moved = False
            while lot_idx < len(open_lots):
                lx, ly = open_lots[lot_idx]; lot_idx += 1
                cand = (lx - hw, lx + hw, ly - hd, ly + hd)
                if hits_any_road(*cand): continue
                if any(boxes_overlap(cand, (sx0, sx1, sy0, sy1), pad=3.5) for _, sx0, sx1, sy0, sy1 in sky_boxes): continue
                if any(boxes_overlap(cand, pb, pad=0.8) for pb in placed_mr_boxes): continue
                shift_objects(objs, lx - cx, ly - cy, 0.0)
                placed_mr_boxes.append(cand)
                reloc_cnt += 1
                moved = True
                break
            if not moved:
                # Fallback: clean removal if no slot left
                for o in objs: bpy.data.objects.remove(o, do_unlink=True)
        else:
            placed_mr_boxes.append((x0, x1, y0, y1))

    # Clone a few tasteful mid-rises into remaining expanded West/East lots so the larger 480m island feels vibrant & lush!
    donor_ids = [0, 1, 2, 3, 8, 9, 10, 11]
    cloned_cnt = 0
    while lot_idx < len(open_lots):
        lx, ly = open_lots[lot_idx]; lot_idx += 1
        did = donor_ids[cloned_cnt % len(donor_ids)]
        d_objs = mr_groups.get(did, [])
        d_mb = bpy.data.objects.get(f"MB_{did}")
        if not d_mb: continue
        dx0, dx1, dy0, dy1 = world_xy_bbox(d_mb)
        hw, hd = 0.5 * (dx1 - dx0), 0.5 * (dy1 - dy0)
        cand = (lx - hw, lx + hw, ly - hd, ly + hd)
        if hits_any_road(*cand): continue
        if any(boxes_overlap(cand, (sx0, sx1, sy0, sy1), pad=4.0) for _, sx0, sx1, sy0, sy1 in sky_boxes): continue
        if any(boxes_overlap(cand, pb, pad=1.0) for pb in placed_mr_boxes): continue
        dcx, dcy = 0.5 * (dx0 + dx1), 0.5 * (dy0 + dy1)
        for o in d_objs:
            if any(o.name.startswith(p) for p in ("Shop", "MAwn_", "MFE_")):
                continue  # Keep shopfronts strictly on Main Ave!
            co = o.copy()
            co.name = f"ExpMR_{cloned_cnt}_{o.name}"
            co.location = Vector((o.location.x + (lx - dcx), o.location.y + (ly - dcy), o.location.z))
            bld_col.objects.link(co)
        placed_mr_boxes.append(cand)
        cloned_cnt += 1

    # ---- STRICT MATHEMATICAL OVERLAP AUDIT ACROSS ALL 18 SKYSCRAPERS! ----
    sky_overlaps = 0
    for i in range(len(sky_boxes)):
        for j in range(i + 1, len(sky_boxes)):
            la, ax0, ax1, ay0, ay1 = sky_boxes[i]
            lb, bx0, bx1, by0, by1 = sky_boxes[j]
            if boxes_overlap((ax0, ax1, ay0, ay1), (bx0, bx1, by0, by1), pad=1.0):
                slog(f"  [OVERLAP ALERT] {la} <-> {lb}")
                sky_overlaps += 1
    road_hits = sum(1 for _, x0, x1, y0, y1 in sky_boxes if hits_any_road(x0, x1, y0, y1))

    slog(f"  [AUDIT RESULT] Skyscraper-to-Skyscraper Overlaps = {sky_overlaps}, Skyscraper-to-Road Hits = {road_hits}")
    slog(f"  [MID-RISES] Relocated {reloc_cnt} conflicting mid-rises + populated {cloned_cnt} expanded outer blocks.")

    # Quick mild floor tone polish on Nurse's Office floor so sunlit white floor reads crisp cream-mint!
    m_nurse_fl = bpy.data.materials.get("P3_CleanWhite")
    if m_nurse_fl and m_nurse_fl.use_nodes:
        bsdf = m_nurse_fl.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (srgb(0.86), srgb(0.89), srgb(0.88), 1.0)
            bsdf.inputs["Roughness"].default_value = 0.86

# ==============================================================================
# 3. FAST FREE-CPU QA VERIFICATION RENDERS!
# ==============================================================================
def configure_fast_qa(rx, ry, samples=3):
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'BLENDER_WORKBENCH'):
        try: sc.render.engine = eng; break
        except TypeError: pass
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    ee = sc.eevee
    for attr, val in (("taa_render_samples", samples), ("use_raytracing", False), ("use_volumetric_shadows", False),
                      ("use_gtao", False), ("shadow_ray_count", 1), ("shadow_step_count", 2), ("shadow_resolution_scale", 0.5)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = -0.05
    return sc

def aim_cam(cam, loc, target, lens=26.0):
    cam.location = Vector(loc); cam.data.lens = lens; cam.data.clip_end = 3500.0
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def stitch_grid_png(img_paths, cols, out_png):
    imgs = []
    for p in img_paths:
        im = bpy.data.images.load(p, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape((im.size[1], im.size[0], 4))
        bpy.data.images.remove(im); imgs.append(arr)
    h, w, _ = imgs[0].shape
    rows = math.ceil(len(imgs) / float(cols))
    canvas = np.ones((rows * h, cols * w, 4), dtype=np.float32) * 0.08; canvas[:, :, 3] = 1.0
    for idx, arr in enumerate(imgs):
        r, c = idx // cols, idx % cols
        canvas[(rows - 1 - r) * h:(rows - r) * h, c * w:(c + 1) * w] = arr
    out_im = bpy.data.images.new("_st", width=cols * w, height=rows * h, alpha=True)
    out_im.pixels.foreach_set(canvas.ravel()); out_im.filepath_raw = out_png; out_im.file_format = 'PNG'; out_im.save()
    bpy.data.images.remove(out_im)

def render_v3_qas(out_dir):
    sc = configure_fast_qa(1024, 576, samples=3)
    cam = bpy.data.objects.new("V3_QACam", bpy.data.cameras.new("V3_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    # 1) Updated Golden Ring Halo Tower Vista from New Grand Position (0, 178) looking across Expanded Bay!
    aim_cam(cam, (0.0, 134.0, 130.0), (0.0, 225.0, 118.0), lens=22.0)
    sc.render.filepath = os.path.join(out_dir, "atp_master_v3_halo_vista_qa.png")
    bpy.ops.render.render(write_still=True)
    slog("[QA RENDERED] atp_master_v3_halo_vista_qa.png")

    # 2) 2x2 Spacing Proof Sheet!
    sc.render.resolution_x, sc.render.resolution_y = 720, 405
    panels = []

    # TL: High Top-Down over Financial District proving ZERO overlaps & wide avenues between every skyscraper!
    aim_cam(cam, (-145.0, 65.0, 215.0), (0.0, 172.0, 20.0), lens=24.0)
    p1 = os.path.join(out_dir, "_v3_fin_top.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); panels.append(p1)

    # TR: North Bay Waterfront View looking South at Spaced-Out Skyscrapers (replaces congested 1000327732.jpg!)
    aim_cam(cam, (0.0, 340.0, 95.0), (0.0, 175.0, 45.0), lens=24.0)
    p2 = os.path.join(out_dir, "_v3_north_bay.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); panels.append(p2)

    # BL: Main Avenue looking North through Roundabout Statue straight to Unobstructed Halo Tower Grand Plaza!
    aim_cam(cam, (0.0, 56.0, 14.0), (0.0, 165.0, 28.0), lens=24.0)
    p3 = os.path.join(out_dir, "_v3_roundabout_halo.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); panels.append(p3)

    # BR: Complete Expanded 480m x 390m Island City + 1.6km Ocean/Hills/3D Clouds Aerial!
    aim_cam(cam, (-340.0, -320.0, 310.0), (0.0, 70.0, 15.0), lens=24.0)
    p4 = os.path.join(out_dir, "_v3_full_expanded.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); panels.append(p4)

    stitch_grid_png(panels, cols=2, out_png=os.path.join(out_dir, "atp_master_v3_skyline_spacing_qa.png"))
    slog("[QA RENDERED] atp_master_v3_skyline_spacing_qa.png")

    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    tex_dir = os.path.join(out_dir, "_tex")

    bpy.ops.wm.open_mainfile(filepath=os.path.join(in_dir, "stryga_atp_city_master_v2.blend"))
    expand_island_ocean_hills_sky_and_roads(tex_dir)
    space_out_all_skyscrapers_and_midrises()
    render_v3_qas(out_dir)

    # Restore full GPU-ready 24-sample EEVEE settings & Archive FINAL MASTER V3 .blend!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    out_blend = os.path.join(out_dir, "stryga_atp_city_master_v3.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED MASTER V3 BLEND] stryga_atp_city_master_v3.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    hidden_cols = {
        bpy.data.collections.get("_ATP_Prototypes"),
        bpy.data.collections.get("_ATP_P2_Prototypes"),
        bpy.data.collections.get("_ATP_GH_SwapProtos"),
    }
    bpy.ops.object.select_all(action='DESELECT')
    for o in bpy.data.objects:
        if o.type != 'MESH': continue
        if any(c in hidden_cols for c in o.users_collection): continue
        o.select_set(True)
    out_glb = os.path.join(out_dir, "stryga_atp_city_master_v3.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED MASTER V3 GLB] stryga_atp_city_master_v3.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_master_v3_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
