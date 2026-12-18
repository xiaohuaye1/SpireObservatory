#!/usr/bin/env python3
"""Regenerate the Python-friendly Slay the Spire 2 data tables from sts2.dll.

The script uses the metadata/IL dumper in reverse_engineering/dumper and the
optional CardInfo reflection helper in reverse_engineering/reflection.

Examples:
    python tools/extract_game_data.py pools epochs --dll ./sts2.dll
    python tools/extract_game_data.py all --dll ./sts2.dll

The card-info step requires
reverse_engineering/reflection/CardInfo/CardInfo.dll. The helper resolves
dependencies relative to the sts2.dll supplied via --dll or STS2_DLL.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]

CHARACTER_POOLS = {
    "Ironclad": "MegaCrit.Sts2.Core.Models.CardPools.IroncladCardPool",
    "Silent": "MegaCrit.Sts2.Core.Models.CardPools.SilentCardPool",
    "Defect": "MegaCrit.Sts2.Core.Models.CardPools.DefectCardPool",
    "Regent": "MegaCrit.Sts2.Core.Models.CardPools.RegentCardPool",
    "Necrobinder": "MegaCrit.Sts2.Core.Models.CardPools.NecrobinderCardPool",
}
AUXILIARY_POOLS = {
    "Colorless": "MegaCrit.Sts2.Core.Models.CardPools.ColorlessCardPool",
    "Curse": "MegaCrit.Sts2.Core.Models.CardPools.CurseCardPool",
    "Status": "MegaCrit.Sts2.Core.Models.CardPools.StatusCardPool",
    "Event": "MegaCrit.Sts2.Core.Models.CardPools.EventCardPool",
    "Token": "MegaCrit.Sts2.Core.Models.CardPools.TokenCardPool",
}
# Card models that are not reachable through a normal card pool (event/quest
# cards).  They still appear in saves, so they must be in cardinfo.tsv.
EXTRA_CARD_CLASSES = (
    "ByrdonisEgg",
    "DeprecatedCard",
    "Dowsing",
    "LanternKey",
    "SpoilsMap",
)
CARD_RE = re.compile(
    r"ModelDb\.Card<MegaCrit\.Sts2\.Core\.Models\.Cards\.([^>]+)>"
)
EPOCH_REF_RE = re.compile(
    r"MegaCrit\.Sts2\.Core\.Timeline\.Epochs\.([A-Za-z0-9_]+Epoch)"
)
EPOCH_ID_RE = re.compile(r"^([A-Za-z]+)(\d+)Epoch$")


def _dotnet_executable(explicit: str | None) -> str:
    candidates = [explicit, shutil.which("dotnet")]
    if os.environ.get("ProgramFiles"):
        candidates.append(str(Path(os.environ["ProgramFiles"]) / "dotnet" / "dotnet.exe"))
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise FileNotFoundError("dotnet was not found; pass --dotnet")


def run_dumper(dll: Path, args: list[str], dotnet: str) -> str:
    dumper = REPO_ROOT / "reverse_engineering" / "dumper" / "Dumper.dll"
    proc = subprocess.run(
        [dotnet, str(dumper), str(dll), *args],
        capture_output=True,
        check=False,
    )
    text = proc.stdout.decode("utf-8", errors="replace")
    if proc.returncode:
        err = proc.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"Dumper failed ({proc.returncode}): {err}\n{text[-2000:]}")
    return text


def parse_model_cards(text: str) -> list[str]:
    """Return card class names in first-seen order, de-duplicated."""
    seen: set[str] = set()
    cards: list[str] = []
    for name in CARD_RE.findall(text):
        if name not in seen:
            seen.add(name)
            cards.append(name)
    return cards


def epoch_id(epoch_type: str) -> str:
    """Necrobinder2Epoch -> NECROBINDER2_EPOCH."""
    m = EPOCH_ID_RE.match(epoch_type)
    if not m:
        return re.sub(r"(?<!^)(?=[A-Z])", "_", epoch_type).upper()
    return f"{m.group(1).upper()}{m.group(2)}_EPOCH"


def pool_epoch_refs(dll: Path, pool_type: str, dotnet: str) -> list[str]:
    text = run_dumper(dll, ["method", pool_type, "FilterThroughEpochs", "--il"], dotnet)
    names: list[str] = []
    for name in EPOCH_REF_RE.findall(text):
        if name not in names:
            names.append(name)
    return names


def generate_pools_and_epochs(
    dll: Path, dotnet: str, out_root: Path, write_epochs: bool = True
) -> None:
    pools_dir = out_root / "pools"
    (pools_dir / "characters").mkdir(parents=True, exist_ok=True)
    (pools_dir / "auxiliary").mkdir(parents=True, exist_ok=True)
    epochs_dir = out_root / "epochs"
    epochs_dir.mkdir(parents=True, exist_ok=True)

    index: dict[str, dict] = {"characters": {}, "auxiliary": {}}
    all_cards: set[str] = set()
    all_epochs: dict[str, list[str]] = {}

    for kind, pools in (("characters", CHARACTER_POOLS), ("auxiliary", AUXILIARY_POOLS)):
        for name, full_type in pools.items():
            text = run_dumper(dll, ["method", full_type, "GenerateAllCards", "--il"], dotnet)
            cards = parse_model_cards(text)
            if not cards:
                raise RuntimeError(f"No cards parsed for {full_type}")
            epoch_refs = pool_epoch_refs(dll, full_type, dotnet)
            epochs = [epoch_id(e) for e in epoch_refs]
            if len(set(epochs)) != len(epochs):
                raise RuntimeError(f"Duplicate epoch references for {full_type}: {epochs}")
            path = pools_dir / kind / f"{name}.txt"
            path.write_text("\n".join(cards) + "\n", encoding="utf-8")
            index[kind][name] = {
                "pool_class": full_type,
                "file": f"pools/{kind}/{name}.txt",
                "cards": len(cards),
                "epochs": epochs,
            }
            all_cards.update(cards)
            print(f"{kind}/{name}: {len(cards)} cards, {len(epochs)} epoch filters")

            if write_epochs:
                for epoch_type in epoch_refs:
                    eid = epoch_id(epoch_type)
                    full_epoch = (
                        "MegaCrit.Sts2.Core.Timeline.Epochs." + epoch_type
                    )
                    etext = run_dumper(dll, ["method", full_epoch, "get_Cards", "--il"], dotnet)
                    ecards = parse_model_cards(etext)
                    if eid not in all_epochs:
                        all_epochs[eid] = ecards
                        (epochs_dir / f"{eid}.txt").write_text(
                            "\n".join(ecards) + ("\n" if ecards else ""),
                            encoding="utf-8",
                        )
                        print(f"  epoch {eid}: {len(ecards)} cards")

    (pools_dir / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if write_epochs:
        (epochs_dir / "index.json").write_text(
            json.dumps(
                {eid: len(cards) for eid, cards in sorted(all_epochs.items())},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    names_file = out_root / "card_names.txt"
    all_cards.update(EXTRA_CARD_CLASSES)
    names_file.write_text(
        "\n".join(sorted(all_cards)) + "\n", encoding="utf-8"
    )
    print(f"wrote {names_file} ({len(all_cards)} unique cards)")


def generate_cardinfo(
    dll: Path, dotnet: str, out_root: Path, cardinfo_dll: Path | None = None
) -> None:
    """Run CardInfo.dll over the union of all card names and clean its TSV."""
    names_file = out_root / "card_names.txt"
    if not names_file.exists():
        raise FileNotFoundError(
            f"{names_file} does not exist; run the pools step first"
        )
    extra_names = {
        line.strip()
        for line in names_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    extra_names.update(EXTRA_CARD_CLASSES)
    names_file.write_text(
        "\n".join(sorted(extra_names)) + "\n", encoding="utf-8"
    )
    tool = cardinfo_dll or (
        REPO_ROOT
        / "reverse_engineering"
        / "reflection"
        / "CardInfo"
        / "CardInfo.dll"
    )
    proc = subprocess.run(
        [dotnet, str(tool), str(dll), str(names_file)],
        capture_output=True,
        check=False,
    )
    if proc.returncode:
        err = proc.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"CardInfo failed ({proc.returncode}): {err}")
    text = proc.stdout.decode("utf-8", errors="replace")

    header: list[str] | None = None
    rows: list[tuple[str, ...]] = []
    for line in text.splitlines():
        fields = line.split("\t")
        if not fields or not fields[0]:
            continue
        if fields[0] == "className":
            header = fields
            continue
        if header is None:
            # Older CardInfo.dll builds emitted exactly six columns.
            if len(fields) != 6:
                continue
            header = [
                "className",
                "id",
                "rarity",
                "type",
                "multiplayer",
                "upgradable",
            ]
        fields = (fields + [""] * len(header))[: len(header)]
        cls, cid = fields[0], fields[1]
        if not cid.startswith("CARD.") or "." in cls:
            continue
        rows.append(tuple(fields))
    if header is None:
        raise RuntimeError("CardInfo output did not contain a header row")
    rows.sort(key=lambda r: r[0])
    out = out_root / "cardinfo.tsv"
    with out.open("w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(header) + "\n")
        for row in rows:
            f.write("\t".join(row) + "\n")
    print(f"wrote {out} ({len(rows)} cards)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dll",
        default=os.environ.get("STS2_DLL"),
        help="Path to sts2.dll (or set STS2_DLL)",
    )
    parser.add_argument("--dotnet", help="Path to dotnet executable")
    parser.add_argument(
        "--out", default=str(REPO_ROOT / "data"), help="Data output directory"
    )
    parser.add_argument(
        "--cardinfo-dll",
        help="Optional CardInfo.dll path (defaults to the bundled reflection helper)",
    )
    parser.add_argument(
        "steps",
        nargs="*",
        choices=["pools", "epochs", "cardinfo", "all"],
        default=["all"],
        help="Data tables to regenerate (default: all)",
    )
    args = parser.parse_args(argv)
    if not args.dll:
        parser.error("--dll is required (or set STS2_DLL)")
    dll = Path(args.dll)
    if not dll.exists():
        parser.error(f"DLL not found: {dll}")
    dotnet = _dotnet_executable(args.dotnet)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if args.steps == ["all"]:
        args.steps = ["pools", "epochs", "cardinfo"]
    if "pools" in args.steps or "epochs" in args.steps:
        generate_pools_and_epochs(
            dll,
            dotnet,
            out,
            write_epochs=("epochs" in args.steps) or ("all" in args.steps),
        )
    if "cardinfo" in args.steps:
        generate_cardinfo(
            dll, dotnet, out, Path(args.cardinfo_dll) if args.cardinfo_dll else None
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
