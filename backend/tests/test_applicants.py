import json
import sqlite3

import pytest

from bolo import accounts as A
from bolo.accounts import Accounts
from bolo.applicants import ApplicantService
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store
from bolo.tools import run_tool


@pytest.fixture
def env(tmp_path, monkeypatch):
    from bolo import callback

    monkeypatch.setenv("ASTERISK_SPOOL_DIR", str(tmp_path / "spool"))
    monkeypatch.setenv("BOLO_CALLBACK_MAP", json.dumps({"9876543210": "softphone"}))
    st = Store(tmp_path / "t.db")
    sent = []
    deliver = lambda to, body, ref: sent.append((to, body)) or {"sent": True}  # noqa: E731
    acc = Accounts(st.db, deliver=deliver)
    acc.seed_demo()
    svc = ApplicantService(st, acc, deliver=deliver)
    return st, acc, svc, sent, callback


def submitted(st, form_id, caller=None, phone=None, ref="BOLO-1"):
    s = CallSession(load_form(form_id), caller=caller)
    if phone:
        s.set_field("phone", phone)
    s.status, s.reference, s.language = "submitted", ref, "hi"
    st.add(s)
    return s


def code_in(body):
    return next(w for w in body.replace(".", " ").split() if w.isdigit() and len(w) == 6)


def test_applications_by_phone_formats(env):
    st, _, svc, _, _ = env
    a = submitted(st, "delivery_partner_v1", caller="+919876543210", ref="BOLO-A")
    b = submitted(st, "rental_application_v1", phone="98765 43210", ref="BOLO-B")
    apps = svc.applications("09876543210")
    assert {x["call_id"] for x in apps} == {a.id, b.id}
    one = next(x for x in apps if x["call_id"] == a.id)
    assert one["org_name"] == "SwiftDrop" and one["reference"] == "BOLO-A" and one["status"] == "submitted"
    assert "fields" not in one


def test_reference_only_gives_status_word(env):
    st, _, svc, _, _ = env
    s = submitted(st, "delivery_partner_v1", caller="9876543210", ref="BOLO-XY12")
    st.set_org_status(s.id, "approved", None, "x")
    r = svc.status_by_reference("bolo-xy12")
    assert r == {"org_name": "SwiftDrop", "status": "approved", "form_title": s.form.title}
    assert svc.status_by_reference("BOLO-NOPE") is None


def test_delete_needs_code(env):
    st, _, svc, sent, _ = env
    s = submitted(st, "delivery_partner_v1", caller="9876543210")
    assert svc.start_delete("9876543210", "hi") == {"sent": True, "count": 1}
    assert "Do not share this code" in sent[-1][1]
    assert st.load_snapshot(s.id)["status"] == "submitted"


def test_wrong_code_three_times_burns(env):
    st, _, svc, sent, _ = env
    s = submitted(st, "delivery_partner_v1", caller="9876543210")
    svc.start_delete("9876543210", "en")
    code = code_in(sent[-1][1])
    for _ in range(A.MAX_CODE_TRIES):
        assert svc.confirm_delete("9876543210", "000001" if code != "000001" else "000002", "en") == {
            "error": "bad_code"}
    assert svc.confirm_delete("9876543210", code, "en") == {"error": "bad_code"}
    assert st.load_snapshot(s.id)["status"] == "submitted"


def test_delete_reaches_all_orgs_leaves_stubs(env):
    st, acc, svc, sent, callback = env
    a = submitted(st, "delivery_partner_v1", caller="9876543210")
    b = submitted(st, "rental_application_v1", phone="9876543210")
    keep = submitted(st, "course_admission_v1", caller="9111111111")
    path = callback.schedule("9876543210")
    acc.db.execute("INSERT INTO applicants VALUES ('9876543210', 1)")
    svc.start_delete("9876543210", "en")
    assert svc.confirm_delete("9876543210", code_in(sent[-1][1]), "en") == {"deleted": 2}
    for org, cid in (("swiftdrop", a.id), ("nesteasy", b.id)):
        snap = st.list_calls(org_id=org)[0]
        assert snap["id"] == cid and snap["status"] == "deleted" and snap["deleted_at"]
        assert snap["fields"] == [] and snap["transcript"] == [] and not snap.get("caller")
        assert "9876543210" not in json.dumps(snap)
    assert st.load_snapshot(keep.id)["status"] == "submitted"
    assert not path.exists()
    assert not acc.db.execute("SELECT 1 FROM applicants WHERE phone='9876543210'").fetchone()
    assert sent[-1][1].startswith("Bolo: Your details were deleted.")
    assert svc.applications("9876543210") == []


def test_no_record_nothing_sent(env):
    _, _, svc, sent, _ = env
    assert svc.start_delete("9876543210", "en") == {"sent": False, "count": 0}
    assert sent == []


def test_tools_check_status_and_delete(env):
    st, _, svc, sent, _ = env
    old = submitted(st, "rental_application_v1", caller="9876543210", ref="BOLO-OLD")
    st.set_org_status(old.id, "under_review", None, "x")
    s = CallSession(load_form("delivery_partner_v1"), caller="9876543210")
    s.applicants = svc
    st.add(s)
    r = json.loads(run_tool(s, "check_status", {}))
    assert r["ok"] and r["applications"][0]["status"] == "under_review"
    assert r["applications"][0]["org_name"] == "NestEasy"
    r = json.loads(run_tool(s, "delete_my_data", {}))
    assert r["ok"] and r["code_sent"]
    r = json.loads(run_tool(s, "delete_my_data", {"code": code_in(sent[-1][1])}))
    assert r["ok"] and r["deleted"] >= 1
    assert s.status == "deleted" and s.caller is None and s.transcript == []
    st.save(s)
    assert st.load_snapshot(old.id)["status"] == "deleted"


def test_tool_reference_without_caller_id(env):
    st, _, svc, _, _ = env
    submitted(st, "delivery_partner_v1", caller="9876543210", ref="BOLO-R1")
    s = CallSession(load_form("delivery_partner_v1"))
    s.applicants = svc
    r = json.loads(run_tool(s, "check_status", {"reference": "BOLO-R1"}))
    assert r["ok"] and r["status_word"] and "applications" not in r
    r = json.loads(run_tool(s, "check_status", {}))
    assert r["ok"] is False and r["error"] == "ask_reference"


def test_api_calls_get_applicant_service(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from bolo import api

    from .fakes import fake_router

    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "a.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with TestClient(api.app) as c:
        cid = c.post("/api/calls", json={"form_id": "delivery_partner_v1", "caller": "9876543210"}).json()["call_id"]
        assert api.state.calls[cid].session.applicants is api.state.applicants
    api.state.router = api.state.translate_router = None
