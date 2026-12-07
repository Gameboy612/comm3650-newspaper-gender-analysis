"""Thin DeepSeek client: vision chat, JSON-mode chat and the OCR endpoint."""
from __future__ import annotations

import base64
import json
import mimetypes
import time
from pathlib import Path

import requests

from .config import (BASE_URL, CHAT_URL, MODEL, OCR_URL, Ledger, api_key)


class DeepSeek:
    def __init__(self, ledger: Ledger | None = None, timeout: int = 300):
        self.key = api_key()
        self.h = {"Authorization": f"Bearer {self.key}"}
        self.ledger = ledger or Ledger()
        self.timeout = timeout

    # ---------------------------------------------------------------- chat
    def chat(self, text: str, image: Path | str | None = None, *,
             json_mode: bool = False, max_tokens: int = 400,
             detail: str = "original", retries: int = 4) -> dict:
        content: list[dict] = [{"type": "text", "text": text}]
        if image:
            p = Path(image)
            mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
            b64 = base64.b64encode(p.read_bytes()).decode()
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{b64}", "detail": detail},
            })
        body = {
            "model": MODEL,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0,
            "max_tokens": max_tokens,
            "thinking": {"type": "disabled"},
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        last = None
        for attempt in range(retries):
            try:
                r = requests.post(CHAT_URL, headers=self.h, json=body, timeout=self.timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    last = f"HTTP {r.status_code}"
                    time.sleep(2 ** attempt)
                    continue
                r.raise_for_status()
                data = r.json()
                u = data.get("usage", {}) or {}
                cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
                cost = self.ledger.record(
                    "vision" if image else "text",
                    tin=u.get("prompt_tokens", 0), tout=u.get("completion_tokens", 0),
                    tcached=cached, meta={"model": MODEL},
                )
                msg = data["choices"][0]["message"]["content"]
                return {"text": msg, "usd": cost, "usage": u}
            except requests.RequestException as e:
                last = str(e)
                time.sleep(2 ** attempt)
        raise RuntimeError(f"chat failed after {retries} attempts: {last}")

    def chat_json(self, text: str, image=None, *, max_tokens: int = 400,
                  detail: str = "original") -> dict:
        r = self.chat(text, image, json_mode=True, max_tokens=max_tokens, detail=detail)
        raw = r["text"].strip()
        try:
            return {"data": json.loads(raw), "usd": r["usd"], "raw": raw}
        except json.JSONDecodeError:
            # last resort: pull the outermost braces
            i, j = raw.find("{"), raw.rfind("}")
            if i >= 0 and j > i:
                try:
                    return {"data": json.loads(raw[i:j + 1]), "usd": r["usd"], "raw": raw}
                except json.JSONDecodeError:
                    pass
        return {"data": None, "usd": r["usd"], "raw": raw}

    # ---------------------------------------------------------------- ocr
    def ocr(self, pdf: Path | str, purpose: str = "rich_layout_recognition",
            retries: int = 3) -> dict:
        """Whole-document OCR. Returns {"pages": [{"index","text"}, ...], "usd": ...}."""
        p = Path(pdf)
        last = None
        for attempt in range(retries):
            try:
                with p.open("rb") as fh:
                    files = {"file": (p.name, fh, "application/pdf")}
                    data = {"purpose": purpose}
                    r = requests.post(OCR_URL, headers=self.h, files=files,
                                      data=data, timeout=600)
                if r.status_code in (429, 500, 503, 504):
                    last = f"HTTP {r.status_code}"
                    time.sleep(3 * (attempt + 1))
                    continue
                if r.status_code == 413:
                    raise RuntimeError(f"{p.name}: larger than 100 MiB")
                if r.status_code == 402:
                    raise RuntimeError("DeepSeek balance exhausted (402)")
                r.raise_for_status()
                doc = json.loads(r.text.strip() or "{}")
                if "error" in doc:
                    last = doc["error"].get("message", "ocr error")
                    time.sleep(3 * (attempt + 1))
                    continue
                pages = doc.get("pages", [])
                cost = self.ledger.record("ocr", pages=doc.get("page_count", len(pages)),
                                          meta={"file": p.name})
                return {"pages": pages, "usd": cost, "page_count": doc.get("page_count")}
            except requests.RequestException as e:
                last = str(e)
                time.sleep(3 * (attempt + 1))
        raise RuntimeError(f"ocr failed for {p.name}: {last}")
