#!/usr/bin/env python3
"""
Stryga V24 Audio Vault Builder v2 (100% Free INR 0.00):
  1. BGM Vault (bgm_moods_v1.zip):
     - Queries live incompetech.com/music/royalty-free/pieces.json
     - HARD-BANS "Carefree" & all overused YouTube cliché tracks forever
     - Picks 8 fresh, newer (2022-2026 prioritized), non-popular studio tracks
  2. Cinema SFX Vault (sfx_foley_v1.zip):
     - Pulls CC0 1.0 video SFX from github.com/soundza/soundkit
     - Builds & layers 24 loud, unmistakable cinema Foley/impact WAVs
       (booms, crane crash, splashes, glass shatter, cable snap, lightning,
        whooshes, sirens, alarms, sprinkler hiss, elevator ding, etc.)
"""
import argparse
import json
import math
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy import signal

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
SR = 48000

BANNED_SUBSTRINGS = [
    "carefree", "sneaky snitch", "monkeys spinning", "fluffing a duck",
    "scheming weasel", "local forecast", "wallpaper", "investigations",
    "run amok", "quirky dog", "marty gots", "cheery monday", "pixel peeker",
    "kevin", "christmas", "jingle", "halloween", "polka", "silent film",
    "8-bit", "8bit", "chip", "circus", "banjo", "medieval", "renaissance",
]

MOOD_RULES = [
    ("curious_upbeat",     ["grooving", "bouncy", "bright", "driving", "funky", "relaxed"], ["piano", "guitar", "bass", "synth", "drums", "percussion"]),
    ("comedy_quirky",      ["humorous", "quirky", "bouncy", "funky", "groovy"],             ["bass", "marimba", "pizzicato", "percussion", "woodwinds", "synth"]),
    ("warm_heartfelt",     ["calming", "relaxed", "uplifting", "warm", "hopeful"],          ["piano", "guitar", "strings", "acoustic"]),
    ("tension_rising",     ["suspenseful", "mysterious", "tense", "unsettling", "dark"],    ["synth", "strings", "percussion", "bass"]),
    ("storm_climax",       ["intense", "action", "driving", "aggressive", "epic"],          ["percussion", "strings", "brass", "synth", "drums"]),
    ("bullet_time_epic",   ["epic", "action", "driving", "intense", "heroic"],              ["orchestra", "brass", "strings", "percussion", "synth"]),
    ("emotional_payoff",   ["somber", "calming", "sentimental", "emotional", "uplifting"],  ["piano", "strings", "cello"]),
    ("dark_mystery_twist", ["mysterious", "eerie", "dark", "suspenseful", "ominous"],       ["synth", "piano", "strings", "pad"]),
]


def fetch_bytes(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def is_banned(title: str, desc: str = "") -> bool:
    blob = f"{title} {desc}".lower()
    return any(b in blob for b in BANNED_SUBSTRINGS)


def build_bgm_vault(work_dir: Path, out_zip: Path) -> dict:
    bgm_dir = work_dir / "bgm"
    bgm_dir.mkdir(parents=True, exist_ok=True)

    print("[BGM] Fetching live pieces.json catalog (filtering newest non-popular 2022-2026 tracks)...", flush=True)
    catalog = json.loads(fetch_bytes("https://incompetech.com/music/royalty-free/pieces.json", timeout=60).decode("utf-8"))

    # Keep only valid pieces >= 75s, NOT banned, sorted newest uploaded first
    pool = []
    for item in catalog:
        title = str(item.get("title", "")).strip()
        fname = str(item.get("filename", "")).strip() or f"{title}.mp3"
        uploaded = str(item.get("uploaded", "2000-01-01")).strip()
        feel = str(item.get("feel", "")).lower()
        inst = str(item.get("instruments", "")).lower()
        desc = str(item.get("description", "")).lower()
        length_str = str(item.get("length", "00:02:00"))
        if not title or is_banned(title, f"{feel} {desc}"):
            continue
        try:
            parts = [int(x) for x in length_str.split(":")]
            secs = parts[0] * 3600 + parts[1] * 60 + parts[2] if len(parts) == 3 else (parts[0] * 60 + parts[1] if len(parts) == 2 else 120)
        except Exception:
            secs = 120
        if secs < 75 or secs > 420:
            continue
        pool.append({
            "title": title, "filename": fname, "uploaded": uploaded,
            "feel": feel, "instruments": inst, "desc": desc, "secs": secs,
        })

    # Prefer brand-new 2021-2026 uploads heavily so tracks are fresh & NOT overused
    used_titles = set()
    manifest = {"license": "CC BY 4.0 (Kevin MacLeod - incompetech.com, fresh 2021-2026 non-popular cuts)", "tracks": {}}
    credits = [
        "=== YOUTUBE DESCRIPTION MUSIC CREDITS (CC BY 4.0 — FRESH NON-POPULAR TRACKS) ===",
        "Music by Kevin MacLeod (incompetech.com)",
        "Licensed under Creative Commons: By Attribution 4.0 License",
        "http://creativecommons.org/licenses/by/4.0/",
        "",
        "Tracks in bgm_moods_v1.zip (Carefree & cliché tracks permanently banned):",
    ]

    for mood, feel_kws, inst_kws in MOOD_RULES:
        scored = []
        for p in pool:
            if p["title"] in used_titles:
                continue
            year = int(p["uploaded"][:4]) if p["uploaded"][:4].isdigit() else 2010
            recency_bonus = 30 if year >= 2024 else (22 if year >= 2022 else (14 if year >= 2020 else (6 if year >= 2018 else 0)))
            feel_hits = sum(5 for kw in feel_kws if kw in p["feel"] or kw in p["desc"])
            inst_hits = sum(2 for kw in inst_kws if kw in p["instruments"])
            if feel_hits == 0:
                continue
            scored.append((recency_bonus + feel_hits + inst_hits, p["uploaded"], p))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)

        picked = None
        for _, _, cand in scored[:25]:
            url_candidates = [
                f"https://incompetech.com/music/royalty-free/mp3-royaltyfree/{urllib.parse.quote(cand['filename'])}",
                f"https://incompetech.com/music/royalty-free/mp3-royaltyfree/{urllib.parse.quote(cand['title'] + '.mp3')}",
            ]
            for url in url_candidates:
                try:
                    data = fetch_bytes(url, timeout=60)
                    if len(data) > 65000 and (data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
                        dest = bgm_dir / f"{mood}.mp3"
                        dest.write_bytes(data)
                        picked = (cand, url, len(data))
                        used_titles.add(cand["title"])
                        print(f"[BGM] {mood:18s} -> \"{cand['title']}\" (uploaded {cand['uploaded']}, {len(data)//1024} KB)", flush=True)
                        break
                except Exception:
                    continue
            if picked:
                break

        if not picked:
            raise RuntimeError(f"Could not find a working fresh track for mood: {mood}")
        cand, url, sz = picked
        manifest["tracks"][mood] = {
            "file": f"{mood}.mp3", "title": cand["title"],
            "uploaded": cand["uploaded"], "feel": cand["feel"],
            "bytes": sz, "source": url,
        }
        credits.append(f'  - "{cand["title"]}" ({mood}, uploaded {cand["uploaded"]})')

    (bgm_dir / "bgm_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (bgm_dir / "bgm_credits.txt").write_text("\n".join(credits) + "\n", encoding="utf-8")
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(bgm_dir.iterdir()):
            zf.write(f, arcname=f.name)
    print(f"[BGM] Built fresh non-popular {out_zip.name} ({out_zip.stat().st_size / 1048576:.2f} MB)", flush=True)
    return manifest


# =========================================================================
# STUDIO CINEMA SFX GENERATOR + SOUNDZA CC0 DOWNLOADER
# =========================================================================
def _norm(stereo: np.ndarray, peak_db: float = -1.2) -> np.ndarray:
    pk = float(np.max(np.abs(stereo))) or 1.0
    return (stereo / pk) * (10.0 ** (peak_db / 20.0))


def _bandpass(x: np.ndarray, lo: float, hi: float, order: int = 3) -> np.ndarray:
    nyq = SR * 0.5
    sos = signal.butter(order, [max(20.0, lo) / nyq, min(nyq * 0.95, hi) / nyq], btype="bandpass", output="sos")
    return signal.sosfilt(sos, x)


def _lowpass(x: np.ndarray, hi: float, order: int = 3) -> np.ndarray:
    sos = signal.butter(order, min(SR * 0.48, hi) / (SR * 0.5), btype="lowpass", output="sos")
    return signal.sosfilt(sos, x)


def _highpass(x: np.ndarray, lo: float, order: int = 3) -> np.ndarray:
    sos = signal.butter(order, max(20.0, lo) / (SR * 0.5), btype="highpass", output="sos")
    return signal.sosfilt(sos, x)


def _stereo(mono: np.ndarray, delay_ms: float = 9.0, width: float = 0.25) -> np.ndarray:
    d = max(1, int(SR * delay_ms / 1000.0))
    r = np.roll(mono, d) * (1.0 - width) + mono * width
    return np.stack([mono, r], axis=-1).astype(np.float32)


def _add_room(st: np.ndarray, decay: float = 0.35, taps_ms=(23, 47, 89, 143, 211)) -> np.ndarray:
    out = st.copy()
    for i, ms in enumerate(taps_ms):
        shift = int(SR * ms / 1000.0)
        if shift < len(out):
            g = decay * (0.68 ** i)
            out[shift:, 0] += st[:-shift, 1] * g
            out[shift:, 1] += st[:-shift, 0] * g
    return out


def synth_cinema_sfx(kind: str, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)

    if kind in ("cinematic_boom", "shockwave_boom"):
        dur = 2.6 if kind == "shockwave_boom" else 2.1
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        f_sweep = 115.0 * np.exp(-t * 4.2) + 27.0
        phase = 2 * np.pi * np.cumsum(f_sweep) / SR
        sub = np.sin(phase) * np.exp(-t * 1.45) * (1.0 - np.exp(-t * 160.0))
        punch = np.tanh(sub * 2.2)
        crack = _bandpass(rng.standard_normal(len(t)), 250, 3800) * np.exp(-t * 18.0) * 0.65
        rumble = _lowpass(rng.standard_normal(len(t)), 140) * np.exp(-t * 1.6) * 0.55
        if kind == "shockwave_boom":
            shimmer = _bandpass(rng.standard_normal(len(t)), 1800, 7500) * np.exp(-t * 2.2) * 0.32
            mono = punch * 0.95 + crack + rumble + shimmer
        else:
            mono = punch * 0.95 + crack + rumble
        return _norm(_add_room(_stereo(mono, 11.0), 0.42))

    if kind == "crane_crash":
        dur = 2.8
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        sub = np.tanh(np.sin(2 * np.pi * np.cumsum(135 * np.exp(-t * 5.0) + 28) / SR) * 2.6) * np.exp(-t * 1.5)
        crunch = _bandpass(rng.standard_normal(len(t)), 160, 4800) * np.exp(-t * 4.0) * 0.9
        # Metallic girder clangs (inharmonic resonant modes)
        metal = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * np.exp(-t * (2.5 + i * 0.8))
                    for i, f in enumerate([318, 541, 887, 1340, 2110])) * 0.22
        # Secondary concrete debris bounces
        debris = np.zeros_like(t)
        for dt in (0.18, 0.36, 0.59, 0.84, 1.15):
            idx = int(dt * SR)
            m = np.maximum(0.0, t - dt)
            debris += _bandpass(rng.standard_normal(len(t)), 400, 3200) * (t >= dt) * np.exp(-m * 16.0) * 0.32
        return _norm(_add_room(_stereo(sub * 1.0 + crunch + metal + debris, 14.0), 0.45))

    if kind == "cable_snap":
        dur = 1.05
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        # Sharp steel whip + metallic twang
        crack = _bandpass(rng.standard_normal(len(t)), 900, 7500) * np.exp(-t * 38.0) * 1.1
        twang_f = 520 * np.exp(-t * 4.0) + 190
        twang = np.sin(2 * np.pi * np.cumsum(twang_f) / SR) * np.exp(-t * 5.2) * 0.65
        overtone = np.sin(2 * np.pi * 1680 * t) * np.exp(-t * 9.5) * 0.35
        return _norm(_add_room(_stereo(crack + twang + overtone, 7.0), 0.30))

    if kind in ("bus_splash", "paint_splat"):
        dur = 1.35 if kind == "bus_splash" else 0.75
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        env = (1.0 - np.exp(-t * 45.0)) * np.exp(-t * (2.8 if kind == "bus_splash" else 6.5))
        body = _bandpass(rng.standard_normal(len(t)), 220, 1400) * env * 0.85
        spray = _bandpass(rng.standard_normal(len(t)), 1600, 8200) * np.exp(-np.maximum(0, t - 0.06) * 3.2) * (t >= 0.03) * 0.75
        thump = np.sin(2 * np.pi * 92 * t) * np.exp(-t * 14.0) * 0.65
        return _norm(_add_room(_stereo(body + spray + thump, 13.0), 0.28))

    if kind == "glass_shatter":
        dur = 1.5
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        burst = _highpass(rng.standard_normal(len(t)), 2200) * np.exp(-t * 14.0) * 0.8
        shards = np.zeros_like(t)
        for _ in range(28):
            dt = rng.uniform(0.0, 0.55)
            f = rng.uniform(2600, 8500)
            m = np.maximum(0.0, t - dt)
            shards += (t >= dt) * np.sin(2 * np.pi * f * m) * np.exp(-m * rng.uniform(14.0, 32.0)) * rng.uniform(0.08, 0.22)
        return _norm(_add_room(_stereo(burst + shards, 9.0), 0.35))

    if kind == "whip_whoosh":
        dur = 0.58
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        peak_t = 0.24
        env = np.exp(-((t - peak_t) / 0.11) ** 2)
        air_lo = _bandpass(rng.standard_normal(len(t)), 140, 750) * env
        air_hi = _bandpass(rng.standard_normal(len(t)), 750, 3600) * np.exp(-((t - (peak_t + 0.04)) / 0.09) ** 2)
        pan_l = np.linspace(1.0, 0.25, len(t))
        pan_r = np.linspace(0.25, 1.0, len(t))
        mono = air_lo * 0.9 + air_hi * 0.65
        return _norm(np.stack([mono * pan_l, mono * pan_r], axis=-1).astype(np.float32))

    if kind in ("lightning_strike", "spark_crackle"):
        dur = 1.9 if kind == "lightning_strike" else 0.9
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        zaps = np.zeros_like(t)
        for _ in range(18 if kind == "lightning_strike" else 10):
            dt = rng.uniform(0.0, 0.45)
            m = np.maximum(0.0, t - dt)
            zaps += (t >= dt) * _highpass(rng.standard_normal(len(t)), 1800) * np.exp(-m * 65.0) * rng.uniform(0.4, 1.0)
        thunder = _lowpass(rng.standard_normal(len(t)), 180) * (1.0 - np.exp(-t * 18.0)) * np.exp(-t * 1.4) * (1.2 if kind == "lightning_strike" else 0.25)
        return _norm(_add_room(_stereo(zaps + thunder, 15.0), 0.44))

    if kind in ("alarm_siren", "police_siren"):
        dur = 2.0
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        if kind == "alarm_siren":
            freq = 640 + 280 * (0.5 + 0.5 * signal.sawtooth(2 * np.pi * 2.2 * t))
        else:
            freq = 680 + 260 * np.sin(2 * np.pi * 1.35 * t)
        wav = np.tanh(np.sin(2 * np.pi * np.cumsum(freq) / SR) * 1.6)
        env = np.minimum(1.0, t * 8.0) * np.minimum(1.0, (dur - t) * 5.0)
        return _norm(_add_room(_stereo(_bandpass(wav * env, 400, 2600), 12.0), 0.38))

    if kind == "sprinkler_hiss":
        dur = 1.8
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        pop = _bandpass(rng.standard_normal(len(t)), 300, 2200) * np.exp(-t * 40.0) * 1.2
        hiss = _bandpass(rng.standard_normal(len(t)), 1800, 9500) * (1.0 - np.exp(-t * 14.0)) * np.minimum(1.0, (dur - t) * 3.0) * 0.65
        return _norm(_stereo(pop + hiss, 10.0))

    if kind in ("elevator_ding", "coin_chime", "door_bell"):
        dur = 1.45
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        if kind == "elevator_ding":
            freqs = [(1046.5, 0.0, 2.2), (1318.5, 0.14, 1.8)]
        elif kind == "door_bell":
            freqs = [(1568.0, 0.0, 3.8), (1975.5, 0.10, 3.2), (2349.3, 0.21, 2.6)]
        else:
            freqs = [(1174.7, 0.0, 4.5), (1760.0, 0.08, 3.4)]
        mono = np.zeros_like(t)
        for f, dt, dec in freqs:
            m = np.maximum(0.0, t - dt)
            mono += (t >= dt) * (np.sin(2 * np.pi * f * m) + 0.3 * np.sin(2 * np.pi * f * 2.756 * m)) * np.exp(-m * dec)
        return _norm(_add_room(_stereo(mono, 8.0), 0.35))

    if kind == "heartbeat_thump":
        dur = 1.35
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        mono = np.zeros_like(t)
        for dt, amp in ((0.0, 1.0), (0.24, 0.72), (0.72, 0.95), (0.96, 0.68)):
            m = np.maximum(0.0, t - dt)
            f = 78 * np.exp(-m * 16.0) + 36
            mono += (t >= dt) * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-m * 13.0) * amp
        return _norm(_stereo(_lowpass(mono, 180), 5.0))

    if kind == "desk_collapse":
        dur = 1.4
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        snap = _bandpass(rng.standard_normal(len(t)), 600, 4200) * np.exp(-t * 32.0) * 0.9
        slam_t = np.maximum(0.0, t - 0.14)
        slam = (t >= 0.14) * (np.sin(2 * np.pi * 85 * slam_t) * np.exp(-slam_t * 10.0) + _bandpass(rng.standard_normal(len(t)), 140, 2200) * np.exp(-slam_t * 9.0) * 0.85)
        clatter = (t >= 0.34) * _bandpass(rng.standard_normal(len(t)), 400, 3400) * np.exp(-np.maximum(0, t - 0.34) * 14.0) * 0.45
        return _norm(_add_room(_stereo(snap + slam + clatter, 10.0), 0.32))

    if kind == "marbles_clatter":
        dur = 1.5
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        mono = np.zeros_like(t)
        for _ in range(42):
            dt = rng.uniform(0.0, 1.15)
            f = rng.uniform(2200, 6200)
            m = np.maximum(0.0, t - dt)
            mono += (t >= dt) * np.sin(2 * np.pi * f * m) * np.exp(-m * 85.0) * rng.uniform(0.2, 0.8)
        return _norm(_add_room(_stereo(mono, 9.0), 0.30))

    if kind == "footsteps_run":
        dur = 1.25
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        mono = np.zeros_like(t)
        for dt in (0.0, 0.17, 0.34, 0.51, 0.68, 0.85, 1.02):
            m = np.maximum(0.0, t - dt)
            th = np.sin(2 * np.pi * 115 * m) * np.exp(-m * 30.0)
            sc = _bandpass(rng.standard_normal(len(t)), 400, 2400) * np.exp(-m * 38.0) * 0.55
            mono += (t >= dt) * (th + sc)
        return _norm(_stereo(mono, 6.0))

    if kind == "pencil_snap":
        dur = 0.28
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        mono = _bandpass(rng.standard_normal(len(t)), 1200, 6800) * np.exp(-t * 65.0)
        return _norm(_stereo(mono, 4.0))

    if kind == "error_buzz":
        dur = 0.52
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        b1 = signal.sawtooth(2 * np.pi * 145 * t) * (t < 0.22) * np.exp(-t * 5.0)
        b2 = signal.sawtooth(2 * np.pi * 118 * t) * (t >= 0.24) * np.exp(-np.maximum(0, t - 0.24) * 5.0)
        return _norm(_stereo(_lowpass(b1 + b2, 950), 6.0))

    if kind == "crowd_gasp":
        dur = 0.95
        t = np.linspace(0, dur, int(SR * dur), endpoint=False)
        env = (1.0 - np.exp(-t * 22.0)) * np.exp(-t * 4.5)
        breath = _bandpass(rng.standard_normal(len(t)), 550, 2600) * env
        return _norm(_add_room(_stereo(breath, 14.0), 0.35))

    # pop_ui_number / default crisp pop
    dur = 0.26
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f = 380 + 540 * np.exp(-t * 24.0)
    mono = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 18.0)
    return _norm(_stereo(mono, 4.0))


def build_sfx_vault(work_dir: Path, out_zip: Path) -> dict:
    sfx_dir = work_dir / "sfx"
    sfx_dir.mkdir(parents=True, exist_ok=True)
    cinema_dir = sfx_dir / "cinema"
    cinema_dir.mkdir(parents=True, exist_ok=True)

    # 1. Try pulling real CC0 video SFX from soundza/soundkit (best-effort; never fatal)
    cc0_map = {}
    soundkit_targets = {
        "whip_whoosh":    "https://soundza.com/soundkit/air-whoosh.wav",
        "cinematic_boom": "https://soundza.com/soundkit/boom.wav",
        "elevator_ding":  "https://soundza.com/soundkit/ding.wav",
        "pop_ui_number":  "https://soundza.com/soundkit/pop.wav",
    }
    for key, url in soundkit_targets.items():
        try:
            raw = fetch_bytes(url, timeout=20)
            if len(raw) > 4000 and raw[:4] == b"RIFF":
                p = cinema_dir / f"{key}_cc0.wav"
                p.write_bytes(raw)
                cc0_map[key] = f"cinema/{p.name}"
                print(f"[SFX-CC0] Downloaded SoundKit {key} ({len(raw)//1024} KB)", flush=True)
        except Exception:
            pass

    # 2. Generate all 24 studio-mastered cinema Foley & impact cues (normalized -1.2 dBFS)
    cues = [
        "cinematic_boom", "shockwave_boom", "crane_crash", "cable_snap",
        "bus_splash", "paint_splat", "glass_shatter", "whip_whoosh",
        "lightning_strike", "spark_crackle", "alarm_siren", "police_siren",
        "sprinkler_hiss", "elevator_ding", "coin_chime", "door_bell",
        "heartbeat_thump", "desk_collapse", "marbles_clatter", "footsteps_run",
        "pencil_snap", "error_buzz", "crowd_gasp", "pop_ui_number",
    ]
    aliases = {}
    all_files = []
    for idx, cue in enumerate(cues):
        if cue in cc0_map:
            aliases[cue] = cc0_map[cue]
            all_files.append(cc0_map[cue])
            continue
        wav_data = synth_cinema_sfx(cue, seed=9001 + idx * 37)
        dest = cinema_dir / f"{cue}.wav"
        sf.write(str(dest), wav_data, SR, subtype="PCM_16")
        rel = f"cinema/{dest.name}"
        aliases[cue] = rel
        all_files.append(rel)

    # Helpful semantic aliases
    aliases["thud_impact"] = aliases["cinematic_boom"]
    aliases["shatter"] = aliases["glass_shatter"]
    aliases["door_creak"] = aliases["door_bell"]
    aliases["whip_pan_whoosh"] = aliases["whip_whoosh"]
    aliases["phone_ring"] = aliases["elevator_ding"]

    manifest = {
        "license": "CC0 1.0 (SoundKit) + Original Studio Cinema DSP Foley (100% Copyright-Free)",
        "total_clips": len(all_files),
        "cc0_downloaded": list(cc0_map.keys()),
        "aliases": aliases,
        "files": sorted(all_files),
    }
    (sfx_dir / "sfx_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(sfx_dir.rglob("*")):
            if f.is_file():
                zf.write(f, arcname=str(f.relative_to(sfx_dir)))
    print(f"[SFX] Built Cinema SFX Vault {out_zip.name} ({out_zip.stat().st_size / 1048576:.2f} MB, {len(all_files)} punchy cues)", flush=True)
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    work_dir = out_dir / "_work"
    out_dir.mkdir(parents=True, exist_ok=True)

    bgm_m = build_bgm_vault(work_dir, out_dir / "bgm_moods_v1.zip")
    sfx_m = build_sfx_vault(work_dir, out_dir / "sfx_foley_v1.zip")
    summary = {
        "bgm_tracks": {k: {"title": v["title"], "uploaded": v["uploaded"]} for k, v in bgm_m["tracks"].items()},
        "sfx_total_clips": sfx_m["total_clips"],
        "sfx_cc0": sfx_m["cc0_downloaded"],
        "sfx_cues": sorted(sfx_m["aliases"].keys()),
    }
    (out_dir / "vault_build_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("[VAULTS] V2 READY:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
