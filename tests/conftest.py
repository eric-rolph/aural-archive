"""Shared pytest fixtures for hardware- and network-independent tests."""

import json
import pytest

from media_harvest import config, transcribe


@pytest.fixture
def isolated_projects_dir(tmp_path, monkeypatch):
    """Redirect config.PROJECTS_DIR to an isolated temporary directory."""
    projects_dir = tmp_path / "projects"
    monkeypatch.setattr(config, "PROJECTS_DIR", projects_dir)
    return projects_dir


@pytest.fixture(autouse=True)
def reset_module_caches(monkeypatch):
    """Reset lazy-loaded module caches before every test to prevent cross-test bleed."""
    monkeypatch.setattr(config, "_FFMPEG_PATH", None)
    monkeypatch.setattr(config, "_FFPROBE_PATH", None)
    monkeypatch.setattr(config, "_YT_DLP_PATH", None)

    monkeypatch.setattr(transcribe, "_whisper", None)
    monkeypatch.setattr(transcribe, "_faster_whisper", None)
    monkeypatch.setattr(transcribe, "_genai", None)
    monkeypatch.setattr(transcribe, "_genai_types", None)
    monkeypatch.setattr(transcribe, "_yt_transcript_api", None)
    monkeypatch.setattr(transcribe, "_dll_dirs_registered", False)


@pytest.fixture
def sample_project(isolated_projects_dir):
    """Create a populated project directory with presets, extractions, and output dirs."""
    name = "demo-archive"
    project_dir = config.get_project_dir(name)
    output_dir = config.get_project_output_dir(name)
    samples_dir = config.get_project_samples_dir(name)
    (output_dir / "01_field").mkdir(parents=True, exist_ok=True)
    (output_dir / "02_archival").mkdir(parents=True, exist_ok=True)
    samples_dir.mkdir(parents=True, exist_ok=True)

    presets = {
        "categories": {
            "01_field": {
                "label": "Field Recordings",
                "description": "Environmental recordings",
                "search_terms": ["rain forest ambience"],
                "keywords": ["rain", "field"],
            },
            "02_archival": {
                "label": "Archival Sources",
                "description": "Historical broadcasts",
                "search_terms": ["radio archive 1950"],
                "keywords": ["radio"],
            },
        }
    }
    config.get_project_presets_file(name).write_text(
        json.dumps(presets, indent=2), encoding="utf-8"
    )

    extractions = {
        "01_highlights": [
            {
                "source": "01_field/sample.wav",
                "clips": [
                    {"start": 1.0, "end": 4.5, "name": "rain_intro", "note": "Opening rain"}
                ],
            }
        ]
    }
    config.get_project_extractions_file(name).write_text(
        json.dumps(extractions, indent=2), encoding="utf-8"
    )

    return name
