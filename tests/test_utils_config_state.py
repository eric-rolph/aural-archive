"""Unit tests for utils, config, state journal, presets/manifest, sidecar, extract, and plugins."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from media_harvest import config, download, extract, headers, sidecar, utils
from media_harvest.plugins.base_extractor import BaseExtractor
from media_harvest.plugins.youtube_extractor import YouTubeExtractor
from media_harvest.state import StateManager


# ─────────────────────────────────────────────────────────────────────────────
# utils.py
# ─────────────────────────────────────────────────────────────────────────────


class TestUtils:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Simple Name_1-2.wav", "Simple Name_1-2.wav"),
            ("A:B/C*D?E<F>G|H", "A_B_C_D_E_F_G_H"),
            ("  padded title  ", "padded title"),
        ],
    )
    def test_sanitize_filename(self, raw, expected):
        assert utils.sanitize_filename(raw) == expected

    def test_sanitize_filename_max_length(self):
        long_name = "a" * 200
        assert len(utils.sanitize_filename(long_name)) == 120
        assert len(utils.sanitize_filename(long_name, max_length=25)) == 25

    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (-5, "??:??"),
            (0, "??:??"),
            (5, "0:05"),
            (65, "1:05"),
            (3599, "59:59"),
            (3600, "1:00:00"),
            (3661.9, "1:01:01"),
        ],
    )
    def test_format_duration(self, seconds, expected):
        assert utils.format_duration(seconds) == expected

    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
            ("https://www.youtube.com/watch?v=abc123XYZ&t=42s", "abc123XYZ"),
            ("https://youtu.be/jZO339RO1rY", "jZO339RO1rY"),
            ("https://youtu.be/jZO339RO1rY?si=sharetoken", "jZO339RO1rY"),
            ("https://www.youtube.com/channel/UC123", None),
            ("https://example.com/audio.wav", None),
        ],
    )
    def test_get_video_id(self, url, expected):
        assert utils.get_video_id(url) == expected


# ─────────────────────────────────────────────────────────────────────────────
# config.py
# ─────────────────────────────────────────────────────────────────────────────


class TestConfig:
    def test_project_path_helpers(self, isolated_projects_dir):
        proj = "field-study"
        root = isolated_projects_dir / proj
        assert config.get_project_dir(proj) == root
        assert config.get_project_output_dir(proj) == root / "output"
        assert config.get_project_samples_dir(proj) == root / "samples"
        assert config.get_project_presets_file(proj) == root / "presets.json"
        assert config.get_project_extractions_file(proj) == root / "extractions.json"
        assert config.get_project_manifest_file(proj) == root / "output" / "manifest.json"
        assert config.get_project_transcripts_file(proj) == root / "output" / "transcripts.json"
        assert config.get_project_datasets_dir(proj) == root / "datasets"

    def test_find_executable_env_var_precedence(self, tmp_path, monkeypatch):
        fake_bin = tmp_path / "custom-ffmpeg"
        fake_bin.write_text("", encoding="utf-8")
        monkeypatch.setenv("FFMPEG_PATH", str(fake_bin))
        monkeypatch.setattr(config.shutil, "which", lambda _: "/usr/bin/ffmpeg")

        assert config._find_executable("ffmpeg", "FFMPEG_PATH") == str(fake_bin)

    def test_find_executable_falls_back_to_path_and_known_paths(self, tmp_path, monkeypatch):
        monkeypatch.delenv("FFMPEG_PATH", raising=False)
        monkeypatch.setattr(config.shutil, "which", lambda name: f"/usr/bin/{name}")
        assert config._find_executable("ffmpeg", "FFMPEG_PATH") == "/usr/bin/ffmpeg"

        known = tmp_path / "known_ffmpeg"
        known.write_text("", encoding="utf-8")
        monkeypatch.setattr(config.shutil, "which", lambda _: None)
        assert config._find_executable("ffmpeg", "FFMPEG_PATH", [str(known)]) == str(known)

    def test_get_executables_cache_and_exit_when_missing(self, tmp_path, monkeypatch):
        fake_ffmpeg = tmp_path / "ffmpeg"
        fake_ffmpeg.write_text("", encoding="utf-8")
        monkeypatch.setenv("FFMPEG_PATH", str(fake_ffmpeg))

        first = config.get_ffmpeg()
        monkeypatch.delenv("FFMPEG_PATH", raising=False)
        assert config.get_ffmpeg() == first

        monkeypatch.setattr(config, "_FFMPEG_PATH", None)
        monkeypatch.setattr(config, "_find_executable", lambda *a, **kw: "")
        with pytest.raises(SystemExit) as exc:
            config.get_ffmpeg()
        assert exc.value.code == 1

        with pytest.raises(SystemExit) as exc_probe:
            config.get_ffprobe()
        assert exc_probe.value.code == 1

        with pytest.raises(SystemExit) as exc_yt:
            config.get_yt_dlp()
        assert exc_yt.value.code == 1


# ─────────────────────────────────────────────────────────────────────────────
# state.py (StateManager)
# ─────────────────────────────────────────────────────────────────────────────


class TestStateManager:
    def test_job_lifecycle_and_queries(self, isolated_projects_dir):
        url1 = "https://youtu.be/aaa111"
        url2 = "https://youtu.be/bbb222"
        url3 = "https://youtu.be/ccc333"

        with StateManager("journal-test") as sm:
            assert sm.db_path.exists()
            assert sm.add_job(url1, category="01_field", title="Rain") is True
            assert sm.add_job(url1, category="01_field", title="Rain") is False  # idempotent
            assert sm.add_job(url2, category="01_field", title="Wind") is True
            assert sm.add_job(url3, category="02_archival", title="Radio") is True

            assert sm.get_status(url1) == "pending"
            assert sm.get_status("https://youtu.be/unknown") is None
            assert not sm.is_completed(url1)

            # Complete url1
            sm.start_job(url1, extractor="youtube")
            assert sm.get_status(url1) == "in_progress"
            sm.complete_job(url1, result_file="Rain.wav")
            assert sm.is_completed(url1)
            assert len(sm.get_completed()) == 1

            # Fail url2
            sm.start_job(url2, extractor="youtube")
            sm.fail_job(url2, error="Network timeout")
            assert sm.get_status(url2) == "failed"
            assert sm.get_failed()[0]["error"] == "Network timeout"

            # Leave url3 in_progress (simulates crash)
            sm.start_job(url3, extractor="youtube")

            counts = sm.get_counts()
            assert counts == {"completed": 1, "failed": 1, "in_progress": 1, "total": 3}
            assert len(sm.get_all()) == 3

            # Crash recovery & retry failed
            sm.reset_in_progress()
            assert sm.get_status(url3) == "pending"

            sm.reset_failed()
            assert sm.get_status(url2) == "pending"
            assert sm.get_failed() == []
            assert len(sm.get_pending()) == 2


# ─────────────────────────────────────────────────────────────────────────────
# download.py helpers (presets, manifest, yt_search)
# ─────────────────────────────────────────────────────────────────────────────


class TestDownloadHelpers:
    def test_presets_categories_and_output_dirs(self, sample_project):
        presets = download.load_presets(sample_project)
        assert download.get_category_ids(presets) == ["01_field", "02_archival"]

        presets["categories"]["03_voices"] = {"label": "Voices", "search_terms": []}
        download.ensure_output_dirs(sample_project, presets)
        assert (config.get_project_output_dir(sample_project) / "03_voices").is_dir()

    def test_load_presets_missing_exits(self, isolated_projects_dir):
        with pytest.raises(SystemExit) as exc:
            download.load_presets("nonexistent-project")
        assert exc.value.code == 1

    def test_manifest_roundtrip(self, isolated_projects_dir):
        assert download.load_manifest("fresh-proj") == []
        entries = [{"file": "clip.wav", "source_url": "https://youtu.be/abc", "duration_seconds": 12.5}]
        download.save_manifest("fresh-proj", entries)
        assert download.load_manifest("fresh-proj") == entries

    def test_yt_search_parses_and_filters_duration(self, monkeypatch):
        monkeypatch.setattr(config, "get_yt_dlp", lambda: "/fake/yt-dlp")
        stdout_lines = "\n".join([
            json.dumps({"id": "short1", "title": "Short Clip", "duration": 120, "channel": "Archivist"}),
            "not-valid-json",
            json.dumps({"id": "long1", "title": "Too Long", "duration": 900, "uploader": "LongChan"}),
            json.dumps({"id": "mid1", "title": "Mid Clip", "duration": 300, "webpage_url": "https://youtu.be/mid1"}),
        ])
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **kw: SimpleNamespace(stdout=stdout_lines, stderr="", returncode=0),
        )

        results = download.yt_search("field recording", max_results=5, max_duration=600)
        assert [r["id"] for r in results] == ["short1", "mid1"]
        assert results[0]["url"] == "https://www.youtube.com/watch?v=short1"
        assert results[1]["url"] == "https://youtu.be/mid1"


# ─────────────────────────────────────────────────────────────────────────────
# extract.py, sidecar.py, headers.py, plugins
# ─────────────────────────────────────────────────────────────────────────────


class TestExtractSidecarAndPlugins:
    def test_load_extractions_missing_returns_empty(self, isolated_projects_dir):
        assert extract.load_extractions("no-such-proj") == {}

    def test_extract_clip_invokes_ffmpeg_with_bit_depth_codec(self, tmp_path, monkeypatch):
        captured = {}

        def fake_run(cmd, **kw):
            captured["cmd"] = cmd
            Path(cmd[-1]).write_bytes(b"RIFFfakewav")
            return SimpleNamespace(returncode=0, stderr="")

        monkeypatch.setattr(config, "get_ffmpeg", lambda: "/usr/bin/ffmpeg")
        monkeypatch.setattr(subprocess, "run", fake_run)

        out = tmp_path / "clip.wav"
        ok = extract.extract_clip(tmp_path / "src.wav", 2.5, 7.0, out, sample_rate=48000, bit_depth=24)
        assert ok is True
        assert "-acodec" in captured["cmd"]
        assert captured["cmd"][captured["cmd"].index("-acodec") + 1] == "pcm_s24le"
        assert captured["cmd"][captured["cmd"].index("-ar") + 1] == "48000"
        assert captured["cmd"][captured["cmd"].index("-t") + 1] == "4.500"

    def test_run_extraction_writes_samples_manifest(self, sample_project, monkeypatch):
        src = config.get_project_output_dir(sample_project) / "01_field" / "sample.wav"
        src.write_bytes(b"source-audio")

        def fake_extract_clip(source_path, start, end, output_path, sample_rate=44100, bit_depth=16):
            output_path.write_bytes(b"extracted-wav-bytes")
            return True

        monkeypatch.setattr(extract, "extract_clip", fake_extract_clip)
        extract.run_extraction(sample_project, sample_rate=44100, bit_depth=16)

        manifest_path = config.get_project_samples_dir(sample_project) / "samples_manifest.json"
        assert manifest_path.exists()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert "rain_intro" in manifest
        assert manifest["rain_intro"]["duration"] == 3.5
        assert manifest["rain_intro"]["category"] == "01_highlights"

    def test_generate_sidecar_merges_and_cleans_upstream_info(self, tmp_path):
        media = tmp_path / "recording.wav"
        media.write_bytes(b"wav")
        raw_info = tmp_path / "recording.raw.info.json"
        raw_info.write_text(
            json.dumps({
                "title": "Upstream Title",
                "uploader": "Archive Channel",
                "duration": 42.5,
                "tags": ["field", "nature"],
                "view_count": 1234,
                "webpage_url": "https://youtu.be/xyz",
            }),
            encoding="utf-8",
        )

        sc_path = sidecar.generate_sidecar(
            media,
            {"extractor": "youtube", "sample_rate": 44100, "bit_depth": 16},
            ytdlp_info_path=raw_info,
        )
        assert sc_path == tmp_path / "recording.info.json"
        assert not raw_info.exists()

        data = json.loads(sc_path.read_text(encoding="utf-8"))
        assert data["title"] == "Upstream Title"
        assert data["channel"] == "Archive Channel"
        assert data["source_url"] == "https://youtu.be/xyz"
        assert data["view_count"] == 1234
        assert data["sample_rate"] == 44100

    def test_headers_and_youtube_plugin_matching(self):
        hdrs = headers.get_random_headers()
        assert "User-Agent" in hdrs
        assert "Accept-Language" in hdrs
        assert isinstance(headers.get_random_user_agent(), str)

        assert YouTubeExtractor.can_handle("https://www.youtube.com/watch?v=abc") is True
        assert YouTubeExtractor.can_handle("https://youtu.be/abc") is True
        assert YouTubeExtractor.can_handle("https://www.youtube.com/shorts/abc") is True
        assert YouTubeExtractor.can_handle("https://music.youtube.com/watch?v=abc") is True
        assert YouTubeExtractor.can_handle("https://vimeo.com/12345") is False

        plugin = BaseExtractor.get_plugin("https://youtu.be/abc")
        assert isinstance(plugin, YouTubeExtractor)
        assert BaseExtractor.get_plugin("https://example.org/file.mp3") is None
