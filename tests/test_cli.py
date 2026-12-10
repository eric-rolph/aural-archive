"""CLI parser & command routing tests for media_harvest.__main__."""

import builtins
import json
import sys
import types
from types import SimpleNamespace

import pytest

from media_harvest import __main__ as cli
from media_harvest import __version__, config
from media_harvest.state import StateManager


def _run_cli(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["aural_archive", *argv])
    cli.main()


# ─────────────────────────────────────────────────────────────────────────────
# Parser & routing
# ─────────────────────────────────────────────────────────────────────────────


class TestCLIParserAndRouting:
    def test_version_flag(self, monkeypatch, capsys):
        with pytest.raises(SystemExit) as exc:
            _run_cli(monkeypatch, ["--version"])
        assert exc.value.code == 0
        assert __version__ in capsys.readouterr().out

    def test_no_command_exits_with_help(self, monkeypatch, capsys):
        with pytest.raises(SystemExit) as exc:
            _run_cli(monkeypatch, [])
        assert exc.value.code == 1
        assert "usage:" in capsys.readouterr().out.lower()

    def test_transcribe_defaults(self, monkeypatch):
        captured = {}
        monkeypatch.setattr(cli, "batch_transcribe", lambda **kw: captured.update(kw))

        _run_cli(monkeypatch, ["transcribe", "--project", "voyager"])

        assert captured == {
            "project": "voyager",
            "model_size": "large-v3-turbo",
            "category": None,
            "force": False,
            "backend": "auto",
            "initial_prompt": None,
            "language": None,
            "vad_filter": True,
        }

    def test_transcribe_all_flags(self, monkeypatch):
        captured = {}
        monkeypatch.setattr(cli, "batch_transcribe", lambda **kw: captured.update(kw))

        _run_cli(
            monkeypatch,
            [
                "transcribe",
                "--project", "field-01",
                "--model", "turbo",
                "--backend", "faster-whisper",
                "--prompt", "bioacoustics, cicada",
                "--language", "en",
                "--no-vad",
                "--category", "01_field",
                "--force",
            ],
        )

        assert captured == {
            "project": "field-01",
            "model_size": "turbo",
            "category": "01_field",
            "force": True,
            "backend": "faster-whisper",
            "initial_prompt": "bioacoustics, cicada",
            "language": "en",
            "vad_filter": False,
        }

    def test_transcribe_rejects_invalid_model_or_backend(self, monkeypatch):
        with pytest.raises(SystemExit) as exc1:
            _run_cli(monkeypatch, ["transcribe", "-p", "demo", "--model", "nonexistent"])
        assert exc1.value.code == 2

        with pytest.raises(SystemExit) as exc2:
            _run_cli(monkeypatch, ["transcribe", "-p", "demo", "--backend", "invalid"])
        assert exc2.value.code == 2

    def test_extract_routing(self, monkeypatch):
        captured = {}
        monkeypatch.setattr(cli, "run_extraction", lambda **kw: captured.update(kw))

        _run_cli(monkeypatch, ["extract", "-p", "demo", "--sample-rate", "48000", "--bit-depth", "24"])
        assert captured == {"project": "demo", "sample_rate": 48000, "bit_depth": 24}

    def test_capture_and_legacy_download_routing(self, sample_project, monkeypatch):
        called = []
        monkeypatch.setattr(cli, "mode_url", lambda *args, **kw: called.append(("url", args, kw)))
        monkeypatch.setattr(cli, "mode_batch", lambda *args, **kw: called.append(("batch", args, kw)))

        _run_cli(
            monkeypatch,
            ["capture", "-p", sample_project, "--url", "https://youtu.be/abc", "-c", "01_field", "--dry-run"],
        )
        assert called[-1][0] == "url"
        assert called[-1][1][0] == sample_project
        assert called[-1][1][2] == "https://youtu.be/abc"

        _run_cli(monkeypatch, ["download", "-p", sample_project, "--batch", "--dry-run"])
        assert called[-1][0] == "batch"

    def test_capture_invalid_category_exits(self, sample_project, monkeypatch):
        with pytest.raises(SystemExit) as exc:
            _run_cli(monkeypatch, ["capture", "-p", sample_project, "--batch", "-c", "bad_cat"])
        assert exc.value.code == 1


# ─────────────────────────────────────────────────────────────────────────────
# init, list, status, doctor, journal, view, stats commands
# ─────────────────────────────────────────────────────────────────────────────


class TestCLICommands:
    def test_init_creates_project_structure_and_templates(self, isolated_projects_dir, monkeypatch):
        _run_cli(monkeypatch, ["init", "sonic-study"])

        proj_dir = config.get_project_dir("sonic-study")
        assert proj_dir.is_dir()
        assert config.get_project_output_dir("sonic-study").is_dir()
        assert config.get_project_samples_dir("sonic-study").is_dir()

        presets = json.loads(config.get_project_presets_file("sonic-study").read_text(encoding="utf-8"))
        extractions = json.loads(config.get_project_extractions_file("sonic-study").read_text(encoding="utf-8"))
        assert presets == cli.EXAMPLE_PRESETS
        assert extractions == cli.EXAMPLE_EXTRACTIONS

    def test_init_existing_project_respects_overwrite_prompt(self, isolated_projects_dir, monkeypatch):
        _run_cli(monkeypatch, ["init", "existing-proj"])
        presets_file = config.get_project_presets_file("existing-proj")
        custom = {"categories": {"custom": {"label": "Custom", "search_terms": []}}}
        presets_file.write_text(json.dumps(custom), encoding="utf-8")

        # Decline overwrite -> custom presets preserved
        monkeypatch.setattr(builtins, "input", lambda _: "n")
        _run_cli(monkeypatch, ["init", "existing-proj"])
        assert json.loads(presets_file.read_text(encoding="utf-8")) == custom

        # Confirm overwrite -> template restored
        monkeypatch.setattr(builtins, "input", lambda _: "y")
        _run_cli(monkeypatch, ["init", "existing-proj"])
        assert json.loads(presets_file.read_text(encoding="utf-8")) == cli.EXAMPLE_PRESETS

    def test_list_handles_missing_empty_and_populated_projects_dir(
        self, isolated_projects_dir, monkeypatch, capsys
    ):
        # Missing projects/ dir
        _run_cli(monkeypatch, ["list"])
        assert "No projects found" in capsys.readouterr().out

        # Only hidden / example dirs
        (isolated_projects_dir / "_example_study").mkdir(parents=True)
        (isolated_projects_dir / ".hidden").mkdir(parents=True)
        _run_cli(monkeypatch, ["list"])
        assert "No projects found" in capsys.readouterr().out

        # Real projects with manifests
        p1_manifest = isolated_projects_dir / "alpha" / "output" / "manifest.json"
        p1_manifest.parent.mkdir(parents=True)
        p1_manifest.write_text(json.dumps([{"file": "a.wav"}, {"file": "b.wav"}]), encoding="utf-8")
        (isolated_projects_dir / "beta").mkdir(parents=True)

        _run_cli(monkeypatch, ["list"])
        out = capsys.readouterr().out
        assert "alpha" in out
        assert "2 captures" in out
        assert "beta" in out
        assert "0 captures" in out
        assert "_example_study" not in out
        assert ".hidden" not in out

    def test_status_missing_and_populated_project(self, sample_project, monkeypatch, capsys):
        _run_cli(monkeypatch, ["status", "-p", "does-not-exist"])
        assert "not found" in capsys.readouterr().out

        # Populate audio, manifest, transcripts, and samples
        out_dir = config.get_project_output_dir(sample_project)
        (out_dir / "01_field" / "sample.wav").write_bytes(b"\x00" * 1024)
        config.get_project_manifest_file(sample_project).write_text(
            json.dumps([{"file": "sample.wav", "category": "01_field", "duration_seconds": 15}]),
            encoding="utf-8",
        )
        config.get_project_transcripts_file(sample_project).write_text(
            json.dumps({"01_field/sample.wav": {"text": "Hello", "language": "en", "segment_count": 1}}),
            encoding="utf-8",
        )
        (config.get_project_samples_dir(sample_project) / "clip1.wav").write_bytes(b"\x00" * 512)

        _run_cli(monkeypatch, ["status", "-p", sample_project])
        out = capsys.readouterr().out
        assert sample_project in out
        assert "Field Recordings" in out
        assert "Preservation Started" in out
        assert "Voices Documented" in out

    def test_doctor_all_ready(self, tmp_path, monkeypatch, capsys):
        fake_ffmpeg = tmp_path / "ffmpeg"
        fake_ytdlp = tmp_path / "yt-dlp"
        fake_ffmpeg.write_text("", encoding="utf-8")
        fake_ytdlp.write_text("", encoding="utf-8")

        monkeypatch.setattr(config, "get_ffmpeg", lambda: str(fake_ffmpeg))
        monkeypatch.setattr(config, "get_yt_dlp", lambda: str(fake_ytdlp))
        monkeypatch.setenv("GEMINI_API_KEY", "fake-key")

        fake_torch = types.ModuleType("torch")
        fake_torch.cuda = SimpleNamespace(
            is_available=lambda: True,
            get_device_name=lambda idx: "Mock RTX GPU",
        )
        fake_fw = types.ModuleType("faster_whisper")
        fake_whisper = types.ModuleType("whisper")
        monkeypatch.setitem(sys.modules, "torch", fake_torch)
        monkeypatch.setitem(sys.modules, "faster_whisper", fake_fw)
        monkeypatch.setitem(sys.modules, "whisper", fake_whisper)

        _run_cli(monkeypatch, ["doctor"])
        out = capsys.readouterr().out
        assert "READY" in out
        assert "LINKED" in out
        assert "INSTALLED" in out
        assert "Mock RTX GPU" in out

    def test_doctor_missing_optional_deps(self, monkeypatch, capsys):
        monkeypatch.setattr(config, "get_ffmpeg", lambda: "")
        monkeypatch.setattr(config, "get_yt_dlp", lambda: "")
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: False)

        real_import = builtins.__import__

        def block_ml(name, *args, **kwargs):
            if name in {"torch", "faster_whisper", "whisper"}:
                raise ImportError(f"missing {name}")
            return real_import(name, *args, **kwargs)

        for mod_name in ("torch", "faster_whisper", "whisper"):
            monkeypatch.delitem(sys.modules, mod_name, raising=False)
        monkeypatch.setattr(builtins, "__import__", block_ml)

        _run_cli(monkeypatch, ["doctor"])
        out = capsys.readouterr().out
        assert "MISSING" in out
        assert "OPTIONAL" in out

    def test_journal_and_view_commands(self, sample_project, monkeypatch, capsys):
        # Empty journal
        _run_cli(monkeypatch, ["journal", "-p", sample_project])
        assert "Journal is empty" in capsys.readouterr().out

        # Populate journal and retry failed
        with StateManager(sample_project) as sm:
            sm.add_job("https://youtu.be/fail1", category="01_field", title="Failed Clip")
            sm.start_job("https://youtu.be/fail1", extractor="youtube")
            sm.fail_job("https://youtu.be/fail1", error="403 Forbidden")

        _run_cli(monkeypatch, ["journal", "-p", sample_project])
        assert "Failed Clip" in capsys.readouterr().out

        _run_cli(monkeypatch, ["journal", "-p", sample_project, "--retry-failed"])
        assert "Reset all" in capsys.readouterr().out

        with StateManager(sample_project) as sm:
            assert sm.get_status("https://youtu.be/fail1") == "pending"

        # View transcripts (empty -> populated -> --num 1)
        _run_cli(monkeypatch, ["view", "-p", sample_project])
        assert "No transcripts found" in capsys.readouterr().out

        config.get_project_transcripts_file(sample_project).write_text(
            json.dumps({
                "01_field/sample.wav": {
                    "text": "Recorded rainfall.",
                    "language": "en",
                    "segment_count": 1,
                }
            }),
            encoding="utf-8",
        )
        _run_cli(monkeypatch, ["view", "-p", sample_project])
        assert "01_field/sample.wav" in capsys.readouterr().out

        _run_cli(monkeypatch, ["view", "-p", sample_project, "--num", "1"])
        assert "Recorded rainfall." in capsys.readouterr().out
