"""Checks for edits made in the dashboard's form editor, with reasons a person can act on."""

from __future__ import annotations

import re

from .schema import DocumentSpec, FormField, FormSchema

_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def check(form: FormSchema, fields: list[FormField], documents: list[DocumentSpec]) -> None:
    """Raise ValueError with the first problem found."""
    if not fields:
        raise ValueError("A form needs at least one question.")
    seen: dict[str, FormField] = {}
    for n, f in enumerate(fields, 1):
        where = f"Question {n} ({f.label or f.id})"
        if not _ID.match(f.id):
            raise ValueError(f"{where}: the id may use only small letters, digits and _ and must start with a letter.")
        if f.id in seen:
            raise ValueError(f"{where}: the id '{f.id}' is used twice.")
        if not f.label.strip():
            raise ValueError(f"{where}: write the question.")
        if f.type == "choice":
            opts = [o.strip() for o in f.options or [] if o.strip()]
            if not opts:
                raise ValueError(f"{where}: a choice question needs options.")
            if len(set(o.lower() for o in opts)) != len(opts):
                raise ValueError(f"{where}: two options are the same.")
        if f.min is not None and f.max is not None and f.min > f.max:
            raise ValueError(f"{where}: min is larger than max.")
        if f.type == "digits" and f.length is not None and not 1 <= f.length <= 32:
            raise ValueError(f"{where}: length must be between 1 and 32 digits.")
        if f.show_if:
            parent = seen.get(f.show_if.field)
            if parent is None:
                raise ValueError(f"{where}: 'ask only if' must point at an earlier question.")
            if parent.type == "choice":
                bad = [v for v in f.show_if.in_ if v.lower() not in {o.lower() for o in parent.options or []}]
                if bad:
                    raise ValueError(f"{where}: '{', '.join(bad)}' is not an option of '{parent.label}'.")
        seen[f.id] = f
    for d in documents:
        missing = [v for v in d.verify if v not in seen]
        if missing:
            raise ValueError(f"The ID check refers to questions that do not exist: {', '.join(missing)}.")
    if form.target and [f.id for f in fields] != [f.id for f in form.fields]:
        raise ValueError("This form mirrors a real web form that Bolo types into: change its questions there and "
                         "import it again. Wording, help and 'required' can still be edited here.")
