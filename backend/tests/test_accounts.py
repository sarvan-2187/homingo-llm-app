import sqlite3

import pytest

from bolo import accounts
from bolo.accounts import Accounts, Principal, norm_phone


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def env():
    clock, sent = Clock(), []
    a = Accounts(sqlite3.connect(":memory:"), clock=clock,
                 deliver=lambda to, body, ref: sent.append((to, body)) or {"sent": True})
    a.seed_demo()
    return a, clock, sent


def test_staff_demo_login(env):
    a, _, _ = env
    tok = a.login_staff("admin@swiftdrop.demo", "bolo-demo")
    assert tok and a.principal(tok) == Principal("staff", "swiftdrop", "admin@swiftdrop.demo", None)
    assert a.login_staff("super@bolo.demo", accounts.DEMO_PASSWORD) is None  # no public super-admin


def test_superadmin_only_from_settings(env):
    a, _, _ = env
    a.add_user("super@bolo.demo", "bolo-demo", "bolo", "superadmin", demo=True)  # an old database
    a.seed_demo()
    assert a.login_staff("super@bolo.demo", "bolo-demo") is None
    assert a.ensure_superadmin("Root@Org.example", "a-long-secret-1") is True
    tok = a.login_staff("root@org.example", "a-long-secret-1")
    assert a.principal(tok).kind == "superadmin"
    a.ensure_superadmin("root@org.example", "another-secret-2")  # password changed in the settings
    assert a.login_staff("root@org.example", "a-long-secret-1") is None
    assert a.principal(tok) is None  # a new password signs the old sessions out
    tok = a.login_staff("root@org.example", "another-secret-2")
    a.ensure_superadmin("root@org.example", "another-secret-2")  # same settings on the next boot
    assert a.principal(tok) is not None
    a.ensure_superadmin(None, None)  # setting removed: no super-admin, no sessions
    assert a.principal(tok) is None and a.login_staff("root@org.example", "another-secret-2") is None
    with pytest.raises(ValueError):
        a.ensure_superadmin("root@org.example", "short")


def test_wrong_password_and_unknown_email_fail(env):
    a, _, _ = env
    assert a.login_staff("admin@swiftdrop.demo", "nope") is None
    assert a.login_staff("nobody@x.demo", "bolo-demo") is None


def test_password_is_hashed(env):
    a, _, _ = env
    rows = a.db.execute("SELECT * FROM users").fetchall()
    assert rows and not any("bolo-demo" in str(v) for r in rows for v in tuple(r))


def test_demo_password_only_for_demo_accounts(env):
    a, _, _ = env
    a.add_user("real@org.in", "real-pass", "nesteasy", "staff")
    assert a.login_staff("real@org.in", "bolo-demo") is None
    assert a.login_staff("real@org.in", "real-pass")


def test_token_expires(env):
    a, clock, _ = env
    tok = a.login_staff("admin@skillup.demo", "bolo-demo")
    clock.t += accounts.TOKEN_TTL + 1
    assert a.principal(tok) is None
    tok = a.login_staff("admin@skillup.demo", "bolo-demo")
    a.logout(tok)
    assert a.principal(tok) is None


def test_demo_applicant_code_no_sms(env):
    a, _, sent = env
    assert a.send_code("+91 90000 00001", "login") == {"sent": True, "demo": True}
    assert sent == []
    tok = a.login_applicant("9000000001", accounts.DEMO_CODE)
    assert a.principal(tok) == Principal("applicant", None, None, "9000000001")


def test_real_number_code_sent_and_expires(env):
    a, clock, sent = env
    assert a.send_code("9876543210", "login")["sent"]
    to, body = sent[0]
    code = next(w for w in body.replace(".", " ").split() if w.isdigit() and len(w) == 6)
    assert "Do not share this code" in body and "never asks for money" in body
    assert a.verify_code("9876543210", code, "login")
    a.send_code("9876543210", "login")
    code = next(w for w in sent[1][1].replace(".", " ").split() if w.isdigit() and len(w) == 6)
    clock.t += accounts.CODE_TTL + 1
    assert not a.verify_code("9876543210", code, "login")


def test_demo_code_not_valid_for_real_number(env):
    a, _, _ = env
    a.send_code("9876543210", "login")
    assert a.login_applicant("9876543210", accounts.DEMO_CODE) is None


def test_code_tries_burn(env):
    a, _, sent = env
    a.send_code("9876543210", "delete")
    code = next(w for w in sent[0][1].replace(".", " ").split() if w.isdigit() and len(w) == 6)
    for _ in range(accounts.MAX_CODE_TRIES):
        assert not a.verify_code("9876543210", "000000" if code != "000000" else "111111", "delete")
    assert not a.verify_code("9876543210", code, "delete")


def test_code_purpose_separate(env):
    a, _, sent = env
    a.send_code("9876543210", "login")
    code = next(w for w in sent[0][1].replace(".", " ").split() if w.isdigit() and len(w) == 6)
    assert not a.verify_code("9876543210", code, "delete")


def test_code_rate_limit(env):
    a, _, _ = env
    for _ in range(accounts.MAX_CODES_PER_HOUR):
        assert a.send_code("9876543210", "login")["sent"]
    assert a.send_code("9876543210", "login") == {"sent": False, "demo": False, "error": "too_many"}


def test_norm_phone():
    for s in ("+91 98765 43210", "09876543210", "9876543210"):
        assert norm_phone(s) == "9876543210"
    assert norm_phone("123") == ""


# ---- Task 2: forms and calls belong to an organisation ----
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store


def test_forms_have_owner():
    assert load_form("delivery_partner_v1").org_id == "swiftdrop"
    assert load_form("rental_application_v1").org_id == "nesteasy"
    assert load_form("course_admission_v1").org_id == "skillup"
    assert load_form("scholarship_v1").org_id == "bolo"


def _call(store, form_id, caller=None, phone=None):
    s = CallSession(load_form(form_id), caller=caller)
    if phone:
        s.set_field("phone", phone)
    store.add(s)
    return s


def test_store_scopes_by_org(tmp_path):
    st = Store(tmp_path / "t.db")
    a = _call(st, "delivery_partner_v1")
    b = _call(st, "rental_application_v1")
    assert [c["id"] for c in st.list_calls(org_id="swiftdrop")] == [a.id]
    assert len(st.list_calls()) == 2
    assert st.load_snapshot(b.id, org_id="swiftdrop") is None
    assert st.load_snapshot(b.id, org_id="nesteasy")["org_id"] == "nesteasy"
    st.close(a.id)
    assert st.load_snapshot(a.id, org_id="nesteasy") is None


def test_calls_for_phone(tmp_path):
    st = Store(tmp_path / "t.db")
    a = _call(st, "delivery_partner_v1", caller="+919876543210")
    b = _call(st, "rental_application_v1", phone="9876543210")
    _call(st, "course_admission_v1", caller="9111111111")
    assert {c["id"] for c in st.calls_for_phone("09876543210")} == {a.id, b.id}
    assert st.calls_for_phone("123") == []


def test_old_db_gets_columns(tmp_path):
    db = sqlite3.connect(tmp_path / "old.db")
    db.execute("CREATE TABLE calls (id TEXT PRIMARY KEY, form_id TEXT NOT NULL, status TEXT NOT NULL, reference TEXT,"
               " caller TEXT, language TEXT, started_at REAL, ended_at REAL, snapshot TEXT NOT NULL)")
    db.execute("INSERT INTO calls VALUES ('c1','rental_application_v1','ended',NULL,NULL,NULL,1,2,"
               "'{\"id\":\"c1\",\"form_id\":\"rental_application_v1\",\"fields\":[],\"transcript\":[]}')")
    db.commit()
    db.close()
    st = Store(tmp_path / "old.db")
    assert [c["id"] for c in st.list_calls(org_id="nesteasy")] == ["c1"]


def test_code_not_delivered_is_reported():
    a = Accounts(sqlite3.connect(":memory:"), deliver=lambda *x: {"sent": False, "reason": "demo mode"})
    assert a.send_code("9876543210", "login") == {"sent": False, "demo": False, "error": "not_sent"}
