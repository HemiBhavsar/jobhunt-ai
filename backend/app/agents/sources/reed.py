"""Reed.co.uk Job Search API adapter (all UK job types)."""

from __future__ import annotations

import logging
from typing import Any, Dict, List

import requests

from app.agents.sources.job_normalizer import classify_portal, detect_work_mode, normalize_job_type
from app.config import Settings

logger = logging.getLogger(__name__)


def fetch_reed_jobs(
    settings: Settings,
    queries: List[str],
    *,
    location: str = "",
    results_per_query: int = 10,
) -> List[Dict[str, Any]]:
    if not settings.has_reed_key:
        return []

    items: List[Dict[str, Any]] = []
    endpoint = "https://www.reed.co.uk/api/1.0/search"

    for q in queries[:5]:
        params: Dict[str, Any] = {
            "keywords": q,
            "resultsToTake": results_per_query,
        }
        if location and location.lower() not in {"united kingdom", "uk", "any"}:
            params["locationName"] = location

        try:
            resp = requests.get(endpoint, params=params, auth=(settings.reed_api_key, ""), timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning("Reed fetch failed for query '%s': %s", q, exc)
            continue

        for raw in data.get("results", []):
            title = (raw.get("jobTitle") or "").strip()
            company = (raw.get("employerName") or "Unknown Company").strip()
            loc = (raw.get("locationName") or "United Kingdom").strip()
            desc = (raw.get("jobDescription") or "").strip()
            url = (raw.get("jobUrl") or "").strip()
            raw_flags = []
            if raw.get("permanent"):
                raw_flags.append("Permanent")
            if raw.get("contract"):
                raw_flags.append("Contract")
            if raw.get("temp"):
                raw_flags.append("Temporary")
            if raw.get("partTime"):
                raw_flags.append("Part-Time")
            if raw.get("fullTime"):
                raw_flags.append("Full-Time")
            raw_type = " / ".join(raw_flags)
            jtype, schedule, duration = normalize_job_type(raw_type, title, desc)
            employer_profile = raw.get("employerProfileName") or ""

            items.append(
                {
                    "source": "reed",
                    "external_id": str(raw.get("jobId", "")),
                    "profile_name": title,
                    "company_name": company,
                    "company_details": (
                        f"Employer profile: {employer_profile}" if employer_profile else "Listed on Reed.co.uk"
                    ),
                    "location": loc,
                    "work_mode": detect_work_mode(loc, desc),
                    "job_type": jtype,
                    "employment_schedule": schedule,
                    "contract_duration": duration,
                    "raw_job_type": raw_type or "unspecified",
                    "salary_min": str(int(raw["minimumSalary"])) if raw.get("minimumSalary") else "",
                    "salary_max": str(int(raw["maximumSalary"])) if raw.get("maximumSalary") else "",
                    "currency": raw.get("currency") or "GBP",
                    "posted_at": raw.get("date") or "",
                    "job_description": desc,
                    "apply_portal": "Reed.co.uk",
                    "portal_category": classify_portal(url, "Reed.co.uk"),
                    "apply_url": url,
                    "source_url": url,
                }
            )
    return items
