"""A local stand-in for PhonePe's Standard Checkout v2 API, for tests only.
Speaks the same endpoints and fields as phonepe.py uses; the test decides how each order ends."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

STATE = {"orders": {}, "refunds": [], "tokens": 0, "fail_pay": False, "fail_refund": False}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        return self.headers.get("Authorization", "").startswith("O-Bearer tok")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode()
        path = urlparse(self.path).path
        if path == "/v1/oauth/token":
            f = parse_qs(raw)
            if f.get("grant_type") != ["client_credentials"] or f.get("client_id") != ["TESTCLIENT"]:
                return self._send(400, {"code": "BAD_REQUEST"})
            STATE["tokens"] += 1
            now = int(time.time())
            return self._send(200, {"access_token": f"tok{STATE['tokens']}", "token_type": "O-Bearer",
                                    "issued_at": now, "expires_at": now + 3600})
        if not self._authed():
            return self._send(401, {"code": "UNAUTHORIZED"})
        body = json.loads(raw or "{}")
        if path == "/checkout/v2/pay":
            if STATE["fail_pay"]:
                return self._send(500, {"code": "INTERNAL_SERVER_ERROR"})
            assert body["paymentFlow"]["type"] == "PG_CHECKOUT"
            moid = body["merchantOrderId"]
            STATE["orders"][moid] = {"amount": body["amount"], "state": "PENDING", "orderId": "OMO" + moid,
                                     "redirect": body["paymentFlow"]["merchantUrls"]["redirectUrl"]}
            return self._send(200, {"orderId": "OMO" + moid, "state": "PENDING", "expireAt": 0,
                                    "redirectUrl": "https://mercury-uat.phonepe.com/transact/" + moid})
        if path == "/payments/v2/refund":
            if STATE["fail_refund"]:
                return self._send(500, {"code": "INTERNAL_SERVER_ERROR"})
            STATE["refunds"].append(body)
            return self._send(200, {"refundId": "OMR" + body["merchantRefundId"], "amount": body["amount"],
                                    "state": "PENDING"})
        return self._send(404, {"code": "NOT_FOUND"})

    def do_GET(self):
        if not self._authed():
            return self._send(401, {"code": "UNAUTHORIZED"})
        parts = urlparse(self.path).path.split("/")      # /checkout/v2/order/{id}/status
        if len(parts) == 6 and parts[1:4] == ["checkout", "v2", "order"] and parts[5] == "status":
            o = STATE["orders"].get(parts[4])
            if not o:
                return self._send(404, {"code": "ORDER_NOT_FOUND"})
            details = [{"transactionId": "OM" + parts[4], "paymentMode": "UPI_INTENT", "state": o["state"],
                        "amount": o.get("paid", o["amount"])}] if o["state"] != "PENDING" else []
            return self._send(200, {"orderId": o["orderId"], "state": o["state"], "amount": o.get("paid", o["amount"]),
                                    "paymentDetails": details})
        return self._send(404, {"code": "NOT_FOUND"})


def start(port: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
