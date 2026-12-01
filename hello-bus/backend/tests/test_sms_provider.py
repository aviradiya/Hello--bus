"""Provider boundary tests; uses a fake adapter and never sends real SMS."""
import unittest

from sms_provider import SmsDeliveryError, deliver_otp


class FakeSmsProvider:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def send_otp(self, *, phone, code, purpose):
        self.calls.append((phone, code, purpose))
        if self.fail:
            raise RuntimeError("sensitive vendor response must not escape")


class SmsProviderTests(unittest.TestCase):
    def test_missing_provider_fails_closed(self):
        with self.assertRaisesRegex(SmsDeliveryError, "not configured"):
            deliver_otp(None, phone="9876543210", code="012345", purpose="booking")

    def test_fake_provider_receives_valid_request(self):
        provider = FakeSmsProvider()
        deliver_otp(provider, phone="9876543210", code="012345", purpose="booking")
        self.assertEqual(provider.calls, [("9876543210", "012345", "booking")])

    def test_provider_failure_is_sanitized(self):
        provider = FakeSmsProvider(fail=True)
        with self.assertRaisesRegex(SmsDeliveryError, "request failed") as caught:
            deliver_otp(provider, phone="9876543210", code="012345", purpose="booking")
        self.assertNotIn("012345", str(caught.exception))
        self.assertNotIn("9876543210", str(caught.exception))
        self.assertNotIn("sensitive vendor response", str(caught.exception))

    def test_invalid_inputs_are_rejected_before_send(self):
        provider = FakeSmsProvider()
        for phone, code, purpose in [
            ("1234567890", "012345", "booking"),
            ("9876543210", "12345", "booking"),
            ("9876543210", "012345", "unknown"),
        ]:
            with self.subTest(phone=phone, code=code, purpose=purpose):
                with self.assertRaises(ValueError):
                    deliver_otp(provider, phone=phone, code=code, purpose=purpose)
        self.assertEqual(provider.calls, [])


if __name__ == "__main__":
    unittest.main()
