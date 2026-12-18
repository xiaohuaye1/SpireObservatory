"""Stateful merchant purchases and The Courier restocking.

The one-shot :class:`sts2.shopengine.ShopInventoryBuilder` generates an
inventory.  This module wraps that initial ``ShopStock`` in a mutable session
that mirrors the game's ``MerchantEntry.OnTryPurchaseWrapper`` flow:

* check stock and gold;
* add the card / procure the potion / lose gold and obtain the relic / remove
  the selected card (the source order differs by entry type);
* restock the slot when ``ShouldRefillMerchantEntry`` is true, otherwise clear
  it;
* run ``AfterItemPurchased`` with the source's reported gold amount;
* rerun ``ModifyMerchantCardCreationResults`` on every still-stocked card.

The initial stock keeps raw prices alongside the displayed (price-hook
modified) price.  A session recomputes displayed prices from those raw values
on every snapshot, so acquiring Membership Card or The Courier during a shop
changes the remaining entries just as the game does.

Purchase methods take the slot index from the original inventory (0-4 colored,
0-1 colorless, 0-2 relic, 0-2 potion).  ``ShopSessionStock`` keeps fixed-length
tuples with ``None`` for sold slots so those indexes remain stable.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .cards import Card
from .hooks import UnsupportedHookError
from .rewards import CardOption, roll_shop_rarity
from .rng import f32
from .runops import (
    CardAddResult,
    PotionProcurement,
    RunOperations,
    card_instance_from_option,
)
from .runview import CardInstance, RelicInstance
from .shops import (
    ShopCardOffer,
    ShopCardRemovalOffer,
    ShopPotionOffer,
    ShopRelicOffer,
    ShopStock,
    _next_allowed_rarity,
    _roll_price,
    _upgrade_roll_is_consumed,
)

if TYPE_CHECKING:
    from .shopengine import ShopInventoryBuilder


@dataclass(frozen=True)
class PurchaseResult:
    success: bool
    reason: str | None = None
    gold_spent: int = 0
    after_item_purchased_gold: int = 0
    card: CardAddResult | None = None
    relic: RelicInstance | None = None
    potion: PotionProcurement | None = None
    removed_card: CardInstance | None = None


@dataclass(frozen=True)
class ShopSessionStock:
    """Fixed-slot view of a session's current inventory.

    ``None`` marks a sold slot.  Colored slots are 5 long, colorless 2, relics
    3 and potions 3.  The removal entry is kept even when used, matching the
    game inventory entry; its ``used`` flag makes it unavailable.
    """

    colored: tuple[ShopCardOffer | None, ...]
    colorless: tuple[ShopCardOffer | None, ...]
    on_sale_index: int
    relic_offers: tuple[ShopRelicOffer | None, ...]
    potion_offers: tuple[ShopPotionOffer | None, ...]
    card_removal: ShopCardRemovalOffer | None = None

    @property
    def all_offers(self) -> list[ShopCardOffer]:
        return [
            offer
            for offer in (*self.colored, *self.colorless)
            if offer is not None
        ]

    @property
    def all_entries(self) -> list[object]:
        entries: list[object] = [
            *self.all_offers,
            *(
                offer
                for offer in self.relic_offers
                if offer is not None
            ),
            *(
                offer
                for offer in self.potion_offers
                if offer is not None
            ),
        ]
        if self.card_removal is not None:
            entries.append(self.card_removal)
        return entries

    @property
    def available_entries(self) -> list[object]:
        entries: list[object] = [
            *self.all_offers,
            *(
                offer
                for offer in self.relic_offers
                if offer is not None
            ),
            *(
                offer
                for offer in self.potion_offers
                if offer is not None
            ),
        ]
        if (
            self.card_removal is not None
            and not self.card_removal.used
        ):
            entries.append(self.card_removal)
        return entries


@dataclass
class _CardSlot:
    card_type: str | None
    rarity: str | None
    colorless: bool
    on_sale: bool
    base_price: int
    option: CardOption | None


@dataclass
class _RelicSlot:
    relic: object
    base_price: int
    requested_rarity: str


@dataclass
class _PotionSlot:
    potion: object
    base_price: int


class ShopSession:
    def __init__(
        self,
        builder: "ShopInventoryBuilder",
        stock: ShopStock,
        player_index: int,
    ) -> None:
        self.builder = builder
        self.run = builder.run
        self.cards = builder.cards
        self.hooks = builder.hooks
        self.player_index = int(player_index)
        self.player = self.run.player(self.player_index)
        self.ops = RunOperations(
            self.run, cards=self.cards, hooks=self.hooks
        )
        self._on_sale_index = stock.on_sale_index
        self._colored: list[_CardSlot] = []
        self._colorless: list[_CardSlot] = []
        for offer in stock.colored:
            base = offer.base_price
            if base is None:
                raise ValueError(
                    "ShopSession needs a stock with base_price values"
                )
            self._colored.append(
                _CardSlot(
                    card_type=offer.card.type,
                    rarity=None,
                    colorless=False,
                    on_sale=offer.on_sale,
                    base_price=base,
                    option=CardOption(
                        offer.card,
                        offer.upgraded,
                        offer.enchantment,
                    ),
                )
            )
        for offer in stock.colorless:
            base = offer.base_price
            if base is None:
                raise ValueError(
                    "ShopSession needs a stock with base_price values"
                )
            self._colorless.append(
                _CardSlot(
                    card_type=None,
                    rarity=offer.card.rarity,
                    colorless=True,
                    on_sale=False,
                    base_price=base,
                    option=CardOption(
                        offer.card,
                        offer.upgraded,
                        offer.enchantment,
                    ),
                )
            )
        self._relics: list[_RelicSlot] = []
        for offer in stock.relic_offers:
            base = offer.base_price
            if base is None:
                raise ValueError(
                    "ShopSession needs a stock with base_price values"
                )
            self._relics.append(
                _RelicSlot(
                    offer.relic, base, offer.requested_rarity
                )
            )
        self._potions: list[_PotionSlot] = []
        for offer in stock.potion_offers:
            base = offer.base_price
            if base is None:
                raise ValueError(
                    "ShopSession needs a stock with base_price values"
                )
            self._potions.append(_PotionSlot(offer.potion, base))
        removal = stock.card_removal
        self._has_removal = removal is not None
        self._removal_used = bool(removal.used) if removal else True
        if removal is not None and removal.base_price is not None:
            self._removal_base = removal.base_price
        else:
            self._removal_base = self._removal_base_price()

    # --------------------------------------------------------------- prices
    def _final_price(self, base_price: int) -> int:
        return self.hooks.modify_merchant_price(
            self.player_index, base_price
        )

    def _removal_base_price(self) -> int:
        if self.run.ascension >= 6:
            base, increase = 100, 50
        else:
            base, increase = 75, 25
        return base + increase * self.player.card_shop_removals_used

    def _removal_offer(self) -> ShopCardRemovalOffer | None:
        if not self._has_removal:
            return None
        return ShopCardRemovalOffer(
            price=self._final_price(self._removal_base),
            used=self._removal_used,
            base_price=self._removal_base,
        )

    def _card_offer(self, slot: _CardSlot) -> ShopCardOffer | None:
        if slot.option is None:
            return None
        return ShopCardOffer(
            card=slot.option.card,
            price=self._final_price(slot.base_price),
            on_sale=slot.on_sale,
            colorless=slot.colorless,
            upgraded=slot.option.upgraded,
            enchantment=slot.option.enchantment,
            base_price=slot.base_price,
        )

    def _relic_offer(self, slot: _RelicSlot) -> ShopRelicOffer | None:
        if slot.relic is None:
            return None
        return ShopRelicOffer(
            relic=slot.relic,
            price=self._final_price(slot.base_price),
            requested_rarity=slot.requested_rarity,
            base_price=slot.base_price,
        )

    def _potion_offer(self, slot: _PotionSlot) -> ShopPotionOffer | None:
        if slot.potion is None:
            return None
        return ShopPotionOffer(
            potion=slot.potion,
            price=self._final_price(slot.base_price),
            base_price=slot.base_price,
        )

    @property
    def stock(self) -> ShopSessionStock:
        return ShopSessionStock(
            colored=tuple(self._card_offer(slot) for slot in self._colored),
            colorless=tuple(
                self._card_offer(slot) for slot in self._colorless
            ),
            on_sale_index=self._on_sale_index,
            relic_offers=tuple(
                self._relic_offer(slot) for slot in self._relics
            ),
            potion_offers=tuple(
                self._potion_offer(slot) for slot in self._potions
            ),
            card_removal=self._removal_offer(),
        )

    # ------------------------------------------------------------ inventory
    def _current_card_ids(self) -> set[str]:
        return {
            slot.option.card.class_name
            for slot in (*self._colored, *self._colorless)
            if slot.option is not None
        }

    def _restock_card(self, slot: _CardSlot) -> None:
        """MerchantCardEntry.Populate for one fixed slot.

        The inventory still contains the old card in this slot while Populate
        runs, so CardFactory's ``Except(second)`` excludes it as well as every
        other currently stocked card.  CharacterCards then appends its bonus
        pool after the base pool's exclusion.
        """
        player = self.player
        rewards = player.rewards_rng
        shops = player.shops_rng
        excluded = self._current_card_ids()
        if slot.colorless:
            base_pool = self.builder.colorless_card_pool(
                self.player_index
            )
            bonus_pool: list[Card] = []
        else:
            base_pool = self.builder.player_character_pool(
                self.player_index
            )
            bonus_pool = (
                self.builder.character_cards_bonus_pool(
                    self.player_index
                )
                or []
            )
        options = [
            card
            for card in base_pool
            if card.class_name not in excluded
        ]
        if not slot.colorless:
            options = [*options, *bonus_pool]
        options = [
            card for card in options if card.rarity != "Basic"
        ]

        if slot.colorless:
            rarity = slot.rarity
            candidates = [
                card for card in options if card.rarity == rarity
            ]
            if not candidates:
                raise RuntimeError(
                    "no colorless merchant card of rarity "
                    f"{rarity} after exclusions"
                )
        else:
            rolled = roll_shop_rarity(
                rewards,
                f32(player.card_rarity_offset),
                self.run.ascension,
            )
            available = {
                card.rarity
                for card in options
                if card.type == slot.card_type
            }
            rarity = _next_allowed_rarity(rolled, available)
            if rarity is None:
                raise RuntimeError(
                    "no allowed merchant rarity for type "
                    f"{slot.card_type}"
                )
            candidates = [
                card
                for card in options
                if card.rarity == rarity
                and card.type == slot.card_type
            ]
            if not candidates:
                raise RuntimeError(
                    "no merchant cards for type "
                    f"{slot.card_type} and rarity {rarity}"
                )
        card = candidates[shops.next_int(0, len(candidates))]
        _upgrade_roll_is_consumed(rewards)
        option = CardOption(card, False, None)
        option = self.hooks.modify_merchant_card_creation_results(
            self.player_index, [option]
        )[0]
        slot.option = option
        slot.base_price = _roll_price(
            shops, option.card, colorless=slot.colorless
        )
        slot.on_sale = False

    def _restock_relic(self, slot: _RelicSlot) -> None:
        blacklist = {
            current.relic.id
            for current in self._relics
            if current.relic is not None
        }
        rarity = self.builder.relic_factory.roll_rarity(
            self.player_index
        )
        relic = self.builder.relic_factory.pull_next_relic_from_back(
            self.player_index,
            rarity=rarity,
            filter_fn=lambda value: (
                value.id not in blacklist
                and value.is_allowed_in_shops
            ),
        )
        slot.relic = relic
        slot.requested_rarity = rarity
        slot.base_price = self.builder.relic_price_base(
            self.player.shops_rng, relic
        )

    def _restock_potion(self, slot: _PotionSlot) -> None:
        potion = self.builder.potion_factory.create_random_potions_out_of_combat(
            self.player_index,
            1,
            rng=self.player.shops_rng,
        )[0]
        slot.potion = potion
        slot.base_price = self.builder.potion_price_base(
            self.player.shops_rng, potion
        )

    def _after_purchase(self, reported_gold: int) -> None:
        self.hooks.after_item_purchased(
            self.player_index, reported_gold
        )
        self._update_card_entries()

    def _update_card_entries(self) -> None:
        for slot in (*self._colored, *self._colorless):
            if slot.option is None:
                continue
            slot.option = self.hooks.modify_merchant_card_creation_results(
                self.player_index, [slot.option]
            )[0]

    # ------------------------------------------------------------- purchases
    def _slot_at(self, slots: list, index: int):
        if index < 0 or index >= len(slots):
            return None
        return slots[index]

    def _purchase_card(self, slots: list[_CardSlot], index: int) -> PurchaseResult:
        slot = self._slot_at(slots, index)
        if slot is None or slot.option is None:
            return PurchaseResult(False, "out_of_stock")
        checked_price = self._final_price(slot.base_price)
        if checked_price > self.player.gold:
            return PurchaseResult(False, "not_enough_gold")

        add_result = self.ops.add_card_to_deck(
            self.player_index,
            card_instance_from_option(slot.option),
        )
        # MerchantCardEntry.OnTryPurchase evaluates base.Cost again after the
        # card add, when losing gold and when returning goldSpent.
        gold_spent = self._final_price(slot.base_price)
        self.ops.lose_gold(self.player_index, gold_spent)
        reported_gold = self._final_price(slot.base_price)

        if self.hooks.should_refill_merchant_entry(self.player_index):
            self._restock_card(slot)
        else:
            slot.option = None
            slot.on_sale = False
        self._after_purchase(reported_gold)
        return PurchaseResult(
            True,
            gold_spent=gold_spent,
            after_item_purchased_gold=reported_gold,
            card=add_result,
        )

    def purchase_colored(self, index: int) -> PurchaseResult:
        return self._purchase_card(self._colored, index)

    def purchase_colorless(self, index: int) -> PurchaseResult:
        return self._purchase_card(self._colorless, index)

    def purchase_relic(self, index: int, *, action=None) -> PurchaseResult:
        slot = self._slot_at(self._relics, index)
        if slot is None or slot.relic is None:
            return PurchaseResult(False, "out_of_stock")
        meta = self.hooks.relic_db.get(slot.relic.id)
        if (
            "AfterObtained" in meta.overrides
            and not self.hooks.supports_after_obtained(
                meta.class_name
            )
        ):
            raise UnsupportedHookError(
                f"{meta.class_name}.AfterObtained is not implemented"
            )
        checked_price = self._final_price(slot.base_price)
        if checked_price > self.player.gold:
            return PurchaseResult(False, "not_enough_gold")

        # Relic purchases lose gold before RelicCmd.Obtain.  The source then
        # returns base.Cost *after* the relic was obtained to the
        # AfterItemPurchased hook, which can differ for Membership Card/The
        # Courier.
        gold_spent = checked_price
        self.ops.lose_gold(self.player_index, gold_spent)
        relic = self.ops.obtain_relic(
            self.player_index, slot.relic.id, action=action
        )
        reported_gold = self._final_price(slot.base_price)
        if self.hooks.should_refill_merchant_entry(self.player_index):
            self._restock_relic(slot)
        else:
            slot.relic = None
        self._after_purchase(reported_gold)
        return PurchaseResult(
            True,
            gold_spent=gold_spent,
            after_item_purchased_gold=reported_gold,
            relic=relic,
        )

    def purchase_potion(self, index: int) -> PurchaseResult:
        slot = self._slot_at(self._potions, index)
        if slot is None or slot.potion is None:
            return PurchaseResult(False, "out_of_stock")
        checked_price = self._final_price(slot.base_price)
        if checked_price > self.player.gold:
            return PurchaseResult(False, "not_enough_gold")

        procurement = self.ops.procure_potion(
            self.player_index, slot.potion.id
        )
        if not procurement.success:
            return PurchaseResult(
                False,
                "potion_"
                + (procurement.failure_reason or "failed"),
                potion=procurement,
            )
        gold_spent = self._final_price(slot.base_price)
        self.ops.lose_gold(self.player_index, gold_spent)
        reported_gold = self._final_price(slot.base_price)
        if self.hooks.should_refill_merchant_entry(self.player_index):
            self._restock_potion(slot)
        else:
            slot.potion = None
        self._after_purchase(reported_gold)
        return PurchaseResult(
            True,
            gold_spent=gold_spent,
            after_item_purchased_gold=reported_gold,
            potion=procurement,
        )

    def purchase_card_removal(
        self, card: CardInstance | None
    ) -> PurchaseResult:
        if not self._has_removal:
            return PurchaseResult(False, "out_of_stock")
        gold_to_spend = self._final_price(self._removal_base)
        if gold_to_spend > self.player.gold:
            return PurchaseResult(False, "not_enough_gold")
        if self._removal_used:
            return PurchaseResult(False, "removal_used")
        if card is None:
            return PurchaseResult(False, "removal_canceled")
        if not any(
            candidate is card for candidate in self.player.deck
        ):
            return PurchaseResult(False, "card_not_in_deck")
        meta = self.cards.get(card.id)
        if not meta.is_removable_at(card.upgrade_level):
            return PurchaseResult(False, "card_not_removable")
        if meta.class_name == "SpoilsMap":
            raise UnsupportedHookError(
                "SpoilsMap.BeforeCardRemoved needs current-map quest state"
            )

        self.ops.lose_gold(self.player_index, gold_to_spend)
        self.ops.remove_card_from_deck(self.player_index, card)
        self.player.extra_fields["card_shop_removals_used"] = (
            self.player.card_shop_removals_used + 1
        )
        self._removal_used = True
        self._after_purchase(gold_to_spend)
        return PurchaseResult(
            True,
            gold_spent=gold_to_spend,
            after_item_purchased_gold=gold_to_spend,
            removed_card=card,
        )
