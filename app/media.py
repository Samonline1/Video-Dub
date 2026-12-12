"""FFmpeg / ffprobe media utilities: probing, chunked audio extraction, and final mux."""

from __future__ import annotations

import json
import logging
import math
import subprocess
from pathlib import Path
from typing import Any


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """Run an external media command and raise a clear error on failure."""
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(cmd)}\n{result.stderr.strip()}")
    return result


def get_duration_sec(media_path: Path, ffprobe_bin: str) -> float:
    """Return media duration in seconds using ffprobe."""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    res = run_cmd(cmd)
    try:
        return float(res.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(f"Could not parse duration from ffprobe output: {res.stdout!r}") from exc


def extract_audio_chunks(
    video_path: Path,
    chunks_dir: Path,
    chunk_duration_sec: int,
    ffmpeg_bin: str,
    ffprobe_bin: str,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    """Extract 16 kHz mono WAV chunks directly from source video for low RAM/disk usage."""
    chunks_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = chunks_dir / "chunks_manifest.json"

    total_duration = get_duration_sec(video_path, ffprobe_bin)
    num_chunks = max(1, math.ceil(total_duration / chunk_duration_sec))
    chunks: list[dict[str, Any]] = []

    for idx in range(num_chunks):
        start_sec = idx * chunk_duration_sec
        dur_sec = min(chunk_duration_sec, max(0.0, total_duration - start_sec))
        if dur_sec <= 0.1:
            continue

        chunk_path = chunks_dir / f"chunk_{idx:04d}.wav"
        if not chunk_path.is_file() or chunk_path.stat().st_size == 0:
            logger.info("Extracting audio chunk %d/%d (%.1fs - %.1fs)...", idx + 1, num_chunks, start_sec, start_sec + dur_sec)
            cmd = [
                ffmpeg_bin,
                "-y",
                "-ss",
                f"{start_sec:.3f}",
                "-t",
                f"{dur_sec:.3f}",
                "-i",
                str(video_path),
                "-vn",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "16000",
                "-ac",
                "1",
                str(chunk_path),
            ]
            run_cmd(cmd)

        actual_dur = get_duration_sec(chunk_path, ffprobe_bin)
        chunks.append(
            {
                "index": idx,
                "start_sec": round(start_sec, 3),
                "duration_sec": round(actual_dur, 3),
                "path": str(chunk_path),
            }
        )

    manifest_path.write_text(json.dumps(chunks, indent=2), encoding="utf-8")
    logger.info("Prepared %d audio chunk(s) (total %.1fs).", len(chunks), total_duration)
    return chunks


def mux_video_and_audio(
    video_path: Path,
    dubbed_audio_path: Path,
    output_path: Path,
    ffmpeg_bin: str,
    logger: logging.Logger,
) -> Path:
    """Combine original video stream (copied) with dubbed AAC audio track."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(dubbed_audio_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(output_path),
    ]
    logger.info("Muxing final video -> %s", output_path)
    run_cmd(cmd)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"Final mux produced an empty or missing file: {output_path}")
    return output_path
