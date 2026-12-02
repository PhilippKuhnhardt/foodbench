import tempfile
import unittest
from pathlib import Path
from typing import Any

from foodbench import run, score
from foodbench.dataset import Meal, load_meals
from foodbench.estimators import Estimator
from tests.helpers import meal


class Fixed(Estimator):
    """Answers truth + offset, failing for the meals named in fail."""

    def __init__(self, offsets: list[float], fail: tuple[str, ...] = ()) -> None:
        super().__init__(name="fixed", provider="openai", model="test")
        self.offsets, self.fail, self.calls = offsets, fail, 0

    def estimate(self, meal: Meal, mode: str) -> dict[str, Any]:
        if meal.id in self.fail:
            raise RuntimeError("boom")
        offset = self.offsets[self.calls % len(self.offsets)]
        self.calls += 1
        value = meal.carbs_g + offset
        return {
            "carbs_g": value,
            "carbs_low_g": value - 5,
            "carbs_high_g": value + 5,
            "items": [],
            "usage": {"input_tokens": 10, "output_tokens": 5, "cost_usd": 0.01},
            "tool_calls": [],
            "seconds": 2.0,
        }


class RunAndScoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        meal(root / "meals", "a")  # 68 g, text only
        meal(
            root / "meals",
            "b",
            truth={"method": "label", "items": [{"name": "Bar", "carbs_g": 20}]},
            baselines={"app": 25},
        )
        self.meals = load_meals(root / "meals")
        self.results = root / "results"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_runs_only_what_is_missing(self) -> None:
        estimator = Fixed([4.0], fail=("b",))
        self.assertEqual(run.run(estimator, self.meals, ["text", "photo"], 2, self.results, 1, lambda _: None), 4)
        # The two failed estimates of b are asked again, the others are kept.
        estimator.fail = ()
        self.assertEqual(run.run(estimator, self.meals, ["text"], 2, self.results, 1, lambda _: None), 2)
        self.assertEqual(run.plan(estimator, self.meals, ["text"], 2, self.results), [])

    def test_scores_the_mean_of_the_repeats(self) -> None:
        run.run(Fixed([-4.0, -8.0]), self.meals, ["text"], 2, self.results, 1, lambda _: None)
        scores = {s.estimator: s for s in score.score_all(self.results, self.meals)}
        fixed = scores["fixed"]
        self.assertEqual((fixed.meals, fixed.missing), (2, 0))
        self.assertAlmostEqual(fixed.mae, 6.0)
        self.assertAlmostEqual(fixed.bias, -6.0)
        self.assertEqual(fixed.within_10g, 1.0)
        self.assertEqual(fixed.within_20pct, 0.5)  # 6 of 68 g is in, 6 of 20 g (30 %) is out
        self.assertAlmostEqual(fixed.repeat_sd or 0, 2.8284, places=3)
        self.assertAlmostEqual(fixed.cost_usd or 0, 0.01)
        baseline = scores["baseline:app"]
        self.assertEqual((baseline.meals, baseline.bias), (1, 5.0))
        self.assertIn("| fixed | 2 |", score.report(list(scores.values()), self.meals))

    def test_changed_inputs_drop_old_results(self) -> None:
        run.run(Fixed([0.0]), self.meals, ["text"], 1, self.results, 1, lambda _: None)
        self.meals[0].text = "something else"
        fixed = next(s for s in score.score_all(self.results, self.meals) if s.estimator == "fixed")
        self.assertEqual((fixed.meals, fixed.missing), (1, 1))


if __name__ == "__main__":
    unittest.main()
