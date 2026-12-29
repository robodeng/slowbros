"""
Builds reports/tag_team_gx_report.html — a self-contained, print-friendly HTML
report summarizing the Tag Team GX era analysis (basket value, era comparison,
tiered velocity/acceleration recommendations). Designed to be converted to PDF
via headless Chrome for sharing.
"""

import csv, json, os
from datetime import datetime

ROOT = os.path.join(os.path.dirname(__file__), "..")
SNAP_CSV = os.path.join(ROOT, "..", "pokemon tcg analytics", "data", "tag_team_gx_snapshot.csv")
OUT_HTML = os.path.join(ROOT, "reports", "tag_team_gx_report.html")
TODAY = datetime.today().strftime("%B %d, %Y")

# ── Load & derive ────────────────────────────────────────────────────────────

rows = list(csv.DictReader(open(SNAP_CSV)))
for r in rows:
    r["current_price"] = float(r["current_price"])
    for k in ("vel_30d_pct", "accel_30d_pct", "vel_90d_pct", "range_pos_1y", "api_chg_30d_pct", "api_chg_90d_pct"):
        r[k] = float(r[k]) if r[k] not in ("", None) else None

prices = sorted(r["current_price"] for r in rows)
n = len(prices)
t1, t2 = prices[n // 3], prices[2 * n // 3]

def tier(p):
    if p > t2: return "UPPER"
    if p > t1: return "MID"
    return "LOWER"

for r in rows:
    r["tier"] = tier(r["current_price"])
    if r["vel_30d_pct"] is None or r["accel_30d_pct"] is None:
        r["quad"] = "NA"
    elif r["vel_30d_pct"] > 0 and r["accel_30d_pct"] > 0:
        r["quad"] = "ACCEL"
    elif r["vel_30d_pct"] > 0 and r["accel_30d_pct"] <= 0:
        r["quad"] = "DECEL"
    elif r["vel_30d_pct"] <= 0 and r["accel_30d_pct"] > 0:
        r["quad"] = "BASING"
    else:
        r["quad"] = "REVERSING"

total_basket = sum(r["current_price"] for r in rows)
latias = [r for r in rows if "latias" in r["card_name"].lower()]
latias_total = sum(r["current_price"] for r in latias)

tiers = {}
for tname in ("UPPER", "MID", "LOWER"):
    grp = [r for r in rows if r["tier"] == tname]
    tiers[tname] = grp

# Era comparison (from JustTCG native set_value_usd, pulled live earlier in session)
ERA = [
    {"name": "Tag Team GX", "sets": 4,  "total": 25084.20, "avg_set": 6271.05, "avg_card": 25.13, "d30": 5.00,  "d90": 22.19},
    {"name": "Sword & Shield", "sets": 15, "total": 21362.55, "avg_set": 1424.17, "avg_card": 6.81,  "d30": 4.20,  "d90": 25.20},
    {"name": "Scarlet & Violet", "sets": 18, "total": 41884.54, "avg_set": 2326.92, "avg_card": 9.58,  "d30": 1.28,  "d90": 24.64},
]
ERA_COLORS = ["var(--series-1)", "var(--series-2)", "var(--series-3)"]
max_avg_set = max(e["avg_set"] for e in ERA)

# ── Ex-top-2 snapshot (removing Latias & Latios GX + Gengar & Mimikyu GX, all printings) ──

TOP2_NAMES = ("latias", "gengar & mimikyu")

def is_top2(r):
    nm = r["card_name"].lower()
    return "latias" in nm or ("gengar" in nm and "mimikyu" in nm)

top2_rows = [r for r in rows if is_top2(r)]
ex2_rows  = [r for r in rows if not is_top2(r)]
top2_now  = sum(r["current_price"] for r in top2_rows)

def wavg(grp, key):
    valid = [r for r in grp if r.get(key) is not None]
    tot = sum(r["current_price"] for r in valid)
    return sum(r["current_price"] * r[key] for r in valid) / tot if tot else None

snap_full = {
    "total": sum(r["current_price"] for r in rows),
    "n": len(rows),
    "vel30": wavg(rows, "vel_30d_pct"),
    "vel90": wavg(rows, "vel_90d_pct"),
    "accel30": wavg(rows, "accel_30d_pct"),
}
snap_ex2 = {
    "total": sum(r["current_price"] for r in ex2_rows),
    "n": len(ex2_rows),
    "vel30": wavg(ex2_rows, "vel_30d_pct"),
    "vel90": wavg(ex2_rows, "vel_90d_pct"),
    "accel30": wavg(ex2_rows, "accel_30d_pct"),
}

# Adjusted era-level set values (Team Up loses its share of the top-2 cards; other 3 sets unchanged)
_removed_now     = sum(r["current_price"] for r in top2_rows)
_removed_30d_ago = sum(r["current_price"] / (1 + (r["api_chg_30d_pct"] or 0) / 100) for r in top2_rows)
_removed_90d_ago = sum(r["current_price"] / (1 + (r["api_chg_90d_pct"] or 0) / 100) for r in top2_rows)

_TEAMUP_NOW, _TEAMUP_D30, _TEAMUP_D90 = 10086.72, 4.00, 24.01
_teamup_30d_ago = _TEAMUP_NOW / (1 + _TEAMUP_D30 / 100)
_teamup_90d_ago = _TEAMUP_NOW / (1 + _TEAMUP_D90 / 100)
_teamup_ex_now     = _TEAMUP_NOW - _removed_now
_teamup_ex_30d_ago = _teamup_30d_ago - _removed_30d_ago
_teamup_ex_90d_ago = _teamup_90d_ago - _removed_90d_ago
_teamup_ex_d30 = (_teamup_ex_now - _teamup_ex_30d_ago) / _teamup_ex_30d_ago * 100
_teamup_ex_d90 = (_teamup_ex_now - _teamup_ex_90d_ago) / _teamup_ex_90d_ago * 100

ERA_EX2_SETS = {
    "Team Up":         (_teamup_ex_now, _teamup_ex_d30, _teamup_ex_d90),
    "Unbroken Bonds":  (3991.83, 4.59, 18.15),
    "Unified Minds":   (4635.03, 9.92, 26.05),
    "Cosmic Eclipse":  (6370.62, 3.27, 19.02),
}
_ex2_total = sum(v[0] for v in ERA_EX2_SETS.values())
_ex2_d30 = sum(v[0] * v[1] for v in ERA_EX2_SETS.values()) / _ex2_total
_ex2_d90 = sum(v[0] * v[2] for v in ERA_EX2_SETS.values()) / _ex2_total

ERA_EX2 = [
    {"name": "Tag Team GX (ex-top2)", "sets": 4, "total": _ex2_total, "avg_set": _ex2_total / 4,
     "avg_card": _ex2_total / (998 - 8), "d30": _ex2_d30, "d90": _ex2_d90},
    ERA[1], ERA[2],
]
max_avg_set_ex2 = max(e["avg_set"] for e in ERA_EX2)

QUAD_META = {
    "ACCEL":     {"label": "Accelerating", "cls": "good",     "icon": "&#9650;&#9650;"},
    "DECEL":     {"label": "Decelerating", "cls": "warning",  "icon": "&#9650;&#9660;"},
    "BASING":    {"label": "Basing",       "cls": "aqua",     "icon": "&#9660;&#9650;"},
    "REVERSING": {"label": "Reversing",    "cls": "critical", "icon": "&#9660;&#9660;"},
    "NA":        {"label": "N/A",          "cls": "muted",    "icon": "&#8212;"},
}

def fmt_money(v):
    return f"${v:,.2f}"

def fmt_pct(v):
    if v is None:
        return "—"
    return f"{v:+.1f}%"

def fmt_pp(v):
    if v is None:
        return "—"
    return f"{v:+.1f}pp"

def card_row(r, show_set=True):
    q = QUAD_META[r["quad"]]
    set_short = r["set_name"].replace("SM - ", "")
    return f"""
    <tr>
      <td class="name">{r['card_name']}</td>
      {f'<td class="muted-cell">{set_short}</td>' if show_set else ''}
      <td class="num">{fmt_money(r['current_price'])}</td>
      <td class="num">{fmt_pct(r['vel_30d_pct'])}</td>
      <td class="num">{fmt_pp(r['accel_30d_pct'])}</td>
      <td><span class="chip {q['cls']}">{q['icon']} {q['label']}</span></td>
    </tr>"""

def tier_section(tname, label, subtitle):
    grp = sorted(tiers[tname], key=lambda x: -x["current_price"])
    tot = sum(r["current_price"] for r in grp)
    rows_html = "".join(card_row(r) for r in grp)
    return f"""
    <div class="tier-block">
      <div class="tier-head">
        <h3>{label}</h3>
        <div class="tier-sub">{subtitle} &middot; {len(grp)} cards &middot; {fmt_money(tot)} total</div>
      </div>
      <table class="data-table">
        <thead><tr><th>Card</th><th>Set</th><th>Price</th><th>Vel 30d</th><th>Accel 30d</th><th>Signal</th></tr></thead>
        <tbody>{rows_html}</tbody>
      </table>
    </div>"""

era_bars = "".join(f"""
    <div class="bar-row">
      <div class="bar-label">{e['name']}</div>
      <div class="bar-track">
        <div class="bar-fill" style="width:{e['avg_set']/max_avg_set*100:.1f}%; background:{ERA_COLORS[i]}"></div>
      </div>
      <div class="bar-value">${e['avg_set']:,.0f}<span class="bar-value-sub">/set avg</span></div>
    </div>""" for i, e in enumerate(ERA))

def era_bars_html(era_list, max_val):
    return "".join(f"""
    <div class="bar-row">
      <div class="bar-label">{e['name']}</div>
      <div class="bar-track">
        <div class="bar-fill" style="width:{e['avg_set']/max_val*100:.1f}%; background:{ERA_COLORS[i]}"></div>
      </div>
      <div class="bar-value">${e['avg_set']:,.0f}<span class="bar-value-sub">/set avg</span></div>
    </div>""" for i, e in enumerate(era_list))

def era_table_html(era_list):
    return "".join(f"""
    <tr>
      <td><span class="dot" style="background:{ERA_COLORS[i]}"></span>{e['name']}</td>
      <td class="num">{e['sets']}</td>
      <td class="num">${e['total']:,.0f}</td>
      <td class="num">${e['avg_set']:,.0f}</td>
      <td class="num">${e['avg_card']:.2f}</td>
      <td class="num">{e['d30']:+.1f}%</td>
      <td class="num">{e['d90']:+.1f}%</td>
    </tr>""" for i, e in enumerate(era_list))

era_ex2_bars = era_bars_html(ERA_EX2, max_avg_set_ex2)
era_ex2_table_rows = era_table_html(ERA_EX2)

era_table_rows = "".join(f"""
    <tr>
      <td><span class="dot" style="background:{ERA_COLORS[i]}"></span>{e['name']}</td>
      <td class="num">{e['sets']}</td>
      <td class="num">${e['total']:,.0f}</td>
      <td class="num">${e['avg_set']:,.0f}</td>
      <td class="num">${e['avg_card']:.2f}</td>
      <td class="num">{e['d30']:+.1f}%</td>
      <td class="num">{e['d90']:+.1f}%</td>
    </tr>""" for i, e in enumerate(ERA))

html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Tag Team GX Era Report</title>
<style>
  :root {{
    color-scheme: light;
    --surface-1:      #fcfcfb;
    --page:           #f9f9f7;
    --text-primary:   #0b0b0b;
    --text-secondary: #52514e;
    --text-muted:     #898781;
    --gridline:       #e1e0d9;
    --baseline:       #c3c2b7;
    --border:         rgba(11,11,11,0.10);
    --series-1:       #2a78d6;
    --series-2:       #008300;
    --series-3:       #e87ba4;
    --good:           #0ca30c;
    --good-text:      #006300;
    --warning:        #fab219;
    --serious:        #ec835a;
    --critical:       #d03b3b;
    --aqua:           #1baf7a;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    background: var(--page);
    color: var(--text-primary);
    margin: 0;
    padding: 0;
  }}
  .page {{
    max-width: 880px;
    margin: 0 auto;
    padding: 40px 32px 64px;
  }}
  header {{
    border-bottom: 2px solid var(--text-primary);
    padding-bottom: 16px;
    margin-bottom: 28px;
  }}
  header .kicker {{
    color: var(--text-muted);
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    margin-bottom: 4px;
  }}
  header h1 {{
    font-size: 28px;
    margin: 0 0 6px;
    font-weight: 700;
  }}
  header .meta {{
    color: var(--text-secondary);
    font-size: 13px;
  }}
  h2 {{
    font-size: 18px;
    margin: 36px 0 4px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--gridline);
  }}
  h2 .section-num {{
    color: var(--text-muted);
    font-weight: 500;
    margin-right: 6px;
  }}
  .lede {{
    color: var(--text-secondary);
    font-size: 14px;
    margin: 8px 0 20px;
    line-height: 1.55;
  }}
  .tldr {{
    background: #eef4fc;
    border: 1px solid var(--series-1);
    border-radius: 8px;
    padding: 12px 16px;
    margin: 0 0 20px;
  }}
  .tldr-label {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: var(--series-1);
    margin-bottom: 4px;
  }}
  .tldr p {{
    font-size: 13.5px;
    line-height: 1.55;
    color: var(--text-primary);
    margin: 0;
  }}
  .stat-row {{
    display: flex;
    gap: 12px;
    margin: 16px 0 24px;
  }}
  .stat-tile {{
    flex: 1;
    background: var(--surface-1);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
  }}
  .stat-tile .label {{
    font-size: 11px;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: 6px;
  }}
  .stat-tile .value {{
    font-size: 22px;
    font-weight: 700;
  }}
  .stat-tile .sub {{
    font-size: 12px;
    color: var(--text-secondary);
    margin-top: 2px;
  }}
  .bar-chart {{
    margin: 20px 0 8px;
  }}
  .bar-row {{
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 14px;
  }}
  .bar-label {{
    width: 110px;
    font-size: 13px;
    font-weight: 600;
    flex-shrink: 0;
  }}
  .bar-track {{
    flex: 1;
    background: var(--gridline);
    border-radius: 4px;
    height: 20px;
    overflow: hidden;
  }}
  .bar-fill {{
    height: 100%;
    border-radius: 4px 0 0 4px;
  }}
  .bar-value {{
    width: 110px;
    text-align: right;
    font-size: 13px;
    font-weight: 700;
    flex-shrink: 0;
    font-variant-numeric: tabular-nums;
  }}
  .bar-value-sub {{
    font-weight: 400;
    color: var(--text-muted);
    font-size: 11px;
  }}
  table.data-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
    margin: 10px 0 4px;
  }}
  table.data-table th {{
    text-align: left;
    color: var(--text-muted);
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    padding: 6px 8px;
    border-bottom: 1px solid var(--baseline);
  }}
  table.data-table td {{
    padding: 6px 8px;
    border-bottom: 1px solid var(--gridline);
    font-variant-numeric: tabular-nums;
  }}
  table.data-table td.name {{
    font-variant-numeric: normal;
    font-weight: 500;
  }}
  table.data-table td.num {{
    text-align: right;
  }}
  table.data-table td.muted-cell {{
    color: var(--text-secondary);
    font-variant-numeric: normal;
  }}
  th.num {{ text-align: right; }}
  .dot {{
    display: inline-block;
    width: 9px; height: 9px;
    border-radius: 50%;
    margin-right: 6px;
  }}
  .chip {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 12px;
    white-space: nowrap;
  }}
  .chip.good     {{ background: rgba(12,163,12,0.12); color: var(--good-text); }}
  .chip.warning  {{ background: rgba(250,178,25,0.18); color: #8a5a00; }}
  .chip.critical {{ background: rgba(208,59,59,0.12); color: var(--critical); }}
  .chip.aqua     {{ background: rgba(27,175,122,0.14); color: #0d6e4c; }}
  .chip.muted    {{ background: rgba(137,135,129,0.14); color: var(--text-muted); }}
  .tier-block {{
    margin-bottom: 26px;
    page-break-inside: avoid;
  }}
  .tier-head {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-bottom: 4px;
  }}
  .tier-head h3 {{
    font-size: 14.5px;
    margin: 0;
  }}
  .tier-sub {{
    font-size: 11.5px;
    color: var(--text-muted);
  }}
  .callout {{
    background: var(--surface-1);
    border: 1px solid var(--border);
    border-left: 3px solid var(--series-1);
    border-radius: 6px;
    padding: 12px 16px;
    font-size: 13px;
    color: var(--text-secondary);
    line-height: 1.55;
    margin: 14px 0;
  }}
  .callout strong {{ color: var(--text-primary); }}
  footer {{
    margin-top: 44px;
    padding-top: 16px;
    border-top: 1px solid var(--gridline);
    font-size: 11px;
    color: var(--text-muted);
    line-height: 1.6;
  }}
  .legend-row {{
    display: flex;
    gap: 16px;
    flex-wrap: wrap;
    margin: 10px 0 4px;
    font-size: 11.5px;
    color: var(--text-secondary);
  }}
  .legend-row .chip {{ font-size: 10.5px; }}
  @media print {{
    body {{ background: white; }}
    .page {{ padding: 16px 8px; max-width: 100%; }}
  }}
</style>
</head>
<body>
<div class="page">

  <header>
    <div class="kicker">Pokémon TCG Analytics &middot; Secondary Market Report</div>
    <h1>Tag Team GX Era: Value, Momentum &amp; Recommendations</h1>
    <div class="meta">Generated {TODAY} &middot; Source: JustTCG API (TCGPlayer-derived, NM Holofoil) &middot; Directionally accurate, not exact-to-the-cent</div>
  </header>

  <div class="lede">
    Tag Team GX cards spanned four Sun &amp; Moon-era sets released in 2019: Team Up, Unbroken Bonds, Unified Minds,
    and Cosmic Eclipse. This report values the full Tag Team GX card family, compares the era's overall strength
    against Sword &amp; Shield and Scarlet &amp; Violet, and tiers every card by price with momentum signals.
  </div>

  <div class="tldr">
    <div class="tldr-label">TL;DR</div>
    <p>
      <strong>Including</strong> Latias &amp; Latios GX and Gengar &amp; Mimikyu GX (Alt Full Arts), Tag Team is the
      strongest era set-for-set of the three &mdash; 4.4&times; Sword &amp; Shield's avg set value, 2.7&times; Scarlet &amp; Violet's.
      <strong>Excluding</strong> those two card families (they're prohibitively expensive outliers, {fmt_money(top2_now)}
      combined, ~{top2_now/total_basket*100:.0f}% of the whole basket), the era is still ahead on value but the picture
      on momentum flips: the remaining cards show <em>less</em> deceleration, not more &mdash; the cooling-off signal in the
      full basket was being driven by those two cards, not masked by them. See &sect;4 for the full breakdown.
    </p>
  </div>

  <div class="stat-row">
    <div class="stat-tile">
      <div class="label">Tag Team GX basket</div>
      <div class="value">{fmt_money(total_basket)}</div>
      <div class="sub">{n} cards, 4 sets</div>
    </div>
    <div class="stat-tile">
      <div class="label">Latias &amp; Latios GX share</div>
      <div class="value">{latias_total/total_basket*100:.1f}%</div>
      <div class="sub">{fmt_money(latias_total)} across 4 printings</div>
    </div>
    <div class="stat-tile">
      <div class="label">Basket ex-Latias &amp; Latios</div>
      <div class="value">{fmt_money(total_basket - latias_total)}</div>
      <div class="sub">{n - len(latias)} cards</div>
    </div>
  </div>

  <h2><span class="section-num">1.</span>Era Comparison</h2>
  <div class="lede">
    Total market value of every card in the set (JustTCG's native <code>set_value_usd</code>), not just the chase tier &mdash;
    the most literal reading of "total set value." Despite being the oldest era by ~5 years, Tag Team sets carry the
    highest average value per set.
  </div>

  <div class="bar-chart">
    {era_bars}
  </div>

  <table class="data-table">
    <thead>
      <tr><th>Era</th><th class="num"># Sets</th><th class="num">Total value</th><th class="num">Avg/set</th><th class="num">Avg $/card</th><th class="num">30d</th><th class="num">90d</th></tr>
    </thead>
    <tbody>{era_table_rows}</tbody>
  </table>

  <div class="callout">
    <strong>Reading it:</strong> Tag Team's average set value (${ERA[0]['avg_set']:,.0f}) is 4.4&times; Sword &amp; Shield's
    and 2.7&times; Scarlet &amp; Violet's &mdash; but that's concentration, not universal strength: Team Up alone carries
    ~40% of the era's total. Even stripped of Latias &amp; Latios GX, Team Up (${8722.55-3632.77:,.0f}) still runs
    well above the average set from either newer era. Scarlet &amp; Violet has the largest aggregate pool (more active sets)
    but the thinnest 30-day momentum of the three (+1.3% vs +4&ndash;5%) &mdash; the newest era is currently the coolest.
  </div>

  <h2><span class="section-num">2.</span>Tiered Recommendations</h2>
  <div class="lede">
    All {n} Tag Team GX cards split into price tertiles (~{n//3} cards each). <strong>Velocity</strong> = trailing
    30-day % return. <strong>Acceleration</strong> = velocity over the last 30 days minus velocity over the prior 30
    days &mdash; positive means the trend is speeding up, negative means it's cooling or reversing.
  </div>
  <div class="legend-row">
    <span class="chip good">&#9650;&#9650; Accelerating</span> rising &amp; speeding up
    <span class="chip warning">&#9650;&#9660; Decelerating</span> still rising, losing steam
    <span class="chip aqua">&#9660;&#9650; Basing</span> falling but turning up
    <span class="chip critical">&#9660;&#9660; Reversing</span> falling &amp; accelerating down
  </div>

  {tier_section("UPPER", "Upper tertile", f"${t2:,.0f}+")}
  {tier_section("MID", "Mid tertile", f"${t1:,.0f}&ndash;${t2:,.0f}")}
  {tier_section("LOWER", "Lower tertile", f"under ${t1:,.0f}")}

  <div class="callout">
    <strong>Headline read:</strong> the basket's single biggest holding, Latias &amp; Latios GX (Alternate Full Art)
    at {fmt_money(3278.76)}, is decelerating hard (accel {fmt_pp(-22.78)}) despite still being up on 30d/90d &mdash;
    reads as "don't chase at these levels," not "sell." Nothing in the basket is currently in the basing
    quadrant (bottoming out) &mdash; every card with negative acceleration is still actively cooling, not yet
    turning. Cheap, high-torque names in the lower tertile (Rowlet &amp; Alolan Exeggutor GX, Muk &amp; Alolan Muk GX)
    carry the biggest risk/reward for small dollar exposure.
  </div>

  <h2><span class="section-num">3.</span>Methodology &amp; Caveats</h2>
  <div class="callout">
    <strong>Card identification:</strong> Tag Team GX cards matched by name pattern (contains "&amp;" and "GX"),
    all printings (base, Full Art, Alternate Full Art, Secret), across the 4 core Tag Team sets. Online-redemption
    promo code cards excluded.<br><br>
    <strong>Pricing standard:</strong> Near Mint, Holofoil where applicable, sourced from JustTCG (blends TCGPlayer
    market price and last-sold price &mdash; directionally trustworthy for trend/ranking, not exact execution pricing).<br><br>
    <strong>History depth:</strong> full daily price history available to 90 days on this API plan; 6-month/1-year
    daily paths are not retrievable (requests silently truncate to 7 days), so velocity/acceleration are computed
    on the real 90-day window. 1-year high/low range is available as a summary stat even without the daily path.<br><br>
    <strong>Era comparison:</strong> "Total set value" uses JustTCG's native per-set aggregate (<code>set_value_usd</code>),
    covering every card in the set, not just chase rarities &mdash; the most literal reading of "set value." Sword &amp; Shield
    scope = 15 mainline sets (base set through Crown Zenith, incl. Champion's Path &amp; Shining Fates). Scarlet &amp; Violet
    scope = 18 mainline sets released to date.
  </div>

  <div class="callout" style="border-left-color: var(--warning);">
    <strong>Independent spot-check vs. external sources:</strong> the two highest-priced cards in this basket &mdash;
    Latias &amp; Latios GX (Alternate Full Art, {fmt_money(3278.76)}) and Gengar &amp; Mimikyu GX (Alternate Full Art,
    {fmt_money(1642.69)}) &mdash; price 6&ndash;37% above other public market sources found during review. Other spot-checked
    cards (Naganadel &amp; Guzzlord GX, Mewtwo &amp; Mew GX Secret) landed within ~6% of external references. Treat the two
    Alt Full Arts above as directionally right but possibly overstated versus what you'd actually realize in a sale.
  </div>

  <h2><span class="section-num">4.</span>Snapshot: Ex-Top-2 (Latias &amp; Latios GX + Gengar &amp; Mimikyu GX removed)</h2>
  <div class="lede">
    Those two card families ({fmt_money(top2_now)} across 8 printings, ~{top2_now/total_basket*100:.0f}% of the whole basket)
    are the era's most prohibitively expensive holdings. Here's the era comparison and momentum picture with both fully
    removed &mdash; all printings, both cards.
  </div>

  <div class="bar-chart">
    {era_ex2_bars}
  </div>

  <table class="data-table">
    <thead>
      <tr><th>Era</th><th class="num"># Sets</th><th class="num">Total value</th><th class="num">Avg/set</th><th class="num">Avg $/card</th><th class="num">30d</th><th class="num">90d</th></tr>
    </thead>
    <tbody>{era_ex2_table_rows}</tbody>
  </table>

  <table class="data-table" style="margin-top:18px;">
    <thead>
      <tr><th>Tag Team GX basket</th><th class="num">Cards</th><th class="num">Total value</th><th class="num">Vel 30d ($-wtd)</th><th class="num">Vel 90d ($-wtd)</th><th class="num">Accel 30d ($-wtd)</th></tr>
    </thead>
    <tbody>
      <tr>
        <td class="name">Full basket</td>
        <td class="num">{snap_full['n']}</td>
        <td class="num">{fmt_money(snap_full['total'])}</td>
        <td class="num">{fmt_pct(snap_full['vel30'])}</td>
        <td class="num">{fmt_pct(snap_full['vel90'])}</td>
        <td class="num">{fmt_pp(snap_full['accel30'])}</td>
      </tr>
      <tr>
        <td class="name">Ex-top-2</td>
        <td class="num">{snap_ex2['n']}</td>
        <td class="num">{fmt_money(snap_ex2['total'])}</td>
        <td class="num">{fmt_pct(snap_ex2['vel30'])}</td>
        <td class="num">{fmt_pct(snap_ex2['vel90'])}</td>
        <td class="num">{fmt_pp(snap_ex2['accel30'])}</td>
      </tr>
    </tbody>
  </table>

  <div class="callout">
    <strong>Reading it:</strong> avg/set drops from ${ERA[0]['avg_set']:,.0f} to ${ERA_EX2[0]['avg_set']:,.0f} (-{(1-ERA_EX2[0]['avg_set']/ERA[0]['avg_set'])*100:.0f}%)
    once the top 2 are pulled &mdash; but Tag Team is still the strongest era set-for-set, {ERA_EX2[0]['avg_set']/ERA[1]['avg_set']:.1f}&times;
    Sword &amp; Shield and {ERA_EX2[0]['avg_set']/ERA[2]['avg_set']:.1f}&times; Scarlet &amp; Violet. The bigger surprise is inside
    the era: Team Up flips from the <em>largest</em> of the 4 sets (full basket) to the <em>smallest</em> (ex-top-2) &mdash;
    nearly its entire premium was these two cards. On momentum: velocity (vel 30d/90d, the trailing return itself) comes down
    when you remove them, since both were strong gainers &mdash; but <strong>acceleration</strong> (whether the trend is
    speeding up or slowing down) actually improves, from {fmt_pp(snap_full['accel30'])} to {fmt_pp(snap_ex2['accel30'])}.
    In plain terms: the era's cooling-off signal is coming <em>from</em> Latias/Gengar decelerating hard, not despite them &mdash;
    the rest of the basket is comparatively steadier, just smaller in dollar terms.
  </div>

  <footer>
    Data source: JustTCG API &middot; Pokémon TCG Analytics project &middot; Report generated {TODAY}.<br>
    Figures are directionally accurate estimates for trend analysis, not appraisal-grade valuations. Not financial advice.
  </footer>

</div>
</body>
</html>
"""

os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
with open(OUT_HTML, "w") as f:
    f.write(html)
print(f"Wrote {OUT_HTML}")
