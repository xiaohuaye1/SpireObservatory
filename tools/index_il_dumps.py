#!/usr/bin/env python3
"""Regenerate reverse_engineering/il_dumps/INDEX.md from the categorized files."""
from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
IL_ROOT = REPO_ROOT / "reverse_engineering" / "il_dumps"

LABELS = {
    "rng": "RNG and RNG-set plumbing",
    "rewards": "Rewards, card creation, odds and gems",
    "shops": "Merchant generation and pricing",
    "map": "Map points, room creation and unknown-room selection",
    "events": "Events and event-card rewards",
    "cards": "Cards, card pools, card factory helpers and powers",
    "encounters": "Encounter definitions",
    "relics": "Relics and relic grab bags",
    "progression": "Epochs, unlocks and card unlock lists",
    "misc": "Miscellaneous helpers",
}


def main() -> int:
    categories = sorted(p.name for p in IL_ROOT.iterdir() if p.is_dir())
    lines = [
        "# IL dump index",
        "",
        "Raw metadata + IL captured with ``reverse_engineering/dumper/Dumper.dll``.",
        "These files are evidence for the formulas in `sts2/` and",
        "`reverse_engineering/notes/`; they are not needed at Python runtime.",
        "",
    ]
    for category in categories:
        files = sorted(p.name for p in (IL_ROOT / category).iterdir() if p.is_file())
        lines.append(f"## {category} — {LABELS.get(category, category)}")
        lines.append("")
        lines.extend(f"- `{name}`" for name in files)
        lines.append("")
    (IL_ROOT / "INDEX.md").write_text("\n".join(lines), encoding="utf-8")
    print("wrote", IL_ROOT / "INDEX.md", "categories=", len(categories))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
