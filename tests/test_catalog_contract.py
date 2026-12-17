"""Contract tests for the third-party CatalogService.

Each test states what the signature or README promises. Where the kit does
not keep the promise, the test is marked ``xfail(strict=True)``: the suite
stays green while the defect exists, and turns red if the kit ever changes,
so we notice and can drop our workaround. Findings are written up in
docs/catalog_findings.md.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from catalog import CatalogService, ProductNotFound

DATA = json.loads((Path(__file__).resolve().parent.parent / "data" / "products.json").read_text())


@pytest.fixture()
def svc() -> CatalogService:
    return CatalogService()


# -- loading and listing ------------------------------------------------------


def test_all_products_matches_file(svc):
    rows = svc.all_products()
    assert len(rows) == len(DATA) == 63
    assert [r["id"] for r in rows] == [r["id"] for r in DATA]


def test_ids_are_unique(svc):
    ids = [r["id"] for r in svc.all_products()]
    assert len(ids) == len(set(ids))


def test_list_categories_is_sorted_and_complete(svc):
    cats = svc.list_categories()
    assert cats == sorted({r["category"] for r in DATA})


def test_categories_are_not_duplicated_by_spelling(svc):
    """README says category is free text; check it is at least consistent."""
    cats = [c.lower().rstrip("s") for c in svc.list_categories()]
    # FINDING: "Electrical" and "Electricals" are both present.
    assert len(cats) != len(set(cats))


# -- get_product ----------------------------------------------------------------


def test_get_product_returns_row(svc):
    assert svc.get_product("P-0001")["name"] == "Hex Bolt M12 x 50mm"


@pytest.mark.parametrize("bad", ["P-9999", "", "p-0001", "0090099"])
def test_get_product_raises_product_not_found(svc, bad):
    with pytest.raises(ProductNotFound):
        svc.get_product(bad)


def test_get_product_not_found_is_a_keyerror(svc):
    # Documented as ProductNotFound; it subclasses KeyError, so a bare
    # ``except KeyError`` upstream would also swallow it.
    assert issubclass(ProductNotFound, KeyError)


@pytest.mark.xfail(strict=True, reason="FINDING: get_product returns the live internal dict")
def test_get_product_returns_a_copy(svc):
    row = svc.get_product("P-0001")
    row["price"] = 0
    assert svc.get_product("P-0001")["price"] == 1.85


def test_get_product_does_not_strip_whitespace(svc):
    # Ids with stray whitespace (as an LLM may produce) are not found.
    with pytest.raises(ProductNotFound):
        svc.get_product(" P-0001 ")


# -- search: ranking --------------------------------------------------------------


def test_search_returns_ranked_rows(svc):
    rows = svc.search("hex bolt")
    assert rows and all("hex" in r["name"].lower() or "hex" in r["description"].lower() for r in rows[:3])


def test_search_empty_query_returns_nothing(svc):
    assert svc.search("") == []
    assert svc.search("   ") == []


def test_search_ignores_case(svc):
    assert [r["id"] for r in svc.search("HEX BOLT")] == [r["id"] for r in svc.search("hex bolt")]


# -- search: category filter --------------------------------------------------


@pytest.mark.xfail(strict=True, reason="FINDING: category argument is computed but never applied")
def test_search_category_filter_is_applied(svc):
    rows = svc.search("cable", category="Fasteners", limit=50)
    assert all(r["category"] == "Fasteners" for r in rows)


def test_search_category_filter_bug_evidence(svc):
    """Positive evidence for the finding above: Cables rows come back when
    filtering on Fasteners."""
    rows = svc.search("cable", category="Fasteners", limit=50)
    assert any(r["category"] == "Cables & Wiring" for r in rows)


# -- search: paging ----------------------------------------------------------------


def test_strict_paging_has_no_overlap_or_gap(svc):
    full = [r["id"] for r in svc.search("cable", limit=100)]
    pages = []
    for offset in range(0, len(full), 3):
        pages.extend(r["id"] for r in svc.search("cable", limit=3, offset=offset))
    assert pages == full


def test_limit_zero_or_negative_returns_empty(svc):
    assert svc.search("cable", limit=0) == []
    assert svc.search("cable", limit=-1) == []


@pytest.mark.xfail(strict=True, reason="FINDING: legacy page_mode repeats the last page past the end")
def test_legacy_paging_past_end_is_empty():
    legacy = CatalogService(page_mode="legacy")
    total = len(legacy.search("cable", limit=100))
    assert legacy.search("cable", limit=5, offset=total + 5) == []


@pytest.mark.xfail(strict=True, reason="FINDING: legacy page_mode rounds offset down to a page boundary")
def test_legacy_paging_honours_unaligned_offset():
    legacy = CatalogService(page_mode="legacy")
    strict = CatalogService()
    assert [r["id"] for r in legacy.search("cable", limit=5, offset=2)] == [
        r["id"] for r in strict.search("cable", limit=5, offset=2)
    ]


def test_unknown_page_mode_is_silently_accepted():
    # No validation: a typo such as "Strict" quietly falls back to strict slicing.
    svc = CatalogService(page_mode="Strict")
    assert svc.search("cable", limit=2)


# -- search_async -------------------------------------------------------------------


def test_search_async_matches_search(svc):
    assert asyncio.run(svc.search_async("hex bolt")) == svc.search("hex bolt")


@pytest.mark.xfail(strict=True, reason="FINDING: search_async runs the sync search on the event loop")
def test_search_async_does_not_block_the_event_loop(svc, monkeypatch):
    """Make the underlying lookup slow (as a remote call would be) and check
    that two concurrent calls overlap."""
    original = svc._index.lookup

    def slow_lookup(q):
        time.sleep(0.2)
        return original(q)

    monkeypatch.setattr(svc._index, "lookup", slow_lookup)

    async def two_calls():
        start = time.perf_counter()
        await asyncio.gather(svc.search_async("bolt"), svc.search_async("cable"))
        return time.perf_counter() - start

    assert asyncio.run(two_calls()) < 0.35


# -- data quality ------------------------------------------------------------------


def test_nullable_fields_really_are_null_somewhere(svc):
    rows = svc.all_products()
    assert any(r["price"] is None for r in rows)
    assert any(r["stock"] is None for r in rows)


def test_some_rows_exceed_tool_budget(svc):
    sizes = {r["id"]: len(json.dumps(r)) for r in svc.all_products()}
    assert max(sizes.values()) > 2000


def test_codes_have_data_quality_issues(svc):
    rows = svc.all_products()
    codes = [r["code"] for r in rows]
    assert any(c != c.strip() for c in codes), "trailing whitespace"
    assert any("\u2013" in c for c in codes), "en dash instead of hyphen"
    lowered = [c.strip().lower() for c in codes]
    assert len(lowered) != len(set(lowered)), "codes differing only by case"
