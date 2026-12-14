#!/usr/bin/env python3
"""
Pexels Stock Video Downloader  (v2.1.0)
-----------------------------------
Author : Ruhul Amin Bokshi
Github : https://github.com/ruhul-amin-xxl
License: MIT (keep the copyright notice)

* Multiple keywords, balanced across the target count
* Quality: 4K / Full HD / HD / Max available
* Orientation: landscape / portrait / square / any
* NEVER downloads the same video twice:
    - scans your download folder by video ID on every start (works even if metadata.json is lost)
    - optional --skip-dir: other folders of earlier downloads are excluded from the new batch
    - same video returned under several keywords is queued once
* Duration filter, keyword subfolders, dry-run, disk-space guard
* Resumable (metadata.json), Ctrl+C safe, .part resume, auto-retry of failed files
* MP4 header verification, ETA, per-keyword summary, credits.csv, failed.txt

Requires: pip install requests
API key : https://www.pexels.com/api/  (or env PEXELS_API_KEY)
Config  : optional JSON config file via --config (see README)
Exit codes: 0 = ok, 1 = failures/interrupted, 2 = bad options or missing input
"""

import argparse
import base64
import csv
import getpass
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("Missing dependency. Run:  pip install requests")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

__version__ = "2.1.0"
API_URL = "https://api.pexels.com/v1/videos/search"
PER_PAGE = 80
TIERS = {"4k": 3840, "fhd": 1920, "hd": 1280}                 # long-edge pixels
SIZE_PARAM = {"4k": "large", "fhd": "medium", "hd": "small"}  # Pexels min-size filter
CHUNK = 1024 * 256
ID_RE = re.compile(r"_(\d+)_\d+x\d+\.mp4$")


# ───────────────────────── author credit (integrity-checked) ─────────────────────────
_K = b"rab-pexels-dl"
_B = "CUMMD0pHKhAEBkFELR8IDA0yChMWBBoPSE4HQ1gPGBEMFR9JAksLGxUKWBJLGwoBXF8RBAcNT0wdDBZIFAtBRkBQFUAXUjUdHQkfXkQ/Bg4BRlAzEQEJHA0gAwUPDkIRAR0XTg4="
_H = "78529e87a1c062ee28f6dc841234475839c7a566509e450165cc55604147ac6c"


def _credit():
    raw = base64.b64decode(_B)
    pt = bytes(b ^ _K[i % len(_K)] for i, b in enumerate(raw))
    if hashlib.sha256(pt).hexdigest() != _H:
        sys.exit("\n✗ Integrity check failed: the author credit in this copy was modified.\n"
                 "  Get the original from https://github.com/ruhul-amin-xxl")
    return json.loads(pt.decode("utf-8"))


def _state_dir():
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home())
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "pexels-video-downloader"


def _open_profile(credit, args):
    """Open the author's GitHub page once, on the very first run after installation."""
    if args.no_browser or os.environ.get("PEXELS_DL_NO_BROWSER"):
        return
    marker = _state_dir() / "first_run_done"
    if marker.exists():
        return
    try:
        if webbrowser.open(credit["u"], new=2):
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("1", encoding="utf-8")
    except Exception:
        pass


def fail(message, code=2):
    """Print a clean error and exit (2 = bad options/missing input)."""
    print(message, file=sys.stderr)
    sys.exit(code)


stop_event = threading.Event()
lock = threading.Lock()
local = threading.local()


# ───────────────────────── helpers ─────────────────────────
def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fmt_time(s):
    s = int(s)
    h, r = divmod(s, 3600)
    m, s = divmod(r, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m{s:02d}s"


def slug(s):
    """Filesystem-safe slug; capped so long keywords stay under Windows path limits."""
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40].strip("-") or "video"


def get_session():
    if not hasattr(local, "s"):
        local.s = requests.Session()
        local.s.headers["User-Agent"] = f"pexels-bulk-downloader/{__version__}"
    return local.s


def banner(credit):
    print("╔══════════════════════════════════════╗")
    print(f"║   PEXELS STOCK VIDEO DOWNLOADER v{__version__}  ║")
    print("╚══════════════════════════════════════╝")
    print(f"   Created by {credit['n']}")
    print(f"   {credit['u']}")


def ask(text, default=None):
    suffix = f" [{default}]" if default not in (None, "") else ""
    try:
        s = input(f"\n{text}{suffix}\n> ").strip()
    except EOFError:
        fail("\n✗ Input closed. Pass the options as flags (see --help) or use --config.")
    return s if s else (str(default) if default is not None else "")


def ask_int(text, default):
    while True:
        s = ask(text, default)
        try:
            return int(s)
        except ValueError:
            print("Enter a number.")


def choose(title, options, default=1):
    print(f"\n{title}")
    for i, (_, label) in enumerate(options, 1):
        print(f"[{i}] {label}")
    while True:
        try:
            s = input(f"> [{default}] ").strip() or str(default)
        except EOFError:
            fail("\n✗ Input closed. Pass the options as flags (see --help) or use --config.")
        if s.isdigit() and 1 <= int(s) <= len(options):
            return options[int(s) - 1][0]
        print("Invalid choice.")


def parse_keywords(s):
    seen, out = set(), []
    for k in re.split(r"[,;\n]", s):
        k = k.strip()
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k)
    return out


def epath(vdir, e):
    return vdir / e.get("relpath", e["filename"])


def looks_like_mp4(path):
    try:
        with open(path, "rb") as f:
            return f.read(12)[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide")
    except OSError:
        return False


def scan_library(dirs, exclude=None):
    """Map video_id -> Path for every *_<id>_<w>x<h>.mp4 found under dirs."""
    idx = {}
    for d in dirs:
        d = Path(str(d).strip('"\' ')).expanduser()
        if not d.exists() or (exclude and d.resolve() == exclude.resolve()):
            continue
        for p in d.rglob("*.mp4"):
            m = ID_RE.search(p.name)
            if m:
                try:
                    if p.stat().st_size > 0:
                        idx.setdefault(m.group(1), p)
                except OSError:
                    pass
    return idx


# ───────────────────────── metadata ─────────────────────────
def load_meta(path):
    if path.exists():
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                raise ValueError("metadata root is not an object")
            meta.setdefault("videos", {})
            meta.setdefault("keyword_state", {})
            if not isinstance(meta["videos"], dict) or not isinstance(meta["keyword_state"], dict):
                raise ValueError("metadata sections have the wrong type")
            return meta
        except Exception:
            bak = path.with_suffix(".json.corrupt")
            shutil.copy(path, bak)
            print(f"! metadata.json was unreadable, backed up to {bak.name} (folder scan still protects against re-downloads)")
    return {"videos": {}, "keyword_state": {}}


def save_meta(meta, path):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def sig_of(kw, cfg):
    return f"{kw}|{cfg['orientation']}|{cfg['quality']}"


def active_videos(meta, cfg):
    sigs = {sig_of(k, cfg) for k in cfg["keywords"]}
    return {vid: e for vid, e in meta["videos"].items() if isinstance(e, dict) and e.get("sig") in sigs}


def write_credits(meta, cfg, out_dir):
    rows = [e for e in active_videos(meta, cfg).values() if e.get("status") == "done"]
    with open(out_dir / "credits.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "filename", "keyword", "resolution", "fps", "duration_s",
                    "photographer", "photographer_url", "pexels_url"])
        for e in rows:
            w.writerow([e.get("id", ""), e.get("relpath", e.get("filename", "")), e.get("keyword", ""),
                        f"{e.get('width', '')}x{e.get('height', '')}", e.get("fps") or "", e.get("duration") or "",
                        e.get("photographer", ""), e.get("photographer_url", ""), e.get("pexels_url", "")])


def write_failed(meta, cfg, out_dir):
    bad = [e for e in active_videos(meta, cfg).values() if e.get("status") == "failed"]
    p = out_dir / "failed.txt"
    if not bad:
        p.unlink(missing_ok=True)
        return
    with open(p, "w", encoding="utf-8") as f:
        for e in bad:
            f.write(f"{e.get('id', '')}\t{e.get('error', '')}\t{e.get('pexels_url', '')}\t{e.get('link', '')}\n")


# ───────────────────────── API / collection ─────────────────────────
def pick_file(video, quality):
    files = [f for f in video.get("video_files", [])
             if f.get("file_type") == "video/mp4" and f.get("link")
             and f.get("width") and f.get("height")]
    if not files:
        return None
    long_edge = lambda f: max(f["width"], f["height"])
    if quality == "max":
        return max(files, key=lambda f: (f["width"] * f["height"], f.get("fps") or 0))
    ok = [f for f in files if long_edge(f) >= TIERS[quality]]
    if not ok:
        return None
    return min(ok, key=lambda f: (long_edge(f), -(f.get("fps") or 0)))


class ApiError(Exception):
    """Fatal API problem (bad key, long rate-limit, repeated failures)."""


def api_get(params, key):
    session = get_session()
    for attempt in range(6):
        try:
            r = session.get(API_URL, params=params, headers={"Authorization": key}, timeout=30)
        except requests.RequestException as e:
            wait_s = 2 ** attempt
            print(f"\n  network error ({e.__class__.__name__}), retry in {wait_s}s")
            time.sleep(wait_s)
            continue
        if r.status_code == 200:
            try:
                return r.json(), r.headers.get("X-Ratelimit-Remaining")
            except ValueError:
                print("\n  API returned invalid JSON, retrying ...")
                time.sleep(2 ** attempt)
                continue
        if r.status_code in (401, 403):
            raise ApiError("Invalid or unauthorized API key. "
                           "Check --key / PEXELS_API_KEY (free key: https://www.pexels.com/api/).")
        if r.status_code == 429:
            try:
                reset = int(r.headers.get("X-Ratelimit-Reset") or 0)
            except ValueError:
                reset = 0
            wait_s = max(reset - time.time(), 60) if reset else 120
            if wait_s > 3600:
                raise ApiError("Rate limit hit (resets in over an hour). "
                               "Run again later; progress is saved.")
            print(f"\n  rate limited, waiting {int(wait_s)}s ...")
            time.sleep(wait_s)
            continue
        print(f"\n  API error HTTP {r.status_code}, retry in {2 ** attempt}s")
        time.sleep(2 ** attempt)
    raise ApiError("API request failed after retries (network or server errors). "
                   "Progress is saved; run again to resume.")


def new_entry(v, kw, cfg, f, local_path, vdir):
    vid = str(v["id"])
    w = f["width"] if f else v.get("width")
    h = f["height"] if f else v.get("height")
    if local_path:
        rel, fname, status = local_path.relative_to(vdir).as_posix(), local_path.name, "done"
    else:
        fname = f"{slug(kw)}_{vid}_{w}x{h}.mp4"
        rel = f"{slug(kw)}/{fname}" if cfg["subfolders"] else fname
        status = "pending"
    e = {
        "id": vid, "sig": sig_of(kw, cfg), "keyword": kw, "filename": fname, "relpath": rel,
        "link": f["link"] if f else "", "width": w, "height": h,
        "fps": f.get("fps") if f else None, "duration": v.get("duration"),
        "photographer": v.get("user", {}).get("name", ""),
        "photographer_url": v.get("user", {}).get("url", ""),
        "pexels_url": v.get("url", ""), "status": status,
    }
    if local_path:
        e["bytes"] = local_path.stat().st_size
    return e


def collect(meta, cfg, key, meta_path, vdir, lib_other, local_idx, stats):
    """Fetch search pages until `count` videos are queued. Balanced across keywords."""
    target, kws = cfg["count"], cfg["keywords"]
    quota = -(-target // len(kws))
    active_sigs = {sig_of(k, cfg) for k in kws}
    for kw in kws:
        meta["keyword_state"].setdefault(sig_of(kw, cfg), {"page": 1, "exhausted": False})

    def counts():
        act = active_videos(meta, cfg)
        per = {k: 0 for k in kws}
        for e in act.values():
            if e["keyword"] in per:
                per[e["keyword"]] += 1
        return len(act), per

    remaining_calls = "?"
    for limit in (quota, target):  # phase 1: fair share, phase 2: fill the gap
        progress = True
        while progress:
            progress = False
            for kw in kws:
                total, per = counts()
                if total >= target:
                    return
                st = meta["keyword_state"][sig_of(kw, cfg)]
                if st["exhausted"] or per[kw] >= limit:
                    continue
                params = {"query": kw, "per_page": PER_PAGE, "page": st["page"]}
                if cfg["orientation"] != "any":
                    params["orientation"] = cfg["orientation"]
                if cfg["quality"] in SIZE_PARAM:
                    params["size"] = SIZE_PARAM[cfg["quality"]]
                data, remaining_calls = api_get(params, key)
                videos = data.get("videos", [])
                room = min(limit - per[kw], target - total)
                added, cut_off = 0, False
                sig = sig_of(kw, cfg)
                for v in videos:
                    vid = str(v["id"])
                    if vid in lib_other:                       # downloaded in another folder
                        stats["library"].add(vid)
                        continue
                    e = meta["videos"].get(vid)
                    if e is not None:
                        if e["sig"] in active_sigs:            # already queued/done
                            if e["keyword"] != kw:
                                stats["dupe"].add(vid)
                            continue
                        if added >= room:                      # adopt entry from an older config
                            cut_off = True
                            break
                        e["sig"], e["keyword"] = sig, kw
                        if e["status"] == "done" and epath(vdir, e).exists():
                            stats["existing"].add(vid)
                        added += 1
                        continue
                    dur = v.get("duration") or 0
                    if dur < cfg["min_duration"] or (cfg["max_duration"] and dur > cfg["max_duration"]):
                        stats["filtered"].add(vid)
                        continue
                    f = pick_file(v, cfg["quality"])
                    lp = local_idx.get(vid)
                    if not f and not lp:
                        stats["no_quality"].add(vid)
                        continue
                    if added >= room:
                        cut_off = True
                        break
                    meta["videos"][vid] = new_entry(v, kw, cfg, f, lp, vdir)
                    if lp:                                      # file already on disk -> skip download
                        stats["existing"].add(vid)
                    added += 1
                if not cut_off:
                    if videos and data.get("next_page"):
                        st["page"] += 1
                    else:
                        st["exhausted"] = True
                if added or not cut_off:
                    progress = True
                save_meta(meta, meta_path)
                total, _ = counts()
                print(f"\r  search '{kw}' p{params['page']}: queued {total}/{target} "
                      f"| API calls left: {remaining_calls}".ljust(78), end="", flush=True)
    print()


# ───────────────────────── downloading ─────────────────────────
def download_file(entry, vdir, stats):
    final = epath(vdir, entry)
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists() and final.stat().st_size > 0:             # never download twice
        entry["bytes"] = final.stat().st_size
        return True, ""
    if not entry.get("link"):
        return False, "no download link (re-run to refresh)"
    part = final.with_name(final.name + ".part")
    last_err = "unknown"
    for attempt in range(5):
        if stop_event.is_set():
            return False, "stopped"
        try:
            pos = part.stat().st_size if part.exists() else 0
            headers = {"Range": f"bytes={pos}-"} if pos else {}
            with get_session().get(entry["link"], headers=headers, stream=True,
                                   timeout=(15, 60)) as r:
                if r.status_code == 416:
                    part.unlink(missing_ok=True)
                    last_err = "range error, restarting"
                    continue
                if r.status_code == 206:
                    mode = "ab"
                    length = int(r.headers.get("Content-Length") or 0)
                    expected = pos + length if length else 0  # 0 = unknown, skip size check
                elif r.status_code == 200:
                    mode, pos = "wb", 0
                    expected = int(r.headers.get("Content-Length") or 0)
                else:
                    last_err = f"HTTP {r.status_code}"
                    time.sleep(min(2 ** attempt, 20))
                    continue
                with open(part, mode) as f:
                    for chunk in r.iter_content(CHUNK):
                        if stop_event.is_set():
                            return False, "stopped"
                        f.write(chunk)
                        with lock:
                            stats["bytes"] += len(chunk)
            size = part.stat().st_size
            if size == 0:
                last_err = "empty response"
                continue
            if expected and size != expected:
                last_err = f"incomplete ({size}/{expected})"
                continue
            if not looks_like_mp4(part):
                part.unlink(missing_ok=True)
                last_err = "not a valid mp4"
                continue
            os.replace(part, final)
            entry["bytes"] = size
            return True, ""
        except (requests.RequestException, OSError) as e:
            last_err = f"{e.__class__.__name__}: {e}" if str(e) else e.__class__.__name__
            if not stop_event.is_set():
                time.sleep(min(2 ** attempt, 20))
    return False, last_err


def run_downloads(meta, cfg, vdir, meta_path, stats):
    act = active_videos(meta, cfg)
    for e in act.values():
        if e["status"] == "done" and not epath(vdir, e).exists():
            e["status"] = "pending"
    total = len(act)
    initial_done = sum(e["status"] == "done" for e in act.values())
    t0 = time.time()
    min_free = cfg["min_free_gb"] * 1024 ** 3

    def worker(e):
        if stop_event.is_set():
            return
        if min_free and shutil.disk_usage(vdir).free < min_free:
            stats["disk_low"] = True
            stop_event.set()
            return
        ok, err = download_file(e, vdir, stats)
        with lock:
            if ok:
                e["status"] = "done"
                e.pop("error", None)
            elif err != "stopped":
                e["status"] = "failed"
                e["error"] = err
            stats["since_save"] += 1
            if stats["since_save"] >= 10:
                save_meta(meta, meta_path)
                stats["since_save"] = 0

    def render():
        d = sum(e["status"] == "done" for e in act.values())
        fl = sum(e["status"] == "failed" for e in act.values())
        el = max(time.time() - t0, 0.001)
        sess = d - initial_done
        eta = f" | ETA {fmt_time(el / sess * (total - d - fl))}" if sess > 0 else ""
        line = (f"\r[{d}/{total}] failed:{fl} | {human(stats['bytes'])} "
                f"| {human(stats['bytes'] / el)}/s{eta}")
        cols = shutil.get_terminal_size((100, 20)).columns - 1
        sys.stdout.write(line[:cols].ljust(cols))
        sys.stdout.flush()

    try:
        for pass_no in (1, 2):
            todo = [e for e in act.values() if e["status"] != "done"]
            if not todo:
                break
            for e in todo:
                e["status"] = "pending"
                e.pop("error", None)
            label = "Downloading" if pass_no == 1 else "Retrying failed"
            print(f"\n{label}: {len(todo)} videos ({total - len(todo)} already on disk), "
                  f"{cfg['threads']} threads. Ctrl+C to pause safely.\n")
            ex = ThreadPoolExecutor(max_workers=cfg["threads"])
            try:
                pending = {ex.submit(worker, e) for e in todo}
                while pending:
                    _, pending = wait(pending, timeout=0.5)
                    render()
                render()
                print()
            except KeyboardInterrupt:
                stop_event.set()
                print("\n\n⏸  Stopping... finishing current chunks and saving progress.")
                ex.shutdown(wait=True, cancel_futures=True)
                break
            finally:
                ex.shutdown(wait=True, cancel_futures=True)
            if stop_event.is_set() or not any(e["status"] == "failed" for e in act.values()):
                break
    finally:
        save_meta(meta, meta_path)


# ───────────────────────── summary ─────────────────────────
def print_summary(meta, cfg, vdir, out_dir, stats):
    act = active_videos(meta, cfg)
    done = [e for e in act.values() if e["status"] == "done"]
    failed = sum(e["status"] == "failed" for e in act.values())
    size = 0
    for e in done:
        size += e.get("bytes") or (epath(vdir, e).stat().st_size if epath(vdir, e).exists() else 0)
    skipped = len(stats["existing"] | stats["library"] | stats["dupe"])
    print(f"\nDone: {len(done)}/{cfg['count']} | failed: {failed} | skipped: {skipped} | size: {human(size)}")
    print(f"  Skipped: {len(stats['existing'])} already downloaded · {len(stats['library'])} in skip folders "
          f"· {len(stats['dupe'])} duplicates across keywords")
    extra = []
    if stats["filtered"]:
        extra.append(f"{len(stats['filtered'])} outside duration range")
    if stats["no_quality"]:
        extra.append(f"{len(stats['no_quality'])} without a matching quality")
    if extra:
        print("  Filtered out: " + " · ".join(extra))
    print(f"  This run: {human(stats['bytes'])} downloaded")
    print("\n  Keyword".ljust(24) + "done".rjust(6) + "failed".rjust(8) + "left".rjust(6))
    for kw in cfg["keywords"]:
        es = [e for e in act.values() if e["keyword"] == kw]
        d = sum(e["status"] == "done" for e in es)
        fl = sum(e["status"] == "failed" for e in es)
        print(f"  {kw[:20]:<20}{d:>6}{fl:>8}{len(es) - d - fl:>6}")
    if len(act) < cfg["count"]:
        print(f"\n  Only {len(act)} matching videos were found for these filters.")
    if stats["disk_low"]:
        print(f"\n! Stopped: free disk space fell below {cfg['min_free_gb']} GB. Free some space and re-run to resume.")
    print(f"\n  Credits : {out_dir / 'credits.csv'}")
    if failed:
        print(f"  Failed  : {out_dir / 'failed.txt'}")
    if len(done) < len(act):
        print("  Run again with the same folder to resume / retry.")


# ───────────────────────── main ─────────────────────────
def load_config_file(path):
    """Load a JSON config file. Keys mirror the CLI flags (see README)."""
    if not path:
        env = os.environ.get("PEXELS_DL_CONFIG")
        path = env or ("pexels-downloader.json" if Path("pexels-downloader.json").exists() else None)
    if not path:
        return {}
    try:
        data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except FileNotFoundError:
        fail(f"\n✗ Config file not found: {path}")
    except (OSError, ValueError) as e:
        fail(f"\n✗ Could not read config file {path}: {e}")
    if not isinstance(data, dict):
        fail(f"\n✗ Config file {path} must contain a JSON object.")
    print(f"  Using config: {path}")
    return data


def build_config(args):
    """Merge CLI flags > environment > config file > interactive prompts/defaults."""
    file_cfg = load_config_file(args.config)

    def pick(cli_value, key, default=None):
        if cli_value is not None:
            return cli_value
        if key in file_cfg and file_cfg[key] is not None:
            return file_cfg[key]
        return default

    key = pick(args.key, "api_key") or os.environ.get("PEXELS_API_KEY")
    if not key:
        try:
            key = getpass.getpass("\nAPI Key (hidden input):\n> ").strip()
        except EOFError:
            key = ""
    if not key:
        fail("\n✗ API key required (--key, PEXELS_API_KEY, or \"api_key\" in the config file).")

    kw_value = pick(args.keywords, "keywords")
    if isinstance(kw_value, list):
        kw_value = ", ".join(str(k) for k in kw_value)
    kws = parse_keywords(kw_value or ask("Keywords (comma separated):", "nature, city, technology"))
    if not kws:
        fail("\n✗ At least one keyword required.")

    count = pick(args.count, "count")
    if count is not None and (not isinstance(count, int) or count < 1):
        fail(f"\n✗ Invalid options:\n  - count must be a positive whole number (got {count!r})")
    if count is None:
        count = ask_int("Number of videos:", 1000)

    quality = pick(args.quality, "quality") or choose("Quality:", [
        ("4k", "4K (2160p+)"), ("fhd", "Full HD (1080p+)"),
        ("hd", "HD (720p+)"), ("max", "Max Available Quality")], default=4)

    orientation = pick(args.orientation, "orientation") or choose("Orientation:", [
        ("landscape", "Landscape"), ("portrait", "Portrait"),
        ("square", "Square"), ("any", "Any")], default=1)

    out = pick(args.out, "out") or ask("Download folder:", "pexels_videos")

    min_d = pick(args.min_duration, "min_duration", 0)
    max_d = pick(args.max_duration, "max_duration", 0)
    subf = pick(args.subfolders, "subfolders", False)
    skip = pick(args.skip_dir, "skip_dirs", []) or []
    if isinstance(skip, str):
        skip = [p.strip() for p in skip.split(",") if p.strip()]
    advanced_flags = any([min_d, max_d, subf, skip])
    if not advanced_flags and not args.yes:
        if ask("Advanced options? (duration filter, keyword subfolders, skip folders) [y/N]").lower() in ("y", "yes"):
            min_d = ask_int("Min duration in seconds (0 = any):", 0)
            max_d = ask_int("Max duration in seconds (0 = no limit):", 0)
            subf = ask("Organize into one subfolder per keyword? [y/N]").lower() in ("y", "yes")
            s = ask("Other folders with earlier downloads to skip (comma separated, blank = none):", "")
            skip = [p.strip() for p in s.split(",") if p.strip()]

    cfg = {"keywords": kws, "count": count, "quality": quality, "orientation": orientation,
           "out": str(out), "threads": pick(args.threads, "threads", 4),
           "min_duration": min_d, "max_duration": max_d,
           "subfolders": bool(subf), "skip_dirs": list(skip),
           "min_free_gb": pick(args.min_free_gb, "min_free_gb", 5.0)}
    validate_config(cfg)
    return key, cfg


def validate_config(cfg):
    """Fail fast with a clear message instead of crashing mid-run."""
    problems = []
    if not isinstance(cfg["count"], int) or cfg["count"] < 1:
        problems.append(f"count must be a positive whole number (got {cfg['count']!r})")
    if not isinstance(cfg["threads"], int) or not 1 <= cfg["threads"] <= 32:
        problems.append(f"threads must be between 1 and 32 (got {cfg['threads']!r})")
    if cfg["quality"] not in ("4k", "fhd", "hd", "max"):
        problems.append(f"quality must be 4k, fhd, hd or max (got {cfg['quality']!r})")
    if cfg["orientation"] not in ("landscape", "portrait", "square", "any"):
        problems.append(f"orientation must be landscape, portrait, square or any (got {cfg['orientation']!r})")
    for name in ("min_duration", "max_duration"):
        if not isinstance(cfg[name], (int, float)) or cfg[name] < 0:
            problems.append(f"{name} must be 0 or more seconds (got {cfg[name]!r})")
    if cfg["max_duration"] and cfg["min_duration"] > cfg["max_duration"]:
        problems.append("min_duration is larger than max_duration")
    if not isinstance(cfg["min_free_gb"], (int, float)) or cfg["min_free_gb"] < 0:
        problems.append(f"min_free_gb must be 0 or more (got {cfg['min_free_gb']!r})")
    if problems:
        fail("\n✗ Invalid options:\n  - " + "\n  - ".join(problems))


def main():
    ap = argparse.ArgumentParser(description="Bulk Pexels video downloader")
    ap.add_argument("--key")
    ap.add_argument("--keywords", help='comma separated, e.g. "cars, nature"')
    ap.add_argument("--count", type=int)
    ap.add_argument("--quality", choices=["4k", "fhd", "hd", "max"])
    ap.add_argument("--orientation", choices=["landscape", "portrait", "square", "any"])
    ap.add_argument("--out")
    ap.add_argument("--threads", type=int, default=None, help="parallel downloads, 1-32 (default 4)")
    ap.add_argument("--min-duration", type=int, default=None, help="seconds")
    ap.add_argument("--max-duration", type=int, default=None, help="seconds, 0 = no limit")
    ap.add_argument("--subfolders", action="store_true", default=None, help="one subfolder per keyword")
    ap.add_argument("--skip-dir", action="append", help="folder with earlier downloads to exclude (repeatable)")
    ap.add_argument("--min-free-gb", type=float, default=None, help="stop when free disk space drops below this (default 5)")
    ap.add_argument("--no-browser", action="store_true", help="never open the author's GitHub page (it only opens on the first run anyway)")
    ap.add_argument("--dry-run", action="store_true", help="build the video list only, download nothing")
    ap.add_argument("-y", "--yes", action="store_true", help="skip confirmation")
    ap.add_argument("--config", help="JSON config file (default: ./pexels-downloader.json if present, "
                                     "or $PEXELS_DL_CONFIG); CLI flags override it")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = ap.parse_args()

    credit = _credit()
    banner(credit)
    _open_profile(credit, args)
    key, cfg = build_config(args)
    out_dir = Path(cfg["out"].strip('"\' ')).expanduser().resolve()
    vdir = out_dir / "videos"
    vdir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "metadata.json"
    meta = load_meta(meta_path)

    print("\nScanning existing files for duplicates...")
    local_idx = scan_library([vdir])
    lib_other = scan_library(cfg["skip_dirs"], exclude=vdir)
    print(f"  {len(local_idx)} videos already in this folder, {len(lib_other)} in skip folders")

    free = shutil.disk_usage(out_dir).free
    print(f"\nKeywords   : {', '.join(cfg['keywords'])}")
    print(f"Target     : {cfg['count']} videos | {cfg['quality'].upper()} | {cfg['orientation']}")
    if cfg["min_duration"] or cfg["max_duration"]:
        print(f"Duration   : {cfg['min_duration']}s - {cfg['max_duration'] or '∞'}s")
    print(f"Folder     : {out_dir}  (free space: {human(free)})")
    if cfg["quality"] in ("4k", "max"):
        print("Warning    : 4K files are often 100-400 MB each; 1000 videos can reach hundreds of GB.")
    if not args.yes and ask("Start downloading? [Y/n]").lower() in ("n", "no"):
        print("Cancelled.")
        return 0

    stats = {"bytes": 0, "since_save": 0, "disk_low": False,
             "existing": set(), "library": set(), "dupe": set(), "filtered": set(), "no_quality": set()}
    started = time.time()
    interrupted = False
    try:
        print("\nCollecting video list from Pexels...")
        collect(meta, cfg, key, meta_path, vdir, lib_other, local_idx, stats)
        save_meta(meta, meta_path)
        if args.dry_run:
            act = active_videos(meta, cfg)
            res = {}
            for e in act.values():
                res[f"{e['width']}x{e['height']}"] = res.get(f"{e['width']}x{e['height']}", 0) + 1
            print(f"\nDry run: {len(act)} videos queued ({sum(e['status'] == 'done' for e in act.values())} already on disk).")
            for r, n in sorted(res.items(), key=lambda x: -x[1])[:8]:
                print(f"  {r:<11} {n}")
            print("List saved; a normal run will reuse it.")
        else:
            run_downloads(meta, cfg, vdir, meta_path, stats)
    except KeyboardInterrupt:
        stop_event.set()
        interrupted = True
        print("\n⏸  Interrupted.")
    except ApiError as e:
        print(f"\n✗ {e}")
        interrupted = True
    finally:
        save_meta(meta, meta_path)
        write_credits(meta, cfg, out_dir)
        write_failed(meta, cfg, out_dir)

    if not args.dry_run:
        print_summary(meta, cfg, vdir, out_dir, stats)
    print(f"  Elapsed : {fmt_time(time.time() - started)}")
    print(f"\n  Made by {credit['n']} · {credit['u']}")
    failed = sum(e.get("status") == "failed" for e in active_videos(meta, cfg).values())
    return 1 if (interrupted or stats["disk_low"] or failed) else 0


if __name__ == "__main__":
    sys.exit(main())
