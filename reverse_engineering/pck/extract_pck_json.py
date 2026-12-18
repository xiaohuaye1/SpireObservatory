#!/usr/bin/env python3
"""Extract JSON files embedded in Slay the Spire 2's Godot PCK.

Example:
    python reverse_engineering/pck/extract_pck_json.py \
        --pck ./SlayTheSpire2.pck \
        --out-dir data/localization \
        localization/zhs/cards.json localization/zhs/events.json

The file-table parsing uses the old Godot PCK v2 layout (entry name, then
64-bit offset and size, with the PCK payload base at header offset 24).
"""
from __future__ import annotations

import argparse
import json
import mmap
import os
import struct
from pathlib import Path


def extract_json_bytes(mm: mmap.mmap, path_in_pck: str) -> bytes:
    needle = path_in_pck.encode("utf-8")
    index = mm.find(needle)
    if index < 0:
        raise FileNotFoundError(path_in_pck)
    if index < 4:
        raise ValueError("unexpected PCK entry position")
    name_len = struct.unpack_from("<I", mm, index - 4)[0]
    # Layout: uint32 name_length (NUL included), name bytes, then two QWORDs.
    # Since index points at the first name byte, the QWORDs begin at
    # index + name_length.
    offset, size = struct.unpack_from("<QQ", mm, index + name_len)
    file_base = struct.unpack_from("<Q", mm, 24)[0]
    return bytes(mm[offset + file_base : offset + file_base + size])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pck",
        default=os.environ.get("STS2_PCK"),
        help="Godot PCK path (or STS2_PCK)",
    )
    parser.add_argument(
        "--out-dir",
        default="data/localization",
        help="output directory (default: data/localization)",
    )
    parser.add_argument("paths", nargs="+", help="paths inside the PCK")
    args = parser.parse_args()
    if not args.pck:
        parser.error("Specify --pck or set STS2_PCK to the game package file.")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(args.pck, "rb") as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            for path_in_pck in args.paths:
                raw = extract_json_bytes(mm, path_in_pck)
                obj = json.loads(raw.decode("utf-8"))
                stem = path_in_pck.replace("/", "_").rsplit(".", 1)[0]
                out = out_dir / f"{stem}.json"
                out.write_text(
                    json.dumps(obj, ensure_ascii=False, indent=1),
                    encoding="utf-8",
                )
                print(path_in_pck, "entries=", len(obj), "size=", len(raw), "->", out)
        finally:
            mm.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
