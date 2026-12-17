"""Top-1 accuracy of search ranking on eval/queries.json.

    python -m eval.run_eval                 # baseline + v1 + v2, writes eval/results/
    python -m eval.run_eval --only v1       # one run, printed only

No LLM is involved: this measures the ranking that search_products uses.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

from src.services.catalog_client import CatalogClient
from src.services.hybrid_search import HybridSearch, SearchConfig

ROOT = Path(__file__).resolve().parent
QUERIES = json.loads((ROOT / "queries.json").read_text())

# v1 is the formula as first designed. v2 is exactly one change: the noise
# floor below which a candidate is not returned at all (0.12 -> 0.05).
# See docs/WRITEUP.md section (c) for why, and why v1 stays the default.
V1 = SearchConfig()
V2 = replace(V1, min_score=0.05)

# Not part of the score: queries for things the catalog does not sell. A
# good config returns nothing for these; each hit is a false positive.
OFF_CATALOG = ["banana", "office chair", "laptop", "red paint", "pizza", "welding rod", "garden hose", "printer ink"]


def run(name: str, rank_fn) -> dict:
    rows = []
    for q in QUERIES:
        ranked = rank_fn(q["query"])
        got = ranked[0] if ranked else None
        rows.append({"query": q["query"], "expected": q["expected_id"], "got": got, "pass": got == q["expected_id"]})
    passed = sum(r["pass"] for r in rows)
    false_pos = [q for q in OFF_CATALOG if rank_fn(q)]
    return {"name": name, "passed": passed, "total": len(rows), "rows": rows, "false_positives": false_pos}


def baseline(client: CatalogClient):
    return lambda q: [r["id"] for r in client.keyword_search(q, limit=5)]


def hybrid(client: CatalogClient, cfg: SearchConfig):
    engine = HybridSearch(client, cfg)
    return lambda q: [s.id for s in engine.rank(q)[:5]]


def format_report(result: dict, names: dict[str, str]) -> str:
    lines = [f'{result["name"]}: top-1 {result["passed"]}/{result["total"]}', "", "Failing queries:"]
    fails = [r for r in result["rows"] if not r["pass"]]
    for r in fails:
        got = f'{r["got"]} ({names.get(r["got"], "-")})' if r["got"] else "no result"
        lines.append(f'  - "{r["query"]}": expected {r["expected"]} ({names[r["expected"]]}), got {got}')
    if not fails:
        lines.append("  (none)")
    fp = result["false_positives"]
    lines += ["", f"Off-catalog queries that still returned results: {len(fp)}/{len(OFF_CATALOG)}"]
    lines += [f'  - "{q}"' for q in fp]
    return "\n".join(lines) + "\n"


def flips(a: dict, b: dict) -> str:
    pa = {r["query"]: r["pass"] for r in a["rows"]}
    pb = {r["query"]: r["pass"] for r in b["rows"]}
    fixed = [q for q in pa if not pa[q] and pb[q]]
    broke = [q for q in pa if pa[q] and not pb[q]]
    out = [f'{a["name"]} -> {b["name"]}: {a["passed"]}/20 -> {b["passed"]}/20']
    out.append("  now passing: " + (", ".join(f'"{q}"' for q in fixed) or "none"))
    out.append("  now failing: " + (", ".join(f'"{q}"' for q in broke) or "none"))
    return "\n".join(out) + "\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--only", choices=["baseline", "v1", "v2"])
    args = p.parse_args()

    client = CatalogClient()
    names = {r["id"]: r["name"] for r in client.all_products()}
    runs = {
        "baseline": lambda: run("baseline (CatalogService.search)", baseline(client)),
        "v1": lambda: run("v1 hybrid (default SearchConfig)", hybrid(client, V1)),
        "v2": lambda: run("v2 hybrid (min_score 0.12 -> 0.05)", hybrid(client, V2)),
    }
    if args.only:
        print(format_report(runs[args.only](), names))
        return

    results = {k: f() for k, f in runs.items()}
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    for k, r in results.items():
        text = format_report(r, names)
        (out / f"{k}.txt").write_text(text)
        print(text)
    diff = flips(results["baseline"], results["v1"]) + flips(results["v1"], results["v2"])
    (out / "flips.txt").write_text(diff)
    print(diff)


if __name__ == "__main__":
    main()
