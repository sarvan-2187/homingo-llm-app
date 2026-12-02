import pytest

from bolo import schema, verify
from bolo.events import EventBus
from bolo.session import CallSession

from .fakes import FakeOlostep


def filled(form="delivery_partner_v1", **vals):
    s = CallSession(schema.load_form(form), bus=EventBus())
    for k, v in vals.items():
        s.set_field(k, v); s.confirm_field(k)
    return s


async def test_verify_found_and_not_found():
    s = filled(city="Chennai", area="Anna Nagar")
    fake = FakeOlostep(search=[{"title": "Anna Nagar - Wikipedia", "url": "https://en.wikipedia.org/wiki/Anna_Nagar",
                                "description": "Anna Nagar is a neighbourhood in Chennai"}])
    out = await verify.verify_call(s, fake)
    assert out["area"]["status"] == "found" and "wikipedia" in out["area"]["url"]
    assert fake.calls == [("search", "Anna Nagar Chennai")]
    assert s.web_checks == out and s.snapshot()["web_checks"] == out
    s2 = filled(city="Chennai", area="Qwzx Lane")
    out2 = await verify.verify_call(s2, FakeOlostep(search=[{"title": "Unrelated", "url": "u", "description": "x"}]))
    assert out2["area"]["status"] == "not_found"


async def test_verify_skips_without_fields_or_key():
    s = filled(form="course_admission_v1", city="Chennai")
    fake = FakeOlostep()
    assert await verify.verify_call(s, fake) == {} and fake.calls == []
    fake.configured = False
    assert await verify.verify_call(filled(city="Chennai", area="Adyar"), fake) == {}


async def test_verify_error_is_recorded():
    s = filled(city="Chennai", area="Adyar")
    out = await verify.verify_call(s, FakeOlostep(error="503"))
    assert out["area"]["status"] == "error"


async def test_verify_runs_after_submit(tmp_path, monkeypatch):
    import asyncio

    from bolo import api, olostep
    from bolo.store import Store

    from .fakes import fake_router

    api.state.store = Store(tmp_path / "t.db")
    monkeypatch.setattr(api, "send_alert", lambda *a: [])
    monkeypatch.setattr(api, "send_receipt", lambda s: {"sent": False})
    fake = FakeOlostep(search=[{"title": "Adyar Chennai", "url": "u", "description": ""}])
    olostep.set_client(fake)
    try:
        s = filled(city="Chennai", area="Adyar")
        s.status, s.reference = "submitted", "BOLO-X"
        c = api.LiveCall(session=s, agent=None)
        api._after_turn(c, 0)
        await asyncio.gather(*list(c.tasks))
        assert s.web_checks["area"]["status"] == "found" and fake.calls == [("search", "Adyar Chennai")]
    finally:
        olostep.set_client(None)
