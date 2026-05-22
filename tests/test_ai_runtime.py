from __future__ import annotations

import json
import tempfile
import unittest
from unittest.mock import patch

from audiobook_creator.web.ai_runtime import (
    agent_output_json_schema,
    extract_response_text,
    process_chapter_with_ai,
)
from audiobook_creator.web.store import ProjectStore


class AiRuntimeTests(unittest.TestCase):
    def test_extract_response_text_from_responses_shape(self) -> None:
        text = extract_response_text(
            {
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "{\"characters\": [], \"tagged_script\": \"\"}",
                            }
                        ],
                    }
                ]
            }
        )

        self.assertIn("tagged_script", text)

    def test_agent_output_schema_requires_expected_fields(self) -> None:
        schema = agent_output_json_schema()

        self.assertIn("characters", schema["required"])
        self.assertIn("tagged_script", schema["required"])
        self.assertNotIn("examples", schema)

    def test_process_chapter_with_ai_applies_response(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            book = store.create_book("Book")
            chapter = store.create_chapter(book["id"], "Chapter", "Alice said hello.")
            response = json.dumps(
                {
                    "characters": [
                        {"name": "Narrator", "voice": "George", "id": "voice-a"},
                        {"name": "Alice", "voice": "Aria", "id": "voice-b"},
                    ],
                    "tagged_script": "[Narrator] Alice entered.\n[Alice] Hello.",
                }
            )

            with patch("audiobook_creator.web.ai_runtime.run_openai_agent", return_value=response):
                result = process_chapter_with_ai(
                    store,
                    book_id=book["id"],
                    chapter_id=chapter["id"],
                    voice_catalog=[],
                )

        self.assertEqual(len(result["book"]["characters"]), 2)
        self.assertEqual(result["chapter"]["text"], "[Narrator] Alice entered.\n\n[Alice] Hello.")


if __name__ == "__main__":
    unittest.main()
