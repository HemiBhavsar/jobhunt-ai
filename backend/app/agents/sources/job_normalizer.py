"""Normalization helpers for UK job types, schedules, work mode, and portal classification."""

from __future__ import annotations

import re
from typing import Tuple

from app.models import JobType, PortalCategory, WorkMode


def normalize_job_type(raw_type: str, title: str = "", description: str = "") -> Tuple[str, str, str]:
    """Return (job_type, employment_schedule, contract_duration)."""
    blob = f"{raw_type} {title} {description[:500]}".lower()

    duration_m = re.search(
        r"\b(\d+\s*(?:month|months|week|weeks|year|years)(?:\s*contract|\s*ftc|\s*fixed[- ]term)?)\b",
        blob,
    )
    duration = duration_m.group(1).strip() if duration_m else ""

    if any(k in blob for k in ["fixed term", "fixed-term", "ftc"]):
        jtype = JobType.FIXED_TERM.value
    elif any(k in blob for k in ["contract", "contractor", "freelance", "day rate", "ir35"]):
        jtype = JobType.CONTRACT.value
    elif any(k in blob for k in ["temporary", "temp role", "temp ", "interim"]):
        jtype = JobType.TEMPORARY.value
    elif any(k in blob for k in ["intern", "internship", "graduate scheme", "placement year"]):
        jtype = JobType.INTERNSHIP.value
    elif any(k in blob for k in ["part-time", "part time", "parttime"]):
        jtype = JobType.PART_TIME.value
    elif "permanent" in blob:
        jtype = JobType.PERMANENT.value
    elif any(k in blob for k in ["full-time", "full time", "fulltime"]):
        jtype = JobType.FULL_TIME.value
    else:
        jtype = JobType.UNKNOWN.value

    if any(k in blob for k in ["part-time", "part time", "parttime"]):
        schedule = "Part-Time"
    elif "flexible" in blob:
        schedule = "Flexible"
    elif any(k in blob for k in ["full-time", "full time", "fulltime", "permanent"]):
        schedule = "Full-Time"
    else:
        schedule = "Unknown"

    return jtype, schedule, duration


def detect_work_mode(location: str, description: str) -> str:
    blob = f"{location} {description[:800]}".lower()
    if any(k in blob for k in ["fully remote", "100% remote", "work from home", "wfh", "remote - uk", "remote uk"]):
        return WorkMode.REMOTE.value
    if "hybrid" in blob:
        return WorkMode.HYBRID.value
    if "remote" in blob:
        return WorkMode.REMOTE.value
    if any(k in blob for k in ["on-site", "onsite", "in-office", "office based", "office-based"]):
        return WorkMode.ONSITE.value
    return WorkMode.UNKNOWN.value


def classify_portal(apply_url: str, apply_portal: str = "") -> str:
    url = (apply_url or "").lower()
    portal = (apply_portal or "").lower()
    if url.startswith("mailto:") or "email" in portal:
        return PortalCategory.DIRECT_EMAIL.value
    if "greenhouse.io" in url or "greenhouse" in portal:
        return PortalCategory.GREENHOUSE.value
    if "lever.co" in url or "lever" in portal:
        return PortalCategory.LEVER.value
    if "ashbyhq.com" in url or "ashby" in portal:
        return PortalCategory.ASHBY.value
    return PortalCategory.EXTERNAL_PORTAL.value
