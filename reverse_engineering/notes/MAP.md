# Map and unknown rooms

Relevant dumps: `map/dump_EnterMapPoint.txt`,
`map/dump_BuildRoomTypeBlacklist.txt`, `map/dump_RollRoomTypeFor.txt`,
`map/dump_UnknownMapPointOdds.txt`, `map/dump_MapPoint.txt`.

## Paths

`MapGraph.enumerate_paths` mirrors the saved map's `children` arrays and
reaches the boss.  Concrete maps and route counts belong in analysis output,
not in this reusable package.

## Unknown room selection

`UnknownMapPointOdds` stores non-event odds and an RNG.  Base odds:

* Monster 0.1
* Elite -1 (disabled)
* Treasure 0.02
* Shop 0.03

`Roll` builds the allowed set from keys + Event minus blacklist, defaults to
Event, and draws a single `NextFloat(1)` from the run-level
`unknown_map_point` RNG.  It selects a non-event room if the roll is below the
cumulative sum of the allowed non-negative non-event odds; otherwise Event.

`Hook.ModifyUnknownMapPointRoomTypes` is applied to the allowed set, and
`ModifyOddsIncreaseForUnrolledRoomType` changes the increment added to each
unrolled allowed room.  `sts2.mapgen.UnknownOdds.roll` accepts a
`HookEngine` for both hooks.

After selection, it iterates `_baseOdds`:

* chosen room -> odds reset to base
* every other **allowed** room -> odds += base
* disallowed rooms are unchanged

At `number_of_runs == 0` there are extra early-game tutorial rules in `Roll`;
they are not implemented by the current Python helper.

## Shop blacklist

`BuildRoomTypeBlacklist(historyEntry, currentPointChildren)` adds Shop when:

1. the previous history entry has a room of type Shop, or
2. every child of the **current** map point is a Shop.

The current-point children matter.  `sts2.mapgen` updates `previous_room`
along the simulated path and uses the current node's children.

The hook layer also models the map effects of Juzu Bracelet and Golden Compass
(and the Lantern Key's act-3 room override); future-act map **generation** is
still outside this package.
