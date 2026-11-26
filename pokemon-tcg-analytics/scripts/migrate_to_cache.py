"""
One-time migration: seed sir_history_cache.csv from top100_sir_365d.csv.

Reads the existing 365-day history file (SV01-SV06, 67 cards) and writes rows
into the new cache format so fetch_sir_incremental.py skips those sets tomorrow.

Safe to re-run: checks if sir_history_cache.csv already exists and bails out
to avoid duplicating rows.
"""

import os, csv, sys

BASE     = os.path.dirname(os.path.abspath(__file__))
SRC      = os.path.join(BASE, "../data/top100_sir_365d.csv")
DST      = os.path.join(BASE, "../data/sir_history_cache.csv")

HISTORY_FIELDS = [
    "card_id", "card_name", "set_id", "set_name", "card_number", "rarity",
    "condition", "printing", "date", "price",
    "current_price", "price_7d_chg", "price_30d_chg",
    "max_price_1y", "max_price_1y_date", "min_price_1y", "min_price_1y_date",
    "fetched_date",
]

# Old column → new column mapping (only NM Holofoil rows are kept)
def map_row(old):
    return {
        "card_id":          old["card_id"],
        "card_name":        old["card_name"],
        "set_id":           old["set_id"],
        "set_name":         old["set_name"],
        "card_number":      old["card_number"],
        "rarity":           old["rarity"],
        "condition":        old["condition"],
        "printing":         old["printing"],
        "date":             old["date"],
        "price":            old["price"],
        "current_price":    old["current_price"],
        "price_7d_chg":     old["price_change_7d"],
        "price_30d_chg":    old["price_change_30d"],
        "max_price_1y":     old["max_price_1y"],
        "max_price_1y_date":old["max_price_all_time_date"],
        "min_price_1y":     old["min_price_1y"],
        "min_price_1y_date":old["min_price_all_time_date"],
        # Use the history date as fetched_date (best proxy we have)
        "fetched_date":     old["date"],
    }


def main():
    if not os.path.exists(SRC):
        print(f"ERROR: source file not found: {SRC}")
        sys.exit(1)

    if os.path.exists(DST):
        with open(DST) as f:
            existing = sum(1 for _ in f) - 1  # minus header
        if existing > 0:
            print(f"sir_history_cache.csv already has {existing} rows — skipping migration.")
            print("Delete it first if you want to re-migrate.")
            sys.exit(0)

    with open(SRC, newline="") as f:
        rows = list(csv.DictReader(f))

    print(f"Source rows: {len(rows)}")

    # Only keep NM Holofoil (the variant used for all analytics)
    nm_holo = [r for r in rows if r.get("condition") == "Near Mint" and r.get("printing") == "Holofoil"]
    print(f"NM Holofoil rows: {len(nm_holo)}")

    # Count unique cards and sets
    cards = set(r["card_id"] for r in nm_holo)
    sets  = set(r["set_id"]  for r in nm_holo)
    print(f"Unique cards: {len(cards)}  |  Sets: {sorted(sets)}")

    # Per-card row counts (for cache-warm check)
    card_counts = {}
    for r in nm_holo:
        card_counts[r["card_id"]] = card_counts.get(r["card_id"], 0) + 1
    under_threshold = {cid: cnt for cid, cnt in card_counts.items() if cnt < 300}
    if under_threshold:
        print(f"\nCards with < 300 history rows (won't be skipped by incremental fetcher):")
        for cid, cnt in sorted(under_threshold.items(), key=lambda x: x[1]):
            name = next(r["card_name"] for r in nm_holo if r["card_id"] == cid)
            print(f"  {cid}  {name}  ({cnt} rows)")

    mapped = [map_row(r) for r in nm_holo]

    write_header = not os.path.exists(DST)
    with open(DST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(mapped)

    print(f"\nMigrated {len(mapped)} rows → {DST}")
    print("Run fetch_sir_incremental.py tomorrow — SV01-SV06 will be skipped automatically.")


if __name__ == "__main__":
    main()
