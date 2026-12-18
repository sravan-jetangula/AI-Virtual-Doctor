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

# ================= PDF =================
def create_pdf(patient, chat_messages):
    """Build an in-memory consultation summary; this is not a medical prescription."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        rightMargin=2*cm, leftMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("AI VIRTUAL DOCTOR – CONSULTATION SUMMARY", styles["Title"]),
        Spacer(1, 8),
        Paragraph(
            "<b>Important:</b> This AI-generated document is a conversation summary, "
            "not a medical prescription, diagnosis, or substitute for a clinician.",
            styles["BodyText"]
        ),
        Spacer(1, 14),
        Paragraph("<b>Patient Details</b>", styles["Heading2"]),
        Paragraph(
            f"Name: {escape(str(patient[1] or 'Not provided'))}<br/>"
            f"Age / Gender: {escape(str(patient[2] or 'Not provided'))} / "
            f"{escape(str(patient[3] or 'Not provided'))}<br/>"
            f"Phone: {escape(str(patient[4] or 'Not provided'))}<br/>"
            f"Weight: {escape(str(patient[5] or 'Not provided'))}<br/>"
            f"Allergy: {escape(str(patient[6] or 'Not provided'))}<br/>"
            f"Language: {escape(str(patient[7] or 'Not provided'))}<br/>"
            f"Medical conditions: {escape(str(patient[8] or 'Not provided'))}<br/>"
            f"Current medicines: {escape(str(patient[9] or 'Not provided'))}<br/>"
            f"Past surgeries: {escape(str(patient[10] or 'Not provided'))}<br/>"
            f"Current problem duration: {escape(str(patient[11] or 'Not provided'))}<br/>"
            f"Date: {datetime.now().strftime('%d %b %Y, %I:%M %p')}",
            styles["BodyText"]
        ),
        Spacer(1, 14),
        Paragraph("<b>Consultation Conversation</b>", styles["Heading2"]),
        Spacer(1, 6),
    ]

    if chat_messages:
        for message in chat_messages:
            role = "Patient" if message.get("role") == "user" else "AI Assistant"
            safe_text = escape(str(message.get("content", ""))).replace("\n", "<br/>")
            story.append(Paragraph(f"<b>{role}:</b><br/>{safe_text}", styles["BodyText"]))
            story.append(Spacer(1, 9))
    else:
        story.append(Paragraph("No conversation has been recorded.", styles["BodyText"]))

    story.extend([
        Spacer(1, 12),
        Paragraph(
            "Please consult a qualified healthcare professional for diagnosis and "
            "treatment. Do not start, stop, or change medication based on this summary.",
            styles["Italic"]
        ),
    ])
    doc.build(story)
    buffer.seek(0)
    return buffer


# ================= CLINICIAN-REVIEWED CARE PLAN PDF =================
def create_clinician_care_plan_pdf(patient, review):
    """Create a care-plan document entered and approved by a clinician."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        rightMargin=2*cm, leftMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("CLINICIAN-REVIEWED CARE PLAN", styles["Title"]),
        Spacer(1, 8),
        Paragraph(
            "<b>Clinical document:</b> This plan was entered and approved by the "
            "clinician identified below. This application does not independently "
            "verify professional registration or credentials.",
            styles["BodyText"]
        ),
        Spacer(1, 12),
        Paragraph("<b>Patient Details</b>", styles["Heading2"]),
        Paragraph(
            f"Name: {escape(str(patient[1] or 'Not provided'))}<br/>"
            f"Age: {escape(str(patient[2] or 'Not provided'))}<br/>"
            f"Gender: {escape(str(patient[3] or 'Not provided'))}<br/>"
            f"Allergies recorded: {escape(str(patient[6] or 'Not provided'))}",
            styles["BodyText"]
        ),
        Spacer(1, 12),
        Paragraph("<b>Clinician Assessment</b>", styles["Heading2"]),
        Paragraph(escape(str(review.get("assessment", ""))).replace("\\n", "<br/>"), styles["BodyText"]),
        Spacer(1, 8),
        Paragraph("<b>Clinician-Entered Treatment Plan</b>", styles["Heading2"]),
        Paragraph(escape(str(review.get("plan", ""))).replace("\\n", "<br/>"), styles["BodyText"]),
        Spacer(1, 8),
        Paragraph("<b>Medication details (if prescribed by clinician)</b>", styles["Heading2"]),
        Paragraph(
            f"Medicine: {escape(str(review.get('medicine') or 'Not prescribed'))}<br/>"
            f"Strength / dose: {escape(str(review.get('dose') or 'Not specified'))}<br/>"
            f"Route / frequency: {escape(str(review.get('frequency') or 'Not specified'))}<br/>"
            f"Duration: {escape(str(review.get('duration') or 'Not specified'))}<br/>"
            f"Instructions: {escape(str(review.get('instructions') or 'None entered'))}",
            styles["BodyText"]
        ),
        Spacer(1, 8),
        Paragraph("<b>Follow-up / escalation</b>", styles["Heading2"]),
        Paragraph(escape(str(review.get("follow_up", ""))).replace("\\n", "<br/>"), styles["BodyText"]),
        Spacer(1, 14),
        Paragraph("<b>Clinician attestation</b>", styles["Heading2"]),
        Paragraph(
            f"Clinician name: {escape(str(review.get('clinician_name', '')))}<br/>"
            f"Registration / license number (self-reported): {escape(str(review.get('registration', '')))}<br/>"
            f"Approved at: {escape(str(review.get('approved_at', '')))}",
            styles["BodyText"]
        ),
        Spacer(1, 12),
        Paragraph(
            "This document records the clinician's submitted decision. The clinician "
            "is responsible for verifying the patient, history, allergies, examination, "
            "medication choice, dose, contraindications, and applicable local requirements "
            "before approval. The software does not validate the clinician's credentials.",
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
    if safety.level in (TriageLevel.EMERGENCY, TriageLevel.URGENT):
        return safety.patient_message

    prompt = f"""
You are a careful, empathetic health-information assistant in a doctor-consultation
chat. You are not a replacement for a licensed clinician and must not claim to
have examined or diagnosed the patient.

COMMUNICATION RULES:
- Always return a clear, non-empty, user-facing response in {lang}.
- Ask at most ONE focused follow-up question at a time.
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
            max_tokens=900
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
                max_tokens=500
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

        # Download a safe consultation summary after at least one exchange.
        if st.session_state.chat:
            pdf_buffer = create_pdf(patient, st.session_state.chat)
            st.download_button(
                "⬇ Download Consultation Summary (PDF)",
                data=pdf_buffer.getvalue(),
                file_name="Consultation_Summary.pdf",
                mime="application/pdf",
                key="download_consultation_summary"
            )

        st.markdown("</div>", unsafe_allow_html=True)

        # ================= CLINICIAN REVIEW WORKFLOW =================
        st.divider()
        st.subheader("🩺 Clinician Review")
        st.caption(
            "AI consultation output is a draft for clinical review. No diagnosis or "
            "prescription is issued by the AI."
        )
        with st.expander("Open restricted clinician workspace", expanded=False):
            access_code = os.getenv("CLINICIAN_ACCESS_CODE")
            if not access_code:
                st.warning(
                    "Clinician review is disabled. Configure CLINICIAN_ACCESS_CODE "
                    "in the server environment before enabling this prototype workspace."
                )
            elif not st.session_state.clinician_authenticated:
                entered_code = st.text_input(
                    "Clinician workspace access code", type="password",
                    key="clinician_access_code"
                )
                if st.button("Unlock clinician workspace"):
                    if entered_code and entered_code == access_code:
                        st.session_state.clinician_authenticated = True
                        st.rerun()
                    else:
                        st.error("Incorrect access code.")
            else:
                st.success("Clinician workspace unlocked for this Streamlit session.")
                if st.button("Lock clinician workspace"):
                    st.session_state.clinician_authenticated = False
                    st.rerun()

                st.info(
                    "Prototype limitation: this shared access code is only a basic "
                    "demo gate, not verified clinician authentication. Do not use "
                    "with real patient data until proper identity, authorization, "
                    "audit logging, and secure storage are implemented."
                )
                with st.form("clinician_review_form"):
                    clinician_name = st.text_input("Clinician full name")
                    registration = st.text_input("Professional registration / license number")
                    assessment = st.text_area("Clinical assessment / impression")
                    plan = st.text_area("Treatment and care plan")
                    st.markdown("**Medication (complete only if you, the clinician, decide to prescribe)**")
                    medicine = st.text_input("Medicine name")
                    dose = st.text_input("Strength / dose")
                    frequency = st.text_input("Route / frequency")
                    duration = st.text_input("Duration")
                    instructions = st.text_area("Patient instructions / precautions")
                    follow_up = st.text_area("Follow-up and escalation instructions")
                    attestation = st.checkbox(
                        "I am a qualified, authorized healthcare professional. I have "
                        "reviewed the patient information and am personally responsible "
                        "for this assessment and any medication decision."
                    )
                    submitted = st.form_submit_button("Approve and save clinician-reviewed care plan")
                if submitted:
                    required = [clinician_name.strip(), registration.strip(), assessment.strip(), plan.strip()]
                    if not all(required):
                        st.error("Enter clinician identity, registration number, assessment, and care plan.")
                    elif medicine.strip() and not all([dose.strip(), frequency.strip(), duration.strip()]):
                        st.error("If entering a medicine, complete its strength/dose, route/frequency, and duration.")
                    elif not medicine.strip() and any([dose.strip(), frequency.strip(), duration.strip()]):
                        st.error("Enter a medicine name or clear the medication details.")
                    elif not attestation:
                        st.error("Clinician attestation is required before approval.")
                    else:
                        st.session_state.clinician_review = {
                            "clinician_name": clinician_name.strip(),
                            "registration": registration.strip(),
                            "assessment": assessment.strip(),
                            "plan": plan.strip(),
                            "medicine": medicine.strip(),
                            "dose": dose.strip(),
                            "frequency": frequency.strip(),
                            "duration": duration.strip(),
                            "instructions": instructions.strip(),
                            "follow_up": follow_up.strip(),
                            "approved_at": datetime.now().strftime("%d %b %Y, %I:%M %p"),
                        }
                        st.success("Clinician-reviewed care plan saved for this session.")

                if st.session_state.clinician_review:
                    review = st.session_state.clinician_review
                    st.markdown("#### Saved clinician-reviewed care plan")
                    st.write(f"**Clinician:** {review['clinician_name']}")
                    st.write(f"**Registration (self-reported):** {review['registration']}")
                    st.write(f"**Approved at:** {review['approved_at']}")
                    care_plan_pdf = create_clinician_care_plan_pdf(patient, review)
                    st.download_button(
                        "⬇ Download Clinician-Reviewed Care Plan (PDF)",
                        data=care_plan_pdf.getvalue(),
                        file_name="Clinician_Reviewed_Care_Plan.pdf",
                        mime="application/pdf",
                        key="download_clinician_care_plan"
                    )

