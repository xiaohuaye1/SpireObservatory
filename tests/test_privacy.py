"""Prevent local player and machine data from reappearing in shared files."""
import io
import json
import unittest
from zipfile import ZipFile

from desktop.privacy import check_content, check_release
from tests.helpers import REPO_ROOT, SNAPSHOT


class PrivacyTests(unittest.TestCase):
    def test_only_synthetic_player_references_in_sample(self):
        sample = json.loads(SNAPSHOT.read_bytes())
        self.assertEqual([p["net_id"] for p in sample["players"]], [1, 2])
        for act in sample["map_point_history"]:
            for entry in act:
                self.assertEqual({p["player_id"] for p in entry["player_stats"]}, {1, 2})
        self.assertFalse(sample.get("map_drawings"))
        for field in ("start_time", "save_time", "win_time"):
            self.assertFalse(sample.get(field))

    def test_shared_files_have_no_local_identifiers(self):
        for folder in ("sts2", "desktop", "data", "docs", "web", "tools", "reverse_engineering"):
            for file in (REPO_ROOT / folder).rglob("*"):
                if not file.is_file() or {"__pycache__", "bin", "obj"}.intersection(file.parts):
                    continue
                if file.suffix == ".save" and file != SNAPSHOT:
                    continue
                check_content(file.relative_to(REPO_ROOT).as_posix(), file.read_bytes())

    def test_detects_ids_and_paths_in_binaries_and_escaped_text(self):
        account = "76561" + "0" * 12
        home = "X:" + r"\Users\example\profile"
        for sample in (account, home, json.dumps(home), str(REPO_ROOT / "example.py")):
            for encoding in ("utf-8", "utf-16le"):
                with self.assertRaises(ValueError) as error:
                    check_content("sample", sample.encode(encoding))
                self.assertNotIn(sample, str(error.exception))

    def test_rejects_nested_private_files_in_releases(self):
        for name in ("profile/saves/current_run.save", "test-profile/EBWebView/Local State",
                     "old.save.backup", "debug.log"):
            inner = io.BytesIO()
            with ZipFile(inner, "w") as nested:
                nested.writestr(name, b"")
            with ZipFile(io.BytesIO(), "w") as release:
                release.writestr("runtime/python.zip", inner.getvalue())
                with self.assertRaises(ValueError):
                    check_release(release)
