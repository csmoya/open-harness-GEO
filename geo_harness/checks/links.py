"""R18: no internal link leads to a 404, and none takes a detour through a redirect.

A page is renamed, its old URL stays in a shared call to action, and every page that carries the block links to a
404. The report is per target, because that is what gets fixed: one block, not forty pages.
"""
from __future__ import annotations

import re
from typing import Dict, List, Set

from ..core import Context, Issue, advisory, summarize
from ..urls import normalize_path


def redirect_patterns(text: str) -> List[re.Pattern]:
    """Sources of a Netlify / Cloudflare Pages `_redirects` file. '*' matches anything, ':name' one segment."""
    out = []
    for line in text.splitlines():
        parts = line.split("#", 1)[0].split()
        if len(parts) < 2 or not parts[0].startswith("/") or (len(parts) > 2 and parts[-1].startswith("200")):
            continue  # a 200 rule is a rewrite: the URL works as it is
        source = parts[0] if "*" in parts[0] else normalize_path(parts[0])
        pattern = re.sub(r":[A-Za-z]\w*", "[^/]+", re.escape(source).replace(r"\*", ".*"))
        out.append(re.compile(pattern + r"\Z"))
    return out


def _exists(ctx: Context, path: str) -> bool:
    bare = path.strip("/")
    return (path in ctx.site.pages or f"{path.rstrip('/')}/" in ctx.site.pages
            or ctx.site.exists(bare) or ctx.site.exists(f"{bare}.html"))


def links_to(ctx: Context) -> Dict[str, Set[str]]:
    """{internal path: indexable pages that link to it}, menus and footers included."""
    ignore = tuple(ctx.params("R18")["ignore"])
    out: Dict[str, Set[str]] = {}
    for url, page in ctx.site.indexable.items():
        for href, _ in page.data.anchors:
            target = ctx.config.site_path(href, url)
            if target and not target.startswith(ignore):
                out.setdefault(target, set()).add(url)
    return out


def internal_links(ctx: Context) -> List[Issue]:
    """Every internal link leads to something in the folder being published. A link to a redirected URL works, so it
    only warns."""
    redirects = redirect_patterns(ctx.site.read("_redirects") or "")
    broken, detour = [], []
    for target, sources in sorted(links_to(ctx).items(), key=lambda x: (-len(x[1]), x[0])):
        if _exists(ctx, target):
            continue
        line = f"{target} linked from {len(sources)} page(s), e.g. {min(sources)}"
        if any(p.match(target) for p in redirects):
            detour.append(f"redirected: {line}")
        else:
            broken.append(f"does not exist: {line}")
    return summarize(broken) + [advisory(i.message) for i in summarize(detour)]
