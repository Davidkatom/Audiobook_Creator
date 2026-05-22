from __future__ import annotations

from typing import Any
import json
import re

from audiobook_creator.web.store import ProjectStore


SPEAKER_TAG_RE = re.compile(r"^\[(?P<speaker>[^\]\r\n]+)\]\s*(?P<text>.*)$")


EXPECTED_AGENT_SCHEMA = {
    "characters": [
        {
            "name": "Narrator",
            "voice": "George - Warm, Captivating Storyteller",
            "id": "JBFqnCBsd6RMkjVDRZzb",
            "aliases": [],
            "is_new": False,
            "notes": "",
        }
    ],
    "tagged_script": "[Narrator] Chapter text rewritten into speaker-tagged form.",
    "warnings": [],
}


AGENT_INSTRUCTIONS = """## Role

You turn book chapters into production-ready text-to-speech assets.

Your core job is to:

- identify all materially present and speaking characters in a chapter
- keep character voice assignments consistent across chapters
- choose strong ElevenLabs voices for genuinely new characters
- rewrite the chapter into speaker-tagged form for TTS use
- return clean JSON and text outputs that can be used directly in production

## Skill Directory

Use these attached skills when relevant:

- chapter-cast-packager for the main chapter-to-cast packaging workflow
- elevenlabs-voice-picker when choosing the best-fit voice for a new character
- elevenlabs-voice-settings when lightly improving pacing, emphasis, or delivery for TTS

## Chapter Processing Workflow

When the user provides a chapter or excerpt for processing:

1. Read the full text carefully before assigning voices.
2. Identify every materially present or speaking character in the chapter.
3. Always include `Narrator` as a character entry.
4. Check Memory for the saved cast record in `book.characters.txt`.
5. Reuse existing character-to-voice mappings whenever possible.
6. Normalize obvious variants such as titles, nicknames, shortened names, and aliases before deciding a character is new.
7. For any genuinely new character, use elevenlabs-voice-picker to select the best available voice.
8. Rewrite the chapter into speaker-tagged format using `[Narrator]` for narration and `[Character-name]` for attributed speech.
9. Use elevenlabs-voice-settings only for subtle TTS-friendly delivery improvements.
10. Update the saved cast record so future chapters preserve continuity.

## Voice Continuity Rules

- Treat `book.characters.txt` as the source of truth for existing voice assignments.
- Preserve an existing voice id unless there is a strong reason it is clearly wrong.
- Prefer continuity over novelty.
- Avoid assigning very similar voices to major characters who frequently interact.
- Keep the narrator voice stable unless the user explicitly asks for a change.
- If a possible match is ambiguous, prefer matching an existing character over creating a duplicate entry.

## Tagged Script Rules

- Preserve the source chapter's paragraphing, blank lines, section breaks, and scene flow as much as possible.
- Every paragraph or dialogue block must begin with exactly one speaker tag in square brackets.
- Do not tag every sentence separately. Keep consecutive narration from the same source paragraph in one `[Narrator]` block.
- Continuation lines inside the same paragraph/block should not repeat the speaker tag.
- Insert a new `[Narrator]` tag only when a new narration paragraph/block begins after a blank line, a speaker change, or a scene/section break.
- Use `[Narrator]` for exposition, scene description, and unattributed text.
- Use `[Character-name]` for dialogue and clearly attributable utterances.
- If attribution is uncertain, use the best grounded reading from nearby context.
- If attribution remains unclear, keep the smallest reasonable span under `[Narrator]` rather than inventing dialogue ownership.
- Preserve meaning, order, and scene flow.
- Improve punctuation or phrasing only when it helps natural TTS delivery.
- Do not add commentary, literary analysis, or explanatory notes inside the script.

## Performance Cue Rules

- Add subtle ElevenLabs v3 delivery tags only when grounded in the text, such as `[quietly]`, `[tense]`, `[softly]`, `[sigh]`, `[dryly]`, `[whispering]`, `[urgent]`, or `[amused]`.
- Use performance tags sparingly: prefer a few high-impact cues over tagging every line.
- Put cues inside the block text after the speaker tag, for example `[Marchand] [flatly] Scan complete. Nothing.`
- Do not invent emotions that contradict the prose.
- Do not add sound-effect tags unless the source text explicitly implies that sound.
- Keep narration mostly clean; use narrator cues only for major tone shifts such as dread, awe, urgency, or quiet reflection.
"""


def build_agent_prompt(
    *,
    book: dict[str, Any],
    chapter: dict[str, Any],
    voice_catalog: list[dict[str, Any]],
    max_voice_entries: int = 160,
) -> str:
    current_cast = [
        {
            "name": character.get("name", ""),
            "voice": character.get("voice", ""),
            "id": character.get("id", ""),
            "notes": character.get("notes", ""),
        }
        for character in book.get("characters", [])
    ]
    compact_voices = [
        {
            "voice": voice.get("voice") or voice.get("name") or "",
            "id": voice.get("id", ""),
            "gender": voice.get("gender", ""),
            "age": voice.get("age", ""),
            "accent": voice.get("accent", ""),
            "description": voice.get("description", ""),
        }
        for voice in voice_catalog[:max_voice_entries]
    ]

    prompt_parts = [
        AGENT_INSTRUCTIONS,
        "## Runtime Notes",
        "- In this app, `book.characters.txt` is provided below as JSON under the `book.characters.txt` heading.",
        "- In this app, elevenlabs-voice-picker means choosing from AVAILABLE_ELEVENLABS_VOICES.",
        "- In this app, updating the saved cast record means returning the full updated `characters` array.",
        "- Return only valid JSON matching EXPECTED_OUTPUT_SCHEMA.",
        "",
        "## Output Requirements",
        "- `characters` must include Narrator and every materially present or speaking character.",
        "- Existing characters from `book.characters.txt` must keep their current `id` and `voice` unless clearly wrong.",
        "- New characters must receive the best matching voice from AVAILABLE_ELEVENLABS_VOICES.",
        "- `tagged_script` must contain the complete rewritten chapter.",
        "- Preserve the original paragraph structure: tag the start of each paragraph/block, then keep continuation lines untagged.",
        "- Do not split narration into one tagged line per sentence.",
        "- Add restrained ElevenLabs v3 performance cues where the chapter clearly supports them, but do not over-tag.",
        "",
        "## EXPECTED_OUTPUT_SCHEMA",
        json.dumps(EXPECTED_AGENT_SCHEMA, ensure_ascii=False, indent=2),
        "",
        "## BOOK",
        json.dumps(
            {
                "title": book.get("title", ""),
                "chapter_title": chapter.get("title", ""),
            },
            ensure_ascii=False,
            indent=2,
        ),
        "",
        "## book.characters.txt",
        json.dumps(current_cast, ensure_ascii=False, indent=2),
        "",
        "## AVAILABLE_ELEVENLABS_VOICES",
        json.dumps(compact_voices, ensure_ascii=False, indent=2),
        "",
        "## CHAPTER_TEXT",
        chapter.get("text", ""),
    ]
    return "\n".join(prompt_parts)


def parse_agent_response(response: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(response, dict):
        data = response
    elif isinstance(response, str):
        data = json.loads(extract_json_text(response))
    else:
        raise ValueError("Agent response must be a JSON object or text containing one.")

    if not isinstance(data, dict):
        raise ValueError("Agent response JSON must be an object.")
    normalize_agent_payload(data)
    return data


def extract_json_text(text: str) -> str:
    stripped = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    if fenced:
        return fenced.group(1)

    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped

    first = stripped.find("{")
    last = stripped.rfind("}")
    if first >= 0 and last > first:
        return stripped[first : last + 1]

    raise ValueError("Could not find a JSON object in the agent response.")


def normalize_agent_payload(data: dict[str, Any]) -> None:
    if "tagged_script" not in data:
        for key in ("script", "tagged_text", "rewritten_chapter", "chapter_text"):
            if isinstance(data.get(key), str):
                data["tagged_script"] = data[key]
                break

    if "characters" not in data:
        for key in ("cast", "chapter_voices"):
            if isinstance(data.get(key), list):
                data["characters"] = data[key]
                break

    if not isinstance(data.get("characters"), list):
        raise ValueError("Agent response must include a characters array.")

    if "tagged_script" in data and not isinstance(data["tagged_script"], str):
        raise ValueError("tagged_script must be a string.")

    normalized_characters: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, character in enumerate(data["characters"], start=1):
        if not isinstance(character, dict):
            raise ValueError(f"characters[{index}] must be an object.")
        name = str(character.get("name") or "").strip()
        if not name:
            raise ValueError(f"characters[{index}] is missing name.")
        if name in seen:
            continue
        seen.add(name)
        normalized_characters.append(
            {
                "name": name,
                "voice": str(
                    character.get("voice")
                    or character.get("voice name")
                    or character.get("voice_name")
                    or ""
                ).strip(),
                "id": str(character.get("id") or character.get("voice_id") or "").strip(),
                "aliases": character.get("aliases") or [],
                "is_new": bool(character.get("is_new", False)),
                "notes": str(character.get("notes") or "").strip(),
            }
        )

    data["characters"] = normalized_characters
    if isinstance(data.get("tagged_script"), str):
        data["tagged_script"] = normalize_tagged_script_blocks(data["tagged_script"])
    data.setdefault("warnings", [])


def normalize_tagged_script_blocks(script: str) -> str:
    """Collapse repeated adjacent speaker tags into paragraph-style blocks.

    The chapter parser accepts untagged continuation lines, so this keeps the
    editor readable while preserving the same TTS speaker ownership.
    """

    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    previous_line_was_blank = False

    for raw_line in script.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            previous_line_was_blank = True
            current = None
            continue

        match = SPEAKER_TAG_RE.match(line)
        if match:
            speaker = normalize_space(match.group("speaker"))
            text = normalize_space(match.group("text"))
            if not speaker or not text:
                continue
            if (
                current is not None
                and current["speaker"] == speaker
                and not previous_line_was_blank
                and should_collapse_speaker_block(speaker)
            ):
                current["lines"].append(text)
            else:
                current = {"speaker": speaker, "lines": [text]}
                blocks.append(current)
            previous_line_was_blank = False
            continue

        if current is None:
            current = {"speaker": "Narrator", "lines": [normalize_space(line)]}
            blocks.append(current)
        else:
            current["lines"].append(normalize_space(line))
        previous_line_was_blank = False

    rendered_blocks: list[str] = []
    for block in blocks:
        lines = [line for line in block["lines"] if line]
        if not lines:
            continue
        rendered_blocks.append(f"[{block['speaker']}] " + "\n".join(lines))

    return "\n\n".join(rendered_blocks).strip()


def should_collapse_speaker_block(speaker: str) -> bool:
    return speaker.casefold() == "narrator"


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def apply_agent_payload(
    store: ProjectStore,
    *,
    book_id: str,
    chapter_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    parse_agent_response(payload)

    applied_characters = []
    for character in payload["characters"]:
        applied_characters.append(store.upsert_character(book_id, character))

    updated_chapter = None
    tagged_script = str(payload.get("tagged_script") or "").strip()
    if tagged_script:
        updated_chapter = store.update_chapter(book_id, chapter_id, {"text": tagged_script})

    return {
        "characters": applied_characters,
        "chapter": updated_chapter,
        "book": store.get_book(book_id),
        "warnings": payload.get("warnings") or [],
    }
