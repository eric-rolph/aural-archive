"""
Aural Archive — Dataset Preparation & Auditing
===============================================
Automates the conversion of archived audio into high-quality training sets:
- Slicing: Silence-based segmentation.
- Auditing: ASR verification and quality filtering.
- Packaging: Exporting to Piper (LJSpeech) or GPT-SoVITS formats.
"""

import os
import json
import shutil
import subprocess
import time
from pathlib import Path
from datetime import datetime, timezone

from . import config, transcribe
from .utils import format_duration

def run_ffmpeg_command(cmd, desc="Running FFmpeg"):
    """Execute an FFmpeg command via subprocess."""
    print(f"  [FFMPEG] {desc}...")
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return True
    except subprocess.CalledProcessError as e:
        print(f"  ❌  FFmpeg Error: {e.stderr.decode()}")
        return False

def slice_audio_ffmpeg(input_path: Path, output_subdir: Path, min_duration=2.0, max_duration=12.0):
    """
    Slice audio into segments using silence detection.
    Optimized for TTS datasets.
    """
    ffmpeg = config.get_ffmpeg()
    output_subdir.mkdir(parents=True, exist_ok=True)
    
    # We use silence detect and then segment
    # This is a bit complex in a single command, so we'll use a simplified version:
    # Segment by 10s intervals but snapping to silence if possible, 
    # OR just use the silence detection filter to find timestamps.
    
    # Simple approach: Split by fixed length with fade and check later
    # Harder approach: Use 'silencedetect' and then split at those points.
    
    # Let's use silencedetect to get a list of segments
    print(f"  [SEARCH] Analyzing silence in: {input_path.name}")
    detect_cmd = [
        ffmpeg, "-i", str(input_path),
        "-af", "silencedetect=n=-40dB:d=0.5",
        "-f", "null", "-"
    ]
    
    result = subprocess.run(detect_cmd, stderr=subprocess.PIPE, text=True)
    output = result.stderr
    
    # Parse silence boundaries
    silence_starts = []
    silence_ends = []
    for line in output.splitlines():
        if "silence_start" in line:
            silence_starts.append(float(line.split("silence_start: ")[1].split()[0]))
        if "silence_end" in line:
            silence_ends.append(float(line.split("silence_end: ")[1].split()[0]))
            
    # Calculate non-silence segments
    segments = []
    last_end = 0.0
    for start in silence_starts:
        if start - last_end >= min_duration:
            duration = start - last_end
            if duration <= max_duration:
                segments.append((last_end, start))
            else:
                # Sub-segment long blocks
                curr = last_end
                while curr < start:
                    end = min(curr + max_duration, start)
                    if end - curr >= min_duration:
                        segments.append((curr, end))
                    curr = end
        last_end = silence_ends.pop(0) if silence_ends else start + 0.5
        
    # FALLBACK: If no segments were found, split the whole file into fixed chunks
    if not segments:
        print(f"  [WARN] No silence detected. Falling back to fixed-length segments.")
        # Get total duration
        ffprobe = config.get_ffprobe()
        dur_cmd = [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(input_path)]
        dur_res = subprocess.run(dur_cmd, capture_output=True, text=True)
        try:
            total_duration = float(dur_res.stdout.strip())
            curr = 0.0
            while curr < total_duration:
                end = min(curr + max_duration, total_duration)
                if end - curr >= min_duration:
                    segments.append((curr, end))
                curr = end
        except:
            print("  ❌  Could not determine file duration for fallback.")

    # Export segments
    exported_files = []
    for i, (start, end) in enumerate(segments):
        out_name = f"{input_path.stem}_{i:04d}.wav"
        out_path = output_subdir / out_name
        
        # Normalize to 22050Hz Mono (Piper standard)
        export_cmd = [
            ffmpeg, "-y", "-ss", str(start), "-to", str(end),
            "-i", str(input_path),
            "-ar", "22050", "-ac", "1",
            str(out_path)
        ]
        
        if run_ffmpeg_command(export_cmd, f"Exporting segment {i+1}/{len(segments)}"):
            exported_files.append((out_path, round(end-start, 2)))
            
    return exported_files

def audit_dataset(project, target_name, model_size="medium"):
    """
    Perform ASR on segments and audit for quality.
    Filters out bad clips and creates the metadata file.
    """
    datasets_dir = config.get_project_datasets_dir(project) / target_name
    wavs_dir = datasets_dir / "wavs"
    
    if not wavs_dir.exists():
        print(f"❌ No wavs found at {wavs_dir}")
        return

    print("=" * 70)
    print(f"  AURAL ARCHIVE - DATASET AUDIT")
    print(f"  Target: {target_name}")
    print(f"  Model: whisper-{model_size}")
    print("=" * 70)

    # Ensure ffmpeg is on PATH for Whisper
    ffmpeg_dir = str(Path(config.get_ffmpeg()).parent)
    os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

    whisper = transcribe._get_whisper()
    model = whisper.load_model(model_size)
    
    segments = sorted(wavs_dir.glob("*.wav"))
    metadata = []
    
    processed = 0
    rejected = 0
    
    total = len(segments)
    
    for i, wav_path in enumerate(segments):
        print(f"  [{i+1}/{total}] Auditing: {wav_path.name}")
        
        # 1. Basic check: File size/Duration
        # (Already handled by slicing mostly, but ASR will verify)
        
        # 2. Transcription
        result = model.transcribe(str(wav_path), temperature=0.0)
        text = result["text"].strip()
        
        # 3. Auditing Logic
        is_bad = False
        reason = ""
        
        # Filter: Low Confidence / Hallucinations
        # Whisper doesn't provide a single confidence score easily without 'word_timestamps=True'
        # but we can check for common "bad" patterns
        bad_patterns = ["[MUSIC]", "[SILENCE]", "(hissing)", "(static)", "Transcript by", "Thank you for watching"]
        if any(p.lower() in text.lower() for p in bad_patterns):
            is_bad = True
            reason = "Pattern match (hallucination/noise)"
            
        if len(text) < 3:
            is_bad = True
            reason = "Too short/Empty transcript"
            
        # Filter: Long repeating characters
        if any(text.count(c) > 20 for c in ".,!?"):
            is_bad = True
            reason = "Excessive punctuation (ASR loop)"

        if is_bad:
            print(f"     [REJECTED] {reason} | Text: \"{text}\"")
            # Move to a 'rejected' folder
            rejected_dir = datasets_dir / "rejected"
            rejected_dir.mkdir(exist_ok=True)
            shutil.move(str(wav_path), str(rejected_dir / wav_path.name))
            rejected += 1
        else:
            # Clean text (remove 'um', 'uh' if exact match)
            # Optional: Simple regex to clean up fillers
            clean_text = text.replace(" um,", "").replace(" um ", " ").replace(" uh ", " ")
            
            metadata.append(f"wavs/{wav_path.name}|{clean_text}")
            processed += 1
            print(f'     [ACCEPTED] "{clean_text[:60]}..."')

    # Save metadata.csv (Piper/LJSpeech style)
    with open(datasets_dir / "metadata.csv", "w", encoding="utf-8") as f:
        f.write("\n".join(metadata))
        
    # Save output.list (GPT-SoVITS style - relative to its own root usually, we'll make a compatible one)
    # wav_path|speaker_name|language|text
    with open(datasets_dir / "output.list", "w", encoding="utf-8") as f:
        lines = []
        for m in metadata:
            path, txt = m.split("|")
            lines.append(f"{target_name}/{path}|{target_name}|en|{txt}")
        f.write("\n".join(lines))

    print("\n" + "=" * 70)
    print(f"  AUDIT COMPLETE")
    print(f"  Accepted: {processed}  |  Rejected: {rejected}")
    print(f"  Metadata saved to: {datasets_dir / 'metadata.csv'}")
    print("=" * 70)

def prepare_target(project, target_name, category=None, model_size="medium"):
    """
    Main entry point for creating a target dataset.
    Takes files from output/, slices them, and audits them.
    """
    output_dir = config.get_project_output_dir(project)
    audio_files = transcribe.collect_audio_files(project, category)
    
    if not audio_files:
        print(f"No audio files found in category '{category or 'all'}'")
        return

    datasets_dir = config.get_project_datasets_dir(project) / target_name
    wavs_dir = datasets_dir / "wavs"
    wavs_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n[READY] Preparing dataset for target: {target_name}")
    print(f"Source: {len(audio_files)} files from {project}")

    for audio_path in audio_files:
        slice_audio_ffmpeg(audio_path, wavs_dir)

    print(f"\n[DONE] Slicing complete. Starting audit phase...")
    audit_dataset(project, target_name, model_size=model_size)
