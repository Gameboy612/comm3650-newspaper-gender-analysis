"""Command line entry point for the COMM3650 print-ad coding pipeline.

    python -m pipeline.run extract      # PDFs -> pages (text/words)
    python -m pipeline.run segment      # pages -> regions
    python -m pipeline.run screen       # regions -> rule labels (free)
    python -m pipeline.run annotate     # LLM gold labels (needs key)
    python -m pipeline.run evaluate     # rules vs gold, train/test
    python -m pipeline.run code         # vision coding (needs key)
    python -m pipeline.run cost         # spend so far
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from . import code as coder
from . import evaluate as ev
from . import extract, labels, layout, pagecode, screen, segment
from .config import CROPS, ROOT, WORK, Ledger

RAW = ROOT / "corpus" / "raw"
TITLES = ROOT / "corpus" / "titles.csv"


def load_titles() -> dict[str, dict]:
    if not TITLES.exists():
        return {}
    out = {}
    with TITLES.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["file"]] = row
    return out


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def cmd_extract(args) -> None:
    titles = load_titles()
    existing = _read(WORK / "pages.jsonl")
    have = {r["file"] for r in existing}
    client = None
    if any(not extract.has_text_layer(p) for p in RAW.glob("*.pdf")):
        from .client import DeepSeek          # only construct when actually needed
        try:
            client = DeepSeek()
        except SystemExit:
            print("! scanned PDFs present and no API key: those titles will be skipped")
    rows = list(existing) if getattr(args, "missing", False) else []
    for pdf in sorted(RAW.glob("*.pdf")):
        if getattr(args, "missing", False) and pdf.name in have:
            continue
        meta = titles.get(pdf.name, {})
        try:
            doc = extract.extract_document(pdf, ocr_client=client)
        except RuntimeError as e:
            print(f"  skip {pdf.name}: {e}")
            continue
        for pg in doc["pages"]:
            rows.append({"file": pdf.name, "title": meta.get("title", pdf.stem),
                         "issue_date": meta.get("issue_date", ""),
                         "source_domain": meta.get("source_domain", ""),
                         "page": pg["index"] + 1, "source": doc["source"],
                         "text": pg["text"], "words": pg.get("words", [])})
        print(f"  {pdf.name}: {len(doc['pages'])} pages via {doc['source']}")
    _write(WORK / "pages.jsonl", rows)
    print(f"extract: {len(rows)} pages -> {WORK / 'pages.jsonl'}")


def cmd_segment(args) -> None:
    rows = []
    for r in _read(WORK / "pages.jsonl"):
        regions = segment.segment_page(r.get("words", []))
        for i, reg in enumerate(regions, 1):
            rows.append({**{k: r[k] for k in ("file", "title", "issue_date",
                                              "source_domain", "page")},
                         "block": i, **reg})
    _write(WORK / "regions.jsonl", rows)
    print(f"segment: {len(rows)} regions -> {WORK / 'regions.jsonl'}")


def cmd_screen(args) -> None:
    rows = []
    for r in _read(WORK / "regions.jsonl"):
        s = screen.score(r, r["page"])
        rows.append({**r, **s, "id": f"{Path(r['file']).stem}-p{r['page']}-b{r['block']}"})
    _write(WORK / "screened.jsonl", rows)
    counts = {}
    for r in rows:
        counts[r["label"]] = counts.get(r["label"], 0) + 1
    print(f"screen: {len(rows)} regions {counts} -> {WORK / 'screened.jsonl'}")


def cmd_annotate(args) -> None:
    from .client import DeepSeek
    rows = _read(WORK / "screened.jsonl")
    if args.limit and args.limit < len(rows):
        # stratified random sample across the rule labels, so the annotator is not
        # shown the first N rows (which are all one title and skew the evaluation)
        import random
        rng = random.Random(args.seed)
        buckets: dict[str, list[dict]] = {}
        for r in rows:
            buckets.setdefault(r["label"], []).append(r)
        for b in buckets.values():
            rng.shuffle(b)
        per = max(1, args.limit // max(len(buckets), 1))
        picked: list[dict] = []
        for b in buckets.values():
            picked.extend(b[:per])
        if len(picked) < args.limit:
            rest = [r for b in buckets.values() for r in b[per:]]
            rng.shuffle(rest)
            picked.extend(rest[:args.limit - len(picked)])
        rows = picked[:args.limit]
        print(f"  stratified sample of {len(rows)} from {sum(len(b) for b in buckets.values())} regions")
    blocks = [{"id": r["id"], "text": r["text"], "n_words": r["n_words"]} for r in rows]
    ledger = Ledger()
    client = DeepSeek(ledger=ledger)
    gold = ev.annotate(blocks, client)
    _write(WORK / "gold.jsonl", gold)
    print(f"annotate: {len(gold)} labels  {ledger.summary()}")


def cmd_evaluate(args) -> None:
    rows = {r["id"]: r for r in _read(WORK / "screened.jsonl")}
    gold = {g["id"]: g["gold"] for g in _read(WORK / "gold.jsonl")}
    joint = [rows[i] for i in rows if i in gold]
    if not joint:
        sys.exit("no overlap between screened.jsonl and gold.jsonl - run annotate first")

    # grid-search two thresholds on the TRAIN split only
    train, test = ev.split(joint, test_frac=args.test_frac)
    best = None
    for thr in (2.0, 2.5, 3.0, 3.5, 4.0):
        for ed_thr in (0, 1, 2):
            pred = [("AD" if r["ad_score"] >= thr and r["ed_score"] <= ed_thr
                     else "editorial" if r["ed_score"] >= 2 else "uncertain") for r in train]
            m = ev.metrics([gold[r["id"]] for r in train], pred)
            if best is None or m["f1"] > best[0]["f1"]:
                best = (m, thr, ed_thr)
    m_tr, thr, ed_thr = best

    pred_test = [("AD" if r["ad_score"] >= thr and r["ed_score"] <= ed_thr
                  else "editorial" if r["ed_score"] >= 2 else "uncertain") for r in test]
    m_te = ev.metrics([gold[r["id"]] for r in test], pred_test)

    report = {
        "tuned_on_train": {"thresholds": {"ad_score": thr, "ed_score_max": ed_thr}, **m_tr},
        "held_out_test": m_te,
        "confusion_test": ev.confusion([gold[r["id"]] for r in test], pred_test),
        "n_train": len(train), "n_test": len(test),
    }
    ev.write_report(report, WORK / "evaluation.json")
    print(json.dumps(report, indent=2))
    print(f"\n-> {WORK / 'evaluation.json'}")


def cmd_code(args) -> None:
    from .client import DeepSeek
    rows = _read(WORK / "screened.jsonl")
    done = {r["id"] for r in _read(WORK / "coded.jsonl")}
    todo = [r for r in rows
            if r["label"] in ("AD", "uncertain") and r["id"] not in done]
    if args.limit:
        todo = todo[:args.limit]
    if not todo:
        print("nothing to code")
        return
    ledger = Ledger()
    client = DeepSeek(ledger=ledger)
    CROPS.mkdir(parents=True, exist_ok=True)
    out = _read(WORK / "coded.jsonl")
    for i, r in enumerate(todo, 1):
        crop = CROPS / f"{r['id']}.jpg"
        try:
            coder.crop_region(RAW / r["file"], r["page"], r["bbox"], crop, dpi=args.dpi)
            res = coder.code_crop(client, crop)
        except Exception as e:
            print(f"  [{i}/{len(todo)}] {r['id']}: {e}")
            continue
        if not res["ok"]:
            print(f"  [{i}/{len(todo)}] {r['id']}: unparsable -> {res['raw'][:80]!r}")
            continue
        meta = {k: r[k] for k in ("file", "title", "issue_date", "source_domain",
                                  "page", "block", "bbox", "label", "ad_score")}
        meta["id"] = r["id"]
        out.append(coder.flatten(res["data"], meta))
        print(f"  [{i}/{len(todo)}] {r['id']}  is_ad={res['data'].get('is_ad')} "
              f"role={res['data'].get('role')}  ${res['usd']:.4f}")
        if i % 10 == 0:
            _write(WORK / "coded.jsonl", out)
    _write(WORK / "coded.jsonl", out)
    from collections import Counter
    print(f"code: {len(out)} rows -> {WORK / 'coded.jsonl'}  {ledger.summary()}")


PAGE_ADS = WORK / "page_ads.jsonl"
PAGES_DONE = WORK / "pages_coded.jsonl"


def cmd_pages(args) -> None:
    """Page-level vision coding: one call per page, many ads per page."""
    from .client import DeepSeek
    pages = _read(WORK / "pages.jsonl")
    if getattr(args, "file", None):
        pages = [p for p in pages if args.file in p["file"]]
    done = {(r["file"], r["page"]) for r in _read(PAGES_DONE)}
    todo = [p for p in pages if (p["file"], p["page"]) not in done]
    if args.only_ad_pages:
        hot = {(r["file"], r["page"]) for r in _read(WORK / "screened.jsonl")
               if r["label"] in ("AD", "uncertain")}
        todo = [p for p in todo if (p["file"], p["page"]) in hot]
    if args.limit:
        todo = todo[:args.limit]
    if not todo:
        print("nothing to code")
        return
    if getattr(args, "pair", False):
        return cmd_pages_pair(args)

    ledger = Ledger()
    client = DeepSeek(ledger=ledger)
    ads_out = _read(PAGE_ADS)
    kinds: dict[str, str] = {}
    log_out = _read(PAGES_DONE)
    import threading
    write_lock = threading.Lock()
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def _work(p):
        meta_base = {k: p[k] for k in ("file", "title", "issue_date", "source_domain", "page")}
        pdf = RAW / p["file"]
        if p["file"] not in kinds:
            kinds[p["file"]] = layout.scan_kind(pdf)
            if kinds[p["file"]] != "single":
                print(f"  layout: {p['file']} is '{kinds[p['file']]}' - boxes will be "
                      f"attributed to the correct printed page")
        kind = kinds[p["file"]]
        try:
            jpg = pagecode.render_page(pdf, p["page"], dpi=args.dpi)
            if args.two_pass:
                res = pagecode.detect_ads(client, jpg)
            else:
                res = pagecode.code_page(client, jpg)
        except Exception as e:
            return ("err", f"{p['file']} p{p['page']}: {e}", [], None)
        if not res["ok"]:
            return ("err", f"{p['file']} p{p['page']}: unparsable {res['raw'][:60]!r}", [], None)
        ads = res["ads"]
        usd = res["usd"]
        rows_out = []
        if args.two_pass:
            coded = []
            for j, det in enumerate(ads, 1):
                aid = f"{Path(p['file']).stem}-p{p['page']}-a{j}"
                crop = CROPS / "adcrops" / f"{aid}.jpg"
                try:
                    # crop from a high-resolution page render rather than re-rasterising
                    # at a fixed dpi: archive.org serves 24x31 inch scans where 300 dpi
                    # would mean 7000x9000 px and fail outright.
                    big = pagecode.render_page(pdf, p["page"], scale_to=3200)
                    pagecode.crop_from_image(big, det["bbox"], crop, dpi_scale=1.0)
                    got = pagecode.code_ad(client, crop)
                except Exception as e:
                    print(f"      {aid}: {e}")
                    continue
                if not got["ok"]:
                    continue
                usd += got["usd"]
                label, span, side = layout.classify_box(det["bbox"], kind, p["page"])
                meta = {**meta_base, "ad_no": j, "page_type": res["page_type"],
                        "bbox": det["bbox"], "page": label, "page_span": span,
                        "scan_side": side, "scan_kind": kind,
                        "bbox_page": layout.page_box(det["bbox"], kind, side),
                        "id": aid, "crop": str(crop.relative_to(WORK))}
                coded.append(pagecode.flatten(got["data"], meta))
            rows_out = coded
            ads = coded
        else:
            for j, ad in enumerate(ads, 1):
                meta = {**meta_base, "ad_no": j, "page_type": res["page_type"],
                        "id": f"{Path(p['file']).stem}-p{p['page']}-a{j}"}
                rows_out.append(pagecode.flatten(ad, meta))
        log_row = {**meta_base, "page_type": res["page_type"], "n_ads": len(ads),
                   "dropped": res.get("dropped", {}), "usd": round(usd, 6),
                   "two_pass": bool(args.two_pass)}
        return ("ok", f"{p['file']} p{p['page']:<3} {str(res['page_type']):14s} "
                      f"ads={len(ads)}  ${usd:.5f}", rows_out, log_row)

    done_n = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(_work, p) for p in todo]
        for f in as_completed(futs):
            kind, msg, rows, log_row = f.result()
            done_n += 1
            if kind == "err":
                print(f"  [{done_n}/{len(todo)}] {msg}", flush=True)
            else:
                ads_out.extend(rows); log_out.append(log_row)
                print(f"  [{done_n}/{len(todo)}] {msg}", flush=True)
            if done_n % 25 == 0:
                with write_lock:
                    _write(PAGE_ADS, ads_out); _write(PAGES_DONE, log_out)
    _write(PAGE_ADS, ads_out)
    _write(PAGES_DONE, log_out)
    types = {}
    for r in log_out:
        types[r["page_type"]] = types.get(r["page_type"], 0) + 1
    print(f"pages: {len(log_out)} pages coded, {len(ads_out)} ads extracted {types}")
    print(f"       {ledger.summary()}")


def cmd_export_labels(args) -> None:
    labels.export(n=args.n, seed=args.seed, blind=not args.unblinded)


def cmd_score_labels(args) -> None:
    labels.score(args.csv)


def cmd_pages_pair(args) -> None:
    """Two distinct PDF pages rendered together, so a spread ad is one box."""
    from collections import defaultdict
    from .client import DeepSeek
    pages = _read(WORK / "pages.jsonl")
    if args.file:
        pages = [p for p in pages if args.file in p["file"]]
    done = {(r["file"], r["page"]) for r in _read(PAGES_DONE)}
    todo = [p for p in pages if (p["file"], p["page"]) not in done]

    by_file: dict[str, dict[int, dict]] = defaultdict(dict)
    for p in todo:
        by_file[p["file"]][p["page"]] = p

    units: list[tuple[str, int, int | None]] = []
    for f, pmap in sorted(by_file.items()):
        nums = sorted(pmap)
        seen: set[int] = set()
        for n in nums:
            if n in seen:
                continue
            if n % 2 == 0 and (n + 1) in pmap:      # facing pair: cover is page 1
                units.append((f, n, n + 1)); seen.update((n, n + 1))
            else:
                units.append((f, n, None)); seen.add(n)
    if args.limit:
        units = units[:args.limit]

    ledger = Ledger()
    client = DeepSeek(ledger=ledger)
    ads_out = _read(PAGE_ADS)
    log_out = _read(PAGES_DONE)
    for i, (f, a, b) in enumerate(units, 1):
        pdf = RAW / f
        src = by_file[f][a]
        meta_base = {k: src[k] for k in ("file", "title", "issue_date", "source_domain")}
        try:
            if b is None:
                jpg = pagecode.render_page(pdf, a, dpi=args.dpi)
                kind, mapping, label0 = "single", "half", a
            else:
                jpg = pagecode.join_pair(pdf, a, dpi=args.dpi)
                kind, mapping = "spread", "pair"
            res = pagecode.detect_ads(client, jpg)
        except Exception as e:
            print(f"  [{i}/{len(units)}] {f} p{a}: {e}")
            continue
        if not res["ok"]:
            print(f"  [{i}/{len(units)}] {f} p{a}: unparsable")
            continue
        usd = res["usd"]
        coded = 0
        for j, det in enumerate(res["ads"], 1):
            aid = f"{Path(f).stem}-p{a}" + (f"-{b}" if b else "") + f"-a{j}"
            label, span, side = layout.classify_box(det["bbox"], kind, a, mapping=mapping)
            crop = CROPS / "adcrops" / f"{aid}.jpg"
            try:
                if b is None:
                    coder.crop_region(pdf, a, det["bbox"], crop, dpi=args.crop_dpi)
                else:
                    pagecode.crop_from_image(jpg, det["bbox"], crop,
                                             dpi_scale=args.crop_dpi / args.dpi)
                got = pagecode.code_ad(client, crop)
            except Exception as e:
                print(f"      {aid}: {e}")
                continue
            if not got["ok"]:
                continue
            usd += got["usd"]; coded += 1
            meta = {**meta_base, "ad_no": j, "page_type": res["page_type"],
                    "bbox": det["bbox"], "page": label, "page_span": span,
                    "scan_side": side, "scan_kind": kind,
                    "bbox_page": layout.page_box(det["bbox"], kind, side),
                    "id": aid, "crop": str(crop.relative_to(WORK))}
            ads_out.append(pagecode.flatten(got["data"], meta))
        for pg in ([a] if b is None else [a, b]):
            log_out.append({**meta_base, "page": pg, "page_type": res["page_type"],
                            "n_ads": coded, "usd": round(usd, 6), "paired_with": b})
        print(f"  [{i}/{len(units)}] {f} p{a}{'-'+str(b) if b else ''}  "
              f"{str(res['page_type']):14s} ads={coded}  ${usd:.5f}")
        if i % 10 == 0:
            _write(PAGE_ADS, ads_out); _write(PAGES_DONE, log_out)
    _write(PAGE_ADS, ads_out); _write(PAGES_DONE, log_out)
    print(f"pair mode: {len(units)} units, {len(ads_out)} ads total  {ledger.summary()}")


def cmd_reclassify(args) -> None:
    """Re-assign product_category on existing rows using the current taxonomy (text only)."""
    from collections import Counter
    from .client import DeepSeek
    from .taxonomy import NAMES

    rows = _read(PAGE_ADS)
    if not rows:
        print("no ads to reclassify"); return
    backup = WORK / "page_ads_before_reclassify.jsonl"
    if not backup.exists():
        _write(backup, rows)
        print(f"  backup -> {backup}")

    cats = "\n".join(f'- "{n}"' for n in NAMES)
    head = ("You are assigning printed advertisements to exactly one product category.\n\n"
            f"CATEGORIES (use these exact strings):\n{cats}\n\n"
            "Rules: pick the single closest category; never invent a name; if nothing fits "
            "use \"other\".\n"
            "Return only JSON: {\"assignments\":[{\"id\":\"<id>\",\"category\":\"<category>\"}]}\n\n"
            "ADS:\n")

    ledger = Ledger(); client = DeepSeek(ledger=ledger)
    batch = args.batch
    changed = 0
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        lines = []
        for r in chunk:
            blob = " | ".join(str(r.get(k) or "") for k in ("advertiser", "brand", "headline", "cta"))
            lines.append(f'{r["id"]} :: {blob[:220]}')
        res = client.chat_json(head + "\n".join(lines), max_tokens=2500)
        data = (res.get("data") or {}).get("assignments") or []
        got = {a.get("id"): a.get("category") for a in data if isinstance(a, dict)}
        for r in chunk:
            new = got.get(r["id"])
            if new in NAMES and new != r.get("product_category"):
                r["product_category"] = new; changed += 1
        print(f"  [{min(i+batch, len(rows))}/{len(rows)}] changed so far {changed}", flush=True)

    _write(PAGE_ADS, rows)
    print(f"reclassified: {changed} rows changed, {ledger.summary()}")
    for k, v in Counter(r.get("product_category") for r in rows).most_common():
        print(f"  {str(k):24s} {v}")


def cmd_report(args) -> None:
    """Reference summary of whatever has been coded so far."""
    from collections import Counter, defaultdict
    ads = _read(PAGE_ADS)
    log = _read(PAGES_DONE)
    if not ads:
        print("nothing coded yet"); return

    pages = len(log)
    ads_per_page = len(ads) / pages if pages else 0
    g = Counter(a.get("presence_gender") for a in ads)
    fem = sum(v for k, v in g.items() if k in ("female", "mixed"))
    role = Counter(a.get("role") for a in ads)
    eth = Counter(a.get("apparent_ethnicity") for a in ads)
    cat = Counter(a.get("product_category") for a in ads)

    print(f"pages coded        {pages}")
    print(f"ads found          {len(ads)}   ({ads_per_page:.2f} per page)")
    print(f"gender             " + ", ".join(f"{k}={v}" for k, v in g.most_common()))
    print(f"ads with a woman   {fem}  ({fem/len(ads)*100:.1f} %)")
    print()
    print("role distribution")
    for k, v in role.most_common():
        print(f"  {str(k):18s} {v:5d}  {v/len(ads)*100:5.1f} %")
    if eth:
        print()
        print("apparent ethnicity")
        for k, v in eth.most_common():
            print(f"  {str(k):18s} {v:5d}")
    print()
    print("top categories")
    for k, v in cat.most_common(10):
        print(f"  {str(k):20s} {v:5d}")

    from .pagecode import flatten as _flat  # noqa: F401  (keeps import graph honest)
    CANON = {"Niles_Star": "Niles Daily Star", "Allegan_County_News": "Allegan County News",
             "Courier-Leader": "Courier-Leader", "Dowagiac_News": "Dowagiac News",
             "Greenbelt_news_review": "Greenbelt News Review", "Mailmax": "MailMax",
             "Paw_Paw_Flashes": "Paw Paw Flashes", "South_Haven_Beacon": "South Haven Beacon",
             "South_Haven_Tribune": "South Haven Tribune", "Union_Enterprise": "Union Enterprise",
             "New_Buffalo_Times": "New Buffalo Times", "Detroit_Metro_Times": "Detroit Metro Times",
             "Middlebury_Campus": "The Middlebury Campus", "HH_2026": "Holland Herald (KLM)"}

    def _canon(fname: str) -> str:
        for k, v in CANON.items():
            if fname.startswith(k):
                return v
        return fname

    by_title = defaultdict(lambda: [0, 0])
    for pg in log:
        by_title[_canon(pg.get("file", ""))][0] += 1
    for a in ads:
        by_title[a.get("publication") or _canon(a.get("file", ""))][1] += 1
    print()
    print(f"{'title':32s} {'pages':>6s} {'ads':>5s} {'ads/pg':>7s}")
    for t, (np_, na) in sorted(by_title.items(), key=lambda kv: -kv[1][1]):
        print(f"{t[:31]:32s} {np_:6d} {na:5d} {na/np_ if np_ else 0:7.2f}")

    costs = _read(WORK / "costs.jsonl")
    spent = sum(c.get("usd", 0) for c in costs)
    per_page = spent / pages if pages else 0
    print()
    print(f"spend so far       ${spent:.2f} over {len(costs)} calls")
    print(f"cost per page      ${per_page:.5f}")
    print(f"extrapolated to 1,700 pages: ${per_page * 1700:.2f}")
    print(f"extrapolated to 10,400 pages: ${per_page * 10400:.2f}")


def cmd_enrich(args) -> None:
    """Join provenance into the coded rows: fills title, issue_date, source_domain
    and writes the canonical publication name."""
    import csv as _csv
    rows = _read(PAGE_ADS)
    if not rows:
        print("nothing to enrich"); return
    prov = {}
    if (ROOT / "corpus" / "provenance.csv").exists():
        for r in _csv.DictReader((ROOT / "corpus" / "provenance.csv").open(encoding="utf-8")):
            prov[r["file"]] = r

    # canonical publication names (strip the issue date from file-derived titles)
    CANON = {
        "Niles_Star": "Niles Daily Star", "Allegan_County_News": "Allegan County News",
        "Courier-Leader": "Courier-Leader", "Dowagiac_News": "Dowagiac News",
        "Greenbelt_news_review": "Greenbelt News Review", "Mailmax": "MailMax",
        "Paw_Paw_Flashes": "Paw Paw Flashes", "South_Haven_Beacon": "South Haven Beacon",
        "South_Haven_Tribune": "South Haven Tribune", "Union_Enterprise": "Union Enterprise",
        "New_Buffalo_Times": "New Buffalo Times", "Detroit_Metro_Times": "Detroit Metro Times",
        "Middlebury_Campus": "The Middlebury Campus", "HH_2026": "Holland Herald (KLM)",
    }
    def canon(fname: str) -> str:
        for k, v in CANON.items():
            if fname.startswith(k):
                return v
        return fname

    filled = 0
    for r in rows:
        pv = prov.get(r.get("file", ""))
        if pv:
            if not r.get("issue_date"):
                r["issue_date"] = pv.get("issue_date", ""); filled += 1
            if not r.get("source_domain"):
                r["source_domain"] = pv.get("source_domain", "")
        r["title"] = canon(r.get("file", ""))
        r["publication"] = r["title"]
    _write(PAGE_ADS, rows)
    print(f"enriched {len(rows)} rows ({filled} dates filled)")
    from collections import Counter
    print("  by source:", dict(Counter(r.get("source_domain") for r in rows)))
    print("  by month :", dict(sorted(Counter(r.get("issue_date", "")[:7] for r in rows).items())))


def cmd_cost(args) -> None:
    rows = _read(WORK / "costs.jsonl")
    total = sum(r.get("usd", 0) for r in rows)
    print(f"costs.jsonl: {len(rows)} calls, ${total:.4f} total")
    if rows:
        last = rows[-1]
        print(f"last: {last.get('kind')} in={last.get('in')} out={last.get('out')} "
              f"pages={last.get('pages')} ${last.get('usd')}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="pipeline.run")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("extract", cmd_extract), ("segment", cmd_segment),
                     ("screen", cmd_screen), ("annotate", cmd_annotate),
                     ("evaluate", cmd_evaluate), ("code", cmd_code),
                     ("pages", cmd_pages), ("reclassify", cmd_reclassify),
                     ("report", cmd_report), ("enrich", cmd_enrich),
                     ("export-labels", cmd_export_labels),
                     ("score-labels", cmd_score_labels), ("cost", cmd_cost)):
        p = sub.add_parser(name)
        p.set_defaults(func=fn)
        if name in ("annotate", "code", "pages"):
            p.add_argument("--limit", type=int, default=0)
            p.add_argument("--seed", type=int, default=11)
        if name == "code":
            p.add_argument("--dpi", type=int, default=200)
        if name == "extract":
            p.add_argument("--missing", action="store_true",
                           help="only files not yet in pages.jsonl (appends)")
        if name == "reclassify":
            p.add_argument("--batch", type=int, default=40)
        if name == "export-labels":
            p.add_argument("--n", type=int, default=100)
            p.add_argument("--seed", type=int, default=7)
            p.add_argument("--unblinded", action="store_true",
                           help="include the model's answers in the CSV (not recommended)")
        if name == "score-labels":
            p.add_argument("--csv", default=None)
        if name == "pages":
            p.add_argument("--dpi", type=int, default=150)
            p.add_argument("--only-ad-pages", action="store_true")
            p.add_argument("--two-pass", action="store_true",
                           help="detect ads on the page, then code each crop at high resolution")
            p.add_argument("--crop-dpi", type=int, default=300)
            p.add_argument("--workers", type=int, default=8,
                           help="concurrent pages (DeepSeek allows high concurrency)")
            p.add_argument("--pair", action="store_true",
                           help="render facing PDF pages together so a spread ad is one box")
            p.add_argument("--file", default="", help="only pages from PDFs matching this substring")
        if name == "evaluate":
            p.add_argument("--test-frac", type=float, default=0.3)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
