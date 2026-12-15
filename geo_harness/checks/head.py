"""R17, R19, R20: what the <head> tells a search engine about a page: its address, its name and its translations.

A template writes these tags once and gets them wrong on every page at once, and a browser shows nothing.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from ..core import Context, Issue, advisory, summarize

_LANG = re.compile(r"^[a-z]{2,3}(-[a-z]{4})?(-([a-z]{2}|\d{3}))?$", re.I)


def _advisories(messages: List[str]) -> List[Issue]:
    return [advisory(i.message) for i in summarize(messages)]


# R17 -----------------------------------------------------------------------------------------------
def _same_origin(href: str, site_url: str) -> bool:
    a, b = urlsplit(href), urlsplit(site_url)
    return (a.scheme, a.netloc.lower()) == (b.scheme, b.netloc.lower())


def canonical_elsewhere(ctx: Context, url: str) -> Optional[str]:
    """The other page of this site that `url` declares as its canonical, or None."""
    targets = {ctx.config.site_path(c, url) for c in ctx.site.pages[url].data.canonicals if c}
    if len(targets) != 1:
        return None
    target = targets.pop()
    return target if target and target != url else None


def canonical(ctx: Context) -> List[Issue]:
    """One canonical per page, absolute, on this site, and pointing at the page itself. A page may name another page
    as its canonical on purpose, but then that page must exist and this one must stay out of the sitemap."""
    from .publishing import sitemap_urls
    sitemap = ctx.site.read("sitemap.xml")
    listed = sitemap_urls(sitemap, ctx.config.site_url) if sitemap else set()
    bad, missing, repeated = [], [], []
    for url, page in ctx.site.indexable.items():
        tags = page.data.canonicals
        if not tags:
            missing.append(f"{url} has no canonical")
            continue
        reasons = []
        if "" in tags:
            reasons.append("empty canonical")
        real = [c for c in tags if c]
        off = [c for c in real if not _same_origin(c, ctx.config.site_url)]
        if off:
            reasons.append(f"canonical is not an absolute URL of this site: {off[0]}")
        if len({ctx.config.site_path(c, url) or c for c in real}) > 1:
            reasons.append("conflicting canonicals: " + ", ".join(dict.fromkeys(real)))
        elif not off:
            other = canonical_elsewhere(ctx, url)
            if other and other not in ctx.site.indexable:
                reasons.append(f"canonical points to {other}, which is not an indexable page")
            elif other and url in listed:
                reasons.append(f"in the sitemap, but its canonical is {other}")
        if reasons:
            bad.append(f"{url} ({'; '.join(reasons)})")
        elif len(tags) > 1:
            repeated.append(f"{url} repeats the same canonical {len(tags)} times")
    return summarize(bad) + _advisories(repeated) + _advisories(missing)


# R19 -----------------------------------------------------------------------------------------------
def _shared(values: Dict[str, str], what: str) -> List[str]:
    groups: Dict[str, List[str]] = {}
    for url, value in values.items():
        if value:
            groups.setdefault(value, []).append(url)
    return [f"{len(urls)} pages share the {what} '{value}': {', '.join(urls[:3])}"
            for value, urls in groups.items() if len(urls) > 1]


def titles_and_descriptions(ctx: Context) -> List[Issue]:
    """Every page has exactly one title, different from the rest. Descriptions are held to the same bar but only
    warn: a search engine writes its own when one is missing."""
    pages = {u: p.data for u, p in ctx.site.indexable.items() if not canonical_elsewhere(ctx, u)}
    bad = []
    for url, d in pages.items():
        if not d.title:
            bad.append(f"{url} has no title")
        elif d.titles > 1:
            bad.append(f"{url} has {d.titles} title tags")
    bad += _shared({u: d.title for u, d in pages.items()}, "title")
    soft = []
    for url, d in pages.items():
        if not any(d.descriptions):
            soft.append(f"{url} has no meta description")
        elif len(d.descriptions) > 1:
            soft.append(f"{url} has {len(d.descriptions)} meta descriptions")
    soft += _shared({u: next((x for x in d.descriptions if x), "") for u, d in pages.items()}, "description")
    return summarize(bad) + _advisories(soft)


# R20 -----------------------------------------------------------------------------------------------
def hreflang(ctx: Context) -> List[Issue]:
    """On pages that declare alternates: every one has a URL and a valid language code, exists, links back, and the
    page lists itself. Pages with no hreflang are not judged."""
    site = ctx.site
    alternates = {u: {ctx.config.site_path(h, u) for _, h in p.data.hreflang if h} for u, p in site.pages.items()}
    bad, no_default = [], []
    for url, page in site.indexable.items():
        tags = page.data.hreflang
        if not tags:
            continue
        reasons = []
        empty = [lang for lang, href in tags if not href]
        if empty:
            reasons.append(f"hreflang without a URL: {', '.join(empty)}")
        wrong = [lang for lang, _ in tags if lang.lower() != "x-default" and not _LANG.match(lang)]
        if wrong:
            reasons.append(f"invalid language code: {', '.join(wrong)}")
        by_lang: Dict[str, set] = {}
        for lang, href in tags:
            if href:
                by_lang.setdefault(lang.lower(), set()).add(href)
        twice = sorted(lang for lang, hrefs in by_lang.items() if len(hrefs) > 1)
        if twice:
            reasons.append(f"two URLs for the same language: {', '.join(twice)}")
        if by_lang and url not in alternates[url]:
            reasons.append("does not list itself")
        for target in sorted(t for t in alternates[url] if t and t != url):
            if target not in site.indexable:
                reasons.append(f"{target} is not an indexable page")
            elif url not in alternates[target]:
                reasons.append(f"{target} does not link back")
        if reasons:
            bad.append(f"{url} ({'; '.join(reasons)})")
        elif "x-default" not in by_lang:
            no_default.append(f"{url} has no x-default")
    return summarize(bad) + _advisories(no_default)
