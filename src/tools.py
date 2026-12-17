"""The four agent tools.

Every tool returns either a ``Dict[str, Any]`` or a LangGraph ``Command``
whose ToolMessage content is JSON. Every payload is kept within 2,000
characters (src/services/truncation.py, enforced by tests).
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Any, Dict, List, Optional, Union

from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field

from src.services.catalog_client import CatalogClient, ProductNotFound
from src.services.hybrid_search import HybridSearch, SearchConfig
from src.services.truncation import MAX_CHARS, choice_view, fit, product_with_description
from src.state import REPLACE

MAX_QUANTITY = 10_000
MAX_QUERY_CHARS = 200


@lru_cache(maxsize=1)
def get_client() -> CatalogClient:
    return CatalogClient()


@lru_cache(maxsize=1)
def get_engine() -> HybridSearch:
    return HybridSearch(get_client(), SearchConfig())


def _message(payload: Dict[str, Any], tool_call_id: str) -> ToolMessage:
    text = json.dumps(payload, ensure_ascii=False, default=str)
    assert len(text) <= MAX_CHARS, f"tool payload over budget: {len(text)}"
    return ToolMessage(content=text, tool_call_id=tool_call_id)


def _error(code: str, message: str, **extra: Any) -> Dict[str, Any]:
    return {"status": "error", "error": code, "message": message, **extra}


# -- search_products ---------------------------------------------------------------


def build_search_payload(query: str, category: Optional[str] = None) -> tuple[Dict[str, Any], List[str], Optional[Dict]]:
    """Pure core of search_products: (payload, ids returned, selected product)."""
    if not isinstance(query, str) or not query.strip():
        return _error("empty_query", "Please tell me what product you are looking for."), [], None

    query = query.strip()[:MAX_QUERY_CHARS]  # also bounds what we echo back
    engine = get_engine()
    result = engine.search(query, category=category)

    if result.status == "selected":
        top = result.top
        product = product_with_description(top.product, budget=MAX_CHARS - 250)
        payload = {
            "status": "selected",
            "query": query,
            "confidence": round(top.confidence, 2),
            "product": product,
        }
        return payload, [top.id], product

    if result.status == "needs_clarification":
        choices = [
            {"option": n, **choice_view(m.product), "confidence": round(m.confidence, 2)}
            for n, m in enumerate(result.matches, start=1)
        ]
        payload = fit(
            {
                "status": "needs_clarification",
                "query": query,
                "question": f'I found {len(choices)} products that could match "{query}". Which one do you mean?',
                "choices": choices,
            },
            list_key="choices",
        )
        return payload, [c["id"] for c in payload["choices"]], None

    payload = {
        "status": "no_results",
        "query": query,
        "message": f'I could not find anything in the catalog matching "{query}".',
        "suggestions": {
            "try": "a product type, a size (e.g. M12, 2.5mm) or a SKU code",
            "categories": get_client().list_categories(),
        },
    }
    if category:
        payload["suggestions"]["note"] = f'Searched only in "{category}". Try without the category filter.'
    return payload, [], None


@tool
async def search_products(
    query: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    category: Optional[str] = None,
) -> Command:
    """Search the product catalog by name, description, size or SKU code.

    Returns one of three statuses:
    - "selected": one confident match; it is now the selected product.
    - "needs_clarification": several possible matches. Show the user the
      returned question and choices exactly, and wait for their pick.
    - "no_results": nothing matched; pass on the message and suggestions.

    Args:
        query: what the user is looking for, in their words.
        category: optional exact category name to restrict the search.
    """
    payload, ids, selected = await get_client().run_in_thread(build_search_payload, query, category)
    update: Dict[str, Any] = {"messages": [_message(payload, tool_call_id)], "seen_product_ids": ids}
    if selected is not None:
        update["selected_product"] = selected
    return Command(update=update)


# -- get_product_details -------------------------------------------------------------


def build_details_payload(product_id: Any) -> tuple[Dict[str, Any], Optional[Dict]]:
    try:
        row = get_client().get_product(product_id)
    except ProductNotFound:
        return (
            _error(
                "product_not_found",
                f"There is no product with id {product_id!r} in the catalog.",
                hint="Use search_products to find the right product id.",
            ),
            None,
        )
    product = product_with_description(row, budget=MAX_CHARS - 120)
    notes = []
    if row.get("price") is None:
        notes.append("Price on request: the catalog has no price for this item.")
    if row.get("stock") is None:
        notes.append("Stock level unknown.")
    elif row.get("stock") == 0:
        notes.append("Out of stock.")
    payload = {"status": "ok", "product": product}
    if notes:
        payload["notes"] = notes
    return payload, product


@tool
def get_product_details(product_id: str, tool_call_id: Annotated[str, InjectedToolCallId]) -> Command:
    """Get full details (price, stock, unit, description) for one product id.

    Only use ids returned by search_products or given by the user.
    """
    payload, product = build_details_payload(product_id)
    update: Dict[str, Any] = {"messages": [_message(payload, tool_call_id)]}
    if product is not None:
        update["selected_product"] = product
        update["seen_product_ids"] = [product["id"]]
    return Command(update=update)


# -- add_to_shortlist -------------------------------------------------------------------


class LineItem(BaseModel):
    product_id: str = Field(description="A product id returned by search_products or get_product_details.")
    quantity: Union[int, float, str] = Field(description="How many units: a whole number from 1 to 10000.")


def parse_quantity(raw: Any) -> int | None:
    """Return a valid quantity or None. Accepts 3, 3.0 and "3"; rejects 0,
    negatives, fractions, booleans and anything over MAX_QUANTITY."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw.lstrip("+").isdigit():
            return None
        raw = int(raw)
    if isinstance(raw, float):
        if not raw.is_integer():
            return None
        raw = int(raw)
    if not isinstance(raw, int) or raw < 1 or raw > MAX_QUANTITY:
        return None
    return raw


def build_add_payload(
    items: List[Dict[str, Any]], state: Dict[str, Any], replace: bool = False
) -> tuple[Dict[str, Any], Any]:
    """Validate a batch of line items. Returns (payload, shortlist update)."""
    seen = set(state.get("seen_product_ids") or [])
    added, errors = [], []
    for line in items:
        pid = str(line.get("product_id", "")).strip()
        qty = parse_quantity(line.get("quantity"))
        if qty is None:
            errors.append(_error("invalid_quantity", f"{line.get('quantity')!r} is not a valid quantity. Use a whole number from 1 to {MAX_QUANTITY}.", product_id=pid))
            continue
        try:
            row = get_client().get_product(pid)
        except ProductNotFound:
            errors.append(_error("product_not_found", f"There is no product with id {pid!r}.", product_id=pid))
            continue
        if pid not in seen:
            errors.append(
                _error(
                    "unverified_product_id",
                    f"{pid} has not been shown in this conversation. Look it up with search_products or get_product_details first.",
                    product_id=pid,
                )
            )
            continue
        added.append(
            {
                "id": row["id"],
                "code": row["code"].strip(),
                "name": row["name"],
                "unit_price": row.get("price"),
                "currency": row.get("currency"),
                "uom": row.get("uom"),
                "quantity": qty,
            }
        )

    if not items:
        errors.append(_error("no_items", "Tell me which product and how many to add."))

    status = "ok" if added and not errors else ("partial" if added else "error")
    payload = fit(
        {
            "status": status,
            "added": [{"id": a["id"], "name": a["name"], "quantity": a["quantity"]} for a in added],
            "errors": errors,
            "replaced_shortlist": bool(replace and added),
        },
        list_key="added",
    )
    if not added:
        update = None
    elif replace:
        update = {REPLACE: True, "items": added}
    else:
        update = added
    return payload, update


@tool
def add_to_shortlist(
    items: List[LineItem],
    state: Annotated[dict, InjectedState],
    tool_call_id: Annotated[str, InjectedToolCallId],
    replace: bool = False,
) -> Command:
    """Add one or more products to the shortlist, e.g. 5 of A and 3 of B.

    Adding a product that is already on the shortlist increases its quantity.
    Set replace=True only when the user wants to clear the shortlist and start
    again with these items. Only ids that a tool returned in this
    conversation are accepted.
    """
    raw = [i.model_dump() if isinstance(i, BaseModel) else dict(i) for i in items]
    payload, update = build_add_payload(raw, state, replace=replace)
    out: Dict[str, Any] = {"messages": [_message(payload, tool_call_id)]}
    if update is not None:
        out["shortlist"] = update
    return Command(update=out)


# -- get_shortlist --------------------------------------------------------------------------


def build_shortlist_payload(state: Dict[str, Any]) -> Dict[str, Any]:
    items = state.get("shortlist") or []
    if not items:
        return {"status": "empty", "message": "The shortlist is empty.", "items": []}
    lines, totals, unpriced = [], {}, []
    for it in items:
        price = it.get("unit_price")
        line = {"id": it["id"], "name": it["name"], "quantity": it["quantity"], "uom": it.get("uom"), "unit_price": price}
        if price is None:
            line["line_total"] = None
            unpriced.append(it["name"])
        else:
            line["line_total"] = round(price * it["quantity"], 2)
            cur = it.get("currency") or "?"
            totals[cur] = round(totals.get(cur, 0) + line["line_total"], 2)
        lines.append(line)
    payload = {
        "status": "ok",
        "items": lines,
        "item_count": len(lines),
        "total_units": sum(l["quantity"] for l in lines),
        "running_total": totals,
    }
    if unpriced:
        payload["not_in_total"] = {"reason": "no price in catalog (price on request)", "items": unpriced}
    return fit(payload, list_key="items")


@tool
def get_shortlist(state: Annotated[dict, InjectedState]) -> Dict[str, Any]:
    """Show the current shortlist with quantities, line totals and the running
    total. Reads the conversation state only; it does not call the catalog."""
    return build_shortlist_payload(state)


TOOLS = [search_products, get_product_details, add_to_shortlist, get_shortlist]
