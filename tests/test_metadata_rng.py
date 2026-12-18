from __future__ import annotations

import copy
import unittest

from sts2.eventdb import EventDatabase
from sts2.hashing import deterministic_hash
from sts2.modifiers import ModifierDatabase
from sts2.relics import RelicDatabase
from sts2.rng import Rng
from sts2.runview import RunView

from tests.helpers import load_fixture


class MetadataTests(unittest.TestCase):
    def test_card_metadata(self) -> None:
        _, cards, _ = load_fixture()
        self.assertEqual(len(cards), 596)
        self.assertIn("LanternKey", cards.by_class)
        lantern_key = cards.get("LanternKey")
        self.assertEqual(lantern_key.type, "Quest")
        self.assertIn("Unplayable", lantern_key.keywords)
        defend = cards.get("DefendNecrobinder")
        self.assertTrue(defend.gains_block)
        self.assertFalse(cards.get("Bash").gains_block)
        self.assertFalse(cards.get("AscendersBane").is_removable)
        # All modeled cards carry a non-empty id; the non-pool quest cards are
        # included because they can appear in real decks/saves.
        self.assertTrue(all(c.id.startswith("CARD.") for c in cards.cards))

    def test_relic_table(self) -> None:
        db = RelicDatabase.load()
        self.assertEqual(len(db), 299)
        self.assertTrue(all(r.title for r in db.relics))
        self.assertTrue(all(r.id.startswith("RELIC.") for r in db.relics))
        egg = db.get("FROZEN_EGG")
        self.assertEqual(egg.class_name, "FrozenEgg")
        self.assertEqual(egg.rarity, "Rare")
        self.assertIn("TryModifyCardRewardOptionsLate", egg.overrides)
        self.assertIn("TryModifyCardBeingAddedToDeck", egg.overrides)
        candy = db.get("LastingCandy")
        self.assertEqual(candy.short_id, "LASTING_CANDY")
        self.assertIn("CombatRewardsSeen", candy.saved_properties)
        self.assertEqual(
            sorted(
                relic.class_name
                for relic in db.implementers("ModifyMerchantPrice")
            ),
            ["MembershipCard", "TheCourier"],
        )

    def test_modifier_table(self) -> None:
        db = ModifierDatabase.load()
        self.assertEqual(len(db), 17)
        self.assertEqual(db.get("MIDAS").class_name, "Midas")
        self.assertIn(
            "TryModifyRewardsLate", db.get("Midas").overrides
        )
        self.assertIn(
            "ModifyOddsIncreaseForUnrolledRoomType",
            db.get("DEADLY_EVENTS").overrides,
        )
        self.assertEqual(db.get("FLIGHT").title, "飞行")

    def test_event_table(self) -> None:
        db = EventDatabase.load()
        self.assertEqual(len(db), 68)
        self.assertEqual(sum(e.is_ancient for e in db.events), 9)
        # 18 shared events plus the shared ancient Darv.
        self.assertEqual(sum(e.in_shared_pool for e in db.events), 19)
        self.assertEqual(db.get("COLORFUL_PHILOSOPHERS").title, "色彩哲学家")
        self.assertEqual(db.get("NEOW").title, "涅奥")
        self.assertEqual(db.get("THE_ARCHITECT").title, "建筑师")
        self.assertTrue(db.get("THE_ARCHITECT").loc_table == "ancients")
        self.assertEqual(
            sorted(
                option.key
                for option in db.get("COLORFUL_PHILOSOPHERS")
                .page("INITIAL")
                .options
            ),
            ["DEFECT", "EQUALITY", "IRONCLAD", "NECROBINDER", "REGENT", "SILENT"],
        )
        self.assertTrue(db.get("FAKE_MERCHANT").is_shared)
        self.assertFalse(db.get("FAKE_MERCHANT").page("INITIAL").options)
        self.assertTrue(
            db.get("THIS_OR_THAT").page("INITIAL").description
        )

    def test_event_pool_order(self) -> None:
        db = EventDatabase.load()
        hive = [e.class_name for e in db.for_act("Hive")]
        self.assertEqual(
            hive[:10],
            [
                "Amalgamator",
                "Bugslayer",
                "ColorfulPhilosophers",
                "ColossalFlower",
                "FieldOfManSizedHoles",
                "InfestedAutomaton",
                "LostWisp",
                "SpiritGrafter",
                "TheLanternKey",
                "ZenWeaver",
            ],
        )
        shared = [
            e.class_name
            for e in db.events
            if e.in_shared_pool and e.kind == "event"
        ]
        self.assertEqual(hive[10:], shared)
        self.assertEqual(
            [e.class_name for e in db.for_act("Hive", ancient=True)],
            ["Orobas", "Pael", "Tezcatara", "Darv"],
        )


class RngDerivationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, _, _ = load_fixture()
        self.run = RunView.from_save(self.save)

    def test_xxh64_matches_game_seed_chain(self) -> None:
        # Cross-checked against the stored player RNG seeds in the snapshot:
        # PlayerRngSet seed = XXH64(run seed string) + player slot.
        self.assertEqual(
            deterministic_hash(self.save.run_seed_string),
            self.save.run_seed,
        )
        self.assertEqual(self.save.run_seed, self.run.players[0].rewards_rng_seed)
        self.assertEqual(
            self.run.players[1].rewards_rng_seed,
            self.run.players[0].rewards_rng_seed + 1,
        )
        self.assertEqual(deterministic_hash(""), 0xEF46DB3751D8E999)

    def test_player_rng_streams_are_derived_from_player_seed(self) -> None:
        # PlayerRngSet uses new Rng(Seed, SnakeCase(PlayerRngType)).
        player = self.save.player(0)
        raw = player.raw["rng"]["rngs"]["transformations"]
        expected = Rng.from_seed(
            player.rng_seed + deterministic_hash("transformations")
        )
        self.assertEqual(expected.state().s0, raw["s0"])
        self.assertEqual(expected.state().s1, raw["s1"])
        self.assertEqual(expected.state().s2, raw["s2"])
        self.assertEqual(expected.state().s3, raw["s3"])
        self.assertEqual(expected.counter, raw["counter"])
        # The rewards stream has been advanced; replaying raw draws must
        # reproduce the stored state and counter.
        raw_rewards = player.raw["rng"]["rngs"]["rewards"]
        replay = Rng.from_seed(
            player.rng_seed + deterministic_hash("rewards")
        )
        for _ in range(raw_rewards["counter"]):
            replay.next_ulong()
        self.assertEqual(replay.state(), Rng.from_dict(raw_rewards).state())

    def test_event_rng_and_model_rng_derivation(self) -> None:
        even = self.save.event_rng(
            "EVENT.SELF_HELP_BOOK", owner_index=1
        )
        shared = self.save.event_rng(
            "SELF_HELP_BOOK", is_shared=True
        )
        expected_owner = Rng.from_seed(
            self.save.run_seed
            + 1
            + deterministic_hash("SELF_HELP_BOOK")
        )
        expected_shared = Rng.from_seed(
            self.save.run_seed + deterministic_hash("SELF_HELP_BOOK")
        )
        self.assertEqual(even.state(), expected_owner.state())
        self.assertEqual(shared.state(), expected_shared.state())
        self.assertNotEqual(even.state(), shared.state())

    def test_runview_clones_rngs(self) -> None:
        run = copy.deepcopy(self.run)
        before = run.players[0].rewards_rng.counter
        run.players[0].rewards_rng.next_int(0, 10)
        self.assertEqual(run.players[0].rewards_rng.counter, before + 1)
        self.assertEqual(
            self.run.player(0).rewards_rng.counter,
            before,
        )
        self.assertEqual(
            run.act_event_ids[:3],
            [
                "EVENT.WAR_HISTORIAN_REPY",
                "EVENT.FAKE_MERCHANT",
                "EVENT.COLORFUL_PHILOSOPHERS",
            ],
        )
        self.assertEqual(run.act_events_visited, 1)


if __name__ == "__main__":
    unittest.main()
