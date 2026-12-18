"""Messages to passengers: OTP codes, tickets, cancellations.

SMS_PROVIDER chooses how they are sent:
  console  (default) prints them in the API log. For local testing only: nobody receives them.
A real SMS / WhatsApp provider is added as one more function in PROVIDERS below, taking
(phone, kind, text, data) and raising an exception when the provider refuses the message.

Sending never breaks a booking: errors are logged and the booking stays as it is.
"""
import logging
import os
from zoneinfo import ZoneInfo

log = logging.getLogger("hellobus.notify")
SENT: list[dict] = []          # the console provider keeps the last messages here (tests read it)


def _console(phone: str, kind: str, text: str, data: dict):
    SENT.append({"phone": phone, "kind": kind, "text": text, "data": data})
    del SENT[:-50]
    print(f"[notify:{kind}] to {phone}: {text}", flush=True)


PROVIDERS = {"console": _console}


def provider_name() -> str:
    return os.environ.get("SMS_PROVIDER", "console").strip().lower() or "console"


def is_real() -> bool:
    """True when messages actually reach phones (anything but the console provider)."""
    return provider_name() != "console"


def send(phone: str, kind: str, text: str, **data) -> bool:
    fn = PROVIDERS.get(provider_name())
    if fn is None:
        log.error("SMS_PROVIDER %r is not supported; message not sent", provider_name())
        return False
    try:
        fn(phone, kind, text, data)
        return True
    except Exception as e:  # never let a message failure break the booking
        log.error("sending %s to %s failed: %s", kind, phone, e)
        return False


def send_otp(phone: str, code: str) -> bool:
    return send(phone, "otp", f"Hello Bus: તમારો OTP {code} છે. 5 મિનિટ માટે માન્ય. કોઈને કહેશો નહીં.", code=code)


def send_ticket(t: dict) -> bool:
    """t is a row of main.TICKET_SQL (with passenger_phone)."""
    when = t["departs_at"].astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d-%m-%Y %H:%M")
    text = (f"Hello Bus ટિકિટ {t['pnr']}: {t['from_gu']} → {t['to_gu']}, {when}. સીટ {', '.join(t['seat_nos'])}. "
            f"ચડવાનું: {t.get('board_gu') or t['from_gu']}. કુલ ₹{t['amount']}.")
    return send(t["passenger_phone"], "ticket", text, pnr=t["pnr"])


def send_cancelled(phone: str, pnr: str, refund: int) -> bool:
    text = f"Hello Bus: ટિકિટ {pnr} રદ થઈ." + (f" ₹{refund} પરત મળશે." if refund else "")
    return send(phone, "cancelled", text, pnr=pnr, refund=refund)
