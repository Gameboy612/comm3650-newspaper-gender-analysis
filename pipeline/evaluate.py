"""Stage 5 - LLM-as-annotator gold labels, train/test split, and agreement metrics."""
from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

ANNOTATE_PROMPT = """You are labelling newspaper page regions for a content-analysis study.

Decide what each region is. Judge by the text only.

ADVERTISING ("AD"): commercial persuasion. Prices, offers, phone numbers, addresses,
opening hours, calls to action ("call today", "visit us"), brand and product names,
retail superlatives. Often short display lines rather than running prose.

EDITORIAL ("editorial"): journalism. Running heads, bylines, datelines, continuous
prose in columns, quotes with attribution, obituaries, "continued from page 1".

Uncertain ("uncertain"): too little text to tell, or a genuine mixture.

Return ONLY JSON: {"labels": [{"id": "<id>", "label": "AD|editorial|uncertain", "why": "<6 words>"}]}

Regions:
"""


def annotate(blocks: list[dict], client, batch: int = 40) -> list[dict]:
    """Ask the LLM to label regions from their text. Costs cents."""
    out: list[dict] = []
    for i in range(0, len(blocks), batch):
        chunk = blocks[i:i + batch]
        lines = []
        for b in chunk:
            snippet = " ".join((b.get("text") or "").split())[:300]
            lines.append(f'- id="{b["id"]}" words={b.get("n_words")} :: {snippet}')
        res = client.chat_json(ANNOTATE_PROMPT + "\n".join(lines), max_tokens=1500)
        data = res.get("data") or {}
        labels = {x["id"]: x.get("label", "uncertain") for x in data.get("labels", [])
                  if isinstance(x, dict) and "id" in x}
        for b in chunk:
            out.append({"id": b["id"], "gold": labels.get(b["id"], "uncertain"),
                        "usd": res.get("usd", 0.0) / max(len(chunk), 1)})
    return out


def split(records: list[dict], test_frac: float = 0.3, seed: int = 13) -> tuple[list, list]:
    """Stratified-by-page split so the same page never sits on both sides."""
    pages = sorted({(r.get("title"), r.get("page")) for r in records})
    rng = random.Random(seed)
    rng.shuffle(pages)
    n_test = max(1, int(len(pages) * test_frac))
    test_pages = set(pages[:n_test])
    train = [r for r in records if (r.get("title"), r.get("page")) not in test_pages]
    test = [r for r in records if (r.get("title"), r.get("page")) in test_pages]
    return train, test


LABELS = ["AD", "editorial", "uncertain"]


def confusion(gold: list[str], pred: list[str]) -> dict:
    cm = {g: Counter() for g in LABELS}
    for gl, pl in zip(gold, pred):
        cm.setdefault(gl, Counter())[pl] += 1
    return {k: dict(v) for k, v in cm.items()}


def metrics(gold: list[str], pred: list[str], positive: str = "AD") -> dict:
    tp = sum(1 for g, p in zip(gold, pred) if g == positive and p == positive)
    fp = sum(1 for g, p in zip(gold, pred) if g != positive and p == positive)
    fn = sum(1 for g, p in zip(gold, pred) if g == positive and p != positive)
    tn = len(gold) - tp - fp - fn
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    acc = (tp + tn) / len(gold) if gold else 0.0
    return {"n": len(gold), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(prec, 3), "recall": round(rec, 3),
            "f1": round(f1, 3), "accuracy": round(acc, 3)}


def write_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
