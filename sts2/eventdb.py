"""Generic event database.

The table covers every event class in the game, including ancient events and
deprecated/mock classes.  For events whose localization uses the normal
``EVENT.pages.PAGE.options.OPTION`` shape, all localized pages and option
titles/descriptions are available without needing to execute event code.
Some ancient/custom events generate options dynamically; those have no static
page entries and are marked accordingly in the database.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import data as data_paths


@dataclass(frozen=True)
class ActMembership:
    name: str
    index: int | None
    position: int | None = None


@dataclass(frozen=True)
class EventOptionDefinition:
    key: str
    title: str
    description: str


@dataclass(frozen=True)
class EventPageDefinition:
    name: str
    description: str = ""
    options: tuple[EventOptionDefinition, ...] = field(default_factory=tuple)

    def option(self, key: str) -> EventOptionDefinition:
        for option in self.options:
            if option.key == key:
                return option
        raise KeyError(key)


@dataclass(frozen=True)
class EventDefinition:
    id: str
    class_name: str
    entry: str
    kind: str
    title: str
    loc_table: str
    in_shared_pool: bool
    shared_position: int | None
    is_shared: bool
    acts: tuple[ActMembership, ...]
    has_custom_is_allowed: bool
    pages: tuple[EventPageDefinition, ...]

    @property
    def is_ancient(self) -> bool:
        return self.kind == "ancient"

    @property
    def act_names(self) -> tuple[str, ...]:
        return tuple(act.name for act in self.acts)

    @property
    def act_indexes(self) -> tuple[int, ...]:
        return tuple(
            sorted({act.index for act in self.acts if act.index is not None})
        )

    def page(self, name: str) -> EventPageDefinition:
        for page in self.pages:
            if page.name == name:
                return page
        raise KeyError(name)

    def has_static_pages(self) -> bool:
        return bool(self.pages)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "class_name": self.class_name,
            "entry": self.entry,
            "kind": self.kind,
            "title": self.title,
            "loc_table": self.loc_table,
            "in_shared_pool": self.in_shared_pool,
            "shared_position": self.shared_position,
            "is_shared": self.is_shared,
            "acts": [
                {
                    "name": act.name,
                    "index": act.index,
                    "position": act.position,
                }
                for act in self.acts
            ],
            "has_custom_is_allowed": self.has_custom_is_allowed,
            "pages": {
                page.name: {
                    "description": page.description,
                    "options": {
                        option.key: {
                            "title": option.title,
                            "description": option.description,
                        }
                        for option in page.options
                    }
                }
                for page in self.pages
            },
        }


class EventDatabase:
    def __init__(
        self,
        events: Iterable[EventDefinition],
        *,
        base: Path | None = None,
    ) -> None:
        self.events = list(events)
        self.base = base or data_paths.data_dir()
        self.by_id = {e.id: e for e in self.events}
        self.by_entry = {e.entry: e for e in self.events}
        self.by_class = {e.class_name: e for e in self.events}

    @classmethod
    def load(
        cls,
        path: str | Path | None = None,
        *,
        base: Path | None = None,
    ) -> "EventDatabase":
        root = base or data_paths.data_dir()
        selected = Path(path) if path is not None else root / "eventinfo.json"
        with selected.open(encoding="utf-8") as f:
            payload = json.load(f)
        events: list[EventDefinition] = []
        for item in payload.get("events", []):
            pages = tuple(
                EventPageDefinition(
                    name=page_name,
                    description=page.get("description", ""),
                    options=tuple(
                        EventOptionDefinition(
                            key=option_key,
                            title=option.get("title", ""),
                            description=option.get("description", ""),
                        )
                        for option_key, option in page.get("options", {}).items()
                    ),
                )
                for page_name, page in item.get("pages", {}).items()
            )
            events.append(
                EventDefinition(
                    id=item["id"],
                    class_name=item["class_name"],
                    entry=item["entry"],
                    kind=item["kind"],
                    title=item.get("title", ""),
                    loc_table=item.get("loc_table", "events"),
                    in_shared_pool=bool(item.get("in_shared_pool", False)),
                    shared_position=item.get("shared_position"),
                    is_shared=bool(item.get("is_shared", False)),
                    acts=tuple(
                        ActMembership(
                            name=act["name"],
                            index=act.get("index"),
                            position=act.get("position"),
                        )
                        for act in item.get("acts", [])
                    ),
                    has_custom_is_allowed=bool(
                        item.get("has_custom_is_allowed", False)
                    ),
                    pages=pages,
                )
            )
        return cls(events, base=root)

    def __len__(self) -> int:
        return len(self.events)

    def get(self, value: str) -> EventDefinition:
        for table in (self.by_id, self.by_entry, self.by_class):
            if value in table:
                return table[value]
        raise KeyError(value)

    def for_act(
        self,
        act_name: str,
        *,
        include_shared: bool = True,
        ancient: bool = False,
    ) -> list[EventDefinition]:
        """Return the events that can be drawn in the named act.

        The result preserves the order of the act class's ``AllEvents`` list
        (shared events follow in database order).  Act membership is a
        separate fact from ``EventDefinition.is_shared``; both are kept.
        """
        act_events = [
            event
            for event in self.events
            if event.is_ancient == ancient
            and any(act_member.name == act_name for act_member in event.acts)
        ]
        act_events.sort(
            key=lambda event: min(
                (
                    act_member.position
                    for act_member in event.acts
                    if act_member.name == act_name
                    and act_member.position is not None
                ),
                default=len(self.events),
            )
        )
        result = act_events
        if include_shared:
            shared = [
                event
                for event in self.events
                if event.is_ancient == ancient
                and event.in_shared_pool
                and event not in result
            ]
            shared.sort(
                key=lambda event: (
                    event.shared_position
                    if event.shared_position is not None
                    else len(self.events)
                )
            )
            result.extend(shared)
        return result
