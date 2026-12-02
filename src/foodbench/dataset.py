"""Meals with a known carbohydrate amount, one folder each under data/meals/<id>/.

meal.json holds the truth (weighed items or a trusted diary value), the inputs an estimator may see
(photos, a short text as typed in the app, an optional detailed text) and, for imported meals, what
the app's meal agent said back then. See docs/data-format.md."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# What an estimator is shown. A mode is skipped for a meal that lacks its inputs.
MODES = {
    "photo": "photos only",
    "photo_text": "photos and the short text",
    "text": "short text only, as typed in the app",
    "text_detailed": "detailed text only",
}
TRUTH_METHODS = ("weighed", "label", "diary")
PHOTO_SUFFIXES = (".jpg", ".jpeg")


class DataError(ValueError):
    pass


@dataclass
class Item:
    name: str
    carbs_g: float
    weight_g: float | None = None
    carbs_per_100g: float | None = None
    source: str = ""


@dataclass
class Meal:
    id: str
    folder: Path
    date: str
    truth_method: str
    items: list[Item]
    photos: list[Path]
    text: str
    text_detailed: str
    tags: list[str] = field(default_factory=list)
    baselines: dict[str, float] = field(default_factory=dict)

    @property
    def carbs_g(self) -> float:
        return round(sum(item.carbs_g for item in self.items), 1)

    def has_inputs(self, mode: str) -> bool:
        if mode == "photo":
            return bool(self.photos)
        if mode == "photo_text":
            return bool(self.photos and self.text)
        if mode == "text":
            return bool(self.text)
        if mode == "text_detailed":
            return bool(self.text_detailed)
        raise DataError(f"unknown mode {mode!r}")

    def fingerprint(self) -> str:
        """Changes when anything an estimator sees changes, so cached results are redone."""
        digest = hashlib.sha256()
        digest.update(self.text.encode())
        digest.update(b"\0")
        digest.update(self.text_detailed.encode())
        for photo in self.photos:
            digest.update(b"\0")
            digest.update(photo.read_bytes())
        return digest.hexdigest()[:16]


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise DataError(f"{where}: expected a number >= 0, got {value!r}")
    return float(value)


def _item(raw: Any, where: str) -> Item:
    if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
        raise DataError(f"{where}: an item needs a name")
    name = str(raw["name"]).strip()
    if "carbs_g" in raw:
        if "weight_g" in raw or "carbs_per_100g" in raw:
            raise DataError(f"{where} ({name}): give carbs_g or weight_g with carbs_per_100g, not both")
        return Item(name, _number(raw["carbs_g"], where), source=str(raw.get("source") or ""))
    if "weight_g" not in raw or "carbs_per_100g" not in raw:
        raise DataError(f"{where} ({name}): needs carbs_g, or weight_g and carbs_per_100g")
    weight = _number(raw["weight_g"], where)
    per_100 = _number(raw["carbs_per_100g"], where)
    if per_100 > 100:
        raise DataError(f"{where} ({name}): carbs_per_100g above 100")
    return Item(name, weight * per_100 / 100, weight, per_100, str(raw.get("source") or ""))


def load_meal(folder: Path) -> Meal:
    path = folder / "meal.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise DataError(f"{path}: {error}") from None
    where = str(path)
    if raw.get("id") != folder.name:
        raise DataError(f"{where}: id must equal the folder name {folder.name!r}")
    truth = raw.get("truth") or {}
    method = truth.get("method")
    if method not in TRUTH_METHODS:
        raise DataError(f"{where}: truth.method must be one of {', '.join(TRUTH_METHODS)}")
    raw_items = truth.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise DataError(f"{where}: truth.items must list at least one item")
    items = [_item(entry, f"{where} truth.items[{index}]") for index, entry in enumerate(raw_items)]
    inputs = raw.get("inputs") or {}
    photos = []
    for name in inputs.get("photos") or []:
        photo = folder / str(name)
        if photo.suffix.lower() not in PHOTO_SUFFIXES or not photo.is_file():
            raise DataError(f"{where}: photo {name!r} missing or not a JPEG (run `foodbench photos`)")
        photos.append(photo)
    text = str(inputs.get("text") or "").strip()
    text_detailed = str(inputs.get("text_detailed") or "").strip()
    if not (photos or text or text_detailed):
        raise DataError(f"{where}: inputs need photos or a text")
    baselines = {
        str(name): _number(value, f"{where} baselines.{name}") for name, value in (raw.get("baselines") or {}).items()
    }
    return Meal(
        id=folder.name,
        folder=folder,
        date=str(raw.get("date") or ""),
        truth_method=method,
        items=items,
        photos=photos,
        text=text,
        text_detailed=text_detailed,
        tags=[str(tag) for tag in raw.get("tags") or []],
        baselines=baselines,
    )


def load_meals(root: Path) -> list[Meal]:
    """Every meal under root (data/meals), sorted by id. Raises DataError naming every broken meal."""
    meals, errors = [], []
    for folder in sorted(path for path in root.iterdir() if path.is_dir()) if root.is_dir() else []:
        try:
            meals.append(load_meal(folder))
        except DataError as error:
            errors.append(str(error))
    if errors:
        raise DataError("\n".join(errors))
    return meals
