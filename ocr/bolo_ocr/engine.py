"""PaddleOCR wrapper: read one page image in one or more Indian languages, return text lines with scores.

Each requested language runs its own PP-OCR recognition model (Devanagari for Hindi/Marathi, Tamil,
Telugu, Kannada, English). Lines found by more than one model are merged, keeping the higher score.

PaddleOCR-VL (OCR_VL=1) can re-read low-confidence lines. It wants about 8 GB of GPU memory, more than
an RTX 3050 laptop has, so it is off by default; without it low-confidence lines are simply flagged
for staff to check.
"""

from __future__ import annotations

import logging
import os
from dataclasses import asdict, dataclass
from typing import Any, Callable, Iterable

import numpy as np

log = logging.getLogger("bolo_ocr")

# Bolo language code -> PaddleOCR `lang`. Kannada only has a PP-OCRv3 model (code "ka").
PADDLE_LANG = {"en": "en", "hi": "hi", "mr": "mr", "ta": "ta", "te": "te", "kn": "ka"}
SUPPORTED = tuple(PADDLE_LANG)


@dataclass
class Line:
    text: str
    score: float
    box: list[int]  # x0, y0, x1, y1 in page pixels
    lang: str
    engine: str = "pp-ocr"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _paddle_factory(device: str) -> Callable[[str], Any]:
    def make(lang: str):
        from paddleocr import PaddleOCR  # imported lazily: tests and CI run without Paddle

        return PaddleOCR(lang=PADDLE_LANG[lang], device=device, use_doc_orientation_classify=False,
                         use_doc_unwarping=False, use_textline_orientation=False)
    return make


def _as_dict(res: Any) -> dict[str, Any]:
    """PaddleOCR 3.x results expose their data as `.json` (often wrapped in {"res": ...}) or as a mapping."""
    data = getattr(res, "json", None)
    if callable(data):
        data = data()
    if data is None:
        data = dict(res) if hasattr(res, "keys") else {}
    if isinstance(data, dict) and isinstance(data.get("res"), dict):
        data = data["res"]
    return data if isinstance(data, dict) else {}


def _box(item: Any) -> list[int]:
    a = np.asarray(item, dtype=float)
    if a.shape == (4,):
        return [int(v) for v in a]
    pts = a.reshape(-1, 2)  # polygon
    return [int(pts[:, 0].min()), int(pts[:, 1].min()), int(pts[:, 0].max()), int(pts[:, 1].max())]


def parse(results: Iterable[Any], lang: str) -> list[Line]:
    out: list[Line] = []
    for res in results:
        d = _as_dict(res)
        texts, scores = d.get("rec_texts") or [], d.get("rec_scores") or []
        boxes = d.get("rec_boxes")
        if boxes is None or len(boxes) == 0:
            boxes = d.get("rec_polys") or []
        for text, score, box in zip(texts, scores, boxes):
            if str(text).strip():
                out.append(Line(str(text).strip(), round(float(score), 4), _box(box), lang))
    return out


def _iou(a: list[int], b: list[int]) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area if area > 0 else 0.0


def merge(lines: list[Line], overlap: float = 0.5) -> list[Line]:
    """Same region read by several language models: keep the most confident reading."""
    kept: list[Line] = []
    for ln in sorted(lines, key=lambda x: -x.score):
        if all(_iou(ln.box, k.box) < overlap for k in kept):
            kept.append(ln)
    return reading_order(kept)


def reading_order(lines: list[Line]) -> list[Line]:
    """Top to bottom, then left to right within a row (rows = lines whose vertical centres are close)."""
    if not lines:
        return []
    height = float(np.median([ln.box[3] - ln.box[1] for ln in lines])) or 1.0
    centre = lambda ln: (ln.box[1] + ln.box[3]) / 2  # noqa: E731
    rows: list[list[Line]] = []
    for ln in sorted(lines, key=centre):
        if rows and abs(centre(ln) - centre(rows[-1][0])) <= height / 2:
            rows[-1].append(ln)
        else:
            rows.append([ln])
    return [ln for row in rows for ln in sorted(row, key=lambda x: x.box[0])]


class Engine:
    def __init__(self, langs: Iterable[str], device: str = "gpu:0",
                 factory: Callable[[str], Any] | None = None,
                 vl_reader: Callable[[np.ndarray], tuple[str, float]] | None = None,
                 vl_threshold: float = 0.75) -> None:
        self.device = device
        self._factory = factory or _paddle_factory(device)
        self._models: dict[str, Any] = {}
        for lang in langs:
            self.model(lang)  # load at start: the first request should not wait for model downloads
        self.vl_reader = vl_reader
        self.vl_threshold = vl_threshold

    @property
    def languages(self) -> list[str]:
        return list(self._models)

    def model(self, lang: str):
        if lang not in PADDLE_LANG:
            raise ValueError(f"unsupported language '{lang}'; use one of {', '.join(SUPPORTED)}")
        if lang not in self._models:
            log.info("loading PaddleOCR model for %s", lang)
            self._models[lang] = self._factory(lang)
        return self._models[lang]

    def read(self, image: np.ndarray, langs: Iterable[str]) -> list[Line]:
        found: list[Line] = []
        for lang in dict.fromkeys(langs):
            found += parse(self.model(lang).predict(image), lang)
        lines = merge(found)
        if self.vl_reader:
            for ln in lines:
                if ln.score < self.vl_threshold:
                    x0, y0, x1, y1 = ln.box
                    crop = image[max(0, y0 - 4):y1 + 4, max(0, x0 - 4):x1 + 4]
                    try:
                        text, score = self.vl_reader(crop)
                    except Exception as exc:  # noqa: BLE001 - keep the PP-OCR reading
                        log.warning("VL re-read failed: %s", exc)
                        continue
                    if text.strip() and score > ln.score:
                        ln.text, ln.score, ln.engine = text.strip(), round(score, 4), "paddleocr-vl"
        return lines


def paddle_vl_reader() -> Callable[[np.ndarray], tuple[str, float]] | None:
    """Experimental (OCR_VL=1): PaddleOCR-VL for hard handwriting. Needs ~8 GB of GPU memory."""
    if os.getenv("OCR_VL") != "1":
        return None
    try:
        from paddleocr import PaddleOCRVL

        pipeline = PaddleOCRVL()
    except Exception as exc:  # noqa: BLE001 - not installed, or does not fit in GPU memory
        log.warning("PaddleOCR-VL not available (%s): continuing with PP-OCR only", exc)
        return None

    def read(crop: np.ndarray) -> tuple[str, float]:
        texts: list[str] = []

        def walk(x: Any) -> None:
            if isinstance(x, dict):
                for k, v in x.items():
                    if isinstance(v, str) and k in ("block_content", "content", "text"):
                        texts.append(v)
                    else:
                        walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)

        for res in pipeline.predict(crop):
            walk(_as_dict(res))
        text = " ".join(t.strip() for t in texts if t.strip())
        return text, 0.8 if text else 0.0  # VL gives no score: trust it a little above the flag line

    return read
