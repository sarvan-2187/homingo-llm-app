"""Render blank, printable PDFs for every listed form: forms/pdf/<form_id>.pdf

Usage: uv run python scripts/make_form_pdfs.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bolo.pdfdesign import render_form_pdf  # noqa: E402
from bolo.schema import FORMS_DIR, list_forms  # noqa: E402

out = FORMS_DIR / "pdf"
out.mkdir(exist_ok=True)
for form in list_forms():
    path = out / f"{form.form_id}.pdf"
    path.write_bytes(render_form_pdf(form, None, phone_line=os.getenv("BOLO_PHONE") or None))
    print(f"wrote {path.relative_to(FORMS_DIR.parent)}")
