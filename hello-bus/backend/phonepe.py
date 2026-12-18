"""PhonePe Payment Gateway, Standard Checkout v2 (UPI, cards, net banking on PhonePe's page).

The endpoints, fields and callback check follow PhonePe's official Python SDK
(github.com/PhonePe/phonepe-pg-sdk-python): OAuth client-credentials token, then
  POST /checkout/v2/pay                          -> redirectUrl for the customer
  GET  /checkout/v2/order/{merchantOrderId}/status
  POST /payments/v2/refund
Callbacks (webhooks) carry  Authorization: sha256("<username>:<password>")  as set on the dashboard.

Env:
  PHONEPE_CLIENT_ID, PHONEPE_CLIENT_SECRET, PHONEPE_CLIENT_VERSION (default 1)   from the PhonePe dashboard
  PHONEPE_ENV = sandbox (default) | production
  PHONEPE_CALLBACK_USERNAME, PHONEPE_CALLBACK_PASSWORD                         the webhook credentials you set there
  SITE_URL   the customer site's address, e.g. https://hellobus.in (PhonePe sends the customer back here)
The gateway is on when PHONEPE_CLIENT_ID and PHONEPE_CLIENT_SECRET are set.
"""
import hashlib
import hmac
import os
import threading
import time

import httpx

URLS = {
    "sandbox": ("https://api-preprod.phonepe.com/apis/pg-sandbox", "https://api-preprod.phonepe.com/apis/pg-sandbox"),
    "production": ("https://api.phonepe.com/apis/pg", "https://api.phonepe.com/apis/identity-manager"),
}
TIMEOUT = httpx.Timeout(15.0, connect=5.0)


class GatewayError(Exception):
    pass


def enabled() -> bool:
    return bool(os.environ.get("PHONEPE_CLIENT_ID") and os.environ.get("PHONEPE_CLIENT_SECRET"))


def _urls():
    env = os.environ.get("PHONEPE_ENV", "sandbox").strip().lower()
    pg, oauth = URLS.get(env, URLS["sandbox"])
    # Overrides exist for tests against a local stand-in; leave them unset in real use.
    return os.environ.get("PHONEPE_PG_BASE_URL", pg).rstrip("/"), os.environ.get("PHONEPE_OAUTH_BASE_URL", oauth).rstrip("/")


_token = {"value": None, "renew_at": 0.0}
_token_lock = threading.Lock()


def _auth_header(force: bool = False) -> str:
    with _token_lock:
        if force or not _token["value"] or time.time() >= _token["renew_at"]:
            _, oauth = _urls()
            r = httpx.post(oauth + "/v1/oauth/token", timeout=TIMEOUT, headers={"Accept": "application/json"}, data={
                "client_id": os.environ["PHONEPE_CLIENT_ID"],
                "client_secret": os.environ["PHONEPE_CLIENT_SECRET"],
                "client_version": os.environ.get("PHONEPE_CLIENT_VERSION", "1"),
                "grant_type": "client_credentials"})
            if r.status_code != 200:
                raise GatewayError(f"token request failed: HTTP {r.status_code}")
            d = r.json()
            _token["value"] = f"{d.get('token_type') or 'O-Bearer'} {d['access_token']}"
            issued, expires = d.get("issued_at") or time.time(), d.get("expires_at") or time.time() + 600
            # Renew half-way through the token's life, as PhonePe's SDK does.
            _token["renew_at"] = issued + (expires - issued) / 2
        return _token["value"]


def _call(method: str, path: str, **kw) -> dict:
    pg, _ = _urls()
    for attempt in (0, 1):
        headers = {"Authorization": _auth_header(force=attempt == 1), "Accept": "application/json",
                   "Content-Type": "application/json"}
        r = httpx.request(method, pg + path, headers=headers, timeout=TIMEOUT, **kw)
        if r.status_code == 401 and attempt == 0:
            continue          # token expired early: fetch a new one once
        if r.status_code >= 400:
            raise GatewayError(f"{method} {path} failed: HTTP {r.status_code} {r.text[:200]}")
        return r.json()
    raise GatewayError("unauthorised")


def create_payment(merchant_order_id: str, amount_paise: int, redirect_url: str, expire_after_s: int,
                   note: str = "") -> dict:
    """Returns {orderId, state, expireAt, redirectUrl}."""
    return _call("POST", "/checkout/v2/pay", json={
        "merchantOrderId": merchant_order_id,
        "amount": amount_paise,
        "expireAfter": expire_after_s,
        "metaInfo": {"udf1": note[:256]} if note else None,
        "paymentFlow": {"type": "PG_CHECKOUT", "message": note[:100] or None,
                        "merchantUrls": {"redirectUrl": redirect_url}},
    })


def order_status(merchant_order_id: str) -> dict:
    """Returns {state: PENDING|COMPLETED|FAILED, amount, orderId, paymentDetails: [{transactionId, state, ...}]}."""
    return _call("GET", f"/checkout/v2/order/{merchant_order_id}/status", params={"details": "false"})


def refund(merchant_refund_id: str, merchant_order_id: str, amount_paise: int) -> dict:
    """Returns {refundId, amount, state}. The refund then completes on PhonePe's side."""
    return _call("POST", "/payments/v2/refund", json={
        "merchantRefundId": merchant_refund_id, "originalMerchantOrderId": merchant_order_id, "amount": amount_paise})


def callback_is_valid(authorization_header: str) -> bool:
    user, pw = os.environ.get("PHONEPE_CALLBACK_USERNAME", ""), os.environ.get("PHONEPE_CALLBACK_PASSWORD", "")
    if not user or not pw or not authorization_header:
        return False
    expected = hashlib.sha256(f"{user}:{pw}".encode()).hexdigest()
    return hmac.compare_digest(expected, authorization_header.strip())
