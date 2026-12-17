"""Run the three demo conversations and save transcripts to demo/.

    python -m scripts.demo --live       # real model: needs AGENT_MODEL + API key
    python -m scripts.demo --scripted   # no key: model turns are pre-written

In --scripted mode the model's tool choices are fixed in advance and its
replies are rendered from the actual tool results. Everything else (tool
execution, Commands, the shortlist reducer, the checkpointer, middleware) is
the real agent graph. Transcripts say which mode produced them.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from src.agent import build_agent
from src.scripted_model import ScriptedChatModel, call, calls

OUT = Path(__file__).resolve().parent.parent / "demo"

CONVERSATIONS = {
    "1_ambiguous_search": [
        "Do you have a cable gland for PG16?",
        "The brass one please.",
        "Add 20 of those.",
    ],
    "2_state_across_turns": [
        "I need hex bolts, FST-HB-M12X50.",
        "Add 50 of them.",
        "Also add 2.5mm PVC cable, CBL-PVC-25, 100 metres.",
        "Actually add another 25 of the M12 bolts, and 10 more metres of that cable.",
        "What's on my shortlist now?",
    ],
    "3_error_handling": [
        "Find me safety boots size 7.",
        "Add -3 of them.",
        "Then add 2.5 boots.",
        "OK, 2 pairs. And also add product P-9999.",
        "Show my shortlist.",
    ],
}


# -- scripted replies rendered from real tool output -----------------------------


def _last_tool_payloads(messages):
    out = []
    for m in reversed(messages):
        if isinstance(m, ToolMessage):
            out.append(json.loads(m.content) if m.content.startswith("{") else {"raw": m.content})
        elif out:
            break
    return list(reversed(out))


def _money(v, cur="MYR"):
    return "price on request" if v is None else f"{cur} {v:.2f}"


def reply_from_tools(messages) -> AIMessage:
    parts = []
    for p in _last_tool_payloads(messages):
        status = p.get("status")
        if status == "needs_clarification":
            lines = [p["question"]]
            for c in p["choices"]:
                lines.append(f'{c["option"]}. {c["name"]} ({c["code"]}), {_money(c["price"], c["currency"])}, stock {c["stock"]}: {c["summary"]}')
            parts.append("\n".join(lines))
        elif status == "selected" or (status == "ok" and "product" in p):
            pr = p["product"]
            line = f'{pr["name"]} ({pr["code"]}): {_money(pr["price"], pr["currency"])} per {pr["uom"]}, stock {pr["stock"] if pr["stock"] is not None else "unknown"}.'
            if p.get("notes"):
                line += " " + " ".join(p["notes"])
            parts.append(line)
        elif "added" in p:
            if p["added"]:
                parts.append("Added " + ", ".join(f'{a["quantity"]} x {a["name"]}' for a in p["added"]) + ".")
            for e in p["errors"]:
                parts.append(f'I could not add that: {e["message"]}')
        elif status == "ok" and "items" in p:
            lines = ["Your shortlist:"]
            for it in p["items"]:
                lt = "price on request" if it["line_total"] is None else f'MYR {it["line_total"]:.2f}'
                lines.append(f'- {it["name"]}: {it["quantity"]} {it["uom"]} at {_money(it["unit_price"])} = {lt}')
            total = ", ".join(f"{c} {v:.2f}" for c, v in p["running_total"].items()) or "nothing priced yet"
            lines.append(f"Running total: {total}.")
            if p.get("not_in_total"):
                lines.append("Not in the total (price on request): " + ", ".join(p["not_in_total"]["items"]) + ".")
            parts.append("\n".join(lines))
        elif status == "empty":
            parts.append(p["message"])
        elif status in ("error", "no_results"):
            parts.append(p["message"])
    return AIMessage(content="\n\n".join(parts) or "Done.")


SCRIPTS = {
    "1_ambiguous_search": [
        call("search_products", query="cable gland PG16"), reply_from_tools,
        call("get_product_details", product_id="P-0018"), reply_from_tools,
        call("add_to_shortlist", items=[{"product_id": "P-0018", "quantity": 20}]), reply_from_tools,
    ],
    "2_state_across_turns": [
        call("search_products", query="FST-HB-M12X50"), reply_from_tools,
        call("add_to_shortlist", items=[{"product_id": "P-0001", "quantity": 50}]), reply_from_tools,
        call("search_products", query="CBL-PVC-25"),
        call("add_to_shortlist", items=[{"product_id": "P-0011", "quantity": 100}]), reply_from_tools,
        call("add_to_shortlist", items=[{"product_id": "P-0001", "quantity": 25}, {"product_id": "P-0011", "quantity": 10}]), reply_from_tools,
        call("get_shortlist"), reply_from_tools,
    ],
    "3_error_handling": [
        call("search_products", query="safety boots size 7"), reply_from_tools,
        call("add_to_shortlist", items=[{"product_id": "P-0053", "quantity": -3}]), reply_from_tools,
        call("add_to_shortlist", items=[{"product_id": "P-0053", "quantity": 2.5}]), reply_from_tools,
        calls(
            ("add_to_shortlist", {"items": [{"product_id": "P-0053", "quantity": 2}]}),
            ("add_to_shortlist", {"items": [{"product_id": "P-9999", "quantity": 1}]}),
        ),
        reply_from_tools,
        call("get_shortlist"), reply_from_tools,
    ],
}


# -- transcript -------------------------------------------------------------------------


def render(name: str, mode: str, messages, audit) -> str:
    lines = [f"# Demo: {name.split('_', 1)[1].replace('_', ' ')}", ""]
    if mode == "scripted":
        lines += [
            "> Mode: **scripted**. The model's tool choices were written in advance and its replies are",
            "> rendered from the real tool results. Tools, state, reducer, checkpointer and middleware are real.",
            "> Run `python -m scripts.demo --live` with an API key for a transcript from a real model.",
            "",
        ]
    else:
        lines += ["> Mode: **live** model.", ""]
    for m in messages:
        if isinstance(m, HumanMessage):
            lines += [f"**User:** {m.content}", ""]
        elif isinstance(m, AIMessage):
            for tc in m.tool_calls or []:
                lines += [f"`tool call` **{tc['name']}** `{json.dumps(tc['args'])}`", ""]
            if m.content:
                lines += ["**Assistant:**", "", str(m.content), ""]
        elif isinstance(m, ToolMessage):
            lines += ["<details><summary>tool result</summary>", "", "```json", m.content, "```", "</details>", ""]
    lines += ["---", f"Model calls: {audit.audit.calls}. Invented ids caught by middleware: {audit.audit.invented_ids or 'none'}."]
    return "\n".join(lines) + "\n"


async def run_one(name: str, live: bool) -> Path:
    model = None if live else ScriptedChatModel(steps=SCRIPTS[name])
    agent, audit = build_agent(model)
    cfg = {"configurable": {"thread_id": name}}
    state = None
    for text in CONVERSATIONS[name]:
        state = await agent.ainvoke({"messages": [{"role": "user", "content": text}]}, cfg)
    OUT.mkdir(exist_ok=True)
    mode = "live" if live else "scripted"
    path = OUT / f"{name}.{mode}.md"
    path.write_text(render(name, mode, state["messages"], audit))
    return path


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--live", action="store_true")
    g.add_argument("--scripted", action="store_true")
    args = p.parse_args()
    for name in CONVERSATIONS:
        print("wrote", asyncio.run(run_one(name, args.live)))


if __name__ == "__main__":
    main()
