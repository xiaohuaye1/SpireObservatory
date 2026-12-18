"""Mutable-but-cloneable snapshots used by hook and event simulation.

``load_save`` returns a read-only view of the JSON save.  The objects here
carry the parts of the run that the hook layer needs to mutate (relic
properties, deck cards, RNG streams), in a form that can be deep-copied for
branch search.  They are intentionally a view, not a replacement for
the full save schema.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .cardcreation import CHARACTER_POOL_ORDER, CHARACTER_UNLOCK_EPOCHS
from .hashing import MASK64, deterministic_hash
from .rng import Rng
from .encounters import EncounterQueue
from .save import CHARACTER_POOLS, SaveFile


def saved_properties(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Flatten a ``SavedProperties`` object into {name: value}."""
    if not raw:
        return {}
    result: dict[str, Any] = {}
    for group in (
        "ints",
        "bools",
        "strings",
        "model_ids",
        "int_arrays",
        "cards",
        "card_arrays",
    ):
        for item in raw.get(group, []) or []:
            result[str(item["name"])] = item.get("value")
    return result


@dataclass
class CardInstance:
    id: str
    upgrade_level: int = 0
    enchantment_id: str | None = None
    enchantment_amount: int = 0
    props: dict[str, Any] = field(default_factory=dict)
    floor_added_to_deck: int | None = None

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> "CardInstance":
        enchantment = raw.get("enchantment") or {}
        return cls(
            id=str(raw.get("id", "")),
            upgrade_level=int(raw.get("current_upgrade_level", 0) or 0),
            enchantment_id=enchantment.get("id"),
            enchantment_amount=int(enchantment.get("amount", 0) or 0),
            props=saved_properties(raw.get("props")),
            floor_added_to_deck=raw.get("floor_added_to_deck"),
        )

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]

    @property
    def upgraded(self) -> bool:
        return self.upgrade_level > 0


@dataclass
class RelicInstance:
    id: str
    props: dict[str, Any] = field(default_factory=dict)
    floor_added_to_deck: int | None = None
    status: str = "Normal"

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> "RelicInstance":
        return cls(
            id=str(raw.get("id", "")),
            props=saved_properties(raw.get("props")),
            floor_added_to_deck=raw.get("floor_added_to_deck"),
        )

    def prop(self, name: str, default: Any = None) -> Any:
        return self.props.get(name, default)

    def set_prop(self, name: str, value: Any) -> None:
        self.props[name] = value

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]


@dataclass
class PotionInstance:
    id: str
    slot_index: int | None = None
    props: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> "PotionInstance":
        return cls(
            id=str(raw.get("id", "")),
            slot_index=raw.get("slot_index"),
            props=saved_properties(raw.get("props")),
        )

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]


@dataclass
class ModifierInstance:
    id: str
    props: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> "ModifierInstance":
        return cls(
            id=str(raw.get("id", "")),
            props=saved_properties(raw.get("props")),
        )

    @property
    def short_id(self) -> str:
        return self.id.rsplit(".", 1)[-1]


@dataclass
class PlayerView:
    index: int
    net_id: int | None
    character_id: str
    character: str | None
    gold: int
    current_hp: int
    max_hp: int
    max_energy: int
    deck: list[CardInstance]
    relics: list[RelicInstance]
    potions: list[PotionInstance]
    max_potion_slots: int
    number_of_runs: int
    unlocked_epochs: set[str]
    rewards_rng_seed: int
    rewards_rng: Rng
    shops_rng: Rng
    transformations_rng: Rng
    relic_grab_bag: dict[str, Any]
    is_local: bool = False
    card_rarity_offset: float = -0.05
    potion_reward_odds: float = 0.4
    extra_fields: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_save(cls, save: SaveFile, index: int, *, is_local: bool) -> "PlayerView":
        state = save.player(index)
        raw = state.raw
        return cls(
            index=index,
            net_id=raw.get("net_id"),
            character_id=state.character_id,
            character=CHARACTER_POOLS.get(state.character_id),
            gold=state.gold,
            current_hp=state.current_hp,
            max_hp=state.max_hp,
            max_energy=int(raw.get("max_energy", 0)),
            deck=[
                CardInstance.from_raw(card) for card in raw.get("deck", [])
            ],
            relics=[
                RelicInstance.from_raw(relic) for relic in raw.get("relics", [])
            ],
            potions=[
                PotionInstance.from_raw(potion)
                for potion in raw.get("potions", [])
            ],
            max_potion_slots=int(raw.get("max_potion_slot_count", 0)),
            number_of_runs=state.number_of_runs,
            unlocked_epochs=state.unlocked_epochs,
            rewards_rng_seed=state.rng_seed,
            rewards_rng=state.rewards_rng,
            shops_rng=state.shops_rng,
            transformations_rng=state.transformations_rng,
            relic_grab_bag=copy.deepcopy(raw.get("relic_grab_bag", {})),
            is_local=is_local,
            card_rarity_offset=state.card_rarity_offset,
            potion_reward_odds=state.potion_reward_odds,
            extra_fields=copy.deepcopy(raw.get("extra_fields", {})),
        )

    def relic(self, relic_id: str) -> RelicInstance | None:
        for relic in self.relics:
            if relic.id == relic_id or relic.short_id == relic_id:
                return relic
        return None

    def has_relic(self, relic_id: str) -> bool:
        return self.relic(relic_id) is not None

    def relic_prop(self, relic_id: str, prop: str, default: Any = None) -> Any:
        relic = self.relic(relic_id)
        return default if relic is None else relic.props.get(prop, default)

    def set_relic_prop(
        self, relic_id: str, prop: str, value: Any, default: Any = None
    ) -> Any:
        relic = self.relic(relic_id)
        if relic is None:
            return default
        relic.props[prop] = value
        return value

    def card(self, card_id: str) -> CardInstance | None:
        for card in self.deck:
            if card.id == card_id or card.short_id == card_id:
                return card
        return None

    def has_card(self, card_id: str) -> bool:
        return self.card(card_id) is not None

    @property
    def card_shop_removals_used(self) -> int:
        return int(self.extra_fields.get("card_shop_removals_used", 0))

    @property
    def unlocked_character_pools(self) -> tuple[str, ...]:
        """UnlockState.CharacterCardPools in ModelDb.AllCharacters order."""
        result = ["Ironclad"]
        for character in CHARACTER_POOL_ORDER[1:]:
            if CHARACTER_UNLOCK_EPOCHS[character] in self.unlocked_epochs:
                result.append(character)
        return tuple(result)


@dataclass
class RunView:
    seed_string: str
    seed: int
    current_act_index: int
    act_count: int
    ascension: int
    game_mode: str
    modifiers: list[str]
    total_floor: int
    players: list[PlayerView]
    run_rngs: dict[str, Rng]
    events_seen: list[str]
    current_room_type: str | None = None
    local_player_index: int = 0
    act_event_ids: list[str] = field(default_factory=list)
    act_events_visited: int = 0
    shared_relic_grab_bag: dict[str, Any] = field(default_factory=dict)
    modifier_instances: list[ModifierInstance] = field(default_factory=list)
    encounters: EncounterQueue = field(default_factory=EncounterQueue)

    @classmethod
    def from_save(
        cls, save: SaveFile, *, local_player_index: int = 0
    ) -> "RunView":
        act = save.act()
        rooms = act.raw.get("rooms", {})
        players = [
            PlayerView.from_save(
                save, i, is_local=(i == local_player_index)
            )
            for i in range(len(save.players))
        ]
        return cls(
            seed_string=save.run_seed_string,
            seed=save.run_seed,
            current_act_index=save.current_act_index,
            act_count=len(save.acts),
            encounters=EncounterQueue.from_save(save),
            ascension=save.ascension,
            game_mode=str(save.raw.get("game_mode", "")),
            modifiers=save.modifiers,
            total_floor=save.total_floor,
            players=players,
            run_rngs={name: save.run_rng(name) for name in save.run_rngs()},
            events_seen=list(save.events_seen),
            local_player_index=local_player_index,
            # RoomSet.FromSave drops DeprecatedEvent entries before indexing
            # the saved events_visited counter.
            act_event_ids=[
                str(x)
                for x in rooms.get("event_ids", [])
                if str(x) != "EVENT.DEPRECATED_EVENT"
            ],
            act_events_visited=int(rooms.get("events_visited", 0)),
            shared_relic_grab_bag=copy.deepcopy(
                save.raw.get("shared_relic_grab_bag", {})
            ),
            modifier_instances=[
                ModifierInstance.from_raw(entry)
                for entry in save.raw.get("modifiers", [])
            ],
        )

    def __post_init__(self) -> None:
        if any(not isinstance(rng, Rng) for rng in self.run_rngs.values()):
            raise TypeError("run_rngs must contain Rng objects")

    @property
    def is_multiplayer(self) -> bool:
        return len(self.players) > 1

    @property
    def local_player(self) -> PlayerView:
        return self.players[self.local_player_index]

    def player(self, index: int) -> PlayerView:
        return self.players[index]

    def modifier_instance(
        self, modifier_id: str
    ) -> ModifierInstance | None:
        short = modifier_id.rsplit(".", 1)[-1]
        for instance in self.modifier_instances:
            if instance.id == modifier_id or instance.short_id == short:
                return instance
        return None

    def add_modifier(
        self,
        modifier_id: str,
        props: dict[str, Any] | None = None,
    ) -> None:
        """Add a run modifier plus its saved properties to a cloned view."""
        self.modifiers.append(modifier_id)
        self.modifier_instances.append(
            ModifierInstance(modifier_id, dict(props or {}))
        )

    def run_rng(self, name: str) -> Rng:
        return self.run_rngs[name]

    def event_rng(
        self,
        event_id: str,
        owner_index: int = 0,
        *,
        is_shared: bool = False,
    ) -> Rng:
        entry = event_id.rsplit(".", 1)[-1]
        slot = 0 if is_shared else owner_index
        seed = (self.seed + slot + deterministic_hash(entry)) & MASK64
        return Rng.from_seed(seed)

    def player_model_rng(
        self, owner_index: int, model_id: str, mixin: int = 0
    ) -> Rng:
        entry = model_id.rsplit(".", 1)[-1]
        seed = (
            self.seed + owner_index + deterministic_hash(entry) + mixin
        ) & MASK64
        return Rng.from_seed(seed)

    def encounter_rng(
        self, encounter_id: str, total_floor: int | None = None
    ) -> Rng:
        entry = encounter_id.rsplit(".", 1)[-1]
        floor = self.total_floor if total_floor is None else total_floor
        seed = (self.seed + floor + deterministic_hash(entry)) & MASK64
        return Rng.from_seed(seed)

    @property
    def is_combat_room(self) -> bool:
        return self.current_room_type in ("monster", "elite", "boss")
