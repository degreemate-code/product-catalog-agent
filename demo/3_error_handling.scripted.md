# Demo: error handling

> Mode: **scripted**. The model's tool choices were written in advance and its replies are
> rendered from the real tool results. Tools, state, reducer, checkpointer and middleware are real.
> Run `python -m scripts.demo --live` with an API key for a transcript from a real model.

**User:** Find me safety boots size 7.

`tool call` **search_products** `{"query": "safety boots size 7"}`

<details><summary>tool result</summary>

```json
{"status": "selected", "query": "safety boots size 7", "confidence": 1.0, "product": {"id": "P-0053", "code": "SFT-BOT-S7", "name": "Safety Boots Size 7", "category": "Safety Equipment", "price": null, "currency": "MYR", "uom": "PRS", "stock": 75, "description": "Steel toe cap safety boots, size 7. Price under review with supplier."}}
```
</details>

**Assistant:**

Safety Boots Size 7 (SFT-BOT-S7): price on request per PRS, stock 75.

**User:** Add -3 of them.

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-0053", "quantity": -3}]}`

<details><summary>tool result</summary>

```json
{"status": "error", "added": [], "errors": [{"status": "error", "error": "invalid_quantity", "message": "-3 is not a valid quantity. Use a whole number from 1 to 10000.", "product_id": "P-0053"}], "replaced_shortlist": false}
```
</details>

**Assistant:**

I could not add that: -3 is not a valid quantity. Use a whole number from 1 to 10000.

**User:** Then add 2.5 boots.

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-0053", "quantity": 2.5}]}`

<details><summary>tool result</summary>

```json
{"status": "error", "added": [], "errors": [{"status": "error", "error": "invalid_quantity", "message": "2.5 is not a valid quantity. Use a whole number from 1 to 10000.", "product_id": "P-0053"}], "replaced_shortlist": false}
```
</details>

**Assistant:**

I could not add that: 2.5 is not a valid quantity. Use a whole number from 1 to 10000.

**User:** OK, 2 pairs. And also add product P-9999.

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-0053", "quantity": 2}]}`

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-9999", "quantity": 1}]}`

<details><summary>tool result</summary>

```json
{"status": "ok", "added": [{"id": "P-0053", "name": "Safety Boots Size 7", "quantity": 2}], "errors": [], "replaced_shortlist": false}
```
</details>

<details><summary>tool result</summary>

```json
{"status": "error", "added": [], "errors": [{"status": "error", "error": "product_not_found", "message": "There is no product with id 'P-9999'.", "product_id": "P-9999"}], "replaced_shortlist": false}
```
</details>

**Assistant:**

Added 2 x Safety Boots Size 7.

I could not add that: There is no product with id 'P-9999'.

**User:** Show my shortlist.

`tool call` **get_shortlist** `{}`

<details><summary>tool result</summary>

```json
{"status": "ok", "items": [{"id": "P-0053", "name": "Safety Boots Size 7", "quantity": 2, "uom": "PRS", "unit_price": null, "line_total": null}], "item_count": 1, "total_units": 2, "running_total": {}, "not_in_total": {"reason": "no price in catalog (price on request)", "items": ["Safety Boots Size 7"]}}
```
</details>

**Assistant:**

Your shortlist:
- Safety Boots Size 7: 2 PRS at price on request = price on request
Running total: nothing priced yet.
Not in the total (price on request): Safety Boots Size 7.

---
Model calls: 10. Invented ids caught by middleware: ['P-9999'].
