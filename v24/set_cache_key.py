#!/usr/bin/env python3
"""
Computes a deterministic per-set cache key from:
  1) That set's JSON config inside episode_json
  2) The AST source of ONLY that set's builder function + its transitive helpers in build_kito_multiset_cpu.py
  3) v24/stryga_studio_core.py & v24/stryga_lookdev_v2.py
Result: fixing set_04 NEVER invalidates cached set_01 / set_02 / set_03 bundles!
"""
import ast
import hashlib
import json
import sys
from pathlib import Path


def main():
    ep_path = Path(sys.argv[1])
    set_id = sys.argv[2]
    repo = ep_path.resolve().parents[2]

    ep = json.loads(ep_path.read_text(encoding="utf-8"))
    set_cfg = next(s for s in ep["sets"] if s["set_id"] == set_id)
    kind = set_cfg["kind"]

    b_path = repo / "v24" / "build_kito_multiset_cpu.py"
    b_src = b_path.read_text(encoding="utf-8")
    tree = ast.parse(b_src)

    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    builders_map = {}
    main_fn = funcs.get("main")
    if main_fn:
        for node in ast.walk(main_fn):
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "builders" for t in node.targets):
                if isinstance(node.value, ast.Dict):
                    for k, v in zip(node.value.keys, node.value.values):
                        if isinstance(k, ast.Constant) and isinstance(v, ast.Name):
                            builders_map[k.value] = v.id

    root_fn = builders_map.get(kind)
    visited = set()
    queue = [root_fn] if root_fn and root_fn in funcs else []
    while queue:
        fn = queue.pop(0)
        if fn in visited:
            continue
        visited.add(fn)
        for node in ast.walk(funcs[fn]):
            if isinstance(node, ast.Name) and node.id in funcs and node.id not in visited:
                queue.append(node.id)

    h = hashlib.sha256()
    h.update(b"stryga-set-v3|")
    for k in ("fenrir_script", "cue_sheet"):
        if ep.get(k):
            fp = repo / ep[k]
            if fp.exists():
                h.update(fp.read_bytes())
    h.update(json.dumps(set_cfg, sort_keys=True).encode("utf-8"))
    h.update(f"|fps={ep.get('fps', 18)}|w={ep.get('res_width', 1280)}|h={ep.get('res_height', 720)}|".encode("utf-8"))

    for fn in sorted(visited):
        seg = ast.get_source_segment(b_src, funcs[fn]) or fn
        h.update(f"\n#FN:{fn}\n".encode("utf-8"))
        h.update(seg.encode("utf-8"))

    for shared_rel in ("v24/stryga_studio_core.py", "v24/stryga_lookdev_v2.py"):
        sp = repo / shared_rel
        if sp.exists():
            h.update(sp.read_bytes())

    print(f"stryga-set-{set_id}-{h.hexdigest()[:16]}")


if __name__ == "__main__":
    main()
