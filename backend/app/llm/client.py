"""Google Gemini LLM & Embedding client with PII masking, retries, and graceful fallback."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar

from pydantic import BaseModel

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{7,}\d)")


class PIIMasker:
    """Reversibly masks contact info before sending text to external LLM APIs."""

    def __init__(self) -> None:
        self.mapping: Dict[str, str] = {}

    def mask(self, text: str, known_values: Optional[List[str]] = None) -> str:
        if not text:
            return text
        masked = text
        idx = len(self.mapping) + 1

        if known_values:
            for val in known_values:
                val = (val or "").strip()
                if len(val) >= 3 and val in masked:
                    token = f"[PII_{idx}]"
                    self.mapping[token] = val
                    masked = masked.replace(val, token)
                    idx += 1

        def _replace_email(match: re.Match[str]) -> str:
            nonlocal idx
            raw = match.group(0)
            token = f"[EMAIL_{idx}]"
            self.mapping[token] = raw
            idx += 1
            return token

        def _replace_phone(match: re.Match[str]) -> str:
            nonlocal idx
            raw = match.group(0)
            digits = re.sub(r"\D", "", raw)
            if len(digits) < 9 or len(digits) > 15:
                return raw
            token = f"[PHONE_{idx}]"
            self.mapping[token] = raw
            idx += 1
            return token

        masked = EMAIL_RE.sub(_replace_email, masked)
        masked = PHONE_RE.sub(_replace_phone, masked)
        return masked

    def unmask(self, text: str) -> str:
        if not text:
            return text
        result = text
        for token, original in self.mapping.items():
            result = result.replace(token, original)
        return result


class GeminiClient:
    """Unified wrapper around Google GenAI SDK with Flash/Pro routing & embeddings."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self._client: Any = None
        self._embedding_cache: Dict[str, List[float]] = {}

    @property
    def is_available(self) -> bool:
        if not self.settings.has_gemini_key:
            return False
        try:
            import google.genai  # noqa: F401
            return True
        except Exception:
            return False

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.settings.gemini_api_key)
        return self._client

    def _pick_model(self, tier: str) -> str:
        return self.settings.gemini_pro_model if tier == "pro" else self.settings.gemini_flash_model

    def generate_text(
        self,
        prompt: str,
        *,
        tier: str = "flash",
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        mask_pii: Optional[bool] = None,
        pii_values: Optional[List[str]] = None,
        max_retries: int = 3,
    ) -> Optional[str]:
        """Generate text with Gemini. Returns None if no API key or unavailable."""
        if not self.is_available:
            return None

        use_mask = self.settings.pii_masking_enabled if mask_pii is None else mask_pii
        masker = PIIMasker()
        send_prompt = masker.mask(prompt, pii_values) if use_mask else prompt
        model = self._pick_model(tier)

        from google.genai import types

        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system_instruction,
        )

        for attempt in range(max_retries):
            try:
                client = self._get_client()
                resp = client.models.generate_content(
                    model=model,
                    contents=send_prompt,
                    config=config,
                )
                text = getattr(resp, "text", None) or ""
                return masker.unmask(text) if use_mask else text
            except Exception as exc:
                delay = 1.5 * (2**attempt)
                logger.warning("Gemini generate_text failed (%s, attempt %d/%d): %s", model, attempt + 1, max_retries, exc)
                if attempt < max_retries - 1:
                    time.sleep(delay)
        return None

    def generate_structured(
        self,
        prompt: str,
        response_model: Type[T],
        *,
        tier: str = "flash",
        system_instruction: Optional[str] = None,
        temperature: float = 0.15,
        mask_pii: Optional[bool] = None,
        pii_values: Optional[List[str]] = None,
        max_retries: int = 3,
    ) -> Optional[T]:
        """Generate validated Pydantic structured output via Gemini JSON mode."""
        if not self.is_available:
            return None

        use_mask = self.settings.pii_masking_enabled if mask_pii is None else mask_pii
        masker = PIIMasker()
        send_prompt = masker.mask(prompt, pii_values) if use_mask else prompt
        model = self._pick_model(tier)

        from google.genai import types

        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_model,
        )

        for attempt in range(max_retries):
            try:
                client = self._get_client()
                resp = client.models.generate_content(
                    model=model,
                    contents=send_prompt,
                    config=config,
                )
                raw = getattr(resp, "text", None) or ""
                if use_mask:
                    raw = masker.unmask(raw)
                parsed = json.loads(raw)
                return response_model.model_validate(parsed)
            except Exception as exc:
                delay = 1.5 * (2**attempt)
                logger.warning(
                    "Gemini generate_structured failed (%s, %s, attempt %d/%d): %s",
                    model,
                    response_model.__name__,
                    attempt + 1,
                    max_retries,
                    exc,
                )
                if attempt < max_retries - 1:
                    time.sleep(delay)
        return None

    def embed_texts(self, texts: List[str], *, dimension: int = 384) -> Tuple[List[List[float]], str]:
        """Return embeddings using Gemini embedding API, with deterministic local hash fallback."""
        if not texts:
            return [], "none"

        if self.is_available:
            results: List[List[float]] = []
            missing_indices: List[int] = []
            missing_texts: List[str] = []

            for i, text in enumerate(texts):
                key = hashlib.sha256(f"{self.settings.gemini_embedding_model}:{text}".encode("utf-8")).hexdigest()
                cached = self._embedding_cache.get(key)
                if cached is not None:
                    results.append(cached)
                else:
                    results.append([])
                    missing_indices.append(i)
                    missing_texts.append(text[:8000])

            if missing_texts:
                try:
                    client = self._get_client()
                    resp = client.models.embed_content(
                        model=self.settings.gemini_embedding_model,
                        contents=missing_texts,
                    )
                    embeddings = getattr(resp, "embeddings", None) or []
                    if len(embeddings) == len(missing_texts):
                        for idx, emb in zip(missing_indices, embeddings):
                            vec = list(emb.values)
                            key = hashlib.sha256(
                                f"{self.settings.gemini_embedding_model}:{texts[idx]}".encode("utf-8")
                            ).hexdigest()
                            self._embedding_cache[key] = vec
                            results[idx] = vec
                        return results, self.settings.gemini_embedding_model
                except Exception as exc:
                    logger.warning("Gemini embed_texts failed, falling back to local hashing embeddings: %s", exc)

        # Deterministic offline fallback (feature hashing vector)
        return [local_hash_embedding(t, dim=dimension) for t in texts], "local-hash-v1"


def local_hash_embedding(text: str, dim: int = 384) -> List[float]:
    """Lightweight L2-normalized bag-of-tokens + bigram hash vector for offline RAG."""
    import math

    vec = [0.0] * dim
    tokens = re.findall(r"[a-zA-Z0-9+#._-]+", (text or "").lower())
    if not tokens:
        return vec
    features = list(tokens) + [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.md5(feat.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[bucket] += sign
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec
