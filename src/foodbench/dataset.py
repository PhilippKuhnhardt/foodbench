"""Meals with known nutrients, one folder each under data/meals/<id>/.

meal.json holds the truth (weighed items with nutrients per 100 g, or fixed amounts), the inputs an
estimator may see (photos and the short text as typed in the app) and, for meals imported from the app,
what its meal agent said back then. See docs/data-format.md."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# What an estimator is shown; the same inputs the app's meal agent gets. A mode is skipped for a meal
# that lacks its inputs.
MODES = {
    "photo": "photo only",
    "photo_text": "photo and short text",
    "text": "short text only",
}
# Macronutrients given per item (grams). Energy and fat-protein units follow from them.
MACROS = ("carbs", "fat", "protein")
# What is scored. kcal = 4 x carbs + 9 x fat + 4 x protein (Atwater, fiber and alcohol left out);
# FPE (fat-protein units) = (9 x fat + 4 x protein) / 100, as the app's calculated surcharge uses them.
TARGETS = {
    "carbs": "carbohydrates (g)",
    "fat": "fat (g)",
    "protein": "protein (g)",
    "kcal": "energy (kcal)",
    "fpe": "fat-protein units (FPE)",
}
TRUTH_METHODS = ("weighed", "label", "diary")
PHOTO_SUFFIXES = (".jpg", ".jpeg")


class DataError(ValueError):
    pass


def derived(values: dict[str, float | None]) -> dict[str, float | None]:
    """All targets from the three macros; kcal and FPE only when every macro they need is known."""
    carbs, fat, protein = values.get("carbs"), values.get("fat"), values.get("protein")
    fat_protein = None if fat is None or protein is None else 9 * fat + 4 * protein
    return {
        "carbs": carbs,
        "fat": fat,
        "protein": protein,
        "kcal": None if carbs is None or fat_protein is None else round(4 * carbs + fat_protein, 1),
        "fpe": None if fat_protein is None else round(fat_protein / 100, 2),
    }


@dataclass
class Item:
    name: str
    grams: dict[str, float | None]
    weight_g: float | None = None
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
    tags: list[str] = field(default_factory=list)
    baselines: dict[str, dict[str, float | None]] = field(default_factory=dict)

    @property
    def truth(self) -> dict[str, float | None]:
        """Each target summed over the items; None where any item lacks the macro."""
        sums: dict[str, float | None] = {}
        for macro in MACROS:
            values = [item.grams.get(macro) for item in self.items]
            known = [value for value in values if value is not None]
            sums[macro] = round(sum(known), 1) if len(known) == len(values) else None
        return derived(sums)

    @property
    def carbs_g(self) -> float:
        return self.truth["carbs"] or 0.0

    def has_inputs(self, mode: str) -> bool:
        if mode == "photo":
            return bool(self.photos)
        if mode == "photo_text":
            return bool(self.photos and self.text)
        if mode == "text":
            return bool(self.text)
        raise DataError(f"unknown mode {mode!r}")

    def fingerprint(self) -> str:
        """Changes when anything an estimator sees changes, so cached results are redone."""
        digest = hashlib.sha256(self.text.encode())
        for photo in self.photos:
            digest.update(b"\0")
            digest.update(photo.read_bytes())
        return digest.hexdigest()[:16]


def _number(value: Any, where: str, top: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise DataError(f"{where}: expected a number >= 0, got {value!r}")
    if top is not None and value > top:
        raise DataError(f"{where}: {value} is above {top}")
    return float(value)


def _item(raw: Any, where: str) -> Item:
    if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
        raise DataError(f"{where}: an item needs a name")
    name = str(raw["name"]).strip()
    where = f"{where} ({name})"
    source = str(raw.get("source") or "")
    if "per_100g" in raw:
        if any(f"{macro}_g" in raw for macro in MACROS):
            raise DataError(f"{where}: give per_100g with weight_g, or fixed grams, not both")
        per_100 = raw["per_100g"]
        if not isinstance(per_100, dict) or "carbs" not in per_100:
            raise DataError(f"{where}: per_100g needs at least carbs")
        weight = _number(raw.get("weight_g"), f"{where} weight_g")
        values = {m: _number(per_100[m], f"{where} per_100g.{m}", 100) if m in per_100 else None for m in MACROS}
        if sum(v or 0 for v in values.values()) > 100:
            raise DataError(f"{where}: per_100g adds up to more than 100 g")
        return Item(name, {m: None if v is None else weight * v / 100 for m, v in values.items()}, weight, source)
    if "carbs_g" not in raw:
        raise DataError(f"{where}: needs carbs_g (with fat_g, protein_g where known), or weight_g with per_100g")
    grams = {m: _number(raw[f"{m}_g"], f"{where} {m}_g") if f"{m}_g" in raw else None for m in MACROS}
    return Item(name, grams, None, source)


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
    if not (photos or text):
        raise DataError(f"{where}: inputs need photos or a text")
    baselines = {}
    for name, value in (raw.get("baselines") or {}).items():
        given = value if isinstance(value, dict) else {"carbs_g": value}
        grams = {
            m: _number(given[f"{m}_g"], f"{where} baselines.{name}") if f"{m}_g" in given else None for m in MACROS
        }
        baselines[str(name)] = derived(grams)
    return Meal(
        id=folder.name,
        folder=folder,
        date=str(raw.get("date") or ""),
        truth_method=method,
        items=items,
        photos=photos,
        text=text,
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
