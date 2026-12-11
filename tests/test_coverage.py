import unittest

from geo_harness.checks import coverage
from tests.helpers import SiteCase, page

TOPIC = {"export": {"pages": ["/guides/a/", "/guides/b/"],
                    "subquestions": {"cost": ["free", r"\bprice\b"], "steps": ["step"], "limits": ["cannot"]}}}


class Coverage(SiteCase, unittest.TestCase):
    def files(self):
        return {"guides/a/index.html": page(body="<article><p>It is FREE.</p></article><footer>cannot</footer>"),
                "guides/b/index.html": page(body="<article><p>Step one.</p></article>")}

    def test_gaps_use_prose_of_all_topic_pages(self):
        errors, holes = coverage.gaps(self.ctx(self.files(), {"coverage": TOPIC}))
        self.assertEqual(errors, [])
        self.assertEqual(holes, [("export", "limits")])

    def test_missing_page_is_an_error_not_a_gap(self):
        topic = {"t": {"pages": ["/guides/zzz/"], "subquestions": {}}}
        issues = coverage.subquestion_coverage(self.ctx(self.files(), {"coverage": topic}))
        self.assertFalse(issues[0].advisory)
        self.assertIn("/guides/zzz/", issues[0].message)

    def test_gaps_are_advisory_and_grouped(self):
        topic = {"t": {"pages": ["/guides/b/"], "subquestions": {"cost": ["free"], "limits": ["cannot"]}}}
        issues = coverage.subquestion_coverage(self.ctx(self.files(), {"coverage": topic}))
        self.assertEqual(len(issues), 1)
        self.assertTrue(issues[0].advisory)
        self.assertIn("cost, limits", issues[0].message)

    def test_underscore_keys_are_notes(self):
        self.assertEqual(coverage.gaps(self.ctx(self.files(), {"coverage": {"_note": "x"}})), ([], []))


if __name__ == "__main__":
    unittest.main()
