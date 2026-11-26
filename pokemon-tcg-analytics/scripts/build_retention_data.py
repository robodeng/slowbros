"""
Builds the data for the Post-Release Price Retention artifact — cohort
retention curves showing how much of release-day price chase cards keep,
month by month, for the sets we actually observed from their release date.

Only sets with release_ts inside our local data window qualify ("release-
observed"). Release dates are imported from fetch_sir_incremental.py's
SET_RELEASE_TS rather than duplicated here — that's the one place this
project's release-date corrections live (e.g. ME05 Pitch Black is anchored
to 2026-07-17, its real street date, not the 2026-07-12 presale rows still
sitting in the raw cache — see that file's comment for why). Using the per-
set release date as the retention curve's own t0 cutoff is what keeps those
presale rows out of the curve without needing to clean the raw cache.

Sets joined long after their release (e.g. Black Bolt / White Flare, added
270 days post-release) are excluded from the curve itself — they can't show
a release-window decline we never observed — but still contribute to the
market-adjustment factor below, same as any other mid-life set.
"""

import os
import sys
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import json

BASE = os.path.join(os.path.dirname(__file__), "..")
ARTIFACTS_DIR = os.path.join(BASE, "artifacts")

sys.path.insert(0, os.path.dirname(__file__))
from fetch_sir_incremental import SET_RELEASE_TS  # noqa: E402

MAX_MONTHS = 13


def release_observed_sets(hist):
    """A set is release-observed if our local data's first observation for it
    lands within ~21 days of its known release date — i.e. we were actually
    tracking it from the start, not joined mid-life."""
    out = {}
    for set_id, rel_ts in SET_RELEASE_TS.items():
        sub = hist[hist.set_id == set_id]
        if sub.empty:
            continue
        rel_date = datetime.fromtimestamp(rel_ts, tz=timezone.utc).replace(tzinfo=None)
        first_obs = sub["date"].min()
        lag_days = (first_obs - rel_date).days
        if lag_days <= 21:
            out[set_id] = (sub["set_name"].iloc[0], rel_date)
    return out


def build_market_factor(hist, release_observed_ids):
    """Median weekly log-return across every MID-life card (not release-
    observed) — contains no release-window decay by construction, so it
    isolates the macro market move to subtract out of the release-observed
    curves below."""
    mid = hist[~hist.set_id.isin(release_observed_ids)]
    piv = mid.pivot_table(index="date", columns="card_id", values="price")
    return np.log(piv).diff().median(axis=1).fillna(0).cumsum()


def curve_for(sub, t0, mkt, max_months=MAX_MONTHS):
    piv = sub.pivot_table(index="date", columns="card_id", values="price")
    piv = piv[piv.index >= t0]
    if len(piv) == 0:
        return {}
    lp = np.log(piv)
    lp = lp.sub(mkt.reindex(lp.index).ffill().bfill().fillna(0), axis=0)
    rel = lp.sub(lp.iloc[0], axis=1)
    out = {}
    for m in range(max_months):
        tgt = t0 + pd.Timedelta(days=30 * m)
        seg = rel.loc[:tgt]
        if len(seg) == 0 or tgt > rel.index.max():
            continue
        v = seg.iloc[-1].dropna()
        if len(v) == 0:
            continue
        out[m] = {
            "p50": round(float(np.exp(v.median()) * 100), 1),
            "lo": round(float(np.exp(v.min()) * 100), 1),
            "hi": round(float(np.exp(v.max()) * 100), 1),
            "n": int(len(v)),
        }
    return out


def raw_curve_for(sub, t0, max_months=MAX_MONTHS):
    """Same as curve_for but without the market adjustment — what you'd
    actually have experienced, release-decay and market moves combined."""
    piv = sub.pivot_table(index="date", columns="card_id", values="price")
    piv = piv[piv.index >= t0]
    if len(piv) == 0:
        return {}
    lp = np.log(piv)
    rel = lp.sub(lp.iloc[0], axis=1)
    out = {}
    for m in range(max_months):
        tgt = t0 + pd.Timedelta(days=30 * m)
        seg = rel.loc[:tgt]
        if len(seg) == 0 or tgt > rel.index.max():
            continue
        v = seg.iloc[-1].dropna()
        if len(v) == 0:
            continue
        out[m] = {"p50": round(float(np.exp(v.median()) * 100), 1), "n": int(len(v))}
    return out


def main():
    hist = pd.read_parquet(os.path.join(BASE, "data", "sir_history_cache.parquet"))
    hist = hist[
        hist.rarity.isin(["Illustration Rare", "Special Illustration Rare"])
        & (hist.printing == "Holofoil")
        & (hist.condition == "Near Mint")
    ].copy()
    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.drop_duplicates(["card_id", "date"], keep="last")

    rel_sets = release_observed_sets(hist)
    print(f"Release-observed sets: {len(rel_sets)}")
    for sid, (name, rel_date) in sorted(rel_sets.items(), key=lambda x: x[1][1]):
        age = (hist["date"].max() - rel_date).days
        print(f"  {name:<28} released {rel_date.date()}  (age {age}d)")

    mkt = build_market_factor(hist, set(rel_sets.keys()))

    sets_out = {}
    for sid, (name, rel_date) in rel_sets.items():
        sub = hist[hist.set_id == sid]
        sets_out[name] = {
            "era": "ME" if sid.startswith("me") else "SV",
            "release_date": rel_date.strftime("%Y-%m-%d"),
            "age_days": int((hist["date"].max() - rel_date).days),
            "cards": int(sub["card_id"].nunique()),
            "curve_adj": curve_for(sub, rel_date, mkt),
            "curve_raw": raw_curve_for(sub, rel_date),
        }
        # IR vs SIR split for this set
        for rarity, label in [("Illustration Rare", "IR"), ("Special Illustration Rare", "SIR")]:
            sub_r = sub[sub.rarity == rarity]
            if not sub_r.empty:
                sets_out[name][f"curve_adj_{label}"] = curve_for(sub_r, rel_date, mkt)

    # Pooled cohort median (adjusted) across all release-observed sets
    pooled = {}
    for m in range(MAX_MONTHS):
        vals = [sets_out[n]["curve_adj"][m]["p50"] for n in sets_out if m in sets_out[n]["curve_adj"]]
        if vals:
            pooled[m] = {"p50": round(float(np.median(vals)), 1),
                         "lo": round(float(np.min(vals)), 1),
                         "hi": round(float(np.max(vals)), 1),
                         "n_sets": len(vals)}

    # Pooled IR vs SIR
    by_rarity = {}
    for label in ["IR", "SIR"]:
        key = f"curve_adj_{label}"
        pl = {}
        for m in range(MAX_MONTHS):
            vals = [sets_out[n][key][m]["p50"] for n in sets_out if key in sets_out[n] and m in sets_out[n][key]]
            if vals:
                pl[m] = {"p50": round(float(np.median(vals)), 1), "n_sets": len(vals)}
        by_rarity[label] = pl

    out = {
        "as_of": str(hist["date"].max().date()),
        "n_release_observed_sets": len(rel_sets),
        "sets": sets_out,
        "pooled": pooled,
        "by_rarity": by_rarity,
    }

    os.makedirs(ARTIFACTS_DIR, exist_ok=True)
    path = os.path.join(ARTIFACTS_DIR, "retention_data.json")
    with open(path, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"\nWrote {path}")
    print(f"Pooled adjusted retention: {({m: v['p50'] for m, v in pooled.items()})}")


if __name__ == "__main__":
    main()
