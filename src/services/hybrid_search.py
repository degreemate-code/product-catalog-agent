"""Hybrid product search: TF-IDF semantic similarity + keyword matching.

Scoring (all knobs live in SearchConfig):

    raw = w_sem * semantic + w_kw * keyword
          + exact_code_bonus  (query == SKU, after normalising case/dashes/spaces)
          + exact_name_bonus  (query == display name)
          + agreement_bonus   (both strategies independently found the product)

    confidence = min(1, raw)

* ``semantic`` is the mean of word-level and character-level TF-IDF cosine
  similarity over name, code, category and the start of the description.
  Character n-grams make it tolerant of '6mm' vs '6.0mm' and of typos.
* ``keyword`` only looks at names and codes, as the brief asks: the best of
  a compacted substring match ('wd40' inside 'WD-40/400ML') and the share of
  query tokens present in the name/code.
* Ranking uses ``raw`` so that two exact matches can still be told apart;
  ``confidence`` is what the threshold is applied to.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from src.services.catalog_client import CatalogClient, compact, normalise_code

_TOKEN = re.compile(r"[a-z]+|\d+(?:\.\d+)?")


def _tokens(text: str) -> set[str]:
    """Split letters from digits ('m12x50' -> m, 12, x, 50) and drop '.0'."""
    out = set()
    for t in _TOKEN.findall(normalise_code(text)):
        if t[0].isdigit() and "." in t:
            t = t.rstrip("0").rstrip(".")
        out.add(t)
    return out


@dataclass(frozen=True)
class SearchConfig:
    w_semantic: float = 0.6
    w_keyword: float = 0.4
    exact_code_bonus: float = 0.5
    exact_name_bonus: float = 0.4
    agreement_bonus: float = 0.1
    agree_min_semantic: float = 0.15
    agree_min_keyword: float = 0.34
    auto_select_threshold: float = 0.6
    auto_select_margin: float = 0.15
    min_score: float = 0.12
    max_results: int = 5
    description_chars: int = 400


@dataclass
class ScoredProduct:
    product: dict[str, Any]
    raw: float
    confidence: float
    semantic: float
    keyword: float
    exact: str | None = None
    agreed: bool = False

    @property
    def id(self) -> str:
        return self.product["id"]


@dataclass
class SearchResult:
    status: str  # "selected" | "needs_clarification" | "no_results"
    matches: list[ScoredProduct] = field(default_factory=list)

    @property
    def top(self) -> ScoredProduct | None:
        return self.matches[0] if self.matches else None


class HybridSearch:
    def __init__(self, client: CatalogClient, config: SearchConfig | None = None):
        self.client = client
        self.config = config or SearchConfig()
        self._rows = client.all_products()
        docs = [self._document(r) for r in self._rows]
        self._word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, preprocessor=normalise_code)
        self._char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, preprocessor=normalise_code)
        self._word_m = self._word.fit_transform(docs)
        self._char_m = self._char.fit_transform(docs)
        self._code_compact = [compact(r["code"]) for r in self._rows]
        self._name_compact = [compact(r["name"]) for r in self._rows]
        self._name_norm = [normalise_code(r["name"]) for r in self._rows]
        self._nc_tokens = [_tokens(f'{r["name"]} {r["code"]}') for r in self._rows]

    def _document(self, r: dict[str, Any]) -> str:
        desc = (r.get("description") or "")[: self.config.description_chars]
        return f'{r["name"]} {r["code"]} {r["category"]} {desc}'

    # -- the two strategies --------------------------------------------------------

    def semantic_scores(self, query: str) -> np.ndarray:
        w = linear_kernel(self._word.transform([query]), self._word_m).ravel()
        c = linear_kernel(self._char.transform([query]), self._char_m).ravel()
        return (w + c) / 2

    def keyword_scores(self, query: str) -> tuple[np.ndarray, list[str | None]]:
        q_comp = compact(query)
        q_norm = normalise_code(query)
        q_tok = _tokens(query)
        scores = np.zeros(len(self._rows))
        exact: list[str | None] = [None] * len(self._rows)
        for i in range(len(self._rows)):
            if q_comp and q_comp == self._code_compact[i]:
                exact[i] = "code"
            elif q_norm and q_norm == self._name_norm[i]:
                exact[i] = "name"
            sub = 0.0
            if len(q_comp) >= 3:
                for target in (self._code_compact[i], self._name_compact[i]):
                    if q_comp in target:
                        sub = max(sub, 0.5 + 0.5 * len(q_comp) / len(target))
            overlap = len(q_tok & self._nc_tokens[i]) / len(q_tok) if q_tok else 0.0
            scores[i] = max(sub, overlap)
        return scores, exact

    # -- merge ---------------------------------------------------------------------------

    def score_all(self, query: str) -> list[ScoredProduct]:
        cfg = self.config
        sem = self.semantic_scores(query)
        kw, exact = self.keyword_scores(query)
        out = []
        for i, row in enumerate(self._rows):
            agreed = sem[i] >= cfg.agree_min_semantic and kw[i] >= cfg.agree_min_keyword
            raw = cfg.w_semantic * sem[i] + cfg.w_keyword * kw[i]
            if exact[i] == "code":
                raw += cfg.exact_code_bonus
            elif exact[i] == "name":
                raw += cfg.exact_name_bonus
            if agreed:
                raw += cfg.agreement_bonus
            out.append(
                ScoredProduct(
                    product=row,
                    raw=float(raw),
                    confidence=float(min(1.0, raw)),
                    semantic=float(sem[i]),
                    keyword=float(kw[i]),
                    exact=exact[i],
                    agreed=bool(agreed),
                )
            )
        out.sort(key=lambda s: (-s.raw, s.id))
        return out

    def rank(self, query: str) -> list[ScoredProduct]:
        """Ranked candidates above the noise floor (used by the eval)."""
        if not query or not query.strip():
            return []
        return [s for s in self.score_all(query) if s.raw >= self.config.min_score]

    def search(self, query: str, *, category: str | None = None) -> SearchResult:
        cfg = self.config
        ranked = self.rank(query)
        if category:
            ranked = [s for s in ranked if self.client.same_category(s.product["category"], category)]
        if not ranked:
            return SearchResult("no_results")
        top = ranked[0]
        runner_up = ranked[1].raw if len(ranked) > 1 else 0.0
        if top.confidence >= cfg.auto_select_threshold and top.raw - runner_up >= cfg.auto_select_margin:
            return SearchResult("selected", [top])
        return SearchResult("needs_clarification", ranked[: cfg.max_results])
