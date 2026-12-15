import unittest

from geo_harness.checks import head
from tests.helpers import SiteCase, page

URL = "https://example.com"


def canon(*hrefs):
    return "".join(f'<link rel="canonical" href="{h}">' for h in hrefs)


def alt(**langs):
    return "".join(f'<link rel="alternate" hreflang="{k.replace("_", "-")}" href="{v}">' for k, v in langs.items())


class Canonical(SiteCase, unittest.TestCase):
    def check(self, tags, extra=None):
        files = {"a/index.html": page(head=tags), "b/index.html": page(head=canon(URL + "/b/")), **(extra or {})}
        return [(i.advisory, i.message) for i in head.canonical(self.ctx(files))]

    def test_own_canonical_passes_with_or_without_slash(self):
        self.assertEqual(self.check(canon(URL + "/a/")), [])
        self.assertEqual(self.check(canon(URL + "/a")), [])

    def test_missing_or_repeated_only_warns(self):
        self.assertEqual(self.check(""), [(True, "/a/ has no canonical")])
        self.assertEqual(self.check(canon(URL + "/a", URL + "/a/")), [(True, "/a/ repeats the same canonical 2 times")])

    def test_blocking_cases(self):
        for tags, expected in ((canon(URL + "/a/", ""), "empty canonical"), (canon(""), "empty canonical"),
                               (canon(URL + "/a/", URL + "/b/"), "conflicting canonicals"),
                               (canon(URL + "/gone/"), "/gone/, which is not an indexable page"),
                               (canon("https:/example.com/a/"), "not an absolute URL"), (canon("/a/"), "not an absolute URL"),
                               (canon("http://example.com/a/"), "not an absolute URL"),
                               (canon("https://staging.test/a/"), "not an absolute URL")):
            with self.subTest(tags=tags):
                (advisory, message), = self.check(tags)
                self.assertFalse(advisory)
                self.assertIn(expected, message)

    def test_deliberate_duplicate_is_fine_until_it_is_in_the_sitemap(self):
        self.assertEqual(self.check(canon(URL + "/b/")), [])
        sitemap = {"sitemap.xml": f"<loc>{URL}/a</loc><loc>{URL}/b</loc>"}
        self.assertIn("in the sitemap, but its canonical is /b/", self.check(canon(URL + "/b/"), sitemap)[0][1])


class Names(SiteCase, unittest.TestCase):
    def check(self, **files):
        pages = {f"{k}/index.html": v for k, v in files.items()}
        return [(i.advisory, i.message) for i in head.titles_and_descriptions(self.ctx(pages))]

    @staticmethod
    def named(title, *descriptions, extra=""):
        return page(title=title, head="".join(f'<meta name="description" content="{d}">' for d in descriptions) + extra)

    def test_distinct_names_pass(self):
        self.assertEqual(self.check(a=self.named("A", "da"), b=self.named("B", "db")), [])

    def test_title_problems_block(self):
        self.assertEqual(self.check(a=self.named("", "d")), [(False, "/a/ has no title")])
        self.assertEqual(self.check(a=self.named("A", "d", extra="<title>B</title>")), [(False, "/a/ has 2 title tags")])
        self.assertEqual(self.check(a=self.named("A", "da"), b=self.named("A", "db")),
                         [(False, "2 pages share the title 'A': /a/, /b/")])

    def test_description_problems_warn(self):
        self.assertEqual(self.check(a=self.named("A")), [(True, "/a/ has no meta description")])
        self.assertEqual(self.check(a=self.named("A", " ")), [(True, "/a/ has no meta description")])
        self.assertEqual(self.check(a=self.named("A", "x", "y")), [(True, "/a/ has 2 meta descriptions")])
        self.assertEqual(self.check(a=self.named("A", "d"), b=self.named("B", "d")),
                         [(True, "2 pages share the description 'd': /a/, /b/")])

    def test_noindex_and_declared_duplicates_are_not_compared(self):
        files = {"a/index.html": self.named("A", "d"), "dup/index.html": self.named("A", "d", extra=canon(URL + "/a/")),
                 "n/index.html": page(title="A", robots="noindex")}
        self.assertEqual(head.titles_and_descriptions(self.ctx(files)), [])


class Hreflang(SiteCase, unittest.TestCase):
    PAIR = dict(en=URL + "/a/", es=URL + "/es/a", x_default=URL + "/a/")

    def check(self, a, es=None):
        files = {"a/index.html": page(head=a), "es/a/index.html": page(head=alt(**self.PAIR) if es is None else es)}
        return [(i.advisory, i.message) for i in head.hreflang(self.ctx(files)) if i.message.startswith("/a/")]

    def test_complete_pair_passes_and_pages_without_hreflang_are_skipped(self):
        self.assertEqual(self.check(alt(**self.PAIR)), [])
        self.assertEqual(head.hreflang(self.ctx({"index.html": page()})), [])

    def test_external_alternate_is_not_followed(self):
        self.assertEqual(self.check(alt(**self.PAIR, fr="https://example.fr/a/")), [])

    def test_blocking_cases(self):
        own = dict(self.PAIR)
        cases = ((alt(**{**own, "it": ""}), None, "hreflang without a URL: it"),
                 (alt(**own, english=URL + "/a/"), None, "invalid language code: english"),
                 (alt(**own) + alt(es=URL + "/a/"), None, "two URLs for the same language: es"),
                 (alt(es=URL + "/es/a/"), None, "does not list itself"),
                 (alt(**own, it=URL + "/it/a/"), None, "/it/a/ is not an indexable page"),
                 (alt(**own), "", "/es/a/ does not link back"))
        for a, es, expected in cases:
            with self.subTest(expected=expected):
                (advisory, message), = self.check(a, es)
                self.assertFalse(advisory)
                self.assertIn(expected, message)

    def test_valid_codes(self):
        for code in ("pt-br", "zh-Hant", "zh-Hant-TW", "es-419"):
            self.assertTrue(head._LANG.match(code), code)

    def test_missing_x_default_only_warns(self):
        tags = alt(en=URL + "/a/", es=URL + "/es/a/")
        self.assertEqual(self.check(tags), [(True, "/a/ has no x-default")])


if __name__ == "__main__":
    unittest.main()
