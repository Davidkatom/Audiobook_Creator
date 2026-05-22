from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from audiobook_creator.elevenlabs_api import (
    build_dialogue_inputs,
    chunk_dialogue_inputs,
    load_voice_map,
    split_text,
)
from audiobook_creator.parser import (
    ChapterParseError,
    characters_in_order,
    parse_chapter,
    parse_chapter_text,
)


class ParserTests(unittest.TestCase):
    def test_parse_chapter_text_from_editor_content(self) -> None:
        lines = parse_chapter_text("[Narrator] Hello.\n[Alice] Hi.\n")

        self.assertEqual([line.character for line in lines], ["Narrator", "Alice"])
        self.assertEqual(lines[0].line_number, 1)

    def test_parse_character_lines_and_continuations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chapter.txt"
            path.write_text(
                "[Narrator] First sentence.\n"
                "Continued sentence.\n\n"
                "[Alice] [whispering] Hello.\n",
                encoding="utf-8",
            )

            lines = parse_chapter(path)

        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].character, "Narrator")
        self.assertEqual(lines[0].text, "First sentence. Continued sentence.")
        self.assertEqual(lines[1].text, "[whispering] Hello.")
        self.assertEqual(characters_in_order(lines), ["Narrator", "Alice"])

    def test_rejects_orphan_continuation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chapter.txt"
            path.write_text("No speaker yet.\n", encoding="utf-8")

            with self.assertRaises(ChapterParseError):
                parse_chapter(path)


class ChunkingTests(unittest.TestCase):
    def test_load_voice_map_from_chapter_voices_array(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chapter_voices.json"
            path.write_text(
                "[\n"
                "  {\n"
                '    "name": "Narrator",\n'
                '    "voice": "George - Warm, Captivating Storyteller",\n'
                '    "id": "JBFqnCBsd6RMkjVDRZzb"\n'
                "  },\n"
                "  {\n"
                '    "name": "Marcus",\n'
                '    "voice": "Marcus - authoritative and deep",\n'
                '    "id": "9FU4l7JpTtyAWCwRwLe8"\n'
                "  }\n"
                "]\n",
                encoding="utf-8",
            )

            voice_map = load_voice_map(path)

        self.assertEqual(
            voice_map,
            {
                "Narrator": "JBFqnCBsd6RMkjVDRZzb",
                "Marcus": "9FU4l7JpTtyAWCwRwLe8",
            },
        )

    def test_load_voice_map_rejects_duplicate_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chapter_voices.json"
            path.write_text(
                "[\n"
                '  {"name": "Narrator", "id": "voice-a"},\n'
                '  {"name": "Narrator", "id": "voice-b"}\n'
                "]\n",
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_voice_map(path)

    def test_split_text_respects_limit(self) -> None:
        parts = split_text("One sentence. " * 20, max_chars=50)

        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(part) <= 50 for part in parts))

    def test_build_inputs_and_chunks_respect_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chapter.txt"
            path.write_text(
                "[Narrator] " + ("A long sentence. " * 20) + "\n"
                "[Alice] Short reply.\n",
                encoding="utf-8",
            )

            lines = parse_chapter(path)

        inputs = build_dialogue_inputs(
            lines,
            {"Narrator": "voice-a", "Alice": "voice-b"},
            max_chars_per_item=80,
        )
        chunks = chunk_dialogue_inputs(inputs, max_chars_per_request=120)

        self.assertGreater(len(inputs), 2)
        self.assertTrue(all(chunk.character_count <= 120 for chunk in chunks))


if __name__ == "__main__":
    unittest.main()
