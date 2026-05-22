from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from .parser import DialogueLine


API_BASE_URL = "https://api.elevenlabs.io"
TEXT_TO_DIALOGUE_PATH = "/v1/text-to-dialogue"
DEFAULT_MODEL_ID = "eleven_v3"
DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"
DEFAULT_MAX_CHARS_PER_REQUEST = 1800
DEFAULT_VOICE_CONFIG_PATH = "chapter_voices.json"
MAX_UNIQUE_VOICES_PER_REQUEST = 10


class ElevenLabsError(RuntimeError):
    """Raised for ElevenLabs request or response failures."""


@dataclass(frozen=True)
class DialogueInput:
    character: str
    text: str
    voice_id: str


@dataclass(frozen=True)
class DialogueChunk:
    inputs: list[DialogueInput]

    @property
    def character_count(self) -> int:
        return sum(len(item.text) for item in self.inputs)

    @property
    def voice_count(self) -> int:
        return len({item.voice_id for item in self.inputs})


class ElevenLabsDialogueClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = API_BASE_URL,
        timeout_seconds: int = 120,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def create_dialogue(
        self,
        inputs: list[DialogueInput],
        *,
        model_id: str = DEFAULT_MODEL_ID,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        language_code: str | None = None,
        settings: dict[str, Any] | None = None,
        text_normalization: str = "auto",
        seed: int | None = None,
    ) -> bytes:
        if not inputs:
            raise ElevenLabsError("Cannot create dialogue with no inputs.")

        payload: dict[str, Any] = {
            "inputs": [
                {"text": item.text, "voice_id": item.voice_id}
                for item in inputs
            ],
            "model_id": model_id,
            "apply_text_normalization": text_normalization,
        }
        if language_code:
            payload["language_code"] = language_code
        if settings:
            payload["settings"] = settings
        if seed is not None:
            payload["seed"] = seed

        query = urllib.parse.urlencode({"output_format": output_format})
        url = f"{self.base_url}{TEXT_TO_DIALOGUE_PATH}?{query}"
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/octet-stream",
                "xi-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace").strip()
            raise ElevenLabsError(
                f"ElevenLabs API returned HTTP {exc.code}: {error_body or exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            raise ElevenLabsError(f"Could not reach ElevenLabs API: {exc.reason}") from exc


def load_voice_map(path: str | Path) -> dict[str, str]:
    """Load character-to-voice mappings from JSON.

    Supported shapes:
      [{"name": "Alice", "voice": "Voice display name", "id": "voice_id"}]
      {"Alice": "voice_id"}
      {"characters": {"Alice": "voice_id"}}
      {"characters": {"Alice": {"voice_id": "voice_id"}}}
    """

    config_path = Path(path)
    data = json.loads(config_path.read_text(encoding="utf-8"))

    if isinstance(data, list):
        return load_voice_map_from_list(data)

    raw_map = data.get("characters", data) if isinstance(data, dict) else None
    if not isinstance(raw_map, dict):
        raise ValueError("Voice config must be a JSON array or object.")

    voice_map: dict[str, str] = {}
    for character, value in raw_map.items():
        if isinstance(value, str):
            voice_id = value
        elif isinstance(value, dict) and isinstance(value.get("voice_id"), str):
            voice_id = value["voice_id"]
        else:
            raise ValueError(
                f"Voice config entry for {character!r} must be a voice ID string "
                "or an object containing voice_id."
            )

        character_name = str(character).strip()
        voice_id = voice_id.strip()
        if not character_name or not voice_id:
            raise ValueError(f"Voice config entry for {character!r} is empty.")
        voice_map[character_name] = voice_id

    return voice_map


def load_voice_map_from_list(entries: list[Any]) -> dict[str, str]:
    voice_map: dict[str, str] = {}
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"Voice config entry #{index} must be an object.")

        character_name = str(entry.get("name") or "").strip()
        voice_id = str(entry.get("id") or entry.get("voice_id") or "").strip()
        if not character_name:
            raise ValueError(f"Voice config entry #{index} is missing name.")
        if not voice_id:
            raise ValueError(f"Voice config entry for {character_name!r} is missing id.")
        if character_name in voice_map:
            raise ValueError(f"Voice config contains duplicate character {character_name!r}.")

        voice_map[character_name] = voice_id

    return voice_map


def build_dialogue_inputs(
    lines: list[DialogueLine],
    voice_map: dict[str, str],
    *,
    max_chars_per_item: int = DEFAULT_MAX_CHARS_PER_REQUEST,
) -> list[DialogueInput]:
    inputs: list[DialogueInput] = []
    missing = sorted({line.character for line in lines if line.character not in voice_map})
    if missing:
        raise ValueError(
            "Missing voice IDs for character(s): "
            + ", ".join(missing)
            + ". Add them to the voice config."
        )

    for line in lines:
        for text_part in split_text(line.text, max_chars_per_item):
            inputs.append(
                DialogueInput(
                    character=line.character,
                    text=text_part,
                    voice_id=voice_map[line.character],
                )
            )
    return inputs


def chunk_dialogue_inputs(
    inputs: list[DialogueInput],
    *,
    max_chars_per_request: int = DEFAULT_MAX_CHARS_PER_REQUEST,
    max_unique_voices: int = MAX_UNIQUE_VOICES_PER_REQUEST,
) -> list[DialogueChunk]:
    if max_chars_per_request < 100:
        raise ValueError("max_chars_per_request must be at least 100.")
    if max_unique_voices < 1:
        raise ValueError("max_unique_voices must be at least 1.")

    chunks: list[DialogueChunk] = []
    current: list[DialogueInput] = []
    current_chars = 0
    current_voices: set[str] = set()

    for item in inputs:
        item_chars = len(item.text)
        if item_chars > max_chars_per_request:
            raise ValueError(
                f"Dialogue item for {item.character!r} is {item_chars} characters, "
                f"which exceeds the {max_chars_per_request} character chunk limit."
            )

        would_exceed_chars = current and current_chars + item_chars > max_chars_per_request
        would_exceed_voices = (
            current
            and item.voice_id not in current_voices
            and len(current_voices) >= max_unique_voices
        )
        if would_exceed_chars or would_exceed_voices:
            chunks.append(DialogueChunk(inputs=current))
            current = []
            current_chars = 0
            current_voices = set()

        current.append(item)
        current_chars += item_chars
        current_voices.add(item.voice_id)

    if current:
        chunks.append(DialogueChunk(inputs=current))

    return chunks


def split_text(text: str, max_chars: int) -> list[str]:
    normalized = " ".join(text.split())
    if len(normalized) <= max_chars:
        return [normalized]

    sentences = re_split_sentences(normalized)
    parts: list[str] = []
    current = ""

    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                parts.append(current)
                current = ""
            parts.extend(split_on_words(sentence, max_chars))
            continue

        candidate = f"{current} {sentence}".strip()
        if current and len(candidate) > max_chars:
            parts.append(current)
            current = sentence
        else:
            current = candidate

    if current:
        parts.append(current)
    return parts


def re_split_sentences(text: str) -> list[str]:
    import re

    parts = re.split(r"(?<=[.!?])\s+", text)
    return [part.strip() for part in parts if part.strip()]


def split_on_words(text: str, max_chars: int) -> list[str]:
    words = text.split()
    parts: list[str] = []
    current = ""

    for word in words:
        if len(word) > max_chars:
            if current:
                parts.append(current)
                current = ""
            parts.extend(word[i : i + max_chars] for i in range(0, len(word), max_chars))
            continue

        candidate = f"{current} {word}".strip()
        if current and len(candidate) > max_chars:
            parts.append(current)
            current = word
        else:
            current = candidate

    if current:
        parts.append(current)
    return parts


def render_chunks_to_file(
    client: ElevenLabsDialogueClient,
    chunks: list[DialogueChunk],
    output_path: str | Path,
    *,
    model_id: str,
    output_format: str,
    language_code: str | None,
    settings: dict[str, Any] | None = None,
    text_normalization: str,
    seed: int | None,
    delay_seconds: float = 0.0,
) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_file = tempfile.NamedTemporaryFile(
        mode="wb",
        delete=False,
        dir=str(output.parent),
        prefix=f".{output.name}.",
        suffix=".part",
    )
    temp_path = Path(temp_file.name)

    try:
        with temp_file:
            for index, chunk in enumerate(chunks, start=1):
                print(
                    f"Generating chunk {index}/{len(chunks)} "
                    f"({len(chunk.inputs)} lines, {chunk.character_count} chars)..."
                )
                audio = client.create_dialogue(
                    chunk.inputs,
                    model_id=model_id,
                    output_format=output_format,
                    language_code=language_code,
                    settings=settings,
                    text_normalization=text_normalization,
                    seed=seed,
                )
                temp_file.write(audio)
                if delay_seconds > 0 and index < len(chunks):
                    time.sleep(delay_seconds)

        os.replace(temp_path, output)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def load_env_file(path: str | Path) -> None:
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        existing = os.environ.get(key, "")
        if key and (key not in os.environ or not existing or is_placeholder_env_value(existing)):
            os.environ[key] = value


def is_placeholder_env_value(value: str) -> bool:
    normalized = value.strip().casefold()
    return normalized in {
        "your_api_key_here",
        "your_openai_api_key_here",
        "your_elevenlabs_api_key_here",
    }
