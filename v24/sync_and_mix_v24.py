#!/usr/bin/env python3
"""
Stryga V24 Audio-First Sync & Cinema Mixer v2 (100% Free GitHub CPU).
  1. Stitches Fenrir VO parts with NumPy outer-edge trim + 16:00-19:00 Duration Guard.
  2. Runs faster-whisper on 16kHz float32 NumPy array (PyAV bypassed) -> vo_word_timestamps.json.
  3. Runs Rhubarb Lip-Sync CLI -> lipsync_24fps.json.
  4. Mixes fresh non-popular BGM (with word-locked crossfades + click-free 0 dB freezes)
     + loud normalized Cinema Foley SFX (booms, crashes, splashes, shatters, sirens)
     with dual-sidechain ducking -> -14 LUFS WAV + 192k MP3.
"""
import argparse
import json
import math
import subprocess
from pathlib import Path
import numpy as np
import soundfile as sf

SR = 48000


def tighten_long_pauses(arr: np.ndarray, sr: int, max_gap_s: float = 0.34, thresh: float = 0.008) -> np.ndarray:
    """Shortens only long silent pauses (>max_gap_s) without ever cutting speech."""
    win = int(sr * 0.02)
    n_win = len(arr) // win
    if n_win < 10:
        return arr
    rms = np.sqrt(np.mean(arr[:n_win * win].reshape(n_win, win) ** 2, axis=1))
    silent = rms < thresh
    max_silent_w = max(2, int(round(max_gap_s / 0.02)))
    keep = []
    i = 0
    while i < n_win:
        if not silent[i]:
            j = i
            while j < n_win and not silent[j]:
                j += 1
            keep.append(arr[i * win:j * win])
            i = j
        else:
            j = i
            while j < n_win and silent[j]:
                j += 1
            span = j - i
            take = min(span, max_silent_w)
            keep.append(arr[i * win:(i + take) * win])
            i = j
    if n_win * win < len(arr):
        keep.append(arr[n_win * win:])
    return np.concatenate(keep)


def load_and_trim_vo(paths: list[Path], out_vo: Path, target_min_s: float = 0.0, target_max_s: float = 0.0) -> float:
    chunks = []
    for idx, p in enumerate(paths):
        tmp = out_vo.with_name(f"_vo_in_{idx}.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(p), "-ar", str(SR), "-ac", "1", str(tmp)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        arr, sr = sf.read(str(tmp), dtype="float32")
        tmp.unlink(missing_ok=True)
        nz = np.where(np.abs(arr) > 0.005)[0]
        if len(nz) > 0:
            s = max(0, int(nz[0]) - int(sr * 0.06))
            e = min(len(arr), int(nz[-1]) + int(sr * 0.14))
            arr = arr[s:e]
        chunks.append(arr)
        if idx < len(paths) - 1:
            chunks.append(np.zeros(int(sr * 0.35), dtype=np.float32))
    full = np.concatenate(chunks)
    raw_dur = len(full) / float(SR)

    # Duration Guard: keep long-form episodes strictly inside target_min_s..target_max_s
    if target_max_s > 0 and raw_dur > target_max_s:
        print(f"[GUARD] Raw VO {raw_dur/60:.2f} min > {target_max_s/60:.2f} min — tightening long silent gaps...", flush=True)
        full = tighten_long_pauses(full, SR, max_gap_s=0.30)
        new_dur = len(full) / float(SR)
        print(f"[GUARD] After pause-tighten: {new_dur/60:.2f} min", flush=True)
        if new_dur > target_max_s:
            ratio = min(1.16, new_dur / (target_max_s - 15.0))
            tmp_a = out_vo.with_name("_tempo_in.wav")
            tmp_b = out_vo.with_name("_tempo_out.wav")
            sf.write(str(tmp_a), full, SR, subtype="PCM_16")
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(tmp_a), "-filter:a", f"atempo={ratio:.4f}", "-ar", str(SR), "-ac", "1", str(tmp_b)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            full, _ = sf.read(str(tmp_b), dtype="float32")
            tmp_a.unlink(missing_ok=True)
            tmp_b.unlink(missing_ok=True)
            print(f"[GUARD] Applied clean pitch-preserving atempo={ratio:.3f}x -> {len(full)/SR/60:.2f} min", flush=True)

    peak = float(np.max(np.abs(full))) or 1.0
    full = (full / peak) * 0.90
    sf.write(str(out_vo), full, SR, subtype="PCM_16")
    return len(full) / float(SR)


def align_words_faster_whisper(vo_wav: Path, fps: int) -> list[dict]:
    from faster_whisper import WhisperModel
    tmp_16k = vo_wav.with_name("_vo_16k.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(vo_wav), "-ar", "16000", "-ac", "1", str(tmp_16k)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    audio_16k, _ = sf.read(str(tmp_16k), dtype="float32")
    tmp_16k.unlink(missing_ok=True)
    if audio_16k.ndim > 1:
        audio_16k = audio_16k.mean(axis=-1)
    model = WhisperModel("base.en", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(audio_16k, word_timestamps=True, vad_filter=False)
    words = []
    for seg in segments:
        for w in (seg.words or []):
            tok = (w.word or "").strip()
            if not tok:
                continue
            words.append({
                "word": tok,
                "clean": "".join(ch for ch in tok.lower() if ch.isalnum()),
                "startSec": round(float(w.start), 3),
                "endSec": round(float(w.end), 3),
                "startFrame": int(round(float(w.start) * fps)) + 1,
                "endFrame": int(round(float(w.end) * fps)) + 1,
            })
    return words


def run_rhubarb_full(rhubarb_bin: Path, vo_wav: Path, fps: int) -> list[dict]:
    if not rhubarb_bin.exists():
        return []
    out_json = vo_wav.with_suffix(".rhubarb.json")
    subprocess.run(
        [str(rhubarb_bin), "-f", "json", "-r", "phonetic", "-o", str(out_json), str(vo_wav)],
        check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if not out_json.exists():
        return []
    data = json.loads(out_json.read_text(encoding="utf-8"))
    return [{"frame": int(round(c["start"] * fps)) + 1, "shape": c["value"]} for c in data.get("mouthCues", [])]


def resolve_word_sec(words: list[dict], target_word: str, occ: int, offset: float, fallback_ratio: float | None, total_dur: float) -> tuple[float | None, str]:
    key = "".join(ch for ch in (target_word or "").lower() if ch.isalnum())
    if not key:
        return (None, "empty")
    exact = [w["startSec"] for w in words if w["clean"] == key]
    if occ < len(exact):
        return (max(0.0, min(total_dur, exact[occ] + offset)), "exact")
    fuzzy = [w["startSec"] for w in words if len(w["clean"]) >= 4 and (w["clean"].startswith(key[:5]) or key.startswith(w["clean"][:5]))]
    if occ < len(fuzzy):
        return (max(0.0, min(total_dur, fuzzy[occ] + offset)), "fuzzy")
    if fallback_ratio is not None:
        return (max(0.0, min(total_dur, float(fallback_ratio) * total_dur)), "fallback_ratio")
    return (None, "missed")


def build_bgm_bed(bgm_dir: Path, cue_sheet: dict, words: list[dict], total_dur: float, fps: int, out_bgm: Path) -> tuple[list[dict], list[dict]]:
    bgm_manifest = json.loads((bgm_dir / "bgm_manifest.json").read_text(encoding="utf-8")) if (bgm_dir / "bgm_manifest.json").is_file() else {"tracks": {}}
    n_total = int(math.ceil(total_dur * SR))
    bed = np.zeros((n_total, 2), dtype=np.float32)
    raw_zones = cue_sheet.get("bgmZones") or [{"name": "default", "startSec": 0.0, "endSec": total_dur, "mood": "curious_upbeat"}]

    resolved_zones = []
    for z in raw_zones:
        if z.get("startSec") is not None:
            st, how = float(z["startSec"]), "explicit_sec"
        else:
            st, how = resolve_word_sec(words, z.get("startWord", ""), int(z.get("occurrence", 0)), float(z.get("offsetSec", 0.0)), z.get("fallbackRatio"), total_dur)
            if st is None:
                continue
        mood = z.get("mood", "curious_upbeat")
        meta = bgm_manifest.get("tracks", {}).get(mood, {})
        resolved_zones.append({
            "name": z.get("name", mood),
            "mood": mood,
            "trackTitle": meta.get("title", mood),
            "uploaded": meta.get("uploaded", ""),
            "startSec": round(st, 3),
            "startFrame": int(round(st * fps)) + 1,
            "gain": float(z.get("gain", 0.34)),
            "match": how,
            "explicitEndSec": z.get("endSec"),
        })

    resolved_zones.sort(key=lambda x: x["startSec"])
    if resolved_zones and resolved_zones[0]["startSec"] > 0.0:
        resolved_zones[0]["startSec"] = 0.0
        resolved_zones[0]["startFrame"] = 1

    for i, rz in enumerate(resolved_zones):
        end_s = float(rz["explicitEndSec"]) if rz["explicitEndSec"] is not None else (resolved_zones[i + 1]["startSec"] + 1.1 if i + 1 < len(resolved_zones) else total_dur)
        rz["endSec"] = round(min(total_dur, max(rz["startSec"] + 0.5, end_s)), 3)
        rz.pop("explicitEndSec", None)

        s0 = max(0, int(round(rz["startSec"] * SR)))
        s1 = min(n_total, int(round(rz["endSec"] * SR)))
        if s1 <= s0:
            continue
        src = bgm_dir / f"{rz['mood']}.mp3"
        if not src.is_file():
            src = next(bgm_dir.glob("*.mp3"), None)
        if not src:
            continue
        tmp = out_bgm.with_name(f"_bgm_{i}_{rz['mood']}.wav")
        seg_dur = (s1 - s0) / float(SR)
        subprocess.run(
            ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(src), "-t", f"{seg_dur:.3f}", "-ar", str(SR), "-ac", "2", str(tmp)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        arr, _ = sf.read(str(tmp), dtype="float32")
        tmp.unlink(missing_ok=True)
        if arr.ndim == 1:
            arr = np.stack([arr, arr], axis=-1)
        L = min(len(arr), s1 - s0)
        seg = arr[:L].copy()
        fade = min(int(1.1 * SR), L // 4)
        if fade > 0:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
            if i > 0:
                seg[:fade] *= ramp
            seg[-fade:] *= ramp[::-1]
        bed[s0:s0 + L] += seg * rz["gain"]

    resolved_cuts = []
    ramp_n = int(0.04 * SR)
    for cut in cue_sheet.get("deadAirCuts", []):
        if cut.get("startSec") is not None and cut.get("endSec") is not None:
            c0_s, c1_s, how = float(cut["startSec"]), float(cut["endSec"]), "explicit_sec"
        else:
            c0_s, how = resolve_word_sec(words, cut.get("onWord", ""), int(cut.get("occurrence", 0)), float(cut.get("offsetSec", 0.0)), cut.get("fallbackRatio"), total_dur)
            if c0_s is None:
                continue
            c1_s = min(total_dur, c0_s + float(cut.get("durationSec", 1.3)))
        c0 = max(0, int(round(c0_s * SR)))
        c1 = min(n_total, int(round(c1_s * SR)))
        if c1 > c0:
            if c0 >= ramp_n:
                bed[c0 - ramp_n:c0] *= np.linspace(1.0, 0.0, ramp_n, dtype=np.float32)[:, None]
            bed[c0:c1] = 0.0
            if c1 + ramp_n <= n_total:
                bed[c1:c1 + ramp_n] *= np.linspace(0.0, 1.0, ramp_n, dtype=np.float32)[:, None]
            resolved_cuts.append({
                "name": cut.get("name", "dead_air"),
                "startSec": round(c0_s, 3), "endSec": round(c1_s, 3),
                "startFrame": int(round(c0_s * fps)) + 1, "match": how,
            })

    sf.write(str(out_bgm), np.clip(bed, -0.95, 0.95), SR, subtype="PCM_16")
    return resolved_zones, resolved_cuts


def build_sfx_stem(sfx_dir: Path, cue_sheet: dict, words: list[dict], total_dur: float, fps: int, out_sfx: Path) -> list[dict]:
    manifest = json.loads((sfx_dir / "sfx_manifest.json").read_text(encoding="utf-8"))
    aliases = manifest.get("aliases", {})
    n_total = int(math.ceil(total_dur * SR))
    stem = np.zeros((n_total, 2), dtype=np.float32)
    placed = []

    for sx in cue_sheet.get("sfxCues", []):
        if sx.get("atSec") is not None:
            at_sec, how = float(sx["atSec"]), "explicit_sec"
        else:
            at_sec, how = resolve_word_sec(words, sx.get("onWord", ""), int(sx.get("occurrence", 0)), float(sx.get("offsetSec", 0.0)), sx.get("fallbackRatio"), total_dur)
        if at_sec is None:
            continue
        rel = aliases.get(sx.get("kind", ""), "")
        clip_p = sfx_dir / rel if rel else None
        if not clip_p or not clip_p.is_file():
            continue
        tmp = out_sfx.with_name("_sfx_clip.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(clip_p), "-ar", str(SR), "-ac", "2", str(tmp)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        arr, _ = sf.read(str(tmp), dtype="float32")
        tmp.unlink(missing_ok=True)
        if arr.ndim == 1:
            arr = np.stack([arr, arr], axis=-1)
        # Peak-normalize EVERY clip to -1.5 dBFS so booms/crashes/splashes are ALWAYS loud & punchy
        pk = float(np.max(np.abs(arr))) or 1.0
        arr = (arr / pk) * 0.84
        gain = 10.0 ** (float(sx.get("gainDb", 0.0)) / 20.0)
        s0 = max(0, int(round(at_sec * SR)))
        L = min(len(arr), n_total - s0)
        if L > 0:
            stem[s0:s0 + L] += arr[:L] * gain
            placed.append({
                "kind": sx.get("kind"), "word": sx.get("onWord", ""),
                "atSec": round(at_sec, 3), "frame": int(round(at_sec * fps)) + 1, "match": how,
            })

    sf.write(str(out_sfx), np.tanh(stem * 0.95), SR, subtype="PCM_16")
    return placed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vo", nargs="+", required=True)
    ap.add_argument("--bgm-dir", default="")
    ap.add_argument("--sfx-dir", default="")
    ap.add_argument("--align-only", action="store_true", help="Fast CPU branch: trim VO + faster-whisper timestamps only")
    ap.add_argument("--cues", default="")
    ap.add_argument("--rhubarb", default="/tmp/rhubarb/Rhubarb-Lip-Sync-1.14.0-Linux/rhubarb")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cue_sheet = json.loads(Path(args.cues).read_text(encoding="utf-8")) if args.cues and Path(args.cues).is_file() else {}

    vo_clean = out_dir / "fenrir_vo_clean.wav"
    total_dur = load_and_trim_vo(
        [Path(p) for p in args.vo], vo_clean,
        target_min_s=float(cue_sheet.get("targetMinSec", 0.0)),
        target_max_s=float(cue_sheet.get("targetMaxSec", 0.0)),
    )
    total_frames = int(math.ceil(total_dur * args.fps))
    print(f"[SYNC] Clean Fenrir VO: {total_dur/60:.2f} min ({total_dur:.2f}s | {total_frames} frames @ {args.fps} FPS)", flush=True)

    words = align_words_faster_whisper(vo_clean, args.fps)
    (out_dir / "vo_word_timestamps.json").write_text(
        json.dumps({"fps": args.fps, "durationSec": round(total_dur, 3), "totalFrames": total_frames, "words": words}, indent=2),
        encoding="utf-8",
    )
    print(f"[SYNC] Aligned {len(words)} words ({len(words)/(total_dur/60):.1f} WPM).", flush=True)
    if args.align_only:
        print("[SYNC] --align-only complete (handing off to parallel audio_mix_master & build_sets!).", flush=True)
        return

    lipsync = run_rhubarb_full(Path(args.rhubarb), vo_clean, args.fps)
    (out_dir / "lipsync_24fps.json").write_text(json.dumps({"narrator": lipsync}, indent=2), encoding="utf-8")

    bgm_bed = out_dir / "bgm_bed.wav"
    sfx_stem = out_dir / "sfx_stem.wav"
    zones, cuts = build_bgm_bed(Path(args.bgm_dir), cue_sheet, words, total_dur, args.fps, bgm_bed)
    sfx_placed = build_sfx_stem(Path(args.sfx_dir), cue_sheet, words, total_dur, args.fps, sfx_stem)

    # Dual-sidechain cinema master: BOTH Fenrir VO & big SFX hits duck BGM cleanly; SFX hits punch through!
    master_wav = out_dir / "master_audio_fenrir_en.wav"
    master_mp3 = out_dir / "master_audio_fenrir_en.mp3"
    subprocess.run([
        "ffmpeg", "-y",
        "-i", str(bgm_bed), "-i", str(vo_clean), "-i", str(sfx_stem),
        "-filter_complex",
        "[1:a]aformat=channel_layouts=stereo,asplit=2[v_sc][v_mix];"
        "[2:a]asplit=2[s_sc][s_raw];"
        "[v_sc][s_sc]amix=inputs=2:duration=first:normalize=0[sc_key];"
        "[0:a][sc_key]sidechaincompress=threshold=0.014:ratio=10:attack=12:release=320:makeup=1.0,volume=0.34[bgm_d];"
        "[s_raw]equalizer=f=2600:t=q:w=1.3:g=-2.0,volume=1.18[sfx_punch];"
        "[v_mix][bgm_d][sfx_punch]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95,loudnorm=I=-14:TP=-1.5:LRA=9[outa]",
        "-map", "[outa]", "-ar", str(SR), "-ac", "2", str(master_wav),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    subprocess.run(
        ["ffmpeg", "-y", "-i", str(master_wav), "-b:a", "192k", str(master_mp3)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    summary = {
        "durationSec": round(total_dur, 2),
        "durationMin": round(total_dur / 60.0, 2),
        "totalFrames24fps": total_frames,
        "wordsAligned": len(words),
        "wpm": round(len(words) / max(0.1, total_dur / 60.0), 1),
        "lipsyncCues": len(lipsync),
        "bgmZones": zones,
        "deadAirCuts": cuts,
        "sfxPlaced": len(sfx_placed),
        "sfxDetails": sfx_placed,
    }
    (out_dir / "audio_sync_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[MASTER] Ready: {master_mp3.name} ({total_dur/60:.2f} min | {len(sfx_placed)} loud cinema SFX)", flush=True)


if __name__ == "__main__":
    main()
