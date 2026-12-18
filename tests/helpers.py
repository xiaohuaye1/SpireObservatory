from __future__ import annotations

from pathlib import Path

from sts2 import CardDatabase, CardPools, load_save

REPO_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = REPO_ROOT / "data" / "saves" / "current_run_mp.save"


def load_fixture():
    return load_save(SNAPSHOT), CardDatabase.load(), CardPools()
