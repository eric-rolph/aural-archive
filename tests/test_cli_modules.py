"""Targeted unit tests for extracted CLI modules in media_harvest/."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from media_harvest import __main__ as cli
from media_harvest import cli_commands, cli_parser, cli_reporting, cli_templates, config


# ─────────────────────────────────────────────────────────────────────────────
# cli_templates
# ─────────────────────────────────────────────────────────────────────────────


class TestCLITemplates:
    def test_discover_plugins_loads_extractors_and_handles_missing_dir(self, tmp_path):
        plugins = cli_templates.discover_plugins()
        assert len(plugins) >= 1
        assert all(hasattr(p, "extract") for p in plugins)

        missing = tmp_path / "no_plugins_here"
        assert cli_templates.discover_plugins(plugins_dir=missing) == []

    def test_templates_have_expected_schema(self):
        assert "categories" in cli_templates.EXAMPLE_PRESETS
        assert len(cli_templates.EXAMPLE_PRESETS["categories"]) >= 2
        assert len(cli_templates.EXAMPLE_EXTRACTIONS) >= 1
        assert "AURAL" in cli_templates.SPLASH or "SONIC ARCHIVAL" in cli_templates.SPLASH


# ─────────────────────────────────────────────────────────────────────────────
# cli_parser
# ─────────────────────────────────────────────────────────────────────────────


class TestCLIParser:
    def _dummy_handlers(self):
        return {
            name: (lambda args, _n=name: _n)
            for name in (
                "init",
                "download",
                "transcribe",
                "extract",
                "status",
                "journal",
                "view",
                "stats",
                "doctor",
                "list",
                "dataset",
            )
        }

    def test_build_parser_parses_dataset_and_view_flags(self):
        parser = cli_parser.build_parser(self._dummy_handlers(), version="9.9.9")

        ds_args = parser.parse_args(
            ["dataset", "-p", "proj", "-t", "speaker1", "-c", "01_field", "--model", "small", "--audit-only"]
        )
        assert ds_args.command == "dataset"
        assert ds_args.target == "speaker1"
        assert ds_args.category == "01_field"
        assert ds_args.model == "small"
        assert ds_args.audit_only is True

        view_args = parser.parse_args(["view", "-p", "proj", "-f", "01_field/a.wav", "--meta"])
        assert view_args.command == "view"
        assert view_args.file == "01_field/a.wav"
        assert view_args.meta is True

    def test_capture_requires_mode_and_validates_output_format(self):
        parser = cli_parser.build_parser(self._dummy_handlers())

        with pytest.raises(SystemExit) as exc1:
            parser.parse_args(["capture", "-p", "proj"])
        assert exc1.value.code == 2

        with pytest.raises(SystemExit) as exc2:
            parser.parse_args(["capture", "-p", "proj", "--search", "--output-format", "ogg"])
        assert exc2.value.code == 2

        args = parser.parse_args(["capture", "-p", "proj", "--search", "--output-format", "flac"])
        assert args.output_format == "flac"
        assert args.search is True


# ─────────────────────────────────────────────────────────────────────────────
# cli_commands
# ─────────────────────────────────────────────────────────────────────────────


class TestCLICommandsHelpers:
    def test_validate_category(self):
        assert cli_commands.validate_category(None, ["01_field"]) is True
        assert cli_commands.validate_category("01_field", ["01_field", "02_archival"]) is True
        assert cli_commands.validate_category("unknown", ["01_field"]) is False

    def test_initialize_project_with_custom_prompt(self, isolated_projects_dir):
        assert cli_commands.initialize_project("p1") is True
        assert config.get_project_presets_file("p1").exists()
        assert config.get_project_extractions_file("p1").exists()

        # Re-initializing with declined prompt returns False
        assert cli_commands.initialize_project("p1", overwrite_prompt=lambda _: "n") is False
        assert cli_commands.initialize_project("p1", overwrite_prompt=lambda _: "y") is True

    def test_cmd_dataset_routes_prepare_and_audit(self, monkeypatch):
        calls = []
        monkeypatch.setattr(cli, "prepare_target", lambda *a, **kw: calls.append(("prepare", a, kw)))
        monkeypatch.setattr(cli, "audit_dataset", lambda *a, **kw: calls.append(("audit", a, kw)))

        monkeypatch.setattr(sys, "argv", ["aural_archive", "dataset", "-p", "demo", "-t", "alice", "-c", "01_field"])
        cli.main()
        assert calls[-1] == ("prepare", ("demo", "alice"), {"category": "01_field", "model_size": "medium"})

        monkeypatch.setattr(sys, "argv", ["aural_archive", "dataset", "-p", "demo", "-t", "alice", "--audit-only", "--model", "base"])
        cli.main()
        assert calls[-1] == ("audit", ("demo", "alice"), {"model_size": "base"})

    def test_cmd_download_search_routing(self, sample_project, monkeypatch):
        called = []
        monkeypatch.setattr(cli, "mode_search", lambda *a, **kw: called.append((a, kw)))
        monkeypatch.setattr(
            sys,
            "argv",
            ["aural_archive", "capture", "-p", sample_project, "--search", "--max-results", "3", "--dry-run"],
        )
        cli.main()
        assert len(called) == 1
        assert called[0][0][0] == sample_project
        assert called[0][0][3] == 3
        assert called[0][0][7] is True


# ─────────────────────────────────────────────────────────────────────────────
# cli_reporting
# ─────────────────────────────────────────────────────────────────────────────


class TestCLIReportingHelpers:
    @pytest.mark.parametrize(
        ("duration", "expected"),
        [
            (0, "Novice Archivist"),
            (3600, "Novice Archivist"),
            (3601, "Sonic Researcher"),
            (36001, "Master Preserver"),
            (360001, "Guardian of Sound"),
        ],
    )
    def test_classify_archival_level(self, duration, expected):
        assert cli_reporting.classify_archival_level(duration) == expected

    def test_compute_archival_milestones(self, tmp_path: Path):
        small_ex = tmp_path / "small.json"
        small_ex.write_text("{}", encoding="utf-8")
        big_ex = tmp_path / "big.json"
        big_ex.write_text("x" * 150, encoding="utf-8")

        assert cli_reporting.compute_archival_milestones(0, 0, small_ex) == []
        milestones = cli_reporting.compute_archival_milestones(2, 1, big_ex)
        assert len(milestones) == 3
        assert any("Preservation Started" in m for m in milestones)
        assert any("Voices Documented" in m for m in milestones)
        assert any("Knowledge Synthesized" in m for m in milestones)

    def test_count_defined_clips(self):
        extractions = {
            "cat_a": [{"source": "a.wav", "clips": [{"start": 0}, {"start": 5}]}],
            "cat_b": [{"source": "b.wav", "clips": [{"start": 1}]}, {"source": "c.wav"}],
        }
        assert cli_reporting.count_defined_clips(extractions) == 3

    def test_resolve_transcript_entry(self):
        transcripts = {
            "01_field/a.wav": {"text": "alpha"},
            "02_archival/b.wav": {"text": "beta"},
        }
        assert cli_reporting.resolve_transcript_entry(transcripts, file_arg="01_field/a.wav") == (
            "01_field/a.wav",
            {"text": "alpha"},
        )
        assert cli_reporting.resolve_transcript_entry(transcripts, num_arg="2") == (
            "02_archival/b.wav",
            {"text": "beta"},
        )
        assert cli_reporting.resolve_transcript_entry(transcripts, num_arg="99") == ("", None)
        assert cli_reporting.resolve_transcript_entry(transcripts, num_arg="bad") == ("", None)
        assert cli_reporting.resolve_transcript_entry(transcripts, file_arg="missing.wav") == (
            "missing.wav",
            None,
        )

    def test_find_sidecar_metadata_direct_and_category_subdir(self, tmp_path: Path):
        out_dir = tmp_path / "output"
        (out_dir / "01_field").mkdir(parents=True)

        # Direct match
        (out_dir / "01_field" / "clip.info.json").write_text(
            json.dumps({"title": "Direct Clip"}), encoding="utf-8"
        )
        assert cli_reporting.find_sidecar_metadata(out_dir, "01_field/clip.wav") == {
            "title": "Direct Clip"
        }

        # Category fallback match when rel_path omits folder
        assert cli_reporting.find_sidecar_metadata(out_dir, "clip.wav") == {
            "title": "Direct Clip"
        }

        # Missing sidecar returns None
        assert cli_reporting.find_sidecar_metadata(out_dir, "missing.wav") is None

    def test_collect_project_stats_and_cmd_stats(self, sample_project, monkeypatch, capsys):
        # Empty manifest returns None
        assert cli_reporting.collect_project_stats(sample_project) is None

        monkeypatch.setattr(sys, "argv", ["aural_archive", "stats", "-p", sample_project])
        cli.main()
        assert "No archival data found" in capsys.readouterr().out

        # Populate audio files, manifest, and transcripts
        out_dir = config.get_project_output_dir(sample_project)
        (out_dir / "01_field" / "track1.wav").write_bytes(b"\x00" * 2048)
        (out_dir / "02_archival" / "track2.wav").write_bytes(b"\x00" * 4096)

        config.get_project_manifest_file(sample_project).write_text(
            json.dumps(
                [
                    {
                        "file": "track1.wav",
                        "category": "01_field",
                        "duration_seconds": 1800,
                        "extractor": "youtube",
                    },
                    {
                        "file": "02_archival/track2.wav",
                        "category": "02_archival",
                        "duration_seconds": 2400,
                        "extractor": "generic",
                    },
                ]
            ),
            encoding="utf-8",
        )
        config.get_project_transcripts_file(sample_project).write_text(
            json.dumps(
                {
                    "01_field/track1.wav": {"text": "Hello", "language": "en", "segment_count": 1},
                    "02_archival/track2.wav": {"text": "Bonjour", "language": "fr", "segment_count": 2},
                }
            ),
            encoding="utf-8",
        )

        metrics = cli_reporting.collect_project_stats(sample_project)
        assert metrics is not None
        assert metrics["manifest_count"] == 2
        assert metrics["transcript_count"] == 2
        assert metrics["total_size_bytes"] == 6144
        assert metrics["total_duration_sec"] == 4200
        assert metrics["level"] == "Sonic Researcher"
        assert metrics["extractors"] == {"youtube": 1, "generic": 1}
        assert metrics["languages"] == {"en": 1, "fr": 1}

        monkeypatch.setattr(sys, "argv", ["aural_archive", "stats", "-p", sample_project])
        cli.main()
        out = capsys.readouterr().out
        assert "ARCHIVAL METRICS" in out
        assert "Sonic Researcher" in out
        assert "Youtube" in out
        assert "EN" in out

    def test_cmd_view_txt_file_with_sidecar_meta(self, sample_project, monkeypatch, capsys):
        out_dir = config.get_project_output_dir(sample_project)
        (out_dir / "01_field" / "sample.txt").write_text("Full transcript body.", encoding="utf-8")
        (out_dir / "01_field" / "sample.info.json").write_text(
            json.dumps({"uploader": "Field Archivist"}), encoding="utf-8"
        )
        config.get_project_transcripts_file(sample_project).write_text(
            json.dumps(
                {"01_field/sample.wav": {"text": "Manifest text", "language": "en", "segment_count": 1}}
            ),
            encoding="utf-8",
        )

        monkeypatch.setattr(
            sys,
            "argv",
            ["aural_archive", "view", "-p", sample_project, "--file", "01_field/sample.wav", "--meta"],
        )
        cli.main()
        out = capsys.readouterr().out
        assert "Full transcript body." in out
        assert "Field Archivist" in out

    def test_cmd_journal_honors_monkeypatched_state_manager(self, monkeypatch, capsys):
        events = []

        class FakeStateManager:
            def __init__(self, project):
                events.append(("init", project))

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def reset_failed(self):
                events.append(("reset_failed",))

            def get_all(self):
                events.append(("get_all",))
                return [
                    {
                        "status": "completed",
                        "title": "Field Recording #7",
                        "category": "01_field",
                        "extractor": "youtube",
                        "result_file": "01_field/rec7.wav",
                        "error": None,
                    }
                ]

            def get_counts(self):
                events.append(("get_counts",))
                return {"completed": 1, "failed": 0, "pending": 0}

        monkeypatch.setattr(cli, "StateManager", FakeStateManager)

        cli.cmd_journal(SimpleNamespace(project="demo_journal", retry_failed=False))
        out = capsys.readouterr().out
        assert ("init", "demo_journal") in events
        assert ("get_all",) in events
        assert "Field Recording #7" in out
        assert "1 done" in out

        cli.cmd_journal(SimpleNamespace(project="demo_journal", retry_failed=True))
        out_retry = capsys.readouterr().out
        assert ("reset_failed",) in events
        assert "Reset all" in out_retry

    def test_main_module_reexports_all_compatibility_symbols(self):
        for symbol in (
            "SPLASH",
            "EXAMPLE_PRESETS",
            "EXAMPLE_EXTRACTIONS",
            "loaded_plugins",
            "cmd_init",
            "cmd_download",
            "cmd_transcribe",
            "cmd_extract",
            "cmd_dataset",
            "cmd_status",
            "cmd_journal",
            "cmd_view",
            "cmd_stats",
            "cmd_doctor",
            "cmd_list",
            "main",
            "build_parser",
            "batch_transcribe",
            "run_extraction",
            "mode_search",
            "mode_batch",
            "mode_url",
            "load_manifest",
            "load_transcripts",
        ):
            assert hasattr(cli, symbol), f"Missing re-export: {symbol}"
