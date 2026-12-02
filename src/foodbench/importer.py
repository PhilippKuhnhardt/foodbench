"""Import carb entries marked as weighed from the diabetes app's read API (/api/v1/meal-records).

The entry's carbs are the truth ("diary"; fat and protein stay unknown); the text is what the user told
the app's meal agent (`agent_user_turns`), or the saved description where the app does not expose those words yet, which
the agent wrote after it knew the answer and is marked as such (`text_source`). The agent's estimate
(carbs, fat, protein) becomes the baseline `app`. Only the date is kept: no time, place or dish history."""

from __future__ import annotations

import json
import os
import shutil
import urllib.request
from pathlib import Path
from typing import Any

from foodbench import photos as photo_tools

ENV_URL = "FOODBENCH_APP_URL"
ENV_KEY = "FOODBENCH_READ_KEY"


def _get(base: str, path: str) -> bytes:
    headers = {"Accept": "application/json"}
    key = os.environ.get(ENV_KEY)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    with urllib.request.urlopen(urllib.request.Request(base.rstrip("/") + path, headers=headers), timeout=60) as r:
        return r.read()


def meal_id(record: dict[str, Any]) -> str:
    return f"diary-{str(record['at'])[:10]}-{str(record['event_id'])[:8]}"


def user_text(record: dict[str, Any]) -> tuple[str, str]:
    """(text, source): the user's own words to the agent where the API has them."""
    turns = record.get("agent_user_turns")
    if isinstance(turns, list):
        words = [str(turn.get("text") if isinstance(turn, dict) else turn).strip() for turn in turns]
        words = [word for word in words if word and word != "(nur Fotos)"]
        if words:
            return "\n".join(words), "user"
    return str(record.get("description") or "").strip(), "app_description"


def to_meal(record: dict[str, Any], photo_names: list[str]) -> dict[str, Any]:
    text, source = user_text(record)
    meal: dict[str, Any] = {
        "id": meal_id(record),
        "date": str(record["at"])[:10],
        "truth": {
            "method": "diary",
            "items": [{"name": record.get("dish") or "diary entry", "carbs_g": float(record["carbs_g"])}],
        },
        "inputs": {"photos": photo_names, "text": text, "text_source": source},
        "tags": [tag for tag in ("diary", record.get("kind")) if tag],
    }
    if isinstance(record.get("agent_carbs_g"), (int, float)):
        meal["baselines"] = {
            "app": {
                f"{macro}_g": float(record[f"agent_{macro}_g"])
                for macro in ("carbs", "fat", "protein")
                if isinstance(record.get(f"agent_{macro}_g"), (int, float))
            }
        }
    return meal


def candidates(records: list[dict[str, Any]], certainty: str = "weighed") -> list[dict[str, Any]]:
    return [
        record
        for record in records
        if record.get("carbs_certainty") == certainty
        and isinstance(record.get("carbs_g"), (int, float))
        and record["carbs_g"] > 0
        and record.get("event_id")
    ]


def import_records(base: str, days: int, root: Path, certainty: str = "weighed") -> list[str]:
    """Adds every new candidate as data/meals/<id>/; returns the new ids. Existing meals are left alone."""
    records = json.loads(_get(base, f"/api/v1/meal-records?days={int(days)}")).get("rows") or []
    added = []
    for record in candidates(records, certainty):
        folder = root / meal_id(record)
        if folder.exists():
            continue
        text, _ = user_text(record)
        if not (text or record.get("photos")):
            continue
        staging = folder.with_name("." + folder.name + ".tmp")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        for index, link in enumerate(record.get("photos") or [], start=1):
            (staging / f"download-{index:02d}.jpg").write_bytes(_get(base, link))
        names = photo_tools.normalize_folder(staging)
        (staging / "meal.json").write_text(
            json.dumps(to_meal(record, names), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        staging.rename(folder)
        added.append(folder.name)
    return added
