"""
Regenerate the top-10 SIR/IR trendline artifact HTML from current data.

This is a pure data step — no API calls, no agent, no network. It reads the
already-refreshed local cache (sir_history_cache.parquet, sir_snapshot_cache.parquet,
card_metadata.csv) and the saved template at artifacts/sir_top10_template.html,
and writes a ready-to-publish file to artifacts/sir_top10_trends.html.

A separate, agent-driven step (publish_sir_top10.sh, invoked via `claude -p`)
is responsible for actually calling the Artifact tool to push that file live —
this script only prepares it, so the deterministic part of the pipeline stays
free, fast, and has nothing that can hallucinate or incur API usage.

Run after fetch_sir_incremental.py / fetch_card_metadata.py in the daily job.
"""

import os, re, json
import pandas as pd
import numpy as np

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
DATA_DIR = os.path.join(BASE_DIR, "data")
TEMPLATE = os.path.join(BASE_DIR, "artifacts", "sir_top10_template.html")
OUT_HTML = os.path.join(BASE_DIR, "artifacts", "sir_top10_trends.html")


def accel_momentum(prices, lookback_weeks=4):
    window = 7
    if len(prices) < window + 1:
        return None
    vels = []
    for i in range(window, len(prices)):
        a, b = prices[i], prices[i - window]
        if b and b > 0:
            vels.append((a - b) / b * 100)
    if len(vels) < 14:
        return None
    weekly = [vels[-(w * 7 + 1)] for w in range(lookback_weeks) if (w * 7 + 1) <= len(vels)]
    if len(weekly) < 2:
        return None
    return round(float(np.mean([weekly[i] - weekly[i + 1] for i in range(len(weekly) - 1)])), 4)


def velocity(prices, days):
    if len(prices) < days + 1:
        return None
    a, b = prices[-1], prices[-(days + 1)]
    if not b:
        return None
    return round((a - b) / b * 100, 2)


def urgency(v, a):
    if v is None:
        return "flat"
    if v > 1.5 and (a or 0) > 0.3:
        return "breakout"
    if v > 1.5:
        return "rising"
    if v < -1.5:
        return "declining"
    return "flat"


def main():
    meta = pd.read_csv(os.path.join(DATA_DIR, "card_metadata.csv"))
    tcg_map = dict(zip(meta["card_id"], meta["tcgplayer_id"]))

    hist = pd.read_parquet(os.path.join(DATA_DIR, "sir_history_cache.parquet"))
    hist = hist[
        hist.rarity.isin(["Illustration Rare", "Special Illustration Rare"])
        & (hist.printing == "Holofoil")
        & (hist.condition == "Near Mint")
    ].copy()
    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.drop_duplicates(["card_id", "date"], keep="last")

    snap = pd.read_parquet(os.path.join(DATA_DIR, "sir_snapshot_cache.parquet"))
    top10_ids = snap.sort_values("rank").head(10)["card_id"].tolist()

    cutoff = hist["date"].max() - pd.Timedelta(days=365)
    out = []
    for cid in top10_ids:
        sub = hist[hist.card_id == cid]
        sub = sub[sub.date >= cutoff].sort_values("date")
        if sub.empty:
            continue
        last = sub.iloc[-1]
        prices = sub["price"].dropna().tolist()
        series = [
            {"date": d.strftime("%Y-%m-%d"), "price": round(float(p), 2)}
            for d, p in zip(sub["date"], sub["price"])
            if pd.notna(p)
        ]
        dmin, dmax = sub["date"].min(), sub["date"].max()
        out.append({
            "card_id": cid,
            "card_name": last["card_name"],
            "set_name": last["set_name"],
            "card_number": str(last["card_number"]),
            "rarity": last["rarity"],
            "is_alt_art": last["rarity"] == "Special Illustration Rare",
            "tcgplayer_id": int(tcg_map[cid]) if cid in tcg_map and pd.notna(tcg_map[cid]) else None,
            "current_price": float(last["price"]),
            "velocity_7d_pct": velocity(prices, 7),
            "velocity_30d_pct": velocity(prices, 30),
            "accel_momentum": accel_momentum(prices),
            "urgency": urgency(velocity(prices, 7), accel_momentum(prices)),
            "window_first_date": dmin.strftime("%Y-%m-%d"),
            "window_last_date": dmax.strftime("%Y-%m-%d"),
            "window_days": (dmax - dmin).days + 1,
            "actual_days": sub["date"].nunique(),
            "coverage_pct": round(100 * sub["date"].nunique() / ((dmax - dmin).days + 1), 1),
            "series": series,
        })

    for i, o in enumerate(out, 1):
        o["rank"] = i

    missing_tcg = [o["card_name"] for o in out if not o["tcgplayer_id"]]
    if missing_tcg:
        print(f"WARNING: missing tcgplayer_id for: {missing_tcg}")

    data_json = json.dumps(out, separators=(",", ":"))

    template = open(TEMPLATE).read()
    html = template.replace("const DATA = __DATA_JSON__;", f"const DATA = {data_json};")
    assert "__DATA_JSON__" not in html, "placeholder substitution failed"
    assert html.count("{") == html.count("}"), "brace mismatch after substitution"

    open(OUT_HTML, "w").write(html)
    print(f"Wrote {OUT_HTML} ({len(html)/1024:.1f} KB, {len(out)} cards, "
          f"data through {hist['date'].max().date()})")


if __name__ == "__main__":
    main()
