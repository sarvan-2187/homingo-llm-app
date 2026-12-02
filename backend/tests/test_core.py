import json

import pytest

from bolo.agent import Agent
from bolo.events import EventBus
from bolo.outputs import receipt_text, render_pdf
from bolo.prompts import build_system_prompt
from bolo.schema import FormField, ValidationError, load_form, normalise
from bolo.session import CallSession
from bolo.tools import run_tool

from .fakes import fake_router, text, tool


@pytest.fixture
def form():
    return load_form("scholarship_v1")


@pytest.fixture
def session(form):
    return CallSession(form, bus=EventBus())


# ---------- normalise ----------
@pytest.mark.parametrize("raw,expected", [
    ("98765 43210", "9876543210"),
    ("+91 98765-43210", "9876543210"),
    ("09876543210", "9876543210"),
])
def test_phone_ok(raw, expected):
    assert normalise(FormField(id="p", label="Phone", type="phone"), raw) == expected


@pytest.mark.parametrize("raw", ["12345", "1234567890", "abc"])
def test_phone_bad(raw):
    with pytest.raises(ValidationError):
        normalise(FormField(id="p", label="Phone", type="phone"), raw)


@pytest.mark.parametrize("raw", ["2005-03-14", "14/03/2005", "14-03-2005", "14 March 2005"])
def test_date_ok(raw):
    assert normalise(FormField(id="d", label="DOB", type="date"), raw) == "2005-03-14"


def test_date_future_rejected():
    with pytest.raises(ValidationError):
        normalise(FormField(id="d", label="DOB", type="date"), "2999-01-01")


def test_number_and_choice_and_digits():
    assert normalise(FormField(id="n", label="Inc", type="number", min=0), "₹1,20,000") == "120000"
    assert normalise(FormField(id="c", label="Cat", type="choice", options=["SC", "OBC"]), "obc") == "OBC"
    assert normalise(FormField(id="a", label="A", type="digits", length=4), "4 3 2 1") == "4321"
    with pytest.raises(ValidationError):
        normalise(FormField(id="a", label="A", type="digits", length=4), "123")
    with pytest.raises(ValidationError):
        normalise(FormField(id="c", label="Cat", type="choice", options=["SC"]), "XYZ")


# ---------- session ----------
def fill_all(s: CallSession):
    values = {
        "full_name": "Priya Kumari", "dob": "2005-03-14", "gender": "female", "phone": "9876543210",
        "aadhaar_last4": "4321", "category": "OBC", "annual_income": "120000",
        "institution": "Govt Arts College", "course": "BA first year", "district": "Madurai",
    }
    for k, v in values.items():
        s.set_field(k, v)
        s.confirm_field(k)


def test_submit_requires_all_confirmed(session):
    with pytest.raises(ValidationError, match="Missing"):
        session.submit()
    fill_all(session)
    session.set_field("district", "Salem")  # changing a value un-confirms it
    with pytest.raises(ValidationError, match="confirm"):
        session.submit()
    session.confirm_field("district")
    ref = session.submit()
    assert ref.startswith("BOLO-")
    assert session.status == "submitted"
    with pytest.raises(ValidationError):
        session.set_field("district", "Erode")


def test_events_published(form):
    bus = EventBus()
    q = bus.subscribe()
    s = CallSession(form, bus=bus)
    s.set_field("full_name", "Ravi")
    ev = q.get_nowait()
    assert ev["type"] == "field" and ev["field_id"] == "full_name" and ev["call_id"] == s.id


def test_low_confidence_flagged(session):
    session.set_field("full_name", "Ravi", confidence=0.4)
    assert session.flagged() == ["full_name"]


# ---------- tools ----------
def test_run_tool_errors_are_text(session):
    out = json.loads(run_tool(session, "set_field", {"field_id": "phone", "value": "123", "confidence": 1}))
    assert out["ok"] is False and "mobile" in out["error"]
    out = json.loads(run_tool(session, "set_field", {"field_id": "nope", "value": "x", "confidence": 1}))
    assert out["ok"] is False and "Unknown field" in out["error"]
    assert "next_to_ask=full_name" in out["form_state"]


def test_explain_field(session):
    out = json.loads(run_tool(session, "explain_field", {"field_id": "annual_income"}))
    assert "income certificate" in out["help"]


# ---------- prompt / outputs ----------
def test_prompt_lists_fields(form):
    p = build_system_prompt(form)
    assert "aadhaar_last4" in p and "exactly 4 digits" in p and "options: SC, ST, OBC, EWS, General" in p


def test_pdf_and_receipt(session):
    fill_all(session)
    session.set_language("hi")
    session.submit()
    assert render_pdf(session).startswith(b"%PDF")
    assert session.reference in receipt_text(session)
    assert "संदर्भ" in receipt_text(session)


# ---------- agent loop ----------
async def test_agent_runs_tools_and_streams(session):
    router = fake_router([
        [text("Theek hai."), tool("set_language", language="hi"),
         tool("set_field", field_id="full_name", value="Priya Kumari", confidence=0.95)],
        [text("Aapka naam Priya Kumari hai, sahi hai?")],
    ])
    agent = Agent(session, router)
    chunks = [c async for c in agent.respond("Mera naam Priya Kumari hai")]
    spoken = "".join(chunks)
    assert spoken == "Aapka naam Priya Kumari hai, sahi hai?"   # pre-tool "Theek hai." not spoken
    assert session.fields["full_name"].value == "Priya Kumari"
    assert session.language == "hi"
    assert [t.role for t in session.transcript] == ["caller", "agent"]
    # history: user, assistant(tool calls), tool results, assistant(text)
    h = agent.history
    assert [x["role"] for x in h] == ["user", "assistant", "tool", "assistant"]
    assert [tc.name for tc in h[1]["tool_calls"]] == ["set_language", "set_field"]
    assert h[2]["results"][1]["id"] == h[1]["tool_calls"][1].id
    # the Anthropic adapter rebuilds valid tool_use / tool_result pairs from it
    from bolo.llm import AnthropicProvider
    msgs = AnthropicProvider.to_messages(h)
    assert msgs[2]["content"][1]["tool_use_id"] == msgs[1]["content"][2]["id"]


# ---------- speech hygiene ----------
def test_speech_filter():
    from bolo.agent import SpeechFilter

    assert SpeechFilter().feed("सही है? (हाँ या नहीं)...... ठीक") == "सही है? . ठीक"
    f = SpeechFilter()
    out = f.feed("Sahi hai? (Waiting for") + f.feed(" user) **Agla** sawaal... ok")
    assert out == "Sahi hai?  Agla sawaal. ok"


async def test_only_final_round_is_spoken(session):
    router = fake_router([
        [text("Aapka naam Priya hai, sahi hai? Haan."), tool("set_field", field_id="full_name", value="Priya", confidence=0.9)],
        [text("Aapka naam Priya hai, sahi hai? (waiting)")],
    ])
    agent = Agent(session, router)
    spoken = "".join([c async for c in agent.respond("Priya")])
    assert spoken == "Aapka naam Priya hai, sahi hai?"


async def test_held_text_used_when_final_round_silent(session):
    router = fake_router([
        [text("Theek hai, aage badhte hain."), tool("set_language", language="hi")],
        [],
    ])
    agent = Agent(session, router)
    assert "".join([c async for c in agent.respond("hi")]) == "Theek hai, aage badhte hain."


async def test_busy_line_instead_of_crash(session):
    from bolo.llm import Router

    class Down:
        name, model = "down", "m"

        async def stream(self, *a):
            raise RuntimeError("503")
            yield

    agent = Agent(session, Router([Down()], max_wait=0))
    out = "".join([c async for c in agent.respond("Priya")])
    assert out == "माफ़ कीजिए, एक पल रुकिए और फिर से बोलिए।"   # Hindi greeting default


def test_context_keeps_recent_turns_and_form_state(session):
    agent = Agent(session, fake_router())
    for i in range(10):
        agent.history += [{"role": "user", "text": f"u{i}"}, {"role": "assistant", "text": f"a{i}", "tool_calls": []}]
    session.set_field("full_name", "Priya")
    system, ctx = agent._context()
    assert [m["text"] for m in ctx if m["role"] == "user"] == ["u6", "u7", "u8", "u9"]
    assert "full_name: Priya (saved, NOT confirmed" in system and "Next to ask: dob" in system


async def test_guard_blocks_read_back_of_unsaved_value(session):
    session.set_field("full_name", "Priya")
    session.confirm_field("full_name")
    router = fake_router([
        [text("Aadhaar ke last 4 digit 6789 hain, kya yeh sahi hai?")],   # invented, nothing saved
        [text("Aapki janm tithi kya hai?")],                              # after correction
    ])
    agent = Agent(session, router)
    events = []
    session._bus.publish = lambda topic, ev: events.append(ev["type"])
    out = "".join([c async for c in agent.respond("haan")])
    assert out == "Aapki janm tithi kya hai?"
    assert "guard" in events
    assert "CORRECTION" in router.providers[0].client.messages.calls[1]["system"][0]["text"]


async def test_guard_allows_real_read_back(session):
    router = fake_router([
        [tool("set_field", field_id="full_name", value="Priya", confidence=0.9)],
        [text("Aapka naam Priya hai, kya yeh sahi hai?")],
    ])
    agent = Agent(session, router)
    out = "".join([c async for c in agent.respond("Priya")])
    assert out == "Aapka naam Priya hai, kya yeh sahi hai?"


def test_read_back_is_exact():
    from bolo.readback import read_back

    assert read_back("phone", "9876543210", "hi") == "नौ आठ सात छह पाँच चार तीन दो एक शून्य"
    assert read_back("digits", "4321", "ta") == "நான்கு மூன்று இரண்டு ஒன்று"
    assert read_back("date", "2005-03-14", "hi") == "14 मार्च 2005"
    assert read_back("date", "2005-03-14", None) == "14 March 2005"
    assert read_back("text", "Priya", "hi") is None


def test_set_field_returns_read_back(session):
    session.set_language("hi")
    out = json.loads(run_tool(session, "set_field", {"field_id": "phone", "value": "98765 43210", "confidence": 1}))
    assert out["read_back"] == "नौ आठ सात छह पाँच चार तीन दो एक शून्य"
