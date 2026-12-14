"""Unit tests for pexels_downloader.py (v2.1.0).

Run from the repo root:  python3 -m unittest discover -s tests -v
No network access: the Pexels API and downloads are mocked.
"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pexels_downloader as dl  # noqa: E402


def make_cfg(**overrides):
    cfg = {
        "keywords": ["nature"],
        "count": 10,
        "quality": "fhd",
        "orientation": "landscape",
        "out": "pexels_videos",
        "threads": 4,
        "min_duration": 0,
        "max_duration": 0,
        "subfolders": False,
        "skip_dirs": [],
        "min_free_gb": 5.0,
    }
    cfg.update(overrides)
    return cfg


def make_video(vid, duration=30, files=None):
    if files is None:
        files = [
            {"file_type": "video/mp4", "link": f"https://example.test/{vid}-hd.mp4",
             "width": 1280, "height": 720, "fps": 25},
            {"file_type": "video/mp4", "link": f"https://example.test/{vid}-fhd.mp4",
             "width": 1920, "height": 1080, "fps": 30},
            {"file_type": "video/mp4", "link": f"https://example.test/{vid}-4k.mp4",
             "width": 3840, "height": 2160, "fps": 30},
        ]
    return {
        "id": vid,
        "duration": duration,
        "width": 3840,
        "height": 2160,
        "url": f"https://www.pexels.com/video/{vid}/",
        "user": {"name": "Test Photographer", "url": "https://www.pexels.com/@test"},
        "video_files": files,
    }


class TestHuman(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(dl.human(0), "0 B")
        self.assertEqual(dl.human(512), "512 B")
        self.assertEqual(dl.human(1023), "1023 B")

    def test_kilobytes_and_up(self):
        self.assertEqual(dl.human(1024), "1.0 KB")
        self.assertEqual(dl.human(1536), "1.5 KB")
        self.assertEqual(dl.human(1024 ** 2), "1.0 MB")
        self.assertEqual(dl.human(5 * 1024 ** 3), "5.0 GB")

    def test_caps_at_terabytes(self):
        self.assertEqual(dl.human(2048 * 1024 ** 4), "2048.0 TB")


class TestFmtTime(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(dl.fmt_time(0), "0m00s")
        self.assertEqual(dl.fmt_time(45), "0m45s")

    def test_minutes(self):
        self.assertEqual(dl.fmt_time(90), "1m30s")
        self.assertEqual(dl.fmt_time(3599), "59m59s")

    def test_hours(self):
        self.assertEqual(dl.fmt_time(3600), "1h00m")
        self.assertEqual(dl.fmt_time(3661), "1h01m")
        self.assertEqual(dl.fmt_time(7325), "2h02m")

    def test_float_truncated(self):
        self.assertEqual(dl.fmt_time(61.9), "1m01s")


class TestSlug(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(dl.slug("Nature"), "nature")
        self.assertEqual(dl.slug("New York City"), "new-york-city")

    def test_punctuation_and_spaces(self):
        self.assertEqual(dl.slug("  cars & bikes!! "), "cars-bikes")
        self.assertEqual(dl.slug("a/b\\c:d"), "a-b-c-d")

    def test_empty_falls_back(self):
        self.assertEqual(dl.slug(""), "video")
        self.assertEqual(dl.slug("!!!"), "video")
        self.assertEqual(dl.slug("🎬🎬"), "video")

    def test_capped_at_40_chars(self):
        s = dl.slug("a" * 100)
        self.assertEqual(len(s), 40)

    def test_cap_does_not_leave_trailing_dash(self):
        # 39 letters + separator lands exactly on the cap boundary.
        s = dl.slug("a" * 39 + " " + "b" * 20)
        self.assertFalse(s.endswith("-"))
        self.assertLessEqual(len(s), 40)

    def test_non_ascii_letters_become_separators(self):
        self.assertEqual(dl.slug("café"), "caf")


class TestParseKeywords(unittest.TestCase):
    def test_comma_separated(self):
        self.assertEqual(dl.parse_keywords("nature, city"), ["nature", "city"])

    def test_semicolons_and_newlines(self):
        self.assertEqual(dl.parse_keywords("a;b\nc"), ["a", "b", "c"])

    def test_dedupes_case_insensitively_keeping_first(self):
        self.assertEqual(dl.parse_keywords("Nature, nature, NATURE"), ["Nature"])

    def test_ignores_blanks(self):
        self.assertEqual(dl.parse_keywords(" , ,"), [])
        self.assertEqual(dl.parse_keywords(""), [])

    def test_strips_whitespace(self):
        self.assertEqual(dl.parse_keywords("  ocean  ,  sky "), ["ocean", "sky"])


class TestValidateConfig(unittest.TestCase):
    def assert_invalid(self, cfg):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                dl.validate_config(cfg)
        self.assertEqual(ctx.exception.code, 2)

    def test_valid_config_passes(self):
        dl.validate_config(make_cfg())  # no exception

    def test_count_must_be_positive_int(self):
        self.assert_invalid(make_cfg(count=0))
        self.assert_invalid(make_cfg(count=-5))
        self.assert_invalid(make_cfg(count="10"))
        self.assert_invalid(make_cfg(count=2.5))

    def test_threads_range(self):
        self.assert_invalid(make_cfg(threads=0))
        self.assert_invalid(make_cfg(threads=33))
        dl.validate_config(make_cfg(threads=1))
        dl.validate_config(make_cfg(threads=32))

    def test_quality_and_orientation_choices(self):
        self.assert_invalid(make_cfg(quality="8k"))
        self.assert_invalid(make_cfg(orientation="diagonal"))
        for q in ("4k", "fhd", "hd", "max"):
            dl.validate_config(make_cfg(quality=q))
        for o in ("landscape", "portrait", "square", "any"):
            dl.validate_config(make_cfg(orientation=o))

    def test_durations(self):
        self.assert_invalid(make_cfg(min_duration=-1))
        self.assert_invalid(make_cfg(max_duration=-1))
        self.assert_invalid(make_cfg(min_duration=60, max_duration=30))
        dl.validate_config(make_cfg(min_duration=30, max_duration=30))
        dl.validate_config(make_cfg(min_duration=30, max_duration=0))  # 0 = no limit

    def test_min_free_gb(self):
        self.assert_invalid(make_cfg(min_free_gb=-0.5))
        dl.validate_config(make_cfg(min_free_gb=0))


class TestLoadConfigFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_loads_json_object(self):
        p = self.dir / "cfg.json"
        p.write_text(json.dumps({"count": 5, "quality": "hd"}), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(dl.load_config_file(str(p)), {"count": 5, "quality": "hd"})

    def test_missing_file_exits_2(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                dl.load_config_file(str(self.dir / "nope.json"))
        self.assertEqual(ctx.exception.code, 2)

    def test_invalid_json_exits_2(self):
        p = self.dir / "bad.json"
        p.write_text("{not json", encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                dl.load_config_file(str(p))
        self.assertEqual(ctx.exception.code, 2)

    def test_non_object_json_exits_2(self):
        p = self.dir / "list.json"
        p.write_text("[1, 2, 3]", encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                dl.load_config_file(str(p))
        self.assertEqual(ctx.exception.code, 2)

    def test_env_var_path_used(self):
        p = self.dir / "env.json"
        p.write_text(json.dumps({"count": 7}), encoding="utf-8")
        with mock.patch.dict("os.environ", {"PEXELS_DL_CONFIG": str(p)}):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(dl.load_config_file(None), {"count": 7})

    def test_no_config_returns_empty(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with mock.patch.object(dl.Path, "exists", return_value=False):
                self.assertEqual(dl.load_config_file(None), {})


class TestPickFile(unittest.TestCase):
    def test_picks_smallest_file_meeting_tier(self):
        v = make_video(1)
        self.assertEqual(dl.pick_file(v, "hd")["width"], 1280)
        self.assertEqual(dl.pick_file(v, "fhd")["width"], 1920)
        self.assertEqual(dl.pick_file(v, "4k")["width"], 3840)

    def test_max_picks_largest(self):
        self.assertEqual(dl.pick_file(make_video(1), "max")["width"], 3840)

    def test_returns_none_when_tier_unavailable(self):
        v = make_video(1, files=[
            {"file_type": "video/mp4", "link": "x", "width": 1280, "height": 720, "fps": 25},
        ])
        self.assertIsNone(dl.pick_file(v, "4k"))

    def test_ignores_non_mp4_and_incomplete_files(self):
        v = make_video(1, files=[
            {"file_type": "video/webm", "link": "x", "width": 3840, "height": 2160},
            {"file_type": "video/mp4", "link": "", "width": 3840, "height": 2160},
            {"file_type": "video/mp4", "link": "x", "width": None, "height": 2160},
            {"file_type": "video/mp4", "link": "ok", "width": 1920, "height": 1080, "fps": 30},
        ])
        self.assertEqual(dl.pick_file(v, "max")["link"], "ok")

    def test_portrait_uses_long_edge(self):
        v = make_video(1, files=[
            {"file_type": "video/mp4", "link": "p", "width": 1080, "height": 1920, "fps": 30},
        ])
        self.assertEqual(dl.pick_file(v, "fhd")["link"], "p")
        self.assertIsNone(dl.pick_file(v, "4k"))

    def test_prefers_higher_fps_within_same_size(self):
        v = make_video(1, files=[
            {"file_type": "video/mp4", "link": "slow", "width": 1920, "height": 1080, "fps": 24},
            {"file_type": "video/mp4", "link": "fast", "width": 1920, "height": 1080, "fps": 60},
        ])
        self.assertEqual(dl.pick_file(v, "fhd")["link"], "fast")

    def test_no_files(self):
        self.assertIsNone(dl.pick_file({"video_files": []}, "max"))
        self.assertIsNone(dl.pick_file({}, "max"))


class TestNewEntry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vdir = Path(self.tmp.name)

    def test_pending_entry_filename_and_relpath(self):
        v = make_video(123)
        f = dl.pick_file(v, "fhd")
        e = dl.new_entry(v, "New York", make_cfg(), f, None, self.vdir)
        self.assertEqual(e["filename"], "new-york_123_1920x1080.mp4")
        self.assertEqual(e["relpath"], "new-york_123_1920x1080.mp4")
        self.assertEqual(e["status"], "pending")
        self.assertEqual(e["id"], "123")
        self.assertEqual(e["photographer"], "Test Photographer")

    def test_subfolders_relpath(self):
        v = make_video(123)
        f = dl.pick_file(v, "fhd")
        e = dl.new_entry(v, "New York", make_cfg(subfolders=True), f, None, self.vdir)
        self.assertEqual(e["relpath"], "new-york/new-york_123_1920x1080.mp4")

    def test_existing_local_file_marked_done(self):
        local = self.vdir / "nature_123_1920x1080.mp4"
        local.write_bytes(b"x" * 100)
        v = make_video(123)
        e = dl.new_entry(v, "nature", make_cfg(), dl.pick_file(v, "fhd"), local, self.vdir)
        self.assertEqual(e["status"], "done")
        self.assertEqual(e["bytes"], 100)
        self.assertEqual(e["relpath"], "nature_123_1920x1080.mp4")

    def test_filename_matches_scan_regex(self):
        v = make_video(987654)
        e = dl.new_entry(v, "ocean waves", make_cfg(), dl.pick_file(v, "hd"), None, self.vdir)
        m = dl.ID_RE.search(e["filename"])
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), "987654")


class TestScanLibrary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _touch(self, rel, size=10):
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
        return p

    def test_finds_videos_by_id_recursively(self):
        self._touch("nature_111_1920x1080.mp4")
        self._touch("city/city_222_1280x720.mp4")
        idx = dl.scan_library([self.dir])
        self.assertEqual(set(idx), {"111", "222"})

    def test_ignores_non_matching_and_empty_files(self):
        self._touch("random.mp4")
        self._touch("nature_333_1920x1080.mp4", size=0)   # empty -> ignored
        self._touch("nature_444_1920x1080.mp4.part")      # partial -> ignored
        self.assertEqual(dl.scan_library([self.dir]), {})

    def test_missing_dir_skipped(self):
        self.assertEqual(dl.scan_library([self.dir / "does-not-exist"]), {})

    def test_exclude_dir(self):
        self._touch("nature_111_1920x1080.mp4")
        self.assertEqual(dl.scan_library([self.dir], exclude=self.dir), {})

    def test_first_path_wins_for_duplicate_id(self):
        a = self._touch("a_111_1920x1080.mp4")
        self._touch("sub/b_111_1280x720.mp4")
        idx = dl.scan_library([self.dir])
        self.assertIn(idx["111"], {a, self.dir / "sub/b_111_1280x720.mp4"})
        self.assertEqual(len(idx), 1)


class TestMetadata(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.meta_path = self.dir / "metadata.json"

    def test_missing_file_gives_fresh_meta(self):
        self.assertEqual(dl.load_meta(self.meta_path),
                         {"videos": {}, "keyword_state": {}})

    def test_round_trip(self):
        meta = {"videos": {"1": {"id": "1"}}, "keyword_state": {"k": {"page": 2}}}
        dl.save_meta(meta, self.meta_path)
        self.assertEqual(dl.load_meta(self.meta_path), meta)
        self.assertFalse(self.meta_path.with_suffix(".json.tmp").exists())

    def test_missing_sections_defaulted(self):
        self.meta_path.write_text(json.dumps({"videos": {}}), encoding="utf-8")
        meta = dl.load_meta(self.meta_path)
        self.assertEqual(meta["keyword_state"], {})

    def test_corrupt_file_backed_up_and_reset(self):
        self.meta_path.write_text("{broken", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            meta = dl.load_meta(self.meta_path)
        self.assertEqual(meta, {"videos": {}, "keyword_state": {}})
        self.assertTrue(self.meta_path.with_suffix(".json.corrupt").exists())

    def test_wrong_shape_backed_up_and_reset(self):
        for payload in ('[1,2]', '{"videos": [1]}', '{"keyword_state": "x"}'):
            self.meta_path.write_text(payload, encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                meta = dl.load_meta(self.meta_path)
            self.assertEqual(meta, {"videos": {}, "keyword_state": {}}, payload)


class TestActiveVideos(unittest.TestCase):
    def test_filters_by_signature(self):
        cfg = make_cfg(keywords=["nature", "city"])
        meta = {"videos": {
            "1": {"sig": dl.sig_of("nature", cfg), "keyword": "nature"},
            "2": {"sig": dl.sig_of("city", cfg), "keyword": "city"},
            "3": {"sig": "ocean|landscape|fhd", "keyword": "ocean"},
            "4": "not-a-dict",
        }}
        self.assertEqual(set(dl.active_videos(meta, cfg)), {"1", "2"})

    def test_sig_format(self):
        cfg = make_cfg(orientation="portrait", quality="hd")
        self.assertEqual(dl.sig_of("sky", cfg), "sky|portrait|hd")


class TestLooksLikeMp4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_valid_ftyp_header(self):
        p = self.dir / "a.mp4"
        p.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)
        self.assertTrue(dl.looks_like_mp4(p))

    def test_html_error_page_rejected(self):
        p = self.dir / "a.mp4"
        p.write_bytes(b"<!DOCTYPE html><html>404</html>")
        self.assertFalse(dl.looks_like_mp4(p))

    def test_missing_file(self):
        self.assertFalse(dl.looks_like_mp4(self.dir / "nope.mp4"))

    def test_empty_file(self):
        p = self.dir / "a.mp4"
        p.write_bytes(b"")
        self.assertFalse(dl.looks_like_mp4(p))


class TestCreditsAndFailed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.cfg = make_cfg()
        sig = dl.sig_of("nature", self.cfg)
        self.meta = {"videos": {
            "1": {"id": "1", "sig": sig, "keyword": "nature", "status": "done",
                  "filename": "nature_1_1920x1080.mp4", "relpath": "nature_1_1920x1080.mp4",
                  "width": 1920, "height": 1080, "fps": 30, "duration": 12,
                  "photographer": "Ann", "photographer_url": "u1", "pexels_url": "p1"},
            "2": {"id": "2", "sig": sig, "keyword": "nature", "status": "failed",
                  "error": "HTTP 500", "pexels_url": "p2", "link": "l2"},
            "3": {"id": "3", "sig": "other|landscape|fhd", "keyword": "other",
                  "status": "done", "filename": "x.mp4"},
        }, "keyword_state": {}}

    def test_write_credits_only_done_active(self):
        dl.write_credits(self.meta, self.cfg, self.dir)
        text = (self.dir / "credits.csv").read_text(encoding="utf-8-sig")
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 2)  # header + one done video
        self.assertIn("Ann", lines[1])
        self.assertIn("1920x1080", lines[1])

    def test_write_failed(self):
        dl.write_failed(self.meta, self.cfg, self.dir)
        text = (self.dir / "failed.txt").read_text(encoding="utf-8")
        self.assertIn("2\tHTTP 500\tp2\tl2", text)

    def test_write_failed_removes_file_when_none_failed(self):
        (self.dir / "failed.txt").write_text("stale", encoding="utf-8")
        self.meta["videos"]["2"]["status"] = "done"
        dl.write_failed(self.meta, self.cfg, self.dir)
        self.assertFalse((self.dir / "failed.txt").exists())


class TestCollectDedupe(unittest.TestCase):
    """collect() with api_get mocked out — verifies the triple-dedupe."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vdir = Path(self.tmp.name) / "videos"
        self.vdir.mkdir()
        self.meta_path = Path(self.tmp.name) / "metadata.json"

    def run_collect(self, cfg, pages, lib_other=None, local_idx=None, meta=None):
        """pages: dict query -> list of video dicts returned on page 1."""
        meta = meta or {"videos": {}, "keyword_state": {}}
        stats = {"bytes": 0, "since_save": 0, "disk_low": False,
                 "existing": set(), "library": set(), "dupe": set(),
                 "filtered": set(), "no_quality": set()}

        def fake_api_get(params, key):
            return {"videos": pages.get(params["query"], [])}, "99"

        with mock.patch.object(dl, "api_get", side_effect=fake_api_get):
            with redirect_stdout(io.StringIO()):
                dl.collect(meta, cfg, "key", self.meta_path, self.vdir,
                           lib_other or {}, local_idx or {}, stats)
        return meta, stats

    def test_queues_up_to_count(self):
        cfg = make_cfg(count=2)
        meta, _ = self.run_collect(cfg, {"nature": [make_video(1), make_video(2), make_video(3)]})
        self.assertEqual(set(meta["videos"]), {"1", "2"})

    def test_same_video_under_two_keywords_queued_once(self):
        cfg = make_cfg(keywords=["nature", "city"], count=10)
        pages = {"nature": [make_video(1), make_video(2)],
                 "city": [make_video(2), make_video(3)]}
        meta, stats = self.run_collect(cfg, pages)
        self.assertEqual(set(meta["videos"]), {"1", "2", "3"})
        self.assertIn("2", stats["dupe"])

    def test_video_in_skip_library_excluded(self):
        cfg = make_cfg(count=10)
        meta, stats = self.run_collect(
            cfg, {"nature": [make_video(1), make_video(2)]},
            lib_other={"1": Path("/elsewhere/nature_1_1920x1080.mp4")})
        self.assertEqual(set(meta["videos"]), {"2"})
        self.assertIn("1", stats["library"])

    def test_local_file_marked_done_not_redownloaded(self):
        local = self.vdir / "nature_1_1920x1080.mp4"
        local.write_bytes(b"x" * 50)
        cfg = make_cfg(count=10)
        meta, stats = self.run_collect(
            cfg, {"nature": [make_video(1)]}, local_idx={"1": local})
        self.assertEqual(meta["videos"]["1"]["status"], "done")
        self.assertIn("1", stats["existing"])

    def test_duration_filter(self):
        cfg = make_cfg(count=10, min_duration=10, max_duration=60)
        meta, stats = self.run_collect(cfg, {"nature": [
            make_video(1, duration=5),     # too short
            make_video(2, duration=30),    # ok
            make_video(3, duration=90),    # too long
        ]})
        self.assertEqual(set(meta["videos"]), {"2"})
        self.assertEqual(stats["filtered"], {"1", "3"})

    def test_no_matching_quality_filtered(self):
        cfg = make_cfg(count=10, quality="4k")
        low = make_video(1, files=[
            {"file_type": "video/mp4", "link": "x", "width": 1280, "height": 720, "fps": 25}])
        meta, stats = self.run_collect(cfg, {"nature": [low]})
        self.assertEqual(meta["videos"], {})
        self.assertIn("1", stats["no_quality"])

    def test_balanced_across_keywords(self):
        cfg = make_cfg(keywords=["nature", "city"], count=4)
        pages = {"nature": [make_video(i) for i in (1, 2, 3, 4)],
                 "city": [make_video(i) for i in (5, 6, 7, 8)]}
        meta, _ = self.run_collect(cfg, pages)
        per = {}
        for e in meta["videos"].values():
            per[e["keyword"]] = per.get(e["keyword"], 0) + 1
        self.assertEqual(per, {"nature": 2, "city": 2})


class TestDownloadFileGuards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vdir = Path(self.tmp.name)
        dl.stop_event.clear()
        self.addCleanup(dl.stop_event.clear)

    def test_existing_file_never_redownloaded(self):
        final = self.vdir / "nature_1_1920x1080.mp4"
        final.write_bytes(b"x" * 123)
        entry = {"filename": final.name, "relpath": final.name, "link": "https://x.test/v.mp4"}
        with mock.patch.object(dl, "get_session") as gs:
            ok, err = dl.download_file(entry, self.vdir, {"bytes": 0})
        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertEqual(entry["bytes"], 123)
        gs.assert_not_called()

    def test_no_link_fails_cleanly(self):
        entry = {"filename": "nature_1_1920x1080.mp4", "link": ""}
        ok, err = dl.download_file(entry, self.vdir, {"bytes": 0})
        self.assertFalse(ok)
        self.assertIn("no download link", err)


class TestApiGet(unittest.TestCase):
    def fake_response(self, status, payload=None, headers=None):
        r = mock.Mock()
        r.status_code = status
        r.headers = headers or {}
        r.json = mock.Mock(return_value=payload)
        return r

    def test_success_returns_json_and_remaining(self):
        session = mock.Mock()
        session.get.return_value = self.fake_response(
            200, {"videos": []}, {"X-Ratelimit-Remaining": "42"})
        with mock.patch.object(dl, "get_session", return_value=session):
            data, remaining = dl.api_get({"query": "x"}, "key")
        self.assertEqual(data, {"videos": []})
        self.assertEqual(remaining, "42")

    def test_bad_key_raises_api_error(self):
        for status in (401, 403):
            session = mock.Mock()
            session.get.return_value = self.fake_response(status)
            with mock.patch.object(dl, "get_session", return_value=session):
                with self.assertRaises(dl.ApiError):
                    dl.api_get({"query": "x"}, "bad-key")


class TestEpath(unittest.TestCase):
    def test_uses_relpath_when_present(self):
        vdir = Path("/tmp/videos")
        self.assertEqual(dl.epath(vdir, {"relpath": "nature/a.mp4", "filename": "a.mp4"}),
                         vdir / "nature/a.mp4")

    def test_falls_back_to_filename(self):
        vdir = Path("/tmp/videos")
        self.assertEqual(dl.epath(vdir, {"filename": "a.mp4"}), vdir / "a.mp4")


if __name__ == "__main__":
    unittest.main()
