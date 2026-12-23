"""Hybrid RAG service combining dense vectors, BM25, RRF fusion, and strict profile_id isolation."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from app.llm.client import GeminiClient
from app.models import CandidateProfile, GapAnalysisResult, RetrievedChunk
from app.rag.bm25_index import search_bm25
from app.rag.chunker import (
    KnowledgeChunk,
    chunk_candidate_profile,
    chunk_extra_document,
    chunk_gap_history,
    chunk_job_description,
    chunk_qa_memory,
)
from app.rag.store import COLLECTIONS, VectorStore

logger = logging.getLogger(__name__)


def _merge_where(profile_id: Optional[str], extra: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Build a Chroma-compatible where clause combining profile_id with extra filters."""
    clauses: List[Dict[str, Any]] = []
    if profile_id:
        clauses.append({"profile_id": profile_id})
    if extra:
        for k, v in extra.items():
            clauses.append({k: v})
    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


class HybridRAGService:
    """High-level interface used by all 5 agents for profile-scoped indexing and grounded retrieval."""

    def __init__(self, store: VectorStore, llm: GeminiClient) -> None:
        self.store = store
        self.llm = llm
        self.last_embedding_model = "none"

    def _index_chunks(self, collection: str, chunks: List[KnowledgeChunk], profile_id: str = "default") -> int:
        if not chunks:
            return 0
        for c in chunks:
            c.metadata["profile_id"] = profile_id
            # Namespace chunk IDs with profile_id so two profiles never overwrite each other
            if not c.chunk_id.startswith(f"{profile_id}__"):
                c.chunk_id = f"{profile_id}__{c.chunk_id}"
        texts = [c.text for c in chunks]
        embeddings, model_name = self.llm.embed_texts(texts)
        self.last_embedding_model = model_name
        return self.store.upsert(collection, chunks, embeddings)

    def delete_profile_vectors(self, profile_id: str) -> None:
        for col in COLLECTIONS:
            self.store.delete_where(col, {"profile_id": profile_id})

    def index_candidate_profile(
        self, profile: CandidateProfile, doc_id: str = "base_resume", profile_id: Optional[str] = None
    ) -> int:
        pid = profile_id or profile.profile_id or "default"
        self.store.delete_where("candidate_knowledge", _merge_where(pid, {"doc_id": doc_id}) or {})
        chunks = chunk_candidate_profile(profile, doc_id=doc_id)
        return self._index_chunks("candidate_knowledge", chunks, profile_id=pid)

    def index_extra_document(
        self,
        text: str,
        doc_id: str,
        doc_type: str = "project_note",
        filename: str = "",
        profile_id: str = "default",
    ) -> int:
        self.store.delete_where("candidate_knowledge", _merge_where(profile_id, {"doc_id": doc_id}) or {})
        chunks = chunk_extra_document(text, doc_id=doc_id, doc_type=doc_type, filename=filename)
        return self._index_chunks("candidate_knowledge", chunks, profile_id=profile_id)

    def index_job(self, job_row: Dict[str, Any], profile_id: str = "default") -> int:
        job_id = str(job_row.get("job_id", ""))
        if not job_id:
            return 0
        self.store.delete_where("job_descriptions", _merge_where(profile_id, {"job_id": job_id}) or {})
        chunks = chunk_job_description(job_row)
        return self._index_chunks("job_descriptions", chunks, profile_id=profile_id)

    def index_gap_history(self, gap: GapAnalysisResult, ats_after: int = 0, profile_id: str = "default") -> int:
        chunk = chunk_gap_history(gap, ats_after=ats_after)
        return self._index_chunks("gap_history", [chunk], profile_id=profile_id)

    def index_approved_qa(
        self,
        question_label: str,
        answer_text: str,
        *,
        category: str = "general",
        portal_category: str = "any",
        profile_id: str = "default",
    ) -> Optional[str]:
        if not (question_label.strip() and answer_text.strip()):
            return None
        chunk = chunk_qa_memory(
            question_label,
            answer_text,
            category=category,
            portal_category=portal_category,
        )
        self._index_chunks("qa_memory", [chunk], profile_id=profile_id)
        return chunk.chunk_id

    def retrieve(
        self,
        query: str,
        *,
        collection: str = "candidate_knowledge",
        top_k: int = 6,
        where: Optional[Dict[str, Any]] = None,
        profile_id: Optional[str] = None,
        rrf_k: int = 60,
    ) -> List[RetrievedChunk]:
        """Hybrid dense + BM25 search fused with RRF, optionally scoped to profile_id."""
        if not query.strip():
            return []

        merged_where = _merge_where(profile_id, where)
        docs = self.store.get_all(collection, where=merged_where)
        if not docs:
            return []

        q_embs, model_name = self.llm.embed_texts([query])
        self.last_embedding_model = model_name
        dense_hits = self.store.query_dense(collection, q_embs[0], top_k=max(top_k * 3, 15), where=merged_where)
        bm25_hits = search_bm25(query, docs, top_k=max(top_k * 3, 15))

        fused: Dict[str, Dict[str, Any]] = {}
        for rank, hit in enumerate(dense_hits, start=1):
            cid = hit["chunk_id"]
            entry = fused.setdefault(
                cid,
                {
                    "chunk_id": cid,
                    "text": hit["text"],
                    "metadata": hit["metadata"],
                    "score": 0.0,
                    "dense_score": 0.0,
                    "bm25_score": 0.0,
                },
            )
            entry["dense_score"] = float(hit.get("score", 0.0))
            entry["score"] += 1.0 / (rrf_k + rank)

        for rank, hit in enumerate(bm25_hits, start=1):
            cid = hit["chunk_id"]
            entry = fused.setdefault(
                cid,
                {
                    "chunk_id": cid,
                    "text": hit["text"],
                    "metadata": hit["metadata"],
                    "score": 0.0,
                    "dense_score": 0.0,
                    "bm25_score": 0.0,
                },
            )
            entry["bm25_score"] = float(hit.get("score", 0.0))
            entry["score"] += 1.0 / (rrf_k + rank)

        ranked = sorted(fused.values(), key=lambda x: x["score"], reverse=True)[:top_k]
        return [
            RetrievedChunk(
                chunk_id=r["chunk_id"],
                collection=collection,
                text=r["text"],
                metadata=r["metadata"],
                score=round(float(r["score"]), 5),
                dense_score=round(float(r["dense_score"]), 4),
                bm25_score=round(float(r["bm25_score"]), 4),
            )
            for r in ranked
        ]

    def get_recurring_gaps(self, top_n: int = 8, profile_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Aggregate most frequent missing skills for the specified profile."""
        from collections import Counter

        docs = self.store.get_all("gap_history", where=_merge_where(profile_id))
        counter: Counter[str] = Counter()
        for doc in docs:
            raw = str(doc.get("metadata", {}).get("missing_skills", ""))
            for skill in raw.split(","):
                clean = skill.strip()
                if clean:
                    counter[clean] += 1
        return [{"skill": s, "count": c} for s, c in counter.most_common(top_n)]

    def get_stats(self, profile_id: Optional[str] = None) -> Dict[str, Any]:
        if not profile_id:
            stats = self.store.stats()
        else:
            counts = {
                name: len(self.store.get_all(name, where={"profile_id": profile_id}))
                for name in COLLECTIONS
            }
            stats = {
                "backend": self.store.backend_name,
                "collections": counts,
                "total_chunks": sum(counts.values()),
            }
        stats["embedding_model"] = self.last_embedding_model if self.last_embedding_model != "none" else (
            self.llm.settings.gemini_embedding_model if self.llm.is_available else "local-hash-v1"
        )
        return stats
