"""Semantic section-based chunkers for resumes, job descriptions, Q&A memory, and gap history."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.models import CandidateProfile, GapAnalysisResult


@dataclass
class KnowledgeChunk:
    chunk_id: str
    collection: str
    text: str
    metadata: Dict[str, Any] = field(default_factory=dict)


def _content_hash(text: str) -> str:
    return hashlib.sha1((text or "").strip().encode("utf-8")).hexdigest()[:12]


def _make_chunk_id(prefix: str, text: str, idx: int) -> str:
    return f"{prefix}_{idx:03d}_{_content_hash(text)[:8]}"


def chunk_candidate_profile(profile: CandidateProfile, doc_id: str = "base_resume") -> List[KnowledgeChunk]:
    """Semantically chunk a parsed resume into verified, citable chunks."""
    chunks: List[KnowledgeChunk] = []
    idx = 0

    if profile.summary.strip():
        text = f"Summary: {profile.summary.strip()}"
        chunks.append(
            KnowledgeChunk(
                chunk_id=_make_chunk_id(f"cand_{doc_id}_sum", text, idx),
                collection="candidate_knowledge",
                text=text,
                metadata={
                    "doc_id": doc_id,
                    "doc_type": "resume",
                    "section": "summary",
                    "is_verified": True,
                    "content_hash": _content_hash(text),
                },
            )
        )
        idx += 1

    if profile.skills:
        skills_text = "Core Skills: " + ", ".join(profile.skills)
        chunks.append(
            KnowledgeChunk(
                chunk_id=_make_chunk_id(f"cand_{doc_id}_skl", skills_text, idx),
                collection="candidate_knowledge",
                text=skills_text,
                metadata={
                    "doc_id": doc_id,
                    "doc_type": "resume",
                    "section": "skills",
                    "is_verified": True,
                    "content_hash": _content_hash(skills_text),
                },
            )
        )
        idx += 1

    for exp in profile.experience:
        header = f"{exp.role} at {exp.company}"
        if exp.date_range:
            header += f" ({exp.date_range})"
        if exp.bullets:
            for bullet in exp.bullets:
                clean = bullet.strip()
                if not clean:
                    continue
                text = f"{header}: {clean}"
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=_make_chunk_id(f"cand_{doc_id}_exp", text, idx),
                        collection="candidate_knowledge",
                        text=text,
                        metadata={
                            "doc_id": doc_id,
                            "doc_type": "resume",
                            "section": "experience",
                            "company": exp.company,
                            "role": exp.role,
                            "date_range": exp.date_range,
                            "is_verified": True,
                            "content_hash": _content_hash(text),
                        },
                    )
                )
                idx += 1
        elif header.strip():
            chunks.append(
                KnowledgeChunk(
                    chunk_id=_make_chunk_id(f"cand_{doc_id}_exp", header, idx),
                    collection="candidate_knowledge",
                    text=header,
                    metadata={
                        "doc_id": doc_id,
                        "doc_type": "resume",
                        "section": "experience",
                        "company": exp.company,
                        "role": exp.role,
                        "date_range": exp.date_range,
                        "is_verified": True,
                        "content_hash": _content_hash(header),
                    },
                )
            )
            idx += 1

    for edu in profile.education:
        text = f"Education: {edu.degree} — {edu.institution} ({edu.date_range}) {edu.details}".strip()
        chunks.append(
            KnowledgeChunk(
                chunk_id=_make_chunk_id(f"cand_{doc_id}_edu", text, idx),
                collection="candidate_knowledge",
                text=text,
                metadata={
                    "doc_id": doc_id,
                    "doc_type": "resume",
                    "section": "education",
                    "is_verified": True,
                    "content_hash": _content_hash(text),
                },
            )
        )
        idx += 1

    for cert in profile.certifications:
        if cert.strip():
            text = f"Certification: {cert.strip()}"
            chunks.append(
                KnowledgeChunk(
                    chunk_id=_make_chunk_id(f"cand_{doc_id}_crt", text, idx),
                    collection="candidate_knowledge",
                    text=text,
                    metadata={
                        "doc_id": doc_id,
                        "doc_type": "resume",
                        "section": "certification",
                        "is_verified": True,
                        "content_hash": _content_hash(text),
                    },
                )
            )
            idx += 1

    # Fallback if structured extraction left few chunks — chunk raw resume text by paragraph/bullet
    if not chunks and profile.raw_resume_text.strip():
        chunks.extend(chunk_extra_document(profile.raw_resume_text, doc_id=doc_id, doc_type="resume"))

    return chunks


def chunk_extra_document(text: str, doc_id: str, doc_type: str = "project_note", filename: str = "") -> List[KnowledgeChunk]:
    """Chunk extra brag sheets, project writeups, or Markdown notes by heading/paragraph."""
    cleaned = (text or "").replace("\r\n", "\n").strip()
    if not cleaned:
        return []

    blocks = [b.strip() for b in re.split(r"\n{2,}", cleaned) if b.strip()]
    chunks: List[KnowledgeChunk] = []
    idx = 0
    for block in blocks:
        # Split oversized blocks (>900 chars) on sentence/line boundaries
        if len(block) > 900:
            lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
            buf = ""
            for ln in lines:
                if len(buf) + len(ln) + 1 > 800 and buf:
                    chunks.append(
                        KnowledgeChunk(
                            chunk_id=_make_chunk_id(f"doc_{doc_id}", buf, idx),
                            collection="candidate_knowledge",
                            text=buf,
                            metadata={
                                "doc_id": doc_id,
                                "doc_type": doc_type,
                                "filename": filename,
                                "section": "note",
                                "is_verified": True,
                                "content_hash": _content_hash(buf),
                            },
                        )
                    )
                    idx += 1
                    buf = ln
                else:
                    buf = f"{buf}\n{ln}".strip()
            if buf:
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=_make_chunk_id(f"doc_{doc_id}", buf, idx),
                        collection="candidate_knowledge",
                        text=buf,
                        metadata={
                            "doc_id": doc_id,
                            "doc_type": doc_type,
                            "filename": filename,
                            "section": "note",
                            "is_verified": True,
                            "content_hash": _content_hash(buf),
                        },
                    )
                )
                idx += 1
        else:
            chunks.append(
                KnowledgeChunk(
                    chunk_id=_make_chunk_id(f"doc_{doc_id}", block, idx),
                    collection="candidate_knowledge",
                    text=block,
                    metadata={
                        "doc_id": doc_id,
                        "doc_type": doc_type,
                        "filename": filename,
                        "section": "note",
                        "is_verified": True,
                        "content_hash": _content_hash(block),
                    },
                )
            )
            idx += 1
    return chunks


JD_SECTION_HEADERS = re.compile(
    r"^(responsibilities|what you(?:'|’)ll do|requirements|qualifications|must have|"
    r"nice to have|preferred|skills|about (?:the role|us|the company)|benefits|what we offer)\b",
    re.IGNORECASE,
)


def chunk_job_description(job_row: Dict[str, Any]) -> List[KnowledgeChunk]:
    """Chunk a discovered job description by semantic section."""
    job_id = str(job_row.get("job_id", "unknown"))
    desc = (job_row.get("job_description") or "").replace("\r\n", "\n").strip()
    if not desc:
        return []

    base_meta = {
        "job_id": job_id,
        "company_name": str(job_row.get("company_name", "")),
        "profile_name": str(job_row.get("profile_name", "")),
        "job_type": str(job_row.get("job_type", "Unknown")),
        "location": str(job_row.get("location", "")),
        "posted_at": str(job_row.get("posted_at", "")),
    }

    sections: List[tuple[str, str]] = []
    cur_section = "overview"
    cur_lines: List[str] = []

    for line in desc.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if JD_SECTION_HEADERS.match(stripped.rstrip(":")) and len(stripped) <= 60:
            if cur_lines:
                sections.append((cur_section, "\n".join(cur_lines)))
            cur_section = re.sub(r"[^a-z0-9]+", "_", stripped.lower()).strip("_")[:32] or "section"
            cur_lines = []
        else:
            cur_lines.append(stripped)
    if cur_lines:
        sections.append((cur_section, "\n".join(cur_lines)))

    chunks: List[KnowledgeChunk] = []
    for idx, (sec, body) in enumerate(sections):
        # Further slice very long JD sections cleanly
        pieces = [body[i : i + 1000] for i in range(0, len(body), 900)] if len(body) > 1100 else [body]
        for sub_i, piece in enumerate(pieces):
            meta = dict(base_meta)
            meta["section"] = sec
            meta["content_hash"] = _content_hash(piece)
            chunks.append(
                KnowledgeChunk(
                    chunk_id=_make_chunk_id(f"jd_{job_id}", piece, idx * 10 + sub_i),
                    collection="job_descriptions",
                    text=f"[{base_meta['profile_name']} @ {base_meta['company_name']} | {sec}] {piece}",
                    metadata=meta,
                )
            )
    return chunks


def chunk_qa_memory(
    question_label: str,
    answer_text: str,
    *,
    category: str = "general",
    portal_category: str = "any",
    qa_id: str = "",
) -> KnowledgeChunk:
    clean_q = (question_label or "").strip()
    clean_a = (answer_text or "").strip()
    text = f"Question: {clean_q}\nApproved Answer: {clean_a}"
    cid = qa_id or _make_chunk_id("qa", f"{clean_q}|{clean_a}", 0)
    return KnowledgeChunk(
        chunk_id=cid,
        collection="qa_memory",
        text=text,
        metadata={
            "qa_id": cid,
            "question_label": clean_q,
            "answer_text": clean_a,
            "question_category": category,
            "portal_category": portal_category,
            "approved_by_user": True,
            "content_hash": _content_hash(text),
        },
    )


def chunk_gap_history(gap: GapAnalysisResult, ats_after: int = 0) -> KnowledgeChunk:
    missing = ", ".join(item.skill_or_requirement for item in gap.missing_items)
    matched = ", ".join(gap.matched_strengths)
    text = (
        f"Job: {gap.profile_name} at {gap.company_name} | "
        f"Verdict: {gap.suitability_verdict} | "
        f"ATS Before: {gap.ats_score_before}, After: {ats_after} | "
        f"Matched: {matched} | Missing: {missing}"
    )
    cid = f"gap_{gap.job_id}"
    return KnowledgeChunk(
        chunk_id=cid,
        collection="gap_history",
        text=text,
        metadata={
            "job_id": gap.job_id,
            "profile_name": gap.profile_name,
            "company_name": gap.company_name,
            "missing_skills": missing,
            "ats_score_before": gap.ats_score_before,
            "ats_score_after": ats_after,
            "content_hash": _content_hash(text),
        },
    )
