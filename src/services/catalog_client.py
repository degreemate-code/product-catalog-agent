"""Our boundary around the third-party CatalogService.

Everything the agent knows about the catalog goes through this class. It
works around the defects found in tests/test_catalog_contract.py without
patching the kit:

* rows are deep-copied, so nothing downstream can mutate the catalog;
* ids are whitespace-stripped before lookup;
* the category filter is applied here, because the kit ignores it;
* the async path runs the blocking work in a thread, because the kit's
  ``search_async`` runs it on the event loop;
* paging always uses strict slicing (we never construct a legacy service).
"""

from __future__ import annotations

import asyncio
import copy
import re
import unicodedata
from typing import Any

from catalog import CatalogService, ProductNotFound

__all__ = ["CatalogClient", "ProductNotFound", "normalise_code", "compact"]

_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalise_code(text: str) -> str:
    """Lower-case, strip, NFKC-normalise and turn any dash into '-'."""
    return unicodedata.normalize("NFKC", text).translate(_DASHES).strip().lower()


def compact(text: str) -> str:
    """Drop everything but letters and digits: 'WD-40/400ML' -> 'wd40400ml'."""
    return _NON_ALNUM.sub("", normalise_code(text))


def _category_key(category: str) -> str:
    """'Electricals' and 'Electrical' are the same category in this data."""
    key = normalise_code(category)
    return key[:-1] if key.endswith("s") and not key.endswith("ss") else key


class CatalogClient:
    def __init__(self, service: CatalogService | None = None):
        self._svc = service or CatalogService(page_mode="strict")
        self._rows = [copy.deepcopy(r) for r in self._svc.all_products()]
        self._by_id = {r["id"]: r for r in self._rows}

    # -- reads ---------------------------------------------------------------

    def all_products(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._rows)

    def get_product(self, product_id: Any) -> dict[str, Any]:
        """Return a copy of one product. Raises ProductNotFound."""
        if not isinstance(product_id, str) or not product_id.strip():
            raise ProductNotFound(str(product_id))
        pid = product_id.strip()
        row = self._by_id.get(pid)
        if row is None:
            # Fall back to the vendor so its behaviour stays authoritative.
            row = self._svc.get_product(pid)
        return copy.deepcopy(row)

    def has_product(self, product_id: Any) -> bool:
        try:
            self.get_product(product_id)
            return True
        except ProductNotFound:
            return False

    def list_categories(self) -> list[str]:
        """Distinct categories, with spelling variants merged."""
        seen: dict[str, str] = {}
        for cat in self._svc.list_categories():
            seen.setdefault(_category_key(cat), cat)
        return sorted(seen.values())

    def same_category(self, a: str, b: str) -> bool:
        return _category_key(a) == _category_key(b)

    def category_summary(self) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        canonical = {_category_key(c): c for c in self.list_categories()}
        for r in self._rows:
            name = canonical[_category_key(r["category"])]
            counts[name] = counts.get(name, 0) + 1
        return [{"category": c, "products": n} for c, n in sorted(counts.items())]

    def keyword_search(
        self, query: str, *, category: str | None = None, limit: int = 10, offset: int = 0
    ) -> list[dict[str, Any]]:
        """The vendor's keyword ranking, with the category filter it forgets."""
        hits = self._svc.search(query, limit=10_000, offset=0)
        if category:
            hits = [h for h in hits if self.same_category(h["category"], category)]
        if limit <= 0:
            return []
        return copy.deepcopy(hits[offset : offset + limit])

    async def run_in_thread(self, fn, /, *args, **kwargs):
        """Run blocking catalog work off the event loop."""
        return await asyncio.to_thread(fn, *args, **kwargs)
