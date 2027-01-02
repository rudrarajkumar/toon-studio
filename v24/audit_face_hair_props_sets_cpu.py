"""
Read-Only Deep Inspection of:
  1. threejs_poc/face_engine.glb (meshes, images, MD5 hashes, distinct textures + visual contact sheet)
  2. previews/locked_hero_expressions_v1.png & previews/locked_female_expressions_v1.png (exact 12-cell grid bounds)
  3. threejs_poc/hair_and_props_v2.glb (ALL clusters across ALL Y rows: hairstyles + glasses/spectacles/props,
     rendered with their ORIGINAL 512x512 illustrated textures & outlines preserved!)
  4. Real locked sets framing proof: hero_house_v2.glb (exterior + Hero bedroom interior),
     school_playground_v1.glb (front clocktower/courtyard), hero_apartment_p2_closeup.glb (interior bedroom).
"""
import argparse
import hashlib
import math
import subprocess
import sys
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stryga_studio_core as core


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets-dir", required=True)
    ap.add_argument("--repo-dir", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def stitch_grid(img_paths: list[Path], out_path: Path, cols: int, cell_w: int = 360, cell_h: int = 360):
    if not img_paths:
        return
    rows = math.ceil(len(img_paths) / cols)
    # Pad with dark blank tiles if needed using ffmpeg color source
    inputs = []
    filters = []
    idx = 0
    for r in range(rows):
        row_tags = []
        for c in range(cols):
            if idx < len(img_paths):
                inputs.extend(["-i", str(img_paths[idx])])
                filters.append(f"[{idx}:v]scale={cell_w}:{cell_h}:force_original_aspect_ratio=decrease,pad={cell_w}:{cell_h}:(ow-iw)/2:(oh-ih)/2:color=0xE8F1FA[t{r}_{c}]")
            else:
                filters.append(f"color=c=0xE8F1FA:s={cell_w}x{cell_h}:d=1[t{r}_{c}]")
            row_tags.append(f"[t{r}_{c}]")
            idx += 1
        if cols > 1:
            filters.append(f"{''.join(row_tags)}hstack=inputs={cols}[row{r}]")
        else:
            filters.append(f"{row_tags[0]}copy[row{r}]")
    if rows > 1:
        rtags = "".join(f"[row{r}]" for r in range(rows))
        filters.append(f"{rtags}vstack=inputs={rows}[out]")
    else:
        filters.append("[row0]copy[out]")
    cmd = ["ffmpeg", "-y"] + inputs + ["-filter_complex", ";".join(filters), "-map", "[out]", "-frames:v", "1", "-q:v", "3", str(out_path)]
    subprocess.run(cmd, check=True)


def setup_clean_bg_and_sun(sc, bg_rgba=(0.88, 0.94, 1.0, 1.0)):
    w = sc.world or bpy.data.worlds.new("Audit_World")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = bg_rgba
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(bg.outputs["Background"], out_n.inputs["Surface"])

    sd = bpy.data.lights.new("Audit_Sun", type="SUN")
    sd.color = (1.0, 0.96, 0.88)
    sd.energy = 2.6
    sd.use_shadow = True
    so = bpy.data.objects.new("Audit_Sun", sd)
    so.rotation_euler = (math.radians(46), math.radians(16), math.radians(32))
    sc.collection.objects.link(so)


def audit_legacy_face_engine(repo_dir: Path, qa_dir: Path, out: list):
    out.append("=== 1. AUDIT threejs_poc/face_engine.glb ===")
    fglb = repo_dir / "threejs_poc" / "face_engine.glb"
    if not fglb.exists():
        out.append("  MISSING: threejs_poc/face_engine.glb")
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(fglb))
    bpy.context.view_layer.update()

    meshes = sorted([o for o in bpy.data.objects if o.type == "MESH" and o.data and o.bound_box], key=lambda x: x.name)
    out.append(f"  meshes={len(meshes)} | materials={len(bpy.data.materials)} | images={len(bpy.data.images)}")
    hashes = {}
    for o in meshes:
        mn, mx = core.world_aabb(o)
        mat = o.data.materials[0] if o.data.materials else None
        tn = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None) if (mat and mat.use_nodes) else None
        if tn and tn.image:
            im = tn.image
            w, h = int(im.size[0]), int(im.size[1])
            arr = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))
            md5 = hashlib.md5(arr.tobytes()).hexdigest()[:10]
            opx = int((arr[:, :, 3] > 0.2).sum())
            hashes.setdefault(md5, []).append(o.name)
            out.append(f"    {o.name:30s} | img={im.name:12s} ({w}x{h}) md5={md5} opaque_px={opx:7d} | X[{mn.x:.2f}..{mx.x:.2f}] Z[{mn.z:.2f}..{mx.z:.2f}]")
        else:
            out.append(f"    {o.name:30s} | NO_TEX | mat={mat.name if mat else None} | X[{mn.x:.2f}..{mx.x:.2f}] Z[{mn.z:.2f}..{mx.z:.2f}]")
    out.append(f"  Unique image hashes in face_engine.glb = {len(hashes)}")

    # Render up to 16 meshes from face_engine.glb into face_engine_legacy_qa.jpg
    sc = bpy.context.scene
    setup_clean_bg_and_sun(sc, (0.95, 0.97, 1.0, 1.0))
    core.lock_studio_eevee_18fps(sc)
    sc.render.resolution_x = 320
    sc.render.resolution_y = 320
    cam = bpy.data.objects.new("FE_Cam", bpy.data.cameras.new("FE_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"

    # Make textures cleanly visible (Emission + Transparent)
    for o in meshes:
        if o.data.materials:
            m = o.data.materials[0]
            if m and m.use_nodes:
                tn = next((n for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
                on = next((n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL"), None)
                if tn and on:
                    em = m.node_tree.nodes.new("ShaderNodeEmission")
                    tr = m.node_tree.nodes.new("ShaderNodeBsdfTransparent")
                    ms = m.node_tree.nodes.new("ShaderNodeMixShader")
                    m.node_tree.links.new(tn.outputs["Color"], em.inputs["Color"])
                    m.node_tree.links.new(tn.outputs["Alpha"], ms.inputs[0])
                    m.node_tree.links.new(tr.outputs["BSDF"], ms.inputs[1])
                    m.node_tree.links.new(em.outputs["Emission"], ms.inputs[2])
                    for lk in list(on.inputs["Surface"].links):
                        m.node_tree.links.remove(lk)
                    m.node_tree.links.new(ms.outputs["Shader"], on.inputs["Surface"])
                    m.blend_method = "BLEND"

    thumbs = []
    for idx, o in enumerate(meshes[:16]):
        mn, mx = core.world_aabb(o)
        ctr = 0.5 * (mn + mx)
        sz = mx - mn
        cam.data.ortho_scale = max(sz.x, sz.z, 0.5) * 1.25
        cam.location = Vector((ctr.x, ctr.y - 2.0, ctr.z))
        cam.rotation_euler = (math.radians(90), 0.0, 0.0)
        fp = qa_dir / f"fe_legacy_{idx:02d}.jpg"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        thumbs.append(fp)
    if thumbs:
        stitch_grid(thumbs, qa_dir / "face_engine_legacy_qa.jpg", cols=min(4, len(thumbs)), cell_w=320, cell_h=320)


def audit_preview_expression_sheets(repo_dir: Path, out: list):
    out.append("\n=== 2. LOCKED PREVIEW EXPRESSION SHEETS GRID ANALYSIS ===")
    for rel in ("previews/locked_hero_expressions_v1.png", "previews/locked_female_expressions_v1.png"):
        pp = repo_dir / rel
        if not pp.exists():
            continue
        im = bpy.data.images.load(str(pp))
        w, h = int(im.size[0]), int(im.size[1])
        # Flip vertically so row 0 is TOP of image (standard reading order)
        px = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))[::-1]
        bg = px[10, 10, :3]
        diff = np.abs(px[:, :, :3] - bg[None, None, :]).max(axis=2)
        non_bg = diff > 0.08
        row_cov = non_bg.mean(axis=1)
        col_cov = non_bg.mean(axis=0)

        def find_bands(cov, thr=0.04, min_len=40):
            bands, start = [], None
            for i, v in enumerate(cov):
                if v > thr and start is None:
                    start = i
                elif v <= thr and start is not None:
                    if i - start >= min_len:
                        bands.append((start, i))
                    start = None
            if start is not None and len(cov) - start >= min_len:
                bands.append((start, len(cov)))
            return bands

        rb = find_bands(row_cov, thr=0.03, min_len=80)
        cb = find_bands(col_cov, thr=0.03, min_len=80)
        out.append(f"  {rel} ({w}x{h}) bg_rgb={tuple(round(float(x),3) for x in bg)}")
        out.append(f"    Row bands (top->bot): {rb} ({len(rb)} rows)")
        out.append(f"    Col bands (left->rt): {cb} ({len(cb)} cols)")
        bpy.data.images.remove(im)


def audit_all_hair_and_props(repo_dir: Path, qa_dir: Path, out: list):
    out.append("\n=== 3. COMPLETE AUDIT OF threejs_poc/hair_and_props_v2.glb (ALL HAIR + GLASSES + SPECTACLES + PROPS) ===")
    hglb = repo_dir / "threejs_poc" / "hair_and_props_v2.glb"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(hglb))
    bpy.context.view_layer.update()

    # Inspect object hierarchy first!
    roots = [o for o in bpy.data.objects if o.parent is None]
    empties = [o for o in bpy.data.objects if o.type == "EMPTY"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.data and o.bound_box]
    out.append(f"  total_objs={len(bpy.data.objects)} | roots={len(roots)} | empties={len(empties)} | meshes={len(meshes)} | imgs={len(bpy.data.images)}")
    out.append(f"  Empty/Root names (first 30): {[o.name for o in empties[:30]]}")

    # Group ALL meshes by spatial connected components (0.34m XY radius) across ALL Y rows!
    centers = {m: 0.5 * (core.world_aabb(m)[0] + core.world_aabb(m)[1]) for m in meshes}
    visited, clusters = set(), []
    for m in meshes:
        if m in visited:
            continue
        comp, stack = [], [m]
        visited.add(m)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            cc = centers[cur]
            for other in meshes:
                if other not in visited and (centers[other].xy - cc.xy).length <= 0.34:
                    visited.add(other)
                    stack.append(other)
        pts = [o.matrix_world @ Vector(c) for o in comp for c in o.bound_box]
        mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        sz = mx - mn
        ctr = 0.5 * (mn + mx)
        # Find common parent empty name if any
        pnames = sorted(set(o.parent.name for o in comp if o.parent))
        clusters.append({
            "meshes": comp, "mn": mn, "mx": mx, "sz": sz, "ctr": ctr,
            "parents": pnames[:3],
            "faces": sum(len(o.data.polygons) for o in comp),
        })

    # Sort cleanly by Y row (top->bottom) then X (left->right)
    clusters.sort(key=lambda c: (-round(c["ctr"].y * 2.0) / 2.0, c["ctr"].x))
    out.append(f"  TOTAL DISTINCT CLUSTERS FOUND (ALL ROWS) = {len(clusters)}")
    for idx, c in enumerate(clusters):
        out.append(
            f"    CLUSTER_{idx:02d} | meshes={len(c['meshes']):2d} f={c['faces']:5d} | "
            f"ctr=({c['ctr'].x:5.2f},{c['ctr'].y:5.2f},{c['ctr'].z:5.2f}) | "
            f"sz=({c['sz'].x:.2f},{c['sz'].y:.2f},{c['sz'].z:.2f}) | parents={c['parents']}"
        )

    # Render EVERY cluster with its ORIGINAL textures & outlines intact (no overwriting!)
    sc = bpy.context.scene
    setup_clean_bg_and_sun(sc, (0.90, 0.95, 1.0, 1.0))
    core.lock_studio_eevee_18fps(sc)
    sc.render.resolution_x = 360
    sc.render.resolution_y = 360
    cam = bpy.data.objects.new("HP_Cam", bpy.data.cameras.new("HP_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 45.0

    # Ensure outline materials use backface culling so they never block front surfaces!
    for mat in bpy.data.materials:
        if mat and "outline" in mat.name.lower():
            mat.use_backface_culling = True

    thumbs = []
    for idx, c in enumerate(clusters):
        # Hide all other clusters so each thumbnail is crystal clear
        keep = set(c["meshes"])
        for m in meshes:
            m.hide_render = (m not in keep)
        ctr = c["ctr"]
        max_d = max(c["sz"].x, c["sz"].y, c["sz"].z, 0.18)
        dist = max_d * 2.35
        # 3/4 front-right portrait angle
        loc = Vector((ctr.x + dist * 0.32, ctr.y - dist * 0.95, ctr.z + dist * 0.18))
        cam.location = loc
        cam.rotation_euler = (ctr - loc).to_track_quat("-Z", "Y").to_euler()
        fp = qa_dir / f"hp_c{idx:02d}.jpg"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        thumbs.append(fp)

    cols = 4 if len(thumbs) >= 4 else max(1, len(thumbs))
    stitch_grid(thumbs, qa_dir / "hair_and_props_all_clusters_qa.jpg", cols=cols, cell_w=360, cell_h=360)


def audit_real_sets_hero_angles(assets_dir: Path, repo_dir: Path, qa_dir: Path, out: list):
    out.append("\n=== 4. REAL LOCKED SETS HERO ANGLES & INTERIOR ROOM BOUNDS ===")
    panels = []

    # Panel A & B: hero_house_v2.glb (Full-roofed exterior + Hero's real bedroom interior!)
    hh = assets_dir / "hero_house_v2.glb"
    if hh.exists():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        setup_clean_bg_and_sun(sc, (0.76, 0.90, 0.99, 1.0))
        core.lock_studio_eevee_18fps(sc)
        sc.render.resolution_x = 640
        sc.render.resolution_y = 360
        bpy.ops.import_scene.gltf(filepath=str(hh))
        bpy.context.view_layer.update()
        core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=True, set_outline_thickness=0.018)

        # Print exact bedroom & living room mesh coords in hero_house_v2.glb
        for o in sorted(bpy.data.objects, key=lambda x: x.name):
            if o.type == "MESH" and any(k in o.name.lower() for k in ("bed", "couch", "desk", "table", "floor", "roof", "wall")):
                mn, mx = core.world_aabb(o)
                out.append(f"  HH {o.name:30s} | X[{mn.x:6.2f}..{mx.x:6.2f}] Y[{mn.y:6.2f}..{mx.y:6.2f}] Z[{mn.z:5.2f}..{mx.z:5.2f}]")

        cam = bpy.data.objects.new("S_Cam", bpy.data.cameras.new("S_Cam"))
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam.data.clip_end = 1500.0
        # Full-roofed exterior front yard view (from +Y north-east looking south-west at house facade!)
        cam.data.lens = 24.0
        loc = Vector((-54.0, -29.0, 5.2))
        tgt = Vector((-60.5, -45.0, 3.4))
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        fp1 = qa_dir / "set_a_house_ext.jpg"
        sc.render.filepath = str(fp1)
        bpy.ops.render.render(write_still=True)
        panels.append(fp1)

        # Ground-floor Living Room interior (around HH_Couch_L at X=-63.4, Y=-45.5, Z=0.20)
        pl_d = bpy.data.lights.new("IntFill", type="POINT")
        pl_d.energy = 120.0
        pl = bpy.data.objects.new("IntFill", pl_d)
        pl.location = Vector((-59.5, -45.0, 2.6))
        sc.collection.objects.link(pl)
        cam.data.lens = 22.0
        loc2 = Vector((-58.0, -43.0, 1.85))
        tgt2 = Vector((-63.2, -45.6, 0.95))
        cam.location = loc2
        cam.rotation_euler = (tgt2 - loc2).to_track_quat("-Z", "Y").to_euler()
        fp2 = qa_dir / "set_b_house_int.jpg"
        sc.render.filepath = str(fp2)
        bpy.ops.render.render(write_still=True)
        panels.append(fp2)

    # Panel C: school_playground_v1.glb FRONT facade (clocktower facing +Y!)
    sp = assets_dir / "school_playground_v1.glb"
    if sp.exists():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        setup_clean_bg_and_sun(sc, (0.76, 0.90, 0.99, 1.0))
        core.lock_studio_eevee_18fps(sc)
        sc.render.resolution_x = 640
        sc.render.resolution_y = 360
        bpy.ops.import_scene.gltf(filepath=str(sp))
        bpy.context.view_layer.update()
        core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=True, set_outline_thickness=0.020)
        cam = bpy.data.objects.new("S_Cam", bpy.data.cameras.new("S_Cam"))
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam.data.clip_end = 1500.0
        cam.data.lens = 24.0
        loc = Vector((96.0, -14.0, 9.5))
        tgt = Vector((84.0, -42.0, 6.2))
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        fp3 = qa_dir / "set_c_school_front.jpg"
        sc.render.filepath = str(fp3)
        bpy.ops.render.render(write_still=True)
        panels.append(fp3)

    # Panel D: hero_apartment_p2_closeup.glb INTERIOR-ONLY bedroom framing (centered on Bed_BullseyeRug X=-17.5, Y=-20.9, Z=3.68)
    ha = assets_dir / "hero_apartment_p2_closeup.glb"
    if ha.exists():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        setup_clean_bg_and_sun(sc, (0.86, 0.92, 0.98, 1.0))
        core.lock_studio_eevee_18fps(sc)
        sc.render.resolution_x = 640
        sc.render.resolution_y = 360
        bpy.ops.import_scene.gltf(filepath=str(ha))
        bpy.context.view_layer.update()
        core.apply_stryga_cel_and_outlines(repo_dir, add_set_outlines=True, set_outline_thickness=0.014)
        cam = bpy.data.objects.new("S_Cam", bpy.data.cameras.new("S_Cam"))
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam.data.clip_end = 1500.0
        cam.data.lens = 24.0
        loc = Vector((-14.2, -23.6, 5.25))
        tgt = Vector((-18.2, -20.6, 4.45))
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        fp4 = qa_dir / "set_d_apt_bedroom_int.jpg"
        sc.render.filepath = str(fp4)
        bpy.ops.render.render(write_still=True)
        panels.append(fp4)

    if panels:
        stitch_grid(panels, qa_dir / "real_sets_hero_angles_qa.jpg", cols=2, cell_w=640, cell_h=360)


def main():
    args = parse_args()
    adir = Path(args.assets_dir)
    rdir = Path(args.repo_dir)
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    out = []

    audit_legacy_face_engine(rdir, qa_dir, out)
    audit_preview_expression_sheets(rdir, out)
    audit_all_hair_and_props(rdir, qa_dir, out)
    audit_real_sets_hero_angles(adir, rdir, qa_dir, out)

    txt = "\n".join(out) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
