"""Cross-check human labels made on an earlier coding pass against the current one.

Ad identities shift when detection is re-run, so ids cannot be trusted across passes.
Geometric overlap can: if the old and new boxes cover the same region of the same page,
they are the same advertisement and the codes are comparable.
"""
from __future__ import annotations

import json
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

WORK = Path(__file__).resolve().parent.parent / "corpus" / "work"
LABELS = WORK / "labels"
FIELDS = ["role", "presence_gender", "apparent_ethnicity", "product_category"]


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _iou(A, B) -> float:
    if not A or not B:
        return 0.0
    x0, y0 = max(A[0], B[0]), max(A[1], B[1])
    x1, y1 = min(A[2], B[2]), min(A[3], B[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    ar = lambda r: max((r[2] - r[0]) * (r[3] - r[1]), 1e-9)
    return inter / (ar(A) + ar(B) - inter)


def _same_area_any_overlap(A, B) -> bool:
    """Nearest-neighbour fallback when the box moved: shares a centre region."""
    ax, ay = (A[0] + A[2]) / 2, (A[1] + A[3]) / 2
    return B[0] <= ax <= B[2] and B[1] <= ay <= B[3]


def _kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    if not n:
        return 0.0
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[k] / n) * (cb[k] / n) for k in set(ca) | set(cb))
    return (pe - 1 and (po - pe) / (1 - pe)) if pe < 1 else 1.0


def match(min_iou: float = 0.45) -> dict:
    old = {(r["file"], r["page"], r["id"]): r for r in _load(WORK / "page_ads_ONEPASS.jsonl")}
    new = _load(WORK / "page_ads.jsonl")
    human = {}
    for r in _load(LABELS / "labels_progress_ONEPASS_archive.jsonl"):
        human[r["id"]] = r                       # last write wins

    by_page: dict[tuple, list[dict]] = {}
    for r in new:
        by_page.setdefault((r["file"], r["page"]), []).append(r)

    pairs, unmatched = [], []
    for (f, page, oid), o in old.items():
        h = human.get(oid)
        if not h or not any(str(h.get(k, "")).strip() for k in FIELDS):
            continue
        best, best_iou = None, 0.0
        for cand in by_page.get((f, page), []):
            s = _iou(o.get("bbox"), cand.get("bbox"))
            if s > best_iou:
                best, best_iou = cand, s
        if best is None or best_iou < min_iou:
            unmatched.append({"old_id": oid, "human": h, "best_iou": round(best_iou, 2),
                              "new_id": best["id"] if best else None})
            continue
        pairs.append({"old_id": oid, "new_id": best["id"], "iou": round(best_iou, 2),
                      "human": h, "one_pass": o, "two_pass": best})

    report: dict = {"n_human_labelled": len(human), "n_matched": len(pairs),
                    "n_unmatched": len(unmatched), "fields": {}}
    for fld in FIELDS:
        hh, mm = [], []
        for p in pairs:
            hv = str(p["human"].get(fld, "")).strip()
            mv = p["two_pass"].get(fld)
            if hv and mv not in (None, ""):
                hh.append(hv); mm.append(str(mv))
        if not hh:
            continue
        agree = sum(1 for x, y in zip(hh, mm) if x == y) / len(hh)
        report["fields"][fld] = {"n": len(hh), "raw_agreement": round(agree, 3),
                                 "cohens_kappa": round(_kappa(hh, mm), 3)}

    # the question that motivated the two-pass split
    saw, now_seen = 0, 0
    fixed, still_blind = [], []
    for p in pairs:
        hg = str(p["human"].get("presence_gender", "")).strip()
        if hg and hg != "none":
            saw += 1
            if p["two_pass"].get("presence_gender") not in (None, "none"):
                now_seen += 1
                fixed.append(p)
            else:
                still_blind.append(p)
    report["people_recall"] = {"human_saw_person": saw, "two_pass_also_saw": now_seen,
                              "still_missing": len(still_blind)}
    return {"report": report, "pairs": pairs, "unmatched": unmatched,
            "fixed": fixed, "still_blind": still_blind}


if __name__ == "__main__":
    out = match()
    print(json.dumps(out["report"], indent=2))
    print("\n=== ads where you saw a person ===")
    for p in out["fixed"]:
        print(f"  FIXED  {p['old_id'][-16:]:18s} iou={p['iou']}  "
              f"you={p['human'].get('presence_gender')}/{p['human'].get('role')}  "
              f"now={p['two_pass'].get('presence_gender')}/{p['two_pass'].get('role')}")
    for p in out["still_blind"]:
        print(f"  MISS   {p['old_id'][-16:]:18s} iou={p['iou']}  "
              f"you={p['human'].get('presence_gender')}/{p['human'].get('role')}  "
              f"now={p['two_pass'].get('presence_gender')}/{p['two_pass'].get('role')}")
    print(f"\nunmatched labelled ads: {out['report']['n_unmatched']}")
    for u in out["unmatched"][:8]:
        print(f"  {u['old_id'][-16:]:18s} iou={u['best_iou']} -> {u['new_id']}")
