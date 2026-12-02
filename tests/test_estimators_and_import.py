import tempfile
import unittest
from pathlib import Path
from typing import Any, ClassVar

from foodbench import estimators, importer
from foodbench.dataset import load_meal
from tests.helpers import meal


class EstimatorsTest(unittest.TestCase):
    def test_parse_json_finds_the_object(self) -> None:
        self.assertEqual(estimators.parse_json('Sure:\n```json\n{"carbs_g": 42}\n```'), {"carbs_g": 42})
        with self.assertRaises(estimators.EstimateError):
            estimators.parse_json("about 40 g")

    def test_prompt_shows_only_the_mode_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            loaded = load_meal(
                meal(
                    Path(tmp),
                    "a",
                    inputs={"photos": ["photo-1.jpg"], "text": "Pasta", "text_detailed": "Pasta, voller Teller"},
                )
            )
            self.assertEqual(len(estimators.prompt(loaded, "photo")[1]), 1)
            self.assertNotIn("Pasta", estimators.prompt(loaded, "photo")[0])
            text, images = estimators.prompt(loaded, "text_detailed")
            self.assertEqual(images, [])
            self.assertIn("voller Teller", text)

    def test_config_in_the_repository_loads(self) -> None:
        loaded = estimators.load(Path(__file__).parent.parent / "estimators.toml")
        self.assertTrue(any(e.tools == ["usda"] for e in loaded))

    def test_unknown_tool_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "e.toml"
            path.write_text('[[estimator]]\nname = "x"\nprovider = "openai"\nmodel = "m"\ntools = ["nope"]\n')
            with self.assertRaises(ValueError):
                estimators.load(path)


class ImportTest(unittest.TestCase):
    RECORD: ClassVar[dict[str, Any]] = {
        "event_id": "7bd246cf-f994-4f94-84a3-6e53c8988a26",
        "at": "2026-11-24T12:31:00+07:00",
        "dish": "Balisto",
        "description": "Ein Balisto-Riegel mit 18,5 g.",
        "carbs_g": 11,
        "kind": "snack",
        "carbs_certainty": "weighed",
        "agent_carbs_g": 11.0,
        "photos": [],
        "place": "Büro",
    }

    def test_record_becomes_a_meal_without_time_or_place(self) -> None:
        data = importer.to_meal(self.RECORD, [])
        self.assertEqual(data["id"], "diary-2026-11-24-7bd246cf")
        self.assertEqual(data["truth"]["items"][0]["carbs_g"], 11.0)
        self.assertEqual(data["inputs"]["text_source"], "app_description")
        self.assertEqual(data["baselines"], {"app": 11.0})
        self.assertNotIn("Büro", str(data))
        self.assertNotIn("12:31", str(data))

    def test_user_words_win_over_the_description(self) -> None:
        record = {**self.RECORD, "agent_user_turns": [{"text": "(nur Fotos)"}, {"text": "Balisto, 18,5 g"}]}
        self.assertEqual(importer.user_text(record), ("Balisto, 18,5 g", "user"))

    def test_only_weighed_entries_are_candidates(self) -> None:
        rows = [self.RECORD, {**self.RECORD, "carbs_certainty": "unsure"}, {**self.RECORD, "carbs_g": 0}]
        self.assertEqual(len(importer.candidates(rows)), 1)


if __name__ == "__main__":
    unittest.main()
