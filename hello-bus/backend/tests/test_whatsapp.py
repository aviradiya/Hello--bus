"""WhatsApp Cloud API sender (notify.py) against a local stand-in for graph.facebook.com.
Needs no database:  python tests/test_whatsapp.py"""
import json
import os
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import notify  # noqa: E402

PORT = 18768
GOT: list[dict] = []
REFUSE = {"on": False}


class Graph(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        GOT.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if REFUSE["on"]:
            code, out = 400, {"error": {"code": 132001, "message": "Template name does not exist in the translation"}}
        else:
            code, out = 200, {"messaging_product": "whatsapp", "contacts": [{"input": body["to"], "wa_id": body["to"]}],
                              "messages": [{"id": "wamid.TEST"}]}
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


srv = ThreadingHTTPServer(("127.0.0.1", PORT), Graph)
threading.Thread(target=srv.serve_forever, daemon=True).start()

failures = 0


def check(cond, msg):
    global failures
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        failures += 1


os.environ.update({"SMS_PROVIDER": "whatsapp", "WHATSAPP_BASE_URL": f"http://127.0.0.1:{PORT}",
                   "WHATSAPP_API_VERSION": "v23.0"})
os.environ.pop("WHATSAPP_TOKEN", None)
check(notify.channel() == "whatsapp" and notify.is_real(), "channel reported as whatsapp")
check(notify.send_otp("9812345678", "123456") is False and not GOT, "without a token nothing is sent and send reports failure")

os.environ.update({"WHATSAPP_TOKEN": "test-token", "WHATSAPP_PHONE_NUMBER_ID": "1234567890"})
check(notify.send_otp("9812345678", "654321") is True, "OTP accepted")
m = GOT[-1]
check(m["path"] == "/v23.0/1234567890/messages", "posted to /<version>/<phone number id>/messages")
check(m["auth"] == "Bearer test-token", "bearer token sent")
b = m["body"]
check(b["messaging_product"] == "whatsapp" and b["to"] == "919812345678" and b["type"] == "template", "template message to +91 number")
t = b["template"]
check(t["name"] == "hellobus_otp" and t["language"] == {"code": "en"}, "OTP uses the hellobus_otp authentication template")
check(t["components"][0] == {"type": "body", "parameters": [{"type": "text", "text": "654321"}]}, "code in the body")
check(t["components"][1] == {"type": "button", "sub_type": "url", "index": "0",
                             "parameters": [{"type": "text", "text": "654321"}]}, "code in the copy-code button")

ticket = {"pnr": "HB100042", "from_gu": "સુરત", "to_gu": "રાજકોટ", "seat_nos": ["2A", "2B"], "board_gu": "કામરેજ ચોકડી",
          "amount": 960, "departs_at": datetime(2026, 12, 20, 14, 30, tzinfo=timezone.utc), "passenger_phone": "9812345678"}
check(notify.send_ticket(ticket) is True, "ticket accepted")
t = GOT[-1]["body"]["template"]
check(t["name"] == "hellobus_ticket" and t["language"] == {"code": "gu"}, "ticket uses hellobus_ticket in Gujarati")
check([p["text"] for p in t["components"][0]["parameters"]] ==
      ["HB100042", "સુરત → રાજકોટ", "20-12-2026 20:00", "2A, 2B", "કામરેજ ચોકડી", "₹960"],
      "ticket parameters in order: PNR, route, IST time, seats, boarding, amount")
check(len(t["components"]) == 1, "ticket has no button component")

check(notify.send_cancelled("9812345678", "HB100042", 864) is True, "cancellation accepted")
t = GOT[-1]["body"]["template"]
check(t["name"] == "hellobus_cancelled" and [p["text"] for p in t["components"][0]["parameters"]] == ["HB100042", "₹864"],
      "cancellation parameters: PNR, refund")

os.environ["WHATSAPP_TEMPLATE_TICKET"] = "my_ticket_v2"
os.environ["WHATSAPP_LANG"] = "en"
notify.send_ticket(ticket)
t = GOT[-1]["body"]["template"]
check(t["name"] == "my_ticket_v2" and t["language"] == {"code": "en"}, "template name and language can be changed by env")

REFUSE["on"] = True
check(notify.send_cancelled("9812345678", "HB100042", 0) is False, "a refused message reports failure instead of raising")

srv.shutdown()
if failures:
    print(f"\n{failures} WHATSAPP CHECKS FAILED")
    sys.exit(1)
print("\nALL WHATSAPP CHECKS PASSED")
