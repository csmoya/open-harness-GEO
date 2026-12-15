"""Content refreshes measured against a control group, not against "28 days before".

A before/after comparison mixes the refresh with seasonality and with everything else that changed on the site.
Controls are similar pages, picked by baseline impressions, that are frozen while the refresh is measured; they
absorb that noise. Word counts before and after tell a real rewrite from a touch-up, which tends not to move
anything.

Workflow:
  register PAGE   before editing: record word count, pick controls, freeze them
  close PAGE      after publishing: record the new word count, classify substantial vs touch-up
  check PAGE...   exit 1 if a page is frozen (a control, or refreshed too recently to measure)
  measure         compare impressions of each refreshed page with the median of its controls

Exports are search-console style CSVs: page, clicks, impressions, ctr, position (first five columns).
The log is append-only JSON lines.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import statistics
from pathlib import Path
from typing import Dict, List, Optional

from .extract import words
from .site import Site
from .urls import site_path


def read_export(path, site_url: str) -> Dict[str, dict]:
    """{path: {clicks, impressions, position}} from a CSV export."""
    text = Path(path).read_text(encoding="utf-8-sig")
    out = {}
    for row in list(csv.reader(io.StringIO(text)))[1:]:
        if len(row) < 5:
            continue
        num = lambda s: float(s.replace("%", "").replace(",", ".") or 0)  # noqa: E731
        url = site_path(row[0], site_url) or row[0]
        out[url] = {"clicks": num(row[1]), "impressions": num(row[2]), "position": num(row[4])}
    return out


class RefreshLog:
    def __init__(self, path: Path, site: Site, settings: dict, today: Optional[dt.date] = None):
        self.path, self.site, self.s = Path(path), site, settings
        self.today = today or dt.date.today()

    # --- storage ----------------------------------------------------------------------------
    def events(self) -> List[dict]:
        if not self.path.exists():
            return []
        return [json.loads(ln) for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def _append(self, event: dict) -> dict:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def refreshes(self) -> Dict[str, dict]:
        """page -> latest refresh, with its close merged in."""
        out: Dict[str, dict] = {}
        for e in self.events():
            if e["op"] == "register":
                out[e["page"]] = dict(e)
            elif e["op"] == "close" and e["page"] in out:
                out[e["page"]].update({k: v for k, v in e.items() if k != "op"})
        return out

    # --- rules ------------------------------------------------------------------------------
    def frozen(self) -> Dict[str, str]:
        """page -> why it must not be touched now."""
        out: Dict[str, str] = {}
        for r in self.refreshes().values():
            age = (self.today - dt.date.fromisoformat(r["date"])).days
            if age < self.s["control_days"]:
                for c in r["controls"]:
                    out.setdefault(c, f"control of the refresh of {r['page']} ({r['date']}) until day {self.s['control_days']}")
            if age < self.s["measure_after_days"]:
                out.setdefault(r["page"], f"refreshed on {r['date']}: wait to measure it (day {self.s['measure_after_days']})")
        return out

    def word_count(self, page: str) -> int:
        p = self.site.pages.get(page)
        if p is None:
            raise KeyError(f"{page} is not a page of the site")
        return len(words(p.data.prose_text or p.data.text))

    def pick_controls(self, page: str, baseline: Dict[str, dict], n: int) -> List[str]:
        """Pages of the same section, not involved in another refresh, with the closest baseline impressions."""
        section = "/" + page.strip("/").split("/")[0] + "/"
        busy = set(self.frozen()) | set(self.refreshes()) | {page}
        pool = [u for u in self.site.indexable if u.startswith(section) and u != section and u not in busy]
        imp = lambda u: baseline.get(u, {}).get("impressions", 0)  # noqa: E731
        target = imp(page)
        return sorted(pool, key=lambda u: (abs(imp(u) - target), u))[:n]

    # --- commands ---------------------------------------------------------------------------
    def register(self, page: str, what: str, baseline: Dict[str, dict], n_controls: int = 2) -> dict:
        if page in self.frozen():
            raise ValueError(f"{page} cannot be refreshed now: {self.frozen()[page]}")
        controls = self.pick_controls(page, baseline, n_controls)
        return self._append({"op": "register", "page": page, "date": self.today.isoformat(), "what": what,
                             "words_before": self.word_count(page), "controls": controls,
                             "baseline_impressions": {u: baseline.get(u, {}).get("impressions", 0)
                                                      for u in [page] + controls}})

    def close(self, page: str) -> dict:
        r = self.refreshes().get(page)
        if not r:
            raise KeyError(f"{page} has no registered refresh")
        after = self.word_count(page)
        change = abs(after - r["words_before"]) / max(1, r["words_before"])
        kind = "substantial" if change >= self.s["substantial_change"] else "touch-up"
        return self._append({"op": "close", "page": page, "closed": self.today.isoformat(), "words_after": after,
                             "change": round(change, 2), "kind": kind})

    def measure(self, before: Dict[str, dict], after: Dict[str, dict]) -> List[str]:
        imp = lambda d, u: d.get(u, {}).get("impressions", 0)  # noqa: E731

        def change(u):
            b = imp(before, u)
            return (imp(after, u) - b) / b if b else None

        lines = []
        for r in self.refreshes().values():
            own = change(r["page"])
            ctl = [c for c in (change(u) for u in r["controls"]) if c is not None]
            if own is None or not ctl:
                lines.append(f"{r['page']}: no baseline impressions for the page or its controls; cannot measure")
                continue
            pages = [r["page"]] + r["controls"]
            thin = min(min(imp(before, u), imp(after, u)) for u in pages) < self.s["min_impressions"]
            diff = own - statistics.median(ctl)
            lines.append(f"{r['page']} ({r.get('kind', 'open')}): impressions {own:+.0%} vs {statistics.median(ctl):+.0%} "
                         f"for controls -> {diff:+.0%}"
                         + (f"  [fewer than {self.s['min_impressions']} impressions in a window: noise]" if thin else ""))
        return lines
