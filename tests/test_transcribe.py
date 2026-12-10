"""Hardware- and network-independent tests for media_harvest.transcribe."""

import builtins
import importlib.util
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from media_harvest import config, transcribe


# ─────────────────────────────────────────────────────────────────────────────
# Backend resolution, model normalization, CUDA detection
# ─────────────────────────────────────────────────────────────────────────────


class TestBackendSelection:
    def test_resolve_backend_auto_prefers_faster_whisper_when_installed(self, monkeypatch):
        monkeypatch.setattr(importlib.util, "find_spec", lambda name: object() if name == "faster_whisper" else None)
        assert transcribe._resolve_backend("auto") == "faster-whisper"

    def test_resolve_backend_auto_falls_back_to_whisper(self, monkeypatch):
        monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
        assert transcribe._resolve_backend("auto") == "whisper"

    @pytest.mark.parametrize("explicit", ["faster-whisper", "whisper"])
    def test_resolve_backend_explicit_preserved(self, explicit):
        assert transcribe._resolve_backend(explicit) == explicit

    @pytest.mark.parametrize(
        ("model_size", "backend", "expected"),
        [
            ("turbo", "faster-whisper", "large-v3-turbo"),
            ("large-v3-turbo", "faster-whisper", "large-v3-turbo"),
            ("large-v3-turbo", "whisper", "turbo"),
            ("turbo", "whisper", "turbo"),
            ("medium", "faster-whisper", "medium"),
            ("base", "whisper", "base"),
        ],
    )
    def test_normalize_model_name(self, model_size, backend, expected):
        assert transcribe._normalize_model_name(model_size, backend) == expected

    def test_has_cuda_via_torch(self, monkeypatch):
        fake_torch = types.ModuleType("torch")
        fake_torch.cuda = SimpleNamespace(is_available=lambda: True)
        monkeypatch.setitem(sys.modules, "torch", fake_torch)
        assert transcribe._has_cuda() is True

    def test_has_cuda_fallback_to_ctranslate2(self, monkeypatch):
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "torch":
                raise ImportError("no torch")
            return real_import(name, *args, **kwargs)

        fake_ct2 = types.ModuleType("ctranslate2")
        fake_ct2.get_cuda_device_count = lambda: 1
        monkeypatch.delitem(sys.modules, "torch", raising=False)
        monkeypatch.setitem(sys.modules, "ctranslate2", fake_ct2)
        monkeypatch.setattr(builtins, "__import__", fake_import)

        assert transcribe._has_cuda() is True

    def test_has_cuda_false_when_unavailable(self, monkeypatch):
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name in {"torch", "ctranslate2"}:
                raise ImportError(f"no {name}")
            return real_import(name, *args, **kwargs)

        monkeypatch.delitem(sys.modules, "torch", raising=False)
        monkeypatch.delitem(sys.modules, "ctranslate2", raising=False)
        monkeypatch.setattr(builtins, "__import__", fake_import)

        assert transcribe._has_cuda() is False


# ─────────────────────────────────────────────────────────────────────────────
# Model loading and ASR execution
# ─────────────────────────────────────────────────────────────────────────────


class TestASRLoadingAndExecution:
    @pytest.mark.parametrize(
        ("has_cuda", "expected_device", "expected_compute"),
        [
            (True, "cuda", "float16"),
            (False, "cpu", "int8"),
        ],
    )
    def test_load_asr_model_faster_whisper(self, monkeypatch, has_cuda, expected_device, expected_compute):
        created = {}

        class FakeWhisperModel:
            def __init__(self, model_name, device, compute_type):
                created.update(model_name=model_name, device=device, compute_type=compute_type)

        monkeypatch.setattr(transcribe, "_resolve_backend", lambda _: "faster-whisper")
        monkeypatch.setattr(transcribe, "_has_cuda", lambda: has_cuda)
        monkeypatch.setattr(transcribe, "_get_faster_whisper", lambda: FakeWhisperModel)

        model, backend, norm_model, device_label = transcribe._load_asr_model("turbo", "auto")
        assert isinstance(model, FakeWhisperModel)
        assert backend == "faster-whisper"
        assert norm_model == "large-v3-turbo"
        assert device_label == f"{expected_device}:{expected_compute}"
        assert created == {
            "model_name": "large-v3-turbo",
            "device": expected_device,
            "compute_type": expected_compute,
        }

    def test_load_asr_model_whisper_fallback(self, monkeypatch):
        loaded = {}
        fake_whisper = SimpleNamespace(
            load_model=lambda name, device: loaded.update(name=name, device=device) or "MODEL"
        )
        monkeypatch.setattr(transcribe, "_resolve_backend", lambda _: "whisper")
        monkeypatch.setattr(transcribe, "_has_cuda", lambda: False)
        monkeypatch.setattr(transcribe, "_get_whisper", lambda: fake_whisper)

        model, backend, norm_model, device_label = transcribe._load_asr_model("large-v3-turbo", "auto")
        assert model == "MODEL"
        assert backend == "whisper"
        assert norm_model == "turbo"
        assert device_label == "cpu"
        assert loaded == {"name": "turbo", "device": "cpu"}

    def test_run_asr_faster_whisper(self):
        captured = {}

        class FakeFWModel:
            def transcribe(self, audio_path, **kwargs):
                captured["audio_path"] = audio_path
                captured["kwargs"] = kwargs
                segs = iter([
                    SimpleNamespace(start=0.0, end=1.234, text="  Hello world. "),
                    SimpleNamespace(start=1.234, end=2.5, text="   "),
                    SimpleNamespace(start=2.5, end=4.129, text=" Testing VAD. "),
                ])
                return segs, SimpleNamespace(language="en")

        text, segments, lang = transcribe._run_asr(
            FakeFWModel(),
            "faster-whisper",
            Path("clip.wav"),
            initial_prompt="archival terms",
            language="en",
            vad_filter=False,
        )
        assert text == "Hello world. Testing VAD."
        assert lang == "en"
        assert segments == [
            {"start": 0.0, "end": 1.23, "text": "Hello world."},
            {"start": 1.23, "end": 2.5, "text": ""},
            {"start": 2.5, "end": 4.13, "text": "Testing VAD."},
        ]
        assert captured["kwargs"]["vad_filter"] is False
        assert captured["kwargs"]["beam_size"] == 5
        assert captured["kwargs"]["initial_prompt"] == "archival terms"
        assert captured["kwargs"]["language"] == "en"

    def test_run_asr_whisper_fallback(self):
        captured = {}

        class FakeWhisperModel:
            def transcribe(self, audio_path, **kwargs):
                captured["audio_path"] = audio_path
                captured["kwargs"] = kwargs
                return {
                    "text": "  Field note one. ",
                    "language": "fr",
                    "segments": [
                        {"start": 0.0, "end": 3.456, "text": " Field note one. "},
                    ],
                }

        text, segments, lang = transcribe._run_asr(
            FakeWhisperModel(),
            "whisper",
            "note.wav",
            initial_prompt="bonjour",
            language="fr",
            vad_filter=True,
        )
        assert text == "Field note one."
        assert lang == "fr"
        assert segments == [{"start": 0.0, "end": 3.46, "text": "Field note one."}]
        assert "vad_filter" not in captured["kwargs"]
        assert captured["kwargs"]["verbose"] is False
        assert captured["kwargs"]["initial_prompt"] == "bonjour"
        assert captured["kwargs"]["language"] == "fr"

    def test_transcribe_with_whisper_result_schema(self, monkeypatch):
        monkeypatch.setattr(transcribe, "_ensure_ffmpeg_on_path", lambda: None)
        monkeypatch.setattr(
            transcribe,
            "_load_asr_model",
            lambda model_size, backend: ("M", "whisper", "turbo", "cpu"),
        )
        monkeypatch.setattr(
            transcribe,
            "_run_asr",
            lambda *a, **kw: ("Sample transcript", [{"start": 0.0, "end": 1.0, "text": "Sample transcript"}], "en"),
        )

        result = transcribe.transcribe_with_whisper(
            "sample.wav", model_size="large-v3-turbo", backend="whisper", vad_filter=True
        )
        assert result["text"] == "Sample transcript"
        assert result["language"] == "en"
        assert result["backend"] == "whisper"
        assert result["whisper_model"] == "turbo"
        assert result["vad_filter"] is False  # whisper backend never uses Silero VAD
        assert isinstance(result["processing_seconds"], float)


# ─────────────────────────────────────────────────────────────────────────────
# Batch transcription, persistence, skip-if-exists, and --force
# ─────────────────────────────────────────────────────────────────────────────


class TestBatchTranscribe:
    def test_collect_audio_files_filtering_and_extensions(self, sample_project):
        out_dir = config.get_project_output_dir(sample_project)
        (out_dir / "01_field" / "a.wav").write_bytes(b"wav")
        (out_dir / "01_field" / "b.mp3").write_bytes(b"mp3")
        (out_dir / "01_field" / "notes.txt").write_text("ignore", encoding="utf-8")
        (out_dir / "02_archival" / "c.flac").write_bytes(b"flac")

        all_files = transcribe.collect_audio_files(sample_project)
        assert [f.name for f in all_files] == ["a.wav", "b.mp3", "c.flac"]

        cat_files = transcribe.collect_audio_files(sample_project, category="02_archival")
        assert [f.name for f in cat_files] == ["c.flac"]

        assert transcribe.collect_audio_files(sample_project, category="missing") == []

    def test_batch_transcribe_empty_project_does_not_load_model(self, sample_project, monkeypatch, capsys):
        load_called = False

        def fail_if_called(*a, **kw):
            nonlocal load_called
            load_called = True
            raise AssertionError("Model should not be loaded when there are no audio files")

        monkeypatch.setattr(transcribe, "_load_asr_model", fail_if_called)
        transcribe.batch_transcribe(sample_project)

        assert load_called is False
        assert "No audio files found" in capsys.readouterr().out

    def test_batch_transcribe_writes_txt_and_manifest_and_respects_skip_and_force(
        self, sample_project, monkeypatch
    ):
        out_dir = config.get_project_output_dir(sample_project)
        wav_path = out_dir / "01_field" / "rain.wav"
        wav_path.write_bytes(b"fake-wav")

        call_count = 0

        def fake_run_asr(model, resolved_backend, audio_path, initial_prompt=None, language=None, vad_filter=True):
            nonlocal call_count
            call_count += 1
            return (
                f"Run {call_count} rain audio",
                [{"start": 0.0, "end": 2.5, "text": f"Run {call_count} rain audio"}],
                "en",
            )

        monkeypatch.setattr(transcribe, "_ensure_ffmpeg_on_path", lambda: None)
        monkeypatch.setattr(transcribe, "_resolve_backend", lambda b: "faster-whisper")
        monkeypatch.setattr(
            transcribe,
            "_load_asr_model",
            lambda model_size, backend: ("FAKE_MODEL", "faster-whisper", "large-v3-turbo", "cpu:int8"),
        )
        monkeypatch.setattr(transcribe, "_run_asr", fake_run_asr)

        # First run: transcribes and persists .txt + transcripts.json
        transcribe.batch_transcribe(sample_project, model_size="turbo", backend="auto", vad_filter=True)
        assert call_count == 1

        txt_path = wav_path.with_suffix(".txt")
        assert txt_path.exists()
        txt_content = txt_path.read_text(encoding="utf-8")
        assert "# Transcript: rain" in txt_content
        assert "# Category: 01_field" in txt_content
        assert "# Backend: faster-whisper (cpu:int8)" in txt_content
        assert "# Model: large-v3-turbo" in txt_content
        assert "# VAD Filter: True" in txt_content
        assert "# Language: en" in txt_content
        assert "Run 1 rain audio" in txt_content
        assert "[0.00 → 2.50]  Run 1 rain audio" in txt_content

        rel_key = str(wav_path.relative_to(out_dir))
        manifest = transcribe.load_transcripts(sample_project)
        assert rel_key in manifest
        assert manifest[rel_key]["text"] == "Run 1 rain audio"
        assert manifest[rel_key]["segment_count"] == 1
        assert manifest[rel_key]["backend"] == "faster-whisper"
        assert manifest[rel_key]["vad_filter"] is True

        # Second run without --force: skips already transcribed file
        transcribe.batch_transcribe(sample_project, model_size="turbo", backend="auto", force=False)
        assert call_count == 1

        # Third run with --force: re-transcribes and overwrites output
        transcribe.batch_transcribe(sample_project, model_size="turbo", backend="auto", force=True)
        assert call_count == 2
        assert "Run 2 rain audio" in txt_path.read_text(encoding="utf-8")
        assert transcribe.load_transcripts(sample_project)[rel_key]["text"] == "Run 2 rain audio"


# ─────────────────────────────────────────────────────────────────────────────
# Lazy dependency guards & mocked captions / Gemini visual helpers
# ─────────────────────────────────────────────────────────────────────────────


class TestLazyDependencyGuardsAndHelpers:
    def test_get_whisper_missing_exits(self, monkeypatch):
        real_import = builtins.__import__

        def block_whisper(name, *args, **kwargs):
            if name == "whisper":
                raise ImportError("no whisper")
            return real_import(name, *args, **kwargs)

        monkeypatch.delitem(sys.modules, "whisper", raising=False)
        monkeypatch.setattr(builtins, "__import__", block_whisper)

        with pytest.raises(SystemExit) as exc:
            transcribe._get_whisper()
        assert exc.value.code == 1

    def test_get_faster_whisper_missing_exits(self, monkeypatch):
        real_import = builtins.__import__

        def block_fw(name, *args, **kwargs):
            if name == "faster_whisper":
                raise ImportError("no faster_whisper")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(transcribe, "_register_torch_cuda_dlls", lambda: None)
        monkeypatch.delitem(sys.modules, "faster_whisper", raising=False)
        monkeypatch.setattr(builtins, "__import__", block_fw)

        with pytest.raises(SystemExit) as exc:
            transcribe._get_faster_whisper()
        assert exc.value.code == 1

    def test_get_genai_missing_package_and_missing_api_key(self, monkeypatch):
        real_import = builtins.__import__

        def block_google(name, *args, **kwargs):
            if name == "google" or name.startswith("google."):
                raise ImportError("no google-genai")
            return real_import(name, *args, **kwargs)

        monkeypatch.delitem(sys.modules, "google", raising=False)
        monkeypatch.delitem(sys.modules, "google.genai", raising=False)
        monkeypatch.delitem(sys.modules, "google.genai.types", raising=False)
        monkeypatch.setattr(builtins, "__import__", block_google)

        with pytest.raises(SystemExit) as exc:
            transcribe._get_genai()
        assert exc.value.code == 1

        # Now provide mocked google.genai without GEMINI_API_KEY
        monkeypatch.setattr(builtins, "__import__", real_import)
        google_pkg = types.ModuleType("google")
        genai_mod = types.ModuleType("google.genai")
        genai_types_mod = types.ModuleType("google.genai.types")
        genai_types_mod.HttpOptions = lambda api_version: {"api_version": api_version}
        genai_mod.types = genai_types_mod
        genai_mod.Client = lambda api_key, http_options: SimpleNamespace(
            api_key=api_key, http_options=http_options
        )
        google_pkg.genai = genai_mod

        monkeypatch.setitem(sys.modules, "google", google_pkg)
        monkeypatch.setitem(sys.modules, "google.genai", genai_mod)
        monkeypatch.setitem(sys.modules, "google.genai.types", genai_types_mod)
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)

        with pytest.raises(SystemExit) as exc_key:
            transcribe._get_genai()
        assert exc_key.value.code == 1

        # With GEMINI_API_KEY set -> initializes client cleanly
        monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")
        client, types_mod = transcribe._get_genai()
        assert client.api_key == "test-secret-key"
        assert client.http_options == {"api_version": "v1beta"}
        assert types_mod is genai_types_mod

    def test_youtube_transcript_api_missing_and_fallback(self, monkeypatch):
        real_import = builtins.__import__

        def block_yt(name, *args, **kwargs):
            if name == "youtube_transcript_api":
                raise ImportError("no youtube_transcript_api")
            return real_import(name, *args, **kwargs)

        monkeypatch.delitem(sys.modules, "youtube_transcript_api", raising=False)
        monkeypatch.setattr(builtins, "__import__", block_yt)

        assert transcribe._get_youtube_transcript_api() is None
        assert transcribe.transcribe_from_captions("https://youtu.be/abc123") is None

        # With mocked API returning generated captions
        class FakeTranscriptList:
            def find_transcript(self, langs):
                raise RuntimeError("no manual captions")

            def find_generated_transcript(self, langs):
                return SimpleNamespace(
                    fetch=lambda: [{"text": "Hello"}, SimpleNamespace(text="archive")]
                )

        class FakeAPI:
            def list(self, video_id):
                assert video_id == "abc123"
                return FakeTranscriptList()

        monkeypatch.setattr(transcribe, "_yt_transcript_api", FakeAPI)
        assert transcribe.transcribe_from_captions("https://youtu.be/abc123") == "Hello archive"
        assert transcribe.transcribe_from_captions("https://example.com/not-youtube") is None

    def test_transcribe_video_visual_polls_and_cleans_up(self, monkeypatch):
        states = iter([
            SimpleNamespace(name="files/123", state=SimpleNamespace(name="PROCESSING")),
            SimpleNamespace(name="files/123", state=SimpleNamespace(name="ACTIVE")),
        ])
        deleted = []

        fake_client = SimpleNamespace(
            files=SimpleNamespace(
                upload=lambda file: next(states),
                get=lambda name: next(states),
                delete=lambda name: deleted.append(name),
            ),
            models=SimpleNamespace(
                generate_content=lambda model, contents, config: SimpleNamespace(
                    text="INT. STUDIO - DAY\nNarrator speaks."
                )
            ),
        )
        fake_types = SimpleNamespace(GenerateContentConfig=lambda max_output_tokens: {"max": max_output_tokens})

        monkeypatch.setattr(transcribe, "_get_genai", lambda: (fake_client, fake_types))
        monkeypatch.setattr(transcribe.time, "sleep", lambda _: None)

        script = transcribe.transcribe_video_visual("clip.mp4")
        assert "INT. STUDIO" in script
        assert deleted == ["files/123"]
