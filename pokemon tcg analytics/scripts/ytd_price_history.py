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
OUTPUT_FILE = os.path.join(os.path.dirname(__file__), "../data/ytd_price_history.csv")

YTD_START = datetime(2026, 1, 1, tzinfo=timezone.utc)
YTD_END = datetime(2026, 4, 18, 23, 59, 59, tzinfo=timezone.utc)


def fetch_all_cards():
    all_cards = []
    offset = 0
    while True:
        r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params={
            "set": SET_ID,
            "limit": 20,
            "offset": offset,
            "priceHistoryDuration": "1y",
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
        time.sleep(0.8)
    return all_cards


def build_rows(cards):
    rows = []
    for card in cards:
        for variant in card.get("variants", []):
            history = variant.get("priceHistory", [])
            if not history:
                continue
            for point in history:
                ts = datetime.fromtimestamp(point["t"], tz=timezone.utc)
                if not (YTD_START <= ts <= YTD_END):
                    continue
                rows.append({
                    "card_id":                  card["id"],
                    "card_name":                card["name"],
                    "set":                      card["set"],
                    "set_name":                 card["set_name"],
                    "card_number":              card["number"],
                    "rarity":                   card["rarity"],
                    "tcgplayer_id":             card["tcgplayerId"],
                    "details":                  card.get("details", ""),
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
    print("Fetching all Temporal Forces cards with 1y price history...")
    all_cards = fetch_all_cards()

    sirs = [c for c in all_cards if c.get("rarity") == "Special Illustration Rare"]
    print(f"\nFound {len(sirs)} Special Illustration Rares")

    rows = build_rows(sirs)

    if not rows:
        print("No rows — checking rarity values in data:")
        rarities = set(c.get("rarity") for c in all_cards[:20])
        print(f"  Sample rarities: {rarities}")
        print("Falling back to all cards...")
        rows = build_rows(all_cards[:5])

    if not rows:
        print("Still no rows. Exiting.")
        return

    with open(OUTPUT_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    card_names = sorted(set(r["card_name"] for r in rows))
    date_range = sorted(set(r["date"] for r in rows))
    print(f"\nExported {len(rows)} rows -> ytd_price_history.csv")
    print(f"Date range: {date_range[0]} to {date_range[-1]} ({len(date_range)} days)")
    print(f"Cards: {len(card_names)}")
    print(f"Sample cards: {card_names[:5]}")


if __name__ == "__main__":
    main()
