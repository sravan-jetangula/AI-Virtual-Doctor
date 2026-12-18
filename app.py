import os, uuid, sqlite3, tempfile, io
from xml.sax.saxutils import escape
import streamlit as st
import speech_recognition as sr
from groq import Groq
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from datetime import datetime
from clinical_safety import assess_safety, TriageLevel

# ================= PAGE CONFIG =================
st.set_page_config(page_title="AI Virtual Doctor", page_icon="🩺", layout="wide")

# ================= CSS =================
st.markdown("""
<style>
.patient-card,.chat-card{
background:white;padding:15px;border-radius:14px;
box-shadow:0 4px 10px rgba(0,0,0,.08)
}
</style>
""", unsafe_allow_html=True)

# ================= GROQ =================
API_KEY = os.getenv("GROQ_API_KEY")
if not API_KEY:
    st.error("GROQ_API_KEY missing")
    st.stop()

client = Groq(api_key=API_KEY)

# Groq deprecated "llama-3.1-8b-instant" (announced June 17, 2026).
# Their recommended replacement is "openai/gpt-oss-20b".
# If you ever hit a model_decommissioned / NotFoundError again, check
# https://console.groq.com/docs/deprecations and swap the model string below.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

# ================= DATABASE =================
conn = sqlite3.connect("patients.db", check_same_thread=False)
c = conn.cursor()
c.execute("""
CREATE TABLE IF NOT EXISTS patients(
id TEXT PRIMARY KEY,
name TEXT, age INT, gender TEXT,
phone TEXT, weight TEXT, allergy TEXT, language TEXT,
medical_conditions TEXT, current_medications TEXT, past_surgeries TEXT,
symptom_duration TEXT
)
""")
conn.commit()

# Backward-compatible schema migration for existing patients.db files.
_existing_patient_columns = {
    row[1] for row in c.execute("PRAGMA table_info(patients)").fetchall()
}
for _column, _sql_type in (
    ("medical_conditions", "TEXT"),
    ("current_medications", "TEXT"),
    ("past_surgeries", "TEXT"),
    ("symptom_duration", "TEXT"),
):
    if _column not in _existing_patient_columns:
        c.execute(f"ALTER TABLE patients ADD COLUMN {_column} {_sql_type}")
conn.commit()

# ================= SESSION =================
st.session_state.setdefault("page", "welcome")
st.session_state.setdefault("chat", [])
st.session_state.setdefault("final_rx", "")
st.session_state.setdefault("show_patient", True)
st.session_state.setdefault("last_audio_id", None)
st.session_state.setdefault("clinician_authenticated", False)
st.session_state.setdefault("clinician_review", None)
st.session_state.setdefault("consultation_complete", False)
st.session_state.setdefault("final_report_text", "")

# ================= VOICE =================
def voice_to_text(audio, lang):
    r = sr.Recognizer()
    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as temp_audio:
        temp_audio.write(audio.getvalue())
        path = temp_audio.name
    try:
        with sr.AudioFile(path) as src:
            data = r.record(src)
        return r.recognize_google(
            data,
            language={"English":"en-IN","Hindi":"hi-IN","Telugu":"te-IN"}.get(lang,"en-IN")
        )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

# ================= FINAL CONSULTATION REPORT PDF =================
def create_final_report_pdf(patient, report_text, chat_messages=None):
    """Create a detailed patient-facing consultation report after the patient finishes."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        rightMargin=2*cm, leftMargin=2*cm,
        topMargin=1.7*cm, bottomMargin=1.7*cm
    )
    styles = getSampleStyleSheet()
    transcript = [
        f"{'Patient' if m.get('role') == 'user' else 'Assistant'}: {m.get('content', '')}"
        for m in (chat_messages or []) if m.get("content")
    ]
    transcript_text = "<br/><br/>".join(escape(str(item)) for item in transcript) or "No consultation messages recorded."
    story = [
        Paragraph("PATIENT CONSULTATION & CARE PLAN REPORT", styles["Title"]),
        Spacer(1, 8),
        Paragraph(
            "<b>Important:</b> This AI-generated report summarizes the consultation. "
            "It is not a diagnosis or a valid prescription. Medication selection and "
            "dosage must be decided by a qualified clinician after examining the patient.",
            styles["BodyText"]
        ),
        Spacer(1, 12),
        Paragraph("Patient Details", styles["Heading2"]),
        Paragraph(
            f"Patient name: {escape(str(patient[1] or 'Not provided'))}<br/>"
            f"Contact number: {escape(str(patient[4] or 'Not provided'))}<br/>"
            f"Age: {escape(str(patient[2] if patient[2] is not None else 'Not provided'))}<br/>"
            f"Sex / gender: {escape(str(patient[3] or 'Not provided'))}<br/>"
            f"Weight: {escape(str(patient[5] or 'Not provided'))} kg<br/>"
            f"Known allergies: {escape(str(patient[6] or 'Not provided'))}<br/>"
            f"Medical conditions: {escape(str(patient[8] or 'Not provided'))}<br/>"
            f"Current medicines: {escape(str(patient[9] or 'Not provided'))}<br/>"
            f"Past surgeries: {escape(str(patient[10] or 'Not provided'))}<br/>"
            f"Consultation duration at registration: {escape(str(patient[11] or 'Not provided'))}<br/>"
            f"Report generated: {datetime.now().strftime('%d %b %Y, %I:%M %p')}",
            styles["BodyText"]
        ),
        Spacer(1, 12),
        Paragraph("Consultation Summary and Care Guidance", styles["Heading2"]),
        Paragraph(escape(str(report_text or "Summary could not be generated. See consultation transcript below.")).replace("\n", "<br/>"), styles["BodyText"]),
        Spacer(1, 12),
        Paragraph("Medication / Prescription", styles["Heading2"]),
        Paragraph(
            "No medication or dosage has been prescribed by this AI system. "
            "A qualified clinician must determine whether medication is appropriate, "
            "and select the medicine, dose, route, frequency, duration, and precautions "
            "after reviewing the patient's age, weight, allergies, medical history, "
            "current medicines, and clinical examination.",
            styles["BodyText"]
        ),
        Spacer(1, 12),
        Paragraph("Consultation Transcript", styles["Heading2"]),
        Paragraph(transcript_text, styles["BodyText"]),
        Spacer(1, 10),
        Paragraph(
            "This prototype may miss warning signs or misunderstand patient statements. "
            "Do not delay urgent medical care while using this application.",
            styles["Italic"]
        ),
    ]
    doc.build(story)
    buffer.seek(0)
    return buffer


# ================= AI =================
def _extract_response_text(message):
    """Normalize Groq response content across string and block-based formats."""
    content = getattr(message, "content", None)
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                value = item.get("text")
            else:
                value = getattr(item, "text", None)
            if isinstance(value, str) and value.strip():
                parts.append(value.strip())
        return "\n".join(parts).strip()
    return ""


def doctor_ai(text, patient, lang):
    # Deterministic escalation guard runs before the language model. It can
    # escalate recognized warning signs but can never clear a patient as safe.
    safety = assess_safety(text, age=patient[2])
    previous_assistant = next(
        (m.get("content", "").lower() for m in reversed(st.session_state.chat)
         if m.get("role") == "assistant"),
        ""
    )
    affirmative = text.strip().lower() in {
        "yes", "yes during nights", "yes at night", "yeah", "y", "yes i do"
    }
    breathing_question = any(term in previous_assistant for term in (
        "shortness of breath", "difficulty breathing", "trouble breathing",
        "breathing difficulty", "breathlessness"
    ))
    if affirmative and breathing_question:
        return (
            "Your yes answer indicates possible breathing difficulty. Please seek "
            "urgent in-person medical assessment now. If breathing is severe, worsening, "
            "or accompanied by chest pain, confusion, or blue lips, call emergency services."
        )
    if safety.level in (TriageLevel.EMERGENCY, TriageLevel.URGENT):
        return safety.patient_message

    prompt = f"""
You are a careful, empathetic health-information assistant in a doctor-consultation
chat. You are not a replacement for a licensed clinician and must not claim to
have examined or diagnosed the patient.

COMMUNICATION RULES:
- Always return a clear, non-empty, user-facing response in {lang}.
- Keep every chat reply concise: normally 1–3 short sentences and under 60 words.
- Ask at most ONE focused follow-up question at a time. Avoid long explanations, repeated disclaimers, and large bullet lists during intake.
- Acknowledge the patient's latest answer and explain briefly why a question matters.
- Never respond with only "k", "m", "n", punctuation, internal reasoning, or blank text.
  If the patient's answer is unclear or very short, politely ask them to clarify.
- Use the conversation history; do not repeat questions already answered.
- Conduct a structured intake over multiple turns. When relevant and not already
  answered, gradually ask about: the main concern; exact onset and duration;
  location and character; severity and whether it is worsening; frequency and
  timing; associated symptoms; triggers and relieving factors; recent injury or
  exposure; relevant medical conditions; allergies; current medicines; and
  pregnancy status when clinically relevant.
- Ask only ONE focused question per turn. Prioritize safety and the most important
  missing information; do not force every question when it is irrelevant.
- Treat patient statements as unverified history, not examination findings.
- When enough history has been gathered, provide a concise factual recap and list
  unresolved questions for clinician review. Do not label the recap as a diagnosis.
- Do not invent symptoms, age, examination findings, diagnoses, or test results.
- Do not prescribe medicines or dosages. Give general safety information only.
- If symptoms suggest urgency, stop routine questioning and clearly recommend
  appropriate in-person medical care.
- Fever lasting 5 days, or a temperature around 103 F (39.4 C), warrants prompt
  same-day clinical assessment. For an infant under 3 months with temperature
  100.4 F (38 C) or higher, recommend emergency medical assessment.
- Mention emergency warning signs when relevant: difficulty breathing, confusion,
  seizure, blue lips, severe dehydration, stiff neck, or inability to wake.
- Do not label a response as a prescription unless a licensed clinician has
  actually provided one.

Patient-provided profile (not independently verified; direct identifiers are excluded):
- Age in years: {patient[2]}
- Gender: {patient[3]}
- Weight: {patient[5] or 'Not provided'} kg
- Known allergies: {patient[6] or 'Not provided'}
- Existing medical conditions: {patient[8] or 'Not provided'}
- Current medicines / supplements: {patient[9] or 'Not provided'}
- Past surgeries: {patient[10] or 'Not provided'}
- Current problem duration at registration: {patient[11] or 'Not provided'}

Use this context to avoid repeating answered questions and to ask relevant follow-ups.
Treat missing information as unknown, not as a negative finding.
Respond in: {lang}.
"""

    # The caller has not yet appended the current message. Build the request from
    # prior turns plus the current turn exactly once.
    messages = [{"role": "system", "content": prompt}]
    messages.extend(st.session_state.chat)
    messages.append({"role": "user", "content": text})

    try:
        res = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.25,
            max_tokens=350
        )
        reply = _extract_response_text(res.choices[0].message) if res.choices else ""
        
        # Some model/API responses may contain no displayable content. Retry once
        # with an explicit plain-text instruction instead of rendering a blank turn.
        if not reply:
            retry_messages = messages + [{
                "role": "user",
                "content": "Please provide the patient with a concise, plain-text response in "
                           f"{lang}. If more information is needed, ask one clear question. "
                           "Do not return an empty response."
            }]
            retry = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=retry_messages,
                temperature=0.1,
                max_tokens=250
            )
            reply = _extract_response_text(retry.choices[0].message) if retry.choices else ""

        if not reply:
            reply = (
                "I'm sorry, I couldn't generate a response just now. "
                "Please send your last answer again in a few words. "
                "If you feel seriously unwell or have emergency symptoms, seek "
                "medical care immediately."
            )

    except Exception as e:
        # Keep the chat usable when the provider is temporarily unavailable.
        st.warning(f"AI service temporarily unavailable: {e}")
        reply = (
            "I'm sorry, the consultation service is temporarily unavailable. "
            "Your message has not been lost. Please try sending it again shortly. "
            "For urgent or worsening symptoms, contact a healthcare professional "
            "or local emergency service."
        )

    return reply

# ================= WELCOME =================
if st.session_state.page == "welcome":
    st.markdown("""
<div style="background:linear-gradient(135deg,#1565c0,#42a5f5);
padding:60px;border-radius:25px;color:white;text-align:center;">
<h1>🩺 AI Virtual Doctor</h1>
<p>AI-assisted consultation and clinician decision support</p>
<p style="font-size:14px;">Educational prototype only — not a doctor, diagnosis, emergency service, or prescription provider.</p>
</div>
""", unsafe_allow_html=True)

    if st.button("🚀 Start Consultation", use_container_width=True):
        st.session_state.page = "register"
        st.rerun()

# ================= REGISTER =================
elif st.session_state.page == "register":
    st.header("📝 Patient Registration")

    name = st.text_input("Name")
    age = st.number_input("Age in completed years (enter 0 if under 1 year)", 0, 120, value=18)
    gender = st.selectbox("Gender", ["Male", "Female"])
    phone = st.text_input("Phone")
    weight = st.text_input("Weight (kg)")
    allergy = st.text_input("Known allergies (include 'None known' if applicable)")
    medical_conditions = st.text_area("Existing medical conditions")
    current_medications = st.text_area("Current medicines / supplements")
    past_surgeries = st.text_area("Past surgeries / major procedures")
    symptom_duration = st.text_input("How long have you had the current problem? (optional)")
    lang = st.selectbox("Language", ["English", "Hindi", "Telugu"])
    data_consent = st.checkbox(
        "I understand this is an educational AI assistant, not a doctor. "
        "My consultation text and relevant health details will be sent to Groq "
        "for AI responses, and voice recordings are sent to Google's speech "
        "recognition service for transcription. I agree to continue and will "
        "not enter information I am not comfortable sharing."
    )

    if st.button("Proceed"):
        if not data_consent:
            st.error("Please review and accept the data-processing notice to continue.")
            st.stop()
        if not name.strip():
            st.error("Please enter the patient's name.")
            st.stop()
        pid = str(uuid.uuid4())[:8]
        c.execute(
            """INSERT INTO patients
            (id, name, age, gender, phone, weight, allergy, language,
             medical_conditions, current_medications, past_surgeries, symptom_duration)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (pid, name.strip(), age, gender, phone, weight, allergy, lang,
             medical_conditions, current_medications, past_surgeries, symptom_duration)
        )
        conn.commit()
        st.session_state.pid = pid
        st.session_state.language = lang
        st.session_state.page = "consult"
        st.rerun()

# ================= CONSULT =================
else:
    c.execute("SELECT * FROM patients WHERE id=?", (st.session_state.pid,))
    patient = c.fetchone()

    if st.button("<<" if st.session_state.show_patient else ">>"):
        st.session_state.show_patient = not st.session_state.show_patient
        st.rerun()

    if st.session_state.show_patient:
        left, right = st.columns([1.3, 3.7])
    else:
        right = st.container()

    if st.session_state.show_patient:
        with left:
            st.markdown("<div class='patient-card'>", unsafe_allow_html=True)
            st.subheader("👤 Patient Information")
            st.write(f"**Name:** {patient[1]}")
            st.write(f"**Age:** {patient[2]}")
            st.write(f"**Gender:** {patient[3]}")
            st.write(f"**Phone:** {patient[4]}")
            st.write(f"**Weight:** {patient[5]} kg")
            st.write(f"**Allergies:** {patient[6]}")
            st.write(f"**Medical conditions:** {patient[8] or 'Not provided'}")
            st.write(f"**Current medicines:** {patient[9] or 'Not provided'}")
            st.write(f"**Past surgeries:** {patient[10] or 'Not provided'}")
            st.write(f"**Symptom duration:** {patient[11] or 'Not provided'}")
            st.write(f"**Language:** {patient[7]}")
    
            st.markdown("</div>", unsafe_allow_html=True)



    with right:
        st.markdown("<div class='chat-card'>", unsafe_allow_html=True)
        st.subheader("💬 Doctor Consultation")

        for m in st.session_state.chat:
            st.chat_message(m["role"]).write(m["content"])

        with st.expander("🎤 Voice / 📎 Reports", expanded=False):
            audio = st.audio_input("Record a voice message")
            uploaded_reports = st.file_uploader(
                "Attach reports (PDF / JPG / PNG — not yet analyzed by AI)",
                type=["pdf", "jpg", "jpeg", "png"],
                accept_multiple_files=True,
            )
            if uploaded_reports:
                st.info(
                    f"{len(uploaded_reports)} file(s) selected. This prototype does not "
                    "read, analyze, or save these report attachments to the patient record."
                )

        if audio:
            audio_id = str(audio)
            if audio_id != st.session_state.last_audio_id:
                try:
                    text = voice_to_text(audio, st.session_state.language)
                    st.session_state.last_audio_id = audio_id
                    reply = doctor_ai(text, patient, st.session_state.language)
                    st.session_state.chat.append({"role": "user", "content": text})
                    st.session_state.chat.append({"role": "assistant", "content": reply})
                    st.rerun()
                except Exception as e:
                    st.warning(f"Voice unclear: {e}")

        user_text = st.chat_input("Describe your problem")
        if user_text:
            reply = doctor_ai(user_text, patient, st.session_state.language)
            st.session_state.chat.append({"role": "user", "content": user_text})
            st.session_state.chat.append({"role": "assistant", "content": reply})
            st.rerun()

        if not st.session_state.consultation_complete:
            if st.button("Finish consultation & generate final report", type="primary"):
                history = "\n".join(
                    f"{'Patient' if m['role'] == 'user' else 'Assistant'}: {m['content']}"
                    for m in st.session_state.chat
                )
                try:
                    final_response = client.chat.completions.create(
                        model=GROQ_MODEL,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "Create a detailed, patient-friendly consultation report in "
                                    f"{st.session_state.language}. Summarize reported symptoms, "
                                    "duration, relevant positive and negative answers, risk factors, "
                                    "and recommended next steps. Use headings: Symptoms & History; "
                                    "Clinical Summary (not a diagnosis); Care & Self-care Guidance; "
                                    "Warning Signs; Follow-up. Keep the chat concise but make this "
                                    "report detailed and readable. Do not prescribe, name a medicine "
                                    "as a treatment recommendation, or provide any medication dose. "
                                    "State that a clinician must decide medicines and dosage. Do not "
                                    "invent facts; mark unknown details as not provided."
                                )
                            },
                            {
                                "role": "user",
                                "content": (
                                    f"Patient age: {patient[2]}; sex: {patient[3]}; weight: {patient[5]} kg; "
                                    f"allergies: {patient[6]}; conditions: {patient[8]}; "
                                    f"current medicines: {patient[9]}; past surgeries: {patient[10]}. "
                                    f"Consultation transcript:\n{history}"
                                )
                            }
                        ],
                        temperature=0.15,
                        max_tokens=1200
                    )
                    st.session_state.final_report_text = _extract_response_text(final_response.choices[0].message)
                except Exception:
                    st.session_state.final_report_text = (
                        "The AI summary service was unavailable. The full conversation transcript "
                        "is included below for review."
                    )
                st.session_state.consultation_complete = True
                st.rerun()
        else:
            st.success("Consultation completed. Your final report is ready.")
            final_pdf = create_final_report_pdf(
                patient, st.session_state.final_report_text, st.session_state.chat
            )
            st.download_button(
                "⬇ Download Final Consultation Report (PDF)",
                data=final_pdf.getvalue(),
                file_name="Patient_Consultation_Report.pdf",
                mime="application/pdf",
                key="download_final_consultation_report"
            )
            if st.button("Start a new consultation"):
                for key in ("chat", "final_rx", "pid", "language", "consultation_complete", "final_report_text", "last_audio_id"):
                    st.session_state.pop(key, None)
                st.session_state.chat = []
                st.session_state.consultation_complete = False
                st.session_state.final_report_text = ""
                st.session_state.page = "welcome"
                st.rerun()

        st.markdown("</div>", unsafe_allow_html=True)

