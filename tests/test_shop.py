from __future__ import annotations

import unittest

from sts2.rewards import simulate_combat_reward
from sts2.shops import generate_shop_card_stock

from tests.helpers import load_fixture


class ShopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.db, self.pools = load_fixture()
        self.player = self.save.player(0)
        self.pool = self.pools.for_player(self.player, self.save, self.db)

    def test_first_shop_after_one_monster(self) -> None:
        rewards = self.player.rewards_rng
        fight = simulate_combat_reward(
            rewards,
            self.pool,
            "monster",
            self.player.card_rarity_offset,
            self.player.potion_reward_odds,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
        )
        shops = self.player.shops_rng
        stock = generate_shop_card_stock(
            rewards,
            shops,
            self.pool,
            self.pools.colorless_for_player(self.player, self.save, self.db),
            card_rarity_offset=fight.rarity_offset,
            ascension=self.save.ascension,
        )
        self.assertEqual(stock.on_sale_index, 4)
        self.assertEqual(
            [(o.card.class_name, o.price, o.on_sale) for o in stock.colored],
            [
                ("PullFromBelow", 73, False),
                ("SicEm", 78, False),
                ("Wisp", 51, False),
                ("Afterlife", 51, False),
                ("Haunt", 38, True),
            ],
        )
        self.assertEqual(
            [(o.card.class_name, o.price) for o in stock.colorless],
            [("TagTeam", 87), ("Alchemize", 174)],
        )
        self.assertEqual(rewards.counter, 127)
        self.assertEqual(shops.counter, 44)


if __name__ == "__main__":
    unittest.main()
