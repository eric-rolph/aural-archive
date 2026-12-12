"""CLI splash banner, starter templates, and plugin discovery for Aural Archive."""
from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path
from typing import Any, Dict, List, Optional

SPLASH = r"""
 _______  __   __  ______    _______  ___        _______  ______    _______  __   __  ___   __   __  _______ 
|   _   ||  | |  ||    _ |  |   _   ||   |      |   _   ||    _ |  |       ||  | |  ||   | |  | |  ||       |
|  |_|  ||  | |  ||   | ||  |  |_|  ||   |      |  |_|  ||   | ||  |       ||  |_|  ||   | |  |_|  ||    ___|
|       ||  |_|  ||   |_||_ |       ||   |      |       ||   |_||_ |       ||       ||   | |       ||   |___ 
|       ||       ||    __  ||       ||   |___   |       ||    __  ||      _||       ||   | |       ||    ___|
|   _   ||       ||   |  | ||   _   ||       |  |   _   ||   |  | ||     |_ |   _   ||   |  |     | |   |___ 
|__| |__||_______||___|  |_||__| |__||_______|  |__| |__||___|  |_||_______||__| |__||___|   |___|  |_______|

              SONIC ARCHIVAL & TRANSCRIPTION TOOLKIT
"""

DISCLAIMER_LINES = (
    "  NOTICE: Aural Archive is for personal and research use with content",
    "  you have the legal right to access. Respect all copyrights.",
)

EXAMPLE_PRESETS: Dict[str, Any] = {
    "categories": {
        "01_field_recordings": {
            "label": "Field Recordings",
            "description": "Environmental audio, site recordings, and found sound.",
            "search_terms": [
                "field recording nature",
                "urban ambient atmosphere",
            ],
            "keywords": ["ambient", "field", "atmosphere"],
        },
        "02_archival_sources": {
            "label": "Archival Sources",
            "description": "Historical broadcasts, oral histories, and public domain archives.",
            "search_terms": [
                "archival interview audio",
                "historical radio broadcast",
            ],
            "keywords": ["archive", "history", "speech"],
        },
    }
}

EXAMPLE_EXTRACTIONS: Dict[str, Any] = {
    "01_intro_samples": [
        {
            "source": "01_vocals/example_file.wav",
            "clips": [
                {
                    "start": 0.0,
                    "end": 10.0,
                    "name": "intro_vocal_hook",
                    "note": "Opening vocal line for song intro",
                },
                {
                    "start": 15.0,
                    "end": 22.0,
                    "name": "verse_vocal",
                    "note": "Key phrase for verse section",
                },
            ],
        }
    ],
    "02_texture_layers": [
        {
            "source": "02_ambient/example_ambient.wav",
            "clips": [
                {
                    "start": 0.0,
                    "end": 30.0,
                    "name": "ambient_bed",
                    "note": "30s ambient texture for background layer",
                }
            ],
        }
    ],
}


def discover_plugins(
    plugins_dir: Optional[Path] = None,
    package: str = "media_harvest",
) -> List[Any]:
    """Dynamically import and instantiate extractor plugins from ``plugins/``."""
    resolved_dir = plugins_dir if plugins_dir is not None else Path(__file__).parent / "plugins"
    discovered: List[Any] = []
    if not resolved_dir.exists():
        return discovered

    for _, name, _ in pkgutil.iter_modules([str(resolved_dir)]):
        mod = importlib.import_module(f".plugins.{name}", package=package)
        for attr in dir(mod):
            cls = getattr(mod, attr)
            if isinstance(cls, type) and cls.__name__ != "BaseExtractor" and hasattr(cls, "extract"):
                discovered.append(cls())
    return discovered
