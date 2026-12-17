"""Chat with the catalog agent in the terminal.

    python -m src.cli
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid

from dotenv import load_dotenv


async def main() -> None:
    load_dotenv()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "WARNING"))
    from src.agent import build_agent

    agent, _ = build_agent()
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    print("Product catalog assistant. Type 'quit' to exit.\n")
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"quit", "exit"}:
            break
        if not text:
            continue
        state = await agent.ainvoke({"messages": [{"role": "user", "content": text}]}, config)
        print(f"\nassistant> {state['messages'][-1].content}\n")


if __name__ == "__main__":
    asyncio.run(main())
