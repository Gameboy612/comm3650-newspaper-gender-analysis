# Data dictionary

## `corpus/work/page_ads_v2.jsonl` — one row per advertisement placement

| Field | Type | Meaning |
|---|---|---|
| `id` | str | `{file stem}-p{page}-a{n}` |
| `file` | str | source PDF |
| `title` / `publication` | str | publication name |
| `issue_date` | str | `YYYY-MM-DD` |
| `source_domain` | str | `archive.org` |
| `page` | str | page number (1-based) |
| `bbox` | [x0,y0,x1,y1] | normalised 0–1000, relative to the page |
| `page_type` | str | `ad_page` · `mixed` · `editorial` |
| `presence_gender` | str | `female` · `male` · `mixed` · `none` · `unclear` |
| `n_people` | int | number of visible people |
| `age_band` | str | `child` · `teen` · `young_adult` · `adult` · `senior` · `not_applicable` |
| `apparent_ethnicity` | str | visible appearance only; `unclear` allowed |
| `role` | str | role of the **female** figure: `decorative` · `professional` · `product_user` · `authority` · `domestic` · `celebrity` · `not_applicable` |
| `role_male` | str | role of the **male** figure, same vocabulary |
| `role_old` / `role_male_old` | str | role under the original (looser) codebook, kept for audit |
| `role_rule` | int | which cascade rule matched (1–7) |
| `setting` | str | `studio` · `workplace` · `home` · `outdoor` · `unclear` … |
| `appearance` | str | `uniform` · `revealing` · `casual` … |
| `rewards` | str | `self_pleasure` · `social_approval` · `status` · `efficacy` · `care_for_others` · `unclear` |
| `product_category` | str | one of 51 categories in `pipeline/taxonomy.py` |
| `advertiser` / `brand` / `headline` / `cta` | str | parsed from the ad |
| `confidence` | float | model self-report |
| `crop` | str | path to the cropped image |

## `corpus/work/pages_coded.jsonl` — one row per page processed

| Field | Meaning |
|---|---|
| `file`, `page` | source |
| `page_type` | classification of the whole page |
| `n_ads` | ads kept after cleaning |
| `dropped` | `{bad_bbox, too_small, duplicate}` — what the cleaner removed |
| `usd` | cost of that page's calls |
| `two_pass` | whether the detection→coding path was used |

## `corpus/work/costs.jsonl` — one row per API call

| Field | Meaning |
|---|---|
| `kind` | `vision` or `text` |
| `model` | model id |
| `in` / `out` | tokens |
| `cached` | cached input tokens |
| `usd` | cost at list price |
| `peak` | peak-rate flag |
| `at` | ISO timestamp |

## `corpus/work/reddit_sample.jsonl` — the stratified reception sample

`id`, `subreddit`, `title`, `selftext`, `score`, `num_comments`, `created_utc`,
`permalink`, `query`, `sampled_from`.

## `corpus/work/reddit_coded.jsonl` — one row per coded post

| Field | Meaning |
|---|---|
| `id` | Reddit post id |
| `relevant` | discusses an **advertisement**, not a product |
| `product_category` | same 51-category taxonomy |
| `stance` | `critique` · `neutral` · `defence` |
| `gender_target` | `women` · `men` · `both` · `unclear` |
| `mentions_brand` | bool |

No usernames or author identifiers are stored.

## `corpus/provenance.csv`

`file`, `title`, `issue_date`, `source_domain`, `source_url`, `identifier`,
`retrieved_at`, `sha256`, `bytes`, `pages`, `text_layer`.
