import json

import httpx

from bolo import notify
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


# ---------- receipts for feature phones, PDF on WhatsApp ----------
from bolo.events import EventBus  # noqa: E402
from bolo.outputs import receipt_text, send_receipt  # noqa: E402
from bolo.schema import FormSchema, load_form  # noqa: E402
from bolo.session import CallSession  # noqa: E402


def submitted_session(lang, form=None, **answers):
    s = CallSession(form or load_form("delivery_partner_v1"), bus=EventBus())
    for k, v in answers.items():
        s.set_field(k, v)
    s.language, s.status, s.reference = lang, "submitted", "BOLO-261202-AB12"
    return s


def test_receipt_hinglish_is_latin_script():
    text = receipt_text(submitted_session("hi-Latn"))
    assert "BOLO-261202-AB12" in text and not any("ऀ" <= ch <= "ॿ" for ch in text)
    assert "jama" in text.lower()


def test_receipt_malayalam_and_short():
    text = receipt_text(submitted_session("ml"))
    assert any("ഀ" <= ch <= "ൿ" for ch in text) and "BOLO-261202-AB12" in text
    long = FormSchema.model_validate({"form_id": "x_v1", "title": "A" * 120, "fields": [
        {"id": "p", "label": "Mobile", "type": "phone"}]})
    assert len(receipt_text(submitted_session("hi", long))) <= 140  # two Unicode SMS parts at most


def test_receipt_goes_to_first_phone_question(monkeypatch):
    form = FormSchema.model_validate({"form_id": "x_v1", "title": "Hack", "fields": [
        {"id": "team_name", "label": "Team", "type": "text"},
        {"id": "leader_mobile", "label": "Leader mobile", "type": "phone"}]})
    s = submitted_session("en", form, leader_mobile="9876543210")
    sent = {}
    monkeypatch.setattr("bolo.notify.deliver", lambda to, body, ref, **k: sent.update(to=to) or {"sent": True})
    send_receipt(s)
    assert sent["to"] == "9876543210"


def test_whatsapp_document_upload_and_send():
    calls = []

    def h(req):
        calls.append((req.url.path, req.headers.get("content-type", "")[:19], req.content[:4000]))
        if req.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "MEDIA1"})
        return httpx.Response(200, json={"messages": [{"id": "wamid.D"}]})

    wa = WhatsAppCloud({"WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_NUMBER_ID": "123"},
                       client=httpx.Client(transport=httpx.MockTransport(h)))
    mid = wa.send_document("+919876543210", b"%PDF-1.4 test", "BOLO-1.pdf", "Your form")
    assert mid == "wamid.D"
    assert calls[0][0] == "/v21.0/123/media" and calls[0][1] == "multipart/form-data"
    body = json.loads(calls[1][2])
    assert body["type"] == "document" and body["document"] == {"id": "MEDIA1", "filename": "BOLO-1.pdf",
                                                               "caption": "Your form"}
    assert body["to"] == "919876543210"


def test_send_receipt_attaches_pdf_on_whatsapp(monkeypatch):
    s = submitted_session("hi", phone="9876543210")
    docs = []

    class FakeWA:
        name = "whatsapp"

        def configured(self):
            return True

        def send(self, to, body, ref):
            return "w1"

        def send_document(self, to, pdf, filename, caption):
            docs.append((to, pdf[:4], filename))
            return "d1"

    monkeypatch.setattr("bolo.notify.channels_from_env", lambda env=None: [FakeWA()])
    out = send_receipt(s)
    assert out["sent"] and out["pdf"] == {"sent": True, "channel": "whatsapp", "id": "d1"}
    assert docs == [("+919876543210", b"%PDF", "BOLO-261202-AB12.pdf")]
    monkeypatch.setenv("RECEIPT_PDF", "0")
    assert "pdf" not in send_receipt(s)


def test_traccar_gateway_payload():
    seen = {}

    def handler(req):
        seen.update(url=str(req.url), auth=req.headers.get("authorization"), body=json.loads(req.content))
        return httpx.Response(200, text="")

    env = {"TRACCAR_SMS_URL": "http://192.168.1.9:8082/", "TRACCAR_SMS_KEY": "k123"}
    gw = notify.TraccarGateway(env, client=client(handler))
    assert gw.configured() and gw.name == "traccar"
    gw.send("+919876543210", "Bolo: hi", "BOLO-1")
    assert seen == {"url": "http://192.168.1.9:8082/", "auth": "k123",
                    "body": {"to": "+919876543210", "message": "Bolo: hi"}}
    assert not notify.TraccarGateway({}).configured()
    assert "traccar" in notify.CHANNELS


class _Recorder:
    name = "traccar"

    def __init__(self):
        self.sent = []

    def configured(self):
        return True

    def send(self, to, body, ref):
        self.sent.append(to)
        return None


def test_daily_limit_stops_real_sms(tmp_path, monkeypatch):
    monkeypatch.setattr(notify, "_COUNT_FILE", tmp_path / "sms_count.json")
    monkeypatch.setenv("SMS_DAILY_LIMIT", "2")
    ch = _Recorder()
    outs = [deliver("98765432%02d" % i, "hi", None, [ch, LogOnly()]) for i in range(3)]
    assert [o["sent"] for o in outs] == [True, True, False]
    assert len(ch.sent) == 2
    assert outs[2]["channel"] == "log" and "daily SMS limit" in outs[2]["reason"]
    assert notify.sms_sent_today() == 2


def test_daily_limit_resets_next_day(tmp_path, monkeypatch):
    monkeypatch.setattr(notify, "_COUNT_FILE", tmp_path / "sms_count.json")
    monkeypatch.setenv("SMS_DAILY_LIMIT", "1")
    day = ["2026-12-04"]
    monkeypatch.setattr(notify, "_today", lambda: day[0])
    ch = _Recorder()
    assert deliver("9876543210", "hi", None, [ch, LogOnly()])["sent"]
    assert not deliver("9876543210", "hi", None, [ch, LogOnly()])["sent"]
    day[0] = "2026-12-05"
    assert deliver("9876543210", "hi", None, [ch, LogOnly()])["sent"]


def test_no_limit_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(notify, "_COUNT_FILE", tmp_path / "sms_count.json")
    monkeypatch.delenv("SMS_DAILY_LIMIT", raising=False)
    ch = _Recorder()
    assert all(deliver("9876543210", "hi", None, [ch])["sent"] for _ in range(5))
