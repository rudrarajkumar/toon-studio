import bpy
import bmesh
import math
import os
import sys
import zipfile
import numpy as np
from mathutils import Vector

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import stryga_lookdev_v2 as ld

SUMMARY = []
def slog(msg):
    print(msg)
    SUMMARY.append(msg)

def srgb(c):
    return ld.srgb(c)

def make_simple_mat(name, rgb, rough=0.80, emit_rgb=None, emit_str=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (srgb(rgb[0]), srgb(rgb[1]), srgb(rgb[2]), 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    if emit_rgb and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (srgb(emit_rgb[0]), srgb(emit_rgb[1]), srgb(emit_rgb[2]), 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_str
    return m

def upgrade_character_blend(in_blend, out_blend, out_glb, label):
    bpy.ops.wm.open_mainfile(filepath=in_blend)
    mc, oc = ld.apply_lookdev_to_current_scene(is_character_file=True, add_rigged_outlines=True)

    # Export GLB-compatible shiny Principled version cleanly
    ld.set_glb_export_mode(True)
    bpy.ops.export_scene.gltf(
        filepath=out_glb, export_format='GLB', use_selection=False,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
        export_skins=True, export_animations=True, export_apply=False,
    )
    # Restore full EEVEE 2D-Shine Cel Shader before archiving .blend!
    ld.set_glb_export_mode(False)
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
    bpy.ops.wm.save_as_mainfile(filepath=out_blend, compress=True)
    slog(f"  [SYNCED CHAR] {label:16s} | mats={mc}, outlines={oc} | blend={os.path.getsize(out_blend)/1024/1024:.2f}MB | glb={os.path.getsize(out_glb)/1024/1024:.2f}MB")

def upgrade_all_outfits_zip(in_zip, out_zip, work_dir):
    in_ext = os.path.join(work_dir, "outfits_in")
    out_ext = os.path.join(work_dir, "outfits_out")
    os.makedirs(in_ext, exist_ok=True)
    os.makedirs(out_ext, exist_ok=True)
    with zipfile.ZipFile(in_zip) as zf:
        zf.extractall(in_ext)

    glbs = []
    for r, _, fs in os.walk(in_ext):
        for fn in sorted(fs):
            if fn.lower().endswith(".glb"):
                glbs.append(os.path.join(r, fn))

    upgraded_paths = []
    for gp in glbs:
        bn = os.path.basename(gp)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=gp)
        mc, oc = ld.apply_lookdev_to_current_scene(is_character_file=True, add_rigged_outlines=True)
        ld.set_glb_export_mode(True)
        dst = os.path.join(out_ext, bn)
        bpy.ops.export_scene.gltf(
            filepath=dst, export_format='GLB', use_selection=False,
            export_materials='EXPORT', export_texcoords=True, export_normals=True,
            export_skins=True, export_animations=True, export_apply=False,
        )
        upgraded_paths.append(dst)
        slog(f"  [SYNCED OUTFIT] {bn:32s} | mats={mc}, outlines={oc}")

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in upgraded_paths:
            zf.write(p, arcname=os.path.basename(p))
    slog(f"[PACKED OUTFITS V5] {os.path.basename(out_zip)} ({len(upgraded_paths)} GLBs, {os.path.getsize(out_zip)/1024/1024:.2f} MB)")
    return upgraded_paths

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

def aim_cam(cam, loc, target, lens=42.0):
    cam.location = Vector(loc); cam.data.lens = lens
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def append_blend_at(blend_path, loc, yaw_deg, col):
    with bpy.data.libraries.load(blend_path, link=False) as (df, dt):
        dt.objects = df.objects
    objs = [o for o in dt.objects if o is not None]
    roots = [o for o in objs if o.parent is None]
    for o in objs:
        col.objects.link(o)
        if o.type == 'ARMATURE' and o.animation_data:
            o.animation_data.action = None
    for r in roots:
        r.location = Vector(loc)
        r.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    return objs

def render_lookdev_qa_sheet(out_dir, hero_b, female_b, male_b, outfit_glbs):
    slog("=== Rendering 4-Panel Lookdev V2 Verification Sheet (2D Shine, Sunrays, Lamp Halation & Outfits) ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):
        try:
            sc.render.engine = eng; break
        except TypeError:
            pass
    sc.render.resolution_x, sc.render.resolution_y = 768, 432
    ee = sc.eevee
    for attr, val in (("taa_render_samples", 6), ("use_raytracing", False), ("use_gtao", False),
                      ("shadow_ray_count", 1), ("shadow_step_count", 2), ("shadow_resolution_scale", 0.5)):
        if hasattr(ee, attr):
            try: setattr(ee, attr, val)
            except Exception: pass
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.exposure = -0.05

    # Warm storybook studio world + directional key sun + rim sun!
    w = bpy.data.worlds.new("LookdevWorld"); sc.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (srgb(0.32), srgb(0.36), 0.52, 1.0)
    bg.inputs["Strength"].default_value = 0.55

    key_sun = bpy.data.objects.new("KeySun", bpy.data.lights.new("KeySun", 'SUN'))
    key_sun.data.energy = 2.6; key_sun.data.color = (1.0, 0.94, 0.82)
    key_sun.rotation_euler = (math.radians(48), math.radians(16), math.radians(-38))
    sc.collection.objects.link(key_sun)

    rim_sun = bpy.data.objects.new("RimSun", bpy.data.lights.new("RimSun", 'SUN'))
    rim_sun.data.energy = 1.4; rim_sun.data.color = (1.0, 0.86, 0.62)
    rim_sun.rotation_euler = (math.radians(65), math.radians(0), math.radians(145))
    sc.collection.objects.link(rim_sun)

    # Cozy BluMinty-style Room Corner Stage (warm wall, oak floor, glowing yellow bedside lamp, window!)
    m_wall = make_simple_mat("StageWall", (0.94, 0.78, 0.60), rough=0.82)
    m_wain = make_simple_mat("StageWain", (0.28, 0.60, 0.62), rough=0.78)
    m_flr  = make_simple_mat("StageFloor", (0.78, 0.56, 0.36), rough=0.72)
    m_lamp = make_simple_mat("StageLampGlow", (1.0, 0.92, 0.55), rough=0.4, emit_rgb=(1.0, 0.88, 0.44), emit_str=3.8)
    m_win  = make_simple_mat("StageWinGlow",  (1.0, 0.95, 0.76), rough=0.2, emit_rgb=(1.0, 0.92, 0.68), emit_str=2.6)
    m_base = make_simple_mat("StageLampBase", (0.66, 0.44, 0.78), rough=0.6)
    m_wood = make_simple_mat("StageWood",     (0.68, 0.46, 0.28), rough=0.72)

    ld.upgrade_material_to_2d_shine_toon(m_wall, is_character=False)
    ld.upgrade_material_to_2d_shine_toon(m_wain, is_character=False)
    ld.upgrade_material_to_2d_shine_toon(m_flr,  is_character=False)
    ld.upgrade_material_to_2d_shine_toon(m_base, is_character=True)
    ld.upgrade_material_to_2d_shine_toon(m_wood, is_character=False)

    def box(nm, c, s, mat):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=c)
        o = bpy.context.active_object; o.name = nm; o.scale = s
        o.data.materials.append(mat)
        return o

    box("Stage_Floor", (0, 0, -0.05), (18, 12, 0.1), m_flr)
    box("Stage_BackW", (0, 2.2, 2.2), (18, 0.12, 4.4), m_wall)
    box("Stage_Wains", (0, 2.13, 0.55), (18, 0.04, 1.1), m_wain)
    box("Stage_Win",   (-2.6, 2.11, 2.05), (2.2, 0.06, 1.7), m_win)

    # Practical Glowing Yellow Bedside Lamp on Nightstand (exact oz8jscnaPDo halation test!)
    box("Lamp_Table", (1.65, 1.35, 0.38), (0.62, 0.52, 0.76), m_wood)
    bpy.ops.mesh.primitive_cone_add(vertices=18, radius1=0.14, radius2=0.05, depth=0.22, location=(1.65, 1.35, 0.87))
    bpy.context.active_object.data.materials.append(m_base)
    bpy.ops.mesh.primitive_cone_add(vertices=20, radius1=0.28, radius2=0.14, depth=0.34, location=(1.65, 1.35, 1.18))
    bpy.context.active_object.data.materials.append(m_lamp)
    lamp_pt = bpy.data.objects.new("LampPoint", bpy.data.lights.new("LampPoint", 'POINT'))
    lamp_pt.data.energy = 140.0; lamp_pt.data.color = (1.0, 0.84, 0.45); lamp_pt.data.shadow_soft_size = 0.35
    lamp_pt.location = (1.65, 1.25, 1.15); sc.collection.objects.link(lamp_pt)

    # Modular Diagonal Golden Sunrays streaming from Stage_Win across the characters!
    col_rays = bpy.data.collections.new("ATP_Lookdev_Sunrays")
    sc.collection.children.link(col_rays)
    ld.create_sunray_shaft("Sunray_Main1", (-2.9, 2.0, 2.75), (-0.4, -0.4, 0.0), 1.3, 2.4, col_rays, strength=0.72)
    ld.create_sunray_shaft("Sunray_Main2", (-2.0, 2.0, 2.65), ( 0.6, -0.5, 0.0), 1.1, 2.1, col_rays, strength=0.58)

    ld.setup_cinematic_compositor(sc, glow_threshold=0.86, glow_mix=-0.26, glow_size=8)

    cam = bpy.data.objects.new("QA_Cam", bpy.data.cameras.new("QA_Cam"))
    sc.collection.objects.link(cam); sc.camera = cam

    col_cast = bpy.data.collections.new("QA_Cast")
    sc.collection.children.link(col_cast)
    h_objs = append_blend_at(hero_b,   (0.0, 0.2, 0.0),   0.0, col_cast)
    f_objs = append_blend_at(female_b, (-1.15, 0.5, 0.0), 12.0, col_cast)
    m_objs = append_blend_at(male_b,   ( 0.95, 0.5, 0.0), -14.0, col_cast)

    panels = []
    # Panel 1 (TL): Hero Close-Up (2D shiny specular crescent on hair/face/hoodie + warm rim + crisp outline!)
    aim_cam(cam, (0.35, -1.65, 1.28), (0.0, 0.2, 1.22), lens=50.0)
    p1 = os.path.join(out_dir, "_ld_hero_cu.png"); sc.render.filepath = p1; bpy.ops.render.render(write_still=True); panels.append(p1)

    # Panel 2 (TR): Hero + Female + Male under Diagonal Golden Sunrays & Glowing Practical Lamp!
    aim_cam(cam, (0.15, -3.55, 1.32), (0.15, 0.65, 1.05), lens=36.0)
    p2 = os.path.join(out_dir, "_ld_sunrays_trio.png"); sc.render.filepath = p2; bpy.ops.render.render(write_still=True); panels.append(p2)

    # Panel 3 (BL): Upgraded Outfits Lineup (4 female + 4 male outfits synced with 2D shine & outlines!)
    for o in list(col_cast.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    col_rays.hide_render = True
    sample_outfits = [p for p in outfit_glbs if not os.path.basename(p).startswith("hero_")][:8]
    for oi, op in enumerate(sample_outfits):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=op)
        new_os = [x for x in bpy.data.objects if x not in before]
        # Re-apply EEVEE 2D-Shine nodes onto imported GLB outfits so they show full EEVEE cel look!
        for x in new_os:
            if x.type == 'MESH':
                for mat in x.data.materials:
                    ld.upgrade_material_to_2d_shine_toon(mat, is_character=True)
        roots = [x for x in new_os if x.parent is None]
        px = -3.15 + oi * 0.90
        for r in roots:
            r.location = Vector((px, 0.35, 0.0))
    aim_cam(cam, (0.0, -5.8, 1.45), (0.0, 0.35, 0.92), lens=34.0)
    p3 = os.path.join(out_dir, "_ld_outfits_8.png"); sc.render.filepath = p3; bpy.ops.render.render(write_still=True); panels.append(p3)

    # Panel 4 (BR): Warm Cozy Evening Practical Lamp Halation Test (BluMinty bedroom lamp glow!)
    for o in list(bpy.data.objects):
        if o.name.startswith(("m_", "f_", "Armature", "Root")) or (o.type in ('MESH', 'ARMATURE') and o.location.y < 1.0 and not o.name.startswith(("Stage", "Lamp"))):
            bpy.data.objects.remove(o, do_unlink=True)
    append_blend_at(hero_b, (0.65, 0.55, 0.0), -25.0, col_cast)
    key_sun.data.energy = 0.45; rim_sun.data.energy = 0.65
    bg.inputs["Color"].default_value = (srgb(0.10), srgb(0.11), srgb(0.22), 1.0)
    bg.inputs["Strength"].default_value = 0.35
    lamp_pt.data.energy = 260.0
    aim_cam(cam, (0.95, -2.15, 1.18), (1.05, 0.95, 1.05), lens=42.0)
    p4 = os.path.join(out_dir, "_ld_lamp_glow.png"); sc.render.filepath = p4; bpy.ops.render.render(write_still=True); panels.append(p4)

    out_qa = os.path.join(out_dir, "stryga_lookdev_v2_characters_qa.png")
    stitch_grid_png(panels, cols=2, out_png=out_qa)
    slog(f"[QA RENDERED] {os.path.basename(out_qa)}")

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    in_dir, out_dir = argv[0], argv[1]
    os.makedirs(out_dir, exist_ok=True)
    work_dir = os.path.join(out_dir, "_work")
    os.makedirs(work_dir, exist_ok=True)

    slog("=== PHASE 1: FULL GITHUB CHARACTER & OUTFIT LIBRARY STYLE SYNC (STRYGA LOOKDEV V2) ===")
    hero_out_b   = os.path.join(out_dir, "hero_main_v5_lookdev.blend")
    hero_out_g   = os.path.join(out_dir, "hero_main_v5_lookdev.glb")
    female_out_b = os.path.join(out_dir, "female_base_v5_lookdev.blend")
    female_out_g = os.path.join(out_dir, "female_base_v5_lookdev.glb")
    male_out_b   = os.path.join(out_dir, "male_base_v5_lookdev.blend")
    male_out_g   = os.path.join(out_dir, "male_base_v5_lookdev.glb")
    outfits_zip  = os.path.join(out_dir, "stryga_outfit_engine_v5_lookdev_glbs.zip")

    upgrade_character_blend(os.path.join(in_dir, "hero_main_v4.blend"),   hero_out_b,   hero_out_g,   "hero_main_v5")
    upgrade_character_blend(os.path.join(in_dir, "female_base_v4.blend"), female_out_b, female_out_g, "female_base_v5")
    upgrade_character_blend(os.path.join(in_dir, "male_base_v4.blend"),   male_out_b,   male_out_g,   "male_base_v5")
    outfit_glbs = upgrade_all_outfits_zip(os.path.join(in_dir, "stryga_outfit_engine_v4_glbs.zip"), outfits_zip, work_dir)

    render_lookdev_qa_sheet(out_dir, hero_out_b, female_out_b, male_out_b, outfit_glbs)

    with open(os.path.join(out_dir, "lookdev_v2_sync_summary.txt"), "w") as f:
        f.write("\n".join(SUMMARY) + "\n")

if __name__ == "__main__":
    main()
