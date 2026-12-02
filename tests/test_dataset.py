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

    def test_truth_adds_weighed_items_and_fixed_values(self) -> None:
        loaded = load_meal(meal(self.root, "a"))
        self.assertEqual(loaded.carbs_g, 68.0)
        self.assertEqual(loaded.items[0].weight_g, 200)

    def test_modes_follow_the_inputs(self) -> None:
        loaded = load_meal(meal(self.root, "a", inputs={"photos": ["photo-1.jpg"], "text": "Pasta"}))
        self.assertEqual(
            [mode for mode in ("photo", "photo_text", "text", "text_detailed") if loaded.has_inputs(mode)],
            ["photo", "photo_text", "text"],
        )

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
        meal(self.root, "both", truth={"method": "label", "items": [{"name": "x", "carbs_g": 1, "weight_g": 5}]})
        meal(self.root, "wrong-id", id="other")
        with self.assertRaises(DataError) as caught:
            load_meals(self.root)
        message = str(caught.exception)
        for name in ("no-truth", "both", "wrong-id"):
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
