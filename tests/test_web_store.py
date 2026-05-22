from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from audiobook_creator.web.store import ProjectStore


class ProjectStoreTests(unittest.TestCase):
    def test_create_book_chapter_and_detect_characters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(Path(tmp))
            book = store.create_book("My Book")
            chapter = store.create_chapter(
                book["id"],
                "Chapter 1",
                "[Narrator] Hello.\n[Alice] Hi.\n",
            )

            loaded = store.get_book(book["id"])

        self.assertEqual(chapter["title"], "Chapter 1")
        self.assertEqual([item["name"] for item in loaded["characters"]], ["Alice", "Narrator"])

    def test_upsert_character_updates_existing_voice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(Path(tmp))
            book = store.create_book("My Book")
            store.upsert_character(
                book["id"],
                {"name": "Narrator", "voice": "George", "id": "voice-a"},
            )
            updated = store.upsert_character(
                book["id"],
                {"name": "Narrator", "voice": "Daniel", "id": "voice-b"},
            )

        self.assertEqual(updated["voice"], "Daniel")
        self.assertEqual(updated["id"], "voice-b")

    def test_upsert_character_preserves_voice_rate_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(Path(tmp))
            book = store.create_book("My Book")
            updated = store.upsert_character(
                book["id"],
                {
                    "name": "Narrator",
                    "voice": "Premium Voice",
                    "id": "voice-a",
                    "rate": 2,
                    "fiat_rate": 0.2,
                    "source": "voice library",
                },
            )

        self.assertEqual(updated["rate"], 2.0)
        self.assertEqual(updated["fiat_rate"], 0.2)
        self.assertEqual(updated["source"], "voice library")

    def test_merge_characters_rewrites_tags_and_preserves_voice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(Path(tmp))
            book = store.create_book("My Book")
            chapter = store.create_chapter(
                book["id"],
                "Chapter 1",
                "[Marcus] Hello.\n[Marcus Vale] Same person.\n[Narrator] Done.\n",
            )
            store.upsert_character(book["id"], {"name": "Marcus", "voice": "Deep", "id": "voice-a"})
            merged = store.merge_characters(book["id"], "Marcus Vale", "Marcus")

        updated_chapter = next(item for item in merged["chapters"] if item["id"] == chapter["id"])
        self.assertIn("[Marcus] Same person.", updated_chapter["text"])
        self.assertNotIn("[Marcus Vale]", updated_chapter["text"])
        self.assertEqual([item["name"] for item in merged["characters"]], ["Marcus", "Narrator"])
        self.assertEqual(next(item for item in merged["characters"] if item["name"] == "Marcus")["id"], "voice-a")

    def test_delete_character_removes_cast_entry_without_rewriting_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(Path(tmp))
            book = store.create_book("My Book")
            chapter = store.create_chapter(book["id"], "Chapter 1", "[Alice] Hi.\n")
            updated = store.delete_character(book["id"], "Alice")

        self.assertEqual(updated["characters"], [])
        self.assertEqual(updated["chapters"][0]["text"], chapter["text"])


if __name__ == "__main__":
    unittest.main()
