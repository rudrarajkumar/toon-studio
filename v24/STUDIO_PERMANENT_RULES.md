# Stryga Lab Permanent Production Rules (Enforced For Every Future Video & New Script)

1. **Direct Live-City Neighborhood Extraction (Mandatory For All Exterior Sets):**
   - Whenever building a scene for any new video or script, ALWAYS pull the required neighborhood directly from `stryga_atp_city_master_v8_studio.blend` using `core.extract_live_city_neighborhood(...)` (retaining active neighborhood tiles + surrounding static city skyline blocks + `ATP_IslandBayHillsRoads` + `ATP_CleanSkyBowl`), then dress and animate only the required locked assets, props, vehicles, and characters on top.
   - Never substitute bare standalone exterior GLBs (`hero_house_v2.glb`, `school_playground_v1.glb`) when the rich live-city apartment block, brick alley, Main Ave, or yellow-clocktower school neighborhood exists in `stryga_atp_city_master_v8_studio.blend`.
   - Use `hero_apartment_p2_closeup.glb` strictly for interior-only bedroom shots framed inside the room walls.
2. **Locked Hair & Glasses Engine (`threejs_poc/hair_and_props_v2.glb` ONLY):**
   - Exclusively use `hair_and_props_v2.glb` (`hair_short_parted`, `hair_spiky`, `hair_swept_bangs`, `hair_bob`, `hair_long_wavy`, `hair_curly_afro`, `hair_ponytail`, `hair_bun`, `hair_bald_fringe` + `glasses_round`, `glasses_rect`, `glasses_sunglasses`, `glasses_aviator`).
   - `hair_sculpt_16.glb` is permanently scrapped.
   - **Hero's signature white cowlick (`hero_white_cowlick`) is permanently locked and NEVER modified.**
3. **Locked 12-Expression Male & Female Face Engine (`threejs_poc/face_engine_12fps.glb`):**
   - Exclusively use the repaired 1024x1024 12M + 12F winged-lash + 4-gaze `face_engine_12fps.glb` via `core.bind_locked_face_engine(...)`.
4. **Natural Desynchronized Human Acting (`core.animate_character_natural_18fps`):**
   - Permanently ban zombie `StrygaHuman_Talk_18fps` / `Interact_18fps` and hunched `Jog_18fps`.
   - Stagger every character's `phase_frames` and `cadence_mult`, match NLA stride speed to real-world travel speed (`Walk = 1.15 m/s`), keep hands relaxed at sides with subtle verified forward gestures, and hold heads upright at eye level.
5. **Zero-Scratch Policy, Gender Guard & Free CPU Blender 4.1.1 Rendering:**
   - Never invent primitive sets, props, or NumPy faces from scratch (if an asset is missing from GitHub, pause and provide free CC0 links).
   - Permanently ban `m_01_dress_suit_v6_humanrig.glb` for male characters and purge stray `Icosphere` helpers on import.
   - Render on Blender 4.1.1 Free GitHub Actions 20-runner CPU matrix (₹0.00) with unified cel shading + `#2B164A` comic outlines.
6. **Zero-Stall GitHub Actions, Dynamic Set Loader & Self-Healing Termux Watchdog (Mandatory For ALL Future Videos & Scripts):**
   - Every workflow MUST run `bash v24/ci_setup_blender_and_assets.sh` (`--deps-and-blender` / `--download-release`) inside a `timeout-minutes: 4` setup step with `timeout-minutes: 8` on set builds and `fail-fast: false` on every matrix.
   - Any new episode JSON can declare custom `library_assets` and `assets_v1` lists per set; `kito_multiset_parallel_18fps.yml` fetches them dynamically via the zero-stall IPv4 downloader.
   - Every multi-runner render MUST be launched/watched via `bash v24/run_episode_watchdog.sh` so any setup stall > 270s is automatically cancelled and rerun (`--failed` only, preserving all green sets/shards).
7. **Permanent Pre-Baked Studio Container (`ghcr.io/rudrarajkumar/stryga-blender41:latest`) & Zero-Setup Auto-Chain:**
   - All `build_sets`, `render_shards`, and `stitch_episode` jobs MUST run inside `ghcr.io/rudrarajkumar/stryga-blender41:latest` with top-level `defaults.run.shell: bash` (Blender 4.1.1 EEVEE at `/opt/blender/blender`, FFmpeg, Xvfb, Mesa, NumPy pre-baked — ZERO `apt-get`, ZERO `sudo`, ZERO Blender downloads, ZERO setup stalls!).
   - Core `library-v1` assets are cached once in `plan_episode` under `stryga-lib-v1-core-v1` (`/tmp/ms_assets`) so every set build restores assets in ~2s.
   - Pushing any new or edited `v24/episodes/*.json` to `main` automatically triggers the instant `plan -> build_sets -> render_shards -> stitch_episode` pipeline without manual setup.
