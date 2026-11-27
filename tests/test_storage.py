import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from db import Database


class StorageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.db"
        self.db = Database(self.path)

    def add_source(self, source):
        self.db.add_source(source, "rss", "feed", source, "https://example.invalid/feed")

    def add_item(self, source, item, published_at="2026-11-27T12:00:00Z"):
        self.db.save_items([{
            "id": item, "source_id": source, "platform": "rss", "title": item,
            "published_at": published_at, "url": "https://example.invalid/post",
        }])

    def test_unsubscribe_removes_posts_states_and_source_credentials(self):
        self.add_source("removed")
        self.add_source("kept")
        self.add_item("removed", "old")
        self.add_item("kept", "current")
        self.db.set_item_state("old", is_read=True, is_later=True)
        folder = self.db.create_folder("favorites")
        self.db.add_item_to_folder(folder, "old")
        self.db.add_item_to_folder(folder, "current")
        old_account = self.db.upsert_source_cookie_account("removed", "rss", "old")
        self.db.upsert_source_cookie_account("kept", "rss", "kept")
        self.db.upsert_platform_credential("rss", "default")

        self.db.delete_source("removed")
        self.add_source("removed")

        self.assertIsNone(self.db.get_item("old"))
        self.assertIsNone(self.db.get_source_account("removed"))
        self.assertEqual(self.db.search_items(source_id="removed")["total"], 0)
        self.assertEqual([row["id"] for row in self.db.get_folder_items(folder)], ["current"])
        self.assertEqual(self.db.get_source_account("kept")["credential_value"], "kept")
        self.assertEqual(self.db.get_platform_credential("rss")["credential_value"], "default")
        with closing(self.db.get_connection()) as conn:
            self.assertIsNone(conn.execute("SELECT id FROM accounts WHERE id = ?", (old_account,)).fetchone())
            self.assertIsNone(conn.execute("SELECT item_id FROM item_states WHERE item_id = 'old'").fetchone())
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            conn.execute("INSERT INTO items_fts(items_fts, rank) VALUES ('integrity-check', 1)")

    def test_deleting_only_folder_clears_favorite_in_list_and_details(self):
        self.add_source("s")
        self.add_item("s", "i")
        folder = self.db.create_folder("favorites")
        self.db.add_item_to_folder(folder, "i")
        self.db.add_item_to_folder(folder, "i")  # Repeating the request is harmless.
        self.assertEqual(len(self.db.get_folder_items(folder)), 1)
        self.db.delete_folder(folder)
        self.assertEqual(self.db.search_items(status="favorited")["total"], 0)
        self.assertFalse(self.db.get_item_detail("i")["is_favorited"])
        with self.assertRaisesRegex(LookupError, "Folder not found"):
            self.db.add_item_to_folder(folder, "i")
        folder = self.db.create_folder("new")
        with self.assertRaisesRegex(LookupError, "Item not found"):
            self.db.add_item_to_folder(folder, "missing")

    def test_legacy_orphans_repaired_without_losing_valid_or_shared_records(self):
        self.add_source("removed")
        self.add_source("kept")
        self.add_item("removed", "orphan")
        self.add_item("kept", "survivor")
        self.db.set_item_state("orphan", is_read=True)
        self.db.set_item_state("survivor", is_later=True)
        removed_folder = self.db.create_folder("deleted")
        kept_folder = self.db.create_folder("kept")
        self.db.add_item_to_folder(removed_folder, "survivor")
        self.db.add_item_to_folder(kept_folder, "orphan")
        self.db.add_item_to_folder(kept_folder, "survivor")
        shared = self.db.upsert_source_cookie_account("removed", "rss", "shared")
        self.db.upsert_platform_credential("rss", "default")

        # Simulate the old application's writes on a connection without enforcement.
        with closing(sqlite3.connect(self.path)) as old:
            old.execute("PRAGMA foreign_keys = OFF")
            old.execute("PRAGMA user_version = 0")
            old.execute("INSERT INTO source_accounts VALUES ('kept', ?)", (shared,))
            old.execute("DELETE FROM sources WHERE id = 'removed'")
            old.execute("DELETE FROM folders WHERE id = ?", (removed_folder,))
            old.execute("INSERT INTO item_states (item_id, updated_at) VALUES ('absent', 'now')")
            old.execute("INSERT INTO source_accounts VALUES ('kept', 'absent')")
            old.execute("INSERT INTO folder_items VALUES (?, 'absent')", (kept_folder,))
            old.commit()

        self.db = Database(self.path)
        self.db = Database(self.path)  # Subsequent launches preserve the repaired records.
        self.add_source("removed")
        self.assertIsNone(self.db.get_item("orphan"))
        self.assertIsNone(self.db.get_source_account("removed"))
        self.assertTrue(self.db.get_item("survivor")["is_later"])
        self.assertEqual(self.db.get_item_detail("survivor")["folders"], [{"id": kept_folder, "name": "kept"}])
        self.assertEqual(self.db.get_source_account("kept")["credential_value"], "shared")
        self.assertEqual(self.db.get_platform_credential("rss")["credential_value"], "default")
        with closing(self.db.get_connection()) as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            conn.execute("INSERT INTO items_fts(items_fts, rank) VALUES ('integrity-check', 1)")

    def test_end_date_includes_full_utc_day_and_timestamp_retains_cutoff(self):
        self.add_source("s")
        self.add_item("s", "noon", "2026-11-27T12:00:00Z")
        self.add_item("s", "late", "2026-11-27T23:59:59.900Z")
        self.add_item("s", "next", "2026-11-28T00:00:00Z")
        self.assertEqual(self.db.search_items(start_date="2026-11-27", end_date="2026-11-27")["total"], 2)
        self.assertEqual(self.db.search_items(end_date="2026-11-27T13:00:00Z")["total"], 1)

    def test_backup_releases_files_immediately(self):
        self.add_source("s")
        backup = self.path.with_name("backup.db")
        self.db.backup_to(backup)
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute("SELECT id FROM sources").fetchone(), ("s",))
        backup.unlink()
        self.path.unlink()


if __name__ == "__main__":
    unittest.main()
