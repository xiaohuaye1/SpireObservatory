"""Card metadata and localization lookup."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import data as data_paths


REWARD_RARITIES = frozenset({"Common", "Uncommon", "Rare"})


@dataclass(frozen=True)
class Card:
    class_name: str
    id: str
    rarity: str
    type: str
    multiplayer: str
    upgradable: bool
    max_upgrade_level: int = 1
    tags: frozenset[str] = frozenset()
    keywords: frozenset[str] = frozenset()
    gains_block: bool = False
    is_removable: bool = True
    tags_up: frozenset[str] = frozenset()
    keywords_up: frozenset[str] = frozenset()
    gains_block_up: bool = False
    is_removable_up: bool = True

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]

    @property
    def is_reward_rarity(self) -> bool:
        return self.rarity in REWARD_RARITIES

    def is_allowed_in(self, mode: str | None) -> bool:
        if mode == "multiplayer":
            return self.multiplayer != "SingleplayerOnly"
        if mode == "singleplayer":
            return self.multiplayer != "MultiplayerOnly"
        return True

    def _level(self, upgrade_level: int) -> bool:
        return self.max_upgrade_level > 0 and upgrade_level > 0

    def tags_at(self, upgrade_level: int = 0) -> frozenset[str]:
        return self.tags_up if self._level(upgrade_level) else self.tags

    def keywords_at(self, upgrade_level: int = 0) -> frozenset[str]:
        return self.keywords_up if self._level(upgrade_level) else self.keywords

    def gains_block_at(self, upgrade_level: int = 0) -> bool:
        return (
            self.gains_block_up
            if self._level(upgrade_level)
            else self.gains_block
        )

    def is_removable_at(self, upgrade_level: int = 0) -> bool:
        return (
            self.is_removable_up
            if self._level(upgrade_level)
            else self.is_removable
        )


def _parse_set(value: str) -> frozenset[str]:
    if not value or value in ("NO_PROP", "null"):
        return frozenset()
    return frozenset(
        item
        for item in value.split("|")
        if item and item not in ("None", "null", "NO_PROP")
    )


def _parse_bool(value: str, default: bool = False) -> bool:
    if value == "True":
        return True
    if value == "False":
        return False
    return default


class CardDatabase:
    def __init__(self, cards: list[Card], *, base: Path | None = None) -> None:
        self.cards = cards
        self.base = base or data_paths.data_dir()
        self.by_class = {c.class_name: c for c in cards}
        self.by_id = {c.id: c for c in cards}
        self.by_short_id = {c.short_id: c for c in cards}
        self._loc: dict[str, dict[str, Any]] = {}

    @classmethod
    def load(cls, path: str | Path | None = None, *, base: Path | None = None) -> "CardDatabase":
        selected = Path(path) if path is not None else (
            (base or data_paths.data_dir()) / "cardinfo.tsv"
        )
        cards: list[Card] = []
        with selected.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for row in reader:
                if not row or not (row.get("id") or "").startswith("CARD."):
                    continue
                max_upgrade = int(row.get("max_upgrade_level") or 1)
                cards.append(
                    Card(
                        class_name=row["className"],
                        id=row["id"],
                        rarity=row["rarity"],
                        type=row["type"],
                        multiplayer=row["multiplayer"],
                        upgradable=(row["upgradable"] == "True"),
                        max_upgrade_level=max_upgrade,
                        tags=_parse_set(row.get("tags") or ""),
                        keywords=_parse_set(row.get("keywords") or ""),
                        gains_block=_parse_bool(
                            row.get("gains_block") or "", False
                        ),
                        is_removable=_parse_bool(
                            row.get("is_removable") or "", True
                        ),
                        tags_up=_parse_set(row.get("tags_up") or ""),
                        keywords_up=_parse_set(row.get("keywords_up") or ""),
                        gains_block_up=_parse_bool(
                            row.get("gains_block_up") or "", False
                        ),
                        is_removable_up=_parse_bool(
                            row.get("is_removable_up") or "", True
                        ),
                    )
                )
        cards.sort(key=lambda c: c.class_name)
        return cls(cards, base=base)

    def __len__(self) -> int:
        return len(self.cards)

    def get(self, value: str) -> Card:
        """Lookup by class name, full card id or short id."""
        for table in (self.by_class, self.by_id, self.by_short_id):
            if value in table:
                return table[value]
        raise KeyError(value)

    def localization(self, language: str = "zhs") -> dict[str, Any]:
        if language not in self._loc:
            self._loc[language] = data_paths.load_localization(language, "cards")
        return self._loc[language]

    def title(self, card: Card | str, language: str = "zhs") -> str:
        if isinstance(card, str):
            card = self.get(card)
        return self.localization(language).get(card.short_id + ".title", card.class_name)

    def description(self, card: Card | str, language: str = "zhs") -> str:
        if isinstance(card, str):
            card = self.get(card)
        return self.localization(language).get(card.short_id + ".description", "")

    def names(self, cards: list[Card | str], language: str = "zhs") -> list[str]:
        return [self.title(c, language) for c in cards]
