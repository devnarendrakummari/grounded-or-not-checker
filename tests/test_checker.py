"""Tests for the grounded-answer checker. Run: python3 -m unittest discover -s tests -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from checker import check, omitted_facts, split_claims, summarise  # noqa: E402

POLICY = open(os.path.join(os.path.dirname(__file__), "..", "examples", "policy.txt"),
              encoding="utf-8").read()


def verdicts(answer):
    return [v.verdict for v in check(POLICY, answer)]


class TestVerdicts(unittest.TestCase):
    def test_supported_case(self):
        answer = ("You can return unused items within 30 days of delivery "
                  "for a full refund.")
        self.assertEqual(verdicts(answer), ["SUPPORTED"])

    def test_unsupported_case(self):
        answer = "Our loyalty members earn double points on weekends."
        self.assertEqual(verdicts(answer), ["UNSUPPORTED"])

    def test_partial_in_between_case(self):
        # Half backed by policy, half invented (free same-day replacement).
        answer = ("You can return unused items within 30 days of delivery "
                  "for a full refund and a free replacement shipped the same day.")
        self.assertEqual(verdicts(answer), ["PARTIAL"])

    def test_contradicted_by_negation(self):
        self.assertEqual(verdicts("Sale items are eligible for a refund."),
                         ["CONTRADICTED"])

    def test_contradicted_by_number(self):
        self.assertEqual(
            verdicts("Refunds take 30 business days to reach your account."),
            ["CONTRADICTED"])

    def test_off_topic_is_unsupported(self):
        self.assertEqual(
            verdicts("Our office is located near the airport in Bengaluru."),
            ["UNSUPPORTED"])

    def test_evidence_span_returned(self):
        [v] = check(POLICY, "Express shipping costs 199 rupees and arrives "
                            "within 2 business days.")
        self.assertIn("Express shipping", v.evidence)
        self.assertEqual(v.score, 1.0)

    def test_claim_splitting(self):
        claims = split_claims("Refunds take 5 days. Shipping is free. Thanks!")
        self.assertEqual(len(claims), 2)

    def test_omitted_required_facts(self):
        omitted = omitted_facts(POLICY, "Refunds take 5 business days.",
                                ["order number"])
        self.assertEqual(omitted, ["order number"])

    def test_summary_groundedness(self):
        results = check(POLICY,
                        "Sale items are not eligible for a refund. "
                        "We price-match any competitor within 90 days.")
        summary = summarise(results)
        self.assertEqual(summary["SUPPORTED"], 1)
        self.assertEqual(summary["groundedness"], 0.5)


if __name__ == "__main__":
    unittest.main()
