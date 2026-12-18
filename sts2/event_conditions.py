"""Executable replacements for every custom ``EventModel.IsAllowed``.

All 36 events with a custom IsAllowed in the current game build are covered.
The default implementation is allowed.  If a future extraction finds a new
custom condition and this file has no implementation, evaluation fails rather
than silently allowing the event.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Callable

from .cards import CardDatabase
from .eventdb import EventDefinition
from .modelrules import (
    can_enchant,
    can_enchant_any,
    has_event_pet,
    is_removable,
    is_transformable_in_deck,
    relic_bag_has_available,
    tradable_relics,
)
from .relics import RelicDatabase
from .runview import PlayerView, RunView


class UnsupportedEventConditionError(RuntimeError):
    """Raised for a custom IsAllowed that this library has not implemented."""


# Base values copied from the events' CanonicalVars/IsAllowed code.
DENSE_VEGETATION_HP_LOSS = 8
JUNGLE_MAZE_SOLO_HP = 18
LUMINOUS_CHOIR_GOLD = 149
ZEN_WEAVER_EMOTIONAL_COST = 125


class EventEligibility:
    def __init__(
        self,
        run: RunView,
        cards: CardDatabase,
        relics: RelicDatabase,
    ) -> None:
        self.run = run
        self.cards = cards
        self.relics = relics

    # ------------------------------------------------------------ helpers
    def _card_meta(self, instance):
        return self.cards.get(instance.id)

    def _all(self, predicate: Callable[[PlayerView], bool]) -> bool:
        return all(predicate(player) for player in self.run.players)

    def _has_basic_removable_tag(self, player: PlayerView, tag: str) -> bool:
        for card in player.deck:
            meta = self._card_meta(card)
            if meta.rarity != "Basic":
                continue
            if tag not in meta.tags_at(card.upgrade_level):
                continue
            if is_removable(meta, card):
                return True
        return False

    def _count_basic_removable_tag(self, player: PlayerView, tag: str) -> int:
        count = 0
        for card in player.deck:
            meta = self._card_meta(card)
            if meta.rarity != "Basic":
                continue
            if tag not in meta.tags_at(card.upgrade_level):
                continue
            if is_removable(meta, card):
                count += 1
        return count

    def _has_removable(self, player: PlayerView) -> bool:
        return any(
            is_removable(self._card_meta(card), card)
            for card in player.deck
        )

    def _transformable_count(self, player: PlayerView) -> int:
        return sum(
            1
            for card in player.deck
            if is_transformable_in_deck(self._card_meta(card), card)
        )

    def _has_enchantable(
        self, player: PlayerView, enchantment: str
    ) -> bool:
        return any(
            can_enchant(
                self._card_meta(card),
                card,
                enchantment,
                in_deck=True,
            )
            for card in player.deck
        )

    def _has_potion(self, player: PlayerView, potion_id: str) -> bool:
        return any(potion.id == potion_id for potion in player.potions)

    def _tradeable_count(self, player: PlayerView) -> int:
        return len(tradable_relics(player, self.relics))

    # ------------------------------------------------------- conditions
    def _allowed_Amalgamator(self) -> bool:
        return self._all(
            lambda p: self._count_basic_removable_tag(p, "Strike") >= 2
            and self._count_basic_removable_tag(p, "Defend") >= 2
        )

    def _allowed_BrainLeech(self) -> bool:
        return self.run.current_act_index < 2

    def _allowed_ByrdonisNest(self) -> bool:
        return self._all(
            lambda p: not has_event_pet(p, self.relics)
        )

    def _allowed_ColorfulPhilosophers(self) -> bool:
        return self._all(
            lambda p: len(p.unlocked_character_pools) > 1
        )

    def _allowed_ColossalFlower(self) -> bool:
        return self._all(lambda p: p.current_hp >= 19)

    def _allowed_CrystalSphere(self) -> bool:
        return self._all(lambda p: p.gold >= 100) and (
            self.run.current_act_index > 0
        )

    def _allowed_DenseVegetation(self) -> bool:
        if len(self.run.players) == 1:
            return True
        return self._all(
            lambda p: p.current_hp > DENSE_VEGETATION_HP_LOSS
        )

    def _allowed_DollRoom(self) -> bool:
        return self.run.current_act_index == 1

    def _allowed_EndlessConveyor(self) -> bool:
        return self._all(lambda p: p.gold >= 120)

    def _allowed_FakeMerchant(self) -> bool:
        if self.run.current_act_index < 1:
            return False
        if len(self.run.players) > 1:
            return False
        return self._all(
            lambda p: p.gold >= 100
            or self._has_potion(p, "POTION.FOUL_POTION")
        )

    def _allowed_FieldOfManSizedHoles(self) -> bool:
        return self._all(
            lambda p: self._has_enchantable(p, "PERFECT_FIT")
        )

    def _allowed_GraveOfTheForgotten(self) -> bool:
        return self._all(
            lambda p: self._has_enchantable(p, "SOULS_POWER")
        )

    def _allowed_JungleMazeAdventure(self) -> bool:
        if len(self.run.players) == 1:
            return True
        return self._all(lambda p: p.current_hp > JUNGLE_MAZE_SOLO_HP)

    def _allowed_LuminousChoir(self) -> bool:
        return self._all(
            lambda p: p.gold >= LUMINOUS_CHOIR_GOLD
            and relic_bag_has_available(p)
        )

    def _allowed_MorphicGrove(self) -> bool:
        return self._all(
            lambda p: p.gold >= 100 and self._transformable_count(p) >= 2
        )

    def _allowed_PotionCourier(self) -> bool:
        return self.run.current_act_index > 0

    def _allowed_PunchOff(self) -> bool:
        return self.run.total_floor >= 6

    def _allowed_RanwidTheElder(self) -> bool:
        if self.run.current_act_index == 0:
            return False
        if not self._all(lambda p: self._tradeable_count(p) > 0):
            return False
        if not self._all(lambda p: p.gold >= 100):
            return False
        return self._all(lambda p: bool(p.potions))

    def _allowed_RelicTrader(self) -> bool:
        if self.run.current_act_index == 0:
            return False
        return self._all(lambda p: self._tradeable_count(p) >= 5)

    def _allowed_RoomFullOfCheese(self) -> bool:
        return self.run.current_act_index < 2

    def _allowed_RoundTeaParty(self) -> bool:
        return self._all(lambda p: p.current_hp >= 12)

    def _allowed_SlipperyBridge(self) -> bool:
        if self.run.total_floor <= 6:
            return False
        return self._all(self._has_removable)

    def _allowed_SpiralingWhirlpool(self) -> bool:
        return self._all(
            lambda p: self._has_enchantable(p, "SPIRAL")
        )

    def _allowed_StoneOfAllTime(self) -> bool:
        return self.run.current_act_index == 1 and self._all(
            lambda p: bool(p.potions)
        )

    def _allowed_Symbiote(self) -> bool:
        return self.run.current_act_index > 0

    def _allowed_TeaMaster(self) -> bool:
        return self.run.current_act_index < 2 and self._all(
            lambda p: p.gold >= 150
        )

    def _allowed_TheFutureOfPotions(self) -> bool:
        return self._all(lambda p: len(p.potions) >= 2)

    def _allowed_TheLegendsWereTrue(self) -> bool:
        if self.run.current_act_index != 0:
            return False
        return self._all(
            lambda p: bool(p.deck) and p.current_hp >= 10
        )

    def _allowed_TrashHeap(self) -> bool:
        return self._all(lambda p: p.current_hp > 5)

    def _allowed_UnrestSite(self) -> bool:
        return self._all(
            lambda p: Decimal(p.current_hp)
            <= Decimal(p.max_hp) * Decimal("0.70")
        )

    def _allowed_WarHistorianRepy(self) -> bool:
        return False

    def _allowed_WaterloggedScriptorium(self) -> bool:
        return self._all(lambda p: p.gold >= 55)

    def _allowed_WelcomeToWongos(self) -> bool:
        return self.run.current_act_index == 1 and self._all(
            lambda p: p.gold >= 100
        )

    def _allowed_WhisperingHollow(self) -> bool:
        return self._all(lambda p: p.gold >= 44)

    def _allowed_WoodCarvings(self) -> bool:
        return self._all(
            lambda p: any(
                self._card_meta(card).rarity == "Basic"
                and is_removable(self._card_meta(card), card)
                for card in p.deck
            )
        )

    def _allowed_ZenWeaver(self) -> bool:
        return self._all(
            lambda p: p.gold >= ZEN_WEAVER_EMOTIONAL_COST
        )

    def is_allowed(self, event: EventDefinition) -> bool:
        if not event.has_custom_is_allowed:
            return True
        method = getattr(
            self, f"_allowed_{event.class_name}", None
        )
        if method is None:
            raise UnsupportedEventConditionError(
                f"{event.class_name}: IsAllowed override has no Python "
                "implementation"
            )
        return bool(method())
