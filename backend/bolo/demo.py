"""Demo applications for the demo applicant numbers, so demo sign-ins show real-looking data."""

from __future__ import annotations

import time

from .schema import load_form
from .session import CallSession

# (phone, form, language, name, reference, org status, reason, days ago)
DEMO_CALLS = [
    ("9000000001", "delivery_partner_v1", "hi", "Ravi Kumar", "BOLO-DEMO-RK01", "approved", None, 6),
    ("9000000001", "rental_application_v1", "hi-Latn", "Ravi Kumar", "BOLO-DEMO-RK02", "under_review", None, 2),
    ("9000000002", "course_admission_v1", "ta", "Lakshmi Iyer", "BOLO-DEMO-LI01", "needs_document",
     "Class 12 marksheet", 4),
    ("9000000002", "delivery_partner_v1", "en", "Lakshmi Iyer", "BOLO-DEMO-LI02", None, None, 1),
]

_SAMPLE = {"text": "Chennai", "number": "2", "digits": "4321", "date": "1998-05-14", "email": "demo@example.com"}


def seed_demo_calls(store) -> int:
    """Add the demo applications once (looked up by reference). Returns how many were added."""
    added = 0
    for phone, form_id, lang, name, ref, status, reason, days in DEMO_CALLS:
        if store.find_by_reference(ref):
            continue
        try:
            form = load_form(form_id)
        except KeyError:
            continue
        s = CallSession(form, caller=phone, channel="demo")
        for f in form.fields:
            if f.id == "full_name":
                value = name
            elif f.type == "phone":
                value = phone
            elif f.type == "choice" and f.options:
                value = f.options[0]
            else:
                value = _SAMPLE.get(f.type, "Demo answer")
            st = s.fields[f.id]
            st.value, st.confidence, st.confirmed = str(value), 1.0, True
        when = time.time() - days * 86400
        s.language, s.status, s.reference = lang, "submitted", ref
        s.started_at, s.ended_at, s.consent_at = when, when + 240, when + 10
        store.add(s)
        store.close(s.id)
        if status:
            store.set_org_status(s.id, status, reason, "demo", when=when + 3600)
        added += 1
    return added
