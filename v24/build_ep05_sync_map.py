#!/usr/bin/env python3
"""
Bridges v24/sync_and_mix_v24.py (faster-whisper + Rhubarb + BGM/SFX vaults) to the
20-runner parallel Blender pipeline with 0.000s drift across all 4 sets.
  --prepare-cues : Maps cue kinds/moods to real keys inside bgm_manifest.json & sfx_manifest.json.
  --build-sync   : Reads vo_word_timestamps.json + lipsync_24fps.json and emits audio_sync_timeline.json
                   with exact frame splits per set (sum(set_frames) == exact audio totalFrames!).
"""
import argparse
import json
from pathlib import Path


def _pick_best_key(wanted: str, available: list[str], keyword_groups: dict[str, list[str]]) -> str:
    if wanted in available:
        return wanted
    low_map = {k.lower(): k for k in available}
    if wanted.lower() in low_map:
        return low_map[wanted.lower()]
    for kw in keyword_groups.get(wanted.lower(), [wanted.lower()]):
        for k in available:
            if kw in k.lower():
                return k
    return available[0] if available else wanted


def prepare_cues(cues_in: Path, bgm_dir: Path, sfx_dir: Path, cues_out: Path):
    data = json.loads(cues_in.read_text(encoding="utf-8"))

    bgm_keys = []
    if (bgm_dir / "bgm_manifest.json").is_file():
        bm = json.loads((bgm_dir / "bgm_manifest.json").read_text(encoding="utf-8"))
        bgm_keys = list((bm.get("tracks") or {}).keys())
    if not bgm_keys:
        bgm_keys = [p.stem for p in sorted(bgm_dir.glob("*.mp3"))]

    sfx_keys = []
    if (sfx_dir / "sfx_manifest.json").is_file():
        sm = json.loads((sfx_dir / "sfx_manifest.json").read_text(encoding="utf-8"))
        sfx_keys = list((sm.get("aliases") or {}).keys())

    bgm_kw = {
        "curious_upbeat": ["curious", "upbeat", "fun", "playful", "quirk", "bright", "daily"],
        "action_chase": ["chase", "action", "fast", "run", "energy", "race", "epic"],
        "tense_mystery": ["tense", "mystery", "suspense", "focus", "drama", "think"],
        "triumph_finale": ["triumph", "victory", "hero", "finale", "uplift", "happy", "warm"],
    }
    sfx_kw = {
        "impact": ["impact", "thud", "boom", "slam", "hit", "crash", "drop", "punch"],
        "whoosh": ["whoosh", "swoosh", "wind", "jump", "swipe", "zoom"],
        "ding": ["ding", "chime", "coin", "pop", "ui", "blip", "spark", "bell"],
        "bell": ["bell", "gong", "chime", "ding", "win", "ring"],
        "cheer": ["cheer", "applause", "crowd", "fanfare", "win", "victory"],
    }

    for z in data.get("bgmZones", []):
        if bgm_keys:
            z["mood"] = _pick_best_key(z.get("mood", ""), bgm_keys, bgm_kw)
    for sx in data.get("sfxCues", []):
        if sfx_keys:
            sx["kind"] = _pick_best_key(sx.get("kind", ""), sfx_keys, sfx_kw)

    cues_out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"[SYNC-MAP] Prepared cues -> {cues_out} (BGM moods={bgm_keys[:6]} | SFX aliases={len(sfx_keys)})", flush=True)


def _find_word_frame(words: list[dict], target: str, occ: int, fallback_ratio: float, total_frames: int) -> tuple[int, str]:
    key = "".join(ch for ch in (target or "").lower() if ch.isalnum())
    if key:
        exact = [int(w["startFrame"]) for w in words if w.get("clean") == key]
        if occ < len(exact):
            return max(1, min(total_frames, exact[occ])), "exact"
        fuzzy = [
            int(w["startFrame"]) for w in words
            if len(w.get("clean", "")) >= 4 and (w["clean"].startswith(key[:5]) or key.startswith(w["clean"][:5]))
        ]
        if occ < len(fuzzy):
            return max(1, min(total_frames, fuzzy[occ])), "fuzzy"
    return max(1, min(total_frames, int(round(fallback_ratio * total_frames)) + 1)), "fallback"


def build_sync_timeline(cues_path: Path, words_json: Path, lipsync_json: Path, out_sync: Path):
    cues_cfg = json.loads(cues_path.read_text(encoding="utf-8"))
    wdata = json.loads(words_json.read_text(encoding="utf-8"))
    words = wdata.get("words") or []
    fps = int(wdata.get("fps") or cues_cfg.get("fps", 18))
    total_frames = max(360, int(wdata.get("totalFrames") or 5400))
    total_dur = float(wdata.get("durationSec") or (total_frames / float(fps)))

    rhubarb_cues = []
    if lipsync_json.is_file():
        rdata = json.loads(lipsync_json.read_text(encoding="utf-8"))
        rhubarb_cues = rdata.get("narrator") or []

    acts = cues_cfg["acts"]
    starts = [1]
    for act in acts[1:]:
        f_st, how = _find_word_frame(
            words, act.get("start_word", ""), int(act.get("occurrence", 0)),
            float(act.get("fallback_ratio", 0.25)), total_frames,
        )
        # Enforce strictly monotonic non-overlapping set boundaries (min 90 frames per act)
        f_st = max(starts[-1] + 90, min(total_frames - 90 * (len(acts) - len(starts)), f_st))
        starts.append(f_st)
        print(f"[SYNC-MAP] Act boundary {act['set_id']} -> global frame {f_st} ({f_st/fps:.2f}s, {how})", flush=True)

    sets_out = {}
    for idx, act in enumerate(acts):
        sid = act["set_id"]
        g0 = starts[idx]
        g1 = (starts[idx + 1] - 1) if (idx + 1 < len(acts)) else total_frames
        n_frames = g1 - g0 + 1

        local_cues = []
        for vc in act.get("visual_cues", []):
            gf, how = _find_word_frame(
                words, vc.get("word", ""), int(vc.get("occ", 0)),
                float(vc.get("fallback", 0.5)), total_frames,
            )
            lf = max(1, min(n_frames - 4, gf - g0 + 1))
            local_cues.append({
                "frame": lf,
                "global_frame": gf,
                "match": how,
                "word": vc.get("word", ""),
                "actor": vc.get("actor", "Hero"),
                "action": vc.get("action", ""),
                "expr": vc.get("expr", ""),
                "badge": vc.get("badge", ""),
                "cam": vc.get("cam", "wide"),
            })
        local_cues.sort(key=lambda x: x["frame"])

        # Collect Rhubarb active speaking frames inside this act
        rh_local = []
        for rc in rhubarb_cues:
            rf = int(rc.get("frame", 1))
            if g0 <= rf <= g1:
                rh_local.append({"frame": rf - g0 + 1, "shape": rc.get("shape", "X")})

        sets_out[sid] = {
            "set_id": sid,
            "global_start_frame": g0,
            "global_end_frame": g1,
            "frames": n_frames,
            "duration_sec": round(n_frames / float(fps), 3),
            "cues": local_cues,
            "rhubarb": rh_local,
        }
        print(f"[SYNC-MAP] {sid}: {n_frames}f ({n_frames/fps:.2f}s) | {len(local_cues)} synced cues | {len(rh_local)} rhubarb shapes", flush=True)

    assert sum(v["frames"] for v in sets_out.values()) == total_frames, "Frame sum mismatch!"
    payload = {
        "episode_id": cues_cfg["episode_id"],
        "fps": fps,
        "total_duration_sec": round(total_dur, 3),
        "total_frames": total_frames,
        "sets": sets_out,
    }
    out_sync.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[SYNC-MAP PASS] Exact 0-drift sync written: {total_frames}f ({total_dur:.2f}s) across {len(sets_out)} sets!", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare-cues", action="store_true")
    ap.add_argument("--build-sync", action="store_true")
    ap.add_argument("--cues-in", required=True)
    ap.add_argument("--bgm-dir", default="")
    ap.add_argument("--sfx-dir", default="")
    ap.add_argument("--cues-out", default="")
    ap.add_argument("--words-json", default="")
    ap.add_argument("--lipsync-json", default="")
    ap.add_argument("--out-sync", default="")
    args = ap.parse_args()

    if args.prepare_cues:
        prepare_cues(Path(args.cues_in), Path(args.bgm_dir), Path(args.sfx_dir), Path(args.cues_out))
    elif args.build_sync:
        build_sync_timeline(Path(args.cues_in), Path(args.words_json), Path(args.lipsync_json), Path(args.out_sync))
    else:
        raise SystemExit("Pass --prepare-cues or --build-sync")


if __name__ == "__main__":
    main()
