from __future__ import annotations

import unittest
from collections import Counter

from sts2.mapgen import MapGraph, UnknownOdds, resolve_all_paths, resolve_path

from tests.helpers import load_fixture


class MapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, _, _ = load_fixture()
        self.graph = MapGraph(self.save.act().map_data)
        self.odds = UnknownOdds(
            {
                name: self.save.run_odds[
                    f"unknown_map_point_{name}_odds_value"
                ]
                for name in ("monster", "elite", "treasure", "shop")
            }
        )
        self.rng = self.save.unknown_map_point_rng

    def test_path_count(self) -> None:
        paths = self.graph.enumerate_paths()
        self.assertEqual(len(paths), 63)
        self.assertEqual(self.graph.starts, [(0, 1), (3, 1), (4, 1), (6, 1)])

    def test_unknown_outcomes(self) -> None:
        outcomes: Counter[str] = Counter()
        for resolved in resolve_all_paths(self.graph, self.rng, self.odds):
            outcomes.update(
                n.room for n in resolved if n.raw_type == "unknown"
            )
        self.assertEqual(
            outcomes,
            Counter({"event": 181, "shop": 61, "monster": 24}),
        )

    def test_first_path_resolution(self) -> None:
        resolved, _ = resolve_path(
            self.graph,
            self.graph.enumerate_paths()[0],
            self.rng,
            self.odds.copy(),
        )
        self.assertEqual(
            resolved[0].room,
            "monster",
        )
        self.assertEqual(resolved[1].room, "event")
        self.assertEqual(resolved[3].room, "shop")


if __name__ == "__main__":
    unittest.main()
