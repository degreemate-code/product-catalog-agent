"""Tool behaviour, error cases and the 2,000-character budget."""

import json

import pytest

from src.services.catalog_client import CatalogClient
from src.services.truncation import MAX_CHARS, choice_view, fit, product_with_description, size
from src.tools import (
    build_add_payload,
    build_details_payload,
    build_search_payload,
    build_shortlist_payload,
    parse_quantity,
)

CLIENT = CatalogClient()
ALL = CLIENT.all_products()


# -- budget ------------------------------------------------------------------


@pytest.mark.parametrize("row", ALL, ids=[r["id"] for r in ALL])
def test_every_product_detail_fits_budget(row):
    payload, _ = build_details_payload(row["id"])
    assert size(payload) <= MAX_CHARS


def test_long_description_is_trimmed_and_flagged():
    payload, _ = build_details_payload("P-0061")
    p = payload["product"]
    assert p["description_truncated"] is True
    assert p["description_chars"] > len(p["description"])
    for f in ("id", "code", "name", "price", "currency", "uom", "stock"):
        assert f in p


def test_product_with_description_respects_any_budget():
    row = CLIENT.get_product("P-0061")
    for budget in (400, 800, 1500):
        assert size(product_with_description(row, budget)) <= budget


@pytest.mark.parametrize(
    "query",
    ["cable", "bolt", "a", "mcb", "safety", "P-0061", "gate valve 50mm", "x" * 3000, "cable gland pg16"],
)
def test_search_payload_fits_budget(query):
    payload, _, _ = build_search_payload(query)
    assert size(payload) <= MAX_CHARS


def test_shortlist_payload_fits_budget_even_when_huge():
    state = {"shortlist": [{"id": r["id"], "name": r["name"], "quantity": 1, "unit_price": r["price"], "currency": "MYR", "uom": r["uom"]} for r in ALL]}
    payload = build_shortlist_payload(state)
    assert size(payload) <= MAX_CHARS
    assert payload["omitted"] > 0


def test_fit_raises_when_nothing_can_be_dropped():
    with pytest.raises(ValueError):
        fit({"blob": "x" * 3000})


def test_choice_view_distinguishes_same_named_products():
    a, b = choice_view(CLIENT.get_product("P-0017")), choice_view(CLIENT.get_product("P-0018"))
    assert a["name"] == b["name"] and a["summary"] != b["summary"]


# -- search_products ------------------------------------------------------------------


def test_search_selects_on_exact_code():
    payload, ids, selected = build_search_payload("FST-HB-M12X50")
    assert payload["status"] == "selected" and ids == ["P-0001"] and selected["id"] == "P-0001"


def test_search_code_with_dirty_data_still_selects():
    # P-0011's code has a trailing space in the data.
    payload, _, _ = build_search_payload("CBL-PVC-25")
    assert payload["status"] == "selected" and payload["product"]["id"] == "P-0011"


def test_search_ambiguous_returns_top5_choices():
    payload, ids, selected = build_search_payload("cable gland pg16")
    assert payload["status"] == "needs_clarification"
    assert 2 <= len(payload["choices"]) <= 5
    assert [c["option"] for c in payload["choices"]] == list(range(1, len(payload["choices"]) + 1))
    assert {"P-0017", "P-0018"} <= set(ids)
    assert selected is None


def test_search_no_results_is_friendly():
    payload, ids, _ = build_search_payload("banana")
    assert payload["status"] == "no_results" and ids == []
    assert payload["suggestions"]["categories"]


@pytest.mark.parametrize("q", ["", "   ", None])
def test_search_empty_query_is_an_error(q):
    payload, _, _ = build_search_payload(q)
    assert payload["error"] == "empty_query"


def test_search_category_filter_works():
    payload, ids, _ = build_search_payload("cable", category="Fasteners")
    assert payload["status"] == "no_results"
    payload, ids, _ = build_search_payload("socket", category="Electricals")  # spelling variant
    assert ids


# -- get_product_details -----------------------------------------------------------


def test_details_not_found():
    payload, product = build_details_payload("P-9999")
    assert payload["error"] == "product_not_found" and product is None


def test_details_strips_whitespace():
    payload, _ = build_details_payload("  P-0001 ")
    assert payload["product"]["id"] == "P-0001"


def test_details_null_price_and_stock_are_explained():
    assert any("Price on request" in n for n in build_details_payload("P-0053")[0]["notes"])
    assert any("Stock level unknown" in n for n in build_details_payload("P-0008")[0]["notes"])
    assert any("Out of stock" in n for n in build_details_payload("P-0028")[0]["notes"])


# -- add_to_shortlist -----------------------------------------------------------------


@pytest.mark.parametrize("raw,expected", [(3, 3), (3.0, 3), ("3", 3), (" 12 ", 12), (10_000, 10_000)])
def test_parse_quantity_ok(raw, expected):
    assert parse_quantity(raw) == expected


@pytest.mark.parametrize("raw", [0, -1, 2.5, "2.5", "three", "", None, True, 10_001, "-3", [1]])
def test_parse_quantity_rejects(raw):
    assert parse_quantity(raw) is None


SEEN = {"seen_product_ids": ["P-0001", "P-0018"]}


def test_add_ok():
    payload, update = build_add_payload([{"product_id": "P-0001", "quantity": 5}], SEEN)
    assert payload["status"] == "ok" and update[0]["quantity"] == 5 and update[0]["unit_price"] == 1.85


def test_add_invalid_quantity():
    payload, update = build_add_payload([{"product_id": "P-0001", "quantity": -2}], SEEN)
    assert payload["status"] == "error" and payload["errors"][0]["error"] == "invalid_quantity" and update is None


def test_add_unknown_product():
    payload, _ = build_add_payload([{"product_id": "P-4242", "quantity": 1}], SEEN)
    assert payload["errors"][0]["error"] == "product_not_found"


def test_add_rejects_ids_no_tool_returned():
    payload, update = build_add_payload([{"product_id": "P-0002", "quantity": 1}], SEEN)
    assert payload["errors"][0]["error"] == "unverified_product_id" and update is None


def test_add_batch_partial_success():
    payload, update = build_add_payload(
        [{"product_id": "P-0001", "quantity": 5}, {"product_id": "P-0018", "quantity": 0}], SEEN
    )
    assert payload["status"] == "partial" and len(update) == 1 and len(payload["errors"]) == 1


def test_add_replace_emits_replace_signal():
    _, update = build_add_payload([{"product_id": "P-0001", "quantity": 1}], SEEN, replace=True)
    assert update["__replace__"] is True and update["items"][0]["id"] == "P-0001"


# -- get_shortlist ------------------------------------------------------------------------


def test_shortlist_empty():
    assert build_shortlist_payload({})["status"] == "empty"


def test_shortlist_totals_and_unpriced_items():
    state = {
        "shortlist": [
            {"id": "P-0001", "name": "Hex Bolt", "quantity": 10, "unit_price": 1.85, "currency": "MYR", "uom": "PCS"},
            {"id": "P-0053", "name": "Safety Boots", "quantity": 2, "unit_price": None, "currency": "MYR", "uom": "PRS"},
        ]
    }
    p = build_shortlist_payload(state)
    assert p["running_total"] == {"MYR": 18.5}
    assert p["not_in_total"]["items"] == ["Safety Boots"]
    assert p["total_units"] == 12


def test_shortlist_payload_is_json():
    json.dumps(build_shortlist_payload({"shortlist": []}))
