"""Builds the catalog agent with langchain.agents.create_agent."""

from __future__ import annotations

import os
from typing import Any

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver

from src.middleware import ModelCallAudit
from src.prompts import SYSTEM_PROMPT
from src.state import AgentState
from src.tools import TOOLS


def load_model(model: Any = None):
    """Use the model passed in, else AGENT_MODEL (any init_chat_model string,
    e.g. "openai:gpt-4o-mini" or "anthropic:<model-name>")."""
    if model is not None:
        return model
    name = os.getenv("AGENT_MODEL")
    if not name:
        raise RuntimeError(
            "Set AGENT_MODEL (e.g. openai:gpt-4o-mini) and the matching API key "
            "(OPENAI_API_KEY or ANTHROPIC_API_KEY). See .env.example."
        )
    return init_chat_model(name, temperature=0)


def build_agent(model: Any = None, checkpointer=None, audit: ModelCallAudit | None = None):
    audit = audit or ModelCallAudit()
    agent = create_agent(
        model=load_model(model),
        tools=TOOLS,
        system_prompt=SYSTEM_PROMPT,
        state_schema=AgentState,
        middleware=[audit],
        checkpointer=checkpointer or InMemorySaver(),
    )
    return agent, audit
