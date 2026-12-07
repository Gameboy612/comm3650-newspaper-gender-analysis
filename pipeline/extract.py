"""Stage 1 - text and word boxes per page, with DeepSeek OCR as the fallback."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

_OCR_ENGINE = None


def _ocr_engine():
    """RapidOCR (PP-OCR ONNX) - local, free, CPU. Tesseract is not installed here."""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def local_ocr_page(pdf: Path, page: int, scale_to: int = 2000) -> dict:
    """OCR one page locally. Returns words with 0-1000 boxes, ready for segmentation."""
    import subprocess
    import tempfile
    from PIL import Image

    tmp = Path(tempfile.mkdtemp())
    stem = tmp / "p"
    # -scale-to keeps oversized scans (e.g. 24x31 inch) from exploding: rendering a
    # 1718x2240pt page at 200dpi costs 12s, at 2000px it costs 0.8s for the same text.
    subprocess.run(["pdftoppm", "-png", "-scale-to", str(scale_to), "-f", str(page),
                    "-l", str(page), str(pdf), str(stem)], check=True, capture_output=True)
    cand = sorted(tmp.glob("p*.png"))
    if not cand:
        return {"words": [], "text": "", "page_w": 0, "page_h": 0}
    img = Image.open(cand[0])
    W, H = img.size
    result, _ = _ocr_engine()(cand[0].as_posix())
    words = []
    for box, text, score in (result or []):
        xs = [pt[0] for pt in box]; ys = [pt[1] for pt in box]
        if not str(text).strip():
            continue
        words.append({
            "x0": round(min(xs) / W * 1000, 2), "y0": round(min(ys) / H * 1000, 2),
            "x1": round(max(xs) / W * 1000, 2), "y1": round(max(ys) / H * 1000, 2),
            "t": str(text).strip(),
        })
    for c in cand:
        c.unlink(missing_ok=True)
    tmp.rmdir()
    words.sort(key=lambda w: (round(w["y0"] / 10), w["x0"]))
    return {"words": words, "text": " ".join(w["t"] for w in words),
            "page_w": W, "page_h": H}


WORD = re.compile(
    r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>',
    re.S)
PAGE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">')


def page_count(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":")[1].strip())
    return 0


def has_text_layer(pdf: Path, probe_pages: int = 3) -> bool:
    """True when the PDF carries a real text layer (most archive.org titles do)."""
    total = 0
    for p in range(1, min(probe_pages, page_count(pdf)) + 1):
        r = subprocess.run(["pdftotext", "-f", str(p), "-l", str(p), "-layout",
                            str(pdf), "-"], capture_output=True, text=True)
        total += len(r.stdout.strip())
    return total > 200


def page_text(pdf: Path, page: int) -> str:
    r = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-layout",
                        str(pdf), "-"], capture_output=True, text=True)
    return r.stdout


def page_words(pdf: Path, page: int) -> dict:
    """Words with coordinates, normalised 0-1000, plus page size in points."""
    r = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-bbox",
                        str(pdf), "-"], capture_output=True, text=True)
    html = r.stdout
    m = PAGE.search(html)
    pw, ph = (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)
    words = []
    if pw and ph:
        for x0, y0, x1, y1, txt in WORD.findall(html):
            words.append({
                "x0": round(float(x0) / pw * 1000, 2), "y0": round(float(y0) / ph * 1000, 2),
                "x1": round(float(x1) / pw * 1000, 2), "y1": round(float(y1) / ph * 1000, 2),
                "t": txt.strip(),
            })
    return {"page_w": pw, "page_h": ph, "words": [w for w in words if w["t"]]}


def extract_document(pdf: Path, ocr_client=None) -> dict:
    """Return {"source": ..., "pages": [{"index", "text", "words"?}]}"""
    pdf = Path(pdf)
    if has_text_layer(pdf):
        pages = []
        for p in range(1, page_count(pdf) + 1):
            wb = page_words(pdf, p)
            pages.append({"index": p - 1, "text": page_text(pdf, p),
                          "words": wb["words"], "page_w": wb["page_w"],
                          "page_h": wb["page_h"]})
        return {"source": "pdftext", "pages": pages}

    # No text layer: OCR locally first (free), fall back to the API only if that fails.
    pages, counts = [], []
    for p in range(1, page_count(pdf) + 1):
        got = local_ocr_page(pdf, p)
        pages.append({"index": p - 1, "text": got["text"], "words": got["words"],
                      "page_w": got["page_w"], "page_h": got["page_h"]})
        counts.append(len(got["words"]))

    # escalate to the paid API only when the scan as a whole fails locally;
    # a sparse cover page is normal and must not trigger it
    counts.sort()
    median = counts[len(counts) // 2] if counts else 0
    thin = [i + 1 for i, c in enumerate(counts) if c < 5] if median < 25 else []

    if thin and ocr_client is not None:
        print(f"    local OCR median was {median} words/page on {pdf.name}; "
              f"using DeepSeek OCR for the whole file")
        doc = ocr_client.ocr(pdf, purpose="rich_layout_recognition")
        pages = [{"index": q["index"], "text": q.get("text", ""), "words": []}
                 for q in doc["pages"]]
        return {"source": "deepseek-ocr", "pages": pages, "usd": doc.get("usd", 0.0)}

    if thin:
        print(f"    note: {len(thin)} page(s) of {pdf.name} OCR'd thinly, "
              f"kept local output (no API key)")
    return {"source": "rapidocr", "pages": pages, "usd": 0.0}
