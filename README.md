# Aural Archive

CLI toolkit for capturing, transcribing, and slicing audio recordings into structured project directories. Built for field recordings, spoken-word archives, and sample collection, with SQLite job tracking and JSON sidecar metadata.

## What It Does

- **Project-based capture**: Organize audio acquisitions into isolated directories under `projects/`, driven by `presets.json` queries or individual URLs.
- **Pluggable extractors**: Dispatches URLs through `BaseExtractor` subclasses in `media_harvest/extractors/` (`youtube`, `kanopy`, and a `generic` fallback via `yt-dlp`).
- **SQLite job journal**: Tracks every acquisition in `projects/<name>/output/.harvest_state.db` (`pending`, `in_progress`, `completed`, `failed`) for crash recovery and idempotent reruns.
- **Time-coded transcription**: Runs `faster-whisper` (CTranslate2 with Silero VAD, CUDA when available) or `openai-whisper` locally, with optional YouTube caption fetch and Gemini visual transcription (`GEMINI_API_KEY`).
- **Sidecar metadata and slicing**: Writes `.info.json` metadata alongside captured audio, extracts clip ranges listed in `extractions.json`, and builds sliced datasets for Piper or GPT-SoVITS voice training.

## Quick Start

### 1. Setup

```powershell
git clone https://github.com/eric-rolph/aural-archive.git
cd aural-archive
.\setup.ps1
.\venv\Scripts\Activate.ps1
```

### 2. Initialize a Project

```powershell
python -m media_harvest init archival-study-001
```

### 3. Capture Audio

```powershell
# Interactive search and selection
python -m media_harvest capture -p archival-study-001 --search

# Batch capture from presets.json or capture a single URL
python -m media_harvest capture -p archival-study-001 --batch
python -m media_harvest capture -p archival-study-001 --url "https://..."
```

### 4. Transcribe

```powershell
python -m media_harvest transcribe -p archival-study-001
```

Defaults to `--backend auto` (`faster-whisper` if installed, otherwise `whisper`) and `--model large-v3-turbo`.

### 5. Inspect and Extract

```powershell
# Print transcript and sidecar metadata in the terminal
python -m media_harvest view -p archival-study-001 --num 1 --meta

# Check project counts and disk usage
python -m media_harvest stats -p archival-study-001

# Slice clips defined in extractions.json
python -m media_harvest extract -p archival-study-001
```

## CLI Reference

| Command | Description |
|---|---|
| `init <name>` | Create a new project with `presets.json` and `extractions.json` templates |
| `capture -p <name>` | Capture audio (`--search`, `--batch`, or `--url <URL>`; legacy alias: `download`) |
| `journal -p <name>` | Inspect acquisition job states (`--retry-failed` resets failed jobs) |
| `transcribe -p <name>` | Generate time-coded transcripts (`--model`, `--backend`, `--language`, `--prompt`, `--no-vad`, `--force`) |
| `view -p <name>` | Display a transcript in the terminal (`--num`, `--file`, `--meta`) |
| `status -p <name>` | Show current project status |
| `stats -p <name>` | Show file counts and storage metrics |
| `extract -p <name>` | Cut WAV clips from `extractions.json` (`--sample-rate`, `--bit-depth`) |
| `dataset -p <name> -t <target>` | Slice and audit a voice-training dataset (`--category`, `--model`, `--audit-only`) |
| `doctor` | Check installed dependencies (FFmpeg, yt-dlp, ASR backends) |
| `list` | List all projects under `projects/` |

## Project Structure

```text
aural-archive/
├── media_harvest/           # Core CLI, extractors, transcription, state journal
├── projects/                # Per-project archives
│   └── <project-name>/
│       ├── presets.json     # Capture search presets
│       ├── extractions.json # Clip time-range definitions
│       ├── output/          # Captured audio, transcripts, .info.json, .harvest_state.db
│       └── samples/         # Extracted clips
├── tests/                   # Unit tests (pytest)
├── LICENSE.md               # MIT License
├── NOTICE.md                # Ethical Archival Research Notice
├── setup.ps1
└── README.md
```

## Legal and Ethical Use

Use this tool only with public-domain material or recordings you have permission to capture and archive. You are responsible for complying with applicable copyright law and the Terms of Service of any source you access.

## License

MIT License. See [LICENSE.md](./LICENSE.md) and [NOTICE.md](./NOTICE.md).
