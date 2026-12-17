import datetime
import unittest

from geo_harness.refreshes import RefreshLog, read_export
from geo_harness.site import Site
from tests.helpers import SiteCase, page

SETTINGS = {"measure_after_days": 60, "control_days": 90, "min_impressions": 30, "substantial_change": 0.30}
DAY = datetime.date(2026, 12, 1)


def body(n):
    return page(body="<article><p>" + " ".join(["w"] * n) + "</p></article>", h1=None)


class Refreshes(SiteCase, unittest.TestCase):
    def setUp(self):
        self.root = self.site_dir({
            "guides/a/index.html": body(100), "guides/b/index.html": body(50), "guides/c/index.html": body(50),
            "guides/d/index.html": body(50), "blog/x/index.html": body(50),
            "base.csv": "page,clicks,impressions,ctr,position\nhttps://example.com/guides/a/,1,100,1%,9\n"
                        "https://example.com/guides/b/,0,10,0%,30\nhttps://example.com/guides/c/,2,95,2%,12\n"
                        "https://example.com/guides/d/,1,120,1%,8\nhttps://example.com/blog/x/,1,100,1%,9\n",
        })

    def log(self, today=DAY):
        return RefreshLog(self.root / "log.jsonl", Site(self.root), SETTINGS, today)

    def baseline(self):
        return read_export(self.root / "base.csv", "https://example.com")

    def test_read_export(self):
        self.assertEqual(self.baseline()["/guides/a/"], {"clicks": 1.0, "impressions": 100.0, "position": 9.0})

    def test_read_export_without_trailing_slash(self):
        f = self.root / "x.csv"
        f.write_text("Page,Clicks,Impressions,CTR,Position\nhttps://example.com/guides/a,1,100,1%,9\n", encoding="utf-8")
        self.assertEqual(list(read_export(f, "https://example.com")), ["/guides/a/"])

    def test_register_picks_closest_controls_in_the_same_section(self):
        ev = self.log().register("/guides/a/", "rewrite", self.baseline(), 2)
        self.assertEqual(ev["controls"], ["/guides/c/", "/guides/d/"])
        self.assertEqual(ev["words_before"], 100)

    def test_controls_and_page_are_frozen_until_their_days(self):
        self.log().register("/guides/a/", "rewrite", self.baseline(), 2)
        frozen = self.log(DAY + datetime.timedelta(days=59)).frozen()
        self.assertIn("/guides/a/", frozen)
        self.assertIn("/guides/c/", frozen)
        later = self.log(DAY + datetime.timedelta(days=60)).frozen()
        self.assertNotIn("/guides/a/", later)
        self.assertIn("/guides/c/", later)
        self.assertEqual(self.log(DAY + datetime.timedelta(days=90)).frozen(), {})

    def test_cannot_refresh_a_frozen_page(self):
        self.log().register("/guides/a/", "rewrite", self.baseline(), 2)
        with self.assertRaises(ValueError):
            self.log().register("/guides/c/", "touch", self.baseline(), 1)

    def test_close_classifies_change(self):
        self.log().register("/guides/a/", "rewrite", self.baseline(), 1)
        (self.root / "guides/a/index.html").write_text(body(140))
        ev = self.log().close("/guides/a/")
        self.assertEqual((ev["words_after"], ev["change"], ev["kind"]), (140, 0.4, "substantial"))

    def test_close_small_change_is_touch_up(self):
        self.log().register("/guides/a/", "typo", self.baseline(), 1)
        (self.root / "guides/a/index.html").write_text(body(105))
        self.assertEqual(self.log().close("/guides/a/")["kind"], "touch-up")

    def test_close_unknown(self):
        with self.assertRaises(KeyError):
            self.log().close("/guides/a/")

    def test_measure_against_controls(self):
        self.log().register("/guides/a/", "rewrite", self.baseline(), 2)
        before = {"/guides/a/": {"impressions": 100}, "/guides/c/": {"impressions": 100}, "/guides/d/": {"impressions": 100}}
        after = {"/guides/a/": {"impressions": 150}, "/guides/c/": {"impressions": 110}, "/guides/d/": {"impressions": 130}}
        line = self.log().measure(before, after)[0]
        self.assertIn("+50% vs +20% for controls -> +30%", line)
        self.assertNotIn("noise", line)

    def test_measure_flags_thin_data(self):
        self.log().register("/guides/a/", "rewrite", self.baseline(), 1)
        before = {"/guides/a/": {"impressions": 10}, "/guides/c/": {"impressions": 10}}
        after = {"/guides/a/": {"impressions": 20}, "/guides/c/": {"impressions": 10}}
        self.assertIn("noise", self.log().measure(before, after)[0])

    def test_missing_after_is_not_a_drop_to_zero(self):
        self.log().register("/guides/a/", "edit", self.baseline(), 1)
        after = self.baseline()
        del after["/guides/a/"]
        self.assertIn("cannot measure", self.log().measure(self.baseline(), after)[0])
        after["/guides/a/"] = {"impressions": 0}
        self.assertIn("-100%", self.log().measure(self.baseline(), after)[0])

    def test_measure_without_baseline(self):
        self.log().register("/guides/a/", "rewrite", self.baseline(), 1)
        self.assertIn("cannot measure", self.log().measure({}, {})[0])


if __name__ == "__main__":
    unittest.main()
