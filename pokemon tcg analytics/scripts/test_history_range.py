import os
import requests
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS = {"x-api-key": API_KEY}

# Fetch Raging Bolt ex directly by card ID
r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params={
    "set": "sv05-temporal-forces-pokemon",
    "limit": 20,
    "orderBy": "price",
    "order": "desc",
})
data = r.json()
# Find first card that is not sealed
card = next((c for c in data["data"] if c.get("rarity") == "Special Illustration Rare"), data["data"][0])
print(f"Rarity filter result: {[c['rarity'] for c in data['data'][:5]]}")
print(f"Card: {card['name']} #{card['number']}")

for variant in card.get("variants", []):
    history = variant.get("priceHistory", [])
    if not history:
        continue
    dates = [datetime.fromtimestamp(p["t"], tz=timezone.utc) for p in history]
    dates.sort()
    print(f"\nVariant: {variant['condition']} / {variant['printing']}")
    print(f"  Total data points: {len(history)}")
    print(f"  Earliest date: {dates[0].strftime('%Y-%m-%d')}")
    print(f"  Latest date:   {dates[-1].strftime('%Y-%m-%d')}")
    print(f"  Date range:    {(dates[-1] - dates[0]).days} days")
