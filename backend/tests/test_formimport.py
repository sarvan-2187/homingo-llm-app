import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bolo import api, formimport, schema
from bolo.store import Store

from .fakes import fake_router

FIX = Path(__file__).parent / "fixtures"
TALLY = (FIX / "tally_form.html").read_text()
GOOGLE = (FIX / "google_form.html").read_text()


def by_id(form):
    return {f["id"]: f for f in form["fields"]}


def test_form_kind():
    assert formimport.form_kind("http://tally.so/r/6DLy4Y") == "tally"
    assert formimport.form_kind("https://docs.google.com/forms/d/e/1FAIpQ/viewform") == "google"
    assert formimport.form_kind("https://forms.gle/abc123") == "google"
    assert formimport.form_kind("https://example.com/apply") is None


def test_tally_import_fields_and_targets():
    form = formimport.import_tally(TALLY, "https://tally.so/r/abc")
    f = by_id(form)
    assert form["title"] == "Campus Hack Registration"
    assert f["team_name"]["type"] == "text" and f["number_of_participants"]["options"] == ["2", "3"]
    assert f["team_leader_email_address"]["type"] == "email"
    assert f["team_leader_mobile_number"]["type"] == "phone"
    assert f["team_member_3_full_name"]["show_if"] == {"field": "number_of_participants", "in": ["3"]}
    assert "show_if" not in f["team_leader_full_name"]  # "show once answered" rules are not real branches
    assert f["team_member_3_track"]["options"] == ["AI", "Web"]
    assert f["team_member_3_rules"]["options"] == ["yes", "no"]
    assert "team_member_3_interests" not in f  # pick-several questions are left for the applicant
    t = form["target"]
    assert t["kind"] == "tally" and t["allow_submit"] is False and t["skipped"] == ["Interests"]
    assert t["inputs"]["team_name"] == {"id": "in-team", "kind": "text", "page": 0, "label": "Team Name"}
    assert t["inputs"]["number_of_participants"]["kind"] == "dropdown"
    assert t["inputs"]["team_member_3_track"]["kind"] == "radio" and t["inputs"]["team_member_3_rules"]["kind"] == "checkbox"
    assert t["inputs"]["team_member_3_full_name"]["page"] == 1
    assert schema.FormSchema.model_validate({**form, "form_id": "x_v1"})


def test_google_import():
    form = formimport.import_google(GOOGLE, "https://docs.google.com/forms/d/e/x/viewform")
    f, t = by_id(form), form["target"]["inputs"]
    assert form["title"] == "Internship Application"
    assert f["email"]["type"] == "email" and f["phone_number"]["type"] == "phone"
    assert f["year_of_study"]["options"] == ["1st", "2nd"] and t["year_of_study"]["kind"] == "radio"
    assert t["department"] == {"entry": 1006, "kind": "dropdown", "page": 1, "label": "Department"}
    assert f["date_of_birth"]["type"] == "date" and "skills" not in f
    assert f["phone_number"]["required"] is False
    assert schema.FormSchema.model_validate({**form, "form_id": "x_v1"})


def test_lookup_flag_on_org_labels():
    t = by_id(formimport.import_tally(TALLY, "https://tally.so/r/abc"))
    g = by_id(formimport.import_google(GOOGLE, "https://docs.google.com/forms/d/e/x/viewform"))
    assert t["college_institute_name"]["lookup"] == "organisation"
    assert g["company_you_work_for"]["lookup"] == "organisation"
    assert "lookup" not in t["team_name"]


@pytest.fixture
def api_env(tmp_path, monkeypatch):
    d = tmp_path / "forms"
    shutil.copytree(schema.FORMS_DIR, d)
    monkeypatch.setattr(schema, "FORMS_DIR", d)
    monkeypatch.setattr(schema, "_ACTIVE_FILE", d / ".active")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router()
    yield d
    api.state.router = None


def test_from_url_uses_importer_without_olostep(api_env, monkeypatch):
    from bolo import olostep

    monkeypatch.setattr(formimport, "fetch", lambda url: TALLY)
    monkeypatch.setattr(olostep, "get_client", lambda: pytest.fail("Olostep must not be used for Tally"))
    with TestClient(api.app) as c:
        r = c.post("/api/forms/from-url", json={"url": "https://tally.so/r/abc"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["typing"] is True and out["skipped"] == ["Interests"]
        f = schema.load_form(out["form_id"])
        assert schema.get_active_form_id() == f.form_id
        assert f.target["allow_submit"] is False and f.source_url == "https://tally.so/r/abc"


def test_allow_submit_toggle(api_env, monkeypatch):
    monkeypatch.setattr(formimport, "fetch", lambda url: GOOGLE)
    with TestClient(api.app) as c:
        fid = c.post("/api/forms/from-url", json={"url": "https://forms.gle/abc"}).json()["form_id"]
        assert c.put(f"/api/forms/{fid}/target", json={"allow_submit": True}).json()["allow_submit"] is True
        assert schema.load_form(fid).target["allow_submit"] is True
        assert c.put("/api/forms/delivery_partner_v1/target", json={"allow_submit": True}).status_code == 422


@pytest.mark.parametrize("label,expected", [
    ("College / Institute Name", True), ("Company you work for", True), ("Current employer", True),
    ("Which university do you study at?", True), ("Organisation", True),
    ("School roll number", False), ("Why this organisation?", False), ("Company address", False),
    ("College email", False), ("Employer phone", False), ("Full Name", False),
])
def test_lookup_only_for_organisation_name_questions(label, expected):
    assert formimport.wants_lookup(label) is expected


def test_section_heading_does_not_trigger_lookup():
    import json as _json
    import re as _re

    m = _re.search(r'(<script id="__NEXT_DATA__"[^>]*>)(.*?)(</script>)', TALLY, _re.S)
    d = _json.loads(m.group(2))
    d["props"]["pageProps"]["blocks"].insert(1, {"type": "HEADING_2", "uuid": "h0", "groupUuid": "h0",
                                                 "payload": {"safeHTMLSchema": [["College details"]]}})
    form = formimport.import_tally(TALLY[:m.start(2)] + _json.dumps(d) + TALLY[m.end(2):], "https://tally.so/r/x")
    f = by_id(form)
    assert "lookup" not in f["college_details_team_name"]
    assert f["college_details_college_institute_name"]["lookup"] == "organisation"


async def test_suggest_skips_long_values():
    from bolo import crustdata
    from bolo.events import EventBus
    from bolo.session import CallSession

    s = CallSession(schema.FormSchema.model_validate({"form_id": "t_v1", "title": "T", "fields": [
        {"id": "college", "label": "College", "type": "text", "lookup": "organisation"}]}), bus=EventBus())

    class Boom(crustdata.Crustdata):
        async def identify(self, name):
            raise AssertionError("must not be sent")

    crustdata.set_client(Boom("k"))
    try:
        assert await crustdata.suggest(s, "college", "I study at a small college near my home in the old town area") is None
    finally:
        crustdata.set_client(None)


def test_tally_number_limits_are_kept():
    import json as _json
    import re as _re

    m = _re.search(r'(<script id="__NEXT_DATA__"[^>]*>)(.*?)(</script>)', TALLY, _re.S)
    d = _json.loads(m.group(2))
    blocks = d["props"]["pageProps"]["blocks"]
    blocks.insert(1, {"type": "TITLE", "uuid": "t9", "groupUuid": "t9", "payload": {"safeHTMLSchema": [["Land in acres"]]}})
    blocks.insert(2, {"type": "INPUT_NUMBER", "uuid": "n9", "groupUuid": "n9",
                      "payload": {"isRequired": True, "hasMinNumber": True, "minNumber": 0.1, "hasMaxNumber": True,
                                  "maxNumber": 5}})
    form = formimport.import_tally(TALLY[:m.start(2)] + _json.dumps(d) + TALLY[m.end(2):], "https://tally.so/r/x")
    f = next(x for x in form["fields"] if x["type"] == "number")
    assert (f["min"], f["max"]) == (0.1, 5)
    field = schema.FormField.model_validate(f)
    with pytest.raises(schema.ValidationError):
        schema.normalise(field, "7")
    assert schema.normalise(field, "2.5") == "2.5"
