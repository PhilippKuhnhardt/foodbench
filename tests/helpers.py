"""Shared helpers: meal folders written into a temporary directory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image


def photo(path: Path, gps: bool = False) -> None:
    image = Image.new("RGB", (64, 48), (200, 120, 40))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    if gps:
        exif[0x8825] = {1: "N", 2: (10.0, 46.0, 0.0)}  # GPSInfo
    image.save(path, "JPEG", exif=exif)


def meal(root: Path, meal_id: str, **overrides: Any) -> Path:
    folder = root / meal_id
    folder.mkdir(parents=True)
    data: dict[str, Any] = {
        "id": meal_id,
        "date": "2026-12-10",
        "truth": {
            "method": "weighed",
            "items": [
                {"name": "Spaghetti", "weight_g": 200, "per_100g": {"carbs": 30, "fat": 1, "protein": 5}},
                {"name": "Sauce", "carbs_g": 8, "fat_g": 10, "protein_g": 12},
            ],
        },
        "inputs": {"photos": [], "text": "Spaghetti Bolognese"},
    }
    data.update(overrides)
    for name in data["inputs"].get("photos") or []:
        photo(folder / name)
    (folder / "meal.json").write_text(json.dumps(data), encoding="utf-8")
    return folder
