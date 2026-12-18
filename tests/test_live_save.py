"""Only a temporary profile is used, even if a live Steam save exists."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from sts2 import live_save
from .helpers import SNAPSHOT


class LiveSaveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        mock = patch.object(live_save, "SAVE_DIR", self.folder)
        mock.start()
        self.addCleanup(mock.stop)
        self.multi = self.folder / "current_run_mp.save"
        self.single = self.folder / "current_run.save"
        self.raw = SNAPSHOT.read_bytes()
        self.multi.write_bytes(self.raw)

    def test_missing_single_ignores_backups_and_waits(self):
        (self.folder / "current_run.save.backup").write_bytes(self.raw)
        self.assertEqual(live_save.sources()["single"], {})
        with self.assertRaises(live_save.SaveChanged):
            app.analyze({"mode":"single"})
        single = json.loads(self.raw)
        single["players"] = single["players"][:1]
        self.single.write_text(json.dumps(single), encoding="utf-8-sig")
        result = app.analyze({"mode":"single", "route":0})
        self.assertEqual(len(result["players"]), 1)
        self.assertTrue(result["steps"][0]["groups"])
        self.assertEqual(len(app.analyze({"mode":"multi", "route":0})["players"]), 2)

    def test_read_only_and_preserves_64_bit_words(self):
        before = self.multi.stat()
        with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
            text, meta = live_save.read_active("multi")
            opened.assert_called_once_with(self.multi, "rb")
        save = app.parse_save(text)
        self.assertEqual(save.run_rngs()["up_front"].s0, 14536687047529589342)
        data = app.analyze({"mode":"multi", "version":meta["version"], "route":0})
        self.assertEqual(data["file"], meta)
        self.assertNotIn("net_id", json.dumps(data))
        self.assertEqual(self.multi.read_bytes(), self.raw)
        self.assertEqual(before.st_mtime_ns, self.multi.stat().st_mtime_ns)
        self.assertEqual(list(self.folder.iterdir()), [self.multi])

    def test_stale_replay_and_partial_save(self):
        old = live_save.sources()["multi"]
        self.multi.write_bytes(b'{"players":[')
        self.assertNotEqual(live_save.sources()["multi"], old)
        with self.assertRaises(live_save.SaveChanged):
            app.analyze({"mode":"multi", "version":old["version"]})
        with self.assertRaises(ValueError):
            app.analyze({"mode":"multi"})
        self.multi.write_bytes(self.raw)
        self.assertEqual(app.analyze({"mode":"multi", "route":0})["steps"][0]["start"],104)
        with patch.object(live_save, "status", side_effect=[old, {}]):
            with self.assertRaises(live_save.SaveChanged):
                live_save.read_active("multi")

    def test_reject_paths_and_bad_rng(self):
        for payload in ({"mode":"../prefs"}, {"mode":"multi","path":str(SNAPSHOT)},
                        {"mode":"single","save":self.raw.decode()}, {"mode":None}):
            with self.assertRaises(ValueError):
                app.analyze(payload)
        bad = json.loads(self.raw)
        bad["players"][0]["rng"]["rngs"]["rewards"]["s1"] = 0.1
        with self.assertRaises(ValueError):
            app.parse_save(json.dumps(bad))

    def test_default_requires_one_steam_account(self):
        with patch.dict(os.environ, {"APPDATA": str(self.folder)}):
            self.assertIsNone(live_save.discover_default())
            steam = self.folder / "SlayTheSpire2" / "steam"
            default = steam / "12345678901234567" / "profile1" / "saves"
            default.mkdir(parents=True)
            (steam / "backups").mkdir()
            self.assertEqual(live_save.discover_default(), default)
            (steam / "12345678901234568").mkdir()
            self.assertIsNone(live_save.discover_default())

    def test_running_server_cannot_be_shadowed(self):
        with app.make_server() as running:
            with self.assertRaises(OSError):
                with app.make_server(running.server_port):
                    self.fail("two local processes bound the same address")

    def test_folder_without_saves_can_wait_for_a_new_run(self):
        folder = self.folder / "另一个账号" / "profile2" / "saves"
        folder.mkdir(parents=True)
        with patch.object(live_save, "SAVE_DIR", None):
            self.assertFalse(app.save_status({})["available"])
            with self.assertRaises(live_save.SaveChanged):
                app.analyze({"mode": "multi"})
            info = app.save_status({"directory": str(folder)})
            self.assertTrue(info["available"])
            self.assertEqual(info["multi"], {})
            self.assertEqual(list(folder.iterdir()), [])
            (folder / self.multi.name).write_bytes(self.raw)
            self.assertIn("version", app.save_status({"directory": str(folder)})["multi"])

    def test_switching_profiles_keeps_default_and_files_intact(self):
        folder = self.folder / "第二个 profile" / "saves"
        folder.mkdir(parents=True)
        saved = folder / self.multi.name
        raw = json.loads(self.raw)
        raw["players"][0]["gold"] = 987
        saved.write_text(json.dumps(raw), encoding="utf-8")
        before = (saved.read_bytes(), saved.stat().st_mtime_ns)
        info = app.save_status({"directory": f'  "{saved}"  '})
        self.assertEqual(info["directory"], str(folder))
        self.assertEqual(info["defaultDirectory"], str(self.folder))
        data = app.analyze({"mode": "multi", "directory": str(folder), "route": 0,
                            "version": info["multi"]["version"], "actions": {}})
        self.assertEqual(data["players"][0]["gold"], 987)
        self.assertEqual(app.analyze({"mode": "multi", "route": 0})["players"][0]["gold"], 79)
        self.assertEqual((saved.read_bytes(), saved.stat().st_mtime_ns), before)
        self.assertEqual(list(folder.iterdir()), [saved])
        self.assertEqual(self.multi.read_bytes(), self.raw)

    def test_clipboard_and_appdata_paths(self):
        with patch.dict(os.environ, {"APPDATA": str(self.folder.parent)}):
            self.assertEqual(live_save.resolve_directory("%APPDATA%/" + self.folder.name), self.folder)
        for file in (self.multi, self.single):
            self.assertEqual(live_save.resolve_directory('"' + str(file) + '"'), self.folder)
        self.assertEqual(live_save.resolve_directory(""), self.folder)

    def test_reject_invalid_directory_without_falling_back(self):
        other = self.folder / "notes.txt"
        other.write_text("private")
        for directory in (False, 123, [], "relative", "../data", str(other), r"\\network\share",
                          str(self.folder / "no such folder"), str(self.multi) + ":other", "\x00"):
            with self.subTest(directory=directory):
                with self.assertRaises(ValueError):
                    app.save_status({"directory": directory})
                with self.assertRaises(ValueError):
                    app.analyze({"mode": "multi", "directory": directory, "route": 0})
        with self.assertRaises(ValueError):
            app.save_status({"directory": str(self.folder), "file": other.name})
