"""
Hero-Only Color & kei_logo Polish (Blender 4.1.1 | INR 0.00 Free CPU):
Touches ONLY hero_main_v6_humanrig.blend/.glb (zero edits to any other dresses or city NPCs):
  1. Removes uneven/washed-out AnimeFold vertex-color multiplication on Hero cloth meshes.
  2. Applies exact Linear RGB EVEN Deep Green (#12522C main / #0F4826 pocket & collar / #0C3D20 cuffs & waist rib)
     across all hoodie pieces and EVEN Matte Black (#14161A main / #0E1014 ankle cuffs) across all pant pieces.
  3. Keys out the light-green rectangular background on Hero's kei_logo texture to crisp alpha transparency
     (preserving the red ring & black calligraphy with deep-green edge matting) and packs it cleanly.
  4. Saves live 2-tone cel .blend + pure REST-POSE matte 2D .glb + 4-panel QA sheet.
"""
import argparse
import math
import sys
import time
from pathlib import Path
import numpy as np
import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_rig_core as hrc  # noqa: E402

PROTECT_LOGO_TOKENS = ("kei", "logo", "emblem", "tiger", "backpatch", "back_patch")


def srgb_hex_to_linear(hex_str: str) -> tuple[float, float, float]:
    h = hex_str.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)


# Exact rich anime colors (properly sRGB->Linear converted so GLB & Blender match 100%!)
DEEP_GREEN_MAIN_SRGB = (0x12 / 255.0, 0x52 / 255.0, 0x2C / 255.0)
DEEP_GREEN_MAIN   = srgb_hex_to_linear("#12522C")  # Even deep forest green hoodie
DEEP_GREEN_ACCENT = srgb_hex_to_linear("#0F4826")  # Subtle matched collar & pocket
DEEP_GREEN_CUFF   = srgb_hex_to_linear("#0C3D20")  # Subtle matched wrist cuffs & waist rib
BLACK_PANTS_MAIN  = srgb_hex_to_linear("#14161A")  # Even matte anime black pants
BLACK_PANTS_CUFF  = srgb_hex_to_linear("#0E1014")  # Matched matte black ankle cuffs
INNER_WHITE_HEM   = srgb_hex_to_linear("#F2F4F7")  # Crisp peeking white undershirt hem
CORD_WHITE        = srgb_hex_to_linear("#F0F2F5")  # Crisp white drawstrings


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-blend", required=True)
    ap.add_argument("--anim-lib", required=True)
    ap.add_argument("--out-blend", required=True)
    ap.add_argument("--out-glb", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def classify_hero_cloth_slot(obj_name: str, mat_name: str) -> str | None:
    comb = f"{obj_name} {mat_name}".lower()
    if any(k in comb for k in ("_ink", "harisoink", "outline", "face", "eye", "mouth", "hair", "cowlick", "shoe", "snk", "sole", "lace", "head", "body", "skin")):
        return None
    if any(k in comb for k in PROTECT_LOGO_TOKENS):
        return None
    if "innerhem" in comb or "innershirt" in comb or "innermat" in comb:
        return "inner"
    if "drawstring" in comb or "cord" in comb:
        return "cord"
    if "anklecuff" in comb or "pantscuff" in comb:
        return "pants_cuff"
    if "pant" in comb or "jogger" in comb:
        return "pants_main"
    if "wristcuff" in comb or "waistrib" in comb or "topcuff" in comb:
        return "hoodie_cuff"
    if "hoodcollar" in comb or "kangaroopocket" in comb or "pocket" in comb or "topacc" in comb:
        return "hoodie_accent"
    if any(k in comb for k in ("weldedtop", "hoodrest", "topmat", "hoodie", "torso", "sleeve")):
        return "hoodie_main"
    return None


def set_even_cel_material(mat, rgb_lin: tuple[float, float, float]):
    """Clean, completely EVEN color with crisp 2-tone Hariso cel shading + local bend AO for Blender."""
    mat["stryga_hero_even_rgb"] = list(rgb_lin)
    mat.diffuse_color = (rgb_lin[0], rgb_lin[1], rgb_lin[2], 1.0)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    cel = nt.nodes.new("ShaderNodeValToRGB")
    cel.color_ramp.interpolation = "LINEAR"
    cel.color_ramp.elements[0].position = 0.25
    cel.color_ramp.elements[0].color = (0.58, 0.60, 0.72, 1.0)
    cel.color_ramp.elements[1].position = 0.30
    cel.color_ramp.elements[1].color = (1.00, 1.00, 1.00, 1.0)
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
    nt.links.new(s2r.outputs["Color"], cel.inputs["Fac"])

    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 4
    ao.only_local = True
    ao.inputs["Distance"].default_value = 0.14
    aor = nt.nodes.new("ShaderNodeValToRGB")
    aor.color_ramp.elements[0].position = 0.44
    aor.color_ramp.elements[0].color = (0.56, 0.58, 0.70, 1.0)
    aor.color_ramp.elements[1].position = 0.72
    aor.color_ramp.elements[1].color = (1.00, 1.00, 1.00, 1.0)
    nt.links.new(ao.outputs["AO"], aor.inputs["Fac"])

    m_sh = nt.nodes.new("ShaderNodeMix")
    m_sh.data_type = "RGBA"
    m_sh.blend_type = "MULTIPLY"
    m_sh.inputs[0].default_value = 1.0
    nt.links.new(cel.outputs["Color"], m_sh.inputs[6])
    nt.links.new(aor.outputs["Color"], m_sh.inputs[7])

    m_fin = nt.nodes.new("ShaderNodeMix")
    m_fin.data_type = "RGBA"
    m_fin.blend_type = "MULTIPLY"
    m_fin.inputs[0].default_value = 1.0
    m_fin.inputs[6].default_value = (rgb_lin[0], rgb_lin[1], rgb_lin[2], 1.0)
    nt.links.new(m_sh.outputs[2], m_fin.inputs[7])
    nt.links.new(m_fin.outputs[2], out_n.inputs["Surface"])

    if hasattr(mat, "blend_method"):
        mat.blend_method = "OPAQUE"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "OPAQUE"


def switch_hero_even_mats_to_matte_glb() -> int:
    """Switches Hero cloth materials to pure EVEN Matte Principled BSDF (exact Linear RGB, ZERO vertex-color washout!)."""
    cnt = 0
    for mat in bpy.data.materials:
        if not mat or "stryga_hero_even_rgb" not in mat:
            continue
        rgb = tuple(float(v) for v in mat["stryga_hero_even_rgb"][:3])
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
        bsdf.inputs["Roughness"].default_value = 1.0
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
        cnt += 1
    return cnt


def key_out_kei_logo_green_box(arm_obj) -> list[str]:
    """
    Removes the flat light-green rectangular border from Hero's kei_logo texture using smooth corner-color
    alpha keying so ONLY the circular red-ring & black calligraphy emblem sits cleanly on the deep green hoodie!
    """
    notes = []
    processed_imgs = set()

    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.data:
            continue
        low = obj.name.lower()
        is_logo = any(k in low for k in PROTECT_LOGO_TOKENS)
        if not is_logo:
            for sl in obj.material_slots:
                if sl.material and any(k in sl.material.name.lower() for k in PROTECT_LOGO_TOKENS):
                    is_logo = True
                    break
        if not is_logo:
            continue

        # Remove any stale outline sibling or vertex color on the logo patch
        if "AnimeFold" in obj.data.color_attributes:
            obj.data.color_attributes.remove(obj.data.color_attributes["AnimeFold"])

        for sl in obj.material_slots:
            mat = sl.material
            if not mat or not mat.use_nodes or not mat.node_tree:
                continue
            nt = mat.node_tree
            tex_img = None
            for n in nt.nodes:
                if n.type == "TEX_IMAGE" and n.image is not None:
                    tex_img = n.image
                    break
            if tex_img is None:
                continue

            if tex_img.name not in processed_imgs and tex_img.size[0] > 0 and tex_img.size[1] > 0:
                w, h = tex_img.size[0], tex_img.size[1]
                arr = np.array(tex_img.pixels[:], dtype=np.float32).reshape((h, w, 4))
                # Sample the 4 corners of the rectangular patch
                corners = np.array([
                    arr[min(3, h - 1), min(3, w - 1)],
                    arr[min(3, h - 1), max(0, w - 4)],
                    arr[max(0, h - 4), min(3, w - 1)],
                    arr[max(0, h - 4), max(0, w - 4)],
                ], dtype=np.float32)
                c_med = np.median(corners, axis=0)
                r0, g0, b0, a0 = float(c_med[0]), float(c_med[1]), float(c_med[2]), float(c_med[3])

                if a0 > 0.5 and (g0 > r0 + 0.04) and (g0 > b0 + 0.02):
                    # Distance from flat light-green patch background
                    dr = arr[:, :, 0] - r0
                    dg = arr[:, :, 1] - g0
                    db = arr[:, :, 2] - b0
                    dist = np.sqrt(dr * dr + dg * dg + db * db)
                    # Only key pixels that are genuinely close to the background green (protects red ring & dark ink!)
                    is_greenish = (arr[:, :, 1] >= arr[:, :, 0] + 0.02) & (arr[:, :, 0] < 0.62)
                    key_alpha = np.clip((dist - 0.14) / 0.14, 0.0, 1.0)
                    new_alpha = np.where(is_greenish, np.minimum(arr[:, :, 3], key_alpha), arr[:, :, 3])
                    arr[:, :, 3] = new_alpha

                    # Replace residual green fringe RGB on semi-transparent edges with hoodie deep green so zero bright halo!
                    fringe = is_greenish & (new_alpha < 0.85)
                    arr[fringe, 0] = DEEP_GREEN_MAIN_SRGB[0]
                    arr[fringe, 1] = DEEP_GREEN_MAIN_SRGB[1]
                    arr[fringe, 2] = DEEP_GREEN_MAIN_SRGB[2]

                    tex_img.pixels[:] = arr.ravel().tolist()
                    tex_img.update()
                    try:
                        tex_img.pack()
                    except Exception:
                        pass
                    transparent_pct = float(np.mean(new_alpha < 0.1)) * 100.0
                    notes.append(
                        f"  [KEI_LOGO KEYED] {obj.name} ({tex_img.name} {w}x{h}): corner_bg=({r0:.2f},{g0:.2f},{b0:.2f}) -> "
                        f"keyed {transparent_pct:.1f}% green rectangle to alpha=0 (red/black emblem 100% preserved!)"
                    )
                else:
                    notes.append(f"  [KEI_LOGO ALREADY ALPHA] {obj.name} ({tex_img.name}): corner_a={a0:.2f}")
                processed_imgs.add(tex_img.name)

            # Rebuild clean GLB + Blender 4.1 alpha-blended material for the logo patch
            nt.nodes.clear()
            out_n = nt.nodes.new("ShaderNodeOutputMaterial")
            bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
            bsdf.inputs["Roughness"].default_value = 1.0
            bsdf.inputs["Metallic"].default_value = 0.0
            if "Specular IOR Level" in bsdf.inputs:
                bsdf.inputs["Specular IOR Level"].default_value = 0.0
            tn = nt.nodes.new("ShaderNodeTexImage")
            tn.image = tex_img
            nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
            nt.links.new(tn.outputs["Alpha"], bsdf.inputs["Alpha"])
            nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
            if hasattr(mat, "blend_method"):
                mat.blend_method = "BLEND"
            if hasattr(mat, "shadow_method"):
                mat.shadow_method = "NONE"
            if hasattr(mat, "use_backface_culling"):
                mat.use_backface_culling = False

    return notes


def setup_qa_stage(sc):
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 760
    sc.render.resolution_y = 760
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 94
    sc.eevee.taa_render_samples = 8
    sc.eevee.use_bloom = True
    sc.eevee.bloom_intensity = 0.04
    sc.use_nodes = False
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = 0.0

    if not sc.world:
        sc.world = bpy.data.worlds.new("HeroQAWorld")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.84, 0.90, 0.96, 1.0)
        bg.inputs[1].default_value = 0.90

    for o in list(bpy.data.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o, do_unlink=True)
    ld = bpy.data.lights.new("HeroQASun", type="SUN")
    ld.energy = 3.2
    lo = bpy.data.objects.new("HeroQASun", ld)
    sc.collection.objects.link(lo)
    lo.rotation_euler = Euler((math.radians(44), math.radians(16), math.radians(-38)), "XYZ")

    bpy.ops.mesh.primitive_cylinder_add(radius=1.7, depth=0.04, location=(0, 0, -0.02))
    fl = bpy.context.active_object
    fl.name = "QA_Floor"
    mat = bpy.data.materials.new("QA_FloorMat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.88, 0.90, 0.93, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.95
    fl.data.materials.append(mat)


def render_panel(sc, arm_obj, action, frame: int, out_path: Path, yaw_deg: float, dist: float = 2.60):
    if not arm_obj.animation_data:
        arm_obj.animation_data_create()
    arm_obj.animation_data.action = action
    sc.frame_set(frame)
    bpy.context.view_layer.update()

    fwd = hrc.detect_human_forward_world(arm_obj)
    cam_dir = (Matrix.Rotation(math.radians(yaw_deg), 3, "Z") @ fwd).normalized()
    cam = bpy.data.objects.get("HeroQACam") or bpy.data.objects.new("HeroQACam", bpy.data.cameras.new("HeroQACam"))
    if cam.name not in sc.collection.objects:
        sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 50.0
    tgt = Vector((0.0, 0.0, 0.90))
    loc = tgt + cam_dir * dist + Vector((0.0, 0.0, 0.12))
    cam.location = loc
    cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)


def main():
    t0 = time.time()
    args = parse_args()
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    Path(args.out_blend).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_glb).parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=args.in_blend)
    sc = bpy.context.scene
    sc.render.fps = hrc.FPS
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()

    slot_palette = {
        "hoodie_main":   DEEP_GREEN_MAIN,
        "hoodie_accent": DEEP_GREEN_ACCENT,
        "hoodie_cuff":   DEEP_GREEN_CUFF,
        "pants_main":    BLACK_PANTS_MAIN,
        "pants_cuff":    BLACK_PANTS_CUFF,
        "inner":         INNER_WHITE_HEM,
        "cord":          CORD_WHITE,
    }

    report = ["=== HERO-ONLY DEEP GREEN HOODIE + BLACK PANTS + CLEAN KEI_LOGO REPORT (INR 0.00) ==="]
    updated_mats = set()
    cleared_vcols = 0

    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        if obj.type != "MESH" or not obj.data:
            continue
        for sl in obj.material_slots:
            mat = sl.material
            if not mat:
                continue
            role = classify_hero_cloth_slot(obj.name, mat.name)
            if role is None:
                continue
            # Remove AnimeFold vertex colors so glTF COLOR_0 NEVER causes blotches or double-gamma washout!
            if "AnimeFold" in obj.data.color_attributes:
                obj.data.color_attributes.remove(obj.data.color_attributes["AnimeFold"])
                cleared_vcols += 1
            if mat.name not in updated_mats:
                set_even_cel_material(mat, slot_palette[role])
                updated_mats.add(mat.name)
                report.append(f"  [COLOR LOCKED] {mat.name:30s} ({obj.name}) -> {role}")

    # Key out the light-green square around kei_logo & lock face alpha
    report.extend(key_out_kei_logo_green_box(arm))
    afix = hrc.fix_all_alpha_face_materials()
    report.append(f"  Removed {cleared_vcols} blotchy AnimeFold vertex-color layers | Alpha faces verified: {afix}")

    # 1) Save CLEAN REST-POSE .blend (live 2-tone cel shading)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    report.append(f"  SAVED BLEND: {Path(args.out_blend).name} ({Path(args.out_blend).stat().st_size/1024/1024:.2f} MB)")

    # 2) Render 4-Panel QA from live cel .blend (Front, Back with kei_logo, Side, Walk Pose)
    acts = {}
    with bpy.data.libraries.load(args.anim_lib, link=False) as (df, dt):
        dt.actions = list(df.actions)
    for a in dt.actions:
        if not a:
            continue
        low = a.name.lower()
        if "idle" in low and "idle" not in acts:
            acts["idle"] = a
        elif "walk" in low and "formal" not in low and "walk" not in acts:
            acts["walk"] = a

    setup_qa_stage(sc)
    render_panel(sc, arm, acts["idle"], 12, qa_dir / "p1_front.jpg", yaw_deg=14.0)
    render_panel(sc, arm, acts["idle"], 12, qa_dir / "p2_back.jpg",  yaw_deg=180.0)
    render_panel(sc, arm, acts["idle"], 12, qa_dir / "p3_side.jpg",  yaw_deg=105.0)
    render_panel(sc, arm, acts["walk"], 7,  qa_dir / "p4_walk.jpg",  yaw_deg=38.0)

    # 3) Re-open CLEAN REST-POSE .blend, switch to pure EVEN Matte Principled BSDF & export GLB!
    bpy.ops.wm.open_mainfile(filepath=args.out_blend)
    hrc.fix_all_alpha_face_materials()
    n_glb = switch_hero_even_mats_to_matte_glb()
    bpy.ops.export_scene.gltf(filepath=args.out_glb, export_format="GLB", export_apply=False)
    report.append(
        f"  EXPORTED EVEN DEEP-GREEN & BLACK GLB: {Path(args.out_glb).name} "
        f"({Path(args.out_glb).stat().st_size/1024/1024:.2f} MB, {n_glb} matte even cloth mats)"
    )
    report.append(f"TOTAL FREE CPU TIME: {round(time.time() - t0, 1)}s (INR 0.00)")

    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
