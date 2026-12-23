# Aural Archive

A command-line tool that saves audio from YouTube, transcribes it on your own machine and cuts it into clips. Each project gets its own folder. Built for field recordings, spoken-word archives and sample collection.

> [!IMPORTANT]
> Use this tool only with public-domain material or recordings you have permission to capture and archive. See [Legal and ethical use](#legal-and-ethical-use).

## What it does

- **Captures audio** from a YouTube link, or from searches you save in a project's `presets.json`.
- **Transcribes** with time codes, using `faster-whisper` (with Silero voice detection, and CUDA when available) or `openai-whisper`. Both run locally.
- **Cuts clips** at the times you list in `extractions.json`.
- **Builds voice-training datasets** in the layouts Piper and GPT-SoVITS use.
- **Remembers its work.** An SQLite journal in `projects/<name>/output/.harvest_state.db` tracks each download (`pending`, `in_progress`, `completed` or `failed`), so a rerun skips what is done. An `.info.json` file beside each recording keeps its title and source.

You can also use your own recordings. After step 2 below, copy them into `projects/<name>/output/<category>/` and go to step 4. It reads WAV, MP3, FLAC, M4A, Opus and Ogg files.

## Quick start

You need Windows PowerShell, Python (the automated tests run on 3.11 and 3.12) and [FFmpeg](https://ffmpeg.org/) on your `PATH`.

### 1. Set up

```powershell
git clone https://github.com/eric-rolph/aural-archive.git
cd aural-archive
.\setup.ps1
.\venv\Scripts\Activate.ps1
python -m media_harvest doctor
```

`setup.ps1` creates `venv`, installs `requirements.txt` and copies `.env.example` to `.env`. On another system, do those steps by hand. `doctor` shows what is installed and what is missing. If FFmpeg is somewhere unusual, set `FFMPEG_PATH` and `FFPROBE_PATH` in `.env`.

### 2. Create a project

```powershell
python -m media_harvest init archival-study-001
```

### 3. Capture audio

```powershell
# One YouTube link
python -m media_harvest capture -p archival-study-001 --url "https://..."

# Search with the terms in presets.json, then pick from the results
python -m media_harvest capture -p archival-study-001 --search

# Take the top results for every search term without asking
python -m media_harvest capture -p archival-study-001 --batch
```

Edit the search terms in `presets.json` before you search. Searches skip recordings longer than 10 minutes unless you raise `--max-duration` (in seconds). Add `--dry-run` to see results without downloading.

### 4. Transcribe

```powershell
python -m media_harvest transcribe -p archival-study-001
```

Defaults to `--backend auto` (`faster-whisper` if installed, otherwise `whisper`) and `--model large-v3-turbo`. Each transcript is a `.txt` file beside its recording.

### 5. Read it and cut clips

```powershell
# Print transcript and sidecar metadata in the terminal
python -m media_harvest view -p archival-study-001 --num 1 --meta

# Check project counts and disk usage
python -m media_harvest stats -p archival-study-001

# Slice the clips defined in extractions.json
python -m media_harvest extract -p archival-study-001
```

Clips are saved in the project's `samples/` folder.

## CLI reference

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

Run `python -m media_harvest <command> --help` for every option.

## Not connected yet

These parts are in the code, but no command uses them:

- Extractors for Kanopy and for other sites through `yt-dlp` (`media_harvest/extractors/`). `capture` accepts YouTube links only.
- Fetching YouTube captions, and transcribing what a video shows with Gemini (`GEMINI_API_KEY`), in `media_harvest/transcribe.py`.

## Project structure

```text
aural-archive/
├── media_harvest/           # Core CLI, extractors, transcription, state journal
├── projects/                # Per-project archives
│   └── <project-name>/
│       ├── presets.json     # Capture search presets
│       ├── extractions.json # Clip time-range definitions
│       ├── output/          # Captured audio, transcripts, .info.json, .harvest_state.db
│       ├── samples/         # Extracted clips
│       └── datasets/        # Voice-training sets
├── tests/                   # Unit tests (pytest)
├── LICENSE.md               # MIT License
├── NOTICE.md                # Ethical Archival Research Notice
├── setup.ps1
└── README.md
```

## Legal and ethical use

Use this tool only with public-domain material or recordings you have permission to capture and archive. You are responsible for complying with applicable copyright law and the Terms of Service of any source you access.

## License

MIT License. See [LICENSE.md](./LICENSE.md) and [NOTICE.md](./NOTICE.md).
