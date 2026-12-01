"""Provider-neutral SMS delivery boundary for customer OTP.

No vendor SDK is imported here. A concrete adapter is supplied only after a
provider is selected and configured. The default behavior is fail-closed.
"""
from typing import Protocol


class SmsDeliveryError(RuntimeError):
    """Raised when an OTP cannot be handed to a configured SMS provider."""


class SmsProvider(Protocol):
    def send_otp(self, *, phone: str, code: str, purpose: str) -> None:
        """Submit one OTP SMS. Must raise SmsDeliveryError on delivery failure."""


def deliver_otp(provider: SmsProvider | None, *, phone: str, code: str, purpose: str) -> None:
    """Send via an injected adapter; never pretend delivery succeeded without one."""
    if provider is None:
        raise SmsDeliveryError("SMS provider is not configured")
    if not (phone and phone.isdigit() and len(phone) == 10 and phone[0] in "6789"):
        raise ValueError("invalid Indian mobile number")
    if not (isinstance(code, str) and len(code) == 6 and code.isdigit()):
        raise ValueError("invalid OTP code")
    if purpose not in {"booking", "account", "cancellation"}:
        raise ValueError("invalid OTP purpose")
    try:
        provider.send_otp(phone=phone, code=code, purpose=purpose)
    except SmsDeliveryError:
        raise
    except Exception as exc:
        # Do not include phone, code, or provider response in the exception.
        raise SmsDeliveryError("SMS provider request failed") from exc
