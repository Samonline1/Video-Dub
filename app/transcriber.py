"""Faster-Whisper transcription and translation to English."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from faster_whisper import WhisperModel

from app.config import MODELS_DIR


def transcribe_and_translate_chunks(
    chunks: list[dict[str, Any]],
    transcripts_dir: Path,
    model_size: str,
    device: str,
    compute_type: str,
    cpu_threads: int,
    beam_size: int,
    vad_filter: bool,
    language: str | None,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    """Transcribe & translate all chunks once, persisting per-chunk JSON for resume."""
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    combined_path = transcripts_dir / "segments.json"

    # Check if all chunk transcripts already exist before loading the model.
    all_cached = all(
        (transcripts_dir / f"chunk_{c['index']:04d}_segments.json").is_file() for c in chunks
    )

    model: WhisperModel | None = None
    if not all_cached:
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        logger.info(
            "Loading Faster-Whisper model='%s' (device=%s, compute_type=%s, threads=%d)...",
            model_size,
            device,
            compute_type,
            cpu_threads,
        )
        model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
            cpu_threads=cpu_threads,
            download_root=str(MODELS_DIR),
        )

    all_segments: list[dict[str, Any]] = []
    seg_counter = 0

    for chunk in chunks:
        idx = chunk["index"]
        chunk_offset = float(chunk["start_sec"])
        chunk_json = transcripts_dir / f"chunk_{idx:04d}_segments.json"

        if chunk_json.is_file() and chunk_json.stat().st_size > 0:
            chunk_segments = json.loads(chunk_json.read_text(encoding="utf-8"))
            logger.info("Resuming cached transcript for chunk %d (%d segments).", idx + 1, len(chunk_segments))
        else:
            assert model is not None
            logger.info("Translating chunk %d/%d (offset %.1fs)...", idx + 1, len(chunks), chunk_offset)
            segments_iter, info = model.transcribe(
                chunk["path"],
                task="translate",
                language=language,
                beam_size=beam_size,
                vad_filter=vad_filter,
            )
            chunk_segments = []
            for seg in segments_iter:
                text = seg.text.strip()
                if not text:
                    continue
                chunk_segments.append(
                    {
                        "chunk_index": idx,
                        "start": round(chunk_offset + float(seg.start), 3),
                        "end": round(chunk_offset + float(seg.end), 3),
                        "text": text,
                        "detected_language": getattr(info, "language", language),
                    }
                )
            chunk_json.write_text(json.dumps(chunk_segments, indent=2, ensure_ascii=False), encoding="utf-8")
            logger.info("Chunk %d/%d produced %d segments.", idx + 1, len(chunks), len(chunk_segments))

        for seg in chunk_segments:
            seg_copy = dict(seg)
            seg_copy["id"] = seg_counter
            seg_counter += 1
            all_segments.append(seg_copy)

    combined_path.write_text(json.dumps(all_segments, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Total translated segments: %d", len(all_segments))
    return all_segments
