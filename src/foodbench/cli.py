"""foodbench command line: new, photos, check, run, report, release."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from foodbench import estimators, photos, publish, run, score
from foodbench.dataset import MODES, TARGETS, DataError, load_meals

ROOT = Path.cwd()
MEALS = ROOT / "data" / "meals"
RESULTS = ROOT / "results"
SITE_DATA = ROOT / "site" / "data"
CONFIG = ROOT / "estimators.toml"
ENV = ROOT / ".env"

TEMPLATE = {
    "id": "",
    "date": "",
    "truth": {
        "method": "weighed",
        "items": [
            {
                "name": "Spaghetti, cooked",
                "weight_g": 0,
                "per_100g": {"carbs": 0, "fat": 0, "protein": 0},
                "source": "package label",
            },
            {
                "name": "Bolognese sauce",
                "weight_g": 0,
                "per_100g": {"carbs": 0, "fat": 0, "protein": 0},
                "source": "BLS 4.0",
            },
        ],
    },
    "inputs": {"photos": [], "text": ""},
    "tags": ["home"],
}


def cmd_new(args: argparse.Namespace) -> int:
    meal_id = f"{date.today().isoformat()}-{args.name}"
    folder = MEALS / meal_id
    if folder.exists():
        print(f"{folder} exists already", file=sys.stderr)
        return 1
    folder.mkdir(parents=True)
    meal = {**TEMPLATE, "id": meal_id, "date": date.today().isoformat()}
    (folder / "meal.json").write_text(json.dumps(meal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{folder}: put the photos in, fill in meal.json, then run `foodbench photos {meal_id}`")
    return 0


def cmd_photos(args: argparse.Namespace) -> int:
    folders = [MEALS / name for name in args.meals] or sorted(p for p in MEALS.iterdir() if p.is_dir())
    for folder in folders:
        names = photos.normalize_folder(folder)
        path = folder / "meal.json"
        meal = json.loads(path.read_text(encoding="utf-8"))
        meal.setdefault("inputs", {})["photos"] = names
        path.write_text(json.dumps(meal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{folder.name}: {len(names)} photos")
    return 0


def _meals() -> list:
    try:
        return load_meals(MEALS)
    except DataError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from None


def cmd_check(_: argparse.Namespace) -> int:
    meals = _meals()
    leaking = [str(p) for meal in meals for p in meal.photos if photos.has_metadata(p)]
    if leaking:
        print("photos with metadata (run `foodbench photos`):\n" + "\n".join(leaking), file=sys.stderr)
        return 1
    estimators.load(CONFIG)
    for meal in meals:
        modes = ", ".join(mode for mode in MODES if meal.has_inputs(mode))
        print(f"{meal.id}: {meal.carbs_g:g} g ({meal.truth_method}), {len(meal.photos)} photos, modes {modes}")
    print(f"{len(meals)} meals OK")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    meals = _meals()
    if args.meals:
        meals = [meal for meal in meals if meal.id in set(args.meals)]
    chosen = [e for e in estimators.load(CONFIG) if not args.estimators or e.name in args.estimators]
    if not chosen:
        print("no estimator matches", file=sys.stderr)
        return 1
    for estimator in chosen:
        todo = run.plan(estimator, meals, args.modes, args.repeats, RESULTS)
        print(f"{estimator.name}: {len(todo)} estimates to ask for")
        if not args.dry_run:
            run.run(estimator, meals, args.modes, args.repeats, RESULTS, workers=args.workers)
    if not args.dry_run:
        return cmd_report(args)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    """Rewrites site/data/latest.json and results/REPORT.md from all stored results."""
    data = publish.latest(RESULTS, _meals(), SITE_DATA)
    text = score.report(data, getattr(args, "target", "carbs"))
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "REPORT.md").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def cmd_release(args: argparse.Namespace) -> int:
    try:
        data = publish.release(RESULTS, _meals(), SITE_DATA, args.version)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"{args.version}: {data['meals']['count']} meals, {len(data['estimators'])} estimators")
    return 0


def load_env(path: Path) -> None:
    """Sets KEY=value lines of a .env file as environment variables; a variable already set wins.

    Blank lines and lines starting with # are skipped; `export ` in front and quotes around the value are
    allowed."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def main(argv: list[str] | None = None) -> int:
    load_env(ENV)
    parser = argparse.ArgumentParser(prog="foodbench", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    new = commands.add_parser("new", help="start a meal folder from the template")
    new.add_argument("name", help="short name, e.g. spaghetti-bolognese")
    new.set_defaults(func=cmd_new)

    photo = commands.add_parser("photos", help="clean photos: upright JPEG, no metadata, max 2048 px")
    photo.add_argument("meals", nargs="*", help="meal ids (default: all)")
    photo.set_defaults(func=cmd_photos)

    check = commands.add_parser("check", help="validate meals, photos and estimators.toml")
    check.set_defaults(func=cmd_check)

    go = commands.add_parser("run", help="ask the estimators for every missing estimate, then report")
    go.add_argument("--estimators", nargs="*", default=[], help="names from estimators.toml (default: all)")
    go.add_argument("--modes", nargs="*", default=list(MODES), choices=list(MODES))
    go.add_argument("--meals", nargs="*", default=[])
    go.add_argument("--repeats", type=int, default=1, help="estimates per meal and input (default 1)")
    go.add_argument("--workers", type=int, default=4)
    go.add_argument("--dry-run", action="store_true", help="only count what would be asked")
    go.set_defaults(func=cmd_run)

    rep = commands.add_parser("report", help="score the stored results into site/data/latest.json and REPORT.md")
    rep.add_argument("--target", default="carbs", choices=list(TARGETS))
    rep.set_defaults(func=cmd_report)

    rel = commands.add_parser("release", help="freeze the current meals and results as a version (v1, v2, …)")
    rel.add_argument("version")
    rel.set_defaults(func=cmd_release)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
