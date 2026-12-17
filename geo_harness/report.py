"""Render results as a terminal dashboard, Markdown or JSON."""
from __future__ import annotations

import json
import sys
from collections import Counter
from typing import List

from .rules import Result

LABEL = {"pass": "ok", "fail": "FAIL", "error": "ERROR", "warn": "warn", "off": "off"}
COLOR = {"pass": "32", "fail": "31", "error": "31", "warn": "33", "off": "90"}


def counts(results: List[Result]) -> Counter:
    return Counter(r.status for r in results)


def verdict(results: List[Result]) -> str:
    c = counts(results)
    blocking = c["fail"] + c["error"]
    head = "BLOCKED" if blocking else "READY"
    return (f"{head}: {blocking} blocking, {c['warn']} warning(s), {c['pass']} passed, {c['off']} off")


def _paint(status: str, text: str, color: bool) -> str:
    return f"\033[{COLOR[status]}m{text}\033[0m" if color else text


def text(results: List[Result], title: str, color=None, show_off=False) -> str:
    color = sys.stdout.isatty() if color is None else color
    lines = [title, ""]
    for r in results:
        if r.status == "off" and not show_off:
            continue
        label = _paint(r.status, f"{LABEL[r.status]:<5}", color)
        lines.append(f"  {label} {r.rule.id:<4} {r.rule.title}")
        ordered = sorted(r.issues, key=lambda i: i.advisory)
        for issue in ordered[:5]:
            mark = "~ " if issue.advisory and r.status == "fail" else ""
            lines.append(f"              {mark}{issue.message}")
        if len(ordered) > 5:
            lines.append(f"              ... and {len(ordered) - 5} more issue(s)")
    lines += ["", verdict(results)]
    return "\n".join(lines)


def markdown(results: List[Result], title: str) -> str:
    lines = [f"# {title}", "", f"**{verdict(results)}**", "", "| Status | Rule | Check | Issues |", "|---|---|---|---|"]
    for r in results:
        if r.status == "off":
            continue
        issues = "<br>".join(i.message.replace("|", "\\|") for i in r.issues)
        lines.append(f"| {LABEL[r.status]} | {r.rule.id} | {r.rule.title} | {issues} |")
    return "\n".join(lines) + "\n"


def as_json(results: List[Result]) -> str:
    return json.dumps([{"id": r.rule.id, "title": r.rule.title, "level": r.level, "status": r.status,
                        "issues": [{"message": i.message, "advisory": i.advisory, "url": i.url} for i in r.issues]}
                       for r in results], indent=2, ensure_ascii=False)
