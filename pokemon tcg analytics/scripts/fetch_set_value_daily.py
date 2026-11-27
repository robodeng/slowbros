"""
Daily set-level total value — pulled live from JustTCG API.

For every Pokemon set from SWSH era onward:
  • Discovers sets via /sets endpoint (captures api_set_value_usd for free)
  • Fetches premium-rarity cards with adaptive history window:
      - No existing data → 180d (full backfill)
      - Data stale >6d   → 30d
      - Data fresh       → 7d   (daily top-up)
  • NM Holofoil preferred; best-NM fallback for SWSH era
  • filtered_value_usd = sum of per-date prices ≥ MIN_PRICE (SIR/IR/Secret Rare only)
  • api_set_value_usd   = API-computed total for ALL variants (from /sets discovery)
  • Appends only dates newer than what's already in the parquet

Output: data/set_value_history.parquet
  set_id | set_name | era | date | filtered_value_usd | qualifying_cards
       | api_set_value_usd | fetched_at
"""

import os, time, re
from datetime import datetime, date as _date, timedelta, timezone

import sys
import requests
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

BASE        = os.path.dirname(os.path.abspath(__file__))
OUT_PARQUET = os.path.join(BASE, "../data/set_value_history.parquet")

MIN_PRICE   = 50.0            # minimum card price to count toward filtered total
MIN_RELEASE = _date(2020, 1, 1)   # SWSH01 (Feb 2020)
LOW_QUOTA   = 30              # stop early if API quota falls below this
# Runs every EVERY_DAYS, not daily (2026-11-27): ~570 requests a run and the chase-cards
# dashboard doesn't read it, so daily runs alone would use ~17k of the 10k monthly cap.
# Each run asks for 30 days of history, so the gaps between runs are still filled.
EVERY_DAYS  = 14

# Sets with no investable premium cards — skip to save quota
SKIP_PATTERNS = re.compile(
    r"(mcdonald|battle-academy|trick-or-trade|my-first-battle"
    r"|energies-pokemon|player-placement|first-partner-collection"
    r"|30th-celebration|prize-pack-series)",
    re.IGNORECASE,
)

# Premium rarities per era
PREMIUM_RARITIES = {
    "swsh": {"Secret Rare", "Rainbow Rare"},
    "sv":   {"Special Illustration Rare", "Illustration Rare"},
    "me":   {"Special Illustration Rare", "Illustration Rare"},
}
FALLBACK_RARITIES = {
    "Secret Rare", "Rainbow Rare",
    "Special Illustration Rare", "Illustration Rare",
    "Hyper Rare",
}


def era_of(set_id: str) -> str:
    s = set_id.lower()
    if s.startswith("swsh"):  return "swsh"
    if s.startswith("me"):    return "me"
    return "sv"


def target_rarities(set_id: str) -> set:
    return PREMIUM_RARITIES.get(era_of(set_id), FALLBACK_RARITIES)


def history_window(since_date: str | None) -> str:
    """
    Adaptive lookback: full 180d on first fetch, 30d if stale, 7d if fresh.
    """
    if since_date is None:
        return "180d"
    days_stale = (datetime.now(timezone.utc).date() - _date.fromisoformat(since_date)).days
    if days_stale > 6:
        return "30d"
    return "7d"


# ── Set discovery ─────────────────────────────────────────────────────────────

def fetch_all_sets() -> list[dict]:
    """
    Fetch all sets from /sets, filter to SWSH era +, skip non-investment sets.
    Returns list with {set_id, set_name, release_date, api_set_value_usd}.
    """
    r = requests.get(
        f"{BASE_URL}/sets",
        headers=HEADERS,
        params={"game": "pokemon", "limit": 222},
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()

    sets = []
    for s in data.get("data", []):
        sid = s.get("id", "")
        if SKIP_PATTERNS.search(sid):
            continue
        raw = (s.get("release_date") or "")[:10]
        try:
            rel = _date.fromisoformat(raw)
        except Exception:
            continue
        if rel < MIN_RELEASE:
            continue
        sets.append({
            "set_id":             sid,
            "set_name":           s.get("name", ""),
            "release_date":       rel,
            "api_set_value_usd":  round(s.get("set_value_usd") or 0.0, 2),
        })

    sets.sort(key=lambda x: x["release_date"])
    return sets


# ── Card fetching ─────────────────────────────────────────────────────────────

def fetch_cards(set_id: str, rarities: set, window: str) -> tuple[list[dict], int | None]:
    cards, offset, quota = [], 0, None
    while True:
        for attempt in range(3):
            try:
                r = requests.get(
                    f"{BASE_URL}/cards",
                    headers=HEADERS,
                    params={"set": set_id, "limit": 20, "offset": offset,
                            "priceHistoryDuration": window},
                    timeout=30,
                )
                if r.status_code == 429:
                    # A spent daily/monthly quota also answers 429; retrying it looped for 10 h on
                    # 2026-11-27. Exit non-zero so the refresh script retries after the reset.
                    if "LIMIT_EXCEEDED" in r.text:
                        sys.exit("JustTCG request limit reached — stopping; resumes after the reset")
                    print("  rate limited → sleep 10s")
                    time.sleep(10)
                    continue
                break
            except requests.exceptions.ReadTimeout:
                print(f"  timeout (attempt {attempt+1}), retrying…")
                time.sleep(5)
        else:
            print(f"  gave up on {set_id} offset {offset}")
            break

        if r.status_code != 200:
            print(f"  HTTP {r.status_code} for {set_id}")
            break

        data = r.json()
        quota = data.get("_metadata", {}).get("apiDailyRequestsRemaining", quota)
        for c in data.get("data", []):
            if c.get("rarity") in rarities:
                cards.append(c)
        if not data.get("meta", {}).get("hasMore", False):
            break
        offset += 20
        time.sleep(0.7)

    return cards, quota


# ── Variant selection ──────────────────────────────────────────────────────────

def best_nm_variant(card: dict, era: str) -> dict | None:
    """
    SV/ME: Near Mint Holofoil only.
    SWSH:  NM Holofoil preferred, else NM variant with the most price history.
    """
    nm = [v for v in card.get("variants", []) if v.get("condition") == "Near Mint"]
    if not nm:
        return None
    holo = [v for v in nm if v.get("printing") == "Holofoil"]
    if holo:
        return holo[0]
    if era in ("sv", "me"):
        return None   # SV/ME must be Holofoil
    return max(nm, key=lambda v: len(v.get("priceHistory", [])), default=None)


# ── Aggregation ───────────────────────────────────────────────────────────────

def compute_daily_totals(
    cards: list[dict],
    set_id: str,
    set_name: str,
    era: str,
    api_set_value_usd: float,
    since_date: str | None,
) -> list[dict]:
    """
    For each date in card price histories, sum NM prices >= MIN_PRICE.
    Only processes dates strictly after since_date.
    """
    daily: dict[str, dict] = {}

    for card in cards:
        variant = best_nm_variant(card, era)
        if variant is None:
            continue
        for h in variant.get("priceHistory", []):
            price = h.get("p", 0)
            if not price:
                continue
            date_str = datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d")
            if since_date and date_str <= since_date:
                continue
            price = round(price, 2)
            if price < MIN_PRICE:
                continue
            if date_str not in daily:
                daily[date_str] = {"total": 0.0, "count": 0}
            daily[date_str]["total"] += price
            daily[date_str]["count"] += 1

    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {
            "set_id":               set_id,
            "set_name":             set_name,
            "era":                  era,
            "date":                 d,
            "filtered_value_usd":   round(agg["total"], 2),
            "qualifying_cards":     agg["count"],
            "api_set_value_usd":    api_set_value_usd,  # from /sets endpoint (all cards)
            "fetched_at":           fetched_at,
        }
        for d, agg in sorted(daily.items())
    ]


# ── Parquet helpers ───────────────────────────────────────────────────────────

def load_max_dates() -> dict[str, str]:
    if not os.path.exists(OUT_PARQUET):
        return {}
    df = pd.read_parquet(OUT_PARQUET, columns=["set_id", "date"])
    return df.groupby("set_id")["date"].max().to_dict()


def append_rows(new_rows: list[dict]) -> int:
    new_df = pd.DataFrame(new_rows)
    if os.path.exists(OUT_PARQUET):
        existing = pd.read_parquet(OUT_PARQUET)
        # Back-fill api_set_value_usd on today's rows for sets that only got card history
        combined = pd.concat([existing, new_df], ignore_index=True)
    else:
        combined = new_df
    combined = combined.sort_values(["set_id", "date"]).reset_index(drop=True)
    combined.to_parquet(OUT_PARQUET, index=False)
    return len(combined)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print(f"Set value daily fetch — {today}")
    print(f"Floor: ${MIN_PRICE:.0f}  |  Era cutoff: {MIN_RELEASE}\n")

    if os.path.exists(OUT_PARQUET):
        last = pd.read_parquet(OUT_PARQUET, columns=["fetched_at"])["fetched_at"].max()
        age = (datetime.now(timezone.utc).date() - _date.fromisoformat(str(last)[:10])).days
        if age < EVERY_DAYS:
            print(f"Not due: last run {str(last)[:10]} ({age}d ago), runs every {EVERY_DAYS} days.")
            return
    max_dates = load_max_dates()
    print(f"Existing parquet: {len(max_dates)} sets tracked\n")

    print("Discovering sets from JustTCG /sets…")
    sets = fetch_all_sets()
    print(f"Found {len(sets)} investable sets (SWSH+ era, non-promo)\n")
    time.sleep(0.8)

    all_new_rows = []
    quota = None
    skipped = 0
    no_cards = []

    for i, s in enumerate(sets, 1):
        set_id   = s["set_id"]
        set_name = s["set_name"]
        era      = era_of(set_id)
        rarities = target_rarities(set_id)
        since    = max_dates.get(set_id)
        window   = history_window(since)

        if since == today:
            print(f"[{i:3d}/{len(sets)}] SKIP  {set_id}  (up to date)")
            skipped += 1
            continue

        print(f"[{i:3d}/{len(sets)}] FETCH {set_id}  era={era}  window={window}  since={since or 'beginning'}")
        cards, q = fetch_cards(set_id, rarities, window)
        if q is not None:
            quota = q

        if not cards:
            print(f"         → 0 qualifying cards")
            no_cards.append(set_id)
            time.sleep(0.8)
            continue

        rows = compute_daily_totals(cards, set_id, set_name, era,
                                    s["api_set_value_usd"], since)
        print(f"         → {len(cards)} cards, {len(rows)} new date rows  |  quota={quota}")
        all_new_rows.extend(rows)

        if quota is not None and quota < LOW_QUOTA:
            print(f"\nWARNING: quota={quota} — stopping early")
            break

        time.sleep(1.0)

    print(f"\n{'─'*65}")
    print(f"New rows: {len(all_new_rows)}  |  Skipped (fresh): {skipped}  |  No cards: {len(no_cards)}")
    if no_cards:
        print(f"No-card sets: {no_cards}")

    if not all_new_rows:
        print("Nothing new to append.")
        return

    total = append_rows(all_new_rows)
    print(f"Written → {OUT_PARQUET}  ({total:,} total rows)\n")

    # Summary table
    df = pd.read_parquet(OUT_PARQUET)
    latest = (
        df.sort_values("date")
        .groupby(["era", "set_id", "set_name"])
        .last()
        .reset_index()
        [["era", "set_id", "set_name", "date", "filtered_value_usd",
          "qualifying_cards", "api_set_value_usd"]]
        .sort_values("filtered_value_usd", ascending=False)
    )

    print(f"{'Era':<5} {'Set':<42} {'Date':<12} {'Filtered $':>11} {'Cards':>6} {'API Total $':>12}")
    print("─" * 96)
    for _, row in latest.iterrows():
        print(
            f"{row['era']:<5} {row['set_name']:<42} {row['date']:<12}"
            f" ${row['filtered_value_usd']:>10,.0f} {int(row['qualifying_cards']):>6}"
            f" ${row['api_set_value_usd']:>11,.0f}"
        )

    if quota is not None:
        print(f"\nAPI quota remaining: {quota}")


if __name__ == "__main__":
    main()
