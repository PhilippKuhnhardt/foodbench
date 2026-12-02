import json
import tempfile
import unittest
from pathlib import Path

from foodbench.dataset import DataError, load_meal, load_meals
from tests.helpers import meal


class DatasetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_truth_adds_items_and_derives_energy_and_fpe(self) -> None:
        loaded = load_meal(meal(self.root, "a"))
        # 200 g spaghetti (60 g carbs, 2 g fat, 10 g protein) plus the sauce (8, 10, 12).
        self.assertEqual(loaded.truth, {"carbs": 68.0, "fat": 12.0, "protein": 22.0, "kcal": 468.0, "fpe": 1.96})

    def test_unknown_fat_leaves_fat_energy_and_fpe_open(self) -> None:
        truth = {"method": "diary", "items": [{"name": "Bar", "carbs_g": 20, "protein_g": 2}]}
        loaded = load_meal(meal(self.root, "a", truth=truth))
        self.assertEqual(loaded.truth, {"carbs": 20.0, "fat": None, "protein": 2.0, "kcal": None, "fpe": None})

    def test_modes_follow_the_inputs(self) -> None:
        loaded = load_meal(meal(self.root, "a", inputs={"photos": ["photo-1.jpg"], "text": ""}))
        self.assertEqual([m for m in ("photo", "photo_text", "text") if loaded.has_inputs(m)], ["photo"])

    def test_fingerprint_changes_with_the_text(self) -> None:
        folder = meal(self.root, "a")
        before = load_meal(folder).fingerprint()
        data = json.loads((folder / "meal.json").read_text())
        data["inputs"]["text"] = "Spaghetti Carbonara"
        (folder / "meal.json").write_text(json.dumps(data))
        self.assertNotEqual(load_meal(folder).fingerprint(), before)

    def test_errors_name_every_broken_meal(self) -> None:
        meal(self.root, "good")
        meal(self.root, "no-truth", truth={"method": "weighed", "items": []})
        both = {"name": "x", "weight_g": 5, "per_100g": {"carbs": 50}, "carbs_g": 1}
        meal(self.root, "both", truth={"method": "label", "items": [both]})
        too_much = {"name": "x", "weight_g": 5, "per_100g": {"carbs": 70, "fat": 40}}
        meal(self.root, "too-much", truth={"method": "label", "items": [too_much]})
        meal(self.root, "wrong-id", id="other")
        with self.assertRaises(DataError) as caught:
            load_meals(self.root)
        message = str(caught.exception)
        for name in ("no-truth", "both", "too-much", "wrong-id"):
            self.assertIn(name, message)
        self.assertNotIn("good/meal.json", message)

    def test_missing_photo_is_an_error(self) -> None:
        folder = meal(self.root, "a")
        data = json.loads((folder / "meal.json").read_text())
        data["inputs"]["photos"] = ["photo-9.jpg"]
        (folder / "meal.json").write_text(json.dumps(data))
        with self.assertRaises(DataError):
            load_meal(folder)


if __name__ == "__main__":
    unittest.main()
