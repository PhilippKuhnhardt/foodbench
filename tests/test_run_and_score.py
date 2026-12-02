import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from foodbench import publish, run, score
from foodbench.dataset import Meal, load_meals
from foodbench.estimators import Estimator
from tests.helpers import meal


class Fixed(Estimator):
    """Answers truth + offset for every macro, failing for the meals named in fail."""

    def __init__(self, offsets: list[float], fail: tuple[str, ...] = ()) -> None:
        super().__init__(name="fixed", provider="openai", model="test")
        self.offsets, self.fail, self.calls = offsets, fail, 0

    def estimate(self, meal: Meal, mode: str) -> dict[str, Any]:
        if meal.id in self.fail:
            raise RuntimeError("boom")
        offset = self.offsets[self.calls % len(self.offsets)]
        self.calls += 1
        carbs = meal.carbs_g + offset
        return {
            "carbs_g": carbs,
            "carbs_low_g": carbs - 5,
            "carbs_high_g": carbs + 5,
            "fat_g": (meal.truth["fat"] or 10) + offset,
            "protein_g": (meal.truth["protein"] or 10) + offset,
            "items": [],
            "usage": {"input_tokens": 10, "output_tokens": 5, "cost_usd": 0.01},
            "tool_calls": [],
            "seconds": 2.0,
        }


def quiet(_: str) -> None:
    pass


class RunAndScoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        meal(self.root / "meals", "a")  # 68 g carbs, 12 g fat, 22 g protein, text only
        bar = {"method": "diary", "items": [{"name": "Bar", "carbs_g": 20}]}
        meal(self.root / "meals", "b", truth=bar, baselines={"app": {"carbs_g": 25, "fat_g": 3}})
        self.meals = load_meals(self.root / "meals")
        self.results = self.root / "results"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def scores(self) -> dict[tuple[str, str], dict[str, Any]]:
        data = score.snapshot(self.results, self.meals, "latest")
        return {(s["estimator"], s["target"]): s for s in data["scores"] if s["mode"] == "text"}

    def test_runs_only_what_is_missing(self) -> None:
        estimator = Fixed([4.0], fail=("b",))
        self.assertEqual(run.run(estimator, self.meals, ["text", "photo"], 2, self.results, 1, quiet), 4)
        # The two failed estimates of b are asked again, the others are kept.
        estimator.fail = ()
        self.assertEqual(run.run(estimator, self.meals, ["text"], 2, self.results, 1, quiet), 2)
        self.assertEqual(run.plan(estimator, self.meals, ["text"], 2, self.results), [])

    def test_scores_each_target_on_the_meals_that_know_it(self) -> None:
        run.run(Fixed([-4.0, -8.0]), self.meals, ["text"], 2, self.results, 1, quiet)
        scores = self.scores()
        carbs = scores[("fixed", "carbs")]
        self.assertEqual((carbs["meals"], carbs["missing"]), (2, 0))
        self.assertEqual((carbs["mae"], carbs["bias"]), (6.0, -6.0))
        self.assertEqual(carbs["within_tolerance"], 1.0)
        self.assertEqual(carbs["mape"], round((6 / 68 + 6 / 20) / 2 * 100, 1))
        self.assertEqual(carbs["spread"], 2.8)
        self.assertEqual(carbs["in_range"], 0.5)  # ±5 around -4 holds the truth, around -8 not
        fat = scores[("fixed", "fat")]
        self.assertEqual((fat["meals"], fat["mae"]), (1, 6.0))  # b knows no fat
        self.assertEqual(scores[("fixed", "kcal")]["mae"], 6 * 17)
        self.assertIsNone(scores[("fixed", "fat")]["in_range"])
        baseline = scores[("baseline:app", "carbs")]
        self.assertEqual((baseline["meals"], baseline["bias"]), (1, 5.0))
        self.assertNotIn(("baseline:app", "fat"), scores)

    def test_overall_pools_every_input_a_meal_has(self) -> None:
        meal(self.root / "photo", "p", inputs={"photos": ["photo-1.jpg"], "text": "Pasta"})
        meals = load_meals(self.root / "photo")
        run.run(Fixed([4.0]), meals, ["photo", "text"], 1, self.results, 1, quiet)
        data = score.snapshot(self.results, meals, "latest")
        overall = next(s for s in data["scores"] if s["mode"] == "all" and s["target"] == "carbs")
        self.assertEqual((overall["meals"], overall["estimates"], overall["missing"]), (1, 2, 1))
        self.assertEqual((overall["mae"], overall["bias"]), (4.0, 4.0))
        self.assertEqual(list(data["modes"]), ["all", "photo", "photo_text", "text"])

    def test_changed_inputs_drop_old_results(self) -> None:
        run.run(Fixed([0.0]), self.meals, ["text"], 1, self.results, 1, quiet)
        self.meals[0].text = "something else"
        carbs = self.scores()[("fixed", "carbs")]
        self.assertEqual((carbs["meals"], carbs["missing"]), (1, 1))

    def test_interval_needs_five_meals_and_holds_the_mae(self) -> None:
        self.assertIsNone(score.mae_interval([1, 2, 3, 4]))
        errors = [1.0, -2.0, 3.0, -4.0, 5.0, 10.0]
        low, high = score.mae_interval(errors) or (0, 0)
        self.assertLessEqual(low, sum(map(abs, errors)) / 6)
        self.assertGreaterEqual(high, sum(map(abs, errors)) / 6)
        self.assertEqual(score.mae_interval(errors), score.mae_interval(errors))

    def test_releases_are_frozen_and_listed(self) -> None:
        run.run(Fixed([2.0]), self.meals, ["text"], 1, self.results, 1, quiet)
        site = self.root / "site"
        publish.latest(self.results, self.meals, site)
        publish.release(self.results, self.meals, site, "v1")
        with self.assertRaises(ValueError):
            publish.release(self.results, self.meals, site, "v1")
        with self.assertRaises(ValueError):
            publish.release(self.results, self.meals, site, "beta")
        index = json.loads((site / "index.json").read_text())
        self.assertEqual([r["version"] for r in index["releases"]], ["v1"])
        self.assertEqual(index["latest"]["meals"], 2)
        data = json.loads((site / "v1.json").read_text())
        self.assertEqual(data["meal_results"][0]["estimates"]["fixed"]["text"]["carbs"], 70.0)
        self.assertIn("| fixed | 2 |", score.report(data))


if __name__ == "__main__":
    unittest.main()
