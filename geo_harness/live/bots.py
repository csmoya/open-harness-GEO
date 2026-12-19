"""L1: can the bots that answer questions actually read the site?

A CDN bot rule, a "bot fight" mode or one robots.txt line can lock out OAI-SearchBot or PerplexityBot and nothing
looks broken to a human. For each sample page this fetches it as a browser and as each bot, and fails when a bot
gets a different status, less than half the body (usually a "verify you are human" page), or when robots.txt
disallows the path for that bot.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple, Union

from . import http
from ..extract import extract

# robots.txt token -> the User-Agent the bot really sends
BOTS = {
    "OAI-SearchBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.0; "
                     "+https://openai.com/searchbot",
    "Claude-SearchBot": "Claude-SearchBot/1.0; +https://www.anthropic.com",
    "PerplexityBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; "
                     "+https://perplexity.ai/perplexitybot)",
    "Googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "bingbot": "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
}
MIN_BODY_RATIO = 0.5

Fetch = Callable[[str, str], Tuple[int, Union[bytes, int]]]


def verdict(browser: Tuple[int, int], bot: Tuple[int, int]) -> Optional[str]:
    """Compare a bot's (status, bytes) with the browser's. The problem, or None."""
    (sb, nb), (sr, nr) = browser, bot
    if sr != sb:
        return f"gets {sr}, the browser gets {sb}"
    if sb == 200 and nb > 0 and nr < nb * MIN_BODY_RATIO:
        return f"body of {nr} B against {nb} B for the browser (challenge page?)"
    return None


def robots_groups(robots_txt: str) -> Dict[str, List[Tuple[bool, str]]]:
    """{user-agent (lowercase): [(allow, path)]}. Consecutive User-agent lines share their rules."""
    groups: Dict[str, List[Tuple[bool, str]]] = {}
    current: List[str] = []
    in_rules = False
    for raw in robots_txt.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        field, value = (x.strip() for x in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if in_rules:
                current, in_rules = [], False
            current.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif field in ("allow", "disallow") and current:
            in_rules = True
            for ua in current:
                groups[ua].append((field == "allow", value))
    return groups


def allowed(robots_txt: str, bot: str, path: str) -> bool:
    """Google's rule: the bot's own group wins over '*'; within it the longest matching path wins; Allow wins ties."""
    groups = robots_groups(robots_txt)
    rules = groups.get(bot.lower())
    if rules is None:
        rules = groups.get("*", [])
    best = (-1, True)
    for allow, pattern in rules:
        if pattern == "":
            continue
        if path.startswith(pattern.rstrip("*")) and (len(pattern), allow) > best:
            best = (len(pattern), allow)
    return best[1]


def _fetch(url: str, ua: str) -> Tuple[int, bytes]:
    return http.get(http.cache_bust(url), ua)


def _size(response):
    status, body = response
    return status, body if isinstance(body, int) else len(body)


def article_problem(response, expected):
    status, body = response
    if status != 200 or not isinstance(body, bytes):
        return f"cannot verify expected article (HTTP {status})"
    page = extract(body.decode("utf-8", "replace"))
    if expected["h1"] not in page.h1:
        return f"missing expected heading: {expected['h1']}"
    if expected["phrase"] not in page.prose_text:
        return f"missing expected article text: {expected['phrase']}"
    return None


def _robots(host: str) -> str:
    return http.get_text(http.cache_bust(f"{host}/robots.txt"))


def check(samples: Dict[str, List[str]], robots_only=False, fetch: Fetch = _fetch,
          read_robots: Callable[[str], str] = _robots, bots=None, articles=None) -> List[str]:
    """samples: {host: [paths]}. Returns the problems found."""
    bots = bots or BOTS
    problems = []
    configured = {host + path for host, paths in samples.items() for path in paths}
    for url, expected in (articles or {}).items():
        if url not in configured or not all(isinstance(expected.get(k), str) and expected[k].strip() for k in ("h1", "phrase")):
            return [f"{url}: article check needs a sampled URL, heading and phrase"]
    for host, paths in samples.items():
        try:
            robots = read_robots(host)
        except Exception as e:
            robots = None
            problems.append(f"{host}/robots.txt cannot be read: {e}")
        for bot, ua in bots.items():
            for path in paths:
                if robots is not None and not allowed(robots, bot, path):
                    problems.append(f"{host}{path}: robots.txt disallows it for {bot}")
                    continue
                if robots_only:
                    continue
                url = f"{host}{path}"
                browser, response = fetch(url, http.BROWSER_UA), fetch(url, ua)
                problem = verdict(_size(browser), _size(response))
                expected = (articles or {}).get(url)
                if expected and not problem:
                    problem = article_problem(response, expected) or article_problem(browser, expected)
                if problem:
                    problems.append(f"{host}{path}: {bot} {problem}")
    return problems


def samples_from_config(config) -> Dict[str, List[str]]:
    live = config["live"]
    out = {config.site_url: list(live["samples"])}
    out.update({h.rstrip("/"): list(p) for h, p in live.get("extra_hosts", {}).items()})
    return out
