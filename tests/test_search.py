import tempfile
import unittest
from pathlib import Path

from db import Database


class KeywordSearchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Database(Path(directory.name) / "search.db")
        self.db.add_source("feed", "rss", "feed", "Example", "https://example.org")
        self.db.save_items([
            {
                "id": item_id,
                "source_id": "feed",
                "title": title,
                "content": content,
                "published_at": "2026-05-30T12:00:00+00:00",
                "url": f"https://example.org/{item_id}",
            }
            for item_id, title, content in (
                ("z", "C compiler release", "看完了动画片"),
                ("a", "C++ compiler release-notes", "今天更新了字幕，下载进度 75%"),
                ("m", "compiler released", "build_id CAFÉ"),
            )
        ])

    def ids(self, query, **kwargs):
        return [item["id"] for item in self.db.search_items(query, **kwargs)["data"]]

    def test_special_characters_are_literal(self):
        for query, expected in [
            ("c++", ["a"]), ("release-notes", ["a"]), ("%", ["a"]),
            ("_", ["m"]), ('"', []), ("*", []),
        ]:
            with self.subTest(query=query):
                self.assertEqual(self.ids(query), expected)

    def test_chinese_substring_can_be_combined_with_other_terms(self):
        self.assertEqual(self.ids("字幕"), ["a"])
        self.assertEqual(self.ids("字幕 COMPILER"), ["a"])
        self.assertEqual(self.ids("动画片 C++"), [])

    def test_ordinary_terms_still_match_words_across_indexed_fields(self):
        self.assertEqual(self.ids("release compiler"), ["a", "z"])
        self.assertEqual(self.ids("released build"), ["m"])
        self.assertEqual(self.ids("café"), ["m"])
        self.assertEqual(self.ids("AND"), [])

    def test_ties_have_stable_order_and_total_across_pages(self):
        pages = [self.db.search_items(" compiler ", limit=1, offset=i) for i in range(3)]
        self.assertEqual([page["total"] for page in pages], [3, 3, 3])
        self.assertEqual([page["data"][0]["id"] for page in pages], ["a", "m", "z"])
        self.assertEqual(self.ids("   "), ["a", "m", "z"])
