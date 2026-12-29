"""
One-off backfill: daily TCGplayer market prices for EVERY card in every tracked English set, from
TCGCSV's free archive (https://tcgcsv.com, 2024-02-08 onward). Not part of the nightly job.

Why: era_price_snapshots only has commons, uncommons and the e-Card / EX / Diamond & Pearl /
Black & White eras from the day we began saving them, and JustTCG goes back 1 year at most.

How it compares: over Dec 16-29, 2026 it matched our JustTCG Near Mint prices within 2% for 84-99%
of cards of $5+ (by era) and within 10% for 99%, vintage included. TCGplayer's own description says
older cards' market price can reflect played copies, so it stays in its own files, labelled.

Site rules (https://tcgcsv.com/docs#usage-guidelines): name your app in the User-Agent, pause
between requests, and never download an archive twice. So downloads are kept, and a re-run only
fetches what is missing.

Usage:  python3 scripts/backfill_tcgcsv.py download WORKDIR [FIRST_DAY LAST_DAY]
        python3 scripts/backfill_tcgcsv.py build WORKDIR
        (needs: pip install py7zr)
Output: data/tcgcsv_history/YYYY-MM.parquet   date, product_id (TCGplayer id), printing, market, low
        data/tcgcsv_cards.parquet             product_id, name, number, rarity, set_id, set_name, era
"""

import json
import os
import re
import sys
import tempfile
import time
from datetime import date, timedelta
from multiprocessing import Pool

import pandas as pd
import requests

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(BASE, "psa", "scripts"))
from era_snapshot import is_cut_energy    # noqa: E402

URL = "https://tcgcsv.com"
HEADERS = {"User-Agent": "CardPriceBackfill/1.0.0"}
DELAY = 30                 # 2.5s got throttled after 14 archives; a full run takes about 9 hours
THROTTLE_WAIT = 1800       # they block for at least 10 minutes
OUT_DIR = os.path.join(BASE, "data", "tcgcsv_history")
CARDS = os.path.join(BASE, "data", "tcgcsv_cards.parquet")

# Sets TCGplayer lists on their own but that sit inside a parent set (or era) everywhere else here.
EXTRA_SETS = {
    "legendary-treasures-radiant-collection-pokemon": "BW",
    "shining-fates-shiny-vault-pokemon": "SWSH",
    "celebrations-classic-collection-pokemon": "SWSH",
    "swsh09-brilliant-stars-trainer-gallery-pokemon": "SWSH",
    "swsh10-astral-radiance-trainer-gallery-pokemon": "SWSH",
    "swsh11-lost-origin-trainer-gallery-pokemon": "SWSH",
    "swsh12-silver-tempest-trainer-gallery-pokemon": "SWSH",
    "swsh-crown-zenith-galarian-gallery-pokemon": "SWSH",
    "swsh-sword-shield-promo-cards-pokemon": "SWSH",
    "sv-scarlet-violet-promo-cards-pokemon": "SV",
    "me-mega-evolution-promo-pokemon": "ME",
    "me-30th-celebration-classic-collection-pokemon": "ME",
}


# ---------- download ----------

def get(session, url, path):
    """Fetch url to path unless it is already there. False if the site doesn't have it."""
    if os.path.exists(path):
        return True
    throttled = 0
    for attempt in range(6):
        try:
            r = session.get(url, headers=HEADERS, timeout=60)
        except requests.RequestException:
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code == 200:
            with open(path + ".tmp", "wb") as f:
                f.write(r.content)
            os.replace(path + ".tmp", path)
            time.sleep(DELAY)
            return True
        if r.status_code in (403, 404):
            time.sleep(DELAY)
            return False
        if r.status_code == 401:
            sys.exit(f"Refused by tcgcsv.com: {r.text[:200]}")
        if r.status_code == 429:
            throttled += 1
            if throttled == 3:
                sys.exit("Throttled 3 times: stopping. Re-run later, finished files are kept.")
            print(f"Throttled, waiting {THROTTLE_WAIT}s", flush=True)
            time.sleep(THROTTLE_WAIT)
        else:
            time.sleep(5 * (attempt + 1))
    sys.exit(f"Gave up on {url}. Re-run to continue.")


def download(work, first="2024-02-08", last=None):
    os.makedirs(os.path.join(work, "meta"), exist_ok=True)
    os.makedirs(os.path.join(work, "archives"), exist_ok=True)
    s = requests.Session()
    groups = os.path.join(work, "meta", "groups.json")
    get(s, f"{URL}/tcgplayer/3/groups", groups)
    for g in json.load(open(groups))["results"]:
        get(s, f"{URL}/tcgplayer/3/{g['groupId']}/products", os.path.join(work, "meta", f"products_{g['groupId']}.json"))
    day, stop = date.fromisoformat(first), date.fromisoformat(last) if last else date.today() - timedelta(1)
    missing = []
    while day <= stop:
        name = f"prices-{day}.ppmd.7z"
        if not get(s, f"{URL}/archive/tcgplayer/{name}", os.path.join(work, "archives", name)):
            missing.append(str(day))
        day += timedelta(1)
    print(f"Downloads complete; {len(missing)} days not in the archive: {missing}")


# ---------- build ----------

def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("é", "e"))


def tracked_groups(groups):
    """TCGplayer groupId -> (set_id, set name, era) for the sets in era_config.json plus EXTRA_SETS."""
    cfg = json.load(open(os.path.join(BASE, "data", "era_config.json")))
    era = {s: e["key"] for e in cfg["eras"] for s in e["sets"]}
    era.update({s: e for e, m in cfg["snapshot_consoles"].items() if e != "_note" for s in m.values()})
    era.update(EXTRA_SETS)
    ids = {norm(s["name"]): s["id"] for s in json.load(open(os.path.join(BASE, "data", "pokemon_sets.json")))}
    out = {}
    for g in groups:
        sid = ids.get(norm(g["name"]))
        if sid in era:
            out[g["groupId"]] = (sid, g["name"], era[sid])
    lost = set(era) - {v[0] for v in out.values()}
    if lost:
        raise RuntimeError(f"no TCGplayer group for {sorted(lost)}")
    return out


def card_list(products, group):
    """Cards of one TCGplayer group: no sealed products, code cards or cut energy cards."""
    set_id, set_name, era = group
    rows = []
    for p in products:
        ext = {e["name"]: e["value"] for e in p.get("extendedData") or []}
        if ("Number" in ext or "Rarity" in ext) and ext.get("Rarity") != "Code Card":
            rows.append((p["productId"], p["name"], ext.get("Number"), ext.get("Rarity")))
    df = pd.DataFrame(rows, columns=["product_id", "name", "number", "rarity"])
    df["set_id"], df["set_name"], df["era"] = set_id, set_name, era
    if df.empty:
        return df
    # is_cut_energy expects PriceCharting style: "Fire Energy #98"
    plain = df["name"].str.replace(r"\s+-\s+\S*\d\S*$", "", regex=True).str.replace(r"\s*\(.*?\)|\s*\[.*?\]", "", regex=True)
    number = df["number"].fillna("").str.split("/").str[0].str.strip()
    return df[~is_cut_energy(plain + " #" + number, df["set_id"])]


def read_day(job):
    path, groups, keep = job
    import py7zr
    day = re.search(r"\d{4}-\d\d-\d\d", os.path.basename(path)).group()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        with py7zr.SevenZipFile(path) as z:
            wanted = [n for n in z.getnames() if (m := re.fullmatch(rf"{day}/3/(\d+)/prices", n)) and int(m[1]) in groups]
            z.extract(tmp, targets=wanted)
        for n in wanted:
            for r in json.load(open(os.path.join(tmp, n)))["results"]:
                if r["productId"] in keep and r["marketPrice"] is not None:
                    rows.append((day, r["productId"], r["subTypeName"], r["marketPrice"], r["lowPrice"]))
    return pd.DataFrame(rows, columns=["date", "product_id", "printing", "market", "low"])


def build(work):
    meta = os.path.join(work, "meta")
    groups = tracked_groups(json.load(open(os.path.join(meta, "groups.json")))["results"])
    cards = pd.concat([card_list(json.load(open(os.path.join(meta, f"products_{g}.json")))["results"], v)
                       for g, v in groups.items()], ignore_index=True)
    assert cards["product_id"].is_unique
    keep = set(cards["product_id"])
    paths = sorted(os.path.join(work, "archives", f) for f in os.listdir(os.path.join(work, "archives")) if f.endswith(".7z"))
    months = {}
    for p in paths:
        months.setdefault(re.search(r"\d{4}-\d\d", os.path.basename(p)).group(), []).append(p)
    os.makedirs(OUT_DIR, exist_ok=True)
    total = 0
    with Pool() as pool:
        for month, files in months.items():
            out = os.path.join(OUT_DIR, f"{month}.parquet")
            if os.path.exists(out) and pd.read_parquet(out, columns=["date"])["date"].nunique() >= len(files):
                continue
            df = pd.concat(pool.map(read_day, [(p, set(groups), keep) for p in files]), ignore_index=True)
            df["product_id"] = df["product_id"].astype("int32")
            df.sort_values(["product_id", "printing", "date"]).to_parquet(out + ".tmp", index=False, compression="zstd")
            os.replace(out + ".tmp", out)
            total += len(df)
            print(f"{month}: {df['date'].nunique()} days, {df['product_id'].nunique():,} cards, {len(df):,} prices", flush=True)
    cards.to_parquet(CARDS, index=False, compression="zstd")
    print(f"{len(cards):,} cards in {cards['set_id'].nunique()} sets; {total:,} new prices")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("download", "build"):
        sys.exit(__doc__)
    download(*sys.argv[2:]) if sys.argv[1] == "download" else build(sys.argv[2])
