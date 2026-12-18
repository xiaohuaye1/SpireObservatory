"""Hook-aware card reward creation.

This mirrors ``CardFactory.CreateForReward`` for the base game:

* each card calls ModifyCardRewardCreationOptions,
* rarity rolls use the player's CardRarityOdds offset and Rewards RNG,
* Uniform options skip rarity and offset changes,
* card pick and upgrade rolls use options.RngOverride when supplied,
* TryModifyCardRewardOptions (early + late) runs after all cards.

Reward-list population and shop inventory are separate layers.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Callable

from .cardcreation import CardCreationOptions
from .cards import Card, CardDatabase
from .hooks import HookEngine
from .pools import CardPools
from .rewards import (
    CardOption,
    roll_encounter_rarity,
    roll_for_upgrade,
)
from .runview import RunView

REWARD_RARITIES = ("Common", "Uncommon", "Rare")
_RARITY_ODDS_ROOM = {
    "RegularEncounter": "monster",
    "EliteEncounter": "elite",
    "BossEncounter": "boss",
    "Shop": "shop",
}


def _next_allowed_rarity(
    rolled: str, available: set[str]
) -> str | None:
    if rolled in available:
        return rolled
    index = REWARD_RARITIES.index(rolled)
    for step in range(1, 4):
        candidate = REWARD_RARITIES[(index + step) % 3]
        if candidate in available:
            return candidate
    return None


class CardFactory:
    def __init__(
        self,
        run: RunView,
        cards: CardDatabase,
        pools: CardPools | None = None,
        hooks: HookEngine | None = None,
    ) -> None:
        self.run = run
        self.cards = cards
        self.pools = pools or CardPools()
        self.hooks = hooks or HookEngine(run)
        # The hook engine uses this for Lasting Candy's nested card creation.
        self.hooks.card_factory = self

    # ------------------------------------------------------------ pools
    def _pool_kind(self, name: str) -> str:
        if name in self.pools.index.get("characters", {}):
            return "characters"
        if name in self.pools.index.get("auxiliary", {}):
            return "auxiliary"
        raise ValueError(f"unknown card pool: {name}")

    def possible_cards(
        self, player_index: int, options: CardCreationOptions
    ) -> list[Card]:
        player = self.run.player(player_index)
        mode = "multiplayer" if self.run.is_multiplayer else "singleplayer"
        result: list[Card] = []
        for pool_name in options.card_pools:
            kind = self._pool_kind(pool_name)
            result.extend(
                self.pools.get(
                    kind,
                    pool_name,
                    self.cards,
                    unlocked_epochs=player.unlocked_epochs,
                    mode=mode,
                )
            )
        if options.card_pool_filter is not None:
            result = [
                card for card in result if options.card_pool_filter(card)
            ]
        return result

    # ---------------------------------------------------------- rarity
    def _roll_rarity(
        self,
        player_index: int,
        options: CardCreationOptions,
        possible: list[Card],
    ) -> tuple[str | None, str | None]:
        """Return (allowed-rarity-or-None, rolled-rarity)."""
        room = _RARITY_ODDS_ROOM.get(options.rarity_odds)
        if room is None:
            raise ValueError(
                f"unsupported rarity odds type: {options.rarity_odds}"
            )
        player = self.run.player(player_index)
        force = options.has_flag("ForceRarityOddsChange") or (
            options.source == "Encounter"
            and options.rarity_odds
            in ("RegularEncounter", "EliteEncounter", "BossEncounter")
        )
        rolled, new_offset = roll_encounter_rarity(
            player.rewards_rng,
            room,
            player.card_rarity_offset,
            self.run.ascension,
            modify_future=force,
        )
        if force:
            player.card_rarity_offset = new_offset
        available = {
            card.rarity
            for card in possible
            if card.rarity in REWARD_RARITIES
        }
        return _next_allowed_rarity(rolled, available), rolled

    # ------------------------------------------------------- card picking
    def _pick_card(
        self,
        player_index: int,
        options: CardCreationOptions,
        possible: list[Card],
    ) -> tuple[Card, bool]:
        player = self.run.player(player_index)
        rng = options.rng_override or player.rewards_rng
        if options.rarity_odds == "Uniform":
            items = [
                card
                for card in possible
                if card.rarity not in ("Basic", "Ancient")
            ]
            if not items:
                raise RuntimeError(
                    "uniform card creation has no allowed cards"
                )
        else:
            selected, _rolled = self._roll_rarity(
                player_index, options, possible
            )
            if selected is None:
                raise RuntimeError(
                    "card creation could not select a reward rarity"
                )
            items = [card for card in possible if card.rarity == selected]
            if not items:
                raise RuntimeError(
                    f"card creation selected rarity {selected} with no cards"
                )
        card = items[rng.next_int(0, len(items))]
        upgraded = False
        if not options.has_flag("NoUpgradeRoll"):
            upgraded = roll_for_upgrade(
                rng,
                card,
                base_odds=0.0,
                act_index=self.run.current_act_index,
                ascension=self.run.ascension,
            )
        return card, upgraded

    # ------------------------------------------------------------ public
    def create_for_reward(
        self,
        player_index: int,
        options: CardCreationOptions,
        count: int,
    ) -> list[CardOption]:
        """``CardFactory.CreateForReward`` including both option-hook passes."""
        cards: list[CardOption] = []
        _player = self.run.player(player_index)
        for _ in range(count):
            options = self.hooks.modify_card_reward_creation_options(
                player_index, options
            )
            possible = [
                card
                for card in self.possible_cards(player_index, options)
                if card.id not in {result.card.id for result in cards}
            ]
            if not possible:
                raise RuntimeError("no card left for reward creation")
            card, upgraded = self._pick_card(
                player_index, options, possible
            )
            cards.append(CardOption(card, upgraded, None))
        return self.hooks.modify_card_reward_options(
            player_index, cards, options
        )

    def create_extra_reward_card(
        self,
        player_index: int,
        options: CardCreationOptions,
        cards: list[CardOption],
    ) -> CardOption | None:
        """Lasting Candy's nested one-card CardFactory call.

        Filters by Power, tries unique cards first, then allows duplicates.
        The nested call has NoModifyHooks and NoCardPoolModifications, so the
        outer late hooks still run on the appended option.
        """
        base_filter = options.card_pool_filter

        def make_filter(exclude_ids: set[str]):
            def filtered(card: Card) -> bool:
                if card.type != "Power":
                    return False
                if base_filter is not None and not base_filter(card):
                    return False
                return card.id not in exclude_ids

            return filtered

        def nested(filter_fn: Callable[[Card], bool]) -> CardCreationOptions:
            return CardCreationOptions(
                card_pools=options.card_pools,
                source="Other",
                rarity_odds=options.rarity_odds,
                flags=frozenset(
                    {"NoModifyHooks", "NoCardPoolModifications"}
                ),
                card_pool_filter=filter_fn,
                rng_override=None,
            )

        for exclude in (
            {result.card.id for result in cards},
            set(),
        ):
            candidate_options = nested(make_filter(exclude))
            if not self.possible_cards(player_index, candidate_options):
                continue
            result = self.create_for_reward(
                player_index, candidate_options, 1
            )
            if result:
                cards.append(result[0])
                return result[0]
        return None
