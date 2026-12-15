import unittest

from geo_harness.extract import extract


class Extract(unittest.TestCase):
    def test_visible_text_skips_script_style_svg(self):
        d = extract("<p>one</p><script>var two</script><style>.three{}</style><svg><text>four</text></svg><p>five</p>")
        self.assertEqual(d.text, "one five")

    def test_title_h1_and_robots(self):
        d = extract('<title> A  title </title><meta name="robots" content="NoIndex"><h1>Head <b>line</b></h1>')
        self.assertEqual(d.title, "A title")
        self.assertEqual(d.h1, ["Head line"])
        self.assertFalse(d.indexable)

    def test_googlebot_meta_counts_as_robots(self):
        self.assertIn("nosnippet", extract('<meta name="googlebot" content="nosnippet">').robots_directives)

    def test_images_without_alt_empty_alt_is_fine(self):
        d = extract('<img src="a.png"><img src="b.png" alt=""><img src="c.png" alt="c">')
        self.assertEqual(d.images_without_alt, 1)

    def test_jsonld_graph_and_lists_are_flattened_and_bad_json_kept_apart(self):
        html = ('<script type="application/ld+json">{"@graph": [{"@type": "A"}, {"@type": "B"}]}</script>'
                '<script type="application/ld+json">[{"@type": "C"}]</script>'
                '<script type="application/ld+json">{broken</script>')
        self.assertEqual([o["@type"] for o in extract(html).jsonld], ["A", "B", "C"])
        self.assertEqual([raw for _, raw in extract(html).jsonld_broken], ["{broken"])

    def test_head_tags(self):
        d = extract('<title>T</title><meta name="Description" content=" a  b "><link rel="canonical" href=" /x ">'
                    '<link rel="alternate" hreflang="es" href="/es"><link rel="alternate" type="application/rss+xml" href="/f">')
        self.assertEqual((d.titles, d.descriptions, d.canonicals, d.hreflang), (1, ["a b"], ["/x"], [("es", "/es")]))

    def test_svg_title_is_not_the_page_title(self):
        d = extract("<svg><title>icon</title></svg><h1>x</h1>")
        self.assertEqual((d.title, d.titles), ("", 0))

    def test_prose_links_exclude_nav_footer_aside_and_ignored_classes(self):
        html = ('<article><p><a href="/a/">a</a></p><nav><a href="/b/">b</a></nav>'
                '<div class="related"><div><a href="/c/">c</a></div></div><aside><a href="/d/">d</a></aside>'
                '<p><a href="/e/">e</a></p></article><footer><a href="/f/">f</a></footer>')
        self.assertEqual(extract(html, ["related"]).prose_links, ["/a/", "/e/"])

    def test_prose_falls_back_to_main_without_article(self):
        d = extract('<nav><a href="/x/">x</a></nav><main><p>body <a href="/y/">y</a></p></main>')
        self.assertEqual(d.prose_links, ["/y/"])
        self.assertEqual(d.prose_text, "body y")

    def test_all_anchors_keep_rel(self):
        d = extract('<a href="https://x.test" rel="nofollow ugc">x</a><a href="/y">y</a>')
        self.assertEqual(d.anchors, [("https://x.test", "nofollow ugc"), ("/y", "")])

    def test_first_paragraph_after_h1(self):
        d = extract('<p>before</p><h1>T</h1><script>x</script><p class="answer lead">The <b>answer</b>.</p><p>next</p>')
        self.assertEqual(d.first_paragraph, ("answer lead", "The answer."))

    def test_unclosed_paragraph_is_finished_by_the_next_one(self):
        d = extract("<h1>T</h1><p>first<p>second")
        self.assertEqual(d.first_paragraph, ("", "first"))

    def test_data_nosnippet_attribute(self):
        self.assertTrue(extract('<div data-nosnippet>x</div>').has_data_nosnippet)

    def test_stray_end_tags_do_not_break_the_stack(self):
        d = extract("</div><article></span><a href='/z/'>z</a></article>")
        self.assertEqual(d.prose_links, ["/z/"])


if __name__ == "__main__":
    unittest.main()
