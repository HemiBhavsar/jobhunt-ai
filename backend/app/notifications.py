"""Notifications service: Windows desktop toast + In-UI SSE/SQLite alerts (+ optional Email/Telegram)."""

from __future__ import annotations

import logging
import smtplib
import subprocess
import sys
from email.message import EmailMessage
from typing import Callable, Optional

import requests

from app.config import Settings
from app.models import NotificationItem
from app.storage.sqlite_store import SQLiteStateStore

logger = logging.getLogger(__name__)


def send_windows_toast(title: str, message: str, click_url: str = "") -> bool:
    """Display a native Windows 10/11 desktop toast notification without external API keys."""
    if sys.platform != "win32":
        logger.info("Desktop toast (non-Windows): %s — %s", title, message)
        return False

    try:
        from winotify import Notification, audio

        toast = Notification(
            app_id="JobHunt AI",
            title=title[:80],
            msg=message[:240],
            duration="short",
        )
        toast.set_audio(audio.Default, loop=False)
        if click_url:
            toast.add_actions(label="Open Approval Queue", launch=click_url)
        toast.show()
        return True
    except Exception as exc:
        logger.info("winotify unavailable (%s); trying PowerShell toast fallback.", exc)

    # Lightweight PowerShell WinRT toast fallback
    safe_title = title.replace("'", "''")[:80]
    safe_msg = message.replace("'", "''")[:240]
    ps_script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
        "$template = [Windows.UI.Notifications.ToastTemplateType]::ToastText02;"
        "$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent($template);"
        "$nodes = $xml.GetElementsByTagName('text');"
        f"$nodes.Item(0).AppendChild($xml.CreateTextNode('{safe_title}')) | Out-Null;"
        f"$nodes.Item(1).AppendChild($xml.CreateTextNode('{safe_msg}')) | Out-Null;"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('JobHunt AI').Show($toast);"
    )
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception as exc:
        logger.warning("PowerShell toast fallback failed: %s", exc)
        return False


class NotificationService:
    """Dispatches persistent in-UI alerts, Windows laptop toasts, and optional Email/Telegram."""

    def __init__(
        self,
        settings: Settings,
        sqlite_store: SQLiteStateStore,
        sse_broadcast: Optional[Callable[[dict], None]] = None,
    ) -> None:
        self.settings = settings
        self.sqlite_store = sqlite_store
        self.sse_broadcast = sse_broadcast

    def notify(
        self,
        *,
        event_type: str,
        title: str,
        message: str,
        severity: str = "info",
        link_path: str = "/approval",
        job_id: str = "",
        profile_id: str = "default",
        desktop_toast: bool = True,
    ) -> NotificationItem:
        item = self.sqlite_store.add_notification(
            event_type=event_type,
            title=title,
            message=message,
            severity=severity,
            link_path=link_path,
            job_id=job_id,
            profile_id=profile_id,
        )

        # Push real-time event to connected UI browsers
        if self.sse_broadcast:
            self.sse_broadcast({"type": "notification", "data": item.model_dump()})

        # Native Windows desktop notification (enabled by default)
        if desktop_toast and self.settings.desktop_notifications_enabled:
            full_url = f"{self.settings.frontend_url.rstrip('/')}{link_path}"
            send_windows_toast(title, message, click_url=full_url)

        # Optional Email backup alert
        if self.settings.has_smtp and self.settings.notification_email_to.strip():
            self._send_email_alert(title, message, link_path)

        # Optional Telegram backup alert
        if self.settings.has_telegram:
            self._send_telegram_alert(title, message, link_path)

        return item

    def _send_email_alert(self, title: str, message: str, link_path: str) -> None:
        try:
            msg = EmailMessage()
            msg["Subject"] = f"[JobHunt AI] {title}"
            msg["From"] = self.settings.smtp_from or self.settings.smtp_user
            msg["To"] = self.settings.notification_email_to
            msg.set_content(f"{message}\n\nOpen in UI: {self.settings.frontend_url.rstrip('/')}{link_path}")
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                smtp.login(self.settings.smtp_user, self.settings.smtp_password)
                smtp.send_message(msg)
        except Exception as exc:
            logger.warning("Optional email alert failed: %s", exc)

    def _send_telegram_alert(self, title: str, message: str, link_path: str) -> None:
        try:
            url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/sendMessage"
            text = f"*{title}*\n{message}\n{self.settings.frontend_url.rstrip('/')}{link_path}"
            requests.post(
                url,
                json={"chat_id": self.settings.telegram_chat_id, "text": text, "parse_mode": "Markdown"},
                timeout=10,
            )
        except Exception as exc:
            logger.warning("Optional Telegram alert failed: %s", exc)
