from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import os
import urllib.error
import urllib.request

from audiobook_creator.elevenlabs_api import load_env_file
from audiobook_creator.web.ai_bridge import (
    apply_agent_payload,
    build_agent_prompt,
    parse_agent_response,
)
from audiobook_creator.web.store import ProjectStore, find_chapter


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_OPENAI_MODEL = "gpt-5.5"
DEFAULT_OPENAI_TIMEOUT_SECONDS = 900


class AiRuntimeError(RuntimeError):
    """Raised when the configured AI runtime cannot process a chapter."""


def process_chapter_with_ai(
    store: ProjectStore,
    *,
    book_id: str,
    chapter_id: str,
    voice_catalog: list[dict[str, Any]],
) -> dict[str, Any]:
    book = store.get_book(book_id)
    chapter = find_chapter(book, chapter_id)
    prompt = build_agent_prompt(book=book, chapter=chapter, voice_catalog=voice_catalog)
    response_text = run_openai_agent(prompt)
    payload = parse_agent_response(response_text)
    result = apply_agent_payload(
        store,
        book_id=book_id,
        chapter_id=chapter_id,
        payload=payload,
    )
    result["raw_response"] = response_text
    return result


def run_openai_agent(prompt: str) -> str:
    load_env_file(PROJECT_ROOT / ".env")
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise AiRuntimeError("Missing OPENAI_API_KEY. Add it to .env and restart or retry.")

    model = os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip() or DEFAULT_OPENAI_MODEL
    timeout = int(os.environ.get("OPENAI_TIMEOUT_SECONDS", str(DEFAULT_OPENAI_TIMEOUT_SECONDS)))
    payload: dict[str, Any] = {
        "model": model,
        "input": [
            {
                "role": "developer",
                "content": (
                    "You are the Audiobook Creator cast-packaging agent. "
                    "Return only the structured JSON object requested by the user."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "chapter_cast_package",
                "description": "Speaker-tagged chapter script and character voice assignments.",
                "schema": agent_output_json_schema(),
                "strict": True,
            }
        },
    }

    reasoning_effort = os.environ.get("OPENAI_REASONING_EFFORT", "").strip()
    if reasoning_effort:
        payload["reasoning"] = {"effort": reasoning_effort}

    request = urllib.request.Request(
        OPENAI_RESPONSES_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response_data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace").strip()
        raise AiRuntimeError(f"OpenAI API returned HTTP {exc.code}: {body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise AiRuntimeError(f"Could not reach OpenAI API: {exc.reason}") from exc

    text = extract_response_text(response_data)
    if not text:
        raise AiRuntimeError("OpenAI response did not contain output text.")
    return text


def extract_response_text(response: dict[str, Any]) -> str:
    output_text = response.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    msg = response.get("msg")
    if isinstance(msg, dict):
        msg_text = extract_response_text(msg)
        if msg_text:
            return msg_text
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return content

    content = response.get("content")
    if isinstance(content, str) and content.strip():
        return content

    texts: list[str] = []
    for item in response.get("output", []) if isinstance(response.get("output"), list) else []:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                text = part.get("text") or part.get("content")
                if isinstance(text, str):
                    texts.append(text)
        text = item.get("text")
        if isinstance(text, str):
            texts.append(text)

    choices = response.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict) and isinstance(message.get("content"), str):
                texts.append(message["content"])
            if isinstance(first.get("text"), str):
                texts.append(first["text"])

    text = "\n".join(part.strip() for part in texts if part.strip()).strip()
    return text


def agent_output_json_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["characters", "tagged_script", "warnings"],
        "properties": {
            "characters": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["name", "voice", "id", "aliases", "is_new", "notes"],
                    "properties": {
                        "name": {"type": "string"},
                        "voice": {"type": "string"},
                        "id": {"type": "string"},
                        "aliases": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "is_new": {"type": "boolean"},
                        "notes": {"type": "string"},
                    },
                },
            },
            "tagged_script": {"type": "string"},
            "warnings": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
    }
