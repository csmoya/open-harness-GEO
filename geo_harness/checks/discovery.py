"""R1-R8: the root files that tell crawlers and agents what the site is and how to use it.

Each one is cheap to add and easy to lose: a deploy from an old branch removes them and nothing visibly breaks.
"""
from __future__ import annotations

import json
import re
from typing import List

from ..core import Context, Issue
from ..urls import normalize_path

CONTENT_SIGNAL_KEYS = {"search", "ai-input", "ai-train"}


def _missing_patterns(text: str, patterns) -> List[str]:
    return [p for p in patterns if not re.search(p, text, re.I | re.S)]


def _file_with_patterns(ctx: Context, relpath: str, patterns) -> List[Issue]:
    text = ctx.site.read(relpath)
    if text is None:
        return [Issue(f"{relpath} is missing")]
    missing = _missing_patterns(text, patterns)
    return [Issue(f"{relpath} does not match: {p}") for p in missing]


def parse_content_signal(robots_txt: str) -> dict:
    """{key: 'yes'|'no'} from the first Content-Signal line, e.g. 'search=yes, ai-train=no'."""
    for line in robots_txt.splitlines():
        field, _, value = line.partition(":")
        if field.strip().lower() == "content-signal":
            pairs = (p.split("=", 1) for p in value.split(",") if "=" in p)
            return {k.strip().lower(): v.strip().lower() for k, v in pairs}
    return {}


def robots(ctx: Context) -> List[Issue]:
    """R1: robots.txt states a Content-Signal usage preference and points to the sitemap."""
    text = ctx.site.read("robots.txt")
    if text is None:
        return [Issue("robots.txt is missing")]
    issues = []
    signal = parse_content_signal(text)
    if not signal:
        issues.append(Issue("robots.txt has no Content-Signal line (e.g. Content-Signal: search=yes, ai-input=yes, ai-train=no)"))
    else:
        bad = [f"{k}={v}" for k, v in signal.items() if k not in CONTENT_SIGNAL_KEYS or v not in ("yes", "no")]
        if bad:
            issues.append(Issue(f"Content-Signal has unknown keys or values: {', '.join(bad)}"))
    sitemaps = re.findall(r"^\s*sitemap:\s*(\S+)", text, re.I | re.M)
    if not any(s.startswith(ctx.config.site_url + "/") for s in sitemaps):
        issues.append(Issue(f"robots.txt has no Sitemap: line on {ctx.config.site_url}"))
    return issues


def llms_txt(ctx: Context) -> List[Issue]:
    """R2: llms.txt exists, opens with an H1, names the brand and disambiguates look-alikes."""
    text = ctx.site.read("llms.txt")
    if text is None:
        return [Issue("llms.txt is missing")]
    issues = []
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    if not first.startswith("# "):
        issues.append(Issue("llms.txt does not start with an H1 ('# Name'), which the llms.txt format requires"))
    brand = ctx.config.brand
    if brand and brand.lower() not in text.lower():
        issues.append(Issue(f"llms.txt does not name {brand}"))
    for other in ctx.config["site"].get("confused_with", []):
        if other.lower() not in text.lower():
            issues.append(Issue(f"llms.txt does not say the site is not {other}"))
    missing = _missing_patterns(text, ctx.params("R2")["must_contain"])
    issues += [Issue(f"llms.txt does not match: {p}") for p in missing]
    return issues


def agents_md(ctx: Context) -> List[Issue]:
    """R3: agents.md, the instructions a user can paste into their assistant."""
    return _file_with_patterns(ctx, "agents.md", ctx.params("R3")["must_contain"])


def auth_md(ctx: Context) -> List[Issue]:
    """R4: auth.md explains to agents how to authenticate without parsing HTML."""
    return _file_with_patterns(ctx, "auth.md", ctx.params("R4")["must_contain"])


def _json_file(ctx: Context, relpath: str):
    text = ctx.site.read(relpath)
    if text is None:
        return None, [Issue(f"{relpath} is missing")]
    try:
        return json.loads(text), []
    except ValueError as e:
        return None, [Issue(f"{relpath} is not valid JSON: {e}")]


def ai_catalog(ctx: Context) -> List[Issue]:
    """R5: .well-known/ai-catalog.json lists resources, each with representative queries."""
    data, issues = _json_file(ctx, ".well-known/ai-catalog.json")
    if issues:
        return issues
    entries = data.get("entries") if isinstance(data, dict) else None
    if not entries:
        return [Issue("ai-catalog.json has no entries")]
    return [Issue(f"ai-catalog entry {e.get('identifier', i)} has no representativeQueries")
            for i, e in enumerate(entries) if not e.get("representativeQueries")]


def mcp_server_card(ctx: Context) -> List[Issue]:
    """R6: .well-known/mcp/server-card.json points at the MCP endpoint."""
    relpath = ".well-known/mcp/server-card.json"
    data, issues = _json_file(ctx, relpath)
    if issues:
        return issues
    url = ctx.params("R6").get("mcp_url")
    if url and url not in json.dumps(data):
        return [Issue(f"{relpath} does not mention {url}")]
    return []


def markdown_mirror(ctx: Context) -> List[Issue]:
    """R7: a Markdown version of the home page (and optionally of every page) for agents."""
    if not ctx.site.exists("index.md"):
        return [Issue("index.md (Markdown mirror of the home page) is missing")]
    if not ctx.params("R7")["all_pages"]:
        return []
    missing = [u for u, p in ctx.site.indexable.items() if not (p.file.parent / "index.md").exists()]
    return [Issue(f"{len(missing)} page(s) without index.md: {', '.join(missing[:5])}")] if missing else []


def search_index(ctx: Context) -> List[Issue]:
    """R8: the site search index for agents exists and is not stale (it lists every indexable page)."""
    relpath = ctx.params("R8")["path"]
    data, issues = _json_file(ctx, relpath)
    if issues:
        return issues
    listed = {ctx.config.site_path(u) for u in re.findall(r'"(https?://[^"]+)"', json.dumps(data))}
    listed |= {normalize_path(u) for u in re.findall(r'"(/[^"]*)"', json.dumps(data))}
    missing = [u for u in ctx.site.indexable if u not in listed]
    return [Issue(f"{relpath} is stale: {len(missing)} page(s) missing, e.g. {', '.join(missing[:3])}")] if missing else []
