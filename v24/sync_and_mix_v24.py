#!/usr/bin/env python3
"""
Stryga V24 Audio-First Sync & Studio Mixer (100% Free GitHub CPU).
Takes 1 or more Fenrir voiceover WAV/MP3 files (from Gemini 3.8 Flash TTS):
  1. Stitches cleanly with NumPy outer-edge trimming (NEVER chops mid-sentence).
  2. Runs faster-whisper (word_timestamps=True) -> vo_word_timestamps.json (exact 24 FPS frames).
  3. Runs Rhubarb Lip-Sync CLI -> lipsync_24fps.json.
  4. Mixes real studio BGM from bgm_moods_v1.zip (with mood crossfades, sidechain ducking
     at -22 dB under Fenrir, and hard 0 dB dead-air silence on scripted freeze beats)
     + real CC0 Foley from sfx_foley_v1.zip (with 2.4 kHz vocal-pocket EQ dip) -> -14 LUFS WAV.
"""
import argparse
import json
import math
import subprocess
from pathlib import Path
import numpy as np
import soundfile as sf

SR = 48000


def load_and_trim_vo(paths: list[Path], out_vo: Path) -> float:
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
            chunks.append(np.zeros(int(sr * 0.45), dtype=np.float32))
    full = np.concatenate(chunks)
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


def build_bgm_bed(bgm_dir: Path, cue_sheet: dict, total_dur: float, out_bgm: Path):
    """Builds continuous crossfaded studio BGM bed with hard 0 dB dead-air cutouts."""
    n_total = int(math.ceil(total_dur * SR))
    bed = np.zeros((n_total, 2), dtype=np.float32)
    zones = cue_sheet.get("bgmZones") or [{"startSec": 0.0, "endSec": total_dur, "mood": "curious_upbeat"}]

    for z in zones:
        s0 = max(0, int(round(float(z["startSec"]) * SR)))
        s1 = min(n_total, int(round(float(z.get("endSec", total_dur)) * SR)))
        if s1 <= s0:
            continue
        mood = z.get("mood", "curious_upbeat")
        src = bgm_dir / f"{mood}.mp3"
        if not src.is_file():
            src = next(bgm_dir.glob("*.mp3"), None)
        if not src:
            continue
        tmp = out_bgm.with_name(f"_bgm_{mood}.wav")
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
        fade = min(int(1.2 * SR), L // 4)
        if fade > 0:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
            seg[:fade] *= ramp
            seg[-fade:] *= ramp[::-1]
        bed[s0:s0 + L] += seg * float(z.get("gain", 0.36))

    # Apply hard 0 dB dead-air silence cuts on scripted freeze/twist beats
    for cut in cue_sheet.get("deadAirCuts", []):
        c0 = max(0, int(round(float(cut["startSec"]) * SR)))
        c1 = min(n_total, int(round(float(cut["endSec"]) * SR)))
        if c1 > c0:
            bed[c0:c1] = 0.0

    sf.write(str(out_bgm), np.clip(bed, -0.95, 0.95), SR, subtype="PCM_16")


def build_sfx_stem(sfx_dir: Path, cue_sheet: dict, words: list[dict], total_dur: float, out_sfx: Path):
    """Places real CC0 Foley clips cleanly at exact word timestamps or second marks."""
    manifest = json.loads((sfx_dir / "sfx_manifest.json").read_text(encoding="utf-8"))
    aliases = manifest.get("aliases", {})
    n_total = int(math.ceil(total_dur * SR))
    stem = np.zeros((n_total, 2), dtype=np.float32)

    word_lookup = {}
    for w in words:
        word_lookup.setdefault(w["clean"], []).append(w["startSec"])

    for sx in cue_sheet.get("sfxCues", []):
        at_sec = sx.get("atSec")
        if at_sec is None and sx.get("onWord"):
            key = "".join(ch for ch in sx["onWord"].lower() if ch.isalnum())
            occ = int(sx.get("occurrence", 0))
            hits = word_lookup.get(key, [])
            if occ < len(hits):
                at_sec = hits[occ] + float(sx.get("offsetSec", 0.0))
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
        gain = 10.0 ** (float(sx.get("gainDb", -6.0)) / 20.0)
        s0 = max(0, int(round(float(at_sec) * SR)))
        L = min(len(arr), n_total - s0)
        if L > 0:
            stem[s0:s0 + L] += arr[:L] * gain

    sf.write(str(out_sfx), np.clip(stem, -0.95, 0.95), SR, subtype="PCM_16")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vo", nargs="+", required=True, help="1 or more Fenrir VO wav/mp3 files in order")
    ap.add_argument("--bgm-dir", required=True)
    ap.add_argument("--sfx-dir", required=True)
    ap.add_argument("--cues", default="", help="Optional JSON cue sheet for bgmZones, deadAirCuts & sfxCues")
    ap.add_argument("--rhubarb", default="/tmp/rhubarb/Rhubarb-Lip-Sync-1.14.0-Linux/rhubarb")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    vo_clean = out_dir / "fenrir_vo_clean.wav"
    total_dur = load_and_trim_vo([Path(p) for p in args.vo], vo_clean)
    total_frames = int(math.ceil(total_dur * args.fps))
    print(f"[SYNC] Clean Fenrir VO: {total_dur:.2f}s ({total_frames} frames @ {args.fps} FPS)", flush=True)

    words = align_words_faster_whisper(vo_clean, args.fps)
    (out_dir / "vo_word_timestamps.json").write_text(
        json.dumps({"fps": args.fps, "durationSec": round(total_dur, 3), "totalFrames": total_frames, "words": words}, indent=2),
        encoding="utf-8",
    )
    print(f"[SYNC] Aligned {len(words)} words to exact 24 FPS frames.", flush=True)

    lipsync = run_rhubarb_full(Path(args.rhubarb), vo_clean, args.fps)
    (out_dir / "lipsync_24fps.json").write_text(json.dumps({"narrator": lipsync}, indent=2), encoding="utf-8")

    cue_sheet = json.loads(Path(args.cues).read_text(encoding="utf-8")) if args.cues and Path(args.cues).is_file() else {}
    bgm_bed = out_dir / "bgm_bed.wav"
    sfx_stem = out_dir / "sfx_stem.wav"
    build_bgm_bed(Path(args.bgm_dir), cue_sheet, total_dur, bgm_bed)
    build_sfx_stem(Path(args.sfx_dir), cue_sheet, words, total_dur, sfx_stem)

    # Final YouTube -14 LUFS master: sidechain-duck BGM (-22 dB) + dip 2.4kHz vocal pocket on SFX
    master = out_dir / "master_audio_fenrir_en.wav"
    subprocess.run([
        "ffmpeg", "-y",
        "-i", str(bgm_bed), "-i", str(vo_clean), "-i", str(sfx_stem),
        "-filter_complex",
        "[1:a]aformat=channel_layouts=stereo,asplit=2[v_sc][v_mix];"
        "[0:a][v_sc]sidechaincompress=threshold=0.015:ratio=9:attack=15:release=350:makeup=1.0,volume=0.35[bgm_d];"
        "[2:a]equalizer=f=2400:t=q:w=1.2:g=-4.0,volume=0.80[sfx_eq];"
        "[v_mix][bgm_d][sfx_eq]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=9[outa]",
        "-map", "[outa]", "-ar", str(SR), "-ac", "2", str(master),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"[MASTER] Ready: {master.name} ({total_dur:.2f}s @ -14 LUFS)", flush=True)


if __name__ == "__main__":
    main()
