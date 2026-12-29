"""
Pokemon TCG Sealed Product Investment Report
Tracks ETBs, Pokemon Center ETBs, and Booster Boxes across SV + ME era sets.
"""

import pandas as pd
import numpy as np
import os
import base64
import io
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.ticker as mticker
from datetime import datetime, date
import warnings
warnings.filterwarnings("ignore")

BASE        = os.path.dirname(os.path.abspath(__file__))
DATA_DIR    = os.path.join(BASE, "../../pokemon sealed analytics/data")
REPORTS_DIR = os.path.join(BASE, "../reports")

HISTORY_CSV     = os.path.join(DATA_DIR, "sealed_history_cache.csv")
SNAPSHOT_CSV    = os.path.join(DATA_DIR, "sealed_snapshot_cache.csv")
OUT_HTML        = os.path.join(REPORTS_DIR, "sealed_report.html")
SIR_HISTORY_CSV = "/Users/bobatious/Desktop/claude/pokemon tcg analytics/data/sir_history_cache.csv"

os.makedirs(REPORTS_DIR, exist_ok=True)

# ── Set metadata ─────────────────────────────────────────────────────────────
SET_ABBREV = {
    "sv01-scarlet-violet-base-set-pokemon":  "SVI",
    "sv02-paldea-evolved-pokemon":           "PAL",
    "sv03-obsidian-flames-pokemon":          "OBF",
    "sv-scarlet-violet-151-pokemon":         "151",
    "sv04-paradox-rift-pokemon":             "PAR",
    "sv-paldean-fates-pokemon":              "PAF",
    "sv05-temporal-forces-pokemon":          "TEF",
    "sv06-twilight-masquerade-pokemon":      "TWM",
    "sv-shrouded-fable-pokemon":             "SHF",
    "sv07-stellar-crown-pokemon":            "SCR",
    "sv08-surging-sparks-pokemon":           "SSP",
    "sv-prismatic-evolutions-pokemon":       "PRE",
    "sv09-journey-together-pokemon":         "JTG",
    "sv10-destined-rivals-pokemon":          "DRV",
    "sv-black-bolt-pokemon":                 "BLK",
    "sv-white-flare-pokemon":                "WHT",
    "me01-mega-evolution-pokemon":           "ME1",
    "me02-phantasmal-flames-pokemon":        "ME2",
    "me-ascended-heroes-pokemon":            "ASH",
    "me03-perfect-order-pokemon":            "ME3",
    "me04-chaos-rising-pokemon":             "ME4",
}

SET_RELEASE = {
    "sv01-scarlet-violet-base-set-pokemon":  "2023-03-31",
    "sv02-paldea-evolved-pokemon":           "2023-06-09",
    "sv03-obsidian-flames-pokemon":          "2023-08-11",
    "sv-scarlet-violet-151-pokemon":         "2023-09-22",
    "sv04-paradox-rift-pokemon":             "2023-11-03",
    "sv-paldean-fates-pokemon":              "2024-01-26",
    "sv05-temporal-forces-pokemon":          "2024-03-22",
    "sv06-twilight-masquerade-pokemon":      "2024-05-24",
    "sv-shrouded-fable-pokemon":             "2024-08-02",
    "sv07-stellar-crown-pokemon":            "2024-09-13",
    "sv08-surging-sparks-pokemon":           "2024-11-08",
    "sv-prismatic-evolutions-pokemon":       "2025-01-17",
    "sv09-journey-together-pokemon":         "2025-03-28",
    "sv10-destined-rivals-pokemon":          "2025-05-30",
    "sv-black-bolt-pokemon":                 "2025-07-18",
    "sv-white-flare-pokemon":                "2025-07-18",
    "me01-mega-evolution-pokemon":           "2025-05-02",
    "me02-phantasmal-flames-pokemon":        "2025-07-25",
    "me-ascended-heroes-pokemon":            "2025-09-12",
    "me03-perfect-order-pokemon":            "2025-11-14",
    "me04-chaos-rising-pokemon":             "2026-01-23",
}

# Chronological order for default sort
SET_ORDER = list(SET_RELEASE.keys())

CAT_COLOR = {
    "PC ETB":      "#7c3aed",
    "ETB":         "#0284c7",
    "Booster Box": "#059669",
}

ERA_COLOR = {
    "SV": "#0ea5e9",
    "ME": "#f97316",
}

CATEGORY_ORDER = ["Booster Box", "ETB", "PC ETB"]


def get_era(set_id):
    return "ME" if str(set_id).startswith("me") else "SV"


def set_order_idx(set_id):
    try:
        return SET_ORDER.index(set_id)
    except ValueError:
        return 999


# ── Activity display ─────────────────────────────────────────────────────────
def activity_str(count):
    """Price change count over 30d — proxy for market trading velocity."""
    if pd.isna(count) or count is None:
        return '<span style="color:#4b5563">—</span>', -1
    n = int(count)
    if n >= 40:
        col, tier = "#10b981", "High"
    elif n >= 20:
        col, tier = "#f59e0b", "Med"
    else:
        col, tier = "#6b7280", "Low"
    return (f'<span style="color:{col};font-weight:500" '
            f'title="{n} price updates in last 30 days ({tier} liquidity)">{n}</span>'), n


# ── Set outlook rationales ────────────────────────────────────────────────────
SET_OUTLOOK = {
    "sv01-scarlet-violet-base-set-pokemon": {
        "driver": "Launch nostalgia + Koraidon/Miraidon",
        "outlook": "Oldest SV set with 2+ years of appreciation history and an established collector floor. "
                   "Growth continues steadily driven by nostalgia for the launch era and ongoing SIR appreciation.",
        "bias": "bullish",
    },
    "sv02-paldea-evolved-pokemon": {
        "driver": "Umbreon-adjacent SIRs, accelerating 30d",
        "outlook": "ETB up +17% in 30d — one of the stronger momentum signals in the dataset. "
                   "Strong SIR roster and Eeveelution-adjacent demand make this a consistent outperformer.",
        "bias": "bullish",
    },
    "sv03-obsidian-flames-pokemon": {
        "driver": "Charizard ex SIR",
        "outlook": "Charizard always commands a collector premium. ETB up +23% in 30d with clear momentum. "
                   "Growth should continue but rate slows as Charizard premium is already partially priced in.",
        "bias": "bullish",
    },
    "sv-scarlet-violet-151-pokemon": {
        "driver": "Kanto nostalgia + Charizard ex SIR",
        "outlook": "The most mature appreciation curve in SV — ETB at $607, up 1100% from MSRP. "
                   "Growth normalizes from here but the floor is extremely durable; Kanto demand never disappears.",
        "bias": "hold",
    },
    "sv04-paradox-rift-pokemon": {
        "driver": "Paradox Pokémon niche",
        "outlook": "Mixed momentum — no breakout SIR star card like Charizard or Umbreon. "
                   "Paradox forms have a dedicated niche but limited mainstream pull; "
                   "forecast growth is modest relative to other SV sets.",
        "bias": "neutral",
    },
    "sv-paldean-fates-pokemon": {
        "driver": "Pikachu ex SIR ($845), shiny vault",
        "outlook": "Pikachu SIR demand is inelastic — one of a tiny handful of Pokémon that can rival Charizard. "
                   "ETB up +15–16% in 30d. Bullish long-term; the shiny vault aesthetic adds collector cross-appeal.",
        "bias": "bullish",
    },
    "sv05-temporal-forces-pokemon": {
        "driver": "Walking Wake / Iron Leaves, multiple ETB variants",
        "outlook": "Steady appreciation without a breakout moment. More ETB variants than most sets, "
                   "which distributes demand and caps single-product price ceilings. Reliable slow grower.",
        "bias": "neutral",
    },
    "sv06-twilight-masquerade-pokemon": {
        "driver": "Greninja ex SIR — top-tier collector demand",
        "outlook": "Greninja is consistently top-3 in collector polls and fan surveys. "
                   "ETB up +23%, BB up +24% in 30d — the set looks undervalued relative to its SIR quality. "
                   "Strong conviction for 6–12M appreciation.",
        "bias": "bullish",
    },
    "sv-shrouded-fable-pokemon": {
        "driver": "Smaller print run, niche aesthetic",
        "outlook": "Smaller special set with a tighter print run than main line. "
                   "Slower price velocity but a more defensible floor. "
                   "Appreciation will lag main sets but downside risk is lower.",
        "bias": "neutral",
    },
    "sv07-stellar-crown-pokemon": {
        "driver": "Crown aesthetic, newer set still pricing in",
        "outlook": "Still establishing its collector identity. Moderate growth and decent momentum. "
                   "Lacks a breakout SIR star but the set's aesthetic has growing appeal. "
                   "Upside if a key SIR card re-rates.",
        "bias": "neutral",
    },
    "sv08-surging-sparks-pokemon": {
        "driver": "Pikachu ex SIR ($306) + fan favorites",
        "outlook": "Second Pikachu ex SIR set in the lineup. ETB up +14% in 30d. "
                   "Pikachu demand underpins a durable floor. Surging Sparks momentum is accelerating "
                   "faster than similarly-aged SV sets, suggesting supply is tightening.",
        "bias": "bullish",
    },
    "sv-prismatic-evolutions-pokemon": {
        "driver": "Umbreon ex SIR #1 ($1471) + full Eeveelution lineup",
        "outlook": "The crown jewel of SV-era sealed. Eeveelution collector demand is second only to Charizard. "
                   "Post-correction ETB at $180 is a reset entry point. "
                   "Long-term hold with the highest floor confidence of any SV set.",
        "bias": "bullish",
    },
    "sv09-journey-together-pokemon": {
        "driver": "Recent release, PC ETB up +18% 30d",
        "outlook": "Still in the early appreciation phase — typically the most rapid growth window. "
                   "Strong 30d momentum across all product types suggests demand is outpacing available supply. "
                   "Buy window may be closing in the near term.",
        "bias": "bullish",
    },
    "sv10-destined-rivals-pokemon": {
        "driver": "Team Rocket's Mewtwo ex SIR ($529), newest SV main set",
        "outlook": "Team Rocket theme + Mewtwo is a premium combination for collectors. "
                   "Very new set still finding its floor — ETB at $229 already shows strong early appreciation. "
                   "Highest near-term forecast growth in the SV lineup.",
        "bias": "bullish",
    },
    "sv-black-bolt-pokemon": {
        "driver": "Recent special set, limited data",
        "outlook": "Early appreciation visible — PC ETB at $285–$330, ETB at $121 with positive momentum. "
                   "Special sets typically have smaller print runs than main line, which supports the floor. "
                   "Forecast confidence is lower due to limited price history.",
        "bias": "neutral",
    },
    "sv-white-flare-pokemon": {
        "driver": "Companion to Black Bolt, slightly softer demand",
        "outlook": "Priced slightly below Black Bolt across all products — currently the cheaper entry "
                   "into the companion set pair. Similar trajectory expected but may lag Black Bolt. "
                   "Limited history makes conviction low.",
        "bias": "neutral",
    },
    "me01-mega-evolution-pokemon": {
        "driver": "Mega Gardevoir ex SIR, Gen 6 nostalgia",
        "outlook": "First Mega Evolution set reintroduces beloved Gen 6 Megas. ETB up +20% in 30d. "
                   "Nostalgia for Mega forms is powerful and the collector base skews older with more spending power. "
                   "Bullish on the full ME era appreciation trend.",
        "bias": "bullish",
    },
    "me02-phantasmal-flames-pokemon": {
        "driver": "Mega Charizard X ex SIR ($837)",
        "outlook": "Mega Charizard X is potentially the single most collected card in the ME era. "
                   "BB at $399–$410, up +8% in 30d. The Charizard premium applies doubly here "
                   "given it's the Mega form. High conviction for sustained appreciation.",
        "bias": "bullish",
    },
    "me-ascended-heroes-pokemon": {
        "driver": "Mega Gengar SIR #2 ($1340) + Pikachu ex SIRs",
        "outlook": "Most expensive ME set by SIR card value. ETB up +33% in 30d — the strongest "
                   "30d signal in the entire dataset. Mega Gengar and Pikachu ex SIRs create dual "
                   "collector anchors. Near-term growth rate will normalize but trajectory is firmly up.",
        "bias": "bullish",
    },
    "me03-perfect-order-pokemon": {
        "driver": "Correction phase, weakest ME set so far",
        "outlook": "ETB down -10% and BB essentially flat — showing classic post-launch correction. "
                   "The set's SIR lineup hasn't generated the excitement of ME1/ME2/ASH. "
                   "Wait for the floor to form before buying sealed; 12M forecast requires recovery.",
        "bias": "bearish",
    },
    "me04-chaos-rising-pokemon": {
        "driver": "Newest ME set, post-launch correction underway",
        "outlook": "ETB down -21% in 30d — the steepest decline in the dataset, typical for a brand-new set "
                   "correcting from launch hype. Do not buy sealed now. "
                   "12M target assumes recovery to a stable floor; timing the bottom is key.",
        "bias": "bearish",
    },
}


# ── Investment signal ────────────────────────────────────────────────────────
def investment_signal(row):
    p30      = row.get("price_30d_chg") if pd.notna(row.get("price_30d_chg")) else 0
    p7       = row.get("price_7d_chg")  if pd.notna(row.get("price_7d_chg"))  else 0
    release  = row.get("release_date", "")

    age_days = 9999
    if release:
        try:
            age_days = (date.today() - date.fromisoformat(release)).days
        except Exception:
            pass

    if age_days < 180:
        if p30 > 5 and p7 > 0:
            return "STRONG BUY"
        if p30 > 0:
            return "BUY"
        if p30 < -10:
            return "DON'T BUY"
        return "HOLD"

    if p30 > 8 and p7 > 2:
        return "STRONG BUY"
    if p30 > 3:
        return "BUY"
    if p30 < -8:
        return "DON'T BUY"
    return "HOLD"


def signal_badge(sig):
    styles = {
        "STRONG BUY": ("background:#d1fae5;color:#065f46", "STRONG BUY"),
        "BUY":        ("background:#ecfdf5;color:#047857", "BUY"),
        "HOLD":       ("background:#fef9c3;color:#854d0e", "HOLD"),
        "DON'T BUY":  ("background:#fee2e2;color:#991b1b", "DON'T BUY"),
    }
    st, label = styles.get(sig, ("background:#f3f4f6;color:#374151", sig))
    return f'<span style="{st};padding:2px 8px;border-radius:4px;font-size:11px;font-weight:600;white-space:nowrap">{label}</span>'


def chg_str(val):
    if pd.isna(val):
        return '<span style="color:#4b5563">—</span>'
    sign  = "+" if val >= 0 else ""
    color = "#10b981" if val > 0 else ("#ef4444" if val < 0 else "#6b7280")
    return f'<span style="color:{color};font-weight:500">{sign}{val:.1f}%</span>'


# ── Matplotlib helpers ────────────────────────────────────────────────────────
DARK_BG  = "#0f172a"
PANEL_BG = "#1e293b"
TEXT_COL = "#e2e8f0"
GRID_COL = "#334155"


def fig_to_b64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()


def style_ax(ax):
    ax.set_facecolor(PANEL_BG)
    ax.tick_params(colors=TEXT_COL, labelsize=8)
    ax.xaxis.label.set_color(TEXT_COL)
    ax.yaxis.label.set_color(TEXT_COL)
    for spine in ["bottom", "left"]:
        ax.spines[spine].set_color(GRID_COL)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="x", color=GRID_COL, linewidth=0.5, alpha=0.5)


def short_set_name(set_id, product_name):
    """Return 'Booster Box', 'ETB [Miraidon]', etc. — stripped of set prefix."""
    prefixes = [
        "Scarlet & Violet Scarlet & Violet ",
        "Scarlet & Violet ",
        "Paldea Evolved ", "Obsidian Flames ", "Scarlet & Violet 151 ",
        "Paradox Rift ", "Paldean Fates ", "Temporal Forces ",
        "Twilight Masquerade ", "Shrouded Fable ", "Stellar Crown ",
        "Surging Sparks ", "Prismatic Evolutions ",
        "Journey Together ", "Destined Rivals ",
        "Mega Evolution ", "Phantasmal Flames ", "Ascended Heroes ",
        "Perfect Order ", "Chaos Rising ",
    ]
    name = product_name
    for p in prefixes:
        if name.startswith(p):
            name = name[len(p):]
            break
    name = (name
            .replace("Pokemon Center Elite Trainer Box (Exclusive)", "PC ETB")
            .replace("Elite Trainer Box (Exclusive)", "ETB")
            .replace("Elite Trainer Box", "ETB")
            .replace("Booster Box", "BB"))
    return name.strip()


# ── Price chart by category (all sets, sorted by release, colored by era) ────
def make_price_chart(df, category, title_suffix=""):
    sub = df[df["category"] == category].copy()
    sub["set_order"] = sub["set_id"].apply(set_order_idx)
    sub = sub.sort_values("set_order", ascending=False)  # oldest at bottom

    abb     = sub["set_id"].map(SET_ABBREV).fillna("???")
    names   = [f"[{a}] {short_set_name(r['set_id'], r['product_name'])[:28]}"
               for (_, r), a in zip(sub.iterrows(), abb)]
    prices  = sub["price"].values
    colors  = [ERA_COLOR[get_era(sid)] for sid in sub["set_id"]]

    h = max(4, len(sub) * 0.40)
    fig, ax = plt.subplots(figsize=(9, h))
    fig.patch.set_facecolor(DARK_BG)

    bars = ax.barh(range(len(names)), prices, color=colors, height=0.65, alpha=0.88)
    for bar, val in zip(bars, prices):
        ax.text(bar.get_width() + max(prices) * 0.01,
                bar.get_y() + bar.get_height() / 2,
                f"${val:,.0f}", va="center", ha="left", fontsize=8, color=TEXT_COL)

    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=8, color=TEXT_COL)
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x:,.0f}"))
    ax.set_title(f"{category} — Current Prices{title_suffix}",
                 color=TEXT_COL, fontsize=11, fontweight="bold", pad=8)

    patches = [mpatches.Patch(color=ERA_COLOR[e], label=f"{e} Era") for e in ["SV", "ME"]]
    ax.legend(handles=patches, loc="lower right", facecolor=PANEL_BG,
              edgecolor=GRID_COL, labelcolor=TEXT_COL, fontsize=8)
    style_ax(ax)
    fig.tight_layout()
    return fig_to_b64(fig)


# ── 30d momentum chart ────────────────────────────────────────────────────────
def make_momentum_chart(df):
    sub = df.dropna(subset=["price_30d_chg"]).copy()
    sub = sub.reindex(sub["price_30d_chg"].abs().nlargest(30).index)
    sub = sub.sort_values("price_30d_chg", ascending=True)

    abb     = sub["set_id"].map(SET_ABBREV).fillna("???")
    names   = [f"[{a}] {short_set_name(r['set_id'], r['product_name'])[:30]}"
               for (_, r), a in zip(sub.iterrows(), abb)]
    vals    = sub["price_30d_chg"].values
    colors  = [CAT_COLOR.get(c, "#6b7280") for c in sub["category"]]

    fig, ax = plt.subplots(figsize=(9, max(6, len(sub) * 0.36)))
    fig.patch.set_facecolor(DARK_BG)

    bars = ax.barh(range(len(names)), vals, color=colors, height=0.65, alpha=0.88)
    for bar, val in zip(bars, vals):
        offset = max(abs(vals)) * 0.012
        ax.text(bar.get_width() + (offset if val >= 0 else -offset),
                bar.get_y() + bar.get_height() / 2,
                f"{'+' if val >= 0 else ''}{val:.1f}%",
                va="center", ha="left" if val >= 0 else "right",
                fontsize=7.5, color=TEXT_COL)

    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=7.5, color=TEXT_COL)
    ax.axvline(0, color="#6b7280", linewidth=0.8)
    ax.set_xlabel("30-Day Price Change (%)", color=TEXT_COL, fontsize=9)
    ax.set_title("Top 30 Movers — 30-Day Price Change",
                 color=TEXT_COL, fontsize=11, fontweight="bold", pad=8)

    patches = [mpatches.Patch(color=c, label=cat) for cat, c in CAT_COLOR.items()]
    ax.legend(handles=patches, loc="lower right", facecolor=PANEL_BG,
              edgecolor=GRID_COL, labelcolor=TEXT_COL, fontsize=8)
    style_ax(ax)
    fig.tight_layout()
    return fig_to_b64(fig)


# ── Sparkline bars (7d / 30d / 90d) ─────────────────────────────────────────
def mini_bar_svg(p7, p30, p90):
    W, H = 72, 28
    vals = [p7  if pd.notna(p7)  else 0,
            p30 if pd.notna(p30) else 0,
            p90 if pd.notna(p90) else 0]
    max_abs = max(abs(v) for v in vals) or 1
    bar_w, gap, cy = 16, 6, H // 2
    parts = [f'<line x1="0" y1="{cy}" x2="{W}" y2="{cy}" stroke="#334155" stroke-width="0.5"/>']
    for i, v in enumerate(vals):
        x   = i * (bar_w + gap) + 4
        h   = max(2, abs(v) / max_abs * (cy - 2))
        y   = cy - h if v >= 0 else cy
        col = "#10b981" if v >= 0 else "#ef4444"
        parts.append(f'<rect x="{x}" y="{y:.1f}" width="{bar_w}" height="{h:.1f}" fill="{col}" rx="1"/>')
    return (f'<svg width="{W}" height="{H}" xmlns="http://www.w3.org/2000/svg" '
            f'style="vertical-align:middle">{"".join(parts)}</svg>')


SIGNAL_RANK = {"STRONG BUY": 4, "BUY": 3, "HOLD": 2, "DON'T BUY": 1}


# ── Build era-split rankings rows ────────────────────────────────────────────
def make_rankings_rows(df):
    df = df.copy()
    df["signal"]    = df.apply(investment_signal, axis=1)
    df["era"]       = df["set_id"].apply(get_era)
    df["abbrev"]    = df["set_id"].map(SET_ABBREV).fillna("???")
    df["set_order"] = df["set_id"].apply(set_order_idx)
    df = df.sort_values(["set_order", "category"])

    rows_html = []
    current_era = None
    col_count   = 14

    for _, r in df.iterrows():
        era = r["era"]
        if era != current_era:
            current_era = era
            era_col   = ERA_COLOR[era]
            era_label = f"{'Scarlet & Violet' if era == 'SV' else 'Mega Evolution'} Era"
            rows_html.append(
                f'<tr class="era-header" data-era="{era}">'
                f'<td colspan="{col_count}" style="background:#0f172a;padding:8px 12px;'
                f'font-size:12px;font-weight:700;color:{era_col};border-top:2px solid {era_col};'
                f'letter-spacing:0.06em;text-transform:uppercase">{era_label}</td></tr>'
            )

        tcg_id    = r.get("tcgplayer_id")
        name      = r["product_name"]
        name_cell = (f'<a href="https://www.tcgplayer.com/product/{int(tcg_id)}" '
                     f'target="_blank" style="color:#93c5fd;text-decoration:none">{name}</a>'
                     if pd.notna(tcg_id) else name)

        cat_col   = CAT_COLOR.get(r["category"], "#6b7280")
        cat_badge = (f'<span style="background:{cat_col}22;color:{cat_col};'
                     f'padding:1px 6px;border-radius:3px;font-size:10px;font-weight:600">'
                     f'{r["category"]}</span>')

        era_badge = (f'<span style="background:{ERA_COLOR[era]}22;color:{ERA_COLOR[era]};'
                     f'padding:1px 5px;border-radius:3px;font-size:10px;font-weight:600">'
                     f'{era}</span>')

        spark = mini_bar_svg(r.get("price_7d_chg"), r.get("price_30d_chg"), r.get("price_90d_chg"))
        sig   = r["signal"]

        def safe_val(v, default=-9999):
            return float(v) if pd.notna(v) else default

        p7   = r.get("price_7d_chg")
        p30  = r.get("price_30d_chg")
        p90  = r.get("price_90d_chg")
        p30_val = safe_val(p30)

        # 7d accel: current week vs what the monthly trend predicts per week
        if pd.notna(p7) and pd.notna(p30):
            a7 = p7 - p30 * (7 / 30)
        else:
            a7 = None
        # 30d accel: current month vs avg monthly rate over 90 days
        if pd.notna(p30) and pd.notna(p90):
            a30 = p30 - p90 / 3
        else:
            a30 = None

        act_html, act_val = activity_str(r.get("price_changes_30d"))

        rel_iso  = SET_RELEASE.get(r["set_id"], "")
        rel_sort = rel_iso.replace("-", "") if rel_iso else "99999999"
        try:
            rel_disp = datetime.strptime(rel_iso, "%Y-%m-%d").strftime("%b %Y")
        except Exception:
            rel_disp = rel_iso

        rows_html.append(f"""<tr data-era="{era}">
  <td style="padding:6px 10px;font-size:12px;white-space:nowrap">{name_cell}</td>
  <td style="padding:6px 8px;text-align:center">{era_badge}</td>
  <td style="padding:6px 8px;text-align:center">{cat_badge}</td>
  <td style="padding:6px 8px;text-align:center;font-size:11px;color:#94a3b8">[{r['abbrev']}]</td>
  <td style="padding:6px 8px;text-align:center;font-size:11px;color:#64748b;white-space:nowrap" data-val="{rel_sort}">{rel_disp}</td>
  <td style="padding:6px 8px;text-align:right;font-weight:600" data-val="{r['price']:.2f}">${r['price']:,.2f}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{safe_val(p7):.2f}">{chg_str(p7)}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{safe_val(p30):.2f}">{chg_str(p30)}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{safe_val(p90):.2f}">{chg_str(p90)}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{safe_val(a7):.2f}">{chg_str(a7)}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{safe_val(a30):.2f}">{chg_str(a30)}</td>
  <td style="padding:6px 8px;text-align:center" data-val="{act_val}">{act_html}</td>
  <td style="padding:6px 8px;text-align:center" data-val="{p30_val:.2f}">{spark}</td>
  <td style="padding:6px 8px;text-align:center" data-val="{SIGNAL_RANK.get(sig, 0)}">{signal_badge(sig)}</td>
</tr>""")

    return "\n".join(rows_html)


CAT_TABLE_ID = {
    "Booster Box": "rec-bb",
    "ETB":         "rec-etb",
    "PC ETB":      "rec-pc",
}


# ── Set quality from SIR price history ───────────────────────────────────────
def build_set_quality():
    """Per-set SIR/IR quality metrics: premium card count, chase card, total value."""
    if not os.path.exists(SIR_HISTORY_CSV):
        return {}
    try:
        sh = pd.read_csv(SIR_HISTORY_CSV)
        sh["price"] = pd.to_numeric(sh["price"], errors="coerce")
        sh["date"]  = pd.to_datetime(sh["date"], errors="coerce")
        latest = sh.sort_values("date").groupby(["set_id", "card_id"]).last().reset_index()
        latest = latest[latest["price"].notna() & (latest["price"] > 0)]
        result = {}
        for set_id, grp in latest.groupby("set_id"):
            sir_grp = grp[grp["rarity"].str.contains(
                "Special Illustration Rare|Illustration Rare", na=False)]
            premium    = sir_grp[sir_grp["price"] > 100]
            chase_row  = sir_grp.nlargest(1, "price")
            chase_name  = chase_row.iloc[0]["card_name"] if len(chase_row) > 0 else "—"
            chase_price = float(chase_row.iloc[0]["price"]) if len(chase_row) > 0 else 0.0
            result[set_id] = {
                "premium_count": len(premium),
                "total_value":   float(sir_grp["price"].sum()),
                "chase_card":    chase_name,
                "chase_price":   chase_price,
            }
        return result
    except Exception as e:
        print(f"Warning: could not load SIR quality data: {e}")
        return {}


# ── Buy recs (era-grouped within each category) ───────────────────────────────
def make_buy_recs_section(df, category, all_signals=False, set_quality=None):
    sub = df[df["category"] == category].copy()
    sub["signal"]    = sub.apply(investment_signal, axis=1)
    sub["era"]       = sub["set_id"].apply(get_era)
    sub["set_order"] = sub["set_id"].apply(set_order_idx)
    buys = sub if all_signals else sub[sub["signal"].isin(("STRONG BUY", "BUY"))]
    buys = buys.sort_values("set_order")

    if buys.empty:
        return f'<p style="color:#6b7280;font-style:italic;padding:8px 0">No {category} buy signals currently.</p>'

    table_id     = CAT_TABLE_ID.get(category, "rec-other")
    show_quality = (category == "Booster Box") and bool(set_quality)
    col_count    = 10 + (1 if show_quality else 0)
    rows_html    = []
    current_era  = None

    for _, r in buys.iterrows():
        era = r["era"]
        if era != current_era:
            current_era = era
            era_col   = ERA_COLOR[era]
            era_label = f"{'Scarlet & Violet' if era == 'SV' else 'Mega Evolution'} Era"
            rows_html.append(
                f'<tr class="era-header" data-era="{era}">'
                f'<td colspan="{col_count}" style="background:#0f172a;padding:6px 10px;'
                f'font-size:11px;font-weight:700;color:{era_col};'
                f'letter-spacing:0.05em;text-transform:uppercase">{era_label}</td></tr>'
            )

        tcg_id = r.get("tcgplayer_id")
        name   = r["product_name"]
        link   = (f'<a href="https://www.tcgplayer.com/product/{int(tcg_id)}" '
                  f'target="_blank" style="color:#93c5fd">{name}</a>'
                  if pd.notna(tcg_id) else name)
        abb       = SET_ABBREV.get(r["set_id"], "???")
        sig       = r["signal"]
        p7        = r.get("price_7d_chg")
        p30       = r.get("price_30d_chg")
        act_html, act_val = activity_str(r.get("price_changes_30d"))
        rel_iso   = SET_RELEASE.get(r["set_id"], "")
        rel_sort  = rel_iso.replace("-", "") if rel_iso else "99999999"
        try:
            rel_disp = datetime.strptime(rel_iso, "%Y-%m-%d").strftime("%b %Y")
        except Exception:
            rel_disp = rel_iso

        def sv(v, d=-9999):
            return float(v) if pd.notna(v) else d

        # Compute 12M forecast + t2x
        age_days = (date.today() - date.fromisoformat(rel_iso)).days if rel_iso else 365
        r_fc = r.copy()
        r_fc["age_days"] = age_days
        fc = forecast_price(r_fc)
        if fc and fc.get("t2x") is not None:
            t2x_v    = float(fc["t2x"])
            t2x_html = (f'<span style="color:#f59e0b;font-weight:600">{t2x_v:.0f}mo</span>'
                        f'<span style="font-size:10px;color:#6b7280"> (~{t2x_v/12:.1f}yr)</span>')
            t2x_sort = t2x_v
            pct12    = (fc["f12"] / r["price"] - 1) * 100
            f12_col  = "#10b981" if pct12 > 0 else "#ef4444"
            f12_html = (f'<span style="color:#e2e8f0">${fc["f12"]:,.0f}</span>'
                        f' <span style="font-size:10px;color:{f12_col}">({pct12:+.0f}%)</span>')
            f12_sort = fc["f12"]
        else:
            t2x_html = '<span style="color:#4b5563">—</span>'
            t2x_sort = 9999
            f12_html = '<span style="color:#4b5563">—</span>'
            f12_sort = -9999

        # Set quality cell (Booster Box only)
        quality_cell = ""
        if show_quality and set_quality:
            sq  = set_quality.get(r["set_id"], {})
            pc  = sq.get("premium_count", 0)
            cp  = sq.get("chase_price", 0)
            cn  = sq.get("chase_card", "—")
            tv  = sq.get("total_value", 0)
            if pc >= 3:
                qcol = "#10b981"; qstar = "★★★"
            elif pc >= 1:
                qcol = "#f59e0b"; qstar = "★★☆"
            else:
                qcol = "#ef4444"; qstar = "★☆☆"
            quality_cell = (
                f'<td style="padding:6px 8px;text-align:center;font-size:11px;white-space:nowrap" '
                f'data-val="{pc}" '
                f'title="Chase: {cn} (${cp:,.0f}) · Total SIR/IR value in set: ${tv:,.0f}">'
                f'<span style="color:{qcol}">{qstar} {pc}&gt;$100</span>'
                f'</td>'
            )

        sig_col = 9 + (1 if show_quality else 0)

        rows_html.append(f"""<tr data-era="{era}">
  <td style="padding:6px 10px;font-size:12px">{link}</td>
  <td style="padding:6px 8px;text-align:center;font-size:11px;color:#94a3b8">[{abb}]</td>
  <td style="padding:6px 8px;text-align:center;font-size:11px;color:#64748b;white-space:nowrap" data-val="{rel_sort}">{rel_disp}</td>
  <td style="padding:6px 8px;text-align:right;font-weight:600" data-val="{r['price']:.2f}">${r['price']:,.2f}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{sv(p7):.2f}">{chg_str(p7)}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{sv(p30):.2f}">{chg_str(p30)}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{f12_sort:.2f}">{f12_html}</td>
  <td style="padding:6px 8px;text-align:center;white-space:nowrap" data-val="{t2x_sort:.1f}">{t2x_html}</td>
  <td style="padding:6px 8px;text-align:center" data-val="{act_val}">{act_html}</td>
  {quality_cell}
  <td style="padding:6px 8px;text-align:center" data-val="{SIGNAL_RANK.get(sig, 0)}">{signal_badge(sig)}</td>
</tr>""")

    if not rows_html:
        return f'<p style="color:#6b7280;font-style:italic;padding:8px 0">No {category} buy signals currently.</p>'

    quality_th = ""
    if show_quality:
        quality_th = ('<th data-sortable data-col="9" data-sort-default="desc" '
                      'style="text-align:center" '
                      'title="Set SIR/IR quality: stars + count of cards currently above $100. '
                      'Hover rows for chase card and total set SIR/IR value.">Set Quality</th>')
    sig_col_idx = 9 + (1 if show_quality else 0)

    thead = f"""<thead><tr>
  <th data-sortable data-col="0" data-sort-default="asc">Product</th>
  <th data-sortable data-col="1" data-sort-default="asc" style="text-align:center">Set</th>
  <th data-sortable data-col="2" data-sort-default="asc" style="text-align:center">Released</th>
  <th data-sortable data-col="3" data-sort-default="desc" style="text-align:right">Price</th>
  <th data-sortable data-col="4" data-sort-default="desc" style="text-align:right">7d%</th>
  <th data-sortable data-col="5" data-sort-default="desc" style="text-align:right">30d%</th>
  <th data-sortable data-col="6" data-sort-default="desc" style="text-align:right" title="12-month price forecast (dampened compound growth model)">12M Target</th>
  <th data-sortable data-col="7" data-sort-default="asc" style="text-align:center" title="Estimated months until price doubles at current conservative growth rate — shorter = prioritize">⏱ 2x</th>
  <th data-sortable data-col="8" data-sort-default="desc" style="text-align:center" title="Price change count in last 30 days (High ≥40 / Med ≥20 / Low)">Activity</th>
  {quality_th}
  <th data-sortable data-col="{sig_col_idx}" data-sort-default="desc" style="text-align:center">Signal</th>
</tr></thead>"""
    body = f'<tbody>{"".join(rows_html)}</tbody>'
    return f'<div class="table-wrap"><table id="{table_id}">{thead}{body}</table></div>'


# ── Forecast model ───────────────────────────────────────────────────────────
# Dampened compound growth: recent rate carries into near-term, then decays.
# Calibrated to Pokemon sealed market: rapid initial appreciation → gradual
# normalization. Dampening = 55% per period extension for new sets, 65% for
# older sets (mean-reversion is slower once a set has established its floor).

def forecast_price(row):
    import math as _math
    price = row.get("price")
    p30   = row.get("price_30d_chg")   # % change over 30d = monthly rate
    p90   = row.get("price_90d_chg")   # % change over 90d
    cov30 = row.get("cov_price_30d")   # 30d coefficient of variation
    age   = row.get("age_days", 365)

    if pd.isna(price) or price is None:
        return None
    price = float(price)

    # Monthly rates
    m30 = float(p30) if pd.notna(p30) else None
    # Convert 90d to monthly equivalent: (1+p90/100)^(1/3)-1
    if pd.notna(p90):
        m90 = ((1 + float(p90) / 100) ** (1/3) - 1) * 100
    else:
        m90 = m30

    if m30 is None and m90 is None:
        return None
    if m30 is None:
        m30 = m90

    # Age-weighted blend: new sets trust 30d more, old sets trust 90d trend
    age_w     = min(float(age) / 365, 1.0)
    base_rate = m30 * (1 - age_w * 0.65) + m90 * (age_w * 0.65)

    # Dampening per period: growth decelerates as the set matures
    dampen = 0.52 if float(age) < 180 else 0.62

    r3  = base_rate / 100
    r6  = base_rate / 100 * dampen
    r12 = base_rate / 100 * (dampen ** 2)

    f3  = price * (1 + r3)  ** 3
    f6  = price * (1 + r6)  ** 6
    f12 = price * (1 + r12) ** 12

    # Confidence intervals: CoV scales CI width; wider further out (sqrt time)
    vol = float(cov30) if pd.notna(cov30) else 0.05
    def ci(f, months):
        w = f * vol * ((months / 3) ** 0.5) * 1.8
        return max(price * 0.5, f - w), f + w   # floor at 50% of current

    lo3,  hi3  = ci(f3,  3)
    lo6,  hi6  = ci(f6,  6)
    lo12, hi12 = ci(f12, 12)

    # Time to 2x: how many months at the 12M steady-state rate to double
    if r12 > 0:
        t2x_months = round(_math.log(2) / _math.log(1 + r12), 1)
    else:
        t2x_months = None

    return dict(
        f3=f3,   lo3=lo3,   hi3=hi3,
        f6=f6,   lo6=lo6,   hi6=hi6,
        f12=f12, lo12=lo12, hi12=hi12,
        t2x=t2x_months,
    )


def make_forecast_chart(df, category):
    """Horizontal range chart: current price + CI bands at 3M/6M/12M."""
    sub = df[df["category"] == category].copy()
    sub["age_days"]  = sub["set_id"].map(SET_RELEASE).apply(
        lambda r: (date.today() - date.fromisoformat(r)).days if pd.notna(r) else 365)
    sub["_fc"] = sub.apply(forecast_price, axis=1)
    sub = sub[sub["_fc"].notna()].copy()
    # Top 12 by current price
    sub = sub.nlargest(12, "price")
    if sub.empty:
        return None

    abb    = sub["set_id"].map(SET_ABBREV).fillna("???")
    labels = [f"[{a}] {short_set_name(r['set_id'], r['product_name'])[:28]}"
              for (_, r), a in zip(sub.iterrows(), abb)]

    current = sub["price"].values
    f3s  = [r["_fc"]["f3"]  for _, r in sub.iterrows()]
    f6s  = [r["_fc"]["f6"]  for _, r in sub.iterrows()]
    f12s = [r["_fc"]["f12"] for _, r in sub.iterrows()]
    lo3s  = [r["_fc"]["lo3"]  for _, r in sub.iterrows()]
    hi3s  = [r["_fc"]["hi3"]  for _, r in sub.iterrows()]
    lo6s  = [r["_fc"]["lo6"]  for _, r in sub.iterrows()]
    hi6s  = [r["_fc"]["hi6"]  for _, r in sub.iterrows()]
    lo12s = [r["_fc"]["lo12"] for _, r in sub.iterrows()]
    hi12s = [r["_fc"]["hi12"] for _, r in sub.iterrows()]

    n   = len(labels)
    fig, ax = plt.subplots(figsize=(11, max(5, n * 0.52)))
    fig.patch.set_facecolor(DARK_BG)
    ax.set_facecolor(PANEL_BG)

    ys = np.arange(n)
    # CI bands (faint)
    for i in range(n):
        ax.barh(ys[i] + 0.22, hi12s[i] - lo12s[i], left=lo12s[i],
                height=0.18, color="#f59e0b", alpha=0.18)
        ax.barh(ys[i] + 0.07, hi6s[i] - lo6s[i], left=lo6s[i],
                height=0.18, color="#10b981", alpha=0.22)
        ax.barh(ys[i] - 0.07, hi3s[i] - lo3s[i], left=lo3s[i],
                height=0.18, color="#38bdf8", alpha=0.22)

    # Point estimates
    ax.scatter(f12s, ys + 0.22, color="#f59e0b", s=38, zorder=3, label="12M")
    ax.scatter(f6s,  ys + 0.07, color="#10b981", s=38, zorder=3, label="6M")
    ax.scatter(f3s,  ys - 0.07, color="#38bdf8", s=38, zorder=3, label="3M")
    # Current
    ax.scatter(current, ys - 0.22, color="#e2e8f0", s=30, zorder=3,
               marker="|", label="Now")

    ax.set_yticks(ys)
    ax.set_yticklabels(labels, fontsize=8, color=TEXT_COL)
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x:,.0f}"))
    ax.set_title(f"{category} — Price Forecast (3M / 6M / 12M)",
                 color=TEXT_COL, fontsize=11, fontweight="bold", pad=8)
    ax.legend(loc="lower right", facecolor=PANEL_BG, edgecolor=GRID_COL,
              labelcolor=TEXT_COL, fontsize=8)
    style_ax(ax)
    fig.tight_layout()
    return fig_to_b64(fig)


def make_forecast_table(df):
    """Sortable table: all products × current + 3M/6M/12M forecasts."""
    df = df.copy()
    df["age_days"] = df["set_id"].map(SET_RELEASE).apply(
        lambda r: (date.today() - date.fromisoformat(r)).days if pd.notna(r) else 365)
    df["_fc"]      = df.apply(forecast_price, axis=1)
    df["era"]      = df["set_id"].apply(get_era)
    df["set_order"] = df["set_id"].apply(set_order_idx)
    df["abbrev"]   = df["set_id"].map(SET_ABBREV).fillna("???")
    df = df.sort_values(["set_order", "category"])

    def fmt_fc(val, current):
        if val is None or pd.isna(val):
            return '<span style="color:#4b5563">—</span>', -9999
        pct = (val / current - 1) * 100
        col = "#10b981" if pct > 0 else "#ef4444"
        return (f'<span style="color:#e2e8f0">${val:,.0f}</span> '
                f'<span style="font-size:10px;color:{col}">({pct:+.0f}%)</span>'), val

    rows_html = []
    current_era = None
    col_count = 9

    for _, r in df.iterrows():
        era = r["era"]
        if era != current_era:
            current_era = era
            era_col   = ERA_COLOR[era]
            era_label = f"{'Scarlet & Violet' if era == 'SV' else 'Mega Evolution'} Era"
            rows_html.append(
                f'<tr class="era-header" data-era="{era}">'
                f'<td colspan="{col_count}" style="background:#0f172a;padding:6px 12px;'
                f'font-size:12px;font-weight:700;color:{era_col};border-top:2px solid {era_col};'
                f'letter-spacing:0.06em;text-transform:uppercase">{era_label}</td></tr>'
            )

        fc   = r["_fc"]
        price = r["price"]
        cat_col = CAT_COLOR.get(r["category"], "#6b7280")
        cat_badge = (f'<span style="background:{cat_col}22;color:{cat_col};'
                     f'padding:1px 5px;border-radius:3px;font-size:10px;font-weight:600">'
                     f'{r["category"]}</span>')

        f3_html,  f3_v  = fmt_fc(fc["f3"]  if fc else None, price)
        f6_html,  f6_v  = fmt_fc(fc["f6"]  if fc else None, price)
        f12_html, f12_v = fmt_fc(fc["f12"] if fc else None, price)

        lo3_hi3 = (f'<span style="font-size:10px;color:#4b5563">'
                   f'${fc["lo3"]:,.0f}–${fc["hi3"]:,.0f}</span>' if fc else "—")
        lo6_hi6 = (f'<span style="font-size:10px;color:#4b5563">'
                   f'${fc["lo6"]:,.0f}–${fc["hi6"]:,.0f}</span>' if fc else "—")
        lo12_hi12 = (f'<span style="font-size:10px;color:#4b5563">'
                     f'${fc["lo12"]:,.0f}–${fc["hi12"]:,.0f}</span>' if fc else "—")

        t2x = fc["t2x"] if fc else None
        if t2x is not None:
            t2x_html = (f'<span style="color:#f59e0b;font-weight:600">{t2x:.0f}mo</span>'
                        f'<span style="font-size:10px;color:#6b7280"> (~{t2x/12:.1f}yr)</span>')
            t2x_sort = float(t2x)
        else:
            t2x_html = '<span style="color:#4b5563">—</span>'
            t2x_sort = 9999

        rows_html.append(f"""<tr data-era="{era}">
  <td style="padding:6px 10px;font-size:12px;white-space:nowrap">{r['product_name']}</td>
  <td style="padding:6px 8px;text-align:center">{cat_badge}</td>
  <td style="padding:6px 8px;text-align:center;font-size:11px;color:#94a3b8">[{r['abbrev']}]</td>
  <td style="padding:6px 8px;text-align:right;font-weight:600" data-val="{price:.2f}">${price:,.2f}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{f3_v:.2f}">{f3_html}<br>{lo3_hi3}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{f6_v:.2f}">{f6_html}<br>{lo6_hi6}</td>
  <td style="padding:6px 8px;text-align:right" data-val="{f12_v:.2f}">{f12_html}<br>{lo12_hi12}</td>
  <td style="padding:6px 8px;text-align:center" data-val="{t2x_sort:.1f}">{t2x_html}</td>
  <td style="padding:6px 8px;text-align:center;font-size:10px;color:#6b7280">{int(r['age_days'])}d</td>
</tr>""")

    return "\n".join(rows_html)


# ── Set outlook grid ─────────────────────────────────────────────────────────
def make_set_outlook_html(df, set_quality=None):
    """Grid of set cards: driver, outlook, bias, and avg forecast for each set."""
    df = df.copy()
    df["age_days"] = df["set_id"].map(SET_RELEASE).apply(
        lambda r: (date.today() - date.fromisoformat(r)).days if pd.notna(r) else 365)
    df["_fc"] = df.apply(forecast_price, axis=1)

    BIAS_STYLE = {
        "bullish":  ("background:#052e16;color:#4ade80;border:1px solid #166534", "▲ Bullish"),
        "hold":     ("background:#1c1917;color:#fbbf24;border:1px solid #78350f", "◆ Hold"),
        "neutral":  ("background:#0f172a;color:#94a3b8;border:1px solid #334155", "◆ Neutral"),
        "bearish":  ("background:#450a0a;color:#f87171;border:1px solid #991b1b", "▼ Bearish"),
    }

    cards = []
    for set_id in SET_ORDER:
        outlook = SET_OUTLOOK.get(set_id)
        if not outlook:
            continue
        abb = SET_ABBREV.get(set_id, "???")
        rel = SET_RELEASE.get(set_id, "")
        era = get_era(set_id)
        era_col = ERA_COLOR[era]
        bias = outlook.get("bias", "neutral")
        bias_style, bias_label = BIAS_STYLE.get(bias, BIAS_STYLE["neutral"])

        sub = df[df["set_id"] == set_id]
        price_lines = []
        f6_vals, f12_vals = [], []
        for _, r in sub.iterrows():
            if pd.notna(r.get("price")):
                fc = r["_fc"]
                cat = r["category"]
                cat_col = CAT_COLOR.get(cat, "#6b7280")
                price_lines.append(
                    f'<span style="color:{cat_col};font-size:10px">{cat[:2]}</span> '
                    f'<b style="color:#e2e8f0">${r["price"]:,.0f}</b>'
                )
                if fc:
                    f6_vals.append(fc["f6"])
                    f12_vals.append(fc["f12"])

        prices_html = " &nbsp; ".join(price_lines) if price_lines else '<span style="color:#4b5563">No data</span>'

        avg_f6  = sum(f6_vals) / len(f6_vals) if f6_vals else None
        avg_f12 = sum(f12_vals) / len(f12_vals) if f12_vals else None

        fc_html = ""
        if sub.shape[0] > 0 and avg_f6 is not None:
            avg_now = sub["price"].mean()
            p6  = (avg_f6 / avg_now - 1) * 100 if avg_now > 0 else 0
            p12 = (avg_f12 / avg_now - 1) * 100 if avg_now > 0 and avg_f12 else 0
            c6  = "#10b981" if p6 > 0 else "#ef4444"
            c12 = "#10b981" if p12 > 0 else "#ef4444"
            fc_html = (f'<div style="font-size:10px;color:#6b7280;margin-top:5px">'
                       f'Avg 6M: <b style="color:{c6}">{p6:+.0f}%</b> &nbsp; '
                       f'Avg 12M: <b style="color:{c12}">{p12:+.0f}%</b></div>')

        # Set quality badge
        quality_html = ""
        if set_quality:
            sq = set_quality.get(set_id, {})
            pc = sq.get("premium_count", 0)
            cp = sq.get("chase_price", 0)
            cn = sq.get("chase_card", "—")
            tv = sq.get("total_value", 0)
            if pc >= 3:
                qcol = "#10b981"; qstar = "★★★"; qlabel = "Excellent"
            elif pc >= 1:
                qcol = "#f59e0b"; qstar = "★★☆"; qlabel = "Good"
            else:
                qcol = "#ef4444"; qstar = "★☆☆"; qlabel = "Weak"
            quality_html = (
                f'<div style="font-size:10px;margin-top:6px;padding-top:6px;'
                f'border-top:1px solid #334155;display:flex;justify-content:space-between">'
                f'<span style="color:{qcol}">{qstar} {qlabel} · {pc} SIR/IR&gt;$100</span>'
                f'<span style="color:#64748b" title="Chase card">'
                f'Chase: <b style="color:#e2e8f0">{cn}</b> ${cp:,.0f}</span>'
                f'</div>'
            )

        era_badge = (f'<span style="background:{era_col}22;color:{era_col};'
                     f'padding:1px 5px;border-radius:3px;font-size:10px;font-weight:600">'
                     f'{era}</span>')

        cards.append(f"""<div style="background:#1e293b;border:1px solid #334155;border-radius:10px;
padding:14px 16px;border-top:3px solid {era_col}">
  <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:8px">
    <div>
      <span style="font-size:11px;font-weight:700;color:{era_col}">[{abb}]</span>
      {era_badge}
    </div>
    <span style="{bias_style};padding:2px 8px;border-radius:4px;font-size:10px;font-weight:600;white-space:nowrap">{bias_label}</span>
  </div>
  <div style="font-size:11px;color:#f59e0b;font-weight:600;margin-bottom:4px">{outlook['driver']}</div>
  <div style="font-size:11px;color:#94a3b8;line-height:1.5;margin-bottom:8px">{outlook['outlook']}</div>
  <div style="font-size:11px;color:#6b7280;border-top:1px solid #334155;padding-top:7px">{prices_html}</div>
  {fc_html}
  {quality_html}
</div>""")

    n = len(cards)
    grid = "\n".join(cards)
    return f'<div class="outlook-grid" style="display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:28px">{grid}</div>'


# ── Chart img helper ──────────────────────────────────────────────────────────
def chart_img(b64):
    if not b64:
        return ""
    return f'<img src="data:image/png;base64,{b64}" style="width:100%;border-radius:8px">'


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    df = pd.read_csv(SNAPSHOT_CSV)
    for col in ["price_7d_chg", "price_30d_chg", "price_90d_chg", "price", "roi_vs_msrp",
                "cov_price_30d", "cov_price_90d", "trend_slope_30d", "trend_slope_90d",
                "price_changes_30d", "price_changes_7d"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Exclude half booster boxes, PC ETB cases, and set-of-2 bundles
    df = df[~df["product_name"].str.contains("Half Booster Box", na=False)]
    df = df[~(
        (df["category"] == "PC ETB") &
        df["product_name"].str.contains("Case", na=False)
    )]
    df = df[~df["product_name"].str.contains(r"Set of 2|Set Of 2", na=False, regex=True)]

    df["release_date"] = df["set_id"].map(SET_RELEASE)
    df["era"]          = df["set_id"].apply(get_era)
    df["age_days"]     = df["set_id"].map(SET_RELEASE).apply(
        lambda r: (date.today() - date.fromisoformat(r)).days if pd.notna(r) else 365)

    today_str  = date.today().strftime("%B %d, %Y")
    n_products = len(df)
    n_sets     = df["set_id"].nunique()
    cat_counts = df["category"].value_counts().to_dict()

    sv_count = (df["era"] == "SV").sum()
    me_count = (df["era"] == "ME").sum()

    # ── Charts ────────────────────────────────────────────────────────────────
    print("Building charts…")
    price_bb_b64  = make_price_chart(df, "Booster Box")
    price_etb_b64 = make_price_chart(df, "ETB")
    price_pc_b64  = make_price_chart(df, "PC ETB")
    mom_b64       = make_momentum_chart(df)

    # ── Forecasts ─────────────────────────────────────────────────────────────
    print("Building forecasts…")
    fc_bb_b64  = make_forecast_chart(df, "Booster Box")
    fc_etb_b64 = make_forecast_chart(df, "ETB")
    fc_pc_b64  = make_forecast_chart(df, "PC ETB")
    fc_rows    = make_forecast_table(df)

    # ── Rankings ──────────────────────────────────────────────────────────────
    print("Building rankings…")
    rankings_rows = make_rankings_rows(df)

    # ── Set quality ───────────────────────────────────────────────────────────
    print("Building set quality metrics…")
    set_quality = build_set_quality()

    # ── Buy recs ──────────────────────────────────────────────────────────────
    rec_bb  = make_buy_recs_section(df, "Booster Box", all_signals=True, set_quality=set_quality)
    rec_etb = make_buy_recs_section(df, "ETB", set_quality=set_quality)
    rec_pc  = make_buy_recs_section(df, "PC ETB", set_quality=set_quality)

    # ── Set outlooks ──────────────────────────────────────────────────────────
    print("Building set outlooks…")
    set_outlook_html = make_set_outlook_html(df, set_quality=set_quality)

    # ── Summary stats ─────────────────────────────────────────────────────────
    avg_30d_bb  = df[df["category"] == "Booster Box"]["price_30d_chg"].median()
    avg_30d_etb = df[df["category"] == "ETB"]["price_30d_chg"].median()
    avg_30d_pc  = df[df["category"] == "PC ETB"]["price_30d_chg"].median()

    def fmt_30d(v):
        if pd.isna(v):
            return "—"
        col = "#10b981" if v > 0 else "#ef4444"
        return f'<b style="color:{col}">{v:+.1f}%</b>'

    # ── JavaScript sort ───────────────────────────────────────────────────────
    sort_js = """
function getCellVal(row, idx) {
  const cell = row.querySelectorAll('td')[idx];
  if (!cell) return '';
  const dv = cell.dataset.val;
  if (dv !== undefined) return parseFloat(dv);
  return cell.textContent.trim().replace(/[$,%+]/g, '');
}

function makeSortable(tableId) {
  const table = document.getElementById(tableId);
  if (!table) return;
  const colDirs = {};

  table.querySelectorAll('thead th[data-sortable]').forEach(th => {
    const idx = parseInt(th.dataset.col);
    th.addEventListener('click', () => {
      const tbody  = table.querySelector('tbody');
      const defDir = th.dataset.sortDefault === 'desc' ? 'desc' : 'asc';
      colDirs[idx] = (colDirs[idx] === undefined) ? defDir
                     : (colDirs[idx] === 'asc' ? 'desc' : 'asc');
      const dir = colDirs[idx];

      table.querySelectorAll('thead th').forEach(t =>
        t.classList.remove('sorted-asc', 'sorted-desc'));
      th.classList.add(dir === 'asc' ? 'sorted-asc' : 'sorted-desc');

      // Snapshot: track era headers, their order, and rows grouped by era
      const eraHdrs = {}, eraOrder = [], eraRows = {};
      Array.from(tbody.rows).forEach(r => {
        if (r.classList.contains('era-header')) {
          const era = r.dataset.era;
          eraHdrs[era] = r;
          eraOrder.push(era);
          if (!eraRows[era]) eraRows[era] = [];
        } else {
          const era = r.dataset.era;
          if (!eraRows[era]) eraRows[era] = [];
          eraRows[era].push(r);
        }
      });

      // Detach era headers (removeChild keeps nodes alive)
      Object.values(eraHdrs).forEach(h => tbody.removeChild(h));

      // Sort within each era group independently — era order never changes
      const cmp = (a, b) => {
        const va = getCellVal(a, idx), vb = getCellVal(b, idx);
        const na = parseFloat(va), nb = parseFloat(vb);
        if (!isNaN(na) && !isNaN(nb)) return dir === 'asc' ? na - nb : nb - na;
        return dir === 'asc' ? String(va).localeCompare(String(vb))
                             : String(vb).localeCompare(String(va));
      };
      eraOrder.forEach(era => (eraRows[era] || []).sort(cmp));

      // Re-insert: era header pinned above its sorted group
      eraOrder.forEach(era => {
        if (eraHdrs[era]) tbody.appendChild(eraHdrs[era]);
        (eraRows[era] || []).forEach(r => tbody.appendChild(r));
      });
    });
  });
}

makeSortable('rankings');
makeSortable('fc-table');
makeSortable('rec-bb');
makeSortable('rec-etb');
makeSortable('rec-pc');
"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Pokemon Sealed Analytics</title>
<style>
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
          background:#0f172a; color:#e2e8f0; padding:24px; min-height:100vh; }}
  h1   {{ font-size:24px; font-weight:800; color:#f8fafc; }}
  h2   {{ font-size:16px; font-weight:700; color:#f1f5f9; margin:28px 0 12px;
          border-left:3px solid #7c3aed; padding-left:10px; }}
  h3   {{ font-size:13px; font-weight:600; color:#cbd5e1; margin:16px 0 6px; }}
  .stats-row {{ display:flex; gap:12px; flex-wrap:wrap; margin:16px 0 28px; }}
  .stat-card {{ background:#1e293b; border:1px solid #334155; border-radius:10px;
                padding:14px 20px; flex:1; min-width:130px; }}
  .stat-label {{ font-size:11px; color:#94a3b8; text-transform:uppercase; letter-spacing:0.05em; }}
  .stat-val   {{ font-size:22px; font-weight:800; margin-top:4px; }}
  .charts-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-bottom:24px; }}
  @media(max-width:900px){{ .charts-grid{{ grid-template-columns:1fr; }} }}
  @media(max-width:1100px){{ .outlook-grid{{ grid-template-columns:repeat(2,1fr) !important; }} }}
  @media(max-width:700px){{ .outlook-grid{{ grid-template-columns:1fr !important; }} }}
  .chart-card {{ background:#1e293b; border:1px solid #334155; border-radius:10px; padding:16px; }}
  .table-wrap  {{ overflow-x:auto; border-radius:10px; border:1px solid #334155; }}
  table {{ width:100%; border-collapse:collapse; font-size:12px; background:#1e293b; }}
  thead th {{ background:#0f172a; color:#94a3b8; font-size:11px; font-weight:600;
              text-transform:uppercase; padding:10px 8px; text-align:left;
              white-space:nowrap; user-select:none; position:sticky; top:0; z-index:1; }}
  thead th[data-sortable] {{ cursor:pointer; color:#cbd5e1; }}
  thead th[data-sortable]::after {{ content:' ⇅'; color:#475569; font-size:10px; }}
  thead th[data-sortable]:hover {{ color:#f1f5f9; background:#1e293b; }}
  thead th[data-sortable]:hover::after {{ color:#7c3aed; }}
  thead th.sorted-asc::after  {{ content:' ↑' !important; color:#7c3aed !important; }}
  thead th.sorted-desc::after {{ content:' ↓' !important; color:#7c3aed !important; }}
  tbody tr:not(.era-header):hover {{ background:#263145; }}
  tbody tr {{ border-bottom:1px solid #0f172a; }}
  .rec-card {{ background:#1e293b; border:1px solid #334155; border-radius:10px;
               padding:16px; margin-bottom:14px; }}
  .footnote {{ font-size:11px; color:#475569; margin-top:32px; }}
</style>
</head>
<body>
<div style="max-width:1400px;margin:0 auto">

<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
  <h1>Pokemon Sealed Analytics</h1>
  <div style="font-size:12px;color:#64748b">Updated {today_str}</div>
</div>
<p style="font-size:13px;color:#94a3b8;margin-bottom:20px">
  {n_products} products · {n_sets} sets ·
  <span style="color:{ERA_COLOR['SV']}">{sv_count} SV Era</span> ·
  <span style="color:{ERA_COLOR['ME']}">{me_count} ME Era</span>
</p>

<!-- Stats -->
<div class="stats-row">
  <div class="stat-card">
    <div class="stat-label">Booster Boxes</div>
    <div class="stat-val" style="color:#059669">{cat_counts.get('Booster Box',0)}</div>
    <div style="font-size:11px;color:#6b7280;margin-top:4px">Median 30d: {fmt_30d(avg_30d_bb)}</div>
  </div>
  <div class="stat-card">
    <div class="stat-label">Elite Trainer Boxes</div>
    <div class="stat-val" style="color:#0284c7">{cat_counts.get('ETB',0)}</div>
    <div style="font-size:11px;color:#6b7280;margin-top:4px">Median 30d: {fmt_30d(avg_30d_etb)}</div>
  </div>
  <div class="stat-card">
    <div class="stat-label">Pokemon Center ETBs</div>
    <div class="stat-val" style="color:#7c3aed">{cat_counts.get('PC ETB',0)}</div>
    <div style="font-size:11px;color:#6b7280;margin-top:4px">Median 30d: {fmt_30d(avg_30d_pc)}</div>
  </div>
  <div class="stat-card">
    <div class="stat-label">Sets Tracked</div>
    <div class="stat-val" style="color:#f59e0b">{n_sets}</div>
    <div style="font-size:11px;color:#6b7280;margin-top:4px">SV01–SV10 + ME1–ME4</div>
  </div>
</div>

<!-- Buy Recs -->
<h2>Recommendations</h2>
<p style="font-size:12px;color:#94a3b8;margin-bottom:16px">
  Booster Boxes: all sets listed. ETBs &amp; PC ETBs: BUY / STRONG BUY only.
</p>

<div class="rec-card">
  <h3 style="color:#059669">Booster Boxes — All Sets</h3>
  {rec_bb}
</div>
<div class="rec-card">
  <h3 style="color:#0284c7">Elite Trainer Boxes</h3>
  {rec_etb}
</div>
<div class="rec-card">
  <h3 style="color:#7c3aed">Pokemon Center ETBs</h3>
  {rec_pc}
</div>

<!-- Set Outlooks -->
<h2>Set Outlooks — Why Each Set Moves</h2>
<p style="font-size:12px;color:#94a3b8;margin-bottom:14px">
  Per-set qualitative rationale behind the forecast growth numbers. Bias reflects the dominant
  collector demand driver, print run dynamics, and current momentum context.
</p>
{set_outlook_html}

<!-- Charts -->
<h2>Price Charts</h2>
<div class="charts-grid">
  <div class="chart-card">{chart_img(price_bb_b64)}</div>
  <div class="chart-card">{chart_img(price_etb_b64)}</div>
  <div class="chart-card">{chart_img(price_pc_b64)}</div>
  <div class="chart-card">{chart_img(mom_b64)}</div>
</div>

<!-- Forecasts -->
<h2>Price Forecasts — 3M / 6M / 12M</h2>
<p style="font-size:12px;color:#94a3b8;margin-bottom:14px">
  <b style="color:#e2e8f0">Model:</b> Dampened compound growth — blends 30d and 90d monthly rates
  (age-weighted), then applies a per-period dampening factor (52–62%) to account for
  mean-reversion as sets mature. Confidence intervals use the 30-day price CoV from TCGPlayer
  scaled by √horizon. <b style="color:#fbbf24">Not a trained ML model</b> — no sufficient
  history yet for Prophet/LSTM. Run <code>/refresh-sealed</code> daily to accumulate history
  for future model upgrades.
</p>

<div class="charts-grid" style="margin-bottom:16px">
  <div class="chart-card">{chart_img(fc_bb_b64)}</div>
  <div class="chart-card">{chart_img(fc_etb_b64)}</div>
</div>
<div class="chart-card" style="margin-bottom:24px">{chart_img(fc_pc_b64)}</div>

<div class="table-wrap" style="margin-bottom:32px">
<table id="fc-table">
  <thead><tr>
    <th data-sortable data-col="0" data-sort-default="asc">Product</th>
    <th data-sortable data-col="1" data-sort-default="asc" style="text-align:center">Category</th>
    <th data-sortable data-col="2" data-sort-default="asc" style="text-align:center">Set</th>
    <th data-sortable data-col="3" data-sort-default="desc" style="text-align:right">Now</th>
    <th data-sortable data-col="4" data-sort-default="desc" style="text-align:right" title="3-month forecast (dampened compound growth) with 1-sigma CI">3M Forecast</th>
    <th data-sortable data-col="5" data-sort-default="desc" style="text-align:right" title="6-month forecast">6M Forecast</th>
    <th data-sortable data-col="6" data-sort-default="desc" style="text-align:right" title="12-month forecast">12M Forecast</th>
    <th data-sortable data-col="7" data-sort-default="asc" style="text-align:center" title="Months to 2x at the 12M steady-state growth rate — shorter = faster doubling">⏱ 2x</th>
    <th data-sortable data-col="8" data-sort-default="asc" style="text-align:center" title="Days since set release">Age</th>
  </tr></thead>
  <tbody>{fc_rows}</tbody>
</table>
</div>

<!-- Rankings -->
<h2>Full Rankings</h2>
<p style="font-size:12px;color:#94a3b8;margin-bottom:10px">
  Sorted chronologically by release date. Click any header to sort. Bars = 7d / 30d / 90d change.
</p>
<div class="table-wrap">
<table id="rankings">
  <thead><tr>
    <th data-sortable data-col="0" data-sort-default="asc">Product</th>
    <th data-sortable data-col="1" data-sort-default="asc" style="text-align:center">Era</th>
    <th data-sortable data-col="2" data-sort-default="asc" style="text-align:center">Category</th>
    <th data-sortable data-col="3" data-sort-default="asc" style="text-align:center">Set</th>
    <th data-sortable data-col="4" data-sort-default="asc" style="text-align:center">Released</th>
    <th data-sortable data-col="5" data-sort-default="desc" style="text-align:right">Price</th>
    <th data-sortable data-col="6" data-sort-default="desc" style="text-align:right">7d%</th>
    <th data-sortable data-col="7" data-sort-default="desc" style="text-align:right">30d%</th>
    <th data-sortable data-col="8" data-sort-default="desc" style="text-align:right">90d%</th>
    <th data-sortable data-col="9" data-sort-default="desc" style="text-align:right" title="7d% minus what the 30d trend predicts per week — positive = accelerating">7d Accel</th>
    <th data-sortable data-col="10" data-sort-default="desc" style="text-align:right" title="30d% minus the 90d average monthly rate — positive = accelerating">30d Accel</th>
    <th data-sortable data-col="11" data-sort-default="desc" style="text-align:center" title="Price change count in last 30 days — proxy for trading velocity (High ≥40 / Med ≥20 / Low)">Activity</th>
    <th data-sortable data-col="12" data-sort-default="desc" style="text-align:center">Trend</th>
    <th data-sortable data-col="13" data-sort-default="desc" style="text-align:center">Signal</th>
  </tr></thead>
  <tbody>
    {rankings_rows}
  </tbody>
</table>
</div>

<div class="footnote">
  Prices from JustTCG / TCGPlayer market data. Not financial advice.
  <span style="display:inline-block;width:12px;height:12px;background:{ERA_COLOR['SV']};border-radius:2px;vertical-align:middle;margin-left:12px"></span> SV Era &nbsp;
  <span style="display:inline-block;width:12px;height:12px;background:{ERA_COLOR['ME']};border-radius:2px;vertical-align:middle"></span> ME Era
</div>

</div>
<script>
{sort_js}
</script>
</body>
</html>"""

    with open(OUT_HTML, "w") as f:
        f.write(html)
    print(f"Report written → {OUT_HTML}")


if __name__ == "__main__":
    main()
