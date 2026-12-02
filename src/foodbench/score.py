"""Scoring: how far each estimator lands from the truth, per input mode.

Each meal counts once per estimator and mode: its repeats are averaged first (the error of that mean is
the meal's error), and their spread is reported separately as consistency. Only estimates for the
meal's current inputs count; an error row counts as missing."""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from foodbench.dataset import MODES, Meal
from foodbench.run import read_rows

# Percentage errors are not shown for meals below this many grams (2 g off a 3 g snack is not 67 % wrong).
MIN_GRAMS_FOR_PERCENT = 10


@dataclass
class Score:
    estimator: str
    mode: str
    meals: int
    missing: int
    mae: float
    median_ae: float
    bias: float
    mape: float | None
    within_10g: float
    within_20pct: float | None
    in_range: float | None
    repeat_sd: float | None
    cost_usd: float | None
    seconds: float | None


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def score_rows(rows: list[dict[str, Any]], meals: list[Meal], estimator: str, mode: str) -> Score | None:
    by_id = {meal.id: meal for meal in meals}
    current = {meal.id: meal.fingerprint() for meal in meals}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("mode") == mode and current.get(row.get("meal_id", "")) == row.get("meal_fingerprint"):
            grouped[row["meal_id"]].append(row)
    eligible = [meal.id for meal in meals if meal.has_inputs(mode)]
    errors, percents, spreads, hits, within_percent, ranges, costs, seconds = [], [], [], [], [], [], [], []
    for meal_id in eligible:
        good = [row for row in grouped.get(meal_id, []) if not row.get("error")]
        if not good:
            continue
        truth = by_id[meal_id].carbs_g
        estimate = statistics.fmean(row["carbs_g"] for row in good)
        error = estimate - truth
        errors.append(error)
        hits.append(abs(error) <= 10)
        if truth >= MIN_GRAMS_FOR_PERCENT:
            percents.append(abs(error) / truth * 100)
            within_percent.append(abs(error) <= 0.2 * truth)
        if len(good) > 1:
            spreads.append(statistics.stdev(row["carbs_g"] for row in good))
        for row in good:
            low, high = row.get("carbs_low_g"), row.get("carbs_high_g")
            if low is not None and high is not None:
                ranges.append(low <= truth <= high)
            if (row.get("usage") or {}).get("cost_usd") is not None:
                costs.append(row["usage"]["cost_usd"])
            if row.get("seconds") is not None:
                seconds.append(row["seconds"])
    if not errors:
        return None
    absolute = [abs(error) for error in errors]
    return Score(
        estimator=estimator,
        mode=mode,
        meals=len(errors),
        missing=len(eligible) - len(errors),
        mae=statistics.fmean(absolute),
        median_ae=statistics.median(absolute),
        bias=statistics.fmean(errors),
        mape=statistics.fmean(percents) if percents else None,
        within_10g=sum(hits) / len(hits),
        within_20pct=_mean([float(hit) for hit in within_percent]),
        in_range=_mean([float(value) for value in ranges]),
        repeat_sd=_mean(spreads),
        cost_usd=_mean(costs),
        seconds=statistics.median(seconds) if seconds else None,
    )


def baseline_rows(meals: list[Meal]) -> dict[str, list[dict[str, Any]]]:
    """What the app said back then (meal.json `baselines`), shaped like estimates in every mode it had."""
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for meal in meals:
        for name, carbs in meal.baselines.items():
            for mode in MODES:
                if meal.has_inputs(mode):
                    rows[f"baseline:{name}"].append(
                        {
                            "meal_id": meal.id,
                            "meal_fingerprint": meal.fingerprint(),
                            "mode": mode,
                            "repeat": 0,
                            "carbs_g": carbs,
                        }
                    )
    return rows


def score_all(results: Path, meals: list[Meal]) -> list[Score]:
    sources: dict[str, list[dict[str, Any]]] = {}
    for path in sorted((results / "raw").glob("*.jsonl")):
        rows = read_rows(path)
        if rows:
            sources[rows[0]["estimator"]] = rows
    sources |= baseline_rows(meals)
    scores = []
    for name, rows in sources.items():
        for mode in MODES:
            result = score_rows(rows, meals, name, mode)
            if result:
                scores.append(result)
    return sorted(scores, key=lambda s: (list(MODES).index(s.mode), s.mae))


def _cell(value: float | None, pattern: str) -> str:
    return "-" if value is None else pattern.format(value)


def report(scores: list[Score], meals: list[Meal]) -> str:
    lines = [
        "# foodbench results",
        "",
        f"{len(meals)} meals, {sum(len(m.photos) > 0 for m in meals)} with photos. Truth: "
        + ", ".join(
            f"{method} {sum(m.truth_method == method for m in meals)}" for method in ("weighed", "label", "diary")
        )
        + ".",
        "",
        "MAE = mean absolute error of the mean of the repeats, bias = mean signed error (negative = too low), "
        f"MAPE and ±20 % only for meals from {MIN_GRAMS_FOR_PERCENT} g, in range = truth inside the estimator's "
        "own range, spread = standard deviation between repeats of the same meal. A row named baseline:app is what "
        "the app's meal agent estimated when the meal was eaten (it may have seen more context).",
        "",
    ]
    for mode, label in MODES.items():
        rows = [score for score in scores if score.mode == mode]
        if not rows:
            continue
        lines += [
            f"## {mode}: {label}",
            "",
            "| Estimator | Meals | MAE g | Median AE g | Bias g | MAPE | ±10 g | ±20 % | In range | Spread g "
            "| Cost $ | Seconds |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for s in rows:
            missing = f" ({s.missing} missing)" if s.missing else ""
            lines.append(
                f"| {s.estimator} | {s.meals}{missing} | {s.mae:.1f} | {s.median_ae:.1f} | {s.bias:+.1f} | "
                f"{_cell(s.mape, '{:.0f} %')} | {s.within_10g:.0%} | {_cell(s.within_20pct, '{:.0%}')} | "
                f"{_cell(s.in_range, '{:.0%}')} | {_cell(s.repeat_sd, '{:.1f}')} | "
                f"{_cell(s.cost_usd, '{:.4f}')} | {_cell(s.seconds, '{:.0f}')} |"
            )
        lines.append("")
    return "\n".join(lines)
