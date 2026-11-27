import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from controller import PostTrackerController
from downloader import MediaDownloader


class DownloadTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.downloader = MediaDownloader(str(self.root))
        self.first = "https://example.test/first"
        self.second = "https://example.test/second"
        self.item = {
            "id": "rss:1", "source_id": "rss:test", "title": "Weekly",
            "media_urls": json.dumps([
                {"url": self.first, "name": "photo.jpg"},
                {"url": self.second, "name": "photo.jpg"},
            ]),
        }
        self.responses = {self.first: (200, [b"first"]), self.second: (200, [b"second"])}
        stub = patch("downloader.requests.Session")
        session = stub.start().return_value.__enter__.return_value
        self.addCleanup(stub.stop)
        self.stream = session.stream

        def stream(method, url, **options):
            status, chunks = self.responses[url]
            def read():
                for value in chunks:
                    if isinstance(value, Exception):
                        raise value
                    yield value
            response = Mock(status_code=status, headers={}, iter_content=read)
            return nullcontext(response)

        self.stream.side_effect = stream

    def test_duplicate_names_titles_and_repeat_download(self):
        legacy = self.root / "feed" / "Weekly" / "photo.jpg"
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(b"old download")
        first = self.downloader.download_item_media(self.item, "feed")
        self.assertEqual(first["status"], "success")
        files = list(Path(first["save_dir"]).glob("*.jpg"))
        self.assertCountEqual([f.read_bytes() for f in files], [b"first", b"second"])

        self.downloader.download_item_media(self.item, "feed")
        self.assertEqual(self.stream.call_count, 2)
        other = self.downloader.download_item_media({**self.item, "id": "rss:2"}, "feed")
        self.assertNotEqual(first["save_dir"], other["save_dir"])
        self.assertEqual(self.stream.call_count, 4)
        self.assertEqual(legacy.read_bytes(), b"old download")

    def test_interruption_leaves_completed_files_and_retry_only_fetches_missing(self):
        self.responses[self.second] = (200, [b"broken", OSError("interrupted")])
        partial = self.downloader.download_item_media(self.item, "feed")
        self.assertEqual((partial["status"], partial["downloaded"], partial["failed"]), ("partial", 1, 1))
        folder = Path(partial["save_dir"])
        self.assertEqual([f.read_bytes() for f in folder.iterdir()], [b"first"])

        self.responses[self.second] = (200, [b"recovered"])
        retry = self.downloader.download_item_media(self.item, "feed")
        self.assertEqual((retry["status"], retry["downloaded"]), ("success", 2))
        self.assertEqual(self.stream.call_count, 3)
        self.assertCountEqual([f.read_bytes() for f in folder.iterdir()], [b"first", b"recovered"])

    def test_untrusted_names_stay_inside_selected_directory(self):
        self.item.update(title="..", media_urls=json.dumps([{"url": self.first, "name": "../CON.jpg"}]))
        result = self.downloader.download_item_media(self.item, "..")
        folder = Path(result["save_dir"])
        # Windows can return a short-name alias for the temporary directory.
        self.assertTrue(folder.parent.parent.samefile(self.root))
        self.assertFalse(folder.samefile(self.root))
        self.assertEqual(len(list(folder.glob("*.jpg"))), 1)

    def test_task_records_all_failures_and_handles_preparation_error(self):
        controller = PostTrackerController(str(self.root / "tasks.db"))
        controller.db.add_source("rss:test", "rss", "test", "feed", "https://example.test/feed")
        controller.db.save_items([{**self.item, "published_at": "2025-01-01", "url": self.first}])
        controller.set_setting("global_download_path", str(self.root))
        self.responses = {url: (503, []) for url in self.responses}
        task = controller.download_item(self.item["id"])
        controller.run_download_task(task["task_id"], self.item["id"])
        record = controller.get_task(task["task_id"])
        self.assertEqual((record["status"], record["progress_current"], record["progress_total"]), ("failed", 2, 2))
        self.assertIn("HTTP 503", record["error"])
        self.assertTrue(record["finished_at"])

        task = controller.download_item(self.item["id"])
        with patch.object(controller.db, "get_source", side_effect=OSError("cannot read source")):
            controller.run_download_task(task["task_id"], self.item["id"])
        record = controller.get_task(task["task_id"])
        self.assertEqual(record["status"], "failed")
        self.assertIn("cannot read source", record["error"])
