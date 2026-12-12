"""English speech synthesis using edge-tts with retries and resume support."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import edge_tts

from app.media import get_duration_sec


async def _synthesize_one(
    segment: dict[str, Any],
    clips_dir: Path,
    voice: str,
    semaphore: asyncio.Semaphore,
    ffprobe_bin: str,
    logger: logging.Logger,
    max_retries: int = 3,
) -> dict[str, Any]:
    seg_id = int(segment["id"])
    clip_path = clips_dir / f"segment_{seg_id:05d}.mp3"

    if not clip_path.is_file() or clip_path.stat().st_size == 0:
        async with semaphore:
            last_err: Exception | None = None
            for attempt in range(1, max_retries + 1):
                try:
                    communicate = edge_tts.Communicate(segment["text"], voice)
                    await communicate.save(str(clip_path))
                    if clip_path.is_file() and clip_path.stat().st_size > 0:
                        break
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    wait_sec = 1.5 * attempt
                    logger.warning("TTS retry %d/%d for segment %d: %s", attempt, max_retries, seg_id, exc)
                    await asyncio.sleep(wait_sec)
            else:
                raise RuntimeError(f"TTS failed for segment {seg_id} after {max_retries} attempts: {last_err}")

    duration_sec = get_duration_sec(clip_path, ffprobe_bin)
    return {
        **segment,
        "clip_path": str(clip_path),
        "tts_duration": round(duration_sec, 3),
    }


async def _synthesize_all_async(
    segments: list[dict[str, Any]],
    clips_dir: Path,
    voice: str,
    ffprobe_bin: str,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    semaphore = asyncio.Semaphore(3)
    tasks = [
        _synthesize_one(seg, clips_dir, voice, semaphore, ffprobe_bin, logger)
        for seg in segments
    ]
    results: list[dict[str, Any]] = []
    total = len(tasks)
    for idx, coro in enumerate(asyncio.as_completed(tasks), start=1):
        res = await coro
        results.append(res)
        if idx % 25 == 0 or idx == total:
            logger.info("Synthesized TTS clips: %d/%d", idx, total)
    results.sort(key=lambda item: item["id"])
    return results


def synthesize_segments(
    segments: list[dict[str, Any]],
    clips_dir: Path,
    voice: str,
    ffprobe_bin: str,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    """Generate English MP3 clips for all segments and save tts_manifest.json."""
    clips_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = clips_dir / "tts_manifest.json"
    if not segments:
        manifest_path.write_text("[]", encoding="utf-8")
        return []

    enriched = asyncio.run(_synthesize_all_async(segments, clips_dir, voice, ffprobe_bin, logger))
    manifest_path.write_text(json.dumps(enriched, indent=2, ensure_ascii=False), encoding="utf-8")
    return enriched
