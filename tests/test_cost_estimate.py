from __future__ import annotations

import unittest

from audiobook_creator.parser import parse_chapter_text
from audiobook_creator.web.jobs import dialogue_settings_for_profile, estimate_generation_cost


class CostEstimateTests(unittest.TestCase):
    def test_estimate_uses_model_price_and_voice_multiplier(self) -> None:
        lines = parse_chapter_text("[Narrator] 12345\n[Premium] 12345\n")
        book = {
            "characters": [
                {"name": "Narrator", "id": "voice-a", "rate": 1},
                {"name": "Premium", "id": "voice-b", "rate": 2, "fiat_rate": 0.2},
            ]
        }

        estimate = estimate_generation_cost(lines, book, model_id="eleven_v3")

        self.assertEqual(estimate["total_text_chars"], 10)
        self.assertEqual(estimate["price_per_1000_usd"], 0.10)
        self.assertAlmostEqual(estimate["base_usd"], 0.001)
        self.assertAlmostEqual(estimate["estimated_usd"], 0.0015)
        self.assertEqual(estimate["custom_rate_speakers"][0]["name"], "Premium")

    def test_delivery_profiles_return_dialogue_settings(self) -> None:
        expressive = dialogue_settings_for_profile("expressive")
        unknown = dialogue_settings_for_profile("not-real")

        self.assertLess(expressive["stability"], 0.5)
        self.assertIn("speed", expressive)
        self.assertEqual(unknown, expressive)


if __name__ == "__main__":
    unittest.main()
