# Method

## 1. Sampling frame

The frame is **publication × month**, not a list of pages. For each of the 13 titles, one
issue was taken from each month January–June 2026, giving a balanced design: every
publication contributes six issues, every month contributes 13.

- 13 publications × 6 months = 78, less one (Middlebury Campus's term ends in May) = **77 issues**
- 1,329 pages, 4,301 ad placements

Titles come from four adjacent Michigan counties (Allegan, Van Buren, Berrien, Cass),
plus Detroit Metro Times (alt-weekly), Greenbelt News Review (Maryland) and Middlebury
Campus (Vermont).

**Equal allocation** was used rather than probability-proportional-to-size, because the
publication is the theoretically meaningful stratum — a small weekly and a large weekly
are both one local advertising market. Achieved n per title ranges from 15 ads
(Middlebury) to 567 (Allegan).

## 2. Coding scheme

A 51-category product taxonomy plus four constructs from the course framework:
**Presence** (who appears, how many, apparent ethnicity, age band), **Roles**
(decorative / professional / product user / authority / domestic / celebrity),
**Rewards** (self-pleasure vs pleasing others), and **Demographics**.

The full instruction set is in `codebooks/vlm-ad-codebook.txt`.

### The `decorative` definition, and why it changed

The first codebook used a cascade ending *"anything else → decorative"*, which swept in
advertisements where the figure is a **participant** in the advertised activity — a woman
in the fitness class being sold, a customer in the spa being sold.

The stricter definition used in the final analysis reserves `decorative` for a figure
present **for appearance only**: posed for the camera, no relationship to what is
advertised, swappable for any other attractive person. Participation moves to
`product_user`. `scripts/recode_roles.py` applies this to both sexes, which is essential —
re-coding one sex and not the other would invalidate the comparison.

Effect: decorative fell from 44.2 % to **9.7 %** (women) and 48.6 % to **10.1 %** (men).

## 3. Unit of analysis: placements vs creatives

An **advertisement placement** is one appearance of an ad in one issue. A **distinct
creative** is one advertiser + headline pair. The corpus contains 4,301 placements but
only **2,428 distinct creatives** — 58 % of placements are repeats, and the most repeated
creative appears 23 times.

This matters. Counting placements makes men appear professional 40.5 % of the time;
counting creatives makes it 26.1 %, and men become slightly *more* decorative than women.
Men's professional advertising repeats **2.8×** while men's decorative advertising repeats
**1.3×**, so the placement-based impression is produced by media buying rather than casting.

All hypothesis tests use distinct creatives.

## 4. Vision coding

Two passes per page:

1. **Detection** — page rendered to 2,200 px, model returns bounding boxes and page type (3,661 calls)
2. **Coding** — each box cropped at 3,200 px, model returns the full codebook record (9,695 calls)

A rule-based pre-screen (`screen.py`) labels regions as AD / editorial / uncertain before
the model sees them; uncertain regions are always sent.

## 5. Validation

- **100 advertisements**, drawn at random stratified by presence, reviewed by hand
- Field agreement 88–95 % — **assisted** review, with the model's output visible, so these are upper bounds rather than blind reliability
- Detection false-positive rate **9 %**
- Systematic biases found: ethnicity over-labelled `white` (7 of 10 corrections), and `decorative` over-applied (which motivated the re-code in §2)
- Rule baseline vs model on held-out regions: precision 0.56, recall 0.52, F1 0.56

## 6. Statistical tests

| Question | Test | Result |
|---|---|---|
| Category × sex | χ²(9), 50k permutation (smallest expected cell 2.3) | χ² = 20.7, **p = 0.012**, V = 0.27 |
| Role overall × sex | χ²(3) | χ² = 5.63, p = 0.131 |
| Professional × sex | Fisher exact | **p = 0.026**, φ = 0.11 |
| Product user × sex | Fisher exact | p = 0.149, φ = 0.07 |
| Decorative × sex | Fisher exact | p = 1.00, φ = 0.00 |
| Female presence by month | χ²(5) | p = 0.30 (stable, no trend) |
| Criticism vs depiction | Spearman over 19 categories | ρ = −0.28, p = 0.26 |

**Caveats stated in the deck:** ads cluster within advertiser and publication, so these
p-values are optimistic; deduplication mitigates but does not remove the clustering.
After Bonferroni across the four role tests, professional p = 0.026 → 0.10 and no longer
survives — which is why *role overall* (p = 0.131) is reported as the conservative test.

## 7. Reception corpus

Reddit OAuth2 script app, 7 subreddits (5 audience, 2 industry) × 16 search terms × 2 pages
= 224 requests, 5,356 posts after dedupe. Sampling was stratified on **subreddit × month**.
Full harvest coded; 620 posts judged relevant (11.6 %), 232 audience posts carried a product
category. Details in `pipeline/reddit.py`.

## 8. Known limitations

1. **Single region.** 12 of 13 titles are in four Michigan counties; out-of-state advertising is 35 creatives. Cross-cultural comparison is not possible with this corpus.
2. **Single source domain.** archive.org only.
3. **Clustered ads.** p-values optimistic (see §6).
4. **Reception/corpus mismatch.** The newspaper corpus is 1,161 local advertisers (2.3 % national brands); the Reddit critique names a recognisable brand in 38 % of posts. RQ3 therefore compares different advertising economies, which is why it is inconclusive.
5. **Assisted validation only.** No blind inter-coder reliability was measured.
