"""Out-of-combat run-state mutations used by reward claims and events.

These helpers mirror the command paths that matter outside combat:

* ``CardPileCmd.Add(card, Deck)`` including TryModifyCardBeingAddedToDeck and
  AfterCardChangedPiles listeners,
* ``PotionCmd.TryToProcure``,
* ``RelicCmd.Obtain`` including direct and selectable AfterObtained effects,
* simple gold/HP mutations, damage/max-HP loss and the Niche-RNG random
  upgrades used by War Paint, Whetstone and Fragrant Mushroom.

Combat state, card selection UI and pending reward-screen updates are not
modeled here.  Unsupported hook overrides raise instead of being ignored.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .cards import CardDatabase
from .hooks import HookEngine, UnsupportedHookError
from .rewards import CardOption
from .runview import CardInstance, PotionInstance, RelicInstance, RunView


@dataclass
class CardAddResult:
    card: CardInstance
    modifying_models: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PotionProcurement:
    success: bool
    failure_reason: str | None = None
    slot_index: int | None = None


def card_instance_from_option(option: CardOption) -> CardInstance:
    enchantment_id = None
    enchantment_amount = 0
    if option.enchantment is not None:
        enchantment_id, enchantment_amount = option.enchantment
    return CardInstance(
        id=option.card.id,
        upgrade_level=1 if option.upgraded else 0,
        enchantment_id=enchantment_id,
        enchantment_amount=enchantment_amount,
    )


def _remove_relic_from_bag(bag: dict[str, Any], relic_id: str) -> None:
    lists = bag.get("relic_id_lists", {})
    if not isinstance(lists, dict):
        return
    for ids in lists.values():
        while relic_id in ids:
            ids.remove(relic_id)


class RunOperations:
    def __init__(
        self,
        run: RunView,
        *,
        cards: CardDatabase | None = None,
        hooks: HookEngine | None = None,
    ) -> None:
        self.run = run
        self.cards = cards or CardDatabase.load()
        self.hooks = hooks or HookEngine(run, card_db=self.cards)
        if self.hooks._card_db is None:
            self.hooks._card_db = self.cards
        # HookEngine calls this back for recursive card adds (BingBong,
        # Hoarder) so their nested additions preserve listener order.
        self.hooks.card_ops = self

    # --------------------------------------------------------------- gold/HP
    def gain_gold(self, player_index: int, amount: int) -> int:
        return self.hooks.gain_gold(player_index, amount)

    def lose_gold(self, player_index: int, amount: int) -> None:
        """PlayerCmd.LoseGold: no hook phase in this build, floored at zero."""
        player = self.run.player(player_index)
        player.gold = max(0, player.gold - int(amount))

    def heal(self, player_index: int, amount: int) -> None:
        player = self.run.player(player_index)
        player.current_hp = min(
            player.max_hp, player.current_hp + int(amount)
        )

    def gain_max_hp(self, player_index: int, amount: int) -> None:
        """CreatureCmd.GainMaxHp: raise max and heal by the same amount."""
        player = self.run.player(player_index)
        player.max_hp += int(amount)
        player.current_hp = min(
            player.max_hp, player.current_hp + int(amount)
        )

    def lose_hp(self, player_index: int, amount: int) -> int:
        """Unblocked out-of-combat damage, floored at zero."""
        player = self.run.player(player_index)
        before = player.current_hp
        player.current_hp = max(0, before - int(amount))
        return before - player.current_hp

    def lose_max_hp(self, player_index: int, amount: int) -> int:
        """CreatureCmd.LoseMaxHp without combat hooks.

        The game damages HP down to the new maximum first, then clamps the new
        maximum to at least 1.  Hit-point loss is the return value.
        """
        player = self.run.player(player_index)
        new_max = max(1, player.max_hp - int(amount))
        before = player.current_hp
        if player.current_hp > new_max:
            player.current_hp = new_max
        player.max_hp = new_max
        return before - player.current_hp

    # --------------------------------------------------------------- cards
    def add_card_to_deck(
        self,
        player_index: int,
        card: CardInstance,
        *,
        cloned_by: Any = None,
    ) -> CardAddResult:
        """CardPileCmd.Add(card, Deck, Bottom) without combat/side UIs."""
        player = self.run.player(player_index)
        if card.floor_added_to_deck is None:
            card.floor_added_to_deck = self.run.total_floor
        card, modifying = self.hooks.modify_card_being_added_to_deck(
            player_index, card
        )
        if card.floor_added_to_deck is None:
            card.floor_added_to_deck = self.run.total_floor
        player.deck.append(card)
        self.hooks.after_card_changed_piles(
            player_index,
            card,
            old_pile=None,
            cloned_by=cloned_by,
        )
        return CardAddResult(card=card, modifying_models=modifying)

    def upgrade_card(self, card: CardInstance) -> bool:
        """CardCmd.Upgrade for a card instance (does not call global hooks)."""
        meta = self.cards.get(card.id)
        if card.upgrade_level >= meta.max_upgrade_level:
            return False
        card.upgrade_level += 1
        return True

    def remove_card_from_deck(
        self, player_index: int, card: CardInstance
    ) -> None:
        """CardPileCmd.RemoveFromDeck without combat piles.

        In this build only ``SpoilsMap.BeforeCardRemoved`` overrides the
        pre-removal hook; its effect edits the current act's treasure map
        point, which is outside ``RunView``.  Removing a SpoilsMap therefore
        raises instead of silently dropping that effect.
        """
        player = self.run.player(player_index)
        index = next(
            (
                i
                for i, candidate in enumerate(player.deck)
                if candidate is card
            ),
            None,
        )
        if index is None:
            raise ValueError("card is not in the player's deck")
        meta = self.cards.get(card.id)
        if meta.class_name == "SpoilsMap":
            raise UnsupportedHookError(
                "SpoilsMap.BeforeCardRemoved needs current-map quest state"
            )
        player.deck.pop(index)

    def upgrade_random_cards(
        self,
        player_index: int,
        rng: Any,
        count: int,
        *,
        card_type: str | None = None,
        stable: bool = False,
    ) -> list[CardInstance]:
        """Upgrade up to ``count`` random upgradable cards.

        ``stable=True`` mirrors ``ListExtensions.StableShuffle``: sort by the
        card's model id and upgrade level first, then run the same Fisher-Yates
        swap loop as ``UnstableShuffle``.  War Paint, Whetstone and Fragrant
        Mushroom use the stable variant with the Niche RNG; Beautiful Bracelet
        uses the unstable variant.
        """
        player = self.run.player(player_index)
        candidates: list[CardInstance] = []
        for card in player.deck:
            meta = self.cards.get(card.id)
            if meta.max_upgrade_level <= 0:
                continue
            if card.upgrade_level >= meta.max_upgrade_level:
                continue
            if card_type is not None and meta.type != card_type:
                continue
            candidates.append(card)
        if stable:
            candidates.sort(
                key=lambda card: (
                    self.cards.get(card.id).short_id,
                    card.upgrade_level,
                )
            )
        for index in range(len(candidates) - 1, 0, -1):
            swap = rng.next_int(0, index + 1)
            candidates[index], candidates[swap] = (
                candidates[swap],
                candidates[index],
            )
        chosen = candidates[: max(0, int(count))]
        for card in chosen:
            self.upgrade_card(card)
        return chosen

    # -------------------------------------------------------------- potions
    def procure_potion(
        self, player_index: int, potion_id: str
    ) -> PotionProcurement:
        """PotionCmd.TryToProcure outside combat."""
        player = self.run.player(player_index)
        if not self.hooks.should_procure_potion(
            player_index, potion_id
        ):
            return PotionProcurement(False, "not_allowed")
        used_slots = {
            potion.slot_index
            for potion in player.potions
            if potion.slot_index is not None
        }
        slot = next(
            (
                index
                for index in range(player.max_potion_slots)
                if index not in used_slots
            ),
            None,
        )
        if slot is None:
            return PotionProcurement(False, "too_full")
        player.potions.append(
            PotionInstance(id=potion_id, slot_index=slot)
        )
        self.hooks.after_potion_procured(player_index)
        return PotionProcurement(True, slot_index=slot)

    # --------------------------------------------------------------- relics
    @property
    def pickups(self):
        """Interactive AfterObtained results, in acquisition order."""
        return self.hooks.pickups

    def obtain_relic(self, player_index: int, relic_id: str, *, action=None) -> RelicInstance:
        meta = self.hooks.relic_db.get(relic_id)
        if (
            "AfterObtained" in meta.overrides
            and not self.hooks.supports_after_obtained(meta.class_name)
        ):
            raise UnsupportedHookError(
                f"{meta.class_name}.AfterObtained is not implemented"
            )
        relic = self.register_relic(player_index, meta)
        self.hooks.after_obtained(player_index, relic, action=action)
        return relic

    def register_relic(self, player_index, meta) -> RelicInstance:
        """Record ownership and bag removal. The caller must execute the pickup effect."""
        player = self.run.player(player_index)
        relic = RelicInstance(
            id=meta.id,
            floor_added_to_deck=self.run.total_floor,
        )
        player.relics.append(relic)
        if not meta.is_stackable:
            _remove_relic_from_bag(player.relic_grab_bag, meta.id)
            _remove_relic_from_bag(
                self.run.shared_relic_grab_bag, meta.id
            )
        return relic
