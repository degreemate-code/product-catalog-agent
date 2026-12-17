# CatalogService and data findings

Each item was found by a test in `tests/test_catalog_contract.py` (or by
profiling `data/products.json`), and each is handled in
`src/services/catalog_client.py` or the search layer without editing the kit.
Defects in the service are pinned with `xfail(strict=True)` tests: the suite
stays green while the defect exists and goes red if the vendor fixes it, so
the workaround can be removed.

## Service behaviour

| # | Finding | How found | Impact | Workaround |
|---|---|---|---|---|
| 1 | **`category` is ignored by `search()`.** The filtered list is built and logged, then the lookup runs over the whole catalog. | `search("cable", category="Fasteners")` returns Cables & Wiring rows. Read the code to confirm. | Any category-scoped search silently returns other categories. | `CatalogClient.keyword_search` and `HybridSearch.search` filter by category themselves. |
| 2 | **`search_async` is not async.** It awaits `asyncio.sleep(0)` and then runs the synchronous search on the event loop. | Made the index lookup sleep 0.2 s and ran two calls with `asyncio.gather`: they took 0.4 s, not 0.2 s. | Fine for a local list; a real remote catalog would block every other coroutine. | `search_products` runs the search with `asyncio.to_thread`, so the tool is genuinely async. |
| 3 | **`page_mode="legacy"` paging is wrong.** An offset past the end repeats the last page instead of returning nothing, and an offset that is not a multiple of `limit` is rounded down. | Paged past the end and with offset 2 / limit 5, compared to strict mode. | A "next page" loop never terminates; pages overlap. | We only construct the service with `page_mode="strict"`. Strict paging was verified to have no gaps or overlaps. |
| 4 | **Unknown `page_mode` values are accepted silently.** `"Strict"` falls through to strict slicing. | Constructed with a typo. | Low; a typo of `"legacy"` would silently change behaviour. | Not needed; noted. |
| 5 | **`get_product` returns the live internal row.** Mutating the returned dict changes the catalog for every later caller. | Set `price = 0` on a returned row and read it again. | Any code that annotates a row (e.g. adds a score) corrupts the catalog. | `CatalogClient` deep-copies every row it hands out. |
| 6 | **`get_product` does not strip whitespace.** `" P-0001 "` raises `ProductNotFound`. | Direct test. | LLM-produced ids sometimes carry spaces. | Ids are stripped before lookup. |
| 7 | `ProductNotFound` subclasses `KeyError`. | Inspection. | A broad `except KeyError` upstream would swallow it. | We catch `ProductNotFound` explicitly. |

Verified as working: `all_products` matches the file (63 rows, unique ids, file
order), `list_categories` is sorted and complete, empty or whitespace queries
return `[]`, `limit <= 0` returns `[]`, search is case-insensitive, strict
paging is contiguous, `get_product` raises `ProductNotFound` for unknown,
empty and wrong-case ids.

## Data quality

| Row(s) | Issue | Handling |
|---|---|---|
| P-0011 | Code has a trailing space: `"CBL-PVC-25 "`. An exact code lookup fails. | Codes are normalised (strip, case, dashes) before matching; displayed stripped. |
| P-0024 | Code uses en dashes: `MCB–63A–C`. Typing `MCB-63A-C` does not match it. | All dash variants are normalised to `-`. |
| P-0030 / P-0031 | Codes differ only by case (`SW-2G-13A` / `sw-2g-13a`) for two different products. | Matching is case-insensitive, so both are exact matches; the name and margin rule decide, and the agent asks when they tie. |
| P-0017 / P-0018 | Same display name, "Cable Gland PG16" (nylon vs brass). Only the description tells them apart. | Clarification choices carry a short description summary. |
| P-0042 / P-0043 | P-0042 is a legacy brand stub whose *name* is "TORQMAX"; P-0043 is the real torque wrench whose *code* is "TORQMAX". | An exact code match is weighted above an exact name match. |
| P-0055 | Name and code look swapped (name `WD-40/400ML`, code `Multi Purpose Lubricant Spray`). | Keyword search covers both fields, so it is still found; displayed as-is. |
| Categories | "Electrical" (5) and "Electricals" (4) are the same category. | Category comparison merges the two spellings. |
| 0090012, 0090013 | Legacy rows with a different id format. | Ids are treated as opaque strings. |
| P-0053, 0090012 | `price` is null. | Shown as "price on request" and left out of the running total, which says so. |
| P-0008 | `stock` is null; the description says discontinued. | Shown as "stock unknown". |
| P-0028 | `stock` is 0. | Shown as "out of stock". |
| P-0061 | A 3,635-character description makes the row ~3,800 characters, over the 2,000-character tool budget on its own. | Description trimmed with `description_truncated` and `description_chars`. |
