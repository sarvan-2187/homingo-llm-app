import shutil

import pytest

from bolo import schema, watch
from bolo.events import EventBus
from bolo.session import CallSession
from bolo.store import Store

from .fakes import FakeOlostep


@pytest.fixture
def env(tmp_path, monkeypatch):
    d = tmp_path / "forms"
    shutil.copytree(schema.FORMS_DIR, d)
    monkeypatch.setattr(schema, "FORMS_DIR", d)
    store = Store(tmp_path / "t.db")
    return d, store


def submitted(store, city, phone, name="Asha"):
    s = CallSession(schema.load_form("delivery_partner_v1"), bus=EventBus())
    for k, v in (("full_name", name), ("phone", phone), ("city", city)):
        s.set_field(k, v); s.confirm_field(k)
    s.status, s.reference = "submitted", "BOLO-T"
    store.add(s)
    return s


OPENINGS = {"openings": [{"title": "Delivery partner", "location": "Chennai, Anna Nagar", "link": "https://e/1"},
                         {"title": "Hub supervisor", "location": "Pune", "link": "https://e/2"}]}


async def baseline(openings=None):
    """First check of a watch URL only records what is already listed."""
    return await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content={"openings": openings or []}),
                                      Store(":memory:"), deliver=lambda *a: None, url="https://e/careers")


async def test_new_opening_matches_by_city(env):
    _, store = env
    submitted(store, "Chennai", "9876543210")
    submitted(store, "Delhi", "9123456780")
    await baseline()
    sent = []
    out = await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content=OPENINGS), store,
                                     deliver=lambda to, body, ref: sent.append((to, body)) or {"sent": True},
                                     url="https://e/careers")
    assert out["new"] == 2 and [t for t, _ in sent] == ["9876543210"]
    assert "Delivery partner" in sent[0][1] and "https://e/1" in sent[0][1]


async def test_opening_alert_once(env):
    _, store = env
    submitted(store, "Chennai", "9876543210")
    sent = []
    deliver = lambda to, body, ref: sent.append(to) or {"sent": True}  # noqa: E731
    await baseline()
    for _ in range(2):
        await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content=OPENINGS), store,
                                   deliver=deliver, url="https://e/careers")
    assert sent == ["9876543210"]


async def test_no_watch_url_is_noop(env):
    _, store = env
    fake = FakeOlostep(json_content=OPENINGS)
    out = await watch.check_openings("delivery_partner_v1", fake, store, deliver=lambda *a: None)
    assert out == {"new": 0, "alerts": 0, "skipped": "no watch URL"} and fake.calls == []


def test_watch_endpoints(env, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from bolo import api, notify, olostep

    from .fakes import fake_router

    monkeypatch.setattr(api, "Store", lambda: env[1])
    monkeypatch.setattr(notify, "deliver", lambda to, body, ref, *a, **k: {"sent": True})
    olostep.set_client(FakeOlostep(json_content=OPENINGS))
    api.state.router = fake_router()
    try:
        with TestClient(api.app) as c:
            assert c.put("/api/forms/delivery_partner_v1/watch", json={"url": "https://e/careers"}).status_code == 200
            assert schema.load_form("delivery_partner_v1").watch_url == "https://e/careers"
            submitted(env[1], "Chennai", "9876543210")
            assert c.post("/api/forms/delivery_partner_v1/watch/check").json()["alerts"] == 0  # baseline
            (schema.FORMS_DIR / "kb" / "delivery_partner_v1.watch.json").write_text('{"seen": [], "sent": []}')
            r = c.post("/api/forms/delivery_partner_v1/watch/check").json()
            assert r["new"] == 2 and r["alerts"] == 1
            assert c.put("/api/forms/delivery_partner_v1/watch", json={"url": "notaurl"}).status_code == 422
    finally:
        olostep.set_client(None)
        api.state.router = None


async def test_first_check_is_baseline(env):
    _, store = env
    submitted(store, "Chennai", "9876543210")
    sent = []
    out = await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content=OPENINGS), store,
                                     deliver=lambda to, body, ref: sent.append(to) or {"sent": True},
                                     url="https://e/careers")
    assert sent == [] and out["alerts"] == 0 and out["baseline"] == 2


async def test_null_location_and_bad_shapes_do_not_crash(env):
    _, store = env
    submitted(store, "Chennai", "9876543210")
    await baseline()
    sent = []
    deliver = lambda to, body, ref: sent.append(body) or {"sent": True}  # noqa: E731
    odd = {"openings": [{"title": "Rider", "location": None, "link": None}, {"title": None}, "junk"]}
    out = await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content=odd), store,
                                     deliver=deliver, url="https://e/careers")
    assert out["new"] == 1 and len(sent) == 1
    out = await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content=["x"]), store,
                                     deliver=deliver, url="https://e/careers")
    assert out["new"] == 0


async def test_one_message_per_applicant_per_check(env):
    _, store = env
    submitted(store, "Chennai", "9876543210")
    await baseline()
    sent = []
    two = {"openings": [{"title": "Rider", "location": "Chennai", "link": "https://e/1"},
                        {"title": "Packer", "location": "Chennai", "link": "https://e/2"}]}
    await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content=two), store,
                               deliver=lambda to, body, ref: sent.append(body) or {"sent": True}, url="https://e/careers")
    assert len(sent) == 1 and "Rider" in sent[0] and "Packer" in sent[0]


async def test_reworded_title_with_same_link_is_not_new(env):
    _, store = env
    await baseline([{"title": "Delivery Partner - Bengaluru", "location": "Bengaluru", "link": "https://e/1/"}])
    again = {"openings": [{"title": "Delivery Partner", "location": "Bengaluru", "link": "https://e/1"}]}
    out = await watch.check_openings("delivery_partner_v1", FakeOlostep(json_content=again), store,
                                     deliver=lambda *a: {"sent": True}, url="https://e/careers")
    assert out["new"] == 0
