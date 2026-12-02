"""Organisation knowledge: website pages fetched by Olostep before calls, searched locally during calls.

Pages are split into short passages and stored in forms/kb/<form_id>.json. Search is a small BM25
over word tokens (any script) plus a few Hinglish/English related words, so it runs in milliseconds.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from . import schema

STOP = {
    "the", "a", "an", "is", "are", "to", "of", "in", "on", "for", "and", "or", "do", "you", "i", "me", "my",
    "what", "how", "when", "which", "can", "will", "be", "it", "this", "that", "with", "your", "we", "our",
    "kya", "hai", "hain", "ka", "ki", "ke", "ko", "se", "mein", "me", "mujhe", "kitna", "kitni", "kaunse",
    "kaun", "kab", "kaise", "chahiye", "milega", "milegi", "hota", "hoga", "aap", "batao", "bataiye", "per",
}
RELATED = {  # caller word -> words the page may use instead
    "salary": ["earn", "pay", "payout", "payouts", "income", "wage", "rs", "per", "month", "stipend", "ctc"],
    "paisa": ["earn", "pay", "salary", "rs"], "tankhwah": ["salary", "earn", "pay"],
    "documents": ["document", "aadhaar", "pan", "licence", "license", "id", "proof"],
    "kagaz": ["documents", "document", "aadhaar", "pan"],
    "fees": ["fee", "cost", "price", "rs", "payment"], "fee": ["fees", "cost", "rs"],
    "timing": ["time", "hours", "shift", "schedule"], "time": ["timing", "hours", "schedule"],
    "training": ["train", "course", "learn"], "location": ["city", "address", "area", "office"],
    "rent": ["rs", "month", "deposit", "price"], "deposit": ["advance", "security"],
}
MIN_SCORE = 0.5


def _dir() -> Path:
    d = schema.FORMS_DIR / "kb"
    d.mkdir(exist_ok=True)
    return d


def _path(form_id: str) -> Path:
    return _dir() / f"{form_id}.json"


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"\w+", text.lower()) if t not in STOP and len(t) > 1]


def clean_markdown(markdown: str) -> str:
    """Drop images and URLs (noise for search and for the LLM); links keep their text."""
    markdown = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", markdown)
    markdown = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    return re.sub(r"https?://\S+", " ", markdown)


def split_passages(markdown: str, url: str, size: int = 600) -> list[dict[str, str]]:
    """Split into passages of about `size` characters at headings and paragraphs; each passage keeps
    its section heading so "Documents needed" stays attached to the list below it."""
    markdown = clean_markdown(markdown)
    out, heading, buf = [], "", ""

    def flush() -> None:
        nonlocal buf
        if buf.strip():
            out.append(buf.strip())
        buf = ""

    for block in re.split(r"\n\s*\n", markdown):
        lines = [ln for ln in block.strip().splitlines() if ln.strip()]
        if not lines:
            continue
        if re.match(r"^#{1,6}\s", lines[0]):
            flush()
            heading = lines[0].lstrip("#").strip()
            lines = lines[1:]
            if not lines:
                continue
        text = " ".join(ln.strip() for ln in lines)
        if buf and len(buf) + len(text) > size:
            flush()
        buf += (" " if buf else (heading + ": " if heading else "")) + text
    flush()
    return [{"text": t, "url": url} for t in out if len(t) > 5]


def _norm(url: str) -> str:
    """https://x.com/, https://x.com and https://x.com/#faq are one page."""
    return url.split("#")[0].rstrip("/")


def _load(form_id: str) -> dict[str, Any]:
    p = _path(form_id)
    return json.loads(p.read_text()) if p.exists() else {"pages": {}, "updated_at": None}


def add_pages(form_id: str, pages: list[dict[str, str]]) -> int:
    """Store pages (url, markdown_content). A page with the same URL replaces the old one."""
    data = _load(form_id)
    data["pages"] = {_norm(u): v for u, v in data["pages"].items()}
    for p in pages:
        if p.get("markdown_content"):
            data["pages"][_norm(p["url"])] = split_passages(p["markdown_content"], p["url"])
    data["updated_at"] = time.time()
    _path(form_id).write_text(json.dumps(data, ensure_ascii=False))
    return sum(len(v) for v in data["pages"].values())


def has_knowledge(form_id: str) -> bool:
    return any(_load(form_id)["pages"].values())


def status(form_id: str) -> dict[str, Any]:
    data = _load(form_id)
    return {"pages": len(data["pages"]), "passages": sum(len(v) for v in data["pages"].values()),
            "updated_at": data["updated_at"], "urls": list(data["pages"])}


def search(form_id: str, question: str, k: int = 3) -> list[dict[str, Any]]:
    passages = [p for v in _load(form_id)["pages"].values() for p in v]
    if not passages:
        return []
    q = _tokens(question)
    weights: dict[str, float] = {t: 1.0 for t in q}
    for t in q:
        for r in RELATED.get(t, []):
            weights.setdefault(r, 0.6)
    docs = [Counter(_tokens(p["text"])) for p in passages]
    avg = sum(sum(d.values()) for d in docs) / len(docs)
    n = len(docs)
    scored = []
    for p, d in zip(passages, docs):
        length = sum(d.values()) or 1
        score = 0.0
        for t, w in weights.items():
            if t in d:
                df = sum(1 for x in docs if t in x)
                idf = math.log(1 + n / df)  # stays positive for tiny sites (one or two pages)
                tf = d[t]
                score += w * idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * length / avg))
        if score >= MIN_SCORE:
            scored.append({**p, "score": round(score, 2)})
    return sorted(scored, key=lambda x: -x["score"])[:k]
