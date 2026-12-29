"""Self-check for era_snapshot.py placement and energy rules (no API, no data files): python3 test_era_snapshot.py"""

import pandas as pd

from era_snapshot import is_cut_energy, place_promos

PROMOS = [   # product_name, TCGplayer id, PriceCharting id, expected set
    ("Pikachu #1", 121772, 1341320, "wotc-promo-pokemon"),
    ("Grovyle #004", 85934, 845006, "nintendo-promos-pokemon"),
    ("Pikachu with Grey Felt Hat #85", 518861, 5834844, "sv-scarlet-violet-promo-cards-pokemon"),
    ("Umbreon Ex #176", 655094, 10796041, "sv-scarlet-violet-promo-cards-pokemon"),
    ("Great Tusk ex #72", 538684, 6331613, "sv-scarlet-violet-promo-cards-pokemon"),
    ("Great Tusk Ex [Stamped] #72", 666591, 11371403, "sv-scarlet-violet-promo-cards-pokemon"),
    ("Mega Charizard X EX #23", 659612, 11197498, "me-mega-evolution-promo-pokemon"),
    ("Pikachu [Inverted Stamp Error] #1", None, 12675498, "wotc-promo-pokemon"),
    ("Pikachu #SWSH020", None, 1, "swsh-sword-shield-promo-cards-pokemon"),
    ("Lugia V [Jumbo] #301", None, 10809630, "jumbo-cards-pokemon"),
    ("Bagon #50", 253400, 14855803, "wotc-promo-pokemon"),
]
df = pd.DataFrame(PROMOS, columns=["product_name", "tcg_id", "pc_id", "want"])
got = [s for _, s in place_promos(df)]
assert got == df["want"].tolist(), list(zip(df["product_name"], got))

ENERGY = [   # product_name, set_id, cut?
    ("Fire Energy #98", "base-set-pokemon", True),
    ("Double Colorless Energy [1st Edition] #96", "base-set-pokemon", True),
    ("Super Energy Removal #79", "base-set-pokemon", False),
    ("Energy Switch #115", "me01-mega-evolution-pokemon", False),
    ("Nitro R Energy [Reverse Holo] #86", "me04-chaos-rising-pokemon", True),
    ("Psychic Energy [Holo] #207", "sv-scarlet-violet-151-pokemon", False),      # gold
    ("Unit Energy LPM #171", "sm-ultra-prism-pokemon", False),                   # gold
    ("Unit Energy LPM #138", "sm-ultra-prism-pokemon", True),
    ("Fire Energy [2010]", "unnumbered-promos", True),
    ("Fire Energy #90", "me07-flowing-fists-pokemon", False),                    # size unknown: keep
]
e = pd.DataFrame(ENERGY, columns=["product_name", "set_id", "want"])
got = is_cut_energy(e["product_name"], e["set_id"]).tolist()
assert got == e["want"].tolist(), list(zip(e["product_name"], got))
print("era_snapshot checks OK")
