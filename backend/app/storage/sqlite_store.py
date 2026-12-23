"""SQLite store for multi-profile registry, run history, notifications, audit logs, and knowledge docs."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.models import CandidateProfile, NotificationItem, utc_now_iso


def make_profile_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")[:20]
    short = uuid.uuid4().hex[:6]
    return f"{slug}_{short}" if slug else f"profile_{short}"


class SQLiteStateStore:
    """Thread-safe SQLite operational database with strict profile_id scoping."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS kv_store (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS profiles (
                    profile_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    full_name TEXT NOT NULL DEFAULT '',
                    headline TEXT NOT NULL DEFAULT '',
                    profile_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pipeline_runs (
                    run_id TEXT PRIMARY KEY,
                    profile_id TEXT NOT NULL DEFAULT 'default',
                    trigger_source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage TEXT NOT NULL DEFAULT 'idle',
                    started_at TEXT NOT NULL,
                    finished_at TEXT DEFAULT '',
                    summary_json TEXT DEFAULT '{}',
                    error_text TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS run_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id TEXT NOT NULL DEFAULT 'default',
                    run_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id TEXT NOT NULL DEFAULT 'default',
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'info',
                    link_path TEXT NOT NULL DEFAULT '/approval',
                    job_id TEXT NOT NULL DEFAULT '',
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approval_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id TEXT NOT NULL DEFAULT 'default',
                    job_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_docs (
                    doc_id TEXT PRIMARY KEY,
                    profile_id TEXT NOT NULL DEFAULT 'default',
                    filename TEXT NOT NULL,
                    doc_type TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    content_hash TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL
                );
                """
            )
            # Safe idempotent migration for pre-multi-profile databases
            for tbl in ("pipeline_runs", "run_logs", "notifications", "approval_audit", "knowledge_docs"):
                self._ensure_column(conn, tbl, "profile_id", "TEXT NOT NULL DEFAULT 'default'")

    # --- Key-Value ---

    def set_kv(self, key: str, value: Any) -> None:
        payload = json.dumps(value)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO kv_store (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, payload, utc_now_iso()),
            )

    def get_kv(self, key: str, default: Any = None) -> Any:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM kv_store WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    # --- Multi-Profile Management ---

    def get_active_profile_id(self) -> Optional[str]:
        val = self.get_kv("active_profile_id")
        if val and self.profile_exists(str(val)):
            return str(val)
        profiles = self.list_profiles()
        if profiles:
            pid = profiles[0]["profile_id"]
            self.set_kv("active_profile_id", pid)
            return pid
        return None

    def set_active_profile_id(self, profile_id: str) -> None:
        self.set_kv("active_profile_id", profile_id)

    def profile_exists(self, profile_id: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM profiles WHERE profile_id = ?", (profile_id,)).fetchone()
        return row is not None

    def create_empty_profile(self, display_name: str, profile_id: Optional[str] = None) -> CandidateProfile:
        pid = profile_id or make_profile_id(display_name)
        label = (display_name or "New Candidate").strip()
        profile = CandidateProfile(
            profile_id=pid,
            display_name=label,
            full_name="",
            headline="",
        )
        self.save_profile(profile, profile_id=pid)
        self.set_active_profile_id(pid)
        return profile

    def save_profile(self, profile: CandidateProfile, profile_id: Optional[str] = None) -> CandidateProfile:
        pid = profile_id or profile.profile_id or "default"
        profile.profile_id = pid
        profile.display_name = (profile.display_name or profile.full_name or pid).strip()
        now = utc_now_iso()
        profile.updated_at = now
        payload = json.dumps(profile.model_dump())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO profiles (profile_id, display_name, full_name, headline, profile_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET
                    display_name=excluded.display_name,
                    full_name=excluded.full_name,
                    headline=excluded.headline,
                    profile_json=excluded.profile_json,
                    updated_at=excluded.updated_at
                """,
                (pid, profile.display_name, profile.full_name, profile.headline, payload, now, now),
            )
        return profile

    def load_profile(self, profile_id: Optional[str] = None) -> Optional[CandidateProfile]:
        pid = profile_id or self.get_active_profile_id()
        if pid:
            with self._lock, self._connect() as conn:
                row = conn.execute("SELECT profile_json FROM profiles WHERE profile_id = ?", (pid,)).fetchone()
            if row:
                data = json.loads(row["profile_json"])
                data.setdefault("profile_id", pid)
                return CandidateProfile.model_validate(data)
        # Legacy single-profile fallback (used only before migration runs)
        legacy = self.get_kv("candidate_profile")
        if legacy:
            legacy.setdefault("profile_id", "default")
            return CandidateProfile.model_validate(legacy)
        return None

    def list_profiles(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT profile_id, display_name, full_name, headline, profile_json, created_at, updated_at "
                "FROM profiles ORDER BY created_at ASC"
            ).fetchall()
        active_id = self.get_kv("active_profile_id")
        out: List[Dict[str, Any]] = []
        for r in rows:
            has_resume = False
            filename = ""
            try:
                pj = json.loads(r["profile_json"])
                filename = pj.get("source_resume_filename") or ""
                has_resume = bool(filename or pj.get("raw_resume_text"))
            except Exception:
                pass
            out.append(
                {
                    "profile_id": r["profile_id"],
                    "display_name": r["display_name"],
                    "full_name": r["full_name"],
                    "headline": r["headline"],
                    "source_resume_filename": filename,
                    "has_resume": has_resume,
                    "is_active": r["profile_id"] == active_id,
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
            )
        return out

    def delete_profile(self, profile_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM profiles WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM pipeline_runs WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM run_logs WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM notifications WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM approval_audit WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM knowledge_docs WHERE profile_id = ?", (profile_id,))
        if self.get_kv("active_profile_id") == profile_id:
            remaining = self.list_profiles()
            self.set_kv("active_profile_id", remaining[0]["profile_id"] if remaining else None)

    def reassign_legacy_records(self, new_profile_id: str) -> None:
        """One-time migration helper assigning pre-multi-profile 'default' rows to the migrated profile."""
        with self._lock, self._connect() as conn:
            for tbl in ("pipeline_runs", "run_logs", "notifications", "approval_audit", "knowledge_docs"):
                conn.execute(f"UPDATE {tbl} SET profile_id = ? WHERE profile_id = 'default'", (new_profile_id,))

    # --- Pipeline Runs & Logs ---

    def create_run(self, run_id: str, trigger_source: str = "manual", profile_id: str = "default") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pipeline_runs (run_id, profile_id, trigger_source, status, current_stage, started_at)
                VALUES (?, ?, ?, 'running', 'starting', ?)
                """,
                (run_id, profile_id, trigger_source, utc_now_iso()),
            )

    def update_run(
        self,
        run_id: str,
        *,
        status: Optional[str] = None,
        current_stage: Optional[str] = None,
        summary: Optional[Dict[str, Any]] = None,
        error_text: Optional[str] = None,
        finished: bool = False,
    ) -> None:
        fields: List[str] = []
        params: List[Any] = []
        if status is not None:
            fields.append("status = ?")
            params.append(status)
        if current_stage is not None:
            fields.append("current_stage = ?")
            params.append(current_stage)
        if summary is not None:
            fields.append("summary_json = ?")
            params.append(json.dumps(summary))
        if error_text is not None:
            fields.append("error_text = ?")
            params.append(error_text)
        if finished:
            fields.append("finished_at = ?")
            params.append(utc_now_iso())
        if not fields:
            return
        params.append(run_id)
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE pipeline_runs SET {', '.join(fields)} WHERE run_id = ?", params)

    def list_runs(self, limit: int = 25, profile_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if profile_id:
                rows = conn.execute(
                    "SELECT * FROM pipeline_runs WHERE profile_id = ? ORDER BY started_at DESC LIMIT ?",
                    (profile_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT ?", (limit,)
                ).fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["summary"] = json.loads(d.get("summary_json") or "{}")
            except json.JSONDecodeError:
                d["summary"] = {}
            results.append(d)
        return results

    def add_run_log(
        self, run_id: str, stage: str, message: str, level: str = "INFO", profile_id: str = "default"
    ) -> Dict[str, Any]:
        ts = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO run_logs (profile_id, run_id, stage, level, message, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (profile_id, run_id, stage, level, message, ts),
            )
            log_id = cur.lastrowid
        return {
            "id": log_id,
            "profile_id": profile_id,
            "run_id": run_id,
            "stage": stage,
            "level": level,
            "message": message,
            "created_at": ts,
        }

    def list_run_logs(
        self, run_id: Optional[str] = None, limit: int = 100, profile_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if run_id:
                rows = conn.execute(
                    "SELECT * FROM run_logs WHERE run_id = ? ORDER BY id DESC LIMIT ?", (run_id, limit)
                ).fetchall()
            elif profile_id:
                rows = conn.execute(
                    "SELECT * FROM run_logs WHERE profile_id = ? ORDER BY id DESC LIMIT ?", (profile_id, limit)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM run_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    # --- Notifications ---

    def add_notification(
        self,
        *,
        event_type: str,
        title: str,
        message: str,
        severity: str = "info",
        link_path: str = "/approval",
        job_id: str = "",
        profile_id: str = "default",
    ) -> NotificationItem:
        ts = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO notifications (profile_id, event_type, title, message, severity, link_path, job_id, is_read, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (profile_id, event_type, title, message, severity, link_path, job_id, ts),
            )
            nid = int(cur.lastrowid)
        return NotificationItem(
            id=nid,
            profile_id=profile_id,
            event_type=event_type,
            title=title,
            message=message,
            severity=severity,
            link_path=link_path,
            job_id=job_id,
            is_read=False,
            created_at=ts,
        )

    def list_notifications(self, limit: int = 50, profile_id: Optional[str] = None) -> List[NotificationItem]:
        with self._lock, self._connect() as conn:
            if profile_id:
                rows = conn.execute(
                    "SELECT * FROM notifications WHERE profile_id = ? ORDER BY id DESC LIMIT ?",
                    (profile_id, limit),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [
            NotificationItem(
                id=r["id"],
                profile_id=r["profile_id"],
                event_type=r["event_type"],
                title=r["title"],
                message=r["message"],
                severity=r["severity"],
                link_path=r["link_path"],
                job_id=r["job_id"],
                is_read=bool(r["is_read"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def unread_notification_count(self, profile_id: Optional[str] = None) -> int:
        with self._lock, self._connect() as conn:
            if profile_id:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM notifications WHERE is_read = 0 AND profile_id = ?",
                    (profile_id,),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE is_read = 0").fetchone()
        return int(row["cnt"]) if row else 0

    def mark_notification_read(self, notification_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notification_id,))

    def mark_all_notifications_read(self, profile_id: Optional[str] = None) -> None:
        with self._lock, self._connect() as conn:
            if profile_id:
                conn.execute("UPDATE notifications SET is_read = 1 WHERE profile_id = ?", (profile_id,))
            else:
                conn.execute("UPDATE notifications SET is_read = 1")

    def clear_notifications(self, profile_id: Optional[str] = None) -> None:
        with self._lock, self._connect() as conn:
            if profile_id:
                conn.execute("DELETE FROM notifications WHERE profile_id = ?", (profile_id,))
            else:
                conn.execute("DELETE FROM notifications")

    # --- Approval Audit ---

    def record_approval_audit(self, job_id: str, action: str, notes: str = "", profile_id: str = "default") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO approval_audit (profile_id, job_id, action, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (profile_id, job_id, action, notes, utc_now_iso()),
            )

    def list_approval_audit(self, limit: int = 50, profile_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if profile_id:
                rows = conn.execute(
                    "SELECT * FROM approval_audit WHERE profile_id = ? ORDER BY id DESC LIMIT ?",
                    (profile_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM approval_audit ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
        return [dict(r) for r in rows]

    # --- Knowledge Docs Tracking ---

    def record_knowledge_doc(
        self,
        doc_id: str,
        filename: str,
        doc_type: str,
        chunk_count: int,
        content_hash: str,
        profile_id: str = "default",
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_docs (doc_id, profile_id, filename, doc_type, chunk_count, content_hash, uploaded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    profile_id=excluded.profile_id,
                    filename=excluded.filename,
                    doc_type=excluded.doc_type,
                    chunk_count=excluded.chunk_count,
                    content_hash=excluded.content_hash,
                    uploaded_at=excluded.uploaded_at
                """,
                (doc_id, profile_id, filename, doc_type, chunk_count, content_hash, utc_now_iso()),
            )

    def list_knowledge_docs(self, profile_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if profile_id:
                rows = conn.execute(
                    "SELECT * FROM knowledge_docs WHERE profile_id = ? ORDER BY uploaded_at DESC",
                    (profile_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM knowledge_docs ORDER BY uploaded_at DESC").fetchall()
        return [dict(r) for r in rows]
