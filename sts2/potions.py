"""Potion metadata, unlock gating, and reward-generation helpers."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from . import data as data_paths


@dataclass(frozen=True)
class PotionDefinition:
    id: str
    class_name: str
    entry: str
    rarity: str
    title: str
    description: str
    can_be_generated_in_combat: bool

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]


class PotionDatabase:
    def __init__(
        self,
        potions: Iterable[PotionDefinition],
        character_pools: dict[str, dict[str, Any]],
        shared_pool: dict[str, Any],
        *,
        base: Path | None = None,
    ) -> None:
        self.potions = list(potions)
        self.base = base or data_paths.data_dir()
        self.by_id = {p.id: p for p in self.potions}
        self.by_entry = {p.entry: p for p in self.potions}
        self.by_class = {p.class_name: p for p in self.potions}
        self.character_pools = character_pools
        self.shared_pool = shared_pool

    @classmethod
    def load(
        cls,
        path: str | Path | None = None,
        *,
        base: Path | None = None,
    ) -> "PotionDatabase":
        root = base or data_paths.data_dir()
        selected = Path(path) if path is not None else root / "potioninfo.json"
        with selected.open(encoding="utf-8") as f:
            payload = json.load(f)
        potions = [
            PotionDefinition(
                id=item["id"],
                class_name=item["class_name"],
                entry=item["entry"],
                rarity=item.get("rarity", ""),
                title=item.get("title", ""),
                description=item.get("description", ""),
                can_be_generated_in_combat=bool(
                    item.get("can_be_generated_in_combat", True)
                ),
            )
            for item in payload.get("potions", [])
        ]
        return cls(
            potions,
            payload.get("character_pools", {}),
            payload.get("shared_pool", {}),
            base=root,
        )

    def __len__(self) -> int:
        return len(self.potions)

    def get(self, value: str) -> PotionDefinition:
        for table in (self.by_id, self.by_entry, self.by_class):
            if value in table:
                return table[value]
        raise KeyError(value)

    def options_for(
        self,
        character: str,
        unlocked_epochs: set[str],
        *,
        in_combat: bool = False,
    ) -> list[PotionDefinition]:
        """PotionFactory.GetPotionOptions for a character and unlock state."""
        if character not in self.character_pools:
            raise ValueError(f"unknown character potion pool: {character}")
        character_pool = self.character_pools[character]
        epoch = character_pool.get("unlock_epoch")
        options: list[PotionDefinition] = []
        if epoch is None or epoch in unlocked_epochs:
            options.extend(
                self.get(potion_id)
                for potion_id in character_pool.get("potions", [])
            )

        shared = list(self.shared_pool.get("potions", []))
        for gate in self.shared_pool.get("gates", []):
            if gate.get("unlock_epoch") in unlocked_epochs:
                continue
            removed = set(gate.get("potions", []))
            shared = [potion_id for potion_id in shared if potion_id not in removed]
        options.extend(self.get(potion_id) for potion_id in shared)
        if in_combat:
            options = [
                potion for potion in options if potion.can_be_generated_in_combat
            ]
        return options
