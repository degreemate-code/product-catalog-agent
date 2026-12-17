"""End-to-end through the real create_agent graph with a scripted model.

Only the model's turns are scripted. Tools, Commands, the reducer, the
checkpointer and the middleware all run for real.
"""

import asyncio

from src.agent import build_agent
from src.scripted_model import ScriptedChatModel, call, calls, say

CFG = {"configurable": {"thread_id": "test"}}


def run(agent, *turns):
    async def go():
        result = None
        for text in turns:
            result = await agent.ainvoke({"messages": [{"role": "user", "content": text}]}, CFG)
        return result

    return asyncio.run(go())


def test_state_persists_and_quantities_merge_across_turns():
    model = ScriptedChatModel(
        steps=[
            call("search_products", query="FST-HB-M12X50"),
            say("Found it."),
            call("add_to_shortlist", items=[{"product_id": "P-0001", "quantity": 10}]),
            say("Added 10."),
            call("add_to_shortlist", items=[{"product_id": "P-0001", "quantity": 5}]),
            say("Added 5 more."),
            call("get_shortlist"),
            say("Here it is."),
        ]
    )
    agent, _ = build_agent(model)
    state = run(agent, "FST-HB-M12X50", "add 10", "add 5 more", "show list")
    assert state["shortlist"] == [
        {"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "unit_price": 1.85, "currency": "MYR", "uom": "PCS", "quantity": 15}
    ]
    assert state["selected_product"]["id"] == "P-0001"


def test_parallel_adds_in_one_turn_merge_through_reducer():
    model = ScriptedChatModel(
        steps=[
            call("search_products", query="cable gland pg16"),
            say("Which one?"),
            calls(
                ("add_to_shortlist", {"items": [{"product_id": "P-0018", "quantity": 5}, {"product_id": "P-0017", "quantity": 3}]}),
                ("add_to_shortlist", {"items": [{"product_id": "P-0018", "quantity": 2}]}),
            ),
            say("Done."),
        ]
    )
    agent, _ = build_agent(model)
    state = run(agent, "cable gland pg16", "5 brass, 3 nylon, and 2 more brass")
    assert {i["id"]: i["quantity"] for i in state["shortlist"]} == {"P-0018": 7, "P-0017": 3}


def test_invented_id_is_rejected_and_logged():
    model = ScriptedChatModel(
        steps=[
            call("add_to_shortlist", items=[{"product_id": "P-0002", "quantity": 1}]),
            say("Sorry, I need to look that up first."),
        ]
    )
    agent, audit = build_agent(model)
    state = run(agent, "add the heavy duty bolt")
    assert not state.get("shortlist")
    assert audit.audit.invented_ids == ["P-0002"]
    assert '"unverified_product_id"' in state["messages"][-2].content


def test_replace_resets_shortlist():
    model = ScriptedChatModel(
        steps=[
            call("search_products", query="FST-HB-M12X50"),
            call("add_to_shortlist", items=[{"product_id": "P-0001", "quantity": 4}]),
            say("ok"),
            call("search_products", query="CBL-PVC-25"),
            call("add_to_shortlist", items=[{"product_id": "P-0011", "quantity": 2}], replace=True),
            say("started over"),
        ]
    )
    agent, _ = build_agent(model)
    state = run(agent, "4 hex bolts", "start over with 2 metres of 2.5 cable")
    assert [(i["id"], i["quantity"]) for i in state["shortlist"]] == [("P-0011", 2)]
