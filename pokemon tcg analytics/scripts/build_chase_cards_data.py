"""
Builds one dataset per era for the Pokemon Chase Cards dashboard — the modern eras
(Sword & Shield / Scarlet & Violet / Mega Evolution) plus every vintage/older era listed
in data/era_config.json (Original, Neo, Platinum, HGSS, XY, Sun & Moon, promos & specials).

Rarity doesn't map cleanly across eras (SWSH predates "Illustration Rare" /
"Special Illustration Rare" entirely — see fetch_swsh_chase_cards.py for why),
so each era uses the right selection for its own naming:
  - SV, ME:   all cards with rarity in {Illustration Rare, Special Illustration Rare}
  - SWSH:     top 600 cards by CURRENT price (re-ranked fresh each run — the
              underlying CSV accumulates more than 600 distinct cards over time
              as the price-ordered cutoff shifts day to day; only today's
              actual top 600 are surfaced here, same convention as the rest
              of this dashboard, not a frozen "ever been top 600" superset)

Output: compact JSON per era (encode_series: day runs + quantized price deltas, last
365 days only — keeps ~4,800 cards under the 16MB page limit):
  artifacts/era_<key>.json (era_swsh, era_sv, era_me, era_orig, ...) + artifacts/eras_meta.json
"""

import os
from datetime import date
import pandas as pd
import numpy as np
import json
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "psa", "scripts"))
from _pricecharting import psa_fee
from build_era_index import VARIANT_TAGS, MIN_PRICE_CHANGES, price_check_ids   # index exclusion rules
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vintage"))
from names import display_name, flag_bad_name       # vintage name cleanup (validation 2026-11-26)

BASE = os.path.join(os.path.dirname(__file__), "..")
SWSH_BASE = os.path.join(BASE, "..", "pokemon swsh sealed analytics")
ARTIFACTS_DIR = os.path.join(BASE, "artifacts")
PSA_SUMMARY = os.path.join(BASE, "psa", "data", "psa_summary.parquet")
ERA_INDEX = os.path.join(BASE, "data", "era_index.parquet")      # from build_era_index.py
from _eras import eras as era_registry, load_vintage  # noqa: E402
ERAS = era_registry()                                    # [{key, name, order, source}]
ERA_KEYS = {e["key"]: e["name"] for e in ERAS}


def build_era_index_payload():
    """Divisor index per era for the dashboard's top panel (artifacts/era_index.json)."""
    df = pd.read_parquet(ERA_INDEX)
    r1 = lambda v: None if pd.isna(v) else round(float(v), 1)
    out = {}
    for key, tab in ERA_KEYS.items():
        full = df[df["era"] == key].sort_values("date").set_index("date")   # every tracked day
        g = full.dropna(subset=["index"])                                   # index days (from base)
        if g.empty:
            continue
        m = g["index_ma7"]
        share = g["pct_above_ma30"].rolling(7, min_periods=4).mean()
        peak = m.idxmax()
        ago30 = m[m.index <= m.index[-1] - pd.Timedelta(days=30)]
        joins = g["n_in_index"].diff().fillna(0)
        def wstats(col):
            mm = g[col]; pk = mm.idxmax(); a30 = mm[mm.index <= mm.index[-1] - pd.Timedelta(days=30)]
            return {"now": r1(mm.iloc[-1]), "peak": r1(mm.max()), "peak_date": pk.strftime("%Y-%m-%d"),
                    "from_peak": r1((mm.iloc[-1] / mm.max() - 1) * 100),
                    "chg30": r1((mm.iloc[-1] / a30.iloc[-1] - 1) * 100) if len(a30) else None}
        out[tab] = {
            "ew": [r1(v) for v in full["index_ew"]],
            "ew_ma7": [r1(v) for v in full["index_ew_ma7"]],
            "stats_ew": wstats("index_ew_ma7"),
            # one date axis = every complete day in the tracker; index fields are null before base
            "dates": [d.strftime("%Y-%m-%d") for d in full.index],
            "index": [r1(v) for v in full["index"]],
            "ma7": [r1(v) for v in full["index_ma7"]],
            "n": [None if pd.isna(v) else int(v) for v in full["n_in_index"]],
            "total": [round(float(v)) for v in full["total_value"]],
            "n_total": [int(v) for v in full["n_observed"]],
            "joins": [{"date": d.strftime("%Y-%m-%d"), "added": int(a)} for d, a in joins[joins > 0].items()],
            "stats": {
                "base_date": g.index[0].strftime("%Y-%m-%d"), "base_n": int(g["n_in_index"].iloc[0]),
                "now": r1(m.iloc[-1]), "n_now": int(g["n_in_index"].iloc[-1]),
                "total_now": round(float(g["total_value"].iloc[-1])),
                "peak": r1(m.max()), "peak_date": peak.strftime("%Y-%m-%d"),
                "from_peak": r1((m.iloc[-1] / m.max() - 1) * 100),
                "chg30": r1((m.iloc[-1] / ago30.iloc[-1] - 1) * 100) if len(ago30) else None,
                "share_now": r1(share.iloc[-1]),
                # trending-up share per dashboard lookback (7d avg): % of cards above own N-day avg
                "share_w": {str(n): r1(g[f"share_{n}"].rolling(7, min_periods=4).mean().iloc[-1])
                            for n in (30, 61, 91, 182, 365)},
                "share_low": r1(share[share.index >= peak].min()),
            },
        }
    return out


def load_psa():
    """card_id -> PSA fields from psa/scripts/build_psa_summary.py. Missing file = no PSA columns."""
    if not os.path.exists(PSA_SUMMARY):
        return {}
    df = pd.read_parquet(PSA_SUMMARY).set_index("card_id")
    r2 = lambda v: None if pd.isna(v) else round(float(v), 2)
    ii = lambda v: None if pd.isna(v) else int(v)
    return {cid: {"psa10": r2(r.psa_10),
                  "gem": None if pd.isna(r.gem_rate) else round(float(r.gem_rate), 4),
                  "pop10": ii(r.pop_10),
                  # grade ladder for the row flap: prices grade 1..10 (1-9 generic, 10 = PSA), PSA pop 1..10
                  "gp": [r2(getattr(r, f"grade_{g}")) for g in range(1, 10)] + [r2(r.psa_10)],
                  "gpop": [ii(getattr(r, f"pop_{g}")) for g in range(1, 11)],
                  "pop_date": None if pd.isna(r.pop_date) else str(r.pop_date),
                  "pop10_g": r2(r.pop10_growth_pct),          # % growth since previous census
                  "sales_vol": ii(r.sales_volume)}             # PriceCharting recorded sales
            for cid, r in df.iterrows()}


SIGNALS = os.path.join(BASE, "data", "card_signals.parquet")      # build_card_signals.py
ACTIVITY = [os.path.join(BASE, "data", "justtcg_activity.parquet"),
            os.path.join(SWSH_BASE, "data", "justtcg_activity.parquet")]


def load_signals():
    """card_id -> dashboard fields from card_signals.parquet + latest JustTCG activity proxy."""
    out = {}
    if os.path.exists(SIGNALS):
        r1 = lambda v: None if pd.isna(v) else round(float(v), 1)
        for r in pd.read_parquet(SIGNALS).itertuples():
            out[r.card_id] = {
                "rs_1m": r1(r.rs_1m), "rs_3m": r1(r.rs_3m),
                "below_high": r1(r.pct_below_high), "range_pos": r1(r.range_pos_1y), "gap_ma90": r1(r.gap_ma90),
                "vol30": r1(r.vol_30d), "max_dd": r1(r.max_dd_1y),
                "age": None if pd.isna(r.days_since_release) else int(r.days_since_release), "stage": r.stage,
                "nadir_conf": bool(r.nadir_confirmed), "since_nadir": int(r.days_since_nadir),
                "nadir_obs": bool(r.release_observed),
                "ref_nadir": None if pd.isna(r.expected_nadir_day) else int(r.expected_nadir_day),
                "to_ref_nadir": None if pd.isna(r.days_to_expected_nadir) else int(r.days_to_expected_nadir),
                "ref_src": r.expected_src,
            }
    for path in ACTIVITY:
        if os.path.exists(path):
            a = pd.read_parquet(path).sort_values("date").drop_duplicates("card_id", keep="last")
            for r in a.itertuples():
                out.setdefault(r.card_id, {})["pcc30"] = None if pd.isna(r.priceChangesCount30d) else int(r.priceChangesCount30d)
    return out


def gem_adj_ev(gp, gpop, raw):
    """Gem-adjusted grading EV: sum over grades of pop share x (grade price - PSA fee at that
    price), minus raw. A grade with no price uses the nearest priced grade below it, else above.
    Upper bound: the census over-represents good copies (people submit their best)."""
    if not gp or not gpop or not raw:
        return None
    total = sum(n or 0 for n in gpop)
    known = {g: p for g, p in enumerate(gp, 1) if p}
    if not total or not known:
        return None
    ev = 0.0
    for g, n in enumerate(gpop, 1):
        if not n:
            continue
        below = [k for k in known if k <= g]
        price = known[max(below)] if below else known[min(known)]
        fee = psa_fee(price)
        if fee is None:
            return None
        ev += n / total * (price - fee)
    return round(ev - raw)


def grade_ev(psa10, raw):
    """PSA 10 - raw NM (the row's displayed price) - PSA fee for the PSA 10's tier, whole $."""
    if psa10 is None or not raw:
        return None
    fee = psa_fee(psa10)
    return None if fee is None else round(psa10 - raw - fee)


# SV era is finished: its card list was frozen 2026-11-26 (data/sv_frozen_cards.csv). ME keeps growing.
_SV_FROZEN = os.path.join(BASE, "data", "sv_frozen_cards.csv")
SV_FROZEN_IDS = set(pd.read_csv(_SV_FROZEN)["card_id"]) if os.path.exists(_SV_FROZEN) else None

PSA = {}
SIG = {}
EMPTY_PSA = {"psa10": None, "gem": None, "pop10": None, "gp": None, "gpop": None, "pop_date": None}

def is_me_era(set_id):
    """Mega Evolution era = set_ids starting with "me" (me01-..., me-30th-...). Replaces a
    hand-kept set-name list that silently put new ME sets (30th Celebration) in the SV tab."""
    return str(set_id).startswith("me")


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


def _int_or_none(v):
    try:
        return int(float(v)) if v is not None and pd.notna(v) and str(v).strip() else None
    except (TypeError, ValueError):
        return None


FLAP_DAYS = 365   # price history shipped per card for the row flap chart


def encode_series(dates, prices):
    """Compact daily series for the page (~1KB/card instead of ~4KB):
      dr  runs of consecutive days: [[offset_from_d0, length], ...]
      qe  price quantum exponent: prices stored as integers of 10**qe, ~3 significant digits
          (chart precision ~0.5%; exact current prices are separate fields)
      pq  first quantized price, then day-over-day deltas (mostly 0 / small ints)"""
    d0 = dates[0]
    offs = [(d - d0).days for d in dates]
    runs = []
    for o in offs:
        if runs and o == runs[-1][0] + runs[-1][1]:
            runs[-1][1] += 1
        else:
            runs.append([o, 1])
    qe = int(np.floor(np.log10(max(max(prices), 0.01)))) - 2
    ints = [int(round(p / 10 ** qe)) for p in prices]
    pq = [ints[0]] + [b - a for a, b in zip(ints, ints[1:])]
    return {"d0": d0.strftime("%Y-%m-%d"), "dr": runs, "qe": qe, "pq": pq}


def compact_record(cid, sub, name, set_name, rarity, is_alt_art, tcgplayer_id):
    sub = sub.sort_values("date")
    last = sub.iloc[-1]
    prices_all = sub["price"].dropna().tolist()
    dmin, dmax = sub["date"].min(), sub["date"].max()
    flap = sub[sub["date"] >= dmax - pd.Timedelta(days=FLAP_DAYS - 1)].dropna(subset=["price"])
    series = encode_series(flap["date"].tolist(), [float(p) for p in flap["price"]])
    psa = PSA.get(cid, EMPTY_PSA)
    sig = SIG.get(cid, {})
    raw_now = round(float(last["price"]), 2)
    return {
        "card_name": name,
        "set_name": set_name,
        "rarity": rarity,
        "is_alt_art": is_alt_art,
        "tcgplayer_id": _int_or_none(tcgplayer_id),
        "current_price": round(float(last["price"]), 2),
        "velocity_7d_pct": velocity(prices_all, 7),
        "velocity_30d_pct": velocity(prices_all, 30),
        "accel_momentum": accel_momentum(prices_all),
        "urgency": urgency(velocity(prices_all, 7), accel_momentum(prices_all)),
        **series,
        "window_last_date": dmax.strftime("%Y-%m-%d"),
        "window_days": (dmax - dmin).days + 1,
        "actual_days": sub["date"].nunique(),
        "coverage_pct": round(100 * sub["date"].nunique() / ((dmax - dmin).days + 1), 1),
        **psa,
        **sig,
        "grade_ev": grade_ev(psa["psa10"], raw_now),                   # Grade 10 EV
        "gem_ev": gem_adj_ev(psa.get("gp"), psa.get("gpop"), raw_now),  # Gem-adj EV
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
        if is_me_era(last["set_id"]):
            me.append(rec)
        elif SV_FROZEN_IDS is None or cid in SV_FROZEN_IDS:
            sv.append(rec)

    for arr in (sv, me):
        arr.sort(key=lambda x: -x["current_price"])
        for i, o in enumerate(arr, 1):
            o["rank"] = i
    return sv, me


def build_swsh(top_n=600):
    df = pd.read_parquet(os.path.join(SWSH_BASE, "data", "swsh_chase_history.parquet"))
    df = df[df.rarity != "Code Card"].copy()
    df["date"] = pd.to_datetime(df["date"])

    frozen = os.path.join(SWSH_BASE, "data", "swsh_frozen_top600.csv")
    if os.path.exists(frozen):      # top-600 list frozen 2026-11-26 (see fetch_swsh_chase_cards.py)
        top_ids = set(pd.read_csv(frozen)["card_id"])
    else:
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


# ── Vintage raw-price fallback (2026-11-27) ───────────────────────────────────
# JustTCG is the better raw source in most disagreements with PriceCharting (validated
# against each card's PSA ladder), but on thinly traded vintage cards it sometimes shows a
# played/odd listing as "Near Mint" (Venusaur 1st Ed $73 vs PSA 3 $1,060). When the price is
# outside the card's own PSA ladder AND JustTCG saw few price changes, the row shows an
# estimate instead: era norm (median raw / PSA 8 of well-traded in-band cards) x PSA 8,
# clipped to PSA 3..PSA 9. The JustTCG price is kept as raw_jt; EVs use the estimate.
VINTAGE_ACTIVITY = os.path.join(BASE, "data", "vintage", "justtcg_activity.parquet")
LADDER_LOW, LADDER_HIGH = 0.8, 1.1      # tolerance around PSA 3 / PSA 9
LADDER_FLOOR = 30                       # PSA 3 under ~$30 is the slab-cost floor: raw below it is normal
THIN_LOW, THIN_HIGH = 10, 20            # max JustTCG price changes in 90d to treat the price as suspect
HIGH_RULE_ERAS = {"ORIG", "NEO", "PLAT", "HGSS", "MISC"}   # SM/XY raw often beats PSA 9 legitimately
TRUSTED_CHANGES = 20                    # well-traded: era norm is fitted on these


def ladder(rec):
    gp = rec.get("gp") or []
    g3, g8, g9 = (gp[2], gp[7], gp[8]) if len(gp) >= 9 else (None, None, None)
    return (g3, g8, g9) if g3 and g8 and g9 and g3 <= g8 <= g9 else None


def era_norms(pairs, pcc90):
    """era -> median raw/PSA 8 over well-traded cards priced inside their PSA 3..9 band."""
    r = {}
    for era, cid, rec in pairs:
        lad = ladder(rec)
        p = rec["current_price"]
        if lad and (pcc90.get(cid) or 0) >= TRUSTED_CHANGES and LADDER_LOW * lad[0] <= p <= LADDER_HIGH * lad[2]:
            r.setdefault(era, []).append(p / lad[1])
    return {e: float(np.median(v)) for e, v in r.items() if len(v) >= 10}


def apply_ladder_fallback(era, cid, rec, norm, pcc90):
    lad = ladder(rec)
    if not lad or not norm:
        return
    g3, g8, g9 = lad
    p, n = rec["current_price"], pcc90.get(cid) or 0
    low = p < LADDER_LOW * g3 and g3 >= LADDER_FLOOR and n < THIN_LOW
    high = p > LADDER_HIGH * g9 and era in HIGH_RULE_ERAS and n < THIN_HIGH
    if not (low or high):
        return
    est = round(min(max(norm * g8, g3), g9), 2)
    rec.update(raw_jt=p, current_price=est, raw_est="low" if low else "high", raw_norm=round(norm, 2),
               grade_ev=grade_ev(rec.get("psa10"), est), gem_ev=gem_adj_ev(rec.get("gp"), rec.get("gpop"), est))


ALT_ART_RE = re.compile(r"alternate (full )?art|full art", re.I)   # vintage: tag true alt/full arts only


def build_vintage():
    """{era_key: [records]} for every vintage era in era_config.json (empty if not built yet)."""
    df = load_vintage()
    out = {}
    if df.empty:
        return out
    df = df[df["price"] > 0].copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates(["card_id", "date"], keep="last")
    # cards tracked in more than one printing always show the printing (else e.g. a promo's
    # Normal and Holofoil SKUs both read "Rayquaza"); single-printing cards keep plain names
    base = df["base_card_id"] if "base_card_id" in df else df["card_id"].str.split("--").str[0]
    multi = set(df.assign(_b=base).groupby("_b")["printing"].nunique().loc[lambda x: x > 1].index)
    df["_multi"] = base.isin(multi)
    check = price_check_ids()
    pairs = []
    for era, g in df.groupby("era"):
        arr = []
        for cid, sub in g.groupby("card_id"):
            last = sub.sort_values("date").iloc[-1]
            if flag_bad_name(last["card_name"]):
                continue                                     # JustTCG artefact, e.g. "(DUPLICATE)"
            name = display_name(last["card_name"])
            if last["printing"] and last["printing"] not in name and (
                    last["_multi"] or str(last["printing"]) not in ("Normal", "Holofoil")):
                name = f"{name} ({last['printing']})"          # e.g. 1st Edition / Reverse Holofoil lines
            tcg = last.get("tcgplayer_id")
            rec = compact_record(cid, sub, name, last["set_name"], last["rarity"],
                                 bool(ALT_ART_RE.search(f"{last['card_name']} {last['rarity']}")),
                                 tcg if pd.notna(tcg) else None)
            # same exclusion rules as build_era_index.clean_vintage(): shown in the table, not in the index
            changes = int((sub.sort_values("date")["price"].diff().fillna(0) != 0).sum())
            rec["idx_excl"] = ("variant" if re.search(VARIANT_TAGS, str(last["card_name"]))
                               else "price" if cid in check
                               else "thin" if changes < MIN_PRICE_CHANGES else None)
            arr.append(rec)
            pairs.append((era, cid, rec))
        arr.sort(key=lambda x: -x["current_price"])
        for i, o in enumerate(arr, 1):
            o["rank"] = i
        out[era] = arr
    pcc90 = {}
    if os.path.exists(VINTAGE_ACTIVITY):
        a = pd.read_parquet(VINTAGE_ACTIVITY).sort_values("date").drop_duplicates("card_id", keep="last")
        pcc90 = {r.card_id: (None if pd.isna(r.priceChangesCount90d) else int(r.priceChangesCount90d))
                 for r in a.itertuples()}
    norms = era_norms(pairs, pcc90)
    for era, cid, rec in pairs:
        apply_ladder_fallback(era, cid, rec, norms.get(era), pcc90)
    for arr in out.values():               # re-rank: estimates change the price order
        arr.sort(key=lambda x: -x["current_price"])
        for i, o in enumerate(arr, 1):
            o["rank"] = i
    n = sum(1 for *_, r in pairs if r.get("raw_est"))
    print(f"Vintage raw fallback: {n} cards use a PSA-ladder estimate; era norms (raw/PSA 8): "
          + ", ".join(f"{e} {v:.2f}" for e, v in sorted(norms.items())))
    return out


def main():
    os.makedirs(ARTIFACTS_DIR, exist_ok=True)
    PSA.update(load_psa())
    SIG.update(load_signals())

    sv, me = build_sv_me()
    swsh = build_swsh()
    per_era = {"SWSH": swsh, "SV": sv, "ME": me, **build_vintage()}

    with open(os.path.join(ARTIFACTS_DIR, "era_index.json"), "w") as f:
        json.dump(build_era_index_payload(), f, separators=(",", ":"))

    # every configured era gets a tab; eras still waiting on their backfill show an empty state
    meta = [{**e, "file": f"era_{e['key'].lower()}.json", "cards": len(per_era.get(e["key"], [])),
             "pending": not per_era.get(e["key"]),
             # latest price date in the tab; refresh_days (era_config) says how often it moves
             "as_of": max((c.get("window_last_date") or "" for c in per_era.get(e["key"], [])), default="") or None}
            for e in ERAS]
    with open(os.path.join(ARTIFACTS_DIR, "eras_meta.json"), "w") as f:
        json.dump(meta, f, separators=(",", ":"))

    for name, arr in [(m["file"], per_era.get(m["key"], [])) for m in meta]:
        path = os.path.join(ARTIFACTS_DIR, name)
        with open(path, "w") as f:
            json.dump(arr, f, separators=(",", ":"))
        missing_tcg = sum(1 for o in arr if not o["tcgplayer_id"])
        breakout = sum(1 for o in arr if o["urgency"] == "breakout")
        print(f"{name}: {len(arr)} cards, missing tcg_id={missing_tcg}, breakout={breakout}, "
              f"size={os.path.getsize(path)/1024:.0f}KB")


if __name__ == "__main__":
    main()
