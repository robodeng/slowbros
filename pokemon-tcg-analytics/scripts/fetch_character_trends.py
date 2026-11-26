"""
Fetch Google Trends popularity scores for base Pokemon characters
appearing on our SIR report cards.

Strategy
--------
- Strip form/mega prefixes → base Pokemon for querying
  (e.g. "Mega Charizard X" → "Charizard", "Teal Mask Ogerpon" → "Ogerpon")
- Paradox Pokemon keep their own name (Sandy Shocks, Iron Hands, etc.)
- Trainer cards are queried separately with their own name
- Abstract ME card names (Adventure, Aid, …) are skipped → score 0
- Every batch includes "Pikachu" as a normalizing anchor
- Score = (term_avg / pikachu_avg_in_batch) × pikachu_baseline

Output: data/character_trends.csv  (character, base_pokemon, trend_score, queried_at)
"""

import os, re, time
import pandas as pd
from datetime import datetime, timezone
from pytrends.request import TrendReq

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
OUT_CSV  = os.path.join(DATA_DIR, "character_trends.csv")

ANCHOR = "Pikachu"
GEO    = "US"
TF     = "today 12-m"
BATCH  = 4
SLEEP  = 2.5

# ── Abstract ME card names — not a Pokemon or trainer character ──────────────
SKIP = {
    "Adventure", "Aid", "Appeal", "Bargain", "Charisma", "Compassion",
    "Conviction", "Determination", "Devotion", "Encouragement",
    "Fighting Spirit", "Gaze", "Invitation", "Mischief", "Orders",
    "Quick Wit", "Scenario", "Secret Art", "Surfer", "Vitality",
}

# ── Known trainer characters (game NPCs, not Pokemon) ───────────────────────
TRAINERS = {
    "Amarys", "Ariana", "Arven", "Briar", "Canari", "Carmine", "Cassiopeia",
    "Clive", "Crispin", "Dawn", "Dendra", "Drayton", "Eri", "Geeta",
    "Giacomo", "Giovanni", "Grusha", "Iono", "Jacinthe", "Jacq", "Kieran",
    "Lacey", "Lillie", "Lana", "Mela", "Miriam", "Nemona", "Parasol Lady",
    "Penny", "Perrin", "Rika", "Rosa", "Saguaro", "Salvatore", "Tulip",
    "Poppy", "Cynthia", "N", "Team Rocket",
}

# ── Form/prefix → base Pokemon ───────────────────────────────────────────────
FORM_PREFIXES = [
    "Mega ",
    "Alolan ", "Galarian ", "Hisuian ", "Paldean ",
    "Cornerstone Mask ", "Teal Mask ", "Hearthflame Mask ", "Wellspring Mask ",
    "Bloodmoon ",
]

# Mega suffix variants like "Mega Charizard X" / "Mega Charizard Y"
MEGA_SUFFIX = re.compile(r"\s+[XY]$")


def extract_character(card_name):
    """Strip card number and ex/V suffixes to get the character name."""
    name = card_name.split(" - ")[0]
    name = re.sub(r"^.*'s\s+", "", name)          # "Cynthia's Garchomp" → "Garchomp"
    name = re.sub(r"\s+(ex|V|VMAX|VSTAR|GX|EX)\s*$", "", name, flags=re.IGNORECASE)
    return name.strip()


def base_pokemon(character):
    """
    Return the base/most-searched Pokemon name for a character.
    Trainers return None. Abstract terms return None.
    """
    if character in SKIP:
        return None
    if character in TRAINERS:
        return character  # search as trainer name

    name = character
    # Strip Mega suffix variant (e.g., "Mega Charizard X" → "Mega Charizard")
    name = MEGA_SUFFIX.sub("", name)
    # Strip form prefixes
    for prefix in FORM_PREFIXES:
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    return name.strip()


def search_term(bp):
    """Build the Google Trends search string."""
    return f"{bp} pokemon"


def load_characters():
    df = pd.read_parquet(os.path.join(DATA_DIR, "sir_history_cache.parquet"))
    df = df[(df["condition"] == "Near Mint") & (df["printing"] == "Holofoil")]
    top_ids = df.groupby("card_id")["current_price"].last()
    top_ids = top_ids[top_ids > 10].index
    df = df[df["card_id"].isin(top_ids)]
    chars = sorted({extract_character(n) for n in df["card_name"].unique()})
    # Build mapping: character → base_pokemon (None = skip)
    mapping = {}
    for c in chars:
        bp = base_pokemon(c)
        mapping[c] = bp
    return mapping


def query_batch(pt, terms, retries=3):
    kw_list = [search_term(t) for t in terms] + [search_term(ANCHOR)]
    for attempt in range(retries):
        try:
            pt.build_payload(kw_list, cat=0, timeframe=TF, geo=GEO, gprop="")
            df = pt.interest_over_time().drop(columns=["isPartial"], errors="ignore")
            return {} if df.empty else df.mean().to_dict()
        except Exception as e:
            print(f"    ⚠ attempt {attempt+1}: {e}")
            time.sleep(5 * (attempt + 1))
    return {}


def main():
    pt = TrendReq(hl="en-US", tz=360, timeout=(10, 25), retries=2, backoff_factor=0.5)
    char_map = load_characters()

    queryable = {c: bp for c, bp in char_map.items() if bp and c != ANCHOR}
    # Deduplicate: multiple characters may share the same base Pokemon
    unique_base = sorted(set(queryable.values()) - {ANCHOR})
    print(f"Characters: {len(char_map)} total → {len(unique_base)} unique base Pokemon to query")

    # Step 1 — anchor baseline
    print(f"\nStep 1: Pikachu baseline …")
    pt.build_payload([search_term(ANCHOR)], cat=0, timeframe=TF, geo=GEO, gprop="")
    adf = pt.interest_over_time().drop(columns=["isPartial"], errors="ignore")
    pikachu_baseline = float(adf[search_term(ANCHOR)].mean()) if not adf.empty else 50.0
    print(f"  Pikachu avg: {pikachu_baseline:.1f}")
    time.sleep(SLEEP)

    # Load cache
    existing = {}
    if os.path.exists(OUT_CSV):
        df_ex = pd.read_csv(OUT_CSV)
        existing = dict(zip(df_ex["base_pokemon"], df_ex["trend_score"]))
        print(f"  {len(existing)} cached entries — will skip those")

    to_query = [b for b in unique_base if b not in existing]
    print(f"  Querying {len(to_query)} base Pokemon in batches of {BATCH}")

    scores = dict(existing)

    batches = [to_query[i:i+BATCH] for i in range(0, len(to_query), BATCH)]
    for i, batch in enumerate(batches, 1):
        print(f"[{i:3d}/{len(batches)}] {batch}", flush=True)
        avgs = query_batch(pt, batch)
        if avgs:
            anchor_key  = search_term(ANCHOR)
            anchor_avg  = avgs.get(anchor_key, pikachu_baseline) or pikachu_baseline
            for bp in batch:
                raw   = avgs.get(search_term(bp), 0)
                score = round(raw / anchor_avg * pikachu_baseline, 2)
                scores[bp] = min(score, 150)  # cap at 150 (in case term beats Pikachu)
        else:
            for bp in batch:
                scores[bp] = 0.0
        time.sleep(SLEEP)

    scores[ANCHOR] = round(pikachu_baseline, 2)

    # Build output: one row per original character with their base_pokemon score
    rows = []
    today = datetime.now(timezone.utc).date().isoformat()
    for char, bp in sorted(char_map.items()):
        if bp is None:
            trend = 0.0
        else:
            trend = scores.get(bp, 0.0)
        rows.append({"character": char, "base_pokemon": bp or "", "trend_score": trend, "queried_at": today})

    df_out = pd.DataFrame(rows)
    df_out.to_csv(OUT_CSV, index=False)
    print(f"\nSaved {len(df_out)} rows → {OUT_CSV}")
    print("\nTop 25 by trend score:")
    print(df_out.nlargest(25, "trend_score")[["character", "base_pokemon", "trend_score"]].to_string(index=False))


if __name__ == "__main__":
    main()
