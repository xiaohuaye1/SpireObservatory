#!/usr/bin/env python3
r"""Extract relic/event/modifier/potion metadata from a decompiled sts2.dll tree.

The runtime library only needs the generated JSON files.  This helper requires
an ICSharpCode.Decompiler (ilspycmd) output tree; it does not execute the game.

Usage:
    python tools/extract_model_metadata.py --decompiled-dir ./decompiled
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

RELIC_MODEL_CLASS = re.compile(
    r"public\s+(?:sealed\s+|abstract\s+)?class\s+([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_.]+)"
)
EVENT_MODEL_CLASS = RELIC_MODEL_CLASS
TITLE_RE = re.compile(r"override\s+RelicRarity\s+Rarity\s*=>\s*RelicRarity\.(\w+)")
PROP_RE = re.compile(
    r"override\s+bool\s+(IsAllowedInShops|HasUponPickupEffect|IsStackable|AddsPet|SpawnsPets)\s*=>\s*(true|false)"
)
MERCHANT_COST_RE = re.compile(
    r"override\s+int\s+MerchantCost\s*=>\s*(\d+)\s*;"
)
RELIC_BASE_MERCHANT_COST = {
    "Common": 175,
    "Uncommon": 225,
    "Rare": 275,
    "Shop": 200,
    "Ancient": 999999999,
    "Starter": 999999999,
    "Event": 999999999,
    "None": 1,
}


def slugify(name: str) -> str:
    """StringHelper.Slugify for the CamelCase used by model class names.

    The .NET regex inserts a separator before an uppercase letter following
    any alphanumeric character, including another uppercase letter.  A plain
    non-overlapping regex misses the second boundary in runs like ``AB``.
    """
    text = name.strip()
    pieces: list[str] = []
    for index, char in enumerate(text):
        if (
            index > 0
            and char.isupper()
            and text[index - 1].isalnum()
        ):
            pieces.append("_")
        pieces.append(char)
    value = "".join(pieces).upper()
    value = re.sub(r"\s+", "_", value)
    return re.sub(r"[^A-Z0-9_]", "", value)


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def clean_text(value: object) -> str:
    # Keep localization markup but make the generated metadata safe for simple
    # terminals/loaders.
    return str(value).replace("\r\n", "\n").replace("\r", "\n")


def _class_block(text: str, class_name: str) -> str | None:
    """Return the body of a top-level class, including nested type bodies."""
    m = re.search(
        rf"public\s+(?:sealed\s+|abstract\s+)?class\s+{re.escape(class_name)}\b[^{{]*\{{",
        text,
    )
    if not m:
        return None
    start = m.end() - 1
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i]
    return None


def _brace_block_after(text: str, needle: str) -> str | None:
    """Return the first balanced {...} block occurring after ``needle``."""
    marker = text.find(needle)
    if marker < 0:
        return None
    start = text.find("{", marker)
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i]
    return None


def top_level_members(body: str) -> tuple[list[str], list[str]]:
    """Return top-level (depth 1) override method/property names."""
    methods: list[str] = []
    properties: list[str] = []
    lines = body.splitlines()
    for i, line in enumerate(lines):
        # Decompiler formatting is tab-indented; class members are one tab.
        if not line.startswith("\t") or line.startswith("\t\t"):
            continue
        if "override" not in line:
            continue
        signature = line.strip()
        # Block-bodied properties (DisplayAmount/ShowCounter/etc.) are split
        # over several lines; do not treat their accessor bodies as methods.
        if "(" in signature:
            m = re.search(
                r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", signature
            )
            if m:
                methods.append(m.group(1))
        elif "=>" in signature:
            m = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=>", signature)
            if m:
                properties.append(m.group(1))
        elif "{" not in signature:
            m = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*$", signature)
            if m:
                properties.append(m.group(1))
    return sorted(set(methods)), sorted(set(properties))


def saved_properties(body: str) -> list[str]:
    names: list[str] = []
    for m in re.finditer(
        r"\[SavedProperty\][^\n]*\n\s*(?:public|private|protected|internal)?[^\n{;]*\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:\{|\n)",
        body,
    ):
        names.append(m.group(1))
    return sorted(set(names))


def parse_relics(
    decompiled: Path, loc: dict, data_loc: Path
) -> list[dict]:
    relic_dir = decompiled / "MegaCrit.Sts2.Core.Models.Relics"
    result: list[dict] = []
    for path in sorted(relic_dir.glob("*.cs")):
        text = path.read_text(encoding="utf-8")
        m = RELIC_MODEL_CLASS.search(text)
        if not m or not m.group(2).endswith("RelicModel"):
            continue
        class_name = m.group(1)
        entry = slugify(class_name)
        body = _class_block(text, class_name) or ""
        methods, properties = top_level_members(body)
        rarity_match = TITLE_RE.search(text)
        rarity = rarity_match.group(1) if rarity_match else ""
        merchant_cost_match = MERCHANT_COST_RE.search(text)
        properties_map = {
            name: value for name, value in PROP_RE.findall(text)
        }
        result.append(
            {
                "id": f"RELIC.{entry}",
                "class_name": class_name,
                "entry": entry,
                "rarity": rarity,
                "merchant_cost": (
                    int(merchant_cost_match.group(1))
                    if merchant_cost_match
                    else RELIC_BASE_MERCHANT_COST.get(rarity, 1)
                ),
                "title": loc.get(f"{entry}.title", ""),
                "description": loc.get(f"{entry}.description", ""),
                "overrides": methods,
                "property_overrides": properties,
                "saved_properties": saved_properties(body),
                "is_allowed_in_shops": properties_map.get(
                    "IsAllowedInShops", "true"
                ),
                "has_upon_pickup_effect": properties_map.get(
                    "HasUponPickupEffect", "false"
                ),
                "is_stackable": properties_map.get("IsStackable", "false"),
                "adds_pet": properties_map.get("AddsPet", "false"),
                "spawns_pets": properties_map.get("SpawnsPets", "false"),
            }
        )
    return result


def parse_events(
    decompiled: Path,
    event_loc: dict,
    ancient_loc: dict,
) -> list[dict]:
    event_dir = decompiled / "MegaCrit.Sts2.Core.Models.Events"
    act_dir = decompiled / "MegaCrit.Sts2.Core.Models.Acts"
    model_db = decompiled / "MegaCrit.Sts2.Core.Models" / "ModelDb.cs"

    # Act membership from the act model classes.
    act_members: dict[str, list[dict]] = {}

    def add_act_member(
        class_name: str,
        act_name: str,
        act_index: int | None,
        position: int,
    ) -> None:
        entries = act_members.setdefault(class_name, [])
        for entry in entries:
            if entry["name"] == act_name and entry["position"] == position:
                return
        entries.append(
            {
                "name": act_name,
                "index": act_index,
                "position": position,
            }
        )

    for path in sorted(act_dir.glob("*.cs")):
        text = path.read_text(encoding="utf-8")
        act_name = path.stem
        idx_match = re.search(r"override\s+int\s+Index\s*=>\s*(\d+)", text)
        act_index = int(idx_match.group(1)) if idx_match else None
        for m in re.finditer(
            r"override\s+IEnumerable<EventModel>\s+AllEvents\s*=>[^;]*?\{(.*?)\};",
            text,
            re.S,
        ):
            for position, cls in enumerate(
                re.findall(r"ModelDb\.Event<([A-Za-z0-9_]+)>", m.group(1))
            ):
                add_act_member(cls, act_name, act_index, position)
        ancient_array_found = False
        for m in re.finditer(
            r"override\s+IEnumerable<AncientEventModel>\s+AllAncients\s*=>[^;]*?\{(.*?)\};",
            text,
            re.S,
        ):
            ancient_array_found = True
            for position, cls in enumerate(
                re.findall(
                    r"ModelDb\.AncientEvent<([A-Za-z0-9_]+)>", m.group(1)
                )
            ):
                add_act_member(cls, act_name, act_index, position)
        if not ancient_array_found:
            for m in re.finditer(
                r"override\s+IEnumerable<AncientEventModel>\s+AllAncients\s*=>[^;]*?ModelDb\.AncientEvent<([A-Za-z0-9_]+)>",
                text,
                re.S,
            ):
                add_act_member(m.group(1), act_name, act_index, 0)

    shared_events: set[str] = set()
    shared_ancients: set[str] = set()
    shared_events_order: list[str] = []
    shared_ancients_order: list[str] = []
    if model_db.exists():
        md = model_db.read_text(encoding="utf-8")
        shared_events_block = _brace_block_after(md, "AllSharedEvents")
        if shared_events_block:
            shared_events_order = re.findall(
                r"Event<([A-Za-z0-9_]+)>", shared_events_block
            )
            shared_events.update(shared_events_order)
        m = re.search(
            r"AllSharedAncients\s*=>[^;]*?;",
            md,
            re.S,
        )
        if m:
            shared_ancients_order = re.findall(
                r"AncientEvent<([A-Za-z0-9_]+)>", m.group(0)
            )
            shared_ancients.update(shared_ancients_order)

    # Localized page/option metadata.  The event and ancient tables both use
    # the same EVENT.pages.PAGE.options.OPTION.{title,description} shape.
    option_tables: dict[str, dict] = {
        "events": event_loc,
        "ancients": ancient_loc,
    }
    option_re = re.compile(
        r"^([A-Z0-9_]+)\.pages\.([^.]+)\.options\.([^.]+)\.(title|description)$"
    )
    page_description_re = re.compile(
        r"^([A-Z0-9_]+)\.pages\.([^.]+)\.description$"
    )
    pages: dict[str, dict[str, dict]] = {}
    page_descriptions: dict[str, dict[str, str]] = {}
    for loc in option_tables.values():
        for key, value in loc.items():
            m = option_re.match(key)
            if m:
                event_entry, page, option, field = m.groups()
                pages.setdefault(event_entry, {}).setdefault(
                    page, {}
                ).setdefault(option, {})[field] = clean_text(value)
                continue
            m = page_description_re.match(key)
            if m:
                event_entry, page = m.groups()
                page_descriptions.setdefault(event_entry, {})[
                    page
                ] = clean_text(value)

    result: list[dict] = []
    for path in sorted(event_dir.glob("*.cs")):
        text = path.read_text(encoding="utf-8")
        m = EVENT_MODEL_CLASS.search(text)
        if not m:
            continue
        class_name = m.group(1)
        base = m.group(2).split(".")[-1]
        if base not in ("EventModel", "AncientEventModel"):
            continue
        entry = slugify(class_name)
        kind = "ancient" if base == "AncientEventModel" else "event"
        loc_table = "events"
        loc_table_match = re.search(
            r'override\s+string\s+LocTable\s*=>\s*"([^"]+)"', text
        )
        if loc_table_match:
            loc_table = loc_table_match.group(1)
        loc = (
            ancient_loc
            if kind == "ancient" or loc_table == "ancients"
            else event_loc
        )
        title = loc.get(f"{entry}.title", "")
        options = pages.get(entry, {})
        descriptions = page_descriptions.get(entry, {})
        result.append(
            {
                "id": f"EVENT.{entry}",
                "class_name": class_name,
                "entry": entry,
                "kind": kind,
                "title": title,
                "loc_table": loc_table,
                "in_shared_pool": (
                    class_name in shared_events
                    or class_name in shared_ancients
                ),
                "shared_position": (
                    shared_events_order.index(class_name)
                    if class_name in shared_events_order
                    else (
                        shared_ancients_order.index(class_name)
                        if class_name in shared_ancients_order
                        else None
                    )
                ),
                "is_shared": bool(
                    re.search(
                        r"override\s+bool\s+IsShared\s*=>\s*true",
                        text,
                    )
                ),
                "acts": act_members.get(class_name, []),
                "has_custom_is_allowed": bool(
                    re.search(
                        r"override\s+bool\s+IsAllowed\s*\(", text
                    )
                ),
                "pages": {
                    page: {
                        "description": descriptions.get(page, ""),
                        "options": {
                            option: {
                                "title": data.get("title", ""),
                                "description": data.get("description", ""),
                            }
                            for option, data in sorted(opts.items())
                        }
                    }
                    for page, opts in sorted(
                        {
                            **{name: {} for name in descriptions},
                            **options,
                        }.items()
                    )
                },
            }
        )
    return result


def parse_modifiers(
    decompiled: Path, loc: dict
) -> list[dict]:
    mod_dir = decompiled / "MegaCrit.Sts2.Core.Models.Modifiers"
    result: list[dict] = []
    for path in sorted(mod_dir.glob("*.cs")):
        text = path.read_text(encoding="utf-8")
        m = re.search(
            r"public\s+(?:sealed\s+|abstract\s+)?class\s+([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_.]+)",
            text,
        )
        if not m:
            continue
        class_name = m.group(1)
        base = m.group(2).split(".")[-1]
        if base not in ("ModifierModel", "AbstractModel"):
            continue
        entry = slugify(class_name)
        body = _class_block(text, class_name) or ""
        methods, properties = top_level_members(body)
        result.append(
            {
                "id": f"MODIFIER.{entry}",
                "class_name": class_name,
                "entry": entry,
                "title": loc.get(f"{entry}.title", ""),
                "description": loc.get(f"{entry}.description", ""),
                "overrides": methods,
                "property_overrides": properties,
            }
        )
    return result


POTION_CHARACTER_POOLS = {
    "Ironclad": "IroncladPotionPool",
    "Silent": "SilentPotionPool",
    "Defect": "DefectPotionPool",
    "Regent": "RegentPotionPool",
    "Necrobinder": "NecrobinderPotionPool",
}


def parse_potions(decompiled: Path, loc: dict) -> list[dict]:
    potion_dir = decompiled / "MegaCrit.Sts2.Core.Models.Potions"
    result: list[dict] = []
    for path in sorted(potion_dir.glob("*.cs")):
        text = path.read_text(encoding="utf-8")
        m = re.search(
            r"public\s+(?:sealed\s+|abstract\s+)?class\s+([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_.]+)",
            text,
        )
        if not m or not m.group(2).endswith("PotionModel"):
            continue
        class_name = m.group(1)
        entry = slugify(class_name)
        rarity_match = re.search(
            r"override\s+PotionRarity\s+Rarity\s*=>\s*PotionRarity\.(\w+)",
            text,
        )
        generated_match = re.search(
            r"override\s+bool\s+CanBeGeneratedInCombat\s*=>\s*(true|false)",
            text,
        )
        result.append(
            {
                "id": f"POTION.{entry}",
                "class_name": class_name,
                "entry": entry,
                "rarity": rarity_match.group(1) if rarity_match else "",
                "title": loc.get(f"{entry}.title", ""),
                "description": loc.get(f"{entry}.description", ""),
                "can_be_generated_in_combat": (
                    generated_match.group(1) == "true"
                    if generated_match
                    else True
                ),
            }
        )
    return result


def _epoch_potion_data(
    epoch_class: str,
    epochs_dir: Path,
    class_to_id: dict[str, str],
) -> tuple[str | None, list[str]]:
    path = epochs_dir / f"{epoch_class}.cs"
    if not path.exists():
        return None, []
    text = path.read_text(encoding="utf-8")
    id_match = re.search(r'override\s+string\s+Id\s*=>\s*"([^"]+)"', text)
    potions = [
        class_to_id.get(class_name, f"POTION.{slugify(class_name)}")
        for class_name in re.findall(
            r"ModelDb\.Potion<([A-Za-z0-9_]+)>", text
        )
    ]
    return (id_match.group(1) if id_match else None), potions


def parse_potion_pools(
    decompiled: Path, potions: list[dict]
) -> dict:
    pool_dir = decompiled / "MegaCrit.Sts2.Core.Models.PotionPools"
    epochs_dir = decompiled / "MegaCrit.Sts2.Core.Timeline.Epochs"
    class_to_id = {p["class_name"]: p["id"] for p in potions}
    character_pools: dict[str, dict] = {}
    for character, pool_class in POTION_CHARACTER_POOLS.items():
        path = pool_dir / f"{pool_class}.cs"
        if not path.exists():
            raise FileNotFoundError(path)
        text = path.read_text(encoding="utf-8")
        epoch_match = re.search(r"IsEpochRevealed<([A-Za-z0-9_]+)>", text)
        if not epoch_match:
            raise RuntimeError(f"missing unlock epoch for {pool_class}")
        epoch_class = epoch_match.group(1)
        epoch_id, potion_ids = _epoch_potion_data(
            epoch_class, epochs_dir, class_to_id
        )
        character_pools[character] = {
            "unlock_epoch": epoch_id,
            "epoch_class": epoch_class,
            "potions": potion_ids,
        }

    shared_path = pool_dir / "SharedPotionPool.cs"
    shared_text = shared_path.read_text(encoding="utf-8")
    base_block = _brace_block_after(shared_text, "GenerateAllPotions")
    if base_block is None:
        raise RuntimeError("SharedPotionPool.GenerateAllPotions not found")
    shared_potions = [
        class_to_id.get(class_name, f"POTION.{slugify(class_name)}")
        for class_name in re.findall(
            r"ModelDb\.Potion<([A-Za-z0-9_]+)>", base_block
        )
    ]
    gates: list[dict] = []
    for epoch_class in re.findall(
        r"IsEpochRevealed<([A-Za-z0-9_]+)>", shared_text
    ):
        epoch_id, potion_ids = _epoch_potion_data(
            epoch_class, epochs_dir, class_to_id
        )
        gates.append(
            {
                "unlock_epoch": epoch_id,
                "epoch_class": epoch_class,
                "potions": potion_ids,
            }
        )
    return {
        "character_pools": character_pools,
        "shared_pool": {"potions": shared_potions, "gates": gates},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--decompiled-dir",
        required=True,
        help="ilspycmd project output directory",
    )
    parser.add_argument(
        "--out-dir",
        default=str(REPO_ROOT / "data"),
        help="data output directory (default: repo data)",
    )
    args = parser.parse_args()

    decompiled = Path(args.decompiled_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    loc_dir = REPO_ROOT / "data" / "localization"
    relic_loc = load_json(loc_dir / "localization_zhs_relics.json")
    event_loc = load_json(loc_dir / "localization_zhs_events.json")
    ancient_loc = load_json(loc_dir / "localization_zhs_ancients.json")
    modifier_loc = load_json(loc_dir / "localization_zhs_modifiers.json")
    potion_loc = load_json(loc_dir / "localization_zhs_potions.json")

    relics = parse_relics(decompiled, relic_loc, loc_dir)
    events = parse_events(decompiled, event_loc, ancient_loc)
    modifiers = parse_modifiers(decompiled, modifier_loc)
    potions = parse_potions(decompiled, potion_loc)
    potion_pools = parse_potion_pools(decompiled, potions)

    payloads = {
        "relicinfo.json": {"relics": relics},
        "eventinfo.json": {"events": events},
        "modifierinfo.json": {"modifiers": modifiers},
        "potioninfo.json": {
            "potions": potions,
            "character_pools": potion_pools["character_pools"],
            "shared_pool": potion_pools["shared_pool"],
        },
    }
    for filename, payload in payloads.items():
        path = out_dir / filename
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
        print(
            filename,
            len(
                payload.get(
                    "relics",
                    payload.get(
                        "events",
                        payload.get(
                            "modifiers", payload.get("potions", [])
                        ),
                    ),
                )
            ),
            "->",
            path,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
