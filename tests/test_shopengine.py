from __future__ import annotations

import unittest
from decimal import Decimal

from sts2.potionfactory import PotionFactory
from sts2.potions import PotionDatabase
from sts2.hooks import HookContextError, HookEngine
from sts2.relicfactory import RelicFactory
from sts2.relics import RelicDatabase
from sts2.runview import RelicInstance, RunView
from sts2.shopengine import ShopInventoryBuilder
from sts2.shops import generate_shop_card_stock

from tests.helpers import load_fixture


class ShopInventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.potion_db = PotionDatabase.load()
        self.relic_db = RelicDatabase.load()

    def _fresh(self) -> RunView:
        return RunView.from_save(self.save)

    def _builder(self, run: RunView) -> ShopInventoryBuilder:
        return ShopInventoryBuilder(
            run,
            self.cards,
            pools=self.pools,
            relic_db=self.relic_db,
            potion_db=self.potion_db,
        )

    def test_full_shop_matches_card_stock_and_consumes_14_28(self) -> None:
        run = self._fresh()
        player = run.player(0)
        rewards_before = player.rewards_rng.counter
        shops_before = player.shops_rng.counter
        bag_before = sum(
            len(ids)
            for ids in player.relic_grab_bag["relic_id_lists"].values()
        )

        # Card-only generation from the same saved RNG state.
        raw_player = self.save.player(0)
        raw_stock = generate_shop_card_stock(
            raw_player.rewards_rng,
            raw_player.shops_rng,
            self.pools.for_player(
                raw_player, self.save, self.cards
            ),
            self.pools.colorless_for_player(
                raw_player, self.save, self.cards
            ),
            card_rarity_offset=raw_player.card_rarity_offset,
            ascension=self.save.ascension,
        )

        stock = self._builder(run).generate(0)
        self.assertEqual(
            player.rewards_rng.counter - rewards_before, 14
        )
        self.assertEqual(player.shops_rng.counter - shops_before, 28)
        self.assertEqual(
            [
                (o.card.id, o.price, o.on_sale)
                for o in stock.all_offers
            ],
            [
                (o.card.id, o.price, o.on_sale)
                for o in raw_stock.all_offers
            ],
        )
        self.assertEqual(len(stock.all_entries), 14)
        self.assertEqual(len(stock.relic_offers), 3)
        self.assertEqual(len(stock.potion_offers), 3)
        self.assertEqual(stock.relic_offers[-1].requested_rarity, "Shop")
        self.assertTrue(
            all(
                offer.relic.is_allowed_in_shops
                for offer in stock.relic_offers
            )
        )
        self.assertTrue(
            all(
                offer.potion.id in
                {
                    potion.id
                    for potion in PotionFactory(
                        run, self.potion_db
                    ).options_for(0)
                }
                for offer in stock.potion_offers
            )
        )
        self.assertEqual(
            len({offer.potion.id for offer in stock.potion_offers}), 3
        )
        bag_after = sum(
            len(ids)
            for ids in player.relic_grab_bag["relic_id_lists"].values()
        )
        self.assertEqual(bag_after, bag_before - 3)

    def test_membership_and_courier_prices(self) -> None:
        base_run = self._fresh()
        base_stock = self._builder(base_run).generate(0)
        base_rewards = base_run.player(0).rewards_rng.counter
        base_shops = base_run.player(0).shops_rng.counter

        run = self._fresh()
        run.player(0).relics.extend(
            [
                RelicInstance("RELIC.MEMBERSHIP_CARD"),
                RelicInstance("RELIC.THE_COURIER"),
            ]
        )
        stock = self._builder(run).generate(0)
        self.assertEqual(run.player(0).rewards_rng.counter, base_rewards)
        self.assertEqual(run.player(0).shops_rng.counter, base_shops)

        def discounted(price: int) -> int:
            return int(
                Decimal(price) * Decimal("0.5") * Decimal("0.8")
            )

        for offer, base in zip(stock.all_offers, base_stock.all_offers):
            self.assertEqual(offer.card.id, base.card.id)
            self.assertEqual(offer.price, discounted(base.price))
        for offer, base in zip(
            stock.relic_offers, base_stock.relic_offers
        ):
            self.assertEqual(offer.relic.id, base.relic.id)
            self.assertEqual(offer.price, discounted(base.price))
        for offer, base in zip(
            stock.potion_offers, base_stock.potion_offers
        ):
            self.assertEqual(offer.potion.id, base.potion.id)
            self.assertEqual(offer.price, discounted(base.price))
        self.assertEqual(stock.card_removal.used, base_stock.card_removal.used)
        self.assertEqual(
            stock.card_removal.price,
            discounted(base_stock.card_removal.price),
        )

    def test_relic_rarity_rolls_follow_card_stock(self) -> None:
        helper = self._fresh()
        helper_player = helper.player(0)
        generate_shop_card_stock(
            helper_player.rewards_rng,
            helper_player.shops_rng,
            self.pools.character(
                helper_player.character,
                self.cards,
                unlocked_epochs=helper_player.unlocked_epochs,
                mode="multiplayer",
            ),
            self.pools.auxiliary(
                "Colorless",
                self.cards,
                unlocked_epochs=helper_player.unlocked_epochs,
                mode="multiplayer",
            ),
            card_rarity_offset=helper_player.card_rarity_offset,
            ascension=helper.ascension,
        )
        relic_factory = RelicFactory(helper, self.relic_db)
        expected = [
            relic_factory.roll_rarity(0),
            relic_factory.roll_rarity(0),
            "Shop",
        ]
        run = self._fresh()
        stock = self._builder(run).generate(0)
        self.assertEqual(
            [offer.requested_rarity for offer in stock.relic_offers],
            expected,
        )

    def test_card_removal_price_and_hoarder(self) -> None:
        run = self._fresh()
        stock = self._builder(run).generate(0)
        expected = 100 + 50 * run.player(
            0
        ).card_shop_removals_used
        if run.ascension < 6:
            expected = 75 + 25 * run.player(
                0
            ).card_shop_removals_used
        self.assertEqual(stock.card_removal.price, expected)
        self.assertFalse(stock.card_removal.used)

        low = self._fresh()
        low.ascension = 5
        low.player(0).extra_fields["card_shop_removals_used"] = 2
        stock = self._builder(low).generate(0)
        self.assertEqual(stock.card_removal.price, 75 + 25 * 2)

        hoarder = self._fresh()
        hoarder.modifiers = ["MODIFIER.HOARDER"]
        stock = self._builder(hoarder).generate(0)
        self.assertTrue(stock.card_removal.used)

    def test_character_cards_missing_property_fails_before_rng(self) -> None:
        run = self._fresh()
        run.modifiers = ["MODIFIER.CHARACTER_CARDS"]
        before_rewards = run.player(0).rewards_rng.counter
        before_shops = run.player(0).shops_rng.counter

        with self.assertRaises(HookContextError):
            self._builder(run).generate(0)
        self.assertEqual(
            run.player(0).rewards_rng.counter, before_rewards
        )
        self.assertEqual(run.player(0).shops_rng.counter, before_shops)

    def test_character_cards_shop_generation(self) -> None:
        run = self._fresh()
        run.add_modifier(
            "MODIFIER.CHARACTER_CARDS",
            {"CharacterModel": "CHARACTER.SILENT"},
        )
        before_rewards = run.player(0).rewards_rng.counter
        before_shops = run.player(0).shops_rng.counter
        stock = self._builder(run).generate(0)
        self.assertEqual(
            run.player(0).rewards_rng.counter - before_rewards, 14
        )
        self.assertEqual(
            run.player(0).shops_rng.counter - before_shops, 28
        )
        self.assertEqual(len(stock.all_offers), 7)

    def test_character_cards_bonus_pool_is_used_for_merchant(self) -> None:
        def pick(card_type: str, rarity: str) -> object:
            return next(
                card
                for card in self.cards.cards
                if card.type == card_type
                and card.rarity == rarity
                and card.is_allowed_in("multiplayer")
            )

        base = [
            pick("Skill", "Common"),
            pick("Skill", "Uncommon"),
            pick("Skill", "Rare"),
            pick("Power", "Uncommon"),
            pick("Power", "Rare"),
        ]
        bonus = [
            pick("Attack", "Common"),
            pick("Attack", "Uncommon"),
            pick("Attack", "Rare"),
        ]
        run = self._fresh()
        run.add_modifier(
            "MODIFIER.CHARACTER_CARDS",
            {"CharacterModel": "CHARACTER.SILENT"},
        )
        rewards = run.player(0).rewards_rng
        shops = run.player(0).shops_rng
        before_rewards = rewards.counter
        before_shops = shops.counter
        stock = generate_shop_card_stock(
            rewards,
            shops,
            base,
            self.pools.colorless_for_player(
                self.save.player(0), self.save, self.cards
            ),
            card_rarity_offset=run.player(0).card_rarity_offset,
            ascension=run.ascension,
            hooks=HookEngine(run),
            player_index=0,
            bonus_character_pool=bonus,
        )
        self.assertEqual(rewards.counter - before_rewards, 12)
        self.assertEqual(shops.counter - before_shops, 16)
        bonus_ids = {card.id for card in bonus}
        self.assertIn(stock.colored[0].card.id, bonus_ids)
        self.assertIn(stock.colored[1].card.id, bonus_ids)


if __name__ == "__main__":
    unittest.main()
