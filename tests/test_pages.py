import unittest

from geo_harness.checks import pages
from tests.helpers import WORDS, SiteCase, article, guide, page

SITEMAP = ("<urlset><url><loc>https://example.com/guides/a/</loc><lastmod>{}</lastmod></url>"
           "<url><loc>https://example.com/</loc><lastmod>2026-01-01</lastmod></url></urlset>")


class Snippets(SiteCase, unittest.TestCase):
    def test_each_opt_out_is_caught(self):
        for robots, body in (("nosnippet", ""), ("max-snippet:0", ""), ("index, max-snippet: 0", ""),
                             (None, "<div data-nosnippet>x</div>")):
            with self.subTest(robots=robots, body=body):
                self.assertEqual(len(pages.snippet_eligible(self.ctx({"index.html": page(robots=robots, body=body)}))), 1)

    def test_limited_snippet_and_noindex_pages_pass(self):
        files = {"index.html": page(robots="max-snippet:50"), "x/index.html": page(robots="noindex, nosnippet")}
        self.assertEqual(pages.snippet_eligible(self.ctx(files)), [])


class Text(SiteCase, unittest.TestCase):
    def test_good_page_passes(self):
        self.assertEqual(pages.text_content(self.ctx({"index.html": page(body=f"<p>{WORDS}</p>")})), [])

    def test_no_h1_few_words_and_missing_alt(self):
        issues = pages.text_content(self.ctx({"index.html": page(h1=None, body='<p>short</p><img src="x">')}))
        msg = issues[0].message
        self.assertIn("no h1", msg)
        self.assertIn("words", msg)
        self.assertIn("1 img without alt", msg)

    def test_threshold_is_configurable_and_inclusive(self):
        body = "<p>" + " ".join(["w"] * 9) + "</p>"  # + 1 word in the h1 = 10
        ctx = self.ctx({"index.html": page(body=body, h1="Heading")}, {"rules": {"R10": {"level": "block", "min_words": 10}}})
        self.assertEqual(pages.text_content(ctx), [])

    def test_many_pages_are_summarized(self):
        files = {f"p{i}/index.html": page(h1=None, body=WORDS) for i in range(8)}
        issues = pages.text_content(self.ctx(files))
        self.assertEqual(len(issues), 6)
        self.assertIn("3 more", issues[-1].message)


class Authorship(SiteCase, unittest.TestCase):
    def test_complete_article_passes(self):
        self.assertEqual(pages.authorship(self.ctx({"guides/a/index.html": guide(WORDS)})), [])

    def test_pages_without_article_are_skipped(self):
        self.assertEqual(pages.authorship(self.ctx({"index.html": page(body=WORDS)})), [])

    def test_missing_jsonld_author(self):
        html = guide(WORDS, jsonld=article(author=False))
        self.assertIn("no author in JSON-LD", pages.authorship(self.ctx({"guides/a/index.html": html}))[0].message)

    def test_author_list_with_id_is_fine(self):
        art = article(author=False)
        art["author"] = [{"@id": "https://example.com/#ada"}]
        self.assertEqual(pages.authorship(self.ctx({"guides/a/index.html": guide(WORDS, jsonld=art)})), [])

    def test_name_not_visible_and_link_only_in_footer(self):
        html = page(body='<article><p>text</p></article><footer><a href="/about/ada/">about</a></footer>', jsonld=[article()])
        msg = pages.authorship(self.ctx({"guides/a/index.html": html}))[0].message
        self.assertIn("author name not visible", msg)
        self.assertIn("no byline link", msg)

    def test_absolute_author_link_counts(self):
        html = page(body='<article><p>By <a href="https://example.com/about/ada/#top">Ada Park</a></p></article>',
                    jsonld=[article()])
        self.assertEqual(pages.authorship(self.ctx({"guides/a/index.html": html})), [])


class Dates(SiteCase, unittest.TestCase):
    def files(self, published="2026-01-01", modified="2026-02-01", lastmod="2026-02-01"):
        return {"guides/a/index.html": guide(WORDS, jsonld=article(published, modified)),
                "sitemap.xml": SITEMAP.format(lastmod)}

    def test_consistent_dates_pass(self):
        self.assertEqual(pages.honest_dates(self.ctx(self.files())), [])

    def test_same_day_published_and_modified_passes(self):
        self.assertEqual(pages.honest_dates(self.ctx(self.files("2026-02-01", "2026-02-01"))), [])

    def test_lastmod_with_time_matches_the_day(self):
        self.assertEqual(pages.honest_dates(self.ctx(self.files(lastmod="2026-02-01T10:00:00+00:00"))), [])

    def test_lastmod_behind(self):
        self.assertIn("!= dateModified", pages.honest_dates(self.ctx(self.files(lastmod="2026-01-15")))[0].message)

    def test_modified_before_published(self):
        issues = pages.honest_dates(self.ctx(self.files("2026-03-01", "2026-02-01")))
        self.assertIn("before datePublished", issues[0].message)

    def test_future_date(self):
        issues = pages.honest_dates(self.ctx(self.files(modified="2027-01-01", lastmod="2027-01-01")))
        self.assertIn("future", issues[0].message)

    def test_missing_dates_and_missing_lastmod(self):
        files = {"guides/a/index.html": guide(WORDS, jsonld={"@type": "Article", "author": {"name": "A"}}),
                 "guides/b/index.html": guide(WORDS), "sitemap.xml": SITEMAP.format("2026-02-01")}
        messages = " ".join(i.message for i in pages.honest_dates(self.ctx(files)))
        self.assertIn("missing datePublished", messages)
        self.assertIn("/guides/b/ (no lastmod", messages)

    def test_no_sitemap(self):
        self.assertIn("sitemap.xml", pages.honest_dates(self.ctx({"index.html": page()}))[0].message)


class InboundLinks(SiteCase, unittest.TestCase):
    def test_counts_distinct_prose_sources_only(self):
        files = {
            "guides/a/index.html": guide(WORDS, links=["/guides/c/", "/guides/c/"]),
            "guides/b/index.html": guide(WORDS, links=["https://example.com/guides/c/#x"]),
            "guides/c/index.html": guide(WORDS, links=["/guides/c/"]),
            "index.html": page(body='<main><a href="/guides/a/">home links do not count</a></main>'),
        }
        msgs = [i.message for i in pages.inbound_links(self.ctx(files))]
        self.assertFalse(any("/guides/c/" in m for m in msgs))
        self.assertTrue(any(m.startswith("/guides/a/ gets 0") for m in msgs))

    def test_self_links_do_not_count(self):
        files = {"guides/a/index.html": guide(WORDS, links=["/guides/a/", "/guides/b/"]),
                 "guides/b/index.html": guide(WORDS, links=["/guides/a/"])}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files))]
        self.assertIn("/guides/a/ gets 1 prose link(s), minimum 2", msgs)

    def test_related_block_does_not_count(self):
        related = '<article><p>x</p><section class="related"><a href="/guides/b/">b</a></section></article>'
        files = {"guides/a/index.html": page(body=related, jsonld=[article()]), "guides/b/index.html": guide(WORDS)}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files))]
        self.assertTrue(any(m.startswith("/guides/b/ gets 0") for m in msgs))

    def test_excluded_sources(self):
        files = {"guides/news/index.html": guide(WORDS, links=["/guides/b/"]),
                 "guides/x/index.html": guide(WORDS, links=["/guides/b/"]), "guides/b/index.html": guide(WORDS)}
        cfg = {"rules": {"R13": {"level": "warn", "min_inbound": 2, "exclude_sources": ["/guides/news/"]}}}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files, cfg))]
        self.assertTrue(any(m.startswith("/guides/b/ gets 1") for m in msgs))

    def test_new_paths_limit_the_targets(self):
        files = {"guides/a/index.html": guide(WORDS), "guides/b/index.html": guide(WORDS)}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files, new=["/guides/b/"]))]
        self.assertEqual(len(msgs), 1)
        self.assertIn("/guides/b/", msgs[0])


class AnswerFirst(SiteCase, unittest.TestCase):
    CFG = {"rules": {"R14": {"level": "warn", "answer_class": "answer", "max_first_sentence_words": 35,
                             "filler_openers": ["welcome", "in this guide"]}}}

    def check(self, html, url="guides/a/index.html", cfg=None):
        return pages.answer_first(self.ctx({url: html}, self.CFG if cfg is None else cfg))

    def test_short_answer_passes(self):
        self.assertEqual(self.check(guide(WORDS)), [])

    def test_only_the_first_sentence_is_measured(self):
        answer = "Short first sentence. " + " ".join(["More"] * 80) + "."
        self.assertEqual(self.check(guide(WORDS, answer=answer)), [])

    def test_long_first_sentence(self):
        answer = " ".join(["word"] * 36) + "."
        self.assertIn("36 words", self.check(guide(WORDS, answer=answer))[0].message)

    def test_exactly_the_limit_passes(self):
        self.assertEqual(self.check(guide(WORDS, answer=" ".join(["word"] * 35) + ".")), [])

    def test_filler_opener(self):
        self.assertIn("filler", self.check(guide(WORDS, answer="In this guide we explain it."))[0].message)

    def test_missing_answer_class(self):
        html = guide(WORDS).replace('class="answer"', 'class="intro"')
        self.assertIn("lacks class", self.check(html)[0].message)

    def test_answer_class_optional(self):
        html = guide(WORDS).replace('class="answer"', "")
        self.assertEqual(self.check(html, cfg={}), [])

    def test_no_paragraph_after_h1(self):
        self.assertIn("no paragraph", self.check(page(body="<ul><li>x</li></ul>"))[0].message)

    def test_non_guides_are_skipped(self):
        self.assertEqual(self.check(page(body="<p>Welcome to the page.</p>"), url="about/index.html"), [])

    def test_first_sentence_split(self):
        self.assertEqual(pages.first_sentence("It works. Then more. And more."), "It works.")
        self.assertEqual(pages.first_sentence("Version 2.1 is out. Next."), "Version 2.1 is out.")


class Entity(SiteCase, unittest.TestCase):
    def home(self, sameas):
        return {"index.html": page(jsonld=[{"@type": ["Organization", "Thing"], "sameAs": sameas}])}

    def test_target_reached(self):
        urls = [f"https://p{i}.test" for i in range(4)]
        self.assertEqual(pages.entity(self.ctx(self.home(urls))), [])

    def test_below_target_is_advisory(self):
        issues = pages.entity(self.ctx(self.home(["https://a.test", "https://b.test"])))
        self.assertTrue(issues[0].advisory)

    def test_below_minimum_blocks_and_http_does_not_count(self):
        issues = pages.entity(self.ctx(self.home(["https://a.test", "http://b.test"])))
        self.assertFalse(issues[0].advisory)
        self.assertIn("1 https", issues[0].message)

    def test_single_string_sameas(self):
        self.assertEqual(pages.home_sameas(self.ctx(self.home("https://a.test")).site.pages), ["https://a.test"])

    def test_no_organization(self):
        self.assertIn("no Organization", pages.entity(self.ctx({"index.html": page()}))[0].message)


if __name__ == "__main__":
    unittest.main()
