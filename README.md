# AI Virtual Doctor

An AI-assisted consultation and clinician decision-support prototype built with Streamlit, Groq, SQLite, and ReportLab.

The application helps collect patient-provided information, conducts an adaptive conversational intake, runs a conservative text-based warning-sign check, and prepares a detailed final care-plan document only after a clinician enters and attests to the treatment decisions. The clinician workspace is separated from the patient chat area.

> **Clinical safety notice:** This application is not a doctor, diagnostic device, emergency service, or substitute for professional medical care. The AI must not independently diagnose or prescribe. A qualified clinician must independently assess the patient and make any treatment or medication decision. Do not use this unvalidated prototype to make real patient-care decisions.

## Implemented features

- Patient registration with age, gender, contact, weight, known allergies, existing medical conditions, current medicines/supplements, past surgeries, and symptom duration.
- Explicit registration consent explaining that consultation text/health context is sent to Groq and voice audio is sent to Google's speech-recognition service.
- Direct patient name and phone number are not included in the Groq prompt.
- Backward-compatible SQLite schema migration for the additional history fields.
- Adaptive Groq-powered consultation chat with one focused follow-up question at a time.
- Patient-provided history is passed to the assistant as context; missing fields are explicitly treated as unknown.
- English, Hindi, and Telugu voice-to-text input using the Google Speech Recognition service.
- Conservative pre-model warning-sign escalation for selected emergency and urgent phrases.
- Concise patient-facing chat responses (normally 1–3 short sentences).
- Detailed final PDF generated only after clinician attestation, including patient contact/profile details, consultation history, assessment, care plan, clinician-authorized medication details, home care, lifestyle advice, warning signs, follow-up, and clinician authorization.
- Clinician workspace moved to a separate sidebar expander so it no longer appears as a section below the patient chat.
- Clinician-entered assessment, care plan, optional medication details, follow-up instructions, attestation, and a separate care-plan PDF.
- Unit tests and GitHub Actions checks for Python compilation and safety-rule tests.

## Safety workflow

1. The patient enters their profile and relevant medical history.
2. The AI asks follow-up questions to collect additional information. It does not claim to examine or diagnose the patient.
3. A deterministic safety check runs before the AI response. Recognized emergency or urgent phrases trigger escalation guidance.
4. The assistant provides general health information and continues intake only when no configured escalation phrase is recognized.
5. The clinician workspace is separate. A clinician must enter their own assessment and treatment plan and explicitly attest to the decision.
6. The final PDF download remains unavailable until a clinician has entered and attested to the assessment and care plan. The PDF records clinician-entered medication details and is not generated autonomously by the AI. The application does not validate the clinician's identity or registration number.

**Important limitation:** The safety checker is a small phrase-matching layer, not a validated triage model. It can miss emergencies, misunderstand context, and produce false alarms. A routine result is never a clearance or confirmation that the patient is safe. If an emergency is suspected, seek emergency medical care without waiting for the application.

## Report uploads and voice privacy

The report attachment control is currently a UI placeholder. Selected PDF/image files are not parsed, analyzed, sent to the AI provider, or saved to the patient database. Uploaded bytes may remain temporarily in the Streamlit session while the page is open. Do not assume the AI has reviewed an attached report.

Voice recordings are written temporarily for speech recognition and deleted after processing. Speech recognition uses Google's online recognition service, so audio is not processed entirely locally. Consultation text and relevant health-history fields are sent to Groq for generation. The registration consent notice explains this data flow. Do not use this prototype with real patient data until privacy, security, consent, and legal requirements have been professionally reviewed.

## Setup (Windows PowerShell)

Use Python 3.11 or newer.

```powershell
git clone https://github.com/sravan-jetangula/AI-Virtual-Doctor.git
cd AI-Virtual-Doctor
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:GROQ_API_KEY = "your_groq_api_key"
$env:CLINICIAN_ACCESS_CODE = "use-a-long-random-secret"

streamlit run app.py
```

On Linux/macOS, activate the virtual environment with `source .venv/bin/activate`.

Keep API keys and access codes in environment variables or the hosting platform's secret manager. Never commit secrets to Git.

## Run tests

```powershell
python -m compileall -q .
python -m unittest discover -s tests -v
```

GitHub Actions runs these checks on pushes to `main` and pull requests.

## Prototype limitations / production readiness

This is not production-ready for real patient data. Before any clinical deployment, the project requires:

- Verified clinician identity, professional registration, and role-based authorization.
- Secure authentication, session management, audit logging, and least-privilege access.
- Encryption in transit and at rest, secure database hosting, backups, retention/deletion controls, and incident response.
- Patient consent, privacy notices, data-processing agreements, and jurisdiction-specific legal/regulatory review (including applicable Indian requirements).
- Validated clinical safety pathways, medically reviewed triage rules, multilingual validation, bias testing, and usability testing with qualified clinicians.
- Secure document ingestion with explicit patient consent and provenance tracking.
- Automated tests for the UI, database migration, PDF generation, provider failures, and end-to-end workflows.
- A production deployment configuration and operational monitoring.

The current SQLite database stores patient profile data without application-level encryption. The clinician access code is a basic prototype gate, not identity verification. Clinician approval data is held in the Streamlit session and is not a durable clinical audit record. Do not enter real patient data into an unreviewed deployment.

## Technology

- Python 3.11+
- Streamlit
- Groq API (configured model: `openai/gpt-oss-20b`)
- SQLite
- SpeechRecognition
- ReportLab
- Python unittest / GitHub Actions
