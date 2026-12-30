---
name: yt-outlier-scout
description: Triggers the free GitHub Actions YouTube Outlier Scout (<1.7K subs) in rudrarajkumar/toon-studio and prints reports/weekly_outliers.md. Use when the user asks to run yt-outlier-scout or find small breakout YouTube animation channels.
---

# YouTube Outlier Scout (`yt-outlier-scout`)

Runs the zero-cost YouTube Data API v3 outlier scout inside GitHub Actions for `rudrarajkumar/toon-studio` without exposing `YOUTUBE_API_KEY`.

## Steps

1. Trigger the workflow (optionally pass `-f days=... -f max_subs=... -f min_views=...`):
   ```bash
   gh workflow run yt_outlier_scout.yml -R rudrarajkumar/toon-studio
   ```
2. Find the latest run ID and wait for completion:
   ```bash
   RUN_ID="$(gh run list -R rudrarajkumar/toon-studio --workflow=yt_outlier_scout.yml --limit 1 --json databaseId -q '.[0].databaseId')"
   gh run watch "$RUN_ID" -R rudrarajkumar/toon-studio --exit-status
   ```
3. Pull the committed report from `main`:
   ```bash
   git pull --ff-only origin main
   ```
4. Print `reports/weekly_outliers.md` verbatim for the user.

## Safety
- Never print, echo, read, or request `YOUTUBE_API_KEY`.
- The workflow only runs read-only YouTube Data API v3 `GET` requests (<= 10 `search.list` calls) and commits `reports/weekly_outliers.md` and `reports/weekly_outliers.json`.
