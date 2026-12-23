"""Agent 3 — ATS Resume Tailoring Agent (RAG citation-grounded + Claim Verification -> .docx & .pdf)."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.docs.resume_renderer import get_resume_meta_path, save_tailored_resumes
from app.llm.client import GeminiClient
from app.models import (
    CandidateProfile,
    GapAnalysisResult,
    JobStatus,
    TailoredBullet,
    TailoredExperience,
    TailoredResumeContent,
)
from app.rag.retriever import HybridRAGService
from app.storage.csv_store import CSVJobStore

logger = logging.getLogger(__name__)


def _extract_numbers(text: str) -> set[str]:
    """Extract percentages and numeric metrics for truthfulness claim verification."""
    return set(re.findall(r"(?<!\d)\d+(?:\.\d+)?%?\+?", text or ""))


def verify_resume_claims(content: TailoredResumeContent, base_profile: CandidateProfile) -> tuple[bool, List[str]]:
    """Deterministic claim check: flags invented numbers/metrics not present in the base resume."""
    source_blob = (
        f"{base_profile.raw_resume_text} {base_profile.summary} "
        + " ".join(" ".join(e.bullets) + f" {e.date_range}" for e in base_profile.experience)
    )
    source_nums = _extract_numbers(source_blob)

    warnings: List[str] = []
    # Check percentages/metrics inside tailored bullets & summary
    tailored_texts = [content.summary] + [b.text for exp in content.experience for b in exp.bullets]
    for txt in tailored_texts:
        for num in re.findall(r"(?<!\d)\d+(?:\.\d+)?%", txt):
            if num not in source_nums and num.rstrip("%") not in source_nums:
                warnings.append(f"Metric '{num}' not found verbatim in uploaded base resume — review manually.")

    return len(warnings) == 0, list(dict.fromkeys(warnings))


def _compute_ats_after(content: TailoredResumeContent, job_desc: str, base_skills: List[str]) -> int:
    from app.agents.agent2_gap import _extract_skills_from_text

    jd_skills = _extract_skills_from_text(job_desc)
    if not jd_skills:
        return 75
    tailored_blob = (
        f"{content.headline} {content.summary} "
        + " ".join(" ".join(vals) for vals in content.core_skills_grouped.values())
        + " "
        + " ".join(b.text for e in content.experience for b in e.bullets)
    ).lower()
    hits = sum(1 for s in jd_skills if s.lower() in tailored_blob)
    return int(min(97, max(45, round((hits / len(jd_skills)) * 88 + 9))))


def _polish_concise_line(text: str) -> str:
    """Gently tighten filler phrasing & stray punctuation without altering meaning or numbers."""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    clean = re.sub(r",\s+and,\s+", " and ", clean)
    clean = re.sub(r",\s+and\s+", " and ", clean)
    clean = re.sub(r"\s+,", ",", clean)
    clean = re.sub(r"\s{2,}", " ", clean)
    return clean.strip()


def _deterministic_tailor(
    job_row: Dict[str, str],
    profile: CandidateProfile,
    gap_md_text: str,
    citations: List[str],
) -> TailoredResumeContent:
    jd_low = (job_row.get("job_description") or "").lower()
    matched = [s for s in profile.skills if s.lower() in jd_low]
    other = [s for s in profile.skills if s not in matched]

    grouped: Dict[str, List[str]] = {}
    if matched:
        grouped["Role-Matched Skills"] = matched
    if other:
        grouped["Additional Core Stack"] = other[:10]

    headline = f"{job_row.get('profile_name', profile.headline)} | {', '.join(matched[:3])}" if matched else profile.headline
    base_summary = _polish_concise_line(profile.summary)
    summary = (
        base_summary
        if base_summary
        else f"Experienced professional targeting the {job_row.get('profile_name', '')} role at {job_row.get('company_name', '')}."
    )

    # Score bullets by overlap with JD keywords so highest-relevance bullets rise to top.
    # NEVER drop any experience entry or bullet — preserve the full real work history!
    jd_words = {w for w in re.findall(r"[a-zA-Z0-9+#]{3,}", jd_low)}
    tailored_exp: List[TailoredExperience] = []
    for exp in profile.experience:
        scored_bullets = sorted(
            exp.bullets,
            key=lambda b: sum(1 for w in jd_words if w in b.lower()),
            reverse=True,
        )
        tailored_exp.append(
            TailoredExperience(
                role=exp.role,
                company=exp.company,
                location=exp.location,
                date_range=exp.date_range,
                bullets=[
                    TailoredBullet(text=_polish_concise_line(b), source_chunk_ids=citations[:2])
                    for b in scored_bullets
                ],
            )
        )

    missing_raw = [x.strip() for x in (job_row.get("missing_skills") or "").split("|") if x.strip()]
    return TailoredResumeContent(
        job_id=job_row["job_id"],
        headline=headline[:110],
        summary=summary,
        core_skills_grouped=grouped,
        experience=tailored_exp,
        education=profile.education,
        certifications=profile.certifications,
        changes_made=[
            f"Aligned headline and summary directly to '{job_row.get('profile_name', '')}'.",
            f"Prioritized {len(matched)} JD-matched skills at the top of Core Technical Skills.",
            "Reordered experience bullets so the highest JD-relevance achievements appear first.",
            "Formatted in a clean single-column ATS-parseable DOCX & PDF layout.",
        ],
        honest_gaps_not_added=missing_raw,
        ats_score_before=int(job_row.get("ats_score_before") or 0),
        citations=citations,
    )


def tailor_single_job(
    *,
    job_row: Dict[str, str],
    profile: CandidateProfile,
    rag: HybridRAGService,
    llm: GeminiClient,
    csv_store: CSVJobStore,
    tailored_dir: Path,
) -> tuple[TailoredResumeContent, Path, Path]:
    gap_md_path = Path(job_row.get("gap_report_md_path") or "")
    gap_md_text = gap_md_path.read_text(encoding="utf-8") if gap_md_path.exists() else ""

    query = f"{job_row.get('profile_name', '')} {(job_row.get('job_description') or '')[:800]}"
    cand_chunks = rag.retrieve(
        query, collection="candidate_knowledge", top_k=10, where={"is_verified": True}, profile_id=profile.profile_id
    )
    citations = [c.chunk_id for c in cand_chunks]

    content: Optional[TailoredResumeContent] = None
    if llm.is_available:
        cand_context = "\n".join(f"[{c.chunk_id}] {c.text}" for c in cand_chunks) or profile.raw_resume_text[:8000]
        prompt = (
            "Tailor the candidate's existing resume text for maximum ATS match and recruiter readability.\n"
            "STRICT RULES:\n"
            "- Keep the resume clear, concise, and impact-focused with natural pagination (no hard page limit).\n"
            "- NEVER remove or drop any real employer, role, date range, location, education, or existing experience entry.\n"
            "- Modify and sharpen existing line wording based on the JD & gap report — preserve the candidate's full real experience.\n"
            "- NEVER fabricate employers, dates, degrees, certifications, metrics, percentages, or missing skills.\n"
            "- Only include skills and achievements genuinely supported by the VERIFIED CANDIDATE CHUNKS.\n"
            "- List any genuinely missing JD skills inside honest_gaps_not_added.\n"
            "- Attach exact chunk_id references inside source_chunk_ids for each tailored bullet.\n\n"
            f"JOB ID: {job_row['job_id']}\n"
            f"TARGET ROLE: {job_row.get('profile_name', '')}\n"
            f"COMPANY: {job_row.get('company_name', '')}\n\n"
            f"AGENT 2 GAP REPORT:\n{gap_md_text[:4500]}\n\n"
            f"VERIFIED CANDIDATE CHUNKS:\n{cand_context[:8500]}\n\n"
            f"BASE EXPERIENCE (PRESERVE ALL ENTRIES):\n{json.dumps([e.model_dump() for e in profile.experience])}\n"
            f"BASE EDUCATION (PRESERVE ALL):\n{json.dumps([e.model_dump() for e in profile.education])}\n"
        )
        content = llm.generate_structured(
            prompt,
            TailoredResumeContent,
            tier="pro",
            system_instruction=(
                "You are an honest, precision ATS resume engineer. Keep every claim strictly grounded in verified chunks."
            ),
            pii_values=[profile.full_name, profile.email, profile.phone],
        )
        if content is not None:
            content.job_id = job_row["job_id"]
            if not content.education:
                content.education = profile.education
            if not content.certifications:
                content.certifications = profile.certifications
            if not content.citations:
                content.citations = citations

    if content is None:
        content = _deterministic_tailor(job_row, profile, gap_md_text, citations)

    passed, warnings = verify_resume_claims(content, profile)
    content.integrity_check_passed = passed
    content.integrity_warnings = warnings
    content.ats_score_before = int(job_row.get("ats_score_before") or 0)
    content.ats_score_after = max(
        content.ats_score_before,
        _compute_ats_after(content, job_row.get("job_description") or "", profile.skills),
    )

    docx_path, pdf_path = save_tailored_resumes(
        profile,
        content,
        job_row.get("company_name", "company"),
        job_row.get("profile_name", "role"),
        tailored_dir,
        generate_docx=False,
    )

    # Save structured JSON sidecar hidden inside .meta/ so tailored_resumes/ contains only 1 clean PDF per job
    diff_json_path = get_resume_meta_path(pdf_path)
    diff_json_path.write_text(content.model_dump_json(indent=2), encoding="utf-8")

    # Update gap_history RAG chunk with ATS lift
    try:
        gap_stub = GapAnalysisResult(
            job_id=job_row["job_id"],
            profile_name=job_row.get("profile_name", ""),
            company_name=job_row.get("company_name", ""),
            ats_score_before=content.ats_score_before,
        )
        rag.index_gap_history(gap_stub, ats_after=content.ats_score_after, profile_id=profile.profile_id)
    except Exception:
        pass

    csv_store.update_job(
        job_row["job_id"],
        {
            "tailored_resume_docx_path": "",
            "tailored_resume_pdf_path": str(pdf_path),
            "ats_score_after": content.ats_score_after,
            "integrity_check_passed": passed,
            "status": JobStatus.RESUME_READY.value,
        },
    )
    return content, docx_path, pdf_path


def run_agent3_tailor_resumes(
    *,
    profile: CandidateProfile,
    csv_store: CSVJobStore,
    rag: HybridRAGService,
    llm: GeminiClient,
    tailored_dir: Path,
    job_ids: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def log(msg: str) -> None:
        logger.info("[Agent3] %s", msg)
        if log_cb:
            log_cb(msg)

    if job_ids:
        jobs = [r for r in csv_store.read_all() if r["job_id"] in set(job_ids)]
    else:
        jobs = csv_store.filter_by_status([JobStatus.ANALYZED.value])

    tailored_ids: List[str] = []
    for job in jobs:
        try:
            content, _, pdf_path = tailor_single_job(
                job_row=job,
                profile=profile,
                rag=rag,
                llm=llm,
                csv_store=csv_store,
                tailored_dir=tailored_dir,
            )
            tailored_ids.append(job["job_id"])
            log(
                f"Tailored resume for '{job.get('profile_name')}' @ {job.get('company_name')} "
                f"(ATS {content.ats_score_before} -> {content.ats_score_after}, "
                f"integrity: {'PASS' if content.integrity_check_passed else 'REVIEW'}) -> {pdf_path.name}"
            )
        except Exception as exc:
            logger.exception("Agent 3 failed for %s", job.get("job_id"))
            csv_store.update_job(job["job_id"], {"error_or_notes": f"Agent3 error: {exc}"})

    return {"tailored_count": len(tailored_ids), "tailored_job_ids": tailored_ids}
