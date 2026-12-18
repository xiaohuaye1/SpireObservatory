"""Executable event-option runtime.

This module contains the first batch of event handlers.  Each supported event
still reads its localized title/option text from :class:`EventDatabase`, but
the effects, dynamic-var RNG and option order are ported from the game's
event classes.

The runtime is deliberately narrow:

* only the initial page is executable; multi-page events are not in this
  batch,
* only events whose options are fully handled are registered,
* option effects that open a reward screen return populated
  :class:`PotionRewardSpec` values in ``EventOutcome.pending_rewards`` for the
  caller to offer/claim or skip,
* card-selection prompts and dynamic options are not modeled yet.

Event RNG is seeded exactly like ``EventModel.BeginEvent``.  Player RNG
(``player.rewards_rng``) is used by the handlers that call
``RelicFactory`` or ``PlayerRng.Rewards``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .eventdb import EventDatabase, EventDefinition
from .potions import PotionDatabase
from .relicfactory import RelicFactory
from .rewardspec import PotionRewardSpec, RewardSpec
from .runops import RunOperations
from .runview import CardInstance, RunView


class UnsupportedEventError(RuntimeError):
    """Raised when an event has not been ported to this runtime."""


@dataclass(frozen=True)
class EventChoice:
    key: str
    title: str
    description: str


@dataclass(frozen=True)
class EventOutcome:
    event_id: str
    class_name: str
    choice_key: str
    finished: bool
    player_dead: bool
    pending_rewards: tuple[RewardSpec, ...]
    description: str


@dataclass(frozen=True)
class _EventSpec:
    option_order: tuple[str, ...]
    handlers: Mapping[str, Callable[["EventRuntime"], None]]
    calculate: Callable[["EventRuntime"], None] | None = None


class EventRuntime:
    """One in-progress event for one player.

    Callers must clone the run before branching on options; the runtime mutates
    the supplied run view exactly where the game would mutate run state.
    """

    def __init__(
        self,
        run: RunView,
        event_id: str,
        player_index: int = 0,
        *,
        operations: RunOperations | None = None,
        cards: Any = None,
        hooks: Any = None,
        event_db: EventDatabase | None = None,
        potion_db: PotionDatabase | None = None,
        relic_db: Any = None,
    ) -> None:
        self.event_db = event_db or EventDatabase.load()
        self.event = self.event_db.get(event_id)
        spec = _SPECS.get(self.event.entry)
        if spec is None:
            raise UnsupportedEventError(
                f"{self.event.class_name} has no executable event handler"
            )
        self.ops = operations or RunOperations(
            run, cards=cards, hooks=hooks
        )
        self.run = self.ops.run
        self.player_index = int(player_index)
        self.player = self.run.player(self.player_index)
        self.potion_db = potion_db or PotionDatabase.load()
        self.relic_factory = RelicFactory(
            self.run, relic_db or self.ops.hooks.relic_db
        )
        self.rng = self.run.event_rng(
            self.event.id,
            self.player_index,
            is_shared=self.event.is_shared,
        )
        self.spec = spec
        self.values: dict[str, Any] = {}
        self.pending_rewards: list[RewardSpec] = []
        self.finished = False
        self.player_dead = False
        self.page = self.event.page("INITIAL")
        self.description = self.page.description

        option_defs = {}
        for key in spec.option_order:
            option_defs[key] = self.page.option(key)
        self.choices = tuple(
            EventChoice(
                key=key,
                title=option_defs[key].title,
                description=option_defs[key].description,
            )
            for key in spec.option_order
        )
        self._choice_keys = frozenset(spec.option_order)

        # EventModel.BeginEvent order: Rng, BeforeEventStarted, CalculateVars,
        # then initial options.  None of the handlers in this batch override
        # BeforeEventStarted.
        if spec.calculate is not None:
            spec.calculate(self)
        if self.player.current_hp <= 0:
            self.player_dead = True
            self.finished = True
            self.choices = ()

    @staticmethod
    def supported_entries() -> frozenset[str]:
        return frozenset(_SPECS)

    def choose(self, option_key: str) -> EventOutcome:
        if self.finished:
            raise RuntimeError("event is already finished")
        if option_key not in self._choice_keys:
            raise KeyError(option_key)
        handler = self.spec.handlers.get(option_key)
        if handler is None:
            raise UnsupportedEventError(
                f"{self.event.class_name} option {option_key} is not implemented"
            )
        handler(self)
        self.finished = True
        self.player_dead = self.player.current_hp <= 0
        description = ""
        try:
            description = self.event.page(option_key).description
        except KeyError:
            pass
        return EventOutcome(
            event_id=self.event.id,
            class_name=self.event.class_name,
            choice_key=option_key,
            finished=True,
            player_dead=self.player_dead,
            pending_rewards=tuple(self.pending_rewards),
            description=description,
        )

    # ------------------------------------------------------------- helpers
    def add_card(
        self, class_name: str, *, props: dict[str, Any] | None = None
    ) -> CardInstance:
        meta = self.ops.cards.get(class_name)
        card = CardInstance(id=meta.id, props=dict(props or {}))
        self.ops.add_card_to_deck(self.player_index, card)
        return card

    def obtain_relic(self, relic_id: str) -> None:
        self.ops.obtain_relic(self.player_index, relic_id)

    def pull_random_relic(self) -> None:
        relic = self.relic_factory.pull_next_relic_from_front(
            self.player_index
        )
        self.ops.obtain_relic(self.player_index, relic.id)

    def add_pending_potion(self, potion_id: str) -> None:
        self.pending_rewards.append(
            PotionRewardSpec(self.player_index, potion_id)
        )

    def random_potion_id(
        self, *, rarity: str | None = None
    ) -> str | None:
        options = self.potion_db.options_for(
            self.player.character or "",
            self.player.unlocked_epochs,
        )
        if rarity is not None:
            options = [
                potion for potion in options if potion.rarity == rarity
            ]
        if not options:
            return None
        index = self.player.rewards_rng.next_int(0, len(options))
        return options[index].id

    def add_random_pending_potion(
        self, *, rarity: str | None = None
    ) -> None:
        potion_id = self.random_potion_id(rarity=rarity)
        if potion_id is not None:
            self.add_pending_potion(potion_id)


# ------------------------------------------------------------------------
# CalculateVars ports


def _calc_this_or_that(runtime: EventRuntime) -> None:
    runtime.values["gold"] = runtime.rng.next_int(41, 69)


def _calc_sunken_treasury(runtime: EventRuntime) -> None:
    runtime.values["small_chest_gold"] = (
        60 + runtime.rng.next_int(0, 16) - 8
    )
    runtime.values["large_chest_gold"] = (
        333 + runtime.rng.next_int(0, 61) - 30
    )


def _calc_lost_wisp(runtime: EventRuntime) -> None:
    runtime.values["gold"] = 60 + runtime.rng.next_int(-15, 16)


# ------------------------------------------------------------------------
# Option handlers


def _bugslayer_extermination(runtime: EventRuntime) -> None:
    runtime.add_card("Exterminate")


def _bugslayer_squash(runtime: EventRuntime) -> None:
    runtime.add_card("Squash")


def _byrdonis_eat(runtime: EventRuntime) -> None:
    runtime.ops.gain_max_hp(runtime.player_index, 7)


def _byrdonis_take(runtime: EventRuntime) -> None:
    runtime.add_card("ByrdonisEgg")


def _drowning_bottle(runtime: EventRuntime) -> None:
    runtime.add_pending_potion("POTION.GLOWWATER_POTION")


def _drowning_climb(runtime: EventRuntime) -> None:
    runtime.ops.lose_max_hp(runtime.player_index, 13)
    runtime.obtain_relic("RELIC.FRESNEL_LENS")


def _hungry_big(runtime: EventRuntime) -> None:
    runtime.obtain_relic("RELIC.BIG_MUSHROOM")


def _hungry_fragrant(runtime: EventRuntime) -> None:
    runtime.obtain_relic("RELIC.FRAGRANT_MUSHROOM")


def _lostwisp_claim(runtime: EventRuntime) -> None:
    runtime.add_card("Decay")
    runtime.obtain_relic("RELIC.LOST_WISP")


def _lostwisp_search(runtime: EventRuntime) -> None:
    runtime.ops.gain_gold(
        runtime.player_index, runtime.values["gold"]
    )


def _potioncourier_grab(runtime: EventRuntime) -> None:
    for _ in range(3):
        runtime.add_pending_potion("POTION.FOUL_POTION")


def _potioncourier_ransack(runtime: EventRuntime) -> None:
    runtime.add_random_pending_potion(rarity="Uncommon")


def _sunken_first(runtime: EventRuntime) -> None:
    runtime.ops.gain_gold(
        runtime.player_index, runtime.values["small_chest_gold"]
    )


def _sunken_second(runtime: EventRuntime) -> None:
    runtime.ops.gain_gold(
        runtime.player_index, runtime.values["large_chest_gold"]
    )
    runtime.add_card("Greed")


def _legends_nab(runtime: EventRuntime) -> None:
    # SpoilsMap.AfterCreated sets SpoilsActIndex = 1.
    runtime.add_card("SpoilsMap", props={"SpoilsActIndex": 1})


def _legends_slowly(runtime: EventRuntime) -> None:
    runtime.ops.lose_hp(runtime.player_index, 8)
    potion_id = runtime.random_potion_id()
    # RewardsSet.Offer returns before offering when the player died, but the
    # potion identity was already selected in the handler.
    if potion_id is not None and runtime.player.current_hp > 0:
        runtime.add_pending_potion(potion_id)


def _this_plain(runtime: EventRuntime) -> None:
    runtime.ops.lose_hp(runtime.player_index, 6)
    runtime.ops.gain_gold(
        runtime.player_index, runtime.values["gold"]
    )


def _this_ornate(runtime: EventRuntime) -> None:
    runtime.pull_random_relic()
    runtime.add_card("Clumsy")


def _unrest_rest(runtime: EventRuntime) -> None:
    runtime.ops.heal(
        runtime.player_index,
        runtime.player.max_hp - runtime.player.current_hp,
    )
    runtime.add_card("PoorSleep")


def _unrest_kill(runtime: EventRuntime) -> None:
    runtime.ops.lose_max_hp(runtime.player_index, 8)
    runtime.pull_random_relic()


_SPECS: dict[str, _EventSpec] = {
    "BUGSLAYER": _EventSpec(
        ("EXTERMINATION", "SQUASH"),
        {
            "EXTERMINATION": _bugslayer_extermination,
            "SQUASH": _bugslayer_squash,
        },
    ),
    "BYRDONIS_NEST": _EventSpec(
        ("EAT", "TAKE"),
        {"EAT": _byrdonis_eat, "TAKE": _byrdonis_take},
    ),
    "DROWNING_BEACON": _EventSpec(
        ("BOTTLE", "CLIMB"),
        {"BOTTLE": _drowning_bottle, "CLIMB": _drowning_climb},
    ),
    "HUNGRY_FOR_MUSHROOMS": _EventSpec(
        ("BIG_MUSHROOM", "FRAGRANT_MUSHROOM"),
        {
            "BIG_MUSHROOM": _hungry_big,
            "FRAGRANT_MUSHROOM": _hungry_fragrant,
        },
    ),
    "LOST_WISP": _EventSpec(
        ("CLAIM", "SEARCH"),
        {"CLAIM": _lostwisp_claim, "SEARCH": _lostwisp_search},
        _calc_lost_wisp,
    ),
    "POTION_COURIER": _EventSpec(
        ("GRAB_POTIONS", "RANSACK"),
        {
            "GRAB_POTIONS": _potioncourier_grab,
            "RANSACK": _potioncourier_ransack,
        },
    ),
    "SUNKEN_TREASURY": _EventSpec(
        ("FIRST_CHEST", "SECOND_CHEST"),
        {
            "FIRST_CHEST": _sunken_first,
            "SECOND_CHEST": _sunken_second,
        },
        _calc_sunken_treasury,
    ),
    "THE_LEGENDS_WERE_TRUE": _EventSpec(
        ("NAB_THE_MAP", "SLOWLY_FIND_AN_EXIT"),
        {
            "NAB_THE_MAP": _legends_nab,
            "SLOWLY_FIND_AN_EXIT": _legends_slowly,
        },
    ),
    "THIS_OR_THAT": _EventSpec(
        ("PLAIN", "ORNATE"),
        {"PLAIN": _this_plain, "ORNATE": _this_ornate},
        _calc_this_or_that,
    ),
    "UNREST_SITE": _EventSpec(
        ("REST", "KILL"),
        {"REST": _unrest_rest, "KILL": _unrest_kill},
    ),
}
