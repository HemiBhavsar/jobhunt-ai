"""Resume text extraction (PDF/DOCX/TXT/MD) and structured CandidateProfile builder."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import List, Tuple

from pydantic import BaseModel, Field

from app.llm.client import GeminiClient
from app.models import ALL_JOB_TYPES, CandidateProfile, EducationEntry, ExperienceEntry

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s-]?)?\(?\d{3,5}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]+/?", re.IGNORECASE)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_-]+/?", re.IGNORECASE)
PAGE_FOOTER_RE = re.compile(r"^.*page\s+\d+\s+of\s+\d+\s*$", re.IGNORECASE)
DATE_RANGE_RE = re.compile(
    r"((?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|\d{4})"
    r"\s*(?:\d{4})?\s*[–—\-]\s*(?:Present|Current|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|"
    r"Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?)\s*\d{4}|\d{4}))",
    re.IGNORECASE,
)

ACTION_VERB_START_RE = re.compile(
    r"^(Architected|Engineered|Designed|Standardized|Developed|Orchestrated|Refactored|"
    r"Diagnosed|Automated|Deployed|Integrated|Led|Built|Created|Implemented|Optimized|"
    r"Managed|Delivered|Reduced|Improved|Migrated|Maintained|Collaborated|Spearheaded|"
    r"Streamlined|Established|Scaled|Configured|Analyzed|Analysed|Monitored|Authored)\b"
)

LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u00a0": " ",
    "\u200b": "",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
}

COMMON_SKILLS = [
    "Python", "SQL", "PySpark", "Apache Spark", "dbt", "Snowflake", "Apache Airflow",
    "Meltano", "AWS", "Amazon S3", "Lambda", "Step Functions", "AWS DMS", "EventBridge",
    "Athena", "SNS", "CloudWatch", "AWS Bedrock", "Azure OpenAI", "OpenAI", "Gemini",
    "LangChain", "LangGraph", "RAG", "Model Context Protocol", "MCP", "LiteLLM", "Ollama",
    "Hugging Face", "ChromaDB", "PostgreSQL", "pgvector", "MySQL", "MSSQL", "Redis",
    "FastAPI", "AsyncIO", "Pydantic", "REST API", "Docker", "Kubernetes", "Terraform",
    "CI/CD", "Git", "Datadog", "ETL", "ELT", "CDC", "Medallion Architecture",
    "Dimensional Modeling", "Star Schema", "SCD Type 2", "Kafka", "Databricks", "BigQuery",
    "Azure", "GCP", "Pandas", "NumPy", "Scikit-Learn", "PyTorch", "TensorFlow",
    "Machine Learning", "Generative AI", "Prompt Engineering", "Guardrails", "Semantic Search",
    "Vector Database", "React", "TypeScript", "JavaScript", "Java", "C#", "Go", "Tableau",
    "Power BI", "Looker",
]


def normalize_pdf_text(text: str) -> str:
    """Replace PDF ligatures (fi, fl, ffi...) and special whitespace so PDF renderers never draw black boxes."""
    if not text:
        return ""
    out = text
    for bad, good in LIGATURE_MAP.items():
        out = out.replace(bad, good)
    out = unicodedata.normalize("NFKC", out)
    # Collapse repeated horizontal spaces while keeping line breaks
    out = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in out.splitlines())
    return out.strip()


class _ExtractedProfileLLM(BaseModel):
    full_name: str = ""
    headline: str = ""
    location: str = "United Kingdom"
    summary: str = ""
    years_experience: float = 0.0
    seniority_level: str = "Mid-Senior"
    target_roles: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    search_queries: List[str] = Field(default_factory=list)
    experience: List[ExperienceEntry] = Field(default_factory=list)
    education: List[EducationEntry] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)


def extract_text_from_file(file_path: Path) -> str:
    """Extract clean, ligature-free plain text from PDF, DOCX, TXT, or Markdown file."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(file_path))
        pages = [(page.extract_text() or "") for page in reader.pages]
        raw = "\n\n".join(pages).strip()
    elif suffix == ".docx":
        from docx import Document

        doc = Document(str(file_path))
        lines = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
        raw = "\n".join(lines).strip()
    else:
        raw = file_path.read_text(encoding="utf-8", errors="ignore").strip()
    return normalize_pdf_text(raw)


def _normalize_url(raw: str) -> str:
    raw = raw.strip()
    if raw and not raw.startswith(("http://", "https://")):
        return f"https://{raw}"
    return raw


def _split_sections(lines: List[str]) -> Tuple[List[str], dict[str, List[str]]]:
    """Split resume lines into header lines and named sections."""
    header_keywords = {
        "summary": ("professional summary", "summary", "profile", "about me"),
        "skills": ("core technical skills", "technical skills", "skills", "core competencies"),
        "experience": ("professional experience", "work experience", "experience", "employment history"),
        "education": ("education", "academic background", "qualifications"),
        "certifications": ("certifications", "licenses", "certificates"),
    }
    header: List[str] = []
    sections: dict[str, List[str]] = {}
    current: str | None = None

    for ln in lines:
        if PAGE_FOOTER_RE.match(ln):
            continue
        norm = ln.lower().strip(" :-|")
        matched_sec = None
        if len(norm) <= 40:
            for sec, aliases in header_keywords.items():
                if norm in aliases:
                    matched_sec = sec
                    break
        if matched_sec:
            current = matched_sec
            sections.setdefault(current, [])
            continue
        if current is None:
            header.append(ln)
        else:
            sections.setdefault(current, []).append(ln)
    return header, sections


def _parse_experience_section(exp_lines: List[str]) -> List[ExperienceEntry]:
    """Parse real companies, roles, locations, dates, and merged multi-line bullets."""
    entries: List[ExperienceEntry] = []
    current_entry: ExperienceEntry | None = None
    current_bullet = ""

    def flush_bullet() -> None:
        nonlocal current_bullet
        if current_entry is not None and current_bullet.strip():
            current_entry.bullets.append(re.sub(r"\s+", " ", current_bullet).strip())
        current_bullet = ""

    for ln in exp_lines:
        clean = ln.strip()
        if not clean or PAGE_FOOTER_RE.match(clean):
            continue

        date_m = DATE_RANGE_RE.search(clean)
        # Detect a job header line: contains a date range and a pipe/separator or short length
        if date_m and ("|" in clean or len(clean) <= 105):
            flush_bullet()
            date_range = date_m.group(1).strip()
            before_date = clean[: date_m.start()].strip(" |,-")
            parts = [p.strip() for p in re.split(r"\s*\|\s*", before_date) if p.strip()]
            company = parts[0] if len(parts) >= 1 else "Company"
            role = ""
            location = ""
            if len(parts) >= 2:
                # e.g. "AI & Data Engineer Ahmedabad, India"
                second = parts[1]
                loc_m = re.search(r"([A-Z][a-zA-Z]+,\s*[A-Z][a-zA-Z\s]+)$", second)
                if loc_m:
                    location = loc_m.group(1).strip()
                    role = second[: loc_m.start()].strip(" |,-")
                else:
                    role = second
            if len(parts) >= 3 and not location:
                location = parts[2]
            current_entry = ExperienceEntry(
                role=role or company,
                company=company,
                location=location,
                date_range=date_range,
                bullets=[],
            )
            entries.append(current_entry)
            continue

        # Ensure an entry exists even if header didn't match date pattern
        if current_entry is None:
            current_entry = ExperienceEntry(role="Experience", company="Organization", bullets=[])
            entries.append(current_entry)

        # Skip short subsection labels (e.g. "Generative AI, RAG Pipelines & Agentic Workflows")
        is_bullet_char = clean.startswith(("•", "-", "*", "\u2022", "\u25e6"))
        stripped = re.sub(r"^[•\-\*\u2022\u25e6]\s*", "", clean).strip()
        looks_like_subsection = (
            not is_bullet_char
            and not ACTION_VERB_START_RE.match(stripped)
            and not stripped.endswith((".", ",", ";"))
            and len(stripped) <= 68
            and (current_bullet == "" or current_bullet.endswith("."))
            and not re.search(r"\b(with|using|and|to|for|from|into|of|by)\s*$", stripped.lower())
        )
        if looks_like_subsection:
            flush_bullet()
            continue

        starts_new_bullet = is_bullet_char or (
            ACTION_VERB_START_RE.match(stripped) and (not current_bullet or current_bullet.endswith("."))
        )
        if starts_new_bullet:
            flush_bullet()
            current_bullet = stripped
        else:
            if current_bullet:
                current_bullet += " " + stripped
            else:
                current_bullet = stripped

    flush_bullet()
    return [e for e in entries if e.bullets or e.company]


def _parse_education_section(edu_lines: List[str]) -> List[EducationEntry]:
    lines = [ln.strip() for ln in edu_lines if ln.strip() and not PAGE_FOOTER_RE.match(ln)]
    if not lines:
        return []
    entries: List[EducationEntry] = []
    degree = ""
    institution = ""
    date_range = ""
    details: List[str] = []

    for ln in lines:
        dm = DATE_RANGE_RE.search(ln)
        if dm and not date_range:
            date_range = dm.group(1).strip()
            rest = (ln[: dm.start()] + ln[dm.end() :]).strip(" |,-")
            if rest and not degree:
                degree = rest
            continue
        if any(k in ln.lower() for k in ["cgpa", "gpa", "grade", "honours", "honors", "distinction", "%"]):
            details.append(ln)
            continue
        if not degree:
            degree = ln
        elif not institution:
            institution = ln
        else:
            details.append(ln)

    if degree or institution:
        entries.append(
            EducationEntry(
                degree=degree,
                institution=institution,
                date_range=date_range,
                details=" | ".join(details),
            )
        )
    return entries


def _heuristic_parse(raw_text: str) -> CandidateProfile:
    raw_text = normalize_pdf_text(raw_text)
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    header_lines, sections = _split_sections(lines)

    email_m = EMAIL_RE.search(raw_text)
    phone_m = PHONE_RE.search(raw_text)
    li_m = LINKEDIN_RE.search(raw_text)
    gh_m = GITHUB_RE.search(raw_text)

    full_name = header_lines[0] if header_lines else "Candidate"
    if len(full_name) > 50 or "@" in full_name:
        full_name = "Candidate"
    headline = header_lines[1] if len(header_lines) > 1 and len(header_lines[1]) < 100 else ""

    # Extract location from contact line in header (first segment before bullet/pipe)
    location = "United Kingdom"
    for hline in header_lines[2:4]:
        first_seg = re.split(r"\s*[•|]\s*", hline)[0].strip()
        if first_seg and "@" not in first_seg and not re.search(r"\d{5,}", first_seg) and len(first_seg) <= 40:
            location = first_seg
            break

    lower = raw_text.lower()
    found_skills = [s for s in COMMON_SKILLS if s.lower() in lower]

    target_roles: List[str] = []
    if "ai engineer" in lower or "genai" in lower or "llm" in lower or "rag" in lower:
        target_roles.extend(["AI Engineer", "GenAI Engineer", "LLM Engineer"])
    if "data engineer" in lower or "dbt" in lower or "airflow" in lower or "snowflake" in lower:
        target_roles.extend(["Data Engineer", "Senior Data Engineer", "Analytics Engineer"])
    if not target_roles:
        target_roles = [(headline.split("|")[0].strip()[:45] if headline else "") or "Software Engineer"]
    target_roles = list(dict.fromkeys(target_roles))

    years = 0.0
    ym = re.search(r"(\d+(?:\.\d+)?)\+?\s*years?\s+of\s+experience", lower)
    if ym:
        years = float(ym.group(1))

    summary_lines = sections.get("summary", [])
    summary = re.sub(r"\s+", " ", " ".join(summary_lines)).strip() if summary_lines else ""

    experience = _parse_experience_section(sections.get("experience", []))
    education = _parse_education_section(sections.get("education", []))
    certs = [ln.strip() for ln in sections.get("certifications", []) if ln.strip()]

    return CandidateProfile(
        full_name=full_name.title() if full_name.isupper() else full_name,
        headline=headline,
        email=email_m.group(0) if email_m else "",
        phone=phone_m.group(0).strip() if phone_m else "",
        location=location,
        linkedin_url=_normalize_url(li_m.group(0)) if li_m else "",
        github_url=_normalize_url(gh_m.group(0)) if gh_m else "",
        summary=summary,
        years_experience=years,
        seniority_level="Mid-Senior" if years >= 3 else "Junior-Mid",
        target_roles=target_roles,
        skills=found_skills,
        search_queries=target_roles[:4],
        preferred_locations=["United Kingdom"],
        enabled_job_types=list(ALL_JOB_TYPES),
        experience=experience,
        education=education,
        certifications=certs,
        raw_resume_text=raw_text,
    )


def parse_resume_to_profile(
    file_path: Path,
    llm: GeminiClient,
    existing_profile: CandidateProfile | None = None,
) -> CandidateProfile:
    """Parse any uploaded resume PDF/DOCX into a structured CandidateProfile."""
    raw_text = extract_text_from_file(file_path)
    base = _heuristic_parse(raw_text)

    if llm.is_available and raw_text.strip():
        prompt = (
            "Extract a structured candidate profile from the resume below. "
            "Do NOT invent any employers, skills, metrics, or dates. Preserve EVERY experience entry, bullet, and education item. "
            "Return realistic target_roles and UK job-board search_queries based ONLY on the resume.\n\n"
            f"RESUME TEXT:\n{raw_text[:18000]}"
        )
        extracted = llm.generate_structured(
            prompt,
            _ExtractedProfileLLM,
            tier="flash",
            system_instruction="You are a precise HR & technical resume parser. Stay strictly grounded in the source text.",
            pii_values=[base.full_name, base.email, base.phone],
        )
        if extracted is not None:
            if extracted.full_name.strip():
                base.full_name = normalize_pdf_text(extracted.full_name)
            if extracted.headline.strip():
                base.headline = normalize_pdf_text(extracted.headline)
            if extracted.location.strip():
                base.location = normalize_pdf_text(extracted.location)
            if extracted.summary.strip():
                base.summary = normalize_pdf_text(extracted.summary)
            if extracted.years_experience > 0:
                base.years_experience = extracted.years_experience
            if extracted.seniority_level.strip():
                base.seniority_level = extracted.seniority_level.strip()
            if extracted.target_roles:
                base.target_roles = list(dict.fromkeys(r.strip() for r in extracted.target_roles if r.strip()))
            if extracted.skills:
                base.skills = list(dict.fromkeys(normalize_pdf_text(s) for s in extracted.skills if s.strip()))
            if extracted.search_queries:
                base.search_queries = list(dict.fromkeys(q.strip() for q in extracted.search_queries if q.strip()))
            if extracted.experience:
                base.experience = extracted.experience
            if extracted.education:
                base.education = extracted.education
            if extracted.certifications:
                base.certifications = extracted.certifications

    # Preserve user-entered application preferences if re-uploading resume
    if existing_profile is not None:
        base.notice_period = existing_profile.notice_period or base.notice_period
        base.right_to_work_uk = existing_profile.right_to_work_uk or base.right_to_work_uk
        base.visa_sponsorship_needed = existing_profile.visa_sponsorship_needed or base.visa_sponsorship_needed
        base.salary_expectation = existing_profile.salary_expectation or base.salary_expectation
        base.preferred_locations = existing_profile.preferred_locations or base.preferred_locations
        base.enabled_job_types = existing_profile.enabled_job_types or list(ALL_JOB_TYPES)
        base.excluded_titles = existing_profile.excluded_titles or base.excluded_titles
        base.min_match_score = existing_profile.min_match_score
        base.portfolio_url = existing_profile.portfolio_url or base.portfolio_url

    base.source_resume_filename = file_path.name
    base.source_resume_path = str(file_path)
    base.raw_resume_text = raw_text
    return base
