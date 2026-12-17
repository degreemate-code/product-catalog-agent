"""Agent state and the shortlist reducer."""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Optional

from langchain.agents import AgentState as _BaseAgentState
from langgraph.graph.message import add_messages
from typing_extensions import NotRequired

REPLACE = "__replace__"


def _merge_into(base: list[dict], items: list[dict]) -> list[dict]:
    index = {item["id"]: pos for pos, item in enumerate(base)}
    for item in items:
        if not isinstance(item, dict) or "id" not in item:
            continue
        qty = int(item.get("quantity", 0))
        if item["id"] in index:
            current = base[index[item["id"]]]
            base[index[item["id"]]] = {**current, "quantity": current.get("quantity", 0) + qty}
        else:
            index[item["id"]] = len(base)
            base.append({**item, "quantity": qty})
    return base


def add_shortlist_items(existing: Optional[List[Dict]], new: Any) -> List[Dict]:
    """Reducer for ``shortlist``.

    * ``None`` leaves the list as it is.
    * A list of items is merged in: new ids are appended in order, and an id
      already present has its quantity summed.
    * ``{"__replace__": True, "items": [...]}`` clears the list and starts over
      from ``items`` (which are themselves merged, so duplicates still sum).

    The function never mutates its inputs.
    """
    current = [dict(i) for i in (existing or [])]
    if new is None:
        return current
    if isinstance(new, dict):
        if new.get(REPLACE):
            return _merge_into([], [dict(i) for i in new.get("items") or []])
        new = [new]
    return _merge_into(current, [dict(i) for i in new])


def merge_ids(existing: Optional[List[str]], new: Optional[List[str]]) -> List[str]:
    """Reducer for ``seen_product_ids``: ordered, de-duplicated union."""
    out = list(existing or [])
    for pid in new or []:
        if pid not in out:
            out.append(pid)
    return out


class AgentState(_BaseAgentState):
    """State for the catalog agent.

    Subclasses langchain's AgentState (itself a TypedDict) so create_agent
    accepts it, and declares the fields the brief asks for.
    """

    messages: Annotated[list, add_messages]
    selected_product: NotRequired[Optional[Dict[str, Any]]]
    shortlist: NotRequired[Annotated[Optional[List[Dict]], add_shortlist_items]]
    # Ids that a tool has actually returned in this conversation. Used to stop
    # add_to_shortlist accepting ids the model made up (WRITEUP section d).
    seen_product_ids: NotRequired[Annotated[Optional[List[str]], merge_ids]]
