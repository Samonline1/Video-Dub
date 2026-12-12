"""Chunk-based audio synchronization so multi-hour timelines never exceed 8 GB RAM."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pydub import AudioSegment

from app.media import run_cmd


def _adjust_tempo_if_needed(
    clip_path: Path,
    adjusted_dir: Path,
    target_window_sec: float,
    clip_duration_sec: float,
    max_atempo: float,
    ffmpeg_bin: str,
) -> Path:
    """Apply modest FFmpeg atempo (capped at max_atempo) if clip exceeds available window."""
    if target_window_sec <= 0.2 or clip_duration_sec <= target_window_sec:
        return clip_path

    needed_ratio = clip_duration_sec / target_window_sec
    tempo = min(needed_ratio, max_atempo)
    if tempo <= 1.03:
        return clip_path

    adjusted_path = adjusted_dir / clip_path.name
    if adjusted_path.is_file() and adjusted_path.stat().st_size > 0:
        return adjusted_path

    adjusted_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(clip_path),
        "-filter:a",
        f"atempo={tempo:.3f}",
        str(adjusted_path),
    ]
    run_cmd(cmd)
    return adjusted_path


def synchronize_chunks(
    chunks: list[dict[str, Any]],
    tts_segments: list[dict[str, Any]],
    sync_dir: Path,
    max_atempo: float,
    ffmpeg_bin: str,
    logger: logging.Logger,
) -> Path:
    """Assemble dubbed audio per chunk and concatenate via FFmpeg concat demuxer."""
    sync_dir.mkdir(parents=True, exist_ok=True)
    adjusted_dir = sync_dir / "adjusted_clips"
    AudioSegment.converter = ffmpeg_bin

    # Group segments by chunk_index
    by_chunk: dict[int, list[dict[str, Any]]] = {}
    for seg in tts_segments:
        by_chunk.setdefault(int(seg["chunk_index"]), []).append(seg)

    chunk_audio_files: list[Path] = []
    for chunk in chunks:
        c_idx = int(chunk["index"])
        c_start = float(chunk["start_sec"])
        c_dur = float(chunk["duration_sec"])
        chunk_out = sync_dir / f"dubbed_chunk_{c_idx:04d}.m4a"

        if chunk_out.is_file() and chunk_out.stat().st_size > 0:
            logger.info("Resuming synchronized audio for chunk %d.", c_idx + 1)
            chunk_audio_files.append(chunk_out)
            continue

        canvas = AudioSegment.silent(duration=int(round(c_dur * 1000)), frame_rate=24000)
        segs = sorted(by_chunk.get(c_idx, []), key=lambda s: float(s["start"]))

        for i, seg in enumerate(segs):
            seg_start = float(seg["start"])
            seg_end = float(seg["end"])
            next_start = float(segs[i + 1]["start"]) if i + 1 < len(segs) else (c_start + c_dur)
            available_window = max(seg_end - seg_start, min(next_start - seg_start, (seg_end - seg_start) + 1.0))

            ready_clip_path = _adjust_tempo_if_needed(
                clip_path=Path(seg["clip_path"]),
                adjusted_dir=adjusted_dir,
                target_window_sec=available_window,
                clip_duration_sec=float(seg["tts_duration"]),
                max_atempo=max_atempo,
                ffmpeg_bin=ffmpeg_bin,
            )

            clip_audio = AudioSegment.from_file(ready_clip_path)
            pos_ms = max(0, int(round((seg_start - c_start) * 1000)))
            canvas = canvas.overlay(clip_audio, position=pos_ms)

        canvas.export(chunk_out, format="ipod", codec="aac", bitrate="192k")
        chunk_audio_files.append(chunk_out)
        logger.info("Synchronized chunk %d/%d (%d clips).", c_idx + 1, len(chunks), len(segs))

    concat_list = sync_dir / "concat_list.txt"
    concat_lines = [f"file '{p.resolve().as_posix()}'" for p in chunk_audio_files]
    concat_list.write_text("\n".join(concat_lines), encoding="utf-8")

    final_dubbed_audio = sync_dir / "dubbed_full.m4a"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c",
        "copy",
        str(final_dubbed_audio),
    ]
    run_cmd(cmd)
    logger.info("Concatenated %d chunk audio track(s) -> %s", len(chunk_audio_files), final_dubbed_audio)
    return final_dubbed_audio
