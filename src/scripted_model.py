"""A chat model that replays pre-written turns.

Used by the integration tests and by ``scripts/demo.py --scripted`` to run
the real agent graph (tools, reducer, checkpointer, middleware) without an
API key. Only the model's words and tool-call choices are scripted; every
tool result and every state change is computed for real.
"""

from __future__ import annotations

import itertools
from typing import Any, Callable, List, Optional, Sequence, Union

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

_ids = itertools.count(1)

Step = Union[AIMessage, Callable[[List[BaseMessage]], AIMessage]]


def say(text: str) -> AIMessage:
    return AIMessage(content=text)


def call(name: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}])


def calls(*pairs: tuple[str, dict]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": n, "args": a, "id": f"call_{next(_ids)}", "type": "tool_call"} for n, a in pairs],
    )


class ScriptedChatModel(BaseChatModel):
    steps: list = []
    position: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedChatModel":
        return self

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.position >= len(self.steps):
            raise RuntimeError("scripted model ran out of steps")
        step = self.steps[self.position]
        self.position += 1
        msg = step(messages) if callable(step) else step
        return ChatResult(generations=[ChatGeneration(message=msg.model_copy())])
