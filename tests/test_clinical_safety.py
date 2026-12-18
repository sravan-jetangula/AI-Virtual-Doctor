import unittest

from clinical_safety import TriageLevel, assess_safety


class ClinicalSafetyTests(unittest.TestCase):
    def test_emergency_chest_pain_escalates(self):
        result = assess_safety("I have severe chest pain")
        self.assertEqual(result.level, TriageLevel.EMERGENCY)
        self.assertIn("chest pain", result.matched_signals)

    def test_breathlessness_escalates(self):
        self.assertEqual(
            assess_safety("I am having difficulty breathing").level,
            TriageLevel.EMERGENCY,
        )

    def test_blue_lips_escalate(self):
        self.assertEqual(assess_safety("My lips are blue").level, TriageLevel.EMERGENCY)

    def test_high_fever_escalates(self):
        result = assess_safety("I have fever and temperature 103 F")
        self.assertEqual(result.level, TriageLevel.URGENT)
        self.assertIn("very high reported temperature", result.matched_signals)

    def test_103_degrees_without_unit_escalates(self):
        result = assess_safety("My temperature is 103 degrees and I have fever")
        self.assertEqual(result.level, TriageLevel.URGENT)

    def test_prolonged_fever_escalates(self):
        result = assess_safety("I have fever for 5 days")
        self.assertEqual(result.level, TriageLevel.URGENT)

    def test_routine_message_is_not_a_clearance(self):
        result = assess_safety("I have a mild headache")
        self.assertEqual(result.level, TriageLevel.ROUTINE)
        self.assertIn("not mean the symptoms are safe", result.patient_message)

    def test_infant_fever_escalates(self):
        result = assess_safety("My baby has fever", age=0)
        self.assertEqual(result.level, TriageLevel.URGENT)
        self.assertIn("fever in an infant under one year", result.matched_signals)

    def test_empty_message_unknown(self):
        self.assertEqual(assess_safety("").level, TriageLevel.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
