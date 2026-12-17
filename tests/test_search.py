"""Scoring formula edge cases."""

from dataclasses import replace

import pytest

from src.services.catalog_client import CatalogClient, compact, normalise_code
from src.services.hybrid_search import HybridSearch, SearchConfig

ENGINE = HybridSearch(CatalogClient())


def test_normalisation_handles_dashes_case_and_spaces():
    assert normalise_code(" MCB\u201363A\u2013C ") == "mcb-63a-c"
    assert compact("WD-40/400ML") == "wd40400ml"


def test_exact_code_beats_substring_code():
    # FST-HB-M12X50 is a prefix of FST-HB-M12X50-HD.
    ranked = ENGINE.rank("FST-HB-M12X50")
    assert ranked[0].id == "P-0001" and ranked[0].exact == "code"


def test_exact_code_beats_exact_name():
    # TORQMAX is P-0043's code and P-0042's name (a legacy brand stub).
    ranked = ENGINE.rank("TORQMAX")
    assert [r.id for r in ranked[:2]] == ["P-0043", "P-0042"]


def test_en_dash_code_is_found_with_hyphen():
    assert ENGINE.rank("MCB-63A-C")[0].exact == "code"


def test_both_strategies_agreeing_earns_bonus():
    top = ENGINE.rank("armoured cable 6mm")[0]
    assert top.agreed


def test_confidence_is_clipped_but_raw_is_not():
    top = ENGINE.rank("CBL-PVC-25")[0]
    assert top.confidence == 1.0 and top.raw > 1.0


def test_auto_select_needs_a_margin():
    # Two near-identical glands: confident but not clear -> ask.
    assert ENGINE.search("cable gland pg16").status == "needs_clarification"


def test_auto_select_when_clear():
    assert ENGINE.search("steel toe boots size 7").status == "selected"


@pytest.mark.parametrize("q", ["banana", "laptop", "pizza", ""])
def test_off_catalog_returns_nothing(q):
    assert ENGINE.search(q).status == "no_results"


def test_threshold_controls_auto_select():
    strict = HybridSearch(CatalogClient(), replace(SearchConfig(), auto_select_threshold=1.01))
    assert strict.search("FST-HB-M12X50").status == "needs_clarification"


def test_scores_are_deterministic():
    assert [r.id for r in ENGINE.rank("hex bolt")] == [r.id for r in ENGINE.rank("hex bolt")]
