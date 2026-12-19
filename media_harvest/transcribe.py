"""
Aural Archive — Transcription Module
======================================
Generates time-coded transcripts for captured audio files using:
  1. Automated captions (repository-provided, if available)
  2. faster-whisper (CTranslate2 + Silero VAD, CUDA-accelerated default) or
     OpenAI Whisper (local fallback)
  3. Google Gemini visual transcription (for video scene context)
"""

import importlib.util
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .utils import get_video_id

# Lazy imports — these are heavy dependencies
_whisper = None
_faster_whisper = None
_genai = None
_genai_types = None
_yt_transcript_api = None
_dll_dirs_registered = False
_registered_dll_handles = []


def _register_torch_cuda_dlls():
    """Ensure PyTorch / NVIDIA CUDA runtime DLLs are discoverable by CTranslate2 on Windows."""
    global _dll_dirs_registered
    if _dll_dirs_registered or sys.platform != "win32":
        _dll_dirs_registered = True
        return

    candidate_dirs = []
    try:
        import torch
        torch_lib = Path(torch.__file__).resolve().parent / "lib"
        if torch_lib.is_dir():
            candidate_dirs.append(torch_lib)
        site_packages = Path(torch.__file__).resolve().parent.parent
        nvidia_dir = site_packages / "nvidia"
        if nvidia_dir.is_dir():
            for bin_dir in nvidia_dir.glob("*/bin"):
                if bin_dir.is_dir():
                    candidate_dirs.append(bin_dir)
    except ImportError:
        pass

    current_path = os.environ.get("PATH", "")
    for d in candidate_dirs:
        d_str = str(d)
        if hasattr(os, "add_dll_directory"):
            try:
                _registered_dll_handles.append(os.add_dll_directory(d_str))
            except OSError:
                pass
        if d_str not in current_path:
            current_path = d_str + os.pathsep + current_path

    os.environ["PATH"] = current_path
    _dll_dirs_registered = True


def _get_whisper():
    """Lazy-load openai-whisper (also used by media_harvest.dataset)."""
    global _whisper
    if _whisper is None:
        try:
            import whisper
            _whisper = whisper
        except ImportError:
            print("ERROR: openai-whisper not installed.")
            print("  pip install openai-whisper")
            sys.exit(1)
    return _whisper


def _get_faster_whisper():
    """Lazy-load faster-whisper after registering CUDA DLL directories."""
    global _faster_whisper
    if _faster_whisper is None:
        _register_torch_cuda_dlls()
        try:
            from faster_whisper import WhisperModel
            _faster_whisper = WhisperModel
        except ImportError:
            print("ERROR: faster-whisper not installed.")
            print("  pip install faster-whisper")
            sys.exit(1)
    return _faster_whisper


def _get_genai():
    """Lazy-load google-genai client and types configured for v1beta."""
    global _genai, _genai_types
    if _genai is None:
        try:
            from google import genai
            from google.genai import types
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                print("ERROR: GEMINI_API_KEY not set in .env")
                sys.exit(1)
            _genai = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(api_version="v1beta"),
            )
            _genai_types = types
        except ImportError:
            print("ERROR: google-genai not installed.")
            print("  pip install google-genai")
            sys.exit(1)
    return _genai, _genai_types


def _get_youtube_transcript_api():
    global _yt_transcript_api
    if _yt_transcript_api is None:
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            _yt_transcript_api = YouTubeTranscriptApi
        except ImportError:
            _yt_transcript_api = False  # Mark as unavailable, not None
    return _yt_transcript_api if _yt_transcript_api is not False else None


def _resolve_backend(backend: str) -> str:
    """Resolve 'auto' to 'faster-whisper' when installed, else 'whisper'."""
    if backend == "auto":
        if importlib.util.find_spec("faster_whisper") is not None:
            return "faster-whisper"
        return "whisper"
    return backend


def _normalize_model_name(model_size: str, backend: str) -> str:
    """Map model aliases consistently between faster-whisper and openai-whisper."""
    if backend == "faster-whisper":
        return "large-v3-turbo" if model_size == "turbo" else model_size
    if backend == "whisper":
        return "turbo" if model_size == "large-v3-turbo" else model_size
    return model_size


def _has_cuda() -> bool:
    """Check CUDA availability via PyTorch or CTranslate2."""
    try:
        import torch
        if torch.cuda.is_available():
            return True
    except ImportError:
        pass
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def _ensure_ffmpeg_on_path():
    """Prepend configured ffmpeg directory to PATH for audio decoding."""
    ffmpeg = config.get_ffmpeg()
    if ffmpeg:
        ffmpeg_dir = str(Path(ffmpeg).parent)
        if ffmpeg_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")


def _load_asr_model(model_size: str, backend: str = "auto"):
    """Load the ASR model and return (model, resolved_backend, normalized_model_name, device_label)."""
    resolved_backend = _resolve_backend(backend)
    norm_model = _normalize_model_name(model_size, resolved_backend)
    use_cuda = _has_cuda()

    if resolved_backend == "faster-whisper":
        WhisperModel = _get_faster_whisper()
        device = "cuda" if use_cuda else "cpu"
        compute_type = "float16" if use_cuda else "int8"
        model = WhisperModel(norm_model, device=device, compute_type=compute_type)
        return model, resolved_backend, norm_model, f"{device}:{compute_type}"

    whisper = _get_whisper()
    device = "cuda" if use_cuda else "cpu"
    model = whisper.load_model(norm_model, device=device)
    return model, resolved_backend, norm_model, device


def _run_asr(
    model,
    resolved_backend: str,
    audio_path: str | Path,
    initial_prompt: str | None = None,
    language: str | None = None,
    vad_filter: bool = True,
) -> tuple[str, list[dict], str]:
    """Run transcription on a single audio file and return (text, segments, language)."""
    if resolved_backend == "faster-whisper":
        kwargs = {
            "beam_size": 5,
            "vad_filter": vad_filter,
            "condition_on_previous_text": False,
            "temperature": 0.0,
        }
        if initial_prompt:
            kwargs["initial_prompt"] = initial_prompt
        if language:
            kwargs["language"] = language

        raw_segments, info = model.transcribe(str(audio_path), **kwargs)
        segments = []
        text_parts = []
        for seg in raw_segments:
            seg_text = seg.text.strip()
            if seg_text:
                text_parts.append(seg_text)
            segments.append({
                "start": round(float(seg.start), 2),
                "end": round(float(seg.end), 2),
                "text": seg_text,
            })
        return " ".join(text_parts).strip(), segments, getattr(info, "language", "unknown")

    # openai-whisper fallback
    kwargs = {
        "verbose": False,
        "condition_on_previous_text": False,
        "temperature": 0.0,
        "no_speech_threshold": 0.6,
        "compression_ratio_threshold": 2.4,
        "logprob_threshold": -1.0,
    }
    if initial_prompt:
        kwargs["initial_prompt"] = initial_prompt
    if language:
        kwargs["language"] = language

    result = model.transcribe(str(audio_path), **kwargs)
    text = result["text"].strip()
    detected_lang = result.get("language", "unknown")
    segments = [
        {
            "start": round(seg["start"], 2),
            "end": round(seg["end"], 2),
            "text": seg["text"].strip(),
        }
        for seg in result.get("segments", [])
    ]
    return text, segments, detected_lang


# ─────────────────────────────────────────────────────────────────────────────
# Transcription strategies
# ─────────────────────────────────────────────────────────────────────────────

def transcribe_from_captions(url: str) -> str | None:
    """Attempt to fetch YouTube captions via the transcript API."""
    api = _get_youtube_transcript_api()
    if not api:
        return None

    video_id = get_video_id(url)
    if not video_id:
        return None

    try:
        transcript_list = api().list(video_id)
        try:
            transcript = transcript_list.find_transcript(["en"])
        except Exception:
            try:
                transcript = transcript_list.find_generated_transcript(["en"])
            except Exception:
                return None

        result = transcript.fetch()
        return " ".join(
            (line["text"] if isinstance(line, dict) else line.text)
            for line in result
        )
    except Exception:
        return None


def transcribe_with_whisper(
    audio_path: str,
    model_size: str = "large-v3-turbo",
    diarize: bool = False,
    backend: str = "auto",
    initial_prompt: str | None = None,
    language: str | None = None,
    vad_filter: bool = True,
) -> dict:
    """
    Transcribe a single audio file using faster-whisper (default) or openai-whisper.
    Optional diarization support (experimental).
    """
    if diarize:
        print("  ⚠️  Diarization is currently an experimental feature and requires pyannote.audio")

    _ensure_ffmpeg_on_path()

    print(f"  🎙  Transcribing: {Path(audio_path).name}")
    start = time.time()

    model, resolved_backend, norm_model, device_label = _load_asr_model(model_size, backend)
    text, segments, detected_lang = _run_asr(
        model,
        resolved_backend,
        audio_path,
        initial_prompt=initial_prompt,
        language=language,
        vad_filter=vad_filter,
    )

    elapsed = time.time() - start

    print(f"  ✓  Done ({elapsed:.1f}s) — {len(text)} chars, language: {detected_lang} [{resolved_backend}/{norm_model} @ {device_label}]")
    if text:
        preview = text[:120] + ("..." if len(text) > 120 else "")
        print(f'     Preview: "{preview}"')

    return {
        "text": text,
        "language": detected_lang,
        "segments": segments,
        "backend": resolved_backend,
        "whisper_model": norm_model,
        "vad_filter": vad_filter if resolved_backend == "faster-whisper" else False,
        "processing_seconds": round(elapsed, 2),
    }


def transcribe_video_visual(video_path: str, model_name: str = "gemini-flash-latest") -> str:
    """Upload video to Gemini using google-genai and generate a visual/script-style transcript."""
    client, types = _get_genai()

    print(f"  📹  Uploading video to Gemini: {video_path}...")
    video_file = client.files.upload(file=video_path)
    print(f"  File uploaded: {video_file.name}")

    try:
        while True:
            state_obj = video_file.state
            state_name = getattr(state_obj, "name", str(state_obj)).upper()
            if state_name == "PROCESSING":
                print(".", end="", flush=True)
                time.sleep(5)
                video_file = client.files.get(name=video_file.name)
            elif state_name == "ACTIVE":
                break
            else:
                raise Exception(f"Video processing failed with state: {state_name}")

        print("\n  Generating visual transcript...")
        prompt = (
            "Watch this video and create a detailed transcript. "
            "Format it like a movie script. "
            "Include visual scene descriptions (scene headings, action lines) "
            "describing the setting, characters, and actions. "
            "Interleave the spoken dialogue with these visual descriptions clearly. "
            "Use timestamps for major scene changes if possible."
        )

        response = client.models.generate_content(
            model=model_name,
            contents=[video_file, prompt],
            config=types.GenerateContentConfig(max_output_tokens=65536),
        )
        return response.text
    finally:
        try:
            client.files.delete(name=video_file.name)
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# Batch transcription
# ─────────────────────────────────────────────────────────────────────────────

def load_transcripts(project: str) -> dict:
    transcripts_file = config.get_project_transcripts_file(project)
    if transcripts_file.exists():
        with open(transcripts_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_transcripts(project: str, data: dict):
    transcripts_file = config.get_project_transcripts_file(project)
    transcripts_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = transcripts_file.with_suffix(".json.tmp")
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_file, transcripts_file)


def collect_audio_files(project: str, category: str | None = None) -> list[Path]:
    """Collect all audio files in the project archival directory."""
    output_dir = config.get_project_output_dir(project)
    audio_extensions = {".wav", ".mp3", ".flac", ".m4a", ".opus", ".ogg"}

    if not output_dir.exists():
        return []

    if category:
        cat_dir = output_dir / category
        if cat_dir.exists():
            return sorted(f for f in cat_dir.iterdir()
                         if f.is_file() and f.suffix.lower() in audio_extensions)
        return []

    files = []
    for cat_dir in sorted(output_dir.iterdir()):
        if cat_dir.is_dir():
            files.extend(sorted(
                f for f in cat_dir.iterdir()
                if f.is_file() and f.suffix.lower() in audio_extensions
            ))
    return files


def batch_transcribe(
    project: str,
    model_size: str = "large-v3-turbo",
    category: str | None = None,
    force: bool = False,
    backend: str = "auto",
    initial_prompt: str | None = None,
    language: str | None = None,
    vad_filter: bool = True,
):
    """Transcribe all audio files in a project using faster-whisper or openai-whisper."""
    audio_files = collect_audio_files(project, category)
    if not audio_files:
        print("No audio files found. Run 'download' (capture) first.")
        return

    output_dir = config.get_project_output_dir(project)
    resolved_backend = _resolve_backend(backend)
    norm_model = _normalize_model_name(model_size, resolved_backend)
    vad_active = vad_filter if resolved_backend == "faster-whisper" else False

    print("=" * 70)
    print(f"  Aural Archive — TRANSCRIPTION")
    print(f"  Project: {project}")
    print(f"  Backend: {resolved_backend}  |  Model: {norm_model}  |  VAD: {vad_active}  |  Files: {len(audio_files)}")
    print("=" * 70)

    _ensure_ffmpeg_on_path()

    print(f"\n  Loading {resolved_backend} '{norm_model}' model...")
    model, resolved_backend, norm_model, device_label = _load_asr_model(model_size, backend)
    print(f"  ✓  Model loaded ({device_label}).\n")

    transcripts = load_transcripts(project)
    total_start = time.time()
    processed = 0
    skipped = 0

    for audio_path in audio_files:
        rel_path = str(audio_path.relative_to(output_dir))
        txt_path = audio_path.with_suffix(".txt")
        category_name = audio_path.parent.name

        # Skip if already transcribed (unless --force)
        if not force and rel_path in transcripts:
            print(f"  ⏭  Skipping (already done): {audio_path.name}")
            skipped += 1
            continue

        # Transcribe
        print(f"  🎙  Transcribing: {audio_path.name}")
        start = time.time()
        text, segments, detected_lang = _run_asr(
            model,
            resolved_backend,
            audio_path,
            initial_prompt=initial_prompt,
            language=language,
            vad_filter=vad_filter,
        )
        elapsed = time.time() - start

        print(f"  ✓  Done ({elapsed:.1f}s) — {len(text)} chars, {len(segments)} segments, language: {detected_lang}")
        if text:
            preview = text[:120] + ("..." if len(text) > 120 else "")
            print(f'     Preview: "{preview}"')

        # Save individual .txt transcript next to the audio file
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(f"# Transcript: {audio_path.stem}\n")
            f.write(f"# Category: {category_name}\n")
            f.write(f"# Backend: {resolved_backend} ({device_label})\n")
            f.write(f"# Model: {norm_model}\n")
            f.write(f"# VAD Filter: {vad_active}\n")
            f.write(f"# Language: {detected_lang}\n")
            f.write(f"# Processing Seconds: {elapsed:.2f}\n")
            f.write(f"# Generated: {datetime.now(timezone.utc).isoformat()}\n\n")
            f.write(text)
            f.write("\n\n# --- Timestamped Segments ---\n\n")
            for seg in segments:
                f.write(f"[{seg['start']:.2f} → {seg['end']:.2f}]  {seg['text']}\n")

        # Update combined manifest
        transcripts[rel_path] = {
            "file": rel_path,
            "category": category_name,
            "text": text,
            "language": detected_lang,
            "segment_count": len(segments),
            "backend": resolved_backend,
            "whisper_model": norm_model,
            "vad_filter": vad_active,
            "processing_seconds": round(elapsed, 2),
            "transcribed_at": datetime.now(timezone.utc).isoformat(),
        }
        save_transcripts(project, transcripts)
        processed += 1
        print()

    total_elapsed = time.time() - total_start

    print("=" * 70)
    print(f"  TRANSCRIPTION COMPLETE")
    print(f"  Processed: {processed}  |  Skipped: {skipped}  |  Total time: {total_elapsed:.1f}s")
    print(f"  Individual transcripts: .txt files alongside each audio file")
    print(f"  Combined manifest: {config.get_project_transcripts_file(project)}")
    print("=" * 70)
