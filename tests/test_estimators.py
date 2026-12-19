import tempfile
import unittest
from pathlib import Path

from foodbench import estimators
from foodbench.dataset import load_meal
from tests.helpers import meal


class EstimatorsTest(unittest.TestCase):
    def test_parse_json_finds_the_object(self) -> None:
        self.assertEqual(estimators.parse_json('Sure:\n```json\n{"carbs_g": 42}\n```'), {"carbs_g": 42})
        with self.assertRaises(estimators.EstimateError):
            estimators.parse_json("about 40 g")

    def test_prompt_shows_only_the_mode_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            loaded = load_meal(meal(Path(tmp), "a", inputs={"photos": ["photo-1.jpg"], "text": "Pasta, voller Teller"}))
            text, images = estimators.prompt(loaded, "photo")
            self.assertEqual(len(images), 1)
            self.assertNotIn("Pasta", text)
            text, images = estimators.prompt(loaded, "text")
            self.assertEqual(images, [])
            self.assertIn("voller Teller", text)

    def test_config_in_the_repository_loads(self) -> None:
        loaded = estimators.load(Path(__file__).parent.parent / "estimators.toml")
        self.assertTrue(loaded)

    def test_known_tool_is_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "e.toml"
            path.write_text('[[estimator]]\nname = "x"\nprovider = "openrouter"\nmodel = "m"\ntools = ["usda"]\n')
            self.assertEqual(estimators.load(path)[0].tools, ["usda"])

    def test_unknown_tool_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "e.toml"
            path.write_text('[[estimator]]\nname = "x"\nprovider = "openai"\nmodel = "m"\ntools = ["nope"]\n')
            with self.assertRaises(ValueError):
                estimators.load(path)


if __name__ == "__main__":
    unittest.main()
