from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json
import os
import re
import shutil
import threading
import uuid

from audiobook_creator.parser import CHARACTER_LINE_RE


DEFAULT_DATA_DIR = Path("web_data")


class NotFoundError(KeyError):
    """Raised when a requested book, chapter, or job does not exist."""


class ProjectStore:
    def __init__(self, root: str | Path = DEFAULT_DATA_DIR) -> None:
        self.root = Path(root)
        self.books_dir = self.root / "books"
        self.audio_dir = self.root / "audio"
        self._lock = threading.RLock()
        self.books_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)

    def list_books(self) -> list[dict[str, Any]]:
        with self._lock:
            summaries = [self._book_summary(self._read_book(path)) for path in self._book_paths()]
        summaries.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
        return summaries

    def create_book(self, title: str) -> dict[str, Any]:
        title = clean_title(title, "Untitled Book")
        now = utc_now()
        book = {
            "id": new_id(),
            "title": title,
            "description": "",
            "created_at": now,
            "updated_at": now,
            "characters": [],
            "chapters": [],
            "generations": [],
        }
        with self._lock:
            self._write_book(book)
        return deepcopy(book)

    def get_book(self, book_id: str) -> dict[str, Any]:
        with self._lock:
            return deepcopy(self._load_book(book_id))

    def update_book(self, book_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            book = self._load_book(book_id)
            if "title" in patch:
                book["title"] = clean_title(str(patch["title"]), "Untitled Book")
            if "description" in patch:
                book["description"] = str(patch["description"] or "")
            touch(book)
            self._write_book(book)
            return deepcopy(book)

    def delete_book(self, book_id: str) -> None:
        with self._lock:
            path = self._book_path(book_id)
            if not path.exists():
                raise NotFoundError(f"Book {book_id!r} was not found.")
            path.unlink()
            shutil.rmtree(self.audio_dir / safe_segment(book_id), ignore_errors=True)

    def create_chapter(self, book_id: str, title: str, text: str = "") -> dict[str, Any]:
        with self._lock:
            book = self._load_book(book_id)
            now = utc_now()
            chapter = {
                "id": new_id(),
                "title": clean_title(title, f"Chapter {len(book['chapters']) + 1}"),
                "text": str(text or ""),
                "order": len(book["chapters"]),
                "created_at": now,
                "updated_at": now,
            }
            book["chapters"].append(chapter)
            sync_detected_characters(book)
            touch(book)
            self._write_book(book)
            return deepcopy(chapter)

    def update_chapter(
        self,
        book_id: str,
        chapter_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            book = self._load_book(book_id)
            chapter = find_chapter(book, chapter_id)
            if "title" in patch:
                chapter["title"] = clean_title(str(patch["title"]), "Untitled Chapter")
            if "text" in patch:
                chapter["text"] = str(patch["text"] or "")
            if "order" in patch:
                chapter["order"] = int(patch["order"])
            chapter["updated_at"] = utc_now()
            sync_detected_characters(book)
            touch(book)
            self._write_book(book)
            return deepcopy(chapter)

    def delete_chapter(self, book_id: str, chapter_id: str) -> None:
        with self._lock:
            book = self._load_book(book_id)
            original_count = len(book["chapters"])
            book["chapters"] = [
                chapter for chapter in book["chapters"] if chapter.get("id") != chapter_id
            ]
            if len(book["chapters"]) == original_count:
                raise NotFoundError(f"Chapter {chapter_id!r} was not found.")
            for index, chapter in enumerate(sorted_chapters(book)):
                chapter["order"] = index
            touch(book)
            self._write_book(book)

    def upsert_character(self, book_id: str, character: dict[str, Any]) -> dict[str, Any]:
        name = clean_character_name(str(character.get("name") or ""))
        if not name:
            raise ValueError("Character name is required.")

        with self._lock:
            book = self._load_book(book_id)
            existing = find_character(book, name)
            now = utc_now()
            if existing is None:
                existing = {
                    "name": name,
                    "voice": "",
                    "id": "",
                    "notes": "",
                    "created_at": now,
                    "updated_at": now,
                }
                book["characters"].append(existing)

            if "voice" in character:
                existing["voice"] = str(character.get("voice") or "")
            if "voice name" in character:
                existing["voice"] = str(character.get("voice name") or "")
            if "id" in character:
                existing["id"] = str(character.get("id") or "")
            if "voice_id" in character:
                existing["id"] = str(character.get("voice_id") or "")
            if "notes" in character:
                existing["notes"] = str(character.get("notes") or "")
            if "rate" in character:
                existing["rate"] = clean_optional_float(character.get("rate"))
            if "fiat_rate" in character:
                existing["fiat_rate"] = clean_optional_float(character.get("fiat_rate"))
            if "source" in character:
                existing["source"] = str(character.get("source") or "")
            if "category" in character:
                existing["category"] = str(character.get("category") or "")
            if "preview_url" in character:
                existing["preview_url"] = str(character.get("preview_url") or "")
            existing["updated_at"] = now
            sort_characters(book)
            touch(book)
            self._write_book(book)
            return deepcopy(existing)

    def merge_characters(self, book_id: str, source_name: str, target_name: str) -> dict[str, Any]:
        source_name = clean_character_name(source_name)
        target_name = clean_character_name(target_name)
        if not source_name or not target_name:
            raise ValueError("Source and target character names are required.")
        if source_name == target_name:
            return self.get_book(book_id)

        with self._lock:
            book = self._load_book(book_id)
            source = find_character(book, source_name)
            target = find_character(book, target_name)
            now = utc_now()

            if target is None:
                target = {
                    "name": target_name,
                    "voice": "",
                    "id": "",
                    "notes": "",
                    "created_at": now,
                    "updated_at": now,
                }
                book["characters"].append(target)

            if source is not None:
                if not target.get("voice") and source.get("voice"):
                    target["voice"] = source.get("voice", "")
                if not target.get("id") and source.get("id"):
                    target["id"] = source.get("id", "")
                if source.get("notes") and source.get("notes") != target.get("notes"):
                    target["notes"] = "\n".join(
                        item for item in [target.get("notes", ""), source.get("notes", "")] if item
                    )
                for field in ("rate", "fiat_rate", "source", "category", "preview_url"):
                    if not target.get(field) and source.get(field):
                        target[field] = source[field]
                book["characters"] = [
                    character
                    for character in book.get("characters", [])
                    if character.get("name") != source_name
                ]

            replacements = 0
            for chapter in book.get("chapters", []):
                text, count = replace_character_tags(
                    str(chapter.get("text") or ""),
                    source_name=source_name,
                    target_name=target_name,
                )
                if count:
                    chapter["text"] = text
                    chapter["updated_at"] = now
                    replacements += count

            if source is None and replacements == 0:
                raise NotFoundError(f"Character {source_name!r} was not found.")

            target["updated_at"] = now
            sync_detected_characters(book)
            sort_characters(book)
            touch(book)
            self._write_book(book)
            return deepcopy(book)

    def delete_character(self, book_id: str, name: str) -> dict[str, Any]:
        name = clean_character_name(name)
        if not name:
            raise ValueError("Character name is required.")

        with self._lock:
            book = self._load_book(book_id)
            original_count = len(book.get("characters", []))
            book["characters"] = [
                character for character in book.get("characters", []) if character.get("name") != name
            ]
            if len(book["characters"]) == original_count:
                raise NotFoundError(f"Character {name!r} was not found.")
            touch(book)
            self._write_book(book)
            return deepcopy(book)

    def import_characters(self, book_id: str, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        imported: list[dict[str, Any]] = []
        for entry in entries:
            imported.append(self.upsert_character(book_id, entry))
        return imported

    def add_generation(self, book_id: str, generation: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            book = self._load_book(book_id)
            generation = deepcopy(generation)
            generation.setdefault("id", new_id())
            generation.setdefault("created_at", utc_now())
            generation.setdefault("updated_at", utc_now())
            book["generations"].append(generation)
            touch(book)
            self._write_book(book)
            return deepcopy(generation)

    def update_generation(
        self,
        book_id: str,
        generation_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            book = self._load_book(book_id)
            generation = find_generation(book, generation_id)
            generation.update(deepcopy(patch))
            generation["updated_at"] = utc_now()
            touch(book)
            self._write_book(book)
            return deepcopy(generation)

    def find_generation_by_id(self, generation_id: str) -> tuple[str, dict[str, Any]]:
        with self._lock:
            for path in self._book_paths():
                book = self._read_book(path)
                for generation in book.get("generations", []):
                    if generation.get("id") == generation_id:
                        return book["id"], deepcopy(generation)
        raise NotFoundError(f"Generation {generation_id!r} was not found.")

    def audio_path(self, book_id: str, chapter_id: str, generation_id: str) -> Path:
        directory = self.audio_dir / safe_segment(book_id) / safe_segment(chapter_id)
        directory.mkdir(parents=True, exist_ok=True)
        return directory / f"{safe_segment(generation_id)}.mp3"

    def _book_paths(self) -> list[Path]:
        return sorted(self.books_dir.glob("*.json"))

    def _book_path(self, book_id: str) -> Path:
        return self.books_dir / f"{safe_segment(book_id)}.json"

    def _load_book(self, book_id: str) -> dict[str, Any]:
        path = self._book_path(book_id)
        if not path.exists():
            raise NotFoundError(f"Book {book_id!r} was not found.")
        return self._read_book(path)

    def _read_book(self, path: Path) -> dict[str, Any]:
        data = json.loads(path.read_text(encoding="utf-8"))
        normalize_book(data)
        return data

    def _write_book(self, book: dict[str, Any]) -> None:
        normalize_book(book)
        path = self._book_path(book["id"])
        tmp_path = path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(book, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp_path, path)

    def _book_summary(self, book: dict[str, Any]) -> dict[str, Any]:
        generations = book.get("generations", [])
        latest_generation = generations[-1] if generations else None
        return {
            "id": book["id"],
            "title": book["title"],
            "description": book.get("description", ""),
            "created_at": book.get("created_at"),
            "updated_at": book.get("updated_at"),
            "chapter_count": len(book.get("chapters", [])),
            "character_count": len(book.get("characters", [])),
            "latest_generation": latest_generation,
        }


def normalize_book(book: dict[str, Any]) -> None:
    book.setdefault("id", new_id())
    book.setdefault("title", "Untitled Book")
    book.setdefault("description", "")
    book.setdefault("created_at", utc_now())
    book.setdefault("updated_at", utc_now())
    book.setdefault("characters", [])
    book.setdefault("chapters", [])
    book.setdefault("generations", [])
    sort_characters(book)
    book["chapters"] = sorted_chapters(book)


def sync_detected_characters(book: dict[str, Any]) -> None:
    existing = {character.get("name"): character for character in book.get("characters", [])}
    for chapter in book.get("chapters", []):
        for name in detect_character_names(str(chapter.get("text") or "")):
            if name in existing:
                continue
            now = utc_now()
            character = {
                "name": name,
                "voice": "",
                "id": "",
                "notes": "",
                "created_at": now,
                "updated_at": now,
            }
            book["characters"].append(character)
            existing[name] = character
    sort_characters(book)


def detect_character_names(text: str) -> list[str]:
    seen: set[str] = set()
    names: list[str] = []
    for raw_line in text.splitlines():
        match = CHARACTER_LINE_RE.match(raw_line.strip())
        if not match:
            continue
        name = re.sub(r"\s+", " ", match.group("character")).strip()
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def replace_character_tags(text: str, *, source_name: str, target_name: str) -> tuple[str, int]:
    source_name = clean_character_name(source_name)
    target_name = clean_character_name(target_name)
    count = 0
    rewritten_lines: list[str] = []

    for line in text.splitlines(keepends=True):
        match = CHARACTER_LINE_RE.match(line)
        if not match or clean_character_name(match.group("character")) != source_name:
            rewritten_lines.append(line)
            continue

        start, end = match.span("character")
        rewritten_lines.append(f"{line[:start]}{target_name}{line[end:]}")
        count += 1

    return "".join(rewritten_lines), count


def find_chapter(book: dict[str, Any], chapter_id: str) -> dict[str, Any]:
    for chapter in book.get("chapters", []):
        if chapter.get("id") == chapter_id:
            return chapter
    raise NotFoundError(f"Chapter {chapter_id!r} was not found.")


def find_character(book: dict[str, Any], name: str) -> dict[str, Any] | None:
    for character in book.get("characters", []):
        if character.get("name") == name:
            return character
    return None


def find_generation(book: dict[str, Any], generation_id: str) -> dict[str, Any]:
    for generation in book.get("generations", []):
        if generation.get("id") == generation_id:
            return generation
    raise NotFoundError(f"Generation {generation_id!r} was not found.")


def sorted_chapters(book: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(book.get("chapters", []), key=lambda item: (item.get("order", 0), item.get("created_at", "")))


def sort_characters(book: dict[str, Any]) -> None:
    book["characters"] = sorted(
        book.get("characters", []),
        key=lambda item: str(item.get("name") or "").casefold(),
    )


def touch(book: dict[str, Any]) -> None:
    book["updated_at"] = utc_now()


def clean_title(value: str, fallback: str) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    return value or fallback


def clean_character_name(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def clean_optional_float(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_segment(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(value))


def new_id() -> str:
    return uuid.uuid4().hex


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
