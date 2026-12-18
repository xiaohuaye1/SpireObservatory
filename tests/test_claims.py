from __future__ import annotations

import copy
import unittest
from unittest.mock import patch

from sts2.cardcreation import CardCreationOptions
from sts2.hooks import HookEngine, UnsupportedHookError
from sts2.rewardengine import CombatRewardBuilder
from sts2.rewards import CardOption
from sts2.rewardspec import (
    CardRewardSpec,
    PotionRewardSpec,
    RelicRewardSpec,
)
from sts2.runops import RunOperations
from sts2.runview import CardInstance, RelicInstance, RunView

from tests.helpers import load_fixture


class ClaimTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.base = RunView.from_save(self.save)

    def _run(self) -> RunView:
        return copy.deepcopy(self.base)

    def _ops(self, run: RunView) -> RunOperations:
        return RunOperations(run, cards=self.cards)

    def _builder(self, run: RunView) -> CombatRewardBuilder:
        return CombatRewardBuilder(
            run, self.cards, pools=self.pools
        )

    def test_add_card_applies_egg_and_fresnel_hooks(self) -> None:
        run = self._run()
        player = run.player(0)
        player.relics.extend(
            [
                RelicInstance("RELIC.FROZEN_EGG"),
                RelicInstance("RELIC.MOLTEN_EGG"),
                RelicInstance("RELIC.TOXIC_EGG"),
                RelicInstance("RELIC.FRESNEL_LENS"),
            ]
        )
        ops = self._ops(run)
        deck_before = len(player.deck)

        power = ops.add_card_to_deck(
            0, CardInstance(id=self.cards.get("Inflame").id)
        )
        self.assertEqual(power.card.upgrade_level, 1)
        self.assertIsNone(power.card.enchantment_id)

        skill = ops.add_card_to_deck(
            0, CardInstance(id=self.cards.get("Armaments").id)
        )
        self.assertEqual(skill.card.upgrade_level, 1)
        self.assertEqual(
            skill.card.enchantment_id, "ENCHANTMENT.NIMBLE"
        )
        self.assertEqual(skill.card.enchantment_amount, 2)

        attack = ops.add_card_to_deck(
            0, CardInstance(id=self.cards.get("Bash").id)
        )
        self.assertEqual(attack.card.upgrade_level, 1)
        self.assertIsNone(attack.card.enchantment_id)
        self.assertEqual(len(player.deck), deck_before + 3)

    def test_add_card_hoarder_and_lucky_fysh(self) -> None:
        run = self._run()
        player = run.player(0)
        player.relics.append(RelicInstance("RELIC.LUCKY_FYSH"))
        run.add_modifier("MODIFIER.HOARDER")
        deck_before = len(player.deck)
        gold_before = player.gold
        result = self._ops(run).add_card_to_deck(
            0, CardInstance(id=self.cards.get("Bash").id)
        )
        self.assertEqual(len(player.deck), deck_before + 3)
        self.assertTrue(
            all(
                card.id == result.card.id
                for card in player.deck[-3:]
            )
        )
        self.assertEqual(player.gold, gold_before + 45)

    def test_bing_bong_and_book_of_five_rings(self) -> None:
        run = self._run()
        player = run.player(0)
        player.current_hp = 30
        player.relics.append(
            RelicInstance(
                "RELIC.BOOK_OF_FIVE_RINGS", {"CardsAdded": 4}
            )
        )
        player.relics.append(RelicInstance("RELIC.BING_BONG"))
        deck_before = len(player.deck)
        self._ops(run).add_card_to_deck(
            0, CardInstance(id=self.cards.get("Bash").id)
        )
        self.assertEqual(len(player.deck), deck_before + 2)
        book = player.relic("BOOK_OF_FIVE_RINGS")
        self.assertEqual(book.props["CardsAdded"], 6)
        self.assertEqual(player.current_hp, 50)

    def test_darkstone_periapt_curse_gain(self) -> None:
        run = self._run()
        player = run.player(0)
        player.current_hp = 50
        max_hp_before = player.max_hp
        player.relics.append(
            RelicInstance("RELIC.DARKSTONE_PERIAPT")
        )
        ops = self._ops(run)
        ops.add_card_to_deck(
            0, CardInstance(id=self.cards.get("Clumsy").id)
        )
        self.assertEqual(player.max_hp, max_hp_before + 6)
        self.assertEqual(player.current_hp, 56)
        ops.add_card_to_deck(
            0, CardInstance(id=self.cards.get("Bash").id)
        )
        self.assertEqual(player.max_hp, max_hp_before + 6)

    def test_claim_potion_slot_and_failures(self) -> None:
        run = self._run()
        player = run.player(0)
        builder = self._builder(run)
        reward = PotionRewardSpec(0, "POTION.BLOCK_POTION")
        before_rewards = player.rewards_rng.counter
        before_shops = player.shops_rng.counter

        player.potions.pop(0)
        result = builder.claim_potion(reward)
        self.assertTrue(result.success)
        self.assertEqual(result.slot_index, 0)
        self.assertEqual(player.potions[-1].id, "POTION.BLOCK_POTION")
        self.assertEqual(player.potions[-1].slot_index, 0)
        self.assertEqual(player.rewards_rng.counter, before_rewards)
        self.assertEqual(player.shops_rng.counter, before_shops)

        full_run = self._run()
        full = self._builder(full_run).claim_potion(reward)
        self.assertFalse(full.success)
        self.assertEqual(full.failure_reason, "too_full")

        sozu_run = self._run()
        sozu_run.player(0).relics.append(
            RelicInstance("RELIC.SOZU")
        )
        sozu_run.player(0).potions.pop(0)
        denied = self._builder(sozu_run).claim_potion(reward)
        self.assertFalse(denied.success)
        self.assertEqual(denied.failure_reason, "not_allowed")
        self.assertEqual(len(sozu_run.player(0).potions), 1)

    def test_claim_potion_belt_buckle_out_of_combat(self) -> None:
        run = self._run()
        player = run.player(0)
        player.relics.append(RelicInstance("RELIC.BELT_BUCKLE"))
        player.potions.pop(0)
        result = self._builder(run).claim_potion(
            PotionRewardSpec(0, "POTION.BLOCK_POTION")
        )
        self.assertTrue(result.success)
        hooks = HookEngine(run, card_db=self.cards)
        with self.assertRaises(UnsupportedHookError):
            hooks.after_potion_procured(0, in_combat=True)

    def test_claim_card_adds_deck_card(self) -> None:
        run = self._run()
        player = run.player(0)
        builder = self._builder(run)
        reward = CardRewardSpec(
            0,
            CardCreationOptions(
                ("Necrobinder",),
                "Encounter",
                "RegularEncounter",
            ),
            cards=[CardOption(self.cards.get("Bash"), False)],
        )
        deck_before = len(player.deck)
        result = builder.claim_card(reward, 0)
        self.assertEqual(len(player.deck), deck_before + 1)
        self.assertEqual(result.card.id, "CARD.BASH")
        self.assertEqual(
            result.card.floor_added_to_deck, run.total_floor
        )

    def test_claim_relic_and_after_obtained_guard(self) -> None:
        run = self._run()
        player = run.player(0)
        player.relic_grab_bag = {
            "relic_id_lists": {"common": ["RELIC.ANCHOR"]}
        }
        run.shared_relic_grab_bag = {
            "relic_id_lists": {"common": ["RELIC.ANCHOR"]}
        }
        builder = self._builder(run)
        relic = builder.claim_relic(
            RelicRewardSpec(0, relic_id="RELIC.ANCHOR")
        )
        self.assertEqual(relic.id, "RELIC.ANCHOR")
        self.assertIs(player.relic("ANCHOR"), relic)
        self.assertEqual(
            player.relic_grab_bag["relic_id_lists"]["common"], []
        )
        self.assertEqual(
            run.shared_relic_grab_bag["relic_id_lists"]["common"], []
        )

        builder = self._builder(self._run())
        owner = builder.run.player(0)
        counter = owner.rewards_rng.counter
        builder.claim_relic(RelicRewardSpec(0, relic_id="RELIC.ARCANE_SCROLL"))
        self.assertEqual(owner.rewards_rng.counter, counter + 1)
        self.assertEqual(self.cards.get(owner.deck[-1].id).rarity, "Rare")

        # Exercise the guard independently of this build's complete pickup registry.
        bad_run = self._run()
        count_before = len(bad_run.player(0).relics)
        with patch.object(HookEngine, "supports_after_obtained", return_value=False), self.assertRaises(UnsupportedHookError):
            self._builder(bad_run).claim_relic(
                RelicRewardSpec(
                    0, relic_id="RELIC.ARCANE_SCROLL"
                )
            )
        self.assertEqual(
            len(bad_run.player(0).relics), count_before
        )

    def test_after_obtained_max_hp_and_heal_relics(self) -> None:
        expected = {
            "RELIC.STRAWBERRY": 7,
            "RELIC.MANGO": 14,
            "RELIC.PEAR": 10,
            "RELIC.BIG_MUSHROOM": 20,
            "RELIC.FAKE_MANGO": 3,
            "RELIC.NUTRITIOUS_OYSTER": 11,
            "RELIC.LOOMING_FRUIT": 31,
        }
        for relic_id, amount in expected.items():
            with self.subTest(relic_id=relic_id):
                run = self._run()
                player = run.player(0)
                player.current_hp = 30
                max_before = player.max_hp
                self._ops(run).obtain_relic(0, relic_id)
                self.assertEqual(player.max_hp, max_before + amount)
                self.assertEqual(player.current_hp, 30 + amount)

        run = self._run()
        player = run.player(0)
        player.current_hp = 20
        self._ops(run).obtain_relic(0, "RELIC.LEES_WAFFLE")
        self.assertEqual(player.current_hp, player.max_hp)

        run = self._run()
        player = run.player(0)
        player.current_hp = 20
        self._ops(run).obtain_relic(0, "RELIC.FAKE_LEES_WAFFLE")
        self.assertEqual(
            player.current_hp, int(player.max_hp * 0.1) + 20
        )

    def test_after_obtained_gold_and_potion_slot_relics(self) -> None:
        for relic_id, amount in {
            "RELIC.OLD_COIN": 300,
            "RELIC.SIGNET_RING": 888,
            "RELIC.GOLDEN_PEARL": 150,
        }.items():
            with self.subTest(relic_id=relic_id):
                run = self._run()
                gold_before = run.player(0).gold
                self._ops(run).obtain_relic(0, relic_id)
                self.assertEqual(
                    run.player(0).gold, gold_before + amount
                )

        run = self._run()
        self._ops(run).obtain_relic(0, "RELIC.SILKEN_TRESS")
        self.assertEqual(run.player(0).gold, 0)

        run = self._run()
        slots = run.player(0).max_potion_slots
        self._ops(run).obtain_relic(0, "RELIC.POTION_BELT")
        self.assertEqual(run.player(0).max_potion_slots, slots + 2)

    def test_after_obtained_cursed_pearl_and_blood_soaked_rose(self) -> None:
        run = self._run()
        player = run.player(0)
        gold_before = player.gold
        self._ops(run).obtain_relic(0, "RELIC.CURSED_PEARL")
        self.assertEqual(player.gold, gold_before + 333)
        self.assertIn(
            self.cards.get("Greed").id,
            [card.id for card in player.deck],
        )

        run = self._run()
        self._ops(run).obtain_relic(0, "RELIC.BLOOD_SOAKED_ROSE")
        self.assertIn(
            self.cards.get("Enthralled").id,
            [card.id for card in run.player(0).deck],
        )

    def test_after_obtained_fixed_card_relics(self) -> None:
        for relic_id, card_class in {
            "RELIC.JEWELRY_BOX": "Apotheosis",
            "RELIC.STORYBOOK": "BrightestFlame",
            "RELIC.TANXS_WHISTLE": "Whistle",
            "RELIC.NEOWS_TORMENT": "NeowsFury",
            "RELIC.DOWSING_ROD": "Dowsing",
        }.items():
            with self.subTest(relic_id=relic_id):
                run = self._run()
                self._ops(run).obtain_relic(0, relic_id)
                self.assertIn(
                    self.cards.get(card_class).id,
                    [card.id for card in run.player(0).deck],
                )

    def test_after_obtained_neows_sacrifice_and_talisman(self) -> None:
        run = self._run()
        player = run.player(0)
        player.potions.pop(0)
        self._ops(run).obtain_relic(
            0, "RELIC.NEOWS_SACRIFICE"
        )
        self.assertIn(
            "POTION.AMBERGRIS", [p.id for p in player.potions]
        )
        self.assertIn(
            self.cards.get("Guilty").id,
            [card.id for card in player.deck],
        )

        run = self._run()
        player = run.player(0)
        strike = None
        defend = None
        for card in reversed(player.deck):
            meta = self.cards.get(card.id)
            if meta.rarity != "Basic":
                continue
            if strike is None and "Strike" in meta.tags:
                strike = card
            if defend is None and "Defend" in meta.tags:
                defend = card
            if strike is not None and defend is not None:
                break
        strike_before = strike.upgrade_level
        defend_before = defend.upgrade_level
        self._ops(run).obtain_relic(0, "RELIC.NEOWS_TALISMAN")
        self.assertGreater(strike.upgrade_level, strike_before)
        self.assertGreater(defend.upgrade_level, defend_before)

    def test_supported_after_obtained_via_claim_relic(self) -> None:
        run = self._run()
        player = run.player(0)
        hp_before = player.max_hp
        self._builder(run).claim_relic(
            RelicRewardSpec(0, relic_id="RELIC.STRAWBERRY")
        )
        self.assertEqual(player.max_hp, hp_before + 7)

    def test_after_obtained_random_upgrade_relics(self) -> None:
        for relic_id, card_type in (
            ("RELIC.WAR_PAINT", "Skill"),
            ("RELIC.WHETSTONE", "Attack"),
        ):
            with self.subTest(relic_id=relic_id):
                run = self._run()
                player = run.player(0)
                upgradable = [
                    card
                    for card in player.deck
                    if self.cards.get(card.id).type == card_type
                    and card.upgrade_level
                    < self.cards.get(card.id).max_upgrade_level
                ]
                before = sum(
                    card.upgrade_level for card in player.deck
                )
                niche = run.run_rng("niche")
                niche_before = niche.counter
                self._ops(run).obtain_relic(0, relic_id)
                self.assertEqual(
                    sum(card.upgrade_level for card in player.deck)
                    - before,
                    min(2, len(upgradable)),
                )
                self.assertEqual(
                    niche.counter - niche_before,
                    max(0, len(upgradable) - 1),
                )

    def test_after_obtained_fragrant_mushroom(self) -> None:
        run = self._run()
        player = run.player(0)
        player.current_hp = 50
        upgradable = [
            card
            for card in player.deck
            if self.cards.get(card.id).max_upgrade_level
            > card.upgrade_level
        ]
        before = sum(card.upgrade_level for card in player.deck)
        niche = run.run_rng("niche")
        niche_before = niche.counter
        self._ops(run).obtain_relic(0, "RELIC.FRAGRANT_MUSHROOM")
        self.assertEqual(player.current_hp, 35)
        self.assertEqual(
            sum(card.upgrade_level for card in player.deck) - before,
            min(2, len(upgradable)),
        )
        self.assertEqual(
            niche.counter - niche_before,
            max(0, len(upgradable) - 1),
        )

    def test_after_obtained_paels_horn_and_sere_talon(self) -> None:
        run = self._run()
        player = run.player(0)
        self._ops(run).obtain_relic(0, "RELIC.PAELS_HORN")
        self.assertEqual(
            [card.id for card in player.deck].count(
                self.cards.get("Relax").id
            ),
            2,
        )

        run = self._run()
        player = run.player(0)
        max_before = player.max_hp
        hp_before = player.current_hp
        self._ops(run).obtain_relic(0, "RELIC.SERE_TALON")
        self.assertEqual(player.max_hp, max_before - 9)
        self.assertEqual(
            player.current_hp, min(hp_before, max_before - 9)
        )
        self.assertEqual(
            [card.id for card in player.deck].count(
                self.cards.get("Wish").id
            ),
            3,
        )

    def test_combat_only_after_obtained_is_noop_out_of_combat(self) -> None:
        for relic_id in (
            "RELIC.BELT_BUCKLE",
            "RELIC.FAKE_SNECKO_EYE",
            "RELIC.SNECKO_EYE",
        ):
            with self.subTest(relic_id=relic_id):
                run = self._run()
                player = run.player(0)
                before = (
                    len(player.deck),
                    player.current_hp,
                    player.max_hp,
                    player.gold,
                    player.max_potion_slots,
                )
                relics_before = len(player.relics)
                self._ops(run).obtain_relic(0, relic_id)
                self.assertEqual(
                    (
                        len(player.deck),
                        player.current_hp,
                        player.max_hp,
                        player.gold,
                        player.max_potion_slots,
                    ),
                    before,
                )
                self.assertEqual(len(player.relics), relics_before + 1)


if __name__ == "__main__":
    unittest.main()
