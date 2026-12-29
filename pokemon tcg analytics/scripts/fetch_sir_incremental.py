"""
Cache-aware incremental SIR + IR price fetcher.

Outputs:
  data/sir_history_cache.parquet — append-only, one row per card × date × variant
  data/sir_snapshot_cache.parquet — top-200 snapshot, one row per card (overwritten each run)
  data/fetch_log.json             — last successful fetch date per set_id

Three-layer dedup (zero wasted API calls):
  1. Fetch log: if a set was fetched today, skip it (0 requests).
  2. Set-level cache: if every card has >= expected_days() rows AND the most recent date
     is within STALE_DAYS, skip the set.  Staleness check prevents sets from going dark
     after hitting the row-count ceiling.
  3. Row-level dedup: filter out (card_id, condition, printing, date) already in cache.

Migration: on first run, if a .csv file exists but no .parquet, it is auto-converted.
"""

import os, sys, time, json
from datetime import datetime, date as _date, timezone, timedelta

import requests
import numpy as np
import pandas as pd

from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

BASE             = os.path.dirname(os.path.abspath(__file__))
HISTORY_PARQUET  = os.path.join(BASE, "../data/sir_history_cache.parquet")
SNAPSHOT_PARQUET = os.path.join(BASE, "../data/sir_snapshot_cache.parquet")
FETCH_LOG        = os.path.join(BASE, "../data/fetch_log.json")

# Legacy CSV paths — only used for one-time migration
_HISTORY_CSV  = os.path.join(BASE, "../data/sir_history_cache.csv")
_SNAPSHOT_CSV = os.path.join(BASE, "../data/sir_snapshot_cache.csv")

TARGET_RARITIES = {"Special Illustration Rare", "Illustration Rare"}

MIN_PRICE_FLOOR  = 15.00
MAX_HISTORY_DAYS = 330   # ~11 months; API returns up to 365d
STALE_DAYS       = 7     # re-fetch a "fully cached" set if newest row is older than this


# ── Release dates ──────────────────────────────────────────────────────────────

def _ts(ymd):
    d = _date.fromisoformat(ymd)
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp()) + 86400

SET_RELEASE_TS = {
    # ── Scarlet & Violet era ───────────────────────────────────────────────────
    "sv01-scarlet-violet-base-set-pokemon":  _ts("2023-03-31"),
    "sv02-paldea-evolved-pokemon":            _ts("2023-06-09"),
    "sv03-obsidian-flames-pokemon":           _ts("2023-08-11"),
    "sv-scarlet-violet-151-pokemon":          _ts("2023-09-22"),
    "sv04-paradox-rift-pokemon":              _ts("2023-11-03"),
    "sv-paldean-fates-pokemon":               _ts("2024-01-26"),
    "sv05-temporal-forces-pokemon":           _ts("2024-03-22"),
    "sv06-twilight-masquerade-pokemon":       _ts("2024-05-24"),
    "sv-shrouded-fable-pokemon":              _ts("2024-08-02"),
    "sv07-stellar-crown-pokemon":             _ts("2024-09-13"),
    "sv08-surging-sparks-pokemon":            _ts("2024-11-08"),
    "sv-prismatic-evolutions-pokemon":        _ts("2025-01-17"),
    "sv09-journey-together-pokemon":          _ts("2025-03-28"),
    "sv10-destined-rivals-pokemon":           _ts("2025-05-30"),
    "sv-black-bolt-pokemon":                  _ts("2025-07-18"),
    "sv-white-flare-pokemon":                 _ts("2025-07-18"),
    # ── Mega Evolution era ─────────────────────────────────────────────────────
    "me01-mega-evolution-pokemon":            _ts("2025-09-26"),
    "me02-phantasmal-flames-pokemon":         _ts("2025-11-14"),
    "me-ascended-heroes-pokemon":             _ts("2026-01-30"),
    "me03-perfect-order-pokemon":             _ts("2026-03-27"),
    "me04-chaos-rising-pokemon":              _ts("2026-05-22"),
    "me05-pitch-black-pokemon":               _ts("2026-07-17"),   # official street date; prereleases Jul 4-12
    "me-30th-celebration-pokemon":             _ts("2026-09-16"),   # added 2026-10-28, was missing from this list
    "me06-delta-reign-pokemon":                _ts("2026-11-06"),   # added 2026-11-26: auto-discovered 11-05 but never fetched (discovery bug, fixed same day)
    # NOTE: me-30th-celebration-classic-collection-pokemon (same release date)
    # is a separate set_id in the API, not yet added here — rarity makeup
    # unconfirmed (API was rate-limited while checking, 2026-10-28). "Classic
    # Collection" naming suggests reprinted older cards rather than new
    # chase-card illustrations, but verify before adding rather than assume.
    # ── Add new sets here as they're announced ─────────────────────────────────
}

ALL_SETS = list(SET_RELEASE_TS.keys())


# ── Auto-discovery of new sets ───────────────────────────────────────────────
# Added 2026-10-28 after "ME: 30th Celebration" (released 2026-09-16) sat
# untracked for 6 weeks simply because nobody remembered to add it to
# SET_RELEASE_TS by hand. Logic lives in the shared _set_discovery module
# (see that file's header — same module is copied into the sealed and SWSH
# projects too, so this isn't a SIR-specific trick).

from _set_discovery import discover_new_sets  # noqa: E402

AUTO_DISCOVERED_PATH = os.path.join(BASE, "../data/auto_discovered_sets.json")
SET_ID_PREFIXES = ("me",)  # Mega Evolution only. Was ("sv", "me") until 2026-11-26, when the
                            # SV era was declared finished and its card list frozen
                            # (data/sv_frozen_cards.csv). Checked against the full JustTCG
                            # catalog 2026-10-28: no other era's set_ids start with "me".


def _probe_has_target_rarities(set_id):
    """One cheap request: does this set contain any SIR/IR card at all?
    Returns True/False, or None if the check itself failed (network/quota) —
    None means 'try again next run', not 'confirmed empty'."""
    try:
        r = requests.get(f"{BASE_URL}/cards", headers=HEADERS,
                          params={"set": set_id, "limit": 100, "offset": 0}, timeout=20)
    except requests.exceptions.RequestException as e:
        print(f"      probe failed for {set_id}: {e}")
        return None
    if r.status_code == 429:
        print(f"      rate limited probing {set_id} — will retry next run")
        return None
    if r.status_code != 200:
        print(f"      HTTP {r.status_code} probing {set_id}")
        return None
    data = r.json().get("data", [])
    return any(c.get("rarity") in TARGET_RARITIES for c in data)


def auto_discover_new_sets():
    """Wraps the shared discover_new_sets() for this project: sv-/me-prefixed
    candidates only, probed for target-rarity cards, release dates converted
    to this project's unix-timestamp convention (SET_RELEASE_TS format)."""
    found = discover_new_sets(
        base_url=BASE_URL, headers=HEADERS, known_set_ids=set(SET_RELEASE_TS.keys()),
        sidecar_path=AUTO_DISCOVERED_PATH, probe_fn=_probe_has_target_rarities,
        prefixes=SET_ID_PREFIXES,
    )
    return {
        sid: (_ts(rel) if rel else int(datetime.now(timezone.utc).timestamp()))
        for sid, rel in found.items()
    }


HISTORY_DTYPES = {
    "card_id": "str", "card_name": "str", "set_id": "str", "set_name": "str",
    "card_number": "str", "rarity": "str", "condition": "str", "printing": "str",
    "date": "str", "fetched_date": "str",
    "max_price_1y_date": "str", "min_price_1y_date": "str",
    "price": "float64", "current_price": "float64",
    "price_7d_chg": "float64", "price_30d_chg": "float64",
    "max_price_1y": "float64", "min_price_1y": "float64",
}

SNAPSHOT_FIELDS = [
    "rank", "card_id", "card_name", "set_name", "set_id", "card_number", "rarity",
    "current_price", "price_7d_chg", "price_7d_chg_pct",
    "price_30d_chg", "price_30d_chg_pct",
    "accel_momentum", "accel_d2_price",
    "max_price_365d", "max_price_365d_date",
    "min_price_365d", "min_price_365d_date",
    "pct_from_peak", "ytd_chg_pct",
    "fetched_date",
]


# ── Migration ──────────────────────────────────────────────────────────────────

def migrate_csv_to_parquet():
    """One-time: convert legacy CSV files to Parquet if parquet doesn't exist yet."""
    if os.path.exists(_HISTORY_CSV) and not os.path.exists(HISTORY_PARQUET):
        print("Migrating sir_history_cache.csv → .parquet ...")
        df = pd.read_csv(_HISTORY_CSV, dtype=str).fillna("")
        for col in ["price", "current_price", "price_7d_chg", "price_30d_chg",
                    "max_price_1y", "min_price_1y"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        df.to_parquet(HISTORY_PARQUET, index=False)
        print(f"  → {len(df):,} rows written to {HISTORY_PARQUET}")

    if os.path.exists(_SNAPSHOT_CSV) and not os.path.exists(SNAPSHOT_PARQUET):
        print("Migrating sir_snapshot_cache.csv → .parquet ...")
        df = pd.read_csv(_SNAPSHOT_CSV, dtype=str).fillna("")
        for col in ["rank", "current_price", "price_7d_chg", "price_7d_chg_pct",
                    "price_30d_chg", "price_30d_chg_pct", "accel_momentum",
                    "accel_d2_price", "max_price_365d", "min_price_365d",
                    "pct_from_peak", "ytd_chg_pct"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        df.to_parquet(SNAPSHOT_PARQUET, index=False)
        print(f"  → {len(df):,} rows written to {SNAPSHOT_PARQUET}")


# ── Helpers ────────────────────────────────────────────────────────────────────

def expected_days(set_id):
    release_ts = SET_RELEASE_TS.get(set_id)
    if not release_ts:
        return MAX_HISTORY_DAYS
    days_live = (datetime.now(timezone.utc).timestamp() - release_ts) / 86400
    return max(14, min(MAX_HISTORY_DAYS, int(days_live * 0.80)))


def load_fetch_log():
    if os.path.exists(FETCH_LOG):
        with open(FETCH_LOG) as f:
            return json.load(f)
    return {}


def save_fetch_log(log):
    with open(FETCH_LOG, "w") as f:
        json.dump(log, f, indent=2)


# ── Cache loading ──────────────────────────────────────────────────────────────

def load_cache():
    """
    Returns:
      fully_cached_sets : set_ids where row count is sufficient AND data is fresh
      card_data         : {card_id: most-recent row dict} (NM Holofoil)
      card_prices       : {card_id: [(date_str, price), ...]} sorted asc (NM Holofoil)
      existing_keys     : set of (card_id, condition, printing, date) for row dedup
    """
    if not os.path.exists(HISTORY_PARQUET):
        return set(), {}, {}, set()

    df = pd.read_parquet(HISTORY_PARQUET)
    df["price"]         = pd.to_numeric(df["price"],         errors="coerce").fillna(0)
    df["current_price"] = pd.to_numeric(df["current_price"], errors="coerce").fillna(0)
    for col in ["fetched_date", "date", "condition", "printing", "set_id", "card_id"]:
        df[col] = df[col].fillna("").astype(str)

    existing_keys = set(zip(df["card_id"], df["condition"], df["printing"], df["date"]))

    # Row counts per set × card (for fully-cached check)
    counts = df.groupby(["set_id", "card_id"]).size()

    # Most-recent date per set (for staleness check)
    set_max_date = df.groupby("set_id")["date"].max().to_dict()

    stale_cutoff = (datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%d")

    fully_cached_sets = set()
    for sid in df["set_id"].unique():
        threshold = expected_days(sid)
        if sid not in counts.index.get_level_values("set_id"):
            continue
        set_counts = counts[sid]
        if all(cnt >= threshold for cnt in set_counts):
            # Only consider it "fully cached" if the data is fresh
            if set_max_date.get(sid, "0000-00-00") >= stale_cutoff:
                fully_cached_sets.add(sid)

    # NM Holofoil slice for card_data and card_prices
    nm = df[(df["condition"] == "Near Mint") & (df["printing"] == "Holofoil")].copy()

    card_data = {}
    if not nm.empty:
        latest = nm.sort_values("fetched_date").groupby("card_id").last().reset_index()
        card_data = latest.set_index("card_id").to_dict("index")

    card_prices = {}
    for cid, grp in nm.sort_values("date").groupby("card_id"):
        card_prices[cid] = list(zip(grp["date"], grp["price"].astype(float)))

    return fully_cached_sets, card_data, card_prices, existing_keys


# ── Acceleration metrics ───────────────────────────────────────────────────────

def accel_momentum(prices, lookback_weeks=4):
    """2nd derivative of 7d rolling % return, sampled weekly. Unit: %/week²."""
    window = 7
    if len(prices) < window + 1:
        return None
    vels = []
    for i in range(window, len(prices)):
        p_now, p_past = prices[i], prices[i - window]
        if p_past and p_past > 0:
            vels.append((p_now - p_past) / p_past * 100)
    if len(vels) < lookback_weeks * 7:
        return None
    weekly = [vels[-(w * 7 + 1)] for w in range(lookback_weeks) if (w * 7 + 1) <= len(vels)]
    if len(weekly) < 2:
        return None
    diffs = [weekly[i] - weekly[i + 1] for i in range(len(weekly) - 1)]
    return round(float(np.mean(diffs)), 4)


def accel_d2_price(prices, smooth_window=14):
    """True 2nd derivative of daily % returns, 14d smoothed. Unit: %/day²."""
    if len(prices) < smooth_window + 2:
        return None
    daily_returns = []
    for i in range(1, len(prices)):
        if prices[i - 1] and prices[i - 1] > 0:
            daily_returns.append((prices[i] - prices[i - 1]) / prices[i - 1] * 100)
        else:
            daily_returns.append(0.0)
    if len(daily_returns) < 2:
        return None
    d2 = [daily_returns[i] - daily_returns[i - 1] for i in range(1, len(daily_returns))]
    recent = d2[-smooth_window:]
    return round(float(np.mean(recent)), 6) if recent else None


# ── API helpers ────────────────────────────────────────────────────────────────

def nm_holo_variant(card):
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint" and v.get("printing") == "Holofoil":
            return v
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint":
            return v
    return None


def fetch_set_cards(set_id, skip_card_ids=None):
    """Fetch all SIR + IR cards from a set. Returns (cards, quota_remaining)."""
    skip_card_ids = skip_card_ids or set()
    cards = []
    quota_remaining = None
    offset = 0

    while True:
        params = {"set": set_id, "limit": 20, "offset": offset, "priceHistoryDuration": "180d"}
        while True:
            r = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params=params, timeout=20)
            if r.status_code == 429:
                # A spent daily/monthly quota also answers 429; retrying it looped for 10 h on
                # 2026-11-27. Exit non-zero so the refresh script retries after the reset.
                if "LIMIT_EXCEEDED" in r.text:
                    sys.exit("JustTCG request limit reached — stopping; resumes after the reset")
                print("      rate limited — sleeping 10s")
                time.sleep(10)
                continue
            if r.status_code != 200:
                print(f"      HTTP {r.status_code} for {set_id} offset={offset}")
                return cards, quota_remaining
            break

        data = r.json()
        quota_remaining = data.get("_metadata", {}).get("apiDailyRequestsRemaining")

        if "data" not in data:
            print(f"      unexpected response: {list(data.keys())}")
            break

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for c in data["data"]:
            if c.get("rarity") in TARGET_RARITIES:
                v = nm_holo_variant(c)
                if v:   # capture activity for every target card, including already-cached ones
                    ACTIVITY_ROWS.append(activity_row(c, v, today))
            if c.get("rarity") in TARGET_RARITIES and c.get("id") not in skip_card_ids:
                cards.append(c)

        if not data.get("meta", {}).get("hasMore", False):
            break

        offset += 20
        time.sleep(0.8)

    return cards, quota_remaining


# ── JustTCG activity proxy ─────────────────────────────────────────────────────
# priceChangesCount* = how often TCGplayer's market price moved in the window (it moves
# on sales), our best available sales-activity proxy. Undocumented by JustTCG beyond the
# field name. Saved per card per fetch day; dashboard reads the latest row per card.
ACTIVITY_FIELDS = ["priceChangesCount7d", "priceChangesCount30d", "priceChangesCount90d",
                   "covPrice30d", "priceRelativeTo90dRange", "trendSlope30d"]


def activity_row(card, variant, day):
    return {"card_id": card.get("id"), "date": day, **{f: variant.get(f) for f in ACTIVITY_FIELDS}}


def save_activity(rows, path):
    if not rows:
        return
    new = pd.DataFrame(rows)
    if os.path.exists(path):
        new = pd.concat([pd.read_parquet(path), new], ignore_index=True)
    new.drop_duplicates(["card_id", "date"], keep="last").to_parquet(path, index=False)
    print(f"Activity proxy: {len(rows)} cards -> {path}")

ACTIVITY_PARQUET = os.path.join(BASE, "../data/justtcg_activity.parquet")
ACTIVITY_ROWS = []


# ── Row builders ───────────────────────────────────────────────────────────────

def build_history_rows(card, release_ts, fetched_date, existing_keys):
    """Build NM history rows, skipping any (card_id, condition, printing, date) already cached."""
    rows = []
    cid  = card.get("id", "")
    for v in card.get("variants", []):
        if v.get("condition") != "Near Mint":
            continue
        cond   = v.get("condition", "")
        print_ = v.get("printing", "")
        hist   = sorted(v.get("priceHistory", []), key=lambda x: x.get("t", 0))
        if release_ts:
            hist = [h for h in hist if h.get("t", 0) >= release_ts]
        for h in hist:
            if not h.get("p", 0):
                continue
            date_str = datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d")
            key = (cid, cond, print_, date_str)
            if key in existing_keys:
                continue
            rows.append({
                "card_id":           cid,
                "card_name":         card.get("name", ""),
                "set_id":            card.get("set", ""),
                "set_name":          card.get("set_name", ""),
                "card_number":       card.get("number", ""),
                "rarity":            card.get("rarity", ""),
                "condition":         cond,
                "printing":          print_,
                "date":              date_str,
                "price":             round(h["p"], 2),
                "current_price":     round(v.get("price") or 0, 2),
                "price_7d_chg":      round(v.get("priceChange7d") or 0, 2),
                "price_30d_chg":     round(v.get("priceChange30d") or 0, 2),
                "max_price_1y":      round(v.get("maxPrice1y") or 0, 2),
                "max_price_1y_date": (v.get("maxPriceAllTimeDate") or "")[:10],
                "min_price_1y":      round(v.get("minPrice1y") or 0, 2),
                "min_price_1y_date": (v.get("minPriceAllTimeDate") or "")[:10],
                "fetched_date":      fetched_date,
            })
            existing_keys.add(key)
    return rows


def build_snapshot_row(card, release_ts, fetched_date):
    v = nm_holo_variant(card)
    if not v:
        return None
    current = v.get("price") or 0
    if current <= 0:
        return None

    chg7  = v.get("priceChange7d") or 0
    chg30 = v.get("priceChange30d") or 0
    max1y = v.get("maxPrice1y") or current
    min1y = v.get("minPrice1y") or current
    base7  = current - chg7
    base30 = current - chg30
    chg7_pct      = (chg7  / base7  * 100) if base7  > 0 else 0
    chg30_pct     = (chg30 / base30 * 100) if base30 > 0 else 0
    pct_from_peak = ((current - max1y) / max1y * 100) if max1y > 0 else 0

    hist = v.get("priceHistory", [])
    accel_mom = accel_d2 = ytd_pct = None
    if hist:
        hist_sorted = sorted(hist, key=lambda x: x.get("t", 0))
        if release_ts:
            hist_sorted = [h for h in hist_sorted if h.get("t", 0) >= release_ts]
        prices     = [h["p"] for h in hist_sorted if h.get("p", 0) > 0]
        timestamps = [h["t"] for h in hist_sorted if h.get("p", 0) > 0]
        if prices:
            accel_mom = accel_momentum(prices)
            accel_d2  = accel_d2_price(prices, smooth_window=14)
            ytd_start = 1735689600  # Jan 1 2026 UTC
            ytd_pts   = [(ts, p) for ts, p in zip(timestamps, prices) if ts >= ytd_start]
            if ytd_pts and ytd_pts[0][1] > 0:
                ytd_pct = round((current - ytd_pts[0][1]) / ytd_pts[0][1] * 100, 2)

    return {
        "card_id":             card.get("id", ""),
        "card_name":           card.get("name", ""),
        "set_name":            card.get("set_name", ""),
        "set_id":              card.get("set", ""),
        "card_number":         card.get("number", ""),
        "rarity":              card.get("rarity", ""),
        "current_price":       round(current, 2),
        "price_7d_chg":        round(chg7, 2),
        "price_7d_chg_pct":    round(chg7_pct, 2),
        "price_30d_chg":       round(chg30, 2),
        "price_30d_chg_pct":   round(chg30_pct, 2),
        "accel_momentum":      accel_mom,
        "accel_d2_price":      accel_d2,
        "max_price_365d":      round(max1y, 2),
        "max_price_365d_date": (v.get("maxPriceAllTimeDate") or "")[:10],
        "min_price_365d":      round(min1y, 2),
        "min_price_365d_date": (v.get("minPriceAllTimeDate") or "")[:10],
        "pct_from_peak":       round(pct_from_peak, 2),
        "ytd_chg_pct":         ytd_pct,
        "fetched_date":        fetched_date,
    }


# ── Main ───────────────────────────────────────────────────────────────────────

# ── Daily by-ID refresh ────────────────────────────────────────────────────────
# Sets skipped above (fully cached, newest row < STALE_DAYS old) used to get new prices
# only when they went stale, i.e. once a week, at ~300 requests per full set sweep (a set
# listing pages through every card, 20 at a time, to find the SIR/IRs). Asking for the
# tracked cards by ID instead costs 1 request per 100 cards (~8/day for all SV + ME), so
# every SV/ME card now gets a new price every day. Added 2026-11-27.
# Starter/Pro plans allow 100 cards per POST. If JustTCG rejects or cuts short a batch that big,
# the loop falls back to FALLBACK_BATCH and asks for the same cards again.
REFRESH_BATCH = 100
FALLBACK_BATCH = 20
# 30d, not 7d: same request count, and any missed days (quota, outage) up to 30 back refill
# themselves on the next run; rows already stored are skipped/deduped on (card_id, date).
REFRESH_WINDOW = "30d"


def batch_too_big(r, body):
    """True if JustTCG rejected the batch or returned under half of the cards asked for."""
    if r.status_code != 200:
        return r.status_code in (400, 413, 422)
    got = {c.get("id") for c in r.json().get("data", [])}
    return len(got) < len({b["cardId"] for b in body}) / 2


def refresh_by_id(set_ids, today, existing_keys):
    """Returns (history_rows, snapshot_rows, quota) for tracked NM cards in set_ids
    not already fetched today."""
    h = pd.read_parquet(HISTORY_PARQUET, columns=["card_id", "set_id", "condition", "printing", "fetched_date"])
    h = h[(h["condition"] == "Near Mint") & h["set_id"].isin(set_ids)]
    last = h.groupby(["card_id", "printing"])["fetched_date"].max()
    todo = [k for k, d in last.items() if d != today]
    print(f"\nBy-ID refresh: {len(todo)} cards in {len(set_ids)} cached sets "
          f"({-(-len(todo) // REFRESH_BATCH)} requests)")
    rows, snaps, quota = [], {}, None
    i, size = 0, REFRESH_BATCH
    while i < len(todo):
        body = [{"cardId": c, "condition": "NM", "printing": p, "priceHistoryDuration": REFRESH_WINDOW}
                for c, p in todo[i:i + size]]
        r = requests.post(f"{BASE_URL}/cards", headers=HEADERS, json=body,
                          params={"priceHistoryDuration": REFRESH_WINDOW}, timeout=60)
        if size > FALLBACK_BATCH and batch_too_big(r, body):
            print(f"  batches of {size} not accepted (HTTP {r.status_code}), using {FALLBACK_BATCH}")
            size = FALLBACK_BATCH
            continue
        i += len(body)
        if r.status_code != 200:
            print(f"  cards up to {i}: HTTP {r.status_code} {r.text[:150]}")
            if r.status_code == 429 or "LIMIT" in r.text:
                break
            continue
        data = r.json()
        quota = data.get("_metadata", {}).get("apiDailyRequestsRemaining", quota)
        for card in data.get("data", []):
            rows += build_history_rows(card, SET_RELEASE_TS.get(card.get("set")), today, existing_keys)
            v = nm_holo_variant(card)
            if v:
                ACTIVITY_ROWS.append(activity_row(card, v, today))
            snap = build_snapshot_row(card, SET_RELEASE_TS.get(card.get("set")), today)
            if snap:
                snaps[card.get("id", "")] = snap
        time.sleep(0.8)
    print(f"  → {len(rows):,} new price rows  |  quota remaining: {quota}")
    return rows, snaps, quota


def main():
    migrate_csv_to_parquet()

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print(f"Cache-aware SIR/IR fetch — {today}")
    print(f"Target rarities: {TARGET_RARITIES}\n")

    newly_active = auto_discover_new_sets()
    if newly_active:
        SET_RELEASE_TS.update(newly_active)
        print(f"Auto-discovery: added {len(newly_active)} new set(s) to this run: {list(newly_active.keys())}\n")
    all_sets = list(SET_RELEASE_TS.keys())

    fetch_log = load_fetch_log()
    fully_cached_sets, card_data, card_prices, existing_keys = load_cache()

    print(f"Fetch log entries:   {len(fetch_log)}")
    print(f"Fully cached sets:   {len(fully_cached_sets)}")
    print(f"Cached cards:        {len(card_data)}")
    print(f"Existing row keys:   {len(existing_keys)}\n")

    new_history_rows  = []
    new_snapshot_rows = {}
    total_sets   = len(all_sets)
    sets_skipped = 0
    sets_fetched = 0
    last_quota   = None

    for i, set_id in enumerate(all_sets, 1):
        release_ts = SET_RELEASE_TS.get(set_id)
        threshold  = expected_days(set_id)

        # Layer 1: fetched today already
        if fetch_log.get(set_id) == today:
            print(f"[{i:2d}/{total_sets}] SKIP (fetched today)   {set_id}")
            sets_skipped += 1
            continue

        # Layer 2: row count sufficient AND data is fresh (staleness-aware)
        if set_id in fully_cached_sets:
            print(f"[{i:2d}/{total_sets}] SKIP (cached ≥{threshold}d)  {set_id}")
            sets_skipped += 1
            continue

        stale_cutoff = (datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%d")
        cached_in_set = {
            cid for cid, meta in card_data.items()
            if meta.get("set_id") == set_id
            and len(card_prices.get(cid, [])) >= threshold
            and (card_prices.get(cid, [("0000-00-00", 0)])[-1][0] >= stale_cutoff)
        }

        print(f"[{i:2d}/{total_sets}] FETCH {set_id}  (threshold={threshold}d, {len(cached_in_set)} cards already complete)")

        cards, quota = fetch_set_cards(set_id, skip_card_ids=cached_in_set)
        if quota is not None:
            last_quota = quota
        print(f"        → {len(cards)} cards  |  quota remaining: {quota}")

        for card in cards:
            hist_rows = build_history_rows(card, release_ts, today, existing_keys)
            new_history_rows.extend(hist_rows)

            snap = build_snapshot_row(card, release_ts, today)
            if snap:
                new_snapshot_rows[card.get("id", "")] = snap

        fetch_log[set_id] = today
        sets_fetched += 1
        time.sleep(1.2)

        if quota is not None and quota < 20:
            print(f"\n  WARNING: only {quota} API requests remaining — stopping early")
            break

    refresh_sets = {sid for sid in all_sets if sid in fully_cached_sets}
    if refresh_sets and (last_quota is None or last_quota >= 20):
        rows, snaps, quota = refresh_by_id(refresh_sets, today, existing_keys)
        new_history_rows.extend(rows)
        new_snapshot_rows.update(snaps)
        if quota is not None:
            last_quota = quota

    save_fetch_log(fetch_log)
    save_activity(ACTIVITY_ROWS, ACTIVITY_PARQUET)

    print(f"\nFetch complete: {sets_fetched} fetched, {sets_skipped} skipped")
    print(f"New rows to append (after dedup): {len(new_history_rows)}")

    # ── Append history rows to parquet ────────────────────────────────────────
    if new_history_rows:
        new_df = pd.DataFrame(new_history_rows)
        if os.path.exists(HISTORY_PARQUET):
            existing_df = pd.read_parquet(HISTORY_PARQUET)
            combined = pd.concat([existing_df, new_df], ignore_index=True)
        else:
            combined = new_df
        combined.to_parquet(HISTORY_PARQUET, index=False)
        print(f"Appended → {HISTORY_PARQUET}")
    else:
        print("No new history rows (all already cached).")

    # ── Build combined snapshot ────────────────────────────────────────────────
    combined_snapshots = {}

    for cid, meta in card_data.items():
        if meta.get("rarity") not in TARGET_RARITIES:
            continue
        current = float(meta.get("current_price") or 0)
        if current <= 0:
            continue
        chg7  = float(meta.get("price_7d_chg") or 0)
        chg30 = float(meta.get("price_30d_chg") or 0)
        max1y = float(meta.get("max_price_1y") or current)
        min1y = float(meta.get("min_price_1y") or current)
        base7  = current - chg7
        base30 = current - chg30
        chg7_pct      = (chg7  / base7  * 100) if base7  > 0 else 0
        chg30_pct     = (chg30 / base30 * 100) if base30 > 0 else 0
        pct_from_peak = ((current - max1y) / max1y * 100) if max1y > 0 else 0

        prices = [p for _, p in card_prices.get(cid, []) if p > 0]
        accel_mom = accel_momentum(prices) if prices else None
        accel_d2  = accel_d2_price(prices) if prices else None

        ytd_start = 1735689600
        ytd_pts = [
            (int(datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()), p)
            for d, p in card_prices.get(cid, [])
        ]
        ytd_pts = [(ts, p) for ts, p in ytd_pts if ts >= ytd_start]
        ytd_pct = None
        if ytd_pts and ytd_pts[0][1] > 0:
            ytd_pct = round((current - ytd_pts[0][1]) / ytd_pts[0][1] * 100, 2)

        combined_snapshots[cid] = {
            "card_id":             cid,
            "card_name":           meta.get("card_name", ""),
            "set_name":            meta.get("set_name", ""),
            "set_id":              meta.get("set_id", ""),
            "card_number":         meta.get("card_number", ""),
            "rarity":              meta.get("rarity", ""),
            "current_price":       round(current, 2),
            "price_7d_chg":        round(chg7, 2),
            "price_7d_chg_pct":    round(chg7_pct, 2),
            "price_30d_chg":       round(chg30, 2),
            "price_30d_chg_pct":   round(chg30_pct, 2),
            "accel_momentum":      accel_mom,
            "accel_d2_price":      accel_d2,
            "max_price_365d":      round(max1y, 2),
            "max_price_365d_date": meta.get("max_price_1y_date", ""),
            "min_price_365d":      round(min1y, 2),
            "min_price_365d_date": meta.get("min_price_1y_date", ""),
            "pct_from_peak":       round(pct_from_peak, 2),
            "ytd_chg_pct":         ytd_pct,
            "fetched_date":        meta.get("fetched_date", ""),
        }

    combined_snapshots.update(new_snapshot_rows)

    above_floor = [r for r in combined_snapshots.values() if r["current_price"] >= MIN_PRICE_FLOOR]
    below_floor_count = len(combined_snapshots) - len(above_floor)
    print(f"Snapshot: {len(above_floor)} above ${MIN_PRICE_FLOOR:.0f} floor, {below_floor_count} excluded")

    top200 = sorted(above_floor, key=lambda x: x["current_price"], reverse=True)[:200]
    for rank, row in enumerate(top200, 1):
        row["rank"] = rank

    snap_df = pd.DataFrame(top200)
    for col in SNAPSHOT_FIELDS:
        if col not in snap_df.columns:
            snap_df[col] = None
    snap_df[SNAPSHOT_FIELDS].to_parquet(SNAPSHOT_PARQUET, index=False)
    print(f"Wrote {len(top200)} cards → {SNAPSHOT_PARQUET}")

    # ── Print top 20 ───────────────────────────────────────────────────────────
    print(f"\nTop 20 (SIR + IR, price ≥ ${MIN_PRICE_FLOOR:.0f}):")
    print(f"{'Rk':<4} {'T':<3} {'Card':<35} {'Set':<30} {'Price':>8} {'7d%':>7} {'30d%':>7} {'AccelMom':>9} {'ΔPeak':>8}")
    print("-" * 115)
    for row in top200[:20]:
        t     = "SIR" if row["rarity"] == "Special Illustration Rare" else "IR"
        mom   = f"{row['accel_momentum']:+.2f}" if row['accel_momentum'] is not None else "  N/A"
        c7    = f"{row['price_7d_chg_pct']:+.1f}%" if row['price_7d_chg_pct'] else " N/A"
        c30   = f"{row['price_30d_chg_pct']:+.1f}%" if row['price_30d_chg_pct'] else " N/A"
        dpeak = f"{row['pct_from_peak']:+.1f}%" if row['pct_from_peak'] else " N/A"
        print(f"{row['rank']:<4} {t:<3} {row['card_name'][:33]:<35} {row['set_name'][:28]:<30} "
              f"${row['current_price']:>7.2f} {c7:>7} {c30:>7} {mom:>9} {dpeak:>8}")

    if last_quota is not None:
        print(f"\nAPI quota remaining: {last_quota}")
    print(f"\nHistory cache: {HISTORY_PARQUET}")
    print(f"Snapshot:      {SNAPSHOT_PARQUET}")
    print(f"Fetch log:     {FETCH_LOG}")


if __name__ == "__main__":
    main()
