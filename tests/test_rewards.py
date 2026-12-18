from __future__ import annotations

import unittest

from sts2.rewards import (
    card_rarity_odds,
    combat_gold_range,
    rarity_growth,
    roll_encounter_rarity,
    roll_encounter_rarity_without_changing_future,
    roll_potion_drop,
    simulate_combat_reward,
    treasure_gold,
    upgrade_odds_scale,
)
from sts2.rng import f32

from tests.helpers import load_fixture


class FixedRoll:
    def __init__(self, value: float) -> None:
        self.value = value

    def next_float(self, maximum: float = 1.0) -> float:
        del maximum
        return self.value


class RewardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.db, self.pools = load_fixture()
        self.player = self.save.player(0)
        self.pool = self.pools.for_player(self.player, self.save, self.db)

    def test_a10_rarity_odds(self) -> None:
        for got, expected in zip(
            card_rarity_odds("monster", 10), (0.615, 0.37, 0.0149)
        ):
            self.assertAlmostEqual(got, expected, places=6)
        for got, expected in zip(
            card_rarity_odds("elite", 10), (0.549, 0.4, 0.05)
        ):
            self.assertAlmostEqual(got, expected, places=6)
        for got, expected in zip(
            card_rarity_odds("shop", 10), (0.585, 0.37, 0.045)
        ):
            self.assertAlmostEqual(got, expected, places=6)
        self.assertEqual(upgrade_odds_scale(10), 0.125)
        self.assertEqual(upgrade_odds_scale(0), 0.25)

    def test_next_fight_from_saved_state(self) -> None:
        rng = self.player.rewards_rng
        result = simulate_combat_reward(
            rng,
            self.pool,
            "monster",
            self.player.card_rarity_offset,
            self.player.potion_reward_odds,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
        )
        self.assertFalse(result.potion_drop)
        self.assertEqual(
            [(o.card.class_name, o.upgraded) for o in result.cards],
            [("Veilpiercer", False), ("Underworld", False), ("GraveWarden", False)],
        )
        self.assertEqual(rng.counter, 115)
        self.assertAlmostEqual(result.rarity_offset, -0.03500000387430191, places=6)

    def test_base_gold_ranges(self) -> None:
        self.assertEqual(combat_gold_range("monster", 10), (7, 15))
        self.assertEqual(combat_gold_range("elite", 10), (26, 33))
        self.assertEqual(combat_gold_range("boss", 10), (75, 75))
        self.assertEqual(combat_gold_range("monster", 2), (10, 20))
        self.assertEqual(combat_gold_range("elite", 2), (35, 45))

    def test_treasure_gold_uses_one_draw(self) -> None:
        rng = self.player.rewards_rng
        before = rng.counter
        value = treasure_gold(rng, 10)
        self.assertTrue(31 <= value <= 39)
        self.assertEqual(rng.counter - before, 1)

    def test_rarity_growth_ascension(self) -> None:
        self.assertEqual(rarity_growth(6), f32(0.01))
        self.assertEqual(rarity_growth(7), f32(0.005))
        for ascension, expected in ((6, f32(-0.04)), (7, f32(-0.045))):
            rare, offset = roll_encounter_rarity(
                FixedRoll(0.99),
                "monster",
                f32(-0.05),
                ascension,
            )
            self.assertEqual(rare, "Common")
            self.assertEqual(offset, expected)

    def test_roll_with_base_odds_ignores_offset(self) -> None:
        # At A0 monster base rare odds are 0.03.  With the current offset 0.2
        # roll 0.1 is Rare; RollWithBaseOdds must ignore the offset -> Uncommon.
        rarity, offset = roll_encounter_rarity(
            FixedRoll(0.1),
            "monster",
            0.2,
            ascension=0,
            modify_future=False,
        )
        self.assertEqual(rarity, "Uncommon")
        self.assertEqual(offset, f32(0.2))
        # The separate RollWithoutChangingFutureOdds method still uses it.
        self.assertEqual(
            roll_encounter_rarity_without_changing_future(
                FixedRoll(0.1), "monster", 0.2, 0
            ),
            "Rare",
        )

    def test_potion_step_is_float32(self) -> None:
        drop, new_odds = roll_potion_drop(FixedRoll(0.0), 0.1, "monster")
        self.assertTrue(drop)
        # 0.1f - 0.1f is exactly zero; subtracting double 0.1 first and casting
        # afterwards leaves ~1.49e-09.
        self.assertEqual(new_odds, 0.0)
        miss, new_odds = roll_potion_drop(FixedRoll(0.999), 0.1, "monster")
        self.assertFalse(miss)
        self.assertEqual(new_odds, f32(f32(0.1) + f32(0.1)))


if __name__ == "__main__":
    unittest.main()
