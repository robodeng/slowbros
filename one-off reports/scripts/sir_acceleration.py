"""
SIR Price Acceleration Report
- Week-over-Week (WoW) changes
- Price velocity (1st derivative): rolling 7d return
- Price acceleration (2nd derivative): change in velocity week-over-week
- Identifies cards whose rate of growth is itself growing (early momentum signal)
"""

import csv
import os
from collections import defaultdict
from datetime import datetime, timedelta
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker

DATA_FILE  = os.path.join(os.path.dirname(__file__), "../../pokemon tcg analytics/data/top100_sir_365d.csv")
OUT_RANK   = os.path.join(os.path.dirname(__file__), "../reports/sir_wow_ranking.txt")
OUT_ACCEL  = os.path.join(os.path.dirname(__file__), "../reports/sir_acceleration.png")
OUT_TOP10  = os.path.join(os.path.dirname(__file__), "../reports/sir_top10_acceleration.png")

TODAY = datetime(2026, 4, 18)

# ── Data loading ────────────────────────────────────────────────────────────

def load_histories():
    """Returns {card_id: {date_str: price, ...}, ...} for NM Holofoil rows."""
    hist  = defaultdict(dict)
    meta  = {}  # card_id -> latest row metadata
    with open(DATA_FILE) as f:
        for r in csv.DictReader(f):
            if r["condition"] != "Near Mint" or r["printing"] != "Holofoil":
                continue
            cid = r["card_id"]
            hist[cid][r["date"]] = float(r["price"] or 0)
            if cid not in meta or r["date"] > meta[cid]["date"]:
                meta[cid] = r
    return hist, meta


def sorted_series(hist_dict):
    """Returns (dates_list, prices_list) sorted ascending."""
    items = sorted(hist_dict.items())
    dates  = [datetime.strptime(d, "%Y-%m-%d") for d, _ in items]
    prices = [p for _, p in items]
    return dates, prices


# ── Core metrics ─────────────────────────────────────────────────────────────

def price_on(hist, target: datetime):
    """Closest price at or before target date."""
    target_str = target.strftime("%Y-%m-%d")
    candidates = [(d, p) for d, p in hist.items() if d <= target_str]
    if not candidates:
        return None
    return max(candidates, key=lambda x: x[0])[1]


def wow_pct(hist):
    """(this_week_price - last_week_price) / last_week_price * 100."""
    now  = price_on(hist, TODAY)
    prev = price_on(hist, TODAY - timedelta(days=7))
    if now is None or prev is None or prev == 0:
        return None
    return (now - prev) / prev * 100


def rolling_velocity(dates, prices, window=7):
    """
    1st derivative: for each day t, velocity = (price[t] - price[t-window]) / price[t-window].
    Returns parallel (dates_v, velocities) lists.
    """
    date_map = {d: p for d, p in zip(dates, prices)}
    vdates, vels = [], []
    for i, (d, p) in enumerate(zip(dates, prices)):
        lookback = d - timedelta(days=window)
        # find closest price at/before lookback
        candidates = [(d2, p2) for d2, p2 in zip(dates[:i], prices[:i]) if d2 <= lookback]
        if not candidates:
            continue
        _, p_prev = max(candidates, key=lambda x: x[0])
        if p_prev == 0:
            continue
        vdates.append(d)
        vels.append((p - p_prev) / p_prev * 100)
    return vdates, vels


def acceleration_score(vdates, vels, lookback_weeks=4):
    """
    2nd derivative: average weekly change in velocity over the last N weeks.
    Positive = velocity is increasing (price growth is speeding up).
    Returns a single float score (% per week per week).
    """
    if len(vels) < 2:
        return 0.0
    cutoff = TODAY - timedelta(weeks=lookback_weeks)
    recent = [(d, v) for d, v in zip(vdates, vels) if d >= cutoff]
    if len(recent) < 2:
        return 0.0
    # week-spaced samples of velocity
    week_vels = {}
    for d, v in recent:
        week_num = (d - cutoff).days // 7
        week_vels[week_num] = v  # last value wins per bucket
    sorted_wv = [week_vels[k] for k in sorted(week_vels)]
    if len(sorted_wv) < 2:
        return 0.0
    # average change in velocity between consecutive week buckets
    diffs = [sorted_wv[i+1] - sorted_wv[i] for i in range(len(sorted_wv)-1)]
    return float(np.mean(diffs))


def compute_all_metrics(hist, meta):
    results = []
    for cid, h in hist.items():
        if cid not in meta:
            continue
        m = meta[cid]
        dates, prices = sorted_series(h)
        if len(prices) < 14:
            continue

        vdates, vels = rolling_velocity(dates, prices, window=7)
        accel = acceleration_score(vdates, vels, lookback_weeks=4)
        w = wow_pct(h)
        current = float(m["current_price"] or 0)

        results.append({
            "card_id":    cid,
            "card_name":  m["card_name"],
            "set_name":   m["set_name"],
            "current":    current,
            "wow":        w,
            "wow_2w":     _wow_n(h, 14),
            "wow_3w":     _wow_n(h, 21),
            "accel":      accel,
            "dates":      dates,
            "prices":     prices,
            "vdates":     vdates,
            "vels":       vels,
        })
    return results


def _wow_n(hist, days):
    now  = price_on(hist, TODAY)
    prev = price_on(hist, TODAY - timedelta(days=days))
    if now is None or prev is None or prev == 0:
        return None
    return (now - prev) / prev * 100


# ── Text ranking ─────────────────────────────────────────────────────────────

def ranking_report(results):
    ranked = sorted(results, key=lambda x: x["current"], reverse=True)

    def fc(v, suffix="%"):
        if v is None:
            return "   N/A"
        s = "+" if v >= 0 else ""
        return f"{s}{v:.1f}{suffix}"

    lines = []
    lines.append("=" * 84)
    lines.append("  POKEMON TCG — SIR RANKINGS WITH WEEK-OVER-WEEK CHANGES")
    lines.append(f"  As of {TODAY.strftime('%B %d, %Y')}  |  NM Holofoil  |  Source: JustTCG")
    lines.append("=" * 84)
    lines.append(f"{'#':>3}  {'Card':<42} {'Set':<8} {'Price':>7}  {'WoW':>7}  {'2W':>7}  {'3W':>7}  {'Accel':>8}")
    lines.append(f"{'':>3}  {'':42} {'':8} {'':7}  {'(1wk)':>7}  {'(2wk)':>7}  {'(3wk)':>7}  {'(4w avg)':>8}")
    lines.append("-" * 84)

    for i, r in enumerate(ranked, 1):
        s = r["set_name"].split(":")[0].strip()[:8]
        accel_str = f"{r['accel']:+.2f}" if r["accel"] is not None else "   N/A"
        lines.append(
            f"{i:>3}. {r['card_name']:<42} {s:<8} ${r['current']:>6.2f}"
            f"  {fc(r['wow']):>7}  {fc(r['wow_2w']):>7}  {fc(r['wow_3w']):>7}  {accel_str:>8}"
        )

    lines.append("=" * 84)
    lines.append("  Accel = avg weekly change in 7d-velocity (positive = growth speeding up)")
    lines.append("=" * 84)

    # Acceleration leaderboard
    lines.append("")
    lines.append("  ★ ACCELERATION LEADERBOARD — Cards gaining momentum fastest (top 15)")
    lines.append("-" * 84)
    accel_ranked = sorted(results, key=lambda x: x["accel"], reverse=True)[:15]
    for i, r in enumerate(accel_ranked, 1):
        s = r["set_name"].split(":")[0].strip()[:8]
        lines.append(
            f"  {i:>2}. {r['card_name']:<42} {s:<8} ${r['current']:>6.2f}"
            f"  WoW: {fc(r['wow']):>7}  Accel: {r['accel']:+.2f}"
        )

    lines.append("")
    lines.append("  ▼ DECELERATION WATCH — Growth slowing or reversing (bottom 10)")
    lines.append("-" * 84)
    decel_ranked = sorted(results, key=lambda x: x["accel"])[:10]
    for i, r in enumerate(decel_ranked, 1):
        s = r["set_name"].split(":")[0].strip()[:8]
        lines.append(
            f"  {i:>2}. {r['card_name']:<42} {s:<8} ${r['current']:>6.2f}"
            f"  WoW: {fc(r['wow']):>7}  Accel: {r['accel']:+.2f}"
        )

    return "\n".join(lines), ranked


# ── Charts ───────────────────────────────────────────────────────────────────

COLORS = [
    "#E63946","#457B9D","#2A9D8F","#E9C46A","#F4A261",
    "#A8DADC","#6A4C93","#1982C4","#8AC926","#FF595E",
]

def accel_bubble_chart(results):
    """Scatter: x=WoW%, y=acceleration, size=price, color=set."""
    fig, ax = plt.subplots(figsize=(14, 9))
    fig.patch.set_facecolor("#0f1117")
    ax.set_facecolor("#1a1d27")

    set_colors = {}
    palette = COLORS
    ci = 0
    for r in results:
        s = r["set_name"].split(":")[0].strip()
        if s not in set_colors:
            set_colors[s] = palette[ci % len(palette)]
            ci += 1

    for r in results:
        if r["wow"] is None:
            continue
        s  = r["set_name"].split(":")[0].strip()
        c  = set_colors[s]
        sz = max(30, min(r["current"] * 2.5, 800))
        ax.scatter(r["wow"], r["accel"], s=sz, color=c, alpha=0.75, edgecolors="white", linewidth=0.4, zorder=3)

        # Label notable cards
        if abs(r["accel"]) > 0.8 or r["current"] > 60 or abs(r["wow"] or 0) > 8:
            short = r["card_name"].split(" - ")[0]
            ax.annotate(
                short, (r["wow"], r["accel"]),
                fontsize=7, color="white",
                xytext=(5, 3), textcoords="offset points"
            )

    # Quadrant lines
    ax.axhline(0, color="#555566", linewidth=0.8, linestyle="--")
    ax.axvline(0, color="#555566", linewidth=0.8, linestyle="--")

    # Quadrant labels
    xlim = ax.get_xlim(); ylim = ax.get_ylim()
    kw = dict(fontsize=8, alpha=0.35, color="white", fontweight="bold")
    ax.text(xlim[1]*0.6, ylim[1]*0.85, "↗ BREAKOUT\n(rising fast, accelerating)", ha="center", **kw)
    ax.text(xlim[0]*0.6, ylim[1]*0.85, "↑ BUILDING\n(slow now, accelerating)", ha="center", **kw)
    ax.text(xlim[1]*0.6, ylim[0]*0.85, "→ FADING\n(rising but slowing)", ha="center", **kw)
    ax.text(xlim[0]*0.6, ylim[0]*0.85, "↓ STALLING\n(declining, decelerating)", ha="center", **kw)

    # Legend for sets
    for s, c in set_colors.items():
        ax.scatter([], [], color=c, s=60, label=s, alpha=0.85)
    ax.legend(loc="lower right", fontsize=8, framealpha=0.3, labelcolor="white",
              facecolor="#0f1117", edgecolor="#333344")

    ax.set_xlabel("Week-over-Week Price Change (%)", color="#aaaaaa", fontsize=10)
    ax.set_ylabel("Price Acceleration (Δvelocity / week)", color="#aaaaaa", fontsize=10)
    ax.tick_params(colors="#aaaaaa")
    for spine in ax.spines.values():
        spine.set_edgecolor("#333344")
    ax.grid(color="#333344", linewidth=0.4, zorder=1)
    ax.set_title(
        "SIR Price Acceleration Matrix\nBubble size = current price  ·  NM Holofoil  ·  Apr 18 2026",
        color="white", fontsize=12, fontweight="bold"
    )

    plt.tight_layout()
    plt.savefig(OUT_ACCEL, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close()
    print(f"Acceleration scatter → {OUT_ACCEL}")


def top10_accel_charts(results):
    """For the top 10 by current price: price + velocity + acceleration subplot per card."""
    top10 = sorted(results, key=lambda x: x["current"], reverse=True)[:10]

    fig, axes = plt.subplots(10, 3, figsize=(20, 34))
    fig.patch.set_facecolor("#0f1117")

    col_titles = ["Price (NM Holofoil)", "Velocity (7d return %)", "Acceleration (Δvelocity/wk)"]
    for j, ct in enumerate(col_titles):
        axes[0][j].set_title(ct, color="#aaaaaa", fontsize=9, pad=4)

    for idx, r in enumerate(top10):
        color = COLORS[idx]
        dates, prices = r["dates"], r["prices"]
        vdates, vels  = r["vdates"], r["vels"]

        # compute weekly acceleration series for plotting
        adates, accels = [], []
        for i in range(1, len(vdates)):
            days_gap = (vdates[i] - vdates[i-1]).days
            if days_gap == 0:
                continue
            adates.append(vdates[i])
            accels.append((vels[i] - vels[i-1]) / (days_gap / 7))

        row_label = f"#{idx+1} {r['card_name'].split(' - ')[0]}"

        for j, (ax, xdata, ydata, ylabel) in enumerate([
            (axes[idx][0], dates,  prices, "$"),
            (axes[idx][1], vdates, vels,   "%"),
            (axes[idx][2], adates, accels, "Δ%/wk"),
        ]):
            ax.set_facecolor("#1a1d27")
            if not xdata:
                ax.text(0.5, 0.5, "N/A", ha="center", va="center", color="white", fontsize=8)
                continue

            lc = color if j < 2 else ("#2ecc71" if (ydata[-1] if ydata else 0) >= 0 else "#e74c3c")

            if j == 2:
                # bar chart for acceleration
                bar_colors = ["#2ecc71" if v >= 0 else "#e74c3c" for v in ydata]
                ax.bar(xdata, ydata, color=bar_colors, alpha=0.7, width=5, zorder=3)
                ax.axhline(0, color="#aaaaaa", linewidth=0.6)
            else:
                ax.plot(xdata, ydata, color=lc, linewidth=1.2, zorder=3)
                ax.fill_between(xdata, ydata, alpha=0.10, color=lc, zorder=2)
                if j == 1:
                    ax.axhline(0, color="#aaaaaa", linewidth=0.5, linestyle="--")

            ax.tick_params(colors="#888888", labelsize=6)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
            for spine in ax.spines.values():
                spine.set_edgecolor("#333344")
            ax.grid(axis="y", color="#333344", linewidth=0.4, zorder=1)
            plt.setp(ax.xaxis.get_majorticklabels(), rotation=30, ha="right", fontsize=6)

            if j == 0:
                ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:.0f}"))
                ax.set_ylabel(row_label, color=color, fontsize=8, fontweight="bold")

    fig.suptitle(
        "TOP 10 SIRs — Price · Velocity · Acceleration (365 days)\n"
        "Green bars = accelerating  ·  Red bars = decelerating  ·  NM Holofoil",
        color="white", fontsize=12, fontweight="bold", y=1.001
    )
    plt.tight_layout(rect=[0, 0, 1, 1])
    plt.savefig(OUT_TOP10, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close()
    print(f"Top-10 acceleration panel → {OUT_TOP10}")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    hist, meta = load_histories()
    results = compute_all_metrics(hist, meta)

    report, ranked = ranking_report(results)
    print(report)
    with open(OUT_RANK, "w") as f:
        f.write(report)
    print(f"\nRanking saved → {OUT_RANK}")

    accel_bubble_chart(results)
    top10_accel_charts(results)


if __name__ == "__main__":
    main()
