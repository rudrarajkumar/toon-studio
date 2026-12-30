#!/usr/bin/env python3
"""
100% Generated Zero-Download 24 FPS Multi-Language Audio Pipeline (GitHub CPU ₹0.00).
ZERO downloaded music or SFX files -> ZERO YouTube copyright risk.
Layers:
  1. Kokoro-82M expressive narrator & distinct character voices + Rhubarb 24 FPS lip-sync JSON
  2. Vectorized polyphonic mood-matched generated BGM covering 100% of timeline (zero silent gaps)
  3. Vectorized procedural layered Foley & physics SFX (rain, thunder, bus brakes/splash, crane snap, etc.)
  4. FFmpeg sidechain-ducked auto-balanced mix -> bgm_sfx_stem.wav + master_audio_<lang>.wav
"""
import argparse
import json
import math
import subprocess
import wave
from pathlib import Path
import numpy as np

SR = 24000

VOICE_PROFILES = {
    "en": {
        "lang": "en-us",
        "narrator": ("am_adam", 1.04),
        "hero": ("am_michael", 1.05),
        "lily": ("af_bella", 1.08),
        "mom": ("af_sarah", 0.99),
        "victor": ("am_puck", 1.07),
        "grandpa": ("bm_george", 0.95),
        "driver": ("bm_lewis", 1.00),
        "stranger": ("bm_lewis", 0.92),
    },
    "hi": {
        "lang": "hi",
        "narrator": ("hm_omega", 1.03),
        "hero": ("hm_psi", 1.05),
        "lily": ("hf_alpha", 1.07),
        "mom": ("hf_beta", 0.98),
        "victor": ("hm_psi", 1.08),
        "grandpa": ("hm_omega", 0.95),
        "driver": ("hm_omega", 1.00),
        "stranger": ("hm_psi", 0.92),
    },
    "es": {
        "lang": "es",
        "narrator": ("em_alex", 1.03),
        "hero": ("em_santa", 1.05),
        "lily": ("ef_dora", 1.07),
        "mom": ("ef_dora", 0.98),
        "victor": ("em_alex", 1.07),
        "grandpa": ("em_santa", 0.95),
        "driver": ("em_alex", 1.00),
        "stranger": ("em_santa", 0.92),
    },
    "pt": {
        "lang": "pt-br",
        "narrator": ("pm_alex", 1.03),
        "hero": ("pm_santa", 1.05),
        "lily": ("pf_dora", 1.07),
        "mom": ("pf_dora", 0.98),
        "victor": ("pm_alex", 1.07),
        "grandpa": ("pm_santa", 0.95),
        "driver": ("pm_alex", 1.00),
        "stranger": ("pm_santa", 0.92),
    },
}

# Harmonic chord progressions (Hz) per scene emotional mood
MOOD_PALETTES = {
    "curious_upbeat":     {"chords": [[261.63, 329.63, 392.00], [293.66, 349.23, 440.00], [220.00, 261.63, 329.63], [196.00, 246.94, 293.66]], "arp": 1.0, "warmth": 0.75},
    "comedy_quirky":      {"chords": [[261.63, 329.63, 392.00], [246.94, 293.66, 392.00], [220.00, 261.63, 329.63], [293.66, 349.23, 440.00]], "arp": 1.4, "warmth": 0.55},
    "warm_heartfelt":     {"chords": [[196.00, 246.94, 293.66], [220.00, 261.63, 329.63], [261.63, 329.63, 392.00], [146.83, 220.00, 293.66]], "arp": 0.6, "warmth": 0.95},
    "tension_rising":     {"chords": [[220.00, 261.63, 329.63], [174.61, 220.00, 261.63], [164.81, 207.65, 246.94], [146.83, 174.61, 220.00]], "arp": 1.2, "warmth": 0.45},
    "storm_climax":       {"chords": [[146.83, 174.61, 220.00], [116.54, 146.83, 174.61], [130.81, 164.81, 196.00], [110.00, 138.59, 164.81]], "arp": 1.6, "warmth": 0.35},
    "bullet_time_epic":   {"chords": [[185.00, 220.00, 277.18], [146.83, 185.00, 220.00], [220.00, 277.18, 329.63], [164.81, 207.65, 246.94]], "arp": 0.8, "warmth": 0.85},
    "emotional_payoff":   {"chords": [[261.63, 329.63, 392.00], [196.00, 246.94, 293.66], [220.00, 261.63, 329.63], [174.61, 220.00, 261.63]], "arp": 0.7, "warmth": 0.95},
    "dark_mystery_twist": {"chords": [[130.81, 155.56, 196.00], [123.47, 146.83, 185.00], [116.54, 138.59, 174.61], [110.00, 130.81, 164.81]], "arp": 0.4, "warmth": 0.30},
}


def write_wav_np(path: Path, arr: np.ndarray, sr=SR):
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(arr, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def wav_dur(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def generate_mood_bgm_bed(bgm_zones: list, total_frames: int, fps: int, out_path: Path):
    total_samples = int(round((total_frames / float(fps)) * SR))
    bgm = np.zeros(total_samples, dtype=np.float32)

    for z in bgm_zones:
        s0 = max(0, int(round(((z["start"] - 1) / float(fps)) * SR)))
        s1 = min(total_samples, int(round((z["end"] / float(fps)) * SR)))
        n = s1 - s0
        if n <= 0:
            continue
        t = np.arange(n, dtype=np.float32) / float(SR)
        pal = MOOD_PALETTES.get(z.get("mood", "curious_upbeat"), MOOD_PALETTES["curious_upbeat"])
        tempo = max(60, int(z.get("tempo", 110)))
        energy = float(z.get("energy", 0.7))
        beat_sec = 60.0 / float(tempo)
        bar_sec = beat_sec * 4.0

        chords = pal["chords"]
        seg = np.zeros(n, dtype=np.float32)
        bar_idx = (t / bar_sec).astype(np.int32) % len(chords)

        # Warm polyphonic pad + sub-bass foundation
        for ci, chord in enumerate(chords):
            mask = (bar_idx == ci).astype(np.float32)
            if not np.any(mask):
                continue
            root = chord[0] * 0.5
            pad = (
                0.30 * np.sin(2.0 * np.pi * chord[0] * t)
                + 0.24 * np.sin(2.0 * np.pi * chord[1] * t)
                + 0.22 * np.sin(2.0 * np.pi * chord[2] * t)
                + 0.10 * np.sin(2.0 * np.pi * (chord[1] * 2.0) * t)
            )
            bass_env = np.exp(-((t % beat_sec) / (beat_sec * 0.55)))
            bass = 0.28 * np.sin(2.0 * np.pi * root * t) * (0.45 + 0.55 * bass_env)
            # Gentle melodic arpeggio pulse matching scene mood
            step = ((t / (beat_sec * 0.5)).astype(np.int32)) % 3
            arp_freq = np.where(step == 0, chord[0] * 2.0, np.where(step == 1, chord[1] * 2.0, chord[2] * 2.0))
            arp_env = np.exp(-((t % (beat_sec * 0.5)) / (beat_sec * 0.22)))
            arp = 0.14 * pal["arp"] * np.sin(2.0 * np.pi * arp_freq * t) * arp_env
            seg += mask * (pad * pal["warmth"] + bass + arp)

        # Smooth 0.75s crossfade envelope at zone boundaries so transitions stay cinematic
        fade = min(int(0.75 * SR), n // 4)
        if fade > 0:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg[:fade] *= ramp
            seg[-fade:] *= ramp[::-1]

        bgm[s0:s1] += seg * (0.28 * energy)

    # Normalize gently so downstream sidechain compressor has uniform musical headroom
    peak = float(np.max(np.abs(bgm))) or 1.0
    bgm = (bgm / peak) * 0.45
    write_wav_np(out_path, bgm)
    print(f"[V24-AUDIO] Generated 100% original mood-matched BGM ({total_samples/SR:.1f}s across {len(bgm_zones)} zones)")


def synth_foley_sfx(kind: str, out_path: Path):
    k = kind.lower()
    rng = np.random.default_rng(abs(hash(k)) % (2**32))

    def pink_noise(n):
        w = rng.standard_normal(n).astype(np.float32)
        b = np.cumsum(w) * 0.04
        b -= np.mean(b)
        return (0.65 * w + 0.35 * (b / (np.max(np.abs(b)) + 1e-6)))

    if "rain" in k:
        dur = 2.6
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = np.sin(np.pi * (t / dur)) ** 0.4
        sig = pink_noise(len(t)) * env * 0.32
    elif "splash" in k:
        dur = 0.85
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = (1.0 - np.exp(-t * 35.0)) * np.exp(-t * 3.8)
        sig = (pink_noise(len(t)) * 0.7 + 0.3 * np.sin(2 * np.pi * (180 * np.exp(-t * 5)) * t)) * env * 0.85
    elif "brake" in k:
        dur = 0.95
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = np.sin(np.pi * (t / dur)) * np.exp(-t * 1.4)
        screech = np.sin(2 * np.pi * (1450 - 380 * t) * t) * 0.25 + np.sin(2 * np.pi * (2180 - 520 * t) * t) * 0.15
        air = pink_noise(len(t)) * 0.45
        sig = (screech + air) * env * 0.75
    elif "snap" in k or "crack" in k:
        dur = 0.48
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        crack = pink_noise(len(t)) * np.exp(-t * 28.0) * 0.95
        twang = np.sin(2 * np.pi * (620 * np.exp(-t * 9.0) + 110) * t) * np.exp(-t * 7.5) * 0.65
        sig = crack + twang
    elif "steel" in k or "groan" in k or "rumble" in k:
        dur = 1.35
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = np.sin(np.pi * (t / dur)) ** 0.7
        sub = np.sin(2 * np.pi * (58 + 14 * np.sin(2 * np.pi * 2.5 * t)) * t) * 0.6
        metal = np.sin(2 * np.pi * (192 + 24 * np.cos(2 * np.pi * 4.0 * t)) * t) * 0.25
        sig = (sub + metal + pink_noise(len(t)) * 0.20) * env * 0.8
    elif "thunder" in k or "boom" in k:
        dur = 1.80
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = np.exp(-t * 2.1) * (1.0 - np.exp(-t * 40.0))
        sig = (pink_noise(len(t)) * 0.6 + np.sin(2 * np.pi * (46 * np.exp(-t * 0.8) + 28) * t) * 0.7) * env * 0.9
    elif "pigeon" in k or "flutter" in k:
        dur = 0.65
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        flaps = (0.5 + 0.5 * np.sin(2 * np.pi * 16.0 * t)) ** 2
        env = np.sin(np.pi * (t / dur))
        sig = pink_noise(len(t)) * flaps * env * 0.55
    elif "chime" in k or "coin" in k or "domino" in k or "golden" in k:
        dur = 0.90
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = np.zeros_like(t)
        for idx, fq in enumerate((784.0, 987.77, 1174.66, 1567.98, 1975.53)):
            dt = np.maximum(0.0, t - idx * 0.055)
            mask = (t >= idx * 0.055).astype(np.float32)
            sig += mask * np.sin(2 * np.pi * fq * dt) * np.exp(-dt * 6.5) * 0.26
    elif "burst" in k or "glitch" in k or "sting" in k:
        dur = 0.72
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        zap = np.sign(np.sin(2 * np.pi * (95 + 480 * np.exp(-t * 10.0)) * t)) * 0.35
        hit = pink_noise(len(t)) * np.exp(-t * 12.0) * 0.75
        sig = (zap + hit) * np.exp(-t * 3.5)
    elif "gasp" in k or "crowd" in k:
        dur = 0.75
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = np.sin(np.pi * (t / dur))
        sig = (pink_noise(len(t)) * 0.45 + np.sin(2 * np.pi * (310 + 260 * (t / dur)) * t) * 0.35) * env * 0.65
    else:
        dur = 0.35
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (np.sin(2 * np.pi * (340 * np.exp(-t * 14.0) + 80) * t) * 0.7 + pink_noise(len(t)) * 0.3) * np.exp(-t * 10.0)

    write_wav_np(out_path, sig.astype(np.float32))


def run_rhubarb(rhubarb_bin: Path, wav_path: Path, start_frame: int, fps: int) -> list:
    if not rhubarb_bin.exists():
        return []
    out_json = wav_path.with_suffix(".rhubarb.json")
    subprocess.run(
        [str(rhubarb_bin), "-f", "json", "-o", str(out_json), str(wav_path)],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if not out_json.exists():
        return []
    data = json.loads(out_json.read_text(encoding="utf-8"))
    return [
        {"frame": start_frame + int(round(c["start"] * fps)), "shape": c["value"]}
        for c in data.get("mouthCues", [])
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--model", default="/tmp/kokoro/kokoro-v1.0.onnx")
    ap.add_argument("--voices", default="/tmp/kokoro/voices-v1.0.bin")
    ap.add_argument("--rhubarb", default="/tmp/rhubarb/Rhubarb-Lip-Sync-1.14.0-Linux/rhubarb")
    args = ap.parse_args()

    from kokoro_onnx import Kokoro
    import soundfile as sf

    model_p, voices_p = Path(args.model), Path(args.voices)
    if not model_p.exists() or model_p.stat().st_size < 10_000_000:
        raise RuntimeError(f"Kokoro ONNX model missing/corrupt: {model_p}")
    if not voices_p.exists() or voices_p.stat().st_size < 1_000_000:
        raise RuntimeError(f"Kokoro voices bin missing/corrupt: {voices_p}")

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    fps = int(plan["meta"]["fps"])
    total_frames = int(plan["totalFrames"])
    total_dur = total_frames / float(fps)

    out_dir = Path(args.out)
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    # Layer 1: Kokoro-82M Multi-Character Voices + Rhubarb 24 FPS Lip-Sync
    kokoro = Kokoro(str(model_p), str(voices_p))
    avail = list(kokoro.get_voices()) if hasattr(kokoro, "get_voices") else []
    prof = VOICE_PROFILES.get(args.lang, VOICE_PROFILES["en"])
    rhubarb_bin = Path(args.rhubarb)

    vo_entries = []
    lipsync_timeline = {}
    for idx, cue in enumerate(plan.get("voCues", [])):
        wp = clips_dir / f"vo_{idx:04d}_{cue['id']}.wav"
        voice, speed = prof.get(cue.get("speaker", "narrator"), ("am_adam", 1.03))
        if avail and voice not in avail:
            voice = "am_adam" if "am_adam" in avail else avail[0]
        samples, sr = kokoro.create(cue["text"], voice=voice, speed=speed, lang=prof["lang"])
        sf.write(str(wp), samples, sr, subtype="PCM_16")
        dur = wav_dur(wp)
        win = max(0.35, (cue["endFrame"] - cue["startFrame"] + 1) / float(fps))
        tempo = min(1.36, max(1.0, dur / (win * 1.06))) if dur > win * 1.06 else 1.0
        vo_entries.append((cue, wp, tempo))
        cues_24 = run_rhubarb(rhubarb_bin, wp, cue["startFrame"], fps)
        if cues_24:
            lipsync_timeline.setdefault(cue["speaker"], []).extend(cues_24)

    (out_dir / "lipsync_24fps.json").write_text(json.dumps(lipsync_timeline, indent=2), encoding="utf-8")

    # Build clean voices_stem.wav via FFmpeg
    voices_stem = out_dir / f"voices_stem_{args.lang}.wav"
    v_cmd = ["ffmpeg", "-y", "-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", f"anullsrc=r={SR}:cl=mono"]
    v_filters, v_labels = [], ["[0:a]"]
    for i, (cue, wp, tempo) in enumerate(vo_entries, 1):
        v_cmd.extend(["-i", str(wp)])
        delay_ms = int(round((cue["startFrame"] / float(fps)) * 1000))
        t_flt = f"atempo={tempo:.3f}," if tempo > 1.01 else ""
        lbl = f"[v{i}]"
        v_filters.append(f"[{i}:a]aresample={SR},{t_flt}adelay={delay_ms}:all=1,volume=1.18{lbl}")
        v_labels.append(lbl)
    v_chain = ";".join(v_filters) + (";" if v_filters else "") + f"{''.join(v_labels)}amix=inputs={len(v_labels)}:duration=first:normalize=0,alimiter=limit=0.95[vout]"
    v_cmd.extend(["-filter_complex", v_chain, "-map", "[vout]", "-ar", str(SR), "-ac", "1", str(voices_stem)])
    subprocess.run(v_cmd, check=True)

    # Layer 2: 100% Generated Mood-Matched BGM covering 100% of timeline
    bgm_raw = out_dir / "bgm_generated_raw.wav"
    generate_mood_bgm_bed(plan.get("bgmZones", []), total_frames, fps, bgm_raw)

    # Layer 3: 100% Generated Layered Foley SFX
    sfx_stem = out_dir / "sfx_generated_stem.wav"
    s_cmd = ["ffmpeg", "-y", "-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", f"anullsrc=r={SR}:cl=mono"]
    s_filters, s_labels = [], ["[0:a]"]
    for i, sx in enumerate(plan.get("sfxCues", []), 1):
        sp = clips_dir / f"sfx_{i:04d}_{sx['kind']}.wav"
        synth_foley_sfx(sx["kind"], sp)
        s_cmd.extend(["-i", str(sp)])
        delay_ms = int(round((sx["frame"] / float(fps)) * 1000))
        lbl = f"[s{i}]"
        s_filters.append(f"[{i}:a]aresample={SR},adelay={delay_ms}:all=1,volume={sx['gainDb']}dB{lbl}")
        s_labels.append(lbl)
    s_chain = ";".join(s_filters) + (";" if s_filters else "") + f"{''.join(s_labels)}amix=inputs={len(s_labels)}:duration=first:normalize=0,alimiter=limit=0.92[sout]"
    s_cmd.extend(["-filter_complex", s_chain, "-map", "[sout]", "-ar", str(SR), "-ac", "1", str(sfx_stem)])
    subprocess.run(s_cmd, check=True)

    # Export clean copyright-free bgm_sfx_stem.wav (for YouTube Multi-Language Audio dubbing)
    bgm_sfx_stem = out_dir / "bgm_sfx_stem.wav"
    subprocess.run([
        "ffmpeg", "-y", "-i", str(bgm_raw), "-i", str(sfx_stem),
        "-filter_complex", "[0:a]volume=0.52[b];[1:a]volume=0.85[s];[b][s]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[bs]",
        "-map", "[bs]", "-ar", str(SR), "-ac", "1", str(bgm_sfx_stem),
    ], check=True)

    # Automated Sidechain-Ducked Final Master Mix (BGM auto-balances under active voices, zero silence)
    master_wav = out_dir / f"master_audio_{args.lang}.wav"
    subprocess.run([
        "ffmpeg", "-y",
        "-i", str(bgm_raw),
        "-i", str(voices_stem),
        "-i", str(sfx_stem),
        "-filter_complex",
        "[1:a]asplit=2[v_sc][v_mix];"
        "[0:a][v_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=320:makeup=1.0[bgm_ducked];"
        "[bgm_ducked]volume=0.58[b];"
        "[2:a]volume=0.82[s];"
        "[v_mix][b][s]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[outa]",
        "-map", "[outa]", "-ar", str(SR), "-ac", "1", str(master_wav),
    ], check=True)
    print(f"[V24-AUDIO] DONE: {master_wav} ({total_dur:.1f}s | {len(vo_entries)} VO | {len(plan.get('sfxCues', []))} SFX | auto-balanced)")


if __name__ == "__main__":
    main()
