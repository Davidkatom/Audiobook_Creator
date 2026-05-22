from __future__ import annotations

from pathlib import Path
from typing import Any
import os
import threading
import time

from audiobook_creator.elevenlabs_api import (
    DEFAULT_MAX_CHARS_PER_REQUEST,
    DEFAULT_MODEL_ID,
    DEFAULT_OUTPUT_FORMAT,
    ElevenLabsDialogueClient,
    build_dialogue_inputs,
    chunk_dialogue_inputs,
    load_env_file,
)
from audiobook_creator.parser import ChapterParseError, characters_in_order, parse_chapter_text
from audiobook_creator.web.store import ProjectStore, find_chapter, new_id, utc_now


MODEL_PRICING_USD_PER_1000 = {
    "eleven_v3": 0.10,
    "eleven_multilingual_v2": 0.10,
    "eleven_flash_v2": 0.05,
    "eleven_flash_v2_5": 0.05,
    "eleven_turbo_v2": 0.05,
    "eleven_turbo_v2_5": 0.05,
}
DEFAULT_TTS_PRICE_USD_PER_1000 = 0.10
DELIVERY_PROFILES: dict[str, dict[str, Any]] = {
    "balanced": {
        "label": "Balanced",
        "settings": {"stability": 0.5, "speed": 1.0},
        "description": "Natural long-form narration with moderate consistency.",
    },
    "expressive": {
        "label": "Expressive",
        "settings": {"stability": 0.32, "speed": 0.98},
        "description": "More emotional variation and less flat delivery.",
    },
    "dramatic": {
        "label": "Dramatic",
        "settings": {"stability": 0.24, "speed": 0.96},
        "description": "Stronger performance, useful for dialogue-heavy scenes.",
    },
    "steady": {
        "label": "Steady",
        "settings": {"stability": 0.72, "speed": 1.0},
        "description": "Consistent audiobook narration with less variation.",
    },
}


class GenerationManager:
    def __init__(
        self,
        store: ProjectStore,
        *,
        project_root: str | Path,
        env_file: str | Path = ".env",
    ) -> None:
        self.store = store
        self.project_root = Path(project_root)
        self.env_file = self.project_root / env_file
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.RLock()

    def analyze(
        self,
        book_id: str,
        chapter_id: str,
        *,
        max_chars: int = DEFAULT_MAX_CHARS_PER_REQUEST,
        model_id: str = DEFAULT_MODEL_ID,
    ) -> dict[str, Any]:
        book = self.store.get_book(book_id)
        chapter = find_chapter(book, chapter_id)
        return analyze_chapter(book, chapter, max_chars=max_chars, model_id=model_id)

    def start_generation(
        self,
        book_id: str,
        chapter_id: str,
        *,
        model_id: str = DEFAULT_MODEL_ID,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        language_code: str | None = None,
        delivery_profile: str = "expressive",
        text_normalization: str = "auto",
        max_chars: int = DEFAULT_MAX_CHARS_PER_REQUEST,
        seed: int | None = None,
        delay_seconds: float = 0.0,
    ) -> dict[str, Any]:
        analysis = self.analyze(book_id, chapter_id, max_chars=max_chars, model_id=model_id)
        if analysis["status"] != "ok":
            raise ValueError(analysis["message"])

        generation = self.store.add_generation(
            book_id,
            {
                "id": new_id(),
                "chapter_id": chapter_id,
                "status": "queued",
                "progress": 0,
                "current_chunk": 0,
                "total_chunks": analysis["chunk_count"],
                "summary": analysis,
                "model_id": model_id,
                "output_format": output_format,
                "language_code": language_code,
                "delivery_profile": normalize_delivery_profile(delivery_profile),
                "dialogue_settings": dialogue_settings_for_profile(delivery_profile),
                "text_normalization": text_normalization,
                "created_at": utc_now(),
                "updated_at": utc_now(),
            },
        )

        thread = threading.Thread(
            target=self._run_generation,
            args=(book_id, chapter_id, generation["id"]),
            kwargs={
                "model_id": model_id,
                "output_format": output_format,
                "language_code": language_code,
                "delivery_profile": delivery_profile,
                "text_normalization": text_normalization,
                "max_chars": max_chars,
                "seed": seed,
                "delay_seconds": delay_seconds,
            },
            daemon=True,
        )
        with self._lock:
            self._threads[generation["id"]] = thread
        thread.start()
        return generation

    def _run_generation(
        self,
        book_id: str,
        chapter_id: str,
        generation_id: str,
        *,
        model_id: str,
        output_format: str,
        language_code: str | None,
        delivery_profile: str,
        text_normalization: str,
        max_chars: int,
        seed: int | None,
        delay_seconds: float,
    ) -> None:
        try:
            load_env_file(self.env_file)
            api_key = os.environ.get("ELEVENLABS_API_KEY")
            if not api_key:
                raise ValueError(f"Missing ElevenLabs API key. Set ELEVENLABS_API_KEY in {self.env_file}.")

            book = self.store.get_book(book_id)
            chapter = find_chapter(book, chapter_id)
            lines = parse_chapter_text(chapter.get("text", ""), source=chapter.get("title", "<chapter>"))
            voice_map = voice_map_from_book(book)
            inputs = build_dialogue_inputs(lines, voice_map, max_chars_per_item=max_chars)
            chunks = chunk_dialogue_inputs(inputs, max_chars_per_request=max_chars)
            output_path = self.store.audio_path(book_id, chapter_id, generation_id)
            client = ElevenLabsDialogueClient(api_key=api_key)
            dialogue_settings = dialogue_settings_for_profile(delivery_profile)

            self.store.update_generation(
                book_id,
                generation_id,
                {"status": "running", "started_at": utc_now(), "message": "Generating audio"},
            )

            with output_path.open("wb") as audio_file:
                for index, chunk in enumerate(chunks, start=1):
                    self.store.update_generation(
                        book_id,
                        generation_id,
                        {
                            "status": "running",
                            "current_chunk": index,
                            "total_chunks": len(chunks),
                            "progress": round(((index - 1) / len(chunks)) * 100),
                            "message": f"Generating chunk {index} of {len(chunks)}",
                        },
                    )
                    audio_file.write(
                        client.create_dialogue(
                            chunk.inputs,
                            model_id=model_id,
                            output_format=output_format,
                            language_code=language_code,
                            settings=dialogue_settings,
                            text_normalization=text_normalization,
                            seed=seed,
                        )
                    )
                    if delay_seconds > 0 and index < len(chunks):
                        time.sleep(delay_seconds)

            relative_audio_path = output_path.relative_to(self.store.root).as_posix()
            self.store.update_generation(
                book_id,
                generation_id,
                {
                    "status": "completed",
                    "completed_at": utc_now(),
                    "progress": 100,
                    "message": "Audio ready",
                    "audio_path": relative_audio_path,
                    "audio_url": f"/media/{relative_audio_path}",
                },
            )
        except Exception as exc:
            self.store.update_generation(
                book_id,
                generation_id,
                {
                    "status": "failed",
                    "failed_at": utc_now(),
                    "message": str(exc),
                    "error": str(exc),
                },
            )


def analyze_chapter(
    book: dict[str, Any],
    chapter: dict[str, Any],
    *,
    max_chars: int = DEFAULT_MAX_CHARS_PER_REQUEST,
    model_id: str = DEFAULT_MODEL_ID,
) -> dict[str, Any]:
    try:
        lines = parse_chapter_text(chapter.get("text", ""), source=chapter.get("title", "<chapter>"))
    except ChapterParseError as exc:
        return {
            "status": "error",
            "message": str(exc),
            "line_count": 0,
            "character_count": 0,
            "characters": [],
            "missing_voices": [],
            "chunk_count": 0,
            "total_text_chars": 0,
            "cost_estimate": empty_cost_estimate(model_id),
        }

    characters = characters_in_order(lines)
    voice_map = voice_map_from_book(book)
    missing = [character for character in characters if not voice_map.get(character)]
    total_chars = sum(len(line.text) for line in lines)

    if missing:
        return {
            "status": "missing_voices",
            "message": "Missing voice IDs for: " + ", ".join(missing),
            "line_count": len(lines),
            "character_count": len(characters),
            "characters": characters,
            "missing_voices": missing,
            "chunk_count": 0,
            "total_text_chars": total_chars,
            "cost_estimate": estimate_generation_cost(lines, book, model_id=model_id),
        }

    try:
        inputs = build_dialogue_inputs(lines, voice_map, max_chars_per_item=max_chars)
        chunks = chunk_dialogue_inputs(inputs, max_chars_per_request=max_chars)
    except ValueError as exc:
        return {
            "status": "error",
            "message": str(exc),
            "line_count": len(lines),
            "character_count": len(characters),
            "characters": characters,
            "missing_voices": [],
            "chunk_count": 0,
            "total_text_chars": total_chars,
            "cost_estimate": estimate_generation_cost(lines, book, model_id=model_id),
        }

    cost_estimate = estimate_generation_cost(lines, book, model_id=model_id)
    return {
        "status": "ok",
        "message": "Ready to generate",
        "line_count": len(lines),
        "character_count": len(characters),
        "characters": characters,
        "missing_voices": [],
        "chunk_count": len(chunks),
        "total_text_chars": total_chars,
        "cost_estimate": cost_estimate,
        "chunks": [
            {
                "index": index,
                "line_count": len(chunk.inputs),
                "character_count": chunk.character_count,
                "voice_count": chunk.voice_count,
                "speakers": sorted({item.character for item in chunk.inputs}),
            }
            for index, chunk in enumerate(chunks, start=1)
        ],
    }


def estimate_generation_cost(
    lines: list[Any],
    book: dict[str, Any],
    *,
    model_id: str = DEFAULT_MODEL_ID,
) -> dict[str, Any]:
    price_per_1000 = MODEL_PRICING_USD_PER_1000.get(model_id, DEFAULT_TTS_PRICE_USD_PER_1000)
    characters_by_speaker: dict[str, int] = {}
    for line in lines:
        characters_by_speaker[line.character] = characters_by_speaker.get(line.character, 0) + len(line.text)

    character_lookup = {
        str(character.get("name") or ""): character
        for character in book.get("characters", [])
        if character.get("name")
    }
    base_usd = 0.0
    adjusted_usd = 0.0
    unknown_rate_speakers: list[str] = []
    custom_rate_speakers: list[dict[str, Any]] = []
    speaker_costs: list[dict[str, Any]] = []

    for speaker, text_chars in sorted(characters_by_speaker.items(), key=lambda item: item[0].casefold()):
        character = character_lookup.get(speaker, {})
        rate = clean_multiplier(character.get("rate"))
        if rate is None:
            rate = 1.0
            unknown_rate_speakers.append(speaker)
        speaker_base = text_chars / 1000 * price_per_1000
        speaker_adjusted = speaker_base * rate
        base_usd += speaker_base
        adjusted_usd += speaker_adjusted
        if rate > 1:
            custom_rate_speakers.append(
                {
                    "name": speaker,
                    "rate": rate,
                    "fiat_rate": character.get("fiat_rate"),
                }
            )
        speaker_costs.append(
            {
                "name": speaker,
                "text_chars": text_chars,
                "rate": rate,
                "base_usd": round(speaker_base, 4),
                "estimated_usd": round(speaker_adjusted, 4),
            }
        )

    return {
        "model_id": model_id,
        "price_per_1000_usd": price_per_1000,
        "total_text_chars": sum(characters_by_speaker.values()),
        "base_usd": round(base_usd, 4),
        "estimated_usd": round(adjusted_usd, 4),
        "custom_rate_speakers": custom_rate_speakers,
        "unknown_rate_speakers": unknown_rate_speakers,
        "speaker_costs": speaker_costs,
        "note": "Estimate only. ElevenLabs may bill differently for unsupported models, regenerations, or plan-specific terms.",
    }


def empty_cost_estimate(model_id: str) -> dict[str, Any]:
    price_per_1000 = MODEL_PRICING_USD_PER_1000.get(model_id, DEFAULT_TTS_PRICE_USD_PER_1000)
    return {
        "model_id": model_id,
        "price_per_1000_usd": price_per_1000,
        "total_text_chars": 0,
        "base_usd": 0.0,
        "estimated_usd": 0.0,
        "custom_rate_speakers": [],
        "unknown_rate_speakers": [],
        "speaker_costs": [],
        "note": "Estimate only.",
    }


def clean_multiplier(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        multiplier = float(value)
    except (TypeError, ValueError):
        return None
    if multiplier <= 0:
        return None
    return multiplier


def normalize_delivery_profile(profile: str) -> str:
    profile = str(profile or "").strip().casefold()
    return profile if profile in DELIVERY_PROFILES else "expressive"


def dialogue_settings_for_profile(profile: str) -> dict[str, Any]:
    normalized = normalize_delivery_profile(profile)
    return dict(DELIVERY_PROFILES[normalized]["settings"])


def voice_map_from_book(book: dict[str, Any]) -> dict[str, str]:
    return {
        str(character.get("name") or ""): str(character.get("id") or "").strip()
        for character in book.get("characters", [])
        if character.get("name")
    }
