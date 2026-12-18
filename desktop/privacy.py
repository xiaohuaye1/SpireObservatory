"""Check local project files and release archives without printing matched values."""
from __future__ import annotations

import io
import re
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
STEAM_ID = re.compile(rb"(?<![0-9])76561[0-9]{12}(?![0-9])")
LOCAL_PATH = re.compile(rb"[a-z]:/users/|/(?:appdata/roaming|steamapps/common)/")
BLOCKED_DIRS = {"artifacts", "saves", "test-profile", "ebwebview", "__pycache__"}


def normalize(data: bytes) -> bytes:
    # Windows resources commonly use UTF-16LE. JSON can escape backslashes.
    return data.replace(b"\0", b"").lower().replace(b"\\", b"/").replace(b"%5c", b"/")


def check_content(name: str, data: bytes) -> None:
    value = normalize(data)
    if STEAM_ID.search(value):
        raise ValueError(f"Possible Steam account ID in {name}")
    if b"/" not in value:
        return
    while b"//" in value:
        value = value.replace(b"//", b"/")
    root = normalize(str(ROOT).encode())
    if LOCAL_PATH.search(value) or (len(root) > 3 and (root + b"/" in value or value == root)):
        raise ValueError(f"Local installation or profile path in {name}")


def check_release(archive: ZipFile) -> None:
    """Inspect our build output, including the embedded Python library."""
    for entry in archive.infolist():
        name = entry.filename
        path = name.replace("\\", "/").lower()
        if (BLOCKED_DIRS.intersection(path.split("/")) or ".save." in path
                or path.endswith((".save", ".bak", ".log", "/local state"))):
            raise ValueError("Release includes a save, profile or temporary file")
        check_content("archive entry name", name.encode())
        data = archive.read(entry)
        if path.endswith(".zip"):
            with ZipFile(io.BytesIO(data)) as nested:
                check_release(nested)
        else:
            check_content(name, data)
