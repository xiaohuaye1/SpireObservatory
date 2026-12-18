"""Locations of the bundled data tables."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    override = os.environ.get("STS2_DATA_DIR")
    if override:
        return Path(override)
    return repo_root() / "data"


def default_save_path() -> Path:
    override = os.environ.get("STS2_SAVE_PATH")
    if override:
        return Path(override)
    return data_dir() / "saves" / "current_run_mp.save"


def localization_path(language: str, kind: str, *, base: Path | None = None) -> Path:
    root = base or data_dir()
    return root / "localization" / f"localization_{language}_{kind}.json"


def load_localization(language: str, kind: str) -> dict[str, Any]:
    with localization_path(language, kind).open(encoding="utf-8") as f:
        return json.load(f)
