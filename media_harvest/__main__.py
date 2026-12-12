"""
Aural Archive — Unified CLI
============================
Entry point for all aural-archive operations.

Usage:
    python -m media_harvest init <project>
    python -m media_harvest download --project <name> [--search|--batch|--url <URL>]
    python -m media_harvest transcribe --project <name> [--model base]
    python -m media_harvest extract --project <name>
    python -m media_harvest status --project <name>
"""

import sys

from . import __version__, config
from .cli_commands import (
    cmd_dataset as _cmd_dataset,
    cmd_download as _cmd_download,
    cmd_extract as _cmd_extract,
    cmd_init,
    cmd_transcribe as _cmd_transcribe,
    initialize_project,
    validate_category,
)
from .cli_parser import build_parser
from .cli_reporting import (
    classify_archival_level,
    cmd_doctor,
    cmd_journal as _cmd_journal,
    cmd_list,
    cmd_stats as _cmd_stats,
    cmd_status as _cmd_status,
    cmd_view as _cmd_view,
    collect_environment_health,
    collect_project_stats,
    compute_archival_milestones,
    count_defined_clips,
    find_sidecar_metadata,
    list_projects_summary,
    resolve_transcript_entry,
)
from .cli_templates import (
    DISCLAIMER_LINES,
    EXAMPLE_EXTRACTIONS,
    EXAMPLE_PRESETS,
    SPLASH,
    discover_plugins,
)
from .dataset import audit_dataset, prepare_target
from .download import (
    ensure_output_dirs,
    get_category_ids,
    load_manifest,
    load_presets,
    mode_batch,
    mode_search,
    mode_url,
)
from .extract import run_extraction
from .state import StateManager
from .transcribe import batch_transcribe, load_transcripts

# Dynamically load extractors from plugins/
loaded_plugins = discover_plugins()


def cmd_download(args):
    """Acquire audio from digital repositories."""
    _cmd_download(
        args,
        load_presets_fn=load_presets,
        ensure_output_dirs_fn=ensure_output_dirs,
        get_category_ids_fn=get_category_ids,
        mode_search_fn=mode_search,
        mode_batch_fn=mode_batch,
        mode_url_fn=mode_url,
        load_manifest_fn=load_manifest,
    )


def cmd_transcribe(args):
    """Transcribe all downloaded audio in a project."""
    _cmd_transcribe(args, batch_transcribe_fn=batch_transcribe)


def cmd_extract(args):
    """Extract samples based on extractions.json."""
    _cmd_extract(args, run_extraction_fn=run_extraction)


def cmd_dataset(args):
    """Create a training dataset for TTS models."""
    _cmd_dataset(
        args,
        prepare_target_fn=prepare_target,
        audit_dataset_fn=audit_dataset,
    )


def cmd_status(args):
    """Show status of a project."""
    _cmd_status(
        args,
        load_manifest_fn=load_manifest,
        load_transcripts_fn=load_transcripts,
    )


def cmd_journal(args):
    """Inspect and manage the acquisition journal."""
    _cmd_journal(args, state_manager_cls=StateManager)


def cmd_view(args):
    """View a transcript in the terminal."""
    _cmd_view(args, load_transcripts_fn=load_transcripts)


def cmd_stats(args):
    """Show detailed archival metrics for a project."""
    _cmd_stats(
        args,
        load_manifest_fn=load_manifest,
        load_transcripts_fn=load_transcripts,
    )


def main():
    parser = build_parser(
        handlers={
            "init": cmd_init,
            "download": cmd_download,
            "transcribe": cmd_transcribe,
            "extract": cmd_extract,
            "status": cmd_status,
            "journal": cmd_journal,
            "view": cmd_view,
            "stats": cmd_stats,
            "doctor": cmd_doctor,
            "list": cmd_list,
            "dataset": cmd_dataset,
        },
        version=__version__,
    )

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    # Global Disclaimer & Splash
    print(SPLASH)
    print(f"{'-' * 70}")
    for line in DISCLAIMER_LINES:
        print(line)
    print(f"{'-' * 70}")

    args.func(args)


if __name__ == "__main__":
    main()
