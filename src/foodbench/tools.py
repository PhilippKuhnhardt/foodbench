"""Grounding tools an estimator can be given (estimators.toml `tools`).

Each tool is a JSON schema plus a function that takes the model's arguments and returns text. Add a
new tool here and name it in an estimator to compare it against the same model without it."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

FDC_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
# Survey (FNDDS) foods carry typical portions with gram weights ("1 cup", "1 slice").
FDC_TYPES = ["Survey (FNDDS)", "Foundation", "SR Legacy"]
CARBS, FIBER, FAT, PROTEIN = "205", "291", "204", "203"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    run: Callable[[dict[str, Any]], str]


def _fdc_food(food: dict) -> dict:
    values = {str(n.get("nutrientNumber")): n.get("value") for n in food.get("foodNutrients") or []}
    carbs, fiber = values.get(CARBS), values.get(FIBER)
    available = None
    if isinstance(carbs, (int, float)):
        available = round(carbs - (fiber if isinstance(fiber, (int, float)) else 0), 1)
    return {
        "name": food.get("description"),
        "data_type": food.get("dataType"),
        "per_100g": {
            "carbs_available_g": available,
            "fiber_g": fiber,
            "fat_g": values.get(FAT),
            "protein_g": values.get(PROTEIN),
        },
        "portions": [
            {"portion": measure.get("disseminationText"), "grams": measure.get("gramWeight")}
            for measure in (food.get("foodMeasures") or [])[:8]
            if measure.get("gramWeight")
        ],
    }


def usda_search(args: dict[str, Any]) -> str:
    query = str(args.get("query") or "").strip()
    if not query:
        return json.dumps({"error": "query is empty"})
    url = FDC_URL + "?" + urllib.parse.urlencode({"api_key": os.environ.get("FDC_API_KEY", "DEMO_KEY")})
    body = json.dumps({"query": query, "dataType": FDC_TYPES, "pageSize": 5}).encode()
    request = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
    except (OSError, ValueError) as error:
        return json.dumps({"error": f"USDA search failed: {error}"})
    return json.dumps({"foods": [_fdc_food(food) for food in data.get("foods") or []]}, ensure_ascii=False)


TOOLS = {
    "usda": Tool(
        name="usda_food_search",
        description=(
            "Search USDA FoodData Central (English food names, e.g. 'spaghetti cooked', 'pizza margherita'). "
            "Returns up to 5 foods with available carbohydrates, fiber, fat and protein per 100 g and typical "
            "portions with their gram weight. Use it for nutrient values and reference portion sizes."
        ),
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Food name in English"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        run=usda_search,
    ),
}


def get(names: list[str]) -> list[Tool]:
    unknown = [name for name in names if name not in TOOLS]
    if unknown:
        raise ValueError(f"unknown tools: {', '.join(unknown)} (known: {', '.join(TOOLS)})")
    return [TOOLS[name] for name in names]
