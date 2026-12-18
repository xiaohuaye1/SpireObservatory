"""Lightweight reward descriptions used while running reward hooks.

These objects model the reward-list side of the game without requiring the UI
or the command bus.  ``populated`` records whether the game's ``Populate`` step
has already consumed its RNG.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Union

from .cardcreation import CardCreationOptions
from .rewards import CardOption
from .runview import CardInstance


@dataclass
class GoldRewardSpec:
    player_index: int
    amount: int | None = None
    min_amount: int | None = None
    max_amount: int | None = None
    was_gold_stolen_back: bool = False

    def __post_init__(self) -> None:
        if self.amount is not None:
            if self.min_amount is None:
                self.min_amount = self.amount
            if self.max_amount is None:
                self.max_amount = self.amount

    @property
    def populated(self) -> bool:
        return self.amount is not None

    @property
    def set_index(self) -> int:
        return 1


@dataclass
class CardRewardSpec:
    player_index: int
    options: CardCreationOptions
    option_count: int = 3
    can_reroll: bool = False
    cards: list[CardOption] | None = None

    @property
    def populated(self) -> bool:
        return self.cards is not None

    @property
    def set_index(self) -> int:
        return 5


@dataclass
class PotionRewardSpec:
    player_index: int
    potion_id: str | None = None

    @property
    def populated(self) -> bool:
        return self.potion_id is not None

    @property
    def set_index(self) -> int:
        return 2


@dataclass
class RelicRewardSpec:
    player_index: int
    relic_id: str | None = None
    rarity: str | None = None

    @property
    def populated(self) -> bool:
        return self.relic_id is not None

    @property
    def set_index(self) -> int:
        return 3


@dataclass
class SpecialCardRewardSpec:
    """A specific saved card, separate from randomly populated CardReward screens."""
    player_index: int
    card: CardInstance
    populated = True
    set_index = 4


@dataclass
class CardRemovalRewardSpec:
    player_index: int
    populated = True
    set_index = 7


RewardSpec = Union[
    GoldRewardSpec, CardRewardSpec, PotionRewardSpec, RelicRewardSpec,
    SpecialCardRewardSpec, CardRemovalRewardSpec,
]
