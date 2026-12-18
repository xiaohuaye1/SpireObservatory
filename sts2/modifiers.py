"""Run-modifier metadata loaded from the generated game tables."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from . import data as data_paths


@dataclass(frozen=True)
class ModifierDefinition:
    id: str
    class_name: str
    entry: str
    title: str
    description: str
    overrides: tuple[str, ...]
    property_overrides: tuple[str, ...]

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "class_name": self.class_name,
            "entry": self.entry,
            "title": self.title,
            "description": self.description,
            "overrides": list(self.overrides),
            "property_overrides": list(self.property_overrides),
        }


class ModifierDatabase:
    def __init__(
        self,
        modifiers: Iterable[ModifierDefinition],
        *,
        base: Path | None = None,
    ) -> None:
        self.modifiers = list(modifiers)
        self.base = base or data_paths.data_dir()
        self.by_id = {m.id: m for m in self.modifiers}
        self.by_class = {m.class_name: m for m in self.modifiers}
        self.by_entry = {m.entry: m for m in self.modifiers}

    @classmethod
    def load(
        cls,
        path: str | Path | None = None,
        *,
        base: Path | None = None,
    ) -> "ModifierDatabase":
        root = base or data_paths.data_dir()
        selected = Path(path) if path is not None else root / "modifierinfo.json"
        with selected.open(encoding="utf-8") as f:
            payload = json.load(f)
        modifiers = [
            ModifierDefinition(
                id=item["id"],
                class_name=item["class_name"],
                entry=item["entry"],
                title=item.get("title", ""),
                description=item.get("description", ""),
                overrides=tuple(item.get("overrides", ())),
                property_overrides=tuple(item.get("property_overrides", ())),
            )
            for item in payload.get("modifiers", [])
        ]
        return cls(modifiers, base=root)

    def __len__(self) -> int:
        return len(self.modifiers)

    def get(self, value: str) -> ModifierDefinition:
        for table in (self.by_id, self.by_entry, self.by_class):
            if value in table:
                return table[value]
        raise KeyError(value)
