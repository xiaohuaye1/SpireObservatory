from __future__ import annotations

import copy
import unittest

from sts2.potionfactory import PotionFactory
from sts2.potions import PotionDatabase
from sts2.relicfactory import RelicFactory
from sts2.relics import RelicDatabase
from sts2.runview import RunView
from sts2.rng import f32

from tests.helpers import load_fixture


class FloatRng:
    def __init__(self, value: float) -> None:
        self.value = value
        self.calls = 0

    def next_float(self, maximum: float = 1.0) -> float:
        self.calls += 1
        return self.value

    def next_float_range(self, minimum: float, maximum: float) -> float:
        self.calls += 1
        return self.value


class PotionRng(FloatRng):
    def __init__(self, value: float, index: int = 0) -> None:
        super().__init__(value)
        self.index = index

    def next_int(self, minimum: int, maximum: int) -> int:
        self.assert_valid = minimum < maximum
        return minimum + self.index


class PotionFactoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.run = RunView.from_save(self.save)
        self.db = PotionDatabase.load()
        self.factory = PotionFactory(self.run, self.db)

    def test_potion_database_pools(self) -> None:
        self.assertEqual(len(self.db), 65)
        self.assertEqual(
            self.db.get("FAIRY_IN_A_BOTTLE").rarity, "Rare"
        )
        self.assertIn(
            "POTION.ATTACK_POTION",
            self.db.shared_pool["potions"],
        )
        self.assertEqual(
            self.db.character_pools["Necrobinder"]["unlock_epoch"],
            "NECROBINDER4_EPOCH",
        )
        options = self.db.options_for(
            "Necrobinder",
            self.run.player(0).unlocked_epochs,
        )
        self.assertEqual(options[0].short_id, "POTION_OF_DOOM")
        self.assertIn("POTION.BEETLE_JUICE", [p.id for p in options])

    def test_potion_epoch_gates(self) -> None:
        player = self.run.player(0)
        full = self.db.options_for(
            player.character, player.unlocked_epochs
        )
        no_potion_epochs = set(player.unlocked_epochs)
        no_potion_epochs.discard("POTION1_EPOCH")
        without_potion1 = self.db.options_for(
            player.character, no_potion_epochs
        )
        self.assertEqual(len(without_potion1), len(full) - 3)
        self.assertNotIn(
            "POTION.BEETLE_JUICE",
            [p.id for p in without_potion1],
        )
        no_character_epoch = set(player.unlocked_epochs)
        no_character_epoch.discard("NECROBINDER4_EPOCH")
        without_character = self.db.options_for(
            player.character, no_character_epoch
        )
        self.assertNotIn(
            "POTION.POTION_OF_DOOM",
            [p.id for p in without_character],
        )
        self.assertEqual(len(without_character), len(full) - 3)

    def test_potion_rarity_thresholds(self) -> None:
        self.assertEqual(self.factory.roll_rarity(FloatRng(0.05)), "Rare")
        self.assertEqual(
            self.factory.roll_rarity(FloatRng(f32(0.10))), "Rare"
        )
        self.assertEqual(self.factory.roll_rarity(FloatRng(0.20)), "Uncommon")
        self.assertEqual(
            self.factory.roll_rarity(FloatRng(f32(0.35))), "Uncommon"
        )
        self.assertEqual(self.factory.roll_rarity(FloatRng(0.50)), "Common")

    def test_potion_selection_uses_rarity_then_uniform_choice(self) -> None:
        options = self.factory.options_for(0)
        expected = [
            potion for potion in options if potion.rarity == "Rare"
        ][0]
        rng = PotionRng(0.05, index=0)
        picked = self.factory.create_random_potion_out_of_combat(
            0, rng=rng
        )
        self.assertEqual(picked, expected)
        self.assertEqual(rng.calls, 1)
        # The real Rewards RNG consumes exactly rarity + pick draws.
        real_rng = self.run.player(0).rewards_rng
        before = real_rng.counter
        self.factory.create_random_potion_out_of_combat(0, rng=real_rng)
        self.assertEqual(real_rng.counter - before, 2)


class RelicFactoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.run = RunView.from_save(self.save)
        self.db = RelicDatabase.load()
        self.factory = RelicFactory(self.run, self.db)
        self.common = self.db.for_rarity("Common")
        self.uncommon = self.db.for_rarity("Uncommon")

    def test_front_and_back_pull_and_shared_removal(self) -> None:
        run = copy.deepcopy(self.run)
        factory = RelicFactory(run, self.db)
        first, second = self.common[0], self.common[1]
        run.player(0).relic_grab_bag = {
            "relic_id_lists": {
                "common": [first.id, second.id],
            }
        }
        run.shared_relic_grab_bag = {
            "relic_id_lists": {
                "common": [first.id, second.id],
            }
        }
        got = factory.pull_next_relic_from_front(0, rarity="Common")
        self.assertEqual(got.id, first.id)
        self.assertEqual(
            run.player(0).relic_grab_bag["relic_id_lists"]["common"],
            [second.id],
        )
        self.assertEqual(
            run.shared_relic_grab_bag["relic_id_lists"]["common"],
            [second.id],
        )
        got = factory.pull_next_relic_from_back(0, rarity="Common")
        self.assertEqual(got.id, second.id)

    def test_rarity_fallback_and_circlet(self) -> None:
        run = copy.deepcopy(self.run)
        factory = RelicFactory(run, self.db)
        common = self.common[0]
        uncommon = self.uncommon[0]
        run.player(0).relic_grab_bag = {
            "relic_id_lists": {
                "common": [common.id],
                "uncommon": [uncommon.id],
            }
        }
        got = factory.pull_next_relic_from_front(0, rarity="Rare")
        self.assertEqual(got.id, "RELIC.CIRCLET")

        # Empty requested rarity falls through to the next higher rarity.
        got = factory.pull_next_relic_from_front(0, rarity="Common")
        self.assertEqual(got.id, common.id)
        got = factory.pull_next_relic_from_front(0, rarity="Common")
        self.assertEqual(got.id, uncommon.id)
        got = factory.pull_next_relic_from_front(0, rarity="Common")
        self.assertEqual(got.id, "RELIC.CIRCLET")

    def test_rarity_roll_and_rng_consumption(self) -> None:
        self.assertEqual(self.factory.roll_rarity(0, FloatRng(0.1)), "Common")
        self.assertEqual(self.factory.roll_rarity(0, FloatRng(0.5)), "Uncommon")
        self.assertEqual(self.factory.roll_rarity(0, FloatRng(0.83)), "Rare")
        rng = FloatRng(0.2)
        self.factory.pull_next_relic_from_front(0, rng=rng)
        self.assertEqual(rng.calls, 1)

    def test_shop_filter_and_front_filter(self) -> None:
        run = copy.deepcopy(self.run)
        factory = RelicFactory(run, self.db)
        allowed = [
            relic
            for relic in self.common
            if relic.is_allowed_in_shops
        ]
        disallowed = next(
            relic
            for relic in self.common
            if not relic.is_allowed_in_shops
        )
        run.player(0).relic_grab_bag = {
            "relic_id_lists": {
                "shop": [disallowed.id, allowed[0].id],
            }
        }
        got = factory.pull_next_relic_from_back(
            0,
            rarity="Shop",
            filter_fn=lambda relic: relic.is_allowed_in_shops,
        )
        self.assertEqual(got.id, allowed[0].id)

    def test_relic_merchant_cost_metadata(self) -> None:
        self.assertEqual(
            self.db.get("CIRCLET").merchant_cost, 1
        )
        self.assertEqual(
            self.db.get("ANCHOR").merchant_cost, 175
        )
        self.assertEqual(
            self.db.get("FAKE_ANCHOR").merchant_cost, 50
        )
        self.assertFalse(
            self.db.get("THE_COURIER").is_allowed_in_shops
        )


if __name__ == "__main__":
    unittest.main()
