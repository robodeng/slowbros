"""Self-check for backfill_tcgcsv.py's card list and set matching (no network): python3 test_backfill_tcgcsv.py"""

from backfill_tcgcsv import card_list, tracked_groups

def product(i, name, **ext):
    return {"productId": i, "name": name, "extendedData": [{"name": k, "value": v} for k, v in ext.items()]}

got = card_list([
    product(1, "Pikachu - 058/102", Number="058/102", Rarity="Common"),
    product(2, "Fire Energy", Number="098/102", Rarity="Common"),                       # cut
    product(3, "Super Energy Removal", Number="079/102", Rarity="Rare"),                # a trainer: stays
    product(4, "Base Set Booster Box"),                                                 # sealed
    product(5, "Code Card - Base Set", Rarity="Code Card"),
], ("base-set-pokemon", "Base Set", "ORIG"))
assert got["product_id"].tolist() == [1, 3], got

gold = card_list([product(6, "Basic Fire Energy - 230/197", Number="230/197", Rarity="Hyper Rare"),
                  product(7, "Basic Fire Energy", Number="002", Rarity="Common")],
                 ("sv03-obsidian-flames-pokemon", "SV03: Obsidian Flames", "SV"))
assert gold["product_id"].tolist() == [6], gold

try:
    tracked_groups([{"groupId": 1, "name": "Skyridge"}])
    raise SystemExit("a set without a TCGplayer group must stop the build")
except RuntimeError:
    pass
print("backfill_tcgcsv checks OK")
