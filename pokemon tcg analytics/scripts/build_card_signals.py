"""
Per-card signals for the chase-cards dashboard and weekly picks. No API calls.
Output: data/card_signals.parquet (one row per card_id; SV, ME and SWSH).

  ret_1m / ret_3m        card % change vs ~30 / ~91 days ago (7-day avg price)
  rs_1m / rs_3m          relative strength: card return minus its era index return (pct points)
  pct_below_high         % below its 52-week high (7-day avg)
  range_pos_1y           where today sits in its 1-year low-high range (0 = at low, 100 = at high)
  gap_ma90               % above/below its own 90-day average
  vol_30d                30-day volatility: std of daily log returns, in %
  max_dd_1y              worst peak-to-trough fall within the last year, in %
  days_since_release     from the set's release date; stage = launch (<60d) / decay / seasoned
  nadir_*                the card's low (7-day median) since release, from the same rules as
                         time_to_bottom_eda.py: a low is "confirmed" once it is >= 30 days old
                         and the price has rebounded >= 10% off it.
  expected_nadir_day     reference "typical bottom day": median release-to-low day among cards in
                         the same set that HAVE confirmed a bottom (>= 5 of them), else the era's.
                         Rough guide, biased early (quick bottomers confirm first). A Kaplan-Meier
                         median isn't usable yet: as of 2026-11 fewer than half the cards in every
                         set except ME01 have confirmed a bottom (launch decay ran into the 2026
                         correction). Older sets (released before tracking): days since tracked low.
"""

import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_sir_incremental import SET_RELEASE_TS            # noqa: E402
from time_to_bottom_eda import REBOUND, MIN_AGE_OF_LOW  # noqa: E402
from _eras import load_vintage  # noqa: E402

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SWSH_HIST = os.path.join(BASE, "..", "pokemon swsh sealed analytics", "data", "swsh_chase_history.parquet")
OUT = os.path.join(BASE, "data", "card_signals.parquet")
LAUNCH_DAYS = 60
MIN_CONFIRMED_FOR_REF = 5


def release_dates():
    # SET_RELEASE_TS stores release-day midnight UTC + 1 day (see _ts()), so step back a day
    rel = {s: pd.Timestamp(datetime.fromtimestamp(t - 86400, tz=timezone.utc).date())
           for s, t in SET_RELEASE_TS.items()}
    for s in json.load(open(os.path.join(BASE, "data", "pokemon_sets.json"))):   # SWSH etc.
        if s.get("id") not in rel and s.get("release_date"):
            rel[s["id"]] = pd.Timestamp(s["release_date"][:10])
    return rel


def load():
    sv = pd.read_parquet(os.path.join(BASE, "data", "sir_history_cache.parquet"),
                         columns=["card_id", "set_id", "rarity", "printing", "condition", "date", "price"])
    sv = sv[sv["rarity"].isin(["Illustration Rare", "Special Illustration Rare"]) & (sv["printing"] == "Holofoil")]
    sv["era"] = np.where(sv["card_id"].str.startswith("pokemon-me"), "ME", "SV")
    sw = pd.read_parquet(SWSH_HIST, columns=["card_id", "set_id", "rarity", "condition", "date", "price"])
    sw = sw[sw["rarity"] != "Code Card"]
    sw["era"] = "SWSH"
    # Vintage / older eras: released long before tracking, so nadir = tracked low
    vt = load_vintage(["card_id", "set_id", "rarity", "era", "date", "price"]).assign(condition="Near Mint")
    df = pd.concat([sv, sw, vt], ignore_index=True)
    df = df[(df["condition"] == "Near Mint") & (df["price"] > 0)]
    df["date"] = pd.to_datetime(df["date"])
    return df.drop_duplicates(["card_id", "date"], keep="last").sort_values(["card_id", "date"])


def pct_vs(s, days):
    prior = s[s.index <= s.index[-1] - pd.Timedelta(days=days)]
    return (s.iloc[-1] / prior.iloc[-1] - 1) * 100 if len(prior) else np.nan


def era_returns():
    r = pd.read_parquet(os.path.join(BASE, "data", "era_index.parquet"))
    out = {}
    for era, g in r.groupby("era"):
        s = g.set_index("date")["index_ma7"].dropna()
        out[era] = {30: pct_vs(s, 30), 91: pct_vs(s, 91)}
    return out


def main():
    df = load()
    rel = release_dates()
    era_ret = era_returns()
    rows = []
    for cid, g in df.groupby("card_id"):
        g = g.set_index("date")
        p = g["price"]
        if len(p) < 10:
            continue
        sm = p.rolling(7, min_periods=3).mean()          # 7-day avg for returns / levels
        end = p.index[-1]
        yr = sm[sm.index >= end - pd.Timedelta(days=365)].dropna()
        lr = np.log(p).diff().dropna()
        era, set_id = g["era"].iloc[0], g["set_id"].iloc[0]
        r0 = rel.get(set_id)
        # nadir on 7-day median since release (or since tracking began for older sets)
        med = p.rolling(7, min_periods=3).median().dropna()
        observed = r0 is not None and p.index[0] <= r0 + pd.Timedelta(days=7)
        if observed:
            med = med[med.index >= r0]
        t_low = med.idxmin()
        low = med.min()
        confirmed = (end - t_low).days >= MIN_AGE_OF_LOW and med.iloc[-1] >= low * (1 + REBOUND)
        ret1, ret3 = pct_vs(sm.dropna(), 30), pct_vs(sm.dropna(), 91)
        rows.append({
            "card_id": cid, "era": era, "set_id": set_id,
            "ret_1m": ret1, "ret_3m": ret3,
            "rs_1m": ret1 - era_ret.get(era, {}).get(30, np.nan),
            "rs_3m": ret3 - era_ret.get(era, {}).get(91, np.nan),
            "pct_below_high": (yr.iloc[-1] / yr.max() - 1) * 100,
            "range_pos_1y": (yr.iloc[-1] - yr.min()) / (yr.max() - yr.min()) * 100 if yr.max() > yr.min() else np.nan,
            "gap_ma90": (p.iloc[-1] / p[p.index >= end - pd.Timedelta(days=90)].mean() - 1) * 100,
            "vol_30d": lr[lr.index >= end - pd.Timedelta(days=30)].std() * 100,
            "max_dd_1y": (yr / yr.cummax() - 1).min() * 100,
            "release": r0, "days_since_release": (end - r0).days if r0 is not None else np.nan,
            "release_observed": observed,
            "nadir_date": t_low, "nadir_price": low, "nadir_confirmed": bool(confirmed),
            "days_since_nadir": (end - t_low).days,
            "nadir_day": (t_low - r0).days if observed else np.nan,
        })
    out = pd.DataFrame(rows)

    # Reference bottom day: median release->low day of confirmed bottoms, by set, else era
    conf = out[out["release_observed"] & out["nadir_confirmed"]]
    by_set = {k: v["nadir_day"].median() for k, v in conf.groupby("set_id") if len(v) >= MIN_CONFIRMED_FOR_REF}
    by_era = {k: v["nadir_day"].median() for k, v in conf.groupby("era") if len(v) >= MIN_CONFIRMED_FOR_REF}
    def expected(r):
        if not r["release_observed"]:
            return np.nan, None
        if r["set_id"] in by_set:
            return by_set[r["set_id"]], "set"
        if r["era"] in by_era:
            return by_era[r["era"]], "era"
        return np.nan, None
    exp = out.apply(expected, axis=1, result_type="expand")
    out["expected_nadir_day"], out["expected_src"] = exp[0], exp[1]
    out["days_to_expected_nadir"] = out["expected_nadir_day"] - out["days_since_release"]
    out["stage"] = np.select(
        [out["days_since_release"] < LAUNCH_DAYS,
         out["release_observed"] & ~out["nadir_confirmed"],
         out["days_since_release"].notna()],
        ["launch", "decay", "seasoned"], default="unknown")
    out.loc[out["nadir_confirmed"], "stage"] = "seasoned"

    out.to_parquet(OUT, index=False)
    print(f"card signals: {len(out)} cards | release-observed {int(out['release_observed'].sum())} | "
          f"confirmed bottoms {int(out['nadir_confirmed'].sum())}")
    print("reference bottom day — by era:", {k: round(v) for k, v in by_era.items()})
    print("by set:", {k: round(v) for k, v in sorted(by_set.items())})
    print(out.groupby("era")[["rs_1m", "pct_below_high", "range_pos_1y", "vol_30d", "max_dd_1y"]].median().round(1))


if __name__ == "__main__":
    main()
