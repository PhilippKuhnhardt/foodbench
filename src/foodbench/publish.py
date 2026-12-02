"""The dashboard's data: site/data/latest.json (the current state, rewritten on every run) and frozen
releases site/data/v<n>.json, listed in site/data/index.json.

A release freezes the meals and results of one moment so its numbers can be cited later; the
benchmark keeps growing in latest.json. Releases are never rewritten."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from foodbench.dataset import Meal
from foodbench.score import snapshot

VERSION = re.compile(r"^v\d+$")


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _index(site_data: Path) -> dict[str, Any]:
    path = site_data / "index.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"releases": []}


def _summary(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": data["version"],
        "created": data["created"],
        "meals": data["meals"]["count"],
        "estimators": len(data["estimators"]),
    }


def latest(results: Path, meals: list[Meal], site_data: Path) -> dict[str, Any]:
    data = snapshot(results, meals, "latest")
    _write(site_data / "latest.json", data)
    index = _index(site_data)
    index["latest"] = _summary(data)
    _write(site_data / "index.json", index)
    return data


def release(results: Path, meals: list[Meal], site_data: Path, version: str) -> dict[str, Any]:
    if not VERSION.match(version):
        raise ValueError("a release is named v1, v2, …")
    path = site_data / f"{version}.json"
    if path.exists():
        raise ValueError(f"{version} exists already; releases are never rewritten")
    data = snapshot(results, meals, version)
    _write(path, data)
    index = _index(site_data)
    index["releases"] = [*index.get("releases", []), _summary(data)]
    _write(site_data / "index.json", index)
    return data
