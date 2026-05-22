from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re


CHARACTER_LINE_RE = re.compile(r"^\[(?P<character>[^\]\r\n]+)\]\s*(?P<text>.*)$")


@dataclass(frozen=True)
class DialogueLine:
    character: str
    text: str
    line_number: int


class ChapterParseError(ValueError):
    """Raised when a chapter file cannot be parsed."""


def parse_chapter(path: str | Path) -> list[DialogueLine]:
    """Parse a chapter text file in `[character] text` format.

    Blank lines are ignored. A non-blank line without a character tag is treated
    as a continuation of the previous character's text so wrapped paragraphs are
    comfortable to edit by hand.
    """

    chapter_path = Path(path)
    return parse_chapter_text(chapter_path.read_text(encoding="utf-8"), source=str(chapter_path))


def parse_chapter_text(text: str, *, source: str = "<text>") -> list[DialogueLine]:
    """Parse chapter text in `[character] text` format."""

    lines: list[DialogueLine] = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        match = CHARACTER_LINE_RE.match(stripped)
        if match:
            character = _normalize_character(match.group("character"))
            text = _normalize_text(match.group("text"))
            if not character:
                raise ChapterParseError(f"Line {line_number}: character name is empty.")
            if not text:
                raise ChapterParseError(f"Line {line_number}: dialogue text is empty.")
            lines.append(DialogueLine(character=character, text=text, line_number=line_number))
            continue

        if not lines:
            raise ChapterParseError(
                f"Line {line_number}: expected '[character] text' before continuation text."
            )

        previous = lines[-1]
        lines[-1] = DialogueLine(
            character=previous.character,
            text=f"{previous.text} {_normalize_text(stripped)}",
            line_number=previous.line_number,
        )

    if not lines:
        raise ChapterParseError(f"{source} does not contain any dialogue lines.")

    return lines


def characters_in_order(lines: list[DialogueLine]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for line in lines:
        if line.character not in seen:
            seen.add(line.character)
            ordered.append(line.character)
    return ordered


def _normalize_character(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
