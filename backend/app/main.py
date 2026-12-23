"""FastAPI application for JobHunt AI (Multi-Profile 5-Agent + Hybrid RAG + HITL Approval UI)."""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.agents.agent5_apply import confirm_manual_applied, run_agent5_apply
from app.agents.resume_parser import extract_text_from_file, parse_resume_to_profile
from app.config import PROJECT_ROOT
from app.docs.resume_renderer import build_resume_stem, get_resume_meta_path, render_resume_docx
from app.models import (
    ALL_JOB_TYPES,
    ApprovalRequest,
    CandidateProfile,
    CreateProfileRequest,
    JobStatus,
    PipelineRunRequest,
    PrefillPackage,
    RagQueryRequest,
    TailoredResumeContent,
    utc_now_iso,
)
from app.runtime import AppRuntime, ProfileWorkspace

runtime = AppRuntime()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    runtime.attach_event_loop(asyncio.get_running_loop())
    runtime.start_scheduler()
    yield
    runtime.stop_scheduler()


app = FastAPI(title="JobHunt AI API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _safe_filename(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(name).name)
    return clean or f"upload_{uuid.uuid4().hex[:6]}"


def _active_ctx(requested: Optional[str] = None) -> tuple[str, ProfileWorkspace, Optional[CandidateProfile]]:
    pid = runtime.ensure_active_profile_id(requested)
    ws = runtime.get_workspace(pid)
    profile = runtime.sqlite_store.load_profile(pid)
    return pid, ws, profile


def _clean_resume_filename(row: Dict[str, str], profile: Optional[CandidateProfile], fmt: str) -> str:
    date_part = (row.get("last_updated_at") or row.get("discovered_at") or "")[:10] or None
    stem = build_resume_stem(
        profile.full_name if profile else "Candidate",
        row.get("profile_name", "Role"),
        row.get("company_name", "Company"),
        date_str=date_part,
        template=runtime.settings.resume_filename_template,
        job_id=row.get("job_id", ""),
    )
    return f"{stem}.{fmt}"


def _resolve_resume_meta_path(row: Dict[str, str]) -> Optional[Path]:
    pdf_raw = row.get("tailored_resume_pdf_path") or ""
    if pdf_raw:
        meta = get_resume_meta_path(Path(pdf_raw))
        if meta.exists():
            return meta
        legacy = Path(pdf_raw).with_suffix(".json")
        if legacy.exists():
            return legacy
    docx_raw = row.get("tailored_resume_docx_path") or ""
    if docx_raw:
        legacy = Path(docx_raw).with_suffix(".json")
        if legacy.exists():
            return legacy
    return None


# ============================================================
# Multi-Profile Management
# ============================================================

@app.get("/api/profiles")
def list_profiles() -> Dict[str, Any]:
    active_id = runtime.ensure_active_profile_id()
    return {"active_profile_id": active_id, "profiles": runtime.sqlite_store.list_profiles()}


@app.post("/api/profiles")
def create_profile(req: CreateProfileRequest) -> Dict[str, Any]:
    name = req.display_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Profile name is required.")
    profile = runtime.sqlite_store.create_empty_profile(name)
    runtime.get_workspace(profile.profile_id)
    runtime.broadcast({"type": "profile_switched", "profile_id": profile.profile_id})
    return {
        "profile": profile.model_dump(),
        "active_profile_id": profile.profile_id,
        "profiles": runtime.sqlite_store.list_profiles(),
    }


@app.post("/api/profiles/{profile_id}/activate")
def activate_profile(profile_id: str) -> Dict[str, Any]:
    if not runtime.sqlite_store.profile_exists(profile_id):
        raise HTTPException(status_code=404, detail="Profile not found.")
    runtime.sqlite_store.set_active_profile_id(profile_id)
    runtime.get_workspace(profile_id)
    runtime.broadcast({"type": "profile_switched", "profile_id": profile_id})
    return {
        "active_profile_id": profile_id,
        "profiles": runtime.sqlite_store.list_profiles(),
    }


@app.delete("/api/profiles/{profile_id}")
def delete_profile(profile_id: str) -> Dict[str, Any]:
    if not runtime.sqlite_store.profile_exists(profile_id):
        raise HTTPException(status_code=404, detail="Profile not found.")
    runtime.delete_profile_workspace(profile_id)
    new_active = runtime.ensure_active_profile_id()
    runtime.broadcast({"type": "profile_switched", "profile_id": new_active})
    return {
        "deleted": profile_id,
        "active_profile_id": new_active,
        "profiles": runtime.sqlite_store.list_profiles(),
    }


# ============================================================
# Health, Overview & Live SSE Stream
# ============================================================

@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "gemini_configured": runtime.settings.has_gemini_key,
        "gemini_flash_model": runtime.settings.gemini_flash_model,
        "gemini_pro_model": runtime.settings.gemini_pro_model,
        "gemini_embedding_model": runtime.settings.gemini_embedding_model,
        "adzuna_configured": runtime.settings.has_adzuna_keys,
        "reed_configured": runtime.settings.has_reed_key,
        "public_ats_boards": len(runtime.settings.public_ats_list),
        "smtp_configured": runtime.settings.has_smtp,
        "telegram_configured": runtime.settings.has_telegram,
        "desktop_notifications": runtime.settings.desktop_notifications_enabled,
        "pii_masking_enabled": runtime.settings.pii_masking_enabled,
        "multi_profile_enabled": True,
    }


@app.get("/api/overview")
def get_overview(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, ws, profile = _active_ctx(profile_id)
    rows = ws.csv_store.read_all()
    counts = ws.csv_store.get_summary_counts()
    has_resume = bool(profile and (profile.source_resume_filename or profile.raw_resume_text))

    lifts: List[int] = []
    job_type_breakdown: Dict[str, int] = {}
    for r in rows:
        jt = r.get("job_type") or "Unknown"
        job_type_breakdown[jt] = job_type_breakdown.get(jt, 0) + 1
        try:
            b = int(r.get("ats_score_before") or 0)
            a = int(r.get("ats_score_after") or 0)
            if b > 0 and a > 0:
                lifts.append(a - b)
        except ValueError:
            pass

    return {
        "active_profile_id": pid,
        "profile_loaded": has_resume,
        "profile_name": (profile.full_name or profile.display_name) if profile else "",
        "is_running": runtime.is_running and runtime.active_run_profile_id == pid,
        "any_running": runtime.is_running,
        "active_run_id": runtime.active_run_id,
        "current_stage": runtime.current_stage if runtime.active_run_profile_id == pid else "idle",
        "counts": counts,
        "stage_progress": {
            "stage0_resume": 1 if has_resume else 0,
            "stage1_discovered": len(rows),
            "stage2_analyzed": sum(1 for r in rows if r.get("gap_report_md_path")),
            "stage3_resumes_ready": sum(1 for r in rows if r.get("tailored_resume_pdf_path")),
            "stage4_awaiting_approval": counts.get(JobStatus.AWAITING_APPROVAL.value, 0),
            "stage5_applied": counts.get(JobStatus.APPLIED.value, 0),
            "stage5_manual": counts.get(JobStatus.NEEDS_MANUAL_ACTION.value, 0),
        },
        "avg_ats_lift": round(sum(lifts) / len(lifts), 1) if lifts else 0.0,
        "job_type_breakdown": job_type_breakdown,
        "recurring_gaps": runtime.rag.get_recurring_gaps(top_n=8, profile_id=pid),
        "rag_stats": runtime.rag.get_stats(profile_id=pid),
        "scheduler": runtime.get_scheduler_status(),
        "unread_notifications": runtime.sqlite_store.unread_notification_count(profile_id=pid),
        "recent_runs": runtime.sqlite_store.list_runs(limit=6, profile_id=pid),
        "profiles": runtime.sqlite_store.list_profiles(),
    }


@app.get("/api/events/stream")
async def sse_stream():
    queue = runtime.subscribe()

    async def event_gen():
        try:
            pid = runtime.ensure_active_profile_id()
            init_payload = {
                "type": "connected",
                "profile_id": pid,
                "is_running": runtime.is_running,
                "stage": runtime.current_stage,
                "unread_notifications": runtime.sqlite_store.unread_notification_count(profile_id=pid),
            }
            yield f"data: {json.dumps(init_payload)}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            runtime.unsubscribe(queue)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


# ============================================================
# Stage 0: Resume Upload, Profile & RAG Knowledge Base
# ============================================================

@app.get("/api/profile")
def get_profile(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, profile = _active_ctx(profile_id)
    return {
        "active_profile_id": pid,
        "profile": profile.model_dump() if profile else None,
        "all_job_types": ALL_JOB_TYPES,
        "knowledge_docs": runtime.sqlite_store.list_knowledge_docs(profile_id=pid),
        "rag_stats": runtime.rag.get_stats(profile_id=pid),
    }


@app.post("/api/profile/upload-resume")
async def upload_resume(
    file: UploadFile = File(...),
    profile_id: Optional[str] = Form(None),
) -> Dict[str, Any]:
    pid, ws, existing = _active_ctx(profile_id)
    filename = _safe_filename(file.filename or "resume.pdf")
    if Path(filename).suffix.lower() not in {".pdf", ".docx", ".txt", ".md"}:
        raise HTTPException(status_code=400, detail="Unsupported file format. Upload PDF, DOCX, TXT, or MD.")

    dest = ws.uploads_dir / f"base_{filename}"
    dest.write_bytes(await file.read())

    # Only preserve saved preferences when re-uploading for the SAME person who already has a resume
    preserve_existing = existing if (existing and existing.raw_resume_text) else None
    profile = parse_resume_to_profile(dest, runtime.llm, existing_profile=preserve_existing)
    profile.profile_id = pid
    if existing and existing.display_name and existing.display_name not in {"Default Candidate", "New Candidate"}:
        profile.display_name = existing.display_name
    else:
        profile.display_name = profile.full_name or pid
    runtime.sqlite_store.save_profile(profile, profile_id=pid)

    chunk_count = runtime.rag.index_candidate_profile(profile, doc_id="base_resume", profile_id=pid)
    runtime.sqlite_store.record_knowledge_doc(
        doc_id=f"{pid}__base_resume",
        filename=filename,
        doc_type="resume",
        chunk_count=chunk_count,
        content_hash=str(len(profile.raw_resume_text)),
        profile_id=pid,
    )

    runtime.notifier.notify(
        event_type="resume_indexed",
        title=f"{profile.display_name}: Resume indexed",
        message=f"Extracted {len(profile.skills)} skills and indexed {chunk_count} verified chunks from {filename}.",
        severity="success",
        link_path="/profile",
        profile_id=pid,
        desktop_toast=False,
    )
    return {
        "profile": profile.model_dump(),
        "chunks_indexed": chunk_count,
        "profiles": runtime.sqlite_store.list_profiles(),
    }


@app.put("/api/profile")
def update_profile(profile: CandidateProfile, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id or profile.profile_id)
    profile.profile_id = pid
    runtime.sqlite_store.save_profile(profile, profile_id=pid)
    chunks = runtime.rag.index_candidate_profile(profile, doc_id="base_resume", profile_id=pid)
    return {
        "profile": profile.model_dump(),
        "chunks_indexed": chunks,
        "profiles": runtime.sqlite_store.list_profiles(),
    }


@app.post("/api/rag/upload-doc")
async def upload_knowledge_doc(
    file: UploadFile = File(...),
    doc_type: str = Form("project_note"),
    profile_id: Optional[str] = Form(None),
) -> Dict[str, Any]:
    pid, ws, _ = _active_ctx(profile_id)
    filename = _safe_filename(file.filename or "notes.md")
    dest = ws.uploads_dir / f"note_{uuid.uuid4().hex[:6]}_{filename}"
    dest.write_bytes(await file.read())
    text = extract_text_from_file(dest)
    doc_id = f"doc_{uuid.uuid4().hex[:8]}"
    count = runtime.rag.index_extra_document(text, doc_id=doc_id, doc_type=doc_type, filename=filename, profile_id=pid)
    runtime.sqlite_store.record_knowledge_doc(
        f"{pid}__{doc_id}", filename, doc_type, count, str(len(text)), profile_id=pid
    )
    return {
        "doc_id": doc_id,
        "filename": filename,
        "chunks_indexed": count,
        "rag_stats": runtime.rag.get_stats(profile_id=pid),
    }


@app.post("/api/rag/reindex")
def reindex_rag(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, ws, profile = _active_ctx(profile_id)
    c_chunks = (
        runtime.rag.index_candidate_profile(profile, doc_id="base_resume", profile_id=pid) if profile else 0
    )
    jd_chunks = 0
    for row in ws.csv_store.read_all():
        jd_chunks += runtime.rag.index_job(row, profile_id=pid)
    return {
        "candidate_chunks": c_chunks,
        "job_chunks": jd_chunks,
        "rag_stats": runtime.rag.get_stats(profile_id=pid),
    }


@app.post("/api/rag/search")
def rag_search(req: RagQueryRequest, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    where = {"job_id": req.job_id} if req.job_id else None
    hits = runtime.rag.retrieve(
        req.query, collection=req.collection, top_k=req.top_k, where=where, profile_id=pid
    )
    return {"hits": [h.model_dump() for h in hits], "rag_stats": runtime.rag.get_stats(profile_id=pid)}


@app.get("/api/rag/stats")
def rag_stats(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    return {
        "stats": runtime.rag.get_stats(profile_id=pid),
        "recurring_gaps": runtime.rag.get_recurring_gaps(top_n=10, profile_id=pid),
        "docs": runtime.sqlite_store.list_knowledge_docs(profile_id=pid),
    }


# ============================================================
# Pipeline Trigger, Logs & Runs
# ============================================================

@app.post("/api/pipeline/run")
def run_pipeline(req: PipelineRunRequest, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid = runtime.ensure_active_profile_id(profile_id)
    run_id = runtime.trigger_pipeline_background(
        profile_id=pid,
        trigger_source="manual",
        max_jobs=req.max_jobs,
        use_mock_if_needed=req.use_mock_if_needed,
        stop_after_stage=req.stop_after_stage,
        target_job_ids=req.job_ids,
    )
    if run_id is None:
        if runtime.is_running:
            raise HTTPException(status_code=409, detail="Pipeline is already running.")
        raise HTTPException(status_code=400, detail="Upload a resume in Stage 0 for this profile first.")
    return {"started": True, "run_id": run_id, "profile_id": pid}


@app.get("/api/pipeline/runs")
def list_runs(limit: int = 25, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    return {
        "is_running": runtime.is_running and runtime.active_run_profile_id == pid,
        "current_stage": runtime.current_stage if runtime.active_run_profile_id == pid else "idle",
        "runs": runtime.sqlite_store.list_runs(limit=limit, profile_id=pid),
    }


@app.get("/api/pipeline/logs")
def list_logs(
    run_id: Optional[str] = None, limit: int = 120, profile_id: Optional[str] = Query(None)
) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    return {"logs": runtime.sqlite_store.list_run_logs(run_id=run_id, limit=limit, profile_id=pid)}


# ============================================================
# Stage 1: Jobs (per-profile jobs.csv)
# ============================================================

@app.get("/api/jobs")
def list_jobs(
    status: Optional[str] = Query(None),
    job_type: Optional[str] = Query(None),
    work_mode: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    profile_id: Optional[str] = Query(None),
) -> Dict[str, Any]:
    _, ws, _ = _active_ctx(profile_id)
    rows = ws.csv_store.read_all()
    if status:
        rows = [r for r in rows if r.get("status") == status]
    if job_type:
        rows = [r for r in rows if r.get("job_type") == job_type]
    if work_mode:
        rows = [r for r in rows if r.get("work_mode") == work_mode]
    if search:
        s = search.lower()
        rows = [
            r
            for r in rows
            if s in (r.get("profile_name") or "").lower()
            or s in (r.get("company_name") or "").lower()
            or s in (r.get("location") or "").lower()
            or s in (r.get("job_description") or "").lower()
        ]
    rows.sort(key=lambda r: int(r.get("match_score") or 0), reverse=True)
    return {"jobs": rows, "counts": ws.csv_store.get_summary_counts()}


@app.get("/api/jobs/export-csv")
def export_csv(profile_id: Optional[str] = Query(None)):
    pid, ws, _ = _active_ctx(profile_id)
    if not ws.jobs_csv_path.exists():
        raise HTTPException(status_code=404, detail="jobs.csv not yet created.")
    return FileResponse(ws.jobs_csv_path, media_type="text/csv", filename=f"{pid}_jobs.csv")


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    _, ws, _ = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"job": row}


@app.post("/api/jobs/{job_id}/skip")
def skip_job(job_id: str, reason: str = "Skipped by user", profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, ws, _ = _active_ctx(profile_id)
    updated = ws.csv_store.update_job(job_id, {"status": JobStatus.SKIPPED.value, "error_or_notes": reason})
    if not updated:
        raise HTTPException(status_code=404, detail="Job not found.")
    runtime.sqlite_store.record_approval_audit(job_id, "skipped", reason, profile_id=pid)
    runtime.broadcast({"type": "counts_updated", "profile_id": pid, "counts": ws.csv_store.get_summary_counts()})
    return {"job": updated}


# ============================================================
# Stage 2: Gap Reports
# ============================================================

@app.get("/api/gap-reports")
def list_gap_reports(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    _, ws, _ = _active_ctx(profile_id)
    rows = [r for r in ws.csv_store.read_all() if r.get("gap_report_md_path")]
    return {"reports": rows}


@app.get("/api/gap-reports/{job_id}")
def get_gap_report(job_id: str, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    _, ws, _ = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row or not row.get("gap_report_md_path"):
        raise HTTPException(status_code=404, detail="Gap report not found for this job.")
    md_path = Path(row["gap_report_md_path"])
    content = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
    return {"job": row, "markdown": content}


@app.get("/api/gap-reports/{job_id}/download")
def download_gap_docx(job_id: str, profile_id: Optional[str] = Query(None)):
    _, ws, _ = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row or not row.get("gap_report_docx_path"):
        raise HTTPException(status_code=404, detail="Gap report DOCX not found.")
    p = Path(row["gap_report_docx_path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="File missing on disk.")
    return FileResponse(p, filename=p.name)


# ============================================================
# Stage 3: Tailored Resumes
# ============================================================

@app.get("/api/resumes")
def list_tailored_resumes(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    _, ws, _ = _active_ctx(profile_id)
    rows = [r for r in ws.csv_store.read_all() if r.get("tailored_resume_pdf_path")]
    return {"resumes": rows}


@app.get("/api/resumes/{job_id}")
def get_tailored_resume_detail(job_id: str, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    _, ws, profile = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row or not (row.get("tailored_resume_pdf_path") or row.get("tailored_resume_docx_path")):
        raise HTTPException(status_code=404, detail="Tailored resume not found.")
    diff_path = _resolve_resume_meta_path(row)
    diff = json.loads(diff_path.read_text(encoding="utf-8")) if diff_path and diff_path.exists() else None
    return {
        "job": row,
        "tailored": diff,
        "formatted_filename": _clean_resume_filename(row, profile, "pdf"),
        "candidate": (
            {
                "full_name": profile.full_name,
                "email": profile.email,
                "phone": profile.phone,
                "location": profile.location,
                "linkedin_url": profile.linkedin_url,
                "github_url": profile.github_url,
                "portfolio_url": profile.portfolio_url,
            }
            if profile
            else None
        ),
        "base_summary": profile.summary if profile else "",
        "base_skills": profile.skills if profile else [],
    }


@app.get("/api/resumes/{job_id}/preview-pdf")
def preview_tailored_resume_pdf(job_id: str, profile_id: Optional[str] = Query(None)):
    _, ws, profile = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row:
        raise HTTPException(status_code=404, detail="Job not found.")
    raw_path = row.get("tailored_resume_pdf_path") or ""
    if not raw_path or not Path(raw_path).exists():
        raise HTTPException(status_code=404, detail="Tailored PDF file not found.")
    clean_name = _clean_resume_filename(row, profile, "pdf")
    return FileResponse(
        Path(raw_path),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{clean_name}"'},
    )


@app.get("/api/resumes/{job_id}/download/{fmt}")
def download_tailored_resume(job_id: str, fmt: str, profile_id: Optional[str] = Query(None)):
    _, ws, profile = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row:
        raise HTTPException(status_code=404, detail="Job not found.")
    if fmt not in {"pdf", "docx"}:
        raise HTTPException(status_code=400, detail="Unsupported format.")
    clean_name = _clean_resume_filename(row, profile, fmt)

    if fmt == "pdf":
        raw_path = row.get("tailored_resume_pdf_path") or ""
        if not raw_path or not Path(raw_path).exists():
            raise HTTPException(status_code=404, detail="Tailored PDF file not found.")
        return FileResponse(Path(raw_path), media_type="application/pdf", filename=clean_name)

    raw_docx = row.get("tailored_resume_docx_path") or ""
    if raw_docx and Path(raw_docx).exists():
        p = Path(raw_docx)
    else:
        meta_path = _resolve_resume_meta_path(row)
        if not meta_path or not profile:
            raise HTTPException(status_code=404, detail="Resume metadata not found to build DOCX.")
        content = TailoredResumeContent.model_validate_json(meta_path.read_text(encoding="utf-8"))
        tmp_docx = Path(tempfile.gettempdir()) / clean_name
        render_resume_docx(profile, content, tmp_docx)
        p = tmp_docx

    media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(p, media_type=media, filename=clean_name)


# ============================================================
# Stage 4: Prefilled Forms & Human-in-the-Loop Approval Gate
# ============================================================

@app.get("/api/prefills")
def list_prefills(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    _, ws, _ = _active_ctx(profile_id)
    rows = ws.csv_store.read_all()
    items: List[Dict[str, Any]] = []
    for r in rows:
        p_raw = r.get("prefill_json_path") or ""
        if p_raw and Path(p_raw).exists():
            try:
                pkg = json.loads(Path(p_raw).read_text(encoding="utf-8"))
                items.append({"job": r, "prefill": pkg})
            except Exception:
                continue
    items.sort(key=lambda x: 0 if x["job"].get("status") == JobStatus.AWAITING_APPROVAL.value else 1)
    return {"items": items}


@app.get("/api/prefills/{job_id}/screenshot")
def get_prefill_screenshot(job_id: str, profile_id: Optional[str] = Query(None)):
    _, ws, _ = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row or not row.get("prefill_screenshot_path"):
        raise HTTPException(status_code=404, detail="No preview screenshot available.")
    p = Path(row["prefill_screenshot_path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="Screenshot file missing.")
    return FileResponse(p, media_type="image/png")


@app.put("/api/prefills/{job_id}")
def save_prefill_draft(job_id: str, req: ApprovalRequest, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    _, ws, _ = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row or not row.get("prefill_json_path"):
        raise HTTPException(status_code=404, detail="Prefill package not found.")
    p = Path(row["prefill_json_path"])
    pkg = PrefillPackage.model_validate_json(p.read_text(encoding="utf-8"))
    if req.fields is not None:
        pkg.fields = req.fields
        for f in pkg.fields:
            if f.value.strip() and f.status == "needs_user_input":
                f.status = "prefilled"
    if req.cover_letter is not None:
        pkg.cover_letter = req.cover_letter
    pkg.needs_user_input_count = sum(1 for f in pkg.fields if f.status == "needs_user_input" and f.required)
    p.write_text(pkg.model_dump_json(indent=2), encoding="utf-8")
    ws.csv_store.update_job(job_id, {"needs_user_input_count": pkg.needs_user_input_count})
    return {"prefill": pkg.model_dump()}


@app.post("/api/approval/{job_id}/approve")
def approve_and_run_agent5(
    job_id: str, req: ApprovalRequest, profile_id: Optional[str] = Query(None)
) -> Dict[str, Any]:
    if not req.agreed:
        raise HTTPException(
            status_code=400,
            detail="You must check the human-in-the-loop agreement box before Agent 5 can proceed.",
        )

    pid, ws, _ = _active_ctx(profile_id)
    row = ws.csv_store.get_by_id(job_id)
    if not row or not row.get("prefill_json_path"):
        raise HTTPException(status_code=404, detail="Prefill package not found.")

    p = Path(row["prefill_json_path"])
    pkg = PrefillPackage.model_validate_json(p.read_text(encoding="utf-8"))
    if req.fields is not None:
        pkg.fields = req.fields
    if req.cover_letter is not None:
        pkg.cover_letter = req.cover_letter

    approved_ts = utc_now_iso()
    pkg.approved_by_user = True
    pkg.approved_at = approved_ts
    pkg.needs_user_input_count = sum(1 for f in pkg.fields if not f.value.strip() and f.required)
    p.write_text(pkg.model_dump_json(indent=2), encoding="utf-8")

    # Feedback loop strictly scoped to this profile_id
    if req.save_answers_to_rag:
        for f in pkg.fields:
            if f.field_key in {"right_to_work_uk", "visa_sponsorship", "notice_period", "salary_expectation"} and f.value.strip():
                runtime.rag.index_approved_qa(
                    f.label, f.value, category=f.field_key, portal_category=pkg.portal_category, profile_id=pid
                )

    ws.csv_store.update_job(
        job_id,
        {
            "approved_by_user": "YES",
            "approved_at": approved_ts,
            "status": JobStatus.APPROVED.value,
            "needs_user_input_count": pkg.needs_user_input_count,
        },
    )
    runtime.sqlite_store.record_approval_audit(
        job_id,
        "approved",
        f"User approved prefill and triggered Agent 5 ({pkg.profile_name} @ {pkg.company_name}).",
        profile_id=pid,
    )

    result = run_agent5_apply(
        job_id=job_id,
        settings=runtime.settings,
        csv_store=ws.csv_store,
        preferred_mode=req.preferred_mode,
        log_cb=lambda m: runtime.broadcast(
            {"type": "log", "profile_id": pid, "data": {"stage": "agent5", "level": "INFO", "message": m, "created_at": utc_now_iso()}}
        ),
    )

    updated = ws.csv_store.get_by_id(job_id)
    runtime.notifier.notify(
        event_type="agent5_result",
        title=(
            f"Applied: {pkg.profile_name}"
            if result.get("status") == JobStatus.APPLIED.value
            else f"Action needed: {pkg.profile_name}"
        ),
        message=result.get("message", ""),
        severity="success" if result.get("status") == JobStatus.APPLIED.value else "warning",
        link_path="/applied",
        job_id=job_id,
        profile_id=pid,
        desktop_toast=(result.get("status") != JobStatus.APPLIED.value),
    )
    runtime.broadcast({"type": "counts_updated", "profile_id": pid, "counts": ws.csv_store.get_summary_counts()})
    return {"result": result, "job": updated}


# ============================================================
# Stage 5: Applied Jobs, Retry & Manual Confirmation
# ============================================================

@app.post("/api/applied/{job_id}/confirm")
def confirm_applied_endpoint(
    job_id: str,
    confirmation_ref: str = "",
    notes: str = "",
    profile_id: Optional[str] = Query(None),
) -> Dict[str, Any]:
    pid, ws, _ = _active_ctx(profile_id)
    updated = confirm_manual_applied(
        job_id=job_id, csv_store=ws.csv_store, confirmation_ref=confirmation_ref, notes=notes
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Job not found.")
    runtime.sqlite_store.record_approval_audit(
        job_id, "confirmed_applied", notes or "Confirmed manually by user.", profile_id=pid
    )
    runtime.broadcast({"type": "counts_updated", "profile_id": pid, "counts": ws.csv_store.get_summary_counts()})
    return {"job": updated}


@app.post("/api/applied/{job_id}/retry")
def retry_agent5(job_id: str, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, ws, _ = _active_ctx(profile_id)
    result = run_agent5_apply(job_id=job_id, settings=runtime.settings, csv_store=ws.csv_store)
    runtime.broadcast({"type": "counts_updated", "profile_id": pid, "counts": ws.csv_store.get_summary_counts()})
    return {"result": result, "job": ws.csv_store.get_by_id(job_id)}


@app.get("/api/applied/audit")
def get_approval_audit(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    return {"audit": runtime.sqlite_store.list_approval_audit(limit=100, profile_id=pid)}


# ============================================================
# Notifications & Scheduler
# ============================================================

@app.get("/api/notifications")
def list_notifications(limit: int = 50, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    items = runtime.sqlite_store.list_notifications(limit=limit, profile_id=pid)
    return {
        "notifications": [n.model_dump() for n in items],
        "unread_count": runtime.sqlite_store.unread_notification_count(profile_id=pid),
    }


@app.post("/api/notifications/{notification_id}/read")
def mark_read(notification_id: int, profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    runtime.sqlite_store.mark_notification_read(notification_id)
    return {"unread_count": runtime.sqlite_store.unread_notification_count(profile_id=pid)}


@app.post("/api/notifications/read-all")
def mark_all_read(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    runtime.sqlite_store.mark_all_notifications_read(profile_id=pid)
    return {"unread_count": 0}


@app.delete("/api/notifications")
def clear_all_notifications(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    runtime.sqlite_store.clear_notifications(profile_id=pid)
    return {"unread_count": 0}


@app.post("/api/notifications/test")
def test_notification(profile_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    pid, _, _ = _active_ctx(profile_id)
    item = runtime.notifier.notify(
        event_type="test",
        title="JobHunt AI Test Alert",
        message="Windows laptop toast & in-UI notification center are working properly.",
        severity="success",
        link_path="/approval",
        profile_id=pid,
        desktop_toast=True,
    )
    return {"notification": item.model_dump()}


@app.get("/api/scheduler/status")
def scheduler_status() -> Dict[str, Any]:
    return runtime.get_scheduler_status()


@app.post("/api/scheduler/toggle")
def toggle_scheduler(enabled: bool = Query(...)) -> Dict[str, Any]:
    runtime.set_scheduler_enabled(enabled)
    return runtime.get_scheduler_status()


# Serve built React frontend in production mode
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        target = FRONTEND_DIST / full_path
        if full_path and target.is_file():
            return FileResponse(target)
        return FileResponse(FRONTEND_DIST / "index.html")
