# Pexels Stock Video Downloader

A fast, resumable command-line tool that bulk-downloads stock videos from [Pexels](https://www.pexels.com/) by keyword.

**Created by [Ruhul Amin Bokshi](https://github.com/ruhul-amin-xxl)**

## Features

- Multiple keywords, split evenly across your target (e.g. 1000 videos)
- Quality: 4K / Full HD / HD / **Max Available** (best MP4 per video)
- Orientation: landscape / portrait / square / any
- **Never downloads a video twice** – scans your folder by video ID on every start, dedupes across keywords, and can skip folders of earlier downloads (`--skip-dir`)
- Duration filter, optional per-keyword subfolders, dry-run mode
- Resumable (`metadata.json`), safe `Ctrl+C`, `.part` resume, auto-retry of failed files
- MP4 header verification, ETA, free-disk-space guard
- Final summary: `Done: 1000/1000 | failed: 0 | skipped: N | size: X GB`
- `credits.csv` with photographer and Pexels page for every video

## Install

```bash
git clone https://github.com/ruhul-amin-xxl/pexels-video-downloader.git
cd pexels-video-downloader
pip install -r requirements.txt
```

Get a free API key at <https://www.pexels.com/api/> (or set `PEXELS_API_KEY`).

## Usage

Interactive menu:

```bash
python pexels_downloader.py
```

Or with flags:

```bash
python pexels_downloader.py --keywords "cars, nature, city" --count 1000 \
  --quality max --orientation landscape --out pexels_videos --threads 6 -y
```

| Flag | Description |
|---|---|
| `--keywords` | Comma-separated search terms |
| `--count` | Total videos to download (default 1000) |
| `--quality` | `4k`, `fhd`, `hd`, `max` |
| `--orientation` | `landscape`, `portrait`, `square`, `any` |
| `--min-duration` / `--max-duration` | Duration filter in seconds |
| `--subfolders` | One subfolder per keyword |
| `--skip-dir` | Folder with earlier downloads to exclude (repeatable) |
| `--min-free-gb` | Stop when free disk space drops below this (default 5) |
| `--dry-run` | Build the video list only |
| `--no-browser` | Never open the author's GitHub page (it only opens on the first run) |
| `-y` | Skip confirmation |

The tool always shows the author credit. The author's GitHub profile opens in your browser **only on the first run after installation**; disable that with `--no-browser` or `PEXELS_DL_NO_BROWSER=1`.

## Notes

- Pexels API limits: 200 requests/hour, 20,000/month. The tool needs only ~13–20 requests per 1000 videos.
- 4K files are often 100–400 MB each; 1000 of them can reach hundreds of GB.
- Videos are free to use under the [Pexels license](https://www.pexels.com/license/); crediting the photographers listed in `credits.csv` is appreciated.

## License

MIT © 2026 Ruhul Amin Bokshi – keep the copyright notice in copies and forks.
