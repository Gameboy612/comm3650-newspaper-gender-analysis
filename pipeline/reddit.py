"""Reddit reception data: how audiences discuss gendered advertising.

Reddit provides no ad archive - feed ads are personalised, so they cannot form a
population. What Reddit does give, with a population frame we define ourselves,
is *discourse about* advertising. That is the reception side: which product
categories audiences single out when they criticise gendered advertising, to be
compared against which categories actually carry female figures in print.

Auth: script app (client_credentials). No user login. Free tier is 100 requests
per minute per client id; this client paces itself and honours the ratelimit
headers.

    python -m pipeline.reddit collect --per-query 100
    python -m pipeline.reddit code
    python -m pipeline.reddit compare
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from .config import ROOT, load_env
from .taxonomy import NAMES as CATEGORIES

WORK = ROOT / "corpus" / "work"
POSTS = WORK / "reddit_posts.jsonl"
CODED = WORK / "reddit_coded.jsonl"

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
API = "https://oauth.reddit.com"

SUBREDDITS = [
    "TwoXChromosomes", "advertising", "marketing", "AskWomen",
    "AskFeminists", "popculturechat", "MensLib",
]

QUERIES = [
    "sexist ad", "sexism in advertising", "objectified women ad",
    "women in ads", "how women are portrayed in ads", "body image advertisement",
    "plus size model campaign", "airbrushed model ad", "male gaze advertising",
    "banned ad", "advertising standards", "tone deaf ad campaign",
    "marketing to women", "pink tax ad", "ad backlash", "billboard ad women",
]


def _creds() -> tuple[str, str, str]:
    env = load_env()
    cid = os.environ.get("REDDIT_CLIENT_ID") or env.get("REDDIT_CLIENT_ID", "")
    sec = os.environ.get("REDDIT_CLIENT_SECRET") or env.get("REDDIT_CLIENT_SECRET", "")
    ua = os.environ.get("REDDIT_USER_AGENT") or env.get(
        "REDDIT_USER_AGENT", "comm3650-research/1.0 (academic content analysis)")
    if not cid or not sec:
        raise SystemExit(
            "REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET not set.\n"
            f"Add them to {ROOT / '.env'}:\n"
            "  REDDIT_CLIENT_ID=...\n  REDDIT_CLIENT_SECRET=...\n"
            "  REDDIT_USER_AGENT=comm3650-research/1.0")
    return cid, sec, ua


class Reddit:
    def __init__(self):
        cid, sec, self.ua = _creds()
        r = requests.post(TOKEN_URL, auth=(cid, sec),
                          data={"grant_type": "client_credentials"},
                          headers={"User-Agent": self.ua}, timeout=30)
        r.raise_for_status()
        self.tok = r.json()["access_token"]
        self.h = {"Authorization": f"bearer {self.tok}", "User-Agent": self.ua}
        self.last = 0.0

    def _pace(self, min_gap: float = 0.7) -> None:
        dt = time.time() - self.last
        if dt < min_gap:
            time.sleep(min_gap - dt)
        self.last = time.time()

    def search(self, q: str, subreddit: str | None = None, limit: int = 100,
               after: str | None = None, sort: str = "relevance",
               window: str = "year") -> dict:
        url = f"{API}/r/{subreddit}/search" if subreddit else f"{API}/search"
        params = {"q": q, "limit": min(limit, 100), "sort": sort, "t": window,
                  "raw_json": 1, "type": "link"}
        if subreddit:
            params["restrict_sr"] = 1
        if after:
            params["after"] = after
        self._pace()
        r = requests.get(url, headers=self.h, params=params, timeout=30)
        if r.status_code == 429:
            wait = int(r.headers.get("retry-after", 5))
            print(f"    rate limited, sleeping {wait}s")
            time.sleep(wait)
            return self.search(q, subreddit, limit, after, sort, window)
        r.raise_for_status()
        return r.json()


def _row(child: dict, q: str, sub: str | None) -> dict:
    d = child.get("data", {})
    return {
        "id": d.get("id"),
        "subreddit": d.get("subreddit"),
        "title": d.get("title", ""),
        "selftext": (d.get("selftext") or "")[:4000],
        "score": d.get("score", 0),
        "num_comments": d.get("num_comments", 0),
        "created_utc": d.get("created_utc"),
        "permalink": d.get("permalink"),
        "is_self": d.get("is_self"),
        "over_18": d.get("over_18"),
        "query": q,
        "sampled_from": sub,
    }


def collect(per_query: int = 100, pages: int = 2, subs: list[str] | None = None,
            queries: list[str] | None = None) -> list[dict]:
    cli = Reddit()
    subs = subs or SUBREDDITS
    queries = queries or QUERIES
    seen: set[str] = set()
    rows: list[dict] = []
    if POSTS.exists():
        for line in POSTS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                seen.add(r["id"]); rows.append(r)
        print(f"  resuming with {len(rows)} posts already stored")
    total = len(subs) * len(queries)
    done = 0
    for sub in subs:
        for q in queries:
            done += 1
            after = None
            got = 0
            for _ in range(pages):
                try:
                    resp = cli.search(q, sub, per_query, after)
                except Exception as e:
                    print(f"  [{done}/{total}] r/{sub} '{q}': {type(e).__name__}")
                    break
                children = resp.get("data", {}).get("children", [])
                for ch in children:
                    row = _row(ch, q, sub)
                    if row["id"] and row["id"] not in seen:
                        seen.add(row["id"]); rows.append(row); got += 1
                after = resp.get("data", {}).get("after")
                if not after or len(children) < 25:
                    break
            print(f"  [{done}/{total}] r/{sub[:18]:18s} '{q[:26]:26s}' +{got:3d} "
                  f"(total {len(rows)})", flush=True)
            if done % 10 == 0:
                _write(POSTS, rows)
    _write(POSTS, rows)
    print(f"\nreddit: {len(rows)} posts -> {POSTS}")
    return rows


def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


CODE_PROMPT = """You are coding Reddit posts for a study of how audiences discuss gender in advertising.

For EACH post below, decide:
  relevant: the post discusses an ADVERTISEMENT - the creative itself, how an ad or
            campaign portrays people, or advertising practice/ethics. A post that asks
            about, reviews, recommends or complains about a PRODUCT is NOT relevant,
            even when it names a brand. Be strict.
  product_category: the product category of the advertising being discussed, from the
            fixed list below. Use "not_applicable" if the post is not about a specific
            category of advertising.
  stance: "critique"   the post criticises how gender is represented
          "defence"    the post defends an ad or argues criticism is overblown
          "neutral"    describes or asks without evaluating
  gender_target: "women" | "men" | "both" | "unclear" - who the discussed advertising targets
  mentions_brand: true if a specific brand or campaign is named

CATEGORIES:
""" + "\n".join(f'- "{c}"' for c in CATEGORIES) + """

Return only JSON:
{"labels":[{"id":"<id>","relevant":true,"product_category":"skincare",
            "stance":"critique","gender_target":"women","mentions_brand":true}]}

POSTS:
"""


SAMPLE = WORK / "reddit_sample.jsonl"


def stratified_sample(per_sub: int = 250, seed: int = 17) -> list[dict]:
    """Stratify on two axes: subreddit (equal allocation) and month (equal spread).

    Each discourse community contributes the same n, so the largest subreddit cannot
    dominate; within a subreddit the quota is spread evenly across the months present,
    so a single viral thread cannot dominate either. Within each cell the draw is
    uniform random rather than relevance-ranked.
    """
    import datetime
    import math
    import random

    def ym(r):
        try:
            return datetime.datetime.fromtimestamp(
                r["created_utc"], datetime.timezone.utc).strftime("%Y-%m")
        except Exception:
            return "?"

    rows = [json.loads(l) for l in POSTS.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not rows:
        raise SystemExit("no harvested posts - run collect first")

    pool: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        pool.setdefault(r["subreddit"], {}).setdefault(ym(r), []).append(r)

    rng = random.Random(seed)
    picked: list[dict] = []
    print(f"{'subreddit':24s} {'frame':>6s} {'months':>7s} {'sampled':>8s} {'per month':>10s}")
    print("-" * 60)
    for sub in sorted(pool):
        months = sorted(pool[sub])
        total_avail = sum(len(v) for v in pool[sub].values())
        quota = per_sub
        per_month = max(1, math.ceil(quota / len(months)))
        chosen: list[dict] = []
        for m in months:
            items = pool[sub][m]
            k = min(per_month, len(items))
            chosen.extend(rng.sample(items, k))
        if len(chosen) > quota:
            chosen = rng.sample(chosen, quota)
        picked.extend(chosen)
        print(f"r/{sub[:22]:22s} {total_avail:6d} {len(months):7d} {len(chosen):8d} {per_month:10d}")
    print("-" * 60)
    print(f"{'TOTAL':24s} {len(rows):6d} {'':7s} {len(picked):8d}")
    _write(SAMPLE, picked)
    print(f"\nstratified sample (subreddit x month) -> {SAMPLE}")
    return picked


def code(batch: int = 25, use_all: bool = False) -> list[dict]:
    from .client import DeepSeek
    from .config import Ledger
    src = POSTS if use_all else (SAMPLE if SAMPLE.exists() else POSTS)
    rows = [json.loads(l) for l in src.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not rows:
        raise SystemExit("no posts - run `python -m pipeline.reddit collect` first")
    out: list[dict] = []
    ledger = Ledger()
    cli = DeepSeek(ledger=ledger)
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        lines = []
        for r in chunk:
            blob = " ".join(f"{r.get('title','')} {r.get('selftext','')}".split())[:600]
            lines.append(f'id="{r["id"]}" r/{r.get("subreddit")} score={r.get("score")} :: {blob}')
        res = cli.chat_json(CODE_PROMPT + "\n".join(lines), max_tokens=2500)
        data = (res.get("data") or {}).get("labels") or []
        got = {x.get("id"): x for x in data if isinstance(x, dict) and "id" in x}
        for r in chunk:
            lab = got.get(r["id"], {})
            out.append({**{k: r[k] for k in ("id", "subreddit", "score", "num_comments", "created_utc", "query")},
                        "relevant": lab.get("relevant"),
                        "product_category": lab.get("product_category"),
                        "stance": lab.get("stance"),
                        "gender_target": lab.get("gender_target"),
                        "mentions_brand": lab.get("mentions_brand")})
        print(f"  coded [{min(i+batch, len(rows))}/{len(rows)}]", flush=True)
        _write(CODED, out)
    print(f"reddit coded: {len(out)} rows  {ledger.summary()}")
    return out


def compare() -> None:
    from collections import Counter
    coded = [json.loads(l) for l in CODED.read_text(encoding="utf-8").splitlines() if l.strip()]
    rel = [r for r in coded if r.get("relevant") is True]
    ads_path = WORK / "page_ads.jsonl"
    if not ads_path.exists():
        alt = ROOT / "corpus" / "work_unbalanced" / "page_ads.jsonl"
        if not alt.exists():
            raise SystemExit("no print corpus found (page_ads.jsonl) - run the coder first")
        ads_path = alt
    ads = [json.loads(l) for l in ads_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    disc = Counter(r["product_category"] for r in rel if r.get("product_category"))
    adcat = Counter(a.get("product_category") for a in ads)
    fem = Counter(a.get("product_category") for a in ads
                  if a.get("presence_gender") in ("female", "mixed"))
    n_d, n_a = sum(disc.values()) or 1, sum(adcat.values()) or 1
    n_f = sum(fem.values()) or 1

    print(f"relevant posts: {len(rel)} of {len(coded)}   print ads: {len(ads)}\n")
    print(f"{'category':24s} {'discussed%':>10s} {'ads%':>7s} {'female ads%':>12s}")
    print("-" * 58)
    for c in sorted(set(disc) | set(adcat), key=lambda x: -(disc.get(x, 0) / n_d)):
        print(f"{str(c):24s} {disc.get(c,0)/n_d*100:9.1f}% {adcat.get(c,0)/n_a*100:6.1f}% "
              f"{fem.get(c,0)/n_f*100:11.1f}%")
    print("\nstance:", dict(Counter(r.get("stance") for r in rel)))
    print("target:", dict(Counter(r.get("gender_target") for r in rel)))


def main() -> None:
    ap = argparse.ArgumentParser(prog="pipeline.reddit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("collect")
    p.add_argument("--per-query", type=int, default=100)
    p.add_argument("--pages", type=int, default=2)
    p = sub.add_parser("sample")
    p.add_argument("--per-sub", type=int, default=250)
    p.add_argument("--seed", type=int, default=17)
    p = sub.add_parser("code")
    p.add_argument("--batch", type=int, default=25)
    p.add_argument("--all", action="store_true", help="code the whole harvest, not the sample")
    sub.add_parser("compare")
    a = ap.parse_args()
    if a.cmd == "collect":
        collect(a.per_query, a.pages)
    elif a.cmd == "sample":
        stratified_sample(a.per_sub, a.seed)
    elif a.cmd == "code":
        code(a.batch, getattr(a, "all", False))
    else:
        compare()


if __name__ == "__main__":
    main()
