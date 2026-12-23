"""ATS-safe single-column resume renderer outputting both Word (.docx) and PDF (.pdf)."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from app.models import CandidateProfile, TailoredResumeContent


def _safe_text(text: str) -> str:
    """Normalize PDF ligatures (fi, fl, ffi...) and special whitespace before rendering."""
    from app.agents.resume_parser import normalize_pdf_text

    return normalize_pdf_text(text or "")


def _slug(value: str, max_len: int = 24) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", (value or "").strip()).strip("_").lower()
    return clean[:max_len] or "item"


def _contact_line(profile: CandidateProfile) -> str:
    parts = [
        profile.location,
        profile.phone,
        profile.email,
        profile.linkedin_url,
        profile.github_url,
        profile.portfolio_url,
    ]
    return "  |  ".join(p.strip() for p in parts if p and p.strip())


def render_resume_docx(profile: CandidateProfile, content: TailoredResumeContent, out_path: Path) -> Path:
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.55)
        section.bottom_margin = Inches(0.55)
        section.left_margin = Inches(0.6)
        section.right_margin = Inches(0.6)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    normal.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    name_p = doc.add_paragraph()
    name_p.paragraph_format.space_after = Pt(2)
    name_run = name_p.add_run(_safe_text(profile.full_name or "Candidate Name"))
    name_run.bold = True
    name_run.font.size = Pt(19)
    name_run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    if content.headline:
        hl = doc.add_paragraph()
        hl.paragraph_format.space_after = Pt(2)
        hl_run = hl.add_run(_safe_text(content.headline).upper())
        hl_run.bold = True
        hl_run.font.size = Pt(10)
        hl_run.font.color.rgb = RGBColor(0x03, 0x69, 0xA1)

    contact = _contact_line(profile)
    if contact:
        cp = doc.add_paragraph(contact)
        cp.paragraph_format.space_after = Pt(8)
        for run in cp.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    def add_section_header(title: str) -> None:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(3)
        r = p.add_run(title.upper())
        r.bold = True
        r.font.size = Pt(10.5)
        r.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    # Summary
    add_section_header("Professional Summary")
    sp = doc.add_paragraph(_safe_text(content.summary))
    sp.paragraph_format.space_after = Pt(4)

    # Core Skills (single column, ATS-safe text lines)
    if content.core_skills_grouped:
        add_section_header("Core Technical Skills")
        for group, skills in content.core_skills_grouped.items():
            if not skills:
                continue
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
            p.add_run(f"{group}: ").bold = True
            p.add_run(", ".join(skills))

    # Experience
    if content.experience:
        add_section_header("Professional Experience")
        for exp in content.experience:
            hp = doc.add_paragraph()
            hp.paragraph_format.space_before = Pt(4)
            hp.paragraph_format.space_after = Pt(1)
            hp.add_run(f"{exp.role} — {exp.company}").bold = True
            meta = " | ".join(x for x in [exp.location, exp.date_range] if x)
            if meta:
                mr = hp.add_run(f"   ({meta})")
                mr.font.size = Pt(9)
                mr.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
            for b in exp.bullets:
                bp = doc.add_paragraph(_safe_text(b.text), style="List Bullet")
                bp.paragraph_format.space_after = Pt(1.5)

    # Education
    if content.education:
        add_section_header("Education")
        for edu in content.education:
            ep = doc.add_paragraph()
            ep.paragraph_format.space_after = Pt(2)
            ep.add_run(edu.degree).bold = True
            tail = " | ".join(x for x in [edu.institution, edu.date_range, edu.details] if x)
            if tail:
                ep.add_run(f" — {tail}")

    # Certifications
    if content.certifications:
        add_section_header("Certifications")
        for cert in content.certifications:
            cp = doc.add_paragraph(cert, style="List Bullet")
            cp.paragraph_format.space_after = Pt(1)

    footer = doc.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = footer.add_run("Tailored ATS-Friendly Resume — Generated by JobHunt AI")
    fr.font.size = Pt(8)
    fr.font.color.rgb = RGBColor(0x94, 0xA3, 0xB8)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


class _NumberedCanvas(rl_canvas.Canvas):
    """Two-pass canvas adding subtle 'Page X of Y' running footers."""

    def __init__(self, *args, candidate_label: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []
        self._candidate_label = candidate_label

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        self.saveState()
        self.setStrokeColor(HexColor("#E2E8F0"))
        self.setLineWidth(0.5)
        self.line(0.58 * inch, 0.42 * inch, A4[0] - 0.58 * inch, 0.42 * inch)
        self.setFont("Helvetica", 7.8)
        self.setFillColor(HexColor("#64748B"))
        if self._candidate_label:
            self.drawString(0.58 * inch, 0.27 * inch, self._candidate_label)
        self.drawRightString(A4[0] - 0.58 * inch, 0.27 * inch, f"Page {self._pageNumber} of {page_count}")
        self.restoreState()


def _build_pdf_with_preset(
    profile: CandidateProfile,
    content: TailoredResumeContent,
    out_path: Path,
    *,
    margin_x: float,
    margin_top: float,
    margin_bottom: float,
    body_size: float,
    body_leading: float,
    bullet_gap: float,
    section_before: float,
    name_size: float,
) -> int:
    """Render PDF using a given spacing preset and return resulting page count."""
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=margin_x * inch,
        rightMargin=margin_x * inch,
        topMargin=margin_top * inch,
        bottomMargin=margin_bottom * inch,
        title=f"{_safe_text(profile.full_name)} - {_safe_text(content.headline)}",
    )

    styles = getSampleStyleSheet()
    name_style = ParagraphStyle(
        "JHName",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=name_size,
        leading=name_size + 4,
        textColor=HexColor("#0F172A"),
        spaceAfter=4,
    )
    headline_style = ParagraphStyle(
        "JHHeadline",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=max(body_size - 0.1, 8.6),
        leading=body_size + 3.2,
        textColor=HexColor("#0369A1"),
        spaceAfter=3,
    )
    contact_style = ParagraphStyle(
        "JHContact",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=max(body_size - 1.1, 7.8),
        leading=body_size + 1.8,
        textColor=HexColor("#475569"),
        spaceAfter=8,
    )
    section_style = ParagraphStyle(
        "JHSection",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=body_size + 0.8,
        leading=body_size + 3.8,
        textColor=HexColor("#0F172A"),
        spaceBefore=section_before,
        spaceAfter=2.5,
    )
    body_style = ParagraphStyle(
        "JHBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=body_size,
        leading=body_leading,
        textColor=HexColor("#1E293B"),
        spaceAfter=3.5,
    )
    bullet_style = ParagraphStyle(
        "JHBullet",
        parent=body_style,
        leftIndent=13,
        firstLineIndent=-7.5,
        spaceAfter=bullet_gap,
    )
    role_style = ParagraphStyle(
        "JHRole",
        parent=body_style,
        fontName="Helvetica-Bold",
        fontSize=body_size + 0.4,
        leading=body_leading + 1,
        spaceBefore=4,
        spaceAfter=4,
        textColor=HexColor("#0F172A"),
    )

    story = [Paragraph(html.escape(_safe_text(profile.full_name or "Candidate Name")), name_style)]
    if content.headline:
        story.append(Paragraph(html.escape(_safe_text(content.headline).upper()), headline_style))
    contact = _safe_text(_contact_line(profile))
    if contact:
        story.append(Paragraph(html.escape(contact), contact_style))
    story.append(HRFlowable(width="100%", thickness=0.6, color=HexColor("#CBD5E1"), spaceAfter=4))

    def add_header(label: str) -> None:
        story.append(Paragraph(html.escape(label.upper()), section_style))
        story.append(HRFlowable(width="100%", thickness=1.0, color=HexColor("#0284C7"), spaceAfter=5))

    add_header("Professional Summary")
    story.append(Paragraph(html.escape(_safe_text(content.summary)), body_style))

    if content.core_skills_grouped:
        add_header("Core Technical Skills")
        for group, skills in content.core_skills_grouped.items():
            if not skills:
                continue
            txt = f"<b>{html.escape(_safe_text(group))}:</b> {html.escape(_safe_text(', '.join(skills)))}"
            story.append(Paragraph(txt, body_style))

    if content.experience:
        add_header("Professional Experience")
        for exp in content.experience:
            meta = " | ".join(x for x in [_safe_text(exp.location), _safe_text(exp.date_range)] if x)
            role_line = f"{html.escape(_safe_text(exp.role))} — {html.escape(_safe_text(exp.company))}"
            if meta:
                role_line += f"  <font size='{max(body_size - 1.0, 7.8):.1f}' color='#475569'>({html.escape(meta)})</font>"
            story.append(Paragraph(role_line, role_style))
            for b in exp.bullets:
                story.append(Paragraph(f"&bull;&nbsp; {html.escape(_safe_text(b.text))}", bullet_style))

    if content.education:
        edu_flow = [
            Paragraph("EDUCATION", section_style),
            HRFlowable(width="100%", thickness=1.0, color=HexColor("#0284C7"), spaceAfter=5),
        ]
        for edu in content.education:
            tail = " | ".join(x for x in [_safe_text(edu.institution), _safe_text(edu.date_range), _safe_text(edu.details)] if x)
            line = f"<b>{html.escape(_safe_text(edu.degree))}</b>"
            if tail:
                line += f" — {html.escape(tail)}"
            edu_flow.append(Paragraph(line, body_style))
        story.append(KeepTogether(edu_flow))

    if content.certifications:
        cert_flow = [
            Paragraph("CERTIFICATIONS", section_style),
            HRFlowable(width="100%", thickness=1.0, color=HexColor("#0284C7"), spaceAfter=5),
        ]
        for cert in content.certifications:
            cert_flow.append(Paragraph(f"&bull;&nbsp; {html.escape(_safe_text(cert))}", bullet_style))
        story.append(KeepTogether(cert_flow))

    story.append(Spacer(1, 4))
    label = f"{_safe_text(profile.full_name)} - {_safe_text(content.headline)}"[:80]
    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(*args, candidate_label=label, **kwargs),
    )

    from pypdf import PdfReader

    return len(PdfReader(str(out_path)).pages)


def render_resume_pdf(
    profile: CandidateProfile,
    content: TailoredResumeContent,
    out_path: Path,
) -> Path:
    """
    Pure-Python single-column ATS-parseable PDF rendered via ReportLab.
    Uses comfortable, readable typography with natural pagination (no hard page limit).
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _build_pdf_with_preset(
        profile,
        content,
        out_path,
        margin_x=0.58,
        margin_top=0.52,
        margin_bottom=0.58,
        body_size=9.5,
        body_leading=13.5,
        bullet_gap=4.0,
        section_before=11.0,
        name_size=19,
    )
    return out_path


def _title_part(value: str, max_len: int = 32) -> str:
    """Sanitize a resume filename segment into clean Title_Case underscores."""
    tokens = re.findall(r"[A-Za-z0-9]+", (value or "").strip())
    if not tokens:
        return "Item"
    joined = "_".join(t if t.isupper() and len(t) <= 4 else t.capitalize() for t in tokens)
    return joined[:max_len].strip("_") or "Item"


def build_resume_stem(
    candidate_name: str,
    profile_name: str,
    company_name: str,
    *,
    date_str: Optional[str] = None,
    template: Optional[str] = None,
    job_id: str = "",
) -> str:
    """Build a clean recruiter-friendly filename stem, e.g. Hemi_Bhavsar_AI_Engineer_Northstar_2026-12-22."""
    from app.config import get_settings

    tpl = template or get_settings().resume_filename_template
    d = (date_str or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
    mapping = {
        "candidate": _title_part(candidate_name or "Candidate", 32),
        "role": _title_part(profile_name or "Role", 36),
        "company": _title_part(company_name or "Company", 28),
        "date": re.sub(r"[^0-9-]", "", d) or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "job_id": _slug(job_id, 16) if job_id else "job",
    }
    try:
        stem = tpl.format(**mapping)
    except Exception:
        stem = f"{mapping['candidate']}_{mapping['role']}_{mapping['company']}_{mapping['date']}"
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return stem[:120] or "Tailored_Resume"


def get_resume_meta_path(pdf_path: Path) -> Path:
    """Keep internal JSON UI diff metadata hidden inside .meta/ so tailored_resumes/ holds ONLY 1 PDF per job."""
    meta_dir = pdf_path.parent / ".meta"
    meta_dir.mkdir(parents=True, exist_ok=True)
    return meta_dir / f"{pdf_path.stem}.json"


def save_tailored_resumes(
    profile: CandidateProfile,
    content: TailoredResumeContent,
    company_name: str,
    profile_name: str,
    out_dir: Path,
    *,
    template: Optional[str] = None,
    generate_docx: bool = False,
) -> Tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    base_stem = build_resume_stem(
        profile.full_name,
        profile_name,
        company_name,
        template=template,
        job_id=content.job_id,
    )
    stem = base_stem
    # Prevent collisions if two different jobs share the exact same candidate + company
    candidate_pdf = out_dir / f"{stem}.pdf"
    if candidate_pdf.exists():
        stem = f"{base_stem}_{_slug(content.job_id, 6)}"
    pdf_path = out_dir / f"{stem}.pdf"
    docx_path = out_dir / f"{stem}.docx"
    render_resume_pdf(profile, content, pdf_path)
    if generate_docx:
        render_resume_docx(profile, content, docx_path)
    return docx_path, pdf_path
