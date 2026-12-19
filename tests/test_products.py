import unittest

from geo_harness.checks import products
from geo_harness.checks.products import offer_complete, product_text
from tests.helpers import WORDS, SiteCase, page

OFFER = {"@type": "Offer", "price": "129.00", "priceCurrency": "USD", "availability": "https://schema.org/InStock"}
PRODUCT = {"@type": "Product", "name": "Trail Runner 2", "sku": "TR2", "offers": OFFER}
SPECS = ("<table><tr><th>Drop</th><td>6 mm</td></tr><tr><th>Weight</th><td>280 g</td></tr>"
         "<tr><th>Width</th><td>Wide</td></tr></table>")
QUESTION = "<h2>Does it run true to size?</h2><p>Yes, take your usual size.</p>"
GOOD = page(title="Trail Runner 2", body=f"<main><p>$129.00</p><p>{WORDS}</p>{SPECS}{QUESTION}</main>", jsonld=[PRODUCT])
THIN = page(title="Trail Runner 1", body=f"<main><p>{WORDS}</p><div data-price></div></main>")
STORE = {"products": [{"prefix": "/products/"}]}


class Offer(SiteCase, unittest.TestCase):
    def test_complete_product_page_passes_every_rule(self):
        ctx = self.ctx({"products/tr2/index.html": GOOD}, STORE)
        self.assertEqual(products.offer(ctx), [])
        self.assertEqual(products.specs(ctx), [])
        self.assertEqual(products.buyer_questions(ctx), [])

    def test_three_generic_lines_fail_every_rule(self):
        ctx = self.ctx({"products/tr1/index.html": THIN}, STORE)
        offer = products.offer(ctx)[0].message
        self.assertIn("/products/tr1/", offer)
        self.assertIn("no Product JSON-LD", offer)
        self.assertIn("no price in the visible text", offer)
        self.assertIn("0 spec rows, minimum 3", products.specs(ctx)[0].message)
        self.assertIn("0 buyer questions", products.buyer_questions(ctx)[0].message)

    def test_a_site_without_product_pages_passes(self):
        ctx = self.ctx({"index.html": page(body=f"<p>{WORDS}</p>"), "guides/a/index.html": THIN})
        self.assertEqual(products.offer(ctx), [])
        self.assertEqual(products.specs(ctx), [])

    def test_product_jsonld_makes_a_page_a_product_page_without_a_prefix(self):
        no_offer = page(body=f"<p>$10</p>{SPECS}{QUESTION}", jsonld=[{"@type": "Product", "name": "x"}])
        issues = products.offer(self.ctx({"shop/x/index.html": no_offer}))
        self.assertIn("no offer with price and currency", issues[0].message)

    def test_prefix_index_noindex_pages_and_plain_prefix_strings(self):
        files = {"products/index.html": THIN, "products/old/index.html": page(robots="noindex", body="<p>x</p>"),
                 "products/tr1/index.html": THIN}
        issues = products.offer(self.ctx(files, {"products": ["/products/"]}))
        self.assertEqual([i.message.split(" ")[0] for i in issues], ["/products/tr1/"])

    def test_price_only_in_jsonld_is_not_visible(self):
        hidden = page(body=f"<p>{WORDS}</p><script>var price='$129'</script>", jsonld=[PRODUCT])
        issues = products.offer(self.ctx({"products/x/index.html": hidden}, STORE))
        self.assertEqual(issues[0].message, "/products/x/ (no price in the visible text)")

    def test_visible_prices_in_several_formats(self):
        for text in ("$129", "US$ 29", "129 $", "129.00 US$", "129,90 €", "EUR 1.299", "4.500 pesos", "£12", "1 299 USD"):
            with self.subTest(text=text):
                p = page(body=f"<p>Price: {text}</p>{SPECS}{QUESTION}", jsonld=[PRODUCT])
                self.assertEqual(products.offer(self.ctx({"products/x/index.html": p}, STORE)), [])
        p = page(body="<p>Ships in 3 days, 2 colors, size 42</p>", jsonld=[PRODUCT])
        self.assertTrue(products.offer(self.ctx({"products/x/index.html": p}, STORE)))


    def test_split_offers_and_offers_on_other_nodes_do_not_count(self):
        split = {"@type": "Product", "offers": [{"@type": "Offer", "price": 10}, {"@type": "Offer", "priceCurrency": "USD"}]}
        service = [{"@type": "Product", "name": "x"}, {"@type": "Service", "offers": OFFER}]
        variants = {"@type": "ProductGroup", "hasVariant": [{"@type": "Product", "offers": OFFER}]}
        graph = {"@graph": [{"@type": "WebPage", "mainEntity": PRODUCT}]}
        for jsonld, ok in (([split], False), (service, False), ([variants], True), ([graph], True)):
            with self.subTest(jsonld=jsonld):
                p = page(body="<p>$10</p>", jsonld=jsonld)
                self.assertEqual(products.offer(self.ctx({"products/x/index.html": p}, STORE)) == [], ok)


    def test_the_main_product_needs_the_offer_not_a_related_one(self):
        related = {"@type": "WebPage", "mainEntity": {"@type": "Product", "name": "x",
                                                      "mentions": {"@type": "Product", "offers": OFFER}}}
        p = page(body="<p>$10</p>", jsonld=[related])
        self.assertIn("no offer with price and currency", products.offer(self.ctx({"products/x/index.html": p}, STORE))[0].message)

    def test_an_offer_given_by_id_is_read_where_it_is_defined(self):
        graph = {"@graph": [{"@type": "Product", "name": "x", "offers": {"@id": "#offer"}}, {**OFFER, "@id": "#offer"}]}
        p = page(body="<p>$129</p>", jsonld=[graph])
        self.assertEqual(products.offer(self.ctx({"products/x/index.html": p}, STORE)), [])

    def test_hidden_text_is_not_visible(self):
        for hidden in ("<p hidden>$129</p>", '<p style="display: none">$129</p>', '<p class="sr-only">$129</p>'):
            with self.subTest(hidden=hidden):
                p = page(body=f"<p>{WORDS}</p>{hidden}", jsonld=[PRODUCT])
                ctx = self.ctx({"products/x/index.html": p}, {**STORE, "hidden_classes": ["sr-only"]})
                self.assertIn("no price in the visible text", products.offer(ctx)[0].message)
        p = page(body=f"<p>$129</p><div hidden>{SPECS}{QUESTION}</div>", jsonld=[PRODUCT])
        ctx = self.ctx({"products/x/index.html": p}, STORE)
        self.assertTrue(products.specs(ctx))
        self.assertTrue(products.buyer_questions(ctx))

    def test_a_prefix_without_slash_names_the_section_only(self):
        files = {"products/index.html": THIN, "products-guide/index.html": THIN, "products/x/index.html": THIN}
        issues = products.offer(self.ctx(files, {"products": ["/products"]}))
        self.assertEqual([i.message.split(" ")[0] for i in issues], ["/products/x/"])


class OfferComplete(unittest.TestCase):
    def test_price_and_currency_must_be_on_one_offer(self):
        self.assertTrue(offer_complete(OFFER))
        self.assertFalse(offer_complete({"@type": "Offer", "price": 10}))
        self.assertFalse(offer_complete({"@type": "Offer", "priceCurrency": "EUR",
                                         "priceSpecification": {"@type": "PriceSpecification"}}))
        self.assertTrue(offer_complete({"priceSpecification": [{"price": 10, "priceCurrency": "EUR"}]}))
        self.assertTrue(offer_complete({"priceCurrency": "EUR", "priceSpecification": {"price": 10}}))
        self.assertTrue(offer_complete({"@type": "AggregateOffer", "lowPrice": 99, "priceCurrency": "EUR"}))
        self.assertTrue(offer_complete({"@type": "AggregateOffer", "offers": [{"price": 99, "priceCurrency": "EUR"}]}))
        self.assertFalse(offer_complete({"price": "", "priceCurrency": "EUR"}))
        self.assertFalse(offer_complete({"price": "  ", "priceCurrency": "  "}))


class ProductText(unittest.TestCase):
    def test_spec_rows_need_a_label_and_a_value(self):
        self.assertEqual(product_text(SPECS).spec_rows, 3)
        self.assertEqual(product_text("<dl><dt>Drop</dt><dd>6 mm</dd><dt>Width</dt><dd> </dd></dl>").spec_rows, 1)
        self.assertEqual(product_text("<dl><dt>Weight<dd>280 g<dt>Drop<dd>6 mm<dt>Width<dd>Wide</dl>").spec_rows, 3)
        header_and_empty = ("<table><tr><th>Attribute</th><th>Value</th></tr><tr><td>Weight</td><td></td></tr>"
                            "<tr><td>menu</td></tr></table>")
        self.assertEqual(product_text(header_and_empty).spec_rows, 0)

    def test_comments_scripts_and_templates_are_not_content(self):
        html = ("<!-- <table><tr><td>a</td><td>1</td></tr></table><h2>Old?</h2> -->"
                "<template><h2>Later?</h2></template><script>document.write('<h2>No?</h2>')</script>")
        text = product_text(html)
        self.assertEqual((text.spec_rows, text.questions), (0, set()))

    def test_questions_ignore_icons_and_count_once(self):
        html = ('<h3><button>Fits wide feet?<span aria-hidden="true">+</span></button></h3>'
                "<details><summary>Can I return them? </summary>Yes.</details><dt>Waterproof?</dt><dd>No</dd>"
                "<h2>Specs</h2><h2>Fits <em>wide</em> feet?</h2>")
        self.assertEqual(product_text(html).questions, {"fits wide feet?", "can i return them?", "waterproof?"})

    def test_unclosed_elements_close_with_their_parent(self):
        html = "<table><tr><td>Drop<td>6 mm</tr><tr><td>Weight<td>280 g</tr></table><h2>Size?<br></h2><img src=x>"
        text = product_text(html)
        self.assertEqual(text.spec_rows, 2)
        self.assertEqual(text.questions, {"size?"})


class Thresholds(SiteCase, unittest.TestCase):
    def test_minimums_are_configurable_and_inclusive(self):
        two = page(body="<p>$10</p><table><tr><td>a</td><td>1</td></tr><tr><td>b</td><td>2</td></tr></table>",
                   jsonld=[PRODUCT])
        files = {"products/x/index.html": two}
        self.assertTrue(products.specs(self.ctx(files, STORE)))
        rules = {"rules": {"R22": {"level": "warn", "min_specs": 2}, "R23": {"level": "warn", "min_questions": 0}}}
        ctx = self.ctx(files, {**STORE, **rules})
        self.assertEqual(products.specs(ctx), [])
        self.assertEqual(products.buyer_questions(ctx), [])


if __name__ == "__main__":
    unittest.main()
