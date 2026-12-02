"""Running estimators over the meals. Results are appended to results/raw/<estimator>.jsonl, one line per
estimate; a run only asks for what is not there yet (same meal inputs, mode and repeat), so adding meals
or estimators costs only the new calls."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from foodbench.dataset import MODES, Meal
from foodbench.estimators import Estimator


def raw_path(results: Path, name: str) -> Path:
    safe = "".join(char if char.isalnum() or char in "-_.+" else "_" for char in name)
    return results / "raw" / f"{safe}.jsonl"


def read_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def plan(
    estimator: Estimator, meals: list[Meal], modes: list[str], repeats: int, results: Path, retry_errors: bool = True
) -> list[tuple[Meal, str, int]]:
    """The estimates still missing for this estimator."""
    done = {
        (row["meal_id"], row["meal_fingerprint"], row["mode"], row["repeat"])
        for row in read_rows(raw_path(results, estimator.name))
        if not (retry_errors and row.get("error"))
    }
    todo = []
    for meal in meals:
        fingerprint = meal.fingerprint()
        for mode in modes:
            if not meal.has_inputs(mode):
                continue
            todo += [
                (meal, mode, repeat) for repeat in range(repeats) if (meal.id, fingerprint, mode, repeat) not in done
            ]
    return todo


def run(
    estimator: Estimator,
    meals: list[Meal],
    modes: list[str],
    repeats: int,
    results: Path,
    workers: int = 4,
    progress: Callable[[str], None] = print,
) -> int:
    """Asks for every missing estimate and appends it; returns how many were asked for."""
    unknown = [mode for mode in modes if mode not in MODES]
    if unknown:
        raise ValueError(f"unknown modes: {', '.join(unknown)}")
    todo = plan(estimator, meals, modes, repeats, results)
    path = raw_path(results, estimator.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def one(task: tuple[Meal, str, int]) -> None:
        meal, mode, repeat = task
        row: dict[str, Any] = {
            "estimator": estimator.name,
            "provider": estimator.provider,
            "model": estimator.model,
            "tools": estimator.tools,
            "web_search": estimator.web_search,
            "meal_id": meal.id,
            "meal_fingerprint": meal.fingerprint(),
            "mode": mode,
            "repeat": repeat,
            "truth_g": meal.carbs_g,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        try:
            row |= estimator.estimate(meal, mode)
            status = f"{row['carbs_g']:.0f} g (truth {meal.carbs_g:.0f} g)"
        except Exception as error:
            row["error"] = f"{type(error).__name__}: {error}"[:500]
            status = row["error"]
        with lock:
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
            progress(f"{estimator.name} {meal.id} {mode} #{repeat}: {status}")

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(one, todo))
    return len(todo)
