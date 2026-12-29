"""
Vintage / older-era card history from JustTCG (ORIG, NEO, PLAT, HGSS, XY, SM, MISC
as defined in data/era_config.json). Resumable across days; never spends the last
RESERVE requests of the daily quota (the existing daily jobs need them).

Phases (state in data/vintage/checkpoint.json):
  1. list    GET /cards?set=..  every set in a vintage era; keep cards whose rarity is
             not excluded for that era; one line item per tracked NM printing.
             Reverse Holofoil is tracked only when it is the card's only printing.
  2. history POST /cards (20 per request; the 30d refresh sends 100) with priceHistoryDuration=1y per line item
             (set listings only return ~7 days; full history needs the by-ID batch call).
  3. refresh  POST again with 30d so daily series stay complete. Each era's cadence is its
             "refresh_days" in era_config.json (2026-11-27: SM daily; XY and older plus
             Promos & specials every 3 days, to fit the 10k/month JustTCG cap). The 30-day
             window means a missed or late run still leaves no gaps.

Outputs (data/vintage/):
  vintage_history.parquet   card_id, base_card_id, card_name, set_id, set_name, card_number,
                            rarity, printing, era, tcgplayer_id, date, price   (dedup card_id+date)
  justtcg_activity.parquet  card_id, date, priceChangesCount7d/30d/90d, covPrice30d, ...
  items.parquet             one row per tracked line item (the catalog)

card_id = JustTCG id, or JustTCG id + "--" + printing slug when a card has >1 tracked
printing (slug = printing lowercased, spaces -> "-", e.g. "1st-edition-holofoil").

Usage:  fetch_vintage.py            run as far as quota allows
        fetch_vintage.py --check    integrity report only (no API calls)
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "..", "..")
load_dotenv(os.path.join(BASE, ".env"))

API = "https://api.justtcg.com/v1"
HEADERS = {"x-api-key": os.environ.get("JUSTTCG_API_KEY", "")}
CONFIG = os.path.join(BASE, "data", "era_config.json")
CUT_ENERGY = os.path.join(BASE, "data", "cut_energy_cards.csv")   # energy cards dropped 2026-12-29
OUT_DIR = os.path.join(BASE, "data", "vintage")
CHECKPOINT = os.path.join(OUT_DIR, "checkpoint.json")
HISTORY = os.path.join(OUT_DIR, "vintage_history.parquet")
ACTIVITY = os.path.join(OUT_DIR, "justtcg_activity.parquet")
ITEMS = os.path.join(OUT_DIR, "items.parquet")

RESERVE = int(os.environ.get("VINTAGE_RESERVE", 150))
REFRESH_DAYS = int(os.environ.get("VINTAGE_REFRESH_DAYS", 3))   # default when an era sets none
BATCH = 20             # 1y history: large responses
# Starter/Pro plans allow 100 cards per POST. If JustTCG rejects or cuts short a batch that big,
# the loop falls back to BATCH and asks for the same cards again.
REFRESH_BATCH = 100
ACTIVITY_FIELDS = ["priceChangesCount7d", "priceChangesCount30d", "priceChangesCount90d",
                   "covPrice30d", "priceRelativeTo90dRange", "trendSlope30d"]
TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")


class QuotaStop(Exception):
    pass


# ── HTTP with quota guard ────────────────────────────────────────────────────
remaining = None


def call(method, url, **kw):
    global remaining
    for attempt in range(4):
        r = requests.request(method, url, headers=HEADERS, timeout=60, **kw)
        body = r.text
        if "DAILY_LIMIT_EXCEEDED" in body or "MONTHLY_LIMIT" in body:
            raise QuotaStop("JustTCG request limit reached")
        if r.status_code == 429:
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code >= 500:
            time.sleep(5 * (attempt + 1))
            continue
        d = r.json()
        meta = d.get("_metadata") or {}
        if meta.get("apiDailyRequestsRemaining") is not None:
            remaining = int(meta["apiDailyRequestsRemaining"])
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {body[:300]}")
        if remaining is not None and remaining <= RESERVE:
            raise QuotaStop(f"quota reserve reached ({remaining} left, reserve {RESERVE})")
        time.sleep(0.6)
        return d
    raise RuntimeError(f"giving up on {url}")


# ── State ────────────────────────────────────────────────────────────────────
def load_state():
    if os.path.exists(CHECKPOINT):
        return json.load(open(CHECKPOINT))
    return {"listed": {}, "history_done": {}, "refresh_cycle": None, "refresh_done": {},
            "page_limit": 100, "rarities_seen": {}}


def save_state(st):
    tmp = CHECKPOINT + ".tmp"
    json.dump(st, open(tmp, "w"), indent=1)
    os.replace(tmp, CHECKPOINT)


def slug(p):
    return re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-")


def nm_variants(card):
    return [v for v in card.get("variants", []) if v.get("condition") == "Near Mint" and v.get("printing")]


def tracked_printings(card):
    ps = sorted({v["printing"] for v in nm_variants(card)})
    non_rev = [p for p in ps if p != "Reverse Holofoil"]
    return non_rev or ps


def hist_rows(item, variant):
    out = []
    for h in variant.get("priceHistory") or []:
        if h.get("p"):
            out.append({**item, "date": datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d"),
                        "price": round(float(h["p"]), 2)})
    return out


# ── Persistence ──────────────────────────────────────────────────────────────
def append_parquet(path, rows, keys):
    if not rows:
        return 0
    new = pd.DataFrame(rows)
    if os.path.exists(path):
        old = pd.read_parquet(path)
        before = len(old)
        new = pd.concat([old, new], ignore_index=True)
    else:
        before = 0
    new = new.drop_duplicates(keys, keep="last")
    new.to_parquet(path, index=False)
    return len(new) - before


ITEM_COLS = ["card_id", "base_card_id", "card_name", "set_id", "set_name", "card_number",
             "rarity", "printing", "era", "tcgplayer_id"]


# ── Phase 1: list sets ───────────────────────────────────────────────────────
def list_set(set_id, era, st, cfg_by_key):
    excl = set(cfg_by_key[era]["exclude_rarities"])
    items, hist, act = [], [], []
    offset, limit = 0, st["page_limit"]
    while True:
        try:
            d = call("GET", f"{API}/cards", params={"set": set_id, "limit": limit, "offset": offset})
        except RuntimeError as e:
            if limit > 20 and "limit" in str(e).lower():
                st["page_limit"] = limit = 20           # plan caps page size
                continue
            raise
        cards = d.get("data", [])
        for c in cards:
            rar = c.get("rarity") or "None"
            seen = st["rarities_seen"].setdefault(era, {})
            seen[rar] = seen.get(rar, 0) + 1
            if rar in excl:
                continue
            prints = tracked_printings(c)
            for v in nm_variants(c):
                if v["printing"] not in prints:
                    continue
                cid = c["id"] if len(prints) == 1 else f'{c["id"]}--{slug(v["printing"])}'
                it = {"card_id": cid, "base_card_id": c["id"], "card_name": c.get("name"), "set_id": set_id,
                      "set_name": c.get("set_name") or set_id, "card_number": c.get("number"), "rarity": rar,
                      "printing": v["printing"], "era": era, "tcgplayer_id": c.get("tcgplayerId")}
                items.append(it)
                hist += hist_rows(it, v)
                act.append({"card_id": cid, "date": TODAY, **{f: v.get(f) for f in ACTIVITY_FIELDS}})
        if not (d.get("meta") or {}).get("hasMore") or not cards:
            break
        offset += len(cards)
    append_parquet(ITEMS, items, ["card_id"])
    append_parquet(HISTORY, hist, ["card_id", "date"])
    append_parquet(ACTIVITY, act, ["card_id", "date"])
    st["listed"][set_id] = TODAY
    return len(items)


# ── Phase 2/3: by-ID history ─────────────────────────────────────────────────
def fetch_history(items_df, duration, done_key, st):
    done = st[done_key]
    todo = items_df[~items_df["card_id"].isin(done.keys())]
    by_base = {}
    for r in todo.itertuples():
        by_base.setdefault((r.base_card_id, r.printing), r._asdict())
    keys = list(by_base)
    fetched = 0
    i, size = 0, REFRESH_BATCH if duration == "30d" else BATCH
    while i < len(keys):
        chunk = keys[i:i + size]
        body = [{"cardId": b, "condition": "NM", "printing": p, "priceHistoryDuration": duration} for b, p in chunk]
        try:
            d = call("POST", f"{API}/cards", json=body, params={"priceHistoryDuration": duration})
        except RuntimeError as e:
            if size == BATCH or not str(e).startswith(("HTTP 400", "HTTP 413", "HTTP 422")):
                raise
            d = {}
        if size > BATCH and len({c["id"] for c in d.get("data", [])}) < len({b for b, _ in chunk}) / 2:
            print(f"batches of {size} not accepted, using {BATCH}")
            size = BATCH
            continue
        i += len(chunk)
        hist, act, got = [], [], set()
        for c in d.get("data", []):
            for v in nm_variants(c):
                it = by_base.get((c["id"], v["printing"]))
                if not it:
                    continue
                it = {k: it[k] for k in ITEM_COLS}
                hist += hist_rows(it, v)
                act.append({"card_id": it["card_id"], "date": TODAY, **{f: v.get(f) for f in ACTIVITY_FIELDS}})
                got.add((c["id"], v["printing"]))
        append_parquet(HISTORY, hist, ["card_id", "date"])
        append_parquet(ACTIVITY, act, ["card_id", "date"])
        for k in chunk:   # mark even if the API returned nothing (recorded as "missing" for the check)
            done[by_base[k]["card_id"]] = TODAY if k in got else "missing"
        fetched += len(chunk)
        save_state(st)
    return fetched


def refresh(items, cfg, st):
    every = {e["key"]: int(e.get("refresh_days", REFRESH_DAYS)) for e in cfg["eras"]}
    if "refresh_cycle" in st:                  # pre-2026-11-27 state: one 7-day cycle for all eras
        st.setdefault("refresh_cycles", {})[f"{REFRESH_DAYS}d"] = st.pop("refresh_cycle")
        st.pop("refresh_done", None)
    cycles = st.setdefault("refresh_cycles", {})
    today = datetime.fromisoformat(TODAY).date()
    for days, grp in sorted(items.groupby(items["era"].map(every).fillna(REFRESH_DAYS).astype(int))):
        key = f"{days}d"
        done_key = f"refresh_done_{key}"
        st.setdefault(done_key, {})
        last = cycles.get(key)
        due = last is None or (today - datetime.fromisoformat(last).date()).days >= days
        eras = ", ".join(sorted(grp["era"].unique()))
        if not due and not st[done_key]:
            print(f"[refresh {key}] {eras}: not due (last cycle {last})")
            continue
        if not st[done_key]:
            cycles[key] = TODAY
        n = fetch_history(grp, "30d", done_key, st)
        if len(st[done_key]) >= len(grp):
            st[done_key] = {}
        print(f"[refresh {key}] {eras}: {n} line items | quota left {remaining}")


# ── Integrity report (no API) ────────────────────────────────────────────────
def check():
    cfg = json.load(open(CONFIG))
    s2e = cfg["set_to_era"]
    if not os.path.exists(ITEMS):
        print("No vintage data yet.")
        return
    it = pd.read_parquet(ITEMS)
    h = pd.read_parquet(HISTORY) if os.path.exists(HISTORY) else pd.DataFrame(columns=["card_id", "date", "price"])
    print(f"Items: {len(it)} | history rows: {len(h)} | cards with history: {h['card_id'].nunique()}")
    bad_era = it[it["set_id"].map(s2e) != it["era"]]
    print("era mismatches:", len(bad_era))
    dup = h.duplicated(["card_id", "date"]).sum()
    print("duplicate (card_id,date):", dup, "| price <= 0:", int((h["price"] <= 0).sum()))
    no_hist = it[~it["card_id"].isin(h["card_id"])]
    print(f"items with no price history: {len(no_hist)}")
    if len(no_hist):
        print(no_hist.groupby(["era", "set_id", "printing"]).size().to_string())
    print("\nPer era / rarity / printing:")
    print(it.groupby(["era", "rarity"]).size().to_string())
    print(it.groupby(["era", "printing"]).size().to_string())


def write_rarities(st):
    cfg = json.load(open(CONFIG))
    for e in cfg["eras"]:
        seen = st["rarities_seen"].get(e["key"], {})
        if seen:
            e["rarities"] = sorted(r for r in seen if r not in set(e.get("exclude_rarities", [])))
            e["rarities_excluded_seen"] = sorted(r for r in seen if r in set(e.get("exclude_rarities", [])))
    json.dump(cfg, open(CONFIG, "w"), indent=1)


def main():
    if "--check" in sys.argv:
        check()
        return
    os.makedirs(OUT_DIR, exist_ok=True)
    cfg = json.load(open(CONFIG))
    by_key = {e["key"]: e for e in cfg["eras"]}
    st = load_state()
    spent0 = None
    try:
        # Phase 1
        todo = [(s, e["key"]) for e in cfg["eras"] if e["source"] == "vintage" for s in e["sets"]
                if s not in st["listed"]]
        for i, (s, era) in enumerate(todo, 1):
            n = list_set(s, era, st, by_key)
            save_state(st)
            print(f"[list {i}/{len(todo)}] {era} {s}: {n} line items | quota left {remaining}")
        write_rarities(st)
        items = pd.read_parquet(ITEMS) if os.path.exists(ITEMS) else pd.DataFrame(columns=ITEM_COLS)
        items = items[~items["card_id"].isin(pd.read_csv(CUT_ENERGY)["card_id"])]
        # Phase 2
        left = (~items["card_id"].isin(st["history_done"].keys())).sum()
        if left:
            print(f"[history] {left} line items need 1y history")
            n = fetch_history(items, "1y", "history_done", st)
            print(f"[history] fetched {n} | quota left {remaining}")
            cycles = st.setdefault("refresh_cycles", {})   # 1y pull is fresh: start every cadence today
            for d in {int(e.get("refresh_days", REFRESH_DAYS)) for e in cfg["eras"]}:
                cycles.setdefault(f"{d}d", TODAY)
        # Phase 3: one refresh cycle per cadence (daily eras first, so they get quota first)
        else:
            refresh(items, cfg, st)
    except QuotaStop as e:
        print(f"Stopping cleanly: {e}. Progress saved; resumes next run.")
    finally:
        save_state(st)
    listed = len(st["listed"])
    total_sets = sum(len(e["sets"]) for e in cfg["eras"] if e["source"] == "vintage")
    print(f"Status: sets listed {listed}/{total_sets} | history done {len(st['history_done'])} | quota left {remaining}")


if __name__ == "__main__":
    main()
