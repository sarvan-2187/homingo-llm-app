import json
import shutil

import pytest
from fastapi.testclient import TestClient

from bolo import api, builder, schema
from bolo.store import Store

from .fakes import fake_router, text, tool


@pytest.fixture
def forms_dir(tmp_path, monkeypatch):
    d = tmp_path / "forms"
    shutil.copytree(schema.FORMS_DIR, d)
    monkeypatch.setattr(schema, "FORMS_DIR", d)
    monkeypatch.setattr(schema, "_ACTIVE_FILE", d / ".active")
    return d


@pytest.fixture
def client(tmp_path, monkeypatch, forms_dir):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.translate_router = fake_router()
    yield lambda script: _client(script)
    api.state.router = api.state.translate_router = None


def _client(script):
    api.state.router = fake_router(script)
    return TestClient(api.app)


BUILD = [
    [text("Namaste! Aapka form kis kaam ke liye hai?")],
    [tool("set_form_info", title="Cafe Staff Application", organisation="Chai Point Cafe", category="Jobs",
          brand_color="#b45309"),
     tool("add_field", label="Full name", type="text"),
     tool("add_field", label="Mobile number", type="phone"),
     tool("add_field", label="Preferred shift", type="choice", options=["morning", "evening"]),
     tool("publish_form")],
    [text("Form publish ho gaya. Phone line tayyar hai.")],
]


def test_builder_publishes_valid_form(client, forms_dir):
    with client(BUILD) as c:
        cid = c.post("/api/builder/calls", json={}).json()["call_id"]
        c.post(f"/api/calls/{cid}/greet")
        c.post(f"/api/calls/{cid}/turn", json={"text": "cafe staff ke liye form chahiye"})
        path = forms_dir / "cafe_staff_application_v1.json"
        assert path.exists()
        f = schema.load_form("cafe_staff_application_v1")
        assert [x.type for x in f.fields] == ["text", "phone", "choice"] and f.brand.color == "#b45309"
        assert schema.get_active_form_id() == "cafe_staff_application_v1"
        assert (forms_dir / "pdf" / "cafe_staff_application_v1.pdf").exists()
        assert c.get(f"/api/calls/{cid}").json()["draft"]["published_form_id"] == "cafe_staff_application_v1"


def test_publish_rejects_empty(forms_dir):
    d = builder.FormDraft()
    out = json.loads(builder.run_builder_tool(d, None, "publish_form", {}))
    assert out["ok"] is False and "question" in out["error"]


def test_duplicate_labels_get_unique_ids():
    d = builder.FormDraft()
    builder.run_builder_tool(d, None, "add_field", {"label": "Shift", "type": "text"})
    builder.run_builder_tool(d, None, "add_field", {"label": "Shift", "type": "text"})
    assert [f["id"] for f in d.fields] == ["shift", "shift_2"]


def test_name_clash_makes_v2(forms_dir):
    assert builder.next_version_path("delivery_partner").name == "delivery_partner_v2.json"
    assert builder.slugify("Café Staff — Application!") == "cafe_staff_application"


def test_bad_field_type_is_error():
    d = builder.FormDraft()
    out = json.loads(builder.run_builder_tool(d, None, "add_field", {"label": "Age", "type": "slider"}))
    assert out["ok"] is False


def test_standard_ids_for_phone_name_dob():
    d = builder.FormDraft()
    for label, t in (("Applicant name", "text"), ("Mobile number", "phone"), ("Date of birth", "date"),
                     ("Alternate mobile", "phone")):
        builder.run_builder_tool(d, None, "add_field", {"label": label, "type": t})
    assert [f["id"] for f in d.fields] == ["full_name", "phone", "dob", "alternate_mobile"]


def test_builder_prompt_uses_greeting_language():
    assert "Hindi" in builder.builder_system("Hindi")


def test_republish_updates_same_form(forms_dir):
    """Fixing the title on the same call must update the published form, not create another one."""
    d = builder.FormDraft()
    builder.run_builder_tool(d, None, "set_form_info", {"title": "Farmer Internal Recruitment", "organisation": "Convai"})
    builder.run_builder_tool(d, None, "add_field", {"label": "Full name", "type": "text"})
    first = json.loads(builder.run_builder_tool(d, None, "publish_form", {}))["form_id"]
    before = {p.name for p in forms_dir.glob("*.json")}
    builder.run_builder_tool(d, None, "set_form_info", {"title": "Intern Recruitment Form", "organisation": "Convai"})
    again = json.loads(builder.run_builder_tool(d, None, "publish_form", {}))["form_id"]
    assert again == first
    assert {p.name for p in forms_dir.glob("*.json")} == before
    assert schema.load_form(first).title == "Intern Recruitment Form"
