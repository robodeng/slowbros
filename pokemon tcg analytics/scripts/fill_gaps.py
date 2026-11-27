"""
Targeted gap-fill for sets where JustTCG had a platform outage
(Apr 24 – Jul 12, 2026 for SV10/ME01–ME03/ME-Ascended).

JustTCG has since backfilled their historical prices, so a fresh 180d
fetch now returns continuous data. This script bypasses the card-level
staleness skip and re-fetches every card in the target sets, appending
only rows that are not already in the local parquet.
"""

import os, time, json
from datetime import datetime, timezone, timedelta

import requests
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

BASE            = os.path.dirname(os.path.abspath(__file__))
HISTORY_PARQUET = os.path.join(BASE, "../data/sir_history_cache.parquet")
FETCH_LOG       = os.path.join(BASE, "../data/fetch_log.json")

TARGET_RARITIES = {"Special Illustration Rare", "Illustration Rare"}

# Sets to gap-fill (the ones with Apr–Jul 2026 outage holes)
GAP_SETS = [
    "sv10-destined-rivals-pokemon",
    "me01-mega-evolution-pokemon",
    "me02-phantasmal-flames-pokemon",
    "me-ascended-heroes-pokemon",
    "me03-perfect-order-pokemon",
]

# Release timestamps (same as main script)
from datetime import date as _date

def _ts(ymd):
    d = _date.fromisoformat(ymd)
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp()) + 86400

SET_RELEASE_TS = {
    "sv10-destined-rivals-pokemon":   _ts("2025-05-30"),
    "me01-mega-evolution-pokemon":    _ts("2025-09-26"),
    "me02-phantasmal-flames-pokemon": _ts("2025-11-14"),
    "me-ascended-heroes-pokemon":     _ts("2026-01-30"),
    "me03-perfect-order-pokemon":     _ts("2026-03-27"),
}


def load_existing_keys():
    if not os.path.exists(HISTORY_PARQUET):
        return set()
    df = pd.read_parquet(HISTORY_PARQUET, columns=["card_id", "condition", "printing", "date"])
    return set(zip(df["card_id"], df["condition"], df["printing"], df["date"]))


def fetch_all_cards(set_id):
    """Fetch every SIR/IR card in the set (no skip logic)."""
    cards, offset = [], 0
    quota = None
    while True:
        params = {"set": set_id, "limit": 20, "offset": offset, "priceHistoryDuration": "180d"}
        for attempt in range(3):
            try:
                r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params=params, timeout=30)
                if r.status_code == 429:
                    print("  rate limited — sleeping 10s")
                    time.sleep(10)
                    continue
                break
            except requests.exceptions.ReadTimeout:
                print(f"  timeout on attempt {attempt+1}, retrying…")
                time.sleep(5)
        else:
            print(f"  failed after 3 attempts, skipping offset {offset}")
            break

        if r.status_code != 200:
            print(f"  HTTP {r.status_code}")
            break

        data = r.json()
        quota = data.get("_metadata", {}).get("apiDailyRequestsRemaining")
        for c in data["data"]:
            if c.get("rarity") in TARGET_RARITIES:
                cards.append(c)
        if not data.get("meta", {}).get("hasMore", False):
            break
        offset += 20
        time.sleep(0.8)

    return cards, quota


def build_rows(card, release_ts, today, existing_keys):
    rows = []
    cid = card.get("id", "")
    for v in card.get("variants", []):
        if v.get("condition") != "Near Mint":
            continue
        cond, print_ = v.get("condition", ""), v.get("printing", "")
        hist = sorted(v.get("priceHistory", []), key=lambda x: x.get("t", 0))
        if release_ts:
            hist = [h for h in hist if h.get("t", 0) >= release_ts]
        for h in hist:
            if not h.get("p", 0):
                continue
            date_str = datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d")
            key = (cid, cond, print_, date_str)
            if key in existing_keys:
                continue
            rows.append({
                "card_id":           cid,
                "card_name":         card.get("name", ""),
                "set_id":            card.get("set", ""),
                "set_name":          card.get("set_name", ""),
                "card_number":       card.get("number", ""),
                "rarity":            card.get("rarity", ""),
                "condition":         cond,
                "printing":          print_,
                "date":              date_str,
                "price":             round(h["p"], 2),
                "current_price":     round(v.get("price") or 0, 2),
                "price_7d_chg":      round(v.get("priceChange7d") or 0, 2),
                "price_30d_chg":     round(v.get("priceChange30d") or 0, 2),
                "max_price_1y":      round(v.get("maxPrice1y") or 0, 2),
                "max_price_1y_date": (v.get("maxPriceAllTimeDate") or "")[:10],
                "min_price_1y":      round(v.get("minPrice1y") or 0, 2),
                "min_price_1y_date": (v.get("minPriceAllTimeDate") or "")[:10],
                "fetched_date":      today,
            })
            existing_keys.add(key)
    return rows


def main():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print(f"Gap-fill run — {today}")
    print(f"Target sets: {GAP_SETS}\n")

    existing_keys = load_existing_keys()
    print(f"Existing row keys loaded: {len(existing_keys):,}\n")

    all_new_rows = []
    last_quota = None

    for set_id in GAP_SETS:
        release_ts = SET_RELEASE_TS.get(set_id)
        print(f"── {set_id}")
        cards, quota = fetch_all_cards(set_id)
        if quota is not None:
            last_quota = quota
        print(f"   {len(cards)} SIR/IR cards fetched | quota={quota}")

        new_rows = []
        for card in cards:
            rows = build_rows(card, release_ts, today, existing_keys)
            new_rows.extend(rows)

        print(f"   {len(new_rows)} new rows (gap-filling)")
        all_new_rows.extend(new_rows)
        time.sleep(1.5)

        if last_quota is not None and last_quota < 20:
            print(f"\nWARNING: only {last_quota} requests left — stopping")
            break

    print(f"\nTotal new rows: {len(all_new_rows)}")

    if all_new_rows:
        new_df = pd.DataFrame(all_new_rows)
        existing_df = pd.read_parquet(HISTORY_PARQUET)
        combined = pd.concat([existing_df, new_df], ignore_index=True)
        combined.to_parquet(HISTORY_PARQUET, index=False)
        print(f"Appended → {HISTORY_PARQUET}")
        print(f"Total rows now: {len(combined):,}")

        # Show coverage improvement per set
        print("\nPost-fill gap check (NM Holofoil):")
        nm = combined[(combined["condition"] == "Near Mint") & (combined["printing"] == "Holofoil")]
        for sid in GAP_SETS:
            s = nm[nm["set_id"] == sid]
            if s.empty:
                continue
            dates = sorted(s["date"].unique())
            gaps = []
            prev = None
            for d in dates:
                dt = __import__("datetime").datetime.strptime(d, "%Y-%m-%d")
                if prev and (dt - prev).days > 3:
                    gaps.append(f"{prev.date()}→{dt.date()} ({(dt-prev).days}d)")
                prev = dt
            gap_str = ", ".join(gaps) if gaps else "none"
            print(f"  {sid}: {len(dates)} dates, {s['card_id'].nunique()} cards | gaps: {gap_str}")
    else:
        print("Nothing new to append — data was already complete.")

    # Update fetch log so main script doesn't double-fetch today
    if os.path.exists(FETCH_LOG):
        with open(FETCH_LOG) as f:
            log = json.load(f)
    else:
        log = {}
    for sid in GAP_SETS:
        log[sid] = today
    with open(FETCH_LOG, "w") as f:
        json.dump(log, f, indent=2)
    print(f"\nFetch log updated for {len(GAP_SETS)} sets.")
    if last_quota is not None:
        print(f"API quota remaining: {last_quota}")


if __name__ == "__main__":
    main()
