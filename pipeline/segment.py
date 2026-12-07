"""Stage 2 - group words into column bands and blocks (regions)."""
from __future__ import annotations

from statistics import median


def _bands(words: list[dict], page_w: float = 1000.0) -> list[tuple[float, float]]:
    """Split the page into column bands by finding vertical whitespace gaps."""
    if not words:
        return []
    occupied = [False] * 1001
    for w in words:
        for x in range(int(w["x0"]), min(int(w["x1"]) + 1, 1001)):
            occupied[x] = True

    bands, start = [], None
    for x in range(1001):
        if occupied[x] and start is None:
            start = x
        elif not occupied[x] and start is not None:
            if x - start > 40:          # ignore slivers
                bands.append((start, x))
            start = None
    if start is not None and 1000 - start > 40:
        bands.append((start, 1000))
    return bands or [(0, 1000)]


def segment_page(words: list[dict], page_w: float = 1000.0) -> list[dict]:
    """Words -> list of regions with normalised bbox, text and density."""
    if not words:
        return []

    regions: list[dict] = []
    for bx0, bx1 in _bands(words):
        inband = [w for w in words if bx0 <= (w["x0"] + w["x1"]) / 2 <= bx1]
        if not inband:
            continue
        inband.sort(key=lambda w: (w["y0"], w["x0"]))
        ys = [w["y0"] for w in inband]
        gap = median([b - a for a, b in zip(ys, ys[1:])]) if len(ys) > 3 else 25.0
        gap = max(gap, 6.0)

        block: list[dict] = []
        last_bottom = None
        def flush():
            if not block:
                return
            x0 = min(w["x0"] for w in block); y0 = min(w["y0"] for w in block)
            x1 = max(w["x1"] for w in block); y1 = max(w["y1"] for w in block)
            text = " ".join(w["t"] for w in block)
            area = max((x1 - x0) * (y1 - y0), 1.0)
            regions.append({
                "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                "n_words": len(block),
                "chars": len(text),
                "density": round(len(text) / area * 1000, 3),
                "text": text,
            })

        for w in inband:
            if last_bottom is None or w["y0"] - last_bottom <= max(gap * 1.8, 12):
                block.append(w)
                last_bottom = w["y1"] if last_bottom is None else max(last_bottom, w["y1"])
            else:
                flush()
                block = [w]
                last_bottom = w["y1"]
        flush()
    return regions
