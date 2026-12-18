from __future__ import annotations

import copy
import unittest
from decimal import Decimal

from sts2.potionfactory import PotionFactory
from sts2.potions import PotionDatabase
from sts2.relics import RelicDatabase
from sts2.rewardengine import (
    CombatRewardBuilder,
    UnsupportedRewardContextError,
)
from sts2.rewards import combat_gold_range, simulate_combat_reward
from sts2.rewardspec import (
    CardRewardSpec,
    GoldRewardSpec,
    PotionRewardSpec,
    RelicRewardSpec,
)
from sts2.rng import f32
from sts2.runview import RelicInstance, RunView

from tests.helpers import load_fixture


class RewardEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.potion_db = PotionDatabase.load()
        self.relic_db = RelicDatabase.load()

    def _fresh(self) -> RunView:
        return RunView.from_save(self.save)

    def _builder(self, run: RunView) -> CombatRewardBuilder:
        return CombatRewardBuilder(
            run,
            self.cards,
            pools=self.pools,
            potion_db=self.potion_db,
            relic_db=self.relic_db,
        )

    def test_monster_gold_rounds_float32_product_before_ties_to_even(self):
        # At A10 the default range is 7..15. Three of fourteen enemies escaped.
        proportion = f32(1 - f32(3 / 14))
        self.assertLess(7 * proportion, 5.5)
        self.assertEqual(f32(7 * proportion), 5.5)
        for bounds, ratio, expected in (
            (None, proportion, (6, 12)),
            ((7, 35), proportion, (6, 28)),
            ((5, 15), 0.5, (2, 8)),
            ((11, 19), 1.0, (11, 19)),
        ):
            with self.subTest(bounds=bounds, ratio=ratio):
                run = self._fresh()
                reward, = self._builder(run).generate(
                    0, "monster", gold_range=bounds, gold_proportion=ratio
                ).by_type(GoldRewardSpec)
                self.assertEqual((reward.min_amount, reward.max_amount), expected)
                self.assertTrue(expected[0] <= reward.amount <= expected[1])

    def test_gold_proportion_zero_skips_only_normal_monster_gold(self):
        for room in ("monster", "elite", "boss"):
            with self.subTest(room=room):
                result = self._builder(self._fresh()).generate(
                    0, room, gold_range=(17, 17), gold_proportion=0
                )
                gold = result.by_type(GoldRewardSpec)
                self.assertEqual([g.amount for g in gold], [] if room == "monster" else [17])

    def _legacy(self, room_type: str):
        player = self.save.player(0)
        rng = player.rewards_rng
        start = rng.counter
        result = simulate_combat_reward(
            rng,
            self.pools.for_player(player, self.save, self.cards),
            room_type,
            player.card_rarity_offset,
            player.potion_reward_odds,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
            gold_range=combat_gold_range(
                room_type, self.save.ascension
            ),
        )
        return result, rng.counter - start

    def test_base_room_rewards_match_legacy_sequence(self) -> None:
        for room_type in ("monster", "elite", "boss"):
            with self.subTest(room_type=room_type):
                old, old_draws = self._legacy(room_type)
                run = self._fresh()
                before = run.player(0).rewards_rng.counter
                result = self._builder(run).generate(0, room_type)
                self.assertEqual(result.potion_drop, old.potion_drop)
                self.assertEqual(
                    result.potion_reward_odds, old.potion_odds
                )
                self.assertAlmostEqual(
                    result.card_rarity_offset,
                    old.rarity_offset,
                    places=7,
                )
                self.assertEqual(
                    run.player(0).rewards_rng.counter - before,
                    old_draws,
                )
                gold = result.by_type(GoldRewardSpec)
                self.assertEqual([x.amount for x in gold], [old.gold])
                card_specs = result.by_type(CardRewardSpec)
                self.assertEqual(len(card_specs), 1)
                self.assertEqual(
                    [
                        (option.card.class_name, option.upgraded)
                        for option in card_specs[0].cards
                    ],
                    [
                        (option.card.class_name, option.upgraded)
                        for option in old.cards
                    ],
                )
                relic_specs = result.by_type(RelicRewardSpec)
                if room_type == "elite":
                    self.assertEqual(len(relic_specs), 1)
                    self.assertIsNotNone(relic_specs[0].relic_id)
                else:
                    self.assertEqual(relic_specs, [])
                if old.potion_drop:
                    self.assertEqual(
                        len(result.by_type(PotionRewardSpec)), 1
                    )

    def test_white_beast_forces_potion_without_drop_roll(self) -> None:
        old_player = self.save.player(0)
        rng = old_player.rewards_rng
        start = rng.counter
        old = simulate_combat_reward(
            rng,
            self.pools.for_player(
                old_player, self.save, self.cards
            ),
            "monster",
            old_player.card_rarity_offset,
            old_player.potion_reward_odds,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
            gold_range=combat_gold_range(
                "monster", self.save.ascension
            ),
            potion_forced=True,
        )
        old_draws = rng.counter - start

        run = self._fresh()
        run.player(0).relics.append(
            RelicInstance("RELIC.WHITE_BEAST_STATUE")
        )
        odds_before = run.player(0).potion_reward_odds
        before = run.player(0).rewards_rng.counter
        result = self._builder(run).generate(0, "monster")
        self.assertTrue(result.potion_drop)
        self.assertEqual(result.potion_reward_odds, odds_before)
        self.assertEqual(
            run.player(0).rewards_rng.counter - before, old_draws
        )
        potion_specs = result.by_type(PotionRewardSpec)
        self.assertEqual(len(potion_specs), 1)
        potion_id = potion_specs[0].potion_id
        options = PotionFactory(
            run, self.potion_db
        ).options_for(0)
        self.assertIn(potion_id, [potion.id for potion in options])
        self.assertTrue(result.potion_drop)

    def test_prayer_wheel_adds_card_reward_after_initial_population(self) -> None:
        base_run = self._fresh()
        base_before = base_run.player(0).rewards_rng.counter
        base_result = self._builder(base_run).generate(0, "monster")
        base_draws = (
            base_run.player(0).rewards_rng.counter - base_before
        )
        self.assertEqual(len(base_result.by_type(CardRewardSpec)), 1)

        run = self._fresh()
        run.player(0).relics.append(
            RelicInstance("RELIC.PRAYER_WHEEL")
        )
        before = run.player(0).rewards_rng.counter
        result = self._builder(run).generate(0, "monster")
        draws = run.player(0).rewards_rng.counter - before
        self.assertEqual(draws - base_draws, 9)
        card_specs = result.by_type(CardRewardSpec)
        self.assertEqual(len(card_specs), 2)
        initial = next(
            spec
            for spec in card_specs
            if spec.options.has_flag("IsFromCombat")
        )
        extra = next(
            spec
            for spec in card_specs
            if not spec.options.has_flag("IsFromCombat")
        )
        self.assertTrue(initial.options.has_flag("IsCardReward"))
        self.assertTrue(extra.options.has_flag("IsCardReward"))
        self.assertEqual(len(initial.cards), 3)
        self.assertEqual(len(extra.cards), 3)
        self.assertEqual(extra.options.rarity_odds, "RegularEncounter")

    def test_big_game_hunter_elite_card_rewards_are_rare(self) -> None:
        run = self._fresh()
        run.add_modifier("MODIFIER.BIG_GAME_HUNTER")
        result = self._builder(run).generate(0, "elite")
        card_specs = result.by_type(CardRewardSpec)
        self.assertEqual(len(card_specs), 1)
        self.assertEqual(len(card_specs[0].cards), 3)
        self.assertTrue(
            all(
                option.card.rarity == "Rare"
                for option in card_specs[0].cards
            )
        )

    def test_midas_doubles_gold_without_extra_rng(self) -> None:
        base_run = self._fresh()
        base = self._builder(base_run).generate(0, "monster")
        base_gold = base.by_type(GoldRewardSpec)[0].amount
        base_draws = base_run.player(0).rewards_rng.counter

        run = self._fresh()
        run.modifiers = ["MODIFIER.MIDAS"]
        result = self._builder(run).generate(0, "monster")
        self.assertEqual(
            result.by_type(GoldRewardSpec)[0].amount, base_gold * 2
        )
        self.assertEqual(run.player(0).rewards_rng.counter, base_draws)

    def test_vintage_replaces_populated_card_reward(self) -> None:
        base_run = self._fresh()
        base_before = base_run.player(0).rewards_rng.counter
        self._builder(base_run).generate(0, "monster")
        base_draws = (
            base_run.player(0).rewards_rng.counter - base_before
        )

        run = self._fresh()
        run.modifiers = ["MODIFIER.VINTAGE"]
        before = run.player(0).rewards_rng.counter
        result = self._builder(run).generate(0, "monster")
        draws = run.player(0).rewards_rng.counter - before
        self.assertEqual(result.by_type(CardRewardSpec), [])
        relic_specs = result.by_type(RelicRewardSpec)
        self.assertEqual(len(relic_specs), 1)
        self.assertIsNotNone(relic_specs[0].relic_id)
        # The original card reward was populated before the hook, then the
        # replacement relic reward consumed one rarity roll.
        self.assertEqual(draws, base_draws + 1)

    def test_wongo_extra_relics_are_populated_before_after_hook(self) -> None:
        run = self._fresh()
        run.player(0).relics.append(
            RelicInstance(
                "RELIC.WONGOS_MYSTERY_TICKET",
                {"CombatsFinished": 5},
            )
        )
        before = run.player(0).rewards_rng.counter
        result = self._builder(run).generate(0, "monster")
        relic_specs = result.by_type(RelicRewardSpec)
        self.assertEqual(len(relic_specs), 3)
        self.assertTrue(all(spec.relic_id for spec in relic_specs))
        self.assertTrue(
            run.player(0).relic(
                "WONGOS_MYSTERY_TICKET"
            ).props["GaveRelic"]
        )
        # Three new relic rewards each consume one rarity roll.
        self.assertEqual(
            run.player(0).rewards_rng.counter - before,
            self._legacy_draw_count("monster") + 3,
        )

    def test_claim_gold_applies_gain_hooks(self) -> None:
        run = self._fresh()
        player = run.player(0)
        player.relics.extend(
            [
                RelicInstance("RELIC.BOWLER_HAT"),
                RelicInstance("RELIC.DRAGON_FRUIT"),
            ]
        )
        builder = self._builder(run)
        result = builder.generate(0, "monster")
        reward = result.by_type(GoldRewardSpec)[0]
        gold_before = player.gold
        hp_before = player.current_hp
        max_hp_before = player.max_hp
        before_rng = player.rewards_rng.counter
        gained = builder.claim_gold(reward)
        self.assertEqual(
            gained, int(Decimal(reward.amount) * Decimal("1.25"))
        )
        self.assertEqual(player.gold, gold_before + gained)
        self.assertEqual(player.max_hp, max_hp_before + 1)
        self.assertEqual(
            player.current_hp,
            min(max_hp_before + 1, hp_before + 1),
        )
        self.assertEqual(player.rewards_rng.counter, before_rng)

    def test_claim_gold_with_ectoplasm_gains_nothing(self) -> None:
        run = self._fresh()
        player = run.player(0)
        player.relics.append(RelicInstance("RELIC.ECTOPLASM"))
        builder = self._builder(run)
        result = builder.generate(0, "monster")
        reward = result.by_type(GoldRewardSpec)[0]
        gold_before = player.gold
        rng_before = player.rewards_rng.counter
        self.assertEqual(builder.claim_gold(reward), 0)
        self.assertEqual(player.gold, gold_before)
        self.assertEqual(player.rewards_rng.counter, rng_before)

    def test_final_boss_has_no_room_rewards_or_potion_roll(self) -> None:
        run = self._fresh()
        run.current_act_index = run.act_count - 1
        before = run.player(0).rewards_rng.counter
        result = self._builder(run).generate(0, "boss")
        self.assertTrue(result.final_boss)
        self.assertFalse(result.potion_drop)
        self.assertEqual(result.rewards, [])
        self.assertEqual(run.player(0).rewards_rng.counter, before)

    def test_final_boss_still_runs_reward_hooks(self) -> None:
        run = self._fresh()
        run.current_act_index = run.act_count - 1
        run.player(0).relics.append(
            RelicInstance(
                "RELIC.WONGOS_MYSTERY_TICKET",
                {"CombatsFinished": 5},
            )
        )
        before = run.player(0).rewards_rng.counter
        result = self._builder(run).generate(0, "boss")
        relic_specs = result.by_type(RelicRewardSpec)
        self.assertEqual(len(relic_specs), 3)
        self.assertTrue(all(spec.relic_id for spec in relic_specs))
        self.assertFalse(result.by_type(GoldRewardSpec))
        self.assertFalse(result.by_type(CardRewardSpec))
        self.assertFalse(result.by_type(PotionRewardSpec))
        self.assertTrue(result.final_boss)
        self.assertEqual(
            run.player(0).rewards_rng.counter - before, 3
        )

    def test_should_give_rewards_false_skips_reward_set(self) -> None:
        run = self._fresh()
        before = run.player(0).rewards_rng.counter
        result = self._builder(run).generate(
            0, "monster", should_give_rewards=False
        )
        self.assertFalse(result.rewards_from_room)
        self.assertEqual(result.rewards, [])
        self.assertEqual(run.player(0).rewards_rng.counter, before)

    def test_tutorial_context_fails_loudly(self) -> None:
        run = self._fresh()
        player = run.player(0)
        player.number_of_runs = 0
        player.character = "Ironclad"
        player.unlocked_epochs = set()
        before = player.rewards_rng.counter
        with self.assertRaises(UnsupportedRewardContextError):
            self._builder(run).generate(0, "monster")
        self.assertEqual(player.rewards_rng.counter, before)

    def _legacy_draw_count(self, room_type: str) -> int:
        _result, draws = self._legacy(room_type)
        return draws


if __name__ == "__main__":
    unittest.main()
