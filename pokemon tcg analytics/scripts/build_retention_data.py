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
from build_card_signals import release_dates, SWSH_HIST  # noqa: E402  (SV + SWSH release dates)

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


def vw_pct(p0, pm, log_adj=0.0):
    """Value-weighted retention: total price of the cards priced at both points now vs at
    the base, in %, optionally minus a market move (log). Used for the page's curves since
    2026-11-27: a median-card curve let bulk $3-6 IRs dominate (Temporal Forces showed ~200%
    at M12 while its $40-130 SIRs fell to ~78%)."""
    ok = p0.notna() & pm.notna() & (p0 > 0)
    if not ok.any():
        return None
    return round(float(pm[ok].sum() / p0[ok].sum() * np.exp(-log_adj) * 100), 1)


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
        m_off = float(mkt.reindex([seg.index[-1], piv.index[0]]).ffill().bfill().fillna(0).diff().iloc[-1])
        out[m] = {
            "vw": vw_pct(piv.iloc[0], piv.loc[:tgt].ffill().iloc[-1], m_off),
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
        out[m] = {"vw": vw_pct(piv.iloc[0], piv.loc[:tgt].ffill().iloc[-1]),
                  "p50": round(float(np.exp(v.median()) * 100), 1), "n": int(len(v))}
    return out


PC_HIST = os.path.join(BASE, "psa", "data", "pc_monthly_history.parquet")
SWSH_FROZEN = os.path.join(BASE, "..", "pokemon swsh sealed analytics", "data", "swsh_frozen_top600.csv")
# Eras whose PriceCharting curves go on the page. SWSH is built (and printed) but held back:
# over Nov 2025 -> Nov 2026 PriceCharting's SWSH set moves were ~half of JustTCG's (SV: ~0.9x,
# corr 0.97), so SWSH launch curves would likely understate drops. Add "SWSH" once accepted.
PC_CURVE_ERAS = {"SV", "SWSH"}   # SWSH accepted by the user 2026-11-27
PC_MIDLIFE_MONTHS = 9      # market factor uses cards whose set is at least this old
PC_MIN_CARDS = 5


def pc_monthly_curves(era, meta, release, skip_set_ids, as_of):
    """Launch curves for `era` sets we didn't observe from release, from PriceCharting's monthly
    ungraded price (psa/scripts/fetch_pc_history.py). Month k = k-th calendar month after the
    release month (k=0 = release month), as % of the release-month price, median across cards.
    Market-adjusted: minus the median monthly move of the era's mid-life cards (sets >= 9 months
    old; 0 while no set is that old yet, e.g. SWSH in 2020).
    meta: card_id -> set_id, set_name (the dashboard's cards for that era); release: set_id -> date.
    Also returns each set's typical bottom month (median month of each card's confirmed low:
    lowest month in M0..M12, at least 1 month old, with a >=10% rebound after it)."""
    if not os.path.exists(PC_HIST):
        return {}, {}
    pc = pd.read_parquet(PC_HIST, columns=["card_id", "month", "ungraded"])
    pc = pc.join(meta, on="card_id", how="inner").dropna(subset=["set_id", "ungraded"])
    pc = pc[pc["set_id"].isin(release) & (pc["ungraded"] > 0)]
    if pc.empty:
        return {}, {}
    pc["month"] = pd.to_datetime(pc["month"])
    piv = pc.pivot_table(index="month", columns="card_id", values="ungraded").sort_index()
    piv = piv.asfreq("MS")
    # base month = release month, or the next one when the set came out after the 15th (a
    # late-month release month holds only a few days of thin / presale sales)
    rel_month = {sid: (pd.Timestamp(d) + pd.Timedelta(days=16)).to_period("M").to_timestamp()
                 for sid, d in release.items() if sid in set(pc["set_id"])}
    card_set = meta["set_id"].to_dict()
    # market factor: median monthly log-return of cards whose set is >= PC_MIDLIFE_MONTHS old
    lr = np.log(piv).diff()
    fac = []
    for mo, row in lr.iterrows():
        old = [c for c in row.index if c in card_set and card_set[c] in rel_month
               and (mo - rel_month[card_set[c]]).days >= PC_MIDLIFE_MONTHS * 30.4]
        v = row[old].dropna()
        fac.append(v.median() if len(v) >= 10 else 0.0)
    mkt = pd.Series(fac, index=lr.index).fillna(0).cumsum()

    curves, bottoms = {}, {}
    for sid, r0 in rel_month.items():
        if sid in skip_set_ids:
            continue
        cols = [c for c in piv.columns if card_set.get(c) == sid]
        seg = piv.loc[r0:r0 + pd.DateOffset(months=MAX_MONTHS - 1), cols]
        if seg.empty or r0 not in seg.index:
            continue
        seg = seg.loc[:, seg.loc[r0].notna()]            # need a release-month price as the base
        if seg.shape[1] < PC_MIN_CARDS:
            continue
        lp = np.log(seg)
        rel = lp.sub(lp.iloc[0], axis=1)
        adj = rel.sub(mkt.reindex(rel.index).ffill().fillna(0) - mkt.get(r0, 0), axis=0)
        craw, cadj = {}, {}
        for k, mo in enumerate(rel.index):
            v, a = rel.loc[mo].dropna(), adj.loc[mo].dropna()
            if len(v) < PC_MIN_CARDS:
                break
            m_off = float(mkt.reindex([mo]).ffill().fillna(0).iloc[0] - mkt.get(r0, 0))
            craw[k] = {"vw": vw_pct(seg.iloc[0], seg.loc[mo]), "p50": round(float(np.exp(v.median()) * 100), 1), "n": int(len(v))}
            cadj[k] = {"vw": vw_pct(seg.iloc[0], seg.loc[mo], m_off), "p50": round(float(np.exp(a.median()) * 100), 1), "n": int(len(a))}
        days = []
        for c in seg.columns:
            s_ = seg[c].dropna()
            if len(s_) < 3:
                continue
            k_low = int(np.argmin(s_.values))
            if k_low < len(s_) - 1 and s_.values[k_low + 1:].max() >= s_.values[k_low] * 1.10:
                days.append((s_.index[k_low] - r0).days)
        name = meta[meta["set_id"] == sid]["set_name"].iloc[0]
        curves[name] = {"era": era, "release_date": r0.strftime("%Y-%m-%d"),
                        "age_days": int((as_of - r0).days), "cards": int(seg.shape[1]),
                        "curve_raw": craw, "curve_adj": cadj, "src": "pc_monthly",
                        "bottom_day": float(np.median(days)) if len(days) >= PC_MIN_CARDS else None,
                        "n_bottoms": len(days)}
        bottoms[name] = days
    return curves, bottoms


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
            "src": "justtcg_daily",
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

    # Sets released before tracking began (SV before 2025-04, all of SWSH): monthly PriceCharting
    # curves (see pc_monthly_curves). SWSH uses the dashboard's frozen top-600 cards.
    release = release_dates()
    as_of = hist["date"].max()
    sv_meta = hist.drop_duplicates("card_id").set_index("card_id")[["set_id", "set_name"]]
    sw = pd.read_parquet(SWSH_HIST, columns=["card_id", "set_id", "set_name"]).drop_duplicates("card_id")
    if os.path.exists(SWSH_FROZEN):
        sw = sw[sw["card_id"].isin(pd.read_csv(SWSH_FROZEN)["card_id"])]
    pc_ref = {}
    for era, meta, rel in [("SV", sv_meta, {s: d for s, d in release.items() if s.startswith("sv")}),
                           ("SWSH", sw.set_index("card_id"), {s: release[s] for s in sw["set_id"].unique() if s in release})]:
        pc_sets, pc_bottoms = pc_monthly_curves(era, meta, rel, set(rel_sets.keys()), as_of)
        if era in PC_CURVE_ERAS:
            sets_out.update(pc_sets)
        all_days = [d for v in pc_bottoms.values() for d in v]
        if len(all_days) >= PC_MIN_CARDS and era in PC_CURVE_ERAS:
            pc_ref[era] = int(np.median(all_days))
        print(f"PriceCharting monthly {era} curves: {len(pc_sets)} sets{'' if era in PC_CURVE_ERAS else ' (not on page)'}; "
              f"typical bottom (confirmed lows) {int(np.median(all_days)) if all_days else None} days from {len(all_days)} cards")
        for n, v in sorted(pc_sets.items(), key=lambda x: x[1]["release_date"]):
            print(f"  {n:<32} {v['release_date']}  cards {v['cards']:3d}  M3 {v['curve_raw'].get(3, {}).get('vw')}%  "
                  f"M6 {v['curve_raw'].get(6, {}).get('vw')}%  M12 {v['curve_raw'].get(12, {}).get('vw')}% (value-wtd; median card {v['curve_raw'].get(12, {}).get('p50')}%)  bottom ~{v['bottom_day']}d")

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
        "ref_nadir_day_pc": pc_ref,
    }

    os.makedirs(ARTIFACTS_DIR, exist_ok=True)
    path = os.path.join(ARTIFACTS_DIR, "retention_data.json")
    with open(path, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"\nWrote {path}")
    print(f"Pooled adjusted retention: {({m: v['p50'] for m, v in pooled.items()})}")


if __name__ == "__main__":
    main()
