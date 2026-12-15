"""One way to turn any href into a site path, so that /a, /a/, /a/index.html and https://site/a#x are the same page."""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import unquote, urljoin, urlsplit

_FILE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{1,10}$")


def normalize_path(path: str) -> str:
    """'/a', '/a/' and '/a/index.html' -> '/a/'. Files keep their name: '/llms.txt'."""
    path = re.sub(r"/{2,}", "/", "/" + unquote(path).lstrip("/"))
    if path.endswith("/index.html"):
        path = path[:-len("index.html")]
    if path.endswith("/") or _FILE.search(path):
        return path
    return path + "/"


def site_path(href: str, site_url: str, page: str = "/") -> Optional[str]:
    """The path of `href` (found on `page`) inside the site, or None if it is external, not a web link or malformed."""
    base = urlsplit(site_url)
    try:
        u = urlsplit(urljoin(site_url.rstrip("/") + page, href.strip()))
        if u.scheme not in ("http", "https") or (u.hostname, u.port) != (base.hostname, base.port):
            return None
    except ValueError:
        return None
    prefix = base.path.rstrip("/")
    if prefix and not (u.path + "/").startswith(prefix + "/"):
        return None
    return normalize_path(u.path[len(prefix):])
