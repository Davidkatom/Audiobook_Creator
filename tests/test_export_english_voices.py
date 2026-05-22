from __future__ import annotations

import unittest

from scripts.export_english_voices import (
    build_export_document,
    dedupe_voices,
    english_match_reasons,
    is_english_voice,
)


class EnglishVoiceExportTests(unittest.TestCase):
    def test_detects_verified_english_language(self) -> None:
        voice = {
            "voice_id": "voice-1",
            "name": "Narrator",
            "verified_languages": [{"language": "en", "locale": "en-US"}],
        }

        self.assertTrue(is_english_voice(voice))
        self.assertIn("verified_languages[0].language=en", english_match_reasons(voice))

    def test_detects_shared_voice_english_language(self) -> None:
        voice = {
            "voice_id": "voice-shared",
            "name": "Shared Narrator",
            "language": "en",
            "accent": "american",
        }

        self.assertTrue(is_english_voice(voice))
        self.assertIn("language=en", english_match_reasons(voice))
        self.assertIn("accent=american", english_match_reasons(voice))

    def test_detects_english_accent_label(self) -> None:
        voice = {
            "voice_id": "voice-2",
            "name": "Actor",
            "labels": {"accent": "American", "gender": "female"},
        }

        self.assertTrue(is_english_voice(voice))
        self.assertIn("labels.accent=American", english_match_reasons(voice))

    def test_excludes_non_english_metadata(self) -> None:
        voice = {
            "voice_id": "voice-3",
            "name": "German Actor",
            "verified_languages": [{"language": "de", "locale": "de-DE"}],
            "labels": {"accent": "German"},
        }

        self.assertFalse(is_english_voice(voice))

    def test_build_export_document_sorts_by_name(self) -> None:
        document = build_export_document(
            [
                {"voice_id": "b", "name": "Zed", "labels": {"accent": "British"}},
                {"voice_id": "a", "name": "Alice", "labels": {"accent": "American"}},
            ],
            total_available=2,
        )

        self.assertEqual(document["count"], 2)
        self.assertEqual(document["source"], "v2")
        self.assertEqual([voice["name"] for voice in document["voices"]], ["Alice", "Zed"])

    def test_dedupe_voices_keeps_first_voice_id(self) -> None:
        voices = dedupe_voices(
            [
                {"voice_id": "same", "name": "First"},
                {"voice_id": "same", "name": "Second"},
                {"voice_id": "other", "name": "Other"},
            ]
        )

        self.assertEqual([voice["name"] for voice in voices], ["First", "Other"])


if __name__ == "__main__":
    unittest.main()
