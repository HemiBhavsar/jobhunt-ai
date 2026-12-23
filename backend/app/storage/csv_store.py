"""Atomic, file-locked CSV master store for jobs.csv with rolling backups."""

from __future__ import annotations

import csv
import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from filelock import FileLock

from app.models import CSV_COLUMNS, utc_now_iso


def normalize_text_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def make_dedup_key(company_name: str, profile_name: str, location: str) -> str:
    parts = [
        normalize_text_key(company_name),
        normalize_text_key(profile_name),
        normalize_text_key(location.split(",")[0] if location else ""),
    ]
    return "|".join(parts)


def make_job_id(source: str, external_id: str, dedup_key: str) -> str:
    raw = f"{source}:{external_id or dedup_key}"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    safe_source = re.sub(r"[^a-z0-9]", "", (source or "job").lower())[:6] or "job"
    return f"{safe_source}_{digest}"


class CSVJobStore:
    """Thread- and process-safe CSV tracker serving as the single source of truth."""

    def __init__(self, csv_path: Path, backups_dir: Path, max_backups: int = 20) -> None:
        self.csv_path = csv_path
        self.backups_dir = backups_dir
        self.max_backups = max_backups
        self.lock_path = csv_path.with_suffix(".csv.lock")
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_exists()

    def _ensure_exists(self) -> None:
        with FileLock(str(self.lock_path), timeout=15):
            if not self.csv_path.exists():
                self._write_rows_unlocked([])

    def _backup_unlocked(self) -> None:
        if not self.csv_path.exists() or self.csv_path.stat().st_size == 0:
            return
        stamp = utc_now_iso().replace(":", "-").replace("+00-00", "Z")
        backup_file = self.backups_dir / f"jobs_{stamp}.csv"
        if not backup_file.exists():
            shutil.copy2(self.csv_path, backup_file)
        backups = sorted(self.backups_dir.glob("jobs_*.csv"))
        while len(backups) > self.max_backups:
            oldest = backups.pop(0)
            oldest.unlink(missing_ok=True)

    def _read_rows_unlocked(self) -> List[Dict[str, str]]:
        if not self.csv_path.exists():
            return []
        rows: List[Dict[str, str]] = []
        with self.csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                normalized = {col: (row.get(col) or "") for col in CSV_COLUMNS}
                rows.append(normalized)
        return rows

    def _write_rows_unlocked(self, rows: List[Dict[str, str]]) -> None:
        fd, tmp_name = tempfile.mkstemp(prefix="jobs_", suffix=".tmp", dir=str(self.csv_path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, extrasaction="ignore")
                writer.writeheader()
                for row in rows:
                    writer.writerow({col: self._clean_cell(row.get(col, "")) for col in CSV_COLUMNS})
            os.replace(tmp_name, self.csv_path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    @staticmethod
    def _clean_cell(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return "YES" if value else "NO"
        if isinstance(value, (list, tuple)):
            return " | ".join(str(x) for x in value if str(x).strip())
        return str(value)

    def read_all(self) -> List[Dict[str, str]]:
        with FileLock(str(self.lock_path), timeout=15):
            return self._read_rows_unlocked()

    def get_by_id(self, job_id: str) -> Optional[Dict[str, str]]:
        for row in self.read_all():
            if row.get("job_id") == job_id:
                return row
        return None

    def upsert_jobs(self, incoming: Iterable[Dict[str, Any]]) -> tuple[int, int, List[Dict[str, str]]]:
        """Insert new unique jobs by job_id/dedup_key. Returns (added, skipped_dups, added_rows)."""
        with FileLock(str(self.lock_path), timeout=15):
            rows = self._read_rows_unlocked()
            seen_ids = {r["job_id"] for r in rows if r.get("job_id")}
            seen_keys = {r["dedup_key"] for r in rows if r.get("dedup_key")}

            added_rows: List[Dict[str, str]] = []
            skipped = 0
            now = utc_now_iso()

            for item in incoming:
                dedup_key = str(item.get("dedup_key") or make_dedup_key(
                    str(item.get("company_name", "")),
                    str(item.get("profile_name", "")),
                    str(item.get("location", "")),
                ))
                job_id = str(item.get("job_id") or make_job_id(
                    str(item.get("source", "web")),
                    str(item.get("external_id", "")),
                    dedup_key,
                ))
                if job_id in seen_ids or dedup_key in seen_keys:
                    skipped += 1
                    continue

                record = {col: "" for col in CSV_COLUMNS}
                for col in CSV_COLUMNS:
                    if col in item:
                        record[col] = self._clean_cell(item[col])
                record["job_id"] = job_id
                record["dedup_key"] = dedup_key
                record["discovered_at"] = record["discovered_at"] or now
                record["last_updated_at"] = now
                record["status"] = record["status"] or "discovered"
                record["approved_by_user"] = record["approved_by_user"] or "NO"
                record["applied_flag"] = record["applied_flag"] or "NO"

                rows.append(record)
                added_rows.append(record)
                seen_ids.add(job_id)
                seen_keys.add(dedup_key)

            if added_rows:
                self._backup_unlocked()
                self._write_rows_unlocked(rows)
            return len(added_rows), skipped, added_rows

    def update_job(self, job_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, str]]:
        """Atomically update columns for a single job_id."""
        with FileLock(str(self.lock_path), timeout=15):
            rows = self._read_rows_unlocked()
            target: Optional[Dict[str, str]] = None
            for row in rows:
                if row.get("job_id") == job_id:
                    for k, v in updates.items():
                        if k in CSV_COLUMNS:
                            row[k] = self._clean_cell(v)
                    row["last_updated_at"] = utc_now_iso()
                    target = dict(row)
                    break
            if target is not None:
                self._backup_unlocked()
                self._write_rows_unlocked(rows)
            return target

    def filter_by_status(self, statuses: Iterable[str]) -> List[Dict[str, str]]:
        allowed = set(statuses)
        return [r for r in self.read_all() if r.get("status") in allowed]

    def get_summary_counts(self) -> Dict[str, int]:
        rows = self.read_all()
        counts: Dict[str, int] = {"total": len(rows)}
        for row in rows:
            st = row.get("status") or "discovered"
            counts[st] = counts.get(st, 0) + 1
        return counts
