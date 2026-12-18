from __future__ import annotations

import copy
import unittest
from decimal import Decimal

from sts2.hooks import HookEngine, UnsupportedHookError
from sts2.runview import RelicInstance, RunView
from sts2.shops import generate_shop_card_stock

from tests.helpers import load_fixture


class ShopHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.run = RunView.from_save(self.save)
        self.player = self.save.player(0)
        self.character_pool = self.pools.for_player(
            self.player, self.save, self.cards
        )
        self.colorless_pool = self.pools.colorless_for_player(
            self.player, self.save, self.cards
        )

    def _stock(self, run: RunView):
        player = run.player(0)
        rewards = player.rewards_rng
        shops = player.shops_rng
        hooks = HookEngine(run)
        stock = generate_shop_card_stock(
            rewards,
            shops,
            self.character_pool,
            self.colorless_pool,
            card_rarity_offset=player.card_rarity_offset,
            ascension=self.save.ascension,
            hooks=hooks,
            player_index=0,
        )
        return stock, rewards, shops

    def _base_stock(self):
        rewards = self.player.rewards_rng
        shops = self.player.shops_rng
        stock = generate_shop_card_stock(
            rewards,
            shops,
            self.character_pool,
            self.colorless_pool,
            card_rarity_offset=self.player.card_rarity_offset,
            ascension=self.save.ascension,
        )
        return stock, rewards, shops

    def test_shop_hooks_change_cards_and_prices_not_rng(self) -> None:
        base_stock, base_rewards, base_shops = self._base_stock()
        run = copy.deepcopy(self.run)
        run.current_room_type = "shop"
        for relic in (
            ("RELIC.FROZEN_EGG", {}),
            ("RELIC.MOLTEN_EGG", {}),
            ("RELIC.TOXIC_EGG", {}),
            ("RELIC.FRESNEL_LENS", {}),
            ("RELIC.MEMBERSHIP_CARD", {}),
            ("RELIC.THE_COURIER", {}),
        ):
            run.player(0).relics.append(RelicInstance(*relic))
        stock, rewards, shops = self._stock(run)
        self.assertEqual(rewards.counter, base_rewards.counter)
        self.assertEqual(shops.counter, base_shops.counter)
        self.assertEqual(
            [o.card.class_name for o in stock.all_offers],
            [o.card.class_name for o in base_stock.all_offers],
        )
        for offer, base in zip(stock.all_offers, base_stock.all_offers):
            expected_upgrade = (
                offer.card.upgradable
                and offer.card.type in ("Attack", "Skill", "Power")
            )
            self.assertEqual(offer.upgraded, expected_upgrade)
            expected_nimble = offer.card.gains_block_at(
                1 if offer.upgraded else 0
            )
            self.assertEqual(
                offer.enchantment,
                ("ENCHANTMENT.NIMBLE", 2) if expected_nimble else None,
            )
            # Membership Card then The Courier, applied to the final
            # post-sale base cost.
            self.assertEqual(
                offer.price,
                int(Decimal(base.price) * Decimal("0.5") * Decimal("0.8")),
            )
        # Without Membership Card only The Courier's 20% discount applies.
        run2 = copy.deepcopy(self.run)
        run2.current_room_type = "shop"
        for relic in (
            ("RELIC.FROZEN_EGG", {}),
            ("RELIC.MOLTEN_EGG", {}),
            ("RELIC.TOXIC_EGG", {}),
            ("RELIC.FRESNEL_LENS", {}),
            ("RELIC.THE_COURIER", {}),
        ):
            run2.player(0).relics.append(RelicInstance(*relic))
        remote_stock, _, _ = self._stock(run2)
        for offer, base in zip(remote_stock.all_offers, base_stock.all_offers):
            self.assertEqual(
                offer.price,
                int(Decimal(base.price) * Decimal("0.8")),
            )

    def test_character_cards_modifier_rejected_before_rng_use(self) -> None:
        run = copy.deepcopy(self.run)
        run.current_room_type = "shop"
        run.add_modifier(
            "MODIFIER.CHARACTER_CARDS",
            {"CharacterModel": "CHARACTER.SILENT"},
        )
        rewards = run.player(0).rewards_rng
        shops = run.player(0).shops_rng
        with self.assertRaises(UnsupportedHookError):
            generate_shop_card_stock(
                rewards,
                shops,
                self.character_pool,
                self.colorless_pool,
                card_rarity_offset=run.player(0).card_rarity_offset,
                ascension=self.save.ascension,
                hooks=HookEngine(run),
                player_index=0,
            )
        self.assertEqual(rewards.counter, self.player.rewards_rng.counter)
        self.assertEqual(shops.counter, self.player.shops_rng.counter)


if __name__ == "__main__":
    unittest.main()
