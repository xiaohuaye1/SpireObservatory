"""Acquisition hooks must work without the ancient event that normally grants them."""
import copy
import json
import unittest

from sts2 import RoutePredictor, RunView
from sts2.event_effects import InvalidAction
from sts2.routes import _tables
from sts2.runops import RunOperations
from sts2.runview import CardInstance
from tests.helpers import load_fixture


class PickupTests(unittest.TestCase):
    def setUp(self):
        self.save, *_ = load_fixture()
        self.db = _tables()
        self.reset_run()

    def reset_run(self):
        self.run = RunView.from_save(self.save)
        self.ops = RunOperations(self.run, cards=self.db.cards)
        self.p = self.run.local_player
        self.niche = self.run.run_rng("niche")
        self.before = self.niche.counter

    def obtain(self, name, **action):
        self.ops.obtain_relic(0, self.db.relics.get(name).id, action=action)
        return self.ops.pickups[-1]

    def test_all_after_obtained_overrides_can_be_dispatched(self):
        relics = [r for r in self.db.relics.relics if "AfterObtained" in r.overrides]
        self.assertEqual(len(relics), 84)
        for meta in relics:
            with self.subTest(relic=meta.id):
                self.reset_run()
                self.assertTrue(self.ops.hooks.supports_after_obtained(meta.class_name))
                relic = self.ops.obtain_relic(0, meta.id)
                self.assertEqual(relic.id, meta.id)
                json.dumps(self.ops.pickups, allow_nan=False)

    def test_pandora_transforms_only_basic_strikes_and_defends(self):
        rest = self.p.deck[7:]
        pickup = self.obtain("PandorasBox")
        self.assertEqual(self.p.deck[:-7], rest)
        self.assertEqual(self.niche.counter - self.before, 7)
        self.assertEqual([c.id for c in self.p.deck[-7:]], [
            "CARD.DEVOUR_LIFE", "CARD.VEILPIERCER", "CARD.TIMES_UP", "CARD.SOUL_STORM",
            "CARD.REAVE", "CARD.SENTRY_MODE", "CARD.UNDEATH"])
        self.assertEqual(pickup["start"], pickup["end"])
        self.assertEqual(len(pickup["groups"][0]), 7)

    def test_astrolabe_upgrades_three_and_empty_cage_removes_two(self):
        original = self.p.deck[:]
        pickup = self.obtain("Astrolabe", targets=[0, 1, 2])
        self.assertEqual(self.p.deck[:-3], original[3:])
        self.assertEqual([c.upgrade_level for c in self.p.deck[-3:]], [1, 1, 1])
        self.assertEqual(self.niche.counter - self.before, 3)
        self.assertTrue(all(c["fixed"] and c["upgraded"] for c in pickup["groups"][0]))
        original = self.p.deck[:]
        cage = self.obtain("EmptyCage", targets=[0, 2])
        self.assertEqual(self.p.deck, original[1:2] + original[3:])
        self.assertEqual(cage["selections"][0]["picked"], [0, 2])
        self.assertEqual(self.niche.counter - self.before, 3)

    def test_mirror_preserves_upgrade_and_enchantment_excludes_quest(self):
        original = self.p.deck[3]
        self.p.deck.append(CardInstance("CARD.LANTERN_KEY"))
        pickup = self.obtain("DollysMirror", targets=[3])
        self.assertNotIn(22, [o["id"] for o in pickup["selections"][0]["options"]])
        clone = self.p.deck[-1]
        self.assertIsNot(clone, original)
        self.assertIsNot(clone.props, original.props)
        self.assertEqual((clone.id, clone.upgrade_level, clone.enchantment_id, clone.enchantment_amount),
                         (original.id, 1, "ENCHANTMENT.SPIRAL", 1))
        self.assertEqual(clone.floor_added_to_deck, self.run.total_floor)
        self.assertEqual(pickup["start"], pickup["end"])

    def test_enchantments_validate_targets_and_stamp_draws_niche(self):
        for name, kind, amount, count, targets in [
            ("GnarledHammer", "SHARP", 3, 10, [0, 1, 2]),
            ("Kifuda", "ADROIT", 3, 19, [0, 4]),
            ("PunchDagger", "MOMENTUM", 5, 10, [0]),
            ("RoyalStamp", "ROYALLY_APPROVED", 1, 17, [4]),
        ]:
            with self.subTest(name=name):
                self.reset_run()
                pickup = self.obtain(name, **({} if name == "RoyalStamp" else {"targets": targets}))
                selection = pickup["selections"][0]
                self.assertEqual((len(selection["options"]), selection["picked"]), (count, targets))
                for i in targets:
                    card = self.p.deck[i]
                    self.assertEqual((card.enchantment_id, card.enchantment_amount),
                                     ("ENCHANTMENT." + kind, amount))
                self.assertEqual(self.niche.counter - self.before, 16 if name == "RoyalStamp" else 0)
                self.assertEqual(pickup["start"], pickup["end"])
        self.reset_run()
        with self.assertRaises(InvalidAction):
            self.obtain("GnarledHammer", targets=[4])

    def test_byrdpip_replaces_every_egg_with_private_rng(self):
        self.p.deck.extend(CardInstance("CARD.BYRDONIS_EGG") for _ in range(2))
        pickup = self.obtain("Byrdpip")
        self.assertEqual(self.p.relics[-1].prop("Skin"), "version2")
        self.assertEqual([c.id for c in self.p.deck[-2:]], ["CARD.BYRD_SWOOP"] * 2)
        self.assertEqual((pickup["start"], self.before), (pickup["end"], self.niche.counter))

    def test_cauldron_optional_potions_respect_capacity(self):
        self.p.potions.pop()
        pickup = self.obtain("Cauldron", potions=[1])
        self.assertEqual(len(pickup["potions"]), 5)
        self.assertEqual(pickup["end"] - pickup["start"], 10)
        self.assertTrue(pickup["potions"][1]["picked"])
        self.assertEqual(self.p.potions[-1].id, "POTION.SNECKO_OIL")
        self.reset_run()
        with self.assertRaises(InvalidAction):
            self.obtain("Cauldron", potions=[1])

    def test_orrery_five_screens_and_shop_replay_isolation(self):
        self.save.player(0).raw["gold"] = 1000
        self.save.player(0).raw["relic_grab_bag"]["relic_id_lists"]["shop"] = ["RELIC.ORRERY"]
        original = copy.deepcopy(self.save.raw)
        predictor = RoutePredictor(self.save)

        def buy(picks):
            actions = {"9": {"buys": ["relic/2"], "pickups": {"0:ORRERY": {"picks": picks}}}}
            return predictor.predict(0, actions=actions)["steps"]

        skipped = buy({})
        taken = buy({"0": [0], "4": [1]})
        pickup = taken[8]["pickups"][0]
        self.assertEqual((pickup["purchase"], pickup["key"]), (0, "0:ORRERY"))
        self.assertEqual([len(g) for g in pickup["groups"]], [3] * 5)
        self.assertEqual((pickup["start"], pickup["end"], taken[9]["start"]), (183, 228, 228))
        self.assertTrue(pickup["groups"][0][0]["picked"])
        self.assertTrue(pickup["groups"][4][1]["picked"])
        self.assertEqual(skipped[9]["start"], taken[9]["start"])
        with self.assertRaises(InvalidAction):
            buy({"0": [0, 1]})
        self.assertEqual(skipped, buy({}))
        self.assertEqual(self.save.raw, original)
