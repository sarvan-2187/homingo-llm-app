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
    assert session.language.startswith("hi")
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


def test_guess_language():
    from bolo.lang import guess_language

    assert guess_language("मेरा नाम प्रिया है") == "hi"
    assert guess_language("என் பெயர் கவிதா") == "ta"
    assert guess_language("Mera naam Priya Kumari hai") == "hi-Latn"
    assert guess_language("Yeah, that's right, my name is Arjun") == "en"
    assert guess_language("en peyar Kavitha") == "ta-Latn"
    assert guess_language("ok") is None


async def test_language_set_when_model_forgets(session):
    agent = Agent(session, fake_router([[text("Aapka naam kya hai?")]]))
    [c async for c in agent.respond("Mera naam Priya hai")]
    assert session.language.startswith("hi")


# ---------- Task 1: per-call notes ----------
def test_notes_are_used_once(session):
    session.add_note("Document check: name matches.")
    agent = Agent(session, fake_router())
    system, _ = agent._context()
    assert "NOTES FOR THIS TURN" in system and "name matches" in system
    assert "name matches" in agent._context()[0]  # later rounds of the same turn keep it
    agent._turn_notes = []  # what respond() does when the next caller turn starts
    assert "NOTES FOR THIS TURN" not in agent._context()[0]


# ---------- Hinglish label ----------
def test_romanised_hindi_is_hinglish():
    from bolo.lang import guess_language

    assert guess_language("Mera naam Priya Kumari hai") == "hi-Latn"
    assert guess_language("en peyar Kavitha") == "ta-Latn"
    assert guess_language("मेरा नाम प्रिया है") == "hi"


def test_snapshot_backfills_language_from_transcript(tmp_path):
    from bolo.store import Store

    st = Store(tmp_path / "s.db")
    s = CallSession(load_form("scholarship_v1"), bus=EventBus())
    s.add_line("caller", "haan sahi hai, mera number 98765 43210 hai")
    st.add(s)
    st.close(s.id)
    assert st.load_snapshot(s.id)["language"] == "hi-Latn"


def test_model_set_language_keeps_hinglish(session):
    session.set_language("hi-Latn")
    session.set_language("hi")          # agent tool later says plain Hindi
    assert session.language == "hi-Latn"
    session.set_language("ta")          # a real switch still applies
    assert session.language == "ta"


# ---------- Task 2: show_if branching ----------
@pytest.fixture
def delivery_session():
    return CallSession(load_form("delivery_partner_v1"), bus=EventBus())


def test_show_if_hides_and_submits_without(delivery_session):
    s = delivery_session
    s.set_field("vehicle", "bicycle"); s.confirm_field("vehicle")
    assert not s.is_visible("driving_licence") and "driving_licence" not in s.missing()


def test_show_if_reopens_field(delivery_session):
    s = delivery_session
    s.set_field("vehicle", "bicycle"); s.confirm_field("vehicle")
    s.set_field("vehicle", "motorcycle")
    assert "driving_licence" in s.missing()


def test_hidden_value_cleared(delivery_session):
    s = delivery_session
    s.set_field("vehicle", "scooter"); s.set_field("driving_licence", "yes")
    s.set_field("vehicle", "no vehicle")
    assert s.fields["driving_licence"].value is None


def test_prompt_has_correction_rule(form):
    assert "correct any earlier answer" in build_system_prompt(form)


def test_pdf_marks_hidden_not_applicable(delivery_session):
    from bolo.pdfdesign import render_form_pdf

    s = delivery_session
    s.set_field("vehicle", "bicycle")
    pdf = render_form_pdf(s.form, {"vehicle": {"value": "bicycle", "confirmed": True}},
                          hidden={"driving_licence"})
    assert pdf.startswith(b"%PDF")


# ---------- Task 12: simple mode ----------
@pytest.mark.parametrize("text,confused", [
    ("kya?", True), ("samjha nahi", True), ("mujhe samajh nahi aaya", True), ("phir se boliye", True),
    ("dobara bataiye", True), ("what?", True), ("can you repeat", True), ("puriyala", True),
    ("kya naam hai", False), ("haan sahi hai", False), ("Priya Kumari", False), ("what is my shift", False),
])
def test_is_confused(text, confused):
    from bolo.pace import is_confused

    assert is_confused(text) is confused


async def test_simple_mode_enters_and_exits(session):
    agent = Agent(session, fake_router([[text("a")], [text("b")], [text("c")]]))
    [c async for c in agent.respond("kya? samjha nahi")]
    assert session.pace == "simple" and session.snapshot()["pace"] == "simple"
    system, _ = agent._context()
    [c async for c in agent.respond("Priya Kumari")]
    assert session.pace == "simple"
    [c async for c in agent.respond("haan")]
    assert session.pace == "normal"


def test_simple_mode_note_in_context(session):
    agent = Agent(session, fake_router())
    session.set_pace("simple")
    system, _ = agent._context()
    assert "SIMPLE MODE" in system


# ---------- grounding: no invented free-text values ----------
@pytest.mark.parametrize("said,value,ok", [
    ("done", "Delhi", False),
    ("haan", "Govt Arts College", False),
    ("Chennai mein", "Chennai", True),
    ("main Government Arts College Madurai mein padhti hoon", "Govt Arts College Madurai", True),
    ("चेन्नई", "Chennai", True),          # other script: cannot compare, allowed
    ("BA first year", "BA 1st year", True),
])
def test_text_value_must_come_from_caller(delivery_session, said, value, ok):
    s = delivery_session
    s.add_line("caller", said)
    out = json.loads(run_tool(s, "set_field", {"field_id": "city", "value": value, "confidence": 0.9}))
    assert out["ok"] is ok
    if not ok:
        assert "did not say" in out["error"]


def test_foreign_script_sentences_dropped():
    from bolo.agent import drop_foreign_sentences

    assert drop_foreign_sentences("제가 아차 실수했네요. आप कौन‑सी भाषाएँ बोलती हैं?") == "आप कौन‑सी भाषाएँ बोलती हैं?"
    assert drop_foreign_sentences("好的。What is your name?") == "What is your name?"
    assert drop_foreign_sentences("உங்கள் பெயர் என்ன?") == "உங்கள் பெயர் என்ன?"


@pytest.mark.parametrize("said,value", [("P R I Y A", "Priya"), ("p-r-i-y-a kumari", "Priya Kumari")])
def test_spelled_answers_are_grounded(delivery_session, said, value):
    s = delivery_session
    s.add_line("caller", said)
    assert json.loads(run_tool(s, "set_field", {"field_id": "full_name", "value": value, "confidence": 0.9}))["ok"]


def test_second_attempt_accepted_as_low_confidence(delivery_session):
    s = delivery_session
    s.add_line("caller", "Bangalore")
    first = json.loads(run_tool(s, "set_field", {"field_id": "city", "value": "Bengaluru", "confidence": 0.9}))
    second = json.loads(run_tool(s, "set_field", {"field_id": "city", "value": "Bengaluru", "confidence": 0.9}))
    assert first["ok"] is False and second["ok"] is True and s.fields["city"].confidence <= 0.5


async def test_notes_survive_when_all_providers_fail(session):
    from bolo.llm import Router

    class Down:
        name, model = "down", "m"

        async def stream(self, *a):
            raise RuntimeError("503")
            yield

    session.add_note("Officer message to relay naturally to the caller now: interview at 10")
    agent = Agent(session, Router([Down()], max_wait=0))
    [c async for c in agent.respond("hello")]
    assert any("interview at 10" in n for n in session.take_notes())


async def test_reference_spoken_when_model_forgets(session):
    from .test_api import FIELDS

    for k, v in FIELDS.items():
        session.set_field(k, v)
        session.confirm_field(k)
    router = fake_router([[tool("submit_form")], [text("Dhanyawad!")]])
    session.set_language("hi")
    spoken = "".join([c async for c in Agent(session, router).respond("haan, jama kar do")])
    assert session.status == "submitted" and session.reference in spoken
    assert spoken.startswith("Dhanyawad!")


def test_speech_filter_drops_invisible_and_empty_lines():
    from bolo.agent import clean_speech

    assert clean_speech("Aapke paas driving ​ ​ ​​? Licence hai?") == "Aapke paas driving? Licence hai?"
    assert clean_speech("Maine .") == ""
    assert clean_speech("Haan.") == "Haan."


@pytest.mark.parametrize("raw", ["twenty five thousand rupees", "9876543210", "Rs 25000", "five lakh"])
def test_name_rejects_numbers_and_money(raw):
    with pytest.raises(ValidationError):
        normalise(FormField(id="full_name", label="Full name", type="text"), raw)


@pytest.mark.parametrize("raw", ["Priya Sharma", "रवि कुमार", "Ravi Kumar Seventh"])
def test_name_accepts_real_names(raw):
    assert normalise(FormField(id="full_name", label="Full name", type="text"), raw) == raw


async def test_officer_note_reaches_every_round_and_caller_message(session):
    router = fake_router([[tool("set_language", language="en")], [text("Do you need car parking?")]])
    session.add_note("Officer message to relay naturally to the caller now: ask about car parking")
    agent = Agent(session, router)
    [c async for c in agent.respond("okay")]
    calls = router.providers[0].client.messages.calls
    assert len(calls) == 2
    for kw in calls:  # round 2 (after a tool call) still carries the note
        assert "car parking" in str(kw["system"])
        last_user = [m for m in kw["messages"] if m["role"] == "user" and isinstance(m["content"], str)][-1]
        assert "car parking" in last_user["content"]
    assert agent.history[0]["text"] == "okay"  # the note is not stored as caller speech
    assert session.take_notes() == []


def test_clean_speech_drops_mixed_script_words():
    from bolo.agent import clean_speech

    assert clean_speech("கவிதா என்று kayded് செய்துள்ளேன். இது சரியா?") == "கவிதா என்று செய்துள்ளேன். இது சரியா?"
    assert clean_speech("Aapki janm tithi 15 अगस्त 1998 hai.") == "Aapki janm tithi 15 अगस्त 1998 hai."


@pytest.mark.parametrize("raw", ["haan", "Yes", "ok", "haan ji", "नहीं", "हाँ", "please continue"])
def test_text_field_rejects_bare_yes_no(raw):
    with pytest.raises(ValidationError):
        normalise(FormField(id="area", label="Area", type="text"), raw)


async def test_reference_not_repeated_when_model_spells_it(session):
    from .test_api import FIELDS

    for k, v in FIELDS.items():
        session.set_field(k, v)
        session.confirm_field(k)
    session.set_language("hi")
    router = fake_router([[tool("submit_form")], [text("आपका रेफ़रेंस नंबर है बी-ओ-एल-ओ-दो-छह। धन्यवाद!")]])
    spoken = "".join([c async for c in Agent(session, router).respond("haan")])
    assert spoken == "आपका रेफ़रेंस नंबर है बी-ओ-एल-ओ-दो-छह। धन्यवाद!"


@pytest.mark.parametrize("raw,expected", [
    ("ravi dot kumar at gmail dot com", "ravi.kumar@gmail.com"),
    ("Ravi.Kumar@Gmail.com", "ravi.kumar@gmail.com"),
    ("ravi underscore k at yahoo dot co dot in", "ravi_k@yahoo.co.in"),
    ("ravi dash k at outlook dot com", "ravi-k@outlook.com"),
])
def test_email_spoken_forms(raw, expected):
    assert normalise(FormField(id="e", label="Email", type="email"), raw) == expected


@pytest.mark.parametrize("raw", ["ravi kumar", "ravi@gmail", "at gmail dot com"])
def test_email_invalid(raw):
    with pytest.raises(ValidationError):
        normalise(FormField(id="e", label="Email", type="email"), raw)


def test_email_read_back_spells_the_name_part():
    from bolo.readback import read_back

    assert read_back("email", "ravi.kumar@gmail.com", "en") == "r a v i dot k u m a r at gmail dot com"
    assert read_back("email", "a_1@iitm.ac.in", "hi") == "a underscore 1 at i i t m dot a c dot i n"


def test_bilingual_options_and_spoken_yes_no():
    land = FormField(id="l", label="Land type", type="choice", options=["अपनी / Own land", "पट्टे पर / Leased"])
    assert normalise(land, "own  land") == "अपनी / Own land"
    assert normalise(land, "पट्टे पर") == "पट्टे पर / Leased"
    assert normalise(land, "अपनी / Own land") == "अपनी / Own land"
    consent = FormField(id="c", label="I confirm", type="choice", options=["yes", "no"])
    assert normalise(consent, "हाँ") == "yes" and normalise(consent, "nahi") == "no"
    assert normalise(FormField(id="h", label="H", type="choice", options=["haan", "nahi"]), "haan") == "haan"
    with pytest.raises(ValidationError):
        normalise(land, "Own")
