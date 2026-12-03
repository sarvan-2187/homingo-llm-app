"""The OCR service without Paddle: a fake model stands in for PaddleOCR."""

import io

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from bolo_ocr.engine import Engine, Line, merge, parse
from bolo_ocr.server import create_app, load_pages

TOKEN = "s3cret-token"


class FakeResult:
    """Shaped like PaddleOCR 3.x: data under .json, wrapped in {"res": ...}."""

    def __init__(self, texts, scores, boxes):
        self.json = {"res": {"rec_texts": texts, "rec_scores": scores, "rec_boxes": np.array(boxes)}}


class FakeModel:
    def __init__(self, lang, lines):
        self.lang, self.lines, self.calls = lang, lines, 0

    def predict(self, image):
        self.calls += 1
        texts, scores, boxes = zip(*self.lines) if self.lines else ([], [], [])
        return [FakeResult(list(texts), list(scores), list(boxes))]


PAGES = {
    "en": [("Name: Priya Kumari", 0.97, [10, 10, 300, 40]), ("Phone 98765 43210", 0.91, [10, 60, 300, 90]),
           ("Villaqe", 0.42, [10, 110, 200, 140])],
    "hi": [("नाम: प्रिया", 0.55, [12, 11, 298, 41]), ("गाँव: मदुरै", 0.88, [10, 108, 202, 141])],
}


def factory(lang):
    return FakeModel(lang, PAGES.get(lang, []))


def png(w=320, h=160) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def client():
    return TestClient(create_app(Engine(["en", "hi"], device="cpu", factory=factory), TOKEN))


def auth():
    return {"Authorization": f"Bearer {TOKEN}"}


def test_parse_reads_paddle_3_results():
    lines = parse([FakeResult(["a", " ", "b"], [0.9, 0.5, 0.6], [[0, 0, 5, 5], [0, 0, 1, 1], [0, 10, 5, 15]])], "en")
    assert [(ln.text, ln.score, ln.box) for ln in lines] == [("a", 0.9, [0, 0, 5, 5]), ("b", 0.6, [0, 10, 5, 15])]


def test_parse_accepts_polygons():
    r = FakeResult(["x"], [0.8], [[0, 0, 1, 1]])
    r.json["res"]["rec_boxes"] = np.array([])
    r.json["res"]["rec_polys"] = [[[2, 3], [20, 3], [20, 13], [2, 13]]]
    assert parse([r], "en")[0].box == [2, 3, 20, 13]


def test_overlapping_readings_keep_the_more_confident_one():
    lines = merge(parse(PAGES and [FakeResult(*zip(*PAGES["en"]))], "en")
                  + parse([FakeResult(*zip(*PAGES["hi"]))], "hi"))
    texts = [ln.text for ln in lines]
    assert texts == ["Name: Priya Kumari", "Phone 98765 43210", "गाँव: मदुरै"]  # Hindi wins the village line


def test_reading_order_is_top_to_bottom_then_left_to_right():
    lines = merge([Line("right", 0.9, [200, 10, 300, 30], "en"), Line("left", 0.9, [10, 12, 100, 32], "en"),
                   Line("below", 0.9, [10, 80, 100, 100], "en")])
    assert [ln.text for ln in lines] == ["left", "right", "below"]


def test_low_scores_are_re_read_by_vl_when_available():
    e = Engine(["en"], device="cpu", factory=factory, vl_reader=lambda crop: ("Village", 0.8))
    lines = e.read(np.zeros((160, 320, 3), dtype=np.uint8), ["en"])
    village = next(ln for ln in lines if ln.box[1] == 110)
    assert village.text == "Village" and village.engine == "paddleocr-vl"


def test_models_load_once_at_start():
    made = []
    Engine(["en", "hi"], device="cpu", factory=lambda lang: made.append(lang) or FakeModel(lang, []))
    assert made == ["en", "hi"]


def test_ocr_endpoint(client):
    r = client.post("/ocr", headers=auth(), files={"file": ("form.png", png(), "image/png")}, data={"langs": "en,hi"})
    assert r.status_code == 200, r.text
    page = r.json()["pages"][0]
    assert page["w"] == 320 and page["h"] == 160
    assert page["lines"][0] == {"text": "Name: Priya Kumari", "score": 0.97, "box": [10, 10, 300, 40], "lang": "en",
                                "engine": "pp-ocr"}


def test_pdf_pages_are_split():
    buf = io.BytesIO()
    Image.new("RGB", (200, 100), "white").save(buf, format="PDF", save_all=True,
                                               append_images=[Image.new("RGB", (200, 100), "white")])
    pages = load_pages(buf.getvalue(), "application/pdf")
    assert len(pages) == 2 and pages[0].shape[2] == 3


def test_token_is_required(client):
    assert client.post("/ocr", files={"file": ("f.png", png(), "image/png")}).status_code == 401
    assert client.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/health", headers=auth()).json()["languages"] == ["en", "hi"]


def test_service_refuses_to_start_without_a_token():
    with pytest.raises(RuntimeError):
        create_app(Engine([], device="cpu", factory=factory), "")


def test_bad_inputs(client):
    assert client.post("/ocr", headers=auth(), files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 422
    r = client.post("/ocr", headers=auth(), files={"file": ("f.png", png(), "image/png")}, data={"langs": "fr"})
    assert r.status_code == 422


def test_kannada_uses_paddles_ka_code():
    from bolo_ocr.engine import PADDLE_LANG

    assert PADDLE_LANG["kn"] == "ka"
