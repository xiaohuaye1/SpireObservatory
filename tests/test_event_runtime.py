from __future__ import annotations

import copy
import unittest

from sts2.event_runtime import EventRuntime, UnsupportedEventError
from sts2.eventdb import EventDatabase
from sts2.potions import PotionDatabase
from sts2.rewardspec import PotionRewardSpec
from sts2.runview import RunView

from tests.helpers import load_fixture


class EventRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.base = RunView.from_save(self.save)
        self.events = EventDatabase.load()
        self.potions = PotionDatabase.load()

    # ------------------------------------------------------------- helpers
    def _run(self) -> RunView:
        return copy.deepcopy(self.base)

    def _runtime(
        self, run: RunView, entry: str
    ) -> EventRuntime:
        return EventRuntime(
            run,
            f"EVENT.{entry}",
            cards=self.cards,
            event_db=self.events,
            potion_db=self.potions,
        )

    def _expected_event_rng(self, run: RunView, entry: str):
        meta = self.events.get(entry)
        return run.event_rng(
            meta.id, 0, is_shared=meta.is_shared
        )

    @staticmethod
    def _clear_relic_bags(run: RunView) -> None:
        for bag in (
            run.player(0).relic_grab_bag,
            run.shared_relic_grab_bag,
        ):
            for ids in bag.get("relic_id_lists", {}).values():
                ids.clear()

    def _upgradable(self, run: RunView, card_type=None) -> int:
        total = 0
        for card in run.player(0).deck:
            meta = self.cards.get(card.id)
            if meta.max_upgrade_level <= card.upgrade_level:
                continue
            if card_type is not None and meta.type != card_type:
                continue
            total += 1
        return total

    @staticmethod
    def _upgrade_sum(run: RunView) -> int:
        return sum(card.upgrade_level for card in run.player(0).deck)

    def _expected_uniform_potion(
        self, run: RunView, *, rarity: str | None = None
    ) -> str | None:
        clone = copy.deepcopy(run)
        player = clone.player(0)
        options = self.potions.options_for(
            player.character or "", player.unlocked_epochs
        )
        if rarity is not None:
            options = [
                potion for potion in options if potion.rarity == rarity
            ]
        if not options:
            return None
        index = player.rewards_rng.next_int(0, len(options))
        return options[index].id

    # --------------------------------------------------------------- tests
    def test_unsupported_event_raises(self) -> None:
        with self.assertRaises(UnsupportedEventError):
            self._runtime(self._run(), "FAKE_MERCHANT")

    def test_bugslayer_cards(self) -> None:
        run = self._run()
        runtime = self._runtime(run, "BUGSLAYER")
        self.assertEqual(
            [choice.key for choice in runtime.choices],
            ["EXTERMINATION", "SQUASH"],
        )
        outcome = runtime.choose("EXTERMINATION")
        self.assertTrue(outcome.finished)
        self.assertFalse(outcome.player_dead)
        self.assertFalse(outcome.pending_rewards)
        self.assertIn(
            self.cards.get("Exterminate").id,
            [card.id for card in run.player(0).deck],
        )
        with self.assertRaises(RuntimeError):
            runtime.choose("SQUASH")

        run = self._run()
        self._runtime(run, "BUGSLAYER").choose("SQUASH")
        self.assertIn(
            self.cards.get("Squash").id,
            [card.id for card in run.player(0).deck],
        )

    def test_byrdonis_nest(self) -> None:
        run = self._run()
        player = run.player(0)
        player.current_hp = 20
        max_before = player.max_hp
        self._runtime(run, "BYRDONIS_NEST").choose("EAT")
        self.assertEqual(player.max_hp, max_before + 7)
        self.assertEqual(player.current_hp, 27)

        run = self._run()
        self._runtime(run, "BYRDONIS_NEST").choose("TAKE")
        self.assertIn(
            self.cards.get("ByrdonisEgg").id,
            [card.id for card in run.player(0).deck],
        )

    def test_drowning_beacon(self) -> None:
        run = self._run()
        outcome = self._runtime(run, "DROWNING_BEACON").choose(
            "BOTTLE"
        )
        self.assertEqual(len(outcome.pending_rewards), 1)
        reward = outcome.pending_rewards[0]
        self.assertIsInstance(reward, PotionRewardSpec)
        self.assertEqual(reward.potion_id, "POTION.GLOWWATER_POTION")
        self.assertEqual(len(run.player(0).potions), 2)

        run = self._run()
        player = run.player(0)
        max_before = player.max_hp
        hp_before = player.current_hp
        self._runtime(run, "DROWNING_BEACON").choose("CLIMB")
        self.assertEqual(player.max_hp, max_before - 13)
        self.assertEqual(player.current_hp, min(hp_before, max_before - 13))
        self.assertIn(
            "RELIC.FRESNEL_LENS",
            [relic.id for relic in player.relics],
        )

    def test_hungry_for_mushrooms(self) -> None:
        run = self._run()
        player = run.player(0)
        max_before = player.max_hp
        self._runtime(run, "HUNGRY_FOR_MUSHROOMS").choose(
            "BIG_MUSHROOM"
        )
        self.assertEqual(player.max_hp, max_before + 20)

        run = self._run()
        player = run.player(0)
        player.current_hp = 50
        upgradable = self._upgradable(run)
        upgrades_before = self._upgrade_sum(run)
        niche = run.run_rng("niche")
        niche_before = niche.counter
        self._runtime(run, "HUNGRY_FOR_MUSHROOMS").choose(
            "FRAGRANT_MUSHROOM"
        )
        self.assertEqual(player.current_hp, 35)
        self.assertEqual(
            self._upgrade_sum(run) - upgrades_before,
            min(2, upgradable),
        )
        self.assertEqual(
            niche.counter - niche_before,
            max(0, upgradable - 1),
        )

    def test_lost_wisp(self) -> None:
        run = self._run()
        expected = 60 + self._expected_event_rng(
            run, "LOST_WISP"
        ).next_int(-15, 16)
        runtime = self._runtime(run, "LOST_WISP")
        self.assertEqual(runtime.values["gold"], expected)
        gold_before = run.player(0).gold
        runtime.choose("SEARCH")
        self.assertEqual(run.player(0).gold, gold_before + expected)

        run = self._run()
        self._runtime(run, "LOST_WISP").choose("CLAIM")
        player = run.player(0)
        self.assertIn(
            self.cards.get("Decay").id,
            [card.id for card in player.deck],
        )
        self.assertIn(
            "RELIC.LOST_WISP", [relic.id for relic in player.relics]
        )

    def test_sunken_treasury(self) -> None:
        run = self._run()
        rng = self._expected_event_rng(run, "SUNKEN_TREASURY")
        small = 60 + rng.next_int(0, 16) - 8
        large = 333 + rng.next_int(0, 61) - 30
        runtime = self._runtime(run, "SUNKEN_TREASURY")
        self.assertEqual(runtime.values["small_chest_gold"], small)
        self.assertEqual(runtime.values["large_chest_gold"], large)
        gold_before = run.player(0).gold
        runtime.choose("FIRST_CHEST")
        self.assertEqual(run.player(0).gold, gold_before + small)

        run = self._run()
        runtime = self._runtime(run, "SUNKEN_TREASURY")
        gold_before = run.player(0).gold
        runtime.choose("SECOND_CHEST")
        self.assertEqual(run.player(0).gold, gold_before + large)
        self.assertIn(
            self.cards.get("Greed").id,
            [card.id for card in run.player(0).deck],
        )

    def test_this_or_that(self) -> None:
        run = self._run()
        expected_gold = self._expected_event_rng(
            run, "THIS_OR_THAT"
        ).next_int(41, 69)
        runtime = self._runtime(run, "THIS_OR_THAT")
        self.assertEqual(runtime.values["gold"], expected_gold)
        player = run.player(0)
        hp_before = player.current_hp
        gold_before = player.gold
        runtime.choose("PLAIN")
        self.assertEqual(player.current_hp, hp_before - 6)
        self.assertEqual(player.gold, gold_before + expected_gold)

        run = self._run()
        self._clear_relic_bags(run)
        self._runtime(run, "THIS_OR_THAT").choose("ORNATE")
        player = run.player(0)
        self.assertIn(
            self.cards.get("Clumsy").id,
            [card.id for card in player.deck],
        )
        self.assertEqual(
            "RELIC.CIRCLET", player.relics[-1].id
        )

    def test_the_legends_were_true(self) -> None:
        run = self._run()
        self._runtime(run, "THE_LEGENDS_WERE_TRUE").choose(
            "NAB_THE_MAP"
        )
        card = next(
            card
            for card in run.player(0).deck
            if card.id == self.cards.get("SpoilsMap").id
        )
        self.assertEqual(card.props.get("SpoilsActIndex"), 1)

        run = self._run()
        expected_potion = self._expected_uniform_potion(run)
        player = run.player(0)
        hp_before = player.current_hp
        outcome = self._runtime(run, "THE_LEGENDS_WERE_TRUE").choose(
            "SLOWLY_FIND_AN_EXIT"
        )
        self.assertEqual(player.current_hp, hp_before - 8)
        reward = outcome.pending_rewards[0]
        self.assertIsInstance(reward, PotionRewardSpec)
        self.assertEqual(reward.potion_id, expected_potion)

    def test_potion_courier(self) -> None:
        run = self._run()
        outcome = self._runtime(run, "POTION_COURIER").choose(
            "GRAB_POTIONS"
        )
        self.assertEqual(
            [reward.potion_id for reward in outcome.pending_rewards],
            ["POTION.FOUL_POTION"] * 3,
        )

        run = self._run()
        expected = self._expected_uniform_potion(
            run, rarity="Uncommon"
        )
        outcome = self._runtime(run, "POTION_COURIER").choose(
            "RANSACK"
        )
        self.assertEqual(
            outcome.pending_rewards[0].potion_id, expected
        )

    def test_unrest_site(self) -> None:
        run = self._run()
        player = run.player(0)
        player.current_hp = 20
        self._runtime(run, "UNREST_SITE").choose("REST")
        self.assertEqual(player.current_hp, player.max_hp)
        self.assertIn(
            self.cards.get("PoorSleep").id,
            [card.id for card in player.deck],
        )

        run = self._run()
        self._clear_relic_bags(run)
        player = run.player(0)
        max_before = player.max_hp
        hp_before = player.current_hp
        self._runtime(run, "UNREST_SITE").choose("KILL")
        self.assertEqual(player.max_hp, max_before - 8)
        self.assertEqual(player.current_hp, min(hp_before, max_before - 8))
        self.assertEqual("RELIC.CIRCLET", player.relics[-1].id)

    def test_lethal_choice_marks_outcome_dead(self) -> None:
        run = self._run()
        run.player(0).current_hp = 5
        outcome = self._runtime(run, "THIS_OR_THAT").choose("PLAIN")
        self.assertEqual(run.player(0).current_hp, 0)
        self.assertTrue(outcome.player_dead)

    def test_event_page_descriptions_are_exposed(self) -> None:
        run = self._run()
        runtime = self._runtime(run, "BUGSLAYER")
        self.assertTrue(runtime.description)
        outcome = runtime.choose("EXTERMINATION")
        self.assertTrue(outcome.description)


if __name__ == "__main__":
    unittest.main()
