"""Pluggable persistent vector store using ChromaDB with automatic local NumPy fallback."""

from __future__ import annotations

import json
import logging
import math
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.rag.chunker import KnowledgeChunk

logger = logging.getLogger(__name__)

COLLECTIONS = [
    "candidate_knowledge",
    "job_descriptions",
    "qa_memory",
    "gap_history",
]


def _cosine_sim(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _matches_where(meta: Dict[str, Any], where: Optional[Dict[str, Any]]) -> bool:
    """Evaluate simple equality and Chroma-style '$and' metadata filters."""
    if not where:
        return True
    if "$and" in where:
        return all(_matches_where(meta, clause) for clause in where["$and"])
    return all(meta.get(k) == v for k, v in where.items())


def _sanitize_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """ChromaDB metadata values must be str, int, float, or bool."""
    out: Dict[str, Any] = {}
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, (str, int, float, bool)):
            out[k] = v
        elif isinstance(v, (list, tuple)):
            out[k] = ", ".join(str(x) for x in v)
        else:
            out[k] = str(v)
    return out


class VectorStore:
    """Persistent vector store backed by ChromaDB, falling back to JSON+cosine if unavailable."""

    def __init__(self, persist_dir: Path) -> None:
        self.persist_dir = persist_dir
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.backend_name = "json-fallback"
        self._chroma_client: Any = None
        self._fallback_file = self.persist_dir / "fallback_vectors.json"
        self._fallback_data: Dict[str, Dict[str, Dict[str, Any]]] = {c: {} for c in COLLECTIONS}
        self._init_backend()

    def _init_backend(self) -> None:
        try:
            import chromadb

            self._chroma_client = chromadb.PersistentClient(path=str(self.persist_dir))
            self.backend_name = "chromadb"
            for name in COLLECTIONS:
                self._chroma_client.get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})
        except Exception as exc:
            logger.info("ChromaDB unavailable (%s); using persistent JSON cosine vector store.", exc)
            self._chroma_client = None
            self.backend_name = "json-fallback"
            self._load_fallback()

    def _load_fallback(self) -> None:
        if self._fallback_file.exists():
            try:
                raw = json.loads(self._fallback_file.read_text(encoding="utf-8"))
                for c in COLLECTIONS:
                    self._fallback_data[c] = raw.get(c, {})
            except Exception:
                self._fallback_data = {c: {} for c in COLLECTIONS}

    def _save_fallback(self) -> None:
        self._fallback_file.write_text(json.dumps(self._fallback_data), encoding="utf-8")

    def upsert(self, collection: str, chunks: List[KnowledgeChunk], embeddings: List[List[float]]) -> int:
        if not chunks:
            return 0
        with self._lock:
            if self._chroma_client is not None:
                col = self._chroma_client.get_or_create_collection(name=collection, metadata={"hnsw:space": "cosine"})
                # Check for embedding dimension mismatch (e.g., switched from local hash to Gemini embeddings)
                try:
                    existing = col.peek(limit=1)
                    existing_embs = existing.get("embeddings")
                    if existing_embs is not None and len(existing_embs) > 0:
                        if len(existing_embs[0]) != len(embeddings[0]):
                            logger.warning(
                                "Embedding dimension changed in '%s' (%d -> %d); recreating collection.",
                                collection,
                                len(existing_embs[0]),
                                len(embeddings[0]),
                            )
                            self._chroma_client.delete_collection(collection)
                            col = self._chroma_client.get_or_create_collection(
                                name=collection, metadata={"hnsw:space": "cosine"}
                            )
                except Exception:
                    pass

                col.upsert(
                    ids=[c.chunk_id for c in chunks],
                    documents=[c.text for c in chunks],
                    embeddings=embeddings,
                    metadatas=[_sanitize_meta(c.metadata) for c in chunks],
                )
                return len(chunks)

            bucket = self._fallback_data.setdefault(collection, {})
            for c, emb in zip(chunks, embeddings):
                bucket[c.chunk_id] = {
                    "chunk_id": c.chunk_id,
                    "text": c.text,
                    "metadata": _sanitize_meta(c.metadata),
                    "embedding": emb,
                }
            self._save_fallback()
            return len(chunks)

    def delete_where(self, collection: str, where: Dict[str, Any]) -> None:
        with self._lock:
            if self._chroma_client is not None:
                col = self._chroma_client.get_or_create_collection(name=collection)
                try:
                    col.delete(where=where)
                except Exception:
                    pass
                return

            bucket = self._fallback_data.get(collection, {})
            to_delete = [
                cid
                for cid, rec in bucket.items()
                if _matches_where(rec.get("metadata", {}), where)
            ]
            for cid in to_delete:
                bucket.pop(cid, None)
            self._save_fallback()

    def get_all(self, collection: str, where: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if self._chroma_client is not None:
                col = self._chroma_client.get_or_create_collection(name=collection)
                kwargs: Dict[str, Any] = {"include": ["documents", "metadatas"]}
                if where:
                    kwargs["where"] = where
                res = col.get(**kwargs)
                ids = res.get("ids") or []
                docs = res.get("documents") or []
                metas = res.get("metadatas") or []
                return [
                    {"chunk_id": cid, "text": doc or "", "metadata": meta or {}}
                    for cid, doc, meta in zip(ids, docs, metas)
                ]

            bucket = self._fallback_data.get(collection, {})
            out: List[Dict[str, Any]] = []
            for rec in bucket.values():
                meta = rec.get("metadata", {})
                if not _matches_where(meta, where):
                    continue
                out.append({"chunk_id": rec["chunk_id"], "text": rec["text"], "metadata": meta})
            return out

    def query_dense(
        self,
        collection: str,
        query_embedding: List[float],
        top_k: int = 15,
        where: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        with self._lock:
            if self._chroma_client is not None:
                col = self._chroma_client.get_or_create_collection(name=collection)
                count = col.count()
                if count == 0:
                    return []
                kwargs: Dict[str, Any] = {
                    "query_embeddings": [query_embedding],
                    "n_results": min(top_k, count),
                    "include": ["documents", "metadatas", "distances"],
                }
                if where:
                    kwargs["where"] = where
                try:
                    res = col.query(**kwargs)
                except Exception as exc:
                    logger.warning("Chroma dense query error in '%s': %s", collection, exc)
                    return []
                ids = (res.get("ids") or [[]])[0]
                docs = (res.get("documents") or [[]])[0]
                metas = (res.get("metadatas") or [[]])[0]
                dists = (res.get("distances") or [[]])[0]
                items: List[Dict[str, Any]] = []
                for cid, doc, meta, dist in zip(ids, docs, metas, dists):
                    sim = max(0.0, 1.0 - float(dist))
                    items.append({"chunk_id": cid, "text": doc or "", "metadata": meta or {}, "score": sim})
                return items

            bucket = self._fallback_data.get(collection, {})
            scored: List[Dict[str, Any]] = []
            for rec in bucket.values():
                meta = rec.get("metadata", {})
                if not _matches_where(meta, where):
                    continue
                sim = _cosine_sim(query_embedding, rec.get("embedding", []))
                scored.append({"chunk_id": rec["chunk_id"], "text": rec["text"], "metadata": meta, "score": sim})
            scored.sort(key=lambda x: x["score"], reverse=True)
            return scored[:top_k]

    def stats(self) -> Dict[str, Any]:
        counts: Dict[str, int] = {}
        with self._lock:
            for name in COLLECTIONS:
                if self._chroma_client is not None:
                    try:
                        col = self._chroma_client.get_or_create_collection(name=name)
                        counts[name] = int(col.count())
                    except Exception:
                        counts[name] = 0
                else:
                    counts[name] = len(self._fallback_data.get(name, {}))
        return {"backend": self.backend_name, "collections": counts, "total_chunks": sum(counts.values())}
