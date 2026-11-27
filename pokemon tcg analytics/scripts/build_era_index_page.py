"""
Builds artifacts/era_index.html — "is the dip ending?" view of the era indexes
(data/era_index.parquet from build_era_index.py). Pure Python, no API calls.

Bottom checklist per era, calibrated on the one completed dip in the data
(SV, peak 2025-10-11 -> trough 2026-01-01, -21% over 82 days). At that bottom:
trending-up share (L30D) crossed 30% on the trough day, 50% ten days later, the index retook its
20-day average 13 days after, and the 20d average crossed the 50d 35 days after.
"""

import json
import os

import pandas as pd

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ART = os.path.join(BASE, "artifacts")
IDX = os.path.join(BASE, "data", "era_index.parquet")
OUT = os.path.join(ART, "era_index.html")

ERAS = ["SWSH", "SV", "ME"]
ERA_NAME = {"SWSH": "Sword & Shield", "SV": "Scarlet & Violet", "ME": "Mega Evolution"}
SERIES = ["vw_seasoned", "ew_seasoned", "vw", "ew"]


def r1(v):
    return None if pd.isna(v) else round(float(v), 1)


def era_payload(g):
    g = g.sort_values("date").reset_index(drop=True)
    v = g["vw_seasoned"]
    last = g.iloc[-1]
    peak_i = v.idxmax()
    pace = lambda a, b: r1((v.iloc[a] / v.iloc[b] - 1) * 100) if len(v.dropna()) > -b else None
    return {
        "dates": g["date"].dt.strftime("%Y-%m-%d").tolist(),
        **{s: [r1(x) for x in g[s]] for s in SERIES},
        "breadth": [r1(x) for x in g["pct_above_ma30"].rolling(7, min_periods=4).mean()],
        "stats": {
            "peak_date": g.loc[peak_i, "date"].strftime("%Y-%m-%d"),
            "days_since_peak": int((last["date"] - g.loc[peak_i, "date"]).days),
            "drawdown": r1(last["drawdown_pct"]),
            "pace30": pace(-1, -31), "pace30_prior": pace(-31, -61),
            "breadth": r1(last["pct_above_ma30"]),
            "breadth_min": r1(g.loc[peak_i:, "pct_above_ma30"].min()),
            "n_cards": int(last["n_seasoned"]),
            "complete_days": len(g), "span_days": int((g["date"].max() - g["date"].min()).days) + 1,
            "checks": [
                ["Trending up share (L30D) above 30%", bool(last["pct_above_ma30"] > 30)],
                ["Trending up share (L30D) above 50%", bool(last["pct_above_ma30"] > 50)],
                ["Index above its 20-day avg", bool(last["vw_seasoned"] > last["ma20"])],
                ["20-day avg above 50-day avg", bool(last["ma20"] > last["ma50"])],
            ],
        },
    }


def main():
    df = pd.read_parquet(IDX)
    data = {e: era_payload(df[df["era"] == e]) for e in ERAS}
    asof = df["date"].max().strftime("%b %-d, %Y")
    css = open(os.path.join(ART, "_base_style.css")).read()
    html = TEMPLATE.replace("__BASE_CSS__", css).replace("__ASOF__", asof) \
                   .replace("__DATA__", json.dumps(data, separators=(",", ":"))) \
                   .replace("__NAMES__", json.dumps(ERA_NAME))
    open(OUT, "w").write(html)
    print(f"Wrote {OUT} ({len(html) / 1024:.0f} KB)")


TEMPLATE = r"""<title>Pokemon Era Indexes</title>
<style>
__BASE_CSS__
.viz-root{--s-SWSH:#2a78d6;--s-SV:#eb6834;--s-ME:#1baf7a}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz-root{--s-SWSH:#3987e5;--s-SV:#d95926;--s-ME:#199e70}}
:root[data-theme="dark"] .viz-root{--s-SWSH:#3987e5;--s-SV:#d95926;--s-ME:#199e70}
.era-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin:14px 0 18px}
.era-card{border:1px solid var(--border);border-radius:8px;padding:12px 14px;background:var(--surface-1)}
.era-card h3{margin:0 0 8px;font-size:13.5px;display:flex;align-items:center;gap:7px;color:var(--text-primary)}
.swatch{width:10px;height:10px;border-radius:3px;display:inline-block}
.kv{display:grid;grid-template-columns:1fr auto;gap:3px 10px;font-size:12.5px;color:var(--text-secondary)}
.kv b{color:var(--text-primary);font-variant-numeric:tabular-nums;text-align:right}
.neg{color:var(--critical)!important}.pos{color:var(--good)!important}
.checks{margin:9px 0 0;padding:8px 0 0;border-top:1px solid var(--gridline);list-style:none;font-size:12px;color:var(--text-secondary)}
.checks li{display:flex;gap:6px;padding:1px 0}
.verdict{margin-top:8px;font-size:12px;font-weight:600}
.chart-box{border:1px solid var(--border);border-radius:8px;padding:12px 14px 8px;background:var(--surface-1);margin-bottom:14px;position:relative}
.chart-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px;margin-bottom:6px}
.chart-head h2{font-size:13.5px;margin:0;color:var(--text-primary)}
.chart-head .sub{font-size:11.5px;color:var(--text-muted)}
.lgd{display:flex;gap:12px;font-size:12px;color:var(--text-secondary);margin-left:auto}
.lgd span{display:inline-flex;align-items:center;gap:5px}
.seg{display:inline-flex;border:1px solid var(--border);border-radius:6px;overflow:hidden}
.seg button{background:none;border:0;padding:4px 10px;font:inherit;font-size:12px;color:var(--text-secondary);cursor:pointer}
.seg button.on{background:var(--muted-bg);color:var(--text-primary);font-weight:600}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:12px;color:var(--text-muted);margin:4px 0 12px}
svg.big{width:100%;height:auto;display:block}
.ref{stroke:var(--baseline);stroke-dasharray:3 3}
.ref-label{fill:var(--text-muted);font-size:10px}
.xh{stroke:var(--baseline);stroke-width:1}
.tip{position:absolute;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:6px;padding:6px 8px;font-size:11.5px;color:var(--text-secondary);box-shadow:0 2px 8px rgba(0,0,0,.15);display:none;white-space:nowrap}
.tip b{color:var(--text-primary)}
.notes{font-size:12px;color:var(--text-secondary);line-height:1.5}
.notes li{margin-bottom:3px}
</style>
<div class="viz-root">
  <div class="page-head">
    <h1>Pokemon era indexes — is the dip ending?</h1>
    <p>Daily raw (NM) price index per era, chain-linked from every tracked card's history. Base 100 at each series' start. As of __ASOF__.</p>
  </div>
  <div class="era-grid" id="eraGrid"></div>
  <div class="controls">
    <span>Weighting</span><div class="seg" id="segW"><button data-v="vw" class="on">Value</button><button data-v="ew">Equal</button></div>
    <span>Cards</span><div class="seg" id="segS"><button data-v="_seasoned" class="on">Seasoned (90d+)</button><button data-v="">All</button></div>
  </div>
  <div class="chart-box">
    <div class="chart-head"><h2>Price index</h2><span class="sub" id="idxSub"></span><div class="lgd" id="lgd1"></div></div>
    <svg class="big" id="c1" viewBox="0 0 900 300"></svg>
    <div class="tip" id="tip1"></div>
  </div>
  <div class="chart-box">
    <div class="chart-head"><h2>Trending up share (L30D)</h2><span class="sub">% of cards priced above their own 30-day average · seasoned cards · 7-day avg · above 50% = most cards recovering</span><div class="lgd" id="lgd2"></div></div>
    <svg class="big" id="c2" viewBox="0 0 900 200"></svg>
    <div class="tip" id="tip2"></div>
  </div>
  <div class="callout"><span class="ic">ⓘ</span><div class="bd notes"><ul style="margin:0;padding-left:16px">
    <li><b>Bottom checklist</b> is calibrated on the one finished dip in this data: SV peaked Oct 11 2025 and bottomed Jan 1 2026 (−21% over 82 days). At that bottom the trending up share (L30D) crossed 30% the same day and 50% ten days later; the index retook its 20-day average 13 days later; the 20/50-day cross came 35 days later. One past dip is a thin template — treat it as a pattern to watch, not a forecast.</li>
    <li><b>Seasoned</b> drops cards with under 90 days of history, so new-set hype decay (each ME release) doesn't read as a market-wide dip. <b>Value</b> weights by price (capped at 5% per card); <b>Equal</b> is a 10%-trimmed average move — how the typical card did.</li>
    <li><b>SWSH is flattered:</b> its tracked list keeps the top 600 by current price, so cards that fall out stop being tracked (843 → ~600 since September). Treat SWSH strength as an upper bound.</li>
    <li><b>Complete days only:</b> a day is plotted only if every card tracked at that point has a price that day (<span id="covNote"></span>). Each card's move runs from one complete day to the next.</li>
    <li>Raw prices are JustTCG NM (TCGplayer-derived). Single-day moves beyond ±40% are dropped as data errors.</li>
  </ul></div></div>
</div>
<script>
const D=__DATA__, NAMES=__NAMES__, ERAS=["SWSH","SV","ME"];
const col=e=>`var(--s-${e})`;
const fmtD=s=>new Date(s+'T00:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'});
const pct=v=>v==null?'—':(v>0?'+':'')+v.toFixed(1)+'%';
let W='vw',S='_seasoned';

document.getElementById('eraGrid').innerHTML=ERAS.map(e=>{
  const s=D[e].stats, met=s.checks.filter(c=>c[1]).length;
  const verdict=met===0?['Still falling — no bottom signals yet','neg']:met<3?['Early signs — not confirmed','']:['Bottoming signals confirmed','pos'];
  const decel=s.pace30!=null&&s.pace30_prior!=null&&s.pace30>s.pace30_prior;
  return `<div class="era-card"><h3><span class="swatch" style="background:${col(e)}"></span>${NAMES[e]}</h3>
  <div class="kv">
    <span>From peak (${fmtD(s.peak_date)})</span><b class="${s.drawdown<0?'neg':''}">${pct(s.drawdown)}</b>
    <span>Days since peak</span><b>${s.days_since_peak}</b>
    <span>Last 30d / prior 30d</span><b>${pct(s.pace30)} / ${pct(s.pace30_prior)}</b>
    <span>Trending up share (L30D) now (low since peak)</span><b>${s.breadth.toFixed(0)}% (${s.breadth_min.toFixed(0)}%)</b>
  </div>
  <ul class="checks">${s.checks.map(c=>`<li>${c[1]?'✅':'⬜'} ${c[0]}</li>`).join('')}</ul>
  <div class="verdict ${verdict[1]}">${verdict[0]}${decel&&met===0?' · decline slowing':''}</div></div>`;
}).join('');

function legend(id){document.getElementById(id).innerHTML=ERAS.map(e=>`<span><span class="swatch" style="background:${col(e)}"></span>${e}</span>`).join('');}
legend('lgd1');legend('lgd2');
document.getElementById('covNote').textContent=ERAS.map(e=>`${e} ${D[e].stats.complete_days} of ${D[e].stats.span_days} days`).join(' · ');

function ticks(lo,hi,n){const r=hi-lo||1,raw=r/n,m=Math.pow(10,Math.floor(Math.log10(raw))),k=raw/m,st=(k<1.5?1:k<3?2:k<7?5:10)*m;
  const out=[];for(let v=Math.ceil(lo/st)*st;v<=hi+1e-9;v+=st)out.push(+v.toFixed(6));return out;}

function draw(svgId,tipId,key,H,refs,fmtV){
  const svg=document.getElementById(svgId), tip=document.getElementById(tipId);
  const P={l:44,r:84,t:10,b:22}, Wd=900, pw=Wd-P.l-P.r, ph=H-P.t-P.b;
  const all=ERAS.flatMap(e=>D[e].dates.map((d,i)=>({e,d,v:key(e)[i]}))).filter(p=>p.v!=null);
  const t0=Math.min(...all.map(p=>+new Date(p.d))), t1=Math.max(...all.map(p=>+new Date(p.d)));
  let lo=Math.min(...all.map(p=>p.v),...refs), hi=Math.max(...all.map(p=>p.v),...refs);
  const yt=ticks(lo,hi,4); lo=Math.min(lo,yt[0]); hi=Math.max(hi,yt[yt.length-1]);
  const X=d=>P.l+(+new Date(d)-t0)/(t1-t0)*pw, Y=v=>P.t+(1-(v-lo)/(hi-lo))*ph;
  let g='';
  yt.forEach(v=>{g+=`<line class="gridline" x1="${P.l}" x2="${P.l+pw}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis-label" x="${P.l-6}" y="${Y(v)+3}" text-anchor="end">${fmtV(v)}</text>`;});
  for(let d=new Date(t0);d<=t1;d.setMonth(d.getMonth()+1)){d.setDate(1);if(+d<t0)continue;
    const m=d.getMonth(); if(m%2) continue;
    g+=`<text class="axis-label" x="${X(d.toISOString().slice(0,10))}" y="${H-6}" text-anchor="middle">${d.toLocaleDateString('en-US',{month:'short'})}${m===0?" '"+String(d.getFullYear()).slice(2):''}</text>`;}
  refs.forEach(r=>{g+=`<line class="ref" x1="${P.l}" x2="${P.l+pw}" y1="${Y(r)}" y2="${Y(r)}"/><text class="ref-label" x="${P.l+4}" y="${Y(r)-3}">${fmtV(r)}</text>`;});
  const ends=[];
  ERAS.forEach(e=>{const v=key(e),ds=D[e].dates;let path='',pen=false;
    ds.forEach((d,i)=>{if(v[i]==null){pen=false;return;}path+=(pen?'L':'M')+X(d).toFixed(1)+','+Y(v[i]).toFixed(1);pen=true;});
    g+=`<path d="${path}" fill="none" stroke="${col(e)}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    const li=v.length-1; if(v[li]!=null){g+=`<circle cx="${X(ds[li])}" cy="${Y(v[li])}" r="5" fill="var(--surface-1)"/><circle cx="${X(ds[li])}" cy="${Y(v[li])}" r="3.5" fill="${col(e)}"/>`;
      ends.push({e,x:X(ds[li]),y:Y(v[li]),t:`${e} ${fmtV(v[li])}`});}
  });
  ends.sort((a,b)=>a.y-b.y).forEach((p,i,a)=>{if(i&&p.y-a[i-1].y<13)p.y=a[i-1].y+13;});
  ends.forEach(p=>{g+=`<text x="${p.x+9}" y="${p.y+4}" style="fill:var(--text-secondary);font-size:11px;font-weight:600">${p.t}</text>`;});
  g+=`<line class="xh" id="${svgId}x" y1="${P.t}" y2="${P.t+ph}" style="display:none"/><rect x="${P.l}" y="${P.t}" width="${pw}" height="${ph}" fill="transparent" id="${svgId}hit"/>`;
  svg.innerHTML=g;
  const hit=document.getElementById(svgId+'hit'), xh=document.getElementById(svgId+'x');
  const ref=D.SV.dates.length>=D.SWSH.dates.length?'SV':'SWSH';
  hit.onmousemove=ev=>{const b=svg.getBoundingClientRect(), sx=(ev.clientX-b.left)/b.width*Wd;
    const t=t0+(sx-P.l)/pw*(t1-t0), day=new Date(t).toISOString().slice(0,10);
    xh.setAttribute('x1',sx);xh.setAttribute('x2',sx);xh.style.display='';
    const rows=ERAS.map(e=>{const i=D[e].dates.indexOf(day),v=i<0?null:key(e)[i];
      return v==null?'':`<div><span class="swatch" style="background:${col(e)}"></span> ${e} <b>${fmtV(v)}</b></div>`;}).join('');
    if(!rows){tip.style.display='none';return;}
    tip.innerHTML=`<div style="margin-bottom:3px">${fmtD(day)}</div>${rows}`;tip.style.display='block';
    const px=(ev.clientX-svg.parentElement.getBoundingClientRect().left);
    tip.style.left=(px+14+tip.offsetWidth>svg.parentElement.clientWidth?px-tip.offsetWidth-14:px+14)+'px';tip.style.top='48px';};
  hit.onmouseleave=()=>{tip.style.display='none';xh.style.display='none';};
}
function render(){
  draw('c1','tip1',e=>D[e][W+S],300,[100],v=>v.toFixed(0));
  document.getElementById('idxSub').textContent=(W==='vw'?'value-weighted':'equal-weighted')+' · '+(S?'seasoned cards (90d+ history)':'all cards incl. new releases');
}
draw('c2','tip2',e=>D[e].breadth,200,[30,50],v=>v.toFixed(0)+'%');
render();
[['segW',v=>W=v],['segS',v=>S=v]].forEach(([id,set])=>document.querySelectorAll(`#${id} button`).forEach(b=>b.onclick=()=>{
  document.querySelectorAll(`#${id} button`).forEach(x=>x.classList.toggle('on',x===b));set(b.dataset.v);render();}));
</script>
"""

if __name__ == "__main__":
    main()
