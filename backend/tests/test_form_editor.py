"""Editing a form's questions from the dashboard (no more hand-edited JSON)."""

import json
import shutil

import pytest

from bolo import api, schema

from .test_api import client  # noqa: F401 - pytest fixture

FORM = "delivery_partner_v1"


@pytest.fixture(autouse=True)
def forms_copy(tmp_path, monkeypatch):
    """Edits go to a copy of forms/, never the real files."""
    copy = tmp_path / "forms"
    shutil.copytree(schema.FORMS_DIR, copy, ignore=shutil.ignore_patterns(".*", "kb"))
    monkeypatch.setattr(schema, "FORMS_DIR", copy)
    return copy


def _form(client) -> dict:  # noqa: F811
    return client.get(f"/api/forms/{FORM}").json()


def _put(client, data):  # noqa: F811
    return client.put(f"/api/forms/{FORM}", json=data)


def test_edit_title_and_reorder_questions(client, forms_copy):  # noqa: F811
    f = _form(client)
    f["title"] = "Delivery partner sign-up"
    f["fields"] = list(reversed(f["fields"]))
    for x in f["fields"]:
        x.pop("show_if", None)  # reversing would point conditions forward
    r = _put(client, f)
    assert r.status_code == 200, r.text
    saved = json.loads((forms_copy / f"{FORM}.json").read_text(encoding="utf-8"))
    assert saved["title"] == "Delivery partner sign-up"
    assert [x["id"] for x in saved["fields"]] == [x["id"] for x in f["fields"]]
    assert (forms_copy / "pdf" / f"{FORM}.pdf").read_bytes().startswith(b"%PDF")


def test_add_a_choice_question_with_a_condition(client):  # noqa: F811
    f = _form(client)
    f["fields"] += [
        {"id": "has_bike", "label": "Do you have a bike?", "type": "choice", "options": ["yes", "no"]},
        {"id": "bike_number", "label": "Bike number", "type": "text", "show_if": {"field": "has_bike", "in": ["yes"]}},
    ]
    assert _put(client, f).status_code == 200
    fields = {x["id"]: x for x in _form(client)["fields"]}
    assert fields["bike_number"]["show_if"] == {"field": "has_bike", "in": ["yes"]}


@pytest.mark.parametrize("change,message", [
    (lambda fs: fs.append(dict(fs[0])), "used twice"),
    (lambda fs: fs.append({"id": "Bad Id!", "label": "x"}), "letters"),
    (lambda fs: fs.append({"id": "pick", "label": "Pick", "type": "choice", "options": []}), "options"),
    (lambda fs: fs.append({"id": "n", "label": "N", "type": "number", "min": 10, "max": 1}), "min"),
    (lambda fs: fs.insert(0, {"id": "early", "label": "Early", "show_if": {"field": fs[-1]["id"], "in": ["x"]}}),
     "earlier"),
    (lambda fs: fs.append({"id": "c", "label": "C", "show_if": {"field": "nope", "in": ["x"]}}), "earlier"),
    (lambda fs: fs.clear(), "at least one"),
])
def test_bad_edits_are_refused_with_a_reason(client, change, message):  # noqa: F811
    f = _form(client)
    change(f["fields"])
    r = _put(client, f)
    assert r.status_code == 422
    assert message in r.json()["detail"]


def test_condition_values_must_be_options_of_that_question(client):  # noqa: F811
    f = _form(client)
    f["fields"] += [
        {"id": "has_bike", "label": "Bike?", "type": "choice", "options": ["yes", "no"]},
        {"id": "bike_number", "label": "Bike number", "show_if": {"field": "has_bike", "in": ["maybe"]}},
    ]
    r = _put(client, f)
    assert r.status_code == 422 and "maybe" in r.json()["detail"]


def test_id_check_must_point_at_existing_questions(client):  # noqa: F811
    f = _form(client)
    f["documents"] = [{"type": "aadhaar", "verify": ["full_name", "not_a_field"]}]
    r = _put(client, f)
    assert r.status_code == 422 and "not_a_field" in r.json()["detail"]


def test_mirrored_web_form_keeps_its_questions(client, forms_copy):  # noqa: F811
    path = forms_copy / f"{FORM}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["target"] = {"kind": "tally", "url": "https://tally.so/r/x", "allow_submit": False}
    path.write_text(json.dumps(data), encoding="utf-8")
    f = _form(client)
    f["fields"][0]["label"] = "Your full name please"  # wording may change
    assert _put(client, f).status_code == 200
    f["fields"].pop()
    r = _put(client, f)
    assert r.status_code == 422 and "real web form" in r.json()["detail"]


def test_fields_the_editor_does_not_send_are_kept(client, forms_copy):  # noqa: F811
    before = json.loads((forms_copy / f"{FORM}.json").read_text(encoding="utf-8"))
    f = _form(client)
    _put(client, {"title": f["title"], "intro": f["intro"], "description": f["description"], "fields": f["fields"],
                  "documents": f["documents"]})
    after = json.loads((forms_copy / f"{FORM}.json").read_text(encoding="utf-8"))
    for key in ("org_id", "brand", "category", "listed", "knowledge_urls"):
        assert after.get(key) == before.get(key)


def test_other_organisations_cannot_edit(client):  # noqa: F811
    from bolo import auth
    from bolo.accounts import Principal

    api.app.dependency_overrides[auth.staff] = lambda: Principal("staff", "someone-else", "x@else.in", None)
    try:
        assert _put(client, _form(client)).status_code == 404
    finally:
        api.app.dependency_overrides.clear()


def test_live_calls_keep_the_questions_they_started_with(client):  # noqa: F811
    cid = client.post("/api/calls", json={"form_id": FORM}).json()["call_id"]
    f = _form(client)
    f["fields"], f["documents"] = f["fields"][:2], []  # the ID check pointed at removed questions
    for x in f["fields"]:
        x.pop("show_if", None)
    assert _put(client, f).status_code == 200
    assert len(api.state.calls[cid].session.form.fields) > 2
