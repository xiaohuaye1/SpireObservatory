"""Relic metadata loaded from the generated game tables.

The table is produced by ``tools/extract_model_metadata.py`` from the
decompiled model classes.  Runtime hook implementations live in
``sts2.hooks``; this module only carries the static facts.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from . import data as data_paths

RELIC_BASE_MERCHANT_COST = {
    "Common": 175,
    "Uncommon": 225,
    "Rare": 275,
    "Shop": 200,
    "Ancient": 999999999,
    "Starter": 999999999,
    "Event": 999999999,
    "None": 1,
}


@dataclass(frozen=True)
class RelicDefinition:
    id: str
    class_name: str
    entry: str
    rarity: str
    merchant_cost: int
    title: str
    description: str
    overrides: tuple[str, ...]
    property_overrides: tuple[str, ...]
    saved_properties: tuple[str, ...]
    is_allowed_in_shops: bool
    has_upon_pickup_effect: bool
    is_stackable: bool
    adds_pet: bool
    spawns_pets: bool

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]

    def overrides_hook(self, hook: str) -> bool:
        return hook in self.overrides

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "class_name": self.class_name,
            "entry": self.entry,
            "rarity": self.rarity,
            "merchant_cost": self.merchant_cost,
            "title": self.title,
            "description": self.description,
            "overrides": list(self.overrides),
            "property_overrides": list(self.property_overrides),
            "saved_properties": list(self.saved_properties),
            "is_allowed_in_shops": self.is_allowed_in_shops,
            "has_upon_pickup_effect": self.has_upon_pickup_effect,
            "is_stackable": self.is_stackable,
            "adds_pet": self.adds_pet,
            "spawns_pets": self.spawns_pets,
        }


class RelicDatabase:
    def __init__(self, relics: Iterable[RelicDefinition], *, base: Path | None = None) -> None:
        self.relics = list(relics)
        self.base = base or data_paths.data_dir()
        self.by_id = {r.id: r for r in self.relics}
        self.by_class = {r.class_name: r for r in self.relics}
        self.by_entry = {r.entry: r for r in self.relics}

    @classmethod
    def load(
        cls,
        path: str | Path | None = None,
        *,
        base: Path | None = None,
    ) -> "RelicDatabase":
        root = base or data_paths.data_dir()
        selected = Path(path) if path is not None else root / "relicinfo.json"
        with selected.open(encoding="utf-8") as f:
            payload = json.load(f)
        relics = [
            RelicDefinition(
                id=item["id"],
                class_name=item["class_name"],
                entry=item["entry"],
                rarity=item["rarity"],
                merchant_cost=int(
                    item.get(
                        "merchant_cost",
                        RELIC_BASE_MERCHANT_COST.get(item["rarity"], 1),
                    )
                ),
                title=item.get("title", ""),
                description=item.get("description", ""),
                overrides=tuple(item.get("overrides", ())),
                property_overrides=tuple(item.get("property_overrides", ())),
                saved_properties=tuple(item.get("saved_properties", ())),
                is_allowed_in_shops=item.get("is_allowed_in_shops", "true")
                == "true",
                has_upon_pickup_effect=item.get("has_upon_pickup_effect", "false")
                == "true",
                is_stackable=item.get("is_stackable", "false") == "true",
                adds_pet=item.get("adds_pet", "false") == "true",
                spawns_pets=item.get("spawns_pets", "false") == "true",
            )
            for item in payload.get("relics", [])
        ]
        return cls(relics, base=root)

    def __len__(self) -> int:
        return len(self.relics)

    def get(self, value: str) -> RelicDefinition:
        """Lookup by full id, short id or class name."""
        for table in (self.by_id, self.by_entry, self.by_class):
            if value in table:
                return table[value]
        raise KeyError(value)

    def has(self, value: str) -> bool:
        try:
            self.get(value)
        except KeyError:
            return False
        return True

    def implementers(self, hook: str) -> list[RelicDefinition]:
        return [r for r in self.relics if hook in r.overrides]

    def for_rarity(self, rarity: str) -> list[RelicDefinition]:
        return [r for r in self.relics if r.rarity == rarity]
