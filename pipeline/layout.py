"""Layout handling: single page, two-page spread, or two pages stacked in one scan.

A scan can hold one printed page, two facing pages side by side (a spread), or two
pages stacked top to bottom. Getting this wrong corrupts the data rather than merely
annoying: a spread advertisement coded once per page becomes two half-ads with two
different role codes, inflating counts and inventing disagreement.

Rule: the advertisement is the unit of analysis, so detection must run on the whole
scan and each box is then attributed to a printed page.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image

SPREAD_RATIO = 1.15      # wider than tall -> two pages side by side
STACKED_RATIO = 0.42     # far taller than a page -> two pages stacked


def scan_geometry(pdf: Path, page: int = 2) -> tuple[float, float, float]:
    """Return (width, height, ratio) in points for one PDF page."""
    out = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), str(pdf)],
                         capture_output=True, text=True).stdout
    w = h = 0.0
    for line in out.splitlines():
        if line.startswith("Page") and "size:" in line:
            try:
                dims = line.split("size:")[1].split()
                w, h = float(dims[0]), float(dims[2])
            except (IndexError, ValueError):
                pass
    return w, h, (w / h if h else 0.0)


def scan_kind(pdf: Path) -> str:
    """'single' | 'spread' | 'stacked' for the whole document."""
    w, h, r = scan_geometry(pdf)
    if r >= SPREAD_RATIO:
        return "spread"
    if 0 < r <= STACKED_RATIO:
        return "stacked"
    return "single"


def classify_box(bbox: list[float], kind: str, page: int,
                 gutter: float = 500.0, tolerance: float = 40.0,
                 mapping: str = "half") -> tuple[str, str, str]:
    """mapping='half'  -> the scan holds printed pages 2p-1 and 2p
    mapping='pair'  -> the scan joins PDF pages p and p+1 (facing pages kept apart)"""
    """Attribute a normalised box to printed page(s).

    Returns (page_label, page_span, side) where side is 'left' | 'right' | 'span'
    for spreads, 'top' | 'bottom' | 'span' for stacked scans, else 'full'.
    """
    if kind == "spread":
        left_pg = page if mapping == "pair" else 2 * page - 1
        right_pg = page + 1 if mapping == "pair" else 2 * page
        if bbox[0] < gutter - tolerance and bbox[2] > gutter + tolerance:
            span = f"{left_pg}-{right_pg}"
            return span, span, "span"
        if (bbox[0] + bbox[2]) / 2 < gutter:
            return str(left_pg), str(left_pg), "left"
        return str(right_pg), str(right_pg), "right"

    if kind == "stacked":
        if bbox[1] < gutter - tolerance and bbox[3] > gutter + tolerance:
            return f"{2 * page - 1}-{2 * page}", f"{2 * page - 1}-{2 * page}", "span"
        if (bbox[1] + bbox[3]) / 2 < gutter:
            return str(2 * page - 1), str(2 * page - 1), "top"
        return str(2 * page), str(2 * page), "bottom"

    return str(page), str(page), "full"


def page_box(bbox: list[float], kind: str, side: str) -> list[float]:
    """Re-express a scan-relative box inside its own printed page (0-1000 each)."""
    if kind == "spread" and side in ("left", "right"):
        if side == "left":
            x0, x1 = bbox[0] * 2, bbox[2] * 2
        else:
            x0, x1 = (bbox[0] - 500) * 2, (bbox[2] - 500) * 2
        return [round(max(0, min(1000, x0)), 1), bbox[1],
                round(max(0, min(1000, x1)), 1), bbox[3]]
    if kind == "stacked" and side in ("top", "bottom"):
        if side == "top":
            y0, y1 = bbox[1] * 2, bbox[3] * 2
        else:
            y0, y1 = (bbox[1] - 500) * 2, (bbox[3] - 500) * 2
        return [bbox[0], round(max(0, min(1000, y0)), 1),
                bbox[2], round(max(0, min(1000, y1)), 1)]
    return bbox


def split(img: Image.Image, kind: str) -> list[Image.Image]:
    """Cut a scan into its printed pages, for callers that need them separately."""
    W, H = img.size
    if kind == "spread":
        return [img.crop((0, 0, W // 2, H)), img.crop((W // 2, 0, W, H))]
    if kind == "stacked":
        return [img.crop((0, 0, W, H // 2)), img.crop((0, H // 2, W, H))]
    return [img]
