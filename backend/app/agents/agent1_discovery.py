"""Agent 1 — Job Discovery Agent (all UK job types -> data/jobs.csv + RAG job_descriptions)."""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Dict, List, Optional

from app.agents.sources.adzuna import fetch_adzuna_jobs
from app.agents.sources.ats_public import fetch_public_ats_jobs
from app.agents.sources.mock_uk import get_sample_uk_jobs
from app.agents.sources.reed import fetch_reed_jobs
from app.config import Settings
from app.llm.client import GeminiClient
from app.models import CandidateProfile
from app.rag.retriever import HybridRAGService
from app.storage.csv_store import CSVJobStore

logger = logging.getLogger(__name__)


def _score_job_against_profile(job: Dict[str, Any], profile: CandidateProfile) -> tuple[int, List[str], str]:
    """Deterministic weighted skill & title relevance score (0-100)."""
    title = (job.get("profile_name") or "").lower()
    desc = (job.get("job_description") or "").lower()
    combined = f"{title} {desc}"

    matched: List[str] = []
    skill_points = 0.0
    for skill in profile.skills:
        s_clean = skill.strip()
        if len(s_clean) < 2:
            continue
        pattern = r"\b" + re.escape(s_clean.lower()) + r"\b" if len(s_clean) <= 3 else re.escape(s_clean.lower())
        if re.search(pattern, combined):
            matched.append(s_clean)
            skill_points += 9.0 if re.search(pattern, title) else 5.0

    # Title alignment bonus
    title_bonus = 0.0
    for target in profile.target_roles:
        t_low = target.lower()
        if t_low in title:
            title_bonus = max(title_bonus, 30.0)
        else:
            words = [w for w in t_low.split() if len(w) >= 3]
            overlap = sum(1 for w in words if w in title)
            if words:
                title_bonus = max(title_bonus, 24.0 * (overlap / len(words)))

    # Location friendliness bonus (UK already targeted)
    loc_bonus = 5.0 if any(k in (job.get("location") or "").lower() for k in ["uk", "united kingdom", "remote", "london", "norwich", "manchester", "edinburgh", "cambridge"]) else 0.0

    total = int(min(98, round(title_bonus + min(skill_points, 65.0) + loc_bonus)))
    unique_matched = list(dict.fromkeys(matched))
    if unique_matched:
        reason = f"Matches {len(unique_matched)} resume skills ({', '.join(unique_matched[:6])}) and target role alignment."
    else:
        reason = "Title/domain alignment with uploaded profile."
    return total, unique_matched, reason


def run_agent1_discovery(
    *,
    profile: CandidateProfile,
    settings: Settings,
    csv_store: CSVJobStore,
    rag: HybridRAGService,
    llm: GeminiClient,
    max_jobs: int = 10,
    use_mock_if_needed: bool = True,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Fetch jobs across configured sources, include all enabled job types, score, deduplicate, and save to CSV."""
    def log(msg: str) -> None:
        logger.info("[Agent1] %s", msg)
        if log_cb:
            log_cb(msg)

    queries = profile.search_queries or profile.target_roles or ["Data Engineer", "AI Engineer"]
    location = profile.preferred_locations[0] if profile.preferred_locations else "United Kingdom"

    candidates: List[Dict[str, Any]] = []
    sources_used: List[str] = []

    if settings.has_adzuna_keys:
        found = fetch_adzuna_jobs(
            settings,
            queries,
            location=location,
            max_days_old=settings.default_max_days_old,
            results_per_query=max(5, max_jobs),
        )
        candidates.extend(found)
        sources_used.append(f"adzuna({len(found)})")

    if settings.has_reed_key:
        found = fetch_reed_jobs(
            settings,
            queries,
            location=location,
            results_per_query=max(5, max_jobs),
        )
        candidates.extend(found)
        sources_used.append(f"reed({len(found)})")

    if settings.public_ats_list:
        found = fetch_public_ats_jobs(settings)
        candidates.extend(found)
        sources_used.append(f"public_ats({len(found)})")

    used_sample = False
    if not candidates and use_mock_if_needed and settings.enable_mock_sources_when_no_keys:
        candidates = get_sample_uk_jobs()
        used_sample = True
        sources_used.append(f"sample_uk({len(candidates)})")
        log("No live job board API keys configured — loaded realistic sample UK roles covering all job types.")

    enabled_types = set(profile.enabled_job_types) if profile.enabled_job_types else set()
    excluded = [e.strip().lower() for e in profile.excluded_titles if e.strip()]
    min_score = max(0, int(profile.min_match_score))

    filtered: List[Dict[str, Any]] = []
    for job in candidates:
        title_low = (job.get("profile_name") or "").lower()
        if any(ex in title_low for ex in excluded):
            continue
        if enabled_types and job.get("job_type") and job["job_type"] not in enabled_types:
            continue

        score, matched, reason = _score_job_against_profile(job, profile)
        if score < min_score and not used_sample:
            continue

        job["match_score"] = score
        job["matched_skills"] = matched
        job["match_reason"] = reason
        filtered.append(job)

    filtered.sort(key=lambda x: int(x.get("match_score", 0)), reverse=True)
    selected = filtered[: max(max_jobs, 1)]

    added_count, dup_count, added_rows = csv_store.upsert_jobs(selected)
    indexed_chunks = 0
    for row in added_rows:
        indexed_chunks += rag.index_job(row, profile_id=profile.profile_id)

    log(
        f"Sources: {', '.join(sources_used) or 'none'} | "
        f"Fetched: {len(candidates)} | Qualified: {len(filtered)} | "
        f"Added to jobs.csv: {added_count} (dups skipped: {dup_count}) | "
        f"RAG JD chunks indexed: {indexed_chunks}"
    )

    return {
        "fetched": len(candidates),
        "qualified": len(filtered),
        "added": added_count,
        "duplicates_skipped": dup_count,
        "sources_used": sources_used,
        "used_sample": used_sample,
        "added_job_ids": [r["job_id"] for r in added_rows],
    }
