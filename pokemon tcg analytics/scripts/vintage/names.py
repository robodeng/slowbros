"""
Display names for vintage / older-era cards (JustTCG names are noisy).

Policy (validation 2026-11-26):
  - drop the redundant number suffix (" - 4/102", " - BW13", " - 9") — the number is its own column
  - drop pure number disambiguators like "(13)" — same reason
  - keep meaningful variant info: Shining, Shiny, Full Art, Alternate Full Art, Secret, Prime,
    Prerelease, Staff, W Stamped, e-League, Cosmos Holo, Winner, Team Plasma, Delta Species, etc.
  - official capitalisation: "Lv.X" -> "LV.X"; "Prof." -> "Professor"; close unbalanced "(Prerelease [Staff]"
  - "______'s Pikachu" -> "Birthday Pikachu" (WoTC promo #24's common name)
  - printing is appended by the caller (e.g. "(1st Edition)"), not here
  - flag_bad_name() marks JustTCG artefacts to exclude, e.g. "(DUPLICATE)"
"""

import re

NUMBER_SUFFIX = re.compile(r"\s+-?\s*(?:[A-Z]{0,5}\d+[a-z]?(?:/[A-Z]*-?[A-Z]*\d*)?)(?=\s*(?:[\(\[]|$))")
NUM_DISAMBIG = re.compile(r"\s*\(\d+\)")


def display_name(card_name):
    s = str(card_name or "").strip()
    s = s.replace("______'s Pikachu", "Birthday Pikachu").replace("_____'s Pikachu", "Birthday Pikachu")
    s = re.sub(r"\s+-\s+(?=[A-Z]{0,5}\d)", " - ", s)                 # normalise " - " spacing
    s = re.sub(r"\s+-\s+[A-Z]{0,5}\d+[a-z]?(?:/[A-Z0-9\-]+)?", "", s)  # " - 4/102", " - BW13", " - 9"
    s = re.sub(r"\s+[A-Z]{0,4}\d+/\d+(?=\s*[\(\[]|$)", "", s)         # "Gigalith 53/98 (...)" (missing dash)
    s = NUM_DISAMBIG.sub("", s)
    s = re.sub(r"\bLv\.X\b", "LV.X", s, flags=re.I)
    s = re.sub(r"\bProf\.\s+", "Professor ", s)                    # "Prof. Oak's Research"
    s = re.sub(r"\(([^()\[\]]+?)\s*(?=\[)", r"(\1) ", s) if s.count("(") > s.count(")") else s  # "(Prerelease [Staff]"
    return re.sub(r"\s{2,}", " ", s).strip()


def flag_bad_name(card_name):
    """True for JustTCG artefacts that should not be tracked as separate cards."""
    return bool(re.search(r"\(DUPLICATE\)", str(card_name), re.I))


if __name__ == "__main__":
    for n in ["Charizard - 4/102", "Snorlax (11)", "Electivire - 20/102 (Prerelease) [Staff]",
              "Gigalith 53/98 (Prerelease) [Staff]", "Minccino - BW13 (Cosmos Holo)",
              "Rocket's Scizor - 4 [Winner]", "______'s Pikachu", "Shaymin Lv.X (Land Forme)",
              "M Rayquaza EX (Shiny Full Art)", "Professor's Research [Professor Juniper] - 060/072",
              "Rayquaza ex - 039 (EX Collector's Tin)", "Umbreon Star", "Pikachu (Corocoro Grey Star)",
              "Chesnaught - XY68 (Prerelease [Staff]", "Prof. Oak's Research (2004-2005)"]:
        print(f"{n!r:55} -> {display_name(n)!r}")
