import unittest
from decimal import Decimal

from orbit_guard import PaymentRequest, Policy, _memo_text, evaluate

VENDOR = "G" + "A" * 55
STRANGER = "G" + "B" * 55


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = Policy(allowlist={VENDOR})

    def test_allows_in_policy_payment(self):
        d = evaluate(self.policy,
                     PaymentRequest(VENDOR, Decimal("5"), "API credits"),
                     Decimal("0"))
        self.assertTrue(d.allowed, d.reasons)

    def test_refuses_non_allowlisted_recipient(self):
        d = evaluate(self.policy,
                     PaymentRequest(STRANGER, Decimal("5"), "API credits"),
                     Decimal("0"))
        self.assertFalse(d.allowed)

    def test_refuses_over_per_tx_cap(self):
        d = evaluate(self.policy,
                     PaymentRequest(VENDOR, Decimal("500"), "overspend"),
                     Decimal("0"))
        self.assertFalse(d.allowed)
        self.assertTrue(any("per-transaction" in r for r in d.reasons))

    def test_refuses_over_daily_cap(self):
        d = evaluate(self.policy,
                     PaymentRequest(VENDOR, Decimal("5"), "API credits"),
                     Decimal("22"))
        self.assertFalse(d.allowed)
        self.assertTrue(any("daily cap" in r for r in d.reasons))

    def test_refuses_missing_purpose(self):
        d = evaluate(self.policy, PaymentRequest(VENDOR, Decimal("5"), ""),
                     Decimal("0"))
        self.assertFalse(d.allowed)

    def test_refuses_non_positive_amount(self):
        d = evaluate(self.policy,
                     PaymentRequest(VENDOR, Decimal("0"), "nothing"),
                     Decimal("0"))
        self.assertFalse(d.allowed)

    def test_long_purpose_memo_is_hashed_to_fit(self):
        memo = _memo_text("x" * 200)
        self.assertLessEqual(len(memo.encode()), 28)


if __name__ == "__main__":
    unittest.main()
