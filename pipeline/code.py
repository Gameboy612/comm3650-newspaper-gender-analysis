"""Stage 4 - render a region crop and code it with DeepSeek vision."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image

from .config import CROPS, ROOT

PROMPT_PATH = ROOT / "vlm-codebook-prompt.txt"
PROMPT_VERSION = "codebook-v1"


_PAGE_CACHE: dict = {}


def _render_page(pdf: Path, page: int, dpi: int) -> Image.Image:
    """Render a page once and keep it, so N regions on a page cost one render."""
    key = (str(pdf), page, dpi)
    img = _PAGE_CACHE.get(key)
    if img is not None:
        return img
    import tempfile
    CROPS.mkdir(parents=True, exist_ok=True)
    # private directory per call: the previous shared "p{page}.png" collided
    # across PDFs and across worker threads
    tmpdir = Path(tempfile.mkdtemp(dir=CROPS, prefix="render_"))
    try:
        tmp = tmpdir / "p"
        subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-f", str(page), "-l", str(page),
                        str(pdf), str(tmp)], check=True, capture_output=True)
        cand = sorted(tmpdir.glob("p*.png"))
        if not cand:
            raise RuntimeError(f"render failed for {pdf.name} p{page}")
        img = Image.open(cand[0]).convert("RGB")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    if len(_PAGE_CACHE) > 3:          # bound memory: keep a few pages only
        _PAGE_CACHE.clear()
    _PAGE_CACHE[key] = img
    return img


def crop_region(pdf: Path, page: int, bbox: list[float], out: Path,
                dpi: int = 200, pad: float = 4.0) -> Path:
    """bbox is normalised 0-1000; crops from a cached page render."""
    out.parent.mkdir(parents=True, exist_ok=True)
    page_img = _render_page(pdf, page, dpi)
    W, H = page_img.size
    x0 = max(0, int((bbox[0] - pad) / 1000 * W))
    y0 = max(0, int((bbox[1] - pad) / 1000 * H))
    x1 = min(W, int((bbox[2] + pad) / 1000 * W))
    y1 = min(H, int((bbox[3] + pad) / 1000 * H))
    if x1 - x0 < 40 or y1 - y0 < 40:
        raise RuntimeError(f"degenerate crop {bbox} on p{page}")
    crop = page_img.crop((x0, y0, x1, y1))
    if max(crop.size) > 2200:
        crop.thumbnail((2200, 2200), Image.LANCZOS)
    crop.save(out, "JPEG", quality=88, optimize=True)
    return out


def code_crop(client, crop: Path) -> dict:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    res = client.chat_json(prompt, image=crop, max_tokens=400, detail="original")
    data = res.get("data")
    if not isinstance(data, dict):
        return {"ok": False, "error": "unparsable JSON", "raw": res.get("raw", "")[:400],
                "usd": res.get("usd", 0.0)}
    return {"ok": True, "data": data, "usd": res.get("usd", 0.0)}


def flatten(data: dict, meta: dict) -> dict:
    """Codebook JSON -> one flat row in the analysis schema."""
    pres = data.get("presence") or {}
    labels = data.get("ad_labels") or {}
    row = {
        "is_ad": data.get("is_ad"),
        "confidence": data.get("confidence"),
        "presence_gender": pres.get("primary_gender"),
        "n_people": pres.get("n_people"),
        "age_band": pres.get("age_band"),
        "role": data.get("role"),
        "role_male": data.get("role_male"),
        "setting": data.get("setting"),
        "appearance": data.get("appearance"),
        "rewards": data.get("rewards"),
        "product_category": data.get("product_category"),
        "brand": labels.get("brand"),
        "headline": labels.get("headline"),
        "cta": labels.get("call_to_action"),
        "model": "deepseek-flash",
        "prompt_version": PROMPT_VERSION,
    }
    row.update(meta)
    return row
