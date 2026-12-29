"""Asset pack discovery and normalized Blender importer for assets-v1 packs."""

from __future__ import annotations

import json
from pathlib import Path

import bpy
from mathutils import Vector

from .toon_materials import convert_imported_materials_to_toon

MODEL_EXTENSIONS = {".glb", ".gltf", ".fbx"}


def _classify_model(path: Path) -> list[str]:
    text = f"{path.parent.name} {path.stem}".lower().replace("-", "_").replace(" ", "_")
    cats: list[str] = []

    if any(k in text for k in ("ring", "boxing", "glove", "arena", "wrestling")):
        cats.append("ring")
    if any(k in text for k in ("car", "taxi", "truck", "van", "bus", "sedan", "suv", "hatch", "police", "ambulance", "vehicle")):
        cats.append("cars")
    if any(k in text for k in ("road", "street", "sidewalk", "crosswalk", "intersection", "bridge", "tile_road", "highway")):
        cats.append("roads")
    if any(k in text for k in ("tree", "bush", "hedge", "park", "plant", "foliage", "pine", "oak", "grass")):
        cats.append("trees")
    if any(k in text for k in ("skyscraper", "tower", "office", "highrise", "tall", "building_skyscraper")):
        cats.append("skyscrapers")
    if any(k in text for k in ("industrial", "factory", "warehouse", "container", "silo", "chimney", "pipe")):
        cats.append("industrial")
    if any(k in text for k in ("apartment", "building", "house", "home", "shop", "store", "commercial", "suburban", "residential", "cafe")):
        cats.append("apartments")

    return cats


def discover_assets(assets_dir: str | Path, manifest_out: str | Path | None = None) -> dict:
    """Recursively scan extracted assets, preferring .glb/.gltf over .fbx duplicates."""
    root = Path(assets_dir)
    buckets: dict[str, list[str]] = {
        "apartments": [],
        "skyscrapers": [],
        "roads": [],
        "cars": [],
        "industrial": [],
        "trees": [],
        "ring": [],
        "all_models": [],
    }
    if not root.is_dir():
        return buckets

    # Prefer .glb > .gltf > .fbx when same stem exists in the same folder
    priority = {".glb": 0, ".gltf": 1, ".fbx": 2}
    chosen: dict[tuple[Path, str], Path] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in MODEL_EXTENSIONS:
            continue
        key = (p.parent, p.stem.lower())
        prev = chosen.get(key)
        if prev is None or priority[ext] < priority[prev.suffix.lower()]:
            chosen[key] = p

    for model_path in sorted(chosen.values()):
        s = str(model_path)
        buckets["all_models"].append(s)
        for cat in _classify_model(model_path):
            buckets[cat].append(s)

    if manifest_out is not None:
        out_path = Path(manifest_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        summary = {
            "assets_dir": str(root),
            "counts": {k: len(v) for k, v in buckets.items()},
            "buckets": buckets,
        }
        out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"[ASSETS] Wrote manifest {out_path} ({summary['counts']})")

    return buckets


def _world_bbox(meshes: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    mins = Vector((float("inf"), float("inf"), float("inf")))
    maxs = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in meshes:
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            mins.x = min(mins.x, wc.x)
            mins.y = min(mins.y, wc.y)
            mins.z = min(mins.z, wc.z)
            maxs.x = max(maxs.x, wc.x)
            maxs.y = max(maxs.y, wc.y)
            maxs.z = max(maxs.z, wc.z)
    if mins.x == float("inf"):
        return Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.0))
    return mins, maxs


def import_model(
    filepath: str | Path,
    target_collection: bpy.types.Collection,
    target_height: float | None = None,
    normalize_ground: bool = True,
    convert_toon: bool = True,
    center_xy: bool = True,
) -> tuple[bpy.types.Object, list[bpy.types.Object], Vector] | None:
    """Import a .glb/.gltf/.fbx model, parent under one anchor empty, normalize scale/center/ground, and cel-shade.

    Non-fatal: returns None on per-file import errors after logging the failing path.
    """
    path = Path(filepath)
    if not path.is_file():
        print(f"[ASSETS] Skip missing file: {path}")
        return None

    before = set(bpy.data.objects)
    try:
        ext = path.suffix.lower()
        if ext in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=str(path))
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=str(path))
        else:
            print(f"[ASSETS] Skip unsupported format ({ext}): {path}")
            return None

        new_objs = [o for o in bpy.data.objects if o not in before]
        imported_meshes = [o for o in new_objs if o.type == "MESH"]

        anchor = bpy.data.objects.new(f"Asset_{path.stem}", None)
        target_collection.objects.link(anchor)

        root_children: list[bpy.types.Object] = []
        for obj in new_objs:
            for c in list(obj.users_collection):
                c.objects.unlink(obj)
            target_collection.objects.link(obj)
            if obj.parent is None or obj.parent not in new_objs:
                obj.parent = anchor
                root_children.append(obj)

        bpy.context.view_layer.update()
        mins, maxs = _world_bbox(imported_meshes)
        size = maxs - mins

        if target_height is not None and size.z > 1e-4:
            factor = float(target_height) / size.z
            anchor.scale = (factor, factor, factor)
            bpy.context.view_layer.update()
            mins, maxs = _world_bbox(imported_meshes)
            size = maxs - mins

        if imported_meshes and (center_xy or normalize_ground):
            scale_x = anchor.scale.x if abs(anchor.scale.x) > 1e-6 else 1.0
            scale_y = anchor.scale.y if abs(anchor.scale.y) > 1e-6 else 1.0
            scale_z = anchor.scale.z if abs(anchor.scale.z) > 1e-6 else 1.0
            shift_x = -((mins.x + maxs.x) * 0.5) / scale_x if center_xy else 0.0
            shift_y = -((mins.y + maxs.y) * 0.5) / scale_y if center_xy else 0.0
            shift_z = -mins.z / scale_z if normalize_ground else 0.0
            for child in root_children:
                child.location.x += shift_x
                child.location.y += shift_y
                child.location.z += shift_z
            bpy.context.view_layer.update()
            mins, maxs = _world_bbox(imported_meshes)
            size = maxs - mins

        if convert_toon and imported_meshes:
            convert_imported_materials_to_toon(imported_meshes)

        return anchor, imported_meshes, size
    except Exception as exc:
        print(f"[ASSETS] Warning: failed to import {path}: {exc}")
        return None
