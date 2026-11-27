import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from controller import PostTrackerController


class LocalFeedTests(unittest.TestCase):
    def test_subscribe_sync_read_and_download(self):
        media = b"fixture attachment"

        class FixtureHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/feed.xml":
                    body = f"""<?xml version="1.0"?>
                        <rss version="2.0"><channel><title>Local feed</title>
                        <link>{base}</link><description>Test</description><item>
                        <guid isPermaLink="false">sample</guid><title>Weekly notes</title>
                        <link>{base}/item</link>
                        <enclosure url="{base}/attachment.txt" length="{len(media)}" type="text/plain"/>
                        </item></channel></rss>""".encode()
                    mime = "application/rss+xml"
                elif self.path == "/attachment.txt":
                    body, mime = media, "text/plain"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as fixture:
            base = f"http://127.0.0.1:{fixture.server_port}"
            thread = threading.Thread(target=fixture.serve_forever, daemon=True)
            thread.start()
            try:
                with tempfile.TemporaryDirectory() as root:
                    controller = PostTrackerController(Path(root) / "data.db")
                    controller.set_setting("global_download_path", str(Path(root) / "media"))
                    source = controller.add_source(f"{base}/feed.xml", "rss")
                    self.assertEqual(source["name"], "Local feed")
                    sid = source["id"]
                    for count in (1, 0):
                        result = controller.sync_items(sid)[sid]
                        self.assertEqual(result["status"], "success", result)
                        self.assertEqual(result["changed_items_count"], count)
                    item = controller.search_items(query_str="Weekly")["data"][0]
                    controller.set_item_state(item["id"], is_read=True)
                    self.assertTrue(controller.get_item_detail(item["id"])["is_read"])
                    task_id = controller.download_item(item["id"])["task_id"]
                    controller.run_download_task(task_id, item["id"])
                    task = controller.get_task(task_id)
                    self.assertEqual(task["status"], "success", task)
                    files = list(Path(task["output_path"]).iterdir())
                    self.assertEqual([file.read_bytes() for file in files], [media])
            finally:
                fixture.shutdown()
                thread.join()
