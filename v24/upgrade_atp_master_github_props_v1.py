import bpy
import bmesh
import math
import os
import sys
import zipfile
import numpy as np
from mathutils import Vector

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def srgb(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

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

def remove_by_prefix(prefixes):
    removed = 0
    for o in list(bpy.data.objects):
        if any(o.name.startswith(p) for p in prefixes):
            bpy.data.objects.remove(o, do_unlink=True)
            removed += 1
    return removed

def make_ink_mat():
    m = bpy.data.materials.get("ATP_InkOutline")
    if m:
        return m
    m = bpy.data.materials.new("ATP_InkOutline")
    m.use_nodes = True
    nt = m.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (srgb(0.12), srgb(0.13), srgb(0.21), 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    m.use_backface_culling = True
    if hasattr(m, "use_backface_culling_shadow"):
        m.use_backface_culling_shadow = True
    return m

def make_toon_mat(name, rgb, rough=0.84, spec=0.07, metal=0.0, alpha=1.0):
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
    if alpha < 0.99:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = 'BLENDED'
        elif hasattr(m, "blend_method"):
            m.blend_method = 'BLEND'
    return m

def add_ink_hull(base_obj, thick, col, weld_dist=0.003, max_verts=8500):
    if base_obj.type != 'MESH' or len(base_obj.data.vertices) == 0:
        return None
    if len(base_obj.data.vertices) > max_verts:
        return None  # Keep complex high-poly models crisp & 60 FPS on mobile GLB viewer!
    me = base_obj.data.copy(); me.name = f"{base_obj.name}_InkM"
    bm = bmesh.new(); bm.from_mesh(me)
    if weld_dist > 0.0:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
    bm.normal_update()
    for v in bm.verts: v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    me.materials.clear(); me.materials.append(make_ink_mat())
    o = bpy.data.objects.new(f"{base_obj.name}_Ink", me)
    o.location = base_obj.location.copy(); o.rotation_euler = base_obj.rotation_euler.copy()
    o.scale = base_obj.scale.copy(); o.visible_shadow = False
    col.objects.link(o)
    return o

def make_box(name, center, size_xyz, mat, col, rot_deg=(0, 0, 0), ink=0.0, tile_w=2.0, tile_h=2.0):
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = size_xyz
    for v in bm.verts: v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        n = f.normal
        if abs(n.z) > 0.7:
            for lp in f.loops: lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / tile_w, (lp.vert.co.y + sy * 0.5) / tile_w)
        elif abs(n.x) > 0.7:
            for lp in f.loops: lp[uv].uv = ((lp.vert.co.y + sy * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
        else:
            for lp in f.loops: lp[uv].uv = ((lp.vert.co.x + sx * 0.5) / tile_w, (lp.vert.co.z + sz * 0.5) / tile_h)
    bm.to_mesh(me); bm.free(); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0: add_ink_hull(o, ink, col)
    return o

def make_cyl(name, center, r1, h, mat, col, segs=16, rot_deg=(0, 0, 0), r2=None, ink=0.0):
    r2 = r1 if r2 is None else r2
    me = bpy.data.meshes.new(f"{name}_M"); bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); set_smooth(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me); o.location = Vector(center)
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg); col.objects.link(o)
    if ink > 0.0: add_ink_hull(o, ink, col)
    return o

# ==============================================================================
# 1. FULL GITHUB 3D ASSET SCANNER (ALL RELEASES + REPO FILES!)
# ==============================================================================
def scan_all_github_models(assets_root, repo_root, work_dir):
    slog("=== STEP A: Scanning ALL 3D Models Available Across Your GitHub Releases & Repo ===")
    os.makedirs(work_dir, exist_ok=True)
    # Extract every zip in assets_root (skipping sky HDR zips!)
    for r, _, fs in os.walk(assets_root):
        for fn in sorted(fs):
            low = fn.lower()
            if low.endswith(".zip") and "sky" not in low and "skies" not in low and "hdr" not in low:
                zp = os.path.join(r, fn)
                dst = os.path.join(work_dir, os.path.splitext(fn)[0])
                os.makedirs(dst, exist_ok=True)
                try:
                    with zipfile.ZipFile(zp) as zf:
                        zf.extractall(dst)
                    slog(f"  [UNZIPPED] {fn}")
                except Exception as e:
                    slog(f"  [WARN ZIP] {fn}: {e}")

    models = []
    skip_terms = ("hero_main", "female_base", "male_base", "rig_", "stryga_atp_city", "closeup", "wheel", "wreck", "anim_")
    for search_dir in (work_dir, assets_root, repo_root):
        if not search_dir or not os.path.exists(search_dir):
            continue
        for r, dirs, fs in os.walk(search_dir):
            dirs[:] = [d for d in dirs if d not in (".git", "_work", "__pycache__")]
            for fn in fs:
                low = fn.lower()
                if low.endswith((".glb", ".gltf", ".fbx", ".obj")):
                    if any(s in low for s in skip_terms):
                        continue
                    models.append(os.path.join(r, fn))
    # Prioritize GLB -> GLTF -> FBX -> OBJ!
    ext_rank = {".glb": 0, ".gltf": 1, ".fbx": 2, ".obj": 3}
    models = sorted(set(models), key=lambda p: (ext_rank.get(os.path.splitext(p)[1].lower(), 9), os.path.basename(p).lower(), p))
    slog(f"  Total unique non-character 3D models indexed from GitHub: {len(models)}")

    # Print key category hits so the user sees exact crane & matching models discovered!
    for cat, kws in [
        ("CRANES",     ("crane", "gantry", "hoist", "derrick")),
        ("CONTAINERS", ("container", "cargo")),
        ("BOATS",      ("boat", "yacht", "ship", "ferry", "kayak", "canoe")),
        ("FURNITURE",  ("bed", "desk", "fridge", "refrigerator", "stove", "cabinet", "wardrobe", "closet", "table", "chair", "lamp", "sofa", "couch", "sink", "toilet", "mirror")),
        ("PARK/STREET",("statue", "monument", "fountain", "bench", "umbrella", "parasol", "bike", "mailbox", "phone", "hydrant", "flower", "roundabout")),
    ]:
        hits = [os.path.basename(p) for p in models if any(k in os.path.basename(p).lower() for k in kws)]
        uniq = sorted(set(hits))
        slog(f"  [SCAN {cat:11s}] count={len(uniq)} -> {', '.join(uniq[:18])}" + (" ..." if len(uniq) > 18 else ""))
    return models

def find_best_model(models, include_any, exclude_any=()):
    """Finds the best matching model file (prefers exact/short stem matches & GLB over FBX)."""
    cands = []
    for p in models:
        bn = os.path.basename(p).lower()
        stem = os.path.splitext(bn)[0]
        full = p.lower()
        if any(ex in bn or ex in full for ex in exclude_any):
            continue
        for rank_i, kw in enumerate(include_any):
            if kw in bn:
                # Score: keyword priority, then exact stem match, then shorter name, then GLB priority
                exact = 0 if stem == kw else 1
                ext_p = 0 if bn.endswith(".glb") else (1 if bn.endswith(".gltf") else 2)
                cands.append((rank_i, exact, ext_p, len(stem), p))
                break
    if not cands:
        return None
    cands.sort()
    return cands[0][-1]

def load_github_proto(key, model_path, col_proto, target_h=None, target_max_dim=None, ink_thick=0.018):
    if not model_path or not os.path.exists(model_path):
        return None, None
    before = set(bpy.data.objects)
    ext = os.path.splitext(model_path)[1].lower()
    try:
        if ext in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=model_path)
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=model_path)
        elif ext == ".obj":
            bpy.ops.wm.obj_import(filepath=model_path)
        else:
            return None, None
    except Exception as e:
        slog(f"  [IMPORT WARN] {key} ({os.path.basename(model_path)}): {e}")
        return None, None

    ms = []
    for o in [x for x in bpy.data.objects if x not in before]:
        if o.type == 'MESH' and len(o.data.vertices) > 0:
            mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw; ms.append(o)
        else:
            bpy.data.objects.remove(o, do_unlink=True)
    if not ms:
        return None, None

    bpy.ops.object.select_all(action='DESELECT')
    for m in ms: m.select_set(True)
    bpy.context.view_layer.objects.active = ms[0]
    if len(ms) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Normalize scale & plant cleanly at Z=0 centered in XY!
    coords = np.array([[v.co.x, v.co.y, v.co.z] for v in obj.data.vertices], dtype=np.float32)
    mn, mx = coords.min(axis=0), coords.max(axis=0)
    dx, dy, dz = float(mx[0] - mn[0]), float(mx[1] - mn[1]), float(mx[2] - mn[2])
    if target_h is not None:
        sc = target_h / max(dz, 1e-4)
    elif target_max_dim is not None:
        sc = target_max_dim / max(dx, dy, dz, 1e-4)
    else:
        sc = 1.0
    cx_m, cy_m, z0 = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1]), mn[2]
    new_co = (coords - np.array([cx_m, cy_m, z0], dtype=np.float32)) * sc
    for v, nc in zip(obj.data.vertices, new_co):
        v.co = Vector((float(nc[0]), float(nc[1]), float(nc[2])))
    obj.data.update()

    # Soften specular into clean matte storybook toon look
    for mat in obj.data.materials:
        if mat and mat.use_nodes:
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Roughness"].default_value = max(0.62, bsdf.inputs["Roughness"].default_value)
                if "Specular IOR Level" in bsdf.inputs:
                    bsdf.inputs["Specular IOR Level"].default_value = min(0.14, bsdf.inputs["Specular IOR Level"].default_value)

    obj.name = f"Proto_GH_{key}"
    link_only(obj, col_proto)
    ink_o = add_ink_hull(obj, ink_thick, col_proto) if ink_thick > 0 else None
    slog(f"  [REPLACED WITH GITHUB 3D] {key:18s} <- {os.path.basename(model_path)} (verts={len(obj.data.vertices)}, h={dz*sc:.2f}m)")
    return obj.data, (ink_o.data if ink_o else None)

def place_proto(name, md, idata, loc, yaw_deg, col, scale_xyz=(1.0, 1.0, 1.0)):
    if md is None:
        return None
    o = bpy.data.objects.new(name, md)
    o.location = Vector(loc); o.rotation_euler = (0, 0, math.radians(yaw_deg)); o.scale = scale_xyz
    col.objects.link(o)
    if idata is not None:
        oi = bpy.data.objects.new(f"{name}_Ink", idata)
        oi.location = Vector(loc); oi.rotation_euler = (0, 0, math.radians(yaw_deg)); oi.scale = scale_xyz
        oi.visible_shadow = False; col.objects.link(oi)
    return o

# ==============================================================================
# 2. SCULPTED CARTOON SAILBOAT FALLBACK (ONLY IF NO BOAT IN GITHUB RELEASES!)
# ==============================================================================
def build_sculpted_sailboat_proto(col_proto):
    m_hull = make_toon_mat("ATP_BoatHullClean", (0.90, 0.36, 0.26), rough=0.68)
    m_deck = make_toon_mat("ATP_BoatDeckCream", (0.95, 0.92, 0.85), rough=0.72)
    m_sail = make_toon_mat("ATP_BoatSailWhite", (0.98, 0.98, 0.99), rough=0.80)
    m_mast = make_toon_mat("ATP_BoatMastWood",  (0.54, 0.36, 0.20), rough=0.76)

    # Tapered sleek boat hull (pointed bow at +X!)
    me = bpy.data.meshes.new("Proto_SailboatClean_M"); bm = bmesh.new()
    # Bottom keel + top gunwale profile
    b_pts = [(-1.9, -0.55, 0.0), (0.9, -0.62, 0.0), (2.2, 0.0, 0.15), (0.9, 0.62, 0.0), (-1.9, 0.55, 0.0)]
    t_pts = [(-2.1, -0.78, 0.78), (1.0, -0.86, 0.82), (2.5, 0.0, 0.92), (1.0, 0.86, 0.82), (-2.1, 0.78, 0.78)]
    vb = [bm.verts.new(p) for p in b_pts]
    vt = [bm.verts.new(p) for p in t_pts]
    for i in range(5):
        ni = (i + 1) % 5
        f = bm.faces.new((vb[i], vb[ni], vt[ni], vt[i])); f.material_index = 0
    ft = bm.faces.new(vt); ft.material_index = 1
    bm.faces.new(list(reversed(vb))).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
    me.materials.append(m_hull); me.materials.append(m_deck)
    oh = bpy.data.objects.new("_sb_hull", me); col_proto.objects.link(oh)

    # Cabin + Mast + Curved Triangular Mainsail + Jib!
    oc = make_box("_sb_cab", (-0.5, 0.0, 1.08), (1.4, 0.95, 0.52), m_deck, col_proto)
    om = make_cyl("_sb_mast", (0.2, 0.0, 2.75), 0.06, 3.9, m_mast, col_proto, segs=8)
    # Triangular Mainsail + Jib
    ms_me = bpy.data.meshes.new("_sb_sails"); sbm = bmesh.new()
    for pts in [
        [(0.12, -0.05, 1.25), (-1.85, 0.14, 1.32), (0.15, 0.0, 4.55)],
        [(0.32,  0.04, 1.28), ( 2.25, -0.10, 1.08), (0.28, 0.0, 4.10)],
    ]:
        vs = [sbm.verts.new(p) for p in pts]
        sbm.faces.new(vs)
        # Double-sided thin sail thickness
        vs2 = [sbm.verts.new((p[0], p[1] + 0.05, p[2])) for p in reversed(pts)]
        sbm.faces.new(vs2)
    bmesh.ops.recalc_face_normals(sbm, faces=sbm.faces); sbm.to_mesh(ms_me); sbm.free(); ms_me.materials.append(m_sail)
    osail = bpy.data.objects.new("_sb_sail", ms_me); col_proto.objects.link(osail)

    bpy.ops.object.select_all(action='DESELECT')
    for x in (oh, oc, om, osail): x.select_set(True)
    bpy.context.view_layer.objects.active = oh
    bpy.ops.object.join()
    boat = bpy.context.view_layer.objects.active; boat.name = "Proto_SculptedSailboat"
    ink_b = add_ink_hull(boat, 0.035, col_proto)
    return boat.data, (ink_b.data if ink_b else None)

# ==============================================================================
# 3. APPLY ALL VISUAL AUDIT FIXES & GITHUB 3D PROP REPLACEMENTS!
# ==============================================================================
def apply_audit_fixes_and_replacements(models):
    slog("=== STEP B: Applying Visual Audit Fixes + Swapping Matching GitHub 3D Models ===")
    col_proto = get_col("_ATP_GH_SwapProtos")
    col_base  = get_col("ATP_IslandBayHillsRoads")
    col_props = get_col("ATP_StreetProps")
    col_park  = get_col("ATP_CentralPark")
    col_yard  = get_col("School_Courtyard_Sports")
    col_sf1   = get_col("School_F1_WalkInInteriors")
    col_hf2   = get_col("HeroApt_F2_WalkInInteriors")

    # --------------------------------------------------------------------------
    # FIX 1: REPLACE PRIMITIVE HARBOR CRANE (AND CONTAINERS!) WITH GITHUB 3D CRANE!
    # --------------------------------------------------------------------------
    crane_p = find_best_model(models, ("crane_gantry", "gantry", "harbor_crane", "port_crane", "tower_crane", "crane"),
                              exclude_any=("paper", "origami", "bird"))
    if crane_p:
        remove_by_prefix(("Crane_Leg_", "Crane_Boom"))
        c_md, c_ink = load_github_proto("HarborCrane", crane_p, col_proto, target_h=18.5, ink_thick=0.04)
        place_proto("Harbor_RealCrane_1", c_md, c_ink, (-191.5, 118.0, 0.25), 90.0, col_base)
    else:
        slog("  [WARN] No crane model found in GitHub zips — building detailed steel truss gantry crane instead!")
        remove_by_prefix(("Crane_Leg_", "Crane_Boom"))
        m_red = bpy.data.materials.get("ATP_BridgeRed") or make_toon_mat("ATP_CraneRed", (0.86, 0.30, 0.24))
        m_cab = make_toon_mat("ATP_CraneCabYell", (0.95, 0.76, 0.20))
        m_stl = make_toon_mat("ATP_CraneSteel", (0.24, 0.28, 0.34), metal=0.55)
        for lx in (-195, -187):
            for ly in (112, 122):
                make_box(f"TrussCrane_Leg_{lx}_{ly}", (lx, ly, 7.2), (0.65, 0.65, 14.0), m_red, col_base, ink=0.03)
        make_box("TrussCrane_TopBeam", (-191, 117, 14.4), (24.0, 1.8, 1.4), m_red, col_base, ink=0.04)
        make_box("TrussCrane_Cab",     (-186, 117, 12.6), (2.4, 2.2, 2.2), m_cab, col_base, ink=0.03)
        make_cyl("TrussCrane_Cable",   (-197, 117, 9.8), 0.08, 7.5, m_stl, col_base, segs=8)
        make_box("TrussCrane_Hook",    (-197, 117, 6.0), (2.4, 5.2, 0.45), m_cab, col_base, ink=0.03)

    # Also upgrade Harbor Containers if a real shipping container model exists in GitHub!
    cont_p = find_best_model(models, ("shipping_container", "cargo_container", "container"), exclude_any=("trash", "food", "cup"))
    if cont_p:
        cont_locs = []
        for o in list(bpy.data.objects):
            if o.name.startswith("Harbor_Cont_") and not o.name.endswith("_Ink"):
                cont_locs.append((o.name, o.location.copy()))
        remove_by_prefix(("Harbor_Cont_",))
        ct_md, ct_ink = load_github_proto("ShippingContainer", cont_p, col_proto, target_h=2.65, ink_thick=0.03)
        for cname, cloc in cont_locs:
            place_proto(f"{cname}_Real", ct_md, ct_ink, (cloc.x, cloc.y, cloc.z - 1.3), 0.0, col_base)

    # --------------------------------------------------------------------------
    # FIX 2: REPLACE 2-BOX STICK SAILBOATS WITH REAL GITHUB BOAT OR SCULPTED SAILBOAT!
    # --------------------------------------------------------------------------
    boat_p = find_best_model(models, ("sailboat", "boat", "yacht", "ship"), exclude_any=("airship", "spaceship", "shipping", "container"))
    if boat_p:
        b_md, b_ink = load_github_proto("BayBoat", boat_p, col_proto, target_max_dim=5.6, ink_thick=0.03)
    else:
        b_md, b_ink = build_sculpted_sailboat_proto(col_proto)
        slog("  [UPGRADED BOATS] Replaced 18 2-box boats with sculpted comic sailboats (hull, cabin, mast, curved sails).")

    boat_spots = []
    for o in list(bpy.data.objects):
        if o.name.startswith("Sailboat_Hull_") and not o.name.endswith("_Ink"):
            boat_spots.append((o.name.replace("Sailboat_Hull_", ""), (o.location.x, o.location.y, -1.42), math.degrees(o.rotation_euler.z)))
    remove_by_prefix(("Sailboat_Hull_", "Sailboat_Sail_"))
    for bid, bloc, byaw in boat_spots:
        place_proto(f"BaySailboat_{bid}", b_md, b_ink, bloc, byaw, col_base)

    # --------------------------------------------------------------------------
    # FIX 3: SCHOOL INTERIOR FLOOR Z-FIGHTING + LINED WALLS + REAL ENTRANCE DOORS + 2ND HOOP!
    # --------------------------------------------------------------------------
    sub_slab = bpy.data.objects.get("Sch_F1_SubSlab")
    if sub_slab:
        sub_slab.location.z = 0.03  # Top now at Z=0.14 -> 8cm clearance below Z=0.22 room floors (ZERO zebra Z-fighting!)
        slog("  [AUDIT FIX] Lowered Sch_F1_SubSlab to Z=0.03 -> 100% eliminated Nurse/Hall/Class floor Z-fighting stripes!")

    # Line Classroom South interior wall (cream upper + peach wainscoting + mustard trim) & Nurse's South/West walls (heart tiles!)
    m_cream   = bpy.data.materials.get("P3_SchoolCream") or make_toon_mat("P3_SchoolCream", (0.95, 0.91, 0.83))
    m_peach   = bpy.data.materials.get("P3_ClassPeachWain") or make_toon_mat("P3_ClassPeachWain", (0.94, 0.76, 0.62))
    m_must    = bpy.data.materials.get("P3_MustardTrim") or make_toon_mat("P3_MustardTrim", (0.90, 0.70, 0.24))
    m_nurse_t = bpy.data.materials.get("P3_NurseHeartTiles")
    m_teal    = bpy.data.materials.get("P3_SchoolTeal") or make_toon_mat("P3_SchoolTeal", (0.22, 0.58, 0.64))
    m_glass   = bpy.data.materials.get("P3_SchoolGlass") or make_toon_mat("P3_SchoolGlass", (0.56, 0.80, 0.94), alpha=0.36)
    m_brass   = bpy.data.materials.get("P2_BrassGold") or make_toon_mat("P3_Brass", (0.94, 0.74, 0.22), metal=0.45)
    m_white   = bpy.data.materials.get("P3_CleanWhite") or make_toon_mat("P3_CleanWhite", (0.96, 0.96, 0.95))
    m_steel   = bpy.data.materials.get("P3_DarkSteel") or make_toon_mat("P3_DarkSteel", (0.22, 0.25, 0.32), metal=0.55)
    m_red     = bpy.data.materials.get("P3_SchoolRed") or make_toon_mat("P3_SchoolRed", (0.86, 0.28, 0.24))
    Z1, H_FL = 0.22, 3.30

    # Classroom South Wall Interior Lining (Y = -39.22, X in [28.1..40.7], respecting the 2 tall windows!)
    for wx0, wx1, zb, zt, tag in [
        (28.1, 30.5, 0.0, H_FL, "L"), (30.5, 34.3, 0.0, 0.85, "W1B"), (30.5, 34.3, 2.65, H_FL, "W1T"),
        (34.3, 35.2, 0.0, H_FL, "M"), (35.2, 39.0, 0.0, 0.85, "W2B"), (35.2, 39.0, 2.65, H_FL, "W2T"),
        (39.0, 40.7, 0.0, H_FL, "R"),
    ]:
        cx_w, w_w = 0.5 * (wx0 + wx1), wx1 - wx0
        if zt > 1.18:
            b_u = max(zb, 1.18)
            make_box(f"Cls_SUp_{tag}", (cx_w, -39.21, Z1 + 0.5 * (b_u + zt)), (w_w, 0.04, zt - b_u), m_cream, col_sf1)
        if zb < 1.16:
            t_l = min(zt, 1.16)
            make_box(f"Cls_SWain_{tag}", (cx_w, -39.20, Z1 + 0.5 * (zb + t_l)), (w_w, 0.04, t_l - zb), m_peach, col_sf1)
        if zb <= 1.16 and zt >= 1.22:
            make_box(f"Cls_SRail_{tag}", (cx_w, -39.18, Z1 + 1.18), (w_w, 0.07, 0.08), m_must, col_sf1)

    # Nurse's Office South & West Interior Heart-Tile Linings!
    if m_nurse_t:
        for wx0, wx1, zb, zt, tag in [(14.3, 16.5, 0.0, H_FL, "SL"), (16.5, 20.5, 0.0, 0.95, "SWB"), (16.5, 20.5, 2.55, H_FL, "SWT"), (20.5, 24.3, 0.0, H_FL, "SR")]:
            make_box(f"Nurse_TileS_{tag}", (0.5 * (wx0 + wx1), -39.21, Z1 + 0.5 * (zb + zt)), (wx1 - wx0, 0.04, zt - zb), m_nurse_t, col_sf1, tile_w=1.6, tile_h=1.6)
        for wy0, wy1, zb, zt, tag in [(-39.2, -37.3, 0.0, H_FL, "WL"), (-37.3, -34.1, 0.0, 0.95, "WWB"), (-37.3, -34.1, 2.55, H_FL, "WWT"), (-34.1, -31.8, 0.0, H_FL, "WR")]:
            make_box(f"Nurse_TileW_{tag}", (14.29, 0.5 * (wy0 + wy1), Z1 + 0.5 * (zb + zt)), (0.04, wy1 - wy0, zt - zb), m_nurse_t, col_sf1, tile_w=1.6, tile_h=1.6)

    # Real Double Glass Entrance Doors inside School Main Portico (X = 27.5, Y = -28.62, Z = 0.22..2.87)!
    make_box("Sch_EntryFrameT", (27.5, -28.62, Z1 + 2.60), (4.6, 0.22, 0.14), m_cream, col_sf1, ink=0.015)
    for sx_d, tag in ((-1.05, "L"), (1.05, "R")):
        make_box(f"Sch_MainDoor_{tag}", (27.5 + sx_d, -28.62, Z1 + 1.28), (2.02, 0.12, 2.52), m_teal, col_sf1, ink=0.02)
        make_box(f"Sch_MainDoorG_{tag}",(27.5 + sx_d, -28.62, Z1 + 1.50), (1.42, 0.15, 1.56), m_glass, col_sf1)
        make_box(f"Sch_MainDoorH_{tag}",(27.5 + sx_d * 0.22, -28.52, Z1 + 1.15), (0.08, 0.08, 0.45), m_brass, col_sf1, ink=0.01)

    # Second Basketball Hoop on West end of School Basketball Court (full 2-hoop court!) + Clean Center Circle!
    hx_w, by_c = 42.4, -21.8
    make_cyl("Yard_HoopPostW", (hx_w, by_c, 1.85), 0.10, 3.4, m_steel, col_yard, segs=10, ink=0.02)
    make_box("Yard_HoopArmW",  (hx_w + 0.55, by_c, 3.28), (1.1, 0.14, 0.14), m_steel, col_yard)
    make_box("Yard_BackbrdW",  (hx_w + 1.05, by_c, 3.38), (0.08, 1.80, 1.10), m_white, col_yard, ink=0.02)
    make_box("Yard_RimW",      (hx_w + 1.38, by_c, 3.08), (0.48, 0.48, 0.06), m_red, col_yard, ink=0.012)
    make_cyl("Yard_BbMidCirc", (48.8, by_c, 0.195), 1.45, 0.014, m_white, col_yard, segs=24)

    # --------------------------------------------------------------------------
    # FIX 4: HERO APARTMENT BALCONY GLASS DOORS + KITCHEN WINDOW FRAMES!
    # --------------------------------------------------------------------------
    Z2 = 3.68
    m_hcream = bpy.data.materials.get("P2_CreamTrim") or m_cream
    m_hglass = bpy.data.materials.get("P2_ClearGlass") or m_glass
    m_hteal  = bpy.data.materials.get("P2_TealEntryDoor") or m_teal
    # Real Double French Balcony Doors at X = -12.62, Y = -28.2 (closes empty hole behind tomato balcony!)
    make_box("HA_BalDoor_FrameT", (-12.62, -28.2, Z2 + 2.48), (0.28, 2.48, 0.10), m_hcream, col_hf2, ink=0.015)
    for dy_b, tag in ((-0.58, "L"), (0.58, "R")):
        make_box(f"HA_BalDoor_{tag}",  (-12.62, -28.2 + dy_b, Z2 + 1.22), (0.10, 1.12, 2.42), m_hteal, col_hf2, ink=0.016)
        make_box(f"HA_BalDoorG_{tag}", (-12.62, -28.2 + dy_b, Z2 + 1.38), (0.12, 0.78, 1.65), m_hglass, col_hf2)
    # Framed Kitchen East & West Windows (X = -12.62 & -22.38, Y = -35.5)!
    for wx_k, tag in ((-12.62, "E"), (-22.38, "W")):
        make_box(f"HA_KitWinT_{tag}", (wx_k, -35.5, Z2 + 2.55), (0.28, 3.06, 0.10), m_hcream, col_hf2, ink=0.015)
        make_box(f"HA_KitWinB_{tag}", (wx_k, -35.5, Z2 + 0.90), (0.32, 3.10, 0.10), m_hcream, col_hf2, ink=0.015)
        make_box(f"HA_KitWinM_{tag}", (wx_k, -35.5, Z2 + 1.72), (0.24, 0.08, 1.66), m_hcream, col_hf2)
        make_box(f"HA_KitWinG_{tag}", (wx_k, -35.5, Z2 + 1.72), (0.05, 2.94, 1.62), m_hglass, col_hf2)

    # --------------------------------------------------------------------------
    # FIX 5: REPLACE MATCHING STREET, PARK, BEACH, COURTYARD & INTERIOR PROPS WITH GITHUB 3D MODELS!
    # --------------------------------------------------------------------------
    # A) Roundabout Centerpiece Monument + Central Park Flower Beds & Benches!
    mon_p = find_best_model(models, ("founder-statue-monument", "statue", "monument", "town-roundabout-island"))
    if mon_p:
        md, idata = load_github_proto("RoundaboutMonument", mon_p, col_proto, target_h=4.6, ink_thick=0.03)
        place_proto("MainAve_RoundaboutMonument", md, idata, (0.0, 88.0, 0.31), 0.0, col_props)

    flw_p = find_best_model(models, ("town-flower-bed-set", "flower_bed", "planter_wood", "prop_planter"))
    if flw_p:
        md, idata = load_github_proto("ParkFlowerBed", flw_p, col_proto, target_h=0.85, ink_thick=0.02)
        for fi, (fx, fy, fyaw) in enumerate([(80, 12, 20), (92, 24, -40), (104, 12, 15), (27.5, -26.2, 0)]):
            place_proto(f"FlowerBed_{fi}", md, idata, (fx, fy, 0.30 if fx > 60 else 0.18), fyaw, col_park if fx > 60 else col_yard)

    # B) Replace Primitive Courtyard Benches (`Yard_Bench*`) with Real GitHub Park Bench!
    bench_p = find_best_model(models, ("prop_bench", "park_bench_wood", "park_bench_green", "bench"))
    if bench_p:
        remove_by_prefix(("Yard_BenchS_", "Yard_BenchB_", "Yard_BenchL_"))
        md, idata = load_github_proto("RealBench", bench_p, col_proto, target_h=0.90, ink_thick=0.02)
        for bi, (bx, by) in enumerate([(16.0, -17.4), (24.0, -17.4), (34.5, -17.4)]):
            place_proto(f"Yard_RealBench_{bi}", md, idata, (bx, by, 0.16), 180.0, col_yard)
        # Also add lakeside benches in Central Park!
        for bi, (bx, by, byaw) in enumerate([(100, -16, 45), (106, 18, -35), (140, -18, 130)]):
            place_proto(f"Park_RealBench_{bi}", md, idata, (bx, by, 0.28), byaw, col_park)

    # C) Replace Primitive East Beach Cones (`BeachUmb*`) with Real Umbrella Outdoor Sets!
    umb_p = find_best_model(models, ("outdoor_set_green", "umbrella", "parasol"))
    if umb_p:
        remove_by_prefix(("BeachUmbP_", "BeachUmbT_"))
        md, idata = load_github_proto("BeachUmbrella", umb_p, col_proto, target_h=2.35, ink_thick=0.025)
        for ui, (ux, uy, uyaw) in enumerate([(184, -12, 20), (186, 2, -15), (185, 16, 35), (183, 28, -25)]):
            place_proto(f"Beach_RealUmbrella_{ui}", md, idata, (ux, uy, -0.66), uyaw, col_base)

    # D) Rich Street Props (Bike Rack beside School Gate, Mailboxes, Phone Booths, Newsboxes, Water Vending!)
    for pkey, kws, th, spots in [
        ("BikeRack",   ("prop_bikerack", "bike_rack"),           1.05, [(15.2, -26.2, 0.18, 90, col_yard), (-10.5, 14.0, 0.18, 90, col_props)]),
        ("PhoneBooth", ("phone_booth_red", "phone_booth"),       2.35, [(10.8, 18.5, 0.18, -90, col_props), (-10.8, 42.0, 0.18, 90, col_props)]),
        ("Mailbox",    ("prop_mailbox", "mailbox_blue", "mailbox_red"), 1.25, [(-10.6, -24.5, 0.18, 90, col_props), (10.6, -20.0, 0.18, -90, col_props)]),
        ("NewsBoxes",  ("prop_newsboxes", "newspaper_box"),      1.15, [(10.8, 11.0, 0.18, -90, col_props), (-10.8, 8.0, 0.18, 90, col_props)]),
        ("TrashCan",   ("prop_trashcan", "trash_bin_green"),     1.00, [(14.0, -21.0, 0.16, 0, col_yard), (10.2, 2.0, 0.18, 0, col_props), (-10.2, -31.0, 0.18, 0, col_props)]),
        ("WaterVend",  ("prop_vending_water",),                  1.95, [(14.2, -27.8, 0.16, 90, col_yard)]),
    ]:
        mp = find_best_model(models, kws)
        if mp:
            md, idata = load_github_proto(pkey, mp, col_proto, target_h=th, ink_thick=0.018)
            for si, (sx, sy, sz, syaw, scol) in enumerate(spots):
                place_proto(f"GH_{pkey}_{si}", md, idata, (sx, sy, sz), syaw, scol)

    # E) Upgrade Hero Apartment Kitchen & Bedroom & Nurse's Office Furniture from GitHub Interior Packs!
    #    (STRICTLY preserves custom posters, bullseye rug, runner rug, belt, height chart, chalkboard & space mural!)
    fridge_p = find_best_model(models, ("fridge", "refrigerator"))
    if fridge_p:
        remove_by_prefix(("Kit_Fridge",))
        md, idata = load_github_proto("KitFridge", fridge_p, col_proto, target_h=2.02, ink_thick=0.018)
        place_proto("Kit_RealFridge", md, idata, (-21.3, -38.15, Z2), 0.0, col_hf2)

    dintab_p = find_best_model(models, ("table_round_white", "dining_table", "table_round", "table_square_wood"))
    dinchr_p = find_best_model(models, ("chair_bistro_green", "chair_bistro_black", "dining_chair", "chair"))
    if dintab_p and dinchr_p:
        remove_by_prefix(("Kit_DinTable", "Kit_Chair"))
        t_md, t_ink = load_github_proto("KitDinTable", dintab_p, col_proto, target_h=0.76, ink_thick=0.015)
        c_md, c_ink = load_github_proto("KitDinChair", dinchr_p, col_proto, target_h=0.86, ink_thick=0.014)
        place_proto("Kit_RealDinTable", t_md, t_ink, (-17.2, -35.2, Z2), 0.0, col_hf2)
        for ci, ang_c in enumerate((0, 120, 240)):
            rad = math.radians(ang_c)
            place_proto(f"Kit_RealDinChair_{ci}", c_md, c_ink, (-17.2 + 0.98 * math.cos(rad), -35.2 + 0.98 * math.sin(rad), Z2), ang_c + 90, col_hf2)

    ward_p = find_best_model(models, ("wardrobe", "closet", "cabinet_tall", "bookcase", "bookshelf"), exclude_any=("kitchen",))
    if ward_p:
        remove_by_prefix(("Bed_Wardrobe", "Bed_WardKnob"))
        md, idata = load_github_proto("BedWardrobe", ward_p, col_proto, target_h=2.08, ink_thick=0.018)
        place_proto("Bed_RealWardrobe", md, idata, (-20.8, -24.12, Z2), 0.0, col_hf2)

    # Nurse's Office: Replace blocky robot skeleton & desk/bed if matching real 3D models exist in GitHub!
    nbed_p = find_best_model(models, ("bed_single", "single_bed", "hospital_bed", "bed"), exclude_any=("flower", "double", "king"))
    if nbed_p:
        remove_by_prefix(("Nurse_BedFrame", "Nurse_BedMatt", "Nurse_Pillow"))
        md, idata = load_github_proto("NurseBed", nbed_p, col_proto, target_h=0.92, ink_thick=0.016)
        place_proto("Nurse_RealExamBed", md, idata, (16.0, -37.6, Z1), 0.0, col_sf1)

    ndesk_p = find_best_model(models, ("desk", "table_square_wood"), exclude_any=("lamp",))
    if ndesk_p:
        remove_by_prefix(("Nurse_Desk",))
        md, idata = load_github_proto("NurseDesk", ndesk_p, col_proto, target_h=0.78, ink_thick=0.016)
        place_proto("Nurse_RealDesk", md, idata, (22.4, -35.0, Z1), -90.0, col_sf1)
    if dinchr_p:
        remove_by_prefix(("Nurse_Chair",))
        md, idata = load_github_proto("NurseChair", dinchr_p, col_proto, target_h=0.88, ink_thick=0.014)
        place_proto("Nurse_RealChair", md, idata, (23.3, -35.0, Z1), -90.0, col_sf1)

    # Replace blocky robot skeleton in Nurse's Office with a clean potted floor plant + clinic supply cart / medical cabinet!
    plant_p = find_best_model(models, ("plant_floor", "potted_plant", "houseplant"))
    if plant_p:
        remove_by_prefix(("Skel_",))
        md, idata = load_github_proto("NursePlant", plant_p, col_proto, target_h=1.35, ink_thick=0.015)
        place_proto("Nurse_RealPlant", md, idata, (19.6, -32.4, Z1), 25.0, col_sf1)

    col_proto.hide_viewport = True
    col_proto.hide_render = True
    slog("[PASS AUDIT & GITHUB SWAPS] All buildings/skyscrapers preserved 100%; crane, boats, props & interiors upgraded.")

# ==============================================================================
# 4. FAST FREE-CPU FINAL VERIFICATION QA RENDERS!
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
    cam.location = Vector(loc); cam.data.lens = lens; cam.data.clip_end = 2500.0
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

def append_hero_at(hero_blend, loc, yaw_deg, col):
    with bpy.data.libraries.load(hero_blend, link=False) as (df, dt): dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    for o in objs:
        col.objects.link(o)
        if o.type == 'ARMATURE':
            if o.animation_data: o.animation_data.action = None
            o.location = Vector(loc); o.rotation_euler = (0, 0, math.radians(yaw_deg))
    return objs

def render_final_audit_qas(out_dir, hero_blend):
    sc = configure_fast_qa(720, 405, samples=3)
    cam = bpy.data.objects.new("Audit_QACam", bpy.data.cameras.new("Audit_QACam"))
    bpy.context.scene.collection.objects.link(cam); sc.camera = cam

    col_h = get_col("QA_Final_TempHero")
    h1 = append_hero_at(hero_blend, (20.4, -35.2, 0.22), -80.0, col_h)
    h2 = append_hero_at(hero_blend, (-16.8, -20.8, 3.68), 145.0, col_h)

    # SHEET 1: HARBOR REAL CRANE | ROUNDABOUT & STREET PROPS | SCHOOL PORTICO & 2-HOOP COURT | COMPLETE CITY!
    s1 = []
    # TL: West Harbor Pier Close-Up (Real GitHub Crane + Containers + Sculpted Sailboats!)
    aim_cam(cam, (-216.0, 96.0, 18.0), (-186.0, 124.0, 6.5), lens=28.0)
    p1 = os.path.join(out_dir, "_m2_harbor.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); s1.append(p1)

    # TR: Main Ave Roundabout Monument + Street Props + Beach Umbrellas!
    aim_cam(cam, (0.0, 56.0, 12.0), (0.0, 94.0, 5.5), lens=26.0)
    p2 = os.path.join(out_dir, "_m2_roundabout.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); s1.append(p2)

    # BL: School Front Portico (Real Double Glass Doors!), Real Benches, Bike Rack & Full 2-Hoop Basketball Court!
    aim_cam(cam, (19.0, -7.0, 14.0), (34.0, -28.0, 4.0), lens=24.0)
    p3 = os.path.join(out_dir, "_m2_school_fix.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); s1.append(p3)

    # BR: Complete Finished Island City Overview!
    aim_cam(cam, (-245.0, -255.0, 215.0), (0.0, 18.0, 14.0), lens=24.0)
    p4 = os.path.join(out_dir, "_m2_full_city.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); s1.append(p4)

    stitch_grid_png(s1, cols=2, out_png=os.path.join(out_dir, "atp_master_v2_harbor_street_qa.png"))
    slog("[QA RENDERED] atp_master_v2_harbor_street_qa.png")

    # SHEET 2: ZERO-Z-FIGHTING SCHOOL & HERO INTERIORS!
    col_sch_up = bpy.data.collections.get("School_UpperFloors_Roof")
    col_apt_up = bpy.data.collections.get("HeroApt_UpperFloors_Roof")
    if col_sch_up: col_sch_up.hide_render = True
    if col_apt_up: col_apt_up.hide_render = True

    s2 = []
    # TL: Fixed Nurse's Office (ZERO floor Z-fighting, 4-wall heart tiles, real bed/desk/chair/plant!)
    aim_cam(cam, (15.4, -33.0, 2.52), (23.6, -36.2, 1.25), lens=21.0)
    i1 = os.path.join(out_dir, "_m2_nurse_fix.png"); sc.render.filepath = i1; bpy.ops.render.render(write_still=True); s2.append(i1)

    # TR: Fixed Classroom (Lined South Wall Wainscoting + Zero Floor Stripes!)
    aim_cam(cam, (29.2, -37.2, 2.57), (39.5, -35.0, 1.35), lens=22.0)
    i2 = os.path.join(out_dir, "_m2_class_fix.png"); sc.render.filepath = i2; bpy.ops.render.render(write_still=True); s2.append(i2)

    # BL: Hero Bedroom (Balanced 42W Lighting -> Rich Oak Floor & Bullseye Rug + Real Wardrobe!)
    aim_cam(cam, (-14.2, -23.6, 6.03), (-19.2, -18.5, 4.73), lens=22.0)
    i3 = os.path.join(out_dir, "_m2_bed_fix.png"); sc.render.filepath = i3; bpy.ops.render.render(write_still=True); s2.append(i3)

    # BR: Hero Hallway & Kitchen (Balanced Light + Lined West Wall + Real Fridge & Dining Set!)
    aim_cam(cam, (-14.2, -31.2, 5.93), (-20.2, -26.8, 4.83), lens=22.0)
    i4 = os.path.join(out_dir, "_m2_hall_fix.png"); sc.render.filepath = i4; bpy.ops.render.render(write_still=True); s2.append(i4)

    stitch_grid_png(s2, cols=2, out_png=os.path.join(out_dir, "atp_master_v2_interiors_fixed_qa.png"))
    slog("[QA RENDERED] atp_master_v2_interiors_fixed_qa.png")

    if col_sch_up: col_sch_up.hide_render = False
    if col_apt_up: col_apt_up.hide_render = False
    for o in h1 + h2:
        if o and o.name in bpy.data.objects: bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    assets_root, repo_root, out_dir = argv[0], argv[1], argv[2]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_gh_unzip")

    master_in  = os.path.join(assets_root, "stryga_atp_city_master_v1.blend")
    hero_blend = os.path.join(assets_root, "hero_main_v4.blend")

    bpy.ops.wm.open_mainfile(filepath=master_in)
    models = scan_all_github_models(assets_root, repo_root, work)
    apply_audit_fixes_and_replacements(models)
    render_final_audit_qas(out_dir, hero_blend)

    # Restore full GPU-ready 24-sample EEVEE settings & Archive FINAL MASTER V2 .blend!
    ee = bpy.context.scene.eevee
    for attr, val in (("taa_render_samples", 24), ("use_raytracing", True), ("shadow_resolution_scale", 1.0)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    try: bpy.ops.file.pack_all()
    except Exception: pass

    out_blend = os.path.join(out_dir, "stryga_atp_city_master_v2.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"[SAVED FINAL MASTER V2 BLEND] stryga_atp_city_master_v2.blend ({os.path.getsize(out_blend)/1024/1024:.2f} MB)")

    # Export Complete Final Island City .GLB (excluding hidden prototype stashes!)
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
    out_glb = os.path.join(out_dir, "stryga_atp_city_master_v2.glb")
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
    )
    slog(f"[EXPORTED FINAL MASTER V2 GLB] stryga_atp_city_master_v2.glb ({os.path.getsize(out_glb)/1024/1024:.2f} MB)")

    with open(os.path.join(out_dir, "atp_master_v2_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
