#!/usr/bin/env python3
"""
Stryga V24 Audio-First Zero-Overlap Engine (100% Generated, Zero Copyright Risk).
Fixes:
  1. Loads permanent channel narrator & cast DNA from v24/voice_studio_lock.json
     using Kokoro-82M style-vector blending (kokoro.get_voice_style) + FFmpeg mic EQ.
  2. Enforces strict sequential anti-collision cursor (ZERO voice overlaps ever!).
  3. Exports exact frame-accurate timing manifest (audio_timing_24fps.json) + Rhubarb 24 FPS lip-sync.
  4. Replaces harsh raw sine loops with warm low-pass filtered felt-piano/cello pads
     and grounded band-limited Foley SFX tucked cleanly around dialogue.
"""
import argparse
import json
import subprocess
import wave
from pathlib import Path
import numpy as np

SR = 24000
VOICE_LOCK_PATH = Path(__file__).resolve().parent / "voice_studio_lock.json"

MOOD_CHORDS = {
    "curious_upbeat":     [[130.81, 164.81, 196.00, 246.94], [146.83, 174.61, 220.00, 261.63], [110.00, 164.81, 196.00, 261.63], [98.00, 146.83, 196.00, 246.94]],
    "comedy_quirky":      [[130.81, 164.81, 196.00, 293.66], [110.00, 164.81, 196.00, 261.63], [174.61, 220.00, 261.63, 329.63], [146.83, 196.00, 246.94, 293.66]],
    "warm_heartfelt":     [[98.00, 146.83, 196.00, 246.94], [110.00, 164.81, 196.00, 261.63], [130.81, 164.81, 196.00, 293.66], [146.83, 220.00, 261.63, 293.66]],
    "tension_rising":     [[110.00, 130.81, 164.81, 220.00], [87.31, 130.81, 164.81, 207.65], [82.41, 123.47, 164.81, 196.00], [98.00, 123.47, 146.83, 196.00]],
    "storm_climax":       [[73.42, 110.00, 146.83, 174.61], [58.27, 116.54, 146.83, 174.61], [65.41, 98.00, 130.81, 164.81], [55.00, 110.00, 138.59, 164.81]],
    "bullet_time_epic":   [[92.50, 138.59, 185.00, 220.00], [73.42, 110.00, 146.83, 185.00], [110.00, 164.81, 220.00, 277.18], [82.41, 123.47, 164.81, 207.65]],
    "emotional_payoff":   [[130.81, 196.00, 246.94, 329.63], [98.00, 146.83, 196.00, 293.66], [110.00, 164.81, 220.00, 261.63], [87.31, 130.81, 174.61, 261.63]],
    "dark_mystery_twist": [[65.41, 98.00, 155.56, 196.00], [61.74, 92.50, 146.83, 185.00], [58.27, 87.31, 138.59, 174.61], [55.00, 82.41, 130.81, 164.81]],
}


def write_wav_np(path: Path, arr: np.ndarray, sr=SR):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(arr, -0.96, 0.96) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def wav_dur(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def smooth_lowpass(sig: np.ndarray, taps: int = 15) -> np.ndarray:
    """Simple zero-phase moving-average filter to remove harsh digital/8-bit aliasing."""
    if taps <= 1 or len(sig) < taps:
        return sig
    k = np.hanning(taps).astype(np.float32)
    k /= float(np.sum(k))
    return np.convolve(sig, k, mode="same").astype(np.float32)


def resolve_blended_voice(kokoro, avail: list, profile: dict):
    blend = profile.get("blend") or {}
    vecs, wsum = None, 0.0
    for vname, weight in blend.items():
        if avail and vname not in avail:
            continue
        try:
            style = kokoro.get_voice_style(vname)
            w = float(weight)
            vecs = (style * w) if vecs is None else (vecs + style * w)
            wsum += w
        except Exception:
            continue
    if vecs is not None and wsum > 0:
        return vecs / wsum
    # Safe fallback if blend unavailable
    for fb in ("am_puck", "am_liam", "am_michael"):
        if not avail or fb in avail:
            return fb
    return avail[0] if avail else "am_puck"


def synthesize_voiced_clip(kokoro, avail: list, lang_cfg: dict, speaker: str, text: str, out_wav: Path):
    profiles = lang_cfg["profiles"]
    prof = profiles.get(speaker, profiles["narrator"])
    voice_obj = resolve_blended_voice(kokoro, avail, prof)
    speed = float(prof.get("speed", 1.02))
    pitch_ratio = float(prof.get("pitch_ratio", 1.0))
    eq_chain = prof.get("eq_chain", "highpass=f=85")

    samples, sr = kokoro.create(text, voice=voice_obj, speed=speed, lang=lang_cfg["kokoro_lang"])
    raw_wav = out_wav.with_suffix(".raw.wav")
    import soundfile as sf
    sf.write(str(raw_wav), samples, sr, subtype="PCM_16")

    # Trim leading/trailing silence tightly + apply age/texture pitch & studio close-mic EQ
    filters = [
        "silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.04:stop_periods=1:stop_threshold=-42dB:stop_silence=0.08"
    ]
    if abs(pitch_ratio - 1.0) > 0.005:
        inv_tempo = max(0.55, min(1.85, 1.0 / pitch_ratio))
        filters.append(f"asetrate={int(round(sr * pitch_ratio))},aresample={SR},atempo={inv_tempo:.4f}")
    else:
        filters.append(f"aresample={SR}")
    if eq_chain:
        filters.append(eq_chain)
    filters.append("loudnorm=I=-16:TP=-1.5:LRA=8")

    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_wav), "-af", ",".join(filters), "-ar", str(SR), "-ac", "1", str(out_wav)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    raw_wav.unlink(missing_ok=True)
    return wav_dur(out_wav)


def generate_warm_cinematic_bgm(bgm_zones: list, total_dur: float, fps: int, out_path: Path):
    """Generates warm, low-pass filtered felt-piano/cello bed (ZERO harsh 8-bit sine beeps)."""
    total_samples = max(SR, int(round(total_dur * SR)))
    bgm = np.zeros(total_samples, dtype=np.float32)

    for z in bgm_zones:
        s0 = max(0, int(round(((z["start"] - 1) / float(fps)) * SR)))
        s1 = min(total_samples, int(round((z["end"] / float(fps)) * SR)))
        if s1 <= s0:
            continue
        n = s1 - s0
        t = np.arange(n, dtype=np.float32) / float(SR)
        chords = MOOD_CHORDS.get(z.get("mood", "curious_upbeat"), MOOD_CHORDS["curious_upbeat"])
        tempo = max(65, int(z.get("tempo", 104)))
        energy = float(z.get("energy", 0.7))
        beat_sec = 60.0 / float(tempo)
        bar_sec = beat_sec * 4.0
        bar_idx = (t / bar_sec).astype(np.int32) % len(chords)

        # Felt-piano warm decay per chord change + soft cello breath
        in_bar = t % bar_sec
        piano_env = (1.0 - np.exp(-in_bar * 22.0)) * np.exp(-in_bar * 0.75)
        cello_swell = 0.55 + 0.45 * np.sin(2.0 * np.pi * (t / (bar_sec * 2.0)) - np.pi * 0.5)
        # Gentle muted rhythmic pulse (warm sub thump, never shrill)
        in_beat = t % beat_sec
        sub_pulse = np.exp(-in_beat * 9.0) * np.sin(2.0 * np.pi * 58.0 * t) * 0.16 * energy

        seg = np.zeros(n, dtype=np.float32)
        for ci, chord in enumerate(chords):
            mask = (bar_idx == ci).astype(np.float32)
            if not np.any(mask):
                continue
            # Warm fundamental + gentle 2nd harmonic detuned slightly for acoustic richness
            felt = (
                0.34 * np.sin(2 * np.pi * chord[0] * t)
                + 0.26 * np.sin(2 * np.pi * chord[1] * t)
                + 0.22 * np.sin(2 * np.pi * chord[2] * t)
                + 0.14 * np.sin(2 * np.pi * chord[3] * t)
                + 0.08 * np.sin(2 * np.pi * (chord[1] * 2.003) * t)
            ) * piano_env
            cello = (
                0.30 * np.sin(2 * np.pi * (chord[0] * 0.5) * t)
                + 0.14 * np.sin(2 * np.pi * (chord[0] * 1.002) * t)
            ) * cello_swell
            seg += mask * (felt * 0.65 + cello * 0.55)

        seg = smooth_lowpass(seg + sub_pulse, taps=21)
        fade = min(int(1.0 * SR), n // 4)
        if fade > 0:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg[:fade] *= ramp
            seg[-fade:] *= ramp[::-1]
        bgm[s0:s1] += seg * (0.24 * energy)

    peak = float(np.max(np.abs(bgm))) or 1.0
    bgm = (bgm / peak) * 0.30
    write_wav_np(out_path, bgm)


def synth_grounded_foley(kind: str, out_path: Path):
    """Band-limited natural Foley (zero harsh sci-fi sweeps or piercing static)."""
    k = kind.lower()
    rng = np.random.default_rng(abs(hash(k)) % (2**32))

    def soft_noise(n, lp_taps=25):
        w = rng.standard_normal(n).astype(np.float32)
        return smooth_lowpass(w, taps=lp_taps)

    if "splash" in k:
        dur = 0.70
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = (1.0 - np.exp(-t * 28.0)) * np.exp(-t * 4.2)
        sig = (soft_noise(len(t), 19) * 1.6 + 0.18 * np.sin(2 * np.pi * (120 * np.exp(-t * 6)) * t)) * env
    elif "pigeon" in k or "flutter" in k:
        dur = 0.55
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        flaps = (0.5 + 0.5 * np.sin(2 * np.pi * 13.0 * t)) ** 2
        sig = soft_noise(len(t), 29) * flaps * np.sin(np.pi * (t / dur)) * 1.1
    elif "snap" in k or "crack" in k:
        dur = 0.35
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (soft_noise(len(t), 9) * np.exp(-t * 32.0) * 1.4 + np.sin(2 * np.pi * (160 * np.exp(-t * 14) + 75) * t) * np.exp(-t * 11.0) * 0.5)
    elif "thunder" in k or "boom" in k or "steel" in k:
        dur = 1.40
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        env = (1.0 - np.exp(-t * 25.0)) * np.exp(-t * 2.2)
        sig = (soft_noise(len(t), 45) * 1.8 + np.sin(2 * np.pi * 52.0 * t) * 0.45) * env
    elif "chime" in k or "coin" in k or "domino" in k:
        dur = 0.55
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (np.sin(2 * np.pi * 1046.5 * t) * 0.25 + np.sin(2 * np.pi * 1567.98 * t) * 0.18) * np.exp(-t * 9.5)
    elif "rain" in k:
        dur = 2.40
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = soft_noise(len(t), 27) * np.sin(np.pi * (t / dur)) * 0.55
    else:
        dur = 0.30
        t = np.arange(int(SR * dur), dtype=np.float32) / SR
        sig = (soft_noise(len(t), 19) * 0.9 + np.sin(2 * np.pi * 110.0 * t) * 0.4) * np.exp(-t * 12.0)

    peak = float(np.max(np.abs(sig))) or 1.0
    write_wav_np(out_path, (sig / peak) * 0.55)


def run_rhubarb(rhubarb_bin: Path, wav_path: Path, start_frame: int, fps: int) -> list:
    if not rhubarb_bin.exists():
        return []
    out_json = wav_path.with_suffix(".rhubarb.json")
    subprocess.run([str(rhubarb_bin), "-f", "json", "-o", str(out_json), str(wav_path)],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not out_json.exists():
        return []
    data = json.loads(out_json.read_text(encoding="utf-8"))
    return [{"frame": start_frame + int(round(c["start"] * fps)), "shape": c["value"]} for c in data.get("mouthCues", [])]


def build_audition_plan() -> dict:
    """Tight 60-second showcase proving zero overlaps, 21yo narrator, all character ages & warm BGM."""
    lines = [
        ("narrator", "In this world, everyone is born with a Luck Percentage floating right above their head."),
        ("narrator", "At ninety-nine percent, traffic lights flip green before you even reach the crosswalk, and stray hundred-dollar bills literally blow into your hand."),
        ("narrator", "Yours has been stuck at zero percent since the day you were born. Every city bus aims its puddle straight at your sneakers—and ten seconds from now, a falling skyscraper crane is about to prove why everyone runs away from you."),
        ("driver",   "Sorry kid, zero percent messes up my green-light streak. Walk to school!"),
        ("victor",   "Careful sitting near Zero, everyone. His bad luck might leak onto your exam scores. Sixty seconds on live TV—survive my course without tripping, and I pay your mom's bakery rent."),
        ("hero",     "Deal. Keep your checkbook ready, Victor—I'm not backing down this time."),
        ("lily",     "Hold still, big brother! If I tie this lucky red ribbon on your wrist every morning, half of my hundred percent sticks to you!"),
        ("mom",      "No... he's starting to pull too hard. Lily was born fragile with zero percent—the second baby-you held her hand, your numbers swapped so she could survive."),
        ("grandpa",  "Whoa there, caught another falling melon without even looking! Don't worry son, your turn is coming."),
        ("stranger", "You give all your luck away. Wait until you see what happens when someone takes it."),
    ]
    vo_cues = [{"id": f"AUD_{i+1:02d}", "shot": f"AUD_{i+1:02d}", "speaker": spk, "startFrame": 0, "endFrame": 0, "text": txt} for i, (spk, txt) in enumerate(lines)]
    return {
        "meta": {"fps": 24, "title": "Stryga Lab Voice Lock Audition"},
        "totalFrames": 0,
        "packTight": True,
        "bgmZones": [{"start": 1, "end": 1800, "mood": "curious_upbeat", "tempo": 102, "key": "C", "energy": 0.65}],
        "voCues": vo_cues,
        "sfxCues": [
            {"id": "SFX_01", "frame": 160, "kind": "coin_chime", "gainDb": -9.0},
            {"id": "SFX_02", "frame": 340, "kind": "bus_splash", "gainDb": -7.0},
            {"id": "SFX_03", "frame": 510, "kind": "crane_snap", "gainDb": -6.0},
        ],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default="")
    ap.add_argument("--audition", action="store_true", help="Build 60s zero-overlap narrator & full-cast audition")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--model", default="/tmp/kokoro/kokoro-v1.0.onnx")
    ap.add_argument("--voices", default="/tmp/kokoro/voices-v1.0.bin")
    ap.add_argument("--rhubarb", default="/tmp/rhubarb/Rhubarb-Lip-Sync-1.14.0-Linux/rhubarb")
    args = ap.parse_args()

    from kokoro_onnx import Kokoro

    lock = json.loads(VOICE_LOCK_PATH.read_text(encoding="utf-8"))
    lang_cfg = lock["languages"].get(args.lang, lock["languages"]["en"])
    plan = build_audition_plan() if args.audition else json.loads(Path(args.plan).read_text(encoding="utf-8"))
    fps = int(plan["meta"]["fps"])
    pack_tight = bool(plan.get("packTight", False))

    out_dir = Path(args.out)
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    kokoro = Kokoro(args.model, args.voices)
    avail = list(kokoro.get_voices()) if hasattr(kokoro, "get_voices") else []
    rhubarb_bin = Path(args.rhubarb)

    # STRICT ZERO-OVERLAP SEQUENTIAL SCHEDULER:
    # No voice clip can EVER start before the previous clip finishes + natural pause!
    cursor_sec = 0.25
    placed_vo = []
    timing_manifest = []
    lipsync_timeline = {}

    for idx, cue in enumerate(plan.get("voCues", [])):
        wp = clips_dir / f"vo_{idx:04d}_{cue['speaker']}.wav"
        dur = synthesize_voiced_clip(kokoro, avail, lang_cfg, cue["speaker"], cue["text"], wp)

        req_sec = (cue["startFrame"] / float(fps)) if not pack_tight else cursor_sec
        natural_gap = 0.42 if idx > 0 else 0.0
        actual_start = cursor_sec + natural_gap if pack_tight else max(req_sec, cursor_sec + 0.30)
        actual_end = actual_start + dur
        cursor_sec = actual_end

        s_frame = int(round(actual_start * fps))
        e_frame = int(round(actual_end * fps))
        placed_vo.append((cue, wp, actual_start, dur))
        timing_manifest.append({
            "id": cue["id"],
            "speaker": cue["speaker"],
            "startSec": round(actual_start, 3),
            "endSec": round(actual_end, 3),
            "startFrame": s_frame,
            "endFrame": e_frame,
            "durSec": round(dur, 3),
            "text": cue["text"],
        })
        cues_24 = run_rhubarb(rhubarb_bin, wp, s_frame, fps)
        if cues_24:
            lipsync_timeline.setdefault(cue["speaker"], []).extend(cues_24)

    total_dur = max(cursor_sec + 1.2, (plan.get("totalFrames", 0) / float(fps)) if not pack_tight else (cursor_sec + 1.2))
    total_frames = int(round(total_dur * fps))
    if pack_tight:
        plan["bgmZones"] = [
            {"start": 1, "end": int(total_frames * 0.45), "mood": "curious_upbeat", "tempo": 104, "energy": 0.65},
            {"start": int(total_frames * 0.45) + 1, "end": int(total_frames * 0.85), "mood": "warm_heartfelt", "tempo": 90, "energy": 0.62},
            {"start": int(total_frames * 0.85) + 1, "end": total_frames, "mood": "dark_mystery_twist", "tempo": 82, "energy": 0.72},
        ]

    (out_dir / "audio_timing_24fps.json").write_text(json.dumps(timing_manifest, indent=2), encoding="utf-8")
    (out_dir / "lipsync_24fps.json").write_text(json.dumps(lipsync_timeline, indent=2), encoding="utf-8")

    # Assemble clean zero-overlap voices stem
    voices_stem = out_dir / f"voices_stem_{args.lang}.wav"
    v_cmd = ["ffmpeg", "-y", "-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", f"anullsrc=r={SR}:cl=mono"]
    v_flt, v_lbl = [], ["[0:a]"]
    for i, (cue, wp, start_s, dur) in enumerate(placed_vo, 1):
        v_cmd.extend(["-i", str(wp)])
        delay_ms = int(round(start_s * 1000))
        lbl = f"[v{i}]"
        v_flt.append(f"[{i}:a]aresample={SR},adelay={delay_ms}:all=1,volume=1.08{lbl}")
        v_lbl.append(lbl)
    v_cmd.extend([
        "-filter_complex",
        ";".join(v_flt) + ";" + f"{''.join(v_lbl)}amix=inputs={len(v_lbl)}:duration=first:normalize=0,alimiter=limit=0.95[vout]",
        "-map", "[vout]", "-ar", str(SR), "-ac", "1", str(voices_stem),
    ])
    subprocess.run(v_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Layer 2: Warm low-pass cinematic BGM (no harsh 8-bit loop)
    bgm_raw = out_dir / "bgm_generated_raw.wav"
    generate_warm_cinematic_bgm(plan.get("bgmZones", []), total_dur, fps, bgm_raw)

    # Layer 3: Subtle grounded Foley SFX
    sfx_stem = out_dir / "sfx_generated_stem.wav"
    s_cmd = ["ffmpeg", "-y", "-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", f"anullsrc=r={SR}:cl=mono"]
    s_flt, s_lbl = [], ["[0:a]"]
    for i, sx in enumerate(plan.get("sfxCues", []), 1):
        sp = clips_dir / f"sfx_{i:04d}_{sx['kind']}.wav"
        synth_grounded_foley(sx["kind"], sp)
        s_cmd.extend(["-i", str(sp)])
        delay_ms = int(round((sx["frame"] / float(fps)) * 1000))
        lbl = f"[s{i}]"
        s_flt.append(f"[{i}:a]aresample={SR},adelay={delay_ms}:all=1,volume={sx.get('gainDb', -8.0)}dB{lbl}")
        s_lbl.append(lbl)
    s_cmd.extend([
        "-filter_complex",
        ";".join(s_flt) + (";" if s_flt else "") + f"{''.join(s_lbl)}amix=inputs={len(s_lbl)}:duration=first:normalize=0,alimiter=limit=0.90[sout]",
        "-map", "[sout]", "-ar", str(SR), "-ac", "1", str(sfx_stem),
    ])
    subprocess.run(s_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Clean auto-ducked master mix (voices crystal clear up front, warm BGM tucked gently behind)
    out_name = "stryga_voice_lock_audition.wav" if args.audition else f"master_audio_{args.lang}.wav"
    master_wav = out_dir / out_name
    subprocess.run([
        "ffmpeg", "-y",
        "-i", str(bgm_raw), "-i", str(voices_stem), "-i", str(sfx_stem),
        "-filter_complex",
        "[1:a]asplit=2[v_sc][v_mix];"
        "[0:a][v_sc]sidechaincompress=threshold=0.015:ratio=8:attack=18:release=380:makeup=1.0[bgm_ducked];"
        "[bgm_ducked]volume=0.32[b];"
        "[2:a]volume=0.55[s];"
        "[v_mix][b][s]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=9[outa]",
        "-map", "[outa]", "-ar", str(SR), "-ac", "1", str(master_wav),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print(f"[V24-AUDIO] SUCCESS: {master_wav.name} ({total_dur:.1f}s | {len(placed_vo)} zero-overlap clips | voice_lock={lock['narrator_lock_id']})")


if __name__ == "__main__":
    main()
