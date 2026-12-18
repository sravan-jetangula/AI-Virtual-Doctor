"""Safe PDF helpers for consultation summaries.

Prescription documents must be created only from a clinician-approved workflow.
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def create_consultation_summary_pdf(patient, text):
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, rightMargin=2 * cm, leftMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
    )
    styles = getSampleStyleSheet()
    patient = patient or {}
    story = [
        Paragraph("AI-Assisted Consultation Summary", styles["Title"]),
        Spacer(1, 8),
        Paragraph(
            "<b>Not a diagnosis or prescription.</b> This document summarizes "
            "information entered in an AI consultation. It is not a substitute "
            "for assessment by a qualified healthcare professional.",
            styles["BodyText"],
        ),
        Spacer(1, 12),
        Paragraph("Patient-provided details", styles["Heading2"]),
        Paragraph(
            f"Name: {escape(str(patient.get('name', 'Not provided')))}<br/>"
            f"Age: {escape(str(patient.get('age', 'Not provided')))}<br/>"
            f"Gender: {escape(str(patient.get('gender', 'Not provided')))}",
            styles["BodyText"],
        ),
        Spacer(1, 12),
        Paragraph("Conversation / notes", styles["Heading2"]),
        Paragraph(escape(str(text or "")).replace("\n", "<br/>"), styles["BodyText"]),
    ]
    document.build(story)
    buffer.seek(0)
    return buffer


def create_prescription_pdf(*_args, **_kwargs):
    """Prevent use of the former AI-generated prescription PDF helper."""
    raise RuntimeError(
        "AI-generated prescriptions are disabled. Use the clinician-reviewed "
        "care-plan workflow after an authorized clinician's independent decision."
    )
