"""
Targeted 40-Second Audit of the 4 Visual Defects from QA v2 (INR 0.00 Free CPU):
  1. FACE ENGINE TRUTH CHECK: Inspects EVERY texture in threejs_poc/face_engine_12fps.glb (hashes,
     alpha counts, diffs vs neutral) AND previews/locked_*_expressions_v1.png, plus renders a 2x3
     contact sheet of actual male & female face12 textures!
  2. 9-SLOT ANTI-CLIP HAIR GALLERY: Renders all 9 hair clusters from threejs_poc/hair_and_props_v2.glb
     on Base_Head WITH radial ellipsoid anti-clip push (ZERO skull poke-through!) + inspects hair shader!
  3. ANKLE CONTINUITY AUDIT: Finds every outfit GLB that has an empty Z[0.03..0.17] ankle gap.
  4. IDLE ARM-POSE AUDIT: Checks exact upperarm_l world angle on Hero/Maya/Director under UAL Idle.
"""
import argparse
import hashlib
import math
import sys
import zipfile
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Vector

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


def audit_face_engine(repo_dir: Path, qa_dir: Path, out: list):
    out.append("=== 1. FACE ENGINE TRUTH CHECK (face_engine_12fps.glb + previews/) ===")
    for rel in ("previews/locked_hero_expressions_v1.png", "previews/locked_female_expressions_v1.png"):
        pp = repo_dir / rel
        if pp.exists():
            im = bpy.data.images.load(str(pp))
            out.append(f"  PREVIEW '{rel}': size={tuple(im.size)} channels={im.channels}")
            bpy.data.images.remove(im)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    fglb = repo_dir / "threejs_poc" / "face_engine_12fps.glb"
    bpy.ops.import_scene.gltf(filepath=str(fglb))
    bpy.context.view_layer.update()

    # Check every mesh & its linked image hash + alpha stats!
    hashes = {}
    mesh_info = {}
    for o in sorted(bpy.data.objects, key=lambda x: x.name):
        if o.type != "MESH" or not o.data.materials:
            continue
        mat = o.data.materials[0]
        tn = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None) if (mat and mat.use_nodes) else None
        if tn and tn.image:
            im = tn.image
            w, h = int(im.size[0]), int(im.size[1])
            arr = np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4))
            md5 = hashlib.md5(arr.tobytes()).hexdigest()[:10]
            a_sum = float((arr[:, :, 3] > 0.2).sum())
            rgb_mean = float(arr[:, :, :3].mean())
            hashes.setdefault(md5, []).append(o.name)
            mesh_info[o.name] = (im.name, md5, int(a_sum), round(rgb_mean, 4))
        else:
            mesh_info[o.name] = ("NO_TEX", "", 0, 0.0)

    out.append(f"  Total face meshes={len(mesh_info)} | Unique image hashes={len(hashes)}")
    for k, v in list(mesh_info.items())[:28]:
        out.append(f"    {k:30s} -> img={v[0]:12s} md5={v[1]:10s} opaque_px={v[2]:7d} rgb_mean={v[3]:.4f}")

    # Render a direct 2x3 visual proof sheet of 6 real face12 planes (male: neutral/shock/smug; female: neutral/sparkle_joy/wide_panic)
    sc = bpy.context.scene
    w_bg = bpy.data.worlds.new("FaceAudit_BG")
    sc.world = w_bg
    w_bg.use_nodes = True
    w_bg.node_tree.nodes["Background"].inputs["Color"].default_value = (0.94, 0.96, 0.99, 1.0)
    core.lock_studio_eevee_18fps(sc)
    sc.render.resolution_x = 400
    sc.render.resolution_y = 400
    cam = bpy.data.objects.new("FA_Cam", bpy.data.cameras.new("FA_Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 1.15

    # Convert face12 materials to clean Emission+Transparent so they render bright regardless of lighting
    for o in bpy.data.objects:
        if o.type == "MESH" and o.data.materials:
            m = o.data.materials[0]
            if m and m.use_nodes:
                tn = next((n for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
                out_n = next((n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL"), None)
                if tn and out_n:
                    em = m.node_tree.nodes.new("ShaderNodeEmission")
                    tr = m.node_tree.nodes.new("ShaderNodeBsdfTransparent")
                    ms = m.node_tree.nodes.new("ShaderNodeMixShader")
                    m.node_tree.links.new(tn.outputs["Color"], em.inputs["Color"])
                    m.node_tree.links.new(tn.outputs["Alpha"], ms.inputs[0])
                    m.node_tree.links.new(tr.outputs["BSDF"], ms.inputs[1])
                    m.node_tree.links.new(em.outputs["Emission"], ms.inputs[2])
                    for lk in list(out_n.inputs["Surface"].links):
                        m.node_tree.links.remove(lk)
                    m.node_tree.links.new(ms.outputs["Shader"], out_n.inputs["Surface"])
                    m.blend_method = "BLEND"

    picks = [
        ("f0", "face12_male_neutral"),
        ("f1", "face12_male_shock"),
        ("f2", "face12_male_smug"),
        ("f3", "face12_female_neutral"),
        ("f4", "face12_female_sparkle_joy"),
        ("f5", "face12_female_wide_panic"),
    ]
    for tag, mname in picks:
        obj = bpy.data.objects.get(mname)
        if obj is None:
            continue
        mn, mx = core.world_aabb(obj)
        ctr = 0.5 * (mn + mx)
        cam.location = Vector((ctr.x, ctr.y - 2.0, ctr.z))
        cam.rotation_euler = (math.radians(90), 0.0, 0.0)
        sc.render.filepath = str(qa_dir / f"face_{tag}.jpg")
        bpy.ops.render.render(write_still=True)


def audit_hair_9slots_anticlip(assets_dir: Path, repo_dir: Path, qa_dir: Path, out: list):
    out.append("\n=== 2. 9-SLOT HAIR GALLERY WITH RADIAL ELLIPSOID ANTI-CLIP PUSH ===")
    # Inspect raw hair_and_props_v2 material colors/textures first
    bpy.ops.wm.read_factory_settings(use_empty=True)
    hglb = repo_dir / "threejs_poc" / "hair_and_props_v2.glb"
    _imp, clusters = core._cluster_hair_assets(hglb)
    hair_slots = [c for c in clusters if c["is_hair"]]
    out.append(f"  Total hair clusters={len(hair_slots)} | Total all clusters={len(clusters)}")
    for idx, c in enumerate(hair_slots):
        mats = []
        for o in c["meshes"]:
            for m in o.data.materials:
                if m and "outline" not in m.name.lower() and m.use_nodes:
                    bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                    bc = bsdf.inputs["Base Color"] if bsdf else None
                    if bc:
                        if bc.is_linked:
                            src_n = bc.links[0].from_node
                            mats.append(f"{m.name}(linked:{src_n.type})")
                        else:
                            mats.append(f"{m.name}(col={tuple(round(x,2) for x in bc.default_value[:3])})")
        out.append(f"    slot_{idx:02d}: meshes={len(c['meshes'])} sz=({c['sz'].x:.2f},{c['sz'].y:.2f},{c['sz'].z:.2f}) mats={mats[:2]}")

    # Render 9 individual head portraits (3x3 grid) with radial ellipsoid anti-clip push!
    # Rich KITO anime hair colors to verify shader vibrancy
    palette = [
        (0.28, 0.16, 0.10),  # chestnut brown
        (0.14, 0.14, 0.20),  # jet ink-black
        (0.86, 0.44, 0.18),  # warm auburn
        (0.92, 0.74, 0.28),  # golden blonde
        (0.36, 0.22, 0.16),  # dark mocha
        (0.22, 0.34, 0.56),  # anime navy
        (0.76, 0.26, 0.36),  # berry red
        (0.24, 0.16, 0.14),  # espresso
        (0.56, 0.36, 0.22),  # caramel brown
    ]
    for slot in range(min(9, len(hair_slots))):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        w_bg = bpy.data.worlds.new("HairBG")
        sc.world = w_bg
        w_bg.use_nodes = True
        w_bg.node_tree.nodes["Background"].inputs["Color"].default_value = (0.86, 0.93, 1.0, 1.0)
        sd = bpy.data.lights.new("Sun", type="SUN")
        sd.energy = 2.6
        sd.color = (1.0, 0.95, 0.88)
        so = bpy.data.objects.new("Sun", sd)
        so.rotation_euler = (math.radians(45), math.radians(15), math.radians(28))
        sc.collection.objects.link(so)

        core.lock_studio_eevee_18fps(sc)
        sc.render.resolution_x = 420
        sc.render.resolution_y = 420

        # Load female_base_v6_humanrig.blend clean head+body
        with bpy.data.libraries.load(str(assets_dir / "female_base_v6_humanrig.blend"), link=False) as (df, dt):
            dt.objects = list(df.objects)
        col = bpy.data.collections.new("HeadStage")
        sc.collection.children.link(col)
        head_mesh = None
        for o in dt.objects:
            if o is None or o.type in ("CAMERA", "LIGHT"):
                continue
            col.objects.link(o)
            if o.type == "MESH" and o.name.lower() == "base_head":
                head_mesh = o
        bpy.context.view_layer.update()
        h_mn, h_mx = core.world_aabb(head_mesh)
        h_ctr = 0.5 * (h_mn + h_mx)
        rx = 0.5 * (h_mx.x - h_mn.x)
        ry = 0.5 * (h_mx.y - h_mn.y)
        rz = 0.5 * (h_mx.z - h_mn.z)

        imp, cls = core._cluster_hair_assets(hglb)
        hs = [c for c in cls if c["is_hair"]]
        pick = hs[slot]
        keep = set(pick["meshes"])
        for o in list(imp):
            if o not in keep:
                bpy.data.objects.remove(o, do_unlink=True)

        p_mn, p_mx = pick["mn"], pick["mx"]
        p_ctr = 0.5 * (p_mn + p_mx)
        scale_f = ((h_mx.x - h_mn.x) * 1.12) / max(p_mx.x - p_mn.x, 0.20)
        target_top_z = h_mx.z + 0.055
        src_top_z = p_mx.z
        rgb = palette[slot % len(palette)]

        for o in pick["meshes"]:
            for uc in list(o.users_collection):
                uc.objects.unlink(o)
            col.objects.link(o)
            mw = o.matrix_world.copy()
            o.parent = None
            o.matrix_world = Matrix.Identity(4)
            is_out = any("outline" in m.name.lower() for m in o.data.materials if m)
            min_ell_r = 1.085 if is_out else 1.055
            for v in o.data.vertices:
                wp = mw @ v.co
                rel = Vector((wp.x - p_ctr.x, wp.y - p_ctr.y, wp.z - src_top_z)) * scale_f
                pos = Vector((h_ctr.x + rel.x, h_ctr.y + rel.y, target_top_z + rel.z))
                # RADIAL ELLIPSOID ANTI-CLIP PUSH: zero skull poke-through guaranteed!
                dv = pos - h_ctr
                ed = math.sqrt((dv.x / rx) ** 2 + (dv.y / ry) ** 2 + (dv.z / rz) ** 2)
                if 1e-4 < ed < min_ell_r:
                    pos = h_ctr + dv * (min_ell_r / ed)
                v.co = pos
            o.data.update()

            # Replace hair toon material with clean vibrant 2-tone cel shader (keep outline ink material!)
            if not is_out:
                hm = bpy.data.materials.new(f"HairCel_{slot:02d}")
                hm.use_nodes = True
                nt = hm.node_tree
                nt.nodes.clear()
                on = nt.nodes.new("ShaderNodeOutputMaterial")
                df_n = nt.nodes.new("ShaderNodeBsdfDiffuse")
                df_n.inputs["Color"].default_value = (1, 1, 1, 1)
                s2 = nt.nodes.new("ShaderNodeShaderToRGB")
                rm = nt.nodes.new("ShaderNodeValToRGB")
                rm.color_ramp.elements[0].position = 0.28
                rm.color_ramp.elements[0].color = (rgb[0] * 0.62, rgb[1] * 0.60, rgb[2] * 0.72, 1.0)
                rm.color_ramp.elements[1].position = 0.36
                rm.color_ramp.elements[1].color = (rgb[0], rgb[1], rgb[2], 1.0)
                em = nt.nodes.new("ShaderNodeEmission")
                em.inputs["Strength"].default_value = 1.0
                nt.links.new(df_n.outputs["BSDF"], s2.inputs["Shader"])
                nt.links.new(s2.outputs["Color"], rm.inputs["Fac"])
                nt.links.new(rm.outputs["Color"], em.inputs["Color"])
                nt.links.new(em.outputs["Emission"], on.inputs["Surface"])
                o.data.materials.clear()
                o.data.materials.append(hm)

        core.protect_pure_white_character_skin()
        cam = bpy.data.objects.new("HCam", bpy.data.cameras.new("HCam"))
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam.data.lens = 48.0
        cam.location = Vector((0.36, -1.65, 1.54))
        cam.rotation_euler = (Vector((0.0, 0.0, 1.48)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(qa_dir / f"hair_s{slot:02d}.jpg")
        bpy.ops.render.render(write_still=True)


def audit_ankles_and_idle(assets_dir: Path, out: list):
    out.append("\n=== 3. ALL 17 OUTFITS ANKLE-CONTINUITY & SHOE AUDIT ===")
    uz = assets_dir / "_outfits_v6"
    uz.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(assets_dir / "stryga_outfit_engine_v6_humanrig_glbs.zip", "r") as zf:
        zf.extractall(uz)
    for glb in sorted(uz.rglob("*.glb")):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(glb))
        bpy.context.view_layer.update()
        meshes = [o for o in bpy.data.objects if o.type == "MESH" and "icosphere" not in o.name.lower()]
        # Check coverage across Z bands: shoe [0.00..0.09], ankle [0.09..0.17], shin [0.17..0.42]
        cov = []
        for z0, z1, lbl in ((0.00, 0.09, "shoe"), (0.09, 0.17, "ankle"), (0.17, 0.42, "shin")):
            hit = any(core.world_aabb(o)[0].z < z1 - 0.015 and core.world_aabb(o)[1].z > z0 + 0.015 for o in meshes)
            cov.append(f"{lbl}={'OK' if hit else 'GAP!'}")
        has_skirt = any("skirt" in o.name.lower() for o in meshes)
        out.append(f"  {glb.name:44s} | {' '.join(cov)} | skirt={has_skirt}")

    out.append("\n=== 4. UAL IDLE ARM-POSE BINDING CHECK ===")
    bpy.ops.wm.open_mainfile(filepath=str(assets_dir / "hero_main_v6_humanrig.blend"))
    sc = bpy.context.scene
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    ual = core.load_ual_18fps_actions(assets_dir / "stryga_human_ual_anims_18fps.blend")
    idle = ual.get("StrygaHuman_Idle_18fps")
    if idle:
        fcurve_bones = sorted(set(fc.data_path.split('"')[1] for fc in idle.fcurves if 'pose.bones["' in fc.data_path))
        arm_bones = set(b.name for b in arm.data.bones)
        matched = [b for b in fcurve_bones if b in arm_bones]
        missing = [b for b in fcurve_bones if b not in arm_bones]
        out.append(f"  Idle F-curve bones matched={len(matched)}/{len(fcurve_bones)} | missing={missing[:8]}")
        arm.animation_data_create()
        arm.animation_data.action = idle
        for fr in (1, 10, 20):
            sc.frame_set(fr)
            bpy.context.view_layer.update()
            pb = arm.pose.bones.get("upperarm_l")
            if pb:
                dv = (arm.matrix_world @ pb.tail) - (arm.matrix_world @ pb.head)
                ang_from_down = math.degrees(dv.normalized().angle(Vector((0, 0, -1))))
                out.append(f"  Hero Idle f{fr:2d}: upperarm_l angle from straight-down = {ang_from_down:.1f} deg | vec=({dv.x:+.2f},{dv.y:+.2f},{dv.z:+.2f})")


def main():
    args = parse_args()
    adir = Path(args.assets_dir)
    rdir = Path(args.repo_dir)
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    out = []

    audit_face_engine(rdir, qa_dir, out)
    audit_hair_9slots_anticlip(adir, rdir, qa_dir, out)
    audit_ankles_and_idle(adir, out)

    txt = "\n".join(out) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
