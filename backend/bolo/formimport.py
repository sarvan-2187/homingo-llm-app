"""Import a real Tally or Google Forms form from its link, keeping a map to its real inputs.

The map (`target`) lets the filler program type each confirmed answer into the real form during the call.
Both sites ship the form's structure in the page itself: Tally in `__NEXT_DATA__`, Google in
`FB_PUBLIC_LOAD_DATA_`, so no scraping service is needed.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from . import builder

ORG_WORDS = re.compile(r"\b(college|institute|institution|university|school|company|employer|organi[sz]ation|"
                       r"startup)\b", re.I)
NOT_ORG_NAME = re.compile(r"\b(number|no\.?|id|roll|address|e-?mail|phone|mobile|why|reason|city|year|branch|"
                          r"department|website|link|url|role|designation|salary|experience)\b", re.I)


def wants_lookup(question: str) -> bool:
    """Crustdata only for questions that ask for an organisation's name (never personal details).

    Uses the question itself, not the section heading it sits under."""
    q = question.strip()
    return bool(ORG_WORDS.search(q)) and not NOT_ORG_NAME.search(q)
EMAIL_WORDS = re.compile(r"e-?mail", re.I)
PHONE_WORDS = re.compile(r"phone|mobile|whatsapp|contact number", re.I)


def form_kind(url: str) -> str | None:
    u = url.lower()
    if re.search(r"//(www\.)?tally\.so/", u):
        return "tally"
    if "docs.google.com/forms/" in u or "//forms.gle/" in u:
        return "google"
    return None


def fetch(url: str) -> str:
    """Download the public form page (tests replace this)."""
    r = httpx.get(url, follow_redirects=True, timeout=20, headers={"User-Agent": "Mozilla/5.0 (Bolo form import)"})
    r.raise_for_status()
    return r.text


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "question"


def _text(payload: dict) -> str:
    t = payload.get("safeHTMLSchema") or payload.get("text") or payload.get("title") or ""
    if isinstance(t, list):
        t = "".join(x[0] if isinstance(x, list) and x else str(x) for x in t)
    return re.sub(r"\s+", " ", str(t)).strip()


class _Builder:
    """Collects Bolo fields and their real-input map with unique ids."""

    def __init__(self) -> None:
        self.fields: list[dict[str, Any]] = []
        self.inputs: dict[str, dict[str, Any]] = {}
        self.skipped: list[str] = []

    def add(self, label: str, ftype: str, required: bool, where: dict[str, Any], options: list[str] | None = None,
            bare_label: str | None = None) -> str:
        fid, n = _slug(label), 2
        while fid in self.inputs:
            fid, n = f"{_slug(label)}_{n}", n + 1
        f: dict[str, Any] = {"id": fid, "label": label, "type": ftype, "required": required}
        if options:
            f["options"] = options
        if ftype == "date":
            f["when"] = "any"
        if ftype == "email":
            f["help"] = "Email address: ask the caller to say it slowly, then read it back letter by letter."
        if ftype == "text" and wants_lookup(bare_label or label):
            f["lookup"] = "organisation"
        self.fields.append(f)
        self.inputs[fid] = {**where, "label": bare_label or label}
        return fid


def _form(title: str, url: str, kind: str, b: _Builder, description: str = "") -> dict[str, Any]:
    return {
        "title": title, "organisation": "", "category": "general", "description": description,
        "fields": b.fields,
        "target": {"kind": kind, "url": url, "allow_submit": False, "inputs": b.inputs, "skipped": b.skipped},
    }


def import_tally(html: str, url: str) -> dict[str, Any]:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("This Tally page has no form data (is the form published?).")
    props = json.loads(m.group(1))["props"]["pageProps"]
    blocks = props.get("blocks") or []
    b = _Builder()
    section, title, page = "", "", 0
    block_field: dict[str, str] = {}       # Tally block uuid -> Bolo field id (for show/hide rules)
    groups: dict[str, dict[str, Any]] = {}  # option groups (dropdown, radio, checkbox) by groupUuid
    option_text: dict[str, str] = {}       # option block uuid -> its text
    order: list[tuple[str, Any]] = []       # page order of inputs and option groups

    def label_for(t: str) -> str:
        sec = re.sub(r"\(.*?\)", "", section).strip()
        return f"{sec}: {t}" if sec else t

    for blk in blocks:
        t, pl = blk["type"], blk.get("payload") or {}
        if t in ("HEADING_1", "HEADING_2", "HEADING_3"):
            section = _text(pl)
        elif t == "TITLE":
            title = _text(pl)
        elif t == "PAGE_BREAK":
            page += 1
        elif t in ("INPUT_TEXT", "INPUT_EMAIL", "INPUT_PHONE_NUMBER", "INPUT_NUMBER", "INPUT_DATE", "TEXTAREA",
                   "INPUT_LINK"):
            label = label_for(title or "Answer")
            kind = {"INPUT_EMAIL": "email", "INPUT_PHONE_NUMBER": "phone", "INPUT_NUMBER": "number",
                    "INPUT_DATE": "date"}.get(t, "text")
            if kind == "text" and EMAIL_WORDS.search(title):
                kind = "email"
            order.append(("input", (blk, label, kind, page)))
        elif t in ("DROPDOWN_OPTION", "MULTIPLE_CHOICE_OPTION", "CHECKBOX"):
            gid = blk["groupUuid"]
            if gid not in groups:
                groups[gid] = {"type": t, "title": title, "label": label_for(title or _text(pl)), "page": page,
                               "options": [], "uuids": [], "required": bool(pl.get("isRequired"))}
                order.append(("group", gid))
            groups[gid]["options"].append(_text(pl))
            groups[gid]["uuids"].append(blk["uuid"])
            option_text[blk["uuid"]] = _text(pl)

    for what, item in order:
        if what == "input":
            blk, label, kind, pg = item
            pl = blk.get("payload") or {}
            fid = b.add(label, kind, bool(pl.get("isRequired")),
                        {"id": blk["groupUuid"], "kind": kind, "page": pg}, bare_label=title_of(blk, blocks))
            if kind == "number":  # keep Tally's limits, so the call re-asks instead of Tally refusing at submit
                for key in ("min", "max"):
                    cap = key.capitalize()
                    if pl.get(f"has{cap}Number") and pl.get(f"{key}Number") is not None:
                        b.fields[-1][key] = pl[f"{key}Number"]
            block_field[blk["uuid"]] = fid
        else:
            g = groups[item]
            if g["type"] == "CHECKBOX" and len(g["options"]) > 1:
                b.skipped.append(g["title"] or g["label"])
                continue
            if g["type"] == "CHECKBOX":
                fid = b.add(g["label"], "choice", g["required"],
                            {"id": item, "kind": "checkbox", "page": g["page"], "option": g["options"][0]},
                            options=["yes", "no"], bare_label=g["title"])
            else:
                kind = "dropdown" if g["type"] == "DROPDOWN_OPTION" else "radio"
                fid = b.add(g["label"], "choice", g["required"], {"id": item, "kind": kind, "page": g["page"]},
                            options=g["options"], bare_label=g["title"])
            for u in g["uuids"]:
                block_field[u] = fid
            g["field"] = fid

    # Conditional logic: "if <choice> IS <option>: hide/show <blocks>" -> Bolo show_if on those fields.
    hidden: dict[str, tuple[str, set[str]]] = {}
    shown: dict[str, tuple[str, set[str]]] = {}
    for blk in blocks:
        if blk["type"] != "CONDITIONAL_LOGIC":
            continue
        pl = blk.get("payload") or {}
        conds = pl.get("conditionals") or []
        if len(conds) != 1 or (conds[0].get("payload") or {}).get("comparison") not in ("IS", "IS_ANY_OF"):
            continue
        cp = conds[0]["payload"]
        group = groups.get((cp.get("field") or {}).get("blockGroupUuid") or (cp.get("field") or {}).get("uuid"))
        if not group or "field" not in group:
            continue
        vals = cp.get("value") if isinstance(cp.get("value"), list) else [cp.get("value")]
        values = {option_text.get(v, v) for v in vals if v}
        if not values:  # e.g. "show once answered": Bolo asks in order anyway, so no branch
            continue
        for act in pl.get("actions") or []:
            ap = act.get("payload") or {}
            target_map = hidden if act.get("type") == "HIDE_BLOCKS" else shown if act.get("type") == "SHOW_BLOCKS" else None
            if target_map is None:
                continue
            for u in ap.get("hideBlocks") or ap.get("showBlocks") or []:
                fid = block_field.get(u)
                if fid and fid != group["field"]:
                    prev = target_map.get(fid, (group["field"], set()))[1]
                    target_map[fid] = (group["field"], prev | values)
    by_id = {f["id"]: f for f in b.fields}
    for fid, (ctrl, vals) in shown.items():
        by_id[fid]["show_if"] = {"field": ctrl, "in": [o for o in by_id[ctrl]["options"] if o in vals]}
    for fid, (ctrl, vals) in hidden.items():
        allowed = [o for o in by_id[ctrl]["options"] if o not in vals]
        by_id[fid]["show_if"] = {"field": ctrl, "in": allowed}

    if not b.fields:
        raise ValueError("No questions found in this Tally form.")
    return _form((props.get("name") or "Tally form").strip(), url, "tally", b)


def title_of(blk: dict, blocks: list[dict]) -> str:
    """The TITLE text right before an input block (the question as written on the page)."""
    last = ""
    for x in blocks:
        if x is blk:
            return last
        if x["type"] == "TITLE":
            last = _text(x.get("payload") or {})
    return last


GOOGLE_TYPES = {0: "text", 1: "text", 2: "radio", 3: "dropdown", 4: "checkboxes", 9: "date"}


def import_google(html: str, url: str) -> dict[str, Any]:
    m = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\]);\s*</script>", html, re.S)
    if not m:
        raise ValueError("This Google Form could not be read (it may need sign-in).")
    data = json.loads(m.group(1))
    items = data[1][1] or []
    title = (data[1][8] if len(data[1]) > 8 else None) or (data[3] if len(data) > 3 else None) or "Google form"
    b, page = _Builder(), 0
    for it in items:
        qtitle, qtype = it[1] or "", it[3] if len(it) > 3 else None
        if qtype == 8:
            page += 1
            continue
        kind = GOOGLE_TYPES.get(qtype)
        entries = it[4] if len(it) > 4 and it[4] else []
        if not kind or not entries:
            if entries:
                b.skipped.append(qtitle)
            continue
        if kind == "checkboxes":
            b.skipped.append(qtitle)
            continue
        e = entries[0]
        where = {"entry": e[0], "kind": kind, "page": page}
        required = bool(e[2]) if len(e) > 2 else False
        if kind in ("radio", "dropdown"):
            options = [o[0] for o in (e[1] or []) if o and o[0]]
            b.add(qtitle, "choice", required, where, options=options)
        elif kind == "date":
            b.add(qtitle, "date", required, where)
        else:
            ftype = "email" if EMAIL_WORDS.search(qtitle) else "phone" if PHONE_WORDS.search(qtitle) else "text"
            where["kind"] = ftype
            b.add(qtitle, ftype, required, where)
    if not b.fields:
        raise ValueError("No questions found in this Google Form.")
    return _form(title, url, "google", b, description=str(data[1][0] or "")[:200])


def import_form(url: str, organisation: str | None = None, org_id: str = "bolo",
                make_live: bool = True) -> dict[str, Any]:
    """Fetch, import and publish as the live phone form. Returns a summary for the dashboard."""
    kind = form_kind(url)
    html = fetch(url)
    form = import_tally(html, url) if kind == "tally" else import_google(html, url)
    draft = builder.FormDraft()
    draft.title, draft.organisation = form["title"], organisation or ""
    draft.category, draft.description = form["category"], form["description"]
    draft.fields = form["fields"]
    form_id = builder.publish(draft, extra={"source_url": url, "target": form["target"], "org_id": org_id},
                              make_live=make_live)
    return {"form_id": form_id, "title": form["title"], "organisation": draft.organisation,
            "fields": [f["label"] for f in form["fields"]], "typing": True, "skipped": form["target"]["skipped"]}
