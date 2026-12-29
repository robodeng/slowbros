"""
Daily PriceCharting price snapshot for EVERY product in every English main-era set: the
dashboard's older eras (data/era_config.json "eras", source="vintage") plus e-Card, EX,
Diamond & Pearl, Black & White, Sword & Shield, Scarlet & Violet and Mega Evolution
("snapshot_consoles"). Independent of the JustTCG card list.

Why: PriceCharting's bulk CSV (1 request/day, already downloaded by fetch_pricecharting_daily.py)
has every card with ungraded + graded prices but no history. Storing it daily builds our own.
Rarity isn't in the CSV, so all products in those sets are kept, except energy cards
(see is_cut_energy).

Output: psa/data/era_price_snapshots/YYYY-MM.parquet (one row per date x PriceCharting product),
one file per month to stay far below GitHub's 100 MB file limit. Read them all with
pd.read_parquet("psa/data/era_price_snapshots"). The old single era_price_snapshots.parquet is
split into months on the first run. Run standalone with a CSV path, or via save_snapshot(pc, day).
"""

import json
import os
import re
import sys
from datetime import date

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _pricecharting import BASE, DATA_DIR, GRADE_COLUMNS    # noqa: E402
from _vintage_match import console_for                      # noqa: E402

OUT_DIR = os.path.join(DATA_DIR, "era_price_snapshots")
LEGACY = OUT_DIR + ".parquet"          # single file used until 2026-12
CONFIG = os.path.join(BASE, "data", "era_config.json")
DISCOVERED = os.path.join(BASE, "data", "auto_discovered_sets.json")   # new ME sets, from job 1


def era_consoles(consoles):
    """PriceCharting console-name -> (era key, set_id) for every saved set."""
    cfg = json.load(open(CONFIG))
    names = {s["id"]: s["name"] for s in json.load(open(os.path.join(BASE, "data", "pokemon_sets.json")))}
    out, missing = {}, []
    for era in cfg["eras"]:
        if era.get("source") != "vintage":
            continue
        for sid in era["sets"]:
            c = console_for(sid, names.get(sid, sid), consoles)
            if c:
                out.setdefault(c, (era["key"], sid))   # shared consoles (e.g. Pokemon Promo) keep first era
            else:
                missing.append(sid)
    known = set(consoles)
    for era, sets in cfg["snapshot_consoles"].items():
        if era == "_note":
            continue
        for c, sid in sets.items():
            if c in known:
                out[c] = (era, sid)
            else:
                missing.append(sid)
    if os.path.exists(DISCOVERED):                     # "me07-flowing-fists-pokemon" -> "Pokemon Flowing Fists"
        by_key = {re.sub(r"[^a-z0-9]", "", c.lower()): c for c in known}
        for sid in json.load(open(DISCOVERED)):
            m = re.match(r"me\d+-(.+)-pokemon$", sid)
            c = m and by_key.get("pokemon" + re.sub(r"[^a-z0-9]", "", m.group(1)))
            if c:
                out.setdefault(c, ("ME", sid))
    return out, missing


PROMO_CONSOLE = "Pokemon Promo"
PROMO_RE = r"#\s*([A-Za-z\-]*)(\d+)\s*$"
# PriceCharting puts every era's Black Star promos in one "Pokemon Promo" console, so the era
# comes from the card-number prefix instead of the console.
SV_PROMO = ("SV", "sv-scarlet-violet-promo-cards-pokemon")
ME_PROMO = ("ME", "me-mega-evolution-promo-pokemon")
PROMO_PREFIX_ERA = {"SM": ("SM", "sm-promos-pokemon"), "XY": ("XY", "xy-promos-pokemon"),
                    "HGSS": ("HGSS", "hgss-promos-pokemon"),
                    "SWSH": ("SWSH", "swsh-sword-shield-promo-cards-pokemon"),
                    "SVP": SV_PROMO, "SV": SV_PROMO, "MEP": ME_PROMO, "ME": ME_PROMO,
                    "BW": ("MISC", "black-and-white-promos-pokemon"),
                    "DP": ("MISC", "diamond-and-pearl-promos-pokemon")}
# Scarlet & Violet and Mega Evolution promos carry no prefix ("Pikachu with Grey Felt Hat #85"), so
# they look like WoTC / Nintendo ones. TCGplayer ids are handed out in release order: SV promos
# start at 477182, ME promos at 654594.
# shortcut: a rare modern stamp of an old card can land in the wrong promo set; add a promo list if it matters.
SV_FIRST_TCG, ME_FIRST_TCG = 477000, 654594
SV_LAST_TCG, SV_LATE_NUMBER = 665000, 170      # SV promos #175-225 were still being listed after ME began
SV_FIRST_PC, ME_FIRST_PC = 4_500_000, 10_690_000     # same idea on PriceCharting ids, for products without a TCGplayer id


def base_name(names):
    """Product name without [tags], (notes) and #number."""
    return names.astype(str).str.replace(r"\s*\[.*?\]|\s*\(.*?\)|\s*#.*$", "", regex=True).str.strip()


def _prefixed_promo(name):
    """(era, set_id) from the card-number prefix; None for a bare number."""
    if "[Jumbo]" in name:
        return ("MISC", "jumbo-cards-pokemon")
    m = re.search(PROMO_RE, name)
    if not m:
        return ("MISC", "unnumbered-promos")            # no card number: can't place it
    pre = m.group(1).upper()
    return PROMO_PREFIX_ERA.get(pre, ("MISC", "other-promos")) if pre else None


def place_promos(df):
    """List of (era, set_id) for 'Pokemon Promo' rows (columns product_name, tcg_id, pc_id)."""
    num = df["product_name"].astype(str).str.extract(PROMO_RE)[1]
    key = list(zip(base_name(df["product_name"]).str.lower(), pd.to_numeric(num)))
    tcg, pc = df["tcg_id"].astype(float), df["pc_id"].astype(float)

    def wotc_or_nintendo(n):
        # WoTC Black Star: #1-#53 (1-2 digits); Nintendo Black Star: zero-padded #001-#040
        return ("MISC", "nintendo-promos-pokemon") if len(n) == 3 else ("ORIG", "wotc-promo-pokemon")

    out = [_prefixed_promo(str(n)) for n in df["product_name"]]
    sv_cards, seen = set(), {}
    for i, t in enumerate(tcg):
        if out[i] is None and SV_FIRST_TCG <= t < ME_FIRST_TCG:
            sv_cards.add(key[i])
    for i, t in enumerate(tcg):
        if out[i] is not None or pd.isna(t):
            continue
        late_sv = key[i] in sv_cards or (t < SV_LAST_TCG and key[i][1] >= SV_LATE_NUMBER)
        out[i] = (wotc_or_nintendo(num.iloc[i]) if t < SV_FIRST_TCG
                  else SV_PROMO if t < ME_FIRST_TCG or late_sv else ME_PROMO)
        seen.setdefault(key[i], out[i])
    for i, p in enumerate(pc):                          # no TCGplayer id: follow the same card's other printing
        if out[i] is None:
            out[i] = seen.get(key[i]) or (wotc_or_nintendo(num.iloc[i]) if p < SV_FIRST_PC
                                          else SV_PROMO if p < ME_FIRST_PC else ME_PROMO)
    return out


# "Fire Energy", "Double Colorless Energy", "Unit Energy GRW", "Beast Energy Prism Star" are energy
# cards; "Energy Switch", "Super Energy Removal" are trainers and stay.
ENERGY_RE = r"\bEnergy(?: [A-Z]{2,4})?(?: Prism Star)?$"


def is_cut_energy(product_name, set_id):
    """True for energy cards, except gold secret rares (numbered above the printed set size)."""
    above = json.load(open(CONFIG))["secret_energy_above"]
    num = pd.to_numeric(product_name.str.extract(r"#(\d+)\s*$")[0])
    # a new ME set has no printed size here yet: keep its numbered energies rather than lose a gold one
    size = pd.Series([above.get(s, 0 if re.match(r"me\d", s) else float("inf")) for s in set_id], index=set_id.index)
    return base_name(product_name).str.contains(ENERGY_RE) & ~(num > size)


def to_usd(col):
    return pd.to_numeric(col.astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")


def write_months(df):
    """Upsert whole days into the monthly files, sorted by product so they compress well."""
    os.makedirs(OUT_DIR, exist_ok=True)
    for month, g in df.groupby(df["date"].str[:7]):
        path = os.path.join(OUT_DIR, f"{month}.parquet")
        if os.path.exists(path):
            old = pd.read_parquet(path)
            g = pd.concat([old[~old["date"].isin(g["date"])], g], ignore_index=True)
        tmp = OUT_DIR + ".tmp"
        g.sort_values(["pc_id", "date"]).to_parquet(tmp, index=False, compression="zstd")
        os.replace(tmp, path)


def split_legacy():
    """One time: move the single-file history into monthly files, and SV / ME promos out of the WoTC set."""
    if not os.path.exists(LEGACY):
        return
    old = pd.read_parquet(LEGACY)
    products = old[old["console"] == PROMO_CONSOLE].drop_duplicates("pc_id", keep="last")
    placed = dict(zip(products["pc_id"], place_promos(products)))
    promo = old["pc_id"].isin(list(placed))
    old.loc[promo, "era"] = old.loc[promo, "pc_id"].map(lambda i: placed[i][0])
    old.loc[promo, "set_id"] = old.loc[promo, "pc_id"].map(lambda i: placed[i][1])
    write_months(old)
    saved = pd.read_parquet(OUT_DIR, columns=["date"])["date"].value_counts()
    want = old["date"].value_counts()
    if not saved.reindex(want.index).equals(want):
        raise RuntimeError("monthly files don't match era_price_snapshots.parquet; keeping the old file")
    os.remove(LEGACY)
    print(f"Split era_price_snapshots.parquet into monthly files ({len(old):,} rows)")


def save_snapshot(pc, day=None):
    day = day or date.today().isoformat()
    split_legacy()
    cmap, missing = era_consoles(pc["console-name"].dropna().unique())
    sub = pc[pc["console-name"].isin(cmap) | pc["console-name"].eq(PROMO_CONSOLE)]
    out = pd.DataFrame({
        "date": day,
        "era": sub["console-name"].map(lambda c: cmap.get(c, (None, None))[0]),
        "set_id": sub["console-name"].map(lambda c: cmap.get(c, (None, None))[1]),
        "pc_id": pd.to_numeric(sub["id"], errors="coerce").astype("Int64"),
        "console": sub["console-name"],
        "product_name": sub["product-name"],
        "tcg_id": pd.to_numeric(sub["tcg-id"], errors="coerce").astype("Int64"),
        "sales_volume": pd.to_numeric(sub["sales-volume"], errors="coerce"),
    })
    for src, dst in GRADE_COLUMNS.items():
        out[dst] = to_usd(sub[src])
    promo = out["console"].eq(PROMO_CONSOLE)
    placed = place_promos(out[promo])
    out.loc[promo, "era"] = [p[0] for p in placed]
    out.loc[promo, "set_id"] = [p[1] for p in placed]
    energy = is_cut_energy(out["product_name"], out["set_id"])
    out = out[~energy]
    write_months(out)
    print(f"Era price snapshot {day}: {len(out):,} products across {out['set_id'].nunique()} sets "
          f"({out['console'].nunique()} PriceCharting consoles); {int(energy.sum())} energy cards left out"
          + (f"; no PriceCharting console for {missing}" if missing else ""))
    print("  per era: " + ", ".join(f"{e} {n:,}" for e, n in out["era"].value_counts().items()))
    return out


if __name__ == "__main__":
    path = sys.argv[1]
    save_snapshot(pd.read_csv(path, dtype=str), sys.argv[2] if len(sys.argv) > 2 else None)
