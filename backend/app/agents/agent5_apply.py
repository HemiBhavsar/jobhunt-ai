"""Agent 5 — Post-Approval Application Submission & Atomic CSV Finalizer."""

from __future__ import annotations

import logging
import smtplib
import uuid
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from app.config import Settings
from app.models import JobStatus, PortalCategory, PrefillPackage, utc_now_iso
from app.storage.csv_store import CSVJobStore

logger = logging.getLogger(__name__)


def _extract_email_from_mailto(url: str) -> str:
    raw = (url or "").strip()
    if raw.lower().startswith("mailto:"):
        raw = raw[7:]
    return raw.split("?", 1)[0].strip()


def _send_application_email(pkg: PrefillPackage, settings: Settings) -> tuple[bool, str, str]:
    to_addr = _extract_email_from_mailto(pkg.apply_url)
    if not to_addr or "@" not in to_addr:
        return False, "", "No valid recipient email found in apply_url."
    if "sample" in to_addr.lower():
        return True, f"DEMO-EMAIL-{uuid.uuid4().hex[:8].upper()}", "Simulated email send for sample job (no real email sent)."
    if not settings.has_smtp:
        return False, "", "SMTP credentials not configured in .env — open email manually or add SMTP_USER / SMTP_PASSWORD."

    msg = EmailMessage()
    msg["Subject"] = f"Application: {pkg.profile_name}"
    msg["From"] = settings.smtp_from or settings.smtp_user
    msg["To"] = to_addr
    msg.set_content(pkg.cover_letter)

    pdf_path = Path(pkg.resume_pdf_path) if pkg.resume_pdf_path else None
    if pdf_path and pdf_path.exists():
        msg.add_attachment(
            pdf_path.read_bytes(),
            maintype="application",
            subtype="pdf",
            filename=pdf_path.name,
        )

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True, f"SMTP-{uuid.uuid4().hex[:8].upper()}", f"Email sent to {to_addr} with attached tailored PDF."
    except Exception as exc:
        return False, "", f"SMTP error: {exc}"


def _attempt_assisted_playwright_apply(pkg: PrefillPackage, settings: Settings) -> tuple[str, str, str]:
    """
    Execute user-approved fill on supported public ATS forms.
    NEVER bypasses CAPTCHAs, anti-bot verification, or login walls.
    Returns (status_code, confirmation_ref, notes).
    """
    if "sample" in (pkg.apply_url or "").lower():
        return (
            JobStatus.APPLIED.value,
            f"DEMO-ATS-{uuid.uuid4().hex[:8].upper()}",
            "Simulated submission for sample UK job after human approval. Live ATS URLs launch visible Playwright browser.",
        )

    if not settings.playwright_enabled:
        return (
            JobStatus.NEEDS_MANUAL_ACTION.value,
            "",
            "Playwright disabled — open the portal URL, submit with your attached tailored PDF, then click Confirm Applied.",
        )

    try:
        from playwright.sync_api import sync_playwright

        field_map = {f.field_key: f.value for f in pkg.fields}
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(pkg.apply_url, wait_until="domcontentloaded", timeout=20000)

            content_low = page.content().lower()
            if any(k in content_low for k in ["captcha", "recaptcha", "hcaptcha", "turnstile", "verify you are human"]):
                return (
                    JobStatus.NEEDS_MANUAL_ACTION.value,
                    "",
                    "CAPTCHA / anti-bot check detected. Complete verification manually in the browser, then click Confirm Applied.",
                )

            # Best-effort standard field prefill (leaves final click to user if anything unexpected appears)
            for selector, key in [
                ('input[name*="first_name" i], input[id*="first_name" i]', "first_name"),
                ('input[name*="last_name" i], input[id*="last_name" i]', "last_name"),
                ('input[type="email"], input[name*="email" i]', "email"),
                ('input[type="tel"], input[name*="phone" i]', "phone"),
            ]:
                val = field_map.get(key, "")
                if val:
                    try:
                        el = page.locator(selector).first
                        if el.count() > 0:
                            el.fill(val)
                    except Exception:
                        pass

            if pkg.resume_pdf_path and Path(pkg.resume_pdf_path).exists():
                try:
                    file_input = page.locator('input[type="file"]').first
                    if file_input.count() > 0:
                        file_input.set_input_files(pkg.resume_pdf_path)
                except Exception:
                    pass

            return (
                JobStatus.NEEDS_MANUAL_ACTION.value,
                "",
                "Visible browser prefilled with your approved details & tailored PDF. Review final screen, click Submit, then press Confirm Applied.",
            )
    except Exception as exc:
        return (
            JobStatus.NEEDS_MANUAL_ACTION.value,
            "",
            f"Browser launch unavailable ({type(exc).__name__}). Apply via the portal link with your tailored PDF and click Confirm Applied.",
        )


def run_agent5_apply(
    *,
    job_id: str,
    settings: Settings,
    csv_store: CSVJobStore,
    preferred_mode: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Run Agent 5 ONLY for jobs explicitly approved by the user."""
    def log(msg: str) -> None:
        logger.info("[Agent5] %s", msg)
        if log_cb:
            log_cb(msg)

    row = csv_store.get_by_id(job_id)
    if not row:
        return {"ok": False, "status": "not_found", "message": f"Job {job_id} not found in jobs.csv."}

    if row.get("approved_by_user") != "YES":
        return {
            "ok": False,
            "status": "blocked",
            "message": "Human approval gate not satisfied. Approve this job in Stage 4 before running Agent 5.",
        }

    prefill_path = Path(row.get("prefill_json_path") or "")
    if not prefill_path.exists():
        return {"ok": False, "status": "missing_prefill", "message": "Prefill package JSON not found."}

    pkg = PrefillPackage.model_validate_json(prefill_path.read_text(encoding="utf-8"))
    csv_store.update_job(job_id, {"status": JobStatus.APPLYING.value})

    mode = preferred_mode or (
        "email_smtp"
        if pkg.portal_category == PortalCategory.DIRECT_EMAIL.value
        else "assisted_playwright"
        if pkg.portal_category in {PortalCategory.GREENHOUSE.value, PortalCategory.LEVER.value, PortalCategory.ASHBY.value}
        else "manual_pack"
    )

    now = utc_now_iso()
    if mode == "email_smtp":
        ok, ref, note = _send_application_email(pkg, settings)
        final_status = JobStatus.APPLIED.value if ok else JobStatus.NEEDS_MANUAL_ACTION.value
        csv_store.update_job(
            job_id,
            {
                "status": final_status,
                "application_mode": "email_smtp",
                "applied_flag": "YES" if ok else "NO",
                "applied_at": now if ok else "",
                "confirmation_ref": ref,
                "error_or_notes": note,
            },
        )
        log(f"Email apply ({job_id}): {final_status} — {note}")
        return {"ok": ok, "status": final_status, "mode": mode, "confirmation_ref": ref, "message": note}

    if mode == "assisted_playwright":
        final_status, ref, note = _attempt_assisted_playwright_apply(pkg, settings)
        is_applied = final_status == JobStatus.APPLIED.value
        csv_store.update_job(
            job_id,
            {
                "status": final_status,
                "application_mode": "assisted_playwright",
                "applied_flag": "YES" if is_applied else "NO",
                "applied_at": now if is_applied else "",
                "confirmation_ref": ref,
                "error_or_notes": note,
            },
        )
        log(f"Assisted ATS apply ({job_id}): {final_status} — {note}")
        return {"ok": is_applied, "status": final_status, "mode": mode, "confirmation_ref": ref, "message": note}

    # Universal safe fallback: Ready-to-Apply Pack
    note = "External/login portal pack ready. Open portal link, submit tailored PDF, then click Confirm Applied."
    csv_store.update_job(
        job_id,
        {
            "status": JobStatus.NEEDS_MANUAL_ACTION.value,
            "application_mode": "manual_pack",
            "applied_flag": "NO",
            "error_or_notes": note,
        },
    )
    log(f"Manual pack prepared ({job_id}) — awaiting Confirm Applied.")
    return {"ok": False, "status": JobStatus.NEEDS_MANUAL_ACTION.value, "mode": "manual_pack", "message": note}


def confirm_manual_applied(
    *,
    job_id: str,
    csv_store: CSVJobStore,
    confirmation_ref: str = "",
    notes: str = "",
) -> Optional[Dict[str, str]]:
    """Finalize jobs.csv once the user completes submission on an external/manual portal."""
    return csv_store.update_job(
        job_id,
        {
            "status": JobStatus.APPLIED.value,
            "applied_flag": "YES",
            "applied_at": utc_now_iso(),
            "application_mode": "manual_confirmed",
            "confirmation_ref": confirmation_ref or f"MANUAL-{uuid.uuid4().hex[:6].upper()}",
            "error_or_notes": notes or "Confirmed applied by user.",
        },
    )
