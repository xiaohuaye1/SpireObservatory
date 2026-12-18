from __future__ import annotations

import copy
import unittest
from decimal import Decimal

from sts2.event_conditions import EventEligibility
from sts2.event_queue import (
    mark_event_room_completed,
    pull_next_event,
    resolve_event_sequence,
)
from sts2.eventdb import EventDatabase
from sts2.modelrules import is_used_up, is_tradable, tradable_relics
from sts2.relics import RelicDatabase
from sts2.runview import CardInstance, RelicInstance, RunView

from tests.helpers import load_fixture


class EventSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.cards, self.pools = load_fixture()
        self.db = EventDatabase.load()
        self.relics = RelicDatabase.load()
        self.run = RunView.from_save(self.save)
        self.elig = EventEligibility(self.run, self.cards, self.relics)

    def copy_elig(self):
        run = copy.deepcopy(self.run)
        return run, EventEligibility(run, self.cards, self.relics)

    def test_every_custom_is_allowed_has_an_implementation(self) -> None:
        for event in self.db.events:
            if not event.has_custom_is_allowed:
                continue
            self.assertIsNotNone(
                getattr(
                    self.elig, f"_allowed_{event.class_name}", None
                ),
                event.class_name,
            )
        # Evaluate all of them at least once so broken helpers fail fast.
        for event in self.db.events:
            if event.has_custom_is_allowed:
                self.assertIsInstance(self.elig.is_allowed(event), bool)

    def test_reference_conditions(self) -> None:
        def allowed(name: str) -> bool:
            return self.elig.is_allowed(self.db.get(name))

        self.assertTrue(allowed("COLORFUL_PHILOSOPHERS"))
        self.assertFalse(allowed("FAKE_MERCHANT"))  # multiplayer
        self.assertFalse(allowed("TEA_MASTER"))
        self.assertFalse(allowed("CRYSTAL_SPHERE"))
        self.assertFalse(allowed("RELIC_TRADER"))
        self.assertFalse(allowed("RANWID_THE_ELDER"))
        self.assertFalse(allowed("WAR_HISTORIAN_REPY"))
        self.assertFalse(allowed("GRAVE_OF_THE_FORGOTTEN"))
        self.assertTrue(allowed("AMALGAMATOR"))
        self.assertTrue(allowed("THE_FUTURE_OF_POTIONS"))

    def test_condition_state_dependencies(self) -> None:
        # Gold thresholds.
        for player in self.run.players:
            player.gold = 120
        self.assertFalse(self.elig.is_allowed(self.db.get("TEA_MASTER")))
        self.assertTrue(self.elig.is_allowed(self.db.get("ENDLESS_CONVEYOR")))
        self.assertTrue(self.elig.is_allowed(self.db.get("CRYSTAL_SPHERE")))
        self.assertFalse(self.elig.is_allowed(self.db.get("ZEN_WEAVER")))
        for player in self.run.players:
            player.gold = 125
        self.assertTrue(self.elig.is_allowed(self.db.get("ZEN_WEAVER")))
        self.assertFalse(self.elig.is_allowed(self.db.get("LUMINOUS_CHOIR")))
        for player in self.run.players:
            player.gold = 149
        self.assertTrue(self.elig.is_allowed(self.db.get("LUMINOUS_CHOIR")))

        # Potion counts.
        self.assertTrue(
            self.elig.is_allowed(self.db.get("THE_FUTURE_OF_POTIONS"))
        )
        self.run.player(0).potions.pop()
        self.assertFalse(
            self.elig.is_allowed(self.db.get("THE_FUTURE_OF_POTIONS"))
        )

        # Health threshold on Unrest Site is the exact 70% comparison.
        for player in self.run.players:
            player.current_hp = int(
                (Decimal(player.max_hp) * Decimal("0.70"))
            )
        self.assertTrue(self.elig.is_allowed(self.db.get("UNREST_SITE")))
        self.run.player(0).current_hp += 1
        self.assertFalse(self.elig.is_allowed(self.db.get("UNREST_SITE")))

    def test_byrdonis_nest_event_pet(self) -> None:
        self.assertTrue(self.elig.is_allowed(self.db.get("BYRDONIS_NEST")))
        self.run.player(0).relics.append(RelicInstance("RELIC.BYRDPIP"))
        self.assertFalse(self.elig.is_allowed(self.db.get("BYRDONIS_NEST")))

    def test_relic_trader_uses_tradable_relics(self) -> None:
        self.assertFalse(self.elig.is_allowed(self.db.get("RELIC_TRADER")))
        # Find non-starter/non-pet relics with pickup-free effects.
        candidates = [
            relic.id
            for relic in self.relics.relics
            if relic.rarity in ("Common", "Uncommon", "Rare", "Shop")
            and not relic.has_upon_pickup_effect
            and not relic.spawns_pets
            and not any(
                old.short_id == relic.short_id
                for old in self.run.player(0).relics
            )
        ]
        for index, player in enumerate(self.run.players):
            while len(tradable_relics(player, self.relics)) < 5:
                relic_id = candidates.pop()
                player.relics.append(RelicInstance(relic_id))
        self.assertTrue(self.elig.is_allowed(self.db.get("RELIC_TRADER")))
        # A used-up Lizard Tail is not tradable.
        lizard = next(
            r
            for r in self.relics.relics
            if r.class_name == "LizardTail"
        )
        p = self.run.player(0)
        p.relics.append(RelicInstance(lizard.id, {"WasUsed": True}))
        self.assertTrue(is_used_up(p.relics[-1]))
        self.assertFalse(is_tradable(lizard, p.relics[-1]))

    def test_deck_conditions_use_card_metadata(self) -> None:
        self.assertTrue(self.elig.is_allowed(self.db.get("AMALGAMATOR")))
        p = self.run.player(0)
        p.deck.clear()
        self.assertFalse(self.elig.is_allowed(self.db.get("AMALGAMATOR")))
        p.deck.extend(
            [
                CardInstance("CARD.STRIKE_NECROBINDER"),
                CardInstance("CARD.STRIKE_NECROBINDER"),
                CardInstance("CARD.DEFEND_NECROBINDER"),
                CardInstance("CARD.DEFEND_NECROBINDER"),
            ]
        )
        self.assertTrue(self.elig.is_allowed(self.db.get("AMALGAMATOR")))
        # Wood Carvings has the same "Basic and removable" gate.
        self.assertTrue(self.elig.is_allowed(self.db.get("WOOD_CARVINGS")))
        for card in p.deck:
            card.enchantment_id = "ENCHANTMENT.TEZCATARAS_EMBER"
        self.assertFalse(self.elig.is_allowed(self.db.get("WOOD_CARVINGS")))

    def test_grave_of_the_forgotten_uses_exhaust_keyword(self) -> None:
        for player in self.run.players:
            player.deck.clear()
        self.assertFalse(self.elig.is_allowed(self.db.get("GRAVE_OF_THE_FORGOTTEN")))
        self.run.player(0).deck.append(CardInstance("CARD.ADRENALINE"))
        self.assertFalse(self.elig.is_allowed(self.db.get("GRAVE_OF_THE_FORGOTTEN")))
        self.run.player(1).deck.append(CardInstance("CARD.ADRENALINE"))
        self.assertTrue(self.elig.is_allowed(self.db.get("GRAVE_OF_THE_FORGOTTEN")))

    def test_event_queue_advances_like_room_set(self) -> None:
        run, elig = self.copy_elig()
        first = resolve_event_sequence(
            run, self.db, elig, count=6
        )
        self.assertEqual(
            [e.class_name for e in first],
            [
                "ColorfulPhilosophers",
                "SelfHelpBook",
                "Symbiote",
                "SpiritGrafter",
                "Bugslayer",
                "ColossalFlower",
            ],
        )
        self.assertEqual(run.act_events_visited, 11)
        self.assertIn("EVENT.COLORFUL_PHILOSOPHERS", run.events_seen)

    def test_next_event_pointer_is_not_incremented_before_completion(self) -> None:
        run, elig = self.copy_elig()
        first = pull_next_event(run, self.db, elig)
        self.assertEqual(first.class_name, "ColorfulPhilosophers")
        # Fake Merchant was skipped (pointer 1 -> 2); the valid event did not
        # increment the pointer at pull time.
        self.assertEqual(run.act_events_visited, 2)
        mark_event_room_completed(run)
        self.assertEqual(run.act_events_visited, 3)
        second = pull_next_event(run, self.db, elig)
        self.assertEqual(second.class_name, "SelfHelpBook")

    def test_lantern_key_overrides_next_event_after_validity_check(self) -> None:
        run, elig = self.copy_elig()
        run.current_act_index = 2
        run.player(0).deck.append(CardInstance("CARD.LANTERN_KEY"))
        event = pull_next_event(run, self.db, elig)
        self.assertEqual(event.class_name, "WarHistorianRepy")
        self.assertIn("EVENT.WAR_HISTORIAN_REPY", run.events_seen)

    def test_queue_repeats_when_no_event_is_valid(self) -> None:
        run, elig = self.copy_elig()
        run.act_event_ids = ["EVENT.WAR_HISTORIAN_REPY"]
        run.act_events_visited = 0
        run.events_seen = []
        event = pull_next_event(run, self.db, elig)
        self.assertEqual(event.class_name, "WarHistorianRepy")
        self.assertEqual(run.act_events_visited, 1)


if __name__ == "__main__":
    unittest.main()
