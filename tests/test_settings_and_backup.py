import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from controller import PostTrackerController

# Importing the web application normally opens data.db in the current directory.
# Keep the real database out of the test process, including during module import.
with patch("controller.PostTrackerController"):
    import app as web


class SettingsAndBackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.controller = PostTrackerController(self.root / "test.db")
        self.db = self.controller.db
        binding = patch.object(web, "controller", self.controller)
        binding.start()
        self.addCleanup(binding.stop)
        self.db.add_source("s", "patreon", "creator", "Example", "https://example.test")

    def test_config_retains_replaces_and_clears_only_source_credential(self):
        self.db.upsert_platform_credential("patreon", "default")
        self.db.upsert_source_cookie_account("s", "patreon", "first")
        web.update_source_config("s", web.ConfigSourceRequest(download_path="media", sync_mode="safe"))
        self.assertEqual(self.db.get_source_account("s")["credential_value"], "first")
        web.update_source_config("s", web.ConfigSourceRequest(credential="second"))
        self.assertEqual(self.db.get_source_account("s")["credential_value"], "second")
        self.assertEqual(self.db.get_source("s")["sync_mode"], "safe")
        self.assertEqual(self.db.get_source("s")["download_path"], "media")
        web.update_source_config("s", web.ConfigSourceRequest(credential=""))
        self.assertEqual(self.db.get_source("s")["credential_status"], "missing")
        self.assertEqual(self.db.get_platform_credential("patreon")["credential_value"], "default")

    def test_config_rolls_back_if_credential_save_fails(self):
        with closing(self.db.get_connection()) as conn:
            conn.execute("""CREATE TRIGGER fail_credential BEFORE INSERT ON accounts
                            BEGIN SELECT RAISE(ABORT, 'test error'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            web.update_source_config("s", web.ConfigSourceRequest(download_path="new", credential="new"))
        self.assertIsNone(self.db.get_source("s")["download_path"])
        self.assertIsNone(self.db.get_source_account("s"))
        with self.assertRaises(HTTPException) as missing:
            web.update_source_config("unknown", web.ConfigSourceRequest())
        self.assertEqual(missing.exception.status_code, 404)

    def test_unfavorite_removes_all_memberships_and_can_be_retried(self):
        self.db.save_items([{"id": "item", "source_id": "s", "title": "A",
                             "published_at": "2026-01-01", "url": "https://example.test/a"}])
        folders = [self.db.create_folder(name) for name in ("one", "two")]
        for folder in folders:
            self.db.add_item_to_folder(folder, "item")
        for _ in range(2):
            self.assertEqual(web.remove_item_from_all_folders("item")["status"], "success")
        self.assertFalse(self.db.get_item("item")["is_favorited"])
        self.assertEqual([self.db.get_folder_items(f) for f in folders], [[], []])
        with self.assertRaises(HTTPException) as missing:
            web.remove_item_from_all_folders("unknown")
        self.assertEqual(missing.exception.status_code, 404)

    def test_overlapping_exports_are_independent_and_cleaned_up(self):
        with patch("app.tempfile.tempdir", str(self.root)), patch("app.datetime") as clock:
            clock.now.return_value.strftime.return_value = "20260101-120000"
            first = web.export_database()
            second = web.export_database()
            self.assertNotEqual(first.path, second.path)
            self.assertEqual(first.filename, second.filename)
            asyncio.run(first.background())
            self.assertFalse(Path(first.path).exists())
            with closing(sqlite3.connect(second.path)) as saved:
                self.assertEqual(saved.execute("SELECT id FROM sources").fetchone()[0], "s")
            asyncio.run(second.background())
            with patch.object(self.controller, "export_database", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    web.export_database()
            self.assertEqual(list(self.root.glob("post-tracker-backup-*.db")), [])
