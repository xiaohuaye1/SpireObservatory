"""Exercise a freshly unpacked release without reading or writing a live game profile."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import tempfile
from http.client import HTTPConnection
from pathlib import Path
from zipfile import ZipFile

from build import BUILD, NAME, RELEASE, ROOT
from privacy import check_release


def request(port, path, payload=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        if payload is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
        response = connection.getresponse()
        contents = response.read()
        return response.status, json.loads(contents) if path.startswith("/api/") else contents
    finally:
        connection.close()


def fingerprint(folder):
    return [(f.name, f.stat().st_mtime_ns, hashlib.sha256(f.read_bytes()).hexdigest())
            for f in sorted(folder.iterdir())]


def verify(tmp):
    with ZipFile(RELEASE) as archive:
        assert archive.testzip() is None
        check_release(archive)
        for name in archive.namelist():
            assert name.startswith(NAME + "/") and ".." not in Path(name).parts
            assert not name.lower().endswith((".save", ".bak", ".log"))
            assert "/saves/" not in name.lower()
        archive.extractall(tmp)
    folder = tmp / NAME
    runtime = folder / "runtime"
    assert (folder / (NAME + ".exe")).is_file()
    assert not (runtime / "app/data/saves").exists()
    # This path override runs in the test interpreter only. No user file is shipped.
    fixture = (ROOT / "data/saves/current_run_mp.save").read_bytes()
    profile = tmp / "测试存档"
    profile.mkdir()
    (profile / "current_run_mp.save").write_bytes(fixture)
    (profile / "current_run.save").write_bytes(fixture)
    before = fingerprint(profile)
    command = ("from pathlib import Path; import sys,host; from sts2 import live_save; "
               "live_save.SAVE_DIR=Path(sys.argv[1]); host.main()")
    env = os.environ.copy()
    env.pop("STS2_DATA_DIR", None)
    env.pop("STS2_SAVE_PATH", None)
    env["PATH"] = os.environ["SystemRoot"] + r"\System32"
    with subprocess.Popen([runtime / "python.exe", "-I", "-B", "-X", "utf8", "-c", command, profile],
                          cwd=tmp, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as host:
        try:
            ready = host.stdout.readline()
            if not ready:
                raise RuntimeError(host.stderr.read().decode("utf-8"))
            port = int(ready)
            print("Bound to local port", port, flush=True)
            for asset in (ROOT / "web").iterdir():
                path = "/" if asset.name == "index.html" else "/" + asset.name
                assert request(port, path) == (200, asset.read_bytes()), asset.name
            status, info = request(port, "/api/saves")
            assert status == 200 and info["available"] and info["defaultDirectory"] == str(profile)
            selected = tmp / "手动路径 profile2" / "saves"
            selected.mkdir(parents=True)
            alternate = json.loads(fixture)
            alternate["players"][0]["gold"] = 987
            saved = selected / "current_run_mp.save"
            saved.write_text(json.dumps(alternate), encoding="utf-8")
            original = fingerprint(selected)
            status, custom = request(port, "/api/saves", {"directory": f'"{saved}"'})
            assert status == 200 and custom["directory"] == str(selected) and not custom["single"]
            status, prediction = request(port, "/api/predict", {
                "mode": "multi", "directory": custom["directory"], "route": 0,
                "version": custom["multi"]["version"], "actions": {}
            })
            assert status == 200 and prediction["players"][0]["gold"] == 987
            assert prediction["steps"][0]["enemies"] == "偷窃草蜢"
            assert prediction["map"]["trail"][-1]["coord"] == prediction["current"]
            assert prediction["map"]["edges"] and prediction["map"]["nodes"]
            assert request(port, "/api/saves", {"directory": str(tmp / "missing")})[0] == 400
            assert fingerprint(selected) == original
            for mode in ("single", "multi"):
                payload = {"version": info[mode]["version"], "mode": mode}
                status, result = request(port, "/api/predict", payload)
                assert status == 200, result.get("error")
                counts = (len(result["routes"]), sum(len(r["variants"]) for r in result["routes"]),
                          len(result["steps"]))
                assert counts == (63, 1098, 4810), counts
                assert all(s.get("enemies") not in (None, "", "敌人未知") for s in result["steps"]
                           if s["room"] in ("monster", "elite", "boss"))
                assert not any(s.get("stop") or s.get("estimated") for s in result["steps"])
                print(mode, "fixture", counts)
            payload.update(route=0, actions={"1": {"escape": {"spawned": 14, "escaped": 3}}})
            status, replay = request(port, "/api/predict", payload)
            assert status == 200 and replay["steps"][0]["goldDelta"] == 11
            status, _ = request(port, "/api/predict", dict(payload, version="stale"))
            assert status == 409
            assert fingerprint(profile) == before
        finally:
            host.stdin.close()
            if host.wait(timeout=8) != 0:
                raise RuntimeError(host.stderr.read().decode("utf-8"))
    with socket.socket() as probe:
        probe.settimeout(1)
        assert probe.connect_ex(("127.0.0.1", port)) != 0
    print("OK - ZIP integrity, unchanged frontend, isolated backend, both filenames, replay, read-only, shutdown")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="解压 验证 ", dir=BUILD) as directory:
        verify(Path(directory))
