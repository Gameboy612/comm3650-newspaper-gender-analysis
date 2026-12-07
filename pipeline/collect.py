"""Collector: build a sampling frame, download PDFs, record provenance.

    python -m pipeline.collect frame   --start 2026-01-01 --end 2026-06-30 --frac 0.10
    python -m pipeline.collect fetch   --frame corpus/frame.csv
    python -m pipeline.collect klm     --from 02 --to 06
    python -m pipeline.collect report

Every downloaded file gets a provenance row: source URL, identifier, retrieval
timestamp, SHA-256, byte size, page count and whether a text layer exists.
That is what makes "we scraped it ourselves" auditable rather than a claim.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "corpus" / "raw"
FRAME = ROOT / "corpus" / "frame.csv"
PROVENANCE = ROOT / "corpus" / "provenance.csv"

SEARCH = "https://archive.org/advancedsearch.php"
META = "https://archive.org/metadata/{id}"
DL = "https://archive.org/download/{id}/{file}"

# Sampling frame: US local press held by archive.org. Publisher names as they
# appear in item titles, plus the alternative spellings the index uses.
IA_TITLES = [
    "Niles Star", "Dowagiac News", "Paw Paw Flashes", "Courier-Leader",
    "Union Enterprise", "Allegan County News", "New Buffalo Times",
    "Greenbelt news review", "South Haven Tribune", "South Haven Beacon",
    "Mailmax", "Detroit Metro Times", "Middlebury Campus",
]

KLM_TEMPLATE = "https://irp.cdn-website.com/69126951/files/uploaded/KLM-HHD2026-{mm}.pdf"

PROV_FIELDS = ["file", "title", "issue_date", "source_domain", "source_url",
               "identifier", "retrieved_at", "sha256", "bytes", "pages",
               "text_layer"]


def _get(url: str, **kw) -> requests.Response:
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=kw.pop("timeout", 120), **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            return r
        except requests.RequestException:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"failed: {url}")


def search_title(title: str, start: str, end: str, rows: int = 200) -> list[dict]:
    """Items for one publisher within the date window."""
    q = f'mediatype:texts AND title:("{title}") AND year:2026'
    params = {
        "q": q, "rows": rows, "page": 1, "output": "json",
        "fl[]": ["identifier", "title", "date"],
    }
    r = _get(SEARCH, params=params)
    docs = r.json().get("response", {}).get("docs", [])
    out = []
    for d in docs:
        t = d.get("title", "") or ""
        date = (d.get("date") or "")[:10]
        if not re.match(r"\d{4}-\d{2}-\d{2}", date):
            m = re.search(r"(\d{4})[- .](\d{2})[- .](\d{2})", t)
            if not m:
                continue
            date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        if not (start <= date <= end):
            continue
        out.append({"identifier": d["identifier"], "title": title,
                    "issue_date": date, "source_domain": "archive.org"})
    return out


def build_balanced(start: str, end: str, per_title: int = 6, seed: int = 5,
                   titles: list[str] | None = None) -> list[dict]:
    """Equal allocation: one issue per publication per month, so month effects
    cannot be confounded with publication effects."""
    titles = titles or IA_TITLES
    rng = random.Random(seed)
    picked: list[dict] = []
    for t in titles:
        try:
            got = search_title(t, start, end)
        except RuntimeError as e:
            print(f"  {t}: search failed ({e})"); continue
        by_month: dict[str, list[dict]] = {}
        for it in got:
            by_month.setdefault(it["issue_date"][:7], []).append(it)
        chosen: list[dict] = []
        for m in sorted(by_month):
            chosen.append(rng.choice(by_month[m]))
        if len(chosen) > per_title:
            chosen = rng.sample(chosen, per_title)
        chosen.sort(key=lambda x: x["issue_date"])
        print(f"  {t:26s} {len(got):3d} available -> {len(chosen)} sampled "
              f"({', '.join(c['issue_date'][5:] for c in chosen)})")
        picked.extend(chosen)
    picked.sort(key=lambda x: (x["title"], x["issue_date"]))
    FRAME.parent.mkdir(parents=True, exist_ok=True)
    with FRAME.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["identifier", "title", "issue_date", "source_domain"])
        w.writeheader(); w.writerows(picked)
    print(f"\nbalanced frame: {len(picked)} issues -> {FRAME}")
    return picked


def build_frame(start: str, end: str, frac: float, seed: int = 3,
                titles: list[str] | None = None) -> list[dict]:
    titles = titles or IA_TITLES
    pool: list[dict] = []
    for t in titles:
        try:
            got = search_title(t, start, end)
        except RuntimeError as e:
            print(f"  {t}: search failed ({e})")
            continue
        print(f"  {t:26s} {len(got):3d} issues in window")
        pool.extend(got)

    # one issue per identifier
    seen, uniq = set(), []
    for it in pool:
        if it["identifier"] not in seen:
            seen.add(it["identifier"]); uniq.append(it)
    uniq.sort(key=lambda x: (x["title"], x["issue_date"]))

    if frac < 1.0:
        rng = random.Random(seed)
        n = max(1, round(len(uniq) * frac))
        # sample across titles, not one big shuffle, so no publisher disappears
        by_title: dict[str, list[dict]] = {}
        for it in uniq:
            by_title.setdefault(it["title"], []).append(it)
        picked: list[dict] = []
        for t, items in by_title.items():
            k = max(1, round(len(items) * frac)) if frac * len(items) >= 0.5 else 1
            picked.extend(rng.sample(items, min(k, len(items))))
        picked.sort(key=lambda x: (x["title"], x["issue_date"]))
        uniq = picked[:max(n, len(picked))]

    FRAME.parent.mkdir(parents=True, exist_ok=True)
    with FRAME.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["identifier", "title", "issue_date", "source_domain"])
        w.writeheader(); w.writerows(uniq)
    print(f"\nframe: {len(uniq)} issues -> {FRAME}")
    return uniq


def pdf_file_of(identifier: str) -> str | None:
    r = _get(META.format(id=identifier))
    files = r.json().get("files", [])
    pdfs = [f for f in files if str(f.get("name", "")).lower().endswith(".pdf")]
    if not pdfs:
        return None
    pdfs.sort(key=lambda f: int(f.get("size", 0) or 0), reverse=True)
    return pdfs[0]["name"]


def validate(path: Path) -> dict:
    out = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True).stdout
    pages = 0
    for line in out.splitlines():
        if line.startswith("Pages:"):
            pages = int(line.split(":")[1].strip())
    text_layer = False
    if pages:
        probe = subprocess.run(["pdftotext", "-f", "1", "-l", "3", "-layout",
                                str(path), "-"], capture_output=True, text=True).stdout
        text_layer = len(probe.strip()) > 200
    return {"pages": pages, "text_layer": text_layer}


def _append_prov(row: dict) -> None:
    """Write one provenance row immediately, so a run can be interrupted safely."""
    new = not PROVENANCE.exists()
    PROVENANCE.parent.mkdir(parents=True, exist_ok=True)
    with PROVENANCE.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=PROV_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in PROV_FIELDS})


def _prov_rows() -> list[dict]:
    if not PROVENANCE.exists():
        return []
    return list(csv.DictReader(PROVENANCE.open(encoding="utf-8")))


def _one(it: dict, i: int, total: int) -> dict | None:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{it['title']}_{it['issue_date']}.pdf")
    dest = RAW / safe
    if dest.exists() and dest.stat().st_size > 200_000:
        return None                                   # already have it on disk
    try:
        fname = pdf_file_of(it["identifier"])
        if not fname:
            print(f"  [{i}/{total}] {it['identifier']}: no PDF"); return None
        url = DL.format(id=it["identifier"], file=quote(fname))
        t0 = time.time()
        r = _get(url, timeout=600)
        dest.write_bytes(r.content)
        v = validate(dest)
        if v["pages"] < 2:
            print(f"  [{i}/{total}] {safe}: only {v['pages']} pages, discarded")
            dest.unlink(missing_ok=True); return None
        row = {
            "file": safe, "title": it["title"], "issue_date": it["issue_date"],
            "source_domain": it["source_domain"], "source_url": url,
            "identifier": it["identifier"],
            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sha256": hashlib.sha256(r.content).hexdigest(), "bytes": len(r.content),
            "pages": v["pages"], "text_layer": v["text_layer"],
        }
        _append_prov(row)
        print(f"  [{i}/{total}] {safe}  {v['pages']}p  {len(r.content)/1e6:.1f}MB  "
              f"{len(r.content)/1e6/max(time.time()-t0,0.1):.1f}MB/s", flush=True)
        return row
    except Exception as e:
        print(f"  [{i}/{total}] {it['identifier']}: {type(e).__name__}: {str(e)[:80]}", flush=True)
        return None


def download(items: list[dict], workers: int = 4) -> list[dict]:
    """Parallel fetch: a few archive.org nodes serve 0.4MB/s and stall a serial run."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    RAW.mkdir(parents=True, exist_ok=True)
    rows = _prov_rows()
    have = {r["identifier"] for r in rows if r.get("identifier")}
    todo = [it for it in items if it["identifier"] not in have]
    print(f"  {len(rows)} already recorded, {len(todo)} to fetch, {workers} workers", flush=True)
    if not todo:
        return rows
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_one, it, i, len(todo)): it for i, it in enumerate(todo, 1)}
        for f in as_completed(futs):
            r = f.result()
            if r:
                rows.append(r)
    print(f"\nprovenance: {len(rows)} files -> {PROVENANCE}")
    return rows

    for i, it in enumerate(items, 1):
        if it["identifier"] in have:
            print(f"  [{i}/{len(items)}] have {it['identifier']}")
            continue
        try:
            fname = pdf_file_of(it["identifier"])
            if not fname:
                print(f"  [{i}/{len(items)}] {it['identifier']}: no PDF"); continue
            url = DL.format(id=it["identifier"], file=quote(fname))
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{it['title']}_{it['issue_date']}.pdf")
            dest = RAW / safe
            t0 = time.time()
            r = _get(url, timeout=300)
            dest.write_bytes(r.content)
            sha = hashlib.sha256(r.content).hexdigest()
            v = validate(dest)
            if v["pages"] < 2:
                print(f"  [{i}/{len(items)}] {safe}: only {v['pages']} pages, discarded")
                dest.unlink(missing_ok=True); continue
            rows.append({
                "file": safe, "title": it["title"], "issue_date": it["issue_date"],
                "source_domain": it["source_domain"], "source_url": url,
                "identifier": it["identifier"],
                "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "sha256": sha, "bytes": len(r.content),
                "pages": v["pages"], "text_layer": v["text_layer"],
            })
            print(f"  [{i}/{len(items)}] {safe}  {v['pages']}p  "
                  f"{len(r.content)/1e6:.1f}MB  text={v['text_layer']}  {time.time()-t0:.0f}s")
        except Exception as e:
            print(f"  [{i}/{len(items)}] {it['identifier']}: {type(e).__name__}: {e}")

    PROVENANCE.parent.mkdir(parents=True, exist_ok=True)
    with PROVENANCE.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=PROV_FIELDS)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in PROV_FIELDS})
    print(f"\nprovenance: {len(rows)} files -> {PROVENANCE}")
    return rows


def klm(mfrom: str, mto: str) -> list[dict]:
    RAW.mkdir(parents=True, exist_ok=True)
    rows = _prov_rows()
    have = {r["file"] for r in rows}
    for mm in range(int(mfrom), int(mto) + 1):
        safe = f"HH_2026-{mm:02d}.pdf"
        dest = RAW / safe
        if safe in have and dest.exists():
            print(f"  have {safe}"); continue
        if dest.exists():
            v = validate(dest)
            url = KLM_TEMPLATE.format(mm=f"{mm:02d}")
            _append_prov({"file": safe, "title": "Holland Herald (KLM)",
                          "issue_date": f"2026-{mm:02d}-01", "source_domain": "irp.cdn-website.com",
                          "source_url": url, "identifier": "", "retrieved_at": "recovered",
                          "sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
                          "bytes": dest.stat().st_size, "pages": v["pages"],
                          "text_layer": v["text_layer"]})
            print(f"  {safe}: recovered provenance from disk ({v['pages']}p)")
            continue
        url = KLM_TEMPLATE.format(mm=f"{mm:02d}")
        try:
            r = _get(url, timeout=300)
            if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                print(f"  {safe}: http={r.status_code} not a PDF"); continue
            dest = RAW / safe
            dest.write_bytes(r.content)
            v = validate(dest)
            rows.append({
                "file": safe, "title": "Holland Herald (KLM)", "issue_date": f"2026-{mm:02d}-01",
                "source_domain": "irp.cdn-website.com", "source_url": url,
                "identifier": "", "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "sha256": hashlib.sha256(r.content).hexdigest(), "bytes": len(r.content),
                "pages": v["pages"], "text_layer": v["text_layer"],
            })
            print(f"  {safe}: {v['pages']}p {len(r.content)/1e6:.1f}MB text={v['text_layer']}")
        except Exception as e:
            print(f"  {safe}: {type(e).__name__}: {e}")

    with PROVENANCE.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=PROV_FIELDS)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in PROV_FIELDS})
    return rows


def backfill() -> list[dict]:
    """Record provenance for PDFs already on disk (e.g. downloaded before the ledger existed)."""
    rows = _prov_rows()
    have = {r["file"] for r in rows}
    frame = {}
    if FRAME.exists():
        for it in csv.DictReader(FRAME.open(encoding="utf-8")):
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{it['title']}_{it['issue_date']}.pdf")
            frame[safe] = it
    titles = {}
    tpath = ROOT / "corpus" / "titles.csv"
    if tpath.exists():
        for r in csv.DictReader(tpath.open(encoding="utf-8")):
            titles[r["file"]] = r

    added = 0
    for f in sorted(RAW.glob("*.pdf")):
        if f.name in have:
            continue
        v = validate(f)
        it = frame.get(f.name, {})
        meta = titles.get(f.name, {})
        domain = it.get("source_domain") or meta.get("source_domain") or (
            "irp.cdn-website.com" if f.name.startswith("HH_") else "archive.org")
        ident = it.get("identifier", "")
        url = DL.format(id=ident, file="") if ident else (
            KLM_TEMPLATE.format(mm=f.name.split("-")[1][:2]) if f.name.startswith("HH_") else "")
        row = {
            "file": f.name, "title": it.get("title") or meta.get("title", f.stem),
            "issue_date": it.get("issue_date") or meta.get("issue_date", ""),
            "source_domain": domain, "source_url": url, "identifier": ident,
            "retrieved_at": "earlier-run",
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "bytes": f.stat().st_size, "pages": v["pages"], "text_layer": v["text_layer"],
        }
        _append_prov(row); rows.append(row); added += 1
        print(f"  backfilled {f.name}  {v['pages']}p text={v['text_layer']}")
    print(f"backfill: +{added} rows, {len(rows)} total")
    return rows


def report() -> None:
    if not PROVENANCE.exists():
        print("no provenance yet"); return
    rows = list(csv.DictReader(PROVENANCE.open(encoding="utf-8")))
    by: dict[str, dict] = {}
    for r in rows:
        d = by.setdefault(r["source_domain"], {"files": 0, "pages": 0, "mb": 0.0})
        d["files"] += 1
        d["pages"] += int(r["pages"] or 0)
        d["mb"] += int(r["bytes"] or 0) / 1e6
    print(f"{'source domain':26s} {'files':>6s} {'pages':>7s} {'MB':>8s}")
    for k, v in by.items():
        print(f"{k:26s} {v['files']:6d} {v['pages']:7d} {v['mb']:8.1f}")
    print(f"{'TOTAL':26s} {sum(v['files'] for v in by.values()):6d} "
          f"{sum(v['pages'] for v in by.values()):7d} "
          f"{sum(v['mb'] for v in by.values()):8.1f}")
    tl = sum(1 for r in rows if str(r["text_layer"]).lower() == "true")
    print(f"\nwith a text layer: {tl}/{len(rows)} "
          f"(the rest need OCR at $0 or 6s/page locally)")


def main() -> None:
    ap = argparse.ArgumentParser(prog="pipeline.collect")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("frame"); p.add_argument("--start", default="2026-01-01")
    p.add_argument("--balanced", action="store_true")
    p.add_argument("--per-title", type=int, default=6)
    p.add_argument("--end", default="2026-06-30")
    p.add_argument("--frac", type=float, default=0.10)
    p.add_argument("--seed", type=int, default=3)

    p = sub.add_parser("fetch"); p.add_argument("--frame", default=str(FRAME))

    p = sub.add_parser("klm"); p.add_argument("--from", dest="mfrom", default="02")
    p.add_argument("--to", dest="mto", default="06")

    p = sub.add_parser("backfill")
    sub.add_parser("report")

    a = ap.parse_args()
    if a.cmd == "frame":
        if getattr(a, "balanced", False):
            build_balanced(a.start, a.end, a.per_title, 5)
        else:
            build_frame(a.start, a.end, a.frac, a.seed)
    elif a.cmd == "fetch":
        items = list(csv.DictReader(Path(a.frame).open(encoding="utf-8")))
        download(items)
    elif a.cmd == "klm":
        klm(a.mfrom, a.mto)
    elif a.cmd == "backfill":
        backfill()
    else:
        report()


if __name__ == "__main__":
    main()
