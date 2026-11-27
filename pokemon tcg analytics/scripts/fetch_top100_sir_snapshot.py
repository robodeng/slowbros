"""
Fetch a clean price snapshot for all SIRs across every SV + ME era set.
Outputs: data/top100_sir_snapshot.csv

Columns per card:
  card_name, set_name, set_id, card_number, current_price,
  price_7d_chg, price_7d_chg_pct, price_30d_chg, price_30d_chg_pct,
  accel_score (2nd derivative of 7d rolling velocity over 4 weeks),
  max_price_365d, max_price_365d_date,
  min_price_365d, min_price_365d_date,
  pct_from_peak, ytd_chg_pct
"""

import os, csv, time, json
import requests
import numpy as np
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS = {"x-api-key": API_KEY}
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "../data/top100_sir_snapshot.csv")

# Release dates (EN) — trim price history to day after release to exclude pre-release noise
# Unix timestamps computed from YYYY-MM-DD + 1 day at UTC midnight
from datetime import date as _date
def _ts(ymd):
    d = _date.fromisoformat(ymd)
    from datetime import timedelta
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp()) + 86400

SET_RELEASE_TS = {
    "sv01-scarlet-violet-base-set-pokemon":  _ts("2023-03-31"),
    "sv02-paldea-evolved-pokemon":            _ts("2023-06-09"),
    "sv03-obsidian-flames-pokemon":           _ts("2023-08-11"),
    "sv-scarlet-violet-151-pokemon":          _ts("2023-09-22"),
    "sv04-paradox-rift-pokemon":              _ts("2023-11-03"),
    "sv-paldean-fates-pokemon":               _ts("2024-01-26"),
    "sv05-temporal-forces-pokemon":           _ts("2024-03-22"),
    "sv06-twilight-masquerade-pokemon":       _ts("2024-05-24"),
    "sv-shrouded-fable-pokemon":              _ts("2024-08-02"),
    "sv07-stellar-crown-pokemon":             _ts("2024-09-13"),
    "sv08-surging-sparks-pokemon":            _ts("2024-11-08"),
    "sv-prismatic-evolutions-pokemon":        _ts("2025-01-17"),
    "sv09-journey-together-pokemon":          _ts("2025-03-28"),
    "sv10-destined-rivals-pokemon":           _ts("2025-05-30"),
    "me01-mega-evolution-pokemon":            _ts("2025-09-26"),
    "me02-phantasmal-flames-pokemon":         _ts("2025-11-14"),
    "me-ascended-heroes-pokemon":             _ts("2026-01-30"),
    "me03-perfect-order-pokemon":             _ts("2026-03-27"),
    "me04-chaos-rising-pokemon":              _ts("2026-05-22"),
}

# All SV-era + Mega Evolution sets that can contain SIRs (excludes energies/promos)
ALL_SETS = [
    "sv01-scarlet-violet-base-set-pokemon",
    "sv02-paldea-evolved-pokemon",
    "sv03-obsidian-flames-pokemon",
    "sv-scarlet-violet-151-pokemon",
    "sv04-paradox-rift-pokemon",
    "sv-paldean-fates-pokemon",
    "sv05-temporal-forces-pokemon",
    "sv06-twilight-masquerade-pokemon",
    "sv-shrouded-fable-pokemon",
    "sv07-stellar-crown-pokemon",
    "sv08-surging-sparks-pokemon",
    "sv-prismatic-evolutions-pokemon",
    "sv09-journey-together-pokemon",
    "sv10-destined-rivals-pokemon",
    "me01-mega-evolution-pokemon",
    "me02-phantasmal-flames-pokemon",
    "me-ascended-heroes-pokemon",
    "me03-perfect-order-pokemon",
    "me04-chaos-rising-pokemon",
]


def accel_momentum(prices, lookback_weeks=4):
    """
    ACCEL_MOMENTUM — 2nd derivative of smoothed momentum (our original metric).

    Method:
      1. Compute 7-day rolling % return at each data point (1st derivative, smoothed).
      2. Sample that velocity at weekly intervals over the last `lookback_weeks` weeks.
      3. Take the mean of week-over-week changes in velocity (2nd derivative of the smoothed series).

    Unit: %/week² (change in weekly return rate, per week)

    Pros: Smooth, normalized to %, robust to sparse trading days.
    Cons: Lags raw price movements by ~7 days due to rolling window; not a true
          pointwise 2nd derivative.
    """
    window = 7
    if len(prices) < window + 1:
        return None
    vels = []
    for i in range(window, len(prices)):
        p_now, p_past = prices[i], prices[i - window]
        if p_past and p_past > 0:
            vels.append((p_now - p_past) / p_past * 100)
    if len(vels) < lookback_weeks * 7:
        return None
    weekly = [vels[-(w * 7 + 1)] for w in range(lookback_weeks) if (w * 7 + 1) <= len(vels)]
    if len(weekly) < 2:
        return None
    diffs = [weekly[i] - weekly[i + 1] for i in range(len(weekly) - 1)]
    return round(float(np.mean(diffs)), 4)


def accel_d2_price(prices, smooth_window=14):
    """
    ACCEL_D2_PRICE — true 2nd derivative of daily % returns, smoothed.

    Method:
      1. Compute daily % return: r[t] = (P[t] - P[t-1]) / P[t-1] * 100  (1st derivative).
      2. Compute daily change in return: a[t] = r[t] - r[t-1]             (2nd derivative).
      3. Take the rolling mean over `smooth_window` days to reduce noise.
      4. Return the most recent smoothed value.

    Unit: %/day² (change in daily return rate, per day)

    Pros: Mathematically exact 2nd derivative; reacts faster to price changes;
          no artificial 7-day lag.
    Cons: Much noisier on TCG data (sparse sales → many flat days → large jumps);
          requires smoothing to be usable; absolute scale is ~7× smaller than
          accel_momentum because it operates at daily rather than weekly resolution.
    """
    if len(prices) < smooth_window + 2:
        return None
    daily_returns = []
    for i in range(1, len(prices)):
        if prices[i - 1] and prices[i - 1] > 0:
            daily_returns.append((prices[i] - prices[i - 1]) / prices[i - 1] * 100)
        else:
            daily_returns.append(0.0)
    if len(daily_returns) < 2:
        return None
    d2 = [daily_returns[i] - daily_returns[i - 1] for i in range(1, len(daily_returns))]
    # rolling mean of last smooth_window values
    recent = d2[-smooth_window:]
    if not recent:
        return None
    return round(float(np.mean(recent)), 6)


def fetch_sirs_from_set(set_id):
    sirs = []
    offset = 0
    page = 0
    while True:
        params = {
            "set": set_id,
            "limit": 20,
            "offset": offset,
            "priceHistoryDuration": "1y",
        }
        while True:
            r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params=params, timeout=20)
            if r.status_code == 429:
                print(f"      rate limited — sleeping 5s")
                time.sleep(5)
                continue
            if r.status_code != 200:
                print(f"      HTTP {r.status_code} for {set_id} offset={offset}")
                return sirs
            break
        data = r.json()
        if "data" not in data:
            print(f"      unexpected response: {data}")
            break
        cards = data["data"]
        for c in cards:
            if c.get("rarity") == "Special Illustration Rare":
                sirs.append(c)
        page += 1
        if not data.get("meta", {}).get("hasMore", False):
            break
        offset += 20
        time.sleep(0.8)
    return sirs


def nm_holo_variant(card):
    """Return the NM Holofoil variant dict, or best NM fallback."""
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint" and v.get("printing") == "Holofoil":
            return v
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint":
            return v
    return None


def extract_metrics(card, release_ts=None):
    v = nm_holo_variant(card)
    if not v:
        return None

    current = v.get("price") or 0
    if current <= 0:
        return None

    # API returns absolute $ change for 7d/30d; compute % from base price
    chg7 = v.get("priceChange7d") or 0
    chg30 = v.get("priceChange30d") or 0
    max1y = v.get("maxPrice1y") or current
    min1y = v.get("minPrice1y") or current
    max1y_date = (v.get("maxPriceAllTimeDate") or "")[:10]
    min1y_date = (v.get("minPriceAllTimeDate") or "")[:10]

    base7 = current - chg7
    base30 = current - chg30
    chg7_pct = (chg7 / base7 * 100) if base7 > 0 else 0
    chg30_pct = (chg30 / base30 * 100) if base30 > 0 else 0
    pct_from_peak = ((current - max1y) / max1y * 100) if max1y > 0 else 0

    # Price history: API format is [{"p": price, "t": unix_timestamp}, ...]
    # Trim to post-release to exclude pre-release speculation prices
    hist = v.get("priceHistory", [])
    accel_mom = None
    accel_d2  = None
    ytd_pct = None
    if hist:
        hist_sorted = sorted(hist, key=lambda x: x.get("t", 0))
        if release_ts:
            hist_sorted = [h for h in hist_sorted if h.get("t", 0) >= release_ts]
        prices = [h["p"] for h in hist_sorted if h.get("p", 0) > 0]
        timestamps = [h["t"] for h in hist_sorted if h.get("p", 0) > 0]

        if prices:
            accel_mom = accel_momentum(prices)
            accel_d2  = accel_d2_price(prices, smooth_window=14)

            # YTD: Jan 1 2026 unix = 1735689600
            ytd_start_ts = 1735689600
            ytd_entries = [(ts, p) for ts, p in zip(timestamps, prices) if ts >= ytd_start_ts]
            if ytd_entries:
                p_jan = ytd_entries[0][1]
                if p_jan > 0:
                    ytd_pct = round((current - p_jan) / p_jan * 100, 2)

    return {
        "card_id": card.get("id", ""),
        "card_name": card.get("name", ""),
        "set_name": card.get("set_name", ""),
        "set_id": card.get("set", ""),
        "card_number": card.get("number", ""),
        "rarity": card.get("rarity", ""),
        "current_price": round(current, 2),
        "price_7d_chg": round(chg7, 2),
        "price_7d_chg_pct": round(chg7_pct, 2),
        "price_30d_chg": round(chg30, 2),
        "price_30d_chg_pct": round(chg30_pct, 2),
        # accel_momentum: 2nd deriv of 7d rolling % return, sampled weekly. Unit: %/week²
        # accel_d2_price: 2nd deriv of daily % returns, 14d smoothed. Unit: %/day²
        # Both positive = price growth speeding up. accel_d2_price reacts faster but is noisier.
        "accel_momentum": accel_mom,
        "accel_d2_price": accel_d2,
        "max_price_365d": round(max1y, 2),
        "max_price_365d_date": max1y_date,
        "min_price_365d": round(min1y, 2),
        "min_price_365d_date": min1y_date,
        "pct_from_peak": round(pct_from_peak, 2),
        "ytd_chg_pct": ytd_pct,
    }


def main():
    all_sirs = []
    total_sets = len(ALL_SETS)
    for i, set_id in enumerate(ALL_SETS, 1):
        print(f"[{i:2d}/{total_sets}] {set_id}")
        sirs = fetch_sirs_from_set(set_id)
        print(f"        → {len(sirs)} SIRs found")
        release_ts = SET_RELEASE_TS.get(set_id)
        for card in sirs:
            row = extract_metrics(card, release_ts=release_ts)
            if row:
                all_sirs.append(row)
        time.sleep(1.0)  # extra buffer between sets

    print(f"\nTotal raw SIRs collected: {len(all_sirs)}")

    # Deduplicate by card_id, keep highest-priced variant
    seen = {}
    for row in all_sirs:
        cid = row["card_id"]
        if cid not in seen or row["current_price"] > seen[cid]["current_price"]:
            seen[cid] = row
    deduped = list(seen.values())

    # Rank by current price descending
    deduped.sort(key=lambda x: x["current_price"], reverse=True)
    top100 = deduped[:100]

    print(f"Unique SIRs after dedup: {len(deduped)}")
    print(f"Writing top {len(top100)} to {OUT}\n")

    fields = [
        "rank", "card_name", "set_name", "set_id", "card_number",
        "current_price", "price_7d_chg", "price_7d_chg_pct",
        "price_30d_chg", "price_30d_chg_pct",
        "accel_momentum",   # 2nd deriv of 7d rolling % return, weekly samples — smoother, lagged
        "accel_d2_price",   # 2nd deriv of daily % returns, 14d smoothed — faster, noisier
        "max_price_365d", "max_price_365d_date",
        "min_price_365d", "min_price_365d_date",
        "pct_from_peak", "ytd_chg_pct",
    ]

    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for rank, row in enumerate(top100, 1):
            row["rank"] = rank
            w.writerow(row)

    print("Top 20 SIRs by price:")
    print(f"{'Rank':<5} {'Card':<35} {'Set':<30} {'Price':>8} {'7d%':>7} {'30d%':>7} {'Accel_Mom':>10} {'Accel_D2':>10} {'Peak':>8} {'From Peak':>10}")
    print("-" * 130)
    for row in top100[:20]:
        mom_str = f"{row['accel_momentum']:+.2f}" if row['accel_momentum'] is not None else "  N/A"
        d2_str  = f"{row['accel_d2_price']:+.6f}" if row['accel_d2_price'] is not None else "  N/A"
        chg7 = f"{row['price_7d_chg_pct']:+.1f}%" if row['price_7d_chg_pct'] else "  N/A"
        chg30 = f"{row['price_30d_chg_pct']:+.1f}%" if row['price_30d_chg_pct'] else "  N/A"
        peak_diff = f"{row['pct_from_peak']:+.1f}%" if row['pct_from_peak'] else "  N/A"
        name = row['card_name'][:33]
        set_short = row['set_name'][:28]
        print(f"{row['rank']:<5} {name:<35} {set_short:<30} ${row['current_price']:>7.2f} {chg7:>7} {chg30:>7} {mom_str:>10} {d2_str:>10} ${row['max_price_365d']:>7.2f} {peak_diff:>10}")

    print(f"\nSaved: {OUT}")


if __name__ == "__main__":
    main()
