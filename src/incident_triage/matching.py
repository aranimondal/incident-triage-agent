"""Explainable text similarity: normalised tokens, TF-IDF weights, cosine score.

Chosen over embeddings because the corpora are a handful of rows, every score can be
traced to the shared terms, and there is no model or vector store to run.
"""

from __future__ import annotations

import math
import re
from collections import Counter

_STOPWORDS = frozenset(
    "a an the is are was were be been it its of to in on at by for from and or if when even "
    "with after before that this their they them we our my have has had as than then also "
    "can could would should will do does did into out up over about".split()
)

# Collapse wording variants onto one canonical term. Keys are matched after lower-casing.
_CANONICAL = {
    "empty": "none",
    "nothing": "none",
    "no": "none",
    "zero": "none",
    "blank": "none",
    "twice": "duplicate",
    "double": "duplicate",
    "doubled": "duplicate",
    "duplicated": "duplicate",
    "duplicates": "duplicate",
    "repeat": "duplicate",
    "charged": "charge",
    "charges": "charge",
    "charging": "charge",
    "billed": "charge",
    "overcharged": "charge",
    "fails": "fail",
    "failing": "fail",
    "failed": "fail",
    "failure": "fail",
    "failures": "fail",
    "error": "fail",
    "errors": "fail",
    "broken": "fail",
    "crash": "fail",
    "crashing": "fail",
    "deployment": "deploy",
    "deployed": "deploy",
    "deploying": "deploy",
    "release": "deploy",
    "released": "deploy",
    "rollout": "deploy",
    "payments": "payment",
    "pay": "payment",
    "paid": "payment",
    "paying": "payment",
    "refunded": "refund",
    "refunds": "refund",
    "refunding": "refund",
    "timeout": "timeout",
    "timeouts": "timeout",
    "timed": "timeout",
    "shipping": "ship",
    "shipped": "ship",
    "shipment": "ship",
    "ships": "ship",
    "searching": "search",
    "searches": "search",
    "searched": "search",
    "indexing": "index",
    "indexed": "index",
    "reindex": "index",
    "reindexed": "index",
    "indexes": "index",
    "indices": "index",
    "processing": "process",
    "processed": "process",
    "listings": "listing",
    "products": "product",
    "orders": "order",
    "results": "result",
    "prices": "price",
    "pricing": "price",
    "settings": "setting",
    "customers": "customer",
    "emails": "email",
    "pages": "page",
    "recommendations": "recommendation",
}

# Words that describe *any* fault ("broken", "error", "problem") say nothing about which system
# is affected. Matching on them alone let an office-equipment report look like a shop incident.
_GENERIC = frozenset({"fail", "issue", "problem"})

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    out: list[str] = []
    for raw in _TOKEN.findall(text.lower()):
        tok = _CANONICAL.get(raw, raw)
        if tok in _STOPWORDS or tok in _GENERIC or len(tok) < 2:
            continue
        out.append(tok)
    return out


class TextIndex:
    """Tiny TF-IDF index over keyed documents."""

    def __init__(self, docs: dict[str, str]) -> None:
        self._tokens = {k: tokenize(v) for k, v in docs.items()}
        df: Counter[str] = Counter()
        for toks in self._tokens.values():
            df.update(set(toks))
        n = len(self._tokens)
        self._idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}
        self._vecs = {k: self._vector(toks) for k, toks in self._tokens.items()}

    def _vector(self, toks: list[str]) -> dict[str, float]:
        tf = Counter(t for t in toks if t in self._idf)
        vec = {t: (1 + math.log(c)) * self._idf[t] for t, c in tf.items()}
        norm = math.sqrt(sum(w * w for w in vec.values()))
        return {t: w / norm for t, w in vec.items()} if norm else {}

    def search(self, query: str) -> list[tuple[str, float, list[str]]]:
        """Return (key, score, shared_terms) sorted by score, best first. Score is in [0, 1]."""
        qvec = self._vector(tokenize(query))
        ranked = []
        for key, dvec in self._vecs.items():
            shared = sorted(set(qvec) & set(dvec))
            score = sum(qvec[t] * dvec[t] for t in shared)
            ranked.append((key, round(score, 4), shared))
        ranked.sort(key=lambda r: (-r[1], r[0]))
        return ranked
