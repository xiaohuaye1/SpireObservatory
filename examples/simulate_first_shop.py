#!/usr/bin/env python3
"""Simulate one normal fight followed by a normal merchant for player 0.

This matches the act-2 start route (4,1) -> (4,2).  It is an example of the
lower-level API, not a route planner.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sts2 import CardDatabase, CardPools, load_save  # noqa: E402
from sts2.rewards import simulate_combat_reward  # noqa: E402
from sts2.shops import generate_shop_card_stock  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", help="save path (default: bundled snapshot)")
    parser.add_argument("--player", type=int, default=0)
    args = parser.parse_args()
    save = load_save(args.save)
    db = CardDatabase.load()
    pools = CardPools()
    player = save.player(args.player)
    pool = pools.for_player(player, save, db)

    fight_rng = player.rewards_rng
    fight = simulate_combat_reward(
        fight_rng,
        pool,
        "monster",
        player.card_rarity_offset,
        player.potion_reward_odds,
        ascension=save.ascension,
        act_index=save.current_act_index,
    )
    print("Next monster reward:", [
        db.title(o.card) + ("+" if o.upgraded else "")
        for o in fight.cards
    ])

    stock = generate_shop_card_stock(
        fight_rng,
        player.shops_rng,
        pool,
        pools.colorless_for_player(player, save, db),
        card_rarity_offset=fight.rarity_offset,
        ascension=save.ascension,
    )
    print("Merchant colored cards:")
    for offer in stock.colored:
        sale = " (sale)" if offer.on_sale else ""
        print(
            f"  {db.title(offer.card)}  {offer.price}g{sale}  "
            f"[{offer.card.class_name}]"
        )
    print("Merchant colorless cards:")
    for offer in stock.colorless:
        print(
            f"  {db.title(offer.card)}  {offer.price}g  "
            f"[{offer.card.class_name}]"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
