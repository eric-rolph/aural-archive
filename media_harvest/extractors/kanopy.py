"""
Aural Archive — Kanopy Extractor
==================================
Handles archival capture from Kanopy. Requires valid session cookies.
"""

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .. import config
from ..headers import get_random_headers
from ..utils import sanitize_filename
from .base import BaseExtractor


class KanopyExtractor(BaseExtractor):
    """Extractor for Kanopy videos."""

    name = "kanopy"

    _URL_PATTERNS = [
        re.compile(r"kanopy\.com/.*(?:video|watch)/(\d+)"),
    ]

    def extract_info(self, url: str) -> dict:
        """
        Fetch video metadata. 
        Note: Kanopy metadata is hard to get without cookies or scraping.
        For now, we return minimal info.
        """
        match = self._URL_PATTERNS[0].search(url)
        video_id = match.group(1) if match else "unknown"
        
        return {
            "id": video_id,
            "title": f"Kanopy Video {video_id}",
            "url": url,
            "extractor": self.name,
        }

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
        Acquire audio via ffmpeg from HLS stream.
        """
        ffmpeg = config.get_ffmpeg()
        
        # We need a stream URL. If the user provided one in extra_args, use it.
        # Otherwise, we might need a more complex way to get it.
        stream_url = None
        if extra_args:
            for i, arg in enumerate(extra_args):
                if arg == "--stream-url" and i + 1 < len(extra_args):
                    stream_url = extra_args[i + 1]
                    break
        
        if not stream_url:
            print("  ⚠  Kanopy requires a direct stream URL (extracted via browser).")
            return None

        # Determine output path
        safe_title = sanitize_filename(title_hint or f"kanopy_{self.extract_info(url)['id']}")
        out_path = output_dir / f"{safe_title}.{output_format}"
        
        codec_map = {16: "pcm_s16le", 24: "pcm_s24le", 32: "pcm_s32le"}
        codec = codec_map.get(bit_depth, "pcm_s16le")

        # Step 1: Download and convert using ffmpeg
        cmd_ff = [
            ffmpeg,
            "-y",
            "-i", stream_url,
            "-vn",                         # no video
            "-ar", str(sample_rate),
            "-ac", "2",
            "-acodec", codec,
            "-f", output_format,
            str(out_path),
        ]

        print(f"  ⬇  Acquiring Stream: {url}")
        print(f"  ⚙  Converting to {output_format.upper()} ({sample_rate} Hz, {bit_depth}-bit)...")
        
        ff_result = subprocess.run(cmd_ff, capture_output=True, text=True, encoding="utf-8")

        if ff_result.returncode != 0:
            print(f"  ✗  FFmpeg acquisition FAILED")
            print(f"     stderr: {ff_result.stderr[:300]}")
            return None

        # Get duration
        duration = self._get_duration(out_path)
        print(f"  ✓  Output: {out_path.name}  ({duration:.1f}s)")

        # Generate sidecar
        from ..sidecar import generate_sidecar
        sidecar_info = {
            "source_url": url,
            "title": title_hint or out_path.stem,
            "extractor": self.name,
            "format": output_format,
            "sample_rate": sample_rate,
            "bit_depth": bit_depth,
            "description": "Captured via direct HLS stream extraction.",
        }
        generate_sidecar(out_path, sidecar_info)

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
    def _get_duration(path: Path) -> float:
        """Use ffprobe to get duration in seconds."""
        ffprobe = config.get_ffprobe()
        cmd = [
            ffprobe,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "csv=p=0",
            str(path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        try:
            return float(result.stdout.strip())
        except ValueError:
            return 0.0
