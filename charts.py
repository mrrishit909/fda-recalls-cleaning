"""Step 6: charts.   ./venv/bin/python charts.py -> charts/00_parser.png, 01_where.png, 02_lag.png, 03_reasons.png"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from clean import classify_distribution

HERE = Path(__file__).parent
R = HERE / "results"
INK, DIM, GRID, BG = "#f2f2f0", "#8a8a87", "#1d1d1d", "#0b0b0b"
BLUE, ORANGE, GREEN, GRAY = "#3987e5", "#d95926", "#3aa57a", "#5f5f5c"       # categorical order validated (dark surface)
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.edgecolor": "#3a3a3a", "axes.labelcolor": DIM, "xtick.color": DIM, "ytick.color": DIM,
                     "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 1,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "font.family": ["Helvetica Neue", "Arial", "DejaVu Sans"], "font.size": 11, "axes.titlesize": 13,
                     "axes.titlelocation": "left", "axes.titlepad": 12})
TYPES = ["food", "drug", "device"]
# real distribution texts (event IDs) with the parser's live output; the last is a holdout miss
EXAMPLES = ["49085", "66043", "61856", "63720", "49033", "61253", "62608", "96758"]


def save(fig, name):
    fig.tight_layout(); fig.savefig(HERE / "charts" / name, dpi=150); plt.close(fig)


def parser_table():
    d = pd.read_parquet(HERE / "data" / "recalls.parquet")
    ev = d.sort_values("recall_number").groupby("event_id").first()
    fig, ax = plt.subplots(figsize=(9.33, 5.2))
    ax.axis("off")
    ax.text(0, 1.0, "distribution_pattern, as FDA wrote it", color=DIM, fontsize=10, transform=ax.transAxes)
    ax.text(0.6, 1.0, "parsed", color=DIM, fontsize=10, transform=ax.transAxes)
    for i, e in enumerate(EXAMPLES):
        text = ev.loc[e, "distribution"]
        cls, states = classify_distribution(text)
        y = 0.9 - i * 0.115
        ax.text(0, y, text if len(text) <= 58 else text[:56] + "…", color=INK, fontsize=10.5, family="monospace", transform=ax.transAxes)
        ok = e != "96758"
        ax.text(0.6, y, cls, color=BLUE if ok else ORANGE, fontsize=10.5, transform=ax.transAxes)
        ax.text(0.6, y - 0.045, " ".join(sorted(states)) or "(no states)", color=DIM, fontsize=9, transform=ax.transAxes)
        if not ok:
            ax.text(1.0, y, "miss: New England = 6 states", color=ORANGE, fontsize=9, ha="right", transform=ax.transAxes)
    fig.suptitle("Free text in, countable fields out: FDA recall distribution text and what the parser makes of it",
                 x=0.01, ha="left", fontsize=12.5, color=INK)
    save(fig, "00_parser.png")


def main():
    (HERE / "charts").mkdir(exist_ok=True)
    parser_table()

    dc = pd.read_csv(R / "distribution_classes.csv")
    group = {"nationwide": "nationwide", "named states": "named states", "outside the US only": "outside the US only"}
    dc["group"] = dc["distribution_class"].map(group).fillna("unclear")
    share = dc.pivot_table(index="product_type", columns="group", values="events", aggfunc="sum").loc[TYPES[::-1]]
    share = 100 * share.div(share.sum(axis=1), axis=0)
    cols = [("nationwide", BLUE), ("named states", ORANGE), ("outside the US only", GREEN), ("unclear", GRAY)]
    fig, ax = plt.subplots(figsize=(10, 3.3))
    left = pd.Series(0.0, index=share.index)
    for c, col in cols:
        ax.barh(share.index, share[c], left=left, color=col, height=0.6, edgecolor=BG, linewidth=2, label=c)
        for t, v in share[c].items():
            if v >= 6:
                ax.text(left[t] + v / 2, t, f"{v:.0f}%", ha="center", va="center", color=BG if c != "unclear" else INK, fontsize=10, weight="bold")
        left += share[c]
    ax.set_xlim(0, 100); ax.grid(axis="both", visible=False); ax.set_xticks([])
    ax.spines[["left", "bottom"]].set_visible(False); ax.tick_params(axis="y", length=0, labelsize=11, labelcolor=INK)
    ax.legend(ncol=4, loc="lower left", bbox_to_anchor=(0, 1.0), frameon=False, fontsize=10, labelcolor=INK, handlelength=1.2)
    ax.set_title("Where recalled products went, as parsed from FDA's free-text distribution field (share of recall events)", pad=34)
    save(fig, "01_where.png")

    lag = pd.read_csv(R / "lag_by_year.csv")
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.4), sharey=True)
    for ax, t in zip(axes, TYPES):
        s = lag[lag["product_type"] == t]
        ax.plot(s["year"], s["median_days"], color=BLUE, linewidth=2, marker="o", markersize=4)
        for _, r in s.iloc[[0, -1]].iterrows():
            ax.annotate(f"{r['median_days']:g}", (r["year"], r["median_days"]), textcoords="offset points", xytext=(0, 8),
                        ha="center", color=INK, fontsize=9.5)
        ax.set_title(t, fontsize=12); ax.set_xticks([2012, 2018, 2025]); ax.set_ylim(0, 90)
    axes[0].set_ylabel("median days, recall started\nto FDA classification")
    fig.suptitle("How long FDA takes to classify a recall, by year the recall started", x=0.01, ha="left", fontsize=13, color=INK)
    save(fig, "02_lag.png")

    rs = pd.read_csv(R / "reasons.csv")
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.8))
    for ax, t in zip(axes, TYPES):
        s = rs[rs["product_type"] == t]
        total = s["events"].sum()
        top = s[s["reason_class"] != "other"].head(5).iloc[::-1]
        ax.barh(top["reason_class"], top["events"], color=BLUE, height=0.6)
        for i, v in enumerate(top["events"]):
            ax.text(v, i, f" {100 * v / total:.0f}%", va="center", color=INK, fontsize=9.5)
        other = s.loc[s["reason_class"] == "other", "events"].sum()
        ax.set_title(f"{t}  ·  {100 * other / total:.0f}% other", fontsize=12)
        ax.grid(axis="y", visible=False); ax.set_xlim(0, top["events"].max() * 1.35)
        ax.tick_params(axis="y", length=0, labelsize=9.5, labelcolor=INK); ax.set_xlabel("recall events")
    fig.suptitle("Why products were recalled: top 5 rule-based reasons (share of each type's events)", x=0.01, ha="left", fontsize=13, color=INK)
    save(fig, "03_reasons.png")


if __name__ == "__main__":
    main()
