import unittest

from geo_harness.urls import normalize_path, site_path

SITE = "https://example.com"


class Urls(unittest.TestCase):
    def test_every_spelling_of_a_page_is_one_path(self):
        for href in ("/a", "/a/", "/a/index.html", "https://example.com/a", "http://example.com/a/?x=1#y", "//example.com/a", "/a//"):
            with self.subTest(href=href):
                self.assertEqual(site_path(href, SITE), "/a/")

    def test_home(self):
        for href in ("/", "", "https://example.com", "#top", "?q=1"):
            self.assertEqual(site_path(href, SITE), "/")

    def test_relative_links_resolve_from_the_page(self):
        self.assertEqual(site_path("../b", SITE, "/guides/a/"), "/guides/b/")
        self.assertEqual(site_path("#x", SITE, "/guides/a/"), "/guides/a/")

    def test_outside_the_site(self):
        for href in ("https://other.test/a", "https://www.example.com/a", "mailto:a@example.com", "tel:123", "javascript:void(0)",
                     "https://[bad/a"):
            with self.subTest(href=href):
                self.assertIsNone(site_path(href, SITE))

    def test_files_keep_their_name(self):
        self.assertEqual(normalize_path("/llms.txt"), "/llms.txt")
        self.assertEqual(normalize_path("/v2.0"), "/v2.0/")

    def test_encoded_paths(self):
        self.assertEqual(site_path("/gu%C3%ADa", SITE), "/gu\u00eda/")

    def test_site_in_a_subfolder(self):
        self.assertEqual(site_path("/docs/a", SITE + "/docs"), "/a/")
        self.assertEqual(site_path("https://example.com/docs", SITE + "/docs"), "/")
        self.assertIsNone(site_path("/docs-old/a", SITE + "/docs"))


if __name__ == "__main__":
    unittest.main()
