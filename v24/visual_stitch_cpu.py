#!/usr/bin/env python3
"""
Free GitHub Actions CPU Stitcher & Upscaler (INR 0.00):
  1. Unpacks visual_shard_XX_pack.tar from 1 or 3 GPU shards.
  2. Converts all 'hold_pan' 1-frame GPU stills into silky smooth zoom/pan clips via FFmpeg zoompan.
  3. Concatenates all clips in exact timeline order.
  4. Optionally upscales 1600x900 -> 1920x1080 via Lanczos + subtle toon unsharp (luma 0.45, chroma 0.0).
  5. Writes visual_master_report.txt with exact measured s/frame and projected INR cost for a 20-min video.
"""
import argparse
import json
import subprocess
import tarfile
from pathlib import Path


def run_ff(cmd: list[str], label: str):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"FFmpeg {label} failed (rc={r.returncode}):\n{r.stderr[-800:]}")


def render_hold_pan_cpu(jpg_path: Path, out_mp4: Path, seg: dict):
    w = int(seg.get("width", 1600))
    h = int(seg.get("height", 900))
    fps = int(seg.get("fps", 18))
    n = max(1, int(seg["frames"]))
    denom = max(n - 1, 1)
    z0 = float(seg.get("zoom_start", 1.0))
    z1 = float(seg.get("zoom_end", 1.07))
    px = float(seg.get("pan_x", 0.0))
    py = float(seg.get("pan_y", 0.0))
    if (abs(px) > 1e-4 or abs(py) > 1e-4) and z0 < 1.04 and z1 < 1.04:
        z0 = 1.05
        z1 = 1.05
    z_expr = f"{z0:.4f}+({z1 - z0:.4f})*min(on/{denom},1)"
    x_expr = f"(iw-iw/zoom)*(0.5+({px:.4f})*min(on/{denom},1))"
    y_expr = f"(ih-ih/zoom)*(0.5+({py:.4f})*min(on/{denom},1))"
    vf = (
        f"scale={w * 2}:{h * 2}:flags=lanczos,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={n}:s={w}x{h}:fps={fps},"
        f"setsar=1"
    )
    run_ff(
        [
            "ffmpeg", "-y", "-i", str(jpg_path),
            "-vf", vf,
            "-frames:v", str(n),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "fast",
            str(out_mp4),
        ],
        f"hold_pan:{jpg_path.name}",
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--upscale-1080p", default="true")
    args = ap.parse_args()

    shards_root = Path(args.shards_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    upscale = str(args.upscale_1080p).strip().lower() == "true"

    reps = sorted(shards_root.rglob("visual_shard_*_report.json"))
    lines = ["=== VISUAL-ONLY POWERPOD KILL-SWITCH MASTER REPORT (900p->1080p 18 FPS) ==="]
    ok_ids, fail_ids = [], []
    total_gpu_frames = 0
    total_timeline_frames = 0
    total_hold_saved = 0
    total_render_sec = 0.0
    total_elapsed_sec = 0.0
    rates = []
    fps_val = 18

    for rp in reps:
        d = json.loads(rp.read_text(encoding="utf-8"))
        sid = d["shard_id"]
        (ok_ids if d["status"] == "SUCCESS" else fail_ids).append(sid)
        st = d.get("render_stats") or {}
        g_fr = int(st.get("rendered_gpu_frames", 0))
        t_fr = int(st.get("timeline_frames", 0))
        h_sv = int(st.get("hold_frames_saved", 0))
        r_sc = float(st.get("render_sec", 0.0))
        if st.get("fps"):
            fps_val = int(st["fps"])
        total_gpu_frames += g_fr
        total_timeline_frames += t_fr
        total_hold_saved += h_sv
        total_render_sec += r_sc
        total_elapsed_sec += float(d.get("elapsed_sec", 0.0))
        try:
            rates.append(float(d.get("hourly_rate", 0)))
        except (TypeError, ValueError):
            pass

        lines.append(
            f"[SHARD {sid}] {d['status']} | CODE={d['error_code']} | "
            f"f{d['start_frame']}..f{d['end_frame']} @ {d.get('fps', fps_val)}fps ({d.get('width', 1600)}x{d.get('height', 900)}) | "
            f"{d['gpu']} @ {d['hourly_rate']}/hr (offer={d['offer_id']}, tpl={d['template_id']}) | "
            f"DESTROYED={d['destroy_confirmed']} | wall={d['elapsed_sec']}s | render={r_sc}s ({st.get('sec_per_gpu_frame', '?')}s/f)"
        )
        lines.append(f"  Msg: {d['message']}")
        if d.get("failover_notes"):
            lines.append("  Failover: " + " ; ".join(d["failover_notes"]))
        if d.get("stderr_tail"):
            for ln in d["stderr_tail"].splitlines()[-14:]:
                lines.append("    " + ln)

    if total_gpu_frames > 0 and rates:
        avg_rate = sum(rates) / len(rates)
        spf = total_render_sec / total_gpu_frames
        est_this_inr = (total_elapsed_sec / 3600.0) * avg_rate
        # 20-min video = 1200s * fps; assume 35% hold_pan savings (65% active GPU frames)
        ep20_all_frames = 1200 * fps_val
        ep20_active_frames = int(ep20_all_frames * 0.65)
        ep20_gpu_hrs_all = (ep20_all_frames * spf + 240.0) / 3600.0
        ep20_gpu_hrs_hold = (ep20_active_frames * spf + 240.0) / 3600.0
        lines.append("\n=== MEASURED SPEED & 20-MIN EPISODE COST PROJECTION ===")
        lines.append(f"GPU FRAMES RENDERED:      {total_gpu_frames} (covered {total_timeline_frames} timeline frames; saved {total_hold_saved} hold frames)")
        lines.append(f"MEASURED GPU SPEED:       {spf:.3f} sec/frame ({1.0 / max(spf, 1e-4):.2f} frames/sec)")
        lines.append(f"EST. COST THIS RUN:       INR {est_this_inr:.2f} (@ avg INR {avg_rate:.1f}/hr)")
        lines.append(f"20-MIN VIDEO (100% anim): ~{ep20_gpu_hrs_all * 60:.1f} min GPU -> ~INR {ep20_gpu_hrs_all * avg_rate:.2f}")
        lines.append(f"20-MIN VIDEO (35% holds): ~{ep20_gpu_hrs_hold * 60:.1f} min GPU -> ~INR {ep20_gpu_hrs_hold * avg_rate:.2f}")

    lines.append(f"\nSUCCEEDED: {','.join(ok_ids) if ok_ids else 'NONE'}")
    lines.append(f"FAILED:    {','.join(fail_ids) if fail_ids else 'NONE'}")
    (out_dir / "visual_master_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines), flush=True)

    if fail_ids or not ok_ids:
        print("[STITCH-CPU] Shard failure detected; skipping stitch.", flush=True)
        return

    unpack_root = Path("/tmp/vis_unpacked")
    unpack_root.mkdir(parents=True, exist_ok=True)
    all_segs = []
    for tp in sorted(shards_root.rglob("visual_shard_*_pack.tar")):
        sdir = unpack_root / tp.stem
        sdir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tp, "r") as tf:
            tf.extractall(sdir)
        mfiles = list(sdir.glob("shard_*_manifest.json")) + list(sdir.glob("shard_manifest.json"))
        if not mfiles:
            continue
        mdata = json.loads(mfiles[0].read_text(encoding="utf-8"))
        for seg in mdata.get("segments", []):
            seg["_dir"] = str(sdir)
            all_segs.append(seg)

    if not all_segs:
        print("[STITCH-CPU] No segments found in shard packs.", flush=True)
        return

    all_segs.sort(key=lambda x: (int(x["sort_frame"]), int(x["seg_id"])))
    concat_entries = []
    for i, seg in enumerate(all_segs):
        sdir = Path(seg["_dir"])
        if seg["type"] == "hold_pan":
            jpg = sdir / seg["file"]
            hold_mp4 = sdir / f"cpu_hold_{i:04d}.mp4"
            print(f"[STITCH-CPU] Generating smooth {seg['frames']}f zoompan for {seg['name']}...", flush=True)
            render_hold_pan_cpu(jpg, hold_mp4, seg)
            concat_entries.append(hold_mp4)
        else:
            clip = sdir / seg["clip_file"]
            if clip.is_file():
                concat_entries.append(clip)

    concat_txt = unpack_root / "concat_list.txt"
    concat_txt.write_text("\n".join(f"file '{p}'" for p in concat_entries) + "\n", encoding="utf-8")

    if upscale:
        final_mp4 = out_dir / f"stryga_visual_1080p_{fps_val}fps.mp4"
        print(f"[STITCH-CPU] Stitching {len(concat_entries)} segments + Free CPU 900p->1080p Lanczos upscale...", flush=True)
        run_ff(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-vf", "scale=1920:1080:flags=lanczos,unsharp=5:5:0.45:5:5:0.0,setsar=1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
                "-movflags", "+faststart", str(final_mp4),
            ],
            "stitch_and_upscale_1080p",
        )
    else:
        final_mp4 = out_dir / f"stryga_visual_900p_{fps_val}fps.mp4"
        print(f"[STITCH-CPU] Stitching {len(concat_entries)} segments (native 900p stream copy)...", flush=True)
        run_ff(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-c", "copy", "-movflags", "+faststart", str(final_mp4),
            ],
            "stitch_native_900p",
        )
    print(f"[STITCH-CPU] DONE -> {final_mp4} ({final_mp4.stat().st_size / 1024 / 1024:.2f} MB)", flush=True)


if __name__ == "__main__":
    main()
