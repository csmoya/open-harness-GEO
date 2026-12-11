"""Load geo.json and merge it over the defaults. Everything site-specific lives in that file."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Optional

LEVELS = ("block", "warn", "off")

# Default level and parameters of every rule. docs/rules.md explains each one.
DEFAULT_RULES = {
    "R1": {"level": "block"},
    "R2": {"level": "block", "must_contain": []},
    "R3": {"level": "off", "must_contain": []},
    "R4": {"level": "off", "must_contain": ["OAuth"]},
    "R5": {"level": "off"},
    "R6": {"level": "off", "mcp_url": None},
    "R7": {"level": "block", "all_pages": False},
    "R8": {"level": "off", "path": "search-index.json"},
    "R9": {"level": "block"},
    "R10": {"level": "block", "min_words": 100},
    "R11": {"level": "block"},
    "R12": {"level": "block"},
    "R13": {"level": "warn", "min_inbound": 2, "exclude_sources": []},
    "R14": {"level": "warn", "max_first_sentence_words": 35, "answer_class": None,
            "filler_openers": ["welcome", "in this guide", "in this article", "in this post"]},
    "R15": {"level": "block", "min_sameas": 2, "target_sameas": 4},
    "G1": {"level": "block"},
    "G2": {"level": "block"},
    "G3": {"level": "block", "inventory": None},
    "T1": {"level": "warn", "max_length": 60},
    "T2": {"level": "warn", "block_at": 0.45, "warn_at": 0.25},
    "C1": {"level": "warn"},
}

# Rules that judge one page against a bar. With `check --new PATH` they look only at the new pages and block:
# old pages below the bar are reported, new ones are not let in.
NEW_PAGE_RULES = ("R13", "T1", "T2")

DEFAULTS = {
    "site": {"url": "https://example.com", "brand": "", "confused_with": []},
    "author": {"name": None, "page": None},
    "guides": [{"prefix": "/guides/", "lang": "en"}],
    "article_types": ["Article", "BlogPosting", "TechArticle", "NewsArticle"],
    "ignore_link_classes": ["related", "next", "breadcrumbs"],
    "title_suffix": "",
    "target_queries": {},
    "entities": [],
    "reviewed_pairs": [],
    "coverage": {},
    "rules": DEFAULT_RULES,
    "live": {"samples": ["/"], "extra_hosts": {}, "profiles": []},
    "panel": {"engines": [], "personas": {}, "prompts": [], "brand_prompts": [], "own_domains": []},
    "refreshes": {"log": "refreshes.jsonl", "measure_after_days": 60, "control_days": 90,
                  "min_impressions": 30, "substantial_change": 0.30},
}


class ConfigError(ValueError):
    pass


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class Config:
    """geo.json merged over DEFAULTS. `base_dir` resolves relative paths in the file."""

    def __init__(self, data: Optional[dict] = None, base_dir: Optional[Path] = None):
        self.data = deep_merge(DEFAULTS, data or {})
        self.base_dir = Path(base_dir or ".")
        self._validate()

    def _validate(self):
        for rid, params in self.data["rules"].items():
            if params.get("level") not in LEVELS:
                raise ConfigError(f"rules.{rid}.level must be one of {', '.join(LEVELS)}")
        url = self.site_url
        if not url.startswith(("http://", "https://")):
            raise ConfigError("site.url must start with http:// or https://")

    def __getitem__(self, key):
        return self.data[key]

    @property
    def site_url(self) -> str:
        return self.data["site"]["url"].rstrip("/")

    @property
    def brand(self) -> str:
        return self.data["site"].get("brand", "")

    def rule(self, rid: str) -> dict:
        return self.data["rules"].get(rid, {"level": "off"})

    def level(self, rid: str) -> str:
        return self.rule(rid)["level"]

    def path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else self.base_dir / p

    def guide_prefixes(self):
        return [g["prefix"] for g in self.data["guides"]]

    def lang_of(self, url: str) -> Optional[str]:
        for g in self.data["guides"]:
            if url.startswith(g["prefix"]):
                return g.get("lang")
        return None

    def is_guide(self, url: str) -> bool:
        return any(url.startswith(p) and url != p for p in self.guide_prefixes())


def find_config(site_dir: Path) -> Optional[Path]:
    """geo.json next to the site, or in its parent directory."""
    for d in (site_dir, site_dir.parent):
        p = d / "geo.json"
        if p.exists():
            return p
    return None


def load(path: Optional[Path]) -> Config:
    if path is None:
        return Config()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConfigError(f"{path} is not valid JSON: {e}") from e
    data = {k: v for k, v in data.items() if not k.startswith("_")}
    return Config(data, Path(path).resolve().parent)
