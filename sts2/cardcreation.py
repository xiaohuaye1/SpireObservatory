"""Card-creation options used by reward and shop hook phases."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Iterable

from .cards import Card
from .rng import Rng


COLORLESS_POOL = "Colorless"
CHARACTER_POOL_ORDER = ("Ironclad", "Silent", "Regent", "Necrobinder", "Defect")
CHARACTER_UNLOCK_EPOCHS = {
    "Silent": "SILENT1_EPOCH",
    "Regent": "REGENT1_EPOCH",
    "Necrobinder": "NECROBINDER1_EPOCH",
    "Defect": "DEFECT1_EPOCH",
}


@dataclass(frozen=True)
class CardCreationOptions:
    card_pools: tuple[str, ...]
    source: str = "Encounter"
    rarity_odds: str = "RegularEncounter"
    flags: frozenset[str] = frozenset()
    card_pool_filter: Callable[[Card], bool] | None = None
    rng_override: Rng | None = None

    @classmethod
    def for_room(cls, player_character: str, room_type: str) -> "CardCreationOptions":
        if player_character not in CHARACTER_POOL_ORDER:
            raise ValueError(f"unknown character pool: {player_character}")
        if room_type in ("monster", "elite", "boss"):
            source = "Encounter"
            rarity_odds = {
                "monster": "RegularEncounter",
                "elite": "EliteEncounter",
                "boss": "BossEncounter",
            }[room_type]
        elif room_type == "shop":
            source = "Shop"
            rarity_odds = "Shop"
        else:
            source = "Other"
            rarity_odds = "RegularEncounter"
        return cls(
            card_pools=(player_character,),
            source=source,
            rarity_odds=rarity_odds,
        )

    @classmethod
    def for_noncombat(
        cls,
        pools: Iterable[str],
        *,
        uniform: bool = False,
        no_upgrade_roll: bool = True,
    ) -> "CardCreationOptions":
        flags = (
            frozenset({"NoUpgradeRoll"}) if no_upgrade_roll else frozenset()
        )
        return cls(
            card_pools=tuple(pools),
            source="Other",
            rarity_odds="Uniform" if uniform else "RegularEncounter",
            flags=flags,
        )

    def has_flag(self, flag: str) -> bool:
        return flag in self.flags

    @classmethod
    def from_saved_reward(cls, reward: dict) -> "CardCreationOptions":
        """Reward.FromSerializable restores the pools and odds, then CardReward adds its own flag."""
        source = reward["source"].title()
        odds = {
            "regular_encounter": "RegularEncounter", "elite_encounter": "EliteEncounter",
            "boss_encounter": "BossEncounter", "shop": "Shop", "uniform": "Uniform",
        }[reward["rarity_odds"]]
        pools = tuple(raw.rsplit(".", 1)[-1].removesuffix("_CARD_POOL").title()
                      for raw in reward["card_pools"])
        if not pools or source not in {"Encounter", "Shop", "Other"}:
            raise ValueError("额外卡牌奖励缺少有效的来源或牌池。")
        return cls(pools, source, odds).with_flags("IsCardReward")

    def with_flags(self, *flags: str) -> "CardCreationOptions":
        return replace(self, flags=self.flags.union(flags))

    def with_card_pools(
        self, pools: Iterable[str]
    ) -> "CardCreationOptions":
        unique: list[str] = []
        for pool in pools:
            if pool not in unique:
                unique.append(pool)
        return replace(self, card_pools=tuple(unique))

    def with_filter(
        self, card_pool_filter: Callable[[Card], bool] | None
    ) -> "CardCreationOptions":
        return replace(self, card_pool_filter=card_pool_filter)

    def with_rarity_odds(self, rarity_odds: str) -> "CardCreationOptions":
        return replace(self, rarity_odds=rarity_odds)

    @property
    def all_colorless(self) -> bool:
        return bool(self.card_pools) and all(
            pool == COLORLESS_POOL for pool in self.card_pools
        )
