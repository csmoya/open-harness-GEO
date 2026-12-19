"""R21-R23: product pages state what an AI answer quotes when it cites them instead of an article.

For shopping questions, answer engines cite product pages more and more. A product page with three generic
lines, no visible price and no specs gives an answer nothing to quote, so it quotes someone else's page. These
rules judge only product pages: paths under a `products` prefix in geo.json, and any page whose JSON-LD
declares a Product.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Dict, List

from ..core import Context, Issue
from ..extract import _HIDDEN_STYLE, VOID, types_of
from ..site import Page
from .pages import _per_page

PRODUCT_TYPES = {"Product", "ProductGroup", "IndividualProduct", "ProductModel", "Car", "Vehicle"}
# A price as text: a currency sign or code next to a number, either way round.
_PRICE = re.compile(
    r"(?:US\$|U\$S|AR\$|R\$|MX\$|C\$|A\$|[$€£¥₹]|\b(?:USD|EUR|GBP|MXN|ARS|BRL|CLP|COP|CAD|AUD|JPY|INR)\b)\s?\d"
    r"|\d(?:[\d.,\s]*\d)?\s?(?:US\$|[$€£¥₹]|\b(?:USD|EUR|GBP|MXN|ARS|BRL|CLP|COP|CAD|AUD|JPY|INR|euros?|dollars?|dólares|pesos)\b)",
    re.I,
)
# Icons an accordion prints after the question mark: not part of the question.
_TRAILING_ICONS = "+-−–›»▾▸⌄✕× \t\n"
_SKIP = {"script", "style", "template", "noscript", "svg", "head"}
_QUESTION_TAGS = {"h2", "h3", "h4", "h5", "h6", "summary", "dt", "button"}


def _has_value(v) -> bool:
    return v is not None and str(v).strip() != ""


def offer_complete(offer: dict) -> bool:
    """One offer states a price and its currency together: on itself, in a price specification, or in one of the
    offers an AggregateOffer lists. Price on one offer and currency on another is not one offer."""
    def priced(o):
        return isinstance(o, dict) and any(_has_value(o.get(k)) for k in ("price", "lowPrice", "highPrice"))
    if priced(offer) and _has_value(offer.get("priceCurrency")):
        return True
    specs = offer.get("priceSpecification") or []
    for spec in specs if isinstance(specs, list) else [specs]:
        if priced(spec) and (_has_value(spec.get("priceCurrency")) or _has_value(offer.get("priceCurrency"))):
            return True
    inner = offer.get("offers") or []
    return any(isinstance(o, dict) and o is not offer and offer_complete(o) for o in (inner if isinstance(inner, list) else [inner]))


def _as_list(v) -> list:
    return v if isinstance(v, list) else [v] if v else []


def _walk(obj):
    """Every dict inside a JSON-LD object, nested ones included."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


# Properties that point at other products: a related item, a spare part, an item mentioned in passing.
_RELATED = {"mentions", "isRelatedTo", "isSimilarTo", "isAccessoryOrSparePartFor", "isConsumableFor", "relatedLink",
            "hasVariant", "isVariantOf"}


def _main_products(obj, under_related=False):
    """Products the page is about: top-level nodes and nested ones (WebPage.mainEntity, @graph), not the products
    a related property points at. Variants are judged through their group."""
    if isinstance(obj, list):
        for v in obj:
            yield from _main_products(v, under_related)
    elif isinstance(obj, dict):
        if not under_related and types_of(obj) & PRODUCT_TYPES:
            yield obj
        for k, v in obj.items():
            yield from _main_products(v, under_related or k in _RELATED)


def products_in(page: Page) -> List[dict]:
    return [o for top in page.data.jsonld for o in _main_products(top)]


def _ids(page: Page) -> Dict[str, dict]:
    """Every JSON-LD node with an @id, so an offer given as {"@id": "#offer"} can be read where it is defined."""
    return {o["@id"]: o for top in page.data.jsonld for o in _walk(top)
            if isinstance(o.get("@id"), str) and len(o) > 1}


def offers_of(product: dict, ids: Dict[str, dict] = None) -> List[dict]:
    """The offers of this product and of its variants, never an offer elsewhere on the page."""
    ids = ids or {}

    def resolve(o):
        return ids.get(o.get("@id"), o) if isinstance(o, dict) and set(o) == {"@id"} else o
    variants = [resolve(v) for v in _as_list(product.get("hasVariant"))]
    return [resolve(o) for p in [product, *variants] if isinstance(p, dict)
            for o in _as_list(p.get("offers")) if isinstance(resolve(o), dict)]


def _prefix(p) -> str:
    """"/products" and "/products/" name the same section: always compare with the trailing slash."""
    raw = p["prefix"] if isinstance(p, dict) else p
    return raw if raw.endswith("/") else raw + "/"


def product_pages(ctx: Context) -> Dict[str, Page]:
    prefixes = [_prefix(p) for p in ctx.config["products"]]
    return {u: p for u, p in ctx.site.indexable.items()
            if any(u.startswith(x) and u != x for x in prefixes) or products_in(p)}


class _ProductText(HTMLParser):
    """Specs and questions a crawler reads in the HTML: comments, scripts and templates do not count, and neither
    does an aria-hidden icon after a question mark."""

    def __init__(self, hidden_classes=()):
        super().__init__(convert_charrefs=True)
        self.hidden_classes = set(hidden_classes)
        self.spec_rows = 0
        self.questions = set()
        self.visible = []         # text a person sees: not hidden by an attribute, an inline style or a class
        self._open = []           # (tag, skipped, aria-hidden) of every open element
        self._row = None          # [(cell tag, text)] of the open <tr>
        self._cell = None         # [tag, text parts] of the open <td>/<th>
        self._dd = None           # text parts of the open <dd>
        self._q = []              # [tag, text parts] of open headings, summaries, terms and buttons

    @property
    def _skipping(self) -> bool:
        return any(skipped for _, skipped, _ in self._open)

    @property
    def _hidden(self) -> bool:
        return any(hidden for _, _, hidden in self._open)

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        a = dict(attrs)
        invisible = ("hidden" in a or bool(_HIDDEN_STYLE.search(a.get("style") or ""))
                     or bool(set((a.get("class") or "").split()) & self.hidden_classes))
        skipped = tag in _SKIP or invisible or self._skipping
        hidden = (a.get("aria-hidden") or "").lower() == "true"
        self._open.append((tag, skipped, hidden))
        if skipped:
            return
        # HTML lets a new cell or row close the open one: "<td>Drop<td>6 mm" is two cells.
        if tag in ("td", "th", "tr") and self._cell is not None:
            self._close(self._cell[0])
        if tag == "tr" and self._row is not None:
            self._close("tr")
        if tag in ("dt", "dd") and self._dd is not None:  # "<dd>280 g<dt>Drop" closes the open value
            self._close("dd")
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = [tag, []]
        elif tag == "dd":
            self._dd = []
        if tag in _QUESTION_TAGS:
            self._q.append([tag, []])

    def handle_endtag(self, tag):
        if not any(t == tag for t, _, _ in self._open):
            return
        while self._open:  # close what the HTML left open inside this element
            closed, skipped, _ = self._open.pop()
            if not skipped:
                self._close(closed)
            if closed == tag:
                break

    def _close(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append((self._cell[0], " ".join(self._cell[1]).strip()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            filled = [c for c in self._row if c[1]]
            if len(filled) >= 2 and not all(c[0] == "th" for c in self._row):  # a header row is labels only
                self.spec_rows += 1
            self._row = None
        elif tag == "dd" and self._dd is not None:
            if " ".join(self._dd).strip():
                self.spec_rows += 1
            self._dd = None
        if tag in _QUESTION_TAGS and self._q and self._q[-1][0] == tag:
            _, parts = self._q.pop()
            text = re.sub(r"\s+", " ", " ".join(parts)).strip().rstrip(_TRAILING_ICONS)
            if text.endswith("?"):
                self.questions.add(text.lower())  # a question in a heading and its button counts once

    def handle_data(self, data):
        if self._skipping:
            return
        self.visible.append(data)
        if self._cell is not None:
            self._cell[1].append(data)
        if self._dd is not None:
            self._dd.append(data)
        if not self._hidden:
            for q in self._q:
                q[1].append(data)


def product_text(html: str, hidden_classes=()) -> _ProductText:
    p = _ProductText(hidden_classes)
    p.feed(html)
    p.close()
    return p


def visible_prices(page: Page) -> List[str]:
    text = re.sub(r"\s+", " ", " ".join(product_text(page.html, page.hidden_classes).visible))
    return [m.group(0) for m in _PRICE.finditer(text)]


# R21 -----------------------------------------------------------------------------------------------
def offer(ctx: Context) -> List[Issue]:
    """Each product page declares a Product with one offer that has price and currency together, and shows the
    price as text. A price only in JSON-LD, an image or a script cannot be quoted, so answers quote old prices
    from someone else's page."""
    def judge(url, page):
        reasons = []
        found = products_in(page)
        if not found:
            reasons.append("no Product JSON-LD")
        elif not any(offer_complete(o) for p in found for o in offers_of(p, _ids(page))):
            reasons.append("no offer with price and currency")
        if not visible_prices(page):
            reasons.append("no price in the visible text")
        return reasons
    return _per_page(product_pages(ctx), judge)


# R22 -----------------------------------------------------------------------------------------------
def specs(ctx: Context) -> List[Issue]:
    """Each product page shows its specs as text: table rows with a label and a value, or <dt>/<dd> pairs.
    "Premium quality, made to last" is not a spec; size, weight, materials and compatibility are."""
    minimum = ctx.params("R22")["min_specs"]

    def judge(url, page):
        n = product_text(page.html, page.hidden_classes).spec_rows
        return [f"{n} spec rows, minimum {minimum}"] if n < minimum else []
    return _per_page(product_pages(ctx), judge)


# R23 -----------------------------------------------------------------------------------------------
def buyer_questions(ctx: Context) -> List[Issue]:
    """Each product page answers buyer questions in its own text: headings, FAQ summaries or terms that end in a
    question mark. These are the doubts that used to go to the blog: fit, size, compatibility, care, returns."""
    minimum = ctx.params("R23")["min_questions"]

    def judge(url, page):
        n = len(product_text(page.html, page.hidden_classes).questions)
        return [f"{n} buyer questions answered on the page, minimum {minimum}"] if n < minimum else []
    return _per_page(product_pages(ctx), judge)
