#!/usr/bin/env python3
"""Enumerate map paths and resolve unknown map points with a report."""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sts2 import load_save  # noqa: E402
from sts2.mapgen import (  # noqa: E402
    MapGraph,
    UnknownOdds,
    resolve_all_paths,
    resolve_path,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", help="save path (default: bundled snapshot)")
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    save = load_save(args.save)
    graph = MapGraph(save.act().map_data)
    paths = graph.enumerate_paths()
    print("current act index:", save.current_act_index, "act id:", save.act().act_id)
    print("starts:", graph.starts, "boss:", graph.boss)
    print("paths:", len(paths))

    run_odds = save.run_odds
    initial_odds = UnknownOdds(
        {
            name: run_odds[f"unknown_map_point_{name}_odds_value"]
            for name in ("monster", "elite", "treasure", "shop")
        }
    )
    unknown_outcomes: Counter[str] = Counter()
    for coordinate_path in paths[: args.limit]:
        resolved, _ = resolve_path(
            graph,
            coordinate_path,
            save.unknown_map_point_rng,
            initial_odds.copy(),
        )
        print(" -> ".join(
            f"{n.room}@{n.coord[0]},{n.coord[1]}" for n in resolved
        ))
    for resolved in resolve_all_paths(
        graph, save.unknown_map_point_rng, initial_odds
    ):
        unknown_outcomes.update(
            n.room for n in resolved if n.raw_type == "unknown"
        )
    print("all paths unknown outcomes:", dict(unknown_outcomes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
