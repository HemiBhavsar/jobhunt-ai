"""Pydantic schemas for JobHunt AI agents, RAG chunks, CSV rows, and API payloads."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class JobStatus(str, Enum):
    DISCOVERED = "discovered"
    ANALYZED = "analyzed"
    RESUME_READY = "resume_ready"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    APPLYING = "applying"
    NEEDS_MANUAL_ACTION = "needs_manual_action"
    APPLIED = "applied"
    SKIPPED = "skipped"
    FAILED = "failed"


class JobType(str, Enum):
    PERMANENT = "Permanent"
    CONTRACT = "Contract"
    PART_TIME = "Part-Time"
    TEMPORARY = "Temporary"
    FIXED_TERM = "Fixed-Term"
    INTERNSHIP = "Internship/Graduate"
    FULL_TIME = "Full-Time"
    UNKNOWN = "Unknown"


class WorkMode(str, Enum):
    REMOTE = "Remote"
    HYBRID = "Hybrid"
    ONSITE = "Onsite"
    UNKNOWN = "Unknown"


class PortalCategory(str, Enum):
    GREENHOUSE = "Greenhouse"
    LEVER = "Lever"
    ASHBY = "Ashby"
    DIRECT_EMAIL = "Direct Email"
    EXTERNAL_PORTAL = "External / Login Required"


ALL_JOB_TYPES = [
    JobType.PERMANENT.value,
    JobType.FULL_TIME.value,
    JobType.PART_TIME.value,
    JobType.CONTRACT.value,
    JobType.TEMPORARY.value,
    JobType.FIXED_TERM.value,
    JobType.INTERNSHIP.value,
    JobType.UNKNOWN.value,
]

# Master CSV column ordering (single source of truth)
CSV_COLUMNS: List[str] = [
    # Identity & tracking
    "job_id",
    "dedup_key",
    "source",
    "discovered_at",
    "last_updated_at",
    "status",
    # Job & company details
    "profile_name",
    "company_name",
    "company_details",
    "location",
    "work_mode",
    # All job types explicitly tracked
    "job_type",
    "employment_schedule",
    "contract_duration",
    "raw_job_type",
    # Compensation & dates
    "salary_min",
    "salary_max",
    "currency",
    "posted_at",
    # Content & portal
    "job_description",
    "apply_portal",
    "portal_category",
    "apply_url",
    "source_url",
    # Agent 1 matching
    "match_score",
    "match_reason",
    "matched_skills",
    # Agent 2 gap report
    "gap_report_md_path",
    "gap_report_docx_path",
    "missing_skills",
    "removable_items",
    "ats_score_before",
    # Agent 3 tailored resume
    "tailored_resume_docx_path",
    "tailored_resume_pdf_path",
    "ats_score_after",
    "integrity_check_passed",
    # Agent 4 prefill
    "prefill_json_path",
    "prefill_screenshot_path",
    "needs_user_input_count",
    "prefill_ready_at",
    # Human approval & Agent 5 submission
    "approved_by_user",
    "approved_at",
    "application_mode",
    "applied_flag",
    "applied_at",
    "confirmation_ref",
    "error_or_notes",
]


class ExperienceEntry(BaseModel):
    role: str = ""
    company: str = ""
    location: str = ""
    date_range: str = ""
    bullets: List[str] = Field(default_factory=list)


class EducationEntry(BaseModel):
    degree: str = ""
    institution: str = ""
    date_range: str = ""
    details: str = ""


class CandidateProfile(BaseModel):
    profile_id: str = "default"
    display_name: str = ""
    full_name: str = ""
    headline: str = ""
    email: str = ""
    phone: str = ""
    location: str = "United Kingdom"
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    summary: str = ""
    years_experience: float = 0.0
    seniority_level: str = "Mid-Senior"
    target_roles: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    search_queries: List[str] = Field(default_factory=list)
    preferred_locations: List[str] = Field(default_factory=lambda: ["United Kingdom"])
    enabled_job_types: List[str] = Field(default_factory=lambda: list(ALL_JOB_TYPES))
    excluded_titles: List[str] = Field(default_factory=list)
    min_match_score: int = 30
    notice_period: str = ""
    right_to_work_uk: str = ""
    visa_sponsorship_needed: str = ""
    salary_expectation: str = ""
    experience: List[ExperienceEntry] = Field(default_factory=list)
    education: List[EducationEntry] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    raw_resume_text: str = ""
    source_resume_filename: str = ""
    source_resume_path: str = ""
    updated_at: str = Field(default_factory=utc_now_iso)


class RetrievedChunk(BaseModel):
    chunk_id: str
    collection: str
    text: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    score: float = 0.0
    dense_score: float = 0.0
    bm25_score: float = 0.0


class GapItem(BaseModel):
    skill_or_requirement: str
    priority: str = "Required"  # Required | Nice-to-have
    note: str = ""


class GapAnalysisResult(BaseModel):
    job_id: str
    profile_name: str
    company_name: str
    ats_score_before: int = 0
    matched_strengths: List[str] = Field(default_factory=list)
    missing_items: List[GapItem] = Field(default_factory=list)
    removable_or_trim_items: List[str] = Field(default_factory=list)
    summary_recommendation: str = ""
    skills_order_recommendation: List[str] = Field(default_factory=list)
    experience_recommendations: List[str] = Field(default_factory=list)
    blocker_warnings: List[str] = Field(default_factory=list)
    suitability_verdict: str = "Good Match"
    citations: List[str] = Field(default_factory=list)


class TailoredBullet(BaseModel):
    text: str
    source_chunk_ids: List[str] = Field(default_factory=list)


class TailoredExperience(BaseModel):
    role: str
    company: str
    location: str = ""
    date_range: str = ""
    bullets: List[TailoredBullet] = Field(default_factory=list)


class TailoredResumeContent(BaseModel):
    job_id: str
    headline: str
    summary: str
    core_skills_grouped: Dict[str, List[str]] = Field(default_factory=dict)
    experience: List[TailoredExperience] = Field(default_factory=list)
    education: List[EducationEntry] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    changes_made: List[str] = Field(default_factory=list)
    honest_gaps_not_added: List[str] = Field(default_factory=list)
    integrity_check_passed: bool = True
    integrity_warnings: List[str] = Field(default_factory=list)
    ats_score_before: int = 0
    ats_score_after: int = 0
    citations: List[str] = Field(default_factory=list)


class PrefillField(BaseModel):
    field_key: str
    label: str
    value: str = ""
    field_type: str = "text"  # text | email | tel | url | textarea | select | file | checkbox
    required: bool = False
    status: str = "prefilled"  # prefilled | needs_user_input | drafted
    source: str = "profile"  # profile | qa_memory | resume | gemini_draft | empty
    citation_ids: List[str] = Field(default_factory=list)
    options: List[str] = Field(default_factory=list)
    warning: str = ""


class PrefillPackage(BaseModel):
    job_id: str
    profile_name: str
    company_name: str
    portal_category: str
    apply_portal: str
    apply_url: str
    resume_pdf_path: str = ""
    resume_docx_path: str = ""
    cover_letter: str = ""
    fields: List[PrefillField] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    needs_user_input_count: int = 0
    screenshot_path: str = ""
    prepared_at: str = Field(default_factory=utc_now_iso)
    approved_by_user: bool = False
    approved_at: str = ""
    qa_citation_ids: List[str] = Field(default_factory=list)


class ApprovalRequest(BaseModel):
    agreed: bool
    fields: Optional[List[PrefillField]] = None
    cover_letter: Optional[str] = None
    save_answers_to_rag: bool = True
    preferred_mode: Optional[str] = None  # assisted_playwright | email_smtp | manual_pack


class PipelineRunRequest(BaseModel):
    max_jobs: int = 10
    use_mock_if_needed: bool = True
    stop_after_stage: Optional[str] = None  # agent1 | agent2 | agent3 | agent4
    job_ids: Optional[List[str]] = None


class NotificationItem(BaseModel):
    id: int
    profile_id: str = "default"
    event_type: str
    title: str
    message: str
    severity: str = "info"  # info | success | warning | error
    link_path: str = "/approval"
    job_id: str = ""
    is_read: bool = False
    created_at: str


class CreateProfileRequest(BaseModel):
    display_name: str


class RagQueryRequest(BaseModel):
    query: str
    collection: str = "candidate_knowledge"
    top_k: int = 5
    job_id: Optional[str] = None
