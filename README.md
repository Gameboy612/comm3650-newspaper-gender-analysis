# Gender stereotypes in US newspaper advertising

A reproducible pipeline that codes **4,301 print advertisements** from **77 issues of 13
US publications** for gender depiction, then compares the result against **5,356 Reddit
posts** about advertising.

Course project for **COMM3650 Social Media Analytics** (CUHK).

---

## What the study found

| | |
|---|---|
| Advertisements coded | **4,301 placements → 2,428 distinct creatives** |
| Pages / issues / publications | 1,329 pages, 77 issues, 13 titles (Jan–Jun 2026) |
| Ads showing a person | **15.0 %** (363 of 2,428) |
| Decorative role | women **9.7 %**, men **10.1 %** — statistically identical |
| Professional role | women 34.1 %, men **44.5 %** (Fisher p = 0.026, φ = 0.11) |
| Category × sex association | χ²(9) = 20.7, permutation **p = 0.012**, Cramér's V = 0.27 |
| Reception corpus | 5,356 posts → 620 about advertising → 232 classified |
| Total API cost | **CNY 21.01** for 16,270 requests, 39.7 M tokens |

The headline is that the gendered structure sits in **which product category a woman is
allowed to appear in**, not in how she is posed — and that counting placements rather than
creatives manufactures a role difference that does not exist per creative.

---

## Pipeline

```
archive.org  →  PDFs  →  text/OCR  →  regions  →  rule screen  →  VLM detection
                                                    →  VLM coding  →  page_ads_v2.jsonl
Reddit API   →  posts →  stratified sample      →  LLM text coding →  reddit_coded.jsonl
                                                                  →  comparison
```

| Stage | Command | Output |
|---|---|---|
| 1. Fetch | `make fetch` | `corpus/raw/*.pdf`, `corpus/provenance.csv` |
| 2. Extract | `make extract` | `corpus/work/pages.jsonl` (text or OCR per page) |
| 3. Segment | `make segment` | `corpus/work/regions.jsonl` |
| 4. Screen | `make screen` | `corpus/work/screened.jsonl` |
| 5. Code ads | `make pages` | `corpus/work/page_ads.jsonl` |
| 6. Re-code roles | `python scripts/recode_roles.py --sex female` (and `--sex male`) | `role_recode*.json` → merged into `page_ads_v2.jsonl` |
| 7. Report | `make report` | printed summary |
| 8. Figures | `make figures` | `reports/figures_dv101/*.png` |
| 9. Reception | `make reddit` | `corpus/work/reddit_*.jsonl` |

Stages 1–5 cost money and need a DeepSeek key. **Stages 6–9 and the figures run against
the committed data**, so the analysis is reproducible without an API key.

---

## Repository layout

```
pipeline/            the pipeline package
  config.py          paths, pricing, .env loader, token ledger
  client.py          DeepSeek client: chat, chat_json, OCR, retries
  extract.py         pdftotext, local RapidOCR, API OCR escalation
  segment.py         column-band segmentation into regions
  screen.py          rule-based ad pre-screen
  pagecode.py        page render, ad detection, ad coding, crop extraction
  layout.py          single / spread / stacked page detection
  taxonomy.py        the 51 product categories and their groups
  labels.py          human-labelling export, agreement scoring
  labelapp.py        local web app for hand-labeling
  collect.py         archive.org search, download, provenance
  reddit.py          Reddit OAuth, harvest, stratification, coding
  run.py             CLI entry point

scripts/
  make_figures.py    every figure, rebuilt from page_ads_v2.jsonl
  recode_roles.py    strict re-coding of decorative ads

codebooks/           the prompts sent to the vision model
corpus/              data (see "Data" below)
reports/figures_dv101/   the final figures
docs/                method notes, AI usage, data dictionary
```

---

## Setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
sudo apt install poppler-utils          # pdftotext, pdftoppm

cp .env.example .env                    # add a DeepSeek key and Reddit credentials
make test                               # every module imports
make figures                            # rebuild the figures from committed data
```

---

## Data

**Committed** (small, needed to reproduce the analysis):

| File | Contents |
|---|---|
| `corpus/provenance.csv` | 77 files with URL, SHA-256, retrieval time, page count |
| `corpus/frame.csv` | the sampling frame: publication × month |
| `corpus/work/page_ads_v2.jsonl` | 4,301 ads with roles **after** the strict re-code |
| `corpus/work/pages_coded.jsonl` | per-page log, including dropped boxes |
| `corpus/work/reddit_coded.jsonl` | 5,356 posts with stance and category |
| `corpus/work/costs.jsonl` | every API call with tokens and USD |

**Not committed** (large, regenerable): the 1.4 GB of source PDFs, page renders, ad crops,
and `pages.jsonl`. `make fetch && make extract` rebuilds them from archive.org.

`page_ads.jsonl` holds the original codebook's role codes; `page_ads_v2.jsonl` holds the
re-coded ones and is what every figure reads. The `role_old` / `role_male_old` fields are
kept so the two can be compared.

---

## Method notes

- `docs/METHOD.md` — sampling design, codebook, validation, statistical tests
- `docs/AI_USAGE.md` — how the LLM was used, and the course's AI policy
- `docs/DATA_DICTIONARY.md` — every field in the output files
- `docs/FIGURES.md` — which figure answers which question, and the design rules applied

---

## Licence and provenance

Newspaper scans are public-domain material served by the Internet Archive; the derived
coding is released for academic use. Reddit content is not redistributed — only post IDs,
timestamps and model-assigned labels are stored, with no usernames or author identifiers.
