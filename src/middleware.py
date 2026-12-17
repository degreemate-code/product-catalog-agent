"""Middleware that wraps every model call.

ModelCallAudit does two things around the call:
* logs latency, input size and the tool calls the model chose;
* checks every add_to_shortlist call the model proposes against the ids
  tools have actually returned, and logs any it invented. The tool itself
  rejects those ids; the middleware makes the attempt visible, which is the
  evidence asked for in WRITEUP section (d).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage

log = logging.getLogger("catalog_agent.model")


@dataclass
class AuditLog:
    calls: int = 0
    total_ms: float = 0.0
    invented_ids: list[str] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)


class ModelCallAudit(AgentMiddleware):
    def __init__(self) -> None:
        super().__init__()
        self.audit = AuditLog()

    def _before(self, request: ModelRequest) -> float:
        return time.perf_counter()

    def _after(self, request: ModelRequest, response: ModelResponse, started: float) -> None:
        ms = (time.perf_counter() - started) * 1000
        self.audit.calls += 1
        self.audit.total_ms += ms
        seen = set((request.state or {}).get("seen_product_ids") or [])
        tool_calls = []
        for msg in response.result:
            if isinstance(msg, AIMessage):
                tool_calls.extend(msg.tool_calls or [])
        for call in tool_calls:
            if call.get("name") != "add_to_shortlist":
                continue
            for item in call.get("args", {}).get("items", []) or []:
                pid = str(item.get("product_id", "")).strip()
                if pid and pid not in seen:
                    self.audit.invented_ids.append(pid)
                    log.warning("model proposed add_to_shortlist with unseen id %r", pid)
        event = {
            "latency_ms": round(ms, 1),
            "input_messages": len(request.messages),
            "tool_calls": [c.get("name") for c in tool_calls],
        }
        self.audit.events.append(event)
        log.info("model call %s", event)

    def wrap_model_call(self, request: ModelRequest, handler):
        started = self._before(request)
        response = handler(request)
        self._after(request, response, started)
        return response

    async def awrap_model_call(self, request: ModelRequest, handler):
        started = self._before(request)
        response = await handler(request)
        self._after(request, response, started)
        return response
