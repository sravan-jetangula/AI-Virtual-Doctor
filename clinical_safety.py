"""Conservative, explainable safety checks for the AI Virtual Doctor prototype.

This module is not a diagnostic system. It only recognizes a small set of
high-risk phrases and returns escalation guidance for human review. It must
never be used to rule out emergencies or delay seeking care.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class TriageLevel(str, Enum):
    EMERGENCY = "emergency"
    URGENT = "urgent"
    ROUTINE = "routine"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TriageResult:
    level: TriageLevel
    matched_signals: tuple[str, ...]
    patient_message: str


# Broad symptom phrases intentionally favor sensitivity over specificity.
_EMERGENCY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("difficulty breathing", re.compile(r"\b(shortness of breath|difficulty breathing|cannot breathe|can't breathe|trouble breathing| सांस लेने में कठिनाई|శ్వాస తీసుకోవడంలో ఇబ్బంది)\b", re.I)),
    ("chest pain", re.compile(r"\b(chest pain|chest pressure|severe chest tightness|सीने में दर्द|ఛాతి నొప్పి)\b", re.I)),
    ("stroke warning signs", re.compile(r"\b(face droop|facial droop|one[- ]sided weakness|slurred speech|sudden weakness|अचानक कमजोरी|ముఖం వంకర)\b", re.I)),
    ("loss of consciousness or seizure", re.compile(r"\b(unconscious|lost consciousness|not waking|cannot wake|seizure|convulsion|बेहोश|అపస్మారక)\b", re.I)),
    ("other emergency warning signs", re.compile(r"\b(blue lips|bluish lips|lips are blue|lips turning blue|severe dehydration|stiff neck|new confusion|sudden confusion|unable to wake)\b", re.I)),
    ("severe allergic reaction", re.compile(r"\b(throat swelling|tongue swelling|anaphylaxis|swelling with difficulty breathing)\b", re.I)),
    ("severe bleeding", re.compile(r"\b(uncontrolled bleeding|bleeding won't stop|vomiting blood|大量出血)\b", re.I)),
    ("self-harm emergency", re.compile(r"\b(suicidal right now|going to kill myself|overdose on purpose|hurt myself now)\b", re.I)),
)

_URGENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("severe or rapidly worsening pain", re.compile(r"\b(severe pain|unbearable pain|rapidly worsening|getting worse quickly)\b", re.I)),
    ("possible dehydration", re.compile(r"\b(no urine|not urinating|very little urine|unable to keep fluids down)\b", re.I)),
    ("pregnancy warning symptom", re.compile(r"\b(pregnant.{0,30}(bleeding|severe pain)|(bleeding|severe pain).{0,30}pregnan)\b", re.I)),
)


def _matches(text: str, patterns: Iterable[tuple[str, re.Pattern[str]]]) -> list[str]:
    return [label for label, pattern in patterns if pattern.search(text)]


def assess_safety(text: str, age: int | None = None) -> TriageResult:
    """Return conservative escalation guidance; never returns a diagnosis."""
    normalized = (text or "").strip()
    if not normalized:
        return TriageResult(
            TriageLevel.UNKNOWN, (),
            "I could not assess that message. Please describe the symptoms. "
            "If this may be an emergency, seek emergency help now."
        )

    emergency = _matches(normalized, _EMERGENCY_PATTERNS)
    if emergency:
        return TriageResult(
            TriageLevel.EMERGENCY, tuple(emergency),
            "Your message mentions a possible emergency warning sign. Please seek "
            "emergency medical care now or contact your local emergency number. "
            "Do not wait for this chat or drive yourself if you feel unsafe. "
            "This automated check cannot diagnose or rule out an emergency."
        )

    urgent = _matches(normalized, _URGENT_PATTERNS)
    fever = re.search(r"\b(fever|temperature|high temp|बुखार|జ్వరం)\b", normalized, re.I)
    high_temp = re.search(r"\b(103\s?(?:°?\s?f|degrees?(?:\s*f)?)|39\.4\s?°?\s?c|104\s?°?\s?f|40\s?°?\s?c)\b", normalized, re.I)
    prolonged_fever = fever and re.search(r"\b(5|five|6|six|7|seven)\s?(days|दिन|రోజులు)\b", normalized, re.I)

    if age is not None and 0 <= age < 1:
        infant_fever = fever and re.search(r"\b(100\.4\s?°?\s?f|38\s?°?\s?c|fever)\b", normalized, re.I)
        if infant_fever:
            urgent.append("fever in an infant under one year")
    if high_temp:
        urgent.append("very high reported temperature")
    if prolonged_fever:
        urgent.append("fever lasting five days or longer")

    if urgent:
        unique = tuple(dict.fromkeys(urgent))
        return TriageResult(
            TriageLevel.URGENT, unique,
            "Your message may need prompt in-person medical assessment today. "
            "Please contact a qualified healthcare professional or urgent-care "
            "service. If symptoms become severe or any emergency warning sign "
            "appears, seek emergency care immediately. This automated check is "
            "not a diagnosis."
        )

    return TriageResult(
        TriageLevel.ROUTINE, (),
        "No emergency phrase was detected by this limited text check. That does "
        "not mean the symptoms are safe or that an emergency has been ruled out. "
        "Continue the consultation and seek medical help if you are concerned."
    )
