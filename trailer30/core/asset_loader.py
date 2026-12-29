"""Clean GLB-only asset discovery, water-tower filtering, normalized importer, and pre-baked .blend library loader."""

from __future__ import annotations

import json
from pathlib import Path

import bpy
from mathutils import Vector

from .toon_materials import convert_imported_materials_to_toon

MODEL_EXTENSIONS = {".glb", ".gltf"}


def _classify_model(path: Path) -> list[str]:
    stem = path.stem.lower().replace("-", "_").replace(" ", "_")
    full_lower = str(path).lower().replace("-", "_").replace(" ", "_")
    cats: list[str] = []

    if any(k in stem for k in ("debris", "cone", "box", "bollard", "nut", "bolt", "plate", "water_tower")):
        return cats

    if any(k in full_lower for k in ("ring", "boxing", "arena")):
        cats.append("ring")
    if any(k in stem for k in ("sedan", "taxi", "hatchback", "suv", "van", "truck", "police", "ambulance", "delivery", "garbage", "fire", "race", "tractor")):
        cats.append("cars")
    if any(k in stem for k in ("road", "street", "sidewalk", "crosswalk", "intersection", "bridge", "tile_road")):
        cats.append("roads")
    if any(k in stem for k in ("tree", "bush", "hedge", "plant", "pine", "oak")):
        cats.append("trees")
    if "skyscraper" in stem or "highrise" in stem:
        cats.append("skyscrapers")
    elif "suburban" in full_lower and ("building" in stem or "house" in stem):
        cats.append("suburban")
    elif "industrial" in full_lower and "building" in stem:
        cats.append("industrial")
    elif "building" in stem or "apartment" in stem:
        cats.append("apartments")

    return cats


def discover_assets(assets_dir: str | Path, manifest_out: str | Path | None = None) -> dict:
    """Recursively scan extracted clean .glb/.gltf models."""
    root = Path(assets_dir)
    buckets: dict[str, list[str]] = {
        "apartments": [],
        "skyscrapers": [],
        "suburban": [],
        "roads": [],
        "cars": [],
        "industrial": [],
        "trees": [],
        "ring": [],
        "all_models": [],
    }
    if not root.is_dir():
        return buckets

    priority = {".glb": 0, ".gltf": 1}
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
        print(f"[ASSETS] Wrote manifest {out_path} ({summary['counts']})", flush=True)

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
    """Import a clean .glb/.gltf model into a VISIBLE collection, normalize scale/ground/center, and cel-shade."""
    path = Path(filepath)
    if not path.is_file():
        print(f"[ASSETS] Skip missing file: {path}")
        return None
    if path.suffix.lower() not in MODEL_EXTENSIONS:
        print(f"[ASSETS] Skip non-GLB file: {path}")
        return None

    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=str(path))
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
            sx = anchor.scale.x if abs(anchor.scale.x) > 1e-6 else 1.0
            sy = anchor.scale.y if abs(anchor.scale.y) > 1e-6 else 1.0
            sz = anchor.scale.z if abs(anchor.scale.z) > 1e-6 else 1.0
            shift_x = -((mins.x + maxs.x) * 0.5) / sx if center_xy else 0.0
            shift_y = -((mins.y + maxs.y) * 0.5) / sy if center_xy else 0.0
            shift_z = -mins.z / sz if normalize_ground else 0.0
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


def duplicate_anchor_hierarchy(
    src_anchor: bpy.types.Object,
    target_collection: bpy.types.Collection,
    name_prefix: str,
) -> bpy.types.Object:
    """Fast instanced duplicate of an imported asset anchor (shares mesh data, zero re-import cost)."""
    new_anchor = bpy.data.objects.new(name_prefix, None)
    new_anchor.scale = src_anchor.scale.copy()
    target_collection.objects.link(new_anchor)

    def _clone_children(parent_src, parent_dst):
        for ch in parent_src.children:
            copy_obj = ch.copy()
            target_collection.objects.link(copy_obj)
            copy_obj.parent = parent_dst
            copy_obj.matrix_parent_inverse = ch.matrix_parent_inverse.copy()
            _clone_children(ch, copy_obj)

    _clone_children(src_anchor, new_anchor)
    return new_anchor


def load_library_collections(library_blend: str | Path, collection_names: list[str] | None = None) -> list[bpy.types.Collection]:
    """Append pre-baked collections from toon_library_v1.blend so future shots skip rebuilding assets from scratch."""
    p = Path(library_blend)
    if not p.is_file():
        return []
    loaded: list[bpy.types.Collection] = []
    with bpy.data.libraries.load(str(p), link=False) as (data_from, data_to):
        wanted = set(collection_names) if collection_names else set(data_from.collections)
        data_to.collections = [c for c in data_from.collections if c in wanted]
    for coll in data_to.collections:
        if coll is not None:
            bpy.context.scene.collection.children.link(coll)
            loaded.append(coll)
    print(f"[LIBRARY] Loaded {len(loaded)} collection(s) from {p}", flush=True)
    return loaded
