#!/usr/bin/env python3
"""
Stryga Lab Guarded AI Self-Healer (2027 Free Tier Cascade: Gemini API -> OpenRouter)
- Mode 1 (Pre-push):  python3 v24/ai_self_heal.py --check [--episode path/to/ep.json] [--autofix]
- Mode 2 (CI Crash):  python3 v24/ai_self_heal.py --fix-run <RUN_ID>

Safety Locks:
- NEVER touches locked core/lookdev/voice/docker files or binary assets.
- Accepts ONLY surgical JSON search-and-replace patches (<= 60 changed lines).
- Re-runs full AST + contract validation after patching; rolls back automatically on failure.
"""
import argparse
import ast
import json
import os
import re
import builtins
import subprocess
import symtable
import sys
import urllib.error
import urllib.request
from pathlib import Path

PROTECTED_SUFFIXES = (".blend", ".glb", ".gltf", ".zip", ".mp4", ".jpg", ".png", ".wav", ".mp3")
PROTECTED_RELPATHS = {
    "v24/stryga_studio_core.py",
    "v24/stryga_lookdev_v2.py",
    "v24/voice_studio_lock.json",
    "docker/Dockerfile.blender41",
    "v24/ai_self_heal.py",
}

GEMINI_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemma-4-31b-it",
]

OPENROUTER_MODELS = [
    "z-ai/glm-5.3:free",
    "recursive/flint-latest:free",
    "openrouter/free",
]


def load_env_file():
    env_path = Path.home() / ".stryga_ai.env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        v = v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def check_repo_contracts(repo_dir: Path, episode_json: str | None = None) -> list[dict]:
    """Returns a list of structured errors: [{"file": rel_path, "line": int, "error": str}]."""
    errors = []

    # 1) Python syntax check across v24/*.py
    for pyf in sorted((repo_dir / "v24").glob("*.py")):
        rel = str(pyf.relative_to(repo_dir))
        try:
            ast.parse(pyf.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError as e:
            errors.append({"file": rel, "line": e.lineno or 1, "error": f"SyntaxError: {e.msg} at line {e.lineno}: {e.text}"})

    # 2) JSON check across v24/episodes/*.json
    ep_files = sorted((repo_dir / "v24" / "episodes").glob("*.json")) + sorted((repo_dir / "v24" / "scripts").glob("*.json"))
    if episode_json:
        ep_p = repo_dir / episode_json
        if ep_p.exists() and ep_p not in ep_files:
            ep_files.append(ep_p)

    parsed_eps = []
    for epf in ep_files:
        rel = str(epf.relative_to(repo_dir))
        try:
            parsed_eps.append((rel, json.loads(epf.read_text(encoding="utf-8"))))
        except Exception as e:
            errors.append({"file": rel, "line": getattr(e, "lineno", 1), "error": f"JSONError: {e}"})

    # 3) Builder-to-Core & Episode-to-Builders registry check (only if Python parses cleanly)
    builder_p = repo_dir / "v24" / "build_kito_multiset_cpu.py"
    core_p = repo_dir / "v24" / "stryga_studio_core.py"
    if not any(e["file"] == "v24/build_kito_multiset_cpu.py" for e in errors) and builder_p.exists() and core_p.exists():
        b_tree = ast.parse(builder_p.read_text(encoding="utf-8"))
        c_tree = ast.parse(core_p.read_text(encoding="utf-8"))

        core_defs = set()
        for node in c_tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                core_defs.add(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        core_defs.add(t.id)

        for node in ast.walk(b_tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "core":
                if node.attr not in core_defs:
                    errors.append({
                        "file": "v24/build_kito_multiset_cpu.py",
                        "line": getattr(node, "lineno", 1),
                        "error": f"AttributeError: core.{node.attr} does not exist in v24/stryga_studio_core.py",
                    })

        # 3b) Undefined-variable (NameError) check across all functions via symtable (blocks AI hallucinations like 'rdir')
        b_src = builder_p.read_text(encoding="utf-8")
        st_root = symtable.symtable(b_src, "v24/build_kito_multiset_cpu.py", "exec")
        mod_defined = set(dir(builtins)) | {
            s.get_name() for s in st_root.get_symbols()
            if s.is_assigned() or s.is_imported() or s.is_namespace()
        }
        def _walk_st(tbl):
            for child in tbl.get_children():
                if child.get_type() == "function":
                    for sym in child.get_symbols():
                        nm = sym.get_name()
                        if sym.is_global() and nm not in mod_defined:
                            errors.append({
                                "file": "v24/build_kito_multiset_cpu.py",
                                "line": child.get_lineno(),
                                "error": f"NameError: undefined global '{nm}' used inside function '{child.get_name()}'",
                            })
                _walk_st(child)
        _walk_st(st_root)

        top_funcs = {n.name for n in b_tree.body if isinstance(n, ast.FunctionDef)}
        main_fn = next((n for n in b_tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"), None)
        builders_map = {}
        main_line = getattr(main_fn, "lineno", 1) if main_fn else 1
        if main_fn:
            for node in ast.walk(main_fn):
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "builders" for t in node.targets):
                    if isinstance(node.value, ast.Dict):
                        for k, v in zip(node.value.keys, node.value.values):
                            if isinstance(k, ast.Constant) and isinstance(v, ast.Name):
                                builders_map[k.value] = v.id

        target_eps = [(r, d) for r, d in parsed_eps if (not episode_json or r == episode_json)]
        for rel, ep in target_eps:
            for s in ep.get("sets", []):
                k = s.get("kind", "")
                if k not in builders_map:
                    errors.append({
                        "file": "v24/build_kito_multiset_cpu.py",
                        "line": main_line,
                        "error": f"KeyError: Episode {rel} uses set kind '{k}', which is missing from builders dict in main(). Available top-level build_set_* functions: {sorted(f for f in top_funcs if f.startswith('build_set_'))}",
                    })
                elif builders_map[k] not in top_funcs:
                    errors.append({
                        "file": "v24/build_kito_multiset_cpu.py",
                        "line": main_line,
                        "error": f"NameError: builders['{k}'] points to undefined function '{builders_map[k]}'",
                    })

    # 4) Quoted heredoc shell-var bug check in main workflow
    for wf_rel in (".github/workflows/kito_multiset_parallel_18fps.yml", ".github/workflows/v24_cpu_audio_and_assemble.yml"):
        wf_p = repo_dir / wf_rel
        if not wf_p.exists():
            continue
        wf_txt = wf_p.read_text(encoding="utf-8")
        for m in re.finditer(r"<<'([A-Za-z0-9_]+)'\n(.*?)\n\s*\1\b", wf_txt, flags=re.DOTALL):
            tag, body = m.group(1), m.group(2)
            bad = re.findall(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}", body)
            if bad:
                ln = wf_txt[:m.start()].count("\n") + 1
                errors.append({
                    "file": wf_rel,
                    "line": ln,
                    "error": f"WorkflowError: Unexpanded shell vars {bad} inside single-quoted heredoc <<'{tag}'",
                })

    # 5) Hard-Locked 49-Point 18 FPS Frame-by-Frame & Forward-Facing Motion Gate
    if episode_json:
        ep_p = repo_dir / episode_json
        if ep_p.exists():
            try:
                ep_d = json.loads(ep_p.read_text(encoding="utf-8"))
                fs_rel = ep_d.get("frame_script", "")
                if fs_rel:
                    fs_p = repo_dir / fs_rel
                    if not fs_p.exists():
                        errors.append({"file": episode_json, "line": 1, "error": f"Missing locked frame_script: {fs_rel}"})
                    else:
                        sys.path.insert(0, str(repo_dir / "v24"))
                        import frame18_rea_validator as fv
                        fv.validate_frame_script(fs_p)
            except Exception as e:
                errors.append({"file": episode_json, "line": 1, "error": f"49-Point 18FPS Lock Failed: {e}"})

    return errors


def extract_json_obj(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"Model did not return JSON: {text[:240]}")
    return json.loads(cleaned[start:end + 1])


def call_gemini(api_key: str, model: str, prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    gen_cfg = {"temperature": 0.1, "maxOutputTokens": 2048}
    if model.startswith("gemini-"):
        gen_cfg["responseMimeType"] = "application/json"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def call_openrouter(api_key: str, model: str, prompt: str) -> str:
    url = "https://openrouter.ai/api/v1/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://github.com/rudrarajkumar/toon-studio",
            "X-Title": "Stryga-Self-Heal",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def call_free_ai_cascade(prompt: str) -> tuple[str, dict]:
    gem_key = os.environ.get("GEMINI_API_KEY", "").strip()
    or_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not gem_key and not or_key:
        raise RuntimeError("No GEMINI_API_KEY or OPENROUTER_API_KEY found in environment or ~/.stryga_ai.env")

    last_err = None
    if gem_key:
        for m in GEMINI_MODELS:
            try:
                raw = call_gemini(gem_key, m, prompt)
                return f"gemini:{m}", extract_json_obj(raw)
            except Exception as e:
                last_err = f"gemini:{m} -> {e}"
                print(f"[AI-HEAL] Fallback past {last_err}", file=sys.stderr)

    if or_key:
        for m in OPENROUTER_MODELS:
            try:
                raw = call_openrouter(or_key, m, prompt)
                return f"openrouter:{m}", extract_json_obj(raw)
            except Exception as e:
                last_err = f"openrouter:{m} -> {e}"
                print(f"[AI-HEAL] Fallback past {last_err}", file=sys.stderr)

    raise RuntimeError(f"All free AI endpoints failed. Last error: {last_err}")


def build_windowed_excerpt(content: str, center_line: int, radius: int = 85) -> str:
    lines = content.splitlines()
    lo = max(1, center_line - radius)
    hi = min(len(lines), center_line + radius)
    out = [f"{i:4d}: {lines[i - 1]}" for i in range(lo, hi + 1)]
    return "\n".join(out)


def apply_surgical_patch(repo_dir: Path, rel_path: str, line_hint: int, error_msg: str) -> bool:
    if rel_path in PROTECTED_RELPATHS or rel_path.endswith(PROTECTED_SUFFIXES):
        print(f"[AI-HEAL] BLOCKED: '{rel_path}' is a protected locked file.")
        return False

    target = repo_dir / rel_path
    if not target.exists():
        print(f"[AI-HEAL] File not found: {rel_path}")
        return False

    orig = target.read_text(encoding="utf-8")
    excerpt = build_windowed_excerpt(orig, line_hint, radius=90)
    prompt = f"""You are a strict, surgical Python/JSON/YAML bug fixer for a Blender 4.1.1 studio pipeline.
Fix ONLY the exact bug described below. Do NOT refactor, rename, or remove unrelated code.

TARGET FILE: {rel_path}
ERROR:
{error_msg}

CODE EXCERPT AROUND LINE {line_hint} (line numbers are for reference ONLY — do NOT include line numbers in your old/new strings):
{excerpt}

Return ONLY valid JSON matching this exact schema:
{{
  "reason": "one-sentence explanation of the fix",
  "edits": [
    {{
      "old": "exact verbatim snippet copied from the file (must appear uniquely in the file)",
      "new": "replacement verbatim snippet"
    }}
  ]
}}
"""
    provider, patch = call_free_ai_cascade(prompt)
    edits = patch.get("edits") or []
    if not edits:
        print(f"[AI-HEAL] {provider} returned no edits: {patch.get('reason', '')}")
        return False

    updated = orig
    total_delta = 0
    for idx, ed in enumerate(edits):
        old_s = ed.get("old", "")
        new_s = ed.get("new", "")
        if not old_s or old_s == new_s:
            continue
        cnt = updated.count(old_s)
        if cnt != 1:
            print(f"[AI-HEAL] Edit #{idx+1} rejected (matched {cnt} times instead of 1).")
            return False
        total_delta += abs(len(new_s.splitlines()) - len(old_s.splitlines())) + max(len(old_s.splitlines()), len(new_s.splitlines()))
        if total_delta > 60:
            print(f"[AI-HEAL] Patch rejected (too large: {total_delta} lines > 60-line safety cap).")
            return False
        updated = updated.replace(old_s, new_s, 1)

    if updated == orig:
        return False

    target.write_text(updated, encoding="utf-8")
    # Immediate syntax + symtable + contract validation on the patched file (auto-rollback if AI introduces NameError!)
    try:
        if rel_path.endswith(".py"):
            ast.parse(updated, filename=rel_path)
        elif rel_path.endswith(".json"):
            json.loads(updated)
        post_errs = [e for e in check_repo_contracts(repo_dir) if e["file"] == rel_path]
        if post_errs:
            raise ValueError(post_errs[0]["error"])
    except Exception as e:
        target.write_text(orig, encoding="utf-8")
        print(f"[AI-HEAL] Rolled back invalid patch from {provider}: {e}")
        return False

    print(f"[AI-HEAL] Applied verified patch via {provider} to {rel_path}: {patch.get('reason', '')}")
    return True


def parse_ci_traceback(repo_dir: Path, log_text: str) -> tuple[str | None, int, str]:
    # Prefer the deepest traceback frame belonging to this repo
    matches = re.findall(r'File "([^"]+)", line (\d+), in ', log_text)
    target_rel, target_line = None, 1
    for raw_f, ln in matches:
        norm = raw_f.replace("\\", "/")
        for prefix in ("/__w/toon-studio/toon-studio/", "/home/runner/work/toon-studio/toon-studio/", str(repo_dir) + "/"):
            if norm.startswith(prefix):
                norm = norm[len(prefix):]
        if (repo_dir / norm).exists():
            target_rel = norm
            target_line = int(ln)
    all_lines = log_text.splitlines()
    tb_idxs = [i for i, l in enumerate(all_lines) if "Traceback (most recent call last):" in l]
    if tb_idxs:
        idx = tb_idxs[-1]
        tail = "\n".join(all_lines[max(0, idx - 5):min(len(all_lines), idx + 45)])
    else:
        tail = "\n".join(all_lines[-45:])
    return target_rel, target_line, tail


def main():
    load_env_file()
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-dir", default=str(Path.home() / "toon-studio"))
    ap.add_argument("--episode", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--autofix", action="store_true")
    ap.add_argument("--fix-run", default=None, help="GitHub Actions Run ID to fetch failed log & patch")
    ap.add_argument("--repo-slug", default="rudrarajkumar/toon-studio")
    ap.add_argument("--max-rounds", type=int, default=2)
    args = ap.parse_args()

    repo_dir = Path(args.repo_dir)

    if args.fix_run:
        proc = subprocess.run(
            ["gh", "run", "view", str(args.fix_run), "-R", args.repo_slug, "--log-failed"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        log_text = (proc.stdout or "") + "\n" + (proc.stderr or "")
        rel, ln, tail = parse_ci_traceback(repo_dir, log_text)
        if not rel:
            print("[AI-HEAL] Could not locate an editable repo file in the failed CI log.")
            sys.exit(2)
        print(f"[AI-HEAL] Found traceback at {rel}:{ln}\n--- ERROR TAIL ---\n{tail}\n------------------", flush=True)
        ok = apply_surgical_patch(repo_dir, rel, ln, tail)
        if not ok:
            sys.exit(1)
        # Re-run full repo contract checks after CI patch!
        errs = check_repo_contracts(repo_dir, args.episode)
        if errs:
            print(f"[AI-HEAL] Post-patch contract check still found {len(errs)} error(s): {errs[0]['error']}")
            sys.exit(1)
        print(f"[AI-HEAL] CI traceback in {rel}:{ln} healed & passed all local contract checks!")
        sys.exit(0)

    # Local pre-push check (+ optional AI auto-fix loop)
    for round_i in range(args.max_rounds + 1):
        errs = check_repo_contracts(repo_dir, args.episode)
        if not errs:
            print("[PRE-PUSH PASS] 0 syntax errors, 0 missing core.* symbols, 0 unregistered builders, 0 heredoc bugs.")
            sys.exit(0)
        first = errs[0]
        print(f"[CHECK FAILED] ({len(errs)} issue(s)) -> {first['file']}:{first['line']} | {first['error']}")
        if not args.autofix or round_i == args.max_rounds:
            sys.exit(1)
        print(f"[AI-HEAL] Attempting surgical local fix (round {round_i + 1}/{args.max_rounds})...")
        try:
            ok = apply_surgical_patch(repo_dir, first["file"], first["line"], first["error"])
        except Exception as e:
            print(f"[AI-HEAL] AI call failed: {e}")
            sys.exit(1)
        if not ok:
            sys.exit(1)

    sys.exit(1)

if __name__ == "__main__":
    main()
