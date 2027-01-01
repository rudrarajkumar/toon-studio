"""
Surgical Hero-Only Fix (Blender 4.1.1 | INR 0.00 Free CPU):
Touches ONLY hero_main_v6_humanrig.blend/.glb (zero edits to any other dresses or city NPCs):
  1. Logs every mesh in hero_main_v6_humanrig.blend before cleanup.
  2. Extracts the kei_logo texture from the leftover legacy v5 shirt/logo mesh, keys out the sage/grey-green
     background cleanly to alpha=0, crops tightly around the red brush circle + black calligraphy + red stamp,
     and packs it as a crisp square 512x512 RGBA image ('Hero_KeiLogo_CleanRGBA').
  3. Deletes the leftover legacy v5 grey-green shirt mesh (and any legacy cloth/logo remnants) that was
     poking through the back, sleeves & collar of the new Hariso deep-green hoodie!
  4. Projects a clean curved 8x8 quad back decal ('Hero_KeiLogo_BackDecal') +4.5mm proud onto the outer back
     of Hariso_*_WeldedTopSleeves (upright, unmirrored, rigged to spine_02/spine_03 + CORRECTIVE_SMOOTH).
  5. Locks all Hariso hoodie pieces to even Deep Green (#12522C / #0F4826 / #0C3D20) and all pant pieces
     to even Matte Black (#14161A / #0E1014), with crisp white inner hem & drawstrings.
  6. Exports clean REST-POSE .blend (live 2-tone cel), pure REST-POSE matte 2D .glb & 4-panel QA sheet.
"""
import argparse
import math
import sys
import time
from pathlib import Path
import bmesh
import numpy as np
import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import human_rig_core as hrc  # noqa: E402

PROTECT_LOGO_TOKENS = ("kei", "logo", "emblem", "tiger", "backpatch", "back_patch")

KEEP_ANATOMY_TOKENS = (
    "head", "face", "eye", "mouth", "brow", "lash", "hair", "cowlick",
    "hand", "finger", "foot", "shoe", "snk", "sneaker", "sole", "lace",
    "boot", "sock", "body", "skin", "male_base", "female_base", "base_body",
)

LEGACY_CLOTH_TOKENS = (
    "cloth", "top", "hoodie", "hood", "shirt", "jacket", "sweater", "pants",
    "jogger", "sleeve", "pocket", "cuff", "collar", "drawstring", "cord",
    "kei", "logo", "patch", "emblem",
)


def srgb_hex_to_linear(hex_str: str) -> tuple[float, float, float]:
    h = hex_str.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)


DEEP_GREEN_MAIN_SRGB = (0x12 / 255.0, 0x52 / 255.0, 0x2C / 255.0)
DEEP_GREEN_MAIN   = srgb_hex_to_linear("#12522C")
DEEP_GREEN_ACCENT = srgb_hex_to_linear("#0F4826")
DEEP_GREEN_CUFF   = srgb_hex_to_linear("#0C3D20")
BLACK_PANTS_MAIN  = srgb_hex_to_linear("#14161A")
BLACK_PANTS_CUFF  = srgb_hex_to_linear("#0E1014")
INNER_WHITE_HEM   = srgb_hex_to_linear("#F2F4F7")
CORD_WHITE        = srgb_hex_to_linear("#F0F2F5")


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


def detect_local_basis(arm_obj) -> tuple[Vector, Vector, Vector]:
    bl = arm_obj.data.bones.get("upperarm_l") or arm_obj.data.bones.get("thigh_l")
    br = arm_obj.data.bones.get("upperarm_r") or arm_obj.data.bones.get("thigh_r")
    up_v = Vector((0.0, 0.0, 1.0))
    if bl and br:
        left_v = bl.head_local - br.head_local
        left_v.z = 0.0
        if left_v.length > 1e-4:
            left_v.normalize()
            fwd_v = left_v.cross(up_v).normalized()
            right_v = (-left_v).normalized()
            return right_v, fwd_v, up_v
    return Vector((-1.0, 0.0, 0.0)), Vector((0.0, -1.0, 0.0)), up_v


def extract_clean_kei_logo_image() -> tuple[bpy.types.Image | None, str]:
    """
    Finds the kei_logo image anywhere in the file, extracts ONLY the red brush ring + black calligraphy +
    red stamp on a 100% pure transparent (alpha=0) square cropped RGBA image with deep-green edge matting.
    """
    src_img = None
    # 1) Search by name first
    for im in bpy.data.images:
        if im.size[0] > 0 and im.size[1] > 0 and any(k in im.name.lower() for k in PROTECT_LOGO_TOKENS):
            src_img = im
            break
    # 2) Fallback: search materials on non-Hariso, non-face meshes
    if src_img is None:
        for obj in bpy.data.objects:
            if obj.type != "MESH" or obj.name.startswith("Hariso_"):
                continue
            low = obj.name.lower()
            if any(k in low for k in ("face", "eye", "mouth", "head", "hair")):
                continue
            for sl in obj.material_slots:
                m = sl.material
                if m and m.use_nodes and m.node_tree:
                    for n in m.node_tree.nodes:
                        if n.type == "TEX_IMAGE" and n.image and n.image.size[0] > 0:
                            src_img = n.image
                            break
                if src_img:
                    break
            if src_img:
                break

    if src_img is None:
        return None, "WARN: No kei_logo source image found!"

    w, h = src_img.size[0], src_img.size[1]
    arr = np.array(src_img.pixels[:], dtype=np.float32).reshape((h, w, 4))

    # Estimate flat shirt/box background color from image border strip (top, bottom, left, right edges)
    border = np.concatenate([
        arr[0:max(2, h // 20), :, :].reshape(-1, 4),
        arr[h - max(2, h // 20):h, :, :].reshape(-1, 4),
        arr[:, 0:max(2, w // 20), :].reshape(-1, 4),
        arr[:, w - max(2, w // 20):w, :].reshape(-1, 4),
    ], axis=0)
    opaque_b = border[border[:, 3] > 0.5]
    if len(opaque_b) >= 8:
        bg_rgb = np.median(opaque_b[:, :3], axis=0)
        bg_opaque = True
    else:
        bg_rgb = np.array([0.6, 0.65, 0.6], dtype=np.float32)
        bg_opaque = False

    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    if bg_opaque:
        # Color distance from flat sage/green/grey shirt background
        dist_bg = np.sqrt((r - bg_rgb[0]) ** 2 + (g - bg_rgb[1]) ** 2 + (b - bg_rgb[2]) ** 2)
        # Keep vivid red/warm brush strokes & dark black calligraphy crisp; smoothly key flat background!
        is_red_warm = (r - g > 0.08) & (r - b > 0.06)
        is_dark_ink = (0.30 * r + 0.59 * g + 0.11 * b) < 0.38
        # Smooth alpha ramp around background color
        bg_alpha = np.clip((dist_bg - 0.10) / 0.14, 0.0, 1.0)
        emblem_alpha = np.where(is_red_warm | is_dark_ink, np.maximum(bg_alpha, np.clip((dist_bg - 0.05) / 0.09, 0.0, 1.0)), bg_alpha)
        new_a = np.minimum(a, emblem_alpha)
    else:
        new_a = a.copy()

    # Find tight bounding box of the visible emblem (alpha > 0.25)
    ys, xs = np.where(new_a > 0.25)
    if len(xs) < 16:
        # Fallback if threshold was too aggressive
        ys, xs = np.where(new_a > 0.08)

    out_arr = arr.copy()
    out_arr[:, :, 3] = new_a

    # Matte anti-aliased fringe pixels with deep-green hoodie color so ZERO grey/mint halo appears!
    fringe = new_a < 0.72
    if bg_opaque:
        # Blend outer fringe RGB toward deep green proportionally as alpha drops
        blend = np.clip((0.72 - new_a) / 0.72, 0.0, 1.0)
        out_arr[:, :, 0] = out_arr[:, :, 0] * (1.0 - blend) + DEEP_GREEN_MAIN_SRGB[0] * blend
        out_arr[:, :, 1] = out_arr[:, :, 1] * (1.0 - blend) + DEEP_GREEN_MAIN_SRGB[1] * blend
        out_arr[:, :, 2] = out_arr[:, :, 2] * (1.0 - blend) + DEEP_GREEN_MAIN_SRGB[2] * blend
    out_arr[new_a < 0.02, 3] = 0.0

    if len(xs) >= 16:
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        bw, bh = (x1 - x0 + 1), (y1 - y0 + 1)
        side = int(math.ceil(max(bw, bh) * 1.16))  # square crop with 8% margin per side
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        sq = np.zeros((side, side, 4), dtype=np.float32)
        sq[:, :, 0] = DEEP_GREEN_MAIN_SRGB[0]
        sq[:, :, 1] = DEEP_GREEN_MAIN_SRGB[1]
        sq[:, :, 2] = DEEP_GREEN_MAIN_SRGB[2]
        sq[:, :, 3] = 0.0

        sx0 = max(0, cx - side // 2)
        sy0 = max(0, cy - side // 2)
        sx1 = min(w, sx0 + side)
        sy1 = min(h, sy0 + side)
        dx0 = max(0, (side // 2) - (cx - sx0))
        dy0 = max(0, (side // 2) - (cy - sy0))
        cw, ch = sx1 - sx0, sy1 - sy0
        sq[dy0:dy0 + ch, dx0:dx0 + cw, :] = out_arr[sy0:sy1, sx0:sx1, :]
        crop_arr = sq
        crop_note = f"cropped [{x0}..{x1}, {y0}..{y1}] -> square {side}x{side}"
    else:
        crop_arr = out_arr
        crop_note = f"full {w}x{h}"

    ch_h, ch_w = crop_arr.shape[0], crop_arr.shape[1]
    clean_img = bpy.data.images.new("Hero_KeiLogo_CleanRGBA", width=ch_w, height=ch_h, alpha=True)
    clean_img.colorspace_settings.name = "sRGB"
    clean_img.pixels[:] = crop_arr.ravel().tolist()
    clean_img.update()
    if ch_w != 512 or ch_h != 512:
        clean_img.scale(512, 512)
        clean_img.update()
    clean_img.pack()

    cov_pct = float(np.mean(crop_arr[:, :, 3] > 0.25)) * 100.0
    note = (
        f"Extracted '{src_img.name}' ({w}x{h}, bg=({bg_rgb[0]:.2f},{bg_rgb[1]:.2f},{bg_rgb[2]:.2f}), opaque_bg={bg_opaque}) "
        f"-> Hero_KeiLogo_CleanRGBA 512x512 ({crop_note}, emblem_coverage={cov_pct:.1f}%)"
    )
    return clean_img, note


def remove_leftover_legacy_shirt_meshes(arm_obj) -> list[str]:
    """
    Deletes EVERY leftover legacy non-Hariso cloth/shirt/logo mesh (the sage-green v5 hoodie that was
    poking through the back, sleeves & collar!) while strictly protecting Head, Face, Hair, Hands, Shoes & Body.
    """
    removed = []
    for obj in list(bpy.data.objects):
        if obj.type != "MESH" or not obj.data:
            continue
        if obj.name.startswith("Hariso_") or obj.name == "Hero_KeiLogo_BackDecal":
            continue

        low = obj.name.lower()
        mat_names = " ".join((sl.material.name.lower() if sl.material else "") for sl in obj.material_slots)
        comb = f"{low} {mat_names}"

        # Identify whether it carries any legacy cloth or kei_logo tokens
        has_legacy_cloth = any(tok in comb for tok in LEGACY_CLOTH_TOKENS)
        has_logo_img = False
        for sl in obj.material_slots:
            m = sl.material
            if m and m.use_nodes and m.node_tree:
                for n in m.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.image and any(k in n.image.name.lower() for k in PROTECT_LOGO_TOKENS):
                        has_logo_img = True
                        break

        # Never delete Head, Face, Hair, Hands, Shoes, or base skin Body (unless it literally has cloth/shirt/hoodie/kei_logo!)
        is_protected_anatomy = any(tok in low for tok in ("head", "face", "eye", "mouth", "hair", "cowlick", "hand", "finger", "foot", "shoe", "snk", "sneaker", "sole", "lace", "boot", "sock"))
        is_plain_body = low.startswith(("body", "hero_body", "male_base", "base_body", "skin")) and not has_logo_img and not any(k in low for k in ("cloth", "shirt", "hoodie", "top", "pants"))

        if (has_legacy_cloth or has_logo_img) and not is_protected_anatomy and not is_plain_body:
            removed.append(f"{obj.name} ({len(obj.data.polygons)} polys, mats=[{mat_names.strip()}])")
            bpy.data.objects.remove(obj, do_unlink=True)

    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)
    return removed


def build_curved_kei_logo_back_decal(arm_obj, torso_obj, clean_img: bpy.types.Image) -> tuple[bpy.types.Object | None, str]:
    """
    Creates an 8x8 curved quad decal projected +4.5mm proud onto the outer back of Hariso_*_WeldedTopSleeves,
    upright & unmirrored, smoothly weighted to spine_01/spine_02/spine_03 + CORRECTIVE_SMOOTH!
    """
    if torso_obj is None or clean_img is None:
        return None, "SKIPPED decal (missing torso or logo image)"

    right_v, fwd_v, up_v = detect_local_basis(arm_obj)
    back_v = (-fwd_v).normalized()

    p_pel = arm_obj.data.bones["pelvis"].head_local
    p_sp1 = arm_obj.data.bones["spine_01"].head_local
    p_sp2 = arm_obj.data.bones["spine_02"].head_local
    p_sp3 = arm_obj.data.bones["spine_03"].head_local
    p_neck = arm_obj.data.bones["neck_01"].head_local

    # Center cleanly on middle back, safely BELOW the resting hood and ABOVE the waist rib!
    z_mid = p_sp2.z * 0.55 + p_sp3.z * 0.45
    cx, cy = p_pel.x, p_pel.y
    decal_w = 0.165
    decal_h = 0.165
    nx, ny = 8, 8

    # Transform rays into torso_obj local space cleanly
    arm_to_torso = torso_obj.matrix_world.inverted() @ arm_obj.matrix_world
    torso_to_arm = arm_to_torso.inverted()
    fwd_torso = (arm_to_torso.to_3x3() @ fwd_v).normalized()

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    grid_v = []
    hits = 0

    # Fallback back Y depth in case any edge ray misses
    center_orig_t = arm_to_torso @ (Vector((cx, cy, z_mid)) + back_v * 0.60)
    ok_c, loc_c, _, _ = torso_obj.ray_cast(center_orig_t, fwd_torso, distance=1.20)
    fallback_back_depth = ((torso_to_arm @ loc_c) - Vector((cx, cy, z_mid))).dot(back_v) if ok_c else 0.145

    for iy in range(ny + 1):
        v_coord = iy / float(ny)
        row = []
        for ix in range(nx + 1):
            u_coord = ix / float(nx)
            # Looking at the back from behind: u=0 is character's left (-right_v), u=1 is character's right (+right_v)!
            dx = (u_coord - 0.5) * decal_w
            dz = (v_coord - 0.5) * decal_h
            base_pt = Vector((cx, cy, z_mid)) + right_v * dx + up_v * dz
            orig_t = arm_to_torso @ (base_pt + back_v * 0.65)
            hit, hloc_t, hnorm_t, _ = torso_obj.ray_cast(orig_t, fwd_torso, distance=1.25)
            if hit:
                hloc_a = torso_to_arm @ hloc_t
                hnorm_a = (torso_to_arm.to_3x3() @ hnorm_t).normalized()
                if hnorm_a.dot(back_v) < 0.2:
                    hnorm_a = back_v
                p_final = hloc_a + hnorm_a * 0.0045
                hits += 1
            else:
                p_final = base_pt + back_v * (fallback_back_depth + 0.0045)
            row.append((bm.verts.new(p_final), u_coord, v_coord))
        grid_v.append(row)

    for iy in range(ny):
        for ix in range(nx):
            v00, u00, w00 = grid_v[iy][ix]
            v10, u10, w10 = grid_v[iy][ix + 1]
            v11, u11, w11 = grid_v[iy + 1][ix + 1]
            v01, u01, w01 = grid_v[iy + 1][ix]
            f = bm.faces.new((v00, v10, v11, v01))
            uvs = ((u00, w00), (u10, w10), (u11, w11), (u01, w01))
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("Hero_KeiLogo_BackDecal_Mesh")
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    # Build clean alpha-blended matte Principled BSDF material (works identically in Blender 4.1 & GLB!)
    mat = bpy.data.materials.new("Hero_KeiLogo_DecalMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = clean_img
    tn.extension = "CLIP"
    nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tn.outputs["Alpha"], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    if hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    if hasattr(mat, "shadow_method"):
        mat.shadow_method = "NONE"
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = False
    me.materials.append(mat)
    me.update()

    decal_obj = bpy.data.objects.new("Hero_KeiLogo_BackDecal", me)
    for col in arm_obj.users_collection:
        col.objects.link(decal_obj)
    if not decal_obj.users_collection:
        bpy.context.scene.collection.objects.link(decal_obj)
    decal_obj.parent = arm_obj
    decal_obj.parent_type = "OBJECT"
    decal_obj.matrix_parent_inverse = Matrix.Identity(4)
    decal_obj.matrix_basis = Matrix.Identity(4)

    # Smooth spine weights matching Hariso_*_WeldedTopSleeves 1:1
    z_chain = [("pelvis", p_pel.z), ("spine_01", p_sp1.z), ("spine_02", p_sp2.z), ("spine_03", p_sp3.z), ("neck_01", p_neck.z)]
    vg_cache = {}
    for vi, v in enumerate(me.vertices):
        z = v.co.z
        wmap = {}
        if z <= z_chain[0][1]:
            wmap[z_chain[0][0]] = 1.0
        elif z >= z_chain[-1][1]:
            wmap["spine_03"] = 1.0
        else:
            for i in range(len(z_chain) - 1):
                b0, z0 = z_chain[i]
                b1, z1 = z_chain[i + 1]
                if z0 <= z <= z1:
                    t = (z - z0) / max(z1 - z0, 1e-4)
                    if b1 == "neck_01":
                        t *= 0.35
                    wmap[b0] = 1.0 - t
                    wmap[b1] = t
                    break
        for bn, wt in wmap.items():
            if bn in arm_obj.data.bones and wt > 1e-4:
                vg = vg_cache.get(bn) or decal_obj.vertex_groups.new(name=bn)
                vg_cache[bn] = vg
                vg.add([vi], wt, "REPLACE")

    am = decal_obj.modifiers.new(name="Armature", type="ARMATURE")
    am.object = arm_obj
    am.use_deform_preserve_volume = True
    cs = decal_obj.modifiers.new(name="FoldSmooth", type="CORRECTIVE_SMOOTH")
    cs.factor = 0.28
    cs.iterations = 2
    cs.smooth_type = "LENGTH_WEIGHTED"

    return decal_obj, f"Built Hero_KeiLogo_BackDecal ({hits}/{(nx+1)*(ny+1)} rays hit hoodie back @ Z={z_mid:.3f}m, +4.5mm proud)"


def classify_hero_cloth_slot(obj_name: str, mat_name: str) -> str | None:
    if not obj_name.startswith("Hariso_"):
        return None
    comb = f"{obj_name} {mat_name}".lower()
    if "_ink" in comb or "harisoink" in comb:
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
    # Key front-upper sun + gentle back rim sun so back & front views are both evenly lit in QA!
    ld1 = bpy.data.lights.new("HeroQASunFront", type="SUN")
    ld1.energy = 2.6
    lo1 = bpy.data.objects.new("HeroQASunFront", ld1)
    sc.collection.objects.link(lo1)
    lo1.rotation_euler = Euler((math.radians(44), math.radians(16), math.radians(-38)), "XYZ")

    ld2 = bpy.data.lights.new("HeroQASunBack", type="SUN")
    ld2.energy = 1.6
    ld2.use_shadow = False
    lo2 = bpy.data.objects.new("HeroQASunBack", ld2)
    sc.collection.objects.link(lo2)
    lo2.rotation_euler = Euler((math.radians(48), math.radians(-16), math.radians(145)), "XYZ")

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

    report = ["=== SURGICAL HERO-ONLY DEEP GREEN HOODIE + BLACK PANTS + KEI_LOGO REPORT (INR 0.00) ==="]
    before_meshes = [f"{o.name}({len(o.data.polygons)}p)" for o in sorted(bpy.data.objects, key=lambda x: x.name) if o.type == "MESH"]
    report.append(f"MESHES BEFORE ({len(before_meshes)}): {before_meshes}")

    # 1) Extract clean transparent kei_logo RGBA emblem BEFORE deleting legacy v5 grey-green shirt!
    clean_logo_img, logo_note = extract_clean_kei_logo_image()
    report.append(f"\n[STEP 1 - KEI_LOGO EXTRACT] {logo_note}")

    # 2) Delete leftover legacy v5 grey-green shirt & outline remnants that poked through back & sleeves!
    removed = remove_leftover_legacy_shirt_meshes(arm)
    report.append(f"[STEP 2 - REMOVED LEFTOVER LEGACY SHIRT MESHES ({len(removed)})]:")
    for r in removed:
        report.append(f"  - REMOVED: {r}")

    # 3) Project clean curved Hero_KeiLogo_BackDecal onto outer back of Hariso_*_WeldedTopSleeves!
    torso_obj = next((o for o in bpy.data.objects if o.type == "MESH" and "weldedtopsleeves" in o.name.lower() and not o.name.lower().endswith("_ink")), None)
    _, decal_note = build_curved_kei_logo_back_decal(arm, torso_obj, clean_logo_img)
    report.append(f"[STEP 3 - BACK DECAL] {decal_note}")

    # 4) Lock ALL Hariso hoodie pieces to EVEN Deep Green & all pant pieces to EVEN Matte Black!
    slot_palette = {
        "hoodie_main":   DEEP_GREEN_MAIN,
        "hoodie_accent": DEEP_GREEN_ACCENT,
        "hoodie_cuff":   DEEP_GREEN_CUFF,
        "pants_main":    BLACK_PANTS_MAIN,
        "pants_cuff":    BLACK_PANTS_CUFF,
        "inner":         INNER_WHITE_HEM,
        "cord":          CORD_WHITE,
    }
    updated_mats = set()
    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        if obj.type != "MESH" or not obj.data:
            continue
        if "AnimeFold" in obj.data.color_attributes:
            obj.data.color_attributes.remove(obj.data.color_attributes["AnimeFold"])
        for sl in obj.material_slots:
            mat = sl.material
            if not mat:
                continue
            role = classify_hero_cloth_slot(obj.name, mat.name)
            if role is None:
                continue
            if mat.name not in updated_mats:
                set_even_cel_material(mat, slot_palette[role])
                updated_mats.add(mat.name)

    afix = hrc.fix_all_alpha_face_materials()
    after_meshes = [f"{o.name}({len(o.data.polygons)}p)" for o in sorted(bpy.data.objects, key=lambda x: x.name) if o.type == "MESH"]
    tot_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in bpy.data.objects if o.type == "MESH")
    report.append(f"[STEP 4 - COLOR LOCK] Locked {len(updated_mats)} cloth mats (Deep Green #12522C + Matte Black #14161A) | Alpha faces: {afix}")
    report.append(f"MESHES AFTER ({len(after_meshes)}, {tot_tris:,} tris): {after_meshes}")

    # 5) Save CLEAN REST-POSE .blend (live 2-tone cel)
    bpy.ops.wm.save_as_mainfile(filepath=args.out_blend, compress=True)
    report.append(f"SAVED BLEND: {Path(args.out_blend).name} ({Path(args.out_blend).stat().st_size/1024/1024:.2f} MB)")

    # 6) Render 4-Panel QA (Front, Back, Side, 3/4 Walk)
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

    # 7) Re-open CLEAN REST-POSE .blend, switch to pure EVEN Matte Principled BSDF & export GLB!
    bpy.ops.wm.open_mainfile(filepath=args.out_blend)
    hrc.fix_all_alpha_face_materials()
    n_glb = switch_hero_even_mats_to_matte_glb()
    bpy.ops.export_scene.gltf(filepath=args.out_glb, export_format="GLB", export_apply=False)
    report.append(
        f"EXPORTED CLEAN GLB: {Path(args.out_glb).name} ({Path(args.out_glb).stat().st_size/1024/1024:.2f} MB, {n_glb} matte cloth mats)"
    )
    report.append(f"TOTAL FREE CPU TIME: {round(time.time() - t0, 1)}s (INR 0.00)")

    txt = "\n".join(report) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
