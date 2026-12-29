import csv
import os
from collections import defaultdict
from datetime import datetime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
import numpy as np

DATA_FILE = os.path.join(os.path.dirname(__file__), "../../pokemon tcg analytics/data/top100_sir_365d.csv")
OUT_RANKING = os.path.join(os.path.dirname(__file__), "../reports/sir_ranking.txt")
OUT_CHART = os.path.join(os.path.dirname(__file__), "../reports/sir_top10_trends.png")

# ── Load & organise data ────────────────────────────────────────────────────

def load():
    with open(DATA_FILE) as f:
        return list(csv.DictReader(f))

def nm_holo_rows(rows):
    return [r for r in rows if r["condition"] == "Near Mint" and r["printing"] == "Holofoil"]

def card_snapshot(rows):
    """Most-recent NM Holofoil price per card."""
    latest = {}
    for r in rows:
        cid = r["card_id"]
        if cid not in latest or r["date"] > latest[cid]["date"]:
            latest[cid] = r
    return sorted(latest.values(), key=lambda r: float(r["current_price"] or 0), reverse=True)

def card_history(rows):
    """Date → price time series per card_id (NM Holofoil only)."""
    hist = defaultdict(dict)
    for r in rows:
        hist[r["card_id"]][r["date"]] = float(r["price"] or 0)
    return hist

# ── Ranking text report ─────────────────────────────────────────────────────

def ranking_report(snapshot):
    lines = []
    lines.append("=" * 72)
    lines.append("  POKEMON TCG — SPECIAL ILLUSTRATION RARE RANKINGS")
    lines.append(f"  As of {datetime.today().strftime('%B %d, %Y')}  |  NM Holofoil  |  Source: JustTCG")
    lines.append("=" * 72)
    lines.append(f"{'#':>3}  {'Card':<42} {'Set':<12} {'Price':>7}  {'7d':>7}  {'30d':>7}  {'90d':>7}")
    lines.append("-" * 72)

    def fmt_chg(val):
        if val in (None, "", "None"):
            return "    N/A"
        v = float(val)
        sign = "+" if v >= 0 else ""
        return f"{sign}{v:.1f}%"

    for i, r in enumerate(snapshot, 1):
        set_abbr = r["set_name"].split(":")[0].strip() if ":" in r["set_name"] else r["set_name"][:12]
        price = float(r["current_price"] or 0)
        lines.append(
            f"{i:>3}. {r['card_name']:<42} {set_abbr:<12} ${price:>6.2f}"
            f"  {fmt_chg(r['price_change_7d'])}"
            f"  {fmt_chg(r['price_change_30d'])}"
            f"  {fmt_chg(r['price_change_90d'])}"
        )

    lines.append("=" * 72)
    lines.append(f"  {len(snapshot)} cards  |  Sets: SV01–SV06  |  355 days of history available")
    lines.append("=" * 72)
    return "\n".join(lines)

# ── Trend charts for top 10 ─────────────────────────────────────────────────

COLORS = [
    "#E63946", "#457B9D", "#2A9D8F", "#E9C46A", "#F4A261",
    "#A8DADC", "#6A4C93", "#1982C4", "#8AC926", "#FF595E",
]

def trend_chart(top10, hist):
    fig, axes = plt.subplots(5, 2, figsize=(18, 22))
    fig.patch.set_facecolor("#0f1117")
    axes = axes.flatten()

    for idx, r in enumerate(top10):
        ax = axes[idx]
        ax.set_facecolor("#1a1d27")

        cid = r["card_id"]
        series = sorted(hist[cid].items())
        if not series:
            ax.text(0.5, 0.5, "No data", ha="center", va="center", color="white")
            continue

        dates = [datetime.strptime(d, "%Y-%m-%d") for d, _ in series]
        prices = [p for _, p in series]

        color = COLORS[idx]
        ax.plot(dates, prices, color=color, linewidth=1.5, zorder=3)
        ax.fill_between(dates, prices, alpha=0.12, color=color, zorder=2)

        # Trend line (linear regression)
        x_num = np.array([(d - dates[0]).days for d in dates], dtype=float)
        if len(x_num) > 1:
            m, b = np.polyfit(x_num, prices, 1)
            trend = m * x_num + b
            ax.plot(dates, trend, color=color, linewidth=1, linestyle="--", alpha=0.5, zorder=3)

        # Annotations: min / max / current
        min_p, max_p = min(prices), max(prices)
        cur_p = prices[-1]
        ax.axhline(cur_p, color=color, linewidth=0.5, linestyle=":", alpha=0.4)

        chg_90 = r.get("price_change_90d", "N/A")
        if chg_90 not in (None, "", "None"):
            chg_str = f"{float(chg_90):+.1f}% (90d)"
        else:
            chg_str = ""

        # Title
        set_abbr = r["set_name"].split(":")[0].strip() if ":" in r["set_name"] else r["set_name"][:8]
        ax.set_title(
            f"#{idx+1}  {r['card_name']}  ·  {set_abbr}",
            color="white", fontsize=10, fontweight="bold", pad=6
        )

        ax.set_xlabel("", color="white")
        ax.tick_params(colors="#aaaaaa", labelsize=7)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:.0f}"))
        for spine in ax.spines.values():
            spine.set_edgecolor("#333344")
        ax.grid(axis="y", color="#333344", linewidth=0.5, zorder=1)

        # Stats box
        stats = (
            f"Now: ${cur_p:.2f}   "
            f"Hi: ${max_p:.2f}   "
            f"Lo: ${min_p:.2f}   "
            f"{chg_str}"
        )
        ax.text(
            0.01, 0.04, stats,
            transform=ax.transAxes,
            color="#cccccc", fontsize=7.5, va="bottom",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#0f1117", alpha=0.7, edgecolor="none")
        )

        plt.setp(ax.xaxis.get_majorticklabels(), rotation=30, ha="right")

    fig.suptitle(
        "TOP 10 SPECIAL ILLUSTRATION RARES — 365-Day Price Trends\n"
        "NM Holofoil  ·  Source: JustTCG  ·  Sets: SV01–SV06",
        color="white", fontsize=13, fontweight="bold", y=0.995
    )
    plt.tight_layout(rect=[0, 0, 1, 0.99])
    plt.savefig(OUT_CHART, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close()

# ── Main ────────────────────────────────────────────────────────────────────

def main():
    rows = load()
    nm = nm_holo_rows(rows)
    snapshot = card_snapshot(nm)
    hist = card_history(nm)

    report = ranking_report(snapshot)
    print(report)
    with open(OUT_RANKING, "w") as f:
        f.write(report)
    print(f"\nRanking saved → sir_ranking.txt")

    top10 = snapshot[:10]
    trend_chart(top10, hist)
    print(f"Trend chart saved → sir_top10_trends.png")

if __name__ == "__main__":
    main()
