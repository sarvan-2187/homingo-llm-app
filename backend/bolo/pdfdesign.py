"""Designed application PDFs: blank templates (to print or upload) and filled copies (after a call).

One renderer for both, so the filled PDF looks exactly like the paper form it replaces.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from .schema import FormField, FormSchema

INK = HexColor("#1c1917")
MUTED = HexColor("#78716c")
LINE = HexColor("#d6d3d1")
SOFT = HexColor("#f5f5f4")
OK = HexColor("#059669")
WARN = HexColor("#d97706")

W, H = A4
M = 16 * mm              # page margin
COL_GAP = 6 * mm
COL_W = (W - 2 * M - COL_GAP) / 2


def _tint(hex_color: str, amount: float = 0.88) -> HexColor:
    """Lighter version of a brand colour for backgrounds."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (round(c + (255 - c) * amount) for c in (r, g, b))
    return HexColor(f"#{r:02x}{g:02x}{b:02x}")


def _wrap(c: canvas.Canvas, text: str, font: str, size: float, width: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if c.stringWidth(trial, font, size) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _field_height(c: canvas.Canvas, f: FormField, width: float) -> float:
    base = 17 * mm
    if f.type == "choice" and f.options:
        rows = _chip_rows(c, f.options, width)
        base = 9 * mm + rows * 7 * mm
    return base


def _chip_rows(c: canvas.Canvas, options: list[str], width: float) -> int:
    rows, x = 1, 0.0
    for o in options:
        w = c.stringWidth(o, "Helvetica", 8.5) + 9 * mm
        if x + w > width and x > 0:
            rows, x = rows + 1, 0.0
        x += w + 2 * mm
    return rows


def _draw_field(c, f: FormField, x: float, y_top: float, width: float, brand: HexColor,
                value: str | None, confirmed: bool, flagged: bool, number: int) -> float:
    h = _field_height(c, f, width)
    y = y_top - h
    # label
    c.setFillColor(MUTED)
    c.setFont("Helvetica-Bold", 7.5)
    label = f"{number:02d}  {f.label.upper()}" + ("" if f.required else "  (OPTIONAL)")
    room = width - (36 * mm if value is not None else 0)  # leave space for the status tag
    while c.stringWidth(label, "Helvetica-Bold", 7.5) > room and len(label) > 8:
        label = label[:-2].rstrip() + "…"
    c.drawString(x, y_top - 4 * mm, label)

    if f.type == "choice" and f.options:
        cx, cy = x, y_top - 11 * mm
        for o in f.options:
            w = c.stringWidth(o, "Helvetica", 8.5) + 9 * mm
            if cx + w > x + width and cx > x:
                cx, cy = x, cy - 7 * mm
            chosen = value is not None and value.lower() == o.lower()
            c.setStrokeColor(brand if chosen else LINE)
            c.setFillColor(_tint(_hex(brand), 0.85) if chosen else white)
            c.roundRect(cx, cy - 1.5 * mm, w, 6 * mm, 3 * mm, stroke=1, fill=1)
            # tick box
            c.setFillColor(brand if chosen else white)
            c.setStrokeColor(brand if chosen else MUTED)
            c.circle(cx + 3.5 * mm, cy + 1.5 * mm, 1.4 * mm, stroke=1, fill=1)
            c.setFillColor(INK)
            c.setFont("Helvetica-Bold" if chosen else "Helvetica", 8.5)
            c.drawString(cx + 6 * mm, cy + 0.4 * mm, o)
            cx += w + 2 * mm
    else:
        box_y = y + 2 * mm
        c.setStrokeColor(LINE)
        c.setFillColor(white)
        c.roundRect(x, box_y, width, 8.5 * mm, 1.5 * mm, stroke=1, fill=1)
        if f.type in ("phone", "digits", "date") and value is None:
            hint = {"phone": "+91  _ _ _ _ _   _ _ _ _ _", "date": "DD / MM / YYYY",
                    "digits": "  ".join("_" * (f.length or 4))}[f.type]
            c.setFillColor(LINE)
            c.setFont("Helvetica", 9)
            c.drawString(x + 3 * mm, box_y + 3 * mm, hint)
        if value is not None:
            shown = value
            if f.type == "date":
                try:
                    shown = datetime.fromisoformat(value).strftime("%d %b %Y")
                except ValueError:
                    pass
            if f.type == "number" and value.isdigit() and "rupee" in f.label.lower():
                shown = f"Rs {int(value):,}"
            c.setFillColor(INK)
            c.setFont("Helvetica-Bold", 10.5)
            c.drawString(x + 3 * mm, box_y + 2.9 * mm, shown[:60])

    # status mark
    if value is not None:
        c.setFont("Helvetica-Bold", 6.5)
        if flagged:
            c.setFillColor(WARN)
            c.drawRightString(x + width, y_top - 4 * mm, "REVIEW: LOW CONFIDENCE")
        elif confirmed:
            c.setFillColor(OK)
            c.drawRightString(x + width, y_top - 4 * mm, "CONFIRMED ON CALL")
        else:
            c.setFillColor(WARN)
            c.drawRightString(x + width, y_top - 4 * mm, "NOT CONFIRMED")
    return y


def _hex(color: HexColor) -> str:
    return "#%02x%02x%02x" % tuple(round(v * 255) for v in (color.red, color.green, color.blue))


def render_form_pdf(form: FormSchema, values: dict[str, Any] | None = None, *,
                    reference: str | None = None, call_id: str | None = None, language: str | None = None,
                    when: float | None = None, phone_line: str | None = None,
                    hidden: set[str] | None = None, doc_check: dict | None = None,
                    web_checks: dict | None = None,
                    compress: bool = True) -> bytes:
    """values: {field_id: {"value", "confirmed", "flagged"}}; None renders a blank template."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, pageCompression=1 if compress else 0)
    c.setTitle(f"{form.brand.name} - {form.title}")
    brand = HexColor(form.brand.color)
    filled = values is not None

    def header() -> float:
        band = 30 * mm
        c.setFillColor(brand)
        c.rect(0, H - band, W, band, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("Helvetica-Bold", 20)
        c.drawString(M, H - 14 * mm, form.brand.name)
        c.setFont("Helvetica", 9.5)
        c.drawString(M, H - 20 * mm, form.brand.tagline or form.organisation)
        # category pill
        c.setFont("Helvetica-Bold", 7.5)
        pill = form.category.upper()
        pw = c.stringWidth(pill, "Helvetica-Bold", 7.5) + 6 * mm
        c.setFillColor(_tint(form.brand.color, 0.25))
        c.roundRect(W - M - pw, H - 15 * mm, pw, 6 * mm, 3 * mm, stroke=0, fill=1)
        c.setFillColor(white)
        c.drawCentredString(W - M - pw / 2, H - 13 * mm, pill)
        c.setFont("Helvetica", 8)
        c.drawRightString(W - M, H - 21 * mm, "Application form")

        y = H - band - 11 * mm
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 16)
        c.drawString(M, y, form.title)
        y -= 6 * mm
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 9)
        for line in _wrap(c, form.description or form.intro, "Helvetica", 9, W - 2 * M - 60 * mm):
            c.drawString(M, y, line)
            y -= 4.3 * mm

        # reference / office-use box
        bx, bw, bh = W - M - 56 * mm, 56 * mm, 16 * mm
        by = H - band - 21 * mm
        c.setFillColor(_tint(form.brand.color, 0.9))
        c.setStrokeColor(_tint(form.brand.color, 0.6))
        c.roundRect(bx, by, bw, bh, 2 * mm, stroke=1, fill=1)
        c.setFillColor(MUTED)
        c.setFont("Helvetica-Bold", 6.5)
        c.drawString(bx + 3 * mm, by + bh - 4.5 * mm, "APPLICATION NO.")
        c.setFillColor(INK)
        c.setFont("Courier-Bold", 11)
        c.drawString(bx + 3 * mm, by + 4 * mm, reference or "______________")
        return min(y, by) - 6 * mm

    def footer(page: int) -> None:
        c.setStrokeColor(LINE)
        c.line(M, 18 * mm, W - M, 18 * mm)
        c.setFont("Helvetica-Bold", 8.5)
        c.setFillColor(brand)
        line = f"Apply by phone in any language: call {phone_line}" if phone_line else \
            "Apply by phone in any language. No typing, no reading needed."
        c.drawString(M, 13 * mm, line)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(MUTED)
        if filled:
            meta = [f"Filled by voice with Bolo", f"Call {call_id}" if call_id else "",
                    f"Language: {language}" if language else "",
                    datetime.fromtimestamp(when).strftime("%d %b %Y, %H:%M") if when else ""]
            c.drawString(M, 8.5 * mm, "  |  ".join(m for m in meta if m))
        else:
            c.drawString(M, 8.5 * mm, f"{form.organisation}  |  form {form.form_id}")
        c.drawRightString(W - M, 8.5 * mm, f"Page {page}")

    y = header()
    # section title
    c.setFillColor(brand)
    c.rect(M, y - 1 * mm, 3, 5 * mm, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(M + 3 * mm, y, "Applicant details")
    y -= 7 * mm

    page = 1
    fields = list(form.fields)
    i = 0
    while i < len(fields):
        row = fields[i:i + 2]
        need = max(_field_height(c, f, COL_W) for f in row)
        if y - need < 24 * mm:
            footer(page)
            c.showPage()
            page += 1
            y = H - M
        bottoms = []
        for col, f in enumerate(row):
            v = (values or {}).get(f.id) or {}
            fx = M + col * (COL_W + COL_GAP)
            if hidden and f.id in hidden:
                c.setFillColor(MUTED)
                c.setFont("Helvetica-Bold", 7.5)
                c.drawString(fx, y - 4 * mm, f"{i + col + 1:02d}  {f.label.upper()}"[:60])
                c.setFont("Helvetica-Oblique", 9)
                c.drawString(fx, y - 10 * mm, "Not applicable")
                bottoms.append(y - 13 * mm)
                continue
            bottoms.append(_draw_field(c, f, fx, y, COL_W, brand,
                                       v.get("value"), bool(v.get("confirmed")), bool(v.get("flagged")), i + col + 1))
        y = min(bottoms) - 2 * mm
        i += 2

    # declaration / signature strip
    if y - 26 * mm < 24 * mm:
        footer(page)
        c.showPage()
        page += 1
        y = H - M
    y -= 4 * mm
    c.setFillColor(SOFT)
    c.roundRect(M, y - 20 * mm, W - 2 * M, 20 * mm, 2 * mm, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(M + 4 * mm, y - 6 * mm, "Declaration")
    c.setFont("Helvetica", 8)
    c.setFillColor(MUTED)
    decl = ("Each answer above was read back to the applicant on the call and confirmed by them."
            if filled else "I confirm that the details above are correct.")
    c.drawString(M + 4 * mm, y - 11 * mm, decl)
    if filled:
        c.setFillColor(OK)
        c.setFont("Helvetica-Bold", 9)
        c.drawRightString(W - M - 4 * mm, y - 11 * mm, "VOICE-CONFIRMED")
        if doc_check:
            res = doc_check.get("result", {})
            summary = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in res.items())
            last4 = (doc_check.get("extracted") or {}).get("number_last4")
            line = (f"Document checked ({doc_check.get('doc_type', 'ID').replace('_', ' ')}"
                    f"{', no. ending ' + last4 if last4 else ''}): {summary}")
            c.setFillColor(WARN if "mismatch" in res.values() else MUTED)
            c.setFont("Helvetica", 8)
            c.drawString(M + 4 * mm, y - 16 * mm, line[:110])
        if web_checks:
            summary = ", ".join(f"{k.replace('_', ' ')}: {v.get('status', '').replace('_', ' ')}"
                                for k, v in web_checks.items())
            c.setFillColor(MUTED)
            c.setFont("Helvetica", 8)
            c.drawString(M + 4 * mm, y - (19 if doc_check else 16) * mm, f"Checked online: {summary}"[:110])
    else:
        c.setStrokeColor(MUTED)
        c.line(W - M - 60 * mm, y - 14 * mm, W - M - 4 * mm, y - 14 * mm)
        c.setFont("Helvetica", 7)
        c.drawRightString(W - M - 4 * mm, y - 17.5 * mm, "Signature / thumb impression")

    footer(page)
    c.save()
    return buf.getvalue()
