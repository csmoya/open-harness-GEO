"""AI answer panel: prompts x engines x repetitions, summarized with honest uncertainty.

The panel is filled by hand or by an agent, one CSV row per answer. Columns:
  date, engine, prompt_id, variant, repetition, prompt, mentions, cites, brands, sources, accuracy, notes
  mentions / cites: 1 or 0 (the answer names the brand / links the site)
  brands, sources: separated by ';'
  accuracy (brand prompts only): correct | confused | invented

Why it is built this way:
  - Answers vary run to run. Each rate comes with a 95% Wilson interval, and no change is judged before the
    series spans `MIN_DAYS` days.
  - Cited sources matter more than competing brands: the domains an engine already reads in your category are
    your list of places to earn a mention.
  - A small buyer hint ("I am a lawyer...") changes most of an answer, so personas are a first-class variant.
"""
from __future__ import annotations

import csv
import datetime
import math
import re
import statistics
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

from .urls import site_path

COLUMNS = ["date", "engine", "prompt_id", "variant", "repetition", "prompt", "mentions", "cites",
           "brands", "sources", "accuracy", "notes"]
MIN_DAYS = 30


def wilson(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """95% Wilson score interval for k successes out of n. With n = 0 nothing is known: (0, 1)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - margin), min(1.0, centre + margin)


def split_list(value: Optional[str]) -> List[str]:
    return [x.strip().lower() for x in (value or "").split(";") if x.strip()]


def domain(url: str) -> str:
    u = url.strip().lower()
    for prefix in ("https://", "http://"):
        if u.startswith(prefix):
            u = u[len(prefix):]
    u = u.split("/")[0].split("?")[0]
    return u[4:] if u.startswith("www.") else u


def template(cfg: dict, engines: List[str], repetitions: int, variants: List[str],
             today: Optional[datetime.date] = None) -> List[dict]:
    """Empty panel rows to fill: every prompt of every variant on every engine, `repetitions` times."""
    day = (today or datetime.date.today()).isoformat()
    rows = []
    for variant in variants:
        for pid, text in _prompts(cfg, variant):
            for engine in engines:
                for r in range(1, repetitions + 1):
                    row = {c: "" for c in COLUMNS}
                    row.update(date=day, engine=engine, prompt_id=str(pid), variant=variant,
                               repetition=str(r), prompt=text)
                    rows.append(row)
    return rows


def _prompts(cfg: dict, variant: str) -> List[Tuple[str, str]]:
    if variant == "brand":
        return [(p["id"], p["prompt"]) for p in cfg["brand_prompts"]]
    base = [(p["id"], p["prompt"]) for p in cfg["prompts"]]
    if variant == "base":
        return base
    if variant not in cfg["personas"]:
        raise ValueError(f"unknown variant '{variant}': use base, brand or a persona from panel.personas")
    prefix = cfg["personas"][variant]
    return [(pid, prefix + text) for pid, text in base]


def answered(rows: Iterable[dict]) -> List[dict]:
    complete = []
    for line, r in enumerate(rows, 2):
        for field in ("mentions", "cites"):
            if r.get(field, "") not in ("", "0", "1"):
                raise ValueError(f"row {line}: {field} must be 0, 1 or blank")
        if r.get("mentions") or r.get("cites"):
            if not all(r.get(k) for k in ("date", "engine", "variant")):
                raise ValueError(f"row {line}: missing date, engine or variant")
            datetime.date.fromisoformat(r["date"])
            complete.append(r)
    return complete


def summary(rows: List[dict], by_date=False) -> List[dict]:
    """Per (engine, variant): n, mention and citation rates with intervals, top brands and sources, accuracy."""
    groups = {}
    for r in rows:
        groups.setdefault((r["date"] if by_date else "", r["engine"], r["variant"]), []).append(r)
    out = []
    for (day, engine, variant), rs in sorted(groups.items()):
        n = len(rs)
        nm = sum(r.get("mentions") in ("0", "1") for r in rs)
        nc = sum(r.get("cites") in ("0", "1") for r in rs)
        mentions = sum(r.get("mentions") == "1" for r in rs)
        cites = sum(r.get("cites") == "1" for r in rs)
        out.append({
            "engine": engine, "variant": variant, "n": n, "mentions": mentions, "cites": cites,
            "date": day, "n_mentions": nm, "n_cites": nc,
            "ci_mentions": wilson(mentions, nm), "ci_cites": wilson(cites, nc),
            "brands": Counter(b for r in rs for b in split_list(r.get("brands"))).most_common(8),
            "accuracy": dict(Counter(r["accuracy"] for r in rs if r.get("accuracy"))),
        })
    return out


def cited_sources(rows: List[dict], own_domains: Iterable[str] = ()) -> List[Tuple[str, int]]:
    """Domains cited across answers, counted once per answer, excluding your own."""
    own = {d.lower() for d in own_domains}
    c: Counter = Counter()
    for r in rows:
        for d in {domain(s) for s in split_list(r.get("sources"))}:
            if d and d not in own:
                c[d] += 1
    return c.most_common()


# Sections whose paths are never a store, after an optional language prefix (/es/, /en-us/).
_EDITORIAL = re.compile(r"^/(?:[a-z]{2}(?:[-_][a-z]{2})?/)?(?:blog|docs|documentation|developers?|api|help|support|"
                        r"faq|guides?|learn|news|articles?|resources|academy|ayuda|soporte|guias?|noticias|articulos?|"
                        r"recursos)(?:/|$)")
_MARKETPLACES = ("amazon.", "ebay.", "walmart.", "etsy.", "target.", "bestbuy.", "aliexpress.", "mercadolibre.",
                 "mercadolivre.")


def page_type(url: str) -> str:
    """What kind of page a cited URL is, from its host and path: product, collection, pricing, comparison,
    article, home or page. A first pass to open and confirm, never a verdict."""
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
    except ValueError:
        return "page"
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.lower() or "/"
    market = any(m in host for m in _MARKETPLACES)
    editorial = bool(_EDITORIAL.match(path)) or host.split(".")[0] in ("blog", "docs", "help", "support")
    if not editorial:
        if (re.search(r"/(?:products?|productos?|produtos?)/[^/]+", path)
                or re.search(r"/(?:dp|gp/product)/[a-z0-9]{10}(?:/|$)", path)
                or re.search(r"(?:^|/)ml[a-z]-?\d{6,}", path) or host.startswith("articulo.mercadoli")
                or (market and re.search(r"/(?:itm|ip|listing|p)/[^/]+", path))):
            return "product"
        if re.search(r"/(?:collections?|category|categories|categorias?|shop|tienda|catalog|catalogo)(?:/|$)|/c/[^/]+", path):
            return "collection"
    if re.search(r"(?:^|[/-])(?:vs|versus|compare|comparison|comparativa)(?:[/-]|$)", path):
        return "comparison"
    if re.search(r"/(?:pricing|precios|planes|plans)(?:/|$)", path):
        return "pricing"
    if editorial or host.split(".")[0] == "blog":
        return "article"
    return "home" if path == "/" else "page"


def cited_page_types(rows: List[dict]) -> List[Tuple[str, int]]:
    """Kinds of page the answers cite, each counted once per answer that cites one. Whether answers quote product
    pages or articles for a question decides which page to fix."""
    c: Counter = Counter()
    for r in rows:
        for kind in {page_type(s) for s in split_list(r.get("sources"))}:
            c[kind] += 1
    return c.most_common()


def series_days(rows: List[dict]) -> int:
    dates = sorted(r["date"] for r in rows if r.get("date"))
    if not dates:
        return 0
    return (datetime.date.fromisoformat(dates[-1]) - datetime.date.fromisoformat(dates[0])).days


def authority_gap(rows: List[dict]) -> Optional[dict]:
    """Your authority score against the category leaders on the latest date.
    Rows: domain, score, date, role (own | leader), source. Use the same metric source every time."""
    if not rows:
        return None
    last = max(r["date"] for r in rows)
    today = [r for r in rows if r["date"] == last]
    own = [float(r["score"]) for r in today if r["role"] == "own"]
    leaders = sorted(float(r["score"]) for r in today if r["role"] == "leader")
    if not own or not leaders:
        return None
    mine = own[0]
    return {"date": last, "own": mine, "median_leaders": statistics.median(leaders), "min_leaders": leaders[0],
            "below": sum(x > mine for x in leaders), "leaders": len(leaders)}


def read_csv(path) -> List[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        aliases = {"fecha": "date", "motor": "engine", "variante": "variant", "repeticion": "repetition",
                   "menciona": "mentions", "cita": "cites", "marcas": "brands", "fuentes": "sources",
                   "exactitud": "accuracy", "notas": "notes"}
        if reader.fieldnames:
            reader.fieldnames = [aliases.get(k, k) for k in reader.fieldnames]
        if reader.fieldnames and len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("duplicate panel headers")
        rows = list(reader)
        if any(None in r or None in r.values() for r in rows):
            raise ValueError("wrong number of CSV columns")
        return rows


def format_summary(rows: List[dict], own_domains=()) -> str:
    def rate(s, field):
        n = s["n_" + field]
        if not n:
            return f"{field} unobserved"
        lo, hi = s["ci_" + field]
        return f"{field} {s[field]}/{n} (95% CI {lo:.0%}-{hi:.0%})"

    lines = []
    for s in summary(rows, by_date=True):
        lines.append(f"{s['date']} {s['engine']:<12}{s['variant']:<10} n={s['n']:<3} "
                     f"{rate(s, 'mentions')}  {rate(s, 'cites')}")
        if s["accuracy"]:
            lines.append(f"    brand accuracy: {s['accuracy']}")
    lines.append("\nMost cited sources (answers citing them):")
    lines += [f"  {n:>3}  {d}" for d, n in cited_sources(rows, own_domains)[:15]]
    kinds = cited_page_types(rows)
    if kinds:
        lines.append("\nCited page types (answers citing one):")
        lines += [f"  {n:>3}  {k}" for k, n in kinds]
    days = series_days(rows)
    if days < MIN_DAYS:
        lines.append(f"\nSeries spans {days} day(s): do not judge any change before day {MIN_DAYS}.")
    return "\n".join(lines)


def url_report(rows, cfg, site_url, results=(), site=None):
    """Observed source URLs by date and prompt. A repeated link counts once per answer."""
    expected = {}
    for family in ("prompts", "brand_prompts"):
        for prompt in cfg[family]:
            if prompt.get("expected_page"):
                expected[(family, str(prompt["id"]))] = prompt["expected_page"]
    domains = {domain(d) for d in cfg["own_domains"]} | {domain(site_url)}
    groups = {}
    seen = set()
    for r in rows:
        key = (r["date"], r["engine"], r["variant"], r["prompt_id"])
        if not all(key) or not r["repetition"]:
            raise ValueError("urls requires date, engine, variant, prompt_id and repetition")
        datetime.date.fromisoformat(r["date"])
        identity = key + (r["repetition"],)
        if identity in seen:
            raise ValueError(f"duplicate observation: {identity}")
        seen.add(identity)
        groups.setdefault(key, []).append(r)

    output = []
    for key, answers in sorted(groups.items()):
        day, engine, variant, pid = key
        family = "brand_prompts" if variant.split("-")[0] in ("brand", "marca") else "prompts"
        target = expected.get((family, pid))
        path = site_path(target, site_url) if target else None
        if target and not path:
            raise ValueError(f"expected_page must belong to this site: {target}")
        sources = Counter()
        matches = linked = reviewed = 0
        for row in answers:
            urls = {s.strip() for s in row.get("sources", "").split(";") if s.strip()}
            if not urls:
                continue
            reviewed += 1
            sources.update(urls)
            linked += any(domain(u) in domains for u in urls)
            if path:
                matches += any(urlsplit(u).hostname and site_path(u, site_url) == path for u in urls)
        findings = [{"rule": result.rule.id, "message": issue.message, "advisory": issue.advisory}
                    for result in results for issue in result.issues if path and issue.url == path]
        target_state = None
        if site is not None and path:
            page = site.pages.get(path)
            target_state = "missing" if page is None else ("indexable" if page.indexable else "noindex")
        output.append(dict(date=day, engine=engine, variant=variant, prompt_id=pid,
                           answers=len(answers), answers_with_sources=reviewed, own_links=linked,
                           expected_page=path, target_state=target_state, expected_hits=matches if path else None,
                           sources=dict(sorted(sources.items())), findings=findings))
    return output
