"""
Fetch 90-day daily price history for all Tag Team GX cards (core 4 SM-era sets) —
90d is the deepest daily-granularity window this API plan honors; requesting 1y
silently truncates to 7 days (verified empirically).

Definitions (confirmed with user):
  Velocity(window)     = % price change over the trailing `window` days
  Acceleration(window) = Velocity(last `window` days) - Velocity(prior `window` days)
                          e.g. accel_30d = ret[-30:] - ret[-60:-30]

For the 6mo-1y horizon we don't have daily path data, so we fall back to the
API's precomputed minPrice1y/maxPrice1y to show where the card sits within its
trailing-1-year range (0 = at 1y low, 1 = at 1y high) as a cycle-position proxy.

Outputs:
  data/tag_team_gx_history.csv   — long format: card_id, date, price (90d window)
  data/tag_team_gx_snapshot.csv  — overwritten with velocity/accel/range columns
"""

import os, re, time, csv
from datetime import datetime, timezone
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

BASE = os.path.dirname(os.path.abspath(__file__))
HIST_CSV = os.path.join(BASE, "../data/tag_team_gx_history.csv")
SNAP_CSV = os.path.join(BASE, "../data/tag_team_gx_snapshot.csv")

SETS = {
    "sm-team-up-pokemon":         "SM - Team Up",
    "sm-unbroken-bonds-pokemon":  "SM - Unbroken Bonds",
    "sm-unified-minds-pokemon":   "SM - Unified Minds",
    "sm-cosmic-eclipse-pokemon":  "SM - Cosmic Eclipse",
}

TAG_TEAM_RE = re.compile(r".+ & .+ GX")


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


def velocity_at_offset(hist, window, offset_days):
    """% return over a `window`-day span ending `offset_days` before the last datapoint."""
    if len(hist) < 2:
        return None
    last_t, _ = hist[-1]
    end_target   = last_t - offset_days * 86400
    start_target = end_target - window * 86400
    end_candidates   = [p for t, p in hist if t <= end_target]
    start_candidates = [p for t, p in hist if t <= start_target]
    if not end_candidates or not start_candidates:
        return None
    end_p, start_p = end_candidates[-1], start_candidates[-1]
    if start_p <= 0:
        return None
    return round((end_p - start_p) / start_p * 100, 2)


def acceleration(hist, window):
    v_recent = velocity_at_offset(hist, window, 0)
    v_prior  = velocity_at_offset(hist, window, window)
    if v_recent is None or v_prior is None:
        return None
    return round(v_recent - v_prior, 2)


def main():
    if not API_KEY:
        raise SystemExit("JUSTTCG_API_KEY not set")

    hist_rows = []
    snap_rows = []

    for set_id, set_name in SETS.items():
        print(f"Fetching {set_name} ({set_id})...")
        cards = fetch_set_cards(set_id)
        tag_team = [c for c in cards if TAG_TEAM_RE.match(c.get("name", "")) and c.get("rarity") != "Code Card"]
        print(f"  {len(cards)} total cards, {len(tag_team)} Tag Team GX cards")

        for c in tag_team:
            v = nm_variant(c)
            if not v:
                continue
            current = v.get("price") or 0
            if current <= 0:
                continue

            raw_hist = sorted(v.get("priceHistory") or [], key=lambda x: x.get("t", 0))
            hist = [(h["t"], h["p"]) for h in raw_hist if h.get("p", 0) > 0]
            if hist and hist[-1][1] != current:
                hist.append((int(datetime.now(timezone.utc).timestamp()), current))

            for t, p in hist:
                hist_rows.append({
                    "card_id": c.get("id", ""),
                    "card_name": c.get("name", ""),
                    "set_name": set_name,
                    "date": datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d"),
                    "price": round(p, 2),
                })

            min1y = v.get("minPrice1y") or 0
            max1y = v.get("maxPrice1y") or 0
            range_pos_1y = None
            if max1y > min1y:
                range_pos_1y = round((current - min1y) / (max1y - min1y), 3)

            snap_rows.append({
                "card_id":     c.get("id", ""),
                "card_name":   c.get("name", ""),
                "set_name":    set_name,
                "set_id":      set_id,
                "card_number": c.get("number", ""),
                "rarity":      c.get("rarity", ""),
                "printing":    v.get("printing", ""),
                "current_price": round(current, 2),
                "history_days": round((hist[-1][0] - hist[0][0]) / 86400) if hist else 0,
                # API-native cumulative % returns (authoritative, not recomputed)
                "api_chg_7d_pct":  v.get("priceChange7d"),
                "api_chg_30d_pct": v.get("priceChange30d"),
                "api_chg_90d_pct": v.get("priceChange90d"),
                # our windowed velocity/acceleration, computed from the full 90d daily series
                "vel_30d_pct":   velocity_at_offset(hist, 30, 0),
                "vel_prior30d_pct": velocity_at_offset(hist, 30, 30),  # days 30-60 ago
                "accel_30d_pct": acceleration(hist, 30),
                "vel_90d_pct":   velocity_at_offset(hist, 90, 0),
                # 1y range position (proxy for 6mo-1y positioning; no daily path available)
                "min_price_1y": min1y,
                "max_price_1y": max1y,
                "range_pos_1y": range_pos_1y,  # 0 = at 1y low, 1 = at 1y high
            })

    snap_rows.sort(key=lambda r: -r["current_price"])

    with open(HIST_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["card_id", "card_name", "set_name", "date", "price"])
        w.writeheader()
        w.writerows(hist_rows)

    with open(SNAP_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(snap_rows[0].keys()))
        w.writeheader()
        w.writerows(snap_rows)

    total = sum(r["current_price"] for r in snap_rows)
    max_days = max(r["history_days"] for r in snap_rows)
    print(f"\nWrote {len(hist_rows)} history rows, {len(snap_rows)} snapshot rows")
    print(f"Total basket value: ${total:,.2f}")
    print(f"Max history depth available: {max_days} days")


if __name__ == "__main__":
    main()
