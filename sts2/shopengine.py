"""Full normal-merchant inventory generation.

Order mirrors ``MerchantInventory.CreateForNormalMerchant``:

1. five colored cards, then two colorless cards;
2. three relic entries (two Rewards-rarity rolls, then a Shop-rarity slot);
3. three potions generated with the Shops RNG, then priced;
4. the card-removal entry.

Card stock comes from :func:`sts2.shops.generate_shop_card_stock`; relic and
potion identities come from the saved grab bag and potion pools.
:meth:`ShopInventoryBuilder.generate_session` wraps this initial stock in the
stateful purchase/restocking session from :mod:`sts2.shop_session`.
"""
from __future__ import annotations

from .cards import CardDatabase
from .hooks import HookEngine
from .pools import CardPools
from .potionfactory import PotionFactory
from .potions import PotionDatabase, PotionDefinition
from .relicfactory import RelicFactory
from .relics import RelicDatabase, RelicDefinition
from .rng import f32
from .runview import RunView
from .shops import (
    ShopCardRemovalOffer,
    ShopPotionOffer,
    ShopRelicOffer,
    ShopStock,
    generate_shop_card_stock,
    round_price,
)

POTION_BASE_MERCHANT_COST = {
    "Common": 50,
    "Uncommon": 75,
    "Rare": 100,
}


class ShopInventoryBuilder:
    def __init__(
        self,
        run: RunView,
        cards: CardDatabase,
        *,
        pools: CardPools | None = None,
        relic_db: RelicDatabase | None = None,
        potion_db: PotionDatabase | None = None,
        hooks: HookEngine | None = None,
    ) -> None:
        self.run = run
        self.cards = cards
        self.pools = pools or CardPools()
        self.relic_db = relic_db or RelicDatabase.load()
        self.potion_db = potion_db or PotionDatabase.load()
        self.hooks = hooks or HookEngine(run)
        self.relic_factory = RelicFactory(run, self.relic_db)
        self.potion_factory = PotionFactory(run, self.potion_db)

    def _price(self, player_index: int, price: int) -> int:
        return self.hooks.modify_merchant_price(player_index, price)

    def _relic_price(
        self,
        player_index: int,
        shops_rng,
        relic: RelicDefinition,
    ) -> int:
        return self._price(
            player_index, self.relic_price_base(shops_rng, relic)
        )

    @staticmethod
    def relic_price_base(shops_rng, relic: RelicDefinition) -> int:
        factor = shops_rng.next_float_range(0.85, 1.15)
        return round_price(
            f32(relic.merchant_cost) * factor
        )

    def _potion_price(
        self,
        player_index: int,
        shops_rng,
        potion: PotionDefinition,
    ) -> int:
        return self._price(
            player_index, self.potion_price_base(shops_rng, potion)
        )

    @staticmethod
    def potion_price_base(shops_rng, potion: PotionDefinition) -> int:
        base = POTION_BASE_MERCHANT_COST.get(potion.rarity, 50)
        factor = shops_rng.next_float_range(0.95, 1.05)
        return round_price(f32(base) * factor)

    def _mode(self) -> str:
        return "multiplayer" if self.run.is_multiplayer else "singleplayer"

    def player_character_pool(self, player_index: int) -> list:
        player = self.run.player(player_index)
        if player.character is None:
            raise ValueError(
                f"player {player_index} has no character card pool"
            )
        return self.pools.character(
            player.character,
            self.cards,
            unlocked_epochs=player.unlocked_epochs,
            mode=self._mode(),
        )

    def colorless_card_pool(self, player_index: int) -> list:
        player = self.run.player(player_index)
        return self.pools.auxiliary(
            "Colorless",
            self.cards,
            unlocked_epochs=player.unlocked_epochs,
            mode=self._mode(),
        )

    def character_cards_bonus_pool(
        self, player_index: int
    ) -> list | None:
        """CharacterCards' ModifyMerchantCardPool append, or None.

        The game applies the modifier once for each CharacterCards
        modifier.  Once the earlier pool has appended unlocked cards from a
        different character, a later CharacterCards modifier sees a mixed
        pool and stops applying.  Pools for the player's own character keep
        the listener eligible.
        """
        names = self.hooks.character_cards_pool_names()
        if not names:
            return None
        player = self.run.player(player_index)
        bonus: list = []
        for name in names:
            pool_cards = self.pools.character(
                name,
                self.cards,
                unlocked_epochs=player.unlocked_epochs,
                mode=self._mode(),
            )
            bonus.extend(pool_cards)
            if name != player.character and pool_cards:
                break
        return bonus

    def generate(self, player_index: int) -> ShopStock:
        player = self.run.player(player_index)
        if player.character is None:
            raise ValueError(
                f"player {player_index} has no character card pool"
            )
        self.run.current_room_type = "shop"
        removal_allowed = self.hooks.should_allow_merchant_card_removal(
            player_index
        )
        bonus_character_pool = self.character_cards_bonus_pool(
            player_index
        )
        character_pool = self.player_character_pool(player_index)
        colorless_pool = self.colorless_card_pool(player_index)
        card_stock = generate_shop_card_stock(
            player.rewards_rng,
            player.shops_rng,
            character_pool,
            colorless_pool,
            card_rarity_offset=player.card_rarity_offset,
            ascension=self.run.ascension,
            hooks=self.hooks,
            player_index=player_index,
            bonus_character_pool=bonus_character_pool,
        )

        # PopulateRelicEntries rolls both Rewards-rarity values before
        # constructing any MerchantRelicEntry.
        rarities = [
            self.relic_factory.roll_rarity(player_index),
            self.relic_factory.roll_rarity(player_index),
            "Shop",
        ]
        relic_offers: list[ShopRelicOffer] = []
        for rarity in rarities:
            relic = self.relic_factory.pull_next_relic_from_back(
                player_index,
                rarity=rarity,
                filter_fn=lambda value: value.is_allowed_in_shops,
            )
            base_price = self.relic_price_base(
                player.shops_rng, relic
            )
            price = self._price(
                player_index, base_price
            )
            relic_offers.append(
                ShopRelicOffer(
                    relic=relic,
                    price=price,
                    requested_rarity=rarity,
                    base_price=base_price,
                )
            )

        # CreateRandomPotionsOutOfCombat(3, Shops) completes all three potion
        # identities before the three MerchantPotionEntry price draws.
        potions = self.potion_factory.create_random_potions_out_of_combat(
            player_index, 3, rng=player.shops_rng
        )
        potion_offers: list[ShopPotionOffer] = []
        for potion in potions:
            base_price = self.potion_price_base(
                player.shops_rng, potion
            )
            potion_offers.append(
                ShopPotionOffer(
                    potion=potion,
                    price=self._price(player_index, base_price),
                    base_price=base_price,
                )
            )

        used_count = player.card_shop_removals_used
        if self.run.ascension >= 6:
            base_cost, price_increase = 100, 50
        else:
            base_cost, price_increase = 75, 25
        removal_base = base_cost + price_increase * used_count
        removal_price = self._price(player_index, removal_base)
        return ShopStock(
            colored=card_stock.colored,
            colorless=card_stock.colorless,
            on_sale_index=card_stock.on_sale_index,
            relic_offers=relic_offers,
            potion_offers=potion_offers,
            card_removal=ShopCardRemovalOffer(
                price=removal_price,
                used=not removal_allowed,
                base_price=removal_base,
            ),
        )

    def generate_session(self, player_index: int) -> "ShopSession":
        """Generate stock and return a mutable purchase session."""
        from .shop_session import ShopSession

        return ShopSession(
            self, self.generate(player_index), player_index
        )
