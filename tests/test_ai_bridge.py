from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from audiobook_creator.web.ai_bridge import (
    apply_agent_payload,
    build_agent_prompt,
    normalize_tagged_script_blocks,
    parse_agent_response,
)
from audiobook_creator.web.store import ProjectStore


class AiBridgeTests(unittest.TestCase):
    def test_build_prompt_includes_cast_voices_and_chapter_text(self) -> None:
        prompt = build_agent_prompt(
            book={
                "title": "Book",
                "characters": [{"name": "Narrator", "voice": "George", "id": "voice-a"}],
            },
            chapter={"title": "Chapter 1", "text": "The door opened."},
            voice_catalog=[{"voice": "Marcus", "id": "voice-b", "description": "Deep"}],
        )

        self.assertIn("book.characters.txt", prompt)
        self.assertIn("AVAILABLE_ELEVENLABS_VOICES", prompt)
        self.assertIn("The door opened.", prompt)
        self.assertIn("Return only valid JSON", prompt)
        self.assertIn("chapter-cast-packager", prompt)
        self.assertIn("Every paragraph or dialogue block must begin", prompt)
        self.assertIn("Do not split narration into one tagged line per sentence", prompt)
        self.assertIn("Performance Cue Rules", prompt)

    def test_parse_agent_response_from_fenced_json(self) -> None:
        payload = parse_agent_response(
            "```json\n"
            "{\n"
            '  "characters": [{"name": "Narrator", "voice": "George", "id": "voice-a"}],\n'
            '  "tagged_script": "[Narrator] Hello."\n'
            "}\n"
            "```"
        )

        self.assertEqual(payload["characters"][0]["name"], "Narrator")
        self.assertEqual(payload["tagged_script"], "[Narrator] Hello.")

    def test_apply_agent_payload_updates_book_and_chapter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(Path(tmp))
            book = store.create_book("Book")
            chapter = store.create_chapter(book["id"], "Chapter 1", "Hello.")

            result = apply_agent_payload(
                store,
                book_id=book["id"],
                chapter_id=chapter["id"],
                payload={
                    "characters": [
                        {"name": "Narrator", "voice": "George", "id": "voice-a"}
                    ],
                    "tagged_script": "[Narrator] Hello.",
                },
            )

        self.assertEqual(result["book"]["characters"][0]["id"], "voice-a")
        self.assertEqual(result["chapter"]["text"], "[Narrator] Hello.")

    def test_normalize_tagged_script_collapses_repeated_narrator_lines(self) -> None:
        script = "\n".join(
            [
                "[Narrator] First sentence.",
                "[Narrator] Second sentence.",
                "[Marchand] Scan complete.",
                "[Narrator] New narration starts.",
                "",
                "[Narrator] New paragraph.",
                "[Narrator] Still same paragraph.",
            ]
        )

        normalized = normalize_tagged_script_blocks(script)

        self.assertEqual(
            normalized,
            "[Narrator] First sentence.\n"
            "Second sentence.\n\n"
            "[Marchand] Scan complete.\n\n"
            "[Narrator] New narration starts.\n\n"
            "[Narrator] New paragraph.\n"
            "Still same paragraph.",
        )

    def test_normalize_tagged_script_does_not_collapse_dialogue_lines(self) -> None:
        script = "[Alice] One.\n[Alice] Two."

        self.assertEqual(
            normalize_tagged_script_blocks(script),
            "[Alice] One.\n\n[Alice] Two.",
        )


if __name__ == "__main__":
    unittest.main()
