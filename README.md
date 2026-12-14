# Pexels Stock Video Downloader

[![Release](https://img.shields.io/github/v/release/ruhul-amin-xxl/pexels-video-downloader)](https://github.com/ruhul-amin-xxl/pexels-video-downloader/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)

A fast, resumable command-line tool that bulk-downloads stock videos from [Pexels](https://www.pexels.com/) by keyword — and **never downloads the same video twice**.

**Created by [Ruhul Amin Bokshi](https://github.com/ruhul-amin-xxl)**

## Features

- Multiple keywords, split evenly across your target (e.g. 1000 videos)
- Quality: 4K / Full HD / HD / **Max Available** (best MP4 per video)
- Orientation: landscape / portrait / square / any
- **Never downloads a video twice** – scans your folder by video ID on every start (works even if `metadata.json` is lost), dedupes across keywords, and can skip folders of earlier downloads (`--skip-dir`)
- Duration filter, optional per-keyword subfolders, dry-run mode
- Resumable (`metadata.json`), safe `Ctrl+C`, `.part` resume, auto-retry of failed files
- MP4 header verification, ETA, free-disk-space guard
- Optional JSON **config file** so you don't retype flags every run
- Final summary: `Done: 1000/1000 | failed: 0 | skipped: N | size: X GB`
- `credits.csv` with photographer and Pexels page for every video, `failed.txt` for anything that didn't make it

## Install

### Option 1 — ready-made app (no Python needed)

Download the latest build from [Releases](https://github.com/ruhul-amin-xxl/pexels-video-downloader/releases):

- **Windows:** `pexels-downloader-windows.exe`
- **Linux:** `pexels-downloader-linux` (`chmod +x` it first)

### Option 2 — run from source

```bash
git clone https://github.com/ruhul-amin-xxl/pexels-video-downloader.git
cd pexels-video-downloader
pip install -r requirements.txt
python pexels_downloader.py
```

Get a free API key at <https://www.pexels.com/api/> (or set the `PEXELS_API_KEY` environment variable).

## Usage

Interactive menu (just answer the prompts):

```bash
python pexels_downloader.py
```

Or with flags:

```bash
python pexels_downloader.py --keywords "cars, nature, city" --count 1000 \
  --quality max --orientation landscape --out pexels_videos --threads 6 -y
```

Portrait clips for Shorts/Reels, 10–60 seconds each, one folder per keyword:

```bash
python pexels_downloader.py --keywords "ocean, forest" --count 200 \
  --quality fhd --orientation portrait --min-duration 10 --max-duration 60 \
  --subfolders -y
```

Preview the list without downloading anything:

```bash
python pexels_downloader.py --keywords "cars" --count 100 --quality 4k --dry-run -y
```

### Config file

Put your usual options in `pexels-downloader.json` next to where you run the tool (or point `--config` / `$PEXELS_DL_CONFIG` at a file). CLI flags override the config file.

```json
{
  "keywords": ["cars", "nature", "city"],
  "count": 1000,
  "quality": "max",
  "orientation": "landscape",
  "out": "pexels_videos",
  "threads": 6,
  "min_duration": 0,
  "max_duration": 0,
  "subfolders": false,
  "skip_dirs": ["D:/old_downloads"],
  "min_free_gb": 5
}
```

> Tip: keep your API key in the `PEXELS_API_KEY` environment variable instead of the config file, especially if you share the folder.

### Flags

| Flag | Description |
|---|---|
| `--keywords` | Comma-separated search terms |
| `--count` | Total videos to download (default 1000) |
| `--quality` | `4k`, `fhd`, `hd`, `max` |
| `--orientation` | `landscape`, `portrait`, `square`, `any` |
| `--out` | Download folder |
| `--threads` | Parallel downloads, 1–32 (default 4) |
| `--min-duration` / `--max-duration` | Duration filter in seconds |
| `--subfolders` | One subfolder per keyword |
| `--skip-dir` | Folder with earlier downloads to exclude (repeatable) |
| `--min-free-gb` | Stop when free disk space drops below this (default 5) |
| `--config` | JSON config file |
| `--dry-run` | Build the video list only |
| `--no-browser` | Never open the author's GitHub page (it only opens on the first run) |
| `-y`, `--yes` | Skip confirmation |
| `--version` | Show version and exit |

Exit codes: `0` = everything ok · `1` = some downloads failed / interrupted / disk guard stopped the run · `2` = bad options or missing input. Handy for scripts and scheduled runs.

The tool always shows the author credit. The author's GitHub profile opens in your browser **only on the first run after installation**; disable that with `--no-browser` or `PEXELS_DL_NO_BROWSER=1`.

## Screenshots

<!-- Add screenshots here, e.g. ![Interactive menu](docs/menu.png) -->

_Coming soon._

## Notes

- Pexels API limits: 200 requests/hour, 20,000/month. The tool needs only ~13–20 requests per 1000 videos.
- 4K files are often 100–400 MB each; 1000 of them can reach hundreds of GB. The `--min-free-gb` guard (default 5 GB) stops the run before your disk fills up.
- Interrupted? Just run the same command again — finished videos are skipped and partial files resume.
- Videos are free to use under the [Pexels license](https://www.pexels.com/license/); crediting the photographers listed in `credits.csv` is appreciated.

## License

MIT © 2026 Ruhul Amin Bokshi – keep the copyright notice in copies and forks.
