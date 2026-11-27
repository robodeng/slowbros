"""
One-shot fetch of SWSH-era "Alternate Art" VMAX/VSTAR chase cards — the closest
SWSH-era analog to SV's Special Illustration Rare and SM's Tag Team GX Alt Full Art:
character-featuring full-art secret/ultra rares.

Scope: core 12 mainline SWSH sets (excludes Trainer Gallery / Shiny Vault / Galarian
Gallery subsets, to mirror the "core sets only" scoping used for Tag Team GX).

Identified by name pattern "(Alternate Art)" or "(Alternate Art Secret)" — verified
against SWSH07 Evolving Skies (Umbreon VMAX (Alternate Art Secret), etc).

Output: data/swsh_altart_snapshot.csv
"""

import os, re, time, csv
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_CSV = os.path.join(BASE, "../data/swsh_altart_snapshot.csv")

SETS = {
    "swsh01-sword-shield-base-set-pokemon": "SWSH01: Sword & Shield Base Set",
    "swsh02-rebel-clash-pokemon":           "SWSH02: Rebel Clash",
    "swsh03-darkness-ablaze-pokemon":       "SWSH03: Darkness Ablaze",
    "champion-s-path-pokemon":              "Champion's Path",
    "swsh04-vivid-voltage-pokemon":         "SWSH04: Vivid Voltage",
    "swsh05-battle-styles-pokemon":         "SWSH05: Battle Styles",
    "shining-fates-pokemon":                "Shining Fates",
    "swsh06-chilling-reign-pokemon":        "SWSH06: Chilling Reign",
    "swsh07-evolving-skies-pokemon":        "SWSH07: Evolving Skies",
    "swsh08-fusion-strike-pokemon":         "SWSH08: Fusion Strike",
    "swsh09-brilliant-stars-pokemon":       "SWSH09: Brilliant Stars",
    "swsh10-astral-radiance-pokemon":       "SWSH10: Astral Radiance",
    "swsh11-lost-origin-pokemon":           "SWSH11: Lost Origin",
    "swsh12-silver-tempest-pokemon":        "SWSH12: Silver Tempest",
    "swsh-crown-zenith-pokemon":            "SWSH: Crown Zenith",
}

ALT_ART_RE = re.compile(r".+\(Alternate Art( Secret)?\)")


def nm_variant(card):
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
        alt_art = [c for c in cards if ALT_ART_RE.match(c.get("name", "")) and c.get("rarity") != "Code Card"]
        print(f"  {len(cards)} total cards, {len(alt_art)} Alt Art cards")

        for c in alt_art:
            v = nm_variant(c)
            if not v:
                continue
            current = v.get("price") or 0
            if current <= 0:
                continue
            rows.append({
                "card_id":     c.get("id", ""),
                "card_name":   c.get("name", ""),
                "set_name":    set_name,
                "set_id":      set_id,
                "card_number": c.get("number", ""),
                "rarity":      c.get("rarity", ""),
                "current_price": round(current, 2),
                "api_chg_7d_pct":  v.get("priceChange7d"),
                "api_chg_30d_pct": v.get("priceChange30d"),
                "api_chg_90d_pct": v.get("priceChange90d"),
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
