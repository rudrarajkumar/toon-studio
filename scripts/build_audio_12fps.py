#!/usr/bin/env python3
"""
100% Automated 12 FPS Audio Pipeline (zero manual SFX downloads):
  - Generates multi-character dialogue via Kokoro-82M (kokoro-onnx)
  - Auto-fits spoken clips gently to exact 12 FPS lip-sync windows
  - Synthesizes cartoon SFX mathematically (pop, boing, stack slam, gasp, whoosh, rumble, sparkle)
  - Mixes all cues onto exact 12 FPS timestamps via FFmpeg into master_audio.wav
"""
import argparse
import json
import math
import struct
import subprocess
import wave
from pathlib import Path

SR = 24000

SPEAKER_VOICES = {
    "hero": ("am_michael", 1.12),
    "maya": ("af_bella", 1.06),
    "mayor": ("bm_george", 0.98),
    "toby": ("am_puck", 1.14),
    "narrator": ("am_adam", 1.02),
}


def write_mono_wav(path: Path, samples, sr=SR):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        buf = bytearray()
        for s in samples:
            v = max(-1.0, min(1.0, float(s)))
            buf.extend(struct.pack("<h", int(v * 32767)))
        wf.writeframes(buf)


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def synth_sfx(kind: str, out_path: Path):
    name = kind.lower()
    samples = []
    if "pop_stack" in name or "heavy" in name:
        dur = 0.42
        for i in range(int(SR * dur)):
            t = i / SR
            f = 420.0 * math.exp(-t * 14.0) + 65.0
            env = math.exp(-t * 7.5)
            thud = math.sin(2 * math.pi * f * t) * 0.78
            snap = math.sin(2 * math.pi * (1200 * math.exp(-t * 45)) * t) * math.exp(-t * 40) * 0.35
            samples.append((thud + snap) * env)
    elif "pop" in name or "crack" in name:
        dur = 0.28
        for i in range(int(SR * dur)):
            t = i / SR
            f = 220.0 + 780.0 * math.exp(-t * 28.0)
            env = math.sin(min(1.0, t / 0.008) * math.pi * 0.5) * math.exp(-t * 14.0)
            samples.append(math.sin(2 * math.pi * f * t) * env * 0.85)
    elif "boing" in name:
        dur = 0.45
        for i in range(int(SR * dur)):
            t = i / SR
            f = 190.0 + 140.0 * math.sin(2 * math.pi * 11.0 * t) * math.exp(-t * 4.0)
            env = math.exp(-t * 5.2)
            samples.append(math.sin(2 * math.pi * f * t) * env * 0.75)
    elif "gasp" in name:
        dur = 0.30
        for i in range(int(SR * dur)):
            t = i / SR
            f = 340.0 + 520.0 * (t / dur)
            env = math.sin((t / dur) * math.pi) * 0.55
            samples.append(math.sin(2 * math.pi * f * t) * env)
    elif "whoosh" in name or "run" in name or "strut" in name:
        dur = 0.38
        for i in range(int(SR * dur)):
            t = i / SR
            env = math.sin((t / dur) * math.pi)
            noise = math.sin(i * 12.9898) * 43758.5453
            noise = (noise - math.floor(noise)) * 2.0 - 1.0
            sweep = math.sin(2 * math.pi * (160 + 420 * (t / dur)) * t)
            samples.append((noise * 0.35 + sweep * 0.40) * env * 0.65)
    elif "boom" in name or "rumble" in name:
        dur = 0.85
        for i in range(int(SR * dur)):
            t = i / SR
            env = math.exp(-t * 2.8)
            low = math.sin(2 * math.pi * (55.0 + 35.0 * math.exp(-t * 8.0)) * t)
            sub = math.sin(2 * math.pi * 38.0 * t) * 0.5
            samples.append((low + sub) * env * 0.65)
    elif "sparkle" in name or "chime" in name:
        dur = 0.65
        freqs = [880.0, 1108.73, 1318.51, 1760.0, 2093.0]
        for i in range(int(SR * dur)):
            t = i / SR
            val = 0.0
            for idx, fq in enumerate(freqs):
                dt = t - idx * 0.06
                if dt > 0:
                    val += math.sin(2 * math.pi * fq * dt) * math.exp(-dt * 8.0) * 0.24
            samples.append(val)
    else:
        dur = 0.22
        for i in range(int(SR * dur)):
            t = i / SR
            samples.append(math.sin(2 * math.pi * 520.0 * t) * math.exp(-t * 15.0) * 0.6)
    write_mono_wav(out_path, samples)


def generate_vo_lines(vo_cues, out_dir: Path, model_path: Path, voices_path: Path, fps: float):
    from kokoro_onnx import Kokoro
    import soundfile as sf

    if not model_path.exists() or model_path.stat().st_size < 10_000_000:
        raise RuntimeError(f"Kokoro ONNX model missing or corrupt: {model_path}")
    if not voices_path.exists() or voices_path.stat().st_size < 1_000_000:
        raise RuntimeError(f"Kokoro voices bin missing or corrupt: {voices_path}")

    kokoro = Kokoro(str(model_path), str(voices_path))
    avail_voices = list(kokoro.get_voices()) if hasattr(kokoro, "get_voices") else []
    print(f"[AUDIO] Kokoro-82M loaded: {model_path.name} ({model_path.stat().st_size / 1e6:.1f} MB, {len(avail_voices)} voices)")

    out_files = []
    for idx, cue in enumerate(vo_cues):
        wav_path = out_dir / f"vo_{idx:03d}_{cue['id']}.wav"
        voice, speed = SPEAKER_VOICES.get(cue.get("speaker", "hero"), ("am_michael", 1.05))
        if avail_voices and voice not in avail_voices:
            fallback = "af_bella" if voice.startswith("af_") and "af_bella" in avail_voices else ("am_michael" if "am_michael" in avail_voices else avail_voices[0])
            print(f"[AUDIO] Voice '{voice}' not in bin; falling back to '{fallback}'")
            voice = fallback
        samples, sr = kokoro.create(cue["text"], voice=voice, speed=speed, lang="en-us")
        sf.write(str(wav_path), samples, sr, subtype="PCM_16")
        dur = wav_duration(wav_path)
        win_sec = max(0.35, (cue["endFrame"] - cue["startFrame"] + 1) / fps)
        # Gentle tempo compression (capped at 1.38x) only if spoken line exceeds animated window
        tempo = min(1.38, max(1.0, dur / (win_sec * 1.12))) if dur > win_sec * 1.12 else 1.0
        print(f"[AUDIO] VO #{idx:02d} ({cue['speaker']}, {voice}): {dur:.2f}s vs {win_sec:.2f}s window (atempo={tempo:.2f}) | {cue['text']}")
        out_files.append((cue, wav_path, tempo))
    return out_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cues", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="/tmp/kokoro/kokoro-v1.0.onnx")
    ap.add_argument("--voices", default="/tmp/kokoro/voices-v1.0.bin")
    args = ap.parse_args()

    cues = json.loads(Path(args.cues).read_text(encoding="utf-8"))
    fps = float(cues.get("fps", 12))
    total_frames = int(cues.get("totalFrames", 720))
    total_dur = total_frames / fps

    out_dir = Path(args.out)
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    vo_entries = generate_vo_lines(cues.get("voCues", []), clips_dir, Path(args.model), Path(args.voices), fps)
    sfx_entries = []
    for idx, sfx in enumerate(cues.get("sfxCues", [])):
        sp = clips_dir / f"sfx_{idx:03d}_{Path(sfx['file']).stem}.wav"
        synth_sfx(sfx["file"], sp)
        sfx_entries.append((sfx, sp))

    master_wav = out_dir / "master_audio.wav"
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-t", f"{total_dur:.3f}",
        "-i", f"anullsrc=r={SR}:cl=mono",
    ]
    filter_parts = []
    mix_labels = ["[0:a]"]
    in_idx = 1

    for cue, wp, tempo in vo_entries:
        cmd.extend(["-i", str(wp)])
        delay_ms = int(round((cue["startFrame"] / fps) * 1000))
        lbl = f"[v{in_idx}]"
        tempo_str = f"atempo={tempo:.3f}," if tempo > 1.01 else ""
        filter_parts.append(f"[{in_idx}:a]aresample={SR},{tempo_str}adelay={delay_ms}:all=1,volume=1.22{lbl}")
        mix_labels.append(lbl)
        in_idx += 1

    for sfx, sp in sfx_entries:
        cmd.extend(["-i", str(sp)])
        delay_ms = int(round((sfx["frame"] / fps) * 1000))
        gain_db = float(sfx.get("gainDb", 0))
        lbl = f"[s{in_idx}]"
        filter_parts.append(f"[{in_idx}:a]aresample={SR},adelay={delay_ms}:all=1,volume={gain_db}dB{lbl}")
        mix_labels.append(lbl)
        in_idx += 1

    mix_chain = (
        ";".join(filter_parts)
        + (";" if filter_parts else "")
        + f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,alimiter=limit=0.95[outa]"
    )
    cmd.extend([
        "-filter_complex", mix_chain,
        "-map", "[outa]",
        "-ar", str(SR),
        "-ac", "1",
        str(master_wav),
    ])
    subprocess.run(cmd, check=True)
    print(f"[AUDIO] Built {master_wav} ({total_dur:.2f}s, {len(vo_entries)} VO, {len(sfx_entries)} SFX)")


if __name__ == "__main__":
    main()
