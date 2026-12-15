import json
import unittest

from geo_harness.checks import discovery
from tests.helpers import SiteCase, page

ROBOTS_OK = "User-agent: *\nContent-Signal: search=yes, ai-input=yes, ai-train=no\nAllow: /\nSitemap: https://example.com/sitemap.xml\n"
LLMS_OK = "# Acme Notes\n\n> Notes as files.\n"


class Robots(SiteCase, unittest.TestCase):
    def test_complete_robots_passes(self):
        self.assertEqual(discovery.robots(self.ctx({"robots.txt": ROBOTS_OK})), [])

    def test_missing_file(self):
        self.assertIn("missing", discovery.robots(self.ctx({}))[0].message)

    def test_missing_content_signal(self):
        issues = discovery.robots(self.ctx({"robots.txt": "Sitemap: https://example.com/sitemap.xml\n"}))
        self.assertEqual(len(issues), 1)
        self.assertIn("Content-Signal", issues[0].message)

    def test_unknown_content_signal_value(self):
        text = ROBOTS_OK.replace("ai-train=no", "ai-train=maybe")
        self.assertIn("ai-train=maybe", discovery.robots(self.ctx({"robots.txt": text}))[0].message)

    def test_sitemap_on_another_host_does_not_count(self):
        text = ROBOTS_OK.replace("https://example.com/", "https://other.test/")
        self.assertIn("Sitemap", discovery.robots(self.ctx({"robots.txt": text}))[0].message)

    def test_parse_content_signal(self):
        self.assertEqual(discovery.parse_content_signal("content-signal: Search=YES ,ai-train=no"),
                         {"search": "yes", "ai-train": "no"})


class LlmsTxt(SiteCase, unittest.TestCase):
    def test_passes(self):
        self.assertEqual(discovery.llms_txt(self.ctx({"llms.txt": LLMS_OK})), [])

    def test_needs_h1(self):
        issues = discovery.llms_txt(self.ctx({"llms.txt": "Acme Notes\n"}))
        self.assertIn("H1", issues[0].message)

    def test_needs_brand(self):
        issues = discovery.llms_txt(self.ctx({"llms.txt": "# Something else\n"}))
        self.assertIn("Acme Notes", issues[0].message)

    def test_disambiguation_and_patterns(self):
        ctx = self.ctx({"llms.txt": LLMS_OK}, {"site": {"url": "https://example.com", "brand": "Acme Notes",
                                                        "confused_with": ["acme.app"]},
                                               "rules": {"R2": {"level": "block", "must_contain": [r"index\.md"]}}})
        messages = [i.message for i in discovery.llms_txt(ctx)]
        self.assertEqual(len(messages), 2)
        self.assertIn("acme.app", messages[0])


class AgentFiles(SiteCase, unittest.TestCase):
    def test_agents_md_patterns(self):
        ctx = self.ctx({"agents.md": "Connect it. Check that it works."},
                       {"rules": {"R3": {"level": "block", "must_contain": ["Check that it works", "https://"]}}})
        self.assertEqual([i.message for i in discovery.agents_md(ctx)], ["agents.md does not match: https://"])

    def test_auth_md_default_needs_oauth(self):
        self.assertEqual(discovery.auth_md(self.ctx({"auth.md": "Use OAuth 2.1"})), [])
        self.assertTrue(discovery.auth_md(self.ctx({"auth.md": "Use a password"})))

    def test_ai_catalog(self):
        good = {"entries": [{"identifier": "mcp", "representativeQueries": ["q"]}]}
        bad = {"entries": [{"identifier": "mcp"}]}
        self.assertEqual(discovery.ai_catalog(self.ctx({".well-known/ai-catalog.json": json.dumps(good)})), [])
        self.assertIn("mcp", discovery.ai_catalog(self.ctx({".well-known/ai-catalog.json": json.dumps(bad)}))[0].message)
        self.assertIn("no entries", discovery.ai_catalog(self.ctx({".well-known/ai-catalog.json": "{}"}))[0].message)
        self.assertIn("not valid JSON", discovery.ai_catalog(self.ctx({".well-known/ai-catalog.json": "{"}))[0].message)

    def test_server_card_mentions_endpoint(self):
        cfg = {"rules": {"R6": {"level": "block", "mcp_url": "https://api.example.com/mcp"}}}
        card = ".well-known/mcp/server-card.json"
        ok = self.ctx({card: json.dumps({"remotes": [{"url": "https://api.example.com/mcp"}]})}, cfg)
        bad = self.ctx({card: json.dumps({"remotes": []})}, cfg)
        self.assertEqual(discovery.mcp_server_card(ok), [])
        self.assertEqual(len(discovery.mcp_server_card(bad)), 1)


class MarkdownAndSearch(SiteCase, unittest.TestCase):
    def test_home_markdown_required(self):
        self.assertTrue(discovery.markdown_mirror(self.ctx({"index.html": page()})))
        self.assertEqual(discovery.markdown_mirror(self.ctx({"index.html": page(), "index.md": "# Home"})), [])

    def test_all_pages_markdown(self):
        files = {"index.html": page(), "index.md": "#", "a/index.html": page(), "b/index.html": page(), "b/index.md": "#"}
        ctx = self.ctx(files, {"rules": {"R7": {"level": "block", "all_pages": True}}})
        self.assertIn("/a/", discovery.markdown_mirror(ctx)[0].message)

    def test_search_index_stale(self):
        files = {"index.html": page(), "a/index.html": page(), "x/index.html": page(robots="noindex"),
                 "search-index.json": json.dumps([{"url": "/"}])}
        issues = discovery.search_index(self.ctx(files))
        self.assertIn("/a/", issues[0].message)
        self.assertNotIn("/x/", issues[0].message)

    def test_search_index_without_trailing_slash_passes(self):
        files = {"index.html": page(), "a/index.html": page(), "search-index.json": '["/", "/a"]'}
        self.assertEqual(discovery.search_index(self.ctx(files)), [])

    def test_search_index_with_absolute_urls_passes(self):
        files = {"index.html": page(), "a/index.html": page(),
                 "search-index.json": json.dumps({"pages": ["https://example.com/", "https://example.com/a/"]})}
        self.assertEqual(discovery.search_index(self.ctx(files)), [])


if __name__ == "__main__":
    unittest.main()
