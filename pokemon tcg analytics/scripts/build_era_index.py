"""
Daily raw-price index per era (SWSH / SV / ME) from every card's NM daily history.
No API calls. Output: data/era_index.parquet (one row per era x date).

Method: chain-linked index (base 100 on each era's first day). Each card's daily
return is computed on its OWN consecutive observations, so cards can enter (new sets),
drop out, or skip a day without creating fake jumps. Per day:
  ew   equal-weight:  trimmed mean (10%) of card log returns  -> breadth of the market
  vw   value-weight:  log returns weighted by prior price, weight capped at 5% of the
                      day's total so one Moonbreon can't drive the era            -> money
  *_seasoned: same, but only cards with >= 90 days of history, which strips out
              post-release hype decay of new sets (otherwise every ME release
              looks like a market-wide dip)
Single-day card moves beyond +/-40% are treated as data errors and dropped.

Complete days only: a day is in the index only if EVERY card being tracked at that
point (first price <= day <= last price) has a price that day. Incomplete days are
dropped before returns are computed, so each card's return runs from one complete
day to the next and partial fetches can't skew the index.

Breadth (seasoned cards): % above their own 30-day average, % up over 30 days.

Divisor index (what the chase-cards dashboard shows), complete days only:
  total_value   plain sum of every tracked card's price that day ($)
  index         S&P-style: sum of the cards IN the index / divisor. The divisor is
                rescaled whenever cards join or leave so the index moves only on price.
                SWSH/SV (finished eras): full history, base 100 on the first tracked
                day, each card joining on its first price. ME: a set's cards join
                ME_ENTRY_LAG_DAYS after its release
                (release dates from fetch_sir_incremental.SET_RELEASE_TS), base 100
                when ME01 joins.
  index_ma7     7-day trailing average of index
  index_ew      equal-weighted twin (same members/entry rules): average card % move
"""

import os

import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_sir_incremental import SET_RELEASE_TS  # noqa: E402  (single source of release dates)
from _eras import load_vintage  # noqa: E402

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SWSH = os.path.join(BASE, "..", "pokemon swsh sealed analytics", "data", "swsh_chase_history.parquet")
SV_FROZEN = os.path.join(BASE, "data", "sv_frozen_cards.csv")
SWSH_FROZEN = os.path.join(BASE, "..", "pokemon swsh sealed analytics", "data", "swsh_frozen_top600.csv")
OUT = os.path.join(BASE, "data", "era_index.parquet")
ME_ENTRY_LAG_DAYS = 30

SEASONED_DAYS = 90
SHARE_WINDOWS = {30: 20, 61: 40, 91: 60, 182: 120, 365: 240}   # lookback -> min days of history
MAX_DAILY_MOVE = np.log(1.4)
WEIGHT_CAP = 0.05


def load():
    sv = pd.read_parquet(os.path.join(BASE, "data", "sir_history_cache.parquet"),
                         columns=["card_id", "set_id", "rarity", "printing", "condition", "date", "price"])
    sv = sv[sv["rarity"].isin(["Illustration Rare", "Special Illustration Rare"])
            & (sv["printing"] == "Holofoil")].drop(columns=["rarity", "printing"])
    sv["era"] = np.where(sv["card_id"].str.startswith("pokemon-me"), "ME", "SV")
    if os.path.exists(SV_FROZEN):     # SV era is finished: card list frozen 2026-11-26 (559 IR/SIR)
        sv = sv[(sv["era"] == "ME") | sv["card_id"].isin(pd.read_csv(SV_FROZEN)["card_id"])]
    sw = pd.read_parquet(SWSH, columns=["card_id", "set_id", "rarity", "condition", "date", "price"])
    sw = sw[sw["rarity"] != "Code Card"].drop(columns="rarity")
    if os.path.exists(SWSH_FROZEN):   # fixed list frozen 2026-11-26: no survivorship churn
        sw = sw[sw["card_id"].isin(pd.read_csv(SWSH_FROZEN)["card_id"])]
    sw["era"] = "SWSH"
    # Vintage / older eras (Original ... Sun & Moon, promos & specials): finished eras, NM prices
    vt = load_vintage(["card_id", "card_name", "set_id", "era", "date", "price"])
    vt = clean_vintage(vt).assign(condition="Near Mint")
    df = pd.concat([sv, sw, vt], ignore_index=True)
    df = df[(df["condition"] == "Near Mint") & (df["price"] > 0)]
    df["date"] = pd.to_datetime(df["date"])
    return df.drop_duplicates(["card_id", "date"], keep="last").sort_values(["card_id", "date"])


# ── Vintage cleaning (index only; the dashboard table keeps raw prices) ──────────
# Found 2026-11-26: vintage JustTCG history has scattered missing days, so the complete-days
# rule left only 15-182 usable days of 365 and the index jumped across ~10-month gaps (e.g.
# ORIG 105 -> 159, NEO 100 -> 181 in one step). Thin cards and variant promos also produced
# level jumps (Eevee JR East Stamp Rally $11 -> $599; a never-traded Kids WB Torchic at $2,000).
VARIANT_TAGS = r"\[Staff\]|Prerelease|\[Winner\]|Stamp|Error"
EXTREME_RATIOS = os.path.join(BASE, "psa", "data", "vintage_extreme_ratios.csv")


def price_check_ids():
    """Vintage cards whose JustTCG NM price disagrees >5x with PriceCharting after matching was
    fixed (validation 2026-11-26: JustTCG-side price problems, e.g. 1st Ed holos at $21-75)."""
    if not os.path.exists(EXTREME_RATIOS):
        return set()
    r = pd.read_csv(EXTREME_RATIOS)
    return set(r.loc[r.get("flag", True).astype(bool), "card_id"])


MIN_PRICE_CHANGES = 12       # per year; fewer = too thinly traded to move an index
FFILL_DAYS = None            # carry a card's last price across any gap inside its own tracked span
                             # (JustTCG already repeats unchanged prices 70-89% of days; a gap is a
                             # missing record, not a missing market)
SPIKE_WINDOW = 5             # trailing median (days) to damp one-off spikes
JUMP_CAP = 3.0               # cap a day's price at this x the card's trailing 90-day median, so a
                             # single bad listing can't move the index (e.g. Rumble Lucario ~$280
                             # -> $2,998 in Nov 2026); a real new level passes as the median catches up


def clean_vintage(vt):
    if vt.empty:
        return vt.drop(columns=["card_name"], errors="ignore")
    vt = vt.copy()
    vt["date"] = pd.to_datetime(vt["date"])
    vt = vt.sort_values(["card_id", "date"]).drop_duplicates(["card_id", "date"], keep="last")
    changes = vt.groupby("card_id")["price"].apply(lambda s: int((s.diff().fillna(0) != 0).sum()))
    tagged = vt.groupby("card_id")["card_name"].first().str.contains(VARIANT_TAGS, regex=True)
    keep = changes[(changes >= MIN_PRICE_CHANGES)].index.difference(tagged[tagged].index)
    bad = price_check_ids()
    keep = keep.difference(list(bad))       # JustTCG price disagrees >5x with PriceCharting
    print(f"vintage index universe: {len(keep)} of {changes.size} cards "
          f"(excluded {int(tagged.sum())} variant promos, {int((changes < MIN_PRICE_CHANGES).sum())} thin cards)")
    out = []
    for cid, g in vt[vt["card_id"].isin(keep)].groupby("card_id"):
        s = g.set_index("date")["price"]
        s = s.reindex(pd.date_range(s.index.min(), s.index.max())).ffill(limit=FFILL_DAYS)
        base = s.rolling(90, min_periods=20).median().shift(1)
        s = s.where(base.isna() | (s <= JUMP_CAP * base), JUMP_CAP * base)
        s = s.rolling(SPIKE_WINDOW, min_periods=1).median().dropna()
        meta = g.iloc[0]
        out.append(pd.DataFrame({"card_id": cid, "set_id": meta["set_id"], "era": meta["era"],
                                 "date": s.index, "price": s.values}))
    return pd.concat(out, ignore_index=True)


def trimmed_mean(x, trim=0.10):
    x = np.sort(x)
    k = int(len(x) * trim)
    return x[k:len(x) - k].mean() if len(x) > 2 * k else np.nan


def capped_weighted(r, w):
    w = w / w.sum()
    for _ in range(5):                       # iterate: capping redistributes weight
        over = w > WEIGHT_CAP
        if not over.any():
            break
        excess = (w[over] - WEIGHT_CAP).sum()
        w[over] = WEIGHT_CAP
        w[~over] += excess * w[~over] / w[~over].sum()
    return float((r * w).sum())


def complete_days(df):
    """Per day: cards with a price vs cards being tracked that day."""
    span = df.groupby("card_id")["date"].agg(["min", "max"])
    days = pd.date_range(df["date"].min(), df["date"].max())
    starts = span["min"].value_counts().reindex(days, fill_value=0).cumsum()
    ends = span["max"].value_counts().reindex(days, fill_value=0).cumsum().shift(fill_value=0)
    cov = pd.DataFrame({"n_expected": starts - ends,
                        "n_observed": df.groupby("date")["card_id"].nunique().reindex(days, fill_value=0)})
    cov["complete"] = (cov["n_observed"] >= cov["n_expected"]) & (cov["n_observed"] > 0)
    return cov


def entry_dates(df, era):
    """Day each card becomes eligible for the divisor index."""
    first = df.groupby("card_id")["date"].min()
    if era != "ME":
        # finished eras, full history: base 100 on the first tracked day; each card joins on
        # its first price (cards added to tracking later, e.g. White Flare / Black Bolt, join
        # via the divisor)
        return first
    sets = df.groupby("card_id")["set_id"].first()
    lag = pd.Timedelta(days=ME_ENTRY_LAG_DAYS)
    # SET_RELEASE_TS values are release-day midnight UTC + 1 day (see _ts()), so step back a day
    rel = sets.map(lambda s: pd.Timestamp(datetime.fromtimestamp(SET_RELEASE_TS[s] - 86400, tz=timezone.utc).date())
                   if s in SET_RELEASE_TS else pd.NaT)
    return pd.concat([rel.fillna(first) + lag, first], axis=1).max(axis=1)


def divisor_index(df, entry):
    """df: complete days only. Returns DataFrame[date -> index, index_ew, n_in_index, divisor].

    index_ew is the equal-weighted twin on the same membership: each day it moves by the
    average price relative (p_t / p_t-1) of the cards that were already in the index the
    day before, so joins/leaves never move it either."""
    px = df.pivot(index="date", columns="card_id", values="price").sort_index()
    members, divisor, prev, rows, ew = set(), None, None, [], 100.0
    for d, p in px.iterrows():
        priced = set(p.dropna().index)
        if prev is not None and members:
            held = list(members & priced)
            ew *= float((p[held] / prev[held]).mean())
        joining = {c for c in priced - members if entry[c] <= d}
        leaving = members - priced                    # stopped being tracked
        if leaving and prev is not None:               # rescale on yesterday's prices
            stay = members - leaving
            divisor *= prev[list(stay)].sum() / prev[list(members)].sum()
            members = stay
        if divisor is None:
            if not joining:
                continue
            members = joining
            divisor = p[list(members)].sum() / 100.0
        elif joining:
            level = p[list(members)].sum() / divisor
            members = members | joining
            divisor = p[list(members)].sum() / level  # index unchanged on entry day
        rows.append({"date": d, "index": p[list(members)].sum() / divisor, "index_ew": ew,
                     "n_in_index": len(members), "divisor": divisor})
        prev = p
    out = pd.DataFrame(rows).set_index("date")
    out["index_ma7"] = out["index"].rolling(7, min_periods=1).mean()
    out["index_ew_ma7"] = out["index_ew"].rolling(7, min_periods=1).mean()
    return out


def era_index(df, era):
    cov = complete_days(df)
    df = df[df["date"].isin(cov.index[cov["complete"]])]
    totals = df.groupby("date")["price"].agg(total_value="sum", n_observed="size")
    g = df.groupby("card_id")
    df = df.assign(prev=g["price"].shift(), age=(df["date"] - g["date"].transform("min")).dt.days)
    df["lr"] = np.log(df["price"] / df["prev"])
    df["ma30"] = g["price"].transform(lambda s: s.rolling(30, min_periods=20).mean())
    df["chg30"] = g["price"].pct_change(30)
    rets = df.dropna(subset=["lr"])
    rets = rets[rets["lr"].abs() <= MAX_DAILY_MOVE]

    rows = []
    for d, day in rets.groupby("date"):
        s = day[day["age"] >= SEASONED_DAYS]
        rows.append({
            "date": d, "n_cards": len(day), "n_seasoned": len(s),
            "ew": trimmed_mean(day["lr"].values),
            "vw": capped_weighted(day["lr"].values, day["prev"].values.astype(float)),
            "ew_seasoned": trimmed_mean(s["lr"].values) if len(s) >= 20 else np.nan,
            "vw_seasoned": capped_weighted(s["lr"].values, s["prev"].values.astype(float)) if len(s) >= 20 else np.nan,
        })
    idx = pd.DataFrame(rows).set_index("date").join(cov[["n_expected"]])
    idx = totals.join(idx, how="left")          # keeps the first complete day too
    for c in ["ew", "vw", "ew_seasoned", "vw_seasoned"]:
        valid = idx[c].notna()
        # start each series on its first valid day (seasoned ones begin ~90 days in)
        idx[c] = (100 * np.exp(idx[c].fillna(0).cumsum())).where(valid.cummax())

    seasoned = df[df["age"] >= SEASONED_DAYS]
    above = (seasoned["price"] > seasoned["ma30"]).where(seasoned["ma30"].notna())
    up30 = (seasoned["chg30"] > 0).where(seasoned["chg30"].notna())
    idx = idx.join(pd.DataFrame({
        "pct_above_ma30": above.groupby(seasoned["date"]).mean() * 100,
        "pct_up_30d": up30.groupby(seasoned["date"]).mean() * 100,
    }), how="left")
    # Trending-up share for each dashboard lookback: % of cards above their own N-day average
    # (cards need min_periods days of history in the window to count)
    for n, minp in SHARE_WINDOWS.items():
        ma = g["price"].transform(lambda x, n=n, minp=minp: x.rolling(n, min_periods=minp).mean())
        above_n = (df["price"] > ma).where(ma.notna())
        idx[f"share_{n}"] = (above_n.groupby(df["date"]).mean() * 100).reindex(idx.index)

    # Trend context on the seasoned value-weighted index
    v = idx["vw_seasoned"]
    idx["ma20"] = v.rolling(20).mean()
    idx["ma50"] = v.rolling(50).mean()
    idx["drawdown_pct"] = (v / v.cummax() - 1) * 100
    idx = idx.join(divisor_index(df, entry_dates(df, era)), how="left")
    return idx.rename_axis("date").reset_index()


def main():
    df = load()
    out = []
    for era, sub in df.groupby("era"):
        idx = era_index(sub, era)
        idx.insert(0, "era", era)
        out.append(idx)
    res = pd.concat(out, ignore_index=True)
    res.to_parquet(OUT, index=False)
    for era, r in res.groupby("era"):
        span = (r["date"].max() - r["date"].min()).days + 1
        print(f"{era}: {len(r)} complete days of {span}")
        last = r.iloc[-1]
        print(f"   total ${last['total_value']:,.0f} across {int(last['n_observed'])} cards")
        base = r.dropna(subset=["index"]).iloc[0]
        print(f"   divisor index: base 100 on {base['date'].date()} ({int(base['n_in_index'])} cards) "
              f"-> {last['index']:.1f} today ({int(last['n_in_index'])} cards), ma7 {last['index_ma7']:.1f}")
        print(f"{era}: {r['date'].min().date()} -> {r['date'].max().date()}, "
              f"vw_seasoned {last['vw_seasoned']:.1f}, drawdown {last['drawdown_pct']:.1f}%, "
              f"breadth above MA30 {last['pct_above_ma30']:.0f}%")


if __name__ == "__main__":
    main()
