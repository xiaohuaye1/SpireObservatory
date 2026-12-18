from __future__ import annotations

import copy
import unittest

from sts2.cardcreation import CardCreationOptions
from sts2.cardfactory import CardFactory
from sts2.hooks import HookEngine
from sts2.rewards import generate_card_reward
from sts2.runview import RelicInstance, RunView

from tests.helpers import load_fixture


class CardFactoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.run = RunView.from_save(self.save)

    def test_base_generation_matches_legacy_card_reward(self) -> None:
        player = self.save.player(0)
        old_rng = player.rewards_rng
        old = generate_card_reward(
            old_rng,
            self.pools.for_player(player, self.save, self.cards),
            "monster",
            player.card_rarity_offset,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
            count=3,
        )
        factory = CardFactory(
            self.run, self.cards, self.pools, HookEngine(self.run)
        )
        options = CardCreationOptions.for_room(
            "Necrobinder", "monster"
        ).with_flags("IsCardReward", "IsFromCombat")
        new = factory.create_for_reward(0, options, 3)
        self.assertEqual(
            [(o.card.class_name, o.upgraded) for o in new],
            [(o.card.class_name, o.upgraded) for o in old.options],
        )
        self.assertEqual(
            self.run.player(0).rewards_rng.counter, old_rng.counter
        )
        self.assertAlmostEqual(
            self.run.player(0).card_rarity_offset,
            old.rarity_offset,
            places=7,
        )

    def test_uniform_creation_skips_rarity_roll_and_honors_no_upgrade_roll(self) -> None:
        factory = CardFactory(
            self.run, self.cards, self.pools, HookEngine(self.run)
        )
        options = CardCreationOptions(
            ("Necrobinder",),
            "Other",
            "Uniform",
            frozenset({"NoUpgradeRoll"}),
            lambda card: card.rarity == "Common",
        )
        before = self.run.player(0).rewards_rng.counter
        before_offset = self.run.player(0).card_rarity_offset
        cards = factory.create_for_reward(0, options, 3)
        self.assertEqual(len(cards), 3)
        self.assertTrue(all(card.card.rarity == "Common" for card in cards))
        self.assertTrue(all(not card.upgraded for card in cards))
        # Three card picks, no rarity rolls, no upgrade rolls.
        self.assertEqual(
            self.run.player(0).rewards_rng.counter - before, 3
        )
        self.assertEqual(
            self.run.player(0).card_rarity_offset, before_offset
        )

    def test_creation_pool_hooks_change_possible_cards(self) -> None:
        run = copy.deepcopy(self.run)
        run.player(0).relics.append(RelicInstance("RELIC.DINGY_RUG"))
        run.player(0).relics.append(RelicInstance("RELIC.PRISMATIC_GEM"))
        hooks = HookEngine(run)
        factory = CardFactory(run, self.cards, self.pools, hooks)
        options = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "RegularEncounter",
            frozenset({"IsCardReward", "IsFromCombat"}),
        )
        options = hooks.modify_card_reward_creation_options(0, options)
        self.assertEqual(
            options.card_pools,
            ("Ironclad", "Silent", "Regent", "Necrobinder", "Defect", "Colorless"),
        )
        possible = factory.possible_cards(0, options)
        self.assertTrue(any(card.type == "Power" for card in possible))

    def test_lasting_candy_adds_one_power_option(self) -> None:
        run = copy.deepcopy(self.run)
        run.player(0).relics.append(
            RelicInstance("RELIC.LASTING_CANDY", {"CombatRewardsSeen": 1})
        )
        hooks = HookEngine(run)
        factory = CardFactory(run, self.cards, self.pools, hooks)
        options = CardCreationOptions.for_room(
            "Necrobinder", "monster"
        ).with_flags("IsCardReward", "IsFromCombat")
        before = run.player(0).rewards_rng.counter
        cards = factory.create_for_reward(0, options, 3)
        self.assertEqual(len(cards), 4)
        self.assertEqual(cards[-1].card.type, "Power")
        # 3 normal cards: rarity + pick + upgrade = 9 draws.  The nested
        # one-card creation uses non-Encounter base rarity + pick + upgrade = 3.
        self.assertEqual(run.player(0).rewards_rng.counter - before, 12)

    def test_no_modify_hooks_skips_lasting_candy_and_late_hooks(self) -> None:
        run = copy.deepcopy(self.run)
        run.player(0).relics.append(
            RelicInstance("RELIC.LASTING_CANDY", {"CombatRewardsSeen": 1})
        )
        run.player(0).relics.append(RelicInstance("RELIC.FROZEN_EGG"))
        hooks = HookEngine(run)
        factory = CardFactory(run, self.cards, self.pools, hooks)
        options = CardCreationOptions(
            ("Necrobinder",),
            "Encounter",
            "RegularEncounter",
            frozenset(
                {
                    "IsCardReward",
                    "IsFromCombat",
                    "NoModifyHooks",
                    "NoUpgradeRoll",
                }
            ),
        )
        before = run.player(0).rewards_rng.counter
        cards = factory.create_for_reward(0, options, 3)
        self.assertEqual(len(cards), 3)
        self.assertTrue(all(not card.upgraded for card in cards))
        # Three rarity rolls and three picks, no upgrade rolls or hook cards.
        self.assertEqual(run.player(0).rewards_rng.counter - before, 6)


if __name__ == "__main__":
    unittest.main()
