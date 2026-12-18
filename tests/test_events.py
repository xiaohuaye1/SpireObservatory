from __future__ import annotations

import unittest
from collections import Counter

from sts2.events import (
    colorful_philosophers_screens,
    glasseye_screens,
    gorge_options,
    resolve_event_sequence,
)

from tests.helpers import load_fixture


class EventTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.db, self.pools = load_fixture()
        self.player = self.save.player(0)
        self.pool = self.pools.for_player(self.player, self.save, self.db)

    def test_glasseye_history_matches_as_multiset(self) -> None:
        floor = self.save.history[self.save.current_act_index][0]
        hist = floor["player_stats"][0]["card_choices"]
        expected = Counter(
            x["card"]["id"] for x in hist
        )
        rng = self.player.rewards_rng.rewind(15)
        screens = glasseye_screens(
            rng,
            self.pool,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
        )
        got = Counter(o.card.id for screen in screens for o in screen)
        self.assertEqual(got, expected)
        self.assertEqual(len(hist), 15)
        self.assertEqual(rng.counter, self.player.rewards_rng.counter)

    def test_colorful_consumes_18(self) -> None:
        rng = self.player.rewards_rng
        before = rng.counter
        screens = colorful_philosophers_screens(
            rng,
            self.pool,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
        )
        self.assertEqual(sum(len(s) for s in screens), 9)
        self.assertEqual(rng.counter - before, 18)
        rarities = ("Common", "Uncommon", "Rare")
        for screen, rarity in zip(screens, rarities):
            self.assertEqual({o.card.rarity for o in screen}, {rarity})

    def test_gorge_consumes_8(self) -> None:
        rng = self.player.rewards_rng
        before = rng.counter
        options = gorge_options(
            rng,
            self.pool,
            ascension=self.save.ascension,
            act_index=self.save.current_act_index,
        )
        self.assertEqual(len(options), 8)
        self.assertEqual(len({o.card.class_name for o in options}), 8)
        self.assertEqual({o.card.rarity for o in options}, {"Common"})
        self.assertEqual(rng.counter - before, 8)

    def _resolve(self, gold: int, event_count: int = 4) -> list[str]:
        rooms = self.save.act().raw["rooms"]
        return resolve_event_sequence(
            rooms["event_ids"],
            events_visited=rooms["events_visited"],
            visited_event_ids=self.save.raw["events_seen"],
            event_count=event_count,
            current_act_index=self.save.current_act_index,
            player_golds_at_event=lambda _ordinal: [gold, gold],
        )

    def test_event_queue_skips_seen_room_full_of_cheese(self) -> None:
        self.assertEqual(
            self._resolve(100),
            [
                "EVENT.COLORFUL_PHILOSOPHERS",
                "EVENT.SELF_HELP_BOOK",
                "EVENT.SYMBIOTE",
                "EVENT.SPIRIT_GRAFTER",
            ],
        )

    def test_event_queue_uses_tea_master_when_affordable(self) -> None:
        self.assertEqual(
            self._resolve(200),
            [
                "EVENT.COLORFUL_PHILOSOPHERS",
                "EVENT.TEA_MASTER",
                "EVENT.SELF_HELP_BOOK",
                "EVENT.SYMBIOTE",
            ],
        )
        self.assertEqual(
            self._resolve(200, event_count=2),
            ["EVENT.COLORFUL_PHILOSOPHERS", "EVENT.TEA_MASTER"],
        )


if __name__ == "__main__":
    unittest.main()
