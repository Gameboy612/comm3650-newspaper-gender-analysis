# How AI was used

Two distinct uses, and only one of them is a research instrument.

## 1. AI as the coding instrument (the method)

The study's contribution is that a multimodal LLM performs the content analysis.

| Stage | Model | Calls | What it returns |
|---|---|---|---|
| Page-level ad detection | `deepseek-flash` | 3,661 | bounding boxes, page type |
| Ad-level coding | `deepseek-flash` | 9,695 | presence, gender, ethnicity, role, rewards, category, advertiser, headline |
| Reddit post coding | `deepseek-flash` | 134 (batched 30–40 posts) | relevance, category, stance, gender target, brand mention |

- Prompts are versioned in `codebooks/`
- Every call is logged in `corpus/work/costs.jsonl` with input/output tokens and cost
- Total: **16,270 requests, 39,651,390 tokens, CNY 21.01**

## 2. Validation of the instrument

- 100 ads hand-checked, stratified by presence: field agreement 88–95 %, detection false-positive rate 9 %
- Two systematic biases found and reported: ethnicity over-labelled `white`, `decorative` over-applied
- The `decorative` bias led to the strict re-code in `scripts/recode_roles.py`

## 3. AI as a coding assistant

Python in this repository was developed with an AI coding assistant, which the course
outline permits: *"Students may use the following AI tools to generate Python code
(ChatGPT, DeepSeek, Copilot, Cursor, or similar coding assistants) … for all in-class
coding activities and assessments (two projects)."*

## 4. What AI did not do

The course outline also states: *"they are not allowed to use AI tools to generate texts,
reports, or essays other than programming code."*

Accordingly, the written analysis — interpretation, argument, framing, and the wording of
every slide — is the author's own. The AI section above describes the pipeline, not the
write-up.
