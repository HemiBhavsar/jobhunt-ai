"""Agent 4 — Form Detection, Prefill & Cover Note Draft Agent (NO submission; prepares HITL gate)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.agents.sources.job_normalizer import classify_portal
from app.config import Settings
from app.llm.client import GeminiClient
from app.models import CandidateProfile, JobStatus, PortalCategory, PrefillField, PrefillPackage
from app.rag.retriever import HybridRAGService
from app.storage.csv_store import CSVJobStore

logger = logging.getLogger(__name__)


def _draft_cover_letter(
    job_row: Dict[str, str],
    profile: CandidateProfile,
    rag: HybridRAGService,
    llm: GeminiClient,
) -> tuple[str, List[str]]:
    query = f"cover letter motivation {job_row.get('profile_name', '')} {job_row.get('company_name', '')}"
    cand_chunks = rag.retrieve(
        query, collection="candidate_knowledge", top_k=4, where={"is_verified": True}, profile_id=profile.profile_id
    )
    qa_chunks = rag.retrieve(query, collection="qa_memory", top_k=3, profile_id=profile.profile_id)
    citations = [c.chunk_id for c in cand_chunks] + [c.chunk_id for c in qa_chunks]

    if llm.is_available:
        cand_txt = "\n".join(f"[{c.chunk_id}] {c.text}" for c in cand_chunks) or profile.summary
        qa_txt = "\n".join(c.text for c in qa_chunks)
        prompt = (
            f"Write a concise, genuine, recruiter-ready cover note (120-180 words) for:\n"
            f"Role: {job_row.get('profile_name', '')}\n"
            f"Company: {job_row.get('company_name', '')}\n"
            f"Job Type: {job_row.get('job_type', '')}\n"
            f"Key JD Excerpt: {(job_row.get('job_description') or '')[:1200]}\n\n"
            f"Verified Candidate Highlights:\n{cand_txt}\n\n"
            f"Approved Past Q&A Style:\n{qa_txt}\n\n"
            "Rules: Plain text only, UK English, no placeholder brackets, never invent skills or metrics."
        )
        text = llm.generate_text(
            prompt,
            tier="flash",
            system_instruction="You write crisp, natural, honest UK tech job cover notes.",
            pii_values=[profile.full_name, profile.email, profile.phone],
        )
        if text and text.strip():
            return text.strip(), citations

    matched = (job_row.get("matched_skills") or "").replace(" | ", ", ")
    skills_phrase = matched if matched else ", ".join(profile.skills[:5])
    fallback = (
        f"Dear Hiring Team at {job_row.get('company_name', 'your company')},\n\n"
        f"I am excited to apply for the {job_row.get('profile_name', '')} role "
        f"({job_row.get('job_type', 'UK opportunity')}). With {profile.years_experience or '4+' } years of "
        f"hands-on experience spanning {skills_phrase}, I focus on delivering reliable, production-ready "
        f"data and AI systems that directly support business outcomes.\n\n"
        f"Please find my tailored CV attached. I would welcome the chance to discuss how my background "
        f"fits your team's goals.\n\n"
        f"Kind regards,\n{profile.full_name or 'Applicant'}"
    )
    return fallback, citations


def _try_playwright_preview(
    url: str,
    portal_category: str,
    screenshot_path: Path,
    settings: Settings,
) -> tuple[str, List[str]]:
    """Optionally inspect public ATS form (read-only, NO submit) and capture preview screenshot."""
    if not settings.playwright_enabled:
        return "", []
    if portal_category not in {PortalCategory.GREENHOUSE.value, PortalCategory.LEVER.value, PortalCategory.ASHBY.value}:
        return "", []
    if "sample" in (url or "").lower():
        return "", ["Sample demo URL — Playwright live inspection skipped (prefill preview ready in UI)."]
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=settings.playwright_headless_preview)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
            content_low = page.content().lower()
            warnings: List[str] = []
            if any(k in content_low for k in ["captcha", "recaptcha", "hcaptcha", "turnstile", "verify you are human"]):
                warnings.append("CAPTCHA / anti-bot verification detected on portal — complete manually during Agent 5.")
            page.screenshot(path=str(screenshot_path), full_page=True)
            browser.close()
            return str(screenshot_path), warnings
    except Exception as exc:
        logger.info("Playwright preview skipped for %s: %s", url, exc)
        return "", [f"Live portal screenshot skipped ({type(exc).__name__}). Prefill fields prepared for UI review."]


def prepare_single_prefill(
    *,
    job_row: Dict[str, str],
    profile: CandidateProfile,
    settings: Settings,
    rag: HybridRAGService,
    llm: GeminiClient,
    csv_store: CSVJobStore,
    prefills_dir: Path,
) -> PrefillPackage:
    job_id = job_row["job_id"]
    portal_category = job_row.get("portal_category") or classify_portal(
        job_row.get("apply_url", ""), job_row.get("apply_portal", "")
    )
    cover_letter, qa_citations = _draft_cover_letter(job_row, profile, rag, llm)

    # Check qa_memory for any previously approved answers (scoped strictly to THIS profile!)
    rtw_hits = rag.retrieve("right to work UK", collection="qa_memory", top_k=1, profile_id=profile.profile_id)
    rtw_value = profile.right_to_work_uk or (
        rtw_hits[0].metadata.get("answer_text", "") if rtw_hits else ""
    )

    spons_hits = rag.retrieve("visa sponsorship required", collection="qa_memory", top_k=1, profile_id=profile.profile_id)
    spons_value = profile.visa_sponsorship_needed or (
        spons_hits[0].metadata.get("answer_text", "") if spons_hits else ""
    )

    notice_hits = rag.retrieve("notice period availability", collection="qa_memory", top_k=1, profile_id=profile.profile_id)
    notice_value = profile.notice_period or (
        notice_hits[0].metadata.get("answer_text", "") if notice_hits else ""
    )

    salary_hits = rag.retrieve("salary expectation", collection="qa_memory", top_k=1, profile_id=profile.profile_id)
    salary_value = profile.salary_expectation or (
        salary_hits[0].metadata.get("answer_text", "") if salary_hits else ""
    )

    first_name, *rest = (profile.full_name or "").split(" ")
    last_name = " ".join(rest)

    fields: List[PrefillField] = [
        PrefillField(
            field_key="first_name",
            label="First Name",
            value=first_name,
            required=True,
            status="prefilled" if first_name else "needs_user_input",
            source="profile" if first_name else "empty",
        ),
        PrefillField(
            field_key="last_name",
            label="Last Name",
            value=last_name,
            required=True,
            status="prefilled" if last_name else "needs_user_input",
            source="profile" if last_name else "empty",
        ),
        PrefillField(
            field_key="email",
            label="Email Address",
            value=profile.email,
            field_type="email",
            required=True,
            status="prefilled" if profile.email else "needs_user_input",
            source="profile" if profile.email else "empty",
        ),
        PrefillField(
            field_key="phone",
            label="Phone Number",
            value=profile.phone,
            field_type="tel",
            required=True,
            status="prefilled" if profile.phone else "needs_user_input",
            source="profile" if profile.phone else "empty",
        ),
        PrefillField(
            field_key="location",
            label="Current Location",
            value=profile.location,
            required=False,
            status="prefilled" if profile.location else "needs_user_input",
            source="profile",
        ),
        PrefillField(
            field_key="linkedin_url",
            label="LinkedIn Profile URL",
            value=profile.linkedin_url,
            field_type="url",
            required=False,
            status="prefilled" if profile.linkedin_url else "needs_user_input",
            source="profile" if profile.linkedin_url else "empty",
        ),
        PrefillField(
            field_key="github_portfolio",
            label="GitHub / Portfolio URL",
            value=profile.github_url or profile.portfolio_url,
            field_type="url",
            required=False,
            status="prefilled" if (profile.github_url or profile.portfolio_url) else "drafted",
            source="profile",
        ),
        PrefillField(
            field_key="resume_attachment",
            label="Tailored Resume (Agent 3 PDF)",
            value=job_row.get("tailored_resume_pdf_path", ""),
            field_type="file",
            required=True,
            status="prefilled" if job_row.get("tailored_resume_pdf_path") else "needs_user_input",
            source="resume",
        ),
        PrefillField(
            field_key="right_to_work_uk",
            label="Do you have the right to work in the UK?",
            value=rtw_value,
            field_type="select",
            required=True,
            options=["Yes", "No", "Require Sponsorship"],
            status="prefilled" if rtw_value else "needs_user_input",
            source="profile" if profile.right_to_work_uk else ("qa_memory" if rtw_value else "empty"),
            warning="" if rtw_value else "Legal declaration — Agent 4 never guesses this field. Please confirm.",
        ),
        PrefillField(
            field_key="visa_sponsorship",
            label="Will you now or in future require visa sponsorship?",
            value=spons_value,
            field_type="select",
            required=True,
            options=["No", "Yes"],
            status="prefilled" if spons_value else "needs_user_input",
            source="profile" if profile.visa_sponsorship_needed else ("qa_memory" if spons_value else "empty"),
            warning="" if spons_value else "Please confirm your sponsorship answer before approving.",
        ),
        PrefillField(
            field_key="notice_period",
            label="Notice Period / Earliest Start Date",
            value=notice_value,
            required=False,
            status="prefilled" if notice_value else "needs_user_input",
            source="profile" if profile.notice_period else ("qa_memory" if notice_value else "empty"),
        ),
        PrefillField(
            field_key="salary_expectation",
            label="Salary / Day Rate Expectation",
            value=salary_value,
            required=False,
            status="prefilled" if salary_value else "needs_user_input",
            source="profile" if profile.salary_expectation else ("qa_memory" if salary_value else "empty"),
        ),
    ]

    prefills_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path, pw_warnings = _try_playwright_preview(
        job_row.get("apply_url", ""),
        portal_category,
        prefills_dir / f"{job_id}_preview.png",
        settings,
    )

    warnings = list(pw_warnings)
    if portal_category == PortalCategory.EXTERNAL_PORTAL.value:
        warnings.append(
            "External / login-required portal — Agent 5 will provide the ready-to-apply pack and wait for your Confirm Applied click."
        )

    needs_input_count = sum(1 for f in fields if f.status == "needs_user_input" and f.required)

    package = PrefillPackage(
        job_id=job_id,
        profile_name=job_row.get("profile_name", ""),
        company_name=job_row.get("company_name", ""),
        portal_category=portal_category,
        apply_portal=job_row.get("apply_portal", ""),
        apply_url=job_row.get("apply_url", ""),
        resume_pdf_path=job_row.get("tailored_resume_pdf_path", ""),
        resume_docx_path=job_row.get("tailored_resume_docx_path", ""),
        cover_letter=cover_letter,
        fields=fields,
        warnings=warnings,
        needs_user_input_count=needs_input_count,
        screenshot_path=screenshot_path,
        qa_citation_ids=qa_citations,
    )

    out_path = prefills_dir / f"{job_id}_prefill.json"
    out_path.write_text(package.model_dump_json(indent=2), encoding="utf-8")

    csv_store.update_job(
        job_id,
        {
            "prefill_json_path": str(out_path),
            "prefill_screenshot_path": screenshot_path,
            "portal_category": portal_category,
            "needs_user_input_count": needs_input_count,
            "prefill_ready_at": package.prepared_at,
            "status": JobStatus.AWAITING_APPROVAL.value,
        },
    )
    return package


def run_agent4_prefill(
    *,
    profile: CandidateProfile,
    settings: Settings,
    csv_store: CSVJobStore,
    rag: HybridRAGService,
    llm: GeminiClient,
    prefills_dir: Path,
    job_ids: Optional[List[str]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def log(msg: str) -> None:
        logger.info("[Agent4] %s", msg)
        if log_cb:
            log_cb(msg)

    if job_ids:
        jobs = [r for r in csv_store.read_all() if r["job_id"] in set(job_ids)]
    else:
        jobs = csv_store.filter_by_status([JobStatus.RESUME_READY.value])

    prepared_ids: List[str] = []
    for job in jobs:
        try:
            pkg = prepare_single_prefill(
                job_row=job,
                profile=profile,
                settings=settings,
                rag=rag,
                llm=llm,
                csv_store=csv_store,
                prefills_dir=prefills_dir,
            )
            prepared_ids.append(job["job_id"])
            log(
                f"Prefilled form ready for approval: '{job.get('profile_name')}' @ {job.get('company_name')} "
                f"({pkg.portal_category}, {pkg.needs_user_input_count} required inputs pending)"
            )
        except Exception as exc:
            logger.exception("Agent 4 failed for %s", job.get("job_id"))
            csv_store.update_job(job["job_id"], {"error_or_notes": f"Agent4 error: {exc}"})

    return {"prepared_count": len(prepared_ids), "prepared_job_ids": prepared_ids}
