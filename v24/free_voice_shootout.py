#!/usr/bin/env python3
"""
100% Free CPU Single-Voice Storyteller Shootout (Edge-TTS vs Pocket TTS vs Supertonic 3).
Reads the Episode 1 hook in A ta place 1-voice style (narration + dialogue in one cohesive voice),
trims only outer silence via NumPy (never chops mid-sentence), and logs exact CPU speed ratios.
"""
import argparse
import asyncio
import json
import subprocess
import time
from pathlib import Path
import numpy as np
import soundfile as sf

SCRIPT = (
    "In this world, everyone is born with a Luck Percentage floating right above their head. "
    "At ninety-nine percent, traffic lights flip green before you even reach the crosswalk. "
    "Yours has been stuck at zero percent since the day you were born. "
    "Every city bus aims its puddle straight at your sneakers. "
    "Even the driver laughs through the window: Sorry kid, zero percent messes up my green-light streak! "
    "Only your little sister Lily stays beside you, tying a red ribbon on your wrist. "
    "Hold still, big brother—half of my hundred percent sticks to you! "
    "And ten seconds from now, a falling skyscraper crane is about to prove why everyone runs away."
)


def normalize_wav(in_path: Path, out_wav: Path, target_sr: int = 24000) -> float:
    tmp = out_wav.with_suffix(".norm.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(in_path), "-ar", str(target_sr), "-ac", "1", str(tmp)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    arr, sr = sf.read(str(tmp), dtype="float32")
    tmp.unlink(missing_ok=True)
    if arr.ndim > 1:
        arr = arr.mean(axis=-1)
    nz = np.where(np.abs(arr) > 0.006)[0]
    if len(nz) > 0:
        s = max(0, int(nz[0]) - int(sr * 0.05))
        e = min(len(arr), int(nz[-1]) + int(sr * 0.12))
        arr = arr[s:e]
    peak = float(np.max(np.abs(arr))) or 1.0
    arr = (arr / peak) * 0.90
    sf.write(str(out_wav), arr, sr, subtype="PCM_16")
    return round(len(arr) / float(sr), 2)


async def run_edge(voice_id: str, out_wav: Path):
    import edge_tts
    mp3_p = out_wav.with_suffix(".mp3")
    comm = edge_tts.Communicate(SCRIPT, voice_id, rate="+3%")
    await comm.save(str(mp3_p))
    dur = normalize_wav(mp3_p, out_wav)
    mp3_p.unlink(missing_ok=True)
    return dur


def run_pocket(out_wav: Path):
    from pocket_tts import TTSModel
    import scipy.io.wavfile
    model = TTSModel.load_model()
    voice_state = None
    used_voice = ""
    for cand in ("marius", "javert", "jean", "hf://kyutai/tts-voices/alba-mackenna/casual.wav"):
        try:
            voice_state = model.get_state_for_audio_prompt(cand)
            used_voice = cand
            break
        except Exception:
            continue
    if voice_state is None:
        raise RuntimeError("Could not load any Pocket TTS built-in voice.")
    audio = model.generate_audio(voice_state, SCRIPT)
    raw = out_wav.with_suffix(".raw.wav")
    arr = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
    scipy.io.wavfile.write(str(raw), int(model.sample_rate), arr)
    dur = normalize_wav(raw, out_wav)
    raw.unlink(missing_ok=True)
    return dur, used_voice


def run_supertonic(voice_name: str, out_wav: Path, tts_cache: dict):
    from supertonic import TTS
    if "tts" not in tts_cache:
        tts_cache["tts"] = TTS(auto_download=True)
    tts = tts_cache["tts"]
    style = tts.get_voice_style(voice_name=voice_name)
    try:
        wav, _ = tts.synthesize(SCRIPT, voice_style=style, lang="en")
    except TypeError:
        wav, _ = tts.synthesize(SCRIPT, voice_style=style)
    raw = out_wav.with_suffix(".raw.wav")
    tts.save_audio(wav, str(raw))
    dur = normalize_wav(raw, out_wav)
    raw.unlink(missing_ok=True)
    return dur


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    combined = []
    st_cache = {}

    tests = [
        ("01_edge_andrew", "edge", "en-US-AndrewMultilingualNeural"),
        ("02_edge_brian", "edge", "en-US-BrianMultilingualNeural"),
        ("03_pocket_marius", "pocket", "marius"),
        ("04_supertonic3_M1", "supertonic", "M1"),
        ("05_supertonic3_M2", "supertonic", "M2"),
    ]

    for label, engine, voice in tests:
        t0 = time.time()
        wav_p = out_dir / f"{label}.wav"
        try:
            if engine == "edge":
                dur = asyncio.run(run_edge(voice, wav_p))
            elif engine == "pocket":
                dur, voice = run_pocket(wav_p)
            else:
                dur = run_supertonic(voice, wav_p, st_cache)
            gen_s = round(time.time() - t0, 2)
            rtf = round(dur / max(0.01, gen_s), 2)
            results.append({"id": label, "engine": engine, "voice": voice, "status": "OK", "audioSec": dur, "genSec": gen_s, "speedX": rtf})
            print(f"[OK] {label:20s} | audio={dur:5.2f}s | cpu_time={gen_s:5.2f}s ({rtf}x realtime)", flush=True)
            arr, _ = sf.read(str(wav_p), dtype="float32")
            combined.append(arr)
            combined.append(np.zeros(int(24000 * 1.25), dtype=np.float32))
        except Exception as exc:
            gen_s = round(time.time() - t0, 2)
            results.append({"id": label, "engine": engine, "voice": voice, "status": f"ERR: {exc}", "audioSec": 0, "genSec": gen_s, "speedX": 0})
            print(f"[ERR] {label:20s} | {exc}", flush=True)

    if combined:
        mix = np.concatenate(combined)
        sf.write(str(out_dir / "00_ALL_FREE_VOICES_COMPARE.wav"), mix, 24000, subtype="PCM_16")

    (out_dir / "shootout_report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {len(combined)//2} free CPU voice samples to {out_dir}")


if __name__ == "__main__":
    main()
