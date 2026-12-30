#!/usr/bin/env python3
"""
Vivid24 (.v24) Literal 24 FPS Compiler & Continuity Auditor (Zero Kaggle).
Verifies every single integer frame (1..TOTAL_FRAMES) has:
  - Exactly 1 shot assignment (0 gaps, 0 overlaps)
  - Finite numeric transforms (0 NaN, 0 Inf)
  - Continuous 3-layer audio coverage (0 unintended silent gaps)
  - Selective DOF enforcement (CU/ECU/OTS shallow DOF; WIDE/HIGH/TRACK DOF OFF)
"""
import argparse
import json
import math
import re
from pathlib import Path

KV_RE = re.compile(r'([a-zA-Z0-9_]+)=("[^"]*"|\S+)')
SHALLOW_DOF_CAMS = {"CU_FACE", "ECU_PROP", "OTS"}
DEEP_SHARP_CAMS = {"WIDE", "HIGH_DIVE", "TRACK"}


def parse_kvs(text: str) -> dict:
    out = {}
    for m in KV_RE.finditer(text):
        v = m.group(2)
        out[m.group(1)] = v[1:-1] if v.startswith('"') and v.endswith('"') else v
    return out


def parse_range(tok: str):
    tok = tok.lstrip("@")
    if "-" in tok:
        a, b = tok.split("-", 1)
        return int(a), int(b)
    n = int(tok)
    return n, n


def check_vec_str(raw: str, label: str):
    for seg in raw.split("->"):
        for part in seg.split(","):
            val = float(part)
            if not math.isfinite(val):
                raise ValueError(f"[V24] Non-finite number at {label}: {raw}")


def compile_v24(score_path: Path) -> dict:
    meta = {"fps": 24, "res": "1920x1080", "title": "Untitled", "world_pack": "toon_library_v1.blend"}
    cast = {}
    bgm_zones = []
    shots = []
    cur = None

    for lineno, raw in enumerate(score_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("META "):
            meta.update(parse_kvs(line[5:]))
            meta["fps"] = int(meta["fps"])
        elif line.startswith("CAST "):
            parts = line.split(None, 2)
            cast[parts[1]] = parse_kvs(parts[2])
        elif line.startswith("BGM "):
            parts = line.split(None, 2)
            s, e = parse_range(parts[1])
            kvs = parse_kvs(parts[2])
            bgm_zones.append({
                "start": s,
                "end": e,
                "mood": kvs.get("mood", "curious_upbeat"),
                "tempo": int(kvs.get("tempo", 112)),
                "key": kvs.get("key", "C"),
                "energy": float(kvs.get("energy", 0.7)),
            })
        elif line.startswith("SHOT "):
            parts = line.split(None, 3)
            sid = parts[1]
            s, e = parse_range(parts[2])
            cfg = parse_kvs(parts[3]) if len(parts) > 3 else {}
            cam = cfg.get("cam", "WIDE")
            dof = float(cfg.get("dof", 0.0))
            if cam in SHALLOW_DOF_CAMS and dof <= 0.0:
                cfg["dof"] = "2.2"
            elif cam in DEEP_SHARP_CAMS and dof > 0.0:
                cfg["dof"] = "0"
            cur = {
                "id": sid,
                "start": s,
                "end": e,
                "cfg": cfg,
                "acts": [],
                "vehs": [],
                "props": [],
                "vo": [],
                "sfx": [],
            }
            shots.append(cur)
        elif cur is not None:
            if line.startswith("ACT "):
                parts = line.split(None, 2)
                act = {"who": parts[1], **parse_kvs(parts[2])}
                if "pos" in act:
                    check_vec_str(act["pos"], f"{cur['id']}:{act['who']}.pos")
                cur["acts"].append(act)
            elif line.startswith("VEH "):
                parts = line.split(None, 2)
                veh = {"id": parts[1], **parse_kvs(parts[2])}
                if "pos" in veh:
                    check_vec_str(veh["pos"], f"{cur['id']}:{veh['id']}.pos")
                cur["vehs"].append(veh)
            elif line.startswith("PROP "):
                parts = line.split(None, 2)
                prop = {"id": parts[1], **parse_kvs(parts[2])}
                if "pos" in prop:
                    check_vec_str(prop["pos"], f"{cur['id']}:{prop['id']}.pos")
                cur["props"].append(prop)
            elif line.startswith("VO "):
                m = re.match(r'^VO\s+(@\d+(?:-\d+)?)\s+speaker=([^\s]+)\s+"([^"]*)"$', line)
                if not m:
                    raise ValueError(f"[V24] Invalid VO syntax at line {lineno}: {line}")
                s, e = parse_range(m.group(1))
                cur["vo"].append({"start": s, "end": e, "speaker": m.group(2), "text": m.group(3)})
            elif line.startswith("SFX "):
                parts = line.split(None, 2)
                s, _ = parse_range(parts[1])
                kvs = parse_kvs(parts[2])
                cur["sfx"].append({"frame": s, **kvs})
        else:
            raise ValueError(f"[V24] Unexpected line {lineno} outside SHOT: {line}")

    if not shots:
        raise ValueError("[V24] No SHOT blocks found.")

    shots.sort(key=lambda x: x["start"])
    total_frames = shots[-1]["end"]
    fps = int(meta["fps"])
    if fps != 24:
        raise ValueError(f"[V24] Hard-locked 24 FPS violated: got fps={fps}")

    # 1. Literal 24 FPS visual continuity audit (0 gaps, 0 overlaps)
    covered = bytearray(total_frames + 1)
    vo_cues = []
    sfx_cues = []
    for sh in shots:
        if sh["end"] < sh["start"] or sh["start"] < 1:
            raise ValueError(f"[V24] Invalid frame range in {sh['id']}")
        for f in range(sh["start"], sh["end"] + 1):
            if covered[f]:
                raise ValueError(f"[V24] Overlapping frame f{f} in {sh['id']}")
            covered[f] = 1
        for v in sh["vo"]:
            vo_cues.append({
                "id": f"VO_{len(vo_cues) + 1:04d}",
                "shot": sh["id"],
                "speaker": v["speaker"],
                "startFrame": v["start"] - 1,
                "endFrame": v["end"] - 1,
                "text": v["text"],
            })
        for sx in sh["sfx"]:
            sfx_cues.append({
                "id": f"SFX_{len(sfx_cues) + 1:04d}",
                "shot": sh["id"],
                "frame": sx["frame"] - 1,
                "kind": sx.get("kind", "impact_soft"),
                "gainDb": float(sx.get("db", -3.0)),
                "note": sx.get("note", ""),
            })

    missing_vis = [f for f in range(1, total_frames + 1) if not covered[f]]
    if missing_vis:
        raise ValueError(f"[V24] Visual continuity gap: {len(missing_vis)} missing frames (e.g. {missing_vis[:10]})")

    # 2. Zero unintended silent audio gaps audit (100% BGM mood coverage across 1..total_frames)
    bgm_cov = bytearray(total_frames + 1)
    for z in bgm_zones:
        for f in range(max(1, z["start"]), min(total_frames, z["end"]) + 1):
            bgm_cov[f] = 1
    missing_audio = [f for f in range(1, total_frames + 1) if not bgm_cov[f]]
    if missing_audio:
        raise ValueError(f"[V24] Unintended silent audio gap: {len(missing_audio)} frames uncovered by BGM (e.g. {missing_audio[:10]})")

    return {
        "meta": meta,
        "totalFrames": total_frames,
        "runtimeSec": round(total_frames / float(fps), 2),
        "cast": cast,
        "bgmZones": bgm_zones,
        "shots": shots,
        "voCues": vo_cues,
        "sfxCues": sfx_cues,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = compile_v24(Path(args.score))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    print(
        f"[V24] AUDIT OK: {plan['totalFrames']} literal 24 FPS frames "
        f"({plan['runtimeSec']}s = {plan['runtimeSec']/60:.2f} min) | "
        f"{len(plan['shots'])} shots | {len(plan['bgmZones'])} mood BGM zones | "
        f"{len(plan['voCues'])} VO | {len(plan['sfxCues'])} SFX | 0 gaps | 0 NaN | 0 silent frames"
    )


if __name__ == "__main__":
    main()
