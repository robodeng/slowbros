"""
Builds reports/sir_report.html — a self-contained HTML report embedding
all charts as base64 and rendering the full ranking + acceleration tables.
"""

import base64, os
from collections import defaultdict
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
import io

ROOT      = os.path.join(os.path.dirname(__file__), "..")
DATA_FILE = os.path.join(ROOT, "..", "pokemon tcg analytics", "data", "sir_history_cache.parquet")
OUT_HTML  = os.path.join(ROOT, "reports", "sir_report.html")
TODAY     = datetime.today().replace(hour=0, minute=0, second=0, microsecond=0)

COLORS = ["#E63946","#457B9D","#2A9D8F","#E9C46A","#F4A261",
          "#A8DADC","#6A4C93","#1982C4","#8AC926","#FF595E"]

# ── Data ────────────────────────────────────────────────────────────────────

def load():
    hist, meta = defaultdict(dict), {}
    df = pd.read_parquet(DATA_FILE)
    df = df[(df["condition"] == "Near Mint") & (df["printing"] == "Holofoil")]
    df["price"] = pd.to_numeric(df["price"], errors="coerce").fillna(0)
    for _, r in df.iterrows():
        cid = r["card_id"]
        hist[cid][r["date"]] = float(r["price"])
        if cid not in meta or r["date"] > meta[cid]["date"]:
            meta[cid] = r.to_dict()
    return hist, meta

def price_on(hist, target):
    s = target.strftime("%Y-%m-%d")
    c = [(d, p) for d, p in hist.items() if d <= s]
    return max(c, key=lambda x: x[0])[1] if c else None

def wow(hist, days=7):
    n, p = price_on(hist, TODAY), price_on(hist, TODAY - timedelta(days=days))
    return (n - p) / p * 100 if n and p and p != 0 else None

def rolling_velocity(dates, prices, w=7):
    vd, vv = [], []
    for i, (d, p) in enumerate(zip(dates, prices)):
        lb = d - timedelta(days=w)
        c  = [(d2, p2) for d2, p2 in zip(dates[:i], prices[:i]) if d2 <= lb]
        if not c or p == 0: continue
        _, pp = max(c, key=lambda x: x[0])
        if pp == 0: continue
        vd.append(d); vv.append((p - pp) / pp * 100)
    return vd, vv

def accel_score(vd, vv, weeks=4):
    if len(vv) < 2: return 0.0
    cut = TODAY - timedelta(weeks=weeks)
    bkt = {}
    for d, v in zip(vd, vv):
        if d >= cut:
            bkt[(d - cut).days // 7] = v
    sv = [bkt[k] for k in sorted(bkt)]
    if len(sv) < 2: return 0.0
    return float(np.mean([sv[i+1]-sv[i] for i in range(len(sv)-1)]))

def build_cards(hist, meta):
    cards = []
    for cid, h in hist.items():
        if cid not in meta: continue
        m = meta[cid]
        items = sorted(h.items())
        dates  = [datetime.strptime(d, "%Y-%m-%d") for d, _ in items]
        prices = [p for _, p in items]
        if len(prices) < 14: continue
        vd, vv = rolling_velocity(dates, prices)
        cards.append({
            "id":      cid,
            "name":    m["card_name"],
            "set":     m["set_name"],
            "set_s":   m["set_name"].split(":")[0].strip(),
            "price":   float(m["current_price"] or 0),
            "wow1":    wow(h, 7),
            "wow2":    wow(h, 14),
            "wow3":    wow(h, 21),
            "accel":   accel_score(vd, vv),
            "chg30":   float(_v) if (_v := m.get("price_change_30d") or m.get("price_30d_chg")) not in (None,"","None") else None,
            "chg90":   float(_v) if (_v := m.get("price_change_90d") or m.get("price_90d_chg")) not in (None,"","None") else None,
            "dates":   dates,
            "prices":  prices,
            "vd":      vd,
            "vv":      vv,
        })
    return sorted(cards, key=lambda x: x["price"], reverse=True)

# ── Chart helpers ────────────────────────────────────────────────────────────

DARK_BG  = "#0f1117"
CARD_BG  = "#1a1d27"

def fig_to_b64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()

def sparkline_b64(dates, prices, color):
    fig, ax = plt.subplots(figsize=(3.2, 0.9))
    fig.patch.set_facecolor(CARD_BG)
    ax.set_facecolor(CARD_BG)
    ax.plot(dates, prices, color=color, linewidth=1.4)
    ax.fill_between(dates, prices, alpha=0.15, color=color)
    ax.axis("off")
    plt.tight_layout(pad=0)
    return fig_to_b64(fig)

def accel_scatter_b64(cards):
    fig, ax = plt.subplots(figsize=(11, 7))
    fig.patch.set_facecolor(DARK_BG)
    ax.set_facecolor(CARD_BG)

    set_color = {}
    ci = 0
    for c in cards:
        if c["set_s"] not in set_color:
            set_color[c["set_s"]] = COLORS[ci % len(COLORS)]; ci += 1

    # clip outliers so axis limits stay reasonable for chart rendering
    WOW_CLIP, ACCEL_CLIP = 40.0, 25.0
    for c in cards:
        if c["wow1"] is None: continue
        col  = set_color[c["set_s"]]
        sz   = max(25, min(c["price"] * 2.2, 700))
        x    = max(-WOW_CLIP,   min(WOW_CLIP,   c["wow1"]))
        y    = max(-ACCEL_CLIP, min(ACCEL_CLIP,  c["accel"]))
        ax.scatter(x, y, s=sz, color=col,
                   alpha=0.75, edgecolors="white", linewidth=0.4, zorder=3)
        if abs(c["accel"]) > 0.8 or c["price"] > 55 or abs(c["wow1"]) > 8:
            ax.annotate(c["name"].split(" - ")[0], (x, y),
                        fontsize=7, color="white", xytext=(5,3),
                        textcoords="offset points",
                        annotation_clip=True)

    ax.set_xlim(-WOW_CLIP * 1.1,   WOW_CLIP * 1.1)
    ax.set_ylim(-ACCEL_CLIP * 1.1, ACCEL_CLIP * 1.1)
    ax.axhline(0, color="#555566", lw=0.8, ls="--")
    ax.axvline(0, color="#555566", lw=0.8, ls="--")
    xl, yl = ax.get_xlim(), ax.get_ylim()
    kw = dict(fontsize=8, alpha=0.3, color="white", fontweight="bold")
    ax.text(xl[1]*.55, yl[1]*.85, "↗ BREAKOUT\n(rising fast + accelerating)", ha="center", **kw)
    ax.text(xl[0]*.55, yl[1]*.85, "↑ BUILDING\n(slow now, accelerating)",       ha="center", **kw)
    ax.text(xl[1]*.55, yl[0]*.85, "→ FADING\n(rising but slowing)",              ha="center", **kw)
    ax.text(xl[0]*.55, yl[0]*.85, "↓ STALLING\n(declining + decelerating)",      ha="center", **kw)
    for s, col in set_color.items():
        ax.scatter([], [], color=col, s=55, label=s, alpha=0.9)
    ax.legend(loc="lower right", fontsize=8, framealpha=0.3,
              labelcolor="white", facecolor=DARK_BG, edgecolor="#333344")
    ax.set_xlabel("Week-over-Week Change (%)", color="#aaaaaa", fontsize=10)
    ax.set_ylabel("Acceleration (Δvelocity / week)", color="#aaaaaa", fontsize=10)
    ax.tick_params(colors="#aaaaaa")
    for sp in ax.spines.values(): sp.set_edgecolor("#333344")
    ax.grid(color="#333344", lw=0.4, zorder=1)
    ax.set_title("SIR Price Acceleration Matrix  ·  Bubble size = current price",
                 color="white", fontsize=12, fontweight="bold")
    plt.tight_layout()
    return fig_to_b64(fig)

def top10_triptych_b64(cards):
    top10 = cards[:10]
    fig, axes = plt.subplots(10, 3, figsize=(18, 30))
    fig.patch.set_facecolor(DARK_BG)
    for lbl, ax in zip(["Price (NM Holofoil $)", "Velocity (7d return %)", "Acceleration (Δvel/wk)"], axes[0]):
        ax.set_title(lbl, color="#aaaaaa", fontsize=8, pad=3)

    for idx, c in enumerate(top10):
        col = COLORS[idx]
        dates, prices = c["dates"], c["prices"]
        vd, vv = c["vd"], c["vv"]

        ad, av = [], []
        for i in range(1, len(vd)):
            gap = (vd[i] - vd[i-1]).days
            if gap == 0: continue
            ad.append(vd[i]); av.append((vv[i] - vv[i-1]) / (gap / 7))

        for j, (ax, xd, yd) in enumerate([
            (axes[idx][0], dates, prices),
            (axes[idx][1], vd, vv),
            (axes[idx][2], ad, av),
        ]):
            ax.set_facecolor(CARD_BG)
            if not xd:
                ax.text(0.5, 0.5, "N/A", ha="center", va="center", color="white", fontsize=7)
                continue
            if j == 2:
                bc = ["#2ecc71" if v >= 0 else "#e74c3c" for v in yd]
                ax.bar(xd, yd, color=bc, alpha=0.7, width=5, zorder=3)
                ax.axhline(0, color="#aaaaaa", lw=0.5)
            else:
                lc = col if j == 0 else ("#2ecc71" if (yd[-1] if yd else 0) >= 0 else "#e74c3c")
                ax.plot(xd, yd, color=lc, lw=1.2, zorder=3)
                ax.fill_between(xd, yd, alpha=0.1, color=lc, zorder=2)
                if j == 1: ax.axhline(0, color="#aaaaaa", lw=0.5, ls="--")
            ax.tick_params(colors="#777", labelsize=6)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
            for sp in ax.spines.values(): sp.set_edgecolor("#333344")
            ax.grid(axis="y", color="#333344", lw=0.4, zorder=1)
            plt.setp(ax.xaxis.get_majorticklabels(), rotation=25, ha="right", fontsize=5)
            if j == 0:
                ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:.0f}"))
                ax.set_ylabel(f"#{idx+1} {c['name'].split(' - ')[0]}", color=col, fontsize=7.5, fontweight="bold")

    fig.suptitle("TOP 10 SIRs — Price · Velocity · Acceleration (365 days)\n"
                 "Green bars = accelerating  ·  Red = decelerating  ·  NM Holofoil",
                 color="white", fontsize=11, fontweight="bold", y=1.001)
    plt.tight_layout(rect=[0, 0, 1, 1])
    return fig_to_b64(fig)

# ── HTML ─────────────────────────────────────────────────────────────────────

def pct(v, dec=1):
    if v is None: return '<span class="na">N/A</span>'
    cls = "pos" if v >= 0 else "neg"
    sign = "+" if v >= 0 else ""
    return f'<span class="{cls}">{sign}{v:.{dec}f}%</span>'

def accel_cell(v):
    cls = "pos" if v >= 0 else "neg"
    sign = "+" if v >= 0 else ""
    return f'<span class="{cls} accel-val">{sign}{v:.2f}</span>'

def build_html(cards):
    scatter_img   = accel_scatter_b64(cards)
    triptych_img  = top10_triptych_b64(cards)

    # sparklines for top 20
    sparks = {}
    for i, c in enumerate(cards[:20]):
        sparks[c["id"]] = sparkline_b64(c["dates"], c["prices"], COLORS[i % len(COLORS)])

    # ranking rows
    rank_rows = ""
    for i, c in enumerate(cards, 1):
        spark_td = (f'<img src="data:image/png;base64,{sparks[c["id"]]}" class="spark">'
                    if c["id"] in sparks else "")
        rank_rows += f"""
        <tr>
          <td class="num">{i}</td>
          <td class="name">{c['name']}<br><span class="set-tag">{c['set_s']}</span></td>
          <td class="spark-cell">{spark_td}</td>
          <td class="price">${c['price']:.2f}</td>
          <td>{pct(c['wow1'])}</td>
          <td>{pct(c['wow2'])}</td>
          <td>{pct(c['wow3'])}</td>
          <td>{pct(c['chg30'])}</td>
          <td>{accel_cell(c['accel'])}</td>
        </tr>"""

    # acceleration leaderboard
    accel_sorted = sorted(cards, key=lambda x: x["accel"], reverse=True)
    accel_rows = ""
    for i, c in enumerate(accel_sorted[:15], 1):
        accel_rows += f"""
        <tr>
          <td class="num">{i}</td>
          <td class="name">{c['name']}<br><span class="set-tag">{c['set_s']}</span></td>
          <td class="price">${c['price']:.2f}</td>
          <td>{pct(c['wow1'])}</td>
          <td>{accel_cell(c['accel'])}</td>
        </tr>"""

    decel_sorted = sorted(cards, key=lambda x: x["accel"])
    decel_rows = ""
    for i, c in enumerate(decel_sorted[:10], 1):
        decel_rows += f"""
        <tr>
          <td class="num">{i}</td>
          <td class="name">{c['name']}<br><span class="set-tag">{c['set_s']}</span></td>
          <td class="price">${c['price']:.2f}</td>
          <td>{pct(c['wow1'])}</td>
          <td>{accel_cell(c['accel'])}</td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pokemon TCG — SIR Analytics Report · {TODAY.strftime('%B %d, %Y')}</title>
<style>
  :root {{
    --bg: #0f1117; --card: #1a1d27; --border: #2a2d3a;
    --text: #e0e0e0; --muted: #888; --accent: #457B9D;
    --pos: #2ecc71; --neg: #e74c3c; --gold: #E9C46A;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--bg); color: var(--text); font-family: 'SF Mono', 'Fira Code', monospace; font-size: 13px; }}
  header {{ background: var(--card); border-bottom: 1px solid var(--border); padding: 24px 40px; display: flex; align-items: center; justify-content: space-between; }}
  header h1 {{ font-size: 20px; font-weight: 700; letter-spacing: .5px; }}
  header h1 span {{ color: var(--gold); }}
  header .meta {{ color: var(--muted); font-size: 11px; text-align: right; line-height: 1.8; }}
  .container {{ max-width: 1400px; margin: 0 auto; padding: 32px 24px; }}
  h2 {{ font-size: 14px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; color: var(--gold); margin: 40px 0 14px; padding-bottom: 6px; border-bottom: 1px solid var(--border); }}
  h2:first-of-type {{ margin-top: 0; }}
  /* tables */
  .tbl-wrap {{ overflow-x: auto; border-radius: 8px; border: 1px solid var(--border); }}
  table {{ width: 100%; border-collapse: collapse; }}
  thead tr {{ background: #12151f; }}
  thead th {{ padding: 10px 12px; text-align: left; font-size: 10px; text-transform: uppercase; letter-spacing: .8px; color: var(--muted); white-space: nowrap; }}
  tbody tr {{ border-top: 1px solid var(--border); transition: background .12s; }}
  tbody tr:hover {{ background: #1f2233; }}
  td {{ padding: 8px 12px; vertical-align: middle; }}
  td.num {{ color: var(--muted); font-size: 11px; width: 36px; }}
  td.name {{ font-size: 12px; line-height: 1.5; min-width: 220px; }}
  td.price {{ font-weight: 700; color: var(--gold); white-space: nowrap; }}
  td.spark-cell {{ width: 130px; padding: 4px 8px; }}
  img.spark {{ width: 120px; height: 36px; display: block; border-radius: 3px; }}
  .set-tag {{ font-size: 10px; color: var(--accent); }}
  .pos {{ color: var(--pos); }}
  .neg {{ color: var(--neg); }}
  .na  {{ color: var(--muted); }}
  .accel-val {{ font-weight: 700; }}
  /* charts */
  .chart-wrap {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 16px; margin-bottom: 32px; }}
  .chart-wrap img {{ width: 100%; height: auto; border-radius: 4px; }}
  /* grid */
  .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
  @media(max-width:900px) {{ .grid2 {{ grid-template-columns: 1fr; }} }}
  footer {{ text-align: center; color: var(--muted); font-size: 10px; padding: 32px; border-top: 1px solid var(--border); margin-top: 40px; }}
</style>
</head>
<body>
<header>
  <h1>Pokemon TCG &nbsp;·&nbsp; <span>Special Illustration Rare</span> &nbsp;Analytics</h1>
  <div class="meta">
    As of {TODAY.strftime('%B %d, %Y')}<br>
    NM Holofoil &nbsp;·&nbsp; Source: JustTCG<br>
    Sets: SV01 – SV06 &nbsp;·&nbsp; {len(cards)} cards &nbsp;·&nbsp; 355 days of history
  </div>
</header>

<div class="container">

  <h2>Price Acceleration Matrix</h2>
  <div class="chart-wrap">
    <img src="data:image/png;base64,{scatter_img}" alt="Acceleration Scatter">
  </div>

  <h2>Full SIR Rankings — NM Holofoil</h2>
  <div class="tbl-wrap">
    <table>
      <thead><tr>
        <th>#</th><th>Card</th><th>Trend</th><th>Price</th>
        <th>WoW (1w)</th><th>WoW (2w)</th><th>WoW (3w)</th>
        <th>30d</th><th>Accel (4w)</th>
      </tr></thead>
      <tbody>{rank_rows}</tbody>
    </table>
  </div>

  <div class="grid2" style="margin-top:40px">
    <div>
      <h2>★ Acceleration Leaderboard</h2>
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>#</th><th>Card</th><th>Price</th><th>WoW</th><th>Accel</th></tr></thead>
          <tbody>{accel_rows}</tbody>
        </table>
      </div>
    </div>
    <div>
      <h2>▼ Deceleration Watch</h2>
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>#</th><th>Card</th><th>Price</th><th>WoW</th><th>Accel</th></tr></thead>
          <tbody>{decel_rows}</tbody>
        </table>
      </div>
    </div>
  </div>

  <h2 style="margin-top:48px">Top 10 — Price · Velocity · Acceleration (365 days)</h2>
  <div class="chart-wrap">
    <img src="data:image/png;base64,{triptych_img}" alt="Top 10 Triptych">
  </div>

</div>
<footer>
  Pokemon TCG SIR Analytics &nbsp;·&nbsp; Data: JustTCG API &nbsp;·&nbsp;
  Prices are TCGPlayer market blended — directionally reliable, not exact execution prices.
</footer>
</body>
</html>"""

def main():
    print("Loading data...")
    hist, meta = load()
    cards = build_cards(hist, meta)
    print(f"  {len(cards)} cards loaded")

    print("Generating charts + HTML...")
    html = build_html(cards)

    with open(OUT_HTML, "w") as f:
        f.write(html)
    print(f"Report saved → {OUT_HTML}")

if __name__ == "__main__":
    main()
