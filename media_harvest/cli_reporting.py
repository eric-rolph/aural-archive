"""Project reporting, archival metrics, transcript viewing, and health checks."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import config
from .download import load_manifest
from .state import StateManager
from .transcribe import load_transcripts
from .utils import format_duration

AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac"}

JOURNAL_STATUS_STYLES: Dict[str, str] = {
    "completed": "[green]COMPLETED[/]",
    "failed": "[red]FAILED[/]",
    "in_progress": "[yellow]IN_PROGRESS[/]",
    "pending": "[dim]PENDING[/]",
}


def compute_archival_milestones(
    manifest_count: int,
    transcript_count: int,
    extractions_file: Path,
) -> List[str]:
    """Compute archival progress milestones for a project."""
    milestones: List[str] = []
    if manifest_count >= 1:
        milestones.append("Preservation Started 🏺")
    if transcript_count >= 1:
        milestones.append("Voices Documented 📜")
    if extractions_file.exists() and extractions_file.stat().st_size > 100:
        milestones.append("Knowledge Synthesized 🧠")
    return milestones


def classify_archival_level(total_duration_sec: float) -> str:
    """Map total preserved audio duration in seconds to an archivist rank."""
    level = "Novice Archivist"
    if total_duration_sec > 3600:
        level = "Sonic Researcher"
    if total_duration_sec > 36000:
        level = "Master Preserver"
    if total_duration_sec > 360000:
        level = "Guardian of Sound"
    return level


def count_defined_clips(extractions: Dict[str, Any]) -> int:
    """Count total defined clips across all extraction categories."""
    return sum(
        len(source.get("clips", []))
        for sources in extractions.values()
        for source in sources
    )


def resolve_transcript_entry(
    transcripts: Dict[str, Any],
    file_arg: Optional[str] = None,
    num_arg: Optional[str] = None,
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Look up a transcript entry by relative path or 1-based index string."""
    if file_arg:
        return file_arg, transcripts.get(file_arg)
    if num_arg:
        try:
            idx = int(num_arg) - 1
        except (TypeError, ValueError):
            return "", None
        keys = list(transcripts.keys())
        if 0 <= idx < len(keys):
            path = keys[idx]
            return path, transcripts[path]
    return "", None


def find_sidecar_metadata(output_dir: Path, rel_path: str) -> Optional[Dict[str, Any]]:
    """Locate and load the ``.info.json`` sidecar for an archived audio path."""
    direct_path = output_dir / Path(rel_path).with_suffix(".info.json")
    if direct_path.exists():
        with open(direct_path, "r", encoding="utf-8") as f:
            return json.load(f)

    if output_dir.exists():
        for cat in output_dir.iterdir():
            if cat.is_dir():
                candidate = cat / Path(rel_path).with_suffix(".info.json")
                if candidate.exists():
                    with open(candidate, "r", encoding="utf-8") as f:
                        return json.load(f)
    return None


def collect_project_stats(
    project: str,
    *,
    load_manifest_fn=load_manifest,
    load_transcripts_fn=load_transcripts,
) -> Optional[Dict[str, Any]]:
    """Aggregate archival storage, duration, source, and language metrics."""
    manifest = load_manifest_fn(project)
    if not manifest:
        return None

    transcripts = load_transcripts_fn(project)
    output_dir = config.get_project_output_dir(project)
    total_size_bytes = 0
    total_duration_sec = 0.0
    extractors: Dict[str, int] = {}
    languages: Dict[str, int] = {}

    for entry in manifest:
        total_duration_sec += entry.get("duration_seconds", 0)
        ext = entry.get("extractor", "unknown")
        extractors[ext] = extractors.get(ext, 0) + 1

        rel_path = entry.get("file", "")
        path = output_dir / rel_path
        if not path.exists() and entry.get("category"):
            path = output_dir / entry["category"] / rel_path
        if path.exists():
            total_size_bytes += path.stat().st_size

    for entry in transcripts.values():
        lang = entry.get("language", "unknown")
        languages[lang] = languages.get(lang, 0) + 1

    return {
        "manifest_count": len(manifest),
        "transcript_count": len(transcripts),
        "total_size_bytes": total_size_bytes,
        "total_duration_sec": total_duration_sec,
        "level": classify_archival_level(total_duration_sec),
        "extractors": extractors,
        "languages": languages,
    }


def list_projects_summary(
    projects_dir: Optional[Path] = None,
) -> Optional[List[Dict[str, Any]]]:
    """Return sorted non-hidden project summaries, or None if projects dir is absent."""
    resolved = projects_dir if projects_dir is not None else config.PROJECTS_DIR
    if not resolved.exists():
        return None

    results: List[Dict[str, Any]] = []
    for entry in sorted(resolved.iterdir()):
        if entry.is_dir() and not entry.name.startswith(".") and not entry.name.startswith("_"):
            manifest: List[Any] = []
            manifest_file = entry / "output" / "manifest.json"
            if manifest_file.exists():
                with open(manifest_file, "r", encoding="utf-8") as f:
                    manifest = json.load(f)
            results.append({"name": entry.name, "captures": len(manifest)})
    return results


def detect_cuda_info() -> str:
    """Detect CUDA device name via PyTorch if installed and available."""
    try:
        import torch

        if torch.cuda.is_available():
            return f"CUDA ({torch.cuda.get_device_name(0)})"
    except ImportError:
        pass
    return "CPU"


def collect_environment_health() -> List[Dict[str, str]]:
    """Inspect external binaries, API keys, and ASR backends for ``doctor``."""
    rows: List[Dict[str, str]] = []

    ffmpeg = config.get_ffmpeg()
    if ffmpeg and Path(ffmpeg).exists():
        rows.append({"component": "FFmpeg", "status": "[green]✓ READY[/]", "details": ffmpeg})
    else:
        rows.append(
            {
                "component": "FFmpeg",
                "status": "[red]✗ MISSING[/]",
                "details": "Required for audio conversion",
            }
        )

    ytdlp = config.get_yt_dlp()
    if ytdlp and Path(ytdlp).exists():
        rows.append({"component": "yt-dlp", "status": "[green]✓ READY[/]", "details": ytdlp})
    else:
        rows.append(
            {
                "component": "yt-dlp",
                "status": "[red]✗ MISSING[/]",
                "details": "Required for acquisition",
            }
        )

    from dotenv import load_dotenv

    load_dotenv()
    if os.getenv("GEMINI_API_KEY"):
        rows.append(
            {
                "component": "Gemini API",
                "status": "[green]✓ LINKED[/]",
                "details": "KEY FOUND (.env)",
            }
        )
    else:
        rows.append(
            {
                "component": "Gemini API",
                "status": "[yellow]⚠ OPTIONAL[/]",
                "details": "Missing (Required for Vision Transcripts)",
            }
        )

    cuda_info = detect_cuda_info()

    try:
        import faster_whisper  # noqa: F401

        rows.append(
            {
                "component": "faster-whisper",
                "status": "[green]✓ INSTALLED[/]",
                "details": f"Primary ASR backend ({cuda_info}, Silero VAD)",
            }
        )
    except ImportError:
        rows.append(
            {
                "component": "faster-whisper",
                "status": "[yellow]⚠ MISSING[/]",
                "details": "Recommended: 'pip install faster-whisper'",
            }
        )

    try:
        import whisper  # noqa: F401

        rows.append(
            {
                "component": "openai-whisper",
                "status": "[green]✓ INSTALLED[/]",
                "details": f"Fallback / dataset audit ({cuda_info})",
            }
        )
    except ImportError:
        rows.append(
            {
                "component": "openai-whisper",
                "status": "[red]✗ MISSING[/]",
                "details": "Run 'pip install openai-whisper'",
            }
        )

    return rows


# ─────────────────────────────────────────────────────────────────────────────
# Rich CLI Commands
# ─────────────────────────────────────────────────────────────────────────────


def cmd_status(
    args,
    *,
    load_manifest_fn=load_manifest,
    load_transcripts_fn=load_transcripts,
) -> None:
    """Show status of a project."""
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()
    project = args.project
    project_dir = config.get_project_dir(project)

    if not project_dir.exists():
        console.print(f"\n  [red]✗[/] Project '{project}' not found.")
        return

    console.print(Panel(f"[bold blue]PROJECT ANALYSIS:[/] [green]{project}[/]", expand=False))

    presets_file = config.get_project_presets_file(project)
    if presets_file.exists():
        with open(presets_file, "r", encoding="utf-8") as f:
            presets = json.load(f)
        cats = presets.get("categories", {})
        console.print(f"\n  [bold]📋 Categories:[/] {len(cats)}")
        for cat_id, cat in cats.items():
            terms = len(cat.get("search_terms", []))
            console.print(f"     • [cyan]{cat_id}[/]: {cat.get('label', '')} ({terms} terms)")
    else:
        console.print("\n  [yellow]⚠[/] No [dim]presets.json[/] found")

    output_dir = config.get_project_output_dir(project)
    manifest = load_manifest_fn(project)
    console.print(f"\n  [bold]⬇  Archived Files:[/] {len(manifest)}")

    if output_dir.exists():
        cat_table = Table(box=None, show_header=False)
        for cat_dir in sorted(output_dir.iterdir()):
            if cat_dir.is_dir():
                audio_files = [
                    f
                    for f in cat_dir.iterdir()
                    if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
                ]
                if audio_files:
                    total_mb = sum(f.stat().st_size for f in audio_files) / (1024 * 1024)
                    cat_table.add_row(
                        f"     • [cyan]{cat_dir.name}[/]:",
                        f"{len(audio_files)} files",
                        f"({total_mb:.1f} MB)",
                    )
        if cat_table.row_count:
            console.print(cat_table)

    transcripts = load_transcripts_fn(project)
    console.print(f"\n  [bold]🎙  Transcripts:[/] {len(transcripts)} files")

    extractions_file = config.get_project_extractions_file(project)
    if extractions_file.exists():
        with open(extractions_file, "r", encoding="utf-8") as f:
            extractions = json.load(f)
        total_clips = count_defined_clips(extractions)
        console.print(
            f"\n  [bold]✂️  Extraction Map:[/] {len(extractions)} categories, "
            f"[green]{total_clips}[/] clips defined"
        )
    else:
        console.print("\n  [bold]✂️  Extraction Map:[/] [dim]No extractions.json yet[/]")

    samples_dir = config.get_project_samples_dir(project)
    if samples_dir.exists():
        sample_wavs = list(samples_dir.rglob("*.wav"))
        if sample_wavs:
            total_mb = sum(f.stat().st_size for f in sample_wavs) / (1024 * 1024)
            console.print(
                f"\n  [bold]🎵  Curated Samples:[/] [green]{len(sample_wavs)}[/] clips "
                f"({total_mb:.1f} MB)"
            )
        else:
            console.print("\n  [bold]🎵  Curated Samples:[/] [dim]none extracted yet[/]")

    milestones = compute_archival_milestones(len(manifest), len(transcripts), extractions_file)
    if milestones:
        console.print("\n  [bold magenta]✨ ARCHIVAL MILESTONES:[/]")
        for milestone in milestones:
            console.print(f"     [bold reverse white]  [/] [italic]{milestone}[/]")

    print()


def cmd_journal(args, *, state_manager_cls=StateManager) -> None:
    """Inspect and manage the acquisition journal."""
    from rich.console import Console
    from rich.table import Table

    console = Console()
    project = args.project

    with state_manager_cls(project) as state:
        if args.retry_failed:
            state.reset_failed()
            console.print(
                "\n  [bold green]✓[/] Reset all [red]failed[/] jobs to [yellow]pending[/].\n"
            )
            return

        jobs = state.get_all()
        if not jobs:
            console.print(f"\n  [yellow]⚠[/] Journal is empty for project '{project}'.")
            return

        table = Table(title=f"Acquisition Journal: {project}")
        table.add_column("Status", style="bold")
        table.add_column("Title")
        table.add_column("Category")
        table.add_column("Extractor")
        table.add_column("Details")

        for job in jobs:
            status = JOURNAL_STATUS_STYLES.get(job["status"], job["status"])
            details = job["result_file"] if job["status"] == "completed" else (job["error"] or "")
            table.add_row(
                status,
                job["title"] or "Unknown",
                job["category"] or "",
                job["extractor"] or "",
                details,
            )

        console.print(table)
        counts = state.get_counts()
        console.print(
            f"\n  [bold]Summary:[/] {counts.get('completed', 0)} done, "
            f"{counts.get('failed', 0)} failed, "
            f"{counts.get('pending', 0)} pending\n"
        )


def cmd_view(args, *, load_transcripts_fn=load_transcripts) -> None:
    """View a transcript in the terminal."""
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()
    project = args.project
    transcripts = load_transcripts_fn(project)

    if not transcripts:
        console.print(
            f"\n  [yellow]⚠[/] No transcripts found for project '{project}'. "
            "Run 'transcribe' first."
        )
        return

    if not args.file and not args.num:
        table = Table(title=f"Transcripts: {project}")
        table.add_column("#", justify="right", style="dim")
        table.add_column("File")
        table.add_column("Lang")
        table.add_column("Segments")

        for idx, (rel_path, data) in enumerate(transcripts.items(), 1):
            table.add_row(
                str(idx),
                rel_path,
                data.get("language", "??"),
                str(data.get("segment_count", 0)),
            )
        console.print(table)
        console.print(
            "\n  [dim]Use --file <path> or --num <index> to view a specific transcript.[/]"
        )
        return

    path, target = resolve_transcript_entry(transcripts, file_arg=args.file, num_arg=args.num)
    if not target:
        console.print("\n  [red]✗[/] Transcript not found.")
        return

    output_dir = config.get_project_output_dir(project)
    txt_path = output_dir / Path(path).with_suffix(".txt")

    if txt_path.exists():
        with open(txt_path, "r", encoding="utf-8") as f:
            content = f.read()

        console.print(Panel(f"[bold green]TRANSCRIPT:[/] {path}", expand=False))
        console.print(content)

        if args.meta:
            meta_data = find_sidecar_metadata(output_dir, path)
            if meta_data is not None:
                from rich.syntax import Syntax

                console.print(Panel("[bold cyan]ARCHIVAL CONTEXT (Sidecar):[/]", expand=False))
                console.print(Syntax(json.dumps(meta_data, indent=2), "json", theme="monokai"))
    else:
        console.print(Panel(f"[bold green]TRANSCRIPT (Manifest Only):[/] {path}", expand=False))
        console.print(target.get("text", "(no text)"))


def cmd_stats(
    args,
    *,
    load_manifest_fn=load_manifest,
    load_transcripts_fn=load_transcripts,
) -> None:
    """Show detailed archival metrics for a project."""
    from rich.columns import Columns
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()
    project = args.project
    metrics = collect_project_stats(
        project,
        load_manifest_fn=load_manifest_fn,
        load_transcripts_fn=load_transcripts_fn,
    )

    if metrics is None:
        console.print(f"\n  [yellow]⚠[/] No archival data found for project '{project}'.")
        return

    console.print(Panel(f"[bold magenta]ARCHIVAL METRICS:[/] {project}", expand=False))

    ov_table = Table(box=None)
    ov_table.add_column("Metric", style="bold cyan")
    ov_table.add_column("Value")

    ov_table.add_row("Total Preservation Time:", format_duration(metrics["total_duration_sec"]))
    ov_table.add_row(
        "Total Storage Occupied:", f"{metrics['total_size_bytes'] / (1024**3):.2f} GB"
    )
    ov_table.add_row("Captured Artifacts:", f"{metrics['manifest_count']}")
    ov_table.add_row("Transcribed Artifacts:", f"{metrics['transcript_count']}")
    console.print(ov_table)

    console.print(f"  [bold magenta]LEVEL:[/] [italic underline]{metrics['level']}[/]\n")

    col1, col2 = Table(box=None), Table(box=None)
    col1.add_column("Source Repositories", style="bold")
    col2.add_column("Linguistic Diversity", style="bold")

    for ext, count in sorted(metrics["extractors"].items(), key=lambda x: x[1], reverse=True):
        col1.add_row(f"{ext.capitalize()}", f"{count}")

    for lang, count in sorted(metrics["languages"].items(), key=lambda x: x[1], reverse=True):
        col2.add_row(f"{lang.upper()}", f"{count}")

    console.print(Columns([col1, col2]))
    console.print()


def cmd_doctor(args) -> None:
    """Check health of the archival environment."""
    from rich.console import Console
    from rich.table import Table

    console = Console()
    table = Table(title="Aural Archive — Environment Health Check")
    table.add_column("Component", style="cyan")
    table.add_column("Status", justify="center")
    table.add_column("Path / Details", style="dim")

    for row in collect_environment_health():
        table.add_row(row["component"], row["status"], row["details"])

    console.print()
    console.print(table)
    console.print("\n  [dim]Check README for setup instructions if components are missing.[/]\n")


def cmd_list(args) -> None:
    """List all projects."""
    from rich.console import Console
    from rich.table import Table

    console = Console()
    console.print("\n  [bold blue]Aural Archive[/] — [dim]Archival Projects[/]")

    projects = list_projects_summary()
    if projects is None:
        console.print(
            "  [yellow]⚠[/] No projects found. Create one with: "
            "[cyan]python -m media_harvest init <name>[/]"
        )
        return

    if not projects:
        console.print("  [yellow]⚠[/] No projects found.")
        console.print()
        return

    table = Table(box=None, show_header=False)
    for project in projects:
        table.add_row(f"  • [cyan]{project['name']}[/]", f"({project['captures']} captures)")
    console.print(table)
    console.print()
