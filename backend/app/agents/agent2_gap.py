"""Agent 2 — Gap Analysis Agent (Hybrid RAG -> per-job .md & .docx gap reports + gap_history)."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.agents.resume_parser import COMMON_SKILLS
from app.docs.gap_renderer import save_gap_reports
from app.llm.client import GeminiClient
from app.models import CandidateProfile, GapAnalysisResult, GapItem, JobStatus
from app.rag.retriever import HybridRAGService
from app.storage.csv_store import CSVJobStore

logger = logging.getLogger(__name__)


def _extract_skills_from_text(text: str) -> List[str]:
    low = (text or "").lower()
    found: List[str] = []
    for skill in COMMON_SKILLS:
        pat = r"\b" + re.escape(skill.lower()) + r"\b" if len(skill) <= 3 else re.escape(skill.lower())
        if re.search(pat, low):
            found.append(skill)
    return list(dict.fromkeys(found))


def _deterministic_gap_analysis(
    job_row: Dict[str, str],
    profile: CandidateProfile,
    citations: List[str],
) -> GapAnalysisResult:
    desc = job_row.get("job_description") or ""
    jd_skills = _extract_skills_from_text(desc)
    resume_blob = f"{' '.join(profile.skills)} {profile.summary} {profile.raw_resume_text}".lower()

    matched: List[str] = []
    missing_items: List[GapItem] = []

    nice_idx = desc.lower().find("nice to have")
    nice_section = desc.lower()[nice_idx:] if nice_idx >= 0 else ""

    for skill in jd_skills:
        pat = r"\b" + re.escape(skill.lower()) + r"\b" if len(skill) <= 3 else re.escape(skill.lower())
        if re.search(pat, resume_blob):
            matched.append(skill)
        else:
            prio = "Nice-to-have" if nice_section and skill.lower() in nice_section else "Required"
            missing_items.append(
                GapItem(
                    skill_or_requirement=skill,
                    priority=prio,
                    note="Mentioned in job description but not explicitly present in uploaded resume. Do not fabricate; highlight adjacent experience if applicable.",
                )
            )

    # Identify candidate skills not referenced in this JD (trim/de-emphasize candidates)
    jd_low = desc.lower()
    removable = [
        f"De-emphasize '{s}' (not requested in this JD)"
        for s in profile.skills
        if s.lower() not in jd_low and len(s) >= 3
    ][:8]

    total_jd = max(len(jd_skills), 1)
    ats_before = int(min(95, max(25, round((len(matched) / total_jd) * 85 + 10))))

    required_gaps = sum(1 for m in missing_items if m.priority == "Required")
    if ats_before >= 72 and required_gaps <= 1:
        verdict = "Strong Match"
    elif ats_before >= 50:
        verdict = "Good Match"
    else:
        verdict = "Moderate Match — Review Gaps"

    blockers: List[str] = []
    if "security clearance" in jd_low or "sc cleared" in jd_low or "dv cleared" in jd_low:
        blockers.append("Role references UK security clearance requirements — verify eligibility before applying.")

    return GapAnalysisResult(
        job_id=job_row["job_id"],
        profile_name=job_row.get("profile_name", ""),
        company_name=job_row.get("company_name", ""),
        ats_score_before=ats_before,
        matched_strengths=matched,
        missing_items=missing_items,
        removable_or_trim_items=removable,
        summary_recommendation=(
            f"Tailor summary specifically for '{job_row.get('profile_name', '')}', leading with "
            f"{', '.join(matched[:5]) if matched else 'your strongest core engineering stack'}."
        ),
        skills_order_recommendation=matched + [s for s in profile.skills if s not in matched][:6],
        experience_recommendations=[
            f"Prioritize bullets demonstrating {', '.join(matched[:4])}." if matched else "Lead with quantified impact bullets.",
            "Trim tangential tooling mentions not relevant to this role to improve recruiter scan speed.",
            "Mirror exact job-description phrasing for skills you genuinely possess.",
        ],
        blocker_warnings=blockers,
        suitability_verdict=verdict,
        citations=citations,
    )


def analyze_single_job(
    *,
    job_row: Dict[str, str],
    profile: CandidateProfile,
    rag: HybridRAGService,
    llm: GeminiClient,
    csv_store: CSVJobStore,
    gap_reports_dir: Path,
) -> GapAnalysisResult:
    """Analyze a single job against candidate knowledge via Hybrid RAG and save .md & .docx reports."""
    query = f"{job_row.get('profile_name', '')} {(job_row.get('job_description') or '')[:800]}"
    cand_chunks = rag.retrieve(
        query, collection="candidate_knowledge", top_k=8, where={"is_verified": True}, profile_id=profile.profile_id
    )
    jd_chunks = rag.retrieve(
        query, collection="job_descriptions", top_k=4, where={"job_id": job_row["job_id"]}, profile_id=profile.profile_id
    )
    citations = [c.chunk_id for c in cand_chunks]

    gap: Optional[GapAnalysisResult] = None
    if llm.is_available:
        cand_context = "\n".join(f"[{c.chunk_id}] {c.text}" for c in cand_chunks) or profile.raw_resume_text[:8000]
        jd_context = "\n".join(c.text for c in jd_chunks) or job_row.get("job_description", "")
        prompt = (
            "Compare the VERIFIED CANDIDATE RESUME CHUNKS against the TARGET JOB DESCRIPTION.\n"
            "Identify:\n"
            "1. matched_strengths (skills/experience clearly supported by the chunks)\n"
            "2. missing_items (Required vs Nice-to-have gaps absent or weak in the resume)\n"
            "3. removable_or_trim_items (existing resume items/skills not needed for this role that can be shortened or removed)\n"
            "4. summary_recommendation, skills_order_recommendation, experience_recommendations for Agent 3\n"
            "5. blocker_warnings (e.g. security clearance, mandatory license, visa constraints)\n"
            "6. ats_score_before (0-100 honest baseline keyword & requirement match)\n"
            "Include the exact chunk_ids you relied on in citations. Be honest and never invent skills.\n\n"
            f"JOB ID: {job_row['job_id']}\n"
            f"ROLE: {job_row.get('profile_name', '')}\n"
            f"COMPANY: {job_row.get('company_name', '')}\n"
            f"JOB TYPE: {job_row.get('job_type', '')}\n\n"
            f"JOB DESCRIPTION:\n{jd_context[:7000]}\n\n"
            f"VERIFIED CANDIDATE CHUNKS:\n{cand_context[:8000]}"
        )
        gap = llm.generate_structured(
            prompt,
            GapAnalysisResult,
            tier="pro",
            system_instruction="You are an expert UK technical recruiter and ATS optimization analyst.",
            pii_values=[profile.full_name, profile.email, profile.phone],
        )
        if gap is not None:
            gap.job_id = job_row["job_id"]
            gap.profile_name = job_row.get("profile_name", "")
            gap.company_name = job_row.get("company_name", "")
            if not gap.citations:
                gap.citations = citations

    if gap is None:
        gap = _deterministic_gap_analysis(job_row, profile, citations)

    md_path, docx_path = save_gap_reports(gap, gap_reports_dir)
    rag.index_gap_history(gap, ats_after=0, profile_id=profile.profile_id)

    csv_store.update_job(
        job_row["job_id"],
        {
            "gap_report_md_path": str(md_path),
            "gap_report_docx_path": str(docx_path),
            "missing_skills": [m.skill_or_requirement for m in gap.missing_items],
            "removable_items": gap.removable_or_trim_items,
            "ats_score_before": gap.ats_score_before,
            "status": JobStatus.ANALYZED.value,
        },
    )
    return gap


def run_agent2_gap_analysis(
    *,
    profile: CandidateProfile,
    csv_store: CSVJobStore,
    rag: HybridRAGService,
    llm: GeminiClient,
    gap_reports_dir: Path,
    job_ids: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def log(msg: str) -> None:
        logger.info("[Agent2] %s", msg)
        if log_cb:
            log_cb(msg)

    if job_ids:
        jobs = [r for r in csv_store.read_all() if r["job_id"] in set(job_ids)]
    else:
        jobs = csv_store.filter_by_status([JobStatus.DISCOVERED.value])

    analyzed_ids: List[str] = []
    for job in jobs:
        try:
            gap = analyze_single_job(
                job_row=job,
                profile=profile,
                rag=rag,
                llm=llm,
                csv_store=csv_store,
                gap_reports_dir=gap_reports_dir,
            )
            analyzed_ids.append(job["job_id"])
            log(f"Analyzed '{job.get('profile_name')}' @ {job.get('company_name')} — ATS before: {gap.ats_score_before}/100 ({len(gap.missing_items)} gaps)")
        except Exception as exc:
            logger.exception("Agent 2 failed for %s", job.get("job_id"))
            csv_store.update_job(job["job_id"], {"error_or_notes": f"Agent2 error: {exc}"})

    return {"analyzed_count": len(analyzed_ids), "analyzed_job_ids": analyzed_ids}
