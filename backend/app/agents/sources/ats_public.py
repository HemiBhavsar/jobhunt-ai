"""Public ATS JSON board adapters (Greenhouse, Lever, Ashby) — no API key required."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List

import requests

from app.agents.sources.job_normalizer import detect_work_mode, normalize_job_type
from app.config import Settings

logger = logging.getLogger(__name__)


def _strip_html(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", clean).strip()


def _is_uk_location(loc: str) -> bool:
    low = (loc or "").lower()
    return any(
        k in low
        for k in [
            "united kingdom", "uk", "london", "manchester", "bristol", "cambridge",
            "oxford", "edinburgh", "glasgow", "birmingham", "leeds", "norwich",
            "england", "scotland", "wales", "remote",
        ]
    )


def fetch_public_ats_jobs(settings: Settings) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for provider, slug in settings.public_ats_list:
        try:
            if provider == "greenhouse":
                url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
                resp = requests.get(url, timeout=15)
                resp.raise_for_status()
                for job in resp.json().get("jobs", []):
                    loc = (job.get("location") or {}).get("name") or ""
                    if not _is_uk_location(loc):
                        continue
                    title = (job.get("title") or "").strip()
                    desc = _strip_html(job.get("content") or "")
                    jurl = job.get("absolute_url") or ""
                    jtype, schedule, duration = normalize_job_type("", title, desc)
                    items.append(
                        {
                            "source": "greenhouse",
                            "external_id": f"{slug}_{job.get('id')}",
                            "profile_name": title,
                            "company_name": slug.replace("-", " ").title(),
                            "company_details": f"Direct employer career board (Greenhouse: {slug})",
                            "location": loc,
                            "work_mode": detect_work_mode(loc, desc),
                            "job_type": jtype,
                            "employment_schedule": schedule,
                            "contract_duration": duration,
                            "raw_job_type": "direct_ats",
                            "salary_min": "",
                            "salary_max": "",
                            "currency": "GBP",
                            "posted_at": job.get("updated_at") or "",
                            "job_description": desc,
                            "apply_portal": f"Greenhouse ({slug})",
                            "portal_category": "Greenhouse",
                            "apply_url": jurl,
                            "source_url": jurl,
                        }
                    )
            elif provider == "lever":
                url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
                resp = requests.get(url, timeout=15)
                resp.raise_for_status()
                for job in resp.json():
                    cats = job.get("categories") or {}
                    loc = cats.get("location") or ""
                    if not _is_uk_location(loc):
                        continue
                    title = (job.get("text") or "").strip()
                    desc = _strip_html(job.get("descriptionPlain") or job.get("description") or "")
                    raw_type = cats.get("commitment") or ""
                    jurl = job.get("hostedUrl") or ""
                    jtype, schedule, duration = normalize_job_type(raw_type, title, desc)
                    items.append(
                        {
                            "source": "lever",
                            "external_id": f"{slug}_{job.get('id')}",
                            "profile_name": title,
                            "company_name": slug.replace("-", " ").title(),
                            "company_details": f"Direct employer career board (Lever: {slug})",
                            "location": loc,
                            "work_mode": detect_work_mode(loc, desc),
                            "job_type": jtype,
                            "employment_schedule": schedule,
                            "contract_duration": duration,
                            "raw_job_type": raw_type or "direct_ats",
                            "salary_min": "",
                            "salary_max": "",
                            "currency": "GBP",
                            "posted_at": "",
                            "job_description": desc,
                            "apply_portal": f"Lever ({slug})",
                            "portal_category": "Lever",
                            "apply_url": jurl,
                            "source_url": jurl,
                        }
                    )
            elif provider == "ashby":
                url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
                resp = requests.get(url, timeout=15)
                resp.raise_for_status()
                for job in resp.json().get("jobs", []):
                    loc = job.get("location") or ""
                    if not _is_uk_location(loc):
                        continue
                    title = (job.get("title") or "").strip()
                    desc = _strip_html(job.get("descriptionPlain") or job.get("descriptionHtml") or "")
                    raw_type = job.get("employmentType") or ""
                    jurl = job.get("jobUrl") or ""
                    jtype, schedule, duration = normalize_job_type(raw_type, title, desc)
                    items.append(
                        {
                            "source": "ashby",
                            "external_id": f"{slug}_{job.get('id')}",
                            "profile_name": title,
                            "company_name": slug.replace("-", " ").title(),
                            "company_details": f"Direct employer career board (Ashby: {slug})",
                            "location": loc,
                            "work_mode": detect_work_mode(loc, desc),
                            "job_type": jtype,
                            "employment_schedule": schedule,
                            "contract_duration": duration,
                            "raw_job_type": raw_type or "direct_ats",
                            "salary_min": "",
                            "salary_max": "",
                            "currency": "GBP",
                            "posted_at": job.get("publishedAt") or "",
                            "job_description": desc,
                            "apply_portal": f"Ashby ({slug})",
                            "portal_category": "Ashby",
                            "apply_url": jurl,
                            "source_url": jurl,
                        }
                    )
        except Exception as exc:
            logger.warning("Public ATS fetch failed (%s:%s): %s", provider, slug, exc)
    return items
