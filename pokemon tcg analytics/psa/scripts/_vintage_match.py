"""
Match vintage / older-era cards (JustTCG / TCGplayer naming) to PriceCharting products.

Why not just the TCGplayer id: for vintage sets PriceCharting's `tcg-id` is shared across
printings and is sometimes wrong (e.g. Base Set Charizard [1st Edition] carries the
Shadowless product's id). So vintage cards are matched on

    console (per set)  +  card number  +  printing tag  ->  name check  ->  tcg-id tie-break

Printing -> PriceCharting bracket tag:
    "1st Edition*"                         -> "[1st Edition]"
    base-set-shadowless, not 1st Edition   -> "[Shadowless]"
    "Reverse Holofoil"                     -> "[Reverse Holo]"
    everything else (Unlimited, Holofoil, Normal) -> no bracket tag
Numbers compare as PREFIX + int(digits), so "4/102" ~ "#4", "SM60" ~ "#SM60", "HGSS1" ~ "#HGSS01".
"""

import difflib
import re

import pandas as pd

# JustTCG set_id -> PriceCharting console-name, where name normalisation isn't enough
CONSOLE_OVERRIDES = {
    "base-set-shadowless-pokemon": "Pokemon Base Set",
    "wotc-promo-pokemon": "Pokemon Promo",
    "nintendo-promos-pokemon": "Pokemon Promo",
    "diamond-and-pearl-promos-pokemon": "Pokemon Promo",
    "hgss-promos-pokemon": "Pokemon Promo",
    "black-and-white-promos-pokemon": "Pokemon Promo",
    "xy-promos-pokemon": "Pokemon Promo",
    "sm-promos-pokemon": "Pokemon Promo",
    "kids-wb-promos-pokemon": "Pokemon 2004 Poke Card Creator",   # Kids WB Poke Card Creator promos
    "professor-program-promos-pokemon": "Pokemon Promo",
    "countdown-calendar-promos-pokemon": "Pokemon Promo",
    "best-of-promos-pokemon": "Pokemon Best of Game",
    "pikachu-world-collection-promos-pokemon": "Pokemon 2000 World Collection",
    "burger-king-promos-pokemon": "Pokemon Burger King",
    "xy-base-set-pokemon": "Pokemon XY",
    "sm-base-set-pokemon": "Pokemon Sun & Moon",
    "heartgold-soulsilver-pokemon": "Pokemon HeartGold & SoulSilver",
    "diamond-and-pearl-pokemon": "Pokemon Diamond & Pearl",
    "black-and-white-pokemon": "Pokemon Black & White",
    "ex-ruby-and-sapphire-pokemon": "Pokemon Ruby & Sapphire",
    "ex-team-magma-vs-team-aqua-pokemon": "Pokemon Team Magma & Team Aqua",
    "ex-firered-leafgreen-pokemon": "Pokemon Fire Red & Leaf Green",
    "ex-battle-stadium-pokemon": "Pokemon EX Battle Stadium",
    "generations-radiant-collection-pokemon": "Pokemon Generations",
    "legendary-treasures-radiant-collection-pokemon": "Pokemon Legendary Treasures",
    "hidden-fates-shiny-vault-pokemon": "Pokemon Hidden Fates",
    "kalos-starter-set-pokemon": "Pokemon Kalos Starter",
    "dp-trainer-kit-manaphy-lucario-pokemon": "Pokemon Manaphy & Lucario",
    "hgss-trainer-kit-gyarados-raichu-pokemon": "Pokemon Gyarados & Raichu",
    "bw-trainer-kit-excadrill-zoroark-pokemon": "Pokemon Excadrill & Zoroark",
    "xy-trainer-kit-sylveon-noivern-pokemon": "Pokemon Sylveon & Noivern",
    "xy-trainer-kit-bisharp-wigglytuff-pokemon": "Pokemon Bisharp & Wigglytuff",
    "xy-trainer-kit-latias-latios-pokemon": "Pokemon Latias & Latios 2015",
    "xy-trainer-kit-pikachu-libre-suicune-pokemon": "Pokemon Pikachu Libre & Suicune",
    "sm-trainer-kit-lycanroc-alolan-raichu-pokemon": "Pokemon Lycanroc & Alolan Raichu",
    "sm-trainer-kit-alolan-sandslash-alolan-ninetales-pokemon": "Pokemon Alolan Sandslash & Ninetales",
    "ex-trainer-kit-1-latias-latios-pokemon": "Pokemon EX Latias & Latios",
    "ex-trainer-kit-2-plusle-minun-pokemon": "Pokemon Plusle & Minun",
    "mcdonald-s-25th-anniversary-promos-pokemon": "Pokemon McDonalds 2021",
}

# JustTCG name -> PriceCharting name, after name_key() normalisation
NAME_ALIASES = {
    "spikachu": "birthdaypikachu",          # "_____'s Pikachu" (WoTC promo #24)
}

LANG = re.compile(r"Japanese|Chinese|Korean|German|French|Italian|Spanish|Portuguese|Dutch")


def _norm_set(name):
    n = re.sub(r"^(XY|SM|EX)\s*-?\s*", "", str(name))
    n = re.sub(r"McDonald's Promos (\d{4})", r"McDonalds \1", n)
    n = n.replace(" and ", " & ").replace("Pokemon GO", "Go")
    return re.sub(r"\s+", " ", n).strip().lower()


def console_for(set_id, set_name, consoles):
    if set_id in CONSOLE_OVERRIDES:
        return CONSOLE_OVERRIDES[set_id]
    want = _norm_set(set_name)
    for c in consoles:
        if c.lower().replace("pokemon ", "", 1) == want:
            return c
    return None


def printing_tag(set_id, printing):
    p = str(printing or "")
    if "1st Edition" in p:
        return "1st Edition"
    if set_id == "base-set-shadowless-pokemon":
        return "Shadowless"
    if "Reverse" in p:
        return "Reverse Holo"
    return None


def num_key(s):
    """'4/102' -> '4'; 'SM60' -> 'SM60'; 'HGSS01' -> 'HGSS1'; '#RC5' -> 'RC5'."""
    s = str(s or "").strip().lstrip("#").split("/")[0].strip()
    m = re.match(r"^([A-Za-z]*)0*(\d+)([A-Za-z]?)$", s)
    return f"{m.group(1).upper()}{int(m.group(2))}{m.group(3).lower()}" if m else s.upper()


def name_key(s):
    s = re.sub(r"\s+-\s+.*$", "", str(s))           # JustTCG "Charizard - 4/102"
    s = re.sub(r"\(.*?\)|\[.*?\]|#\S+", "", s)        # parentheticals, brackets, numbers
    s = s.lower().replace("é", "e").replace("δ", "delta").replace("&", "and")
    s = re.sub(r"^m\s+", "mega ", s)                  # "M Venusaur EX" == "Mega Venusaur EX"
    s = re.sub(r"\s*(prism star|◇)\s*$", "", s)       # PC sometimes mislabels Prism Star cards
    s = re.sub(r"\b(e4|gl|fb|c|g)\s+(?=lv)", "", s)   # Platinum LV.X subtypes: "Infernape E4 Lv.X"
    return re.sub(r"[^a-z0-9]", "", s)


# JustTCG variant markers (in the card name) -> PriceCharting bracket tag
VARIANT_TAGS = [
    (re.compile(r"\(Prerelease.*\[Staff\]|\[Staff\].*\(Prerelease", re.I), ("Prerelease Staff",)),
    (re.compile(r"\(Prerelease\)", re.I), ("Prerelease",)),
    (re.compile(r"\[Staff\]", re.I), ("Staff",)),
    (re.compile(r"W Stamp", re.I), ("W Stamp",)),
    (re.compile(r"\(e-League\)|\(League", re.I), ("League", "Pokemon League", "League Promo")),
    (re.compile(r"\(Cosmos Holo\)", re.I), ("Cosmos Holo",)),
    (re.compile(r"\(Cracked Ice", re.I), ("Cracked Ice Holo", "Cracked Ice")),
    (re.compile(r"\(Stamped\)", re.I), ("Stamped",)),
    (re.compile(r"\bStar$", re.I), ("Gold Star",)),            # POP "Umbreon Star" == "Umbreon [Gold Star]"
    (re.compile(r"\[Winner\]", re.I), ("Winner",)),
    (re.compile(r"\bLegend\b", re.I), ("Legend", None)),       # "[Legend]" tag or LEGEND in the name
]
# Variant markers we can't map to a PriceCharting tag: a plain product would be the WRONG card,
# so such cards stay unmatched rather than mismatched.
UNMAPPED_VARIANT = re.compile(r"Stamp Rally|Tournament|Finalist|Championship|Movie|Toys R|"
                              r"Game Fair|Battle Road", re.I)   # tin / magazine promos ARE the numbered promo


# Promo sets PriceCharting files under the original set with a set-wide tag
SET_VARIANT_TAGS = {
    "countdown-calendar-promos-pokemon": ("Countdown Calendar Promo",),
    "professor-program-promos-pokemon": ("Professor Program",),
}


def variant_tag(card_name, set_id=None):
    if set_id in SET_VARIANT_TAGS:
        return SET_VARIANT_TAGS[set_id]
    for rx, tag in VARIANT_TAGS:
        if rx.search(str(card_name)):
            return tag
    return None


def _name_hits(cands, nm):
    nm = re.sub(r"star$", "", nm) if nm.endswith("star") and not nm.endswith("prismstar") else nm
    hit = cands[cands["_name"] == nm]
    if hit.empty:
        hit = cands[cands["_name"].map(lambda x: bool(x) and (x in nm or nm in x))]
    if hit.empty:     # last resort: close spelling, only among same number + printing products
        hit = cands[cands["_name"].map(lambda x: difflib.SequenceMatcher(None, x, nm).ratio() >= 0.85)]
    return hit


def prepare_pc(pc):
    pc = pc[~pc["console-name"].str.contains(LANG, na=False)].copy()
    pc["_num"] = pc["product-name"].str.extract(r"#(\S+)\s*$")[0].map(lambda x: num_key(x) if isinstance(x, str) else None)
    pc["_tags"] = pc["product-name"].str.findall(r"\[([^\]]+)\]")
    pc["_name"] = pc["product-name"].map(name_key)
    pc["_tcg"] = pd.to_numeric(pc["tcg-id"], errors="coerce")
    return pc


def match_one(card, pc_by_console, consoles):
    """card: dict with set_id, set_name, card_number, card_name, printing, tcgplayer_id.
    Returns (pc_row or None, reason)."""
    con = console_for(card["set_id"], card["set_name"], consoles)
    if con is None:
        return None, "no console for set"
    cand = pc_by_console.get(con)
    if cand is None:
        return None, f"console '{con}' empty"
    n = num_key(card["card_number"])
    cand = cand[cand["_num"] == n]
    if cand.empty:
        return None, f"no product #{n} in '{con}'"
    vt = variant_tag(card["card_name"], card["set_id"])
    if vt == ("Prerelease",) and re.match(r"^[A-Z]+\d", n):
        vt = ("Prerelease", None)   # SM182 / XY.. / BW.. promos ARE the prerelease card: plain product is right
    if vt:          # variant card: the product must carry one of its tags (plain = wrong card)
        exact = cand[cand["_tags"].map(lambda t: (len(t) == 1 and t[0] in vt) or (not t and None in vt))]
        if exact.empty:
            return None, f"no [{'/'.join(t or 'plain' for t in vt)}] product for #{n} in '{con}'"
        named = _name_hits(exact, NAME_ALIASES.get(name_key(card["card_name"]), name_key(card["card_name"])))
        return (named.iloc[0], "ok (variant)") if len(named) else (None, "variant name mismatch")
    if UNMAPPED_VARIANT.search(str(card["card_name"])):
        return None, "special variant with no PriceCharting tag (plain product would be a different card)"
    tag = printing_tag(card["set_id"], card["printing"])
    exact = cand[cand["_tags"].map(lambda t: t == ([tag] if tag else []))]
    note = ""
    if exact.empty and tag == "Reverse Holo" and not cand["_tags"].map(lambda t: "Reverse Holo" in t).any():
        # PriceCharting doesn't split this printing for this card (e.g. Burger King, Best of Game,
        # Southern Islands are reverse-holo-only products listed without a tag)
        exact, note = cand[cand["_tags"].map(len) == 0], " (PC lists one printing)"
    if exact.empty:
        return None, f"no [{tag or 'plain'}] printing for #{n} in '{con}'"
    nm = name_key(card["card_name"])
    nm = NAME_ALIASES.get(nm, nm)
    named = _name_hits(exact, nm)
    if named.empty:
        return None, f"name mismatch: '{card['card_name']}' vs {exact['product-name'].tolist()[:3]}"
    if note:
        return named.iloc[0], "ok" + note
    if len(named) > 1 and pd.notna(card.get("tcgplayer_id")):
        by_id = named[named["_tcg"] == float(card["tcgplayer_id"])]
        if len(by_id) == 1:
            return by_id.iloc[0], "ok (tcg-id tie-break)"
    if len(named) > 1:
        named = named.assign(_v=pd.to_numeric(named["sales-volume"], errors="coerce").fillna(0)).sort_values("_v", ascending=False)
        return named.iloc[0], f"ok (ambiguous x{len(named)}, highest volume)"
    return named.iloc[0], "ok"


def match_variant_anywhere(card, pc):
    """Prerelease / staff / stamped / league promos: PriceCharting files them under the card's
    ORIGINAL set with a bracket tag (e.g. 'Gyarados [Prerelease] #32' in 'Pokemon Dragon'),
    not under the promo console. Search all English consoles; accept a unique hit only."""
    tag = variant_tag(card["card_name"], card.get("set_id"))
    if not tag:
        return None, None
    n = num_key(card["card_number"])
    nm = NAME_ALIASES.get(name_key(card["card_name"]), name_key(card["card_name"]))
    cand = pc[(pc["_num"] == n) & pc["_tags"].map(lambda t: (len(t) == 1 and t[0] in tag) or (not t and None in tag))]
    hit = _name_hits(cand, nm)
    if len(hit) > 1 and pd.notna(card.get("tcgplayer_id")):
        by_id = hit[hit["_tcg"] == float(card["tcgplayer_id"])]
        if len(by_id) == 1:
            return by_id.iloc[0], f"ok (variant [{'/'.join(t for t in tag if t)}] in original set, tcg-id tie-break)"
    if len(hit) == 1:
        return hit.iloc[0], f"ok (variant [{'/'.join(t for t in tag if t)}] in original set)"
    return None, (f"variant [{'/'.join(t for t in tag if t)}] ambiguous x{len(hit)}" if len(hit) else None)


def match_cards(cards, pc):
    """cards: DataFrame (one row per card_id). Returns DataFrame card_id -> pc columns + reason."""
    pc = prepare_pc(pc)
    consoles = sorted(pc["console-name"].unique())
    by_con = {c: g for c, g in pc.groupby("console-name")}
    rows = []
    for card in cards.to_dict("records"):
        row, why = match_one(card, by_con, consoles)
        if row is None:
            row2, why2 = match_variant_anywhere(card, pc)
            if row2 is not None:
                row, why = row2, why2
            elif why2:
                why = f"{why}; {why2}"
        rec = {"card_id": card["card_id"], "match_reason": why}
        if row is not None:
            rec.update({k: row[k] for k in pc.columns if not k.startswith("_")})
        rows.append(rec)
    return pd.DataFrame(rows)
