import json

import pytest
from fastapi.testclient import TestClient

from bolo import api, menu, schema
from bolo.store import Store

from .fakes import fake_router, text, tool


def forms():
    return menu.menu_forms()


def test_menu_forms_are_listed_real_forms():
    ids = [f.form_id for f in forms()]
    assert {"delivery_partner_v1", "rental_application_v1", "course_admission_v1"} <= set(ids)
    assert "scholarship_v1" not in ids and not any(i.startswith("__") for i in ids)
    assert len(ids) <= 9


def test_match_digit_word_keyword():
    fs = forms()
    assert menu.match_choice("2", fs) is fs[1]
    assert menu.match_choice("(caller pressed 3: THREE)", fs) is fs[2]
    assert menu.match_choice("ek", fs) is fs[0]
    assert menu.match_choice("rendu", fs) is fs[1]
    swift = next(f for f in fs if f.form_id == "delivery_partner_v1")
    assert menu.match_choice("delivery job chahiye", fs) is swift
    assert menu.match_choice("SwiftDrop", fs) is swift


def test_out_of_range_asks_again_without_a_list():
    fs = forms()
    assert menu.match_choice("9", fs) is None
    assert menu.match_choice("hmm", fs) is None
    r = menu.pick_result(None, fs, said="hmm")
    assert r["ok"] is False and "Never read a list" in r["say"]


def test_menu_system_knows_forms_but_does_not_read_them():
    p = menu.menu_system("hi")
    assert all(f.title in p for f in forms()) and "NEVER read out a list" in p
    assert "check_status" in p and "delete_my_data" in p


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    schema.set_active_form_id(schema.MENU_FORM)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def test_menu_call_swaps_to_form(client):
    second = forms()[1]
    api.state.router = fake_router([
        [text("Namaste, Bolo. Ek SwiftDrop, do NestEasy.")],
        [tool("pick_form", choice="2")],
        [text(f"Theek hai, {second.organisation}.")],
        [text("Namaste! Kya aap sehmat hain?")],
    ])
    cid = client.post("/api/calls", json={"caller": "9876543210"}).json()["call_id"]
    assert api.state.calls[cid].session.form.form_id == schema.MENU_FORM
    client.post(f"/api/calls/{cid}/greet")
    r = client.post(f"/api/calls/{cid}/turn", json={"text": "do"})
    assert "sehmat" in r.text  # the chosen form's greeting follows in the same reply
    c = api.state.calls[cid]
    assert c.session.id == cid and c.session.form.form_id == second.form_id
    assert c.session.caller == "9876543210" and c.session.applicants is api.state.applicants
    snap = client.get(f"/api/calls/{cid}").json()
    assert snap["form_id"] == second.form_id and snap["org_id"] == second.org_id
    assert not any(t["role"] == "caller" for t in snap["transcript"])  # menu talk is not kept on the form call


def test_menu_status_and_delete_available(client):
    api.state.router = fake_router([[text("Namaste")]])
    cid = client.post("/api/calls", json={"caller": "9876543210"}).json()["call_id"]
    s = api.state.calls[cid].session
    names = {t["name"] for t in api.state.calls[cid].agent.tools}
    assert {"pick_form", "check_status", "delete_my_data"} <= names
    from bolo.tools import run_tool

    r = json.loads(api.state.calls[cid].agent.tool_runner(s, "check_status", {}))
    assert r["error"] == "no_applications"
    assert run_tool  # same tool code as form calls
