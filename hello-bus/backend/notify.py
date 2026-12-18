"""Messages to passengers: OTP codes, tickets, cancellations.

SMS_PROVIDER chooses how they are sent:
  console   (default) prints them in the API log. For local testing only: nobody receives them.
  whatsapp  WhatsApp Cloud API (Meta). Messages a business starts must use templates approved in
            WhatsApp Manager; their names and parameters are listed in TEMPLATES below.
            Env: WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID, and optionally WHATSAPP_API_VERSION,
            WHATSAPP_LANG (ticket/cancel templates, default gu), WHATSAPP_OTP_LANG (default en),
            WHATSAPP_TEMPLATE_OTP / _TICKET / _CANCELLED (template names).
Another provider is one more function in PROVIDERS, taking (phone, kind, text, data) and
raising an exception when the provider refuses the message.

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


# Template parameters, in order ({{1}}, {{2}}, ...). The text of each template is in the README.
TEMPLATES = {
    "otp": ("WHATSAPP_TEMPLATE_OTP", "hellobus_otp", ["code"]),
    "ticket": ("WHATSAPP_TEMPLATE_TICKET", "hellobus_ticket", ["pnr", "route", "when", "seats", "board", "amount"]),
    "cancelled": ("WHATSAPP_TEMPLATE_CANCELLED", "hellobus_cancelled", ["pnr", "refund"]),
}


class SendError(Exception):
    pass


def _whatsapp(phone: str, kind: str, text: str, data: dict):
    import httpx
    token, number_id = os.environ.get("WHATSAPP_TOKEN", ""), os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
    if not token or not number_id:
        raise SendError("WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID must be set")
    env_name, default_name, fields = TEMPLATES[kind]
    params = [{"type": "text", "text": str(data[f])} for f in fields]
    components = [{"type": "body", "parameters": params}]
    if kind == "otp":
        # Authentication templates carry the code again in their copy-code button.
        components.append({"type": "button", "sub_type": "url", "index": "0",
                           "parameters": [{"type": "text", "text": str(data["code"])}]})
        lang = os.environ.get("WHATSAPP_OTP_LANG", "en")
    else:
        lang = os.environ.get("WHATSAPP_LANG", "gu")
    body = {"messaging_product": "whatsapp", "to": "91" + phone, "type": "template",
            "template": {"name": os.environ.get(env_name, default_name), "language": {"code": lang},
                         "components": components}}
    base = os.environ.get("WHATSAPP_BASE_URL", "https://graph.facebook.com").rstrip("/")
    version = os.environ.get("WHATSAPP_API_VERSION", "v23.0")
    r = httpx.post(f"{base}/{version}/{number_id}/messages", json=body, timeout=10,
                   headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        try:
            err = r.json().get("error", {})
            detail = f"{err.get('code')} {err.get('message')}"
        except ValueError:
            detail = r.text[:200]
        raise SendError(f"WhatsApp refused {kind}: HTTP {r.status_code} {detail}")
    print(f"[notify:{kind}] WhatsApp to {phone}: accepted", flush=True)


PROVIDERS = {"console": _console, "whatsapp": _whatsapp}


def provider_name() -> str:
    return os.environ.get("SMS_PROVIDER", "console").strip().lower() or "console"


def channel() -> str:
    """What the customer site tells people: 'whatsapp', 'sms' or 'console'."""
    p = provider_name()
    return p if p in ("whatsapp", "console") else "sms"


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
    route, seats, board = f"{t['from_gu']} → {t['to_gu']}", ", ".join(t["seat_nos"]), t.get("board_gu") or t["from_gu"]
    text = f"Hello Bus ટિકિટ {t['pnr']}: {route}, {when}. સીટ {seats}. ચડવાનું: {board}. કુલ ₹{t['amount']}."
    return send(t["passenger_phone"], "ticket", text, pnr=t["pnr"], route=route, when=when, seats=seats,
                board=board, amount=f"₹{t['amount']}")


def send_cancelled(phone: str, pnr: str, refund: int) -> bool:
    text = f"Hello Bus: ટિકિટ {pnr} રદ થઈ." + (f" ₹{refund} પરત મળશે." if refund else "")
    return send(phone, "cancelled", text, pnr=pnr, refund=f"₹{refund}")
