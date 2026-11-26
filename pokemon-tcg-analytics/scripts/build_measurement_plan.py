"""
Builds reports/tcg_measurement_plan.html — a planning document (not a data report)
laying out the measurement plan, key questions, and format breakdown for the
cross-game TCG investment tracking system: Pokemon, Magic: The Gathering, and
One Piece Card Game.
"""

import os
from datetime import datetime

ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT_HTML = os.path.join(ROOT, "reports", "tcg_measurement_plan.html")
TODAY_DT = datetime.today()
TODAY = TODAY_DT.strftime("%B %d, %Y")

# Shared timeline axis: Apr 1 2026 -> Apr 1 2027 (spans OP's full rotation cycle,
# and covers MTG's next rotation). Each event's horizontal position is computed
# from real dates so the three per-game rows align on one true calendar axis.
AXIS_START = datetime(2026, 4, 1)
AXIS_END = datetime(2027, 4, 1)
AXIS_DAYS = (AXIS_END - AXIS_START).days

def axis_pct(dt):
    return max(0.0, min(100.0, (dt - AXIS_START).days / AXIS_DAYS * 100))

TODAY_PCT = axis_pct(TODAY_DT)
OP_BLOCK1_PCT = axis_pct(datetime(2026, 4, 1))
MTG_ROTATION_PCT = axis_pct(datetime(2027, 1, 1))
OP_BLOCK2_PCT = axis_pct(datetime(2027, 4, 1))

html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Cross-Game TCG Measurement Plan</title>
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
    --series-4:       #eda100;
    --good:           #0ca30c;
    --good-text:      #006300;
    --warning:        #fab219;
    --critical:       #d03b3b;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    background: var(--page);
    color: var(--text-primary);
    margin: 0;
  }}
  .page {{ max-width: 920px; margin: 0 auto; padding: 40px 32px 64px; }}
  header {{ border-bottom: 2px solid var(--text-primary); padding-bottom: 16px; margin-bottom: 24px; }}
  header .kicker {{ color: var(--text-muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 4px; }}
  header h1 {{ font-size: 27px; margin: 0 0 6px; font-weight: 700; }}
  header .meta {{ color: var(--text-secondary); font-size: 13px; }}
  h2 {{ font-size: 19px; margin: 34px 0 4px; padding-bottom: 8px; border-bottom: 1px solid var(--gridline); display:flex; align-items:center; gap:8px; }}
  h2 .game-dot {{ width: 12px; height: 12px; border-radius: 50%; flex-shrink:0; }}
  h3 {{ font-size: 14.5px; margin: 22px 0 8px; }}
  .lede {{ color: var(--text-secondary); font-size: 13.5px; line-height: 1.55; margin: 8px 0 18px; }}
  table.plan-table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; margin: 10px 0 18px; }}
  table.plan-table th {{
    text-align: left; color: var(--text-muted); font-weight: 600; font-size: 10.5px;
    text-transform: uppercase; letter-spacing: 0.03em; padding: 6px 10px; border-bottom: 1px solid var(--baseline);
    background: var(--surface-1);
  }}
  table.plan-table td {{ padding: 8px 10px; border-bottom: 1px solid var(--gridline); vertical-align: top; }}
  table.plan-table td.fmt {{ font-weight: 700; white-space: nowrap; }}
  .badge {{ display:inline-block; font-size:10px; font-weight:700; padding:2px 7px; border-radius:10px; white-space:nowrap; }}
  .badge.rotates {{ background: rgba(208,59,59,0.12); color: var(--critical); }}
  .badge.eternal {{ background: rgba(12,163,12,0.12); color: var(--good-text); }}
  .badge.live {{ background: rgba(42,120,214,0.14); color: var(--series-1); }}
  .qbox {{
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 8px;
    padding: 12px 16px; margin: 10px 0 16px;
  }}
  .qbox ul {{ margin: 4px 0 0; padding-left: 18px; font-size: 13px; line-height: 1.65; color: var(--text-primary); }}
  .qbox li strong {{ font-weight: 600; }}
  .tag {{ display: inline-block; font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 8px; margin-left: 6px; vertical-align: middle; white-space: nowrap; }}
  .tag.data {{ background: rgba(42,120,214,0.14); color: var(--series-1); }}
  .tag.judgment {{ background: rgba(237,161,0,0.16); color: #8a5a00; }}
  .tiered-timeline {{ position: relative; margin: 22px 0 46px; }}
  .tt-axis-labels {{ display: flex; margin: 0 0 6px 132px; font-size: 10px; color: var(--text-muted); position: relative; height: 14px; }}
  .tt-axis-labels span {{ position: absolute; transform: translateX(-50%); }}
  .tt-rows {{ position: relative; }}
  .tt-today-line {{
    position: absolute; top: 0; bottom: 0; width: 1px; border-left: 1px dashed var(--series-1);
    z-index: 1;
  }}
  .tt-row {{ display: flex; align-items: center; margin-bottom: 40px; }}
  .tt-row:last-child {{ margin-bottom: 4px; }}
  .tt-game-label {{ width: 132px; flex-shrink: 0; font-size: 12.5px; font-weight: 700; padding-right: 10px; }}
  .tt-game-label .sub {{ font-weight: 400; color: var(--text-muted); font-size: 10.5px; margin-top: 1px; }}
  .tt-track {{ position: relative; flex: 1; height: 6px; background: var(--gridline); border-radius: 3px; }}
  .tt-point {{ position: absolute; top: -5px; width: 16px; height: 16px; border-radius: 50%; border: 3px solid var(--surface-1); transform: translateX(-50%); z-index: 2; }}
  .tt-point.muted {{ opacity: 0.45; }}
  .tt-label {{ position: absolute; top: 14px; transform: translateX(-50%); font-size: 10.5px; text-align: center; width: 128px; line-height: 1.35; }}
  .tt-label .d {{ font-weight: 700; color: var(--text-primary); }}
  .tt-label .t {{ color: var(--text-secondary); margin-top: 1px; }}
  .tt-continuous {{
    position: absolute; left: 0; right: 0; top: 1px; bottom: 1px; border-radius: 3px;
    background: repeating-linear-gradient(135deg, var(--series-1) 0, var(--series-1) 2px, transparent 2px, transparent 7px);
    opacity: 0.35;
  }}
  .callout {{
    background: var(--surface-1); border: 1px solid var(--border); border-left: 3px solid var(--series-1);
    border-radius: 6px; padding: 12px 16px; font-size: 13px; color: var(--text-secondary); line-height: 1.55; margin: 14px 0;
  }}
  .callout strong {{ color: var(--text-primary); }}
  .status-row {{ display: flex; gap: 12px; margin: 10px 0 18px; }}
  .status-tile {{ flex: 1; background: var(--surface-1); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; }}
  .status-tile .label {{ font-size: 10.5px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 4px; }}
  .status-tile .value {{ font-size: 15px; font-weight: 700; }}
  .funnel {{ margin: 18px 0 8px; }}
  .funnel-stage {{
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 8px;
    padding: 14px 20px; margin: 0 auto;
  }}
  .funnel-stage-head {{ display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }}
  .funnel-num {{
    width: 22px; height: 22px; border-radius: 50%; background: var(--series-1); color: white;
    font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; flex-shrink: 0;
  }}
  .funnel-stage h4 {{ margin: 0; font-size: 14px; }}
  .funnel-stage .scope {{ font-size: 11px; color: var(--text-muted); margin-left: auto; white-space: nowrap; }}
  .funnel-stage p.desc {{ font-size: 12.5px; color: var(--text-secondary); margin: 0 0 8px; line-height: 1.5; }}
  .funnel-stage ul {{ margin: 4px 0 0; padding-left: 18px; font-size: 13px; line-height: 1.6; }}
  .funnel-arrow {{ text-align: center; font-size: 18px; color: var(--text-muted); margin: 2px 0; }}
  footer {{ margin-top: 40px; padding-top: 16px; border-top: 1px solid var(--gridline); font-size: 11px; color: var(--text-muted); line-height: 1.6; }}
  @media print {{ body {{ background: white; }} .page {{ padding: 16px 8px; max-width: 100%; }} }}
</style>
</head>
<body>
<div class="page">

  <header>
    <div class="kicker">TCG Analytics &middot; Planning Document</div>
    <h1>Cross-Game Measurement Plan: Pok&eacute;mon, MTG &amp; One Piece</h1>
    <div class="meta">Drafted {TODAY} &middot; Defines what we track, why, and how often &mdash; before any data pull</div>
  </header>

  <div class="lede">
    Goal across all three games: build a repeatable signal for <strong>what to buy, what to avoid, when to buy
    (price nadir), and when to sell (target return and expected timeframe)</strong>. Each game has a different
    format structure driving collector/investment demand, so the plan and cadence differ per game. This document
    is the question set and infrastructure plan &mdash; not yet the answers.
  </div>

  <div class="tiered-timeline">
    <div class="tt-axis-labels">
      <span style="left:{OP_BLOCK1_PCT:.1f}%;">Apr 2026</span>
      <span style="left:{TODAY_PCT:.1f}%;">Today</span>
      <span style="left:{MTG_ROTATION_PCT:.1f}%;">Jan 2027</span>
      <span style="left:{OP_BLOCK2_PCT:.1f}%;">Apr 2027</span>
    </div>
    <div class="tt-rows">
      <div class="tt-today-line" style="left:calc(132px + (100% - 132px) * {TODAY_PCT/100:.4f});"></div>

      <div class="tt-row">
        <div class="tt-game-label">Pok&eacute;mon<div class="sub">era/rarity-driven</div></div>
        <div class="tt-track">
          <div class="tt-continuous"></div>
          <div class="tt-point" style="left:{TODAY_PCT:.1f}%; background:var(--series-1);"></div>
          <div class="tt-label" style="left:{TODAY_PCT:.1f}%;"><div class="d">Tracked continuously</div><div class="t">no rotation event</div></div>
        </div>
      </div>

      <div class="tt-row">
        <div class="tt-game-label">MTG<div class="sub">Standard rotation</div></div>
        <div class="tt-track">
          <div class="tt-point" style="left:{TODAY_PCT:.1f}%; background:var(--series-1);"></div>
          <div class="tt-label" style="left:{TODAY_PCT:.1f}%;"><div class="d">Today</div><div class="t">{TODAY}</div></div>
          <div class="tt-point" style="left:{MTG_ROTATION_PCT:.1f}%; background:var(--series-2);"></div>
          <div class="tt-label" style="left:{MTG_ROTATION_PCT:.1f}%;"><div class="d">Jan 2027</div><div class="t">WOE, LCI, MKM rotate out</div></div>
        </div>
      </div>

      <div class="tt-row">
        <div class="tt-game-label">One Piece<div class="sub">Block rotation</div></div>
        <div class="tt-track">
          <div class="tt-point muted" style="left:{OP_BLOCK1_PCT:.1f}%; background:var(--series-3);"></div>
          <div class="tt-label" style="left:{OP_BLOCK1_PCT:.1f}%;"><div class="d">Apr 2026</div><div class="t">Block 1 (OP01&ndash;04) rotated out</div></div>
          <div class="tt-point" style="left:{TODAY_PCT:.1f}%; background:var(--series-1);"></div>
          <div class="tt-label" style="left:{TODAY_PCT:.1f}%;"><div class="d">Today</div><div class="t">{TODAY}</div></div>
          <div class="tt-point" style="left:{OP_BLOCK2_PCT:.1f}%; background:var(--series-3);"></div>
          <div class="tt-label" style="left:{OP_BLOCK2_PCT:.1f}%;"><div class="d">Apr 2027</div><div class="t">Block 2 (OP05&ndash;08) rotates out</div></div>
        </div>
      </div>
    </div>
  </div>

  <h2><span class="game-dot" style="background:var(--series-1);"></span>1. Pok&eacute;mon TCG</h2>
  <div class="lede">
    Built: SIR/IR daily cache, Tag Team GX basket, cross-era index. Framing is
    <strong>era/rarity-driven</strong>, not rotation-driven.
  </div>

  <div class="status-row">
    <div class="status-tile"><div class="label">Watchlist</div><div class="value">~150&ndash;200 SIR/IR cards</div></div>
    <div class="status-tile"><div class="label">Price floor</div><div class="value">$15&ndash;25+</div></div>
    <div class="status-tile"><div class="label">Cadence</div><div class="value">Daily + weekly</div></div>
  </div>

  <h3>Funnel: macro &rarr; SIR basket &rarr; card-specific catalyst</h3>
  <div class="funnel">

    <div class="funnel-stage" style="max-width:100%;">
      <div class="funnel-stage-head">
        <div class="funnel-num">1</div>
        <h4>Macro &mdash; Era &amp; Set Index</h4>
        <div class="scope">~20+ SV/ME sets, 1 API call</div>
      </div>
      <ul>
        <li><strong>Which sets are performing well</strong> vs. hitting a nadir (set-level velocity/acceleration)? <span class="tag data">data</span></li>
        <li>Is SV accelerating or decelerating vs. its own pace, and vs. SWSH/Tag Team? <span class="tag data">data</span></li>
      </ul>
    </div>

    <div class="funnel-arrow">&darr;</div>

    <div class="funnel-stage" style="max-width:88%;">
      <div class="funnel-stage-head">
        <div class="funnel-num">2</div>
        <h4>SIR/IR Basket &mdash; Tiered Trends</h4>
        <div class="scope">~150&ndash;200 cards, $15&ndash;25+ floor</div>
      </div>
      <ul>
        <li><strong>Buy now:</strong> top SIR/IR singles by velocity + acceleration this week? <span class="tag data">data</span></li>
        <li><strong>Buy timing:</strong> which cards just entered the "basing" quadrant &mdash; a nadir signal? <span class="tag data">data</span></li>
        <li><strong>Concentration risk:</strong> broad-based strength, or 1&ndash;2 outliers that could reverse hard (Latias/Gengar-style)? <span class="tag data">data</span></li>
      </ul>
    </div>

    <div class="funnel-arrow">&darr;</div>

    <div class="funnel-stage" style="max-width:76%;">
      <div class="funnel-stage-head">
        <div class="funnel-num">3</div>
        <h4>Card-Specific Detail &amp; Catalysts</h4>
        <div class="scope">individual cards</div>
      </div>
      <ul>
        <li><strong>Competitive catalyst:</strong> which SIRs are tied to a deck that could break out competitively? <span class="tag judgment">judgment</span></li>
        <li style="color: var(--text-secondary); font-size: 12.5px;">
          E.g. <strong>Mega Greninja ex</strong> (ME04, $222.15) is fringe-competitive today. If that archetype
          breaks out, demand for <strong>Greninja ex SIR</strong> (SV06, $360.62) could spike past what momentum
          alone predicts &mdash; a leading indicator price data won't catch until after the fact.
        </li>
        <li style="margin-top:8px;"><strong>Open decision:</strong> stays analyst judgment for now, same as MTG Commander / OP Extra Regulation &mdash; could graduate to a real competitive meta-share tracker (e.g. a Limitless-TCG-style source) later if this signal proves valuable. <span class="tag judgment">open decision</span></li>
      </ul>
    </div>

  </div>

  <h2><span class="game-dot" style="background:var(--series-2);"></span>2. Magic: The Gathering</h2>
  <div class="lede">
    Not started. Rotation isn't imminent (Jan 2027, ~5 months out), so this doesn't need daily cadence yet.
    MTG's real long-tail demand driver is <strong>Commander</strong> &mdash; an eternal, casual-driven format that
    determines whether a card holds value after it leaves Standard.
  </div>

  <table class="plan-table">
    <thead><tr><th>Format</th><th>Rotates?</th><th>Card pool</th><th>Why it matters here</th></tr></thead>
    <tbody>
      <tr><td class="fmt">Standard</td><td><span class="badge rotates">Rotates</span></td><td>~2&ndash;3 yrs of sets + Foundations anchor</td><td>Next rotation Jan 2027 (WOE, LCI, MKM out) &mdash; the dip we're trying to time</td></tr>
      <tr><td class="fmt">Pioneer</td><td><span class="badge eternal">Eternal</span></td><td>2012&ndash;present</td><td>First eternal format a rotated card can "graduate" into &mdash; early adoption = price floor signal</td></tr>
      <tr><td class="fmt">Modern</td><td><span class="badge eternal">Eternal</span></td><td>2003&ndash;present</td><td>Broader/older pool, harder for a newly-rotated card to break in &mdash; weaker floor signal than Pioneer</td></tr>
      <tr><td class="fmt">Legacy / Vintage</td><td><span class="badge eternal">Eternal</span></td><td>All-time</td><td>Mostly power-level/reserved-list driven, low relevance to a recent rotation</td></tr>
      <tr><td class="fmt">Commander</td><td><span class="badge eternal">Eternal</span></td><td>All-time, casual-driven</td><td><strong>The biggest long-tail demand driver.</strong> Generic power + multi-color flexibility + "build-around" identity determines whether a card holds value once Standard demand disappears</td></tr>
      <tr><td class="fmt">Pauper</td><td><span class="badge eternal">Eternal</span></td><td>Commons only</td><td>Low dollar value, likely out of scope for this exercise</td></tr>
    </tbody>
  </table>

  <h3>Key questions</h3>
  <div class="qbox">
    <ul>
      <li><strong>Is it too early?</strong> Should MTG tracking start now (light, monthly) or wait until closer to Jan 2027 before escalating to daily? <span class="tag judgment">open decision</span></li>
      <li><strong>Pre-rotation softening:</strong> once tracking starts, are WOE/LCI/MKM cards already drifting down 5 months ahead of rotation, or is the market not pricing it in yet? <span class="tag data">data</span></li>
      <li><strong>Commander legs:</strong> of the cards showing weakness, which have generic power level / color flexibility that (by my own MTG judgment) should hold up in Commander regardless of Standard legality? <span class="tag judgment">judgment</span></li>
      <li><strong>Should MTG get its own basing/reversing quadrant system,</strong> timed to the Jan 2027 date, the way Pok&eacute;mon and OP have? <span class="tag judgment">open decision</span></li>
    </ul>
  </div>

  <h2><span class="game-dot" style="background:var(--series-3);"></span>3. One Piece Card Game</h2>
  <div class="lede">
    Not started, but the most time-sensitive of the three. OP's <strong>first-ever rotation</strong> happened
    April 2026 (Block 1, OP01&ndash;04) &mdash; a live, real case study with 4 months of data already, before the
    next rotation (Block 2, OP05&ndash;08) in April 2027. Extra Regulation (launched the same day as the first
    rotation) is OP's answer to Commander &mdash; the eternal format that gives a rotated card a value floor.
  </div>

  <table class="plan-table">
    <thead><tr><th>Format</th><th>Rotates?</th><th>Notes</th></tr></thead>
    <tbody>
      <tr><td class="fmt">Standard</td><td><span class="badge rotates">Rotates</span></td><td>Annual, every April, oldest block out. OP05&ndash;08 (Block 2) rotates out April 2027 &mdash; <span class="badge live">~8 months out</span></td></tr>
      <tr><td class="fmt">Extra Regulation</td><td><span class="badge eternal">Eternal</span></td><td>Launched April 2026. All cards legal minus ban list &mdash; OP's Commander analog, the floor for rotated cards</td></tr>
    </tbody>
  </table>

  <h3>Key questions</h3>
  <div class="qbox">
    <ul>
      <li><strong>OP01&ndash;04 case study (do this first):</strong> what was the actual nadir timing after the April 2026 rotation? How many months from rotation to bottom? <span class="tag data">data</span></li>
      <li>Of the OP01&ndash;04 cards that dropped, which <strong>recovered</strong> (Extra Regulation demand held) vs. which kept bleeding (no floor)? What distinguished them? <span class="tag data">data</span> + <span class="tag judgment">judgment</span></li>
      <li><strong>OP05&ndash;08 candidates:</strong> which cards are already showing negative momentum ~8 months ahead of their own rotation? <span class="tag data">data</span></li>
      <li>Of those, which have generic power / multi-leader flexibility or collector-grade rarity that should survive into Extra Regulation, by my own OPTCG judgment? <span class="tag judgment">judgment</span></li>
      <li><strong>Buy timing:</strong> same basing-quadrant signal as Pok&eacute;mon &mdash; when does a candidate's decline start decelerating? <span class="tag data">data</span></li>
      <li><strong>Sell target:</strong> 1.5&ndash;2&times; off entry price (not off a predicted nadir) &mdash; how long did that actually take for OP01&ndash;04 cards that recovered? <span class="tag data">data</span></li>
    </ul>
  </div>

  <div class="callout">
    <strong>Why OP first:</strong> it's the only game of the three with a rotation event that's both recent enough
    to have real post-rotation price data (April 2026) and far enough from the next one (April 2027) to still
    act on it. MTG's next rotation is too far out to be live yet; Pok&eacute;mon's investment thesis isn't
    rotation-driven at all. OP is the one place right now where "buy the dip, sell the recovery" is an actionable,
    measurable trade.
  </div>

  <h2><span class="game-dot" style="background:var(--series-4);"></span>4. Cross-Game Infrastructure &amp; Cadence</h2>
  <table class="plan-table">
    <thead><tr><th>Game</th><th>Cadence</th><th>Est. daily API calls</th><th>Status</th></tr></thead>
    <tbody>
      <tr><td class="fmt">Pok&eacute;mon</td><td>Daily fetch + weekly report</td><td>~250&ndash;300</td><td><span class="badge live">Built, ready to schedule</span></td></tr>
      <tr><td class="fmt">Magic: The Gathering</td><td>Monthly (light) until ~Q4 2026, then weekly</td><td>TBD</td><td>Not started &mdash; low priority until closer to Jan 2027</td></tr>
      <tr><td class="fmt">One Piece</td><td>Weekly now, escalating toward Apr 2027</td><td>TBD</td><td>Not started &mdash; first pull = OP01&ndash;04 case study</td></tr>
    </tbody>
  </table>
  <div class="lede" style="margin-top:-6px;">
    All three share one JustTCG API key (Starter Plan, 1,000 requests/day). Pok&eacute;mon's daily job alone uses
    ~25&ndash;30% of the daily budget, leaving comfortable headroom to add OP and, later, MTG without needing a
    plan upgrade.
  </div>

  <h2>5. Open Decisions Before Building</h2>
  <div class="qbox">
    <ul>
      <li>MTG cadence start date &mdash; begin light tracking now, or wait?</li>
      <li>Whether to formalize a written basing/reversing quadrant system for MTG ahead of its Jan 2027 rotation</li>
      <li>Whether the qualitative "eternal-format viability" judgment (Commander for MTG, Extra Regulation for OP) should stay analyst judgment long-term, or graduate to sourced meta/decklist data later</li>
    </ul>
  </div>

  <div class="callout">
    <strong>Recommended next step:</strong> pull the OP01&ndash;04 case study data &mdash; it's the highest-leverage
    next action since it both answers real questions today and calibrates the buy-timing/sell-timing model
    we'll reuse on OP05&ndash;08 and, eventually, MTG.
  </div>

  <footer>
    Pok&eacute;mon TCG Analytics project &middot; Planning document, no price data pulled yet &middot; Drafted {TODAY}.
  </footer>

</div>
</body>
</html>
"""

os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
with open(OUT_HTML, "w") as f:
    f.write(html)
print(f"Wrote {OUT_HTML}")
