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
GROQ_MODEL = "openai/gpt-oss-20b"

# ================= DATABASE =================
conn = sqlite3.connect("patients.db", check_same_thread=False)
c = conn.cursor()
c.execute("""
CREATE TABLE IF NOT EXISTS patients(
id TEXT PRIMARY KEY,
name TEXT, age INT, gender TEXT,
phone TEXT, weight TEXT, allergy TEXT, language TEXT
)
""")
conn.commit()

# ================= SESSION =================
st.session_state.setdefault("page", "welcome")
st.session_state.setdefault("chat", [])
st.session_state.setdefault("final_rx", "")
st.session_state.setdefault("show_patient", True)
st.session_state.setdefault("last_audio_id", None)

# ================= VOICE =================
def voice_to_text(audio, lang):
    r = sr.Recognizer()
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(audio.read())
        path = f.name
    with sr.AudioFile(path) as src:
        data = r.record(src)
    return r.recognize_google(
        data,
        language={"English":"en-IN","Hindi":"hi-IN","Telugu":"te-IN"}.get(lang,"en-IN")
    )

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
            safe_text = escape(str(message.get("content", ""))).replace("\\n", "<br/>")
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

Patient details: {patient[1]}, age {patient[2]}, gender {patient[3]}.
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
<p>Professional AI-powered medical guidance</p>
</div>
""", unsafe_allow_html=True)

    if st.button("🚀 Start Consultation", use_container_width=True):
        st.session_state.page = "register"
        st.rerun()

# ================= REGISTER =================
elif st.session_state.page == "register":
    st.header("📝 Patient Registration")

    name = st.text_input("Name")
    age = st.number_input("Age", 1, 120)
    gender = st.selectbox("Gender", ["Male", "Female"])
    phone = st.text_input("Phone")
    weight = st.text_input("Weight")
    allergy = st.text_input("Allergy")
    lang = st.selectbox("Language", ["English", "Hindi", "Telugu"])

    if st.button("Proceed"):
        pid = str(uuid.uuid4())[:8]
        c.execute(
            "INSERT INTO patients VALUES (?,?,?,?,?,?,?,?)",
            (pid, name, age, gender, phone, weight, allergy, lang)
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
            st.write(f"**Allergy:** {patient[6]}")
            st.write(f"**Language:** {patient[7]}")
            st.markdown("</div>", unsafe_allow_html=True)

    with right:
        st.markdown("<div class='chat-card'>", unsafe_allow_html=True)
        st.subheader("💬 Doctor Consultation")

        for m in st.session_state.chat:
            st.chat_message(m["role"]).write(m["content"])

        with st.expander("🎤 Voice / 📎 Reports", expanded=False):
            audio = st.audio_input(" ")
            st.file_uploader(" ", accept_multiple_files=True)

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
