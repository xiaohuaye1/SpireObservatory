#!/usr/bin/env python3
"""Verify the OROBAS / Glass Eye history by REWINDING the saved RNG.

This is historical validation only.  Do not use the rewound RNG to predict the
next act-2 reward: the save already reflects these draws.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sts2 import CardDatabase, CardPools, load_save  # noqa: E402
from sts2.events import glasseye_screens  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", help="save path (default: bundled snapshot)")
    args = parser.parse_args()
    save = load_save(args.save)
    db = CardDatabase.load()
    pools = CardPools()
    player = save.player(0)
    pool = pools.for_player(player, save, db)

    # The act-2 floor-1 ancient is the current player's most recent floor.
    act = save.history[save.current_act_index]
    floor = act[0]
    stats = floor["player_stats"][0]
    hist = stats.get("card_choices", [])
    expected = [
        tuple(hist[i : i + 3][j]["card"]["id"] for j in range(3))
        for i in range(0, len(hist), 3)
    ]

    rng = player.rewards_rng.rewind(15)
    screens = glasseye_screens(
        rng, pool, ascension=save.ascension, act_index=save.current_act_index
    )
    got = [tuple(o.card.id for o in screen) for screen in screens]

    # The UI/history order of screens and options is not generation order;
    # compare the offered screens as unordered groups.
    expected_unordered = Counter(tuple(sorted(group)) for group in expected)
    got_unordered = Counter(tuple(sorted(group)) for group in got)
    print("screens in history:", len(expected))
    print("screens regenerated:", len(got))
    print("screen groups match (unordered):", expected_unordered == got_unordered)
    print("rewound counter:", rng.counter)
    print("saved counter:", player.rewards_rng.counter)
    return 0 if expected_unordered == got_unordered else 1


if __name__ == "__main__":
    raise SystemExit(main())
