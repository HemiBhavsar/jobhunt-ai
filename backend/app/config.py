"""Application configuration loaded from environment and .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings for JobHunt AI."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google Gemini
    gemini_api_key: str = Field(default="")
    gemini_flash_model: str = Field(default="gemini-2.5-flash")
    gemini_pro_model: str = Field(default="gemini-2.5-pro")
    gemini_embedding_model: str = Field(default="gemini-embedding-001")
    pii_masking_enabled: bool = Field(default=True)

    # UK Job APIs
    adzuna_app_id: str = Field(default="")
    adzuna_app_key: str = Field(default="")
    adzuna_country: str = Field(default="gb")
    reed_api_key: str = Field(default="")
    public_ats_boards: str = Field(default="")

    # Schedule (every 2 hours daily, 08:00-18:00 UK time)
    scheduler_enabled: bool = Field(default=True)
    schedule_timezone: str = Field(default="Europe/London")
    schedule_hours: str = Field(default="8,10,12,14,16,18")
    default_max_days_old: int = Field(default=3)
    min_match_score: int = Field(default=30)

    # Notifications
    desktop_notifications_enabled: bool = Field(default=True)
    frontend_url: str = Field(default="http://localhost:5173")

    smtp_host: str = Field(default="smtp.gmail.com")
    smtp_port: int = Field(default=587)
    smtp_user: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_from: str = Field(default="")
    notification_email_to: str = Field(default="")

    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")

    # Browser Automation
    playwright_enabled: bool = Field(default=True)
    playwright_headless_preview: bool = Field(default=True)

    # Paths & logging
    data_dir: str = Field(default="data")
    log_level: str = Field(default="INFO")
    resume_filename_template: str = Field(default="{candidate}_{company}")
    enable_mock_sources_when_no_keys: bool = Field(default=True)

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def uploads_dir(self) -> Path:
        return self.data_path / "uploads"

    @property
    def backups_dir(self) -> Path:
        return self.data_path / "backups"

    @property
    def gap_reports_dir(self) -> Path:
        return self.data_path / "gap_reports"

    @property
    def tailored_resumes_dir(self) -> Path:
        return self.data_path / "tailored_resumes"

    @property
    def prefills_dir(self) -> Path:
        return self.data_path / "prefills"

    @property
    def profiles_dir(self) -> Path:
        return self.data_path / "profiles"

    @property
    def chroma_dir(self) -> Path:
        return self.data_path / "chroma_db"

    @property
    def jobs_csv_path(self) -> Path:
        return self.data_path / "jobs.csv"

    @property
    def sqlite_db_path(self) -> Path:
        return self.data_path / "app_state.db"

    @property
    def schedule_hours_list(self) -> List[int]:
        hours: List[int] = []
        for token in self.schedule_hours.split(","):
            token = token.strip()
            if token.isdigit():
                h = int(token)
                if 0 <= h <= 23:
                    hours.append(h)
        return sorted(set(hours)) or [8, 10, 12, 14, 16, 18]

    @property
    def public_ats_list(self) -> List[tuple[str, str]]:
        boards: List[tuple[str, str]] = []
        for entry in self.public_ats_boards.split(","):
            entry = entry.strip()
            if ":" in entry:
                provider, slug = entry.split(":", 1)
                if provider.strip() and slug.strip():
                    boards.append((provider.strip().lower(), slug.strip()))
        return boards

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def has_adzuna_keys(self) -> bool:
        return bool(self.adzuna_app_id.strip() and self.adzuna_app_key.strip())

    @property
    def has_reed_key(self) -> bool:
        return bool(self.reed_api_key.strip())

    @property
    def has_smtp(self) -> bool:
        return bool(self.smtp_user.strip() and self.smtp_password.strip())

    @property
    def has_telegram(self) -> bool:
        return bool(self.telegram_bot_token.strip() and self.telegram_chat_id.strip())

    def ensure_directories(self) -> None:
        for d in (
            self.data_path,
            self.profiles_dir,
            self.uploads_dir,
            self.backups_dir,
            self.gap_reports_dir,
            self.tailored_resumes_dir,
            self.prefills_dir,
            self.chroma_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
