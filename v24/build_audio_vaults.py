#!/usr/bin/env python3
"""
1-Time Free (INR 0.00) Studio Audio Vault Builder for Stryga Lab.
Downloads:
  1. 8 verified studio-instrument BGM tracks (Kevin MacLeod / Incompetech, CC BY 4.0)
     + generates bgm_credits.txt for YouTube descriptions -> bgm_moods_v1.zip
  2. 4 official CC0 Kenney Audio Foley/UI packs scraped live from kenney.nl
     + builds semantic sfx_manifest.json -> sfx_foley_v1.zip
"""
import argparse
import json
import re
import urllib.request
import zipfile
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}

BGM_TRACKS = [
    ("curious_upbeat",     "Carefree",          "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Carefree.mp3"),
    ("comedy_quirky",      "Sneaky Snitch",     "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Sneaky%20Snitch.mp3"),
    ("warm_heartfelt",     "Airship Serenity",  "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Airship%20Serenity.mp3"),
    ("tension_rising",     "Investigations",    "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Investigations.mp3"),
    ("storm_climax",       "Volatile Reaction", "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Volatile%20Reaction.mp3"),
    ("bullet_time_epic",   "Impact Moderato",   "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Impact%20Moderato.mp3"),
    ("emotional_payoff",   "Heartbreaking",     "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Heartbreaking.mp3"),
    ("dark_mystery_twist", "Moonlight Hall",    "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Moonlight%20Hall.mp3"),
]

KENNEY_AUDIO_PAGES = [
    ("impact",    "https://kenney.nl/assets/impact-sounds"),
    ("interface", "https://kenney.nl/assets/interface-sounds"),
    ("rpg",       "https://kenney.nl/assets/rpg-audio"),
    ("ui",        "https://kenney.nl/assets/ui-audio"),
]

SEMANTIC_SFX_PATTERNS = {
    "pop_ui_number":   ["pop", "confirmation", "select", "click", "tick"],
    "whip_pan_whoosh": ["swoosh", "whoosh", "cloth", "swing", "drop"],
    "crane_crash":     ["impactMetal_heavy", "impactMining", "impactPlate_heavy", "impactGeneric_light"],
    "cable_snap":      ["impactMetal_medium", "chop", "metalClick", "snap"],
    "thud_impact":     ["impactSoft_heavy", "impactWood_heavy", "impactPunch", "footstep_concrete"],
    "shatter":         ["impactGlass", "glass"],
    "door_creak":      ["doorOpen", "doorClose", "creak"],
    "footsteps_run":   ["footstep_concrete", "footstep_wood", "footstep"],
    "coin_chime":      ["handleCoins", "coin", "beltHandle", "confirmation"],
    "phone_ring":      ["question", "bong", "glitch", "maximize"],
    "bus_splash":      ["footstep_snow", "cloth", "impactSoft_medium", "bookFlip"],
    "heartbeat_thump": ["impactSoft_heavy", "lowDown", "impactWood_medium"],
    "error_buzz":      ["error", "minimize", "drop"],
}


def fetch_bytes(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def build_bgm_vault(work_dir: Path, out_zip: Path) -> dict:
    bgm_dir = work_dir / "bgm"
    bgm_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"license": "CC BY 4.0 (Kevin MacLeod - incompetech.com)", "tracks": {}}
    credit_lines = [
        "=== YOUTUBE DESCRIPTION MUSIC CREDITS (CC BY 4.0 — ZERO COPYRIGHT CLAIMS) ===",
        "Music by Kevin MacLeod (incompetech.com)",
        "Licensed under Creative Commons: By Attribution 4.0 License",
        "http://creativecommons.org/licenses/by/4.0/",
        "",
        "Tracks in bgm_moods_v1.zip:",
    ]

    for mood, title, url in BGM_TRACKS:
        dest = bgm_dir / f"{mood}.mp3"
        print(f"[BGM] Downloading {mood} ({title})...", flush=True)
        try:
            data = fetch_bytes(url, timeout=90)
            if len(data) < 40000:
                print(f"[BGM] Warn: {mood} too small ({len(data)} bytes), skipping", flush=True)
                continue
            dest.write_bytes(data)
        except Exception as exc:
            print(f"[BGM] Warn: could not fetch {mood}: {exc}", flush=True)
            continue
        manifest["tracks"][mood] = {"file": dest.name, "title": title, "bytes": len(data), "source": url}
        credit_lines.append(f'  - "{title}" ({mood})')

    (bgm_dir / "bgm_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (bgm_dir / "bgm_credits.txt").write_text("\n".join(credit_lines) + "\n", encoding="utf-8")

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(bgm_dir.iterdir()):
            zf.write(f, arcname=f.name)
    print(f"[BGM] Built {out_zip.name} ({out_zip.stat().st_size / 1048576:.2f} MB, {len(manifest['tracks'])} tracks)", flush=True)
    return manifest


def build_sfx_vault(work_dir: Path, out_zip: Path) -> dict:
    sfx_dir = work_dir / "sfx"
    sfx_dir.mkdir(parents=True, exist_ok=True)
    all_files: list[str] = []

    for cat, page_url in KENNEY_AUDIO_PAGES:
        print(f"[SFX] Scraping CC0 pack URL from {page_url}...", flush=True)
        html = fetch_bytes(page_url, timeout=45).decode("utf-8", errors="ignore")
        matches = re.findall(r'https://kenney\.nl/media/pages/assets/[^"\']+\.zip', html)
        if not matches:
            matches = re.findall(r'href=["\']([^"\']*kenney_[^"\']+\.zip)["\']', html)
        if not matches:
            print(f"[SFX] Warn: no .zip link found on {page_url}", flush=True)
            continue
        zip_url = matches[0]
        if zip_url.startswith("/"):
            zip_url = "https://kenney.nl" + zip_url
        raw_zip = work_dir / f"kenney_{cat}.zip"
        print(f"[SFX] Downloading {zip_url}...", flush=True)
        raw_zip.write_bytes(fetch_bytes(zip_url, timeout=120))

        cat_dir = sfx_dir / cat
        cat_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(raw_zip, "r") as zf:
            for member in zf.namelist():
                low = member.lower()
                if low.endswith((".ogg", ".wav", ".mp3")) and not low.startswith("__macosx"):
                    fname = Path(member).name
                    target = cat_dir / fname
                    target.write_bytes(zf.read(member))
                    all_files.append(f"{cat}/{fname}")
        raw_zip.unlink(missing_ok=True)

    if len(all_files) < 1:
        print("[SFX] Warn: 0 Kenney files fetched; writing empty manifest so voice+BGM still succeed.", flush=True)

    aliases = {}
    for cue, needles in SEMANTIC_SFX_PATTERNS.items():
        found = None
        for needle in needles:
            nlow = needle.lower()
            for rel in all_files:
                if nlow in rel.lower():
                    found = rel
                    break
            if found:
                break
        aliases[cue] = found or (all_files[0] if all_files else "")

    manifest = {
        "license": "CC0 1.0 Universal (Kenney.nl — zero attribution required)",
        "total_clips": len(all_files),
        "aliases": aliases,
        "files": sorted(all_files),
    }
    (sfx_dir / "sfx_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(sfx_dir.rglob("*")):
            if f.is_file():
                zf.write(f, arcname=str(f.relative_to(sfx_dir)))
    print(f"[SFX] Built {out_zip.name} ({out_zip.stat().st_size / 1048576:.2f} MB, {len(all_files)} CC0 clips)", flush=True)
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
        "bgm_tracks": len(bgm_m["tracks"]),
        "bgm_names": list(bgm_m["tracks"].keys()),
        "sfx_total_clips": sfx_m["total_clips"],
        "sfx_aliases": sfx_m["aliases"],
    }
    (out_dir / "vault_build_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("[VAULTS] ALL READY:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
