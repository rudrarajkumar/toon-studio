import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw

# =========================================================================
# LOCKED STRYGA LAB PALETTE (sRGB hex -> Linear RGB)
# =========================================================================
def hex_to_linear(hex_str):
    h = hex_str.lstrip("#")
    r, g, b = (int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))
    def s2l(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (s2l(r), s2l(g), s2l(b), 1.0)

INK_HEX = "#2B164A"
INK_RGBA = (43, 22, 74, 255)
INK_LIN = hex_to_linear(INK_HEX)
BLUSH_RGBA = (242, 156, 186, 185)
SWEAT_FILL = (212, 238, 255, 255)
MOUTH_DARK = (108, 30, 62, 255)
TONGUE_PINK = (232, 108, 140, 255)
KEY_DIR = Vector((-0.56, -0.58, 0.59)).normalized()

EXPRESSIONS = [
    "neutral", "smug", "wide_panic", "shock",
    "cringe", "sparkle_joy", "laugh", "skeptical",
    "sad_quiet", "relieved", "vis_A", "vis_O",
]

# =========================================================================
# 1024x1024 SUPERSAMPLED FACE & EYE TEXTURE GENERATOR (2048 -> 1024 LANCZOS)
# =========================================================================
def _draw_thick_arc(draw, pts, width, fill=INK_RGBA):
    if len(pts) < 2:
        return
    draw.line(pts, fill=fill, width=width, joint="curve")
    r = width * 0.5
    for x, y in (pts[0], pts[-1]):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)

def _quad_curve(p0, p1, p2, steps=20):
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        out.append((x, y))
    return out

def _draw_sweat_drop(draw, cx, cy, s):
    # Clean cartoon teardrop on viewer-left temple
    top = (cx, cy - 36 * s)
    pts = [
        top,
        (cx + 16 * s, cy - 6 * s),
        (cx + 22 * s, cy + 16 * s),
        (cx + 14 * s, cy + 32 * s),
        (cx, cy + 36 * s),
        (cx - 14 * s, cy + 32 * s),
        (cx - 22 * s, cy + 16 * s),
        (cx - 16 * s, cy - 6 * s),
    ]
    draw.polygon(pts, fill=SWEAT_FILL)
    _draw_thick_arc(draw, pts + [top], int(10 * s), INK_RGBA)
    # tiny white glint
    draw.ellipse((cx - 8 * s, cy + 4 * s, cx + 1 * s, cy + 18 * s), fill=(255, 255, 255, 230))

def _draw_blush(draw, cx, cy, s):
    rx, ry = 48 * s, 21 * s
    draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=BLUSH_RGBA)

def _draw_peanut_teeth(draw, cx, cy, s):
    # Wavy clenched peanut teeth (wide_panic & cringe)
    w, h = 112 * s, 44 * s
    # Outer white peanut shape via overlapping circles + center bridge
    draw.ellipse((cx - w, cy - h, cx - 10 * s, cy + h), fill=(255, 255, 255, 255), outline=INK_RGBA, width=int(13 * s))
    draw.ellipse((cx + 10 * s, cy - h, cx + w, cy + h), fill=(255, 255, 255, 255), outline=INK_RGBA, width=int(13 * s))
    draw.rectangle((cx - 48 * s, cy - h * 0.72, cx + 48 * s, cy + h * 0.72), fill=(255, 255, 255, 255))
    draw.line([(cx - 46 * s, cy - h * 0.72), (cx + 46 * s, cy - h * 0.72)], fill=INK_RGBA, width=int(13 * s))
    draw.line([(cx - 46 * s, cy + h * 0.72), (cx + 46 * s, cy + h * 0.72)], fill=INK_RGBA, width=int(13 * s))
    # Middle clenched bite line
    draw.line([(cx - w + 18 * s, cy), (cx + w - 18 * s, cy)], fill=INK_RGBA, width=int(9 * s))

def _draw_open_mouth(draw, cx, cy, w, h, s, happy=True):
    # Rounded D-mouth or O-mouth with dark interior & pink tongue
    box = (cx - w, cy - h, cx + w, cy + h)
    if happy:
        draw.pieslice(box, 0, 180, fill=MOUTH_DARK, outline=INK_RGBA, width=int(14 * s))
        draw.line([(cx - w, cy), (cx + w, cy)], fill=INK_RGBA, width=int(14 * s))
        tbox = (cx - w * 0.62, cy + h * 0.25, cx + w * 0.62, cy + h * 1.05)
        draw.pieslice(tbox, 180, 360, fill=TONGUE_PINK)
        draw.arc(box, 0, 180, fill=INK_RGBA, width=int(14 * s))
    else:
        draw.ellipse(box, fill=MOUTH_DARK, outline=INK_RGBA, width=int(14 * s))
        tbox = (cx - w * 0.58, cy + h * 0.08, cx + w * 0.58, cy + h * 0.88)
        draw.ellipse(tbox, fill=TONGUE_PINK)
        draw.ellipse(box, outline=INK_RGBA, width=int(14 * s))

def _draw_single_eye(target_img, draw, ex, ey, s, side, mode, female=False):
    """
    side: -1 = viewer left, +1 = viewer right
    mode: 'half', 'smug', 'wide', 'shock', 'joy', 'sad', 'skept_L', 'skept_R'
    """
    rx = 66 * s
    ry = 76 * s
    cut_top = 0.26  # fraction cut from top by heavy flat upper lid
    lid_tilt = 0.0

    if mode == "half":
        rx, ry, cut_top = 64 * s, 70 * s, 0.30
    elif mode == "smug":
        rx, ry, cut_top = 64 * s, 60 * s, 0.44
    elif mode == "wide":
        rx, ry, cut_top = 74 * s, 86 * s, 0.0
    elif mode == "shock":
        rx, ry, cut_top = 70 * s, 84 * s, 0.0
    elif mode == "joy":
        rx, ry, cut_top = 72 * s, 84 * s, 0.0
    elif mode == "sad":
        rx, ry, cut_top = 64 * s, 66 * s, 0.32
        lid_tilt = -0.22 * side
    elif mode == "skept_L":
        rx, ry, cut_top = 64 * s, 64 * s, 0.38
    elif mode == "skept_R":
        rx, ry, cut_top = 64 * s, 68 * s, 0.32

    # Base dark purple iris oval
    eye_img = Image.new("RGBA", target_img.size, (0, 0, 0, 0))
    ed = ImageDraw.Draw(eye_img)
    ed.ellipse((ex - rx, ey - ry, ex + rx, ey + ry), fill=INK_RGBA)

    # Double crisp white catchlights (big upper-left, small lower-right)
    sp1_r = (24 if mode in ("wide", "joy", "shock") else 18) * s
    sp2_r = (11 if mode in ("wide", "joy", "shock") else 9) * s
    sp1_x, sp1_y = ex - rx * 0.26, ey - ry * (0.14 if cut_top > 0 else 0.24)
    sp2_x, sp2_y = ex + rx * 0.30, ey + ry * 0.22
    ed.ellipse((sp1_x - sp1_r, sp1_y - sp1_r, sp1_x + sp1_r, sp1_y + sp1_r), fill=(255, 255, 255, 255))
    ed.ellipse((sp2_x - sp2_r, sp2_y - sp2_r, sp2_x + sp2_r, sp2_y + sp2_r), fill=(255, 255, 255, 255))

    # Apply upper eyelid clip for half-lidded expressions
    lid_y = ey - ry + (2 * ry * cut_top)
    if cut_top > 0.0:
        # Erase above the tilted eyelid line cleanly
        mask = Image.new("L", target_img.size, 255)
        md = ImageDraw.Draw(mask)
        dy = lid_tilt * rx * 1.4
        poly = [
            (ex - rx * 1.8, ey - ry * 2.0),
            (ex + rx * 1.8, ey - ry * 2.0),
            (ex + rx * 1.8, lid_y + dy),
            (ex - rx * 1.8, lid_y - dy),
        ]
        md.polygon(poly, fill=0)
        eye_img.putalpha(Image.composite(eye_img.getchannel("A"), Image.new("L", target_img.size, 0), mask))

    target_img.alpha_composite(eye_img)

    # Thick rounded upper eyelid bar for half-lidded modes
    if cut_top > 0.0:
        dy = lid_tilt * rx * 1.4
        bar_w = int(20 * s)
        _draw_thick_arc(draw, [(ex - rx * 1.30, lid_y - dy), (ex + rx * 1.30, lid_y + dy)], bar_w, INK_RGBA)

    # Female winged tapered outer eyelashes (exact match to 1000326789.png & 1000326791.png)
    if female:
        if cut_top > 0.0:
            dy = lid_tilt * rx * 1.4
            ox = ex + side * (rx * 1.18)
            oy = lid_y + (dy if side > 0 else -dy)
            # Primary tapered wing flick up-outward + secondary fine lash
            wing = [(ox - side * 8 * s, oy + 4 * s), (ox + side * 44 * s, oy - 16 * s), (ox + side * 14 * s, oy + 14 * s)]
            draw.polygon(wing, fill=INK_RGBA)
            wing2 = [(ox - side * 4 * s, oy + 16 * s), (ox + side * 30 * s, oy + 6 * s), (ox + side * 4 * s, oy + 24 * s)]
            draw.polygon(wing2, fill=INK_RGBA)
        else:
            ox = ex + side * (rx * 0.88)
            oy = ey - ry * 0.34
            wing = [(ox - side * 6 * s, oy), (ox + side * 42 * s, oy - 24 * s), (ox + side * 12 * s, oy + 14 * s)]
            draw.polygon(wing, fill=INK_RGBA)
            wing2 = [(ox - side * 2 * s, oy + 16 * s), (ox + side * 34 * s, oy + 2 * s), (ox + side * 8 * s, oy + 26 * s)]
            draw.polygon(wing2, fill=INK_RGBA)

    # Panic under-eye tension line
    if mode == "wide":
        pts = _quad_curve((ex - rx * 0.65, ey + ry + 18 * s), (ex, ey + ry + 34 * s), (ex + rx * 0.65, ey + ry + 18 * s))
        _draw_thick_arc(draw, pts, int(9 * s), INK_RGBA)


def generate_expression_textures(out_dir: Path, female: bool):
    """Generates paired (face_base, face_eyes) 1024x1024 PNGs for all 12 locked expressions."""
    tex_dir = out_dir / ("textures_female" if female else "textures_hero")
    tex_dir.mkdir(parents=True, exist_ok=True)
    S = 2048
    sc = S / 1024.0  # 2x supersampling
    exL, exR = 0.345 * S, 0.655 * S
    ey = 0.495 * S
    by = 0.345 * S
    my = 0.690 * S
    bw = int(22 * sc)

    paths = {}
    for expr in EXPRESSIONS:
        base_img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        eyes_img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        bd = ImageDraw.Draw(base_img)
        ed = ImageDraw.Draw(eyes_img)
        has_movable_eyes = True

        # --- EYEBROWS (on Face_Base) ---
        if expr == "neutral":
            _draw_thick_arc(bd, _quad_curve((exL - 74 * sc, by + 6 * sc), (exL, by - 6 * sc), (exL + 74 * sc, by + 4 * sc)), bw)
            _draw_thick_arc(bd, _quad_curve((exR - 74 * sc, by + 4 * sc), (exR, by - 6 * sc), (exR + 74 * sc, by + 6 * sc)), bw)
        elif expr == "smug":
            _draw_thick_arc(bd, _quad_curve((exL - 72 * sc, by - 6 * sc), (exL, by - 36 * sc), (exL + 72 * sc, by - 6 * sc)), bw)
            _draw_thick_arc(bd, _quad_curve((exR - 72 * sc, by + 18 * sc), (exR, by + 8 * sc), (exR + 72 * sc, by + 14 * sc)), bw)
        elif expr in ("wide_panic", "vis_A"):
            _draw_thick_arc(bd, _quad_curve((exL - 72 * sc, by + 26 * sc), (exL, by - 4 * sc), (exL + 64 * sc, by - 42 * sc)), bw)
            _draw_thick_arc(bd, _quad_curve((exR - 64 * sc, by - 42 * sc), (exR, by - 4 * sc), (exR + 72 * sc, by + 26 * sc)), bw)
        elif expr in ("shock", "vis_O"):
            _draw_thick_arc(bd, _quad_curve((exL - 62 * sc, by - 4 * sc), (exL, by - 58 * sc), (exL + 62 * sc, by - 12 * sc)), bw)
            _draw_thick_arc(bd, _quad_curve((exR - 62 * sc, by - 12 * sc), (exR, by - 58 * sc), (exR + 62 * sc, by - 4 * sc)), bw)
        elif expr == "cringe":
            _draw_thick_arc(bd, _quad_curve((exL - 74 * sc, by + 6 * sc), (exL, by - 8 * sc), (exL + 64 * sc, by - 34 * sc)), bw)
            _draw_thick_arc(bd, _quad_curve((exR - 64 * sc, by - 34 * sc), (exR, by - 8 * sc), (exR + 74 * sc, by + 6 * sc)), bw)
        elif expr in ("sparkle_joy", "laugh", "relieved"):
            lift = 36 * sc if expr == "sparkle_joy" else 28 * sc
            _draw_thick_arc(bd, _quad_curve((exL - 64 * sc, by + 4 * sc), (exL, by - lift), (exL + 64 * sc, by + 4 * sc)), bw)
            _draw_thick_arc(bd, _quad_curve((exR - 64 * sc, by + 4 * sc), (exR, by - lift), (exR + 64 * sc, by + 4 * sc)), bw)
        elif expr == "skeptical":
            _draw_thick_arc(bd, _quad_curve((exL - 70 * sc, by - 4 * sc), (exL, by - 48 * sc), (exL + 70 * sc, by - 8 * sc)), bw)
            _draw_thick_arc(bd, [(exR - 74 * sc, by + 20 * sc), (exR + 74 * sc, by + 20 * sc)], bw)
        elif expr == "sad_quiet":
            _draw_thick_arc(bd, _quad_curve((exL - 68 * sc, by + 26 * sc), (exL, by + 4 * sc), (exL + 64 * sc, by - 26 * sc)), bw)
            _draw_thick_arc(bd, _quad_curve((exR - 64 * sc, by - 26 * sc), (exR, by + 4 * sc), (exR + 68 * sc, by + 26 * sc)), bw)

        # --- CHEEK BLUSH & SWEAT DROP ---
        if expr in ("sparkle_joy", "laugh", "relieved", "sad_quiet", "vis_A"):
            _draw_blush(bd, exL - 52 * sc, ey + 96 * sc, sc)
            _draw_blush(bd, exR + 52 * sc, ey + 96 * sc, sc)
        if expr in ("wide_panic", "cringe", "vis_A"):
            _draw_sweat_drop(bd, 0.165 * S, 0.435 * S, sc * 0.95)

        # --- EYES (on Face_Eyes for open eyes so Eye_Gaze bone moves them cleanly in 3D!) ---
        if expr == "neutral":
            _draw_single_eye(eyes_img, ed, exL, ey, sc, -1, "half", female)
            _draw_single_eye(eyes_img, ed, exR, ey, sc, +1, "half", female)
        elif expr == "smug":
            _draw_single_eye(eyes_img, ed, exL, ey, sc, -1, "smug", female)
            _draw_single_eye(eyes_img, ed, exR, ey, sc, +1, "smug", female)
        elif expr in ("wide_panic", "vis_A"):
            _draw_single_eye(eyes_img, ed, exL, ey, sc, -1, "wide", female)
            _draw_single_eye(eyes_img, ed, exR, ey, sc, +1, "wide", female)
        elif expr in ("shock", "vis_O"):
            _draw_single_eye(eyes_img, ed, exL, ey, sc, -1, "shock", female)
            _draw_single_eye(eyes_img, ed, exR, ey, sc, +1, "shock", female)
        elif expr == "sparkle_joy":
            _draw_single_eye(eyes_img, ed, exL, ey, sc, -1, "joy", female)
            _draw_single_eye(eyes_img, ed, exR, ey, sc, +1, "joy", female)
        elif expr == "skeptical":
            _draw_single_eye(eyes_img, ed, exL, ey, sc, -1, "skept_L", female)
            _draw_single_eye(eyes_img, ed, exR, ey, sc, +1, "skept_R", female)
        elif expr == "sad_quiet":
            _draw_single_eye(eyes_img, ed, exL, ey, sc, -1, "sad", female)
            _draw_single_eye(eyes_img, ed, exR, ey, sc, +1, "sad", female)
        elif expr == "cringe":
            has_movable_eyes = False
            ew = int(20 * sc)
            _draw_thick_arc(bd, [(exL - 62 * sc, ey - 46 * sc), (exL + 54 * sc, ey), (exL - 62 * sc, ey + 46 * sc)], ew)
            _draw_thick_arc(bd, [(exR + 62 * sc, ey - 46 * sc), (exR - 54 * sc, ey), (exR + 62 * sc, ey + 46 * sc)], ew)
        elif expr in ("laugh", "relieved"):
            has_movable_eyes = False
            ew = int(21 * sc)
            _draw_thick_arc(bd, _quad_curve((exL - 68 * sc, ey + 24 * sc), (exL, ey - 58 * sc), (exL + 68 * sc, ey + 24 * sc)), ew)
            _draw_thick_arc(bd, _quad_curve((exR - 68 * sc, ey + 24 * sc), (exR, ey - 58 * sc), (exR + 68 * sc, ey + 24 * sc)), ew)

        # --- MOUTH (on Face_Base) ---
        mw = int(20 * sc)
        if expr in ("neutral", "skeptical"):
            _draw_thick_arc(bd, [(0.445 * S, my), (0.555 * S, my)], mw)
        elif expr == "smug":
            _draw_thick_arc(bd, _quad_curve((0.440 * S, my + 8 * sc), (0.515 * S, my + 10 * sc), (0.575 * S, my - 22 * sc)), mw)
        elif expr in ("wide_panic", "cringe"):
            _draw_peanut_teeth(bd, 0.50 * S, my, sc * 0.92)
        elif expr in ("shock", "vis_O"):
            _draw_open_mouth(bd, 0.50 * S, my + 8 * sc, 56 * sc, 72 * sc, sc, happy=False)
        elif expr == "sparkle_joy":
            _draw_open_mouth(bd, 0.50 * S, my - 10 * sc, 76 * sc, 74 * sc, sc, happy=True)
        elif expr == "laugh":
            _draw_open_mouth(bd, 0.50 * S, my - 14 * sc, 94 * sc, 88 * sc, sc, happy=True)
        elif expr == "sad_quiet":
            _draw_thick_arc(bd, _quad_curve((0.445 * S, my + 24 * sc), (0.50 * S, my - 18 * sc), (0.555 * S, my + 24 * sc)), mw)
        elif expr == "relieved":
            _draw_thick_arc(bd, _quad_curve((0.435 * S, my - 10 * sc), (0.50 * S, my + 34 * sc), (0.565 * S, my - 10 * sc)), mw)
        elif expr == "vis_A":
            _draw_open_mouth(bd, 0.50 * S, my + 4 * sc, 88 * sc, 64 * sc, sc, happy=False)

        base_p = tex_dir / f"{expr}_base.png"
        eyes_p = tex_dir / f"{expr}_eyes.png"
        base_img.resize((1024, 1024), Image.LANCZOS).save(base_p)
        eyes_img.resize((1024, 1024), Image.LANCZOS).save(eyes_p)
        paths[expr] = {"base": str(base_p), "eyes": str(eyes_p), "movable_eyes": has_movable_eyes}

    return paths


# =========================================================================
# LIGHTWEIGHT MESH & INVERTED-HULL OUTLINE BUILDERS
# =========================================================================
def _new_obj_from_bm(name, bm, collection, mat=None):
    mesh = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    if mat:
        obj.data.materials.append(mat)
    return obj

def add_inverted_outline(src_obj, thickness, outline_mat, collection):
    """Creates a clean, single-sided inward-flipped #2B164A hull matching src_obj."""
    bm = bmesh.new()
    bm.from_mesh(src_obj.data)
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thickness
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    out_obj = _new_obj_from_bm(f"{src_obj.name}_Outline", bm, collection, outline_mat)
    out_obj.matrix_world = src_obj.matrix_world.copy()
    try:
        out_obj.visible_shadow = False
    except Exception:
        pass
    return out_obj

def make_ellipsoid(name, center, radii, segs, rings, col, mat):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=1.0)
    for v in bm.verts:
        v.co.x *= radii[0]
        v.co.y *= radii[1]
        v.co.z *= radii[2]
        v.co += Vector(center)
    return _new_obj_from_bm(name, bm, col, mat)

def make_capsule(name, p0, p1, r0, r1, segs, col, mat):
    """Clean smooth rounded capsule/tapered limb between p0 and p1."""
    v0, v1 = Vector(p0), Vector(p1)
    axis = v1 - v0
    length = axis.length
    bm = bmesh.new()
    rings_cap = 5
    z_levels = []
    # Bottom hemisphere
    for i in range(rings_cap + 1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * (i / rings_cap)
        z_levels.append((r0 * math.sin(ang), r0 * math.cos(ang)))
    # Shaft rings
    shaft_steps = 4
    for i in range(1, shaft_steps):
        t = i / shaft_steps
        z_levels.append((length * t, r0 * (1 - t) + r1 * t))
    # Top hemisphere
    for i in range(rings_cap + 1):
        ang = (math.pi * 0.5) * (i / rings_cap)
        z_levels.append((length + r1 * math.sin(ang), r1 * math.cos(ang)))

    ring_verts = []
    for z, rad in z_levels:
        if rad < 1e-4:
            ring_verts.append([bm.verts.new((0.0, 0.0, z))])
        else:
            rv = []
            for s in range(segs):
                a = 2 * math.pi * s / segs
                rv.append(bm.verts.new((rad * math.cos(a), rad * math.sin(a), z)))
            ring_verts.append(rv)

    for idx in range(len(ring_verts) - 1):
        a, b = ring_verts[idx], ring_verts[idx + 1]
        if len(a) == 1 and len(b) > 1:
            for s in range(segs):
                bm.faces.new((a[0], b[(s + 1) % segs], b[s]))
        elif len(a) > 1 and len(b) == 1:
            for s in range(segs):
                bm.faces.new((a[s], a[(s + 1) % segs], b[0]))
        elif len(a) > 1 and len(b) > 1:
            for s in range(segs):
                sn = (s + 1) % segs
                bm.faces.new((a[s], a[sn], b[sn], b[s]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    q = Vector((0, 0, 1)).rotation_difference(axis.normalized())
    mat_t = Matrix.Translation(v0) @ q.to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=mat_t, verts=bm.verts)
    return _new_obj_from_bm(name, bm, col, mat)

def make_hoodie_torso(name, col, mat):
    """Smooth rounded pill-trapezoid charcoal hoodie torso matching 1000326848.png."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=1.0)
    # Superellipsoid shaping for clean cozy rounded-box hoodie silhouette
    for v in bm.verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        # Softly square off the shoulders & bottom hem
        sx = math.copysign(abs(x) ** 0.72, x)
        sy = math.copysign(abs(y) ** 0.78, y)
        sz = math.copysign(abs(z) ** 0.68, z)
        # Slightly wider at bottom hem than top shoulders (matching reference hoodie)
        taper = 1.0 + 0.11 * (-sz)
        v.co.x = sx * 0.185 * taper
        v.co.y = sy * 0.118 * taper
        v.co.z = 0.815 + sz * 0.255
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _new_obj_from_bm(name, bm, col, mat)

def make_teardrop_tuft(name, base_pos, rot_deg, length, rx, ry, col, mat):
    """Sculpted smooth white cowlick tuft (teardrop blade with clean taper)."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=14, v_segments=10, radius=1.0)
    for v in bm.verts:
        t = (v.co.z + 1.0) * 0.5  # 0 at root -> 1 at pointed tip
        profile = math.sin(t * math.pi) ** 0.68 * (1.0 - 0.35 * t)
        v.co.x = v.co.x * rx * max(0.08, profile) + (0.28 * length * (t ** 1.9))
        v.co.y = v.co.y * ry * max(0.08, profile)
        v.co.z = t * length
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    eul = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ")
    bmesh.ops.transform(bm, matrix=Matrix.Translation(base_pos) @ eul.to_matrix().to_4x4(), verts=bm.verts)
    return _new_obj_from_bm(name, bm, col, mat)

def make_spherical_face_patch(name, head_center, radii, offset, col, mat, u_deg=44.0, v_deg=42.0):
    """Curved spherical UV patch hugging the exact front (-Y) face of the head."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    nu, nv = 18, 16
    rx, ry, rz = radii[0] + offset, radii[1] + offset, radii[2] + offset
    grid = []
    for j in range(nv + 1):
        v_coord = j / nv
        el = (v_coord - 0.5) * 2.0 * math.radians(v_deg)
        row = []
        for i in range(nu + 1):
            u_coord = i / nu
            az = (u_coord - 0.5) * 2.0 * math.radians(u_deg)
            x = head_center[0] + rx * math.cos(el) * math.sin(az)
            y = head_center[1] - ry * math.cos(el) * math.cos(az)
            z = head_center[2] + rz * math.sin(el)
            row.append((bm.verts.new((x, y, z)), u_coord, v_coord))
        grid.append(row)

    for j in range(nv):
        for i in range(nu):
            v00, u00, w00 = grid[j][i]
            v10, u10, w10 = grid[j][i + 1]
            v11, u11, w11 = grid[j + 1][i + 1]
            v01, u01, w01 = grid[j + 1][i]
            f = bm.faces.new((v00, v10, v11, v01))
            uvs = ((u00, w00), (u10, w10), (u11, w11), (u01, w01))
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    obj = _new_obj_from_bm(name, bm, col, mat)
    try:
        obj.visible_shadow = False
    except Exception:
        pass
    return obj

def make_pocket_outline(name, col, mat):
    """Crisp #2B164A kangaroo pocket seam floating 2mm proud of front hoodie belly."""
    bm = bmesh.new()
    # 4 corner points forming clean trapezoid seam hugging front torso curve
    pts = [
        Vector((-0.082, -0.128, 0.748)),
        Vector(( 0.082, -0.128, 0.748)),
        Vector(( 0.106, -0.129, 0.618)),
        Vector((-0.106, -0.129, 0.618)),
    ]
    r = 0.0042
    for idx in range(4):
        p0, p1 = pts[idx], pts[(idx + 1) % 4]
        axis = p1 - p0
        L = axis.length
        tmp = bmesh.new()
        bmesh.ops.create_cone(tmp, cap_ends=True, cap_tris=False, segments=8, radius1=r, radius2=r, depth=L)
        q = Vector((0, 0, 1)).rotation_difference(axis.normalized())
        bmesh.ops.transform(tmp, matrix=Matrix.Translation((p0 + p1) * 0.5) @ q.to_matrix().to_4x4(), verts=tmp.verts)
        # copy into bm
        vmap = {v: bm.verts.new(v.co) for v in tmp.verts}
        for f in tmp.faces:
            bm.faces.new([vmap[v] for v in f.verts])
        tmp.free()
    obj = _new_obj_from_bm(name, bm, col, mat)
    try:
        obj.visible_shadow = False
    except Exception:
        pass
    return obj


# =========================================================================
# MATERIALS (GLTF-READY MATTE + LIVE BLENDER CEL-SHADER SWITCHER)
# =========================================================================
def make_outline_mat(name="Ink_2B164A"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True
    try:
        mat.use_backface_culling_shadow = True
    except Exception:
        pass
    set_outline_mode(mat, cycles=False)
    return mat

def set_outline_mode(mat, cycles=False):
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = INK_LIN
    em.inputs["Strength"].default_value = 1.0
    if not cycles:
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    else:
        mix = nt.nodes.new("ShaderNodeMixShader")
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        trans = nt.nodes.new("ShaderNodeBsdfTransparent")
        nt.links.new(geom.outputs["Backfacing"], mix.inputs["Fac"])
        nt.links.new(em.outputs["Emission"], mix.inputs[1])
        nt.links.new(trans.outputs["BSDF"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

def make_toon_mat(name, lit_hex, shadow_hex):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat["stryga_lit_hex"] = lit_hex
    mat["stryga_shadow_hex"] = shadow_hex
    set_toon_mode(mat, gltf_mode=True)
    return mat

def set_toon_mode(mat, gltf_mode=True):
    lit = hex_to_linear(mat["stryga_lit_hex"])
    shd = hex_to_linear(mat["stryga_shadow_hex"])
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if gltf_mode:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = lit
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.92
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.04
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    else:
        # Exact locked dot(normal, keyDir) 2-tone cel shader (identical in Cycles CPU & EEVEE GPU!)
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        dot = nt.nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.inputs[1].default_value = (KEY_DIR.x, KEY_DIR.y, KEY_DIR.z)
        cr = nt.nodes.new("ShaderNodeValToRGB")
        cr.color_ramp.interpolation = "LINEAR"
        cr.color_ramp.elements[0].position = 0.04
        cr.color_ramp.elements[0].color = shd
        cr.color_ramp.elements[1].position = 0.11
        cr.color_ramp.elements[1].color = lit
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        nt.links.new(geom.outputs["Normal"], dot.inputs[0])
        nt.links.new(dot.outputs["Value"], cr.inputs["Fac"])
        nt.links.new(cr.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])

def make_decal_mat(name, img_path):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    try:
        mat.surface_render_method = "BLENDED"
    except Exception:
        pass
    img = bpy.data.images.load(str(img_path), check_existing=True)
    mat["stryga_img_name"] = img.name
    set_decal_mode(mat, gltf_mode=True)
    return mat

def set_decal_image(mat, img_path):
    img = bpy.data.images.load(str(img_path), check_existing=True)
    mat["stryga_img_name"] = img.name
    for n in mat.node_tree.nodes:
        if n.type == "TEX_IMAGE":
            n.image = img

def set_decal_mode(mat, gltf_mode=True):
    img = bpy.data.images.get(mat["stryga_img_name"])
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "CLIP"
    if gltf_mode:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 1.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    else:
        mix = nt.nodes.new("ShaderNodeMixShader")
        trans = nt.nodes.new("ShaderNodeBsdfTransparent")
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        nt.links.new(tex.outputs["Alpha"], mix.inputs["Fac"])
        nt.links.new(trans.outputs["BSDF"], mix.inputs[1])
        nt.links.new(tex.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


# =========================================================================
# 17-BONE BLENDER ARMATURE RIG BUILDER (READY FOR 24 FPS GPU ANIMATION)
# =========================================================================
def build_armature(name, head_center, col):
    arm_data = bpy.data.armatures.new(name)
    arm_obj = bpy.data.objects.new(name, arm_data)
    col.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def add_b(bname, h, t, parent=None):
        b = eb.new(bname)
        b.head = Vector(h)
        b.tail = Vector(t)
        if parent:
            b.parent = eb[parent]
        return b

    add_b("Root",        (0, 0, 0.00), (0, 0, 0.20))
    add_b("Hips",        (0, 0, 0.56), (0, 0, 0.72), "Root")
    add_b("Chest",       (0, 0, 0.72), (0, 0, 1.06), "Hips")
    add_b("Head",        (0, 0, 1.08), (0, 0, 1.62), "Chest")
    # Eye_Gaze bone pivoted cleanly at exact head sphere center!
    add_b("Eye_Gaze",    head_center,  (head_center[0], head_center[1], head_center[2] + 0.18), "Head")

    for side, sx in (("L", 1.0), ("R", -1.0)):
        # L = character's left (+X), R = character's right (-X)
        add_b(f"UpperArm_{side}", (sx * 0.195, 0.0, 0.995), (sx * 0.245, 0.0, 0.790), "Chest")
        add_b(f"Forearm_{side}",  (sx * 0.245, 0.0, 0.790), (sx * 0.285, 0.0, 0.610), f"UpperArm_{side}")
        add_b(f"Hand_{side}",     (sx * 0.285, 0.0, 0.610), (sx * 0.305, 0.0, 0.515), f"Forearm_{side}")
        add_b(f"Thigh_{side}",    (sx * 0.088, 0.0, 0.565), (sx * 0.088, 0.0, 0.355), "Hips")
        add_b(f"Shin_{side}",     (sx * 0.088, 0.0, 0.355), (sx * 0.088, 0.0, 0.145), f"Thigh_{side}")
        add_b(f"Foot_{side}",     (sx * 0.088, 0.0, 0.090), (sx * 0.088, -0.140, 0.050), f"Shin_{side}")

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj

def bind_to_bone(objs, arm_obj, bone_name):
    for obj in objs:
        obj.parent = arm_obj
        vg = obj.vertex_groups.new(name=bone_name)
        vg.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm_obj


# =========================================================================
# BUILD COMPLETE CHARACTER (HERO OR FEMALE BASE)
# =========================================================================
def build_character(variant: str, out_dir: Path, hoodie_color="charcoal"):
    female = (variant == "female")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    col = scene.collection

    expr_paths = generate_expression_textures(out_dir, female=female)

    # Locked studio materials
    m_ink     = make_outline_mat("Ink_2B164A")
    m_skin    = make_toon_mat("Skin_PureWhite_V3", "#FFFFFF", "#C6C3DC")
    m_hoodie  = make_toon_mat("Hoodie_Fleece", "#D9363E" if hoodie_color == "red" else "#3C3C44", "#9E2028" if hoodie_color == "red" else "#26262F")
    m_collar  = make_toon_mat("Hoodie_Collar", "#C42E36" if hoodie_color == "red" else "#34343C", "#8E1B22" if hoodie_color == "red" else "#22222A")
    m_string  = make_toon_mat("Drawstring_Light", "#D2D2DC", "#9A9AA8")
    m_red     = make_toon_mat("Accent_Red", "#E23C46", "#AD2430")
    m_pants   = make_toon_mat("Pants_Dark", "#282834", "#1A1A24")
    m_sole    = make_toon_mat("Shoe_White", "#FFFFFF", "#CBC8DD")
    m_hair_f  = make_toon_mat("Hair_Brown_Female", "#4B2B17", "#2E180B")
    m_pin_in  = make_toon_mat("ChestPin_Center", "#E84852", "#B52B36")

    toon_mats = [m_skin, m_hoodie, m_collar, m_string, m_red, m_pants, m_sole, m_hair_f, m_pin_in]

    head_c = (0.0, 0.0, 1.365)
    head_r = (0.282, 0.256, 0.270)
    arm_obj = build_armature("Female_Armature" if female else "Hero_Armature", head_c, col)

    # 1. HEAD + FACE DECALS
    head_obj = make_ellipsoid("Head_Skin", head_c, head_r, 24, 16, col, m_skin)
    head_out = add_inverted_outline(head_obj, 0.0135, m_ink, col)

    m_face_base = make_decal_mat("Face_Base_Mat", expr_paths["neutral"]["base"])
    m_face_eyes = make_decal_mat("Face_Eyes_Mat", expr_paths["neutral"]["eyes"])
    face_base = make_spherical_face_patch("Face_Base_Decal", head_c, head_r, 0.0040, col, m_face_base)
    face_eyes = make_spherical_face_patch("Face_Eyes_Decal", head_c, head_r, 0.0062, col, m_face_eyes)

    head_parts = [head_obj, head_out, face_base]

    # 2. SIGNATURE HAIR (Hero White 3-Tuft Cowlick vs. Female Brown 2-Puff Cap)
    if not female:
        t_left = make_teardrop_tuft("Hair_Cowlick_Left",   (-0.042, 0.0, 1.605), (0, -32, 0), 0.115, 0.046, 0.036, col, m_skin)
        t_mid  = make_teardrop_tuft("Hair_Cowlick_Center", ( 0.002, 0.0, 1.615), (0,  22, 0), 0.168, 0.062, 0.042, col, m_skin)
        t_rgt  = make_teardrop_tuft("Hair_Cowlick_Right",  ( 0.055, 0.0, 1.600), (0,  58, 0), 0.118, 0.046, 0.036, col, m_skin)
        for h in (t_left, t_mid, t_rgt):
            head_parts.append(h)
            head_parts.append(add_inverted_outline(h, 0.0105, m_ink, col))
    else:
        cap  = make_ellipsoid("Hair_Cap",    ( 0.000, 0.025, 1.565), (0.242, 0.215, 0.115), 20, 12, col, m_hair_f)
        p_l  = make_ellipsoid("Hair_Puff_L", (-0.110, -0.025, 1.605), (0.145, 0.135, 0.095), 18, 12, col, m_hair_f)
        p_r  = make_ellipsoid("Hair_Puff_R", ( 0.110, -0.025, 1.605), (0.145, 0.135, 0.095), 18, 12, col, m_hair_f)
        for h in (cap, p_l, p_r):
            head_parts.append(h)
            head_parts.append(add_inverted_outline(h, 0.0110, m_ink, col))

    bind_to_bone(head_parts, arm_obj, "Head")
    bind_to_bone([face_eyes], arm_obj, "Eye_Gaze")

    # 3. TORSO, COLLAR, DRAWSTRINGS, KANGAROO POCKET & RED CHEST PIN
    torso = make_hoodie_torso("Hoodie_Torso", col, m_hoodie)
    torso_out = add_inverted_outline(torso, 0.0095, m_ink, col)
    collar = make_capsule("Hoodie_Collar", (0, 0, 1.045), (0, 0, 1.095), 0.115, 0.108, 18, col, m_collar)
    collar_out = add_inverted_outline(collar, 0.0090, m_ink, col)

    # Drawstrings
    ds_l = make_capsule("Drawstring_L", (-0.036, -0.116, 0.915), (-0.036, -0.114, 1.028), 0.0068, 0.0068, 8, col, m_string)
    ds_r = make_capsule("Drawstring_R", ( 0.036, -0.116, 0.915), ( 0.036, -0.114, 1.028), 0.0068, 0.0068, 8, col, m_string)
    ds_lo = add_inverted_outline(ds_l, 0.0038, m_ink, col)
    ds_ro = add_inverted_outline(ds_r, 0.0038, m_ink, col)

    chest_parts = [torso, torso_out, collar, collar_out, ds_l, ds_r, ds_lo, ds_ro]

    if not female:
        # Kangaroo pocket outline + Red chest pin (viewer's right = +X)
        pocket = make_pocket_outline("Hoodie_Pocket_Seam", col, m_ink)
        pin_bm = bmesh.new()
        bmesh.ops.create_cube(pin_bm, size=1.0)
        for v in pin_bm.verts:
            v.co.x = 0.088 + v.co.x * 0.030
            v.co.y = -0.123 + v.co.y * 0.012
            v.co.z = 0.875 + v.co.z * 0.034
        pin = _new_obj_from_bm("Hoodie_RedPin", pin_bm, col, m_pin_in)
        pin_out = add_inverted_outline(pin, 0.0050, m_ink, col)
        chest_parts.extend([pocket, pin, pin_out])

    bind_to_bone(chest_parts, arm_obj, "Chest")

    # 4. ARMS, RED CUFFS & WHITE 4-FINGER HANDS
    for side, sx in (("L", 1.0), ("R", -1.0)):
        uarm = make_capsule(f"UpperArm_{side}", (sx * 0.200, 0.0, 0.990), (sx * 0.246, 0.0, 0.790), 0.056, 0.050, 14, col, m_hoodie)
        uarm_o = add_inverted_outline(uarm, 0.0085, m_ink, col)
        bind_to_bone([uarm, uarm_o], arm_obj, f"UpperArm_{side}")

        farm = make_capsule(f"Forearm_{side}", (sx * 0.246, 0.0, 0.790), (sx * 0.284, 0.0, 0.625), 0.050, 0.046, 14, col, m_hoodie)
        farm_o = add_inverted_outline(farm, 0.0085, m_ink, col)
        fore_parts = [farm, farm_o]
        if not female:
            cuff = make_capsule(f"Cuff_{side}", (sx * 0.279, 0.0, 0.648), (sx * 0.288, 0.0, 0.608), 0.052, 0.052, 14, col, m_red)
            cuff_o = add_inverted_outline(cuff, 0.0082, m_ink, col)
            fore_parts.extend([cuff, cuff_o])
        bind_to_bone(fore_parts, arm_obj, f"Forearm_{side}")

        # Cute white mitten palm + thumb + 3 subtle rounded finger tips
        palm = make_ellipsoid(f"Hand_Palm_{side}", (sx * 0.292, -0.004, 0.562), (0.044, 0.032, 0.048), 14, 10, col, m_skin)
        thumb = make_capsule(f"Hand_Thumb_{side}", (sx * 0.258, -0.012, 0.578), (sx * 0.245, -0.016, 0.548), 0.016, 0.013, 8, col, m_skin)
        f1 = make_capsule(f"Hand_F1_{side}", (sx * 0.272, -0.004, 0.535), (sx * 0.275, -0.004, 0.506), 0.013, 0.011, 8, col, m_skin)
        f2 = make_capsule(f"Hand_F2_{side}", (sx * 0.296, -0.004, 0.530), (sx * 0.300, -0.004, 0.500), 0.013, 0.011, 8, col, m_skin)
        f3 = make_capsule(f"Hand_F3_{side}", (sx * 0.318, -0.004, 0.538), (sx * 0.323, -0.004, 0.510), 0.012, 0.010, 8, col, m_skin)
        hand_objs = [palm, thumb, f1, f2, f3]
        hand_all = []
        for ho in hand_objs:
            hand_all.append(ho)
            hand_all.append(add_inverted_outline(ho, 0.0072, m_ink, col))
        bind_to_bone(hand_all, arm_obj, f"Hand_{side}")

    # 5. SLIM STRAIGHT DARK PANTS & CHUNKY RED/WHITE SNEAKERS
    for side, sx in (("L", 1.0), ("R", -1.0)):
        thigh = make_capsule(f"Thigh_{side}", (sx * 0.088, 0.0, 0.560), (sx * 0.088, 0.0, 0.355), 0.052, 0.050, 14, col, m_pants)
        thigh_o = add_inverted_outline(thigh, 0.0085, m_ink, col)
        bind_to_bone([thigh, thigh_o], arm_obj, f"Thigh_{side}")

        shin = make_capsule(f"Shin_{side}", (sx * 0.088, 0.0, 0.355), (sx * 0.088, 0.0, 0.145), 0.050, 0.048, 14, col, m_pants)
        shin_o = add_inverted_outline(shin, 0.0085, m_ink, col)
        bind_to_bone([shin, shin_o], arm_obj, f"Shin_{side}")

        # Sneaker: chunky white sole base + rounded bright red upper + white collar rim
        sole = make_ellipsoid(f"Shoe_Sole_{side}", (sx * 0.088, -0.032, 0.044), (0.078, 0.118, 0.036), 16, 10, col, m_sole)
        upper = make_ellipsoid(f"Shoe_Upper_{side}", (sx * 0.088, -0.025, 0.088), (0.072, 0.106, 0.056), 16, 10, col, m_red)
        rim = make_ellipsoid(f"Shoe_Collar_{side}", (sx * 0.088, 0.005, 0.132), (0.062, 0.068, 0.026), 14, 8, col, m_sole)
        shoe_all = []
        for so in (sole, upper, rim):
            shoe_all.append(so)
            shoe_all.append(add_inverted_outline(so, 0.0085, m_ink, col))
        bind_to_bone(shoe_all, arm_obj, f"Foot_{side}")

    # Count lightweight poly budget
    tri_count = sum(len(o.data.polygons) * 2 for o in bpy.data.objects if o.type == "MESH")

    # =========================================================================
    # EXPORT ULTRA-LIGHTWEIGHT 3D-VIEWER-READY .GLB (WITH ARMATURE!)
    # =========================================================================
    glb_name = "female_base_v1_light.glb" if female else "hero_main_v1_light.glb"
    glb_path = out_dir / glb_name
    bpy.ops.export_scene.gltf(
        filepath=str(glb_path),
        export_format="GLB",
        export_materials="EXPORT",
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
        export_skins=True,
    )

    # =========================================================================
    # SWITCH TO LIVE LOCKED TOON CEL-SHADER FOR .BLEND + CYCLES QA SHEETS
    # =========================================================================
    set_outline_mode(m_ink, cycles=True)
    for tm in toon_mats:
        set_toon_mode(tm, gltf_mode=False)
    set_decal_mode(m_face_base, gltf_mode=False)
    set_decal_mode(m_face_eyes, gltf_mode=False)

    # Pack all 12 expression textures cleanly into the .blend file
    for expr, info in expr_paths.items():
        bpy.data.images.load(info["base"], check_existing=True).use_fake_user = True
        bpy.data.images.load(info["eyes"], check_existing=True).use_fake_user = True
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
    blend_name = "female_base_v1_rigged.blend" if female else "hero_main_v1_rigged.blend"
    blend_path = out_dir / blend_name
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    # =========================================================================
    # RENDER EXACT COMPARISON QA SHEETS (BRICK WALL + SUNLIT FLOOR + SHADOW!)
    # =========================================================================
    # Warm sunlit brick wall backdrop (matches 1000326848.png reference!)
    brick_mat = bpy.data.materials.new("QA_Brick_Wall")
    brick_mat.use_nodes = True
    nt = brick_mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.95
    tex_b = nt.nodes.new("ShaderNodeTexBrick")
    tex_b.offset = 0.5
    tex_b.inputs["Scale"].default_value = 4.2
    tex_b.inputs["Mortar Size"].default_value = 0.025
    tex_b.inputs["Color1"].default_value = hex_to_linear("#C48A58")
    tex_b.inputs["Color2"].default_value = hex_to_linear("#B37949")
    tex_b.inputs["Mortar"].default_value = hex_to_linear("#8A5D3C")
    nt.links.new(tex_b.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    wall_bm = bmesh.new()
    bmesh.ops.create_grid(wall_bm, x_segments=1, y_segments=1, size=5.5)
    bmesh.ops.transform(wall_bm, matrix=Matrix.Translation((0, 0.95, 2.0)) @ Euler((math.radians(90), 0, 0)).to_matrix().to_4x4(), verts=wall_bm.verts)
    wall = _new_obj_from_bm("QA_Wall", wall_bm, col, brick_mat)

    floor_mat = bpy.data.materials.new("QA_Floor")
    floor_mat.use_nodes = True
    fbsdf = floor_mat.node_tree.nodes.get("Principled BSDF")
    fbsdf.inputs["Base Color"].default_value = hex_to_linear("#BEAE96")
    fbsdf.inputs["Roughness"].default_value = 0.95
    fl_bm = bmesh.new()
    bmesh.ops.create_grid(fl_bm, x_segments=1, y_segments=1, size=6.0)
    bmesh.ops.transform(fl_bm, matrix=Matrix.Translation((0, 0, 0.0)), verts=fl_bm.verts)
    floor = _new_obj_from_bm("QA_Floor", fl_bm, col, floor_mat)

    world = bpy.data.worlds.new("QAWorld")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (1.0, 0.97, 0.92, 1.0)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.65

    sun_d = bpy.data.lights.new("QASun", "SUN")
    sun_d.energy = 2.8
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("QASun", sun_d)
    col.objects.link(sun_o)
    sun_o.location = Vector((-2.5, -2.5, 2.8))
    sun_o.rotation_euler = (Vector((0, 0, 0.8)) - sun_o.location).to_track_quat("-Z", "Y").to_euler()

    cam_d = bpy.data.cameras.new("QACam")
    cam_d.lens = 60.0
    cam_o = bpy.data.objects.new("QACam", cam_d)
    col.objects.link(cam_o)
    scene.camera = cam_o

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.cycles.transparent_max_bounces = 12
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"

    # A. Full-body hero shot (matches 1000326848.png!)
    cam_o.location = Vector((0.0, -3.55, 0.95))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 0.92)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    full_png = out_dir / f"{variant}_fullbody_qa.png"
    scene.render.filepath = str(full_png)
    bpy.ops.render.render(write_still=True)

    # B. Close-up camera for 12-expression sheet & 5-gaze strip
    cam_o.location = Vector((0.0, -1.78, 1.24))
    cam_o.rotation_euler = (Vector((0.0, 0.0, 1.24)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.resolution_x = 480
    scene.render.resolution_y = 320
    scene.cycles.samples = 10

    # Render 12 expressions -> 4x3 collage
    tiles = []
    tmp_tile = out_dir / "_tile.png"
    for idx, expr in enumerate(EXPRESSIONS):
        set_decal_image(m_face_base, expr_paths[expr]["base"])
        set_decal_image(m_face_eyes, expr_paths[expr]["eyes"])
        face_eyes.hide_render = (not expr_paths[expr]["movable_eyes"])
        scene.render.filepath = str(tmp_tile)
        bpy.ops.render.render(write_still=True)
        im = Image.open(tmp_tile).convert("RGB")
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, 480, 22), fill=(26, 22, 34))
        dr.text((8, 5), f"{idx+1:02d} | {expr}", fill=(255, 255, 255))
        tiles.append(im)

    sheet12 = Image.new("RGB", (480 * 4, 320 * 3))
    for i, im in enumerate(tiles):
        sheet12.paste(im, ((i % 4) * 480, (i // 4) * 320))
    sheet12_path = out_dir / f"{variant}_12_expressions_qa.png"
    sheet12.save(sheet12_path)

    # C. Render 5-panel 4-way Eye-Gaze strip via real Eye_Gaze bone rotation!
    set_decal_image(m_face_base, expr_paths["neutral"]["base"])
    set_decal_image(m_face_eyes, expr_paths["neutral"]["eyes"])
    face_eyes.hide_render = False
    pbone = arm_obj.pose.bones["Eye_Gaze"]
    pbone.rotation_mode = "XYZ"
    gaze_poses = [
        ("1 | look: center (0, 0)",  0.0,  0.0),
        ("2 | look: left (-1, 0)",   0.0, -7.5),
        ("3 | look: right (+1, 0)",  0.0,  7.5),
        ("4 | look: up (0, -1)",    -6.5,  0.0),
        ("5 | look: down (0, +1)",   6.5,  0.0),
    ]
    gaze_strip = Image.new("RGB", (480 * 5, 320))
    for i, (label, pitch_deg, yaw_deg) in enumerate(gaze_poses):
        pbone.rotation_euler = Euler((math.radians(pitch_deg), 0.0, math.radians(yaw_deg)), "XYZ")
        bpy.context.view_layer.update()
        scene.render.filepath = str(tmp_tile)
        bpy.ops.render.render(write_still=True)
        im = Image.open(tmp_tile).convert("RGB")
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, 480, 22), fill=(26, 22, 34))
        dr.text((8, 5), label, fill=(255, 255, 255))
        gaze_strip.paste(im, (i * 480, 0))
    pbone.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    gaze_path = out_dir / f"{variant}_5_gaze_qa.png"
    gaze_strip.save(gaze_path)
    tmp_tile.unlink(missing_ok=True)

    return {
        "variant": variant,
        "glb_file": glb_name,
        "glb_kb": round(glb_path.stat().st_size / 1024.0, 1),
        "blend_file": blend_name,
        "blend_kb": round(blend_path.stat().st_size / 1024.0, 1),
        "approx_tris": tri_count,
        "bones": len(arm_obj.data.bones),
        "expressions_packed": len(EXPRESSIONS),
        "qa_images": [full_png.name, sheet12_path.name, gaze_path.name],
    }


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="/tmp/blender_out")
    ap.add_argument("--hoodie-color", default="charcoal", choices=["charcoal", "red"])
    return ap.parse_args(argv)


def main():
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    res_hero = build_character("hero", out_dir, hoodie_color=args.hoodie_color)
    res_fem = build_character("female", out_dir, hoodie_color="charcoal")
    report = {"blender": bpy.app.version_string, "models": [res_hero, res_fem]}
    (out_dir / "stryga_light_models_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("[STRYGA-LIGHT-MODELS] DONE:", json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
