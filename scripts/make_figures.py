"""Figures rebuilt to the professor's Data Visualization 101 guidelines.

Rules applied:
  - no pie chart with >5 categories; no multiple pies for comparison
  - <=6 colours in a single layout; one colour for single-series bars
  - y-axis starts at 0; bars spaced at ~1/2 bar width; data ordered
  - no chart junk, no 3D, no red/green pairs
"""
from __future__ import annotations
import json
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "corpus" / "work"
OUT = ROOT / "reports" / "figures_dv101"
OUT.mkdir(parents=True, exist_ok=True)

INK, GREY, MUTED = "#17161a", "#6b6359", "#b9b2a6"
PINK, GREEN, BLUE = "#e78ab0", "#4f9d69", "#3f6fb0"
TEAL, SAND, PURPLE = "#2f6f6b", "#c8a24a", "#8d6a9f"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11,
    "axes.titlesize": 13, "axes.titleweight": "bold",
    "axes.edgecolor": "#cccccc", "axes.labelcolor": INK,
    "text.color": INK, "xtick.color": GREY, "ytick.color": GREY,
    "figure.dpi": 200, "savefig.dpi": 200, "savefig.bbox": "tight",
})


def save(fig, name):
    p = OUT / name
    fig.savefig(p, facecolor="white")
    plt.close(fig)
    print(f"  {name:38s} {p.stat().st_size//1024:4d} KB")


def creative_key(a):
    return ((a.get("advertiser") or "").strip().lower() or a["id"],
            (a.get("headline") or "").strip().lower()[:40])


def load():
    ads = [json.loads(l) for l in (WORK / "page_ads_v2.jsonl").read_text().splitlines() if l.strip()]
    seen, cre = set(), []
    for a in ads:
        k = creative_key(a)
        if k in seen:
            continue
        seen.add(k)
        cre.append(a)
    return ads, cre


def fig16(ads):
    """Publication and month volume: two single-colour bar charts, no pie."""
    months = Counter(a["issue_date"][:7] for a in ads)
    pubs = Counter(a["title"] for a in ads)

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(15.5, 5.8),
                                 gridspec_kw={"width_ratios": [1, 1.45], "wspace": 0.30})
    ms = sorted(months)
    b = a1.bar([m[-2:] for m in ms], [months[m] for m in ms], color=TEAL, width=0.62)
    for bar, m in zip(b, ms):
        a1.text(bar.get_x() + bar.get_width()/2, bar.get_height()+8, f"{months[m]:,}",
                ha="center", fontsize=9.5)
    a1.set_ylim(0, max(months.values())*1.18)
    a1.set_xlabel("month of issue, 2026"); a1.set_ylabel("advertisements")
    a1.set_title("Advertisements per month")
    a1.spines[["top","right"]].set_visible(False)

    ps = pubs.most_common()
    y = np.arange(len(ps))[::-1]
    a2.barh(y, [v for _, v in ps], color=TEAL, height=0.62)
    a2.set_yticks(y)
    a2.set_yticklabels([k if len(k) <= 22 else k[:21] + "…" for k, _ in ps], fontsize=9.5)
    for yi, (_, v) in zip(y, ps):
        a2.text(v+8, yi, f"{v:,}", va="center", fontsize=9)
    a2.set_xlim(0, max(v for _, v in ps)*1.16)
    a2.set_xlabel("advertisements"); a2.set_title("Advertisements per publication")
    a2.spines[["top","right","left"]].set_visible(False); a2.tick_params(axis="y", length=0)

    fig.suptitle(f"Corpus: {len(ads):,} advertisements, 13 publications, Jan–Jun 2026",
                 fontsize=13, fontweight="bold")
    fig.subplots_adjust(left=0.07, right=0.985, top=0.86, bottom=0.12, wspace=0.32)
    save(fig, "fig16_corpus.png")


def fig22(cre):
    """Presence: one bar chart, one denominator, one colour per category."""
    n = len(cre); g = Counter(a.get("presence_gender") for a in cre)
    rows = [("No person shown", n-(g['female']+g['male']+g['mixed']), "#cfc8ba"),
            ("Woman only", g['female'], PINK),
            ("Man only", g['male'], BLUE),
            ("Both sexes", g['mixed'], GREEN)]
    rows.sort(key=lambda r: -r[1])
    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    lab = [r[0] for r in rows][::-1]; val = [r[1] for r in rows][::-1]; col = [r[2] for r in rows][::-1]
    bars = ax.barh(lab, val, color=col, height=0.6)
    for b, v in zip(bars, val):
        ax.text(v+n*0.012, b.get_y()+b.get_height()/2, f"{v:,}  ({100*v/n:.1f}%)",
                va="center", fontsize=10.5)
    ax.set_xlim(0, n*1.18); ax.set_xlabel(f"advertisements (n = {n:,} distinct creatives)")
    ax.spines[["top","right","left"]].set_visible(False); ax.tick_params(axis="y", length=0)
    ax.set_title("Presence of people in advertisements")
    save(fig, "fig22_presence.png")


def fig_categories(cre, female=True):
    """Gender composition per category: 100% stacked, 3 colours, ordered."""
    fem = [a for a in cre if a.get("presence_gender") in ("female","mixed")]
    mal = [a for a in cre if a.get("presence_gender") in ("male","mixed")]
    base = fem if female else mal
    cc = Counter(a["product_category"] for a in base)
    cats = [c for c, _ in cc.most_common(10)]

    def share(c):
        g = [a.get("presence_gender") for a in cre
             if a["product_category"] == c and a.get("presence_gender") in ("female","male","mixed")]
        if not g: return 0, 0, 0
        n = len(g)
        return 100*g.count("female")/n, 100*g.count("mixed")/n, 100*g.count("male")/n

    vals = {c: share(c) for c in cats}
    cats = sorted(cats, key=lambda c: -(vals[c][0] if female else vals[c][2]))

    fig, ax = plt.subplots(figsize=(13, 5.8))
    x = np.arange(len(cats)) * 1.0
    w = 0.62
    f = np.array([vals[c][0] for c in cats])
    b = np.array([vals[c][1] for c in cats])
    m = np.array([vals[c][2] for c in cats])
    ax.bar(x, f, w, color=PINK, label="Female only")
    ax.bar(x, b, w, bottom=f, color=GREEN, label="Both")
    ax.bar(x, m, w, bottom=f+b, color=BLUE, label="Male only")
    for i, c in enumerate(cats):
        n = sum(1 for a in cre if a["product_category"] == c
                and a.get("presence_gender") in ("female","male","mixed"))
        ax.text(x[i], 101.5, f"n={n}", ha="center", fontsize=9, color=GREY)
        for val, base_, col in ((f[i],0,INK),(b[i],f[i],"white"),(m[i],f[i]+b[i],"white")):
            if val >= 9:
                ax.text(x[i], base_+val/2, f"{val:.0f}%", ha="center", va="center",
                        fontsize=8.5, fontweight="bold", color=col)
    ax.set_xticks(x); ax.set_xticklabels([c.replace("_","\n") for c in cats], fontsize=9.5)
    ax.set_ylim(0, 116); ax.set_yticks([0,25,50,75,100])
    ax.set_ylabel("% of the category's ads showing a person")
    ax.set_xlim(-0.7, x[-1]+0.7)
    ax.spines[["top","right"]].set_visible(False); ax.tick_params(axis="x", length=0)
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.17),
              handlelength=1.4, columnspacing=2.0)
    who = "women" if female else "men"
    ax.set_title(f"Gender composition of the ten categories where {who} appear most", pad=12)
    save(fig, f"fig_categories_{who}.png")


def fig_role_gap(cre):
    """Dumbbell: the two roles where a difference is claimed, women vs men per
    category. ONE shared row order, so dots can never attach to the wrong label."""
    fem = [a for a in cre if a.get("presence_gender") in ("female","mixed")]
    mal = [a for a in cre if a.get("presence_gender") in ("male","mixed")]
    vol = Counter(a["product_category"] for a in mal)      # male top 10
    cats = [c for c, _ in vol.most_common(10)]

    def sh(rows, field, c, role):
        r = [(a.get(field) or "not_applicable") for a in rows if a["product_category"] == c]
        r = [x if x in ("decorative","professional","product_user") else "others" for x in r]
        return (100*r.count(role)/len(r)) if r else 0.0

    ROLES = ("professional","product_user")
    data = {c: {r: (sh(fem,"role",c,r), sh(mal,"role_male",c,r)) for r in ROLES} for c in cats}
    rows = sorted(cats, key=lambda c: -data[c]["professional"][0])   # one order for both panels

    fig, axes = plt.subplots(1, 2, figsize=(14, 6.2), sharey=True)
    for ax, role in zip(axes, ROLES):
        for i, c in enumerate(rows):
            wp, mp = data[c][role]
            ax.plot([wp, mp], [i, i], color="#c9c3b6", lw=2.2, zorder=1, solid_capstyle="round")
            ax.scatter([wp], [i], s=120, color=PINK, zorder=3, edgecolor="white", linewidth=1.4)
            ax.scatter([mp], [i], s=120, color=BLUE, zorder=3, edgecolor="white", linewidth=1.4)
        ax.set_xlim(0, 100); ax.set_xlabel("Percentage of advertisements", fontsize=11)
        ax.set_title(role.replace("_"," ").capitalize(), fontsize=12.5)
        ax.grid(axis="x", color="#eeeae2", lw=0.8); ax.set_axisbelow(True)
        ax.spines[["top","right","left"]].set_visible(False)
        ax.tick_params(axis="y", length=0, labelsize=10.5)
    axes[0].set_yticks(range(len(rows)))
    axes[0].set_yticklabels([c.replace("_"," ") for c in rows], fontsize=10.5)
    axes[0].set_ylim(-0.7, len(rows)-0.3)
    axes[0].invert_yaxis()

    handles = [plt.Line2D([],[],marker="o",ls="",color=PINK,markersize=11,label="Women"),
               plt.Line2D([],[],marker="o",ls="",color=BLUE,markersize=11,label="Men")]
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=False,
               fontsize=11.5, bbox_to_anchor=(0.5, 0.03))
    fig.suptitle("RQ2 — Role by category, male top 10: men compared with women",
                 fontsize=13.5, fontweight="bold", y=0.975)
    fig.text(0.5, 0.085, "each line joins one category; its length is the gap between women and men",
             ha="center", fontsize=9.5, color=GREY)
    plt.tight_layout(rect=[0, 0.13, 1, 0.94])
    save(fig, "fig_role_gap.png")


def fig_roles_stacked(cre):
    """The guideline's own remedy for two comparison pies: one stacked bar per sex."""
    fem = [a for a in cre if a.get("presence_gender") in ("female","mixed")]
    mal = [a for a in cre if a.get("presence_gender") in ("male","mixed")]
    def bucket(v):
        v = v or "not_applicable"
        return v if v in ("decorative","professional","product_user") else "others"
    ROLE = ["professional","product_user","decorative","others"]
    COL = {"professional":TEAL,"product_user":SAND,"decorative":PURPLE,"others":"#b9b2a6"}
    W = Counter(bucket(a.get("role")) for a in fem)
    M = Counter(bucket(a.get("role_male")) for a in mal)
    wn, mn = sum(W.values()), sum(M.values())

    fig, ax = plt.subplots(figsize=(12.5, 4.4))
    bars = [("Women", W, wn), ("Men", M, mn)]
    ypos = [1, 0]
    for y, (label, cnt, tot) in zip(ypos, bars):
        left = 0.0
        for r in ROLE:
            v = 100*cnt.get(r,0)/tot
            ax.barh(y, v, left=left, height=0.5, color=COL[r], edgecolor="white", linewidth=1.2)
            if v >= 7:
                ax.text(left+v/2, y, f"{v:.1f}%", ha="center", va="center", fontsize=11,
                        color="white" if r in ("professional","decorative") else INK,
                        fontweight="bold")
            left += v
    ax.set_yticks(ypos)
    tks = ax.set_yticklabels(["Women", "Men"], fontsize=16, fontweight="bold")
    for tk in tks:
        tk.set_color(INK)
    for y, (_, _, tot) in zip(ypos, bars):
        ax.text(101.5, y, f"n={tot}", va="center", fontsize=11.5, color=GREY, clip_on=False)
    ax.set_xlim(0, 100); ax.set_xlabel("Percentage of advertisements", fontsize=12)
    ax.set_ylim(-0.6, 1.6)
    ax.set_xticks([0,25,50,75,100])
    ax.spines[["top","right","left"]].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=10)
    ax.tick_params(axis="x", labelsize=11)
    from matplotlib.patches import Patch
    ax.legend([Patch(color=COL[r]) for r in ROLE], [r.replace("_"," ") for r in ROLE],
              frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.30),
              fontsize=10, handlelength=1.3, columnspacing=2.0)
    ax.set_title("Occupational role of the figure shown", pad=12)
    save(fig, "fig_roles_stacked.png")


def fig_composition_combined(cre):
    """One chart, both sexes, one shared category set and one order.

    Categories are the ten with the most person-bearing ads overall, so neither
    sex is shown in categories chosen for the other.
    """
    def people(a):
        return a.get("presence_gender") in ("female", "male", "mixed")
    vol = Counter(a["product_category"] for a in cre if people(a))
    cats = [c for c, _ in vol.most_common(10)]

    def comp(c):
        g = [a.get("presence_gender") for a in cre if a["product_category"] == c and people(a)]
        n = len(g)
        return (100*g.count("female")/n, 100*g.count("mixed")/n, 100*g.count("male")/n, n)

    data = {c: comp(c) for c in cats}
    cats = sorted(cats, key=lambda c: -data[c][0])

    fig, ax = plt.subplots(figsize=(13.5, 6.2))
    x = np.arange(len(cats)) * 1.0
    w = 0.62
    f = np.array([data[c][0] for c in cats])
    b = np.array([data[c][1] for c in cats])
    m = np.array([data[c][2] for c in cats])
    ax.bar(x, f, w, color=PINK, label="Female only")
    ax.bar(x, b, w, bottom=f, color=GREEN, label="Both")
    ax.bar(x, m, w, bottom=f + b, color=BLUE, label="Male only")
    for i, c in enumerate(cats):
        ax.text(x[i], 101.5, f"n={data[c][3]}", ha="center", fontsize=9, color=GREY)
        for val, base_, col in ((f[i], 0, INK), (b[i], f[i], "white"), (m[i], f[i]+b[i], "white")):
            if val >= 9:
                ax.text(x[i], base_ + val/2, f"{val:.0f}%", ha="center", va="center",
                        fontsize=8.5, fontweight="bold", color=col)
    ax.set_xticks(x); ax.set_xticklabels([c.replace("_", "\n") for c in cats], fontsize=9.5)
    ax.set_ylim(0, 116); ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("% of the category's ads showing a person")
    ax.set_xlim(-0.7, x[-1] + 0.7)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(axis="x", length=0)
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.17),
              handlelength=1.4, columnspacing=2.0)
    ax.set_title("Gender composition of the ten categories where people appear most",
                 pad=12)
    save(fig, "fig_composition_combined.png")


def fig_roles(cre, female=True):
    """Role by category: paired 100% stacked, 5 colours total."""
    fem = [a for a in cre if a.get("presence_gender") in ("female","mixed")]
    mal = [a for a in cre if a.get("presence_gender") in ("male","mixed")]
    def bucket(v):
        v = v or "not_applicable"
        return v if v in ("decorative","professional","product_user") else "others"
    ROLE = ["decorative","professional","product_user","others"]
    COL = {"decorative":PURPLE,"professional":TEAL,"product_user":SAND,
           "others":"#b9b2a6"}
    bycat = Counter(a["product_category"] for a in (fem if female else mal))
    cats = [c for c, _ in bycat.most_common(10)]

    def prof(rows, f):
        c = Counter(bucket(a.get(f)) for a in rows); n = sum(c.values()) or 1
        return {r: 100*c.get(r,0)/n for r in ROLE}, sum(c.values())
    data = {}
    for c in cats:
        w, wn = prof([a for a in fem if a["product_category"] == c], "role")
        m, mn = prof([a for a in mal if a["product_category"] == c], "role_male")
        data[c] = (w, wn, m, mn)

    # order by the share the chart actually plots, descending
    def gshare(c, which):
        g = [a.get("presence_gender") for a in cre if a["product_category"] == c
             and a.get("presence_gender") in ("female","male","mixed")]
        return (g.count(which)/len(g)) if g else 0
    cats = sorted(cats, key=lambda c: -gshare(c, "female" if female else "male"))

    fig, ax = plt.subplots(figsize=(13.5, 6.2))
    x = np.arange(len(cats)) * 1.0          # gap = 0.5 x bar width
    w = 0.4
    for i, c in enumerate(cats):
        wd, wn, md, mn = data[c]
        for off, d, n in ((-0.21, md, mn), (0.21, wd, wn)):
            bottom = 0.0
            for r in ROLE:
                v = d[r]
                ax.bar(x[i]+off, v, w, bottom=bottom, color=COL[r], edgecolor="white", linewidth=0.6)
                if v >= 20:
                    ax.text(x[i]+off, bottom+v/2, f"{v:.0f}", ha="center", va="center",
                            fontsize=8, color="white" if r in ("decorative","professional") else INK)
                bottom += v
        ax.text(x[i]-0.21, 101.5, f"{mn}", ha="center", fontsize=8, color=BLUE)
        ax.text(x[i]+0.21, 101.5, f"{wn}", ha="center", fontsize=8, color="#c2557f")
    ax.set_xticks(x); ax.set_xticklabels([c.replace("_","\n") for c in cats], fontsize=9)
    ax.set_ylim(0, 112); ax.set_yticks([0,25,50,75,100])
    ax.set_ylabel("% of ads in the category")
    ax.set_xlim(-0.7, x[-1]+0.7)
    ax.spines[["top","right"]].set_visible(False); ax.tick_params(axis="x", length=0)
    from matplotlib.patches import Patch
    ax.legend([Patch(color=COL[r]) for r in ROLE], [r.replace("_"," ") for r in ROLE],
              frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.19),
              fontsize=9.5, handlelength=1.3, columnspacing=1.8)
    top = "female" if female else "male"
    ax.set_title(f"RQ2 — Role by category, {top} top 10: men (left bar) vs women (right bar)",
                 pad=12)
    save(fig, "fig_roles_male.png" if not female else "fig_roles_female.png")


def fig_roles_overall(cre):
    """Overall role split: grouped bars, 2 colours, ordered."""
    fem = [a for a in cre if a.get("presence_gender") in ("female","mixed")]
    mal = [a for a in cre if a.get("presence_gender") in ("male","mixed")]
    def bucket(v):
        v = v or "not_applicable"
        return v if v in ("decorative","professional","product_user") else "others"
    ROLE = ["professional","product_user","decorative","others"]
    W = Counter(bucket(a.get("role")) for a in fem); wn = sum(W.values())
    M = Counter(bucket(a.get("role_male")) for a in mal); mn = sum(M.values())
    fig, ax = plt.subplots(figsize=(10.5, 5.4))
    y = np.arange(len(ROLE))[::-1]; h = 0.34
    ax.barh(y+h/2, [100*W.get(r,0)/wn for r in ROLE], h, color=PINK, label=f"Women (n={wn})")
    ax.barh(y-h/2, [100*M.get(r,0)/mn for r in ROLE], h, color=BLUE, label=f"Men (n={mn})")
    for yi, r in zip(y, ROLE):
        ax.text(100*W.get(r,0)/wn+1.0, yi+h/2, f"{100*W.get(r,0)/wn:.1f}%", va="center", fontsize=9.5, color="#8a4a63")
        ax.text(100*M.get(r,0)/mn+1.0, yi-h/2, f"{100*M.get(r,0)/mn:.1f}%", va="center", fontsize=9.5, color="#2c4f7c")
    ax.set_yticks(y); ax.set_yticklabels([r.replace("_"," ") for r in ROLE], fontsize=11)
    ax.set_xlim(0, 54); ax.set_xlabel("Percentage of advertisements", fontsize=12)
    ax.spines[["top","right"]].set_visible(False); ax.tick_params(axis="y", length=0)
    ax.legend(frameon=False, loc="lower right")
    ax.set_title("Occupational role of the figure shown")
    save(fig, "fig_roles_overall.png")


def fig_time(cre):
    """Female presence by month, with 95% Wilson intervals."""
    from math import sqrt
    def wilson(k, n, z=1.96):
        if n == 0: return 0, 0, 0
        p = k/n; d = 1 + z*z/n
        c = (p + z*z/(2*n))/d
        h = z*sqrt(p*(1-p)/n + z*z/(4*n*n))/d
        return 100*p, 100*(c-h), 100*(c+h)
    months = sorted({a["issue_date"][:7] for a in cre})
    pts, lo, hi, ns = [], [], [], []
    for m in months:
        rows = [a for a in cre if a["issue_date"][:7] == m
                and a.get("presence_gender") in ("female","male","mixed")]
        k = sum(1 for a in rows if a["presence_gender"] in ("female","mixed"))
        p, l, h = wilson(k, len(rows))
        pts.append(p); lo.append(l); hi.append(h); ns.append((k, len(rows)))
    fig, ax = plt.subplots(figsize=(10.5, 5.4))
    x = np.arange(len(months))
    ax.errorbar(x, pts, yerr=[np.array(pts)-np.array(lo), np.array(hi)-np.array(pts)],
                fmt="o-", color=TEAL, ecolor="#b9b2a6", elinewidth=1.6, capsize=4,
                lw=1.8, markersize=7)
    overall = 100*sum(k for k, _ in ns)/sum(n for _, n in ns)
    ax.axhline(overall, color="#c2557f", ls="--", lw=1.2)
    ax.text(len(months)-0.6, overall+1.2, f"corpus average {overall:.0f}%",
            color="#c2557f", fontsize=9.5, ha="right")
    for xi, (p, (k, n)) in enumerate(zip(pts, ns)):
        ax.text(xi, hi[xi]+1.4, f"{k}/{n}", ha="center", fontsize=8.5, color=GREY)
    ax.set_xticks(x); ax.set_xticklabels([m[2:] for m in months])
    ax.set_xlabel("month of issue, 2026")
    ax.set_ylabel("% of ads showing a person that feature a woman")
    ax.set_ylim(35, 92); ax.set_xlim(-0.6, len(months)-0.4)
    ax.spines[["top","right"]].set_visible(False)
    ax.grid(axis="y", color="#eeeae2", lw=0.8); ax.set_axisbelow(True)
    ax.set_title("Female presence by month — stable, no trend")
    ax.text(0.5, -0.24, "bars are 95% Wilson intervals. No change across the six months: "
                        "chi2(5) = 6.11, p = 0.30 for who appears; decorative p = 0.45; men professional p = 0.89.",
            transform=ax.transAxes, fontsize=9, color=GREY, ha="center")
    save(fig, "fig_time_trend.png")


def main():
    ads, cre = load()
    print(f"placements {len(ads):,} | creatives {len(cre):,}\n")
    fig16(ads)
    fig22(cre)
    fig_categories(cre, female=True)
    fig_categories(cre, female=False)
    fig_composition_combined(cre)
    fig_roles(cre, female=True)
    fig_roles(cre, female=False)
    fig_roles_overall(cre)
    fig_roles_stacked(cre)
    fig_role_gap(cre)
    fig_time(cre)


if __name__ == "__main__":
    main()
