"""Locate a profile and read only the two active save filenames."""
from __future__ import annotations

import os
import stat
from pathlib import Path

FILES = {"single": "current_run.save", "multi": "current_run_mp.save"}
MAX_SAVE = 4 * 1024 * 1024


def discover_default() -> Path | None:
    """Do not guess between Steam accounts or include an account ID in the build."""
    roaming = os.environ.get("APPDATA")
    if not roaming:
        return None
    steam = Path(roaming) / "SlayTheSpire2" / "steam"
    try:
        accounts = [p for p in steam.iterdir() if p.name.isdecimal() and p.is_dir()]
    except OSError:
        return None
    return accounts[0] / "profile1" / "saves" if len(accounts) == 1 else None


SAVE_DIR = discover_default()


def resolve_directory(value: str | None) -> Path | None:
    if value is None or value == "":
        return SAVE_DIR
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError("请输入有效的本地存档目录。")
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1].strip()
    if value[:9].upper() == "%APPDATA%" and value[9:10] in ("\\", "/"):
        value = os.environ.get("APPDATA", "") + value[9:]
    path = Path(value)
    if (not path.is_absolute() or value.startswith(("\\\\", "//")) or ".." in path.parts
            or any(ord(c) < 32 for c in value) or ":" in value[2:]):
        raise ValueError("请粘贴本地存档文件夹的完整路径。")
    if path.name.lower() in FILES.values():
        path = path.parent
    try:
        if path.is_dir():
            return path
    except OSError:
        pass
    raise ValueError("找不到这个文件夹，请检查路径和读取权限。")


class SaveChanged(ValueError):
    pass


def _version(st: os.stat_result) -> str:
    return f"{st.st_ino:x}-{st.st_mtime_ns:x}-{st.st_size:x}"


def _path(mode: str, directory: Path | None = None) -> Path:
    if not isinstance(mode, str) or mode not in FILES:
        raise ValueError("请选择单人或多人存档。")
    folder = directory or SAVE_DIR
    if folder is None:
        raise SaveChanged("请在设置中粘贴存档文件夹路径。")
    return folder / FILES[mode]


def status(mode: str, directory: Path | None = None) -> dict:
    try:
        path = _path(mode, directory)
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return {"error": "存档路径不是普通文件。"}
        return {"version": _version(st), "modified": int(st.st_mtime)}
    except FileNotFoundError:
        return {}
    except SaveChanged as exc:
        return {"error": str(exc)}
    except OSError:
        return {"error": "暂时无法访问存档目录，稍后自动重试。"}


def sources(directory: Path | None = None) -> dict:
    return {mode: status(mode, directory) for mode in FILES}


def read_active(mode: str, expected: str | None = None, *, directory: Path | None = None) -> tuple[str, dict]:
    path = _path(mode, directory)
    before = status(mode, directory)
    if not before.get("version"):
        raise SaveChanged(before.get("error", "未找到所选存档，等待游戏保存。"))
    if expected and expected != before["version"]:
        raise SaveChanged("游戏已更新存档，正在重新读取。")
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_SAVE + 1)
    except OSError as exc:
        raise SaveChanged("游戏可能正在写入存档，稍后自动重试。") from exc
    if len(data) > MAX_SAVE:
        raise ValueError("存档过大，超过 4 MB。")
    if not data or before != status(mode, directory):
        raise SaveChanged("游戏正在保存，稍后自动重试。")
    return data.decode("utf-8-sig"), before
