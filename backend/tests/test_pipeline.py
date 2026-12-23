"""Automated tests for JobHunt AI core storage, Hybrid RAG, 5-agent pipeline, and HITL gate."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.agent3_tailor import verify_resume_claims
from app.agents.agent5_apply import run_agent5_apply
from app.agents.graph import build_and_run_preparation_pipeline
from app.agents.resume_parser import parse_resume_to_profile
from app.agents.sources.job_normalizer import normalize_job_type
from app.config import Settings
from app.llm.client import GeminiClient, PIIMasker
from app.models import (
    CandidateProfile,
    ExperienceEntry,
    JobStatus,
    TailoredBullet,
    TailoredExperience,
    TailoredResumeContent,
)
from app.rag.retriever import HybridRAGService
from app.rag.store import VectorStore
from app.storage.csv_store import CSVJobStore


def _make_settings(tmp_path: Path) -> Settings:
    s = Settings(
        data_dir=str(tmp_path / "data"),
        gemini_api_key="",
        adzuna_app_id="",
        adzuna_app_key="",
        reed_api_key="",
        playwright_enabled=False,
        desktop_notifications_enabled=False,
        enable_mock_sources_when_no_keys=True,
    )
    s.ensure_directories()
    return s


def test_pii_masking_roundtrip() -> None:
    masker = PIIMasker()
    raw = "Contact Hemi Bhavsar at hmbhavsar11@gmail.com or +44 7721178101 for details."
    masked = masker.mask(raw, known_values=["Hemi Bhavsar"])
    assert "Hemi Bhavsar" not in masked
    assert "hmbhavsar11@gmail.com" not in masked
    assert "7721178101" not in masked
    assert masker.unmask(masked) == raw


def test_job_type_normalization_all_types() -> None:
    assert normalize_job_type("permanent full_time")[0] == "Permanent"
    assert normalize_job_type("contract 6 months")[0] == "Contract"
    assert normalize_job_type("part-time")[0] == "Part-Time"
    assert normalize_job_type("fixed-term 12 months")[0] == "Fixed-Term"
    assert normalize_job_type("temporary")[0] == "Temporary"
    assert normalize_job_type("internship")[0] == "Internship/Graduate"


def test_csv_dedup_and_atomic_update(tmp_path: Path) -> None:
    store = CSVJobStore(tmp_path / "jobs.csv", tmp_path / "backups")
    jobs = [
        {
            "source": "reed",
            "external_id": "123",
            "profile_name": "AI Engineer",
            "company_name": "Acme UK",
            "location": "London, UK",
            "job_type": "Permanent",
        },
        {
            "source": "adzuna",
            "external_id": "999",
            "profile_name": "AI Engineer",
            "company_name": "Acme UK",
            "location": "London",
            "job_type": "Permanent",
        },
    ]
    added, skipped, rows = store.upsert_jobs(jobs)
    assert added == 1
    assert skipped == 1
    job_id = rows[0]["job_id"]
    updated = store.update_job(job_id, {"status": JobStatus.APPLIED.value, "applied_flag": "YES"})
    assert updated is not None
    assert updated["applied_flag"] == "YES"
    assert updated["status"] == "applied"


def test_claim_verification_flags_fabricated_metrics() -> None:
    profile = CandidateProfile(
        full_name="Test User",
        summary="Cut query latency by 40% using Redis caching.",
        experience=[
            ExperienceEntry(
                role="AI Engineer",
                company="Acme",
                bullets=["Reduced LLM inference latency by 40% with Redis semantic caching."],
            )
        ],
        raw_resume_text="Reduced LLM inference latency by 40% with Redis semantic caching.",
    )
    ok_content = TailoredResumeContent(
        job_id="j1",
        headline="AI Engineer",
        summary="Delivered 40% faster LLM responses.",
        experience=[
            TailoredExperience(
                role="AI Engineer",
                company="Acme",
                bullets=[TailoredBullet(text="Cut latency by 40% using Redis caching.")],
            )
        ],
    )
    passed, warnings = verify_resume_claims(ok_content, profile)
    assert passed is True
    assert warnings == []

    bad_content = ok_content.model_copy(deep=True)
    bad_content.experience[0].bullets.append(TailoredBullet(text="Increased revenue by 93% globally."))
    passed_bad, warnings_bad = verify_resume_claims(bad_content, profile)
    assert passed_bad is False
    assert any("93%" in w for w in warnings_bad)


def test_schedule_hours_every_2h_8_to_18(tmp_path: Path) -> None:
    s = _make_settings(tmp_path)
    assert s.schedule_timezone == "Europe/London"
    assert s.schedule_hours_list == [8, 10, 12, 14, 16, 18]


def test_clean_resume_filename_format() -> None:
    from app.agents.resume_parser import normalize_pdf_text
    from app.docs.resume_renderer import build_resume_stem

    stem = build_resume_stem(
        "Hemi Bhavsar",
        "Senior AI & Data Engineer",
        "Northstar Analytics",
        date_str="2026-12-22",
        template="{candidate}_{company}",
    )
    assert stem == "Hemi_Bhavsar_Northstar_Analytics"

    # Verify PDF ligature normalization fixes black squares (fi, fl, ffi)
    assert normalize_pdf_text("work\ufb02ows, Snow\ufb02ake, uni\ufb01ed, tra\ufb03c") == "workflows, Snowflake, unified, traffic"


def test_end_to_end_5_agent_pipeline_and_hitl_gate(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    csv_store = CSVJobStore(settings.jobs_csv_path, settings.backups_dir)
    llm = GeminiClient(settings)
    vstore = VectorStore(settings.chroma_dir)
    rag = HybridRAGService(vstore, llm)

    # Create sample resume file
    resume_file = tmp_path / "sample_resume.txt"
    resume_file.write_text(
        "Hemi Bhavsar\n"
        "AI & Data Engineer | GenAI & Scalable Data Pipelines\n"
        "Norwich, UK | hmbhavsar11@gmail.com | +44 7721178101 | linkedin.com/in/hemi-bhavsar-4b5a4520a\n"
        "Summary\n"
        "Results-driven AI & Data Engineer with 4.5+ years of experience building RAG pipelines, "
        "LangChain, LangGraph, MCP, AWS Bedrock, Snowflake, dbt, Apache Airflow, PySpark, FastAPI, Redis, pgvector.\n"
        "- Architected RAG pipelines on AWS with PostgreSQL pgvector and LangChain.\n"
        "- Refactored dbt Snowflake models cutting runtime by 80%.\n",
        encoding="utf-8",
    )

    profile = parse_resume_to_profile(resume_file, llm)
    assert len(profile.skills) >= 5
    indexed = rag.index_candidate_profile(profile)
    assert indexed > 0

    # Verify Hybrid RAG retrieval returns relevant chunks
    hits = rag.retrieve("Snowflake dbt optimization", collection="candidate_knowledge", top_k=3)
    assert len(hits) >= 1
    assert any("dbt" in h.text.lower() or "snowflake" in h.text.lower() for h in hits)

    # Run Agents 1 -> 2 -> 3 -> 4 (pauses before Agent 5!)
    state = build_and_run_preparation_pipeline(
        run_id="test_run_1",
        profile=profile,
        settings=settings,
        csv_store=csv_store,
        rag=rag,
        llm=llm,
        max_jobs=3,
        use_mock_if_needed=True,
    )
    assert state["agent1_result"]["added"] == 3
    assert state["agent2_result"]["analyzed_count"] == 3
    assert state["agent3_result"]["tailored_count"] == 3
    assert state["agent4_result"]["prepared_count"] == 3
    assert state["awaiting_human_approval"] is True

    rows = csv_store.read_all()
    first = rows[0]
    assert first["status"] == JobStatus.AWAITING_APPROVAL.value
    assert first["applied_flag"] == "NO"
    assert Path(first["gap_report_md_path"]).exists()
    assert Path(first["gap_report_docx_path"]).exists()
    assert Path(first["tailored_resume_pdf_path"]).exists()
    assert Path(first["prefill_json_path"]).exists()

    # Agent 5 MUST refuse to run without explicit human approval
    blocked = run_agent5_apply(job_id=first["job_id"], settings=settings, csv_store=csv_store)
    assert blocked["ok"] is False
    assert blocked["status"] == "blocked"

    # Simulate human approval in Stage 4 UI
    csv_store.update_job(first["job_id"], {"approved_by_user": "YES", "status": JobStatus.APPROVED.value})
    res = run_agent5_apply(job_id=first["job_id"], settings=settings, csv_store=csv_store)
    assert res["ok"] is True
    assert res["status"] == JobStatus.APPLIED.value

    refreshed = csv_store.get_by_id(first["job_id"])
    assert refreshed is not None
    assert refreshed["applied_flag"] == "YES"
    assert refreshed["applied_at"] != ""


def test_multi_profile_full_isolation(tmp_path: Path) -> None:
    from app.runtime import AppRuntime

    settings = _make_settings(tmp_path)
    rt = AppRuntime(settings)

    # Create 2 completely separate candidate profiles
    prof_a = rt.sqlite_store.create_empty_profile("Alice Engineer")
    prof_b = rt.sqlite_store.create_empty_profile("Bob Analyst")
    assert prof_a.profile_id != prof_b.profile_id

    prof_a.full_name = "Alice Engineer"
    prof_a.skills = ["Python", "LangGraph", "AWS Bedrock"]
    prof_a.right_to_work_uk = "Yes"
    prof_a.summary = "Alice builds multi-agent RAG platforms."
    rt.sqlite_store.save_profile(prof_a, profile_id=prof_a.profile_id)
    rt.rag.index_candidate_profile(prof_a, profile_id=prof_a.profile_id)
    rt.rag.index_approved_qa("Right to work", "Yes - British Citizen", category="right_to_work_uk", profile_id=prof_a.profile_id)

    prof_b.full_name = "Bob Analyst"
    prof_b.skills = ["Tableau", "Excel", "Power BI"]
    prof_b.right_to_work_uk = ""
    prof_b.summary = "Bob specializes in retail BI dashboards."
    rt.sqlite_store.save_profile(prof_b, profile_id=prof_b.profile_id)
    rt.rag.index_candidate_profile(prof_b, profile_id=prof_b.profile_id)

    # Workspaces & CSVs must be strictly separated
    ws_a = rt.get_workspace(prof_a.profile_id)
    ws_b = rt.get_workspace(prof_b.profile_id)
    assert ws_a.jobs_csv_path != ws_b.jobs_csv_path

    ws_a.csv_store.upsert_jobs([{"source": "sample", "external_id": "a1", "profile_name": "AI Engineer", "company_name": "Alpha", "location": "London", "job_type": "Permanent"}])
    ws_b.csv_store.upsert_jobs([{"source": "sample", "external_id": "b1", "profile_name": "BI Analyst", "company_name": "Beta", "location": "Leeds", "job_type": "Contract"}])
    assert len(ws_a.csv_store.read_all()) == 1
    assert ws_a.csv_store.read_all()[0]["company_name"] == "Alpha"
    assert len(ws_b.csv_store.read_all()) == 1
    assert ws_b.csv_store.read_all()[0]["company_name"] == "Beta"

    # RAG candidate_knowledge & qa_memory must NEVER leak across profiles
    hits_a = rt.rag.retrieve("multi-agent RAG", collection="candidate_knowledge", top_k=3, profile_id=prof_a.profile_id)
    hits_b = rt.rag.retrieve("multi-agent RAG", collection="candidate_knowledge", top_k=3, profile_id=prof_b.profile_id)
    assert any("Alice" in h.text or "LangGraph" in h.text for h in hits_a)
    assert all("Alice" not in h.text and "LangGraph" not in h.text for h in hits_b)

    qa_a = rt.rag.retrieve("right to work", collection="qa_memory", top_k=2, profile_id=prof_a.profile_id)
    qa_b = rt.rag.retrieve("right to work", collection="qa_memory", top_k=2, profile_id=prof_b.profile_id)
    assert len(qa_a) == 1
    assert len(qa_b) == 0

    # Notifications scoped by profile_id
    rt.sqlite_store.add_notification(event_type="t", title="A alert", message="for A", profile_id=prof_a.profile_id)
    assert rt.sqlite_store.unread_notification_count(profile_id=prof_a.profile_id) == 1
    assert rt.sqlite_store.unread_notification_count(profile_id=prof_b.profile_id) == 0

