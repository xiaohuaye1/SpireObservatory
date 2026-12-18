"""Card-reward and post-combat reward RNG simulation.

The functions in this module are derived from:
  * CardRarityOdds.Roll / RollWithoutChangingFutureOdds
  * CardFactory.CreateForReward / RollForRarity / RollForUpgrade
  * CardReward.Populate
  * PotionRewardOdds.Roll and the combat reward ordering

They model the base game without relic hooks that rewrite card/relic/potion
rewards.  See reverse_engineering/notes/REWARDS.md for the IL evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal

from .cards import Card
from .rng import Rng, f32

RoomType = Literal["monster", "elite", "boss", "shop"]
Rarity = Literal["Common", "Uncommon", "Rare"]

RARITY_MIN = f32(-0.05)
RARITY_MAX = f32(0.4)
RARITY_GROWTH_LOW_ASCENSION = f32(0.01)
RARITY_GROWTH_HIGH_ASCENSION = f32(0.005)
_POTION_STEP = f32(0.1)
_POTION_ELITE_BONUS = f32(0.25)

_BASE_ROOM_GOLD = {
    "monster": (10, 20),
    "elite": (35, 45),
    "boss": (100, 100),
}

_RARITY_CYCLE = ("Common", "Uncommon", "Rare")

# (Common, Uncommon, Rare) at ascension < 7.
_LOW_ASCENSION_ODDS = {
    "monster": (f32(0.6), f32(0.37), f32(0.03)),
    "elite": (f32(0.5), f32(0.4), f32(0.1)),
    "boss": (f32(0.0), f32(0.0), f32(1.0)),
    "shop": (f32(0.54), f32(0.37), f32(0.09)),
}
# (Common, Uncommon, Rare) at ascension >= 7 ("A7" branch of the getters).
_HIGH_ASCENSION_ODDS = {
    "monster": (f32(0.615), f32(0.37), f32(0.0149)),
    "elite": (f32(0.549), f32(0.4), f32(0.05)),
    "boss": (f32(0.0), f32(0.0), f32(1.0)),
    "shop": (f32(0.585), f32(0.37), f32(0.045)),
}


def card_rarity_odds(room_type: RoomType, ascension: int) -> tuple[float, float, float]:
    """Return (Common, Uncommon, Rare) base probabilities."""
    table = _HIGH_ASCENSION_ODDS if ascension >= 7 else _LOW_ASCENSION_ODDS
    return table[room_type]


def upgrade_odds_scale(ascension: int) -> float:
    """Per-act upgrade chance scaling (CardFactory.UpgradedCardOddScaling)."""
    return 0.125 if ascension >= 7 else 0.25


def rarity_growth(ascension: int) -> float:
    """CardRarityOdds.RarityGrowth: 0.005 at A7+, 0.01 below A7."""
    return (
        RARITY_GROWTH_HIGH_ASCENSION
        if ascension >= 7
        else RARITY_GROWTH_LOW_ASCENSION
    )


def _roll_from_odds(
    rng: Rng, odds: tuple[float, float, float], offset: float
) -> Rarity:
    """Roll a rarity using the exact rare/uncommon threshold checks."""
    _, uncommon, rare = odds
    rare_chance = f32(rare + offset)
    uncommon_chance = f32(uncommon)
    roll = rng.next_float(1.0)
    if roll < rare_chance:
        return "Rare"
    if roll < f32(uncommon_chance + rare_chance):
        return "Uncommon"
    return "Common"


def roll_encounter_rarity(
    rng: Rng,
    room_type: RoomType,
    offset: float,
    ascension: int,
    *,
    modify_future: bool = True,
) -> tuple[Rarity, float]:
    """Roll for a combat/encounter card reward.

    Returns the rarity and the offset after the roll.  A rare resets the
    offset to -0.05; any other rarity adds RarityGrowth (0.005 at A7+,
    0.01 below A7) up to 0.4.  Boss rolls use base odds.

    ``modify_future=True`` is CardRarityOdds.Roll: use and update the offset.
    ``modify_future=False`` is RollWithBaseOdds: ignore the offset and return
    it unchanged.  Use ``roll_encounter_rarity_without_changing_future`` for
    the separate RollWithoutChangingFutureOdds method.
    """
    odds = card_rarity_odds(room_type, ascension)
    effective_offset = (
        0.0
        if room_type == "boss" or not modify_future
        else f32(offset)
    )
    rarity = _roll_from_odds(rng, odds, effective_offset)
    if modify_future:
        if rarity == "Rare":
            new_offset = RARITY_MIN
        else:
            new_offset = f32(
                min(f32(offset + rarity_growth(ascension)), RARITY_MAX)
            )
    else:
        new_offset = f32(offset)
    return rarity, new_offset


def roll_encounter_rarity_without_changing_future(
    rng: Rng,
    room_type: RoomType,
    offset: float,
    ascension: int,
) -> Rarity:
    """CardRarityOdds.RollWithoutChangingFutureOdds: use offset, don't update."""
    return _roll_from_odds(
        rng, card_rarity_odds(room_type, ascension), f32(offset)
    )


# Alias used by the older exploratory scripts.
roll_rarity = roll_encounter_rarity


def roll_shop_rarity(rng: Rng, offset: float, ascension: int) -> Rarity:
    """Merchant rarity roll (RollWithoutChangingFutureOdds(Shop))."""
    return _roll_from_odds(
        rng, card_rarity_odds("shop", ascension), f32(offset)
    )


def _next_allowed_rarity(rolled: Rarity, available: Iterable[Rarity]) -> Rarity | None:
    allowed = set(available)
    if not allowed:
        return None
    idx = _RARITY_CYCLE.index(rolled)
    for step in range(1, 4):
        candidate = _RARITY_CYCLE[(idx + step) % 3]
        if candidate in allowed:
            return candidate
    return None


@dataclass(frozen=True)
class CardOption:
    card: Card
    upgraded: bool
    # Set by card-reward hooks such as Fresnel Lens, Glitter and Wing Charm.
    # The game allows at most one enchantment per card.
    enchantment: tuple[str, int] | None = None


@dataclass(frozen=True)
class CardRewardResult:
    options: list[CardOption]
    rarity_offset: float


def _available_reward_cards(pool: Iterable[Card], used: set[str]) -> list[Card]:
    return [
        c
        for c in pool
        if c.is_reward_rarity and c.class_name not in used
    ]


def roll_for_upgrade(
    rng: Rng,
    card: Card,
    *,
    base_odds: float,
    act_index: int,
    ascension: int,
) -> bool:
    """Consume one Rewards RNG draw and decide whether a card is upgraded.

    The roll is consumed even when the card is not upgradable.  Rare cards do
    not gain the per-act upgrade chance.  Standard card rewards call this with
    base_odds=0.
    """
    roll = rng.next_float(1.0)
    if not card.upgradable:
        return False
    if card.rarity == "Rare":
        odds = f32(base_odds)
    else:
        odds = f32(base_odds + act_index * upgrade_odds_scale(ascension))
    return roll <= odds


def generate_card_reward(
    rng: Rng,
    pool: Iterable[Card],
    room_type: RoomType,
    rarity_offset: float,
    *,
    ascension: int,
    act_index: int,
    count: int = 3,
    allow_upgrades: bool = True,
    fixed_rarity: Rarity | None = None,
    base_upgrade_odds: float = 0.0,
) -> CardRewardResult:
    """Generate one CardReward screen.

    ``fixed_rarity`` skips the rarity roll and is used by events such as
    Colorful Philosophers and Glass Eye.  Rarity fallback follows
    CardFactory.GetNextAllowedRarity (Common -> Uncommon -> Rare -> Common).
    The rarity offset update happens before fallback, matching the game.
    """
    pool = list(pool)
    used: set[str] = set()
    options: list[CardOption] = []
    offset = f32(rarity_offset)

    for _ in range(count):
        candidates = _available_reward_cards(pool, used)
        if not candidates:
            raise RuntimeError("no reward-eligible cards left in pool")
        if fixed_rarity is None:
            rolled, offset = roll_encounter_rarity(
                rng, room_type, offset, ascension
            )
            available = {c.rarity for c in candidates}
            rarity = rolled if rolled in available else _next_allowed_rarity(
                rolled, available  # type: ignore[arg-type]
            )
            if rarity is None:
                raise RuntimeError("no allowed rarity available")
        else:
            rarity = fixed_rarity
        same_rarity = [c for c in candidates if c.rarity == rarity]
        if not same_rarity:
            raise RuntimeError(
                f"reward pool has no {rarity} cards after exclusions"
            )
        card = same_rarity[rng.next_int(0, len(same_rarity))]
        used.add(card.class_name)
        upgraded = False
        if allow_upgrades:
            upgraded = roll_for_upgrade(
                rng,
                card,
                base_odds=base_upgrade_odds,
                act_index=act_index,
                ascension=ascension,
            )
        options.append(CardOption(card, upgraded))
    return CardRewardResult(options=options, rarity_offset=f32(offset))


def generate_colorful_screen(
    rng: Rng,
    pool: Iterable[Card],
    rarity: Rarity,
    *,
    ascension: int,
    act_index: int,
) -> CardRewardResult:
    """One Colorful Philosophers screen (fixed rarity, upgrades rolled)."""
    return generate_card_reward(
        rng,
        pool,
        "monster",  # unused when fixed_rarity is given
        -0.05,
        ascension=ascension,
        act_index=act_index,
        allow_upgrades=True,
        fixed_rarity=rarity,
    )


def generate_glasseye_screen(
    rng: Rng,
    pool: Iterable[Card],
    rarity: Rarity,
    *,
    ascension: int,
    act_index: int,
    count: int = 3,
) -> CardRewardResult:
    """One Glass Eye loot screen (fixed rarity, no upgrade roll)."""
    return generate_card_reward(
        rng,
        pool,
        "monster",
        -0.05,
        ascension=ascension,
        act_index=act_index,
        count=count,
        allow_upgrades=False,
        fixed_rarity=rarity,
    )


def roll_potion_drop(
    rng: Rng, potion_odds: float, room_type: str
) -> tuple[bool, float]:
    """PotionRewardOdds.Roll: elite bonus 0.25 * 0.5, then +/-0.1."""
    current = f32(potion_odds)
    bonus = _POTION_ELITE_BONUS if room_type == "elite" else f32(0.0)
    chance = f32(current + f32(bonus * f32(0.5)))
    roll = rng.next_float(1.0)
    if roll < chance:
        return True, f32(current - _POTION_STEP)
    return False, f32(current + _POTION_STEP)


def roll_potion(rng: Rng, potion_odds: float, room_type: str) -> tuple[bool, float]:
    """Backward-compatible name for :func:`roll_potion_drop`."""
    return roll_potion_drop(rng, potion_odds, room_type)


def combat_gold_range(room_type: str, ascension: int) -> tuple[int, int]:
    """EncounterModel.MinGoldReward/MaxGoldReward, inclusive.

    Ascension 3+ applies the 0.75 "poverty" multiplier.  The game truncates the
    double result to int, so A10 monster gold is 7..15 and elite is 26..33.
    """
    try:
        low, high = _BASE_ROOM_GOLD[room_type]
    except KeyError as exc:
        raise ValueError(f"unknown room type: {room_type}") from exc
    if ascension >= 3:
        low, high = int(low * 0.75), int(high * 0.75)
    return low, high


def treasure_gold(rng: Rng, ascension: int) -> int:
    """One treasure-room gold roll (OneOffSynchronizer.DoTreasureRoomRewards).

    It draws ``NextInt(42, 53)`` and applies the A3+ 0.75 multiplier, then
    truncates to int.
    """
    gold = rng.next_int(42, 53)
    if ascension >= 3:
        gold = int(gold * 0.75)
    return gold


@dataclass(frozen=True)
class CombatRewardResult:
    cards: list[CardOption]
    rarity_offset: float
    potion_drop: bool
    potion_odds: float
    elite_relic_rarity_roll: float | None
    gold: int | None


def simulate_combat_reward(
    rng: Rng,
    pool: Iterable[Card],
    room_type: RoomType,
    rarity_offset: float,
    potion_odds: float,
    *,
    ascension: int,
    act_index: int,
    card_count: int = 3,
    potion_forced: bool = False,
    gold_range: tuple[int, int] | None = None,
) -> CombatRewardResult:
    """Consume the complete post-combat RNG sequence.

    Order (validated against act-1 history):
      potion-drop roll, gold, optional potion rarity/pick, cards, elite relic
      rarity roll.

    ``gold_range`` is an inclusive min/max pair.  If omitted, the gold draw is
    consumed with an inert one-draw call because its range depends on the
    encounter; card/relic/potion results are unaffected.
    """
    if potion_forced:
        drop = True
    else:
        drop, potion_odds = roll_potion_drop(rng, potion_odds, room_type)

    if gold_range is not None:
        lo, hi = gold_range
        gold: int | None = rng.next_int(lo, hi + 1)
    else:
        gold = None
        rng.next_int(0, 2)

    if drop:
        rng.next_float(1.0)   # PotionReward rarity roll
        rng.next_int(0, 2)    # potion selection (one draw is what matters)

    cards = generate_card_reward(
        rng,
        pool,
        room_type,
        rarity_offset,
        ascension=ascension,
        act_index=act_index,
        count=card_count,
    )

    relic_roll = None
    if room_type == "elite":
        relic_roll = rng.next_float(1.0)

    return CombatRewardResult(
        cards=cards.options,
        rarity_offset=cards.rarity_offset,
        potion_drop=drop,
        potion_odds=f32(potion_odds),
        elite_relic_rarity_roll=relic_roll,
        gold=gold,
    )
