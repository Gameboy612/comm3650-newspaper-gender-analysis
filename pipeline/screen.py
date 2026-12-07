"""Stage 3 - cheap rule-based scoring of a region. Free, runs without an API key."""
from __future__ import annotations

import re

PRICE = re.compile(
    r"[$€£]\s?\d"                       # $599
    r"|\d+\s?[$€£]"                     # 599$
    r"|\b\d+[.,]\d{2}\b"                # 12.50
    r"|\b\d+\s?%", re.I)                # 25%
PHONE = re.compile(r"\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]\d{4}|\b\d{3}\s\d{4}\b")
URL = re.compile(r"www\.|\.com\b|\.org\b|\.net\b|https?://", re.I)
CTA = re.compile(
    r"\b(call|visit|order|shop|apply|book|financing|appointment|limited time|"
    r"now open|now hiring|free estimate|save|sale|discount|offer|each|ea\.)\b", re.I)
ADDR = re.compile(
    r"\b(street|st\.|ave\b|avenue|road|rd\.|blvd|suite|ste\.|plaza|mall|downtown|"
    r"highway|hwy|unit)\b", re.I)
EDIT = re.compile(
    r"\b(continued (from|on)|staff writer|correspondent|editorial|opinion|"
    r"obituar\w*|said|reported|according to|photo by|copyright)\b", re.I)

WEIGHTS = {"price": 1.5, "phone": 1.5, "url": 1.0, "cta": 1.0, "addr": 1.0}


def _folio(text: str, page_no: int, bbox: list[float]) -> bool:
    """A folio is the page number in the top or bottom margin band."""
    y0, y1 = bbox[1], bbox[3]
    in_margin = y1 < 90 or y0 > 910
    if not in_margin:
        return False
    return re.search(rf"\b{page_no}\b", text) is not None


def score(region: dict, page_no: int) -> dict:
    text = region.get("text", "")
    bbox = region.get("bbox", [0, 0, 0, 0])
    n_words = region.get("n_words", len(text.split()))
    density = region.get("density", 0.0)

    ad = {
        "price": len(PRICE.findall(text)),
        "phone": len(PHONE.findall(text)),
        "url": len(URL.findall(text)),
        "cta": len(CTA.findall(text)),
        "addr": len(ADDR.findall(text)),
    }
    ad_score = sum(min(v, 3) * WEIGHTS[k] for k, v in ad.items())

    ed = {"edit": len(EDIT.findall(text)), "folio": 1 if _folio(text, page_no, bbox) else 0}
    ed_score = ed["edit"] * 2 + ed["folio"]

    if n_words < 3 and density < 0.5:
        label = "image_block"
    elif ad_score >= 3.0 and ed_score <= 1:
        label = "AD"
    elif ed_score >= 2:
        label = "editorial"
    else:
        label = "uncertain"

    return {"label": label, "ad_score": round(ad_score, 2), "ed_score": ed_score,
            **{f"n_{k}": v for k, v in ad.items()}, **ed}
