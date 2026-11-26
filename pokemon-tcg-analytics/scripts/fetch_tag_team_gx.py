"""
One-shot fetch of all Tag Team GX cards from the core 4 SM-era sets:
Team Up, Unbroken Bonds, Unified Minds, Cosmic Eclipse.

Tag Team GX cards are identified by name pattern "X & Y GX" (including
Full Art / Alternate Full Art / Secret variants). Pulls NM Holofoil
current price + 7d/30d change + 90d price history for movement analysis.

Output: data/tag_team_gx_snapshot.csv
"""

import os, re, time, csv
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_CSV = os.path.join(BASE, "../data/tag_team_gx_snapshot.csv")

SETS = {
    "sm-team-up-pokemon":         "SM - Team Up",
    "sm-unbroken-bonds-pokemon":  "SM - Unbroken Bonds",
    "sm-unified-minds-pokemon":   "SM - Unified Minds",
    "sm-cosmic-eclipse-pokemon":  "SM - Cosmic Eclipse",
}

TAG_TEAM_RE = re.compile(r".+ & .+ GX")


def nm_variant(card):
    """Prefer NM Holofoil, fall back to any NM variant."""
    candidates = [v for v in card.get("variants", []) if v.get("condition") == "Near Mint"]
    if not candidates:
        return None
    for v in candidates:
        if "holofoil" in (v.get("printing") or "").lower():
            return v
    return candidates[0]


def fetch_set_cards(set_id):
    cards = []
    offset = 0
    while True:
        params = {"set": set_id, "limit": 20, "offset": offset, "priceHistoryDuration": "90d"}
        while True:
            r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params=params, timeout=20)
            if r.status_code == 429:
                print("  rate limited, sleeping 10s")
                time.sleep(10)
                continue
            r.raise_for_status()
            break
        data = r.json()
        cards.extend(data["data"])
        if not data.get("meta", {}).get("hasMore", False):
            break
        offset += 20
        time.sleep(0.5)
    return cards


def main():
    if not API_KEY:
        raise SystemExit("JUSTTCG_API_KEY not set")

    rows = []
    for set_id, set_name in SETS.items():
        print(f"Fetching {set_name} ({set_id})...")
        cards = fetch_set_cards(set_id)
        tag_team = [c for c in cards if TAG_TEAM_RE.match(c.get("name", ""))]
        print(f"  {len(cards)} total cards, {len(tag_team)} Tag Team GX cards")

        for c in tag_team:
            v = nm_variant(c)
            if not v:
                continue
            current = v.get("price") or 0
            if current <= 0:
                continue
            chg7  = v.get("priceChange7d") or 0
            chg30 = v.get("priceChange30d") or 0
            hist = sorted(v.get("priceHistory", []), key=lambda x: x.get("t", 0))
            first_price = next((h["p"] for h in hist if h.get("p", 0) > 0), current)

            rows.append({
                "card_id":     c.get("id", ""),
                "card_name":   c.get("name", ""),
                "set_name":    set_name,
                "set_id":      set_id,
                "card_number": c.get("number", ""),
                "rarity":      c.get("rarity", ""),
                "printing":    v.get("printing", ""),
                "current_price": round(current, 2),
                "price_7d_chg":  round(chg7, 2),
                "price_30d_chg": round(chg30, 2),
                "price_90d_ago": round(first_price, 2),
                "price_90d_chg": round(current - first_price, 2),
                "price_90d_chg_pct": round((current - first_price) / first_price * 100, 2) if first_price > 0 else 0,
            })

    rows.sort(key=lambda r: -r["current_price"])

    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    total = sum(r["current_price"] for r in rows)
    print(f"\nWrote {len(rows)} rows to {OUT_CSV}")
    print(f"Total basket value: ${total:,.2f}")


if __name__ == "__main__":
    main()
