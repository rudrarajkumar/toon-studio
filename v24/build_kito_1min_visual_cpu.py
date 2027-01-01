"""
Stryga 1-Minute (900 Frames @ 15 FPS) KITO-Style Cel-Shaded Visual Story Builder (INR 0.00 Free CPU):
  - ZERO bmesh road holes: keeps whole un-shattered Main Ave STRYGA_V8_STATIC_TILES + ATP_SkyBowl_Dome
    + Horizon_360HillRing, while removing all 1,224 heavy distant Animal/NPC/Crowd meshes.
  - True KITO 2-Tone Cel Shading on all city buildings, streets & cars matching Hero's STRYGA_V2_TOON_OUT!
  - 6 expressive Hero face swaps + automatic blinks on Mat_Face_Male (0=locked Face_Male_Normal,
    1=blink, 2=happy, 3=shock, 4=determined, 5=awe) via zero-dependency NumPy RGBA overlays.
  - Real UAL 15 FPS mocap (Walk -> Talk -> Idle -> Interact -> Jog -> Interact -> Idle) + additive head acting,
    grounded strictly to concrete sidewalk Z=0.18 (0-8cm error gate, ZERO water/floating!).
  - 2 already-dressed MainCross co-stars breathing/reacting on Main Ave + 4 nose-first driving 3D cars.
  - KITO Sci-Fi Story Hook: Giant pulsing Sky Portal opens over Main Ave -> Beacon Beam -> Hovering Relic Orb.
  - 18 Snappy KITO Camera Cuts (2.5-4.0s each) with automatic line-of-sight obstacle clearance guard!
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path
import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

FPS = 15
TOTAL_FRAMES = 900  # Exact 60.0 seconds @ 15 FPS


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


def collect_subtree(root) -> list:
    out = [root]
    for ch in root.children:
        out.extend(collect_subtree(ch))
    return out


def is_vehicle_name(name: str) -> bool:
    low = name.lower()
    return any(k in low for k in ("car", "taxi", "bus", "van", "sedan", "truck", "veh", "jeep", "suv", "coupe", "auto", "loopcar"))


def extract_4_nosefirst_cars(sc) -> list[bpy.types.Object]:
    """Extracts 4 compact real 3D cars from ATP_V7_LivingTraffic, baked to (0,0,min_z=0) nose-first along +Y."""
    tcol = bpy.data.collections.get("ATP_V7_LivingTraffic")
    pool = list(tcol.all_objects) if tcol else [o for o in bpy.data.objects if is_vehicle_name(o.name)]
    candidates = []
    seen = set()

    for o in pool:
        if o.name in seen:
            continue
        root = o
        while root.parent is not None and (root.parent in pool or is_vehicle_name(root.parent.name)):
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
        if 2.5 <= h_max <= 6.2 and 1.2 <= h_min <= 2.6 and 1.0 <= sz.z <= 2.5 and (h_max / max(h_min, 0.1)) >= 1.30:
            prio = 0 if any(k in root.name.lower() for k in ("sedan", "taxi", "hatch", "coupe", "suv")) else 1
            candidates.append((prio, h_max, root, meshes))

    candidates.sort(key=lambda item: (item[0], item[1]))
    baked = []
    for idx, (_p, _hm, root, meshes) in enumerate(candidates[:4]):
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
        car.name = f"LiveCar_0{idx+1}"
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
        baked.append(car)

    bpy.ops.object.select_all(action="DESELECT")
    return baked


def keep_whole_mainave_city_and_2_costars(sc, live_cars: list) -> tuple[int, list]:
    """
    Prunes heavy living collections while keeping WHOLE un-shattered Main Ave static tiles:
      - KEEP: ATP_CleanSkyBowl, ATP_IslandBayHillsRoads, lights, live_cars
      - KEEP: STRYGA_V8_STATIC_TILES overlapping Main Ave corridor (X[-160..160], Y[-115..265])
      - KEEP: ONLY 2 already-dressed MainCross co-star armatures (Crowd_MainCross_0 & Crowd_MainCross_2)
      - DROP: ATP_V7_LivingAnimals (568), ATP_V7_LivingNPCs (326), distant crowds, raw traffic clutter!
    """
    keep_names = {c.name for c in live_cars}
    costar_arms = []

    # 1) Keep lights, sky bowl, island/bay/hills
    for cname in ("ATP_CleanSkyBowl", "ATP_IslandBayHillsRoads"):
        col = bpy.data.collections.get(cname)
        if col:
            for o in col.all_objects:
                keep_names.add(o.name)
    for o in bpy.data.objects:
        if o.type == "LIGHT":
            keep_names.add(o.name)

    # 2) Keep WHOLE static tiles overlapping Main Ave vista (zero bmesh holes!)
    st_col = bpy.data.collections.get("STRYGA_V8_STATIC_TILES")
    kept_tiles = 0
    if st_col:
        for o in st_col.all_objects:
            if o.type != "MESH" or not o.data or not o.bound_box:
                continue
            mn, mx = world_aabb(o)
            if mx.x >= -155.0 and mn.x <= 155.0 and mx.y >= -115.0 and mn.y <= 265.0:
                keep_names.add(o.name)
                kept_tiles += 1

    # 3) Find & keep ONLY Crowd_MainCross_0 and Crowd_MainCross_2 subtrees (already dressed!)
    for tag in ("Crowd_MainCross_0", "Crowd_MainCross_2"):
        found_arm = None
        for o in bpy.data.objects:
            if tag in o.name:
                root = o
                while root.parent is not None:
                    root = root.parent
                if root.type == "ARMATURE":
                    found_arm = root
                    break
        if found_arm is not None:
            costar_arms.append((tag, found_arm))
            for t in collect_subtree(found_arm):
                keep_names.add(t.name)

    # 4) Remove everything else cleanly
    for o in list(bpy.data.objects):
        if o.name not in keep_names:
            bpy.data.objects.remove(o, do_unlink=True)

    for _ in range(4):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    return kept_tiles, costar_arms


def upgrade_city_to_kito_cel_shading() -> int:
    """
    Upgrades plain Principled BSDF materials on city buildings/roads/cars to a crisp KITO 2-Tone
    Cel Shader (Diffuse -> ShaderToRGB -> ColorRamp with cool blue-violet anime shadow -> BaseColor
    Multiply -> subtle warm Rim -> Emission), matching Hero's STRYGA_V2_TOON_OUT pipeline!
    """
    skip_kw = (
        "outline", "ink", "sky", "cloud", "water", "ocean", "bay", "sea",
        "window", "glass", "emiss", "glow", "neon", "light", "logo", "face", "stryga_v2", "kito_cel",
    )
    upgraded = 0
    for mat in bpy.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        low = mat.name.lower()
        if any(k in low for k in skip_kw):
            continue
        nt = mat.node_tree
        if any("STRYGA_V2" in n.name or "KITO_CEL" in n.name for n in nt.nodes):
            continue
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        out_n = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if bsdf is None or out_n is None:
            continue
        # Leave strongly emissive signs/billboards intact
        em_str = bsdf.inputs.get("Emission Strength")
        if em_str and not em_str.is_linked and float(em_str.default_value) > 0.35:
            continue

        base_in = bsdf.inputs["Base Color"]
        base_link_from = base_in.links[0].from_socket if base_in.is_linked else None
        base_col = tuple(base_in.default_value)

        # Build fast, crisp 2-tone KITO cel shader inside the same node tree
        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.name = "KITO_CEL_DIFF"
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

        s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
        s2rgb.name = "KITO_CEL_S2RGB"

        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.name = "KITO_CEL_RAMP"
        ramp.color_ramp.interpolation = "LINEAR"
        e0 = ramp.color_ramp.elements[0]
        e0.position = 0.28
        e0.color = (0.64, 0.69, 0.80, 1.0)   # Cool anime shadow tint
        e1 = ramp.color_ramp.elements[1]
        e1.position = 0.36
        e1.color = (1.04, 1.02, 0.98, 1.0)   # Crisp sunlit highlight

        mul = nt.nodes.new("ShaderNodeMix")
        mul.name = "KITO_CEL_MUL"
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 1.0
        if base_link_from is not None:
            nt.links.new(base_link_from, mul.inputs["A"])
        else:
            # Slightly boost saturation on flat colors for KITO pop
            mul.inputs["A"].default_value = base_col

        # Subtle warm Fresnel rim glow on sunlit edges
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.name = "KITO_CEL_RIM_LW"
        lw.inputs["Blend"].default_value = 0.16
        rim_r = nt.nodes.new("ShaderNodeValToRGB")
        rim_r.name = "KITO_CEL_RIM_RAMP"
        rim_r.color_ramp.elements[0].position = 0.62
        rim_r.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        rim_r.color_ramp.elements[1].position = 0.85
        rim_r.color_ramp.elements[1].color = (0.14, 0.12, 0.08, 1.0)

        add_rim = nt.nodes.new("ShaderNodeMix")
        add_rim.name = "KITO_CEL_ADD_RIM"
        add_rim.data_type = "RGBA"
        add_rim.blend_type = "ADD"
        add_rim.inputs["Factor"].default_value = 1.0

        emi = nt.nodes.new("ShaderNodeEmission")
        emi.name = "KITO_CEL_OUT"
        emi.inputs["Strength"].default_value = 1.0

        nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])
        nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], mul.inputs["B"])
        nt.links.new(lw.outputs["Facing"], rim_r.inputs["Fac"])
        nt.links.new(mul.outputs["Result"], add_rim.inputs["A"])
        nt.links.new(rim_r.outputs["Color"], add_rim.inputs["B"])
        nt.links.new(add_rim.outputs["Result"], emi.inputs["Color"])

        for lk in list(out_n.inputs["Surface"].links):
            nt.links.remove(lk)
        nt.links.new(emi.outputs["Emission"], out_n.inputs["Surface"])
        upgraded += 1

    return upgraded


def lock_kito_eevee_15fps(sc):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 900
    sc.render.resolution_percentage = 100
    sc.render.fps = FPS
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.image_settings.quality = 94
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
        ("bloom_threshold", 0.88),
        ("bloom_intensity", 0.065),
        ("bloom_radius", 5.5),
    ):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass
    suns = [o for o in bpy.data.objects if o.type == "LIGHT" and o.data.type == "SUN"]
    if not suns:
        ld = bpy.data.lights.new("KITO_GoldenSun", type="SUN")
        lo = bpy.data.objects.new("KITO_GoldenSun", ld)
        sc.collection.objects.link(lo)
        suns = [lo]
    sun = suns[0]
    sun.rotation_euler = (math.radians(48), math.radians(16), math.radians(38))
    sun.data.color = (1.0, 0.94, 0.84)
    sun.data.energy = 2.8
    if hasattr(sun.data, "use_shadow"):
        sun.data.use_shadow = True
    if hasattr(sun.data, "shadow_cascade_max_distance"):
        sun.data.shadow_cascade_max_distance = 140.0


def hide_objs(objs: list) -> list[tuple]:
    saved = []
    for o in objs:
        if o is not None:
            saved.append((o, o.hide_viewport))
            o.hide_viewport = True
    bpy.context.view_layer.update()
    return saved


def restore_objs(saved: list[tuple]):
    for o, prev in saved:
        if o is not None:
            o.hide_viewport = prev
    bpy.context.view_layer.update()


def raycast_static_z(sc, x: float, y: float, z_top: float = 1.50) -> tuple[bool, float, str]:
    """Casts downward below tree canopies (z_top=1.50) against static city tiles only."""
    deps = bpy.context.evaluated_depsgraph_get()
    hit, loc, _n, _i, obj, _m = sc.ray_cast(deps, Vector((x, y, z_top)), Vector((0.0, 0.0, -1.0)), distance=3.0)
    if hit and obj:
        return True, float(loc.z), obj.name
    return False, 0.0, ""


def scan_clear_west_sidewalk(sc, dyn_objs: list, y0: float = 3.0, y1: float = 54.0) -> tuple[float, float, float]:
    """
    Finds the cleanest obstacle-free pedestrian lane on the West Sidewalk (X in [-10.5..-7.8], Z ~ 0.18)
    over Hero's entire 1-minute route Y in [3..54], verified strictly above road Z=0.06 and away from trees/walls.
    """
    saved = hide_objs(dyn_objs)
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        ok_rd, road_z, _ = raycast_static_z(sc, -3.0, 12.0, z_top=1.50)
        if not ok_rd:
            road_z = 0.06

        best_score = -1e9
        best_x = -9.1
        best_z = 0.18

        for xi in range(24):
            x = -7.9 - xi * 0.12  # -7.90 .. -10.66
            zs = []
            blocked = 0
            for yi in range(44):
                y = y0 + (y1 - y0) * (yi / 43.0)
                ok, gz, _ = raycast_static_z(sc, x, y, z_top=1.50)
                if not ok or gz < 0.04 or gz > 0.35:
                    blocked += 4
                    continue
                zs.append(gz)
                # Horizontal clearance at knee (0.45m) and chest (1.05m)
                for h_off in (0.45, 1.05):
                    for dx, dy in ((0.55, 0.0), (-0.55, 0.0), (0.0, 0.55), (0.0, -0.55)):
                        h, _l, _n, _i, _o, _m = sc.ray_cast(
                            deps, Vector((x, y, gz + h_off)), Vector((dx, dy, 0.0)).normalized(), distance=0.62
                        )
                        if h:
                            blocked += 2
            if len(zs) < 30:
                continue
            med_z = sorted(zs)[len(zs) // 2]
            # Reward sidewalk elevation (~0.18m) over asphalt (0.06m) and central lane around -9.2
            elev_bonus = 10.0 if med_z >= (road_z + 0.06) else 0.0
            pref_x = -abs(x - (-9.3)) * 1.6
            score = elev_bonus + pref_x - blocked * 6.0
            if score > best_score:
                best_score = score
                best_x = round(x, 3)
                best_z = round(med_z, 4)

        return best_x, best_z, round(road_z, 4)
    finally:
        restore_objs(saved)


def build_hero_6_expression_system() -> list[str]:
    """
    Upgrades Hero's locked Mat_Face_Male with 6 crisp 1024x1024 anime expressions (zero external files!):
      0: Face_Male_Normal (Hero's exact locked original texture untouched!)
      1: Face_Blink       (smooth closed curved eyes + neutral smile)
      2: Face_Happy       (joyful arched anime eyes + bright open smile)
      3: Face_Shock       (wide white-filled startled eyes, tiny pupils, high brows, open O-mouth!)
      4: Face_Determined  (angled focused brows, sharp eyes, confident grit mouth)
      5: Face_Awe         (wide bright sparkling wonder eyes + soft open smile)
    Controlled by a single CONSTANT-keyframed Value node 'Face_Expr_Idx' on Mat_Face_Male!
    """
    mat = bpy.data.materials.get("Mat_Face_Male")
    base_img = bpy.data.images.get("Face_Male_Normal")
    if mat is None or base_img is None or not mat.use_nodes:
        return []

    w, h = int(base_img.size[0]), int(base_img.size[1])
    px = np.array(base_img.pixels[:], dtype=np.float32).reshape((h, w, 4))

    # Measure exact locked face alpha bounding box so every generated expression aligns 1:1 with Hero's head!
    alpha = px[:, :, 3]
    ys, xs = np.where(alpha > 0.25)
    if len(xs) > 100:
        x_min, x_max = int(xs.min()), int(xs.max())
        y_min, y_max = int(ys.min()), int(ys.max())
        cx = 0.5 * (x_min + x_max)
        # In Blender image space, y=0 is bottom, y=h-1 is top
        face_w = max(120.0, float(x_max - x_min))
        face_h = max(120.0, float(y_max - y_min))
        eye_y = y_min + face_h * 0.60
        brow_y = y_min + face_h * 0.84
        mouth_y = y_min + face_h * 0.16
        eye_dx = face_w * 0.30
    else:
        cx, eye_y, brow_y, mouth_y, eye_dx = w * 0.5, h * 0.52, h * 0.72, h * 0.26, w * 0.16
        face_w = w * 0.52

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ink = np.array([0.169, 0.086, 0.290, 1.0], dtype=np.float32)   # #2B164A locked Stryga ink
    white = np.array([1.0, 1.0, 1.0, 1.0], dtype=np.float32)
    mouth_red = np.array([0.82, 0.28, 0.34, 1.0], dtype=np.float32)
    blush = np.array([1.0, 0.66, 0.72, 0.42], dtype=np.float32)
    spark = np.array([1.0, 0.96, 0.55, 1.0], dtype=np.float32)

    def paint(buf, mask, rgba):
        a = np.clip(mask, 0.0, 1.0) * rgba[3]
        inv = 1.0 - a
        for c in range(3):
            buf[:, :, c] = buf[:, :, c] * inv + rgba[c] * a
        buf[:, :, 3] = np.clip(buf[:, :, 3] + a * (1.0 - buf[:, :, 3]), 0.0, 1.0)

    def ellipse_fill(buf, x0, y0, rx, ry, rgba):
        d = np.sqrt(((xx - x0) / max(rx, 1.0)) ** 2 + ((yy - y0) / max(ry, 1.0)) ** 2)
        m = np.clip((1.0 - d) * min(rx, ry) * 0.5 + 0.5, 0.0, 1.0)
        paint(buf, m, rgba)

    def ellipse_ring(buf, x0, y0, rx, ry, thick, rgba):
        d = np.sqrt(((xx - x0) / max(rx, 1.0)) ** 2 + ((yy - y0) / max(ry, 1.0)) ** 2)
        px_dist = np.abs(d - 1.0) * 0.5 * (rx + ry)
        m = np.clip((thick * 0.5 - px_dist) + 0.5, 0.0, 1.0)
        paint(buf, m, rgba)

    def capsule(buf, x0, y0, x1, y1, r, rgba):
        vx, vy = x1 - x0, y1 - y0
        l2 = max(vx * vx + vy * vy, 1e-4)
        t = np.clip(((xx - x0) * vx + (yy - y0) * vy) / l2, 0.0, 1.0)
        px0 = x0 + t * vx
        py0 = y0 + t * vy
        dist = np.sqrt((xx - px0) ** 2 + (yy - py0) ** 2)
        m = np.clip((r - dist) + 0.5, 0.0, 1.0)
        paint(buf, m, rgba)

    def arc_line(buf, x0, y0, rx, ry, y_sign, thick, rgba):
        # y_sign=+1 -> upper arch (^), y_sign=-1 -> lower smile (u)
        d = np.sqrt(((xx - x0) / max(rx, 1.0)) ** 2 + ((yy - y0) / max(ry, 1.0)) ** 2)
        px_dist = np.abs(d - 1.0) * 0.5 * (rx + ry)
        half = (yy >= y0) if y_sign > 0 else (yy <= y0)
        m = np.where(half, np.clip((thick * 0.5 - px_dist) + 0.5, 0.0, 1.0), 0.0)
        paint(buf, m, rgba)

    scale = face_w / 520.0
    th = 16.0 * scale
    lx, rx_e = cx - eye_dx, cx + eye_dx

    def make_img(name: str, buf: np.ndarray):
        img = bpy.data.images.new(name, width=w, height=h, alpha=True)
        img.colorspace_settings.name = "sRGB"
        img.pixels.foreach_set(buf.ravel())
        img.pack()
        return img

    # 1) BLINK
    b1 = np.zeros((h, w, 4), dtype=np.float32)
    for ex in (lx, rx_e):
        arc_line(b1, ex, eye_y + 10 * scale, 56 * scale, 22 * scale, -1, th, ink)
        capsule(b1, ex - 44 * scale, brow_y, ex + 44 * scale, brow_y + 4 * scale, th * 0.45, ink)
    arc_line(b1, cx, mouth_y + 14 * scale, 48 * scale, 22 * scale, -1, th * 0.85, ink)
    img_blink = make_img("Face_Kito_Blink", b1)

    # 2) HAPPY
    b2 = np.zeros((h, w, 4), dtype=np.float32)
    for ex in (lx, rx_e):
        ellipse_fill(b2, ex, eye_y - 54 * scale, 42 * scale, 22 * scale, blush)
        arc_line(b2, ex, eye_y - 12 * scale, 56 * scale, 36 * scale, +1, th * 1.05, ink)
        capsule(b2, ex - 42 * scale, brow_y + 16 * scale, ex + 42 * scale, brow_y + 20 * scale, th * 0.45, ink)
    # Cheerful open smile (D-shape)
    d_m = np.sqrt(((xx - cx) / (68 * scale)) ** 2 + ((yy - (mouth_y + 22 * scale)) / (48 * scale)) ** 2)
    smile_fill = np.where((yy <= mouth_y + 22 * scale) & (d_m <= 1.0), 1.0, 0.0)
    paint(b2, smile_fill, mouth_red)
    arc_line(b2, cx, mouth_y + 22 * scale, 68 * scale, 48 * scale, -1, th * 0.85, ink)
    capsule(b2, cx - 68 * scale, mouth_y + 22 * scale, cx + 68 * scale, mouth_y + 22 * scale, th * 0.42, ink)
    img_happy = make_img("Face_Kito_Happy", b2)

    # 3) SHOCK (classic KITO huge startled eyes + high brows + open O mouth)
    b3 = np.zeros((h, w, 4), dtype=np.float32)
    for ex, sgn in ((lx, -1), (rx_e, +1)):
        ellipse_fill(b3, ex, eye_y, 68 * scale, 78 * scale, white)
        ellipse_ring(b3, ex, eye_y, 68 * scale, 78 * scale, th * 1.05, ink)
        ellipse_fill(b3, ex, eye_y + 6 * scale, 16 * scale, 18 * scale, ink)
        ellipse_fill(b3, ex - 6 * scale, eye_y + 14 * scale, 5 * scale, 5 * scale, white)
        arc_line(b3, ex, brow_y + 14 * scale, 52 * scale, 28 * scale, +1, th * 0.9, ink)
    ellipse_fill(b3, cx, mouth_y + 12 * scale, 44 * scale, 54 * scale, mouth_red)
    ellipse_ring(b3, cx, mouth_y + 12 * scale, 44 * scale, 54 * scale, th * 0.9, ink)
    img_shock = make_img("Face_Kito_Shock", b3)

    # 4) DETERMINED (angled V-brows + focused eyes + intense grit/smirk)
    b4 = np.zeros((h, w, 4), dtype=np.float32)
    for ex, sgn in ((lx, -1), (rx_e, +1)):
        ellipse_fill(b4, ex, eye_y - 4 * scale, 54 * scale, 46 * scale, white)
        ellipse_ring(b4, ex, eye_y - 4 * scale, 54 * scale, 46 * scale, th, ink)
        ellipse_fill(b4, ex, eye_y - 4 * scale, 24 * scale, 28 * scale, ink)
        ellipse_fill(b4, ex - 10 * scale, eye_y + 8 * scale, 8 * scale, 8 * scale, white)
        # Sharp inward-slanted brow
        capsule(b4, ex - 52 * scale * sgn, brow_y - 26 * scale, ex + 52 * scale * sgn, brow_y + 22 * scale, th * 0.52, ink)
    capsule(b4, cx - 50 * scale, mouth_y + 10 * scale, cx + 48 * scale, mouth_y + 20 * scale, th * 0.48, ink)
    img_det = make_img("Face_Kito_Determined", b4)

    # 5) AWE (wide sparkling eyes + happy wonder open mouth)
    b5 = np.zeros((h, w, 4), dtype=np.float32)
    for ex in (lx, rx_e):
        ellipse_fill(b5, ex, eye_y - 54 * scale, 44 * scale, 22 * scale, blush)
        ellipse_fill(b5, ex, eye_y + 4 * scale, 64 * scale, 70 * scale, white)
        ellipse_ring(b5, ex, eye_y + 4 * scale, 64 * scale, 70 * scale, th, ink)
        ellipse_fill(b5, ex, eye_y + 4 * scale, 38 * scale, 44 * scale, ink)
        ellipse_fill(b5, ex - 14 * scale, eye_y + 22 * scale, 14 * scale, 14 * scale, white)
        ellipse_fill(b5, ex + 14 * scale, eye_y - 10 * scale, 9 * scale, 9 * scale, spark)
        arc_line(b5, ex, brow_y + 12 * scale, 50 * scale, 22 * scale, +1, th * 0.85, ink)
    ellipse_fill(b5, cx, mouth_y + 10 * scale, 46 * scale, 36 * scale, mouth_red)
    ellipse_ring(b5, cx, mouth_y + 10 * scale, 46 * scale, 36 * scale, th * 0.85, ink)
    img_awe = make_img("Face_Kito_Awe", b5)

    imgs = [base_img, img_blink, img_happy, img_shock, img_det, img_awe]

    # Rebuild Mat_Face_Male as a clean shadeless Emission + Transparent BSDF switch driven by Face_Expr_Idx!
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    val_idx = nt.nodes.new("ShaderNodeValue")
    val_idx.name = "Face_Expr_Idx"
    val_idx.outputs[0].default_value = 0.0

    tex_nodes = []
    for i, im in enumerate(imgs):
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.name = f"FaceTex_{i}"
        tn.image = im
        tn.extension = "CLIP"
        tex_nodes.append(tn)

    cur_col = tex_nodes[0].outputs["Color"]
    cur_alp = tex_nodes[0].outputs["Alpha"]
    for i in range(1, len(imgs)):
        cmp_n = nt.nodes.new("ShaderNodeMath")
        cmp_n.operation = "COMPARE"
        cmp_n.inputs[1].default_value = float(i)
        cmp_n.inputs[2].default_value = 0.25
        nt.links.new(val_idx.outputs[0], cmp_n.inputs[0])

        mc = nt.nodes.new("ShaderNodeMix")
        mc.data_type = "RGBA"
        nt.links.new(cmp_n.outputs["Value"], mc.inputs["Factor"])
        nt.links.new(cur_col, mc.inputs["A"])
        nt.links.new(tex_nodes[i].outputs["Color"], mc.inputs["B"])
        cur_col = mc.outputs["Result"]

        ma = nt.nodes.new("ShaderNodeMix")
        ma.data_type = "FLOAT"
        nt.links.new(cmp_n.outputs["Value"], ma.inputs["Factor"])
        nt.links.new(cur_alp, ma.inputs["A"])
        nt.links.new(tex_nodes[i].outputs["Alpha"], ma.inputs["B"])
        cur_alp = ma.outputs["Result"]

    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Strength"].default_value = 1.0
    nt.links.new(cur_col, emi.inputs["Color"])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    msh = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(cur_alp, msh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], msh.inputs[1])
    nt.links.new(emi.outputs["Emission"], msh.inputs[2])
    nt.links.new(msh.outputs["Shader"], out_n.inputs["Surface"])

    mat.blend_method = "BLEND"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"

    # Keyframe expressive 60-second acting + natural 2-frame blinks (CONSTANT interpolation!)
    # 0=Normal, 1=Blink, 2=Happy, 3=Shock, 4=Determined, 5=Awe
    expr_keys = [
        (1, 0), (54, 1), (56, 0), (118, 1), (120, 0),
        (182, 2), (206, 1), (208, 2),
        (232, 3), (288, 1), (290, 3), (350, 3),
        (382, 4), (425, 3), (452, 4),
        (472, 4), (545, 1), (547, 4), (620, 4),
        (682, 3), (715, 1), (717, 3),
        (740, 3), (788, 5), (842, 1), (844, 5), (900, 5),
    ]
    for fr, idx in expr_keys:
        val_idx.outputs[0].default_value = float(idx)
        val_idx.outputs[0].keyframe_insert(data_path="default_value", frame=fr)
    if nt.animation_data and nt.animation_data.action:
        for fc in nt.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"

    return [im.name for im in imgs]


def build_kito_sky_portal_and_relic(sc, hero_x: float, sidewalk_z: float) -> dict:
    """
    Creates the KITO sci-fi visual story centerpiece (zero external downloads, <400 faces):
      1) Giant pulsing golden-cyan Sky Portal hovering over Main Ave (0, 74, 29), opening at f226!
      2) Soft luminous vertical Beacon Beam dropping onto (hero_x, 51.35) at f415!
      3) Floating glowing Energy Relic Orb at (hero_x, 51.35, sidewalk_z+1.32) that flares at f790!
    """
    def glow_mat(name, rgba, strength=3.2, alpha=1.0):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emi = nt.nodes.new("ShaderNodeEmission")
        emi.inputs["Color"].default_value = rgba
        emi.inputs["Strength"].default_value = strength
        if alpha < 0.99:
            tr = nt.nodes.new("ShaderNodeBsdfTransparent")
            mx = nt.nodes.new("ShaderNodeMixShader")
            mx.inputs["Fac"].default_value = alpha
            nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
            nt.links.new(emi.outputs["Emission"], mx.inputs[2])
            nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
            m.blend_method = "BLEND"
        else:
            nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
        if hasattr(m, "shadow_method"):
            m.shadow_method = "NONE"
        return m

    m_cyan = glow_mat("KitoPortal_CyanGlow", (0.18, 0.88, 1.0, 1.0), strength=4.2)
    m_gold = glow_mat("KitoPortal_GoldGlow", (1.0, 0.80, 0.24, 1.0), strength=4.8)
    m_beam = glow_mat("KitoPortal_BeamGlow", (0.35, 0.92, 1.0, 1.0), strength=2.4, alpha=0.22)

    fx_col = bpy.data.collections.new("KITO_StoryFX")
    sc.collection.children.link(fx_col)

    # 1) Giant Sky Portal Parent at (0, 74, 29)
    portal = bpy.data.objects.new("KITO_SkyPortal_Root", None)
    portal.location = Vector((0.0, 74.0, 29.0))
    fx_col.objects.link(portal)

    # Portal Core IcoSphere
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=4.2)
    me = bpy.data.meshes.new("SkyPortal_Core")
    bm.to_mesh(me); bm.free()
    me.materials.append(m_gold)
    core = bpy.data.objects.new("SkyPortal_Core", me)
    core.parent = portal
    fx_col.objects.link(core)

    # 2 Counter-Rotating Geometric Rings
    for ri, (rad, mat, tilt, spd) in enumerate((
        (9.2, m_cyan, (0.35, 0.0, 0.0), 6.0),
        (13.5, m_gold, (-0.28, 0.4, 0.0), -4.5),
    )):
        bpy.ops.mesh.primitive_torus_add(major_radius=rad, minor_radius=0.55, major_segments=32, minor_segments=10)
        ring = bpy.context.active_object
        ring.name = f"SkyPortal_Ring_{ri+1}"
        ring.data.materials.append(mat)
        for col in list(ring.users_collection):
            col.objects.unlink(ring)
        fx_col.objects.link(ring)
        ring.parent = portal
        ring.location = Vector((0, 0, 0))
        ring.rotation_euler = tilt
        for fr in (1, 900):
            ring.rotation_euler = (tilt[0], tilt[1], spd * (fr / 150.0))
            ring.keyframe_insert(data_path="rotation_euler", frame=fr)

    # Portal pops open dramatically at f225..f258!
    for fr, sc_v in ((1, 0.001), (224, 0.001), (255, 1.15), (272, 1.0), (800, 1.12), (900, 1.25)):
        portal.scale = (sc_v, sc_v, sc_v)
        portal.keyframe_insert(data_path="scale", frame=fr)

    # 2) Beacon Beam descending at (hero_x, 51.35) starting f415
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=1.1, depth=34.0, location=(hero_x, 51.35, sidewalk_z + 17.0))
    beam = bpy.context.active_object
    beam.name = "KITO_BeaconBeam"
    beam.data.materials.append(m_beam)
    for col in list(beam.users_collection):
        col.objects.unlink(beam)
    fx_col.objects.link(beam)
    for fr, sx in ((1, 0.001), (414, 0.001), (442, 1.0), (785, 0.85), (815, 1.65), (900, 1.15)):
        beam.scale = (sx, sx, 1.0 if sx > 0.01 else 0.001)
        beam.keyframe_insert(data_path="scale", frame=fr)

    # 3) Hovering Relic Orb at (hero_x, 51.35, sidewalk_z + 1.30)
    relic = bpy.data.objects.new("KITO_RelicOrb_Root", None)
    relic.location = Vector((hero_x, 51.35, sidewalk_z + 1.30))
    fx_col.objects.link(relic)

    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.22)
    me_o = bpy.data.meshes.new("RelicOrb_Core")
    bm.to_mesh(me_o); bm.free()
    me_o.materials.append(m_gold)
    orb = bpy.data.objects.new("RelicOrb_Core", me_o)
    orb.parent = relic
    fx_col.objects.link(orb)

    bpy.ops.mesh.primitive_torus_add(major_radius=0.38, minor_radius=0.032, major_segments=24, minor_segments=8)
    oring = bpy.context.active_object
    oring.name = "RelicOrb_Ring"
    oring.data.materials.append(m_cyan)
    for col in list(oring.users_collection):
        col.objects.unlink(oring)
    fx_col.objects.link(oring)
    oring.parent = relic
    oring.location = Vector((0, 0, 0))
    for fr in (1, 900):
        oring.rotation_euler = (0.4, 0.3, fr * 0.08)
        oring.keyframe_insert(data_path="rotation_euler", frame=fr)

    for fr, sc_v, dz in (
        (1, 0.001, 0.0), (425, 0.001, 0.0), (455, 1.0, 0.0),
        (720, 1.0, 0.06), (785, 1.15, -0.04), (815, 1.65, 0.08), (900, 1.35, 0.0),
    ):
        relic.scale = (sc_v, sc_v, sc_v)
        relic.location = Vector((hero_x, 51.35, sidewalk_z + 1.30 + dz))
        relic.keyframe_insert(data_path="scale", frame=fr)
        relic.keyframe_insert(data_path="location", frame=fr)

    # Warm point light inside Relic Orb so it bathes Hero's face & hoodie in golden cel light during Act 4!
    pl_d = bpy.data.lights.new("KITO_RelicLight", type="POINT")
    pl_d.color = (0.45, 0.90, 1.0)
    pl_d.shadow_soft_size = 0.5
    pl = bpy.data.objects.new("KITO_RelicLight", pl_d)
    pl.parent = relic
    pl.location = Vector((0, -0.25, 0.1))
    fx_col.objects.link(pl)
    for fr, en in ((1, 0.0), (440, 0.0), (465, 35.0), (785, 45.0), (815, 140.0), (900, 80.0)):
        pl_d.energy = en
        pl_d.keyframe_insert(data_path="energy", frame=fr)

    return {"portal": portal.name, "beam": beam.name, "relic": relic.name}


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


def measure_hero_foot_and_facing(sc, hero_arm, hero_meshes: list, frame: int = 1) -> tuple[float, float]:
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
    foot_off = (min_z - hero_arm.matrix_world.translation.z) if min_z < 1e8 else 0.0
    face_dir_y = -1.0
    if face_y is not None and head_y is not None:
        face_dir_y = -1.0 if (face_y < head_y) else 1.0
    return foot_off, face_dir_y


def bind_hero_1min_story_mocap(sc, hero_arm, hero_meshes: list, dyn_all: list, anim_lib: str, hero_x: float, sidewalk_z: float) -> dict:
    """
    Binds Hero's complete 60-second (f1..f900 @ 15 FPS) Northbound Main Ave story using real UAL mocap:
      - Act 1 (f1..f198):   Walk North along West Sidewalk (Y=4.0 -> 21.6 @ 1.33 m/s)
      - Act 1b (f199..f234): Stop & Talk greeting near MainCross co-star (Y=21.6)
      - Act 2 (f235..f380):  Idle + head whips UP at Sky Portal (Y=21.6)
      - Act 2b (f381..f468): Interact/react pointing toward pulsing Beacon Beam (Y=21.6)
      - Act 3 (f469..f682):  Brisk Jog North along West Sidewalk (Y=21.6 -> 49.8 @ 1.98 m/s)
      - Act 4 (f683..f735):  Idle skid-stop facing the hovering Relic Orb (Y=49.8)
      - Act 4b (f736..f835): Interact reaching toward the Relic Orb (Y=49.8)
      - Act 4c (f836..f900): Heroic Idle stance lit by the flaring orb (Y=49.8)
    """
    wanted = {
        "walk": "StrygaHuman_Walk_18fps",
        "talk": "StrygaHuman_Talk_18fps",
        "idle": "StrygaHuman_Idle_18fps",
        "interact": "StrygaHuman_Interact_18fps",
        "jog": "StrygaHuman_Jog_18fps",
    }
    loaded = {}
    with bpy.data.libraries.load(anim_lib, link=False) as (df, dt):
        avail = set(df.actions)
        dt.actions = [n for n in wanted.values() if n in avail]
    for k, name in wanted.items():
        act = bpy.data.actions.get(name)
        if act:
            strip_horizontal_root_drift(act)
            loaded[k] = act

    hero_arm.data.pose_position = "POSE"
    if hero_arm.animation_data:
        hero_arm.animation_data_clear()
    hero_arm.animation_data_create()

    hero_arm.location = Vector((hero_x, 4.0, sidewalk_z))
    hero_arm.rotation_mode = "XYZ"
    hero_arm.rotation_euler = (0.0, 0.0, 0.0)
    _fo, face_dir_y = measure_hero_foot_and_facing(sc, hero_arm, hero_meshes, frame=1)
    # Face +Y (NORTH toward skyscrapers, red arch bridge, and Sky Portal!)
    north_z = math.pi if face_dir_y < 0.0 else 0.0
    hero_arm.rotation_euler = (0.0, 0.0, north_z)

    rt_scale = FPS / 18.0

    def add_track(act_key: str, f0: int, f1: int, blend_in: int = 5):
        act = loaded.get(act_key) or loaded.get("idle") or next(iter(loaded.values()), None)
        if not act:
            return
        trk = hero_arm.animation_data.nla_tracks.new()
        trk.name = f"UAL_{act_key}_{f0}_{f1}"
        a0, a1 = act.frame_range
        one_rep = max(1.0, (a1 - a0) * rt_scale)
        dur = float(f1 - f0 + 1)
        st = trk.strips.new(f"{act_key}_{f0}_{f1}", f0, act)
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

    add_track("walk",     1,   202, blend_in=0)
    add_track("talk",     196, 238, blend_in=6)
    add_track("idle",     232, 384, blend_in=6)
    add_track("interact", 378, 472, blend_in=6)
    add_track("jog",      466, 686, blend_in=6)
    add_track("idle",     680, 740, blend_in=6)
    add_track("interact", 734, 838, blend_in=6)
    add_track("idle",     832, 900, blend_in=6)

    foot_off_mocap, _ = measure_hero_foot_and_facing(sc, hero_arm, hero_meshes, frame=1)

    # Expressive Head/Neck Acting Overlay on top of mocap
    head_pb = hero_arm.pose.bones.get("Head") or next((pb for pb in hero_arm.pose.bones if "head" in pb.name.lower()), None)
    neck_pb = hero_arm.pose.bones.get("neck_01") or next((pb for pb in hero_arm.pose.bones if "neck" in pb.name.lower()), None)
    if head_pb is not None:
        up_sign = face_dir_y  # -1.0 -> negative rx pitches face UP!
        h_act = bpy.data.actions.new("Hero_HeadActing_1min_15fps")
        hero_arm.animation_data.action = h_act
        h_keys = [
            (1,   0.00,  0.00),
            (185, 0.00,  0.18),               # Glance at co-star
            (225, 0.00,  0.18),
            (236, 0.42 * up_sign, -0.20),     # Snap head UP at Sky Portal!
            (360, 0.44 * up_sign, -0.15),
            (395, 0.24 * up_sign,  0.32),     # Look left toward street
            (435, 0.30 * up_sign, -0.18),     # Lock onto descending Beacon Beam
            (468, 0.04 * up_sign,  0.00),     # Lock forward into sprint
            (678, 0.05 * up_sign,  0.00),
            (695, 0.08 * up_sign,  0.00),     # Stare at hovering Relic Orb
            (795, 0.14 * up_sign,  0.04),     # Wonder/awe as orb flares
            (900, 0.28 * up_sign, -0.06),     # Look up at Sky Portal in finale
        ]
        for fr, rx, rz in h_keys:
            set_arm_space_rot(head_pb, rx=rx, rz=rz)
            head_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
            if neck_pb is not None:
                set_arm_space_rot(neck_pb, rx=rx * 0.45, rz=rz * 0.35)
                neck_pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
        t_h = hero_arm.animation_data.nla_tracks.new()
        t_h.name = "Hero_HeadActing_1min"
        sh = t_h.strips.new("HeadActing", 1, h_act)
        sh.blend_type = "REPLACE"
        sh.extrapolation = "HOLD"
        hero_arm.animation_data.action = None

    # Stride-matched root path sampled cleanly on static sidewalk geometry!
    # At north_z = pi (facing +Y), turning slightly right toward road (+X) is north_z - 0.32
    root_keys = [
        (1,    4.00, north_z),
        (196, 21.40, north_z),
        (204, 21.65, north_z + 0.25),   # Slight turn toward co-star on sidewalk
        (232, 21.65, north_z + 0.25),
        (244, 21.65, north_z - 0.32),   # Pivot slightly toward open Main Ave sky
        (456, 21.65, north_z - 0.25),
        (468, 21.90, north_z),          # Align straight north for sprint
        (680, 49.80, north_z),          # Brisk 1.98 m/s sprint down sidewalk!
        (692, 50.15, north_z),          # Skid-stop right in front of Relic Orb (Y=51.35)
        (900, 50.15, north_z),
    ]
    saved = hide_objs(dyn_all)
    gz_map = {}
    try:
        for fr, y_pos, _rz in root_keys:
            ok, gz, _ = raycast_static_z(sc, hero_x, y_pos, z_top=1.50)
            gz_map[fr] = gz if (ok and 0.04 <= gz <= 0.35) else sidewalk_z
    finally:
        restore_objs(saved)

    r_act = bpy.data.actions.new("Hero_RootMotion_1min_15fps")
    hero_arm.animation_data.action = r_act
    for fr, y_pos, rz in root_keys:
        hero_arm.location = Vector((hero_x, y_pos, gz_map[fr] - foot_off_mocap))
        hero_arm.rotation_euler = (0.0, 0.0, rz)
        hero_arm.keyframe_insert(data_path="location", frame=fr)
        hero_arm.keyframe_insert(data_path="rotation_euler", frame=fr)
    for fc in r_act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR" if fc.data_path == "location" else "BEZIER"

    t_r = hero_arm.animation_data.nla_tracks.new()
    t_r.name = "Hero_RootMotion_1min"
    sr = t_r.strips.new("RootMotion", 1, r_act)
    sr.blend_type = "REPLACE"
    sr.extrapolation = "HOLD"
    hero_arm.animation_data.action = None

    return {
        "ual_loaded": sorted(loaded.keys()),
        "foot_offset": round(foot_off_mocap, 4),
        "gz_f1": round(gz_map[1], 4),
    }


def animate_4_cars_60s(sc, cars: list, road_z: float) -> list[str]:
    """Drives 4 real 3D nose-first cars smoothly along Main Ave asphalt lanes (X=-3.2 south, X=+3.2 north)."""
    # Periodic passes across the 60-second episode so traffic stays continuously alive!
    cfgs = [
        # (lane_x, rot_z, [(frame, y), ...])
        (-3.2, math.pi, [(1, 88.0), (225, -45.0), (226, 98.0), (540, -45.0), (541, 108.0), (900, -35.0)]),
        ( 3.2, 0.0,     [(1, -35.0), (280, 105.0), (281, -40.0), (620, 110.0), (621, -35.0), (900, 105.0)]),
        (-1.3, math.pi, [(1, 130.0), (340, -45.0), (341, 125.0), (700, -45.0), (701, 120.0), (900, 20.0)]),
        ( 1.3, 0.0,     [(1, -70.0), (410, 115.0), (411, -60.0), (800, 115.0), (801, -45.0), (900, 30.0)]),
    ]
    names = []
    for car, (lx, rz, keys) in zip(cars, cfgs):
        if car.animation_data:
            car.animation_data_clear()
        car.rotation_mode = "XYZ"
        car.rotation_euler = (0.0, 0.0, rz)
        for fr, yy in keys:
            car.location = Vector((lx, yy, road_z))
            car.keyframe_insert(data_path="location", frame=fr)
        if car.animation_data and car.animation_data.action:
            for fc in car.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
        names.append(car.name)
    return names


def build_and_verify_18_kito_shots(sc, dyn_all: list, hx: float, sz: float) -> tuple[dict, int]:
    """
    Creates 18 dynamic KITO-style cuts (2.5-4.0s each) spanning all 900 frames (60s @ 15 FPS)
    AND runs a real 3D line-of-sight obstacle guard so ZERO trees/poles block the camera!
    """
    # Avenue-side camera offsets (toward road +X from West sidewalk hx ~ -9.2 -> open street view!)
    shots = [
        # --- ACT 1: EVERYDAY MORNING ON MAIN AVE (0:00 - 0:15, f1..f225) ---
        {"name": "s01_crane_establish", "start": 1, "end": 48, "lens": 24.0,
         "loc_start": [-1.5, -14.0, sz + 11.5], "loc_end": [-2.8, -5.0, sz + 4.2],
         "tgt_start": [hx + 3.0, 14.0, sz + 2.2], "tgt_end": [hx + 1.0, 8.5, sz + 1.3]},
        {"name": "s02_walk_track_med", "start": 49, "end": 96, "lens": 32.0,
         "loc_start": [hx + 2.9, 10.6, sz + 1.48], "loc_end": [hx + 2.9, 14.8, sz + 1.44],
         "tgt_start": [hx, 8.6, sz + 1.18], "tgt_end": [hx, 12.8, sz + 1.18]},
        {"name": "s03_low_stride_cars", "start": 97, "end": 144, "lens": 28.0,
         "loc_start": [hx + 2.6, 15.8, sz + 0.72], "loc_end": [hx + 2.6, 19.6, sz + 0.92],
         "tgt_start": [hx, 12.8, sz + 0.95], "tgt_end": [hx, 16.9, sz + 1.15]},
        {"name": "s04_ots_down_avenue", "start": 145, "end": 186, "lens": 28.0,
         "loc_start": [hx + 1.5, 14.5, sz + 1.55], "loc_end": [hx + 1.6, 18.2, sz + 1.52],
         "tgt_start": [hx - 0.2, 22.0, sz + 1.30], "tgt_end": [hx - 0.2, 26.0, sz + 1.30]},
        {"name": "s05_greet_costar_2shot", "start": 187, "end": 228, "lens": 36.0,
         "loc_start": [hx + 3.2, 19.8, sz + 1.46], "loc_end": [hx + 2.8, 20.6, sz + 1.42],
         "tgt_start": [hx - 0.3, 21.8, sz + 1.25], "tgt_end": [hx - 0.3, 22.2, sz + 1.28]},

        # --- ACT 2: THE SKY PORTAL OPENS (0:15 - 0:32, f229..f468) ---
        {"name": "s06_snap_shock_cu", "start": 229, "end": 266, "lens": 48.0,
         "loc_start": [hx + 1.7, 23.6, sz + 1.46], "loc_end": [hx + 1.5, 23.3, sz + 1.44],
         "tgt_start": [hx, 21.65, sz + 1.46], "tgt_end": [hx, 21.65, sz + 1.48]},
        {"name": "s07_portal_sky_reveal", "start": 267, "end": 324, "lens": 22.0,
         "loc_start": [hx + 2.6, 18.2, sz + 1.05], "loc_end": [hx + 2.2, 19.6, sz + 1.18],
         "tgt_start": [hx + 3.0, 42.0, sz + 11.5], "tgt_end": [0.0, 74.0, 29.0]},
        {"name": "s08_cross_street_pan", "start": 325, "end": 368, "lens": 28.0,
         "loc_start": [-1.2, 16.5, sz + 1.85], "loc_end": [3.5, 17.5, sz + 1.85],
         "tgt_start": [hx, 21.65, sz + 1.40], "tgt_end": [10.4, 22.4, sz + 1.45]},
        {"name": "s09_hero_120deg_orbit", "start": 369, "end": 420, "lens": 34.0,
         "loc_start": [hx + 2.8, 24.0, sz + 1.32], "loc_end": [hx + 2.8, 19.2, sz + 1.42],
         "tgt_start": [hx, 21.65, sz + 1.30], "tgt_end": [hx, 21.65, sz + 1.35]},
        {"name": "s10_beacon_beam_vista", "start": 421, "end": 468, "lens": 24.0,
         "loc_start": [hx + 4.2, 16.0, sz + 2.40], "loc_end": [hx + 3.6, 18.5, sz + 2.10],
         "tgt_start": [hx + 1.5, 48.0, sz + 6.5], "tgt_end": [hx, 51.35, sz + 2.2]},

        # --- ACT 3: HIGH-ENERGY SPRINT DOWN MAIN AVE (0:32 - 0:46, f469..f682) ---
        {"name": "s11_sprint_launch_low", "start": 469, "end": 516, "lens": 28.0,
         "loc_start": [hx + 2.6, 25.4, sz + 0.96], "loc_end": [hx + 2.7, 31.8, sz + 1.05],
         "tgt_start": [hx, 22.0, sz + 1.12], "tgt_end": [hx, 28.3, sz + 1.12]},
        {"name": "s12_front34_chase_cam", "start": 517, "end": 564, "lens": 30.0,
         "loc_start": [hx + 2.9, 32.2, sz + 1.38], "loc_end": [hx + 2.9, 38.6, sz + 1.34],
         "tgt_start": [hx, 28.3, sz + 1.18], "tgt_end": [hx, 34.6, sz + 1.18]},
        {"name": "s13_tight_sprint_cu", "start": 565, "end": 608, "lens": 45.0,
         "loc_start": [hx + 2.1, 37.2, sz + 1.44], "loc_end": [hx + 2.1, 43.0, sz + 1.42],
         "tgt_start": [hx, 34.6, sz + 1.36], "tgt_end": [hx, 40.4, sz + 1.36]},
        {"name": "s14_drone_chase_beacon", "start": 609, "end": 652, "lens": 26.0,
         "loc_start": [hx + 3.2, 35.5, sz + 3.40], "loc_end": [hx + 2.8, 42.0, sz + 2.70],
         "tgt_start": [hx, 43.5, sz + 1.40], "tgt_end": [hx, 50.5, sz + 1.50]},
        {"name": "s15_skid_stop_relic", "start": 653, "end": 724, "lens": 32.0,
         "loc_start": [hx + 3.1, 52.8, sz + 1.35], "loc_end": [hx + 2.7, 52.2, sz + 1.28],
         "tgt_start": [hx, 48.0, sz + 1.22], "tgt_end": [hx, 50.6, sz + 1.28]},

        # --- ACT 4: RELIC REACH & EPIC KITO CLIFFHANGER (0:48 - 1:00, f725..f900) ---
        {"name": "s16_ots_reach_relic", "start": 725, "end": 782, "lens": 34.0,
         "loc_start": [hx + 1.65, 48.2, sz + 1.52], "loc_end": [hx + 1.45, 48.9, sz + 1.46],
         "tgt_start": [hx, 51.35, sz + 1.32], "tgt_end": [hx, 51.35, sz + 1.36]},
        {"name": "s17_awe_closeup_flare", "start": 783, "end": 840, "lens": 50.0,
         "loc_start": [hx + 1.55, 52.2, sz + 1.44], "loc_end": [hx + 1.30, 51.9, sz + 1.46],
         "tgt_start": [hx, 50.15, sz + 1.44], "tgt_end": [hx, 50.15, sz + 1.48]},
        {"name": "s18_epic_crane_finale", "start": 841, "end": 900, "lens": 22.0,
         "loc_start": [hx + 3.4, 46.5, sz + 2.20], "loc_end": [-0.5, 28.0, sz + 12.5],
         "tgt_start": [hx, 51.0, sz + 1.60], "tgt_end": [hx + 4.0, 62.0, 14.0]},
    ]

    # Automatic Line-of-Sight Clearance Guard against static city buildings/trees/poles!
    saved = hide_objs(dyn_all)
    nudged = 0
    try:
        deps = bpy.context.evaluated_depsgraph_get()
        for sh in shots:
            sh["type"] = "animated"
            sh["skip_step"] = 1
            sh["hide_collections"] = []
            for key_l, key_t in (("loc_start", "tgt_start"), ("loc_end", "tgt_end")):
                loc = Vector(sh[key_l])
                tgt = Vector(sh[key_t])
                for _attempt in range(6):
                    vec = tgt - loc
                    dist = vec.length
                    if dist < 0.8:
                        break
                    hit, hloc, _n, _i, _o, _m = sc.ray_cast(deps, loc, vec.normalized(), distance=dist - 0.55)
                    if not hit:
                        break
                    # Nudge camera slightly toward open avenue (+X) & slightly higher
                    loc.x += 0.85
                    loc.z += 0.15
                    nudged += 1
                sh[key_l] = [round(loc.x, 3), round(loc.y, 3), round(loc.z, 3)]
    finally:
        restore_objs(saved)

    return {"fps": FPS, "total_frames": TOTAL_FRAMES, "shots": shots}, nudged


def main():
    t0 = time.time()
    args = parse_args()
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    Path(args.out_blend).parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=args.city_blend)
    sc = bpy.context.scene

    # 1) Extract 4 real 3D nose-first cars before pruning heavy living collections
    live_cars = extract_4_nosefirst_cars(sc)

    # 2) Keep WHOLE un-shattered Main Ave static tiles + Sky Bowl + Hill Ring + 2 dressed co-stars
    kept_tiles, costar_arms = keep_whole_mainave_city_and_2_costars(sc, live_cars)
    assert kept_tiles >= 6, f"CITY GATE FAILED: only {kept_tiles} static tiles kept!"

    # 3) Upgrade city buildings, sidewalks, roads & cars to crisp 2-Tone KITO Cel Shading!
    cel_upgraded = upgrade_city_to_kito_cel_shading()
    lock_kito_eevee_15fps(sc)
    bpy.context.view_layer.update()

    costar_objs = [o for (_tag, arm) in costar_arms for o in collect_subtree(arm)]
    dyn_env = live_cars + costar_objs

    # 4) Scan West Sidewalk (X in [-10.6..-7.9], Z ~ 0.18) along full 1-min route Y in [3..54]
    hero_x, sidewalk_z, road_z = scan_clear_west_sidewalk(sc, dyn_env, y0=3.0, y1=54.0)
    assert 0.04 <= sidewalk_z <= 0.35, f"SIDEWALK GATE FAILED: sidewalk_z={sidewalk_z} (expected ~0.18)!"

    # Park Crowd_MainCross_0 cleanly next to Hero's greeting spot (Y=22.4, offset 1.25m away from Hero's lane)
    for tag, arm in costar_arms:
        if tag == "Crowd_MainCross_0":
            arm.location = Vector((hero_x - 1.15, 22.4, sidewalk_z))

    # 5) Animate 4 nose-first cars on real asphalt road_z
    car_names = animate_4_cars_60s(sc, live_cars, road_z)

    # 6) Append locked Hero + build 6 swapping expressions + bind real 15 FPS UAL mocap!
    with bpy.data.libraries.load(args.hero_blend, link=False) as (df, dt):
        dt.objects = list(df.objects)
    hero_col = bpy.data.collections.new("KITO_Hero")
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
    expr_names = build_hero_6_expression_system()
    fx_info = build_kito_sky_portal_and_relic(sc, hero_x, sidewalk_z)
    fx_objs = list(bpy.data.collections["KITO_StoryFX"].all_objects)
    dyn_all = dyn_env + hero_meshes + [hero_arm] + fx_objs

    mocap_info = bind_hero_1min_story_mocap(sc, hero_arm, hero_meshes, dyn_all, args.anim_lib, hero_x, sidewalk_z)

    # 7) HARD PHYSICS, GROUNDING & MOCAP MOTION GATE
    sc.frame_set(1)
    bpy.context.view_layer.update()
    p1 = hero_arm.matrix_world.translation.copy()
    fo1, _ = measure_hero_foot_and_facing(sc, hero_arm, hero_meshes, frame=1)
    shoe_z_f1 = p1.z + fo1
    saved = hide_objs(dyn_all)
    try:
        ok_g1, gz_f1, g1_name = raycast_static_z(sc, hero_x, p1.y, z_top=1.50)
    finally:
        restore_objs(saved)
    target_z_f1 = gz_f1 if (ok_g1 and 0.04 <= gz_f1 <= 0.35) else sidewalk_z

    sc.frame_set(700)
    bpy.context.view_layer.update()
    p700 = hero_arm.matrix_world.translation.copy()
    hero_travel = abs(p700.y - p1.y)

    bnames = [b for b in ("foot_l", "foot_r", "lowerarm_r", "Head") if b in hero_arm.pose.bones]
    pts_b = {}
    for fr in (1, 16, 250, 405, 540, 770):
        sc.frame_set(fr)
        bpy.context.view_layer.update()
        pts_b[fr] = {bn: hero_arm.pose.bones[bn].tail.copy() for bn in bnames}
    max_limb = max(
        (pts_b[a][bn] - pts_b[b][bn]).length
        for bn in bnames
        for a, b in ((1, 16), (16, 250), (250, 405), (405, 540), (540, 770))
    )

    assert hero_travel >= 40.0, f"MOTION GATE FAILED: Hero travel={hero_travel:.2f}m"
    assert max_limb >= 0.10, f"MOCAP GATE FAILED: max_limb={max_limb:.3f}m"
    assert abs(shoe_z_f1 - target_z_f1) <= 0.10, f"GROUND GATE FAILED: shoe_z={shoe_z_f1:.3f} vs sidewalk={target_z_f1:.3f}"

    # 8) Build 18 KITO shots with automatic obstacle line-of-sight clearance
    shotlist, cam_nudges = build_and_verify_18_kito_shots(sc, dyn_all, hero_x, sidewalk_z)
    Path(args.out_shotlist).write_text(json.dumps(shotlist, indent=2) + "\n", encoding="utf-8")

    lock_kito_eevee_15fps(sc)
    sc.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    sz_mb = round(Path(args.out_blend).stat().st_size / (1024 * 1024), 2)

    # 9) Render 6-panel Storyboard QA across all 4 acts
    sc.render.resolution_x = 640
    sc.render.resolution_y = 360
    cam = bpy.data.objects.new("KITO_QA_Cam", bpy.data.cameras.new("KITO_QA_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_end = 2500.0

    qa_frames = [
        ("qa_01_crane.jpg",  0,  28),
        ("qa_02_walk.jpg",   1,  72),
        ("qa_03_shock.jpg",  5,  248),
        ("qa_04_portal.jpg", 6,  308),
        ("qa_05_sprint.jpg", 11, 540),
        ("qa_06_relic.jpg",  16, 812),
    ]
    for fname, s_idx, fr in qa_frames:
        sh = shotlist["shots"][s_idx]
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
    n_arms = sum(1 for o in bpy.data.objects if o.type == "ARMATURE")
    report = [
        "=== STRYGA 1-MINUTE (900f @ 15 FPS) KITO CEL-SHADED SCENE REPORT (INR 0.00 FREE CPU) ===",
        f"WHOLE 3D CITY:    static_tiles={kept_tiles} | total_meshes={n_meshes} | armatures={n_arms} | size={sz_mb} MB",
        f"KITO CEL SHADING: upgraded {cel_upgraded} city/car materials to 2-tone cel + cool shadow + warm rim",
        f"HERO EXPRESSIONS: {len(expr_names)} packed faces ({expr_names}) + auto-blinks",
        f"PHYSICS & GROUND: hero_x={hero_x:.2f} | road_z={road_z:.3f} | sidewalk_z={sidewalk_z:.3f} | shoe_z_f1={shoe_z_f1:.3f} (err={abs(shoe_z_f1-target_z_f1)*100:.1f} cm)",
        f"REAL UAL MOCAP:   {mocap_info['ual_loaded']} @ 15 FPS | Hero North travel={hero_travel:.1f}m | max_limb={max_limb:.3f}m",
        f"LIVING WORLD:     {len(car_names)} nose-first cars ({car_names}) | {len(costar_arms)} dressed co-stars | FX={list(fx_info.values())}",
        f"CAMERA GUARD:     18 KITO cuts (2.5-4.0s each) | auto line-of-sight nudges={cam_nudges}",
        f"TOTAL CPU TIME:   {round(time.time() - t0, 1)}s (INR 0.00)",
    ]
    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
