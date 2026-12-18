#!/usr/bin/env python3
"""Preview the next ordinary-monster card reward for a player.

The saved RNG is already the next state; it is used directly here.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sts2 import CardDatabase, CardPools, load_save  # noqa: E402
from sts2.rewards import simulate_combat_reward  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", help="save path (default: bundled snapshot)")
    parser.add_argument("--player", type=int, default=0)
    parser.add_argument(
        "--room",
        choices=["monster", "elite", "boss"],
        default="monster",
    )
    args = parser.parse_args()
    save = load_save(args.save)
    db = CardDatabase.load()
    pools = CardPools()
    player = save.player(args.player)
    pool = pools.for_player(player, save, db)
    rng = player.rewards_rng
    result = simulate_combat_reward(
        rng,
        pool,
        args.room,
        player.card_rarity_offset,
        player.potion_reward_odds,
        ascension=save.ascension,
        act_index=save.current_act_index,
    )
    print(
        f"{player.character}  gold={player.gold}  "
        f"ascension={save.ascension}  act_index={save.current_act_index}"
    )
    print(f"saved rewards rng counter={player.rewards_rng.counter}")
    print(f"potion drop: {result.potion_drop}")
    for option in result.cards:
        suffix = "+" if option.upgraded else ""
        print(
            f"  {db.title(option.card)}{suffix}  "
            f"[{option.card.class_name}, {option.card.rarity}]"
        )
    print(f"offset after: {result.rarity_offset:.9f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
