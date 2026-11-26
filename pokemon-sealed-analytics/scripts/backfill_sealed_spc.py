"""
Adds the "SPC" (Special / Premium Collection) category to sealed_history_cache.csv.

These products (Premium Figure Collection, Super-Premium Collection, Special/
Illustration Collection boxes, single-character "ex Collection" boxes) were
never tracked at all before — fetch_sealed_incremental.py's category
classifier had no bucket for them, so they fell into "Other" and were dropped.

Confirmed with the user: SPC means the full boxed collector-tier products
(similar investment tier to ETBs), NOT the small accessory items in the same
"Collection" naming family (Mini Tin, Binder Collection, Poster Collection,
Tech Sticker Collection, Pin Collection) — those stay excluded.

Same priceHistoryDuration=180d backfill approach as backfill_sealed_history.py,
scoped to just this new category so existing rows aren't refetched.
"""

import os, re, time, requests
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

EXCLUDE_PAT = re.compile(
    r"case|tech sticker|binder collection|poster collection|pin collection|sticker collection",
    re.I,
)
INCLUDE_PAT = re.compile(
    r"premium.*collection|special illustration collection|illustration collection|\bex collection\b",
    re.I,
)

def is_spc(name):
    if EXCLUDE_PAT.search(name):
        return False
    return bool(INCLUDE_PAT.search(name))


def fetch_sealed_products_with_history(set_id):
    rows, offset, limit = [], 0, 100
    while True:
        r = requests.get(
            f"{BASE_URL}/cards",
            headers=HEADERS,
            params={"set": set_id, "condition": "Sealed", "limit": limit,
                     "offset": offset, "priceHistoryDuration": HISTORY_DURATION},
            timeout=30,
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


def build_rows(prod, set_id, existing_keys):
    if not is_spc(prod["name"]):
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
            "category":         "SPC",
            "msrp":             None,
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
    print(f"SPC backfill — priceHistoryDuration={HISTORY_DURATION}\n")

    existing = pd.read_csv(HISTORY_CSV, usecols=["product_id", "date"])
    existing_keys = set(zip(existing["product_id"], existing["date"]))
    print(f"Existing row keys: {len(existing_keys):,}\n")

    total_new = 0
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
                set_rows.extend(build_rows(prod, set_id, existing_keys))
            except Exception as e:
                print(f"  x skipped product {prod.get('id')}: {e}")

        spc_products = sorted(set(r["product_id"] for r in set_rows))
        print(f"  -> {len(set_rows)} new daily rows across {len(spc_products)} SPC products")

        if set_rows:
            pd.DataFrame(set_rows).to_csv(HISTORY_CSV, mode="a", header=False, index=False)
        total_new += len(set_rows)
        time.sleep(SLEEP)

    print(f"\nTotal new SPC rows appended: {total_new}")


if __name__ == "__main__":
    main()
