"""Unlocked character card pools, preserving the game's array order."""
from __future__ import annotations

import json
from pathlib import Path

from . import data as data_paths
from .cards import Card, CardDatabase
from .save import PlayerState, SaveFile


class CardPools:
    def __init__(self, base: Path | None = None) -> None:
        self.base = base or data_paths.data_dir()
        index_path = self.base / "pools" / "index.json"
        with index_path.open(encoding="utf-8") as f:
            self.index = json.load(f)
        self._pool_cache: dict[str, list[str]] = {}
        self._epoch_cache: dict[str, set[str]] = {}

    @staticmethod
    def _read_lines(path: Path) -> list[str]:
        return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def raw_pool(self, kind: str, name: str) -> list[str]:
        key = f"{kind}/{name}"
        if key not in self._pool_cache:
            meta = self.index[kind][name]
            self._pool_cache[key] = self._read_lines(self.base / meta["file"])
        return list(self._pool_cache[key])

    def epoch_cards(self, epoch_id: str) -> set[str]:
        if epoch_id not in self._epoch_cache:
            path = self.base / "epochs" / f"{epoch_id}.txt"
            if path.exists():
                self._epoch_cache[epoch_id] = set(self._read_lines(path))
            else:
                self._epoch_cache[epoch_id] = set()
        return set(self._epoch_cache[epoch_id])

    def get(
        self,
        kind: str,
        name: str,
        db: CardDatabase,
        *,
        unlocked_epochs: set[str] | None = None,
        mode: str | None = "multiplayer",
    ) -> list[Card]:
        """Return the unlocked pool in exact ``GenerateAllCards`` order.

        ``unlocked_epochs=None`` means "assume all card epochs are unlocked".
        Pass ``player.unlocked_epochs`` for a real run.
        """
        meta = self.index[kind][name]
        locked_cards: set[str] = set()
        if unlocked_epochs is not None:
            for epoch in meta.get("epochs", []):
                if epoch not in unlocked_epochs:
                    locked_cards.update(self.epoch_cards(epoch))
        cards: list[Card] = []
        for class_name in self.raw_pool(kind, name):
            if class_name in locked_cards:
                continue
            card = db.get(class_name)
            if not card.is_allowed_in(mode):
                continue
            cards.append(card)
        return cards

    def character(
        self,
        name: str,
        db: CardDatabase,
        *,
        unlocked_epochs: set[str] | None = None,
        mode: str | None = "multiplayer",
    ) -> list[Card]:
        return self.get(
            "characters", name, db, unlocked_epochs=unlocked_epochs, mode=mode
        )

    def auxiliary(
        self,
        name: str,
        db: CardDatabase,
        *,
        unlocked_epochs: set[str] | None = None,
        mode: str | None = "multiplayer",
    ) -> list[Card]:
        return self.get(
            "auxiliary", name, db, unlocked_epochs=unlocked_epochs, mode=mode
        )

    def for_player(
        self, player: PlayerState, save: SaveFile, db: CardDatabase
    ) -> list[Card]:
        return self.character(
            player.character,
            db,
            unlocked_epochs=player.unlocked_epochs,
            mode=save.card_multiplayer_mode,
        )

    def colorless_for_player(
        self, player: PlayerState, save: SaveFile, db: CardDatabase
    ) -> list[Card]:
        return self.auxiliary(
            "Colorless",
            db,
            unlocked_epochs=player.unlocked_epochs,
            mode=save.card_multiplayer_mode,
        )
