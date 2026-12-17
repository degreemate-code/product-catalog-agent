# Write-up: Product Catalog Research Agent

## a. How the scoring formula works

`search_products` scores every product with two independent signals and one formula (`src/services/hybrid_search.py`, all numbers in `SearchConfig`):

```
raw        = 0.6 * semantic + 0.4 * keyword
           + 0.5 if the query equals the SKU code      (after normalising case, dashes, spaces)
           + 0.4 if the query equals the display name
           + 0.1 if both signals found it independently (semantic >= 0.15 and keyword >= 0.34)
confidence = min(1, raw)
```

- **Semantic** is the mean of word-level (1-2 gram) and character-level (3-5 gram) TF-IDF cosine similarity over name, code, category and the first 400 characters of the description. Character n-grams make "6mm" close to "6.0mm" and survive typos. The description is capped so the one 3,600-character row does not dominate the vocabulary.
- **Keyword** looks only at names and codes, as the brief asks: the better of a compacted substring match (`wd40` inside `WD-40/400ML`, scored higher the more of the target it covers) and the share of query tokens found in the name and code, with letters split from digits (`m12x50` gives `m`, `12`, `x`, `50`).
- **Why 0.6 / 0.4.** Most real queries are descriptive ("armoured cable 6mm"), where semantic carries the ranking. Code-like queries are handled by the exact-match bonus rather than by a high keyword weight, so I kept keyword as the minority signal. Changing the split to 0.75/0.25 or 0.5/0.5 changed no top-1 result on the eval (I checked), which says the weights are not where the accuracy is decided.
- **Why exact code (0.5) beats exact name (0.4).** "TORQMAX" is P-0043's code and P-0042's name, and P-0042 is an empty legacy brand row. A SKU is an identifier; a name is a label. The 0.1 gap ranks P-0043 first, but is smaller than the auto-select margin, so the agent still asks.
- **Auto-select** needs `confidence >= 0.6` **and** a lead of at least `0.15` raw over the runner-up. The margin rule matters more than the threshold: "cable gland pg16" scores 0.81 and 0.72 for two products with the same name, and only the margin stops a coin-flip auto-select. Below that, the top 5 come back as `needs_clarification`. Below a noise floor of `raw 0.12` a candidate is not returned at all, and with no candidates the tool returns `no_results` with the category list as suggestions.

**Trade-off accepted.** I would rather ask than guess. On the 20 eval queries the agent auto-selects 8 times, all correct, and asks on 6 where the right answer is ranked first but a close neighbour exists. The cost is unnecessary questions: `wd40` is unambiguous to a person but only reaches 0.42 confidence, because TF-IDF has no idea what "wd40" means, so the agent asks with one obvious choice.

**When auto-select would go wrong.**
- **The catalog has only one product of that type, and the user asked for a different size.** This is the real weakness, and I found it by probing outside the eval: "safety boots size 9" auto-selects *Safety Boots Size 7* (0.77), "measuring tape 8m" selects the 5 m tape, "pvc pipe 32mm" selects the 25 mm pipe. With no sibling product there is no runner-up, so the margin rule cannot help, and the formula does not penalise a contradicting number. Where siblings exist it asks correctly ("20 watt led panel" offers the 18 W and 36 W panels). The fix I would add next: when the query and the product both have a number with the same unit (size, mm, m, W, A) and the numbers differ, cap confidence below the threshold.
- Duplicate codes that differ only by case (`SW-2G-13A` vs `sw-2g-13a`) both earn the exact-code bonus. Today the margin saves it (1.23 vs 1.21), but the data allows two products with the same normalised SKU.
- Dirty data the normalisation misses (a code with a typo) makes an exact match look like a partial one, which pushes it to clarification rather than to a wrong answer. That failure is safe.
- Confidence is not calibrated. 0.6 means "scored 0.6 on this formula", not "60% likely to be right". With 20 labelled queries I cannot calibrate it honestly.

## b. What I verified about CatalogService, and how

I treated it as a vendor API and wrote `tests/test_catalog_contract.py` against its signatures and README before building on it. Defects are pinned as `xfail(strict=True)`, so the suite fails if the vendor ever fixes them and the workarounds can go. Full table in `docs/catalog_findings.md`. The ones that matter:

1. **The `category` filter does nothing.** `search()` builds the filtered list, logs its size, and then runs the lookup over the whole catalog. Found by asking for "cable" in Fasteners and getting cables back. Our client applies the filter itself.
2. **`search_async` is not async.** It yields once with `asyncio.sleep(0)` and then runs the synchronous search on the event loop. Found by making the lookup sleep 0.2 s and running two calls concurrently: 0.40 s, not 0.20 s. Our async tool uses `asyncio.to_thread`.
3. **`page_mode="legacy"` paging is broken.** Past the end it repeats the last page (a next-page loop never ends), and unaligned offsets are rounded down. Strict mode was verified contiguous, and we only use strict.
4. **`get_product` returns the live internal row.** Mutating the result changes the catalog for everyone. Found by setting a price to 0 and reading it back. Our client deep-copies.
5. **Ids are not stripped**, so `" P-0001 "` is "not found".

Data issues found by profiling the JSON: a trailing space in one code, en dashes in another, two codes differing only by case, two products with the same name, a brand stub row, name and code swapped on P-0055, "Electrical" vs "Electricals", null prices and stock, and one row too large for the tool budget. Each is handled in the client or the search layer, not by editing the kit.

## c. Eval numbers

Top-1 accuracy of the ranking `search_products` uses, on `eval/queries.json` (`python -m eval.run_eval`, outputs in `eval/results/`):

| Run | Top-1 | Failing queries |
|---|---|---|
| Baseline: `CatalogService.search` | **10/20** | armoured cable 6mm, TORQMAX, wd40, elcb, hard hat with vents, rust loosener can, disposable hand protection, fluorescent worker jacket, spike arrestor for switchboard, dynabolt |
| v1: default formula | **13/20** | elcb, hard hat with vents, rust loosener can, disposable hand protection, fluorescent worker jacket, spike arrestor for switchboard, dynabolt |
| v2: noise floor 0.12 → 0.05 | **14/20** | elcb, hard hat with vents, rust loosener can, disposable hand protection, fluorescent worker jacket, dynabolt |

- Baseline → v1 fixes three and breaks none: "armoured cable 6mm" (character n-grams and digit normalisation), "TORQMAX" (code beats name), "wd40" (compacted substring).
- v1 → v2 fixes "spike arrestor for switchboard", which scores only 0.094, and breaks none. But it changes what the user sees on the failures: "hard hat with vents" now offers safety goggles, "fluorescent worker jacket" offers a metal-clad socket, and the off-catalog probe "welding rod" now returns a PVC elbow instead of "nothing found" (1/8 off-catalog queries return results, against 0/8 for v1). The one query it rescues sits in the same score band as those junk matches.
- **I kept v1 as the default.** One more right answer is not worth teaching the user that a suggestion list may be noise.

The seven v1 failures are one problem: vocabulary the catalog does not use. Trade names (dynabolt, elcb), synonyms (hard hat, hi-vis, rust loosener) and descriptions of purpose (disposable hand protection). No weight or threshold fixes these: they need real embeddings or a domain synonym list. I tried a small local embedding model, but could not download it in my build environment, and I did not want to ship a semantic backend I had not measured. I also did not add a synonym list, because writing one now would mean writing the answers to these 20 queries.

## d. What stops the agent adding a product_id it invented?

Three layers, and a hole that stays open:

1. **The prompt** tells the model to use only ids that tools returned. That is a request, not a guard.
2. **State.** Every id that `search_products` or `get_product_details` returns is recorded in `seen_product_ids` (its own reducer). `add_to_shortlist` reads state through `InjectedState` and rejects any id not in that set with `unverified_product_id`, even if the id exists in the catalog. A made-up id that happens to be real (P-0002 when only P-0001 was shown) is rejected.
3. **Middleware.** `ModelCallAudit` wraps every model call and logs any `add_to_shortlist` call whose ids were not seen, so attempts are visible rather than silently corrected. `tests/test_agent_flow.py` checks both the rejection and the log.

**What is still open:** the guard proves the id was *shown*, not that it is the one the user *meant*. After a clarification list of five, the model can add option 3 when the user picked option 2, and nothing catches it. Closing that would need the user's pick to be recorded as a structured choice (e.g. the tool returns choice tokens and the add must cite one), which I did not build. The set also grows for the whole conversation, so an id shown twenty turns ago is still "verified".

## e. One thing I would improve with more time

Replace TF-IDF with sentence embeddings behind the same `semantic_scores` interface, then re-run the eval and read the failing list rather than the total. It is the only change aimed at the seven remaining failures. I would expect hard hat, hi-vis and gloves to move, and dynabolt and elcb not to. Then I would recalibrate the 0.6 threshold on more than 20 labelled queries, because a new semantic signal changes the score scale.

## Note: keeping tool results under 2,000 characters

Kept everywhere: `id`, `code`, `name`, `category`, `price`, `currency`, `uom`, `stock`. They are what the user decides and acts on, and they are small. Dropped first: descriptions in lists. A clarification list carries only a 70-character summary, which is still needed because two products share the name "Cable Gland PG16". A single product keeps its description, trimmed to fit, with `description_truncated: true` and the original length, so the model can say there is more rather than present a cut text as complete. Last resort: trailing list items are dropped and counted in `omitted`. The query echo is capped too, because a 3,000-character query broke the budget in testing. A test checks every product and every tool against the limit.
