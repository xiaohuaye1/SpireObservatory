#!/usr/bin/env python3
"""Find UTF-8 text snippets around keys in a Godot PCK (debug helper)."""
from __future__ import annotations

import argparse
import mmap
import os
from pathlib import Path


def find_key(
    pck: Path, key: str, *, max_hits: int = 30, context: int = 240
) -> list[tuple[int, str]]:
    needle = ('"' + key + '"').encode("utf-8")
    hits: list[tuple[int, str]] = []
    with pck.open("rb") as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            pos = 0
            while len(hits) < max_hits:
                index = mm.find(needle, pos)
                if index == -1:
                    break
                segment = mm[index : index + context].split(b"\n", 1)[0]
                try:
                    text = segment.decode("utf-8")
                except UnicodeDecodeError:
                    text = repr(segment)
                hits.append((index, text))
                pos = index + 1
        finally:
            mm.close()
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pck",
        default=os.environ.get("STS2_PCK"),
        help="Godot PCK path (or STS2_PCK)",
    )
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    if not args.pck:
        parser.error("Specify --pck or set STS2_PCK to the game package file.")
    for key in args.keys:
        print("===", key, "===")
        for index, text in find_key(Path(args.pck), key):
            print(index, text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
