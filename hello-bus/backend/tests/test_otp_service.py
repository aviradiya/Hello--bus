"""Unit checks for OTP cryptographic primitives; no provider or database required."""
import os
import unittest
from datetime import datetime, timezone

os.environ["OTP_PEPPER"] = "test-only-pepper-which-is-longer-than-32-chars"

from otp_service import (  # noqa: E402
    challenge_times, digest_otp, generate_otp, verify_otp_digest,
)


class OtpPrimitiveTests(unittest.TestCase):
    def test_generated_code_is_six_digits(self):
        for _ in range(100):
            value = generate_otp()
            self.assertEqual(len(value), 6)
            self.assertTrue(value.isdigit())

    def test_digest_is_bound_to_phone_and_challenge(self):
        digest = digest_otp("9876543210", "012345", "challenge-1")
        self.assertTrue(verify_otp_digest("9876543210", "012345", "challenge-1", digest))
        self.assertFalse(verify_otp_digest("9876543211", "012345", "challenge-1", digest))
        self.assertFalse(verify_otp_digest("9876543210", "012345", "challenge-2", digest))
        self.assertFalse(verify_otp_digest("9876543210", "999999", "challenge-1", digest))

    def test_invalid_codes_fail_closed(self):
        self.assertFalse(verify_otp_digest("9876543210", "123", "challenge-1", "x"))
        with self.assertRaises(ValueError):
            digest_otp("9876543210", "12ab56", "challenge-1")

    def test_expiry_and_resend_timestamps(self):
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        expires, resend = challenge_times(now)
        self.assertEqual((expires - now).total_seconds(), 300)
        self.assertEqual((resend - now).total_seconds(), 60)


if __name__ == "__main__":
    unittest.main()
