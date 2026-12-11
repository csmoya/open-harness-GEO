import unittest

from geo_harness.live import bots

SAMPLES = {"https://x.test": ["/", "/guide/"]}
OPEN = "User-agent: *\nAllow: /\nDisallow: /api/\n"


def fake_site(answers=None):
    """A fetcher: browser and bots get (200, 1000) unless `answers` maps a UA fragment to a response."""
    answers = answers or {}

    def fetch(url, ua):
        for fragment, response in answers.items():
            if fragment in ua:
                return response
        return 200, 1000
    return fetch


def run(robots=OPEN, answers=None, robots_only=False):
    return bots.check(SAMPLES, robots_only, fake_site(answers), lambda host: robots)


class Verdict(unittest.TestCase):
    def test_same_passes(self):
        self.assertIsNone(bots.verdict((200, 1000), (200, 1000)))

    def test_status_differs(self):
        self.assertIn("403", bots.verdict((200, 1000), (403, 10)))

    def test_half_body_is_the_boundary(self):
        self.assertIsNotNone(bots.verdict((200, 1000), (200, 499)))
        self.assertIsNone(bots.verdict((200, 1000), (200, 500)))

    def test_non_200_compares_status_only(self):
        self.assertIsNone(bots.verdict((404, 100), (404, 5)))

    def test_empty_browser_body(self):
        self.assertIsNone(bots.verdict((200, 0), (200, 0)))


class Robots(unittest.TestCase):
    def test_open_allows(self):
        self.assertTrue(bots.allowed(OPEN, "OAI-SearchBot", "/guide/"))
        self.assertFalse(bots.allowed(OPEN, "OAI-SearchBot", "/api/x"))

    def test_bot_group_overrides_star(self):
        text = "User-agent: OAI-SearchBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
        self.assertFalse(bots.allowed(text, "OAI-SearchBot", "/guide/"))
        self.assertTrue(bots.allowed(text, "PerplexityBot", "/guide/"))

    def test_bot_group_allows_even_if_star_blocks(self):
        text = "User-agent: *\nDisallow: /\n\nUser-agent: PerplexityBot\nAllow: /\n"
        self.assertTrue(bots.allowed(text, "PerplexityBot", "/x/"))
        self.assertFalse(bots.allowed(text, "bingbot", "/x/"))

    def test_longest_match_wins_and_allow_wins_ties(self):
        text = "User-agent: *\nDisallow: /guides/\nAllow: /guides/public/\n"
        self.assertTrue(bots.allowed(text, "x", "/guides/public/a"))
        self.assertFalse(bots.allowed(text, "x", "/guides/private"))
        tie = "User-agent: *\nDisallow: /a\nAllow: /a\n"
        self.assertTrue(bots.allowed(tie, "x", "/a"))

    def test_grouped_user_agents_share_rules(self):
        text = "User-agent: Googlebot\nUser-agent: bingbot\nDisallow: /x/\n"
        self.assertFalse(bots.allowed(text, "bingbot", "/x/1"))
        self.assertFalse(bots.allowed(text, "Googlebot", "/x/1"))

    def test_empty_disallow_and_comments(self):
        text = "User-agent: * # everyone\nDisallow:\n"
        self.assertTrue(bots.allowed(text, "x", "/anything"))

    def test_case_insensitive_agent(self):
        self.assertFalse(bots.allowed("User-agent: oai-searchbot\nDisallow: /\n", "OAI-SearchBot", "/"))

    def test_wildcard_suffix(self):
        self.assertFalse(bots.allowed("User-agent: *\nDisallow: /private*\n", "x", "/private-notes"))


class Check(unittest.TestCase):
    def test_all_open(self):
        self.assertEqual(run(), [])

    def test_blocked_bot_by_status(self):
        problems = run(answers={"OAI-SearchBot": (403, 50)})
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("OAI-SearchBot" in p for p in problems))

    def test_challenge_page(self):
        self.assertEqual(len(run(answers={"PerplexityBot": (200, 100)})), 2)

    def test_robots_block_skips_fetch(self):
        text = "User-agent: Claude-SearchBot\nDisallow: /guide/\n"
        problems = run(robots=text, answers={"Claude-SearchBot": (500, 0)})
        self.assertIn("/guide/: robots.txt disallows it for Claude-SearchBot", problems[-1])
        self.assertEqual(len(problems), 2)  # "/" fetched and failed, "/guide/" not fetched

    def test_robots_only_does_not_fetch(self):
        def boom(url, ua):
            raise AssertionError("fetched")
        self.assertEqual(bots.check(SAMPLES, True, boom, lambda h: OPEN), [])

    def test_unreadable_robots_is_reported_and_pages_still_checked(self):
        def broken(host):
            raise RuntimeError("timeout")
        problems = bots.check(SAMPLES, False, fake_site({"bingbot": (403, 0)}), broken)
        self.assertIn("cannot be read", problems[0])
        self.assertEqual(len(problems), 3)


if __name__ == "__main__":
    unittest.main()
