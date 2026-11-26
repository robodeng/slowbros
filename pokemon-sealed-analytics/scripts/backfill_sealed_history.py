"""
One-time backfill for sealed_history_cache.csv.

fetch_sealed_incremental.py only ever wrote a snapshot for "today" — it never
requested priceHistory, so the cache only has whatever handful of dates someone
happened to run it on (2026-05-02 / 05-22 / 09-02 / 09-22), leaving a 103-day
hole between 05-22 and 09-02.

The /cards endpoint supports a priceHistoryDuration param (same one
fetch_sir_incremental.py uses for cards) that also works for condition=Sealed
listings and returns a real daily priceHistory array per variant. This pulls
that array for every tracked set/product and inserts any date not already in
the cache — closing the gap in one pass instead of waiting for future manual
runs to happen to land on the missing days.

Non-'price' columns (7d/30d change, averages, etc.) are rolling stats computed
by JustTCG as of *now* — the API has no point-in-time value for what "30d
change" looked like on a past date, so backfilled rows carry today's snapshot
value for those fields, same convention fetch_sir_incremental.py already uses
for card history backfill.
"""

import os, time, requests
import pandas as pd
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

DATA_DIR    = os.path.join(os.path.dirname(__file__), "..", "data")
HISTORY_CSV = os.path.join(DATA_DIR, "sealed_history_cache.csv")

SLEEP = 0.3
HISTORY_DURATION = "180d"

TARGET_SETS = [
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
    "sv-black-bolt-pokemon",
    "sv-white-flare-pokemon",
    "me01-mega-evolution-pokemon",
    "me02-phantasmal-flames-pokemon",
    "me-ascended-heroes-pokemon",
    "me03-perfect-order-pokemon",
    "me04-chaos-rising-pokemon",
]

MSRP = {
    "Booster Box":                     143.64,
    "Pokemon Center Elite Trainer Box": 64.99,
    "Elite Trainer Box":                49.99,
    "Booster Bundle":                   29.99,
}

def msrp_for(name):
    for keyword, price in MSRP.items():
        if keyword in name:
            return price
    return None


def product_category(name):
    n = name.lower()
    if "half booster box" in n:
        return "Other"
    if "pokemon center elite trainer box" in n:
        return "PC ETB"
    if "elite trainer box" in n and "case" not in n:
        return "ETB"
    if "booster box" in n and "case" not in n:
        return "Booster Box"
    if "booster bundle" in n and "case" not in n:
        return "Booster Bundle"
    return "Other"


TARGET_CATEGORIES = {"PC ETB", "ETB", "Booster Box"}


def fetch_sealed_products_with_history(set_id):
    rows, offset, limit = [], 0, 100
    while True:
        r = requests.get(
            f"{BASE_URL}/cards",
            headers=HEADERS,
            params={"set": set_id, "condition": "Sealed", "limit": limit,
                     "offset": offset, "priceHistoryDuration": HISTORY_DURATION},
            timeout=20,
        )
        if r.status_code == 429:
            print("      rate limited — sleeping 10s")
            time.sleep(10)
            continue
        r.raise_for_status()
        data = r.json()
        page = data.get("data", [])
        if not page:
            break
        rows.extend(page)
        if len(page) < limit:
            break
        offset += limit
        time.sleep(SLEEP)
    return rows


def build_backfill_rows(prod, set_id, existing_keys):
    cat = product_category(prod["name"])
    if cat not in TARGET_CATEGORIES:
        return []
    v = prod["variants"][0] if prod.get("variants") else {}
    hist = sorted(v.get("priceHistory") or [], key=lambda x: x.get("t", 0))

    rows = []
    for h in hist:
        if not h.get("p"):
            continue
        date_str = datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d")
        key = (prod["id"], date_str)
        if key in existing_keys:
            continue
        rows.append({
            "product_id":       prod["id"],
            "product_name":     prod["name"],
            "set_id":           set_id,
            "set_name":         prod.get("set_name", ""),
            "category":         cat,
            "msrp":             msrp_for(prod["name"]),
            "tcgplayer_id":     prod.get("tcgplayerId"),
            "date":                date_str,
            "price":               round(h["p"], 2),
            "price_7d_chg":        v.get("priceChange7d"),
            "price_30d_chg":       v.get("priceChange30d"),
            "price_90d_chg":       v.get("priceChange90d"),
            "min_price_1y":        v.get("minPrice1y"),
            "max_price_1y":        v.get("maxPrice1y"),
            "min_price_alltime":   v.get("minPriceAllTime"),
            "max_price_alltime":   v.get("maxPriceAllTime"),
            "avg_price_7d":        v.get("avgPrice7d"),
            "avg_price_30d":       v.get("avgPrice30d"),
            "avg_price_90d":       v.get("avgPrice90d"),
            "cov_price_30d":       v.get("covPrice30d"),
            "cov_price_90d":       v.get("covPrice90d"),
            "trend_slope_30d":     v.get("trendSlope30d"),
            "trend_slope_90d":     v.get("trendSlope90d"),
            "price_changes_7d":    v.get("priceChangesCount7d"),
            "price_changes_30d":   v.get("priceChangesCount30d"),
            "min_price_7d":        v.get("minPrice7d"),
            "max_price_7d":        v.get("maxPrice7d"),
            "stddev_price_30d":    v.get("stddevPopPrice30d"),
        })
        existing_keys.add(key)
    return rows


def main():
    print(f"Sealed history backfill — priceHistoryDuration={HISTORY_DURATION}\n")

    existing = pd.read_csv(HISTORY_CSV, usecols=["product_id", "date"])
    existing_keys = set(zip(existing["product_id"], existing["date"]))
    print(f"Existing row keys: {len(existing_keys):,}\n")

    new_rows = []
    quota = None

    for i, set_id in enumerate(TARGET_SETS, 1):
        print(f"[{i:2d}/{len(TARGET_SETS)}] {set_id}", flush=True)
        try:
            products = fetch_sealed_products_with_history(set_id)
        except Exception as e:
            print(f"  x Error: {e}")
            continue

        set_rows = []
        for prod in products:
            try:
                set_rows.extend(build_backfill_rows(prod, set_id, existing_keys))
            except Exception as e:
                print(f"  x skipped product {prod.get('id')}: {e}")
        print(f"  -> {len(set_rows)} new daily rows across {len(products)} products")

        if set_rows:
            pd.DataFrame(set_rows).to_csv(HISTORY_CSV, mode="a", header=False, index=False)
        new_rows.extend(set_rows)
        time.sleep(SLEEP)

    print(f"\nTotal new rows appended: {len(new_rows)}")


if __name__ == "__main__":
    main()
