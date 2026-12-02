import sqlite3

from bolo import demo
from bolo.accounts import Accounts
from bolo.applicants import ApplicantService
from bolo.store import Store


def test_demo_applications_seeded_once(tmp_path):
    st = Store(tmp_path / "t.db")
    acc = Accounts(st.db)
    acc.seed_demo()
    demo.seed_demo_calls(st)
    demo.seed_demo_calls(st)  # second start: nothing duplicated
    svc = ApplicantService(st, acc, deliver=lambda *a: {"sent": True})
    one, two = svc.applications("9000000001"), svc.applications("9000000002")
    assert len(one) == 2 and len(two) == 2
    assert {a["org_name"] for a in one + two} == {"SwiftDrop", "NestEasy", "SkillUp"}
    assert {a["org_status"] for a in one + two} >= {"approved", "under_review", "needs_document"}
    assert all(a["reference"].startswith("BOLO-DEMO") for a in one + two)
    swift = [c for c in st.list_calls(org_id="swiftdrop")]
    assert swift and all(c["status"] == "submitted" and c["fields"][0]["value"] for c in swift)
