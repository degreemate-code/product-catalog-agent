# Write-up: Product Catalog Research Agent

## a. The scoring formula

All numbers live in `SearchConfig` (`src/services/hybrid_search.py`):

```
raw        = 0.6 * semantic + 0.4 * keyword
           + 0.5 if the query equals the SKU code (after normalising case, dashes, spaces)
           + 0.4 if the query equals the display name
           + 0.1 if both signals found it (semantic >= 0.15 and keyword >= 0.34)
confidence = min(1, raw)
```

**Semantic** is TF-IDF cosine similarity, averaged over word 1-2 grams and character 3-5 grams, on name, code, category and the first 400 characters of the description. Character n-grams make "6mm" match "6.0mm". The description cap stops the one 3,600-character row dominating. **Keyword** looks only at names and codes: the better of a compacted substring match (`wd40` inside `WD-40/400ML`) and the share of query tokens found, with letters split from digits.

- **0.6 / 0.4:** most queries are descriptive, where semantic carries the ranking. Code-like queries are handled by the exact bonus instead. Moving to 0.75/0.25 or 0.5/0.5 changed no top-1 result, so accuracy is not decided by the weights.
- **Exact code 0.5 over exact name 0.4:** "TORQMAX" is P-0043's code and the name of P-0042, an empty legacy brand row. A SKU is an identifier; a name is a label. The 0.1 gap ranks P-0043 first, but it is smaller than the margin, so the agent still asks.
- **Auto-select** needs confidence ≥ 0.6 **and** a lead of ≥ 0.15 over the runner-up. The margin does more work than the threshold: the two "Cable Gland PG16" rows score 0.81 and 0.72, and only the margin stops a coin flip. Otherwise the top 5 go back as `needs_clarification`. Below raw 0.12 nothing is returned, and the tool says so with category suggestions.

**Trade-off:** I prefer asking to guessing. On the eval it auto-selects 8 times, all correct, and asks 6 times where the right item is first but a close neighbour exists. The cost is needless questions: `wd40` is clear to a person but scores 0.42, because TF-IDF does not know what it means.

**When auto-select goes wrong:** when the catalog has only one product of a type and the user asks for a different size. I found this by probing outside the eval: "safety boots size 9" auto-selects *Size 7* (0.77), "measuring tape 8m" selects the 5 m tape, "pvc pipe 32mm" the 25 mm pipe. With no sibling there is no runner-up for the margin to compare against, and a contradicting number is not penalised. When siblings exist it asks correctly ("20 watt led panel" offers 18 W and 36 W). The next fix: cap confidence below the threshold when the query and product carry the same unit with different numbers. Also, confidence is not calibrated. 0.6 is a score on this formula, not a probability, and 20 labels cannot calibrate it.

## b. What I verified about CatalogService

I wrote `tests/test_catalog_contract.py` against its signatures and README before building on it. Defects are pinned as `xfail(strict=True)`, so the suite fails if the vendor fixes them. Full list in `docs/catalog_findings.md`.

1. **`category` is ignored.** `search()` builds and logs the filtered list, then searches the whole catalog. Found by searching "cable" in Fasteners and getting cables. Our client filters itself.
2. **`search_async` is not async.** It does `await asyncio.sleep(0)` and then runs the sync search on the event loop. Found by making the lookup sleep 0.2 s and running two calls with `gather`: 0.40 s, not 0.20 s. Our tool uses `asyncio.to_thread`.
3. **Legacy paging is broken.** Past the end it repeats the last page, and unaligned offsets round down. Strict mode was verified contiguous, and we only use strict.
4. **`get_product` returns the live internal row.** Setting a price on the result changed the catalog. Our client deep-copies.
5. **Ids are not stripped**, so `" P-0001 "` is "not found".

Profiling the data found: a trailing space in one code, en dashes in another, two codes differing only by case, two products with one name, a brand stub, name and code swapped on P-0055, "Electrical" vs "Electricals", null prices and stock, and one row over the tool budget. All are handled in our layer without editing the kit.

## c. Eval numbers

Top-1 on `eval/queries.json` (`python -m eval.run_eval`, full output in `eval/results/`):

| Run | Top-1 | Failing queries |
|---|---|---|
| `CatalogService.search` | 10/20 | armoured cable 6mm, TORQMAX, wd40, elcb, hard hat with vents, rust loosener can, disposable hand protection, fluorescent worker jacket, spike arrestor for switchboard, dynabolt |
| v1 (default) | 13/20 | elcb, hard hat with vents, rust loosener can, disposable hand protection, fluorescent worker jacket, spike arrestor for switchboard, dynabolt |
| v2: noise floor 0.12 → 0.05 | 14/20 | elcb, hard hat with vents, rust loosener can, disposable hand protection, fluorescent worker jacket, dynabolt |

v1 fixes three and breaks none: "armoured cable 6mm", "TORQMAX" and "wd40". v2 adds "spike arrestor for switchboard" (score 0.094), but the failures now return junk instead of nothing. "Hard hat" offers goggles, "fluorescent worker jacket" a socket, and the off-catalog probe "welding rod" offers a PVC elbow (1 of 8 probes return results, against 0 of 8 for v1). The rescued query sits in the same score band as the junk, so **I kept v1**.

The seven v1 failures are one problem: words the catalog does not use. Trade names (dynabolt, elcb), synonyms (hard hat, hi-vis, rust loosener) and a description of purpose ("disposable hand protection"). No weight fixes that. I tried a local embedding model, but could not download it in my build environment, and I did not ship a backend I had not measured. I also avoided a synonym list, since writing one now would mean writing in the answers to these 20 queries.

## d. What stops an invented product_id?

1. **The prompt** says to use only ids tools returned. That is a request, not a guard.
2. **State:** ids returned by `search_products` and `get_product_details` go into `seen_product_ids`. `add_to_shortlist` reads it via `InjectedState` and rejects unseen ids, even real ones (P-0002 when only P-0001 was shown).
3. **Middleware:** `ModelCallAudit` logs every proposed add with an unseen id, so attempts are visible. Both are tested in `tests/test_agent_flow.py`.

**Still open:** the guard proves an id was *shown*, not that it is the one the user *meant*. After a list of five, the model can add option 3 when the user picked option 2. Closing that needs the pick recorded as a structured choice the add must cite. Also, the seen set never shrinks, so an id from twenty turns ago still passes.

## e. With more time

Swap TF-IDF for sentence embeddings behind the same `semantic_scores` interface, then compare failing-query lists, not totals. I would expect hard hat, hi-vis and gloves to move, and dynabolt and elcb not to. Then add the number-mismatch cap from (a) and re-pick the threshold on more labelled queries.

## Tool results under 2,000 characters

Always kept: `id`, `code`, `name`, `category`, `price`, `currency`, `uom`, `stock`, which are what the user acts on. Lists drop descriptions except a 70-character summary, which is needed because two products share a name. A single product keeps its description trimmed to fit, with `description_truncated` and the original length, so the model knows there is more. As a last resort, trailing list items are dropped and counted in `omitted`. The query echo is capped too, because a 3,000-character query broke the budget in testing. A test checks every product and tool.
