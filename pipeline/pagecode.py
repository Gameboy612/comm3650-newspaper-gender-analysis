"""Page-level vision coding: one DeepSeek call per page, many ads per page.

This is the unit that matches the material: a page holds the whole ad (image, headline,
logo), so the model can actually see who appears in it. Region crops built from text
blocks do not contain the imagery and therefore cannot support role coding.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .config import CROPS, ROOT

PROMPT_PATH = ROOT / "vlm-page-codebook.txt"
PROMPT_VERSION = "page-codebook-v1"
DETECT_PROMPT_PATH = ROOT / "vlm-detect-prompt.txt"
AD_PROMPT_PATH = ROOT / "vlm-ad-codebook.txt"
AD_PROMPT_VERSION = "ad-codebook-v1"

_RENDER: dict = {}


def render_page(pdf: Path, page: int, dpi: int = 150, scale_to: int = 2200) -> Path:
    """Render a page to JPEG once; reused if asked again.

    Uses a target long edge rather than dpi so that very large scans (archive.org
    serves 24x31 inch pages) do not cost 40 seconds a page to rasterise.
    """
    key = (str(pdf), page, dpi, scale_to)
    if key in _RENDER and _RENDER[key].exists():
        return _RENDER[key]
    import os
    import tempfile

    out_dir = CROPS / "_pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / f"{pdf.stem}_p{page:03d}.jpg"
    # render into a private directory: concurrent workers must never share a
    # temp path, or one thread reads another's half-written file
    tmpdir = Path(tempfile.mkdtemp(dir=out_dir, prefix="tmp_"))
    try:
        stem = tmpdir / "p"
        subprocess.run(["pdftoppm", "-jpeg", "-scale-to", str(scale_to),
                        "-jpegopt", "quality=88", "-f", str(page), "-l", str(page),
                        str(pdf), str(stem)], check=True, capture_output=True)
        cand = sorted(tmpdir.glob("p*.jpg"))
        if not cand:
            raise RuntimeError(f"render failed: {pdf.name} p{page}")
        os.replace(cand[0], final)          # atomic; last writer wins cleanly
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    _RENDER[key] = final
    return final


def _area(b) -> float:
    return max((b[2] - b[0]) * (b[3] - b[1]), 0.0)


def _iou(A, B) -> float:
    x0, y0 = max(A[0], B[0]), max(A[1], B[1])
    x1, y1 = min(A[2], B[2]), min(A[3], B[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    return inter / (_area(A) + _area(B) - inter)


def clean_ads(ads: list[dict], min_area_frac: float = 0.01,
              iou_threshold: float = 0.6) -> tuple[list[dict], dict]:
    """Drop malformed boxes and collapse near-duplicate detections of one ad.

    A page can legitimately hold many ads, so this only removes boxes that are
    degenerate, implausibly small, or heavily overlapping another box.
    """
    kept: list[dict] = []
    dropped = {"bad_bbox": 0, "too_small": 0, "duplicate": 0}
    for ad in ads:
        b = ad.get("bbox")
        if (not isinstance(b, list) or len(b) != 4
                or not all(isinstance(v, (int, float)) for v in b)
                or b[2] <= b[0] or b[3] <= b[1]):
            dropped["bad_bbox"] += 1
            continue
        b = [max(0, min(1000, float(v))) for v in b]
        if b[2] <= b[0] or b[3] <= b[1]:
            dropped["bad_bbox"] += 1
            continue
        ad = {**ad, "bbox": [round(v, 1) for v in b]}
        if _area(b) / 1_000_000 < min_area_frac:
            dropped["too_small"] += 1
            continue
        if any(_iou(b, k["bbox"]) > iou_threshold for k in kept):
            dropped["duplicate"] += 1
            continue
        kept.append(ad)
    return kept, dropped


def code_page(client, page_jpg: Path) -> dict:
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    res = client.chat_json(prompt, image=page_jpg, max_tokens=1600, detail="original")
    data = res.get("data")
    if not isinstance(data, dict):
        return {"ok": False, "raw": res.get("raw", "")[:300], "usd": res.get("usd", 0.0)}
    ads = data.get("ads")
    if not isinstance(ads, list):
        ads = []
    ads, dropped = clean_ads(ads)
    return {"ok": True, "page_type": data.get("page_type"), "ads": ads,
            "dropped": dropped, "usd": res.get("usd", 0.0)}


def detect_ads(client, page_jpg: Path) -> dict:
    """Pass 1: find the ads on a page. Boxes only, no coding."""
    prompt = DETECT_PROMPT_PATH.read_text(encoding="utf-8")
    res = client.chat_json(prompt, image=page_jpg, max_tokens=2500, detail="original")
    data = res.get("data")
    if not isinstance(data, dict):
        return {"ok": False, "raw": res.get("raw", "")[:300], "usd": res.get("usd", 0.0)}
    ads = data.get("ads")
    if not isinstance(ads, list):
        ads = []
    kept, dropped = clean_ads(ads)
    return {"ok": True, "page_type": data.get("page_type"), "ads": kept,
            "dropped": dropped, "usd": res.get("usd", 0.0)}


def join_pair(pdf: Path, page: int, dpi: int = 150) -> Path:
    """Render PDF pages `page` and `page+1` side by side, as one facing spread."""
    from PIL import Image
    out_dir = CROPS / "_pairs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{pdf.stem}_p{page:03d}-{page + 1:03d}.jpg"
    if out.exists():
        return out
    left = Image.open(render_page(pdf, page, dpi=dpi)).convert("RGB")
    right = Image.open(render_page(pdf, page + 1, dpi=dpi)).convert("RGB")
    if right.height != left.height:
        right = right.resize((int(right.width * left.height / right.height), left.height),
                             Image.LANCZOS)
    canvas = Image.new("RGB", (left.width + right.width, left.height), "white")
    canvas.paste(left, (0, 0))
    canvas.paste(right, (left.width, 0))
    canvas.save(out, "JPEG", quality=88, optimize=True)
    return out


def crop_from_image(img_path: Path, bbox: list[float], out: Path,
                    pad: float = 4.0, dpi_scale: float = 2.0) -> Path:
    """Crop a normalised box out of an already-rendered image."""
    from PIL import Image
    img = Image.open(img_path).convert("RGB")
    W, H = img.size
    x0 = max(0, int((bbox[0] - pad) / 1000 * W))
    y0 = max(0, int((bbox[1] - pad) / 1000 * H))
    x1 = min(W, int((bbox[2] + pad) / 1000 * W))
    y1 = min(H, int((bbox[3] + pad) / 1000 * H))
    if x1 - x0 < 40 or y1 - y0 < 40:
        raise RuntimeError(f"degenerate box {bbox}")
    crop = img.crop((x0, y0, x1, y1))
    if dpi_scale != 1.0:
        crop = crop.resize((int(crop.width * dpi_scale), int(crop.height * dpi_scale)),
                           Image.LANCZOS)
    if max(crop.size) > 2200:           # keep request bodies small and valid
        crop.thumbnail((2200, 2200), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out, "JPEG", quality=90, optimize=True)
    return out


def code_ad(client, crop: Path) -> dict:
    """Pass 2: code one ad from its own high-resolution crop."""
    prompt = AD_PROMPT_PATH.read_text(encoding="utf-8")
    res = client.chat_json(prompt, image=crop, max_tokens=500, detail="original")
    data = res.get("data")
    if not isinstance(data, dict):
        return {"ok": False, "raw": res.get("raw", "")[:300], "usd": res.get("usd", 0.0)}
    return {"ok": True, "data": data, "usd": res.get("usd", 0.0)}


def flatten(ad: dict, meta: dict) -> dict:
    pres = ad.get("presence") or {}
    labels = ad.get("ad_labels") or {}
    row = {
        "page_type": meta.pop("page_type", None),
        "bbox": ad.get("bbox"),
        "presence_gender": pres.get("primary_gender"),
        "n_people": pres.get("n_people"),
        "age_band": pres.get("age_band"),
        "apparent_ethnicity": pres.get("apparent_ethnicity"),
        "role": ad.get("role"),
        "role_rule": ad.get("role_rule"),
        "role_male_rule": ad.get("role_male_rule"),
        "role_male": ad.get("role_male"),
        "setting": ad.get("setting"),
        "appearance": ad.get("appearance"),
        "rewards": ad.get("rewards"),
        "product_category": ad.get("product_category"),
        "advertiser": labels.get("advertiser"),
        "brand": labels.get("brand"),
        "headline": labels.get("headline"),
        "cta": labels.get("call_to_action"),
        "confidence": ad.get("confidence"),
        "model": "deepseek-flash",
        "prompt_version": PROMPT_VERSION,
    }
    row.update(meta)
    return row
