"""Map-path enumeration and unknown-map-point resolution.

This module consumes the already generated ``saved_map`` from a run save.  It
does not generate new act maps (the map-generation RNG is a separate problem).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Iterator, TYPE_CHECKING

from .rng import Rng, f32

if TYPE_CHECKING:
    from .hooks import HookEngine

FIXED_MAP_TYPES = {
    "monster": "monster",
    "elite": "elite",
    "boss": "boss",
    "shop": "shop",
    "treasure": "treasure",
    "rest_site": "rest_site",
    "event": "event",
}

# RoomType enum: Event=6 is the implicit fallback and is not stored in
# UnknownMapPointOdds._baseOdds.
UNKNOWN_BASE_ODDS = {
    "monster": f32(0.1),
    "elite": f32(-1.0),
    "treasure": f32(0.02),
    "shop": f32(0.03),
}
UNKNOWN_ORDER = ("monster", "elite", "treasure", "shop")
UNKNOWN_ROOM_ORDER = {
    "monster": 1,
    "elite": 2,
    "treasure": 4,
    "shop": 5,
    "event": 6,
}


@dataclass(frozen=True)
class MapNode:
    col: int
    row: int
    raw_type: str

    @property
    def coord(self) -> tuple[int, int]:
        return (self.col, self.row)


@dataclass(frozen=True)
class ResolvedNode:
    col: int
    row: int
    raw_type: str
    room: str

    @property
    def coord(self) -> tuple[int, int]:
        return (self.col, self.row)


class MapGraph:
    def __init__(self, map_data: dict) -> None:
        self.raw = map_data
        self.points: dict[tuple[int, int], dict] = {
            (p["coord"]["col"], p["coord"]["row"]): p
            for p in map_data.get("points", [])
        }
        self.boss = (
            map_data["boss"]["coord"]["col"],
            map_data["boss"]["coord"]["row"],
        )
        second = (map_data.get("second_boss") or {}).get("coord")
        self.last_boss = (second["col"], second["row"]) if second else self.boss
        self.starts = sorted(
            (c["col"], c["row"]) for c in map_data.get("start_coords", [])
        )

    def node_type(self, coord: tuple[int, int]) -> str:
        if coord in (self.boss, self.last_boss):
            return "boss"
        return self.points[coord]["type"]

    def children(self, coord: tuple[int, int]) -> list[tuple[int, int]]:
        if coord == self.last_boss:
            return []
        if coord == self.boss:
            return [self.last_boss]
        point = self.points.get(coord)
        if not point:
            return []
        children = [
            (c["col"], c["row"]) for c in point.get("children", [])
        ]
        if not children:
            return [self.boss]
        return children

    def enumerate_paths(self) -> list[tuple[MapNode, ...]]:
        """All start-to-boss paths, including both endpoints."""
        paths: list[tuple[MapNode, ...]] = []

        def dfs(coord: tuple[int, int], acc: list[MapNode]) -> None:
            if coord == self.last_boss:
                paths.append(tuple(acc))
                return
            for child in self.children(coord):
                if child in (self.boss, self.last_boss) or child in self.points:
                    dfs(child, acc + [MapNode(*child, self.node_type(child))])

        for start in self.starts:
            ptype = self.points[start]["type"]
            dfs(start, [MapNode(*start, ptype)])
        return paths

    def children_are_all_shop(self, coord: tuple[int, int]) -> bool:
        children = self.children(coord)
        return bool(children) and all(
            self.node_type(c) == "shop" for c in children
        )


class UnknownOdds:
    """Mutable state equivalent to UnknownMapPointOdds."""

    def __init__(
        self,
        values: dict[str, float] | None = None,
        *,
        base: dict[str, float] | None = None,
    ) -> None:
        self.base = dict(UNKNOWN_BASE_ODDS)
        if base:
            self.base.update({k: f32(v) for k, v in base.items()})
        if values is None:
            self.values = dict(self.base)
        else:
            self.values = {
                k: f32(values.get(k, self.base[k])) for k in UNKNOWN_ORDER
            }

    def copy(self) -> "UnknownOdds":
        return UnknownOdds(self.values, base=self.base)

    def roll(
        self,
        rng: Rng,
        blacklist: Iterable[str] = (),
        *,
        hook_engine: "HookEngine | None" = None,
    ) -> str:
        blacklist = set(blacklist)
        allowed = {
            t for t in (*UNKNOWN_ORDER, "event") if t not in blacklist
        }
        if hook_engine is not None:
            allowed = hook_engine.modify_unknown_map_point_room_types(allowed)
        if not allowed:
            raise RuntimeError("unknown-map room type set is empty")
        # UnknownMapPointOdds chooses Event for the implicit remainder; when
        # Event is not in the set it uses the lowest RoomType enum value.
        chosen = (
            "event"
            if "event" in allowed
            else min(allowed, key=UNKNOWN_ROOM_ORDER.__getitem__)
        )
        roll = rng.next_float(1.0)
        cumulative = 0.0
        for room_type in UNKNOWN_ORDER:
            if room_type not in allowed:
                continue
            value = self.values.get(room_type, 0.0)
            if value < 0:
                continue
            cumulative = f32(cumulative + value)
            if roll <= cumulative:
                chosen = room_type
                break
        # UnknownMapPointOdds.Roll iterates _baseOdds.  A chosen type resets to
        # its base; each allowed, non-chosen type increases by its base value.
        for room_type, base_value in self.base.items():
            if chosen == room_type:
                self.values[room_type] = f32(base_value)
            elif room_type in allowed:
                increase = base_value
                if hook_engine is not None:
                    increase = (
                        hook_engine.modify_odds_increase_for_unrolled_room_type(
                            room_type, increase
                        )
                    )
                self.values[room_type] = f32(
                    self.values[room_type] + increase
                )
        return chosen


def resolve_path(
    graph: MapGraph,
    path: Iterable[MapNode],
    rng: Rng,
    odds: UnknownOdds | None = None,
    *,
    previous_room: str = "event",
    hook_engine: "HookEngine | None" = None,
) -> tuple[list[ResolvedNode], UnknownOdds]:
    """Resolve unknown nodes along a path.

    Blacklist rule from RunManager.BuildRoomTypeBlacklist: Shop is
    disallowed if the previous room was a shop, or if *every child of the
    current map point* is a shop.  (The current-point children are checked,
    not the previous point's children.)
    """
    odds = odds.copy() if odds is not None else UnknownOdds()
    resolved: list[ResolvedNode] = []
    prev = previous_room
    for node in path:
        if node.raw_type == "unknown":
            blacklist: set[str] = set()
            if prev == "shop":
                blacklist.add("shop")
            if graph.children_are_all_shop(node.coord):
                blacklist.add("shop")
            room = odds.roll(rng, blacklist, hook_engine=hook_engine)
        else:
            room = FIXED_MAP_TYPES[node.raw_type]
        resolved.append(
            ResolvedNode(node.col, node.row, node.raw_type, room)
        )
        prev = room
    return resolved, odds


def resolve_all_paths(
    graph: MapGraph,
    rng: Rng,
    odds: UnknownOdds | None = None,
    *,
    previous_room: str = "event",
    hook_engine: "HookEngine | None" = None,
) -> list[list[ResolvedNode]]:
    """Resolve every path from the same initial RNG/odds state.

    Use this when comparing hypothetical branches.  :func:`resolve_path`
    mutates the RNG and odds it receives, so it is intentionally not used
    directly for this loop.
    """
    results: list[list[ResolvedNode]] = []
    for path in graph.enumerate_paths():
        resolved, _ = resolve_path(
            graph,
            path,
            rng.copy(),
            odds.copy() if odds is not None else None,
            previous_room=previous_room,
            hook_engine=hook_engine,
        )
        results.append(resolved)
    return results
