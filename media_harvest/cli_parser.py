"""Argument parser construction for the Aural Archive CLI."""
from __future__ import annotations

import argparse
from typing import Callable, Mapping

from . import __version__

WHISPER_MODEL_CHOICES = [
    "tiny",
    "base",
    "small",
    "medium",
    "large",
    "large-v3",
    "large-v3-turbo",
    "turbo",
    "distil-large-v3",
]
ASR_BACKEND_CHOICES = ["auto", "faster-whisper", "whisper"]
BIT_DEPTH_CHOICES = [16, 24, 32]
OUTPUT_FORMAT_CHOICES = ["wav", "mp3", "flac"]

CLI_EPILOG = """\
Examples:
  python -m media_harvest init field-study-01
  python -m media_harvest capture --project field-study-01 --search
  python -m media_harvest capture --project field-study-01 --url "https://..."
  python -m media_harvest transcribe --project field-study-01
  python -m media_harvest view --project field-study-01 --num 1
  python -m media_harvest stats --project field-study-01
  python -m media_harvest list
        """


def _add_capture_arguments(
    subparser: argparse.ArgumentParser,
    *,
    constrain_output_format: bool = True,
) -> None:
    """Register shared arguments for ``capture`` and its legacy ``download`` alias."""
    subparser.add_argument("--project", "-p", required=True, help="Project name")
    mode_group = subparser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--search",
        action="store_true",
        help="Interactive search: browse results & pick",
    )
    mode_group.add_argument(
        "--batch",
        action="store_true",
        help="Auto-download top N results for every search preset",
    )
    mode_group.add_argument(
        "--url",
        type=str,
        metavar="URL",
        help="Download a single URL",
    )
    subparser.add_argument(
        "--category",
        "-c",
        type=str,
        default=None,
        help="Target a specific category (use category ID from presets.json)",
    )
    subparser.add_argument(
        "--max-results",
        type=int,
        default=5,
        help="Max search results per query (default: 5)",
    )
    subparser.add_argument(
        "--max-duration",
        type=int,
        default=600,
        help="Skip videos longer than N seconds (default: 600)",
    )
    subparser.add_argument(
        "--sample-rate",
        type=int,
        default=44100,
        help="WAV sample rate in Hz (default: 44100)",
    )
    subparser.add_argument(
        "--bit-depth",
        type=int,
        choices=BIT_DEPTH_CHOICES,
        default=16,
        help="WAV bit depth (default: 16)",
    )
    format_kwargs = {"default": "wav", "help": "Output audio format (default: wav)"}
    if constrain_output_format:
        format_kwargs["choices"] = OUTPUT_FORMAT_CHOICES
    subparser.add_argument("--output-format", **format_kwargs)
    subparser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview search results without downloading",
    )
    subparser.add_argument(
        "--browser",
        type=str,
        default=None,
        help="Extract cookies from browser (e.g. 'chrome', 'firefox')",
    )
    subparser.add_argument(
        "--stream-url",
        type=str,
        default=None,
        help="Provide direct stream URL (for extractors that require it)",
    )


def build_parser(
    handlers: Mapping[str, Callable],
    version: str = __version__,
) -> argparse.ArgumentParser:
    """Build the top-level CLI ArgumentParser wired to the supplied command handlers."""
    parser = argparse.ArgumentParser(
        prog="aural_archive",
        description="Aural Archive: Sonic Archival & Transcription Toolkit",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=CLI_EPILOG,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version}")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # ── init ──
    p_init = subparsers.add_parser("init", help="Initialize a new project")
    p_init.add_argument("project_name", help="Name for the new project")
    p_init.set_defaults(func=handlers["init"])

    # ── capture ──
    p_dl = subparsers.add_parser(
        "capture", help="Acquire audio from digital repositories or local sources"
    )
    _add_capture_arguments(p_dl, constrain_output_format=True)
    p_dl.set_defaults(func=handlers["download"])

    # ── download (legacy alias) ──
    p_dl_leg = subparsers.add_parser("download", help="Alias for 'capture'")
    _add_capture_arguments(p_dl_leg, constrain_output_format=False)
    p_dl_leg.set_defaults(func=handlers["download"])

    # ── transcribe ──
    p_tx = subparsers.add_parser(
        "transcribe", help="Transcribe downloaded audio with faster-whisper / Whisper"
    )
    p_tx.add_argument("--project", "-p", required=True, help="Project name")
    p_tx.add_argument(
        "--model",
        default="large-v3-turbo",
        choices=WHISPER_MODEL_CHOICES,
        help="Whisper model size (default: large-v3-turbo)",
    )
    p_tx.add_argument(
        "--backend",
        default="auto",
        choices=ASR_BACKEND_CHOICES,
        help="ASR backend (default: auto -> faster-whisper if installed)",
    )
    p_tx.add_argument(
        "--prompt",
        type=str,
        default=None,
        help="Optional vocabulary hint / initial prompt for domain terms",
    )
    p_tx.add_argument(
        "--language",
        type=str,
        default=None,
        help="Optional ISO language code (e.g. 'en') to skip auto-detection",
    )
    p_tx.add_argument(
        "--no-vad",
        action="store_true",
        help="Disable Silero VAD silence filtering (faster-whisper only)",
    )
    p_tx.add_argument(
        "--category",
        "-c",
        type=str,
        default=None,
        help="Only transcribe a specific category",
    )
    p_tx.add_argument(
        "--force",
        action="store_true",
        help="Re-transcribe files that already have transcripts",
    )
    p_tx.set_defaults(func=handlers["transcribe"])

    # ── extract ──
    p_ex = subparsers.add_parser("extract", help="Extract clips based on extractions.json")
    p_ex.add_argument("--project", "-p", required=True, help="Project name")
    p_ex.add_argument(
        "--sample-rate",
        type=int,
        default=44100,
        help="WAV sample rate (default: 44100)",
    )
    p_ex.add_argument(
        "--bit-depth",
        type=int,
        choices=BIT_DEPTH_CHOICES,
        default=16,
        help="WAV bit depth (default: 16)",
    )
    p_ex.set_defaults(func=handlers["extract"])

    # ── status ──
    p_st = subparsers.add_parser("status", help="Show project status")
    p_st.add_argument("--project", "-p", required=True, help="Project name")
    p_st.set_defaults(func=handlers["status"])

    # ── journal ──
    p_jo = subparsers.add_parser("journal", help="Inspect and manage acquisition state")
    p_jo.add_argument("--project", "-p", required=True, help="Project name")
    p_jo.add_argument(
        "--retry-failed",
        action="store_true",
        help="Reset failed jobs to pending",
    )
    p_jo.set_defaults(func=handlers["journal"])

    # ── view ──
    p_v = subparsers.add_parser("view", help="View a transcript in the terminal")
    p_v.add_argument("--project", "-p", required=True, help="Project name")
    p_v.add_argument("--file", "-f", help="Relative path to audio file")
    p_v.add_argument("--num", "-n", help="Index of transcript to view")
    p_v.add_argument("--meta", action="store_true", help="Show sidecar metadata context")
    p_v.set_defaults(func=handlers["view"])

    # ── stats ──
    p_stat = subparsers.add_parser("stats", help="Show detailed archival metrics")
    p_stat.add_argument("--project", "-p", required=True, help="Project name")
    p_stat.set_defaults(func=handlers["stats"])

    # ── doctor ──
    p_doc = subparsers.add_parser("doctor", help="Check health of the environment")
    p_doc.set_defaults(func=handlers["doctor"])

    # ── list ──
    p_ls = subparsers.add_parser("list", help="List all projects")
    p_ls.set_defaults(func=handlers["list"])

    # ── dataset ──
    p_ds = subparsers.add_parser(
        "dataset",
        help="Create a training dataset for voice cloning (Piper/GPT-SoVITS)",
    )
    p_ds.add_argument("--project", "-p", required=True, help="Project name")
    p_ds.add_argument(
        "--target",
        "-t",
        required=True,
        help="Name of the person/target (e.g. 'marcus')",
    )
    p_ds.add_argument("--category", "-c", help="Source category to pull from")
    p_ds.add_argument("--model", default="medium", help="Whisper model for audit")
    p_ds.add_argument(
        "--audit-only",
        action="store_true",
        help="Skip slicing, just re-audit existing wavs",
    )
    p_ds.set_defaults(func=handlers["dataset"])

    return parser
