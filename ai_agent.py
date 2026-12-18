"""Legacy Groq helper kept for backwards compatibility.

The AI component provides general health information and intake support only.
It must not diagnose or generate prescriptions.
"""
from __future__ import annotations

import os
from groq import Groq

DEFAULT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


def get_client():
    key = os.getenv("GROQ_API_KEY")
    return Groq(api_key=key) if key else None


def get_ai_response(user_input, history=None, patient_context=None, language="English"):
    client = get_client()
    if client is None:
        return "The AI service is not configured. Please contact the application administrator."

    system_prompt = (
        "You are an empathetic health-information and consultation-intake assistant, "
        "not a doctor. Do not diagnose, prescribe medicines or dosages, claim to have "
        "examined the patient, or replace a qualified clinician. Ask one focused "
        "follow-up question at a time. Do not invent patient facts. Escalate emergency "
        "warning signs and recommend in-person care when appropriate. Respond in "
        f"{language}. This is not a substitute for professional medical care."
    )
    messages = [{"role": "system", "content": system_prompt}]
    if patient_context:
        messages.append({
            "role": "system",
            "content": "Patient-provided context (not independently verified): "
                       + str(patient_context)[:4000],
        })
    for item in history or []:
        if isinstance(item, dict):
            role = item.get("role")
            content = item.get("content", "")
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            role, content = item
            role = "user" if role == "Patient" else "assistant"
        else:
            continue
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            messages.append({"role": role, "content": content[:6000]})
    messages.append({"role": "user", "content": str(user_input)[:6000]})

    try:
        response = client.chat.completions.create(
            model=DEFAULT_MODEL,
            messages=messages,
            temperature=0.2,
            max_tokens=800,
        )
        content = response.choices[0].message.content if response.choices else None
        return content.strip() if isinstance(content, str) and content.strip() else (
            "I couldn't generate a response just now. Please try again or contact a clinician."
        )
    except Exception:
        return (
            "The AI service is temporarily unavailable. Please try again later. "
            "For urgent or worsening symptoms, seek medical care."
        )


def generate_prescription(*_args, **_kwargs):
    """Removed unsafe legacy behavior that generated medication instructions."""
    raise RuntimeError(
        "Autonomous AI prescriptions are disabled. A qualified clinician must "
        "assess the patient and independently make any prescribing decision."
    )
