# Demo: state across turns

> Mode: **scripted**. The model's tool choices were written in advance and its replies are
> rendered from the real tool results. Tools, state, reducer, checkpointer and middleware are real.
> Run `python -m scripts.demo --live` with an API key for a transcript from a real model.

**User:** I need hex bolts, FST-HB-M12X50.

`tool call` **search_products** `{"query": "FST-HB-M12X50"}`

<details><summary>tool result</summary>

```json
{"status": "selected", "query": "FST-HB-M12X50", "confidence": 1.0, "product": {"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "category": "Fasteners", "price": 1.85, "currency": "MYR", "uom": "PCS", "stock": 420, "description": "Grade 8.8 zinc-plated hexagon head bolt, coarse thread, 50mm shank."}}
```
</details>

**Assistant:**

Hex Bolt M12 x 50mm (FST-HB-M12X50): MYR 1.85 per PCS, stock 420.

**User:** Add 50 of them.

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-0001", "quantity": 50}]}`

<details><summary>tool result</summary>

```json
{"status": "ok", "added": [{"id": "P-0001", "name": "Hex Bolt M12 x 50mm", "quantity": 50}], "errors": [], "replaced_shortlist": false}
```
</details>

**Assistant:**

Added 50 x Hex Bolt M12 x 50mm.

**User:** Also add 2.5mm PVC cable, CBL-PVC-25, 100 metres.

`tool call` **search_products** `{"query": "CBL-PVC-25"}`

<details><summary>tool result</summary>

```json
{"status": "selected", "query": "CBL-PVC-25", "confidence": 1.0, "product": {"id": "P-0011", "code": "CBL-PVC-25", "name": "PVC Cable 2.5mm", "category": "Cables & Wiring", "price": 1.75, "currency": "MYR", "uom": "MTR", "stock": 2600, "description": "Single core PVC insulated copper cable, 2.5 sq mm, 450/750V."}}
```
</details>

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-0011", "quantity": 100}]}`

<details><summary>tool result</summary>

```json
{"status": "ok", "added": [{"id": "P-0011", "name": "PVC Cable 2.5mm", "quantity": 100}], "errors": [], "replaced_shortlist": false}
```
</details>

**Assistant:**

Added 100 x PVC Cable 2.5mm.

**User:** Actually add another 25 of the M12 bolts, and 10 more metres of that cable.

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-0001", "quantity": 25}, {"product_id": "P-0011", "quantity": 10}]}`

<details><summary>tool result</summary>

```json
{"status": "ok", "added": [{"id": "P-0001", "name": "Hex Bolt M12 x 50mm", "quantity": 25}, {"id": "P-0011", "name": "PVC Cable 2.5mm", "quantity": 10}], "errors": [], "replaced_shortlist": false}
```
</details>

**Assistant:**

Added 25 x Hex Bolt M12 x 50mm, 10 x PVC Cable 2.5mm.

**User:** What's on my shortlist now?

`tool call` **get_shortlist** `{}`

<details><summary>tool result</summary>

```json
{"status": "ok", "items": [{"id": "P-0001", "name": "Hex Bolt M12 x 50mm", "quantity": 75, "uom": "PCS", "unit_price": 1.85, "line_total": 138.75}, {"id": "P-0011", "name": "PVC Cable 2.5mm", "quantity": 110, "uom": "MTR", "unit_price": 1.75, "line_total": 192.5}], "item_count": 2, "total_units": 185, "running_total": {"MYR": 331.25}}
```
</details>

**Assistant:**

Your shortlist:
- Hex Bolt M12 x 50mm: 75 PCS at MYR 1.85 = MYR 138.75
- PVC Cable 2.5mm: 110 MTR at MYR 1.75 = MYR 192.50
Running total: MYR 331.25.

---
Model calls: 11. Invented ids caught by middleware: none.
