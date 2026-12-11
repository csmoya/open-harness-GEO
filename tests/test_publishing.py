import unittest

from geo_harness.checks import publishing
from tests.helpers import SiteCase, page


def sitemap(*paths):
    return "<urlset>" + "".join(f"<url><loc>https://example.com{p}</loc></url>" for p in paths) + "</urlset>"


class SitemapGates(SiteCase, unittest.TestCase):
    def test_matching_sitemap_passes_and_noindex_pages_stay_out(self):
        files = {"index.html": page(), "a/index.html": page(), "draft/index.html": page(robots="noindex"),
                 "sitemap.xml": sitemap("/", "/a/")}
        ctx = self.ctx(files)
        self.assertEqual(publishing.sitemap_matches_disk(ctx), [])
        self.assertEqual(publishing.no_noindex_in_sitemap(ctx), [])

    def test_missing_and_extra_entries(self):
        files = {"index.html": page(), "a/index.html": page(), "draft/index.html": page(robots="noindex"),
                 "sitemap.xml": sitemap("/", "/gone/", "/draft/")}
        messages = [i.message for i in publishing.sitemap_matches_disk(self.ctx(files))]
        self.assertIn("missing from sitemap: /a/", messages)
        self.assertIn("in sitemap but not on disk: /gone/", messages)
        self.assertIn("in sitemap but noindex: /draft/", messages)

    def test_noindex_in_sitemap(self):
        files = {"index.html": page(), "draft/index.html": page(robots="noindex"), "sitemap.xml": sitemap("/", "/draft/")}
        self.assertEqual(len(publishing.no_noindex_in_sitemap(self.ctx(files))), 1)

    def test_missing_sitemap(self):
        self.assertIn("missing", publishing.sitemap_matches_disk(self.ctx({"index.html": page()}))[0].message)


class NoPageDisappears(SiteCase, unittest.TestCase):
    def cfg(self, inventory):
        return {"rules": {"G3": {"level": "block", "inventory": inventory}}}

    def test_inventory_file_relative_to_config(self):
        files = {"index.html": page(), "a/index.html": page(), "live.txt": "/\n/a/\n/b/\n# comment\n"}
        issues = publishing.no_page_disappears(self.ctx(files, self.cfg("live.txt")))
        self.assertEqual([i.message for i in issues], ["would 404: /b/"])

    def test_noindex_page_still_exists(self):
        files = {"index.html": page(), "a/index.html": page(robots="noindex"), "live.txt": "/\n/a/\n"}
        self.assertEqual(publishing.no_page_disappears(self.ctx(files, self.cfg("live.txt"))), [])

    def test_inventory_from_url_uses_fetcher(self):
        seen = []

        def fetch(url):
            seen.append(url)
            return "/\n/old/\n"
        ctx = self.ctx({"index.html": page()}, self.cfg("https://example.com/published.txt"), fetch=fetch)
        self.assertEqual([i.message for i in publishing.no_page_disappears(ctx)], ["would 404: /old/"])
        self.assertEqual(seen, ["https://example.com/published.txt"])

    def test_no_inventory_configured_is_an_issue(self):
        self.assertIn("no inventory", publishing.no_page_disappears(self.ctx({"index.html": page()}))[0].message)

    def test_empty_inventory_requires_live_evidence(self):
        cfg = self.cfg("live.txt")
        files = {"index.html": page(), "live.txt": ""}
        ctx = self.ctx(files, cfg, fetch=lambda url: sitemap("/", "/old/"))
        self.assertEqual([i.message for i in publishing.no_page_disappears(ctx)], ["would 404: /old/"])
        self.assertTrue(publishing.no_page_disappears(self.ctx(files, cfg, fetch=lambda url: "<html/>")))
        cfg["rules"]["G3"]["first_publish"] = True
        self.assertEqual(publishing.no_page_disappears(self.ctx(files, cfg)), [])

    def test_missing_inventory_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            publishing.no_page_disappears(self.ctx({"index.html": page()}, self.cfg("nope.txt")))

    def test_inventory_lines_are_indexable_pages(self):
        files = {"index.html": page(), "b/index.html": page(), "d/index.html": page(robots="noindex")}
        self.assertEqual(publishing.inventory_lines(self.ctx(files)), ["/", "/b/"])


if __name__ == "__main__":
    unittest.main()
