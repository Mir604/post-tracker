import tempfile
import unittest
from pathlib import Path
from time import strptime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controller import PostTrackerController


class FeedEntry(dict):
    """The mapping and attribute interface exposed by feedparser."""

    __getattr__ = dict.__getitem__


def feed_entry(guid, title, date=None):
    entry = FeedEntry(id=guid, title=title, link=f"https://example.test/articles/{guid}")
    if date:
        entry["published_parsed"] = strptime(date, "%Y-%m-%d")
    return entry


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.controller = PostTrackerController(Path(temp_dir.name) / "test.db")
        self.db = self.controller.db

    def add_source(self, platform):
        sid = f"{platform}:123"
        self.db.add_source(sid, platform, "feed", "Test source", "https://example.test",
                           "https://example.test/feed", platform)
        return sid

    def sync(self, sid):
        return self.controller.sync_items(sid)[sid]

    @patch("adapters.rss.requests.get", return_value=Mock(status_code=200, content=b"test feed"))
    @patch("adapters.rss.feedparser.parse")
    def test_feed_snapshots_reconcile_ids_edits_and_undated_entries(self, parse, _get):
        for platform in ("rss", "youtube", "github"):
            with self.subTest(platform=platform):
                sid = self.add_source(platform)
                first = feed_entry("one", "First", "2024-02-02")
                undated = feed_entry("undated", "Undated")
                feed = SimpleNamespace(bozo=False, version="atom10", entries=[first, undated])
                parse.return_value = feed
                with patch("db.utc_now_iso", return_value="2024-03-01T00:00:00Z"):
                    self.assertEqual(self.sync(sid)["changed_items_count"], 2)
                original = {i["title"]: i for i in self.db.search_items(source_id=sid)["data"]}
                self.db.set_item_state(original["First"]["id"], is_read=True)

                first["title"] = "Edited"
                feed.entries += [feed_entry("two", "Same second", "2024-02-02"),
                                 feed_entry("three", "Backfill", "2024-01-01")]
                with patch("db.utc_now_iso", return_value="2024-03-05T00:00:00Z"):
                    self.assertEqual(self.sync(sid)["changed_items_count"], 3)
                    self.assertEqual(self.sync(sid)["changed_items_count"], 0)
                result = {i["title"]: i for i in self.db.search_items(source_id=sid)["data"]}
                self.assertEqual(set(result), {"Edited", "Undated", "Same second", "Backfill"})
                self.assertTrue(result["Edited"]["is_read"])
                self.assertEqual(result["Undated"]["published_at"], original["Undated"]["published_at"])
                self.assertEqual(result["Undated"]["updated_at"], original["Undated"]["updated_at"])

    @patch("adapters.rss.requests.get", return_value=Mock(status_code=200, content=b"test feed"))
    @patch("adapters.rss.feedparser.parse")
    def test_unrecognized_feed_response_fails_but_valid_empty_feed_succeeds(self, parse, _get):
        sid = self.add_source("rss")
        feed = SimpleNamespace(bozo=False, version="", entries=[])
        parse.return_value = feed
        self.assertEqual(self.sync(sid)["status"], "failed")
        feed.version = "rss20"
        self.assertEqual(self.sync(sid)["status"], "success")
        self.assertIsNone(self.db.get_source(sid)["last_sync_time"])

    @patch("adapters.patreon.time.sleep")
    @patch("adapters.patreon.requests.get")
    def test_patreon_failure_after_a_page_resumes_from_the_failed_page(self, get, _sleep):
        sid = self.add_source("patreon")
        post = {"id": "first", "attributes": {"title": "First", "published_at": "2024-02-02T00:00:00Z"}}
        page_two_url = "https://www.patreon.com/api/posts?page=2"
        first = Mock(status_code=200)
        first.json.return_value = {"data": [post], "links": {"next": page_two_url}}
        get.side_effect = [first, Mock(status_code=429)]
        result = self.sync(sid)
        self.assertEqual(result["status"], "failed")
        self.assertIn("HTTP 429", result["error"])
        self.assertEqual(result["changed_items_count"], 1)
        self.assertEqual(self.db.get_task(result["task_id"])["status"], "failed")
        history = self.db.list_sync_history(sid)[0]
        self.assertEqual((history["status"], history["changed_items_count"], history["has_more"]),
                         ("failed", 1, True))
        source = self.db.get_source(sid)
        self.assertEqual(source["sync_cursor"], page_two_url)
        self.assertIsNone(source["last_sync_time"])

        empty = Mock(status_code=200)
        empty.json.return_value = {"data": []}
        get.side_effect = [empty]
        self.assertEqual(self.sync(sid)["status"], "success")
        self.assertEqual(get.call_args.args[0], page_two_url)
        self.assertIsNone(self.db.get_source(sid)["sync_cursor"])
        self.assertEqual(self.db.get_source(sid)["last_sync_time"], "2024-02-02T00:00:00Z")

    @patch("adapters.patreon.time.sleep")
    @patch("adapters.patreon.requests.get")
    def test_patreon_first_page_errors_leave_checkpoint_intact(self, get, _sleep):
        sid = self.add_source("patreon")
        error_document = Mock(status_code=200)
        error_document.json.return_value = {"errors": [{"title": "Unavailable"}]}
        invalid_json = Mock(status_code=200)
        invalid_json.json.side_effect = ValueError("invalid JSON")
        for response in (Mock(status_code=401), OSError("offline"), error_document, invalid_json):
            with self.subTest(response=response):
                get.side_effect = [response]
                self.assertEqual(self.sync(sid)["status"], "failed")
                source = self.db.get_source(sid)
                self.assertIsNone(source["sync_cursor"])
                self.assertIsNone(source["last_sync_time"])


if __name__ == "__main__":
    unittest.main()
