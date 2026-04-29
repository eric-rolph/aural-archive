# Mission: Multi-File Code Refactor (Nemotron-3-Super-120B)

## Objective
Refactor the core logic of the `media_harvest` module to support an extensible plugin architecture for data extraction.

## Context
Currently, the extraction logic is heavily coupled within `__main__.py` and `dataset.py`. The goal is to decouple these methods into discrete extractor classes under a new `plugins/` directory.

## Tasks
1. **Analyze `dataset.py`**: Identify the hardcoded YouTube extraction methods.
2. **Create `plugins/base_extractor.py`**: Define an abstract base class `BaseExtractor` with a `extract(url: str)` method.
3. **Create `plugins/youtube_extractor.py`**: Migrate the YouTube logic from `dataset.py` into a new `YouTubeExtractor` class inheriting from `BaseExtractor`.
4. **Refactor `__main__.py`**: Implement dynamic plugin loading so that `__main__.py` iterates over the `plugins/` directory and instantiates available extractors based on URL scheme.
5. **Update State Management**: Integrate the state manager from `config.py` to persist plugin progress and handle graceful recovery.

## Constraints
- Max VRAM Usage: Keep model context < 32k. Alert if 'VRAM-Spill' mode is needed.
- Use `nvidia-container-runtime` execution for running test cases.
- Maintain existing JSON sidecar metadata structure.

Please begin the refactoring process and prioritize `base_extractor.py` first.
