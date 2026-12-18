"""Out-of-combat/in-combat random potion creation."""
from __future__ import annotations

from typing import Iterable

from .potions import PotionDatabase, PotionDefinition
from .rng import Rng, f32
from .runview import RunView

RARE_THRESHOLD = f32(0.1)
UNCOMMON_THRESHOLD = f32(0.35)


class PotionFactory:
    def __init__(self, run: RunView, database: PotionDatabase | None = None):
        self.run = run
        self.database = database or PotionDatabase.load()

    def roll_rarity(self, rng: Rng) -> str:
        value = rng.next_float(1.0)
        if value <= RARE_THRESHOLD:
            return "Rare"
        if value <= UNCOMMON_THRESHOLD:
            return "Uncommon"
        return "Common"

    def options_for(
        self, player_index: int, *, in_combat: bool = False
    ) -> list[PotionDefinition]:
        player = self.run.player(player_index)
        if player.character is None:
            raise ValueError(
                f"player {player_index} has no character potion pool"
            )
        return self.database.options_for(
            player.character,
            player.unlocked_epochs,
            in_combat=in_combat,
        )

    def _create(
        self,
        options: list[PotionDefinition],
        count: int,
        rng: Rng,
    ) -> list[PotionDefinition]:
        available = list(options)
        result: list[PotionDefinition] = []
        for _ in range(count):
            rarity = self.roll_rarity(rng)
            candidates = [
                potion for potion in available if potion.rarity == rarity
            ]
            if not candidates:
                raise RuntimeError(
                    f"no potion of rolled rarity {rarity} is available"
                )
            chosen = candidates[rng.next_int(0, len(candidates))]
            result.append(chosen)
            available.remove(chosen)
        return result

    def create_random_potions_out_of_combat(
        self,
        player_index: int,
        count: int = 1,
        *,
        rng: Rng | None = None,
        blacklist: Iterable[str] | None = None,
    ) -> list[PotionDefinition]:
        player = self.run.player(player_index)
        selected = rng if rng is not None else player.rewards_rng
        options = self.options_for(player_index)
        if blacklist:
            excluded = set(blacklist)
            options = [p for p in options if p.id not in excluded]
        return self._create(options, count, selected)

    def create_random_potion_out_of_combat(
        self,
        player_index: int,
        *,
        rng: Rng | None = None,
        blacklist: Iterable[str] | None = None,
    ) -> PotionDefinition:
        return self.create_random_potions_out_of_combat(
            player_index,
            1,
            rng=rng,
            blacklist=blacklist,
        )[0]

    def create_random_potion_in_combat(
        self,
        player_index: int,
        *,
        rng: Rng | None = None,
        blacklist: Iterable[str] | None = None,
    ) -> PotionDefinition:
        player = self.run.player(player_index)
        selected = rng if rng is not None else player.rewards_rng
        options = self.options_for(player_index, in_combat=True)
        if blacklist:
            excluded = set(blacklist)
            options = [p for p in options if p.id not in excluded]
        return self._create(options, 1, selected)[0]
