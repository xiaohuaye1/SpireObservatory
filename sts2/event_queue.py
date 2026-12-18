"""Event queue resolution for the current act.

This mirrors ``RoomSet.EnsureNextEventIsValid`` + ``ActModel.PullNextEvent``:
the saved queue is walked from ``events_visited``, skipping visited or
``IsAllowed == false`` events, then ``ModifyNextEvent`` hooks are applied and
the chosen event is added to ``VisitedEventIds``.  The pointer is not advanced
for the chosen event at pull time; the game does that when the event room is
marked visited, which :func:`mark_event_room_completed` implements.

The functions mutate the supplied ``RunView`` (which can be deep-copied per
branch).  They do not themselves apply event option effects; the initial-page
handlers for the implemented event batch live in :mod:`sts2.event_runtime`.
"""
from __future__ import annotations

from .event_conditions import EventEligibility
from .eventdb import EventDatabase, EventDefinition
from .hooks import HookEngine
from .runview import RunView

DEPRECATED_EVENT_ID = "EVENT.DEPRECATED_EVENT"


class EventQueueError(RuntimeError):
    pass


def _current_pool(run: RunView) -> list[str]:
    # RoomSet.FromSave filters DeprecatedEvent entries before indexing.
    return [
        event_id
        for event_id in run.act_event_ids
        if event_id != DEPRECATED_EVENT_ID
    ]


def pull_next_event(
    run: RunView,
    events: EventDatabase,
    eligibility: EventEligibility,
    hooks: HookEngine | None = None,
) -> EventDefinition:
    """Pull one event (without incrementing the room-completion pointer)."""
    pool = _current_pool(run)
    if not pool:
        raise EventQueueError("current act has an empty event pool")
    if hooks is None:
        hooks = HookEngine(run, relic_db=eligibility.relics)
    visited = set(run.events_seen)
    pointer = run.act_events_visited
    chosen: EventDefinition | None = None
    for _ in range(len(pool)):
        event_id = pool[pointer % len(pool)]
        try:
            event = events.get(event_id)
        except KeyError as exc:
            raise EventQueueError(
                f"event queue references unknown event {event_id}"
            ) from exc
        if event_id in visited:
            pointer += 1
            continue
        if not eligibility.is_allowed(event):
            pointer += 1
            continue
        chosen = event
        break
    run.act_events_visited = pointer
    if chosen is None:
        # The game logs that all unique events are exhausted and still pulls
        # NextEvent (at the now unchanged modulo index), allowing repetition.
        try:
            chosen = events.get(pool[pointer % len(pool)])
        except KeyError as exc:
            raise EventQueueError(
                f"event queue references unknown event "
                f"{pool[pointer % len(pool)]}"
            ) from exc
    modified_id = hooks.modify_next_event(chosen.id)
    if modified_id != chosen.id:
        try:
            chosen = events.get(modified_id)
        except KeyError as exc:
            raise EventQueueError(
                f"ModifyNextEvent returned unknown event {modified_id}"
            ) from exc
    # RunState.AddVisitedEvent stores a set; keep the save-style list unique.
    if chosen.id not in visited:
        run.events_seen.append(chosen.id)
    return chosen


def mark_event_room_completed(run: RunView) -> None:
    run.act_events_visited += 1


def resolve_event_sequence(
    run: RunView,
    events: EventDatabase,
    eligibility: EventEligibility,
    *,
    count: int,
    hooks: HookEngine | None = None,
) -> list[EventDefinition]:
    """Pull ``count`` future event rooms, marking each room completed.

    The caller is responsible for applying each event's option effects (and
    any HP/gold/deck changes) between returned events; those effects can
    change whether later events are allowed.
    """
    result: list[EventDefinition] = []
    for _ in range(count):
        event = pull_next_event(run, events, eligibility, hooks)
        result.append(event)
        mark_event_room_completed(run)
    return result
