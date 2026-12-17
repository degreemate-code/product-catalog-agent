from src.state import REPLACE, add_shortlist_items, merge_ids


def item(pid, qty, **kw):
    return {"id": pid, "name": pid, "quantity": qty, **kw}


def test_none_inputs():
    assert add_shortlist_items(None, None) == []
    assert add_shortlist_items(None, [item("A", 2)]) == [item("A", 2)]
    assert add_shortlist_items([item("A", 2)], None) == [item("A", 2)]


def test_appends_new_ids_in_order():
    out = add_shortlist_items([item("A", 1)], [item("B", 2), item("C", 3)])
    assert [i["id"] for i in out] == ["A", "B", "C"]


def test_sums_quantity_for_existing_id():
    out = add_shortlist_items([item("A", 5)], [item("A", 3)])
    assert out == [item("A", 8)]


def test_sums_duplicates_inside_one_update():
    out = add_shortlist_items([], [item("A", 5), item("B", 1), item("A", 3)])
    assert out == [item("A", 8), item("B", 1)]


def test_single_dict_update_is_accepted():
    assert add_shortlist_items([item("A", 1)], item("A", 1)) == [item("A", 2)]


def test_replace_signal_clears_and_resets():
    out = add_shortlist_items([item("A", 5), item("B", 2)], {REPLACE: True, "items": [item("C", 1)]})
    assert out == [item("C", 1)]


def test_replace_with_empty_list_clears():
    assert add_shortlist_items([item("A", 5)], {REPLACE: True, "items": []}) == []


def test_replace_items_are_merged_too():
    out = add_shortlist_items([], {REPLACE: True, "items": [item("C", 1), item("C", 2)]})
    assert out == [item("C", 3)]


def test_inputs_are_not_mutated():
    existing = [item("A", 1)]
    new = [item("A", 4)]
    add_shortlist_items(existing, new)
    assert existing == [item("A", 1)] and new == [item("A", 4)]


def test_other_fields_kept_from_first_entry():
    out = add_shortlist_items([item("A", 1, unit_price=2.0)], [item("A", 2, unit_price=9.9)])
    assert out == [item("A", 3, unit_price=2.0)]


def test_malformed_items_are_ignored():
    assert add_shortlist_items([], [{"name": "no id"}, item("A", 1)]) == [item("A", 1)]


def test_merge_ids_dedupes_in_order():
    assert merge_ids(["a", "b"], ["b", "c", "a"]) == ["a", "b", "c"]
    assert merge_ids(None, None) == []
