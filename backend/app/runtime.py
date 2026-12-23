"""Shared runtime container: multi-profile workspaces, legacy migration, RAG, SSE bus, and APScheduler."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from app.agents.graph import build_and_run_preparation_pipeline
from app.config import Settings, get_settings
from app.llm.client import GeminiClient
from app.models import utc_now_iso
from app.notifications import NotificationService
from app.rag.retriever import HybridRAGService
from app.rag.store import VectorStore
from app.storage.csv_store import CSVJobStore
from app.storage.sqlite_store import SQLiteStateStore

logger = logging.getLogger(__name__)


@dataclass
class ProfileWorkspace:
    """Completely isolated filesystem workspace & CSVJobStore for a single candidate profile."""

    profile_id: str
    root_dir: Path
    uploads_dir: Path
    backups_dir: Path
    gap_reports_dir: Path
    tailored_resumes_dir: Path
    prefills_dir: Path
    jobs_csv_path: Path
    csv_store: CSVJobStore


class AppRuntime:
    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.settings.ensure_directories()

        self.sqlite_store = SQLiteStateStore(self.settings.sqlite_db_path)
        self.llm = GeminiClient(self.settings)
        self.vector_store = VectorStore(self.settings.chroma_dir)
        self.rag = HybridRAGService(self.vector_store, self.llm)

        self._ws_cache: Dict[str, ProfileWorkspace] = {}
        self._ws_lock = threading.Lock()

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._subscribers: List[asyncio.Queue[Dict[str, Any]]] = []
        self._sub_lock = threading.Lock()

        self.notifier = NotificationService(self.settings, self.sqlite_store, sse_broadcast=self.broadcast)

        self._run_lock = threading.Lock()
        self.is_running = False
        self.active_run_id: Optional[str] = None
        self.active_run_profile_id: Optional[str] = None
        self.current_stage: str = "idle"
        self.scheduler: Any = None
        self.scheduler_enabled = bool(self.settings.scheduler_enabled)

        # Safe one-time migration from legacy single-profile layout into data/profiles/<profile_id>/
        self._migrate_legacy_single_profile_if_needed()

    def _migrate_legacy_single_profile_if_needed(self) -> None:
        if self.sqlite_store.list_profiles():
            return
        legacy = self.sqlite_store.get_kv("candidate_profile")
        if not legacy:
            return

        from app.models import CandidateProfile

        raw_name = legacy.get("full_name") or "Candidate"
        slug = re.sub(r"[^a-z0-9]+", "_", raw_name.lower()).strip("_")[:24] or "candidate"
        pid = slug
        legacy["profile_id"] = pid
        legacy["display_name"] = raw_name

        ws = self.get_workspace(pid)

        def _remap_path(raw: str, old_dir: Path, new_dir: Path) -> str:
            if not raw:
                return ""
            try:
                p = Path(raw)
                if p.exists():
                    rel = p.relative_to(old_dir)
                    dst = new_dir / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists():
                        shutil.copy2(p, dst)
                    return str(dst)
            except Exception:
                pass
            return raw

        # Copy legacy directories into profile workspace (non-destructive copy first, then rewrite paths)
        for old_dir, new_dir in [
            (self.settings.uploads_dir, ws.uploads_dir),
            (self.settings.backups_dir, ws.backups_dir),
            (self.settings.gap_reports_dir, ws.gap_reports_dir),
            (self.settings.tailored_resumes_dir, ws.tailored_resumes_dir),
            (self.settings.prefills_dir, ws.prefills_dir),
        ]:
            if old_dir.exists():
                for src in old_dir.rglob("*"):
                    if src.is_file() and src.name != ".gitkeep":
                        rel = src.relative_to(old_dir)
                        dst = new_dir / rel
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        if not dst.exists():
                            shutil.copy2(src, dst)

        if legacy.get("source_resume_path"):
            legacy["source_resume_path"] = _remap_path(
                legacy["source_resume_path"], self.settings.uploads_dir, ws.uploads_dir
            )

        profile = CandidateProfile.model_validate(legacy)
        self.sqlite_store.save_profile(profile, profile_id=pid)
        self.sqlite_store.set_active_profile_id(pid)
        self.sqlite_store.reassign_legacy_records(pid)

        # Migrate jobs.csv rows with remapped artifact paths
        if self.settings.jobs_csv_path.exists():
            legacy_csv = CSVJobStore(self.settings.jobs_csv_path, self.settings.backups_dir)
            rows = legacy_csv.read_all()
            remapped_rows: List[Dict[str, Any]] = []
            for r in rows:
                r["gap_report_md_path"] = _remap_path(r.get("gap_report_md_path", ""), self.settings.gap_reports_dir, ws.gap_reports_dir)
                r["gap_report_docx_path"] = _remap_path(r.get("gap_report_docx_path", ""), self.settings.gap_reports_dir, ws.gap_reports_dir)
                r["tailored_resume_pdf_path"] = _remap_path(r.get("tailored_resume_pdf_path", ""), self.settings.tailored_resumes_dir, ws.tailored_resumes_dir)
                r["tailored_resume_docx_path"] = _remap_path(r.get("tailored_resume_docx_path", ""), self.settings.tailored_resumes_dir, ws.tailored_resumes_dir)
                r["prefill_json_path"] = _remap_path(r.get("prefill_json_path", ""), self.settings.prefills_dir, ws.prefills_dir)
                r["prefill_screenshot_path"] = _remap_path(r.get("prefill_screenshot_path", ""), self.settings.prefills_dir, ws.prefills_dir)
                remapped_rows.append(r)

                # Keep prefill JSON pointing to remapped resume path
                if r["prefill_json_path"] and Path(r["prefill_json_path"]).exists():
                    try:
                        pj = json.loads(Path(r["prefill_json_path"]).read_text(encoding="utf-8"))
                        pj["resume_pdf_path"] = r["tailored_resume_pdf_path"]
                        pj["resume_docx_path"] = r["tailored_resume_docx_path"]
                        for f in pj.get("fields", []):
                            if f.get("field_key") == "resume_attachment":
                                f["value"] = r["tailored_resume_pdf_path"]
                        Path(r["prefill_json_path"]).write_text(json.dumps(pj, indent=2), encoding="utf-8")
                    except Exception:
                        pass

            if remapped_rows:
                ws.csv_store.upsert_jobs(remapped_rows)

        # Re-index candidate & jobs into profile-scoped RAG namespaces
        try:
            self.rag.index_candidate_profile(profile, doc_id="base_resume", profile_id=pid)
            for row in ws.csv_store.read_all():
                self.rag.index_job(row, profile_id=pid)
        except Exception as exc:
            logger.warning("RAG migration re-index warning: %s", exc)

        logger.info("Migrated legacy single profile into isolated workspace: %s", ws.root_dir)

    def get_workspace(self, profile_id: str) -> ProfileWorkspace:
        with self._ws_lock:
            if profile_id in self._ws_cache:
                return self._ws_cache[profile_id]
            root = self.settings.profiles_dir / profile_id
            ws = ProfileWorkspace(
                profile_id=profile_id,
                root_dir=root,
                uploads_dir=root / "uploads",
                backups_dir=root / "backups",
                gap_reports_dir=root / "gap_reports",
                tailored_resumes_dir=root / "tailored_resumes",
                prefills_dir=root / "prefills",
                jobs_csv_path=root / "jobs.csv",
                csv_store=CSVJobStore(root / "jobs.csv", root / "backups"),
            )
            for d in (
                ws.root_dir,
                ws.uploads_dir,
                ws.backups_dir,
                ws.gap_reports_dir,
                ws.tailored_resumes_dir,
                ws.prefills_dir,
            ):
                d.mkdir(parents=True, exist_ok=True)
            self._ws_cache[profile_id] = ws
            return ws

    def resolve_profile_id(self, requested: Optional[str] = None) -> Optional[str]:
        if requested and self.sqlite_store.profile_exists(requested):
            return requested
        return self.sqlite_store.get_active_profile_id()

    def ensure_active_profile_id(self, requested: Optional[str] = None) -> str:
        pid = self.resolve_profile_id(requested)
        if pid:
            return pid
        created = self.sqlite_store.create_empty_profile("Default Candidate", profile_id="default")
        self.get_workspace(created.profile_id)
        return created.profile_id

    def delete_profile_workspace(self, profile_id: str) -> None:
        with self._ws_lock:
            self._ws_cache.pop(profile_id, None)
        self.rag.delete_profile_vectors(profile_id)
        self.sqlite_store.delete_profile(profile_id)
        root = self.settings.profiles_dir / profile_id
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)

    # --- SSE Event Bus ---

    def attach_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue[Dict[str, Any]]:
        q: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=200)
        with self._sub_lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[Dict[str, Any]]) -> None:
        with self._sub_lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def broadcast(self, event: Dict[str, Any]) -> None:
        event.setdefault("timestamp", utc_now_iso())
        with self._sub_lock:
            subs = list(self._subscribers)
        for q in subs:
            if self._loop and self._loop.is_running():
                def _put(queue: asyncio.Queue[Dict[str, Any]] = q, payload: Dict[str, Any] = event) -> None:
                    try:
                        queue.put_nowait(payload)
                    except asyncio.QueueFull:
                        pass
                self._loop.call_soon_threadsafe(_put)

    # --- Scheduler (every 2 hours daily, 08:00-18:00 Europe/London) ---

    def start_scheduler(self) -> None:
        if self.scheduler is not None:
            return
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
            from apscheduler.triggers.cron import CronTrigger

            tz = ZoneInfo(self.settings.schedule_timezone)
            hours_expr = ",".join(str(h) for h in self.settings.schedule_hours_list)
            self.scheduler = BackgroundScheduler(timezone=tz)
            trigger = CronTrigger(hour=hours_expr, minute=0, timezone=tz)
            self.scheduler.add_job(
                func=lambda: self.trigger_pipeline_background(trigger_source="scheduled"),
                trigger=trigger,
                id="jobhunt_2h_cycle",
                replace_existing=True,
                max_instances=1,
            )
            self.scheduler.start()
            if not self.scheduler_enabled:
                self.scheduler.pause_job("jobhunt_2h_cycle")
            logger.info("Scheduler initialized for %s at hours [%s].", self.settings.schedule_timezone, hours_expr)
        except Exception as exc:
            logger.warning("Scheduler failed to start: %s", exc)

    def stop_scheduler(self) -> None:
        if self.scheduler is not None:
            try:
                self.scheduler.shutdown(wait=False)
            except Exception:
                pass
            self.scheduler = None

    def set_scheduler_enabled(self, enabled: bool) -> None:
        self.scheduler_enabled = enabled
        if self.scheduler is not None:
            job = self.scheduler.get_job("jobhunt_2h_cycle")
            if job is not None:
                if enabled:
                    self.scheduler.resume_job("jobhunt_2h_cycle")
                else:
                    self.scheduler.pause_job("jobhunt_2h_cycle")

    def get_scheduler_status(self) -> Dict[str, Any]:
        tz = ZoneInfo(self.settings.schedule_timezone)
        now_local = datetime.now(tz)
        next_run = ""
        if self.scheduler is not None:
            job = self.scheduler.get_job("jobhunt_2h_cycle")
            if job is not None and job.next_run_time is not None:
                next_run = job.next_run_time.isoformat()
        return {
            "enabled": self.scheduler_enabled,
            "timezone": self.settings.schedule_timezone,
            "hours": self.settings.schedule_hours_list,
            "current_local_time": now_local.isoformat(),
            "next_run_time": next_run,
            "window_label": "Every 2 hours, 08:00 - 18:00 UK time",
        }

    # --- Pipeline Execution (scoped to target profile_id) ---

    def trigger_pipeline_background(
        self,
        *,
        profile_id: Optional[str] = None,
        trigger_source: str = "manual",
        max_jobs: int = 10,
        use_mock_if_needed: bool = True,
        stop_after_stage: Optional[str] = None,
        target_job_ids: Optional[List[str]] = None,
    ) -> Optional[str]:
        if not self._run_lock.acquire(blocking=False):
            return None

        pid = self.resolve_profile_id(profile_id)
        profile = self.sqlite_store.load_profile(pid) if pid else None
        if not pid or profile is None or not (profile.source_resume_filename or profile.raw_resume_text):
            self._run_lock.release()
            self.notifier.notify(
                event_type="missing_profile",
                title="Upload a resume first",
                message="Please upload a PDF or DOCX resume in Stage 0 for this profile before running the pipeline.",
                severity="warning",
                link_path="/profile",
                profile_id=pid or "default",
                desktop_toast=(trigger_source == "scheduled"),
            )
            return None

        ws = self.get_workspace(pid)
        run_id = f"run_{uuid.uuid4().hex[:8]}"
        self.is_running = True
        self.active_run_id = run_id
        self.active_run_profile_id = pid
        self.current_stage = "agent1"
        self.sqlite_store.create_run(run_id, trigger_source=trigger_source, profile_id=pid)
        self.broadcast({"type": "pipeline_state", "is_running": True, "run_id": run_id, "profile_id": pid, "stage": "agent1"})

        def _worker() -> None:
            try:
                def on_event(stage: str, msg: str, level: str = "INFO") -> None:
                    self.current_stage = stage
                    self.sqlite_store.update_run(run_id, current_stage=stage)
                    entry = self.sqlite_store.add_run_log(run_id, stage, msg, level, profile_id=pid)
                    self.broadcast({"type": "log", "profile_id": pid, "data": entry})
                    self.broadcast({"type": "pipeline_state", "is_running": True, "run_id": run_id, "profile_id": pid, "stage": stage})

                state = build_and_run_preparation_pipeline(
                    run_id=run_id,
                    profile=profile,
                    settings=self.settings,
                    csv_store=ws.csv_store,
                    rag=self.rag,
                    llm=self.llm,
                    gap_reports_dir=ws.gap_reports_dir,
                    tailored_resumes_dir=ws.tailored_resumes_dir,
                    prefills_dir=ws.prefills_dir,
                    max_jobs=max_jobs,
                    use_mock_if_needed=use_mock_if_needed,
                    stop_after_stage=stop_after_stage,
                    target_job_ids=target_job_ids,
                    event_cb=on_event,
                )

                summary = {
                    "agent1": state.get("agent1_result", {}),
                    "agent2": state.get("agent2_result", {}),
                    "agent3": state.get("agent3_result", {}),
                    "agent4": state.get("agent4_result", {}),
                }
                self.sqlite_store.update_run(
                    run_id,
                    status="completed",
                    current_stage="awaiting_approval" if state.get("awaiting_human_approval") else "completed",
                    summary=summary,
                    finished=True,
                )

                prepared_count = int((state.get("agent4_result") or {}).get("prepared_count", 0))
                added_count = int((state.get("agent1_result") or {}).get("added", 0))
                label = profile.full_name or profile.display_name
                if prepared_count > 0:
                    self.notifier.notify(
                        event_type="approval_ready",
                        title=f"{label}: {prepared_count} job(s) ready",
                        message=f"Agent 4 prefilled {prepared_count} application(s). Review & click Approve to let Agent 5 apply.",
                        severity="warning",
                        link_path="/approval",
                        profile_id=pid,
                        desktop_toast=True,
                    )
                elif added_count > 0:
                    self.notifier.notify(
                        event_type="jobs_discovered",
                        title=f"{label}: {added_count} new job(s)",
                        message="Agent 1 added new UK roles to jobs.csv.",
                        severity="info",
                        link_path="/jobs",
                        profile_id=pid,
                        desktop_toast=True,
                    )
            except Exception as exc:
                logger.exception("Pipeline run %s failed", run_id)
                self.sqlite_store.update_run(
                    run_id, status="failed", current_stage="error", error_text=str(exc), finished=True
                )
                self.sqlite_store.add_run_log(run_id, "error", f"Pipeline failed: {exc}", "ERROR", profile_id=pid)
                self.notifier.notify(
                    event_type="pipeline_error",
                    title="Pipeline run failed",
                    message=str(exc)[:180],
                    severity="error",
                    link_path="/",
                    profile_id=pid,
                    desktop_toast=True,
                )
            finally:
                self.is_running = False
                self.active_run_id = None
                self.active_run_profile_id = None
                self.current_stage = "idle"
                self.broadcast({"type": "pipeline_state", "is_running": False, "run_id": run_id, "profile_id": pid, "stage": "idle"})
                self.broadcast({"type": "counts_updated", "profile_id": pid, "counts": ws.csv_store.get_summary_counts()})
                self._run_lock.release()

        thread = threading.Thread(target=_worker, daemon=True, name=f"jobhunt-{run_id}")
        thread.start()
        return run_id
