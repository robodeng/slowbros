"""
Time-to-bottom EDA for modern Pokemon SIR / IR singles (NM raw, TCGplayer via JustTCG).

Universe: SIR + IR cards from sets whose daily history starts within 7 days of release
(the sets released after the cache began on 2025-04-19).  Older SV sets are used only for a
late-life check (still falling in year 2-3?).

Per card (7-day rolling median to damp one-day spikes):
  launch      = mean smoothed price over days 0-6 after release
  trough      = lowest smoothed price; days_to_trough from release
  confirmed   = trough is >= 30 days old AND price has rebounded >= 10% off it
                (otherwise the bottom may still be ahead -> censored at current age)
Kaplan-Meier on (age or days_to_trough, confirmed) gives the median time to a confirmed bottom
without dropping cards that are still falling.

Outputs: data/ttb_cards.csv, data/ttb_set_curves.csv
"""
import os, re
import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
D = lambda *p: os.path.join(ROOT, "data", *p)
REBOUND = 0.10
MIN_AGE_OF_LOW = 30


def release_dates():
    src = open(os.path.join(ROOT, "scripts", "fetch_sir_incremental.py")).read()
    return {k: pd.Timestamp(v) for k, v in re.findall(r'"([a-z0-9\-]+)":\s+_ts\("(\d{4}-\d\d-\d\d)"\)', src)}


def km(durations, events):
    """Kaplan-Meier survival table: P(not yet bottomed by day t)."""
    df = pd.DataFrame({"t": durations, "e": events}).sort_values("t")
    n, s, rows = len(df), 1.0, []
    for t, g in df.groupby("t"):
        d = g.e.sum()
        if d:
            s *= 1 - d / n
            rows.append((t, s))
        n -= len(g)
    return pd.DataFrame(rows, columns=["t", "S"])


def km_quantile(tab, q):
    hit = tab[tab.S <= 1 - q]
    return int(hit.t.iloc[0]) if len(hit) else None


def summarize(sub, label):
    tab = km(sub.duration, sub.confirmed)
    return dict(group=label, cards=len(sub), confirmed=int(sub.confirmed.sum()),
                km_p25=km_quantile(tab, .25), km_median=km_quantile(tab, .50), km_p75=km_quantile(tab, .75),
                med_drop_to_low=round(sub.drop_pct.median(), 1),
                med_days_to_low_confirmed=sub.loc[sub.confirmed, "days_to_trough"].median(),
                pct_still_at_low=round((~sub.confirmed).mean() * 100, 0))


if __name__ == "__main__":
    rel = release_dates()
    d = pd.read_parquet(D("sir_history_cache.parquet"))
    d = d[d.rarity.isin(["Special Illustration Rare", "Illustration Rare"]) & (d.printing == "Holofoil")].copy()
    d["date"] = pd.to_datetime(d.date)
    d["release"] = d.set_id.map(rel)
    first = d.groupby("set_id").date.min()
    full = [s for s in first.index if s in rel and first[s] <= rel[s] + pd.Timedelta(days=7)]
    last_day = d.date.max()

    rows = []
    for cid, g in d[d.set_id.isin(full)].groupby("card_id"):
        g = g.sort_values("date").drop_duplicates("date").set_index("date")
        s = g.price.rolling(7, min_periods=3).median().dropna()
        r0 = g.release.iloc[0]
        s = s[s.index >= r0]
        if len(s) < 45:
            continue
        launch = s[s.index < r0 + pd.Timedelta(days=7)].mean()
        t_low = s.idxmin()
        low, now = s.min(), s.iloc[-1]
        age = (s.index.max() - r0).days
        dtt = (t_low - r0).days
        confirmed = (s.index.max() - t_low).days >= MIN_AGE_OF_LOW and now >= low * (1 + REBOUND)
        rows.append(dict(card_id=cid, card=g.card_name.iloc[0], set_id=g.set_id.iloc[0], rarity=g.rarity.iloc[0],
                         release=r0.date(), era="Mega Evolution" if g.set_id.iloc[0].startswith("me") else "Scarlet & Violet",
                         launch=launch, low=low, now=now, days_to_trough=dtt, age=age,
                         drop_pct=(low / launch - 1) * 100, rebound_pct=(now / low - 1) * 100,
                         confirmed=confirmed, duration=dtt if confirmed else age))
    c = pd.DataFrame(rows)
    c["launch_tier"] = pd.cut(c.launch, [0, 50, 200, np.inf], labels=["< $50", "$50-200", "> $200"])
    c.to_csv(D("ttb_cards.csv"), index=False)

    pd.set_option("display.width", 220)
    out = [summarize(c, "All")]
    for col in ["rarity", "era", "launch_tier"]:
        for k, sub in c.groupby(col, observed=True):
            out.append(summarize(sub, f"{col}: {k}"))
    print(f"Data through {last_day.date()} | sets with full post-release history: {len(full)}")
    print(pd.DataFrame(out).to_string(index=False))

    print("\nBy set")
    sets = []
    for sid, sub in c.groupby("set_id"):
        r = summarize(sub, sid)
        r.update(release=sub.release.iloc[0], age=int(sub.age.max()), med_rebound=round(sub.rebound_pct.median(), 1))
        sets.append(r)
    print(pd.DataFrame(sets).sort_values("release")[["group", "release", "age", "cards", "confirmed", "km_median",
                                                     "med_days_to_low_confirmed", "med_drop_to_low",
                                                     "pct_still_at_low", "med_rebound"]].to_string(index=False))

    # set curves: median price as % of launch, by day since release
    d2 = d[d.card_id.isin(c.card_id)].copy()
    d2["day"] = (d2.date - d2.release).dt.days
    d2 = d2.merge(c[["card_id", "launch"]], on="card_id")
    d2["pct"] = d2.price / d2.launch * 100
    curve = d2.groupby(["set_id", "day"]).pct.median().unstack(0).rolling(7, min_periods=3).median()
    curve.to_csv(D("ttb_set_curves.csv"))
    marks = [30, 60, 90, 120, 180, 240, 300, 365, 450]
    print("\nMedian price as % of launch week, by days since release")
    print(curve.reindex(marks).round(0).T.to_string())

    # late-life check on older SV sets (history starts mid-life)
    old = d[~d.set_id.isin(full) & d.set_id.isin(rel)]
    late = []
    for sid, g in old.groupby("set_id"):
        piv = g.pivot_table(index="date", columns="card_id", values="price").ffill()
        idx = (piv / piv.iloc[0]).median(axis=1)
        age_now = (last_day - rel[sid]).days
        late.append(dict(set_id=sid, age_days_now=age_now, chg_6m=(idx.iloc[-1] / idx[idx.index <= last_day - pd.Timedelta(days=182)].iloc[-1] - 1) * 100,
                         chg_since_apr25=(idx.iloc[-1] - 1) * 100, low_date=idx.idxmin().date()))
    print("\nOlder SV sets (late life): median card")
    print(pd.DataFrame(late).sort_values("age_days_now").round(1).to_string(index=False))
