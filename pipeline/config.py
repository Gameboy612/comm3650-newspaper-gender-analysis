"""Configuration, pricing and environment loading for the COMM3650 ad-coding pipeline."""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

BASE_URL = "https://api.deepseek.com"
MODEL = "deepseek-flash"
OCR_URL = f"{BASE_URL}/v1/tools/ocr"
CHAT_URL = f"{BASE_URL}/chat/completions"

# USD per 1,000,000 tokens (api-docs.deepseek.com/quick_start/pricing)
PRICE = {
    "input_miss_peak": 0.30,
    "input_miss_offpeak": 0.15,
    "input_hit_peak": 0.006,
    "input_hit_offpeak": 0.003,
    "output_peak": 1.20,
    "output_offpeak": 0.60,
}
OCR_PRICE_PER_1K_PAGES = 0.225

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "corpus" / "work"
CROPS = WORK / "crops"


def ads_file() -> Path:
    """The coded advertisements. `page_ads_v2.jsonl` carries the strict role re-code
    (see scripts/recode_roles.py) and is preferred; the original is the fallback."""
    v2 = WORK / "page_ads_v2.jsonl"
    return v2 if v2.exists() else WORK / "page_ads.jsonl"


def load_ads() -> list[dict]:
    p = ads_file()
    if not p.exists():
        raise SystemExit(f"no coded advertisements: expected {p}")
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def load_env(path: Path | str | None = None) -> dict[str, str]:
    """Minimal .env reader: KEY=VALUE, # comments, optional quotes."""
    p = Path(path) if path else ROOT / ".env"
    out: dict[str, str] = {}
    if not p.exists():
        return out
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip().strip('"').strip("'")
        if v:
            out[k.strip()] = v
    return out


def api_key(required: bool = True) -> str:
    env = load_env()
    key = os.environ.get("DEEPSEEK_API_KEY") or env.get("DEEPSEEK_API_KEY", "")
    if not key and required:
        raise SystemExit(
            "DEEPSEEK_API_KEY is not set.\n"
            f"Add it to {ROOT / '.env'} as:  DEEPSEEK_API_KEY=sk-...\n"
            "Stages extract/segment/screen run without a key; only 'code' and "
            "'ocr' need one."
        )
    return key


def is_peak(when: datetime | None = None) -> bool:
    """Peak = 01:00-04:00 and 06:00-10:00 UTC, Mon-Fri, excluding CN public holidays."""
    now = (when or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if now.weekday() >= 5:
        return False
    return 1 <= now.hour < 4 or 6 <= now.hour < 10


def token_cost(tin: int, tout: int, tcached: int = 0, when: datetime | None = None) -> float:
    peak = "peak" if is_peak(when) else "offpeak"
    fresh = max(tin - tcached, 0)
    return (
        fresh * PRICE[f"input_miss_{peak}"] + tcached * PRICE[f"input_hit_{peak}"]
        + tout * PRICE[f"output_{peak}"]
    ) / 1_000_000


@dataclass
class Ledger:
    """Accumulates token usage and cost across the run."""
    path: Path = WORK / "costs.jsonl"
    usd: float = 0.0
    calls: int = 0
    images: int = 0
    ocr_pages: int = 0
    _lock: any = None

    def __post_init__(self):
        import threading as _t
        self._lock = _t.Lock()

    def record(self, kind: str, tin: int = 0, tout: int = 0, tcached: int = 0,
               pages: int = 0, meta: dict | None = None) -> float:
        with self._lock:
            return self._record_locked(kind, tin, tout, tcached, pages, meta)

    def _record_locked(self, kind: str, tin: int = 0, tout: int = 0, tcached: int = 0,
                       pages: int = 0, meta: dict | None = None) -> float:
        if kind == "ocr":
            cost = pages * OCR_PRICE_PER_1K_PAGES / 1000
            self.ocr_pages += pages
        else:
            cost = token_cost(tin, tout, tcached)
            self.images += 1
        self.usd += cost
        self.calls += 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "kind": kind, "in": tin, "out": tout, "cached": tcached,
                "pages": pages, "usd": round(cost, 6),
                "peak": is_peak(), "at": datetime.now(timezone.utc).isoformat(),
                **(meta or {}),
            }) + "\n")
        return cost

    def summary(self) -> str:
        return (f"calls={self.calls} images={self.images} ocr_pages={self.ocr_pages} "
                f"spent=${self.usd:.4f}")
