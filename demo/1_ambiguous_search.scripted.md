# Demo: ambiguous search

> Mode: **scripted**. The model's tool choices were written in advance and its replies are
> rendered from the real tool results. Tools, state, reducer, checkpointer and middleware are real.
> Run `python -m scripts.demo --live` with an API key for a transcript from a real model.

**User:** Do you have a cable gland for PG16?

`tool call` **search_products** `{"query": "cable gland PG16"}`

<details><summary>tool result</summary>

```json
{"status": "needs_clarification", "query": "cable gland PG16", "question": "I found 5 products that could match \"cable gland PG16\". Which one do you mean?", "choices": [{"option": 1, "id": "P-0018", "code": "CBL-GLD-PG16-BR", "name": "Cable Gland PG16", "category": "Cables & Wiring", "price": 1.55, "currency": "MYR", "uom": "PCS", "stock": 350, "summary": "Brass cable gland, PG16 thread, nickel plated, IP68.", "confidence": 1.0}, {"option": 2, "id": "P-0017", "code": "CBL-GLD-PG16", "name": "Cable Gland PG16", "category": "Cables & Wiring", "price": 1.3, "currency": "MYR", "uom": "PCS", "stock": 700, "summary": "Nylon cable gland, PG16 thread, IP68 when correctly torqued.", "confidence": 1.0}, {"option": 3, "id": "P-0020", "code": "CBL-TRK-25X16", "name": "Cable Trunking 25 x 16mm", "category": "Cables & Wiring", "price": 4.5, "currency": "MYR", "uom": "MTR", "stock": 340, "summary": "Self-adhesive PVC cable trunking with clip-on lid, 2 metre length.", "confidence": 0.25}, {"option": 4, "id": "P-0011", "code": "CBL-PVC-25", "name": "PVC Cable 2.5mm", "category": "Cables & Wiring", "price": 1.75, "currency": "MYR", "uom": "MTR", "stock": 2600, "summary": "Single core PVC insulated copper cable, 2.5 sq mm, 450/750V.", "confidence": 0.16}, {"option": 5, "id": "P-0014", "code": "CBL-FLX-075", "name": "Flexible Cable 0.75mm", "category": "Cables & Wiring", "price": 0.9, "currency": "MYR", "uom": "MTR", "stock": 4100, "summary": "Multi-strand flexible PVC cable for appliance and panel wiring.", "confidence": 0.16}]}
```
</details>

**Assistant:**

I found 5 products that could match "cable gland PG16". Which one do you mean?
1. Cable Gland PG16 (CBL-GLD-PG16-BR), MYR 1.55, stock 350: Brass cable gland, PG16 thread, nickel plated, IP68.
2. Cable Gland PG16 (CBL-GLD-PG16), MYR 1.30, stock 700: Nylon cable gland, PG16 thread, IP68 when correctly torqued.
3. Cable Trunking 25 x 16mm (CBL-TRK-25X16), MYR 4.50, stock 340: Self-adhesive PVC cable trunking with clip-on lid, 2 metre length.
4. PVC Cable 2.5mm (CBL-PVC-25), MYR 1.75, stock 2600: Single core PVC insulated copper cable, 2.5 sq mm, 450/750V.
5. Flexible Cable 0.75mm (CBL-FLX-075), MYR 0.90, stock 4100: Multi-strand flexible PVC cable for appliance and panel wiring.

**User:** The brass one please.

`tool call` **get_product_details** `{"product_id": "P-0018"}`

<details><summary>tool result</summary>

```json
{"status": "ok", "product": {"id": "P-0018", "code": "CBL-GLD-PG16-BR", "name": "Cable Gland PG16", "category": "Cables & Wiring", "price": 1.55, "currency": "MYR", "uom": "PCS", "stock": 350, "description": "Brass cable gland, PG16 thread, nickel plated, IP68."}}
```
</details>

**Assistant:**

Cable Gland PG16 (CBL-GLD-PG16-BR): MYR 1.55 per PCS, stock 350.

**User:** Add 20 of those.

`tool call` **add_to_shortlist** `{"items": [{"product_id": "P-0018", "quantity": 20}]}`

<details><summary>tool result</summary>

```json
{"status": "ok", "added": [{"id": "P-0018", "name": "Cable Gland PG16", "quantity": 20}], "errors": [], "replaced_shortlist": false}
```
</details>

**Assistant:**

Added 20 x Cable Gland PG16.

---
Model calls: 6. Invented ids caught by middleware: none.
