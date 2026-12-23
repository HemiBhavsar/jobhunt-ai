"""BM25 sparse keyword index for exact technical skill & acronym matching."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List

TOKEN_RE = re.compile(r"[a-zA-Z0-9+#._/-]+")


def tokenize(text: str) -> List[str]:
    return [t.lower().strip(".,;:/()") for t in TOKEN_RE.findall(text or "") if len(t) >= 2]


def search_bm25(query: str, documents: List[Dict[str, Any]], top_k: int = 15) -> List[Dict[str, Any]]:
    """Run BM25 over a list of chunk dicts ({chunk_id, text, metadata})."""
    if not documents or not query.strip():
        return []

    q_tokens = tokenize(query)
    if not q_tokens:
        return []

    corpus_tokens = [tokenize(d.get("text", "")) for d in documents]

    try:
        from rank_bm25 import BM25Okapi

        bm25 = BM25Okapi(corpus_tokens)
        scores = bm25.get_scores(q_tokens)
        ranked = [
            {**doc, "score": float(score)}
            for doc, score in zip(documents, scores)
            if float(score) > 0.0
        ]
    except Exception:
        # Pure-Python Okapi BM25 fallback
        n_docs = len(corpus_tokens)
        avgdl = sum(len(t) for t in corpus_tokens) / max(n_docs, 1)
        df: Counter[str] = Counter()
        for toks in corpus_tokens:
            for tok in set(toks):
                df[tok] += 1
        k1, b = 1.5, 0.75
        ranked = []
        for doc, toks in zip(documents, corpus_tokens):
            tf = Counter(toks)
            dl = len(toks)
            score = 0.0
            for qt in q_tokens:
                if qt not in tf:
                    continue
                idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
                denom = tf[qt] + k1 * (1.0 - b + b * (dl / max(avgdl, 1.0)))
                score += idf * (tf[qt] * (k1 + 1.0)) / max(denom, 1e-6)
            if score > 0.0:
                ranked.append({**doc, "score": score})

    ranked.sort(key=lambda x: x["score"], reverse=True)
    return ranked[:top_k]
