"""
Builds the 3 era datasets (Sword & Shield / Scarlet & Violet / Mega Evolution)
for the Pokemon Chase Cards dashboard — the canonical chase-card view,
superseding the standalone "Top 10 SIR/IR" and "All SIR/IR Cards" pages.

Rarity doesn't map cleanly across eras (SWSH predates "Illustration Rare" /
"Special Illustration Rare" entirely — see fetch_swsh_chase_cards.py for why),
so each era uses the right selection for its own naming:
  - SV, ME:   all cards with rarity in {Illustration Rare, Special Illustration Rare}
  - SWSH:     top 600 cards by CURRENT price (re-ranked fresh each run — the
              underlying CSV accumulates more than 600 distinct cards over time
              as the price-ordered cutoff shifts day to day; only today's
              actual top 600 are surfaced here, same convention as the rest
              of this dashboard, not a frozen "ever been top 600" superset)

Output: three compact JSON files (date-offset + price arrays, not repeated
{date,price} objects — this is what keeps the combined page ~3MB instead of
~11MB, a bug fixed once already and worth not repeating):
  artifacts/era_sv.json, era_me.json, era_swsh.json
"""

import os
from datetime import date
import pandas as pd
import numpy as np
import json

BASE = os.path.join(os.path.dirname(__file__), "..")
SWSH_BASE = os.path.join(BASE, "..", "pokemon swsh sealed analytics")
ARTIFACTS_DIR = os.path.join(BASE, "artifacts")

ME_SETS = {
    "ME01: Mega Evolution", "ME02: Phantasmal Flames", "ME03: Perfect Order",
    "ME04: Chaos Rising", "ME05: Pitch Black", "ME: Ascended Heroes",
}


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


def compact_record(cid, sub, name, set_name, rarity, is_alt_art, tcgplayer_id):
    sub = sub.sort_values("date")
    last = sub.iloc[-1]
    prices_all = sub["price"].dropna().tolist()
    dmin, dmax = sub["date"].min(), sub["date"].max()
    dates = sub["date"].tolist()
    d0 = dates[0]
    dd = [(d - d0).days for d in dates]
    pp = [round(float(p), 2) for p in sub["price"].tolist()]
    return {
        "card_name": name,
        "set_name": set_name,
        "rarity": rarity,
        "is_alt_art": is_alt_art,
        "tcgplayer_id": int(tcgplayer_id) if tcgplayer_id and pd.notna(tcgplayer_id) else None,
        "current_price": round(float(last["price"]), 2),
        "velocity_7d_pct": velocity(prices_all, 7),
        "velocity_30d_pct": velocity(prices_all, 30),
        "accel_momentum": accel_momentum(prices_all),
        "urgency": urgency(velocity(prices_all, 7), accel_momentum(prices_all)),
        "d0": d0.strftime("%Y-%m-%d"),
        "window_last_date": dmax.strftime("%Y-%m-%d"),
        "window_days": (dmax - dmin).days + 1,
        "actual_days": sub["date"].nunique(),
        "coverage_pct": round(100 * sub["date"].nunique() / ((dmax - dmin).days + 1), 1),
        "dd": dd,
        "pp": pp,
    }


def build_sv_me():
    meta = pd.read_csv(os.path.join(BASE, "data", "card_metadata.csv"))
    tcg_map = dict(zip(meta["card_id"], meta["tcgplayer_id"]))

    hist = pd.read_parquet(os.path.join(BASE, "data", "sir_history_cache.parquet"))
    hist = hist[
        hist.rarity.isin(["Illustration Rare", "Special Illustration Rare"])
        & (hist.printing == "Holofoil")
        & (hist.condition == "Near Mint")
    ].copy()
    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.drop_duplicates(["card_id", "date"], keep="last")
    cutoff = hist["date"].max() - pd.Timedelta(days=365)

    sv, me = [], []
    for cid, sub in hist.groupby("card_id"):
        sub = sub[sub.date >= cutoff]
        if sub.empty:
            continue
        last = sub.iloc[-1]
        rec = compact_record(
            cid, sub, last["card_name"], last["set_name"], last["rarity"],
            last["rarity"] == "Special Illustration Rare", tcg_map.get(cid),
        )
        (me if last["set_name"] in ME_SETS else sv).append(rec)

    for arr in (sv, me):
        arr.sort(key=lambda x: -x["current_price"])
        for i, o in enumerate(arr, 1):
            o["rank"] = i
    return sv, me


def build_swsh(top_n=600):
    df = pd.read_parquet(os.path.join(SWSH_BASE, "data", "swsh_chase_history.parquet"))
    df = df[df.rarity != "Code Card"].copy()
    df["date"] = pd.to_datetime(df["date"])

    latest = df.sort_values("date").groupby("card_id").last().reset_index()
    top_ids = set(latest.sort_values("current_price", ascending=False).head(top_n)["card_id"])

    out = []
    for cid, sub in df[df.card_id.isin(top_ids)].groupby("card_id"):
        last = sub.sort_values("date").iloc[-1]
        rec = compact_record(
            cid, sub, last["card_name"], last["set_name"], last["rarity"],
            bool(last["is_alt_art"]), last.get("tcgplayer_id"),
        )
        out.append(rec)

    out.sort(key=lambda x: -x["current_price"])
    for i, o in enumerate(out, 1):
        o["rank"] = i
    return out


def main():
    os.makedirs(ARTIFACTS_DIR, exist_ok=True)

    sv, me = build_sv_me()
    swsh = build_swsh()

    for name, arr in [("era_sv.json", sv), ("era_me.json", me), ("era_swsh.json", swsh)]:
        path = os.path.join(ARTIFACTS_DIR, name)
        with open(path, "w") as f:
            json.dump(arr, f, separators=(",", ":"))
        missing_tcg = sum(1 for o in arr if not o["tcgplayer_id"])
        breakout = sum(1 for o in arr if o["urgency"] == "breakout")
        print(f"{name}: {len(arr)} cards, missing tcg_id={missing_tcg}, breakout={breakout}, "
              f"size={os.path.getsize(path)/1024:.0f}KB")


if __name__ == "__main__":
    main()
