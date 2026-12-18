# AI Virtual Doctor

A Streamlit-based **AI-assisted consultation and clinician decision-support prototype**. It collects patient-provided information, supports a conversational intake flow, and creates a downloadable consultation summary. A restricted prototype workspace lets an authorized clinician enter and approve a care plan for the current session.

> **Safety:** The AI is not a doctor and must not independently diagnose, prescribe, or replace in-person care. Medication decisions and clinical plans must be made and approved by a qualified healthcare professional. This project is an educational prototype, not a validated medical device or production clinical system.

## Current features

- Patient registration and basic patient profile
- Adaptive AI consultation chat using Groq
- Text and voice input (English, Hindi, Telugu)
- Consultation summary PDF download
- Clinician review workspace, gated by a server-side access code
- Clinician-entered assessment, care plan, optional medication details, and follow-up instructions
- Downloadable clinician-reviewed care plan PDF after explicit clinician attestation

## Important workflow boundaries

1. The AI gathers information and provides general health information; it does not issue a diagnosis or prescription.
2. Urgent symptoms should be escalated to appropriate medical services rather than handled as routine chat.
3. A clinician must independently verify the patient history, allergies, contraindications, examination findings, and treatment decisions.
4. The app records the clinician's self-reported name and registration number; **it does not verify professional credentials**.
5. The current clinician access-code gate is only a prototype safeguard. It is not secure identity verification, role-based access control, or a substitute for an authenticated clinical system.
6. Current chat and clinician approval state are held in the Streamlit session. Persistent clinical records, audit trails, secure authentication, encryption, access controls, backups, and privacy/regulatory review are not yet implemented.

## Tech stack

- Python and Streamlit
- Groq API
- SQLite patient registration
- SpeechRecognition
- ReportLab PDF generation

## Setup

Install dependencies:

```powershell
pip install -r requirements.txt
```

Set the Groq API key in the current PowerShell session:

```powershell
$env:GROQ_API_KEY = "your_groq_api_key"
```

To enable the prototype clinician workspace, set a separate access code:

```powershell
$env:CLINICIAN_ACCESS_CODE = "use-a-long-random-secret"
```

Start the app:

```powershell
streamlit run app.py
```

Keep secrets out of source control. For deployment, use the hosting platform's secret manager rather than committing keys or access codes.

## Before any real-world clinical use

This prototype needs, at minimum, verified clinician identity and role-based access, patient consent and privacy controls, persistent encrypted records, audit logging, secure document handling, validated clinical safety and escalation pathways, testing with qualified clinicians, and jurisdiction-specific legal/regulatory review. Do not enter real patient data into an unreviewed deployment.

## Project structure

```text
AI-Virtual-Doctor/
├── app.py
├── requirements.txt
└── README.md
```
