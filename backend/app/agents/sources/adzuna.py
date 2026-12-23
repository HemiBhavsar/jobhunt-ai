"""Adzuna UK Job Search API adapter (all job types)."""

from __future__ import annotations

import logging
from typing import Any, Dict, List

import requests

from app.agents.sources.job_normalizer import classify_portal, detect_work_mode, normalize_job_type
from app.config import Settings

logger = logging.getLogger(__name__)


def fetch_adzuna_jobs(
    settings: Settings,
    queries: List[str],
    *,
    location: str = "",
    max_days_old: int = 3,
    results_per_query: int = 10,
) -> List[Dict[str, Any]]:
    if not settings.has_adzuna_keys:
        return []

    items: List[Dict[str, Any]] = []
    endpoint = f"https://api.adzuna.com/v1/api/jobs/{settings.adzuna_country}/search/1"

    for q in queries[:5]:
        params: Dict[str, Any] = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "what": q,
            "results_per_page": results_per_query,
            "sort_by": "date",
            "max_days_old": max_days_old,
            "content-type": "application/json",
        }
        if location and location.lower() not in {"united kingdom", "uk", "any"}:
            params["where"] = location

        try:
            resp = requests.get(endpoint, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning("Adzuna fetch failed for query '%s': %s", q, exc)
            continue

        for raw in data.get("results", []):
            title = (raw.get("title") or "").strip()
            company = (raw.get("company") or {}).get("display_name") or "Unknown Company"
            loc = (raw.get("location") or {}).get("display_name") or "United Kingdom"
            desc = (raw.get("description") or "").strip()
            url = (raw.get("redirect_url") or "").strip()
            contract_time = raw.get("contract_time") or ""
            contract_type = raw.get("contract_type") or ""
            raw_type = " ".join(x for x in [contract_type, contract_time] if x).strip()
            jtype, schedule, duration = normalize_job_type(raw_type, title, desc)
            cat_label = (raw.get("category") or {}).get("label") or ""

            items.append(
                {
                    "source": "adzuna",
                    "external_id": str(raw.get("id", "")),
                    "profile_name": title,
                    "company_name": company,
                    "company_details": f"Category: {cat_label}" if cat_label else "UK employer via Adzuna",
                    "location": loc,
                    "work_mode": detect_work_mode(loc, desc),
                    "job_type": jtype,
                    "employment_schedule": schedule,
                    "contract_duration": duration,
                    "raw_job_type": raw_type or "unspecified",
                    "salary_min": str(int(raw["salary_min"])) if raw.get("salary_min") else "",
                    "salary_max": str(int(raw["salary_max"])) if raw.get("salary_max") else "",
                    "currency": "GBP",
                    "posted_at": raw.get("created") or "",
                    "job_description": desc,
                    "apply_portal": "Adzuna UK",
                    "portal_category": classify_portal(url, "Adzuna UK"),
                    "apply_url": url,
                    "source_url": url,
                }
            )
    return items
