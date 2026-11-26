import os
import csv
import time
import requests
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS = {"x-api-key": API_KEY}
OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "../data/top100_sir_365d.csv")

SV_SET_IDS = [
    "sv01-scarlet-violet-base-set-pokemon",
    "sv02-paldea-evolved-pokemon",
    "sv03-obsidian-flames-pokemon",
    "sv04-paradox-rift-pokemon",
    "sv05-temporal-forces-pokemon",
    "sv06-twilight-masquerade-pokemon",
    "sv07-stellar-crown-pokemon",
    "sv08-surging-sparks-pokemon",
    "sv09-journey-together-pokemon",
    "sv10-destined-rivals-pokemon",
    "sv-black-bolt-pokemon",
    "sv-paldean-fates-pokemon",
    "sv-prismatic-evolutions-pokemon",
    "sv-scarlet-violet-151-pokemon",
    "sv-shrouded-fable-pokemon",
    "sv-white-flare-pokemon",
]

HISTORY_START = datetime(2025, 4, 19, tzinfo=timezone.utc)  # ~365d ago from today


def fetch_sirs_from_set(set_id):
    sirs = []
    offset = 0
    while True:
        r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params={
            "set": set_id,
            "limit": 20,
            "offset": offset,
            "priceHistoryDuration": "1y",
        })
        if r.status_code == 429:
            print(f"    Rate limited, sleeping 5s...")
            time.sleep(5)
            continue
        data = r.json()
        if "data" not in data:
            print(f"    Error for {set_id}: {data}")
            break
        cards = data["data"]
        for c in cards:
            if c.get("rarity") == "Special Illustration Rare":
                sirs.append(c)
        if not data["meta"]["hasMore"]:
            break
        offset += 20
        time.sleep(0.8)
    return sirs


def nm_holofoil_price(card):
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint" and v.get("printing") == "Holofoil":
            return v.get("price") or 0
    # fallback: any NM variant
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint":
            return v.get("price") or 0
    return 0


def build_rows(card):
    rows = []
    for variant in card.get("variants", []):
        if variant.get("condition") != "Near Mint":
            continue
        history = variant.get("priceHistory", [])
        for point in history:
            ts = datetime.fromtimestamp(point["t"], tz=timezone.utc)
            if ts < HISTORY_START:
                continue
            rows.append({
                "card_id":                  card["id"],
                "card_name":                card["name"],
                "set_id":                   card["set"],
                "set_name":                 card["set_name"],
                "card_number":              card["number"],
                "rarity":                   card["rarity"],
                "tcgplayer_id":             card["tcgplayerId"],
                "variant_id":               variant["id"],
                "condition":                variant["condition"],
                "printing":                 variant["printing"],
                "language":                 variant["language"],
                "date":                     ts.strftime("%Y-%m-%d"),
                "price":                    point["p"],
                "current_price":            variant.get("price"),
                "price_change_7d":          variant.get("priceChange7d"),
                "price_change_30d":         variant.get("priceChange30d"),
                "price_change_90d":         variant.get("priceChange90d"),
                "avg_price_7d":             variant.get("avgPrice7d"),
                "avg_price_30d":            variant.get("avgPrice30d"),
                "avg_price_90d":            variant.get("avgPrice90d"),
                "min_price_7d":             variant.get("minPrice7d"),
                "max_price_7d":             variant.get("maxPrice7d"),
                "min_price_30d":            variant.get("minPrice30d"),
                "max_price_30d":            variant.get("maxPrice30d"),
                "min_price_90d":            variant.get("minPrice90d"),
                "max_price_90d":            variant.get("maxPrice90d"),
                "min_price_1y":             variant.get("minPrice1y"),
                "max_price_1y":             variant.get("maxPrice1y"),
                "trend_slope_7d":           variant.get("trendSlope7d"),
                "trend_slope_30d":          variant.get("trendSlope30d"),
                "trend_slope_90d":          variant.get("trendSlope90d"),
                "min_price_all_time":       variant.get("minPriceAllTime"),
                "min_price_all_time_date":  variant.get("minPriceAllTimeDate"),
                "max_price_all_time":       variant.get("maxPriceAllTime"),
                "max_price_all_time_date":  variant.get("maxPriceAllTimeDate"),
            })
    return rows


def main():
    if not API_KEY:
        print("Error: JUSTTCG_API_KEY not set.")
        return

    # Phase 1: collect all SIRs across SV sets
    print("=== Phase 1: Collecting SIRs from all SV-era sets ===")
    all_sirs = []
    for set_id in SV_SET_IDS:
        print(f"Scanning {set_id}...")
        sirs = fetch_sirs_from_set(set_id)
        print(f"  Found {len(sirs)} SIRs")
        all_sirs.extend(sirs)

    print(f"\nTotal SIRs found: {len(all_sirs)}")

    # Phase 2: rank by NM Holofoil price, take top 100
    all_sirs.sort(key=nm_holofoil_price, reverse=True)
    top100 = all_sirs[:100]

    print(f"\n=== Top 100 SIRs by NM price ===")
    for i, c in enumerate(top100, 1):
        price = nm_holofoil_price(c)
        print(f"  {i:3}. ${price:7.2f}  {c['name']} ({c['set_name']})")

    # Phase 3: build rows from 365d history
    print(f"\n=== Phase 3: Building price history rows ===")
    all_rows = []
    for card in top100:
        rows = build_rows(card)
        all_rows.extend(rows)

    if not all_rows:
        print("No rows generated.")
        return

    with open(OUTPUT_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=all_rows[0].keys())
        writer.writeheader()
        writer.writerows(all_rows)

    dates = sorted(set(r["date"] for r in all_rows))
    cards_in_output = sorted(set(r["card_name"] for r in all_rows))
    print(f"\nExported {len(all_rows)} rows -> top100_sir_365d.csv")
    print(f"Date range: {dates[0]} to {dates[-1]} ({len(dates)} days)")
    print(f"Unique cards: {len(cards_in_output)}")


if __name__ == "__main__":
    main()
