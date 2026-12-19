"""The rule registry and the runner. Adding a rule: a function returning issues, a line here, a row in docs/rules.md."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from .checks import cannibalization, coverage, discovery, head, links, pages, products, publishing, titles
from .config import NEW_PAGE_RULES
from .core import Context, Issue, Rule

RULES: List[Rule] = [
    Rule("R1", "robots.txt declares Content-Signal and the sitemap", discovery.robots, "discovery"),
    Rule("R2", "llms.txt names the brand and disambiguates look-alikes", discovery.llms_txt, "discovery"),
    Rule("R3", "agents.md gives an assistant the steps to use the site", discovery.agents_md, "discovery"),
    Rule("R4", "auth.md explains authentication to agents", discovery.auth_md, "discovery"),
    Rule("R5", ".well-known/ai-catalog.json lists resources with queries", discovery.ai_catalog, "discovery"),
    Rule("R6", ".well-known/mcp/server-card.json points at the MCP server", discovery.mcp_server_card, "discovery"),
    Rule("R7", "Markdown mirror (index.md) for agents", discovery.markdown_mirror, "discovery"),
    Rule("R8", "search index for agents is present and fresh", discovery.search_index, "discovery"),
    Rule("R9", "no indexable page blocks snippets", pages.snippet_eligible, "pages"),
    Rule("R10", "content is text: a visible h1, enough words, alt on every img", pages.text_content, "pages"),
    Rule("R11", "articles name their author and link to a real author page", pages.authorship, "pages"),
    Rule("R12", "honest dates; sitemap lastmod = dateModified", pages.honest_dates, "pages"),
    Rule("R13", "each guide gets enough prose links from other pages", pages.inbound_links, "pages"),
    Rule("R14", "each guide opens with a short answer", pages.answer_first, "pages"),
    Rule("R15", "home page declares the Organization with sameAs", pages.entity, "pages"),
    Rule("R16", "every JSON-LD block is valid JSON", pages.valid_jsonld, "pages"),
    Rule("R17", "each page has one canonical and it is its own", head.canonical, "pages"),
    Rule("R18", "internal links lead to pages that exist", links.internal_links, "pages"),
    Rule("R19", "every page has its own title and description", head.titles_and_descriptions, "pages"),
    Rule("R20", "hreflang alternates are complete and reciprocal", head.hreflang, "pages"),
    Rule("R21", "product pages state one offer and show the price as text", products.offer, "products"),
    Rule("R22", "product pages show their specs as text", products.specs, "products"),
    Rule("R23", "product pages answer buyer questions on the page", products.buyer_questions, "products"),
    Rule("G1", "sitemap lists exactly the indexable pages on disk", publishing.sitemap_matches_disk, "publish"),
    Rule("G2", "no sitemap page carries noindex", publishing.no_noindex_in_sitemap, "publish"),
    Rule("G3", "no live page disappears with this publish", publishing.no_page_disappears, "publish"),
    Rule("T1", "guide titles are short and contain the target query", titles.title_gate, "content"),
    Rule("T2", "no two guides compete for the same search", cannibalization.cannibalization, "content"),
    Rule("C1", "priority topics cover their sub-questions", coverage.subquestion_coverage, "content"),
]
BY_ID = {r.id: r for r in RULES}


@dataclass
class Result:
    rule: Rule
    level: str                      # block | warn | off
    status: str                     # pass | fail | warn | off | error
    issues: List[Issue] = field(default_factory=list)

    @property
    def blocking(self) -> bool:
        return self.status in ("fail", "error")


def effective_level(ctx: Context, rid: str) -> str:
    level = ctx.config.level(rid)
    if ctx.new_paths and rid in NEW_PAGE_RULES and level != "off":
        return "block"
    return level


def status_of(level: str, issues: Sequence[Issue]) -> str:
    if not issues:
        return "pass"
    if level == "block" and any(not i.advisory for i in issues):
        return "fail"
    return "warn"


def run_rule(ctx: Context, rule: Rule) -> Result:
    level = effective_level(ctx, rule.id)
    if level == "off":
        return Result(rule, level, "off")
    try:
        issues = rule.check(ctx)
    except Exception as e:  # a check that cannot run must not pass silently
        msg = Issue(f"could not run: {type(e).__name__}: {e}")
        return Result(rule, level, "error" if level == "block" else "warn", [msg])
    return Result(rule, level, status_of(level, issues), issues)


def run(ctx: Context, only: Optional[Sequence[str]] = None) -> List[Result]:
    wanted = [r for r in RULES if not only or r.id in only]
    return [run_rule(ctx, r) for r in wanted]
