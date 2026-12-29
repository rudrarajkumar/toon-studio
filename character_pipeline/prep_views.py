#!/usr/bin/env python3
"""Prepare 4 clean, aligned 1024x1024 RGBA turnaround views for Hunyuan3D-2mv + Paint.

Inputs:
  - character_ref/sheet_flb.png  (3-column sheet: FRONT | SIDE_LEFT | BACK)
  - character_ref/side_right.png (single view: SIDE_RIGHT)

Outputs:
  - character_pipeline/prepared/front.png      (1024x1024 RGBA)
  - character_pipeline/prepared/side_left.png  (1024x1024 RGBA, character facing viewer-LEFT)
  - character_pipeline/prepared/back.png       (1024x1024 RGBA)
  - character_pipeline/prepared/side_right.png (1024x1024 RGBA, character facing viewer-RIGHT)
  - previews/char_inputs_qa.png                (2048x512 QA contact strip on dark checkerboard)

Uses Pillow (+ NumPy when available, with a pure-stdlib fallback so it runs anywhere).
Zero ML/GPU dependencies required.
"""

from __future__ import annotations

import argparse
import math
from collections import deque
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFilter

try:
    import numpy as np  # type: ignore
except ImportError:
    np = None  # pragma: no cover

CANVAS_SIZE = 1024
CHAR_HEIGHT_RATIO = 0.82
BASELINE_Y = 932  # exact shoe bottom baseline in 1024x1024 canvas
BG_TOLERANCE = 26.0
MIN_COMPONENT_FRAC = 0.02  # drop components < 2% of largest component (erases Gemini sparkle watermark)


def _sample_corner_bg(rgb_bytes: bytes, w: int, h: int) -> tuple[float, float, float]:
    """Average RGB from small 6x6 patches inside the 4 corners."""
    rs = gs = bs = count = 0
    patch = max(2, min(6, w // 20, h // 20))
    corners = [
        (0, 0),
        (w - patch, 0),
        (0, h - patch),
        (w - patch, h - patch),
    ]
    for cx, cy in corners:
        for y in range(cy, cy + patch):
            row = y * w * 3
            for x in range(cx, cx + patch):
                i = row + x * 3
                rs += rgb_bytes[i]
                gs += rgb_bytes[i + 1]
                bs += rgb_bytes[i + 2]
                count += 1
    return (rs / count, gs / count, bs / count)


def _split_sheet_columns(sheet: Image.Image) -> list[tuple[int, int]]:
    """Split a 3-column turnaround sheet using vertical foreground-ink projection valleys."""
    rgb = sheet.convert("RGB")
    w, h = rgb.size
    data = rgb.tobytes()
    bg_r, bg_g, bg_b = _sample_corner_bg(data, w, h)
    thr_sq = (BG_TOLERANCE * 1.15) ** 2

    # Compute foreground pixel count per column (sample every 2nd row for speed)
    proj = [0] * w
    for y in range(0, h, 2):
        row = y * w * 3
        for x in range(w):
            i = row + x * 3
            dr = data[i] - bg_r
            dg = data[i + 1] - bg_g
            db = data[i + 2] - bg_b
            if dr * dr + dg * dg + db * db > thr_sq:
                proj[x] += 1

    # Smooth lightly with a 15-px box kernel
    k = 7
    smooth = [0.0] * w
    win = 0
    for x in range(min(k + 1, w)):
        win += proj[x]
    for x in range(w):
        left = x - k
        right = x + k
        if x > 0:
            if right < w:
                win += proj[right]
            if left - 1 >= 0:
                win -= proj[left - 1]
        denom = min(w - 1, right) - max(0, left) + 1
        smooth[x] = win / denom

    # Find lowest-density valley inside each expected seam window around 1/3 and 2/3
    def _find_valley(x0: int, x1: int) -> int:
        best_x = (x0 + x1) // 2
        best_v = float("inf")
        for x in range(max(0, x0), min(w, x1)):
            v = smooth[x]
            if v < best_v:
                best_v = v
                best_x = x
        return best_x

    s1 = _find_valley(int(w * 0.27), int(w * 0.42))
    s2 = _find_valley(int(w * 0.58), int(w * 0.73))
    print(f"[SPLIT] sheet={w}x{h}, valleys at x={s1}, x={s2} (proj={smooth[s1]:.1f}, {smooth[s2]:.1f})")
    return [(0, s1), (s1, s2), (s2, w)]


def _extract_foreground_rgba(panel: Image.Image, tolerance: float = BG_TOLERANCE) -> Image.Image:
    """Remove border-connected light-grey background via BFS flood-fill, drop tiny specks, soften 1px edge."""
    rgb = panel.convert("RGB")
    w, h = rgb.size
    data = rgb.tobytes()
    bg_r, bg_g, bg_b = _sample_corner_bg(data, w, h)
    tol_sq = tolerance * tolerance

    # Fast pixel-is-bg test on RGB buffer
    total = w * h
    bg_flag = bytearray(total)  # 1 = border-connected background
    candidate = bytearray(total)

    if np is not None:
        arr = np.frombuffer(data, dtype=np.uint8).reshape(h, w, 3).astype(np.float32)
        dist_sq = (arr[:, :, 0] - bg_r) ** 2 + (arr[:, :, 1] - bg_g) ** 2 + (arr[:, :, 2] - bg_b) ** 2
        candidate_bytes = (dist_sq <= tol_sq).astype(np.uint8).tobytes()
        candidate = bytearray(candidate_bytes)
    else:
        for idx in range(total):
            i = idx * 3
            dr = data[i] - bg_r
            dg = data[i + 1] - bg_g
            db = data[i + 2] - bg_b
            if dr * dr + dg * dg + db * db <= tol_sq:
                candidate[idx] = 1

    # Border-connected BFS flood-fill
    q: deque[int] = deque()

    def _seed(idx: int) -> None:
        if candidate[idx] and not bg_flag[idx]:
            bg_flag[idx] = 1
            q.append(idx)

    for x in range(w):
        _seed(x)
        _seed((h - 1) * w + x)
    for y in range(h):
        _seed(y * w)
        _seed(y * w + (w - 1))

    while q:
        idx = q.popleft()
        x = idx % w
        y = idx // w
        if x > 0:
            n = idx - 1
            if candidate[n] and not bg_flag[n]:
                bg_flag[n] = 1
                q.append(n)
        if x + 1 < w:
            n = idx + 1
            if candidate[n] and not bg_flag[n]:
                bg_flag[n] = 1
                q.append(n)
        if y > 0:
            n = idx - w
            if candidate[n] and not bg_flag[n]:
                bg_flag[n] = 1
                q.append(n)
        if y + 1 < h:
            n = idx + w
            if candidate[n] and not bg_flag[n]:
                bg_flag[n] = 1
                q.append(n)

    # Foreground binary mask (1 = foreground, 0 = background)
    fg = bytearray(total)
    for idx in range(total):
        if not bg_flag[idx]:
            fg[idx] = 1

    # Remove disconnected components < MIN_COMPONENT_FRAC of largest component (erases Gemini sparkle watermark)
    comp_id = [0] * total
    comp_sizes: list[int] = [0]  # 1-indexed
    cur = 0
    for start in range(total):
        if fg[start] and comp_id[start] == 0:
            cur += 1
            comp_id[start] = cur
            sz = 1
            q.append(start)
            while q:
                idx = q.popleft()
                x = idx % w
                y = idx // w
                if x > 0:
                    n = idx - 1
                    if fg[n] and comp_id[n] == 0:
                        comp_id[n] = cur
                        sz += 1
                        q.append(n)
                if x + 1 < w:
                    n = idx + 1
                    if fg[n] and comp_id[n] == 0:
                        comp_id[n] = cur
                        sz += 1
                        q.append(n)
                if y > 0:
                    n = idx - w
                    if fg[n] and comp_id[n] == 0:
                        comp_id[n] = cur
                        sz += 1
                        q.append(n)
                if y + 1 < h:
                    n = idx + w
                    if fg[n] and comp_id[n] == 0:
                        comp_id[n] = cur
                        sz += 1
                        q.append(n)
            comp_sizes.append(sz)

    if len(comp_sizes) <= 1:
        raise RuntimeError("No foreground pixels found in panel.")

    max_area = max(comp_sizes[1:])
    min_area = max_area * MIN_COMPONENT_FRAC
    dropped = 0
    alpha = bytearray(total)
    keep = [False] * len(comp_sizes)
    for cid in range(1, len(comp_sizes)):
        if comp_sizes[cid] >= min_area:
            keep[cid] = True
        else:
            dropped += 1

    for idx in range(total):
        cid = comp_id[idx]
        if cid and keep[cid]:
            alpha[idx] = 255

    alpha_img = Image.frombytes("L", (w, h), bytes(alpha))
    # 1px anti-aliased edge soften ONLY on outer silhouette pixels (keep interior 100% opaque alpha=255!)
    eroded = alpha_img.filter(ImageFilter.MinFilter(3))
    blurred = alpha_img.filter(ImageFilter.GaussianBlur(radius=0.8))
    soft_alpha = Image.composite(alpha_img, blurred, eroded)

    # Restore exact 255 on interior pixels while softly anti-aliasing outer boundary
    rgba = rgb.convert("RGBA")
    rgba.putalpha(soft_alpha)
    print(
        f"[MASK] size={w}x{h}, bg=({bg_r:.1f},{bg_g:.1f},{bg_b:.1f}), "
        f"largest_comp={max_area}px, dropped_specks={dropped}"
    )
    return rgba


def _center_on_canvas(rgba: Image.Image) -> tuple[Image.Image, dict[str, int]]:
    """Tight-crop foreground and scale so height = 82% of 1024px, feet aligned at y=932."""
    alpha = rgba.getchannel("A")
    # Threshold at > 16 so faint blur fringe doesn't shift bounding box
    bbox = alpha.point(lambda a: 255 if a > 16 else 0).getbbox()
    if bbox is None:
        raise RuntimeError("Empty foreground alpha after background removal.")

    cropped = rgba.crop(bbox)
    cw, ch = cropped.size
    target_h = int(round(CANVAS_SIZE * CHAR_HEIGHT_RATIO))
    scale = target_h / ch
    new_w = max(1, int(round(cw * scale)))
    new_h = target_h

    # Safety clamp if an ultra-wide view ever exceeds 94% width
    max_w = int(round(CANVAS_SIZE * 0.94))
    if new_w > max_w:
        scale = max_w / cw
        new_w = max_w
        new_h = max(1, int(round(ch * scale)))

    resized = cropped.resize((new_w, new_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    paste_x = (CANVAS_SIZE - new_w) // 2
    paste_y = BASELINE_Y - new_h
    canvas.paste(resized, (paste_x, paste_y), resized)

    stats = {
        "src_bbox": list(bbox),
        "paste_x": paste_x,
        "paste_y": paste_y,
        "width": new_w,
        "height": new_h,
        "top_y": paste_y,
        "bottom_y": paste_y + new_h,
    }
    return canvas, stats


def _make_checkerboard(w: int, h: int, cell: int = 16) -> Image.Image:
    bg = Image.new("RGB", (w, h), (30, 34, 42))
    draw = ImageDraw.Draw(bg)
    c2 = (44, 50, 62)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if ((x // cell) + (y // cell)) % 2 == 1:
                draw.rectangle([x, y, x + cell - 1, y + cell - 1], fill=c2)
    return bg


def _build_qa_strip(ordered_views: Iterable[tuple[str, Image.Image]], out_path: Path) -> None:
    """Create 2048x512 dark-checkerboard QA strip with labels & green alignment lines."""
    tile = 512
    views = list(ordered_views)
    strip = _make_checkerboard(tile * len(views), tile, cell=16)
    draw = ImageDraw.Draw(strip)

    top_line_y = int(round((BASELINE_Y - round(CANVAS_SIZE * CHAR_HEIGHT_RATIO)) * (tile / CANVAS_SIZE)))
    bot_line_y = int(round(BASELINE_Y * (tile / CANVAS_SIZE)))

    for idx, (label, img) in enumerate(views):
        small = img.resize((tile, tile), Image.Resampling.LANCZOS)
        strip.paste(small, (idx * tile, 0), small)
        draw.rectangle([idx * tile, 0, (idx + 1) * tile - 1, 26], fill=(12, 14, 20))
        draw.text((idx * tile + 12, 8), label, fill=(240, 245, 255))
        if idx > 0:
            draw.line([(idx * tile, 0), (idx * tile, tile)], fill=(70, 80, 98), width=1)

    # Global green alignment lines for top-of-head and bottom-of-shoes
    draw.line([(0, top_line_y), (strip.width, top_line_y)], fill=(40, 230, 120), width=2)
    draw.line([(0, bot_line_y), (strip.width, bot_line_y)], fill=(40, 230, 120), width=2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    strip.save(out_path)
    print(f"[QA] Saved {out_path} ({strip.width}x{strip.height}), green lines y={top_line_y}, y={bot_line_y}")


def _verify_canvas(name: str, canvas: Image.Image) -> None:
    alpha = canvas.getchannel("A")
    bbox = alpha.point(lambda a: 255 if a > 16 else 0).getbbox()
    # Check corners are fully transparent
    corners = [canvas.getpixel((4, 4))[3], canvas.getpixel((1019, 4))[3], canvas.getpixel((4, 1019))[3], canvas.getpixel((1019, 1019))[3]]
    # Check bounding box doesn't touch canvas edges
    assert bbox is not None, f"{name}: empty bbox"
    assert max(corners) == 0, f"{name}: corners not transparent: {corners}"
    assert bbox[0] > 4 and bbox[1] > 4 and bbox[2] < CANVAS_SIZE - 4 and bbox[3] < CANVAS_SIZE - 4, (
        f"{name}: character touches canvas edge: {bbox}"
    )
    print(f"[VERIFY] {name}: bbox={bbox}, height={bbox[3]-bbox[1]}px, corners_alpha={corners}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare 4 aligned RGBA turnaround views for Hunyuan3D-2mv")
    parser.add_argument("--sheet", default="character_ref/sheet_flb.png")
    parser.add_argument("--side-right", default="character_ref/side_right.png")
    parser.add_argument("--out-dir", default="character_pipeline/prepared")
    parser.add_argument("--qa-out", default="previews/char_inputs_qa.png")
    args = parser.parse_args()

    sheet_path = Path(args.sheet)
    right_path = Path(args.side_right)
    out_dir = Path(args.out_dir)
    qa_out = Path(args.qa_out)
    out_dir.mkdir(parents=True, exist_ok=True)

    sheet = Image.open(sheet_path)
    spans = _split_sheet_columns(sheet)
    col_names = ["front", "side_left", "back"]

    raw_panels: dict[str, Image.Image] = {}
    for name, (x0, x1) in zip(col_names, spans):
        raw_panels[name] = sheet.crop((x0, 0, x1, sheet.height))
    raw_panels["side_right"] = Image.open(right_path)

    order = [
        ("FRONT", "front"),
        ("SIDE_LEFT", "side_left"),
        ("BACK", "back"),
        ("SIDE_RIGHT", "side_right"),
    ]
    qa_items: list[tuple[str, Image.Image]] = []

    for label, key in order:
        rgba = _extract_foreground_rgba(raw_panels[key])
        canvas, stats = _center_on_canvas(rgba)
        out_file = out_dir / f"{key}.png"
        canvas.save(out_file)
        _verify_canvas(key, canvas)
        print(f"[SAVED] {out_file} -> {stats}")
        qa_items.append((label, canvas))

    _build_qa_strip(qa_items, qa_out)


if __name__ == "__main__":
    main()
