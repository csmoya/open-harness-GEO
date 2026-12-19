"""Compare publication weeks using the same age windows for every page."""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

FIELDS = ("url", "published", "language", "group", "indexed_d14", "impressions_28d", "citations_28d")


def _rate(records, field, age):
    eligible = [r for days, r in records if days >= age]
    observed = [int(r[field]) for r in eligible if r[field]]
    positive = sum(n > 0 for n in observed)
    return {"eligible": len(eligible), "observed": len(observed), "positive": positive,
            "rate": positive / len(observed) if observed else None}


def cohorts(path, as_of: date):
    """Report fractions of measured URLs. Day 14 is a snapshot, 28 days cover ages 0..27."""
    groups = defaultdict(list)
    seen = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if sorted(reader.fieldnames or []) != sorted(FIELDS):
            raise ValueError(f"expected cohort columns: {', '.join(FIELDS)}")
        for line, row in enumerate(reader, 2):
            if None in row or None in row.values():
                raise ValueError(f"row {line}: wrong number of columns")
            r = {k: v.strip() for k, v in row.items()}
            if not all(r[k] for k in FIELDS[:4]) or r["url"] in seen:
                raise ValueError(f"row {line}: duplicate URL or missing publication details")
            seen.add(r["url"])
            published = date.fromisoformat(r["published"])
            if published > as_of:
                raise ValueError(f"row {line}: publication after observation date")
            if r["indexed_d14"] not in ("", "0", "1"):
                raise ValueError(f"row {line}: indexed_d14 must be 0, 1 or blank")
            for key in ("impressions_28d", "citations_28d"):
                if r[key] and not r[key].isdecimal():
                    raise ValueError(f"row {line}: invalid {key}")
            monday = published - timedelta(days=published.weekday())
            groups[(monday.isoformat(), r["language"], r["group"])].append(((as_of - published).days, r))
    if not groups:
        raise ValueError("empty cohort file")
    return [{"week": week, "language": language, "group": group, "published": len(records),
             "indexed_d14": _rate(records, "indexed_d14", 14),
             "any_impression_28d": _rate(records, "impressions_28d", 28),
             "any_citation_28d": _rate(records, "citations_28d", 28)}
            for (week, language, group), records in sorted(groups.items())]
