#!/usr/bin/env python3
"""
100% Free Automated Fenrir Voiceover Generator via Google AI Studio API.
Uses GEMINI_API_KEY + gemini-3.8-flash-tts (fallback: gemini-3.8-flash-lite-tts, gemini-2.5-flash-preview-tts).
"""
import argparse
import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

LOCK_PATH = Path(__file__).resolve().parent / "voice_studio_lock.json"

DEFAULT_TEST_SCRIPT = (
    'In this world, everyone is born with a Luck Percentage floating right above their head. '
    'At ninety-nine percent, traffic lights flip green before you even reach the crosswalk, '
    'and stray hundred-dollar bills literally blow into your hand. '
    'Yours has been stuck at zero percent since birth. Every city bus aims its puddle straight at your sneakers—'
    'even the driver laughs through the window: "Sorry kid, zero percent ruins my green-light streak!" '
    'Only your little sister Lily stays beside you. And ten seconds from now, a twenty-ton '
    'skyscraper crane is about to snap overhead—and prove why everyone runs away from you.'
)


def split_into_chunks(text: str, max_words: int = 1200) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    chunks, buf, count = [], [], 0
    for para in paras:
        w = len(para.split())
        if count + w > max_words and buf:
            chunks.append("\n\n".join(buf))
            buf, count = [para], w
        else:
            buf.append(para)
            count += w
    if buf:
        chunks.append("\n\n".join(buf))
    return chunks or [text.strip()]


def build_payload(speaker: str, style: str, text: str, variant: str) -> dict:
    voice_cfg = {"prebuiltVoiceConfig": {"voiceName": speaker}}
    if variant == "speech_metadata":
        return {
            "contents": [{"role": "user", "parts": [{"text": text, "speechMetadata": {"style": style}}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": voice_cfg}},
        }
    if variant == "system_instruction":
        return {
            "systemInstruction": {"parts": [{"text": f"Voice & delivery style: {style}. Read ONLY the user transcript aloud."}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": voice_cfg}},
        }
    return {
        "contents": [{"role": "user", "parts": [{"text": f"Say in the style of ({style}):\n{text}"}]}],
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": voice_cfg}},
    }


def call_gemini_tts(api_key: str, model: str, speaker: str, style: str, text: str, variant: str) -> tuple[bytes, str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = build_payload(speaker, style, text, variant)
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=240) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                raw = base64.b64decode(inline["data"])
                mime = str(inline.get("mimeType") or inline.get("mime_type") or "audio/L16;rate=24000")
                return raw, mime
    raise RuntimeError(f"No audio inlineData returned by {model}: {str(data)[:300]}")


def save_audio_bytes(raw: bytes, mime: str, out_wav: Path):
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if raw[:4] == b"RIFF" or "wav" in mime.lower():
        out_wav.write_bytes(raw)
        return
    sr = 24000
    m = re.search(r"rate=(\d+)", mime)
    if m:
        sr = int(m.group(1))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(raw)


def synthesize_chunk_resilient(api_key: str, models: list[str], speaker: str, style: str, text: str, out_wav: Path):
    last_err = ""
    for model in models:
        for variant in ("speech_metadata", "system_instruction", "prompt_prefix"):
            for attempt in range(1, 3):
                try:
                    raw, mime = call_gemini_tts(api_key, model, speaker, style, text, variant)
                    save_audio_bytes(raw, mime, out_wav)
                    print(f"[FENRIR-API] Saved {out_wav.name} via {model} ({variant}, {len(raw)} bytes, {mime})", flush=True)
                    return model
                except urllib.error.HTTPError as e:
                    body = e.read().decode("utf-8", errors="ignore")[:300]
                    last_err = f"HTTP {e.code} on {model} ({variant}): {body}"
                    print(f"[FENRIR-API] {last_err}", flush=True)
                    if e.code == 400:
                        break  # try next payload schema variant
                    if e.code == 404:
                        break  # model unavailable; will move to next model
                    if e.code == 429:
                        wait_s = 15 * attempt
                        print(f"[FENRIR-API] Rate limit (429), sleeping {wait_s}s...", flush=True)
                        time.sleep(wait_s)
                        continue
                    break
                except Exception as exc:
                    last_err = f"{type(exc).__name__} on {model} ({variant}): {exc}"
                    print(f"[FENRIR-API] {last_err}", flush=True)
                    time.sleep(4)
            if "HTTP 404" in last_err:
                break
    raise RuntimeError(f"All Gemini TTS attempts failed. Last error: {last_err}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", default="")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--max-words", type=int, default=1200)
    args = ap.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("ERROR: GEMINI_API_KEY secret is missing. Run: gh secret set GEMINI_API_KEY -R rudrarajkumar/toon-studio")

    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    vp = lock["voice_profile"]
    models = []
    for m in (lock.get("primary_model"), lock.get("fallback_model"), "gemini-2.5-flash-preview-tts"):
        if m and m not in models:
            models.append(m)

    speaker = vp["speaker_name"]
    style = vp["style_prompt"]
    text = Path(args.script).read_text(encoding="utf-8") if args.script and Path(args.script).is_file() else DEFAULT_TEST_SCRIPT
    chunks = split_into_chunks(text, max_words=args.max_words)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    part_files = []
    for i, chunk in enumerate(chunks, 1):
        wav_p = out_dir / f"fenrir_part_{i:02d}.wav"
        print(f"[FENRIR-API] Generating chunk {i}/{len(chunks)} ({len(chunk.split())} words) as {speaker}...", flush=True)
        synthesize_chunk_resilient(api_key, models, speaker, style, chunk, wav_p)
        part_files.append(str(wav_p))
        if i < len(chunks):
            time.sleep(13)

    (out_dir / "fenrir_parts.json").write_text(json.dumps({"parts": part_files, "speaker": speaker}, indent=2), encoding="utf-8")
    print(f"[FENRIR-API] ALL DONE: {len(part_files)} chunk WAV(s) ready in {out_dir}", flush=True)


if __name__ == "__main__":
    main()
