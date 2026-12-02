import json

import httpx

from bolo.notify import AndroidGateway, LogOnly, WhatsAppCloud, channels_from_env, deliver, e164


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_e164():
    assert e164("9876543210") == "+919876543210"
    assert e164("+91 98765 43210") == "+919876543210"


def test_android_gateway_payload():
    seen = {}

    def h(req):
        seen["url"], seen["body"], seen["auth"] = str(req.url), json.loads(req.content), req.headers["authorization"]
        return httpx.Response(202, json={"id": "m1"})

    env = {"ANDROID_SMS_URL": "http://192.168.1.20:8080/", "ANDROID_SMS_USER": "u", "ANDROID_SMS_PASS": "p"}
    out = deliver("9876543210", "hello", "BOLO-1", [AndroidGateway(env, client(h))])
    assert out["sent"] and out["channel"] == "android" and out["id"] == "m1"
    assert seen["url"] == "http://192.168.1.20:8080/message"
    assert seen["body"] == {"textMessage": {"text": "hello"}, "phoneNumbers": ["+919876543210"]}
    assert seen["auth"].startswith("Basic ")


def test_android_old_api_fallback():
    calls = []

    def h(req):
        calls.append(json.loads(req.content))
        return httpx.Response(400) if "textMessage" in calls[-1] else httpx.Response(202, json={"id": "m2"})

    env = {"ANDROID_SMS_URL": "http://x:8080", "ANDROID_SMS_USER": "u", "ANDROID_SMS_PASS": "p"}
    out = deliver("9876543210", "hi", None, [AndroidGateway(env, client(h))])
    assert out["id"] == "m2" and calls[1] == {"message": "hi", "phoneNumbers": ["+919876543210"]}


def test_failover_android_down_whatsapp_up():
    def down(req):
        raise httpx.ConnectError("phone offline")

    def wa(req):
        body = json.loads(req.content)
        assert body["to"] == "919876543210" and body["text"]["body"] == "hello"
        assert req.headers["authorization"] == "Bearer t"
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    android = AndroidGateway({"ANDROID_SMS_URL": "http://x", "ANDROID_SMS_USER": "u", "ANDROID_SMS_PASS": "p"},
                             client(down))
    whatsapp = WhatsAppCloud({"WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_NUMBER_ID": "123"}, client(wa))
    out = deliver("9876543210", "hello", "BOLO-1", [android, whatsapp, LogOnly()])
    assert out["channel"] == "whatsapp" and out["sent"]
    assert [a["channel"] for a in out["attempts"]] == ["android", "whatsapp"]


def test_whatsapp_template_mode():
    def wa(req):
        body = json.loads(req.content)
        assert body["type"] == "template" and body["template"]["name"] == "bolo_receipt"
        assert body["template"]["components"][0]["parameters"][0]["text"] == "BOLO-9"
        return httpx.Response(200, json={"messages": [{"id": "w"}]})

    ch = WhatsAppCloud({"WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_NUMBER_ID": "1", "WHATSAPP_TEMPLATE": "bolo_receipt"},
                       client(wa))
    assert deliver("9876543210", "x", "BOLO-9", [ch])["sent"]


def test_log_fallback_and_env_skips_unconfigured():
    chans = channels_from_env({"SMS_PROVIDERS": "android,whatsapp,log"})
    assert [c.name for c in chans] == ["log"]
    out = deliver("9876543210", "hello", None, chans)
    assert out["channel"] == "log" and out["sent"] is False and "demo" in out["reason"]


# ---------- Task 16: both channels + staff alerts ----------
class Rec:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.sent = name, fail, []

    def configured(self):
        return True

    def send(self, to, body, ref):
        if self.fail:
            raise RuntimeError(f"{self.name} down")
        self.sent.append((to, body))
        return f"{self.name}-id"


def test_receipt_mode_all_sends_both():
    sms, wa = Rec("android"), Rec("whatsapp")
    out = deliver("9876543210", "hello", "R1", [sms, wa, LogOnly()], mode="all")
    assert out["sent"] and out["channels"] == ["android", "whatsapp"]
    assert sms.sent and wa.sent


def test_mode_all_falls_back_to_log_when_all_fail():
    out = deliver("9876543210", "hello", "R1", [Rec("android", fail=True), LogOnly()], mode="all")
    assert out["sent"] is False and out["channel"] == "log"


def test_alert_never_raises(monkeypatch):
    from bolo import notify

    monkeypatch.setenv("ALERT_TO", "9000000001, 9000000002")
    bad = Rec("android", fail=True)
    res = notify.alert("submitted", "New application", channels=[bad])
    assert len(res) == 2 and all(not r["sent"] for r in res)
    monkeypatch.delenv("ALERT_TO")
    assert notify.alert("submitted", "x", channels=[bad]) == []
