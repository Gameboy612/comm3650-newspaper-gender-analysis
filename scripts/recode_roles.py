"""Re-code decorative advertisements under the strict definition.

The original codebook's rule 7 ("anything else → decorative") swept up ads where the
figure is a participant in the advertised activity. This script re-labels only the
creatives previously coded `decorative`, using the narrower definition, and writes
corpus/work/role_recode.json (women) or role_recode_male.json (men).

    python scripts/recode_roles.py --sex female
    python scripts/recode_roles.py --sex male
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pipeline.client import DeepSeek
from pipeline.config import Ledger

PROMPT = """You are re-coding ONE advertisement image. Decide the role of the most prominent {who} figure.

DECORATIVE — she is present for her appearance only: posed for the camera, looking at the
reader, no relationship to what is advertised. Swap her for any other attractive person
and the ad works identically.

PRODUCT_USER — she TAKES PART in the activity, service or place being advertised, even if
she never touches a discrete product. Doing the fitness class, exercising, sitting in the
hot tub for sale, using the internet, running the advertised 5K, attending the advertised
event, being the spa/hotel/college customer.

PROFESSIONAL — the ad presents her as the person PROVIDING the service: job, credentials,
business role (attorney, realtor, broker, doctor, therapist, owner, performer selling her own service).

AUTHORITY — endorses or recommends the product without using it.
DOMESTIC — housework, cooking, cleaning, childcare.
CELEBRITY — named or plainly famous.

If she could plausibly be a customer of the thing advertised, choose PRODUCT_USER.

Return only JSON: {{"id":"<id>","role":"decorative|product_user|professional|authority|domestic|celebrity","why":"<8 words>"}}"""


def creative_key(a: dict):
    return ((a.get("advertiser") or "").strip().lower() or a["id"],
            (a.get("headline") or "").strip().lower()[:40])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sex", choices=["female", "male"], default="female")
    ap.add_argument("--workers", type=int, default=10)
    a = ap.parse_args()

    root = Path(__file__).resolve().parent.parent
    work = root / "corpus" / "work"
    ads = [json.loads(l) for l in (work / "page_ads_v2.jsonl").read_text().splitlines() if l.strip()]

    seen, cre = set(), []
    for ad in ads:
        k = creative_key(ad)
        if k in seen:
            continue
        seen.add(k)
        cre.append(ad)

    if a.sex == "female":
        group = [x for x in cre if x.get("presence_gender") in ("female", "mixed")]
        field, who = "role", "female"
        out_name = "role_recode.json"
    else:
        group = [x for x in cre if x.get("presence_gender") in ("male", "mixed")]
        field, who = "role_male", "male"
        out_name = "role_recode_male.json"

    targets = [x for x in group if (x.get(field) or "") == "decorative"]
    print(f"re-coding {len(targets)} decorative creatives ({who})")

    cli = DeepSeek(ledger=Ledger())
    prompt = PROMPT.format(who=who)

    def one(ad: dict) -> dict:
        crop = root / "corpus" / "work" / ad["crop"]
        try:
            r = cli.chat_json(prompt, image=crop, max_tokens=120)
            g = r.get("data") or {}
            role = (g.get("role") or "?").strip()
            why = g.get("why", "")
        except Exception as e:                      # keep going; record the failure
            role, why = "ERROR", type(e).__name__
        return {"id": ad["id"], "advertiser": ad.get("advertiser"),
                "headline": ad.get("headline"), "category": ad["product_category"],
                "old": "decorative", "new": role, "why": why}

    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        out = list(ex.map(one, targets))

    (work / out_name).write_text(json.dumps(out, indent=2))
    from collections import Counter
    print("new roles:", dict(Counter(r["new"] for r in out)))
    print(f"-> {work / out_name}")


if __name__ == "__main__":
    main()
