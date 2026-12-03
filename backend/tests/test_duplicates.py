"""Possible duplicates: the same phone number or the same last 4 Aadhaar digits applying twice to one form.

Flagged on both applications for staff to review; never blocks a submission.
"""

from bolo import duplicates
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store

from .test_api import FIELDS, client  # noqa: F401 - pytest fixture

SCHOLARSHIP = "scholarship_v1"


def _submitted(store: Store, form_id: str = SCHOLARSHIP, caller: str | None = None, **values) -> CallSession:
    s = CallSession(load_form(form_id), caller=caller)
    s.consent_at = 1.0
    for fid, v in values.items():
        s.set_field(fid, v, confidence=0.9)
        s.confirm_field(fid)
    s.status, s.reference = "submitted", f"BOLO-TEST-{s.id}"
    store.add(s)
    store.close(s.id)
    return s


def test_same_phone_on_same_form_is_flagged_on_both(tmp_path):
    store = Store(tmp_path / "d.db")
    first = _submitted(store, phone="9876543210")
    second = _submitted(store, caller="+91 98765 43210")
    found = duplicates.check(store, second)
    assert [(d["reference"], d["match"]) for d in found] == [(first.reference, "phone")]
    assert second.duplicates[0]["reference"] == first.reference
    earlier = store.load_snapshot(first.id)
    assert earlier["duplicates"][0]["reference"] == second.reference


def test_same_aadhaar_last4_different_phone(tmp_path):
    store = Store(tmp_path / "d.db")
    first = _submitted(store, phone="9876543210", aadhaar_last4="4321")
    second = _submitted(store, phone="9123456780", aadhaar_last4="4321")
    found = duplicates.check(store, second)
    assert [(d["reference"], d["match"], d["value"]) for d in found] == [(first.reference, "aadhaar_last4", "4321")]


def test_aadhaar_from_id_photo_counts(tmp_path):
    store = Store(tmp_path / "d.db")
    _submitted(store, phone="9876543210", aadhaar_last4="4321")
    second = _submitted(store, phone="9123456780")
    second.doc_check = {"doc_type": "aadhaar", "result": {}, "extracted": {"number_last4": "4321"}}
    assert [d["match"] for d in duplicates.check(store, second)] == ["aadhaar_last4"]


def test_both_matches_listed_once_per_application(tmp_path):
    store = Store(tmp_path / "d.db")
    _submitted(store, phone="9876543210", aadhaar_last4="4321")
    second = _submitted(store, phone="9876543210", aadhaar_last4="4321")
    found = duplicates.check(store, second)
    assert len(found) == 1 and found[0]["match"] == "phone+aadhaar_last4"


def test_other_forms_and_unrelated_applicants_are_not_flagged(tmp_path):
    store = Store(tmp_path / "d.db")
    _submitted(store, form_id="delivery_partner_v1", caller="9876543210")
    _submitted(store, phone="9000000001", aadhaar_last4="1111")
    second = _submitted(store, phone="9876543210", aadhaar_last4="4321")
    assert duplicates.check(store, second) == []
    assert second.duplicates == []


def test_deleted_and_unfinished_applications_are_ignored(tmp_path):
    store = Store(tmp_path / "d.db")
    gone = _submitted(store, phone="9876543210")
    store.stub_deleted(gone.id)
    unfinished = CallSession(load_form(SCHOLARSHIP), caller="9876543210")
    store.add(unfinished)
    store.close(unfinished.id)
    second = _submitted(store, phone="9876543210")
    assert duplicates.check(store, second) == []


def test_checking_twice_does_not_repeat_flags(tmp_path):
    store = Store(tmp_path / "d.db")
    first = _submitted(store, phone="9876543210")
    second = _submitted(store, phone="9876543210")
    duplicates.check(store, second)
    duplicates.check(store, second)
    assert len(second.duplicates) == 1
    assert len(store.load_snapshot(first.id)["duplicates"]) == 1


def test_submitting_through_a_call_flags_the_duplicate(client):  # noqa: F811
    from bolo import api

    earlier = _submitted(api.state.store, phone=FIELDS["phone"])
    cid = client.post("/api/calls", json={"form_id": SCHOLARSHIP}).json()["call_id"]
    client.post(f"/api/calls/{cid}/greet")
    client.post(f"/api/calls/{cid}/turn", json={
        "text": "Priya Kumari, Govt Arts College, BA first year, district Madurai, sab details le lo"})
    snap = client.get(f"/api/calls/{cid}").json()
    assert snap["status"] == "submitted"
    assert snap["duplicates"][0]["reference"] == earlier.reference
    assert client.get(f"/api/calls/{earlier.id}").json()["duplicates"][0]["reference"] == snap["reference"]
