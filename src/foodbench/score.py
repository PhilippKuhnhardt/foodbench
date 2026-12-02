"""Scoring: how far each estimator lands from the truth, per nutrient (target), overall and per input mode.

Each meal counts once per estimator and mode: its repeats are averaged first (the error of that mean is
the meal's error), and their spread is reported separately as consistency. The overall score ("all")
pools every meal and mode the meal has inputs for, so a meal with a photo and a text counts three times.
Only estimates for the meal's current inputs count; an error row counts as missing. A target is scored
on the meals whose truth has it (diary imports know only carbohydrates)."""

from __future__ import annotations

import random
import statistics
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from foodbench.dataset import MACROS, MODES, TARGETS, Meal, derived
from foodbench.run import read_rows

# Per target: the tolerance counted as a hit and the truth below which percentage errors are left out
# (2 g off a 3 g snack is not 67 % wrong).
TOLERANCE = {"carbs": 10.0, "fat": 5.0, "protein": 5.0, "kcal": 100.0}
PERCENT_FROM = {"carbs": 10.0, "fat": 5.0, "protein": 5.0, "kcal": 100.0}
ALL = "all"
BOOTSTRAP = 1000


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def row_values(row: dict[str, Any]) -> dict[str, float | None]:
    return derived({macro: row.get(f"{macro}_g") for macro in MACROS})


def mae_interval(errors: list[float], seed: int = 1) -> tuple[float, float] | None:
    """95 % bootstrap interval of the mean absolute error over meals (fixed seed: same data, same numbers)."""
    if len(errors) < 5:
        return None
    rng = random.Random(seed)
    absolute = [abs(error) for error in errors]
    means = sorted(statistics.fmean(rng.choices(absolute, k=len(absolute))) for _ in range(BOOTSTRAP))
    return means[int(0.025 * BOOTSTRAP)], means[int(0.975 * BOOTSTRAP) - 1]


def group(rows: list[dict[str, Any]], meals: list[Meal]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """The good rows per (meal, mode), for the meals' current inputs."""
    current = {meal.id: meal.fingerprint() for meal in meals}
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if not row.get("error") and current.get(row.get("meal_id", "")) == row.get("meal_fingerprint"):
            grouped[(row["meal_id"], row.get("mode", ""))].append(row)
    return grouped


def mean_estimates(good: list[dict[str, Any]]) -> dict[str, float | None]:
    values = [row_values(row) for row in good]
    result = {}
    for target in TARGETS:
        known = [found for value in values if (found := value[target]) is not None]
        result[target] = statistics.fmean(known) if known else None
    return result


def score_mode(rows: list[dict[str, Any]], meals: list[Meal], estimator: str, mode: str) -> list[dict[str, Any]]:
    """One score per target with at least one scored meal, plus the mode's shared columns. Mode `all`
    pools every (meal, mode) pair the meal has inputs for."""
    grouped = group(rows, meals)
    modes = list(MODES) if mode == ALL else [mode]
    pairs = [(meal, m) for meal in meals for m in modes if meal.has_inputs(m)]
    spreads, ranges, costs, seconds = [], [], [], []
    for meal, m in pairs:
        good = grouped.get((meal.id, m), [])
        carbs = [row["carbs_g"] for row in good]
        if len(carbs) > 1:
            spreads.append(statistics.stdev(carbs))
        for row in good:
            low, high = row.get("carbs_low_g"), row.get("carbs_high_g")
            if low is not None and high is not None:
                ranges.append(float(low <= meal.carbs_g <= high))
            if (row.get("usage") or {}).get("cost_usd") is not None:
                costs.append(row["usage"]["cost_usd"])
            if row.get("seconds") is not None:
                seconds.append(row["seconds"])
    shared = {
        "spread": _round(_mean(spreads), 1),
        "cost_usd": _round(_mean(costs), 5),
        "seconds": _round(statistics.median(seconds), 1) if seconds else None,
    }
    scores = []
    for target in TARGETS:
        with_truth = [(meal, m) for meal, m in pairs if meal.truth[target] is not None]
        errors, percents, hits, scored = [], [], [], set()
        for meal, m in with_truth:
            truth = meal.truth[target]
            estimate = mean_estimates(grouped.get((meal.id, m), []))[target]
            if truth is None or estimate is None:
                continue
            error = estimate - truth
            errors.append(error)
            scored.add(meal.id)
            hits.append(float(abs(error) <= TOLERANCE[target]))
            if truth >= PERCENT_FROM[target]:
                percents.append(abs(error) / truth * 100)
        if not errors:
            continue
        interval = mae_interval(errors)
        scores.append(
            {
                "estimator": estimator,
                "mode": mode,
                "target": target,
                "meals": len(scored),
                "estimates": len(errors),
                "missing": len(with_truth) - len(errors),
                "mae": _round(statistics.fmean(abs(e) for e in errors)),
                "mae_ci": None if interval is None else [_round(interval[0]), _round(interval[1])],
                "median_ae": _round(statistics.median(abs(e) for e in errors)),
                "bias": _round(statistics.fmean(errors)),
                "mape": _round(_mean(percents), 1),
                "within_tolerance": _round(_mean(hits), 3),
                "in_range": _round(_mean(ranges), 3) if target == "carbs" else None,
                **shared,
            }
        )
    return scores


def baseline_rows(meals: list[Meal]) -> dict[str, list[dict[str, Any]]]:
    """Estimates made elsewhere (meal.json `baselines`, e.g. the app's agent), shaped like estimator rows."""
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for meal in meals:
        for name, values in meal.baselines.items():
            for mode in MODES:
                if meal.has_inputs(mode):
                    rows[f"baseline:{name}"].append(
                        {
                            "estimator": f"baseline:{name}",
                            "provider": "baseline",
                            "model": name,
                            "meal_id": meal.id,
                            "meal_fingerprint": meal.fingerprint(),
                            "mode": mode,
                            "repeat": 0,
                            **{f"{macro}_g": values[macro] for macro in MACROS},
                        }
                    )
    return rows


def sources(results: Path, meals: list[Meal]) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for path in sorted((results / "raw").glob("*.jsonl")):
        rows = read_rows(path)
        if rows:
            found[rows[0]["estimator"]] = rows
    return found | baseline_rows(meals)


def snapshot(results: Path, meals: list[Meal], version: str) -> dict[str, Any]:
    """Everything the dashboard shows for one version: meals, estimators, scores and per-meal estimates."""
    rows_by_estimator = sources(results, meals)
    estimators, scores = [], []
    detail: dict[str, dict[str, Any]] = {
        meal.id: {
            "id": meal.id,
            "date": meal.date,
            "truth_method": meal.truth_method,
            "tags": meal.tags,
            "photos": len(meal.photos),
            "text": meal.text,
            "truth": {target: _round(value) for target, value in meal.truth.items()},
            "estimates": {},
        }
        for meal in meals
    }
    for name, rows in rows_by_estimator.items():
        first = rows[0]
        estimators.append(
            {
                "name": name,
                "provider": first.get("provider", ""),
                "model": first.get("model", ""),
                "tools": first.get("tools") or [],
                "web_search": bool(first.get("web_search")),
            }
        )
        for mode in [ALL, *MODES]:
            scores += score_mode(rows, meals, name, mode)
        for (meal_id, mode), good in group(rows, meals).items():
            if meal_id in detail and mode in MODES:
                values = {target: _round(value) for target, value in mean_estimates(good).items()}
                detail[meal_id]["estimates"].setdefault(name, {})[mode] = values
    return {
        "version": version,
        "created": date.today().isoformat(),
        "meals": {
            "count": len(meals),
            "with_photos": sum(1 for meal in meals if meal.photos),
            "by_truth": {
                method: sum(1 for m in meals if m.truth_method == method) for method in ("weighed", "label", "diary")
            },
            "with_target": {target: sum(1 for m in meals if m.truth[target] is not None) for target in TARGETS},
        },
        "modes": {ALL: "all inputs", **MODES},
        "targets": {target: {"label": label, "tolerance": TOLERANCE[target]} for target, label in TARGETS.items()},
        "estimators": sorted(estimators, key=lambda e: e["name"]),
        "scores": scores,
        "meal_results": list(detail.values()),
    }


def _cell(value: Any, pattern: str) -> str:
    return "-" if value is None else pattern.format(value)


def report(data: dict[str, Any], target: str = "carbs") -> str:
    """Markdown tables of one target, the default ranking of the README."""
    meals = data["meals"]
    lines = [
        f"# foodbench {data['version']} ({data['created']})",
        "",
        f"{meals['count']} meals, {meals['with_photos']} with photos; truth known for "
        + ", ".join(f"{t} {n}" for t, n in meals["with_target"].items())
        + f". Ranked by {data['targets'][target]['label']}, mean absolute error (MAE) with its 95 % interval.",
        "",
    ]
    for mode, label in data["modes"].items():
        rows = sorted(
            (s for s in data["scores"] if s["mode"] == mode and s["target"] == target), key=lambda s: s["mae"]
        )
        if not rows:
            continue
        tolerance = data["targets"][target]["tolerance"]
        lines += [
            f"## {label}",
            "",
            f"| Estimator | Meals | MAE | 95 % | Bias | MAPE | Within ±{tolerance:g} | Spread | Cost $ |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for s in rows:
            interval = "-" if not s["mae_ci"] else f"{s['mae_ci'][0]:.1f}–{s['mae_ci'][1]:.1f}"  # noqa: RUF001
            lines.append(
                f"| {s['estimator']} | {s['meals']} | {s['mae']:.1f} | {interval} | {s['bias']:+.1f} | "
                f"{_cell(s['mape'], '{:.0f} %')} | {s['within_tolerance']:.0%} | {_cell(s['spread'], '{:.1f}')} | "
                f"{_cell(s['cost_usd'], '{:.4f}')} |"
            )
        lines.append("")
    return "\n".join(lines)
