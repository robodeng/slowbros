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
SET_ID = "sv05-temporal-forces-pokemon"
OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "../data/temporal_forces_sample.csv")


def fetch_all_cards():
    all_cards = []
    offset = 0
    while True:
        r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params={
            "set": SET_ID, "limit": 20, "offset": offset
        })
        data = r.json()
        if "data" not in data:
            print(f"Error: {data}")
            break
        all_cards.extend(data["data"])
        print(f"  Fetched {len(all_cards)} / {data['meta']['total']}")
        if not data["meta"]["hasMore"]:
            remaining = data["_metadata"]["apiDailyRequestsRemaining"]
            print(f"  Daily requests remaining: {remaining}")
            break
        offset += 20
        time.sleep(0.3)
    return all_cards


def build_rows(sirs):
    rows = []
    for card in sirs:
        for variant in card.get("variants", []):
            history = variant.get("priceHistory", [])
            if not history:
                continue
            for point in history:
                date_str = datetime.fromtimestamp(point["t"], tz=timezone.utc).strftime("%Y-%m-%d")
                rows.append({
                    # Card metadata
                    "card_id":                  card["id"],
                    "card_name":                card["name"],
                    "set":                      card["set"],
                    "set_name":                 card["set_name"],
                    "card_number":              card["number"],
                    "rarity":                   card["rarity"],
                    "tcgplayer_id":             card["tcgplayerId"],
                    "details":                  card.get("details", ""),
                    # Variant metadata
                    "variant_id":               variant["id"],
                    "condition":                variant["condition"],
                    "printing":                 variant["printing"],
                    "language":                 variant["language"],
                    # Price history point
                    "date":                     date_str,
                    "price":                    point["p"],
                    # Current price & 7d stats
                    "current_price":            variant.get("price"),
                    "price_change_24hr":        variant.get("priceChange24hr"),
                    "price_change_7d":          variant.get("priceChange7d"),
                    "avg_price_7d":             variant.get("avgPrice7d"),
                    "min_price_7d":             variant.get("minPrice7d"),
                    "max_price_7d":             variant.get("maxPrice7d"),
                    "stddev_7d":                variant.get("stddevPopPrice7d"),
                    "cov_7d":                   variant.get("covPrice7d"),
                    "iqr_7d":                   variant.get("iqrPrice7d"),
                    "trend_slope_7d":           variant.get("trendSlope7d"),
                    "price_changes_count_7d":   variant.get("priceChangesCount7d"),
                    # 30d stats
                    "price_change_30d":         variant.get("priceChange30d"),
                    "avg_price_30d":            variant.get("avgPrice30d"),
                    "min_price_30d":            variant.get("minPrice30d"),
                    "max_price_30d":            variant.get("maxPrice30d"),
                    "stddev_30d":               variant.get("stddevPopPrice30d"),
                    "cov_30d":                  variant.get("covPrice30d"),
                    "iqr_30d":                  variant.get("iqrPrice30d"),
                    "trend_slope_30d":          variant.get("trendSlope30d"),
                    "price_changes_count_30d":  variant.get("priceChangesCount30d"),
                    "price_relative_30d":       variant.get("priceRelativeTo30dRange"),
                    # 90d stats
                    "price_change_90d":         variant.get("priceChange90d"),
                    "avg_price_90d":            variant.get("avgPrice90d"),
                    "min_price_90d":            variant.get("minPrice90d"),
                    "max_price_90d":            variant.get("maxPrice90d"),
                    "stddev_90d":               variant.get("stddevPopPrice90d"),
                    "cov_90d":                  variant.get("covPrice90d"),
                    "iqr_90d":                  variant.get("iqrPrice90d"),
                    "trend_slope_90d":          variant.get("trendSlope90d"),
                    "price_changes_count_90d":  variant.get("priceChangesCount90d"),
                    "price_relative_90d":       variant.get("priceRelativeTo90dRange"),
                    # All-time
                    "min_price_all_time":       variant.get("minPriceAllTime"),
                    "min_price_all_time_date":  variant.get("minPriceAllTimeDate"),
                    "max_price_all_time":       variant.get("maxPriceAllTime"),
                    "max_price_all_time_date":  variant.get("maxPriceAllTimeDate"),
                })
    return rows


def main():
    print("Fetching all Temporal Forces cards...")
    all_cards = fetch_all_cards()

    sirs = [c for c in all_cards if c.get("rarity") == "Special Illustration Rare"]
    print(f"\nFound {len(sirs)} Special Illustration Rares:")
    for c in sirs:
        print(f"  #{c['number']} - {c['name']}")

    rows = build_rows(sirs)

    with open(OUTPUT_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nExported {len(rows)} rows -> temporal_forces_sample.csv")


if __name__ == "__main__":
    main()
