"""Database-backed OTP lifecycle checks using a fake SMS adapter only."""
import hashlib
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["OTP_PEPPER"] = "test-only-pepper-which-is-longer-than-32-chars"

import main  # noqa: E402
import customer_otp_api as otp  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from pydantic import ValidationError  # noqa: E402


class FakeProvider:
    def __init__(self):
        self.sent = []

    def send_otp(self, *, phone, code, purpose):
        self.sent.append((phone, code, purpose))


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("PASS:", message)


provider = FakeProvider()
otp.get_sms_provider = lambda: provider
request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
phone = "9888001122"

# No real SMS vendor is contacted; the injected fake captures the one-time code.
issued = otp.request_otp(otp.OtpRequestIn(phone=phone, purpose="booking"), request)
check(len(provider.sent) == 1 and provider.sent[0][0] == phone, "request calls injected fake provider")
check("code" not in issued and "otp" not in issued, "request response never reveals OTP")
check(issued["expires_in_seconds"] == 300 and issued["resend_after_seconds"] == 60,
      "request communicates expiry and resend wait")

challenge_id = issued["challenge_id"]
wrong = otp.OtpVerifyIn(challenge_id=challenge_id, phone=phone, code="999999")
try:
    otp.verify_otp(wrong)
    raise AssertionError("wrong OTP unexpectedly accepted")
except HTTPException as exc:
    check(exc.status_code == 400, "wrong OTP rejected")
with main.db() as conn:
    row = conn.execute("SELECT attempts_used FROM customer_otp_challenges WHERE id=%s", (challenge_id,)).fetchone()
check(row["attempts_used"] == 1, "wrong OTP attempt is committed")

# A separate challenge verifies successfully and yields only an opaque session token.
phone2 = "9888001123"
issued2 = otp.request_otp(otp.OtpRequestIn(phone=phone2, purpose="account"),
                          SimpleNamespace(client=SimpleNamespace(host="127.0.0.2")))
code = provider.sent[-1][1]
verified = otp.verify_otp(otp.OtpVerifyIn(challenge_id=issued2["challenge_id"], phone=phone2, code=code))
check(verified["verified"] is True and len(verified["customer_session"]) >= 40,
      "correct OTP issues opaque customer session")
with main.db() as conn:
    sess = conn.execute("SELECT phone, token_hash FROM customer_sessions WHERE phone=%s ORDER BY created_at DESC LIMIT 1",
                        (phone2,)).fetchone()
check(sess["phone"] == phone2 and sess["token_hash"] != verified["customer_session"],
      "customer session is stored as a hash")

# Verified session is required, scoped to its phone, and can be revoked.
auth = "Bearer " + verified["customer_session"]
check(otp.customer_me(authorization=auth)["phone"] == phone2, "session identifies verified phone")
try:
    otp.customer_me(authorization="")
    raise AssertionError("missing session unexpectedly accepted")
except HTTPException as exc:
    check(exc.status_code == 401, "missing customer session is rejected")
check(otp.customer_logout(authorization=auth)["logged_out"] is True, "customer can revoke session")
try:
    otp.customer_me(authorization=auth)
    raise AssertionError("revoked session unexpectedly accepted")
except HTTPException as exc:
    check(exc.status_code == 401, "revoked session is rejected")

# Missing provider fails closed before a challenge is created.
otp.get_sms_provider = lambda: None
try:
    otp.request_otp(otp.OtpRequestIn(phone="9888001124"), request)
    raise AssertionError("request without provider unexpectedly succeeded")
except HTTPException as exc:
    check(exc.status_code == 503, "missing SMS provider fails closed")

print("ALL OTP API CHECKS PASSED")
