import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .base_extractor import BaseExtractor
from .. import config
from ..headers import get_random_headers
from ..utils import sanitize_filename

class YouTubeExtractor(BaseExtractor):
    """YouTube extraction plugin decoupled from legacy extractors package."""

    name = "youtube"

    _URL_PATTERNS = [
        re.compile(r"(?:https?://)?(?:www\.)?youtube\.com/watch"),
        re.compile(r"(?:https?://)?youtu\.be/"),
        re.compile(r"(?:https?://)?(?:www\.)?youtube\.com/shorts/"),
        re.compile(r"(?:https?://)?(?:www\.)?youtube\.com/playlist"),
        re.compile(r"(?:https?://)?(?:music\.)?youtube\.com/"),
    ]

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return any(p.match(url) for p in cls._URL_PATTERNS)

    def extract(self, url: str, output_dir: str) -> dict:
        """Alias for compatibility with Mission parameters while keeping the download spec."""
        # For this mission, we'll map extract -> download
        return self.download(url, Path(output_dir))

    def download(
        self,
        url: str,
        output_dir: Path,
        sample_rate: int = 44100,
        bit_depth: int = 16,
        output_format: str = "wav",
        title_hint: str = "",
        extra_args: list[str] | None = None,
    ) -> dict | None:
        """
        Acquire audio via yt-dlp, convert to target format with ffmpeg.
        """
        yt_dlp = config.get_yt_dlp()
        ffmpeg = config.get_ffmpeg()
        headers = get_random_headers()

        # Step 1: Download best audio with yt-dlp
        tmp_template = str(output_dir / "%(title)s.%(ext)s")
        cmd_dl = [
            yt_dlp,
            "--no-playlist",
            "-x",
            "--audio-format", "wav",
            "--ffmpeg-location", str(Path(ffmpeg).parent),
            "-o", tmp_template,
            "--no-overwrites",
            "--write-info-json",
            url,
        ]

        if extra_args:
            cmd_dl.extend(extra_args)

        print(f"  [PLUGIN:YT] Acquiring: {url}")
        dl_result = subprocess.run(cmd_dl, capture_output=True, text=True, encoding="utf-8")

        if dl_result.returncode != 0:
            print(f"  ✗  Download FAILED for: {url}")
            return None

        # Find the archived file
        downloaded_file = self._find_latest_file(output_dir)
        if not downloaded_file:
            return None

        # Step 2: Convert to target format
        out_name = sanitize_filename(downloaded_file.stem) + f".{output_format}"
        out_path = output_dir / out_name

        codec_map = {16: "pcm_s16le", 24: "pcm_s24le", 32: "pcm_s32le"}
        codec = codec_map.get(bit_depth, "pcm_s16le")

        cmd_ff = [
            ffmpeg, "-y",
            "-i", str(downloaded_file),
            "-ar", str(sample_rate),
            "-ac", "2",
            "-acodec", codec,
            "-f", output_format,
            str(out_path),
        ]

        subprocess.run(cmd_ff, capture_output=True, text=True, encoding="utf-8")

        if downloaded_file != out_path:
            downloaded_file.unlink()

        duration = self._get_duration(out_path)

        # Generate sidecar
        from ..sidecar import generate_sidecar
        ytdlp_info_file = self._find_info_json(output_dir, out_path.stem)
        sidecar_info = {
            "source_url": url,
            "title": title_hint or out_path.stem,
            "extractor": self.name,
            "format": output_format,
        }
        generate_sidecar(out_path, sidecar_info, ytdlp_info_file)

        return {
            "file": str(out_path.name),
            "source_url": url,
            "title": title_hint or out_path.stem,
            "duration_seconds": round(duration, 2),
            "sample_rate": sample_rate,
            "bit_depth": bit_depth,
            "format": output_format,
            "downloaded_at": datetime.now(timezone.utc).isoformat(),
            "extractor": self.name,
            "sidecar": str(out_path.with_suffix(".info.json").name),
        }

    @staticmethod
    def _find_latest_file(directory: Path) -> Path | None:
        files = [f for f in directory.iterdir() if f.is_file() and f.suffix.lower() not in {".json", ".db"}]
        return max(files, key=lambda f: f.stat().st_mtime) if files else None

    @staticmethod
    def _find_info_json(directory: Path, stem: str) -> Path | None:
        candidates = list(directory.glob("*.info.json"))
        for c in candidates:
            if stem in c.stem: return c
        return max(candidates, key=lambda f: f.stat().st_mtime) if candidates else None

    @staticmethod
    def _get_duration(path: Path) -> float:
        ffprobe = config.get_ffprobe()
        cmd = [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        try: return float(res.stdout.strip())
        except: return 0.0
