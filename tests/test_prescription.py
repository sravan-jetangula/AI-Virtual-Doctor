import unittest

from prescription import create_prescription_pdf, create_clinician_handoff_pdf, intake_readiness


class PrescriptionWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.patient = (
            "id1", "Demo Patient", 28, "Female", "0000000000", "60",
            "None known", "English", "None", "None", "None", "2 days",
        )
        self.chat = [
            {"role": "user", "content": "I have a mild cough."},
            {"role": "assistant", "content": "When did it start?"},
            {"role": "user", "content": "It started two days ago."},
            {"role": "assistant", "content": "Any other symptoms?"},
            {"role": "user", "content": "A little throat irritation."},
        ]

    def test_intake_ready_with_required_profile_and_three_patient_turns(self):
        ready, missing, warning = intake_readiness(self.patient, self.chat)
        self.assertTrue(ready)
        self.assertEqual(missing, [])
        self.assertIsNone(warning)

    def test_missing_allergy_information_blocks_completion(self):
        patient = self.patient[:6] + ("",) + self.patient[7:]
        ready, missing, _ = intake_readiness(patient, self.chat)
        self.assertFalse(ready)
        self.assertTrue(any("allergies" in item.lower() for item in missing))

    def test_fewer_than_three_patient_turns_blocks_completion(self):
        ready, missing, _ = intake_readiness(self.patient, self.chat[:3])
        self.assertFalse(ready)
        self.assertTrue(any("three patient answers" in item for item in missing))

    def test_emergency_symptom_blocks_prescription_preparation(self):
        chat = self.chat + [{"role": "user", "content": "I have severe chest pain"}]
        ready, _, warning = intake_readiness(self.patient, chat)
        self.assertFalse(ready)
        self.assertIn("emergency", warning.lower())

    def test_assistant_emergency_escalation_blocks_completion(self):
        chat = self.chat + [
            {"role": "assistant", "content": "Please seek emergency medical care now."},
            {"role": "user", "content": "Yes"},
        ]
        ready, _, warning = intake_readiness(self.patient, chat)
        self.assertFalse(ready)
        self.assertIn("emergency", warning.lower())

    def test_pdf_is_generated(self):
        pdf = create_prescription_pdf(self.patient, "Clinician-checked medicine entry")
        self.assertTrue(pdf.getvalue().startswith(b"%PDF"))
        self.assertGreater(len(pdf.getvalue()), 500)

    def test_urgent_handoff_pdf_is_generated_without_prescribing(self):
        chat = self.chat + [{"role": "user", "content": "I had trouble breathing at night."}]
        pdf = create_clinician_handoff_pdf(
            self.patient, chat, "Seek urgent in-person medical assessment."
        )
        self.assertTrue(pdf.getvalue().startswith(b"%PDF"))
        self.assertGreater(len(pdf.getvalue()), 500)


if __name__ == "__main__":
    unittest.main()
