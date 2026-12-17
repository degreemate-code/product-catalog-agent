"""Keep every tool result within the 2,000-character budget.

Policy, in order (see WRITEUP, truncation note):
1. Product rows in lists never carry the description: name, code, price,
   stock and uom are enough to choose between items, and the description is
   one tool call away via get_product_details.
2. A single product keeps its description, trimmed to fit, with
   ``description_truncated`` and ``description_chars`` so the model knows
   there is more and can say so.
3. If a payload is still too long (e.g. a very long shortlist), trailing list
   items are dropped and ``omitted`` records how many.
The identifying and transactional fields (id, code, name, price, currency,
uom, stock) are never trimmed: they are what the user acts on.
"""

from __future__ import annotations

import json
from typing import Any

MAX_CHARS = 2000
CORE_FIELDS = ("id", "code", "name", "category", "price", "currency", "uom", "stock")


def size(payload: Any) -> int:
    return len(json.dumps(payload, ensure_ascii=False, default=str))


def compact_product(row: dict[str, Any]) -> dict[str, Any]:
    out = {k: row.get(k) for k in CORE_FIELDS}
    out["code"] = (out["code"] or "").strip()
    return out


def choice_view(row: dict[str, Any], summary_chars: int = 70) -> dict[str, Any]:
    """Compact row plus the start of the description.

    Needed for clarification lists: two catalog rows can share a display name
    (e.g. the nylon and brass "Cable Gland PG16"), and only the description
    tells them apart.
    """
    out = compact_product(row)
    desc = (row.get("description") or "").strip()
    out["summary"] = desc if len(desc) <= summary_chars else desc[:summary_chars].rstrip() + "…"
    return out


def product_with_description(row: dict[str, Any], budget: int = MAX_CHARS) -> dict[str, Any]:
    """A full product view whose JSON fits in ``budget`` characters."""
    out = compact_product(row)
    desc = row.get("description") or ""
    out["description"] = desc
    if size(out) <= budget:
        return out
    room = budget - size({**out, "description": "", "description_truncated": True, "description_chars": len(desc)}) - 1
    out["description"] = desc[: max(0, room)].rstrip() + "…"
    out["description_truncated"] = True
    out["description_chars"] = len(desc)
    while size(out) > budget and out["description"]:
        out["description"] = out["description"][:-20].rstrip() + "…"
    return out


def fit(payload: dict[str, Any], list_key: str | None = None, budget: int = MAX_CHARS) -> dict[str, Any]:
    """Drop trailing items of ``payload[list_key]`` until the payload fits."""
    if size(payload) <= budget or not list_key or not payload.get(list_key):
        if size(payload) > budget:
            raise ValueError(f"payload of {size(payload)} chars cannot be fitted")
        return payload
    items = list(payload[list_key])
    dropped = 0
    while items and size({**payload, list_key: items, "omitted": dropped}) > budget:
        items.pop()
        dropped += 1
    out = {**payload, list_key: items}
    if dropped:
        out["omitted"] = dropped
    return out
