"""T1: the title is what people search for, short and up front."""
from __future__ import annotations

import re
import unicodedata
from typing import List

from ..core import Context, Issue, summarize

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "in", "to", "for", "my", "your", "how", "do", "does", "i", "is", "with",
    "on", "can", "as", "at", "by", "what", "it", "you", "from", "vs",
    "de", "del", "la", "el", "los", "las", "un", "una", "y", "o", "en", "con", "para", "por", "mi", "mis", "que",
    "como", "tu", "tus",
}


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def content_words(s: str) -> List[str]:
    """Lowercase, accent-free words that carry meaning (stopwords removed)."""
    return [w for w in re.findall(r"[a-z0-9]+", normalize(s)) if w not in STOPWORDS]


def clean_title(title: str, suffix: str) -> str:
    return title.replace(suffix, "").strip() if suffix else title.strip()


def judge_title(title: str, query: str, max_length: int) -> List[str]:
    reasons = []
    if len(title) > max_length:
        reasons.append(f"{len(title)} characters, max {max_length}")
    if query:
        have = set(content_words(title))
        missing = [w for w in content_words(query) if w not in have]
        if missing:
            reasons.append(f"does not contain the target query '{query}' (missing: {', '.join(missing)})")
    return reasons


def title_gate(ctx: Context) -> List[Issue]:
    p = ctx.params("T1")
    suffix, queries = ctx.config["title_suffix"], ctx.config["target_queries"]
    urls = ctx.new_paths or [u for u in ctx.site.indexable if ctx.config.is_guide(u)]
    bad = []
    for url in urls:
        page = ctx.site.pages.get(url)
        if page is None:
            bad.append(f"{url} (not found)")
            continue
        title = clean_title(page.data.title, suffix)
        reasons = judge_title(title, queries.get(url, ""), p["max_length"])
        if reasons:
            bad.append(f"{url} '{title}' ({'; '.join(reasons)})")
    return summarize(bad)
