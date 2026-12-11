"""R9-R15: per-page checks so that an AI search feature can quote, attribute and date a page.

R9-R12 come from Google's "AI features and your website" and gen-AI attribution guidance; R13-R15 are
site-level habits that make a page and its publisher easy to pick as a source.
"""
from __future__ import annotations

import datetime
import re
from typing import Dict, List, Optional

from ..core import Context, Issue, advisory, summarize
from ..extract import types_of, words
from ..site import Page

_FIRST_SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=[A-Z0-9ÁÉÍÓÚÑ¿¡«\"“])")


def article_of(page: Page, article_types) -> Optional[dict]:
    """The first JSON-LD object typed as an article, or None."""
    for obj in page.data.jsonld:
        if types_of(obj) & set(article_types):
            return obj
    return None


def _per_page(pages: Dict[str, Page], judge) -> List[Issue]:
    bad = []
    for url, page in pages.items():
        reasons = judge(url, page)
        if reasons:
            bad.append(f"{url} ({', '.join(reasons)})")
    return summarize(bad)


# R9 ------------------------------------------------------------------------------------------------
def snippet_eligible(ctx: Context) -> List[Issue]:
    """No indexable page opts out of snippets: only snippet-eligible pages can be linked from AI answers."""
    def judge(url, page):
        d = page.data
        if re.search(r"nosnippet|max-snippet\s*:\s*0\b", d.robots_directives) or d.has_data_nosnippet:
            return ["blocks snippets"]
        return []
    return _per_page(ctx.site.indexable, judge)


# R10 -----------------------------------------------------------------------------------------------
def text_content(ctx: Context) -> List[Issue]:
    """What matters is text: an h1, a minimum of visible words, and an alt attribute on every image."""
    minimum = ctx.params("R10")["min_words"]

    def judge(url, page):
        d, reasons = page.data, []
        if not d.h1:
            reasons.append("no h1")
        n = len(words(d.text))
        if n < minimum:
            reasons.append(f"{n} visible words, minimum {minimum}")
        if d.images_without_alt:
            reasons.append(f"{d.images_without_alt} img without alt")
        return reasons
    return _per_page(ctx.site.indexable, judge)


# R11 -----------------------------------------------------------------------------------------------
def authorship(ctx: Context) -> List[Issue]:
    """Every article names its author in JSON-LD and on the page, and links to the author page from its body
    (a link in the site menu or footer does not count)."""
    name, author_page = ctx.config["author"].get("name"), ctx.config["author"].get("page")
    types = ctx.config["article_types"]

    def judge(url, page):
        art = article_of(page, types)
        if art is None:
            return []
        reasons = []
        author = art.get("author")
        author = author[0] if isinstance(author, list) and author else author
        if not (isinstance(author, dict) and (author.get("name") or author.get("@id"))):
            reasons.append("no author in JSON-LD")
        if name and name not in page.data.text:
            reasons.append("author name not visible")
        if author_page and not any(_same_path(h, author_page, ctx.config.site_url) for h in page.data.prose_links):
            reasons.append(f"no byline link to {author_page}")
        return reasons
    return _per_page(ctx.site.indexable, judge)


def _same_path(href: str, path: str, site_url: str) -> bool:
    return href.replace(site_url, "").split("#")[0].split("?")[0] == path


# R12 -----------------------------------------------------------------------------------------------
def parse_date(value) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def sitemap_lastmods(sitemap: str, site_url: str) -> Dict[str, str]:
    """{path: lastmod} for each <url> entry of the sitemap that has a lastmod."""
    out = {}
    for block in re.findall(r"<url>(.*?)</url>", sitemap, re.S):
        loc = re.search(r"<loc>\s*([^<]+?)\s*</loc>", block)
        mod = re.search(r"<lastmod>\s*([^<]+?)\s*</lastmod>", block)
        if loc and mod:
            out[loc.group(1).replace(site_url, "") or "/"] = mod.group(1)
    return out


def honest_dates(ctx: Context) -> List[Issue]:
    """datePublished <= dateModified <= today, and the sitemap lastmod equals dateModified."""
    sitemap = ctx.site.read("sitemap.xml")
    if sitemap is None:
        return [Issue("sitemap.xml is missing")]
    lastmod = sitemap_lastmods(sitemap, ctx.config.site_url)
    types = ctx.config["article_types"]

    def judge(url, page):
        art = article_of(page, types)
        if art is None:
            return []
        pub, mod = parse_date(art.get("datePublished")), parse_date(art.get("dateModified"))
        if pub is None or mod is None:
            return ["missing datePublished or dateModified"]
        reasons = []
        if mod < pub:
            reasons.append("dateModified before datePublished")
        if mod > ctx.today:
            reasons.append("dateModified in the future")
        if url not in lastmod:
            reasons.append("no lastmod in sitemap")
        elif parse_date(lastmod[url]) != mod:
            reasons.append(f"sitemap lastmod {lastmod[url][:10]} != dateModified {mod}")
        return reasons
    return _per_page(ctx.site.indexable, judge)


# R13 -----------------------------------------------------------------------------------------------
def inbound_counts(ctx: Context, targets) -> Dict[str, set]:
    """{target: set of source pages} counting only prose links from other guides and articles."""
    excluded = tuple(ctx.params("R13")["exclude_sources"])
    counts = {t: set() for t in targets}
    for source, page in ctx.site.indexable.items():
        if source.startswith(excluded) or not _has_prose(ctx, source, page):
            continue
        for href in set(page.data.prose_links):
            target = href.replace(ctx.config.site_url, "").split("#")[0].split("?")[0]
            if target in counts and target != source:
                counts[target].add(source)
    return counts


def _has_prose(ctx: Context, url: str, page: Page) -> bool:
    """Guides and articles carry prose links; the home page and section indexes are navigation."""
    return ctx.config.is_guide(url) or article_of(page, ctx.config["article_types"]) is not None


def inbound_links(ctx: Context) -> List[Issue]:
    """Each guide receives at least `min_inbound` links from the prose of other pages (menus, footers and
    related-links blocks do not count)."""
    minimum = ctx.params("R13")["min_inbound"]
    targets = ctx.new_paths or [u for u in ctx.site.indexable if ctx.config.is_guide(u)]
    counts = inbound_counts(ctx, targets)
    bad = [f"{u} gets {len(s)} prose link(s), minimum {minimum}" for u, s in counts.items() if len(s) < minimum]
    return summarize(bad)


# R14 -----------------------------------------------------------------------------------------------
def first_sentence(text: str) -> str:
    return _FIRST_SENTENCE.split(text, maxsplit=1)[0]


def answer_first(ctx: Context) -> List[Issue]:
    """Each guide opens with its answer: the first sentence after the h1 is short and not filler."""
    p = ctx.params("R14")
    filler = re.compile(r"^\s*(" + "|".join(re.escape(f) for f in p["filler_openers"]) + r")\b", re.I) \
        if p["filler_openers"] else None
    answer_class = p.get("answer_class")

    def judge(url, page):
        if not ctx.config.is_guide(url) or not page.data.h1:
            return []
        para = page.data.first_paragraph
        if para is None:
            return ["no paragraph after the h1"]
        cls, text = para
        reasons = []
        if answer_class and answer_class not in cls.split():
            reasons.append(f"first paragraph lacks class '{answer_class}'")
        n = len(first_sentence(text).split())
        if n > p["max_first_sentence_words"]:
            reasons.append(f"first sentence has {n} words, max {p['max_first_sentence_words']}")
        if filler and filler.search(text):
            reasons.append("opens with filler")
        return reasons
    return _per_page(ctx.site.indexable, judge)


# R15 -----------------------------------------------------------------------------------------------
def home_sameas(pages: Dict[str, Page]) -> Optional[List[str]]:
    """sameAs URLs of the home page's Organization, or None if there is no Organization."""
    home = pages.get("/")
    if home is None:
        return None
    for obj in home.data.jsonld:
        if "Organization" in types_of(obj):
            s = obj.get("sameAs", [])
            return [s] if isinstance(s, str) else [x for x in s if isinstance(x, str)]
    return None


def entity(ctx: Context) -> List[Issue]:
    """The home page declares the Organization with sameAs links to the brand's own profiles."""
    p = ctx.params("R15")
    sameas = home_sameas(ctx.site.pages)
    if sameas is None:
        return [Issue("the home page has no Organization in its JSON-LD")]
    n = len([u for u in sameas if u.startswith("https://")])
    if n < p["min_sameas"]:
        return [Issue(f"Organization has {n} https sameAs link(s), minimum {p['min_sameas']}")]
    if n < p["target_sameas"]:
        return [advisory(f"Organization has {n} sameAs link(s); target {p['target_sameas']} (add real profiles only)")]
    return []
