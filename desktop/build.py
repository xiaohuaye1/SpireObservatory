"""Create a portable x64 release using the installed CPython 3.14 and .NET Framework."""
from __future__ import annotations

import hashlib
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

if __package__:
    from .privacy import check_release
else:
    from privacy import check_release

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / "artifacts" / "windows"
NAME = "尖塔观星台"
RELEASE = ROOT / f"{NAME}-v1.2.1-Windows-x64.zip"
# Microsoft.Web.WebView2 1.0.3537.50, official NuGet package.
SDK = BUILD / "webview2.nupkg"
SDK_HASH = "5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa"
FRAMEWORK = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
CSC = FRAMEWORK / "csc.exe"


def install_runtime(runtime: Path):
    if sys.version_info[:2] != (3, 14) or sys.maxsize < 2**32 or sys.platform != "win32":
        raise RuntimeError("Use CPython 3.14 for Windows x64")
    python = Path(sys.base_prefix)
    licenses = runtime / "licenses"
    licenses.mkdir()
    shutil.copyfile(python / "LICENSE.txt", licenses / "Python.txt")
    for item in ("python.exe", "python314.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copyfile(python / item, runtime / item)
    for item in ("_bz2.pyd", "_decimal.pyd", "_hashlib.pyd", "_lzma.pyd", "_socket.pyd",
                 "_ssl.pyd", "_zstd.pyd", "select.pyd", "unicodedata.pyd", "pyexpat.pyd",
                 "libcrypto-3.dll", "libssl-3.dll", "zlib1.dll"):
        shutil.copyfile(python / "DLLs" / item, runtime / item)
    # An isolated interpreter, without the user's site-packages or PYTHONPATH.
    (runtime / "python314._pth").write_text("python314.zip\n.\napp\n", encoding="ascii")
    stdlib = python / "Lib"
    packages = ("collections", "compression", "concurrent", "email", "encodings", "html",
                "http", "importlib", "json", "logging", "pathlib", "re", "string",
                "sysconfig", "tomllib", "urllib", "xml", "zipfile")
    files = [p for p in stdlib.glob("*.py") if p.stem not in {"sitecustomize", "usercustomize"}]
    for package in packages:
        files.extend((stdlib / package).rglob("*.py"))
    with ZipFile(runtime / "python314.zip", "w", ZIP_DEFLATED, compresslevel=9) as archive:
        for file in sorted(files):
            archive.write(file, file.relative_to(stdlib))
    if hashlib.sha256(SDK.read_bytes()).hexdigest() != SDK_HASH:
        raise ValueError("Unexpected WebView2 SDK archive")
    with ZipFile(SDK) as sdk:
        for dll in ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll"):
            (runtime / dll).write_bytes(sdk.read("lib/net462/" + dll))
        (runtime / "WebView2Loader.dll").write_bytes(sdk.read("runtimes/win-x64/native/WebView2Loader.dll"))
        for item in ("LICENSE.txt", "NOTICE.txt"):
            (licenses / ("WebView2-" + item)).write_bytes(sdk.read(item))


def install_app(target: Path):
    # Only include runtime assets. In particular, never copy data/saves or a whole worktree.
    (target / "sts2").mkdir(parents=True)
    for source in [ROOT / "app.py", HERE / "host.py", *sorted((ROOT / "sts2").glob("*.py"))]:
        name = source.relative_to(ROOT) if source.parent != HERE else Path(source.name)
        py_compile.compile(str(source), cfile=str(target / name.with_suffix(".pyc")),
                           dfile=name.as_posix(), doraise=True, optimize=0,
                           invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    files = [ROOT / "web" / name for name in
             ("index.html", "style.css", "app.js", "water.js", "icons.svg", "sky.svg")]
    files.extend(ROOT / "data" / name for name in (
        "cardinfo.tsv", "relicinfo.json", "modifierinfo.json", "potioninfo.json",
        "eventinfo.json", "encounters.json", "monster_names.json", "localization/localization_zhs_cards.json",
        "localization/localization_eng_cards.json", "pools/index.json"))
    for directory in ("pools", "epochs"):
        files.extend((ROOT / "data" / directory).rglob("*.txt"))
    for file in files:
        dest = target / file.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, dest)


def compile_window(work: Path, folder: Path):
    runtime = folder / "runtime"
    icon_builder = work / "IconBuilder.exe"
    icon = work / "observatory.ico"
    common = [str(CSC), "/nologo", "/platform:x64", "/optimize+", "/codepage:65001", "/utf8output"]
    subprocess.run([*common, "/target:exe", "/out:" + str(icon_builder),
                    "/r:System.Xaml.dll", "/r:" + str(FRAMEWORK / "WPF/WindowsBase.dll"),
                    "/r:" + str(FRAMEWORK / "WPF/PresentationCore.dll"),
                    HERE / "Icon.cs"], check=True)
    subprocess.run([icon_builder, ROOT / "web/icons.svg", icon], check=True)
    subprocess.run([*common, "/target:winexe", "/out:" + str(folder / (NAME + ".exe")),
                    "/win32icon:" + str(icon), "/win32manifest:" + str(HERE / "desktop.manifest"),
                    "/r:System.Drawing.dll", "/r:System.Windows.Forms.dll",
                    "/r:" + str(runtime / "Microsoft.Web.WebView2.Core.dll"),
                    "/r:" + str(runtime / "Microsoft.Web.WebView2.WinForms.dll"),
                    HERE / "Observatory.cs"], check=True)


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        work = Path(temp)
        folder = work / NAME
        runtime = folder / "runtime"
        runtime.mkdir(parents=True)
        install_runtime(runtime)
        install_app(runtime / "app")
        compile_window(work, folder)
        (folder / "使用说明.txt").write_text((HERE / "使用说明.txt").read_text(encoding="utf-8"),
                                        encoding="utf-8-sig")
        archive = work / "release.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=9) as out:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    method = ZIP_STORED if path.suffix == ".zip" else ZIP_DEFLATED
                    out.write(path, path.relative_to(work), compress_type=method)
        with ZipFile(archive) as output:
            check_release(output)
        archive.replace(RELEASE)
    print(RELEASE, RELEASE.stat().st_size, hashlib.sha256(RELEASE.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
