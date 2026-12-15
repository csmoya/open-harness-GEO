import unittest

from geo_harness.checks import links
from tests.helpers import SiteCase, page


class InternalLinks(SiteCase, unittest.TestCase):
    def check(self, hrefs, extra=None, config=None):
        body = " ".join(f'<a href="{h}">x</a>' for h in hrefs)
        return links.internal_links(self.ctx({"index.html": page(body=body), "a/index.html": page(), **(extra or {})}, config))

    def test_links_that_exist_pass(self):
        extra = {"llms.txt": "x", "old.html": "x", "draft/index.html": page(robots="noindex"), "node.js/index.html": page()}
        self.assertEqual(self.check(["/a", "/a/#s", "a/", "#top", "/llms.txt", "/old", "/draft/", "/node.js",
                                     "https://other.test/gone", "mailto:x@example.com"], extra), [])

    def test_broken_link_in_a_shared_block_is_one_issue(self):
        footer = '<footer><a href="/gone">x</a></footer>'
        issues = links.internal_links(self.ctx({f"{p}/index.html": page(body=footer) for p in "abc"}))
        self.assertEqual([i.message for i in issues], ["does not exist: /gone/ linked from 3 page(s), e.g. /a/"])
        self.assertFalse(issues[0].advisory)

    def test_most_linked_target_first(self):
        files = {"a/index.html": page(body='<a href="/one">x</a><a href="/two">x</a>'), "b/index.html": page(body='<a href="/two">x</a>')}
        self.assertIn("/two/", links.internal_links(self.ctx(files))[0].message)

    def test_links_on_noindex_pages_do_not_count(self):
        self.assertEqual(links.internal_links(self.ctx({"d/index.html": page(robots="noindex", body='<a href="/gone">x</a>')})), [])

    def test_redirected_links_only_warn(self):
        rules = "# old\n/old /a 301\n/blog/* /a/:splat\n/u/:id/edit /a\n"
        issues = self.check(["/old", "/blog/x/y", "/u/7/edit"], {"_redirects": rules})
        self.assertEqual([i.advisory for i in issues], [True] * 3)

    def test_redirect_patterns_do_not_match_more_than_they_say(self):
        issues = self.check(["/old/more", "/u/7/8/edit"], {"_redirects": "/old /a\n/u/:id/edit /a\n"})
        self.assertEqual([i.advisory for i in issues], [False, False])

    def test_rewrites_are_not_detours(self):
        self.assertFalse(self.check(["/app"], {"_redirects": "/app /index.html 200\n"})[0].advisory)

    def test_ignored_prefixes(self):
        self.assertEqual(self.check(["/cdn-cgi/l/email"]), [])
        self.assertEqual(self.check(["/app/login"], config={"rules": {"R18": {"level": "block", "ignore": ["/app/"]}}}), [])


if __name__ == "__main__":
    unittest.main()
