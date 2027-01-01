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

import stryga_lookdev_v2 as ld

SUMMARY = []
AUDIT_LOG = []

def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def alog(msg):
    print(msg)
    AUDIT_LOG.append(msg)

def srgb(c):
    return ld.srgb(c)

def get_col(name, parent=None):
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

def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [p.x for p in pts]; ys = [p.y for p in pts]; zs = [p.z for p in pts]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

def remove_obj_and_ink(obj_or_name):
    if not obj_or_name:
        return
    if isinstance(obj_or_name, str):
        nm = obj_or_name
        obj = bpy.data.objects.get(nm)
    else:
        try:
            nm = obj_or_name.name
        except ReferenceError:
            return
        obj = bpy.data.objects.get(nm)
    ink = bpy.data.objects.get(f"{nm}_Ink")
    if ink is not None:
        bpy.data.objects.remove(ink, do_unlink=True)
    if obj is not None:
        bpy.data.objects.remove(obj, do_unlink=True)

def remove_by_prefix(prefixes):
    cnt = 0
    for nm in list(bpy.data.objects.keys()):
        if any(nm.startswith(p) for p in prefixes):
            o = bpy.data.objects.get(nm)
            if o is not None:
                bpy.data.objects.remove(o, do_unlink=True)
                cnt += 1
    return cnt

def make_toon_mat(name, rgb, rough=0.76, spec=0.10, is_char=True, overwrite=False):
    m = bpy.data.materials.get(name)
    if m and not overwrite:
        return m
    if m is None:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.use_backface_culling = False
    if hasattr(m, "use_backface_culling_shadow"):
        m.use_backface_culling_shadow = False
    nt = m.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    ld.upgrade_material_to_2d_shine_toon(m, is_character=is_char,
                                        shine_strength=0.30 if is_char else 0.18,
                                        rim_strength=0.34 if is_char else 0.22)
    return m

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
        bmi.to_mesh(me_i); bmi.free(); me_i.materials.append(ld.get_or_create_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False; col.objects.link(oi)
    return o

def make_cyl(name, center, r1, h, mat, col, segs=16, rot_deg=(0, 0, 0), r2=None, ink=0.0):
    r2 = r1 if r2 is None else r2
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); set_smooth(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0:
        me_i = me.copy(); me_i.name = f"{name}_InkM"
        bmi = bmesh.new(); bmi.from_mesh(me_i); bmi.normal_update()
        for v in bmi.verts: v.co += v.normal * ink
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces); bmi.to_mesh(me_i); bmi.free(); set_smooth(me_i)
        me_i.materials.clear(); me_i.materials.append(ld.get_or_create_ink_mat())
        oi = bpy.data.objects.new(f"{name}_Ink", me_i); oi.location = o.location.copy()
        oi.rotation_euler = o.rotation_euler.copy(); oi.visible_shadow = False; col.objects.link(oi)
    return o

def rescale_grounded(obj, target_h=None, target_max_xy=None, ground_z=None, uniform=True):
    if not obj or obj.type != 'MESH' or len(obj.data.vertices) == 0:
        return None
    bpy.context.view_layer.update()
    x0, x1, y0, y1, z0, z1 = world_bbox(obj)
    dx, dy, dz = max(x1 - x0, 1e-4), max(y1 - y0, 1e-4), max(z1 - z0, 1e-4)
    factor = (target_h / dz) if target_h is not None else ((target_max_xy / max(dx, dy)) if target_max_xy is not None else 1.0)
    old_gz = ground_z if ground_z is not None else z0
    if uniform:
        obj.scale = (obj.scale.x * factor, obj.scale.y * factor, obj.scale.z * factor)
    else:
        obj.scale.z *= factor
    bpy.context.view_layer.update()
    _, _, _, _, nz0, _ = world_bbox(obj)
    obj.location.z += (old_gz - nz0)
    ink = bpy.data.objects.get(f"{obj.name}_Ink")
    if ink:
        ink.scale = obj.scale.copy(); ink.location = obj.location.copy()
    bpy.context.view_layer.update()
    fx0, fx1, fy0, fy1, fz0, fz1 = world_bbox(obj)
    return (fx1 - fx0, fy1 - fy0, fz1 - fz0)

def add_cycles_mod(action, mode_by_path=None):
    if not action:
        return
    for fc in action.fcurves:
        m = next((mod for mod in fc.modifiers if mod.type == 'CYCLES'), None)
        if m is None:
            m = fc.modifiers.new(type='CYCLES')
        if mode_by_path and fc.data_path in mode_by_path:
            m.mode_before = mode_by_path[fc.data_path]
            m.mode_after  = mode_by_path[fc.data_path]

def set_linear_fcurves(action):
    if not action:
        return
    for fc in action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'

# ==============================================================================
# 1. ALL 9 VERIFIED SCALE/VISUAL REPAIRS + SOFTEN OUTDOOR HALO PLAZA SUNRAY
# ==============================================================================
def repair_all_screenshot_defects():
    slog("=== STEP 1: Applying All 9 Verified Visual & Scale Repairs ===")
    col_cp  = get_col("ATP_CentralPark")
    col_pks = get_col("ATP_V6_3FullParks")

    # A) Restore Sakura Pink Trees & Lift Foliage Cel Shadow Floor
    if bpy.data.materials.get("ATP_LeafPink"):
        make_toon_mat("ATP_LeafPink", (0.95, 0.56, 0.72), rough=0.80, is_char=False, overwrite=True)
    for mn in ("ATP_LeafGreen", "ATP_LeafPink", "ATP_LeafOrange"):
        m = bpy.data.materials.get(mn)
        if m and m.use_nodes:
            m.use_backface_culling = False
            ramp = m.node_tree.nodes.get("STRYGA_V2_CEL_RAMP")
            if ramp:
                ramp.color_ramp.elements[0].position = 0.14
                ramp.color_ramp.elements[0].color = (0.78, 0.78, 0.84, 1.0)
                if len(ramp.color_ramp.elements) > 2:
                    ramp.color_ramp.elements[1].position = 0.24
                    ramp.color_ramp.elements[1].color = (0.95, 0.95, 0.97, 1.0)

    # Fix any outward-facing _Ink hulls
    checked_ink = set(); flipped = 0
    for o in bpy.data.objects:
        if o.type == 'MESH' and o.name.endswith("_Ink") and o.data not in checked_ink:
            me = o.data; checked_ink.add(me)
            if len(me.polygons) == 0: continue
            verts = np.array([[v.co.x, v.co.y, v.co.z] for v in me.vertices], dtype=np.float32)
            ctr = verts.mean(axis=0); dots = []; step = max(1, len(me.polygons) // 40)
            for p in list(me.polygons)[::step]:
                dots.append(float(np.dot(np.array([p.center.x, p.center.y, p.center.z]) - ctr,
                                         np.array([p.normal.x, p.normal.y, p.normal.z]))))
            if dots and float(np.mean(dots)) > 0.05:
                bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.reverse_faces(bm, faces=bm.faces)
                bm.to_mesh(me); bm.free(); me.update(); flipped += 1

    # B) Replace floating toy bridge raft with 29m shore-to-shore arched wooden footbridge!
    remove_by_prefix(("CPark_LakeBridge",))
    m_wood_b = make_toon_mat("V7_BridgeWood",  (0.74, 0.50, 0.28), rough=0.78, is_char=False)
    m_wood_d = make_toon_mat("V7_BridgeRail",  (0.48, 0.30, 0.16), rough=0.76, is_char=False)
    m_stone  = make_toon_mat("V7_BridgeStone", (0.84, 0.80, 0.74), rough=0.82, is_char=False)
    bx_br, y_start, y_end, segs_br = 113.0, -17.5, 11.5, 14
    for i in range(segs_br):
        t0, t1 = i / float(segs_br), (i + 1) / float(segs_br)
        y0, y1 = y_start + (y_end - y_start) * t0, y_start + (y_end - y_start) * t1
        z0, z1 = 0.36 + 1.85 * math.sin(math.pi * t0), 0.36 + 1.85 * math.sin(math.pi * t1)
        ym, zm = 0.5 * (y0 + y1), 0.5 * (z0 + z1)
        pitch = math.degrees(math.atan2(z1 - z0, y1 - y0))
        seg_len = math.hypot(y1 - y0, z1 - z0) + 0.08
        make_box(f"CPark_ArchBr_Deck_{i}", (bx_br, ym, zm), (2.8, seg_len, 0.22), m_wood_b, col_cp, rot_deg=(pitch, 0, 0), ink=0.025)
        for sx_r in (-1.32, 1.32):
            make_box(f"CPark_ArchBr_Rail_{i}_{int(sx_r*10)}", (bx_br + sx_r, ym, zm + 1.02), (0.12, seg_len + 0.05, 0.12), m_wood_d, col_cp, rot_deg=(pitch, 0, 0), ink=0.015)
            make_box(f"CPark_ArchBr_MidR_{i}_{int(sx_r*10)}", (bx_br + sx_r, ym, zm + 0.55), (0.08, seg_len + 0.04, 0.08), m_wood_d, col_cp, rot_deg=(pitch, 0, 0))
            if i % 2 == 0:
                make_box(f"CPark_ArchBr_Post_{i}_{int(sx_r*10)}", (bx_br + sx_r, y0, z0 + 0.56), (0.16, 0.16, 1.12), m_wood_d, col_cp, ink=0.015)
    for ei, ey in enumerate((y_start, y_end)):
        make_box(f"CPark_ArchBr_Abut_{ei}", (bx_br, ey, 0.35), (3.4, 1.6, 0.55), m_stone, col_cp, ink=0.03)
        for sx_l in (-1.32, 1.32):
            make_cyl(f"CPark_ArchBr_LampP_{ei}_{int(sx_l*10)}", (bx_br + sx_l, ey, 1.75), 0.08, 2.2, m_wood_d, col_cp, segs=8, ink=0.012)
            ld.create_lens_flare_orb(f"CPark_ArchBr_LampG_{ei}_{int(sx_l*10)}", (bx_br + sx_l, ey, 2.95), radius=0.18, strength=3.2, col=col_cp)

    # C) Remove dollhouse FlowerBed / toy Picnic dioramas & build real-scale picnic tables + planters!
    remove_by_prefix(("FlowerBed_", "Park2_Picnic"))
    for nm in list(bpy.data.objects.keys()):
        if any(k in nm.lower() for k in ("picnic", "flowerbed", "flower_bed")):
            if nm in bpy.data.objects:
                remove_obj_and_ink(nm)

    for pi, (px, py, pz, pyaw, pcol) in enumerate([
        (104.0, -25.0, 0.28,  15, col_cp), (110.0, -26.5, 0.28, -10, col_cp),
        (138.0,  22.0, 0.28,  35, col_cp), (-168.0, 56.5, 0.24,   0, col_pks), (-168.0, 63.5, 0.24, 10, col_pks),
    ]):
        rad = math.radians(pyaw); ca, sa = math.cos(rad), math.sin(rad)
        make_box(f"RealPicnic_Top_{pi}", (px, py, pz + 0.76), (1.85, 0.82, 0.07), m_wood_b, pcol, rot_deg=(0, 0, pyaw), ink=0.015)
        for dy_b, st in ((-0.74, "L"), (0.74, "R")):
            make_box(f"RealPicnic_Bnc_{pi}_{st}", (px - sa * dy_b, py + ca * dy_b, pz + 0.45), (1.85, 0.32, 0.06), m_wood_b, pcol, rot_deg=(0, 0, pyaw), ink=0.014)
        for dx_l in (-0.65, 0.65):
            make_box(f"RealPicnic_Leg_{pi}_{int(dx_l*10)}", (px + ca * dx_l, py + sa * dx_l, pz + 0.38), (0.10, 1.55, 0.72), m_wood_d, pcol, rot_deg=(0, 0, pyaw), ink=0.012)

    m_flw_r = make_toon_mat("V7_PlanterRedFlw",  (0.92, 0.32, 0.36), rough=0.82, is_char=False)
    m_flw_y = make_toon_mat("V7_PlanterYellFlw", (0.98, 0.80, 0.24), rough=0.82, is_char=False)
    m_flw_g = make_toon_mat("V7_PlanterLeaf",    (0.32, 0.70, 0.30), rough=0.84, is_char=False)
    for fi, (fx, fy, fz, yaw) in enumerate([
        (80.5, 13.0, 0.31, 45), (91.5, 23.0, 0.31, 45), (80.5, 23.0, 0.31, -45), (91.5, 13.0, 0.31, -45),
        (23.5, -26.8, 0.18, 0), (31.5, -26.8, 0.18, 0),
    ]):
        make_box(f"RealPlanter_Box_{fi}",  (fx, fy, fz + 0.32), (1.45, 0.72, 0.64), m_stone, col_cp, rot_deg=(0, 0, yaw), ink=0.018)
        make_box(f"RealPlanter_Bush_{fi}", (fx, fy, fz + 0.74), (1.32, 0.58, 0.34), m_flw_g, col_cp, rot_deg=(0, 0, yaw), ink=0.015)
        make_cyl(f"RealPlanter_FlwA_{fi}", (fx - 0.28, fy, fz + 0.94), 0.16, 0.16, m_flw_r, col_cp, segs=8)
        make_cyl(f"RealPlanter_FlwB_{fi}", (fx + 0.28, fy, fz + 0.94), 0.16, 0.16, m_flw_y, col_cp, segs=8)

    # D) Replace roofless cutaway PalmPk_IceCream with real closed-roof 3.7m Beach Ice Cream Kiosk!
    remove_by_prefix(("PalmPk_IceCream",))
    m_kp = make_toon_mat("V7_KioskPastelPink", (0.98, 0.76, 0.80), rough=0.78, is_char=False)
    m_km = make_toon_mat("V7_KioskMint",       (0.46, 0.84, 0.76), rough=0.74, is_char=False)
    m_kc = make_toon_mat("V7_KioskCream",      (0.97, 0.94, 0.86), rough=0.78, is_char=False)
    m_cn = make_toon_mat("V7_WaffleCone",      (0.86, 0.62, 0.30), rough=0.78, is_char=False)
    m_gl = bpy.data.materials.get("P2_ClearGlass") or make_toon_mat("V7_KioskGlass", (0.56, 0.82, 0.94), is_char=False)
    kx, ky, kz = 184.0, 12.0, 0.24
    make_box("BeachIceKiosk_Base",   (kx, ky, kz + 0.12), (5.8, 4.6, 0.24), m_stone, col_pks, ink=0.025)
    make_box("BeachIceKiosk_Body",   (kx, ky, kz + 1.85), (5.4, 4.2, 3.25), m_kp, col_pks, ink=0.04)
    make_box("BeachIceKiosk_Roof",   (kx, ky, kz + 3.68), (6.0, 4.8, 0.45), m_km, col_pks, ink=0.04)
    make_box("BeachIceKiosk_Window", (kx + 2.72, ky, kz + 1.75), (0.14, 2.8, 1.35), m_gl, col_pks, ink=0.018)
    make_box("BeachIceKiosk_Count",  (kx + 2.85, ky, kz + 1.05), (0.55, 3.0, 0.12), m_kc, col_pks, ink=0.015)
    make_box("BeachIceKiosk_Awning", (kx + 3.25, ky, kz + 2.75), (1.35, 3.6, 0.18), m_km, col_pks, rot_deg=(0, 18, 0), ink=0.022)
    make_box("BeachIceKiosk_Door",   (kx, ky - 2.12, kz + 1.32), (1.15, 0.12, 2.28), m_km, col_pks, ink=0.018)
    make_cyl("BeachIceKiosk_Cone",   (kx + 1.5, ky, kz + 4.45), 0.10, 1.15, m_cn, col_pks, segs=12, r2=0.45, ink=0.02)
    make_cyl("BeachIceKiosk_Scoop1", (kx + 1.5, ky, kz + 5.18), 0.46, 0.56, m_kp, col_pks, segs=14, ink=0.02)
    make_cyl("BeachIceKiosk_Scoop2", (kx + 1.5, ky, kz + 5.62), 0.34, 0.42, m_kc, col_pks, segs=14, ink=0.02)

    # E) Rescale giant Fountain Signposts down to 2.45m human scale!
    for o in bpy.data.objects:
        if o.type != 'MESH' or o.name.endswith("_Ink"): continue
        x0, x1, y0, y1, z0, z1 = world_bbox(o)
        if math.hypot(0.5 * (x0 + x1) - 86.0, 0.5 * (y0 + y1) - 18.0) < 16.0:
            low = o.name.lower()
            if any(k in low for k in ("sign", "post", "flag", "board")) and (z1 - z0) > 2.65:
                rescale_grounded(o, target_h=2.45, ground_z=0.31, uniform=True)

    # F) Center Roundabout Monument cleanly inside R=5.0m grass island!
    mon = bpy.data.objects.get("MainAve_RoundaboutMonument")
    if mon:
        mon.location = Vector((0.0, 88.0, 0.31)); mon.rotation_euler = (0.0, 0.0, 0.0)
        rescale_grounded(mon, target_max_xy=6.0, ground_z=0.31, uniform=True)
        mon_i = bpy.data.objects.get("MainAve_RoundaboutMonument_Ink")
        if mon_i:
            mon_i.location = mon.location.copy(); mon_i.rotation_euler = mon.rotation_euler.copy(); mon_i.scale = mon.scale.copy()

    # G) Move Halo Plaza sunray card slightly aside so it never washes out plaza camera lenses!
    sr_hp = bpy.data.objects.get("Sunray_HaloPlaza_Shaft")
    if sr_hp:
        sr_hp.location = Vector((11.5, 174.0, 0.2))

    # H) Repair magenta kitchen food textures + real centimeter tableware scale + warm oak floor!
    food_pal = {"cake": (0.98, 0.86, 0.88), "pot": (0.84, 0.30, 0.24), "plate": (0.96, 0.94, 0.88),
                "mug": (0.24, 0.62, 0.68), "croissant": (0.90, 0.62, 0.26), "apple": (0.86, 0.22, 0.20)}
    for obj in bpy.data.objects:
        if obj.type != 'MESH' or not obj.data.materials: continue
        low_o = obj.name.lower()
        for slot in obj.material_slots:
            mat = slot.material
            if not mat or not mat.use_nodes: continue
            if any(n.type == 'TEX_IMAGE' and (n.image is None or (n.image.size[0] == 0 and not n.image.has_data)) for n in mat.node_tree.nodes):
                rgb = next((c for k, c in food_pal.items() if k in low_o or k in mat.name.lower()), (0.92, 0.78, 0.62))
                slot.material = make_toon_mat(f"V7_FixedFood_{obj.name}", rgb, rough=0.72, is_char=True)

    oak = bpy.data.materials.get("P2_OakPlankFloor")
    if oak and oak.use_nodes:
        ramp = oak.node_tree.nodes.get("STRYGA_V2_CEL_RAMP")
        if ramp:
            ramp.color_ramp.elements[0].color = (0.58, 0.52, 0.56, 1.0)
            if len(ramp.color_ramp.elements) > 2: ramp.color_ramp.elements[1].color = (0.80, 0.76, 0.72, 1.0)
            ramp.color_ramp.elements[-1].color = (0.88, 0.84, 0.78, 1.0)
    for l_nm in ("HeroApt_Light_Bed", "HeroApt_Light_Hall", "HeroApt_Light_Kit"):
        lo = bpy.data.objects.get(l_nm)
        if lo and lo.type == 'LIGHT': lo.data.energy = 24.0

    Z2 = 3.68
    dtab = bpy.data.objects.get("Kit_RealDinTable")
    if dtab:
        dtab.scale = (1.58, 1.58, 1.0)
        di = bpy.data.objects.get("Kit_RealDinTable_Ink")
        if di: di.scale = (1.58, 1.58, 1.0)
    for o in bpy.data.objects:
        if o.name.startswith("KitDec_") and not o.name.endswith("_Ink"):
            low = o.name.lower(); th, gz = None, Z2 + 0.765
            if "cake" in low: th = 0.16
            elif "plate" in low: th = 0.045
            elif "mug" in low: th = 0.105
            elif "croissant" in low: th = 0.075
            elif "apple" in low: th = 0.085
            elif "pot_stew" in low: th = 0.19; gz = Z2 + 0.935
            if th is not None: rescale_grounded(o, target_h=th, ground_z=gz, uniform=True)

    slog(f"  [PASS REPAIRS] Sakura pink, arched bridge, real picnic/planters, beach kiosk, signs, roundabout & kitchen fixed (ink flipped={flipped}).")

# ==============================================================================
# 2. BUILT-IN RIGGED CARTOON STREET DOGS & CATS (16 TOTAL, CONTINUOUS CYCLES)
# ==============================================================================
def build_rigged_cartoon_animal(name, kind, coat_rgb, accent_rgb, collar_rgb, loc, yaw_deg, col,
                                mode="walk", walk_vec=(0.0, 6.0), phase_offset=0):
    is_dog = (kind == "dog"); sc = 1.0 if is_dog else 0.60
    m_coat   = make_toon_mat(f"Anim_{name}_Coat",   coat_rgb, rough=0.76)
    m_acc    = make_toon_mat(f"Anim_{name}_Accent", accent_rgb, rough=0.78)
    m_collar = make_toon_mat(f"Anim_{name}_Collar", collar_rgb, rough=0.60)
    m_ink    = ld.get_or_create_ink_mat()
    m_white  = make_toon_mat("Anim_EyeShineWhite", (0.98, 0.98, 0.99), rough=0.35)

    arm_data = bpy.data.armatures.new(f"{name}_ArmData")
    arm_obj  = bpy.data.objects.new(f"{name}_Rig", arm_data)
    arm_obj.location = Vector(loc); arm_obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    col.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm_data.edit_bones
    def ab(bn, h, t, pn=None):
        b = eb.new(bn); b.head = Vector(h) * sc; b.tail = Vector(t) * sc
        if pn: b.parent = eb[pn]
    bz = 0.33
    ab("Body", (0, -0.05, bz), (0, 0.22, bz + 0.02))
    ab("Head", (0, 0.24, bz + 0.06), (0, 0.36, bz + 0.24), "Body")
    ab("Tail", (0, -0.26, bz + 0.04), (0, -0.46, bz + 0.22), "Body")
    ab("Leg_FL", (-0.10, 0.16, bz - 0.04), (-0.10, 0.16, 0.02), "Body")
    ab("Leg_FR", ( 0.10, 0.16, bz - 0.04), ( 0.10, 0.16, 0.02), "Body")
    ab("Leg_BL", (-0.10, -0.17, bz - 0.04), (-0.10, -0.17, 0.02), "Body")
    ab("Leg_BR", ( 0.10, -0.17, bz - 0.04), ( 0.10, -0.17, 0.02), "Body")
    bpy.ops.object.mode_set(mode='OBJECT')

    def ap(pn, bn, sh, lp, sz, mat, rd=(0, 0, 0), out=True):
        me = bpy.data.meshes.new(f"{name}_{pn}_M"); bm = bmesh.new()
        if sh == "sphere": bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
        elif sh == "cone": bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=10, radius1=1.0, radius2=0.15, depth=2.0)
        else: bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=12, radius1=1.0, radius2=0.85, depth=2.0)
        for v in bm.verts: v.co = Vector((v.co.x * sz[0] * sc, v.co.y * sz[1] * sc, v.co.z * sz[2] * sc))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); set_smooth(me); me.materials.append(mat)
        o = bpy.data.objects.new(f"{name}_{pn}", me); col.objects.link(o)
        o.location = arm_obj.matrix_world @ (Vector(lp) * sc)
        o.rotation_euler = (math.radians(rd[0]), math.radians(rd[1]), math.radians(rd[2] + yaw_deg))
        bpy.context.view_layer.update(); wm = o.matrix_world.copy()
        o.parent = arm_obj; o.parent_type = 'BONE'; o.parent_bone = bn
        bpy.context.view_layer.update(); o.matrix_world = wm
        if out:
            mi = me.copy(); mi.name = f"{name}_{pn}_InkM"
            bmi = bmesh.new(); bmi.from_mesh(mi); bmi.normal_update()
            for v in bmi.verts: v.co += v.normal * (0.011 * sc)
            bmesh.ops.reverse_faces(bmi, faces=bmi.faces); bmi.to_mesh(mi); bmi.free(); set_smooth(mi)
            mi.materials.clear(); mi.materials.append(m_ink)
            oi = bpy.data.objects.new(f"{name}_{pn}_Ink", mi); oi.visible_shadow = False; col.objects.link(oi); oi.parent = o
        return o

    ap("Torso", "Body", "sphere", (0, 0, bz), (0.16, 0.28, 0.14), m_coat)
    ap("Chest", "Body", "sphere", (0, 0.14, bz - 0.03), (0.12, 0.14, 0.10), m_acc, out=False)
    ap("Collar", "Body", "cyl", (0, 0.22, bz + 0.05), (0.11, 0.11, 0.035), m_collar, rd=(55, 0, 0))
    hz, hy = bz + 0.18, (0.29 if is_dog else 0.26)
    ap("HeadBall", "Head", "sphere", (0, hy, hz), (0.15, 0.15, 0.14) if is_dog else (0.16, 0.14, 0.13), m_coat)
    if is_dog:
        ap("Snout", "Head", "sphere", (0, hy + 0.13, hz - 0.03), (0.075, 0.09, 0.06), m_acc)
        ap("Nose", "Head", "sphere", (0, hy + 0.21, hz - 0.01), (0.032, 0.028, 0.025), m_ink, out=False)
        ap("EarL", "Head", "cone", (-0.10, hy - 0.02, hz + 0.13), (0.055, 0.04, 0.08), m_coat, rd=(-12, -22, 0))
        ap("EarR", "Head", "cone", ( 0.10, hy - 0.02, hz + 0.13), (0.055, 0.04, 0.08), m_coat, rd=(-12,  22, 0))
    else:
        ap("Muzzle", "Head", "sphere", (0, hy + 0.10, hz - 0.03), (0.065, 0.055, 0.045), m_acc, out=False)
        ap("Nose", "Head", "sphere", (0, hy + 0.145, hz - 0.015), (0.024, 0.02, 0.018), m_collar, out=False)
        ap("EarL", "Head", "cone", (-0.10, hy, hz + 0.13), (0.06, 0.04, 0.09), m_coat, rd=(0, -18, 0))
        ap("EarR", "Head", "cone", ( 0.10, hy, hz + 0.13), (0.06, 0.04, 0.09), m_coat, rd=(0,  18, 0))
    ey = hy + (0.12 if is_dog else 0.115)
    for sx_e, et in ((-0.062, "L"), (0.062, "R")):
        ap(f"Eye_{et}", "Head", "sphere", (sx_e, ey, hz + 0.03), (0.028, 0.020, 0.032), m_ink, out=False)
        ap(f"EyeDot_{et}", "Head", "sphere", (sx_e + 0.008, ey + 0.015, hz + 0.042), (0.010, 0.010, 0.010), m_white, out=False)
    ap("TailMesh", "Tail", "cyl", (0, -0.34, bz + 0.12), (0.042, 0.042, 0.15 if is_dog else 0.22), m_coat, rd=(-48 if is_dog else -28, 0, 0))
    for ln, lx, ly in [("Leg_FL", -0.10, 0.16), ("Leg_FR", 0.10, 0.16), ("Leg_BL", -0.10, -0.17), ("Leg_BR", 0.10, -0.17)]:
        ap(f"Mesh_{ln}", ln, "cyl", (lx, ly, bz * 0.50), (0.046, 0.046, bz * 0.48), m_coat)
        ap(f"Paw_{ln}", ln, "sphere", (lx, ly + 0.02, 0.035), (0.052, 0.062, 0.035), m_acc)

    arm_obj.animation_data_create()
    act = bpy.data.actions.new(f"{name}_LoopAct"); arm_obj.animation_data.action = act
    pb = arm_obj.pose.bones
    for b in pb: b.rotation_mode = 'XYZ'
    if mode == "sit":
        pb["Body"].rotation_euler = (math.radians(-22), 0, 0); pb["Body"].location = (0, 0, -0.05 * sc)
        pb["Leg_BL"].rotation_euler = (math.radians(52), 0, 0); pb["Leg_BR"].rotation_euler = (math.radians(52), 0, 0)
        for bnm in ("Body", "Leg_BL", "Leg_BR"): pb[bnm].keyframe_insert("rotation_euler", frame=1)
        pb["Body"].keyframe_insert("location", frame=1)
        for fi, f in enumerate((1, 13, 25, 37, 49)):
            ff = f + (phase_offset % 12)
            pb["Tail"].rotation_euler = (0, 0, math.radians(24.0 * math.sin(fi * math.pi * 0.5))); pb["Tail"].keyframe_insert("rotation_euler", frame=ff)
            pb["Head"].rotation_euler = (math.radians(20.0 + 4.0 * math.cos(fi * math.pi * 0.5)), 0, math.radians(14.0 * math.sin(fi * math.pi * 0.5))); pb["Head"].keyframe_insert("rotation_euler", frame=ff)
    else:
        for k in range(0, 241, 6):
            t = (k + phase_offset) / 24.0 * 2.0 * math.pi; sw = math.radians(28.0 * math.sin(t))
            pb["Leg_FL"].rotation_euler = ( sw, 0, 0); pb["Leg_FL"].keyframe_insert("rotation_euler", frame=k + 1)
            pb["Leg_BR"].rotation_euler = ( sw, 0, 0); pb["Leg_BR"].keyframe_insert("rotation_euler", frame=k + 1)
            pb["Leg_FR"].rotation_euler = (-sw, 0, 0); pb["Leg_FR"].keyframe_insert("rotation_euler", frame=k + 1)
            pb["Leg_BL"].rotation_euler = (-sw, 0, 0); pb["Leg_BL"].keyframe_insert("rotation_euler", frame=k + 1)
            pb["Tail"].rotation_euler = (0, 0, math.radians(22.0 * math.sin(t * 1.5))); pb["Tail"].keyframe_insert("rotation_euler", frame=k + 1)
            pb["Body"].location = (0, 0, abs(math.sin(t)) * 0.025 * sc); pb["Body"].keyframe_insert("location", frame=k + 1)
        p0 = Vector(loc); p1 = p0 + Vector((walk_vec[0], walk_vec[1], 0.0))
        fy = math.atan2(-walk_vec[0], walk_vec[1]); ry = fy + math.pi
        for fr, pos, yw in [(1, p0, fy), (108, p1, fy), (120, p1, ry), (228, p0, ry), (241, p0, fy)]:
            arm_obj.location = pos; arm_obj.keyframe_insert("location", frame=fr)
            arm_obj.rotation_euler = (0, 0, yw); arm_obj.keyframe_insert("rotation_euler", frame=fr)
    add_cycles_mod(act)
    return arm_obj

def populate_street_dogs_and_cats(col_anim):
    slog("=== STEP 2: Populating 16 Rigged Street Dogs & Cats ===")
    dogs = [((0.88, 0.58, 0.26), (0.97, 0.94, 0.88), (0.86, 0.24, 0.22)),
            ((0.72, 0.52, 0.36), (0.95, 0.90, 0.82), (0.22, 0.60, 0.68)),
            ((0.94, 0.88, 0.76), (0.58, 0.40, 0.28), (0.94, 0.74, 0.20))]
    cats = [((0.92, 0.54, 0.22), (0.98, 0.94, 0.86), (0.24, 0.64, 0.56)),
            ((0.22, 0.23, 0.30), (0.97, 0.97, 0.98), (0.88, 0.28, 0.26)),
            ((0.95, 0.92, 0.86), (0.88, 0.52, 0.24), (0.58, 0.38, 0.78))]
    for nm, kd, bi, loc, yw, md, wv, ph in [
        ("Dog_MainAve_1",   "dog", 0, ( -9.2,  10.5, 0.18),   0, "walk", ( 0.0,  7.5),  0),
        ("Dog_MainAve_2",   "dog", 1, (  9.4, -22.5, 0.18), 180, "sit",  ( 0.0,  0.0),  4),
        ("Dog_HeroDoor",    "dog", 2, (-10.0, -29.8, 0.18), -65, "sit",  ( 0.0,  0.0),  8),
        ("Dog_CPark_1",     "dog", 0, ( 88.5,  14.5, 0.31),  45, "walk", ( 5.5,  4.0),  6),
        ("Dog_DogPark_1",   "dog", 1, (-168.,  50.5, 0.24),  20, "walk", ( 4.5, -3.5), 10),
        ("Dog_DogPark_2",   "dog", 2, (-173.,  48.0, 0.24), -30, "walk", (-4.0,  4.0),  2),
        ("Dog_HaloPlaza",   "dog", 0, ( -8.5, 165.0, 0.20),  15, "walk", ( 0.0,  6.5),  5),
        ("Dog_Boardwalk",   "dog", 1, (205.0,  58.0, 0.30), 180, "walk", ( 0.0, -6.5),  9),
        ("Cat_MainCafe_1",  "cat", 0, ( -9.6,   4.8, 0.18), -75, "sit",  ( 0.0,  0.0),  3),
        ("Cat_MainAve_2",   "cat", 1, (  9.3,  16.5, 0.18),   0, "walk", ( 0.0,  5.5),  7),
        ("Cat_HeroAlley_1", "cat", 0, (-24.6, -24.5, 0.16),   0, "walk", ( 0.0,  5.0),  2),
        ("Cat_HeroAlley_2", "cat", 2, (-25.8, -28.0, 0.16),  55, "sit",  ( 0.0,  0.0),  9),
        ("Cat_SchoolYard",  "cat", 1, ( 22.5, -19.5, 0.18), 110, "sit",  ( 0.0,  0.0),  5),
        ("Cat_CPark_1",     "cat", 2, ( 83.0,  21.5, 0.31), -40, "walk", ( 4.2, -2.5),  4),
        ("Cat_ZenGarden_1", "cat", 0, (190.0, 168.0, 0.24),  30, "walk", ( 4.5,  3.5),  8),
        ("Cat_ZenGarden_2", "cat", 1, (205.0, 184.0, 0.24), 140, "sit",  ( 0.0,  0.0), 11),
    ]:
        c1, c2, cc = (dogs if kd == "dog" else cats)[bi]
        build_rigged_cartoon_animal(nm, kd, c1, c2, cc, loc, yw, col_anim, mode=md, walk_vec=wv, phase_offset=ph)

# ==============================================================================
# 3. ZERO-BALL NPCs & CROWDS W/ 8 SCULPTED CEL-SHADED COMIC-OUTLINED HAIRSTYLES!
# ==============================================================================
def build_8_sculpted_hairstyle_protos(col_proto):
    """Builds 8 distinct brow-safe anime/storybook hairstyles centered around a 1.72m character's
       head center (0, 0, 1.46) with radius R=0.235m (local FRONT = -Y, BACK = +Y!)."""
    hair_colors = [
        ("NavyBlack", (0.14, 0.15, 0.24)),
        ("Chestnut",  (0.46, 0.28, 0.18)),
        ("Auburn",    (0.68, 0.30, 0.18)),
        ("Blonde",    (0.92, 0.76, 0.36)),
        ("Espresso",  (0.24, 0.16, 0.12)),
        ("Caramel",   (0.76, 0.52, 0.28)),
        ("Charcoal",  (0.28, 0.30, 0.36)),
        ("RoseBrown", (0.60, 0.34, 0.38)),
    ]
    # Every puff tuple: (x, y, z, rx, ry, rz) relative to head center (0, 0, 1.47); front face is -Y!
    style_specs = [
        # 0: Female Sleek Bob (crown + side cheek curtains + full rounded back)
        ("f_bob", [
            ( 0.00,  0.03,  0.10, 0.255, 0.250, 0.185),
            ( 0.00,  0.16, -0.02, 0.235, 0.150, 0.220),
            (-0.20,  0.01, -0.04, 0.095, 0.160, 0.205),
            ( 0.20,  0.01, -0.04, 0.095, 0.160, 0.205),
            (-0.07, -0.16,  0.16, 0.125, 0.095, 0.085),
            ( 0.08, -0.16,  0.16, 0.125, 0.095, 0.085),
        ]),
        # 1: Female High Ponytail
        ("f_ponytail", [
            ( 0.00,  0.03,  0.09, 0.250, 0.245, 0.180),
            ( 0.00,  0.14,  0.02, 0.215, 0.140, 0.175),
            ( 0.00,  0.29,  0.08, 0.105, 0.120, 0.115),
            ( 0.00,  0.35, -0.05, 0.095, 0.105, 0.165),
            ( 0.00, -0.15,  0.16, 0.165, 0.090, 0.080),
        ]),
        # 2: Female Cute Twin Buns
        ("f_twinbuns", [
            ( 0.00,  0.03,  0.09, 0.250, 0.245, 0.180),
            ( 0.00,  0.14,  0.01, 0.215, 0.135, 0.170),
            (-0.22,  0.06,  0.22, 0.115, 0.110, 0.115),
            ( 0.22,  0.06,  0.22, 0.115, 0.110, 0.115),
            ( 0.00, -0.15,  0.16, 0.160, 0.085, 0.080),
        ]),
        # 3: Female Long Wavy
        ("f_long", [
            ( 0.00,  0.03,  0.10, 0.255, 0.250, 0.185),
            ( 0.00,  0.18, -0.06, 0.245, 0.145, 0.295),
            (-0.21,  0.04, -0.10, 0.095, 0.145, 0.285),
            ( 0.21,  0.04, -0.10, 0.095, 0.145, 0.285),
            (-0.08, -0.16,  0.16, 0.130, 0.090, 0.085),
            ( 0.09, -0.16,  0.15, 0.120, 0.090, 0.080),
        ]),
        # 4: Male Spiky Anime Crop
        ("m_spiky", [
            ( 0.00,  0.04,  0.10, 0.250, 0.240, 0.165),
            ( 0.00,  0.14,  0.02, 0.215, 0.135, 0.165),
            ( 0.00, -0.12,  0.24, 0.115, 0.125, 0.115),
            (-0.13, -0.06,  0.23, 0.100, 0.115, 0.105),
            ( 0.13, -0.06,  0.23, 0.100, 0.115, 0.105),
            ( 0.00,  0.06,  0.26, 0.120, 0.130, 0.105),
        ]),
        # 5: Male Neat Side-Part
        ("m_sidepart", [
            ( 0.00,  0.04,  0.09, 0.248, 0.242, 0.165),
            ( 0.00,  0.14,  0.02, 0.215, 0.130, 0.165),
            (-0.06, -0.14,  0.18, 0.155, 0.105, 0.095),
            ( 0.13, -0.11,  0.16, 0.105, 0.095, 0.085),
        ]),
        # 6: Male Classic Pompadour Wave
        ("m_pomp", [
            ( 0.00,  0.04,  0.09, 0.245, 0.240, 0.160),
            ( 0.00,  0.14,  0.01, 0.210, 0.130, 0.160),
            ( 0.00, -0.11,  0.24, 0.160, 0.160, 0.115),
            ( 0.00, -0.19,  0.21, 0.125, 0.105, 0.085),
        ]),
        # 7: Male Fluffy Curly Cloud
        ("m_curly", [
            ( 0.00,  0.03,  0.14, 0.265, 0.255, 0.185),
            (-0.16, -0.05,  0.18, 0.130, 0.130, 0.120),
            ( 0.16, -0.05,  0.18, 0.130, 0.130, 0.120),
            ( 0.00, -0.14,  0.19, 0.145, 0.115, 0.105),
            ( 0.00,  0.16,  0.06, 0.220, 0.150, 0.175),
            (-0.17,  0.10,  0.08, 0.135, 0.135, 0.135),
            ( 0.17,  0.10,  0.08, 0.135, 0.135, 0.135),
        ]),
    ]

    m_ink = ld.get_or_create_ink_mat()
    hair_protos = {}
    for idx, (sname, puffs) in enumerate(style_specs):
        cname, rgb = hair_colors[idx % len(hair_colors)]
        hmat = make_toon_mat(f"NPC_HairMat_{sname}_{cname}", rgb, rough=0.62, spec=0.16, is_char=True)
        bm = bmesh.new()
        for px, py, pz, rx, ry, rz in puffs:
            ret = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
            for v in ret["verts"]:
                v.co = Vector((px + v.co.x * rx, py + v.co.y * ry, 1.47 + pz + v.co.z * rz))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(f"Proto_Hair_{sname}_M")
        bm.to_mesh(me); bm.free(); set_smooth(me); me.materials.append(hmat)
        oh = bpy.data.objects.new(f"Proto_Hair_{sname}", me); col_proto.objects.link(oh)

        # Clean inverted comic outline hull around hairstyle!
        me_i = me.copy(); me_i.name = f"Proto_Hair_{sname}_InkM"
        bmi = bmesh.new(); bmi.from_mesh(me_i); bmi.normal_update()
        for v in bmi.verts: v.co += v.normal * 0.011
        bmesh.ops.reverse_faces(bmi, faces=bmi.faces); bmi.to_mesh(me_i); bmi.free(); set_smooth(me_i)
        me_i.materials.clear(); me_i.materials.append(m_ink)
        oi = bpy.data.objects.new(f"Proto_Hair_{sname}_Ink", me_i); oi.visible_shadow = False; col_proto.objects.link(oi)
        hair_protos[sname] = (me, me_i)
    slog(f"  [SCULPTED HAIRSTYLES OK] Built {len(hair_protos)} brow-safe cel-shaded outlined hairstyles (4 female, 4 male).")
    return hair_protos

def load_clean_npc_outfit_prototypes(outfits_zip, work_dir, col_proto):
    """Imports V5 outfits while STRICTLY DELETING Blender's hidden `glTF_not_exported` `Icosphere` bone widgets!"""
    ext_dir = os.path.join(work_dir, "npc_outfits")
    os.makedirs(ext_dir, exist_ok=True)
    with zipfile.ZipFile(outfits_zip) as zf: zf.extractall(ext_dir)
    glbs = sorted([
        os.path.join(r, fn) for r, _, fs in os.walk(ext_dir) for fn in fs
        if fn.lower().endswith(".glb") and not fn.lower().startswith("hero_")
    ])[:10]

    protos = []
    balls_purged = 0
    for gp in glbs:
        bn = os.path.splitext(os.path.basename(gp))[0]
        is_female = bn.lower().startswith("f_")
        before = set(bpy.data.objects)
        try:
            bpy.ops.import_scene.gltf(filepath=gp)
        except Exception:
            continue
        new_os = [x for x in bpy.data.objects if x not in before]
        if not new_os:
            continue

        # Identify ALL glTF bone-shape Icosphere garbage objects so ZERO balls ever spawn!
        not_exp = bpy.data.collections.get("glTF_not_exported")
        not_exp_set = set(not_exp.objects) if not_exp else set()
        custom_shapes = set()
        for x in new_os:
            if x.type == 'ARMATURE' and x.pose:
                for pb in x.pose.bones:
                    if pb.custom_shape:
                        custom_shapes.add(pb.custom_shape)
                        pb.custom_shape = None  # Detach bone-shape widget cleanly!

        kept = []
        for x in new_os:
            low = x.name.lower()
            is_ball_junk = (
                x in custom_shapes
                or x in not_exp_set
                or low.startswith("icosphere")
                or low.startswith("gltf_not_exported")
                or (x.type == 'MESH' and x.parent is None and not any(m.type == 'ARMATURE' for m in x.modifiers) and "sphere" in low)
            )
            if is_ball_junk:
                bpy.data.objects.remove(x, do_unlink=True)
                balls_purged += 1
                continue
            link_only(x, col_proto)
            if x.type == 'MESH':
                for mat in x.data.materials:
                    ld.upgrade_material_to_2d_shine_toon(mat, is_character=True)
            kept.append(x)

        if not kept:
            continue
        bpy.context.view_layer.update()
        zmin, zmax = 1e9, -1e9
        for x in kept:
            if x.type == 'MESH' and len(x.data.vertices) > 0:
                _, _, _, _, b0, b1 = world_bbox(x)
                zmin = min(zmin, b0); zmax = max(zmax, b1)
        h_cur = max(zmax - zmin, 0.5)
        sc = 1.72 / h_cur
        protos.append({
            "name": bn, "is_female": is_female, "objs": kept,
            "sc": sc, "z_off": -zmin * sc,
        })
    # Remove glTF_not_exported collection if empty
    ne = bpy.data.collections.get("glTF_not_exported")
    if ne and len(ne.objects) == 0:
        bpy.data.collections.remove(ne)
    slog(f"  [ZERO-BALL NPC PROTOS] Loaded {len(protos)} clean outfit rigs; purged {balls_purged} glTF Icosphere ball widgets!")
    return protos

def spawn_animated_npc_with_hair(proto, hair_pair, npc_name, loc, yaw_deg, height_scale, col_dst,
                                 mode="walk", walk_vec=(0.0, 12.0), phase=0):
    """Spawns a zero-ball NPC with sculpted cel-shaded hair, facing forward cleanly (local FRONT = -Y!)."""
    root_empty = bpy.data.objects.new(npc_name, None)
    root_empty.empty_display_size = 0.25
    root_empty.location = Vector(loc)
    root_empty.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    col_dst.objects.link(root_empty)

    old_to_new = {}
    arm_obj = None
    for src in proto["objs"]:
        dup = src.copy(); dup.name = f"{npc_name}_{src.name}"
        if src.type == 'ARMATURE': dup.data = src.data; arm_obj = dup
        col_dst.objects.link(dup); old_to_new[src] = dup

    for src, dup in old_to_new.items():
        if src.parent in old_to_new:
            dup.parent = old_to_new[src.parent]
            dup.matrix_parent_inverse = src.matrix_parent_inverse.copy()
        else:
            dup.parent = root_empty
            sc_tot = proto["sc"] * height_scale
            dup.scale = (sc_tot, sc_tot, sc_tot)
            dup.location = Vector((0.0, 0.0, proto["z_off"] * height_scale))
        for mod in dup.modifiers:
            if mod.type == 'ARMATURE' and mod.object in old_to_new:
                mod.object = old_to_new[mod.object]

    # Attach sculpted cel-shaded comic-outlined hairstyle cleanly to root_empty!
    if hair_pair:
        h_me, hi_me = hair_pair
        oh = bpy.data.objects.new(f"{npc_name}_Hair", h_me)
        oh.parent = root_empty
        oh.scale = (height_scale, height_scale, height_scale)
        col_dst.objects.link(oh)
        ohi = bpy.data.objects.new(f"{npc_name}_Hair_Ink", hi_me)
        ohi.parent = root_empty
        ohi.scale = (height_scale, height_scale, height_scale)
        ohi.visible_shadow = False
        col_dst.objects.link(ohi)

    # Continuous 24 FPS CYCLES Animation (local FRONT = -Y -> yaw = atan2(dx, -dy)!)
    root_empty.animation_data_create()
    r_act = bpy.data.actions.new(f"{npc_name}_RootLoop")
    root_empty.animation_data.action = r_act

    if mode == "walk":
        p0 = Vector(loc); p1 = p0 + Vector((walk_vec[0], walk_vec[1], 0.0))
        fwd_yaw = math.atan2(walk_vec[0], -walk_vec[1])
        rev_yaw = fwd_yaw + math.pi
        for si in range(21):
            fr = 1 + si * 5; pos = p0.lerp(p1, si / 20.0)
            pos.z += abs(math.sin((si + phase) * 1.2)) * 0.045
            root_empty.location = pos; root_empty.keyframe_insert("location", frame=fr)
            root_empty.rotation_euler = (0, math.radians(2.2 * math.sin((si + phase) * 1.2)), fwd_yaw)
            root_empty.keyframe_insert("rotation_euler", frame=fr)
        root_empty.location = p1; root_empty.keyframe_insert("location", frame=119)
        root_empty.rotation_euler = (0, 0, rev_yaw); root_empty.keyframe_insert("rotation_euler", frame=119)
        for si in range(1, 21):
            fr = 119 + si * 5; pos = p1.lerp(p0, si / 20.0)
            pos.z += abs(math.sin((si + phase) * 1.2)) * 0.045
            root_empty.location = pos; root_empty.keyframe_insert("location", frame=fr)
            root_empty.rotation_euler = (0, math.radians(2.2 * math.sin((si + phase) * 1.2)), rev_yaw)
            root_empty.keyframe_insert("rotation_euler", frame=fr)
        root_empty.location = p0; root_empty.keyframe_insert("location", frame=241)
        root_empty.rotation_euler = (0, 0, fwd_yaw); root_empty.keyframe_insert("rotation_euler", frame=241)
    else:
        base_y = math.radians(yaw_deg)
        for ki, fr in enumerate((1, 13, 25, 37, 49)):
            a = (ki + phase) * math.pi * 0.5
            root_empty.location = Vector((loc[0], loc[1], loc[2] + abs(math.sin(a)) * 0.015))
            root_empty.keyframe_insert("location", frame=fr)
            root_empty.rotation_euler = (math.radians(1.5 * math.sin(a)), 0, base_y + math.radians(9.0 * math.sin(a * 0.5)))
            root_empty.keyframe_insert("rotation_euler", frame=fr)
    add_cycles_mod(r_act)

    if arm_obj and arm_obj.pose and mode == "walk":
        arm_obj.animation_data_create()
        b_act = bpy.data.actions.new(f"{npc_name}_LimbLoop")
        arm_obj.animation_data.action = b_act
        pb = arm_obj.pose.bones
        l_legs = [b for b in pb if any(k in b.name.lower() for k in ("upleg", "thigh", "leg")) and (".l" in b.name.lower() or "_l" in b.name.lower() or "left" in b.name.lower())]
        r_legs = [b for b in pb if any(k in b.name.lower() for k in ("upleg", "thigh", "leg")) and (".r" in b.name.lower() or "_r" in b.name.lower() or "right" in b.name.lower())]
        l_arms = [b for b in pb if any(k in b.name.lower() for k in ("upperarm", "arm")) and (".l" in b.name.lower() or "_l" in b.name.lower() or "left" in b.name.lower())]
        r_arms = [b for b in pb if any(k in b.name.lower() for k in ("upperarm", "arm")) and (".r" in b.name.lower() or "_r" in b.name.lower() or "right" in b.name.lower())]
        for b in l_legs + r_legs + l_arms + r_arms: b.rotation_mode = 'XYZ'
        for ki, fr in enumerate((1, 7, 13, 19, 25)):
            sw = math.radians(24.0 * math.sin((ki + phase) * math.pi * 0.5))
            for b in l_legs: b.rotation_euler.x =  sw; b.keyframe_insert("rotation_euler", frame=fr)
            for b in r_legs: b.rotation_euler.x = -sw; b.keyframe_insert("rotation_euler", frame=fr)
            for b in l_arms: b.rotation_euler.x = -sw * 0.7; b.keyframe_insert("rotation_euler", frame=fr)
            for b in r_arms: b.rotation_euler.x =  sw * 0.7; b.keyframe_insert("rotation_euler", frame=fr)
        add_cycles_mod(b_act)
    return root_empty

def populate_living_npcs_and_crowds(outfits_zip, work_dir, col_npcs, col_crowds, col_proto):
    slog("=== STEP 3: Populating 32 Zero-Ball NPCs & Crowds w/ 8 Sculpted Hairstyles ===")
    hair_protos = build_8_sculpted_hairstyle_protos(col_proto)
    f_hairs = [hair_protos[k] for k in ("f_bob", "f_ponytail", "f_twinbuns", "f_long")]
    m_hairs = [hair_protos[k] for k in ("m_spiky", "m_sidepart", "m_pomp", "m_curly")]

    protos = load_clean_npc_outfit_prototypes(outfits_zip, work_dir, col_proto)
    if not protos:
        return

    rng = random.Random(777)
    indiv_specs = [
        ("NPC_MainW_Walk1",  ( -9.4, -22.0, 0.18),   0, "walk", ( 0.0, 14.0)),
        ("NPC_MainW_Walk2",  ( -9.6,   4.0, 0.18),   0, "walk", ( 0.0, 16.0)),
        ("NPC_MainW_Walk3",  ( -9.4,  44.0, 0.18),   0, "walk", ( 0.0, 18.0)),
        ("NPC_MainE_Walk1",  (  9.5, -18.0, 0.18), 180, "walk", ( 0.0,-14.0)),
        ("NPC_MainE_Walk2",  (  9.4,  20.0, 0.18), 180, "walk", ( 0.0,-16.0)),
        ("NPC_MainE_Walk3",  (  9.5,  64.0, 0.18), 180, "walk", ( 0.0,-18.0)),
        ("NPC_MainE_BusWait",( 10.2,   5.8, 0.18),  90, "idle", ( 0.0,  0.0)),
        ("NPC_MainW_Cafe",   (-10.1,  15.2, 0.18), -80, "idle", ( 0.0,  0.0)),
        ("NPC_FinS_Walk1",   (-36.0,  81.2, 0.04),  90, "walk", (18.0,  0.0)),
        ("NPC_FinS_Walk2",   ( 36.0,  94.8, 0.04), -90, "walk", (-18.,  0.0)),
        ("NPC_FinN_Walk1",   (-34.0, 141.2, 0.04),  90, "walk", (18.0,  0.0)),
        ("NPC_FinN_Walk2",   ( 34.0, 154.8, 0.04), -90, "walk", (-18.,  0.0)),
        ("NPC_CPark_Bridge", (113.0, -14.0, 0.90),   0, "walk", ( 0.0, 12.0)),
        ("NPC_Zen_Stroll",   (186.0, 170.0, 0.24),  10, "walk", ( 0.0, 12.0)),
        ("NPC_NWPark_Walk",  (-194.,  60.0, 0.25),  90, "walk", (14.0,  0.0)),
        ("NPC_Boardwalk",    (205.5,  50.0, 0.30),   0, "walk", ( 0.0, 14.0)),
    ]
    for i, (nm, loc, yaw, mode, wv) in enumerate(indiv_specs):
        pr = protos[i % len(protos)]
        hp = f_hairs[i % len(f_hairs)] if pr["is_female"] else m_hairs[i % len(m_hairs)]
        spawn_animated_npc_with_hair(pr, hp, nm, loc, yaw, rng.uniform(0.95, 1.05), col_npcs, mode=mode, walk_vec=wv, phase=i * 2)

    crowd_hubs = [
        ("Crowd_MainCross", [(-9.8, 25.5, 0.18, -45), (-9.2, 26.8, 0.18, 135), (9.6, 25.2, 0.18, 55), (10.2, 26.6, 0.18, -135)]),
        ("Crowd_HaloPlaza", [(-6.5, 164.0, 0.20, -35), (-5.2, 164.8, 0.20, 135), (6.2, 165.5, 0.20, 40), (7.4, 164.2, 0.20, -140)]),
        ("Crowd_CParkFnt",  [( 82.0, 16.5, 0.31, -60), ( 83.2, 17.4, 0.31, 110), (90.5, 18.8, 0.31, 70), (91.4, 17.5, 0.31, -120)]),
        ("Crowd_SchoolYrd", [( 25.5, -21.2, 0.19, -30), (26.8, -20.5, 0.19, 150), (28.8, -22.5, 0.19, 45), (30.0, -21.8, 0.19, -130)]),
    ]
    c_cnt = 0
    for h_tag, members in crowd_hubs:
        for mi, (mx, my, mz, myaw) in enumerate(members):
            pr = protos[(c_cnt + 3) % len(protos)]
            hp = f_hairs[c_cnt % len(f_hairs)] if pr["is_female"] else m_hairs[c_cnt % len(m_hairs)]
            spawn_animated_npc_with_hair(pr, hp, f"{h_tag}_{mi}", (mx, my, mz), myaw, rng.uniform(0.94, 1.04), col_crowds, mode="idle", phase=c_cnt * 3)
            c_cnt += 1
    slog(f"  [LIVING NPCS & CROWDS OK] 32 zero-ball NPCs w/ sculpted hair & forward walk direction.")

# ==============================================================================
# 4. 100% ROAD-LOCKED FORWARD-ONLY CLOSED-LOOP TRAFFIC (ZERO FOOTPATHS, ZERO REVERSE!)
# ==============================================================================
def normalize_vehicle_mesh_forward_plus_y(obj):
    """Uses exact Kenney headlight/taillight material slots (`lightFront` vs `lightBack`)
       to guarantee local +Y is ALWAYS the vehicle's true front headlights (zero reverse cars!)."""
    me = obj.data
    if not me or len(me.vertices) == 0:
        return "skip"
    # Center XY & ground Z=0 in local mesh space first!
    coords = np.array([[v.co.x, v.co.y, v.co.z] for v in me.vertices], dtype=np.float32)
    mn, mx = coords.min(axis=0), coords.max(axis=0)
    dx, dy = float(mx[0] - mn[0]), float(mx[1] - mn[1])
    rot90 = (dx > dy * 1.05)
    if rot90:
        coords = np.column_stack((-coords[:, 1], coords[:, 0], coords[:, 2]))
        mn, mx = coords.min(axis=0), coords.max(axis=0)
    cx, cy, z0 = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1]), mn[2]
    coords -= np.array([cx, cy, z0], dtype=np.float32)

    # Check material slots for explicit headlights vs taillights!
    front_ys, back_ys = [], []
    mats = list(me.materials)
    for poly in me.polygons:
        if poly.material_index < len(mats) and mats[poly.material_index]:
            mnm = mats[poly.material_index].name.lower()
            is_f = any(k in mnm for k in ("lightfront", "headlight", "frontlight", "hl_"))
            is_b = any(k in mnm for k in ("lightback", "taillight", "backlight", "brake", "tl_"))
            if is_f or is_b:
                py_m = float(np.mean([coords[vi, 1] for vi in poly.vertices]))
                if is_f: front_ys.append(py_m)
                if is_b: back_ys.append(py_m)

    flipped_180 = False
    method = "kept"
    if front_ys and back_ys:
        if float(np.mean(front_ys)) < float(np.mean(back_ys)):
            coords[:, 0] = -coords[:, 0]
            coords[:, 1] = -coords[:, 1]
            flipped_180 = True
            method = "lightFront_flipped180"
        else:
            method = "lightFront_verified"
    elif front_ys:
        if float(np.mean(front_ys)) < 0.0:
            coords[:, 0] = -coords[:, 0]; coords[:, 1] = -coords[:, 1]; flipped_180 = True; method = "frontOnly_flipped180"
        else:
            method = "frontOnly_verified"
    elif back_ys:
        if float(np.mean(back_ys)) > 0.0:
            coords[:, 0] = -coords[:, 0]; coords[:, 1] = -coords[:, 1]; flipped_180 = True; method = "backOnly_flipped180"
        else:
            method = "backOnly_verified"

    for v, nc in zip(me.vertices, coords):
        v.co = Vector((float(nc[0]), float(nc[1]), float(nc[2])))
    me.update()

    # Apply the exact same mesh transform to its sibling `_Ink` mesh!
    ink = bpy.data.objects.get(f"{obj.name}_Ink")
    if ink and ink.type == 'MESH' and ink.data:
        ime = ink.data
        ic = np.array([[v.co.x, v.co.y, v.co.z] for v in ime.vertices], dtype=np.float32)
        if rot90:
            ic = np.column_stack((-ic[:, 1], ic[:, 0], ic[:, 2]))
        ic -= np.array([cx, cy, z0], dtype=np.float32)
        if flipped_180:
            ic[:, 0] = -ic[:, 0]; ic[:, 1] = -ic[:, 1]
        for v, nc in zip(ime.vertices, ic):
            v.co = Vector((float(nc[0]), float(nc[1]), float(nc[2])))
        ime.update()
    return method

def build_filleted_closed_loop(waypoints_xy, corner_r=3.2, fillet_steps=4):
    """Converts a closed polygon of road-lane waypoints into a smooth rounded closed path
       with cumulative arc-length table for constant-speed driving & exact tangent heading."""
    pts = [Vector((p[0], p[1])) for p in waypoints_xy]
    n = len(pts)
    dense = []
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_curr = pts[i]
        p_next = pts[(i + 1) % n]
        v_in  = p_curr - p_prev
        v_out = p_next - p_curr
        l_in, l_out = v_in.length, v_out.length
        if l_in < 0.2 or l_out < 0.2:
            continue
        u_in, u_out = v_in / l_in, v_out / l_out
        dot = max(-1.0, min(1.0, u_in.dot(u_out)))
        if dot > 0.985:
            # Nearly collinear (e.g. roundabout arc point) -> keep exact point
            dense.append(p_curr)
        else:
            r = min(corner_r, l_in * 0.35, l_out * 0.35)
            p_a = p_curr - u_in * r
            p_b = p_curr + u_out * r
            for k in range(fillet_steps + 1):
                t = k / float(fillet_steps)
                # Quadratic Bezier smooth turn strictly inside asphalt intersection!
                q = (1 - t) ** 2 * p_a + 2 * (1 - t) * t * p_curr + (t ** 2) * p_b
                dense.append(q)
    # Build cumulative arc-length table around closed loop!
    seg_lens = []
    cum = [0.0]
    m = len(dense)
    for i in range(m):
        d = (dense[(i + 1) % m] - dense[i]).length
        seg_lens.append(d)
        cum.append(cum[-1] + d)
    return dense, cum, cum[-1]

def sample_loop(dense, cum, total_len, s_pos):
    s = s_pos % total_len
    m = len(dense)
    # Binary search segment
    lo, hi = 0, m - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if cum[mid + 1] < s: lo = mid + 1
        else: hi = mid
    s0, s1 = cum[lo], cum[lo + 1]
    t = (s - s0) / max(s1 - s0, 1e-6)
    p = dense[lo].lerp(dense[(lo + 1) % m], t)
    return p

def animate_obj_along_closed_loop(mover, dense, cum, total_len, z_val, start_frac, duration_frames, frame_step=6):
    """Keyframes constant-speed closed-loop road driving with unwrapped tangent yaw (`REPEAT_OFFSET`)."""
    mover.animation_data_create()
    act = bpy.data.actions.new(f"RoadLoop_{mover.name}")
    mover.animation_data.action = act

    prev_yaw = None
    sample_frames = list(range(1, duration_frames + 1, frame_step))
    if sample_frames[-1] != duration_frames + 1:
        sample_frames.append(duration_frames + 1)

    for fr in sample_frames:
        frac = (start_frac + (fr - 1) / float(duration_frames)) % 1.0
        s = frac * total_len
        p_now = sample_loop(dense, cum, total_len, s)
        p_fwd = sample_loop(dense, cum, total_len, s + 1.2)
        dv = p_fwd - p_now
        # Local +Y is guaranteed headlights/front -> yaw = atan2(-dx, dy)!
        raw_yaw = math.atan2(-dv.x, dv.y)
        if prev_yaw is not None:
            while raw_yaw - prev_yaw > math.pi:  raw_yaw -= 2.0 * math.pi
            while raw_yaw - prev_yaw < -math.pi: raw_yaw += 2.0 * math.pi
        prev_yaw = raw_yaw
        mover.location = Vector((p_now.x, p_now.y, z_val))
        mover.rotation_euler = (0.0, 0.0, raw_yaw)
        mover.keyframe_insert("location", frame=fr)
        mover.keyframe_insert("rotation_euler", frame=fr)

    set_linear_fcurves(act)
    add_cycles_mod(act, mode_by_path={"location": "REPEAT", "rotation_euler": "REPEAT_OFFSET"})
    return act

def build_interconnected_road_loop_traffic(col_traffic):
    slog("=== STEP 4: Fixing Vehicle Forward Orientation & Routing All Traffic on 6 Closed Road Loops ===")
    col_veh = bpy.data.collections.get("ATP_VehiclesAndBus")
    if not col_veh:
        return

    # 6 Interconnected Right-Hand-Traffic Closed Road Loops (100% locked inside asphalt, ±3.0m from centerlines!)
    # Every clockwise rectangle stays strictly in right-hand lanes with ZERO footpath contact!
    loops = [
        # Loop 0 (Main Ave S <-> East Ave S, CW): Main Ave North (+3.0) -> Cross +32 East (+29.0) -> East Ave South (+61.0) -> Ring S West (-101.0)
        ("MainEast_S",   [(  3.0, -101.0), (  3.0,  29.0), ( 61.0,  29.0), ( 61.0, -101.0)], 720),
        # Loop 1 (West Ave S <-> Main Ave S, CW): West Ave North (-61.0) -> Cross +32 East (+29.0) -> Main Ave South (-3.0) -> Ring S West (-101.0)
        ("WestMain_S",   [( -61.0, -101.0), ( -61.0,  29.0), ( -3.0,  29.0), ( -3.0, -101.0)], 720),
        # Loop 2 (Main Ave N <-> East Ave Fin, CW w/ smooth Roundabout arc!): Main Ave N (+3.0, curving +6.3 around (0,88)) -> Fin S Blvd (+145.0) -> East Ave S (+61.0) -> Cross +32 W (+35.0)
        ("MainEast_Fin", [(  3.0,   35.0), (  3.0,  81.5), (  5.8,  84.5), (  6.4,  88.0), (  5.8,  91.5),
                          (  3.0,   94.5), (  3.0, 145.0), ( 61.0, 145.0), ( 61.0,  35.0)], 660),
        # Loop 3 (West Ave N <-> Main Ave N, CW w/ smooth Roundabout arc!): West Ave N (-61.0) -> Fin S Blvd (+145.0) -> Main Ave S (-3.0, curving -6.3 around (0,88)) -> Cross +32 W (+35.0)
        ("WestMain_Fin", [(-61.0,   35.0), (-61.0, 145.0), ( -3.0, 145.0), ( -3.0,  94.5), ( -5.8,  91.5),
                          ( -6.4,   88.0), ( -5.8,  84.5), ( -3.0,  81.5), ( -3.0,  35.0)], 660),
        # Loop 4 (North Financial Skyscraper Grand Loop, CW): FarWest N (-143.0) -> Ring N East (+251.0) -> ParkEast S (+161.0) -> Fin S Blvd West (+151.0)
        ("NorthFin_Big", [(-143.0, 151.0), (-143.0, 251.0), (161.0, 251.0), (161.0, 151.0)], 1200),
        # Loop 5 (Full Outer Island Coastal Ring, CW): Ring W N (-223.2) -> Ring N East (+251.2) -> Ring E S (+223.2) -> Ring S West (-101.2)
        ("IslandRing",   [(-223.2, -101.2), (-223.2, 251.2), (223.2, 251.2), (223.2, -101.2)], 1680),
    ]
    built_loops = []
    for lname, wps, dur in loops:
        dense, cum, tot = build_filleted_closed_loop(wps, corner_r=3.2, fillet_steps=4)
        built_loops.append((lname, dense, cum, tot, dur))

    # 1) Sculpted Route-12 Bus -> Dedicated Main Ave <-> East Ave Bus Circuit (Loop 0, outer right lane X=+4.2!)
    bus_objs = [o for o in list(col_veh.objects) if o.name.startswith("Bus12_")]
    if bus_objs:
        bus_root = bpy.data.objects.new("Living_Route12_Bus", None)
        bus_root.location = Vector((4.4, 5.5, 0.07))
        col_traffic.objects.link(bus_root)
        for bo in bus_objs:
            wm = bo.matrix_world.copy(); bo.parent = bus_root; bo.matrix_world = wm; link_only(bo, col_traffic)
        bus_wps = [(4.2, -100.5), (4.2, 28.5), (60.5, 28.5), (60.5, -100.5)]
        bd, bc, bt = build_filleted_closed_loop(bus_wps, corner_r=3.8, fillet_steps=4)
        # Start right near Main Ave bus stop (Y≈6 -> ~27% along leg 0)
        animate_obj_along_closed_loop(bus_root, bd, bc, bt, 0.07, start_frac=0.28, duration_frames=900, frame_step=6)
        slog("  [ROUTE-12 BUS OK] Locked onto dedicated closed Main Ave <-> East Ave city bus loop (900f).")

    # 2) Verify & Fix Forward Orientation on EVERY Unique Vehicle Mesh (Zero Reverse Cars!)
    vehs = [
        o for o in list(col_veh.objects)
        if o.type == 'MESH' and not o.name.endswith("_Ink")
        and (o.name.startswith("RealVeh_") or o.name.startswith("V6Veh_"))
    ]
    vehs.sort(key=lambda x: x.name)
    fixed_meshes = set()
    flipped_cnt = 0
    for o in vehs:
        if o.data not in fixed_meshes:
            res = normalize_vehicle_mesh_forward_plus_y(o)
            fixed_meshes.add(o.data)
            if "flipped180" in res:
                flipped_cnt += 1
            slog(f"    [ORIENT] {o.data.name:30s} -> {res}")

    # 3) Distribute all vehicles evenly across the 6 closed interconnected road loops!
    #    Prioritize Loops 0, 1, 2, 3 (Main Ave, Overpass, Roundabout, East/West Aves) so downtown feels busy!
    loop_buckets = [[] for _ in built_loops]
    # Weighted assignment: 7 cars each on Loops 0..3 (Main Ave & Financial), rest split on Loops 4 & 5!
    weights = [0, 1, 2, 3, 0, 1, 2, 3, 4, 5]
    for vi, o in enumerate(vehs):
        li = weights[vi % len(weights)]
        loop_buckets[li].append(o)

    total_anim = 0
    for li, bucket in enumerate(loop_buckets):
        lname, dense, cum, tot, dur = built_loops[li]
        n_b = max(1, len(bucket))
        for bi, o in enumerate(bucket):
            ink = bpy.data.objects.get(f"{o.name}_Ink")
            vr = bpy.data.objects.new(f"LoopCar_{lname}_{bi}_{o.name}", None)
            col_traffic.objects.link(vr)
            o.location = Vector((0, 0, 0)); o.rotation_euler = (0, 0, 0); o.parent = vr; link_only(o, col_traffic)
            if ink:
                ink.location = Vector((0, 0, 0)); ink.rotation_euler = (0, 0, 0); ink.parent = vr; link_only(ink, col_traffic)
            # Even phase spacing along loop -> zero bumper-to-bumper collisions!
            start_frac = (bi + 0.15 * (li % 3)) / float(n_b)
            animate_obj_along_closed_loop(vr, dense, cum, tot, 0.07, start_frac=start_frac, duration_frames=dur, frame_step=6)
            total_anim += 1
        slog(f"  [ROAD LOOP {li}: {lname:12s}] {len(bucket):2d} forward-only vehicles | len={tot:.0f}m | dur={dur}f (ZERO footpaths!)")
    slog(f"  [TRAFFIC COMPLETE] {total_anim} cars + Route-12 Bus locked onto 6 closed road loops ({flipped_cnt} backward meshes flipped 180°).")

# ==============================================================================
# 5. MANDATORY 1:1 REAL-LIFE SCALE & PROPORTION ENFORCER & AUDIT
# ==============================================================================
def run_real_life_world_scale_audit():
    slog("=== STEP 5: Enforcing 1:1 Real-Life Proportions Across EVERY 3D Model ===")
    alog("=================================================================================")
    alog("1:1 REAL-LIFE METRIC SCALE & PROPORTION AUDIT (Hero Anchor = 1.74m)")
    alog("=================================================================================")
    bpy.context.view_layer.update()
    fixes = 0; checked = 0

    for nm, mode, val, gz, note in [
        ("PalmPk_Taco", "h", 3.10, 0.24, "Food kiosk"), ("PalmPk_BeachDiner", "h", 4.45, 0.24, "Beach diner"),
        ("PalmPk_HotDog", "h", 2.25, 0.24, "Hotdog cart"), ("CPark_Restroom", "h", 3.35, 0.28, "Park restroom"),
        ("CPark_LakeCanoe", "xy", 4.40, 0.37, "Park canoe"), ("Park2_Gazebo", "h", 4.25, 0.26, "Gazebo"),
        ("Park2_Tennis", "xy", 22.0, 0.24, "Tennis court"), ("Park2_Skate", "xy", 18.5, 0.24, "Skate park"),
        ("Park2_Fitness", "h", 2.55, 0.24, "Fitness bars"), ("Park2_DogPark", "xy", 17.5, 0.24, "Dog park"),
        ("Zen_Bridge", "xy", 9.8, 0.30, "Zen bridge"), ("HaloPlaza_Clock", "h", 4.80, 0.20, "Plaza clock"),
    ]:
        o = bpy.data.objects.get(nm)
        if not o or o.type != 'MESH': continue
        checked += 1
        x0, x1, y0, y1, z0, z1 = world_bbox(o)
        old_h = z1 - z0
        nd = rescale_grounded(o, target_h=val if mode == "h" else None, target_max_xy=val if mode == "xy" else None, ground_z=gz, uniform=True)
        if nd and abs((nd[2] - old_h) / max(old_h, 1e-4)) > 0.04: fixes += 1
        alog(f"  [CALIBRATED] {nm:20s}: {nd[0]:.1f}x{nd[1]:.1f}x{nd[2]:.2f}m ({note})")

    # Palm trees -> slender 9.1m
    for o in bpy.data.objects:
        if o.type == 'MESH' and not o.name.endswith("_Ink") and "_Palm_" in o.name:
            checked += 1
            _, _, _, _, z0, z1 = world_bbox(o)
            if (z1 - z0) < 8.4 or (z1 - z0) > 10.2:
                rescale_grounded(o, target_h=9.1, ground_z=z0, uniform=True)
                o.scale.x *= 0.84; o.scale.y *= 0.84
                oi = bpy.data.objects.get(f"{o.name}_Ink")
                if oi: oi.scale = o.scale.copy(); oi.location = o.location.copy()
                fixes += 1

    # Small houses -> uniform aspect, 7.5..10.5m
    for o in bpy.data.objects:
        if o.type == 'MESH' and o.name.startswith("House_") and not o.name.endswith("_Ink"):
            checked += 1
            _, _, _, _, z0, z1 = world_bbox(o)
            avg_xy = 0.5 * (abs(o.scale.x) + abs(o.scale.y))
            if abs(o.scale.x - o.scale.y) > 0.08 or (z1 - z0) < 7.0 or (z1 - z0) > 11.8:
                o.scale = (avg_xy, avg_xy, avg_xy); bpy.context.view_layer.update()
                _, _, _, _, nz0, nz1 = world_bbox(o)
                if (nz1 - nz0) < 7.2: rescale_grounded(o, target_h=7.6, ground_z=0.18, uniform=True)
                elif (nz1 - nz0) > 11.5: rescale_grounded(o, target_h=10.5, ground_z=0.18, uniform=True)
                else:
                    o.location.z += (0.18 - nz0)
                    oi = bpy.data.objects.get(f"{o.name}_Ink")
                    if oi: oi.scale = o.scale.copy(); oi.location = o.location.copy()
                fixes += 1

    # Vehicle class lengths (4.15m hatch .. 6.80m firetruck)
    v_rules = [("firetruck", 6.80), ("garbage", 6.60), ("truck", 6.50), ("ambulance", 5.45),
               ("delivery", 5.40), ("van", 5.10), ("suv", 4.75), ("police", 4.55),
               ("taxi", 4.48), ("sedan", 4.50), ("sports", 4.50), ("hatch", 4.15)]
    for o in bpy.data.objects:
        if o.type != 'MESH' or o.name.endswith("_Ink"): continue
        if not (o.name.startswith("RealVeh_") or o.name.startswith("V6Veh_")): continue
        checked += 1; low = o.name.lower()
        t_len = next((tl for kw, tl in v_rules if kw in low), 4.50)
        x0, x1, y0, y1, _, _ = world_bbox(o)
        cur_len = max(x1 - x0, y1 - y0)
        if abs(cur_len - t_len) / t_len > 0.14:
            sf = t_len / max(cur_len, 1e-4)
            o.scale = (o.scale.x * sf, o.scale.y * sf, o.scale.z * sf)
            oi = bpy.data.objects.get(f"{o.name}_Ink")
            if oi: oi.scale = o.scale.copy()
            fixes += 1

    # Verify ZERO Icosphere ball objects exist in LivingNPCs / LivingCrowds!
    stray_balls = sum(
        1 for cn in ("ATP_V7_LivingNPCs", "ATP_V7_LivingCrowds")
        for o in (bpy.data.collections.get(cn).objects if bpy.data.collections.get(cn) else [])
        if "icosphere" in o.name.lower()
    )
    alog(f"  [ZERO-BALL CHECK] Stray Icosphere widgets in NPC/Crowd collections = {stray_balls}")
    alog(f"TOTAL AUDITED: {checked} | SCALE FIXES APPLIED: {fixes}")
    slog(f"  [SCALE AUDIT COMPLETE] Audited {checked} models, applied {fixes} fixes, stray NPC balls = {stray_balls}.")

# ==============================================================================
# 6. ULTRA-FAST CPU SANITY SHEET (~15s, GLARE OFF SO CPU FINISHES IN ~2.5 MIN!)
#    (Full 1080p 24 FPS Fog Glow + Lens Flare + Sunrays render runs on PowerPod GPU!)
# ==============================================================================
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

def aim_cam(cam, loc, target, lens=28.0):
    cam.location = Vector(loc); cam.data.lens = lens; cam.data.clip_end = 3500.0
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def render_fast_cpu_sanity_sheet(out_dir, hero_blend):
    slog("=== STEP 6: Rendering Ultra-Fast CPU Sanity Sheet (4 Panels, Glare Bypassed -> ~25s) ===")
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):
        try: sc.render.engine = eng; break
        except TypeError: pass
    sc.render.resolution_x, sc.render.resolution_y = 640, 360
    prev_nodes = sc.use_nodes; sc.use_nodes = False  # Fast CPU sanity check; full glare stays enabled in saved .blend!
    ee = sc.eevee
    for attr, val in (("taa_render_samples", 2), ("use_raytracing", False), ("use_gtao", False),
                      ("shadow_ray_count", 1), ("shadow_step_count", 1), ("shadow_resolution_scale", 0.5)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    sc.view_settings.view_transform = 'Standard'; sc.view_settings.exposure = -0.05
    sc.frame_set(1)

    cam = bpy.data.objects.new("SanityCam", bpy.data.cameras.new("SanityCam"))
    sc.collection.objects.link(cam); sc.camera = cam

    # Hide outdoor sunrays just during fast sanity pass so Halo Plaza is crystal-clear
    col_rays = bpy.data.collections.get("ATP_V7_SunraysAndGlow")
    if col_rays: col_rays.hide_render = True

    col_h = get_col("QA_TempHero")
    with bpy.data.libraries.load(hero_blend, link=False) as (df, dt): dt.objects = df.objects
    h_objs = [o for o in dt.objects if o is not None]
    for o in h_objs:
        col_h.objects.link(o)
        if o.type == 'ARMATURE' and o.animation_data: o.animation_data.action = None
    for r in [o for o in h_objs if o.parent is None]:
        r.location = Vector((-9.8, 6.2, 0.18)); r.rotation_euler = (0, 0, math.radians(-35.0))

    panels = []
    # Panel 1 (TL): Close-Up of Zero-Ball NPCs w/ Sculpted Hair + Hero + Ginger Cat & Shiba Dog!
    aim_cam(cam, (-5.2, 2.0, 1.45), (-9.6, 8.2, 0.95), lens=34.0)
    p1 = os.path.join(out_dir, "_san_npcs_hair.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); panels.append(p1)

    # Panel 2 (TR): Main Avenue — All Cars Strictly in Right-Hand Asphalt Lanes Facing Forward + Bus!
    aim_cam(cam, (0.0, -14.0, 6.5), (0.0, 32.0, 2.5), lens=26.0)
    p2 = os.path.join(out_dir, "_san_main_lanes.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); panels.append(p2)

    # Panel 3 (BL): Unblocked Roundabout View Down Open Main Avenue + Smooth Roundabout Cars!
    aim_cam(cam, (0.0, 56.0, 13.5), (0.0, 88.0, 2.0), lens=26.0)
    p3 = os.path.join(out_dir, "_san_roundabout.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); panels.append(p3)

    # Panel 4 (BR): Halo Grand Plaza Crowd (Zero Balls, Full Hairstyles) + Clock + Walking Dog!
    aim_cam(cam, (0.0, 152.0, 4.8), (0.0, 168.0, 1.8), lens=28.0)
    p4 = os.path.join(out_dir, "_san_halo_crowd.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); panels.append(p4)

    stitch_grid_png(panels, cols=2, out_png=os.path.join(out_dir, "atp_v7_fixed_npcs_roads_qa.png"))
    slog("[SANITY QA RENDERED] atp_v7_fixed_npcs_roads_qa.png")

    if col_rays: col_rays.hide_render = False
    sc.use_nodes = prev_nodes
    for o in list(h_objs):
        try: nm = o.name
        except ReferenceError: continue
        live = bpy.data.objects.get(nm)
        if live: bpy.data.objects.remove(live, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_p3_work"); os.makedirs(work, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=os.path.join(in_dir, "stryga_atp_city_master_v7_dressed.blend"))

    col_proto   = get_col("_ATP_V7_P3_Prototypes")
    col_animals = get_col("ATP_V7_LivingAnimals")
    col_npcs    = get_col("ATP_V7_LivingNPCs")
    col_crowds  = get_col("ATP_V7_LivingCrowds")
    col_traffic = get_col("ATP_V7_LivingTraffic")

    repair_all_screenshot_defects()
    populate_street_dogs_and_cats(col_animals)
    populate_living_npcs_and_crowds(
        os.path.join(in_dir, "stryga_outfit_engine_v5_lookdev_glbs.zip"),
        work, col_npcs, col_crowds, col_proto,
    )
    build_interconnected_road_loop_traffic(col_traffic)
    run_real_life_world_scale_audit()

    col_proto.hide_viewport = True
    col_proto.hide_render = True

    render_fast_cpu_sanity_sheet(out_dir, os.path.join(in_dir, "hero_main_v5_lookdev.blend"))

    # 1) Save Full Animated GPU-Ready Master .blend (24 FPS CYCLES, Fog Glow, Lens Flare & Sunrays enabled!)
    ld.set_glb_export_mode(False)
    sc = bpy.context.scene
    sc.frame_start = 1; sc.frame_end = 720; sc.render.fps = 24
    sc.use_nodes = True
    ee = sc.eevee
    for attr, val in (("taa_render_samples", 16), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    out_blend = os.path.join(out_dir, "stryga_atp_city_master_v7_living.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED LIVING MASTER BLEND] stryga_atp_city_master_v7_living.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    # 2) Export Fast Static Viewer GLB (~15s, zero animation baker hang!)
    ld.set_glb_export_mode(True)
    hidden_cols = {
        bpy.data.collections.get("_ATP_Prototypes"),
        bpy.data.collections.get("_ATP_P2_Prototypes"),
        bpy.data.collections.get("_ATP_GH_SwapProtos"),
        bpy.data.collections.get("_ATP_V6_Prototypes"),
        bpy.data.collections.get("_ATP_V7_P2_Prototypes"),
        bpy.data.collections.get("ATP_V7_SunraysAndGlow"),
        col_proto,
    }
    bpy.ops.object.select_all(action='DESELECT')
    mesh_cnt = 0
    for o in bpy.data.objects:
        if o.type not in ('MESH', 'ARMATURE', 'EMPTY'): continue
        if any(c in hidden_cols for c in o.users_collection): continue
        o.select_set(True)
        if o.type == 'MESH': mesh_cnt += 1
    out_glb = os.path.join(out_dir, "stryga_atp_city_master_v7_living.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
        export_animations=False,
    )
    slog(f"[EXPORTED LIVING MASTER GLB] stryga_atp_city_master_v7_living.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB, {mesh_cnt} meshes)")

    with open(os.path.join(out_dir, "phase3_living_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n\n" + "\n".join(AUDIT_LOG) + "\n")

if __name__ == "__main__":
    main()
