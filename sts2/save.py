"""Readable views over a Slay the Spire 2 run save.

The save schema is large and versioned.  We keep the original dictionaries on
each wrapper so callers can reach fields that this small library does not model
yet.  RNGs returned here are copies, so advancing them never mutates the loaded
save.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .data import default_save_path
from .hashing import MASK64, deterministic_hash
from .rng import Rng, RngState, f32


CHARACTER_POOLS = {
    "CHARACTER.IRONCLAD": "Ironclad",
    "CHARACTER.SILENT": "Silent",
    "CHARACTER.DEFECT": "Defect",
    "CHARACTER.REGENT": "Regent",
    "CHARACTER.NECROBINDER": "Necrobinder",
}


def _entry_id(entry: Any) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        for key in ("id", "card_id", "relic_id", "potion_id"):
            if entry.get(key):
                return str(entry[key])
    return str(entry)


@dataclass
class PlayerState:
    """One player's run state.

    ``rewards_rng`` and ``shops_rng`` are cloned from the *saved* state.  They
    represent the next draws to be made, not a historical snapshot.
    """

    index: int
    raw: dict[str, Any]

    @property
    def character_id(self) -> str:
        return str(self.raw.get("character_id", ""))

    @property
    def character(self) -> str:
        try:
            return CHARACTER_POOLS[self.character_id]
        except KeyError as exc:
            raise ValueError(f"unknown character id: {self.character_id}") from exc

    @property
    def gold(self) -> int:
        return int(self.raw.get("gold", 0))

    @property
    def current_hp(self) -> int:
        return int(self.raw.get("current_hp", 0))

    @property
    def max_hp(self) -> int:
        return int(self.raw.get("max_hp", 0))

    @property
    def deck(self) -> list[str]:
        return [_entry_id(x) for x in self.raw.get("deck", [])]

    @property
    def relics(self) -> list[str]:
        return [_entry_id(x) for x in self.raw.get("relics", [])]

    @property
    def potions(self) -> list[str]:
        return [_entry_id(x) for x in self.raw.get("potions", [])]

    @property
    def card_rarity_offset(self) -> float:
        return f32(self.raw.get("odds", {}).get("card_rarity_odds_value", -0.05))

    @property
    def potion_reward_odds(self) -> float:
        return f32(
            self.raw.get("odds", {}).get("potion_reward_odds_value", 0.4)
        )

    @property
    def unlock_state(self) -> dict[str, Any]:
        return self.raw.get("unlock_state", {})

    @property
    def unlocked_epochs(self) -> set[str]:
        return set(self.unlock_state.get("unlocked_epochs", []))

    @property
    def number_of_runs(self) -> int:
        return int(self.unlock_state.get("number_of_runs", 0))

    @property
    def relic_grab_bag(self) -> dict[str, Any]:
        return self.raw.get("relic_grab_bag", {})

    @property
    def rng_seed(self) -> int:
        return int(self.raw.get("rng", {}).get("seed", 0))

    def rngs(self) -> dict[str, RngState]:
        return {
            name: RngState.from_dict(data)
            for name, data in self.raw.get("rng", {}).get("rngs", {}).items()
        }

    def rng(self, name: str) -> Rng:
        return Rng.from_state(self.rngs()[name])

    @property
    def rewards_rng(self) -> Rng:
        return self.rng("rewards")

    @property
    def shops_rng(self) -> Rng:
        return self.rng("shops")

    @property
    def transformations_rng(self) -> Rng:
        return self.rng("transformations")


@dataclass
class ActState:
    index: int
    raw: dict[str, Any]

    @property
    def act_id(self) -> str:
        return str(self.raw.get("id", ""))

    @property
    def map_data(self) -> dict[str, Any]:
        return self.raw.get("saved_map", {})


class SaveFile:
    def __init__(self, raw: dict[str, Any], path: Path | None = None) -> None:
        self.raw = raw
        self.path = path
        self.players = [
            PlayerState(i, p) for i, p in enumerate(raw.get("players", []))
        ]
        self.acts = [ActState(i, a) for i, a in enumerate(raw.get("acts", []))]

    def __repr__(self) -> str:
        return (
            f"SaveFile(path={str(self.path)!r}, act={self.current_act_index}, "
            f"players={len(self.players)})"
        )

    @property
    def current_act_index(self) -> int:
        return int(self.raw.get("current_act_index", 0))

    @property
    def ascension(self) -> int:
        return int(self.raw.get("ascension", 0))

    @property
    def num_players(self) -> int:
        return len(self.players)

    @property
    def is_multiplayer(self) -> bool:
        return self.num_players > 1

    @property
    def history(self) -> list[Any]:
        return self.raw.get("map_point_history", [])

    def player(self, index: int) -> PlayerState:
        return self.players[index]

    def act(self, index: int | None = None) -> ActState:
        return self.acts[self.current_act_index if index is None else index]

    def run_rngs(self) -> dict[str, RngState]:
        return {
            name: RngState.from_dict(data)
            for name, data in self.raw.get("rng", {}).get("rngs", {}).items()
        }

    def run_rng(self, name: str) -> Rng:
        return Rng.from_state(self.run_rngs()[name])

    @property
    def run_seed_string(self) -> str:
        return str(self.raw.get("rng", {}).get("seed", ""))

    @property
    def run_seed(self) -> int:
        """The ``StringHelper.GetDeterministicHashCode(runSeedString)`` value."""
        return deterministic_hash(self.run_seed_string)

    @property
    def unknown_map_point_rng(self) -> Rng:
        return self.run_rng("unknown_map_point")

    @property
    def run_odds(self) -> dict[str, Any]:
        return dict(self.raw.get("odds", {}))

    @property
    def card_multiplayer_mode(self) -> str:
        return "multiplayer" if self.is_multiplayer else "singleplayer"

    @property
    def modifiers(self) -> list[str]:
        return [_entry_id(entry) for entry in self.raw.get("modifiers", [])]

    @property
    def total_floor(self) -> int:
        return sum(len(entries) for entries in self.history)

    @property
    def events_seen(self) -> list[str]:
        return [str(event_id) for event_id in self.raw.get("events_seen", [])]

    def event_rng(
        self,
        event_id: str,
        owner_index: int = 0,
        *,
        is_shared: bool = False,
    ) -> Rng:
        """Mint the RNG used by ``EventModel.BeginEvent`` for one event.

        EventModel derives this stream from the run seed, the owner's slot (for
        non-shared events), and the hash of the event's entry id.  The stream
        is not stored in the save because it is recreated on each event start.
        """
        entry = event_id.rsplit(".", 1)[-1]
        slot = 0 if is_shared else owner_index
        seed = (self.run_seed + slot + deterministic_hash(entry)) & MASK64
        return Rng.from_seed(seed)

    def player_model_rng(
        self, player_index: int, model_id: str, mixin: int = 0
    ) -> Rng:
        """RNG constructor used by relic models that keep a private stream."""
        entry = model_id.rsplit(".", 1)[-1]
        seed = (
            self.run_seed
            + player_index
            + deterministic_hash(entry)
            + mixin
        ) & MASK64
        return Rng.from_seed(seed)

    def encounter_rng(
        self, encounter_id: str, total_floor: int | None = None
    ) -> Rng:
        """EncounterModel derives its RNG from the run seed and total floor."""
        entry = encounter_id.rsplit(".", 1)[-1]
        floor = self.total_floor if total_floor is None else total_floor
        seed = (self.run_seed + floor + deterministic_hash(entry)) & MASK64
        return Rng.from_seed(seed)

    def map_graph(self, act_index: int | None = None):
        from .mapgen import MapGraph

        return MapGraph(self.act(act_index).map_data)


def load_save(path: str | os.PathLike[str] | None = None) -> SaveFile:
    """Load a save, defaulting to ``STS2_SAVE_PATH`` or the bundled snapshot."""
    selected = Path(path) if path is not None else default_save_path()
    with selected.open(encoding="utf-8") as f:
        raw = json.load(f)
    return SaveFile(raw, selected)
