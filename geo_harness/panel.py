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
import statistics
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple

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
    return [r for r in rows if any(r.get(k) in ("0", "1") for k in ("mentions", "cites"))]


def unique_observations(rows, warn=None):
    seen = {}
    unique = []
    for line, row in enumerate(rows, start=2):
        key = tuple((row.get(field) or "").strip() for field in ('date', 'engine', 'prompt_id', 'variant', 'repetition'))
        if not all(key):
            raise ValueError(f"Incomplete observation key, row {line}")
        if key in seen:
            first, previous = seen[key]
            if previous != row:
                raise ValueError(f"Conflicting observations in rows {first}, {line}: {key}")
            if warn:
                warn(f"Duplicate observation, rows {first}, {line}")
            continue
        seen[key] = (line, row)
        unique.append(row)
    return unique


def summary(rows: List[dict]) -> List[dict]:
    """Per (engine, variant): n, mention and citation rates with intervals, top brands and sources, accuracy."""
    groups: Dict[Tuple[str, str], List[dict]] = {}
    for r in unique_observations(rows):
        groups.setdefault((r["engine"], r["variant"]), []).append(r)
    out = []
    for (engine, variant), rs in sorted(groups.items()):
        scored = [row for row in rs if row.get("cites") in ("0", "1") and row.get("prompt_id")]
        questions = {row["prompt_id"] for row in scored}
        cited_questions = {row["prompt_id"] for row in scored if row["cites"] == "1"}
        n = len(rs)
        n_mentions = sum(row.get("mentions") in ("0", "1") for row in rs)
        n_cites = sum(row.get("cites") in ("0", "1") for row in rs)
        mentions = sum(r.get("mentions") == "1" for r in rs)
        cites = sum(r.get("cites") == "1" for r in rs)
        out.append({
            "engine": engine, "variant": variant, "n": n, "mentions": mentions, "n_mentions": n_mentions, "cites": cites, "n_cites": n_cites,
            "questions": len(questions), "cited_questions": len(cited_questions),
            "ci_mentions": wilson(mentions, n_mentions), "ci_cites": wilson(cites, n_cites),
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
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def format_summary(rows: List[dict], own_domains=()) -> str:
    lines = []
    rows = unique_observations(rows)
    for s in summary(rows):
        parts = []
        for field in ("mentions", "cites"):
            scored = s["n_" + field]
            pending = s["n"] - scored
            lo, hi = s["ci_" + field]
            interval = f" (95% CI {lo:.0%}-{hi:.0%})" if scored else ""
            parts.append(f"{field} {s[field]}/{scored}{interval}, {pending} pending")
        lines.append(f"{s['engine']:<12}{s['variant']:<10} n={s['n']:<3} " + "  ".join(parts))
        lines.append(f"    distinct questions with a citation: {s['cited_questions']}/{s['questions']}")
        if s["accuracy"]:
            lines.append(f"    brand accuracy: {s['accuracy']}")
    lines.append("\nMost cited sources (answers citing them):")
    lines += [f"  {n:>3}  {d}" for d, n in cited_sources(rows, own_domains)[:15]]
    days = series_days(rows)
    if days < MIN_DAYS:
        lines.append(f"\nSeries spans {days} day(s): do not judge any change before day {MIN_DAYS}.")
    return "\n".join(lines)
