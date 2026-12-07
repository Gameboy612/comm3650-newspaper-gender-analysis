"""Human labelling: export a blind review pack, then score your labels against the model.

Why blind: if the CSV already shows the model's answer you anchor on it, and the
agreement coefficient stops measuring the model.
"""
from __future__ import annotations

import csv
import json
import random
import subprocess
from collections import Counter
from pathlib import Path

from PIL import Image

from .config import CROPS, WORK

LABEL_DIR = WORK / "labels"
CROPS_OUT = LABEL_DIR / "crops"

from .taxonomy import NAMES as _NAMES

FIELDS = ["is_ad", "role", "presence_gender", "apparent_ethnicity", "product_category"]

VALID = {
    "is_ad": ["yes", "no"],
    "presence_gender": ["female", "male", "mixed", "none", "unclear"],
    "apparent_ethnicity": ["east_asian", "south_asian", "southeast_asian", "black",
                           "white", "latino_hispanic", "middle_eastern", "mixed_group",
                           "unclear", "not_applicable"],
    "role": ["decorative", "product_user", "professional", "domestic",
             "celebrity", "authority", "not_applicable"],
    "product_category": _NAMES,
}


def _crop_ad(row: dict, out: Path, dpi: int = 150) -> bool:
    """Cut the ad out of its page render, so the label shows the ad alone."""
    pdf = Path(row["file"])
    from .pagecode import render_page
    page_jpg = render_page(pdf if pdf.is_absolute() else Path("corpus/raw") / row["file"],
                           int(row["page"]), dpi=dpi, scale_to=3200)
    bbox = row.get("bbox") or [0, 0, 1000, 1000]
    img = Image.open(page_jpg).convert("RGB")
    W, H = img.size
    x0 = max(0, int(bbox[0] / 1000 * W)); y0 = max(0, int(bbox[1] / 1000 * H))
    x1 = min(W, int(bbox[2] / 1000 * W)); y1 = min(H, int(bbox[3] / 1000 * H))
    if x1 - x0 < 60 or y1 - y0 < 60:
        x0, y0, x1, y1 = 0, 0, W, H          # fall back to the whole page
    crop = img.crop((x0, y0, x1, y1))
    crop.thumbnail((1000, 1400), Image.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out, "JPEG", quality=85, optimize=True)
    return True


def export(n: int = 100, seed: int = 7, blind: bool = True) -> Path:
    rows = [json.loads(l) for l in (WORK / "page_ads.jsonl").read_text().splitlines() if l.strip()]
    if not rows:
        raise SystemExit("page_ads.jsonl is empty - run `pipeline.run pages` first")

    # stratify: confidence buckets, so you label the hard cases too
    rng = random.Random(seed)
    buckets: dict[str, list[dict]] = {"low": [], "mid": [], "high": []}
    for r in rows:
        c = r.get("confidence")
        c = 0.5 if c is None else float(c)
        buckets["low" if c < 0.6 else "mid" if c < 0.8 else "high"].append(r)
    for b in buckets.values():
        rng.shuffle(b)

    # allocate n across confidence buckets proportionally, then top up from leftovers
    total = sum(len(b) for b in buckets.values()) or 1
    pick: list[dict] = []
    used: set[str] = set()
    for b in buckets.values():
        quota = max(1, round(n * len(b) / total))
        for r in b[:quota]:
            if len(pick) < n and r["id"] not in used:
                pick.append(r); used.add(r["id"])
    if len(pick) < n:
        leftovers = [r for b in buckets.values() for r in b if r["id"] not in used]
        rng.shuffle(leftovers)
        pick.extend(leftovers[:n - len(pick)])
    pick = pick[:n]

    LABEL_DIR.mkdir(parents=True, exist_ok=True)
    CROPS_OUT.mkdir(parents=True, exist_ok=True)

    csv_path = LABEL_DIR / ("labels_blind.csv" if blind else "labels.csv")
    model_side = LABEL_DIR / "model_answers.jsonl"
    header = ["id", "crop", "page", "title"] + FIELDS + ["your_confidence", "notes"]
    if not blind:
        header += ["model_role", "model_gender", "model_category"]

    with csv_path.open("w", newline="", encoding="utf-8") as f, \
         model_side.open("w", encoding="utf-8") as mf:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        for r in pick:
            crop = CROPS_OUT / f"{r['id']}.jpg"
            try:
                _crop_ad(r, crop)
            except Exception:
                continue
            row = {"id": r["id"], "crop": str(crop.relative_to(WORK)),
                   "page": r["page"], "title": r["title"],
                   **{k: "" for k in FIELDS}, "your_confidence": "", "notes": ""}
            if not blind:
                row.update({"model_role": r.get("role"),
                            "model_gender": r.get("presence_gender"),
                            "model_category": r.get("product_category")})
            w.writerow(row)
            rec = {k: r.get(k) for k in ("id", *FIELDS)}
            rec["is_ad"] = "yes"            # every row in the pack is a detected ad
            mf.write(json.dumps(rec) + "\n")
    print(f"exported {len(pick)} ads -> {csv_path}")
    print(f"crops -> {CROPS_OUT}")
    print(f"model answers kept separately -> {model_side}")
    return csv_path


def _kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    if not n:
        return 0.0
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[k] / n) * (cb[k] / n) for k in set(ca) | set(cb))
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def score(csv_path: str | None = None, pack: Path | None = None) -> dict:
    base = Path(pack) if pack else LABEL_DIR
    path = Path(csv_path) if csv_path else base / "labels.csv"
    prog_pre = base / "labels_progress.jsonl"
    if not path.exists() and not prog_pre.exists():
        raise SystemExit(f"no labels found: need {path} or {prog_pre}")
    model = {}
    mp = base / "model_answers.jsonl"
    if mp.exists():
        for line in mp.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                model[r["id"]] = r

    human = {}
    prog = base / "labels_progress.jsonl"           # written by the web app
    if prog.exists():
        for line in prog.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if any(str(r.get(f, "")).strip() for f in FIELDS):
                    human[r["id"]] = r
    if not human and path.exists():                  # fall back to the spreadsheet
        with path.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if any(r.get(f, "").strip() for f in FIELDS):
                    human[r["id"]] = r
    if not human:
        raise SystemExit("no filled rows in the CSV (the 'role' column is empty)")

    blind = {k: v for k, v in human.items() if not v.get("assisted")}
    assisted = {k: v for k, v in human.items() if v.get("assisted")}
    report: dict = {"n_labelled": len(human), "n_blind": len(blind),
                    "n_assisted": len(assisted),
                    "note": ("Kappa is reported on the BLIND rows only. Rows where the AI "
                             "suggestion was shown and accepted cannot measure agreement "
                             "with the model."),
                    "blind": {}, "assisted": {}}
    for cohort_name, cohort in (("blind", blind), ("assisted", assisted)):
      bucket = report[cohort_name]
      for fld in FIELDS:
        h, m = [], []
        for k, r in cohort.items():
            hv = r.get(fld, "").strip()
            mv = (model.get(k) or {}).get(fld)
            if not hv or mv in (None, ""):
                continue
            if fld == "is_ad":
                mv = "yes" if mv is True else "no" if mv is False else str(mv)
            h.append(hv); m.append(str(mv))
        if not h:
            continue
        agree = sum(1 for x, y in zip(h, m) if x == y) / len(h)
        bucket[fld] = {
            "n": len(h),
            "raw_agreement": round(agree, 3),
            "cohens_kappa": round(_kappa(h, m), 3),
            "human_counts": dict(Counter(h)),
            "model_counts": dict(Counter(m)),
        }
        if fld == "role":
            bucket[fld]["confusion"] = {
                hv: dict(Counter(mv for x, mv in zip(h, m) if x == hv))
                for hv in sorted(set(h))
            }
    out = (base / "label_agreement.json") if base != LABEL_DIR else (WORK / "label_agreement.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\n-> {out}")
    return report


# ---------------------------------------------------------------- verification pack
def export_verification(n: int = 100, seed: int = 23,
                       pack: Path | None = None, with_ratio: float = 0.5) -> Path:
    """Build the hand-check pack the deck promises: n ads, stratified by presence.

    A plain random draw would give ~16 ads with a person, far too few to estimate
    role agreement - and role is the claim being verified. So presence is
    oversampled: half the pack has a person, half does not. Sampling weights are
    written alongside so proportions can be reweighted if needed.
    """
    pack = pack or (WORK / "labels_verify100")
    rows = [json.loads(l) for l in (WORK / "page_ads.jsonl").read_text().splitlines() if l.strip()]
    if not rows:
        raise SystemExit("page_ads.jsonl is empty")

    WITH = {"female", "male", "mixed"}
    with_p = [r for r in rows if r.get("presence_gender") in WITH]
    without_p = [r for r in rows if r.get("presence_gender") not in WITH]

    n_with = min(int(round(n * with_ratio)), len(with_p))
    n_without = min(n - n_with, len(without_p))

    rng = random.Random(seed)
    pick = rng.sample(with_p, n_with) + rng.sample(without_p, n_without)
    rng.shuffle(pick)

    crops_dir = pack / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)

    header = ["id", "crop", "page", "title", "stratum"] + FIELDS + ["your_confidence", "notes"]
    made = 0
    with (pack / "labels_blind.csv").open("w", newline="", encoding="utf-8") as f, \
         (pack / "model_answers.jsonl").open("w", encoding="utf-8") as mf:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        for r in pick:
            crop = crops_dir / f"{r['id']}.jpg"
            try:
                _crop_ad(r, crop, dpi=150)
            except Exception as e:
                print(f"  skip {r['id']}: {type(e).__name__}")
                continue
            stratum = "person" if r.get("presence_gender") in WITH else "no_person"
            w.writerow({"id": r["id"], "crop": str(crop.relative_to(WORK)),
                        "page": r.get("page"), "title": r.get("title"),
                        "stratum": stratum,
                        **{k: "" for k in FIELDS}, "your_confidence": "", "notes": ""})
            rec = {k: r.get(k) for k in ("id", *FIELDS)}
            rec["is_ad"] = "yes"            # every row in the pack is a detected ad
            mf.write(json.dumps(rec) + "\n")
            made += 1

    meta = {
        "pack": str(pack), "n_ads_available": len(rows), "n_exported": made, "seed": seed,
        "design": "presence-stratified random sample",
        "strata": {
            "person": {"available": len(with_p), "sampled": n_with,
                       "population_share": round(len(with_p) / len(rows), 4),
                       "sampling_weight": round((len(with_p) / len(rows)) / max(n_with / made, 1e-9), 3)},
            "no_person": {"available": len(without_p), "sampled": n_without,
                          "population_share": round(len(without_p) / len(rows), 4),
                          "sampling_weight": round((len(without_p) / len(rows)) / max(n_without / made, 1e-9), 3)},
        },
        "fields": FIELDS,
    }
    (pack / "design.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"exported {made} ads -> {pack}")
    print(f"  strata: {n_with} with a person, {n_without} without")
    print(f"  blind: model answers are in model_answers.jsonl, not in the CSV")
    return pack


def _cli() -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="pipeline.labels")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export", help="build the 100-ad hand-check pack")
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--seed", type=int, default=23)
    p.add_argument("--pack", default=str(WORK / "labels_verify100"))
    p = sub.add_parser("score", help="agreement between your labels and the model")
    p.add_argument("--pack", default=str(WORK / "labels_verify100"))
    a = ap.parse_args()
    if a.cmd == "export":
        export_verification(a.n, a.seed, Path(a.pack))
    else:
        score(pack=Path(a.pack))


if __name__ == "__main__":
    _cli()
