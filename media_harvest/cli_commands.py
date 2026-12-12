"""Project initialization and core pipeline command handlers for Aural Archive."""
from __future__ import annotations

import json
import sys
from typing import Callable, Optional, Sequence

from . import config
from .cli_templates import EXAMPLE_EXTRACTIONS, EXAMPLE_PRESETS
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
from .transcribe import batch_transcribe


def initialize_project(
    project: str,
    overwrite_prompt: Optional[Callable[[str], str]] = None,
) -> bool:
    """Create project folders and starter JSON templates.

    Returns True when templates were written, False if user declined overwrite.
    """
    project_dir = config.get_project_dir(project)
    prompt_fn = overwrite_prompt if overwrite_prompt is not None else input

    if project_dir.exists():
        print(f"  ⚠  Project '{project}' already exists at {project_dir}")
        response = prompt_fn("  Overwrite template files? (y/n): ").strip().lower()
        if response != "y":
            return False

    project_dir.mkdir(parents=True, exist_ok=True)
    config.get_project_output_dir(project).mkdir(parents=True, exist_ok=True)
    config.get_project_samples_dir(project).mkdir(parents=True, exist_ok=True)

    presets_file = config.get_project_presets_file(project)
    with open(presets_file, "w", encoding="utf-8") as f:
        json.dump(EXAMPLE_PRESETS, f, indent=2, ensure_ascii=False)

    extractions_file = config.get_project_extractions_file(project)
    with open(extractions_file, "w", encoding="utf-8") as f:
        json.dump(EXAMPLE_EXTRACTIONS, f, indent=2, ensure_ascii=False)

    return True


def cmd_init(args) -> None:
    """Initialize a new project with template files."""
    project = args.project_name
    if not initialize_project(project):
        return

    project_dir = config.get_project_dir(project)
    print(f"\n  ✓  Project '{project}' initialized at:")
    print(f"     {project_dir}")
    print("\n  Project structure:")
    print(f"     {project}/")
    print("     ├── presets.json       ← Edit: define archival acquisition parameters")
    print("     ├── extractions.json   ← Edit: define which clips to cut (after analysis)")
    print("     ├── output/            ← Archived recordings land here")
    print("     └── samples/           ← Extracted clips land here")
    print("\n  Next steps (Research Workflow):")
    print("     1. Edit presets.json with your target parameters")
    print(f"     2. python -m media_harvest capture --project {project} --search")
    print(f"     3. python -m media_harvest transcribe --project {project}")
    print(f"     4. python -m media_harvest view --project {project} --num 1")
    print("     5. Edit extractions.json with timestamps for curated samples")
    print(f"     6. python -m media_harvest extract --project {project}")
    print(f"     7. python -m media_harvest stats --project {project}")


def validate_category(category: Optional[str], cat_ids: Sequence[str]) -> bool:
    """Return True when category is None or present in ``cat_ids``."""
    return category is None or category in cat_ids


def cmd_download(
    args,
    *,
    load_presets_fn=load_presets,
    ensure_output_dirs_fn=ensure_output_dirs,
    get_category_ids_fn=get_category_ids,
    mode_search_fn=mode_search,
    mode_batch_fn=mode_batch,
    mode_url_fn=mode_url,
    load_manifest_fn=load_manifest,
) -> None:
    """Acquire audio from digital repositories."""
    project = args.project
    presets = load_presets_fn(project)
    ensure_output_dirs_fn(project, presets)

    cat_ids = get_category_ids_fn(presets)
    category = args.category if args.category else None

    if not validate_category(category, cat_ids):
        print(f"ERROR: Category '{category}' not found in presets.")
        print(f"Available categories: {', '.join(cat_ids)}")
        sys.exit(1)

    print("=" * 70)
    print("  AURAL ARCHIVE — ACQUIRE")
    print(f"  Project: {project}")
    print(
        f"  Output: {args.output_format.upper()} PCM {args.bit_depth}-bit, "
        f"{args.sample_rate} Hz, Stereo"
    )
    print("=" * 70)

    if args.search:
        mode_search_fn(
            project,
            presets,
            category,
            args.max_results,
            args.max_duration,
            args.sample_rate,
            args.bit_depth,
            args.dry_run,
            browser=args.browser,
        )
    elif args.batch:
        mode_batch_fn(
            project,
            presets,
            category,
            args.max_results,
            args.max_duration,
            args.sample_rate,
            args.bit_depth,
            args.dry_run,
            browser=args.browser,
        )
    elif args.url:
        mode_url_fn(
            project,
            presets,
            args.url,
            category,
            args.sample_rate,
            args.bit_depth,
            args.dry_run,
            browser=args.browser,
            stream_url=args.stream_url,
        )
    else:
        print("ERROR: Specify --search, --batch, or --url <URL>")
        sys.exit(1)

    print("\n  Pipeline complete.")
    manifest = load_manifest_fn(project)
    if manifest:
        print(f"  Total files in manifest: {len(manifest)}")


def cmd_transcribe(args, *, batch_transcribe_fn=batch_transcribe) -> None:
    """Transcribe all downloaded audio in a project."""
    batch_transcribe_fn(
        project=args.project,
        model_size=args.model,
        category=args.category,
        force=args.force,
        backend=args.backend,
        initial_prompt=args.prompt,
        language=args.language,
        vad_filter=not args.no_vad,
    )


def cmd_extract(args, *, run_extraction_fn=run_extraction) -> None:
    """Extract samples based on extractions.json."""
    run_extraction_fn(
        project=args.project,
        sample_rate=args.sample_rate,
        bit_depth=args.bit_depth,
    )


def cmd_dataset(
    args,
    *,
    prepare_target_fn=prepare_target,
    audit_dataset_fn=audit_dataset,
) -> None:
    """Create a training dataset for TTS models."""
    if args.audit_only:
        audit_dataset_fn(args.project, args.target, model_size=args.model)
    else:
        prepare_target_fn(
            args.project,
            args.target,
            category=args.category,
            model_size=args.model,
        )
