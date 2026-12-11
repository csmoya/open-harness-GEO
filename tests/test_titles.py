import unittest

from geo_harness.checks import titles
from tests.helpers import SiteCase, page


class Words(unittest.TestCase):
    def test_content_words_drop_accents_case_and_stopwords(self):
        self.assertEqual(titles.content_words("How do I Export my Notes to Márkdown?"), ["export", "notes", "markdown"])

    def test_clean_title(self):
        self.assertEqual(titles.clean_title("Export | Acme", " | Acme"), "Export")


class Judge(unittest.TestCase):
    def test_short_title_with_query_passes(self):
        self.assertEqual(titles.judge_title("Export notes to Markdown", "export notes markdown", 60), [])

    def test_length_limit_is_inclusive(self):
        self.assertEqual(titles.judge_title("x" * 60, "", 60), [])
        self.assertIn("61 characters", titles.judge_title("x" * 61, "", 60)[0])

    def test_missing_query_words(self):
        reasons = titles.judge_title("Export your notes", "export notes to markdown", 60)
        self.assertIn("missing: markdown", reasons[0])


class Gate(SiteCase, unittest.TestCase):
    def test_only_guides_are_judged(self):
        files = {"index.html": page(title="x" * 90), "guides/index.html": page(title="y" * 90),
                 "guides/a/index.html": page(title="Sync notes | Acme")}
        cfg = {"title_suffix": " | Acme", "target_queries": {"/guides/a/": "sync notes"}}
        self.assertEqual(titles.title_gate(self.ctx(files, cfg)), [])

    def test_new_paths_and_unknown_path(self):
        files = {"guides/a/index.html": page(title="z" * 70), "guides/b/index.html": page(title="w" * 70)}
        messages = [i.message for i in titles.title_gate(self.ctx(files, new=["/guides/a/", "/guides/nope/"]))]
        self.assertEqual(len(messages), 2)
        self.assertTrue(messages[0].startswith("/guides/a/"))
        self.assertIn("not found", messages[1])


if __name__ == "__main__":
    unittest.main()
