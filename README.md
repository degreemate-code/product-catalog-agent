# Product Catalog Research Agent

A LangChain agent that helps a user find industrial and electrical products in a 63-item catalog, ask about price and stock, and build a shortlist with quantities. Built on the starter kit at https://github.com/aseriousco/product-catalog-kit (`catalog/` and `data/` are unchanged).

- Agent: `create_agent` from `langchain.agents` (langchain 1.0.4, langgraph 1.0.3)
- Four tools: `search_products` (async, hybrid search), `get_product_details`, `add_to_shortlist`, `get_shortlist`
- State with a custom shortlist reducer (merge by id, sum quantities, replace signal)
- Middleware around every model call (latency and invented-id audit)
- Hybrid search: TF-IDF semantic plus keyword on names and codes, with exact-match and agreement bonuses and a confidence threshold
- Eval: top-1 13/20 (default) against the vendor's 10/20, with failing queries listed

Write-up: [docs/WRITEUP.md](docs/WRITEUP.md). CatalogService findings: [docs/catalog_findings.md](docs/catalog_findings.md).

## Setup

Python 3.11+ (tested on 3.13).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then set AGENT_MODEL and its API key
```

## Run

```bash
python -m src.cli                   # chat with the agent (needs .env)
python -m pytest                    # tests, no API key needed
python -m eval.run_eval             # baseline / v1 / v2 eval, writes eval/results/
python -m scripts.demo --live       # three demo conversations with a real model -> demo/*.live.md
python -m scripts.demo --scripted   # same conversations, no API key -> demo/*.scripted.md
```

In `--scripted` mode the model's tool choices are written in advance and its replies are built from the real tool results; the tools, state, reducer, checkpointer and middleware are the real ones. Each transcript says which mode produced it.

## Layout

```
src/
  state.py              AgentState and the add_shortlist_items reducer
  tools.py              the four tools
  agent.py              create_agent wiring: prompt, tools, state, middleware, checkpointer
  middleware.py         ModelCallAudit (wraps the model call)
  prompts.py            system prompt
  cli.py                terminal chat
  scripted_model.py     replay model for tests and scripted demos
  services/
    catalog_client.py   boundary around CatalogService, with workarounds for its defects
    hybrid_search.py    scoring formula and SearchConfig
    truncation.py       2,000-character budget for tool results
eval/run_eval.py        top-1 eval with failing query names
tests/                  contract, reducer, search, tools and agent-flow tests
scripts/demo.py         demo transcripts
docs/                   write-up and findings
```
