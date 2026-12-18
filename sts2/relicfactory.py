"""Relic reward pulls from the saved relic grab bag.

The save stores the already-shuffled deques, so pulling is deterministic once
the rarity roll has consumed the Rewards RNG.  Per-relic ``IsAllowed`` pruning
and the non-serialized multiplayer fallback deque are not yet modeled.
"""
from __future__ import annotations

from typing import Callable

from .relics import RelicDatabase, RelicDefinition
from .rng import Rng, f32
from .runview import PlayerView, RunView

COMMON_THRESHOLD = f32(0.5)
UNCOMMON_THRESHOLD = f32(0.83)
_FALLBACK_CIRCLET = "RELIC.CIRCLET"


def _bag_lists(bag: dict) -> dict[str, list[str]]:
    lists = bag.get("relic_id_lists", {})
    return lists if isinstance(lists, dict) else {}


class RelicFactory:
    def __init__(self, run: RunView, relics: RelicDatabase | None = None):
        self.run = run
        self.relics = relics or RelicDatabase.load()

    def roll_rarity(
        self, player_index: int, rng: Rng | None = None
    ) -> str:
        player = self.run.player(player_index)
        selected = rng if rng is not None else player.rewards_rng
        value = selected.next_float(1.0)
        if value < COMMON_THRESHOLD:
            return "Common"
        if value < UNCOMMON_THRESHOLD:
            return "Uncommon"
        return "Rare"

    @staticmethod
    def _fallback_sequence(rarity: str) -> list[str]:
        rarity = rarity.lower()
        if rarity == "shop":
            return ["shop", "common", "uncommon", "rare"]
        if rarity == "common":
            return ["common", "uncommon", "rare"]
        if rarity == "uncommon":
            return ["uncommon", "rare"]
        if rarity == "rare":
            return ["rare"]
        return [rarity]

    @staticmethod
    def _remove_from_all_lists(bag: dict, relic_id: str) -> None:
        for ids in _bag_lists(bag).values():
            while relic_id in ids:
                ids.remove(relic_id)

    def _pull(
        self,
        player_index: int,
        rarity: str,
        *,
        from_back: bool,
        filter_fn: Callable[[RelicDefinition], bool] | None = None,
        rng: Rng | None = None,
        roll_first: bool = False,
    ) -> RelicDefinition:
        player = self.run.player(player_index)
        if roll_first:
            rarity = self.roll_rarity(player_index, rng)
        bag = player.relic_grab_bag
        lists = _bag_lists(bag)
        found: RelicDefinition | None = None
        for key in self._fallback_sequence(rarity):
            ids = lists.get(key)
            if not ids:
                continue
            indices = (
                range(len(ids) - 1, -1, -1)
                if from_back
                else range(len(ids))
            )
            for index in indices:
                definition = self.relics.get(ids[index])
                if filter_fn is not None and not filter_fn(definition):
                    continue
                found = definition
                del ids[index]
                break
            if found is not None:
                break
        if found is None:
            found = self.relics.get(_FALLBACK_CIRCLET)
        self._remove_from_all_lists(
            self.run.shared_relic_grab_bag, found.id
        )
        return found

    def pull_next_relic_from_front(
        self,
        player_index: int,
        *,
        rarity: str | None = None,
        rng: Rng | None = None,
        filter_fn: Callable[[RelicDefinition], bool] | None = None,
    ) -> RelicDefinition:
        return self._pull(
            player_index,
            rarity or "Common",
            from_back=False,
            filter_fn=filter_fn,
            rng=rng,
            roll_first=rarity is None,
        )

    def pull_treasure_relic(self, player_index: int) -> RelicDefinition:
        """TreasureRoomRelicSynchronizer rolls on its own stream and shared bag."""
        rarity = self.roll_rarity(player_index, self.run.run_rng("treasure_room_relics"))
        lists = _bag_lists(self.run.shared_relic_grab_bag)
        for key in self._fallback_sequence(rarity):
            if lists.get(key):
                return self.relics.get(lists[key].pop(0))
        return self.relics.get(_FALLBACK_CIRCLET)

    def pull_next_relic_from_back(
        self,
        player_index: int,
        *,
        rarity: str | None = None,
        rng: Rng | None = None,
        filter_fn: Callable[[RelicDefinition], bool] | None = None,
    ) -> RelicDefinition:
        return self._pull(
            player_index,
            rarity or "Common",
            from_back=True,
            filter_fn=filter_fn,
            rng=rng,
            roll_first=rarity is None,
        )
