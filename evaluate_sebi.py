import json
import re
import unittest
from unittest.mock import patch

from ask_sebi import QuestionError, ask_sebi, format_answer

PHRASE = "minimum application size"


class TrackerEvaluation(unittest.TestCase):
    def test_known_change(self):
        answer, passages = ask_sebi(
            PHRASE, "How did the minimum application size change in March 2025?"
        )
        amounts = re.sub(r"(?<=\d)[,\s](?=\d)", "", answer)
        self.assertRegex(amounts, r"\b10000\b")
        self.assertRegex(amounts, r"\b1000\b")
        self.assertRegex(answer.lower(), r"lower|reduc|decreas|drop|cut")
        self.assertIn("sebi-2023.pdf, page 3", answer)
        self.assertIn("sebi-2025.pdf, page 1", answer)
        self.assertEqual(len(passages), 2)

    def test_no_match_skips_groq(self):
        with patch("ask_sebi.Groq") as client:
            self.assertEqual(ask_sebi("banana pricing", "What changed?"), (None, []))
            client.assert_not_called()

    def test_missing_evidence(self):
        with patch("ask_sebi.Groq") as client:
            answer, passages = ask_sebi(
                PHRASE, "What was the applicable minimum application size on 3 December 2026?"
            )
            client.assert_not_called()
        self.assertTrue(passages)
        self.assertIn("do not contain enough evidence", answer)

    def test_unretrieved_citation_is_blocked(self):
        passages = [("sebi-2025.pdf", 1, "Example excerpt")]
        with self.assertRaisesRegex(QuestionError, "unverified source"):
            format_answer(
                json.dumps({"status": "answered", "answer": "Example", "citations": [2]}),
                passages,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
