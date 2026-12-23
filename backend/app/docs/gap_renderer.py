"""Render Agent 2 Gap Analysis reports as both Markdown (.md) and Word (.docx)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Tuple

from docx import Document
from docx.shared import Inches, Pt, RGBColor

from app.models import GapAnalysisResult


def _slug(value: str, max_len: int = 32) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", (value or "").strip()).strip("_").lower()
    return clean[:max_len] or "item"


def render_gap_markdown(gap: GapAnalysisResult) -> str:
    lines = [
        f"# Gap Analysis: {gap.profile_name} — {gap.company_name}",
        "",
        f"- **Job ID:** `{gap.job_id}`",
        f"- **Suitability Verdict:** **{gap.suitability_verdict}**",
        f"- **Baseline ATS Score (Before Tailoring):** **{gap.ats_score_before}/100**",
        "",
        "## 1. Matched Strengths (Already in Your Resume)",
    ]
    if gap.matched_strengths:
        for s in gap.matched_strengths:
            lines.append(f"- {s}")
    else:
        lines.append("- None explicitly matched — review job requirements carefully.")

    lines.extend(["", "## 2. Missing or Under-Emphasized Requirements"])
    if gap.missing_items:
        for item in gap.missing_items:
            note = f" — {item.note}" if item.note else ""
            lines.append(f"- **[{item.priority}]** {item.skill_or_requirement}{note}")
    else:
        lines.append("- No major missing requirements identified.")

    lines.extend(["", "## 3. Content to Trim, Shorten, or De-emphasize"])
    if gap.removable_or_trim_items:
        for r in gap.removable_or_trim_items:
            lines.append(f"- {r}")
    else:
        lines.append("- Existing content is broadly aligned; keep wording crisp and impact-focused.")

    lines.extend(
        [
            "",
            "## 4. Recommended Resume Modifications (Input to Agent 3)",
            f"### Summary Direction\n{gap.summary_recommendation or 'Align headline and summary to target role.'}",
            "",
            "### Suggested Skills Priority Order",
        ]
    )
    if gap.skills_order_recommendation:
        lines.append(", ".join(gap.skills_order_recommendation))
    else:
        lines.append("Lead with the core required tools from the job description.")

    lines.extend(["", "### Experience Bullet Tweaks"])
    if gap.experience_recommendations:
        for rec in gap.experience_recommendations:
            lines.append(f"- {rec}")
    else:
        lines.append("- Surface quantified achievements matching core job responsibilities.")

    if gap.blocker_warnings:
        lines.extend(["", "## 5. Blockers & Risk Warnings"])
        for w in gap.blocker_warnings:
            lines.append(f"- Warning: {w}")

    if gap.citations:
        lines.extend(["", "## Grounding Source Citations (RAG)"])
        lines.append(", ".join(f"`{c}`" for c in gap.citations))

    return "\n".join(lines) + "\n"


def render_gap_docx(gap: GapAnalysisResult, out_path: Path) -> Path:
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)

    title = doc.add_heading(f"Gap Analysis: {gap.profile_name}", level=0)
    for run in title.runs:
        run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    meta = doc.add_paragraph()
    meta.add_run(f"Company: {gap.company_name}   |   ").bold = True
    meta.add_run(f"Job ID: {gap.job_id}   |   ")
    meta.add_run(f"ATS Before: {gap.ats_score_before}/100   |   ").bold = True
    meta.add_run(f"Verdict: {gap.suitability_verdict}")

    def add_bullets(heading: str, items: list[str], fallback: str) -> None:
        h = doc.add_heading(heading, level=1)
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)
            run.font.size = Pt(13)
        if items:
            for it in items:
                doc.add_paragraph(it, style="List Bullet")
        else:
            doc.add_paragraph(fallback)

    add_bullets("1. Matched Strengths", gap.matched_strengths, "No direct matches flagged.")
    missing_lines = [
        f"[{m.priority}] {m.skill_or_requirement}" + (f" — {m.note}" if m.note else "")
        for m in gap.missing_items
    ]
    add_bullets("2. Missing or Weak Requirements", missing_lines, "No major missing requirements.")
    add_bullets("3. Content to Trim or De-emphasize", gap.removable_or_trim_items, "Existing resume is concise.")

    h4 = doc.add_heading("4. Tailoring Blueprint for Agent 3", level=1)
    for run in h4.runs:
        run.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)
        run.font.size = Pt(13)
    if gap.summary_recommendation:
        p = doc.add_paragraph()
        p.add_run("Summary Direction: ").bold = True
        p.add_run(gap.summary_recommendation)
    if gap.skills_order_recommendation:
        p = doc.add_paragraph()
        p.add_run("Skills Priority Order: ").bold = True
        p.add_run(", ".join(gap.skills_order_recommendation))
    for rec in gap.experience_recommendations:
        doc.add_paragraph(rec, style="List Bullet")

    if gap.blocker_warnings:
        add_bullets("5. Blocker & Risk Warnings", gap.blocker_warnings, "")

    if gap.citations:
        p = doc.add_paragraph()
        p.add_run("RAG Source Citations: ").bold = True
        p.add_run(", ".join(gap.citations))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def save_gap_reports(gap: GapAnalysisResult, out_dir: Path) -> Tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{gap.job_id}_{_slug(gap.company_name, 20)}_{_slug(gap.profile_name, 24)}_gap"
    md_path = out_dir / f"{stem}.md"
    docx_path = out_dir / f"{stem}.docx"
    md_path.write_text(render_gap_markdown(gap), encoding="utf-8")
    render_gap_docx(gap, docx_path)
    return md_path, docx_path
