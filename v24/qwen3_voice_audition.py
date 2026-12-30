#!/usr/bin/env python3
"""
Qwen3-TTS-12Hz-1.7B-VoiceDesign Expressive Voice Audition (PowerPod GPU).
Generates:
  - 3 unique 21-year-old textured male narrator candidates
  - Genuine 9-year-old little sister voice (Lily)
  - Age-, gender-, and emotion-acted samples for full Episode 01 cast
  - Combined clean audition WAV + JSON manifest for locking winner in voices-v1
"""
import argparse
import inspect
import json
from pathlib import Path
import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

AUDITION_ITEMS = [
    {
        "id": "01_narrator_A_warm_grit_21yo",
        "role": "narrator_candidate_A",
        "instruct": "A 21-year-old young man speaking on a close studio microphone with a natural warm textured voice, subtle gravelly vocal fry, lively conversational storytelling cadence, genuine curiosity, and human breath pauses—sounding like a charismatic real creator, never like a robotic announcer.",
        "text": "In this world, everyone is born with a Luck Percentage floating right above their head. At ninety-nine percent, traffic lights flip green before you even reach the crosswalk. Yours has been stuck at zero percent since the day you were born—and ten seconds from now, a falling skyscraper crane is about to prove why everyone runs away from you.",
    },
    {
        "id": "02_narrator_B_sharp_witty_21yo",
        "role": "narrator_candidate_B",
        "instruct": "A 21-year-old male storyteller with a crisp, slightly dry, effortlessly expressive voice, quick witty pacing, subtle amused smile in his tone, intimate close-mic clarity, and engaging conversational energy.",
        "text": "In this world, everyone is born with a Luck Percentage floating right above their head. At ninety-nine percent, traffic lights flip green before you even reach the crosswalk. Yours has been stuck at zero percent since the day you were born—and ten seconds from now, a falling skyscraper crane is about to prove why everyone runs away from you.",
    },
    {
        "id": "03_narrator_C_deep_textured_21yo",
        "role": "narrator_candidate_C",
        "instruct": "A 21-year-old guy with a slightly deeper, husky, naturally textured young baritone voice, relaxed authentic delivery, subtle suspenseful intensity, and rich human vocal texture.",
        "text": "In this world, everyone is born with a Luck Percentage floating right above their head. At ninety-nine percent, traffic lights flip green before you even reach the crosswalk. Yours has been stuck at zero percent since the day you were born—and ten seconds from now, a falling skyscraper crane is about to prove why everyone runs away from you.",
    },
    {
        "id": "04_lily_9yo_real_kid",
        "role": "lily",
        "instruct": "A real 9-year-old little girl with a naturally high, bright, innocent child's voice, bubbly excited energy, sweet playful cadence, and warm affectionate tone.",
        "text": "Hold still, big brother! Look, if I tie this lucky red ribbon on your wrist every single morning, then half of my hundred percent sticks to you. Promise you won't take it off, okay?",
    },
    {
        "id": "05_hero_16yo_underdog",
        "role": "hero",
        "instruct": "A 16-year-old teenage boy with an earnest, slightly raw youthful voice, starting with breathless disbelief and shifting into stubborn grit and determination.",
        "text": "Wait, are you serious right now? Every single bus splashes me, my chair breaks in math class, and now you want a live TV bet? Fine. Deal. Keep your checkbook ready, Victor!",
    },
    {
        "id": "06_victor_17yo_smug_rival",
        "role": "victor",
        "instruct": "A 17-year-old arrogant wealthy teenage boy with a sharp, smug, mocking tone, condescending amusement, and fast confident delivery.",
        "text": "Careful sitting near Zero, everyone. His bad luck might leak onto your exam scores. Sixty seconds on my obstacle course—survive without tripping, and I pay your mom's bakery rent for a whole year.",
    },
    {
        "id": "07_mom_42yo_emotional",
        "role": "mom",
        "instruct": "A warm, loving mother in her early forties speaking softly with trembling emotion, quiet fear shifting into tender heartbreak, voice slightly cracking as she confesses a secret.",
        "text": "No... he's starting to pull too hard. Sweetheart, Lily was born fragile with zero percent. The second baby-you held her tiny hand in the hospital, your numbers swapped so she could survive.",
    },
    {
        "id": "08_grandpa_70yo_cheerful",
        "role": "grandpa",
        "instruct": "A cheerful 70-year-old grandfather with a warm, slightly raspy elderly voice, jovial chuckle, gentle relaxed pacing, and comforting kindness.",
        "text": "Haha, whoa there! Caught another falling watermelon without even looking! Don't you worry, kiddo—your lucky turn is coming sooner than you think.",
    },
    {
        "id": "09_driver_45yo_gruff",
        "role": "driver",
        "instruct": "A 45-year-old gruff, impatient working-class city bus driver with a gravelly mid-low voice, blunt and mildly annoyed.",
        "text": "Hey, sorry kid—zero percent messes up my green-light streak! Walk to school like everybody else!",
    },
    {
        "id": "10_stranger_35yo_cold_villain",
        "role": "stranger",
        "instruct": "A calm, chilling man in his mid-thirties with a smooth, low, resonant dark voice, slow deliberate pacing, eerie quiet menace, and a faint cold smirk.",
        "text": "You give all your luck away to protect them. How sweet. Wait until you see what happens when someone takes it instead.",
    },
]


def trim_edges_numpy(arr: np.ndarray, sr: int, thresh: float = 0.006) -> np.ndarray:
    """Safely trims ONLY outer leading/trailing silence (NEVER chops mid-sentence pauses)."""
    arr = np.asarray(arr, dtype=np.float32).squeeze()
    if arr.ndim > 1:
        arr = arr.mean(axis=-1)
    nz = np.where(np.abs(arr) > thresh)[0]
    if len(nz) > 0:
        s = max(0, int(nz[0]) - int(sr * 0.05))
        e = min(len(arr), int(nz[-1]) + int(sr * 0.14))
        arr = arr[s:e]
    peak = float(np.max(np.abs(arr))) or 1.0
    return (arr / peak) * 0.90


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    print("[QWEN3-TTS] Loading Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign on CUDA...")
    try:
        model = Qwen3TTSModel.from_pretrained(
            "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            device_map="cuda:0",
            dtype=torch.bfloat16,
        )
    except TypeError:
        model = Qwen3TTSModel.from_pretrained(
            "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            device_map="cuda:0",
            torch_dtype=torch.bfloat16,
        )

    sig_params = inspect.signature(model.generate_voice_design).parameters
    inst_kw = "instruct" if "instruct" in sig_params else "voice_description"
    print(f"[QWEN3-TTS] Model loaded! Using keyword '{inst_kw}' on {torch.cuda.get_device_name(0)}")

    combined = []
    manifest = []
    sr_final = 24000

    for idx, item in enumerate(AUDITION_ITEMS, 1):
        kwargs = {
            "text": item["text"],
            "language": "English",
            inst_kw: item["instruct"],
        }
        wavs, sr = model.generate_voice_design(**kwargs)
        sr_final = int(sr)
        clean = trim_edges_numpy(wavs[0], sr_final)
        dur = round(len(clean) / float(sr_final), 2)
        wav_path = out_dir / f"{item['id']}.wav"
        sf.write(str(wav_path), clean, sr_final, subtype="PCM_16")
        print(f"[QWEN3-TTS] ({idx:02d}/{len(AUDITION_ITEMS)}) Saved {wav_path.name} ({dur:.2f}s @ {sr_final}Hz)", flush=True)

        manifest.append({
            "id": item["id"],
            "role": item["role"],
            "file": wav_path.name,
            "durSec": dur,
            "sr": sr_final,
            "instruct": item["instruct"],
            "text": item["text"],
        })
        combined.append(clean)
        combined.append(np.zeros(int(sr_final * 0.95), dtype=np.float32))

    full_mix = np.concatenate(combined)
    full_path = out_dir / "stryga_qwen3_full_audition.wav"
    sf.write(str(full_path), full_mix, sr_final, subtype="PCM_16")
    (out_dir / "audition_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[QWEN3-TTS] ALL DONE! Combined audition: {full_path.name} ({len(full_mix)/sr_final:.1f}s)")


if __name__ == "__main__":
    main()
