"""HTTP API for the Bolo backend: POST a photo or PDF of a form, get text lines with confidence scores.

Run on the GPU laptop:  uv run bolo-ocr --host 0.0.0.0 --port 8090   (OCR_TOKEN must be set)
The Bolo backend sets OCR_URL=http://<laptop-ip>:8090 and the same OCR_TOKEN.
"""

from __future__ import annotations

import argparse
import hmac
import io
import logging
import os
from typing import Any

import numpy as np
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile

from .engine import SUPPORTED, Engine, paddle_vl_reader

log = logging.getLogger("bolo_ocr")

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
PDF_DPI = 200


def load_pages(data: bytes, content_type: str | None) -> list[np.ndarray]:
    """RGB page images from a photo (JPEG/PNG/WebP) or a PDF (first MAX_PAGES pages)."""
    if data[:5] == b"%PDF-" or (content_type or "").endswith("pdf"):
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(data)
        if len(pdf) > MAX_PAGES:
            raise ValueError(f"at most {MAX_PAGES} pages per upload")
        return [np.asarray(pdf[i].render(scale=PDF_DPI / 72).to_pil().convert("RGB")) for i in range(len(pdf))]
    from PIL import Image, ImageOps

    try:
        img = Image.open(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("not an image or PDF") from exc
    return [np.asarray(ImageOps.exif_transpose(img).convert("RGB"))]  # phone photos carry their rotation in EXIF


def create_app(engine: Engine, token: str) -> FastAPI:
    if not token:
        raise RuntimeError("Set OCR_TOKEN: the same secret goes into the Bolo backend's OCR_TOKEN.")
    app = FastAPI(title="Bolo OCR")

    def authorised(authorization: str | None = Header(default=None)) -> None:
        given = (authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given, token):
            raise HTTPException(401, "wrong or missing OCR token")

    @app.get("/health")
    def health(_: None = Depends(authorised)) -> dict[str, Any]:
        gpu = None
        try:
            import paddle

            if paddle.device.is_compiled_with_cuda() and paddle.device.cuda.device_count():
                gpu = paddle.device.cuda.get_device_name(0)
        except Exception:  # noqa: BLE001 - Paddle missing in tests
            pass
        return {"ok": True, "gpu": gpu, "device": engine.device, "languages": engine.languages,
                "supported": list(SUPPORTED), "vl": engine.vl_reader is not None}

    @app.post("/ocr")
    async def ocr(file: UploadFile = File(...), langs: str = Form("en,hi"),
                  _: None = Depends(authorised)) -> dict[str, Any]:
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "file is larger than 10 MB")
        wanted = [x.strip() for x in langs.split(",") if x.strip()] or ["en"]
        bad = [x for x in wanted if x not in SUPPORTED]
        if bad:
            raise HTTPException(422, f"unsupported language {', '.join(bad)}; use {', '.join(SUPPORTED)}")
        try:
            pages = load_pages(data, file.content_type)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        out = []
        for page in pages:
            lines = engine.read(page, wanted)
            out.append({"w": int(page.shape[1]), "h": int(page.shape[0]), "lines": [ln.as_dict() for ln in lines]})
        return {"pages": out, "langs": wanted}

    return app


def main() -> None:
    p = argparse.ArgumentParser(description="Bolo OCR service (PaddleOCR)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--langs", default=os.getenv("OCR_LANGS", "en,hi"),
                   help="models to load at start; others load on first use")
    p.add_argument("--device", default=os.getenv("OCR_DEVICE", "gpu:0"))
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    import uvicorn

    engine = Engine([x.strip() for x in a.langs.split(",") if x.strip()], device=a.device,
                    vl_reader=paddle_vl_reader(),
                    vl_threshold=float(os.getenv("OCR_VL_THRESHOLD", "0.75")))
    uvicorn.run(create_app(engine, os.getenv("OCR_TOKEN", "")), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
