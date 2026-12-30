#!/usr/bin/env python3
"""Zero-cost YouTube Outlier Scout (<1.7K subs) using Python 3 stdlib only.

Reads YOUTUBE_API_KEY from os.environ and sends it via the `x-goog-api-key`
header (never logs or prints the key).
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_BASE = "https://www.googleapis.com/youtube/v3"

DEFAULT_QUERIES = [
    '"what if" animation story',
    "3d animated story",
    "pov animation story",
    "level animation story",
    "cartoon story twist",
    "animated short film",
    "3d cartoon animation story",
    "animated story english",
]

MAX_SEARCH_CALLS = 10


def _get_api_key() -> str:
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        sys.exit("ERROR: YOUTUBE_API_KEY environment variable is missing or empty.")
    return key


def _yt_get(endpoint: str, params: dict[str, str | int], api_key: str) -> dict:
    qs = urllib.parse.urlencode(params)
    url = f"{API_BASE}/{endpoint}?{qs}"
    req = urllib.request.Request(
        url,
        headers={
            "x-goog-api-key": api_key,
            "Accept": "application/json",
            "User-Agent": "toon-studio-yt-outlier-scout/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        # Never echo request headers/API keys
        sys.exit(f"ERROR: YouTube API HTTP {exc.code} on {endpoint}: {body[:500]}")
    except urllib.error.URLError as exc:
        sys.exit(f"ERROR: YouTube API network error on {endpoint}: {exc}")


def _parse_iso_duration(duration: str) -> tuple[int, str]:
    """Parse ISO-8601 duration (e.g. PT1M23S) to (seconds, formatted M:SS or H:MM:SS)."""
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", duration or "")
    if not m:
        return 0, duration or "—"
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    total = hours * 3600 + minutes * 60 + seconds
    if hours > 0:
        return total, f"{hours}:{minutes:02d}:{seconds:02d}"
    return total, f"{minutes}:{seconds:02d}"


def _parse_rfc3339(ts: str) -> datetime:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts).astimezone(timezone.utc)


def _md_escape(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").replace("\r", " ").strip()


def _filter_and_score(
    videos: list[dict],
    channels: dict[str, dict],
    now: datetime,
    max_subs: int,
    min_views: int,
) -> list[dict]:
    results: list[dict] = []
    for v in videos:
        sn = v.get("snippet") or {}
        st = v.get("statistics") or {}
        cd = v.get("contentDetails") or {}
        ch_id = sn.get("channelId", "")
        ch = channels.get(ch_id) or {}
        cst = ch.get("statistics") or {}

        if bool(cst.get("hiddenSubscriberCount", False)):
            continue
        subs_raw = cst.get("subscriberCount")
        if subs_raw is None:
            continue
        subs = int(subs_raw)
        views = int(st.get("viewCount") or 0)
        likes = int(st.get("likeCount") or 0)
        comments = int(st.get("commentCount") or 0)

        if subs >= max_subs or views < min_views:
            continue

        pub_str = sn.get("publishedAt", "")
        try:
            pub_dt = _parse_rfc3339(pub_str)
            age_hours = max((now - pub_dt).total_seconds() / 3600.0, 1.0)
        except Exception:
            age_hours = 1.0

        multiplier = views / max(subs, 50)
        views_per_hour = views / max(age_hours, 1.0)
        engagement_rate = (likes + comments) / max(views, 1)
        potential_score = round(
            (multiplier * 0.55) + (views_per_hour * 0.08) + (engagement_rate * 1000 * 0.37),
            2,
        )

        dur_sec, dur_fmt = _parse_iso_duration(cd.get("duration", ""))
        vid = v.get("id", "")
        results.append(
            {
                "video_id": vid,
                "title": sn.get("title", ""),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "channel_id": ch_id,
                "channel_title": sn.get("channelTitle", ""),
                "published_at": pub_str,
                "age_hours": round(age_hours, 2),
                "duration_iso": cd.get("duration", ""),
                "duration_seconds": dur_sec,
                "duration": dur_fmt,
                "subscriber_count": subs,
                "view_count": views,
                "like_count": likes,
                "comment_count": comments,
                "multiplier": round(multiplier, 2),
                "views_per_hour": round(views_per_hour, 2),
                "engagement_rate": round(engagement_rate, 4),
                "potential_score": potential_score,
            }
        )

    results.sort(key=lambda r: (r["potential_score"], r["multiplier"], r["view_count"]), reverse=True)
    return results


def _render_markdown(
    top: list[dict],
    run_ts: str,
    days: int,
    max_subs: int,
    min_views_requested: int,
    min_views_used: int,
    relaxed: bool,
    search_calls: int,
    total_candidates: int,
    total_matched: int,
) -> str:
    lines = [
        "# Weekly YouTube Outlier Scout (<1.7K Subs)",
        "",
        f"- **Run UTC:** `{run_ts}`",
        f"- **Window:** Last `{days}` day(s)",
        f"- **Filters:** `hiddenSubscriberCount == False`, `subs < {max_subs}`, `views >= {min_views_used}`"
        + (
            f" *(relaxed from `{min_views_requested}` to `{min_views_used}` because fewer than 10 videos matched)*"
            if relaxed
            else ""
        ),
        f"- **API calls:** `{search_calls}` `search.list` calls | **Candidates scanned:** `{total_candidates}` | **Matched:** `{total_matched}`",
        "- **Score formula:** `round((multiplier * 0.55) + (views_per_hour * 0.08) + (engagement_rate * 1000 * 0.37), 2)`",
        "",
    ]

    if not top:
        lines.append("_No qualifying outlier videos found in this window._")
        lines.append("")
        return "\n".join(lines)

    lines.extend(
        [
            "| Rank | Title | URL | Channel | Subs | Views | Multiplier | Views/hr | Duration | Score |",
            "|---:|---|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for rank, r in enumerate(top, 1):
        lines.append(
            f"| {rank} "
            f"| {_md_escape(r['title'])} "
            f"| {r['url']} "
            f"| {_md_escape(r['channel_title'])} "
            f"| {r['subscriber_count']:,} "
            f"| {r['view_count']:,} "
            f"| {r['multiplier']:.2f}x "
            f"| {r['views_per_hour']:.1f} "
            f"| {r['duration']} "
            f"| **{r['potential_score']:.2f}** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    api_key = _get_api_key()
    days = int(os.environ.get("DAYS", "7") or "7")
    max_subs = int(os.environ.get("MAX_SUBS", "1700") or "1700")
    min_views = int(os.environ.get("MIN_VIEWS", "5000") or "5000")

    custom_queries = os.environ.get("QUERIES", "").strip()
    if custom_queries:
        queries = [q.strip() for q in custom_queries.split("|") if q.strip()]
    else:
        queries = list(DEFAULT_QUERIES)
    queries = queries[:MAX_SEARCH_CALLS]

    now = datetime.now(timezone.utc)
    run_ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    published_after = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    video_ids: list[str] = []
    seen_vids: set[str] = set()
    search_calls = 0

    for q in queries:
        data = _yt_get(
            "search",
            {
                "part": "snippet",
                "type": "video",
                "q": q,
                "order": "viewCount",
                "maxResults": 50,
                "publishedAfter": published_after,
            },
            api_key,
        )
        search_calls += 1
        found = 0
        for item in data.get("items") or []:
            vid = (item.get("id") or {}).get("videoId")
            if vid and vid not in seen_vids:
                seen_vids.add(vid)
                video_ids.append(vid)
                found += 1
        print(f"[SEARCH {search_calls}/{len(queries)}] {q!r} -> {found} new video(s)")

    print(f"[DEDUP] Total unique candidate video IDs: {len(video_ids)}")

    videos: list[dict] = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        data = _yt_get(
            "videos",
            {
                "part": "snippet,statistics,contentDetails",
                "id": ",".join(batch),
            },
            api_key,
        )
        videos.extend(data.get("items") or [])

    channel_ids = sorted({(v.get("snippet") or {}).get("channelId", "") for v in videos if (v.get("snippet") or {}).get("channelId")})
    print(f"[CHANNELS] Fetching stats for {len(channel_ids)} unique channel(s)")
    channels: dict[str, dict] = {}
    for i in range(0, len(channel_ids), 50):
        batch = channel_ids[i : i + 50]
        data = _yt_get(
            "channels",
            {
                "part": "snippet,statistics",
                "id": ",".join(batch),
            },
            api_key,
        )
        for ch in data.get("items") or []:
            cid = ch.get("id")
            if cid:
                channels[cid] = ch

    min_views_used = min_views
    relaxed = False
    scored = _filter_and_score(videos, channels, now, max_subs=max_subs, min_views=min_views_used)
    if len(scored) < 10 and min_views_used > 1500:
        print(f"[RELAX] Only {len(scored)} matched MIN_VIEWS={min_views_used}; relaxing to 1500 (0 extra API calls)")
        min_views_used = 1500
        relaxed = True
        scored = _filter_and_score(videos, channels, now, max_subs=max_subs, min_views=min_views_used)

    top10 = scored[:10]
    reports_dir = Path("reports")
    reports_dir.mkdir(parents=True, exist_ok=True)

    md_path = reports_dir / "weekly_outliers.md"
    json_path = reports_dir / "weekly_outliers.json"

    md_text = _render_markdown(
        top10,
        run_ts=run_ts,
        days=days,
        max_subs=max_subs,
        min_views_requested=min_views,
        min_views_used=min_views_used,
        relaxed=relaxed,
        search_calls=search_calls,
        total_candidates=len(videos),
        total_matched=len(scored),
    )
    payload = {
        "generated_at_utc": run_ts,
        "days": days,
        "published_after_utc": published_after,
        "max_subs": max_subs,
        "min_views_requested": min_views,
        "min_views_used": min_views_used,
        "threshold_relaxed": relaxed,
        "search_calls": search_calls,
        "queries": queries,
        "total_candidates_scanned": len(videos),
        "total_channels_scanned": len(channels),
        "total_matched": len(scored),
        "top_10": top10,
    }

    md_path.write_text(md_text, encoding="utf-8")
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[SAVED] {md_path} and {json_path} (top={len(top10)}, matched={len(scored)}, candidates={len(videos)})")


if __name__ == "__main__":
    main()
