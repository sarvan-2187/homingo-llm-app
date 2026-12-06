"""Two phone numbers: 9595 for applicants (open question, smart match), 4444 for organisations
(form builder), and a direct code per form (9501, 9502, ...)."""
import json

import pytest
from fastapi.testclient import TestClient

from bolo import api, menu, schema
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store

from .fakes import fake_router, text, tool


@pytest.fixture
def codes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(schema, "_CODES_FILE", tmp_path / ".codes.json")
    return tmp_path / ".codes.json"


def test_form_codes_unique_stable_and_saved(codes_file):
    first = schema.form_codes()
    assert set(first) >= {"delivery_partner_v1", "rental_application_v1", "course_admission_v1"}
    assert all(c.startswith("95") and len(c) == 4 and c != "9595" for c in first.values())
    assert len(set(first.values())) == len(first)
    assert schema.form_codes() == first
    assert json.loads(codes_file.read_text()) == first
    assert schema.form_for_code(first["rental_application_v1"]) == "rental_application_v1"
    assert schema.form_for_code("9999") is None


def test_rank_choices_open_answer():
    fs = menu.menu_forms()
    rental = next(f for f in fs if f.form_id == "rental_application_v1")
    course = next(f for f in fs if f.form_id == "course_admission_v1")
    assert menu.rank_choices("ghar kiraye pe chahiye", fs)[0] is rental
    assert menu.rank_choices("mujhe course karna hai", fs)[0] is course
    assert menu.rank_choices("hmm", fs) == []


def test_unclear_answer_offers_at_most_three():
    fs = menu.menu_forms()
    r = menu.pick_result(None, fs, said="application")
    assert r["ok"] is False and "full list" not in r["say"]
    assert r["say"].count(" or ") <= 2


def test_menu_prompt_asks_open_question_without_list():
    p = menu.menu_system("hi")
    assert "kis cheez ke liye" in p and "NEVER read out a list" in p
    assert not any(f"{i}. {f.title}" in p for i, f in enumerate(menu.menu_forms(), 1))


@pytest.fixture
def client(tmp_path, monkeypatch, codes_file):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([[text("Namaste")]] * 5), fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def form_of(cid):
    return api.state.calls[cid].session.form.form_id


def test_dialing_a_form_code_starts_that_form(client):
    code = schema.form_codes()["rental_application_v1"]
    cid = client.post("/api/calls", json={"caller": "9876543210", "dialed": code}).json()["call_id"]
    assert form_of(cid) == "rental_application_v1"


def test_dialing_4444_starts_form_builder(client):
    cid = client.post("/api/calls", json={"caller": "9876543210", "dialed": "4444"}).json()["call_id"]
    assert form_of(cid) == schema.BUILDER_FORM


def test_dialing_9595_starts_applicant_line(client):
    schema.set_active_form_id("delivery_partner_v1")  # the dashboard's line setting does not matter for 9595
    cid = client.post("/api/calls", json={"caller": "9876543210", "dialed": "9595"}).json()["call_id"]
    assert form_of(cid) == schema.MENU_FORM


def test_unfinished_application_is_offered_first(client):
    old = CallSession(load_form("course_admission_v1"), caller="9876543210")
    old.set_field("full_name", "Ravi")
    old.confirm_field("full_name")
    old.status = "ended"
    api.state.store.add(old)
    api.state.store.close(old.id)
    cid = client.post("/api/calls", json={"caller": "9876543210", "dialed": "9595"}).json()["call_id"]
    notes = api.state.calls[cid].session.take_notes()
    assert any(load_form("course_admission_v1").title in n for n in notes)


def test_no_dialed_keeps_dashboard_line(client):
    schema.set_active_form_id("delivery_partner_v1")
    cid = client.post("/api/calls", json={"caller": "9876543210"}).json()["call_id"]
    assert form_of(cid) == "delivery_partner_v1"


def test_directory_shows_codes(client):
    d = client.get("/api/public/directory").json()
    codes = {f["form_id"]: f["code"] for o in d["orgs"] for f in o["forms"]}
    assert codes["delivery_partner_v1"] == schema.form_codes()["delivery_partner_v1"]
    assert d["applicant_line"] == "9595" and d["organisation_line"] == "4444"


def test_codes_file_is_not_read_as_a_form(tmp_path, monkeypatch):
    import shutil

    d = tmp_path / "forms"
    shutil.copytree(schema.FORMS_DIR, d, ignore=shutil.ignore_patterns(".*"))
    monkeypatch.setattr(schema, "FORMS_DIR", d)
    monkeypatch.setattr(schema, "_CODES_FILE", d / ".codes.json")
    schema.form_codes()
    assert (d / ".codes.json").exists()
    assert all(not f.form_id.startswith(".") for f in schema.list_forms(forms_dir=d, include_hidden=True))


def test_set_code_validates_and_saves(codes_file):
    assert schema.set_form_code("rental_application_v1", "7001") == "7001"
    assert schema.form_codes()["rental_application_v1"] == "7001"
    assert schema.form_for_code("7001") == "rental_application_v1"
    for bad in ("9595", "4444", "200", "12", "abcd", "0123", "12345"):
        with pytest.raises(ValueError):
            schema.set_form_code("rental_application_v1", bad)
    other = schema.form_codes()["delivery_partner_v1"]
    with pytest.raises(ValueError):
        schema.set_form_code("rental_application_v1", other)  # taken by another form


@pytest.fixture
def staff_client(tmp_path, monkeypatch, codes_file):
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def _h(c, email):
    tok = c.post("/api/auth/staff/login", json={"email": email, "password": "bolo-demo"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def test_code_route_owner_only(staff_client):
    c = staff_client
    r = c.put("/api/forms/rental_application_v1/code", headers=_h(c, "admin@nesteasy.demo"), json={"code": "7002"})
    assert r.status_code == 200 and r.json()["code"] == "7002"
    assert c.put("/api/forms/rental_application_v1/code", headers=_h(c, "admin@swiftdrop.demo"),
                 json={"code": "7003"}).status_code == 404
    assert c.put("/api/forms/rental_application_v1/code", headers=_h(c, "admin@nesteasy.demo"),
                 json={"code": "9595"}).status_code == 422
    forms = c.get("/api/forms", headers=_h(c, "admin@nesteasy.demo")).json()
    assert {f["form_id"]: f["code"] for f in forms}["rental_application_v1"] == "7002"


def test_farmer_reaches_the_seed_form_in_hindi_or_latin_letters():
    fs = menu.menu_forms()
    seed = fs[0].model_copy(update={"form_id": "seed", "organisation": "Hariyali Kisan Sahayata Samiti",
                                    "title": "DEMO Beej Sahayata Yojana, Kharif 2027 · Seed Subsidy Application"})
    fs = fs + [seed]
    for said in ("बीज सहायता", "beej sahayata chahiye", "mujhe kheti ke liye beej chahiye", "किसान योजना"):
        assert menu.match_choice(said, fs) is seed, said
    hack = fs[0].model_copy(update={"form_id": "hack", "organisation": "Bolo Demo Org",
                                    "title": "DEMO Hackathon Team Registration (Bolo sample form)"})
    assert menu.match_choice("मुझे हैकाथौन रजिस्ट्रेशन करना है।", fs + [hack]) is hack
    rental =next(f for f in fs if f.form_id == "rental_application_v1")
    assert menu.rank_choices("ghar kiraye pe chahiye", fs)[0] is rental
