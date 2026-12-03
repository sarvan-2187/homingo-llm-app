# Bolo OCR (paper forms)

This is a small service that reads photos and PDFs of paper forms with **PaddleOCR**, Baidu's open-source OCR engine. It runs on a laptop with an NVIDIA GPU (an RTX 3050 is enough) on the same network as the Bolo backend.

Bolo uses it for two things:

- **A blank paper form becomes a phone form.** On the Forms page, choose "Upload a scanned blank form".
- **A filled paper form becomes an application.** Staff upload the filled form, check the answers it read, and save. Answers the reader was unsure of are marked for review.

## What it can read

| Language | Model |
|---|---|
| English | PP-OCRv5 |
| Hindi, Marathi (Devanagari) | PP-OCRv5 |
| Tamil | PP-OCRv5 |
| Telugu | PP-OCRv5 |
| Kannada | PP-OCRv3 (Paddle has no v5 Kannada model yet) |

Hinglish and Tanglish are written in English letters, so the English model reads them.

Printed text reads well. Clear handwriting usually reads, but messy handwriting often gets low scores. Those answers are marked for staff to check.

## Set up the laptop (Windows, once)

1. **Install or update the NVIDIA driver.** Then open a terminal and run `nvidia-smi`. It should list the RTX 3050 and a CUDA version of 12.6 or higher.
2. **Install uv**, then get the code and its dependencies:
   ```powershell
   pip install uv
   git clone <the Bolo repo> ; cd homingo-llm-app\ocr
   uv sync
   ```
3. **Install PaddlePaddle (GPU build) and PaddleOCR.** These come from Paddle's own package index, so `uv sync` doesn't install them:
   ```powershell
   uv pip install paddlepaddle-gpu==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
   uv pip install "paddleocr>=3.3"
   ```
   If install fails, check the current version and CUDA index on
   [paddlepaddle.org.cn/install](https://www.paddlepaddle.org.cn/en/install/quick).
4. **Check that Paddle sees the GPU:**
   ```powershell
   uv run python -c "import paddle; paddle.utils.run_check()"
   ```
   It should end with "PaddlePaddle is installed successfully!" and mention the GPU.

## Run it

Pick a long random secret. Use the same one in the Bolo backend.

```powershell
$env:OCR_TOKEN = "<long random secret>"
$env:OCR_LANGS = "en,hi"        # loaded at start; others (ta, te, kn, mr) load on first use
uv run bolo-ocr --host 0.0.0.0 --port 8090
```

The first start downloads the models, which takes a few minutes.

**Open the port to the local network only.** Run this once in an Administrator PowerShell:

```powershell
New-NetFirewallRule -DisplayName "Bolo OCR" -Direction Inbound -Protocol TCP -LocalPort 8090 -Profile Private -Action Allow
```

**Point the Bolo backend at the laptop.** In `backend/.env`:

```
OCR_URL=http://<laptop-ip>:8090
OCR_TOKEN=<the same secret>
```

To check the connection, run this from the backend machine:

```powershell
curl.exe -H "Authorization: Bearer <secret>" http://<laptop-ip>:8090/health
```

The reply should list the GPU and the loaded languages.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `OCR_TOKEN` | required | Shared secret. Requests without it are refused. |
| `OCR_LANGS` | `en,hi` | Models loaded at start. |
| `OCR_DEVICE` | `gpu:0` | Use `cpu` to run without a GPU (slow). |
| `OCR_VL` | off | `1` turns on **PaddleOCR-VL**, which re-reads unclear lines. It needs about 8 GB of GPU memory, more than an RTX 3050 laptop has, so leave it off there. Install it with `uv pip install "paddleocr[doc-parser]"`. |
| `OCR_VL_THRESHOLD` | `0.75` | Lines below this score are re-read when VL is on. |

## Privacy

- Images are read in memory and never written to disk.
- The service keeps no log of what it read.
- Bolo stores only the answers that staff confirm.
