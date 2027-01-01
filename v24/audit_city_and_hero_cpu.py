"""
Read-Only City Physics, Ground-Layer & Hero Face/Cel-Shader Audit (Blender 4.1.1 | INR 0.00 Free CPU):
Prints exact world bounds of roads, sidewalks, water planes & buildings near Main Ave,
multi-hit downward raycast Z-layers across Main Ave, and Hero's face/outfit shader structure.
"""
import argparse
import sys
from pathlib import Path
import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--city-blend", required=True)
    ap.add_argument("--hero-blend", required=True)
    ap.add_argument("--out-report", required=True)
    return ap.parse_args(argv)


def world_aabb(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def main():
    args = parse_args()
    out = []

    # --- PART A: CITY ANATOMY & GROUND LAYERS ---
    bpy.ops.wm.open_mainfile(filepath=args.city_blend)
    sc = bpy.context.scene
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()

    out.append("=== PART A: CITY COLLECTIONS & GROUND/WATER/ROAD OBJECTS ===")
    for col in bpy.data.collections:
        meshes = [o for o in col.objects if o.type == "MESH"]
        if meshes:
            out.append(f"  COL '{col.name}': {len(meshes)} meshes")

    out.append("\n--- Key Ground / Road / Sidewalk / Water / Large Objects touching X[-25..25], Y[-20..55] ---")
    hits = []
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.data or not o.bound_box:
            continue
        mn, mx = world_aabb(o)
        if mx.x < -25 or mn.x > 25 or mx.y < -20 or mn.y > 55:
            continue
        sz = mx - mn
        low = o.name.lower()
        is_flat = sz.z <= 2.5 and max(sz.x, sz.y) >= 8.0
        is_kw = any(k in low for k in ("road", "asphalt", "sidewalk", "water", "ocean", "sea", "ground", "island", "curb", "cross", "lane", "plaza", "pave", "street", "floor"))
        if is_flat or is_kw:
            hits.append((mn.z, mx.z, o.name, len(o.data.polygons), mn, mx))
    hits.sort(key=lambda t: (-t[1], t[2]))
    for mnz, mxz, name, nf, mn, mx in hits[:45]:
        out.append(
            f"  {name:42s} | faces={nf:6d} | X[{mn.x:6.1f}..{mx.x:6.1f}] Y[{mn.y:6.1f}..{mx.y:6.1f}] Z[{mnz:6.2f}..{mxz:6.2f}]"
        )

    # Multi-hit Z-probe across Main Ave at Y=0, Y=10, Y=20 (peeling off top hits to see road vs sidewalk vs water!)
    out.append("\n--- Multi-Layer Downward Raycast Cross-Section (from Z=8.0 down) ---")
    for y in (0.0, 10.0, 22.0):
        row = [f"Y={y:4.1f}:"]
        for x in (-12.0, -9.0, -7.0, -5.0, -2.0, 0.0, 2.0, 5.0, 7.0, 9.0, 12.0):
            # Walk downward stepping past each hit surface
            z_cur = 8.0
            layers = []
            for _ in range(3):
                ok, loc, _n, _i, obj, _m = sc.ray_cast(deps, Vector((x, y, z_cur)), Vector((0.0, 0.0, -1.0)), distance=14.0)
                if not ok or not obj:
                    break
                layers.append(f"{loc.z:.2f}({obj.name[:16]})")
                z_cur = loc.z - 0.05
            row.append(f"x={x:+.0f}:{'/'.join(layers) if layers else 'NONE'}")
        out.append("  " + " | ".join(row))

    # Buildings lining Main Ave (tall objects touching X[-32..32], Y[-20..55])
    out.append("\n--- Tall 3D Buildings Lining Main Ave (sz.z >= 5m, X[-32..32], Y[-20..55]) ---")
    bldgs = []
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.data or not o.bound_box:
            continue
        mn, mx = world_aabb(o)
        sz = mx - mn
        if sz.z >= 5.0 and mx.x >= -32 and mn.x <= 32 and mx.y >= -20 and mn.y <= 55:
            bldgs.append((mn.x, mn.y, o.name, len(o.data.polygons), mn, mx))
    bldgs.sort(key=lambda t: (t[0], t[1]))
    for _x, _y, name, nf, mn, mx in bldgs[:35]:
        out.append(
            f"  {name:42s} | faces={nf:6d} | X[{mn.x:6.1f}..{mx.x:6.1f}] Y[{mn.y:6.1f}..{mx.y:6.1f}] Z[{mn.z:5.2f}..{mx.z:5.2f}]"
        )

    # --- PART B: HERO RIG, FACE OVERLAY & SHADER AUDIT ---
    bpy.ops.wm.open_mainfile(filepath=args.hero_blend)
    out.append("\n=== PART B: HERO RIG, FACE EXPRESSION & SHADER AUDIT ===")
    for o in bpy.data.objects:
        if o.type == "ARMATURE":
            out.append(f"  ARMATURE '{o.name}': {len(o.data.bones)} bones | loc={tuple(round(v,3) for v in o.location)} | rot={tuple(round(v,3) for v in o.rotation_euler)}")
        elif o.type == "MESH" and any(k in o.name.lower() for k in ("face", "head", "body", "hoodie", "chest", "logo")):
            mats = [m.name for m in o.data.materials if m]
            uvs = [u.name for u in o.data.uv_layers]
            sk = [k.name for k in o.data.shape_keys.key_blocks] if o.data.shape_keys else []
            out.append(f"  MESH '{o.name}': mats={mats} | uvs={uvs} | shape_keys={sk[:8]}")

    out.append("\n--- Hero Images & Face Material Nodes ---")
    for img in bpy.data.images:
        out.append(f"  IMG '{img.name}': size={tuple(img.size)} packed={img.packed_file is not None} path='{img.filepath}'")
    for mat in bpy.data.materials:
        if any(k in mat.name.lower() for k in ("face", "head", "skin", "hoodie", "body", "outline", "logo")):
            nodes = [f"{n.type}({n.name})" for n in mat.node_tree.nodes] if mat.use_nodes and mat.node_tree else ["no_nodes"]
            out.append(f"  MAT '{mat.name}': blend={getattr(mat, 'blend_method', '')} | nodes={nodes}")

    txt = "\n".join(out) + "\n"
    Path(args.out_report).write_text(txt, encoding="utf-8")
    print(txt, flush=True)


if __name__ == "__main__":
    main()
