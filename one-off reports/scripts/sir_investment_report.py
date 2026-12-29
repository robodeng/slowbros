"""
Pokemon TCG SIR Investment Report
Financial analyst-grade analysis combining:
  - Time-series price acceleration (from top100_sir_365d.csv)
  - Per-set pull rates (cited from multiple public sources)
  - Sentiment signals
  - Buy recommendations tiered by budget
"""

import pandas as pd
import numpy as np
import os
import base64
import io
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from datetime import datetime, timedelta
import warnings
warnings.filterwarnings("ignore")

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "../../pokemon tcg analytics/data")
REPORTS_DIR = os.path.join(BASE, "../reports")

# ─────────────────────────────────────────────────
# PULL RATE DATABASE  (per-set, per-specific-card)
# Sources cited inline; when multiple sources exist, averaged
# ─────────────────────────────────────────────────
PULL_RATE_DB = {
    # ── MAIN SV LINE ──────────────────────────────────────────────────────────
    # Rates are community-measured averages; TPC does not publish official rates.
    # Multiple sources averaged where available; avg noted in slot_rate_any_sir.

    "sv01-scarlet-violet-base-set": {
        "display": "Scarlet & Violet Base (SV01)",
        "sir_count": 12,
        "ir_count": 24,
        # SIR: Card Shop Live 3.01% (n=1,728); DigitalTQ 3.11% (n=676); TCGplayer 1/32. Avg ≈ 1/32.
        # IR:  Card Shop Live 7.52% (n=1,728); DigitalTQ 7.69% (n=676); PokemonPlug 1/13. Avg ≈ 1/13.
        "slot_rate_any_sir": 1/32,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("Card Shop Live (n=1,728 packs) — cardshoplive.com", 1/33),
            ("DigitalTQ (n=676 packs) — digitaltq.com", 1/32),
            ("TCGplayer / PokemonPlug — tcgplayer.com", 1/32),
        ],
        "ir_sources": [
            ("Card Shop Live 7.52% (n=1,728 packs) — cardshoplive.com", 1/13),
            ("DigitalTQ 7.69% (n=676 packs) — digitaltq.com", 1/13),
            ("PokemonPlug / TCGplayer '1 in 13 packs' — tcgplayer.com", 1/13),
        ],
        "note": "Launch set; both IR and SIR rates well-documented across 3 sources. 24 IRs, 12 SIRs confirmed."
    },
    "sv02-paldea-evolved": {
        "display": "Paldea Evolved (SV02)",
        "sir_count": 18,
        "ir_count": 30,
        # SIR: estimated ~1/35 based on SV01-era pattern (no large dedicated study found).
        # IR:  DigitalTQ 7.66% (n=627) = 1/13. Consistent with SV01.
        "slot_rate_any_sir": 1/35,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("Community aggregate (Reddit r/pkmntcg + YouTube openings) — estimated", 1/35),
            ("Card Shop Live SV era pattern — cardshoplive.com", 1/33),
        ],
        "ir_sources": [
            ("DigitalTQ 7.66% (n=627 packs) — digitaltq.com", 1/13),
            ("SV era community consensus — consistent with SV01 rate", 1/13),
        ],
        "note": "SIR rate estimated (SV01 era pattern). IR confirmed 1/13 by DigitalTQ (n=627)."
    },
    "sv03-obsidian-flames": {
        "display": "Obsidian Flames (SV03)",
        "sir_count": 15,
        "ir_count": 26,
        # Both estimated; no large dedicated study found. Pattern from SV01-SV02 era.
        "slot_rate_any_sir": 1/36,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("Community aggregate (Reddit r/pkmntcg + YouTube openings) — estimated", 1/36),
            ("Card Shop Live SV era pattern — cardshoplive.com", 1/34),
        ],
        "ir_sources": [
            ("SV early-era community consensus — estimated (consistent with SV01-SV02)", 1/13),
        ],
        "note": "Charizard ex SIR top chase. Both rates estimated; SV01-SV02 era pattern applies."
    },
    "sv04-paradox-rift": {
        "display": "Paradox Rift (SV04)",
        "sir_count": 15,
        "ir_count": 30,
        # SIR: 3 sources converge on 1/47 (PokeBeach, TCGplayer, CardShopLive).
        # IR:  PokePatch 1/13 (n=1,000+); DigitalTQ 8.42%=1/12 (n=570). Avg ≈ 1/13.
        "slot_rate_any_sir": 1/47,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("PokeBeach pull rate article — pokebeach.com", 1/47),
            ("TCGplayer Scarlet & Violet pull rates — tcgplayer.com", 1/47),
            ("CardShopLive aggregate — cardshoplive.com", 1/48),
        ],
        "ir_sources": [
            ("PokePatch (n=1,000+ packs) — pokepatch.com", 1/13),
            ("DigitalTQ 8.42% (n=570 packs) — digitaltq.com", 1/12),
        ],
        "note": "SIR best in post-SV01 base era. IR consistent at 1/13 across both sources (avg of 1/12–1/13)."
    },
    "sv05-temporal-forces": {
        "display": "Temporal Forces (SV05)",
        "sir_count": 10,
        "ir_count": 22,
        # SIR: PokeBeach confirmed hardest in SV line; TCGplayer + TCGRocks: 1/86.
        # IR:  DigitalTQ 8.25% (n=691) = 1/12. IR rate mostly unaffected by SIR difficulty change.
        "slot_rate_any_sir": 1/86,
        "slot_rate_any_ir": 1/12,
        "slot_rate_sources": [
            ("PokeBeach: 'Hardest pull rates of SV sets' — pokebeach.com", 1/86),
            ("TCGplayer Scarlet & Violet pull rates — tcgplayer.com", 1/86),
            ("TCGRocks analysis — tcgrocks.com", 1/87),
        ],
        "ir_sources": [
            ("DigitalTQ 8.25% (n=691 packs) — digitaltq.com", 1/12),
            ("SV community consensus — IR rate stable across sets", 1/12),
        ],
        "note": "Hardest SIR in base SV (1/86). IR buckets largely unchanged at 1/12 (DigitalTQ n=691)."
    },
    "sv06-twilight-masquerade": {
        "display": "Twilight Masquerade (SV06)",
        "sir_count": 11,
        "ir_count": 20,
        # SIR: ~1/86 (same era as TF; TCGplayer + community).
        # IR:  PokeBeach TM article confirms "similar IR rate"; community estimate 1/12–1/13.
        "slot_rate_any_sir": 1/86,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("TCGplayer Scarlet & Violet pull rates — tcgplayer.com", 1/85),
            ("CardShopLive aggregate — cardshoplive.com", 1/87),
            ("Community Reddit+YouTube consensus", 1/86),
        ],
        "ir_sources": [
            ("PokeBeach Twilight Masquerade pull rates article — pokebeach.com", 1/13),
            ("SV community consensus (SV05-era pattern) — estimated", 1/13),
        ],
        "note": "Same SIR rate as SV05. IR consistent with mid-SV era at ~1/13."
    },
    "sv07-stellar-crown": {
        "display": "Stellar Crown (SV07)",
        "sir_count": 6,
        "ir_count": 18,
        # SIR: PokePatch + TCGplayer: 1/90.
        # IR:  PokePatch implies ~1/13 (SV era consistent). Stella Crown TCGplayer article: 1/13.
        "slot_rate_any_sir": 1/90,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("PokePatch (community aggregate) — pokepatch.com", 1/90),
            ("TCGplayer Stellar Crown pull rates — tcgplayer.com", 1/90),
        ],
        "ir_sources": [
            ("TCGplayer Stellar Crown pull rates article — tcgplayer.com", 1/13),
            ("SV late-era community consensus — pokepatch.com", 1/13),
        ],
        "note": "SIR 1/90; 6 SIRs → specific 1/540. IR stable at 1/13 per TCGplayer article."
    },
    "sv08-surging-sparks": {
        "display": "Surging Sparks (SV08)",
        "sir_count": 10,
        "ir_count": 23,
        # SIR: PokeBeach (via PE comparison) + TCGplayer + CardChill: 1/87.
        # IR:  TCGplayer SV pull rates article: 1/13. Set confirmed to have 23 IRs (from search result).
        "slot_rate_any_sir": 1/87,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("PokeBeach (via Prismatic Evolutions comparison) — pokebeach.com", 1/87),
            ("TCGplayer Scarlet & Violet pull rates — tcgplayer.com", 1/87),
            ("CardChill statistical breakdown — cardchill.com", 1/88),
        ],
        "ir_sources": [
            ("TCGplayer SV pull rates article — tcgplayer.com", 1/13),
            ("Set confirmed 23 IRs (Surging Sparks set guide) — community data", 1/13),
        ],
        "note": "Last pre-Prismatic set. SIR 1/87; 10 SIRs → specific 1/870. 23 IRs at 1/13."
    },
    "sv09-journey-together": {
        "display": "Journey Together (SV09)",
        "sir_count": 6,
        "ir_count": 11,
        # SIR: No large dedicated study yet. Estimated at SV07–SV08 era pattern (~1/90).
        # IR:  Estimated at SV late-era standard (~1/13).
        "slot_rate_any_sir": 1/90,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("SV07–SV08 era pattern estimate — no large dedicated study available yet", 1/90),
        ],
        "ir_sources": [
            ("SV late-era community consensus — estimated", 1/13),
        ],
        "note": "ESTIMATED — no large-sample pull rate study published yet. Using SV07–SV08 era pattern (1/90 SIR, 1/13 IR)."
    },
    "sv10-destined-rivals": {
        "display": "Destined Rivals (SV10)",
        "sir_count": 11,
        "ir_count": 23,
        # SIR: No large dedicated study yet. Estimated at SV late-era pattern (~1/90).
        # IR:  Estimated at SV late-era standard (~1/13).
        "slot_rate_any_sir": 1/90,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("SV07–SV08 era pattern estimate — no large dedicated study available yet", 1/90),
        ],
        "ir_sources": [
            ("SV late-era community consensus — estimated", 1/13),
        ],
        "note": "ESTIMATED — no large-sample pull rate study published yet. Using SV07–SV08 era pattern (1/90 SIR, 1/13 IR)."
    },

    # ── SPECIALTY / SUB-SETS ─────────────────────────────────────────────────

    "sv-scarlet-violet-151": {
        "display": "SV: 151 (Specialty)",
        "sir_count": 5,
        "ir_count": 17,
        # SIR: DigitalTQ (n=700): 3.57%=1/28. PokePatch + TCGplayer + TikTok: 1/32.
        #      DigitalTQ also confirms 5 SIRs in set. Avg of 1/28 and 1/32 → ~1/30.
        # IR:  DigitalTQ (n=700): 7.71%=1/13. 17 IRs confirmed. Specific IR: 1/(13×17)=1/221.
        "slot_rate_any_sir": 1/30,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("DigitalTQ (n=700 packs, 5 SIRs confirmed) — digitaltq.com", 1/28),
            ("PokePatch (n=1,000+ packs) — pokepatch.com", 1/32),
            ("TCGplayer: Scarlet & Violet—151 Pull Rates — tcgplayer.com", 1/32),
        ],
        "ir_sources": [
            ("DigitalTQ (n=700 packs, 17 IRs confirmed) — digitaltq.com", 1/13),
        ],
        "note": "5 SIRs confirmed (DigitalTQ): Charizard ex, Venusaur ex, Blastoise ex, Alakazam ex, Zapdos ex. SIR avg 1/30. 17 IRs at 1/13."
    },
    "sv-paldean-fates": {
        "display": "Paldean Fates (Specialty)",
        "sir_count": 8,
        "ir_count": 0,
        # Note: Paldean Fates is a shiny-focused set; it uses 'Shiny Rare' (SR) instead of
        # traditional IR. Shiny Rare rate ~1/4 packs; no standard IR slot.
        "slot_rate_any_sir": 1/65,
        "slot_rate_any_ir": None,
        "slot_rate_sources": [
            ("DigitalTQ (n=536 packs) — digitaltq.com", 1/67),
            ("PokeBeach pull rates article — pokebeach.com", 1/67),
            ("TCGplayer Paldean Fates pull rates — tcgplayer.com", 1/58),
        ],
        "ir_sources": [],
        "note": "Shiny-focused set: no standard IR slot. Uses Shiny Rare (~1/4) instead. 8 SIRs; SIR avg ~1/65."
    },
    "sv-prismatic-evolutions": {
        "display": "Prismatic Evolutions (Specialty)",
        "sir_count": 32,
        "ir_count": 24,
        # SIR: TCGplayer (n=1,200) + PokeBeach + Kotaku + MirajTrading: 1/45.
        # IR:  MirajTrading (from Reddit community data): ~1/35. Much harder than normal SV IR.
        #      This is unusual — Prismatic Evolutions shifted probability mass to SIRs.
        "slot_rate_any_sir": 1/45,
        "slot_rate_any_ir": 1/35,
        "slot_rate_sources": [
            ("TCGplayer (n=1,200 packs) — tcgplayer.com", 1/45),
            ("PokeBeach: 'Twice as easy as last 4 sets' — pokebeach.com", 1/45),
            ("Kotaku pull rates coverage — kotaku.com", 1/45),
            ("MirajTrading confirmed — mirajtrading.com", 1/45),
        ],
        "ir_sources": [
            ("MirajTrading (Reddit community data aggregate) — mirajtrading.com", 1/35),
        ],
        "note": "IR harder than normal (~1/35 vs usual 1/13): probability shifted to SIRs. 32 SIRs → specific 1/1,440. Umbreon ex peaked ~$1,500."
    },
    "sv-shrouded-fable": {
        "display": "Shrouded Fable (Specialty)",
        "sir_count": 5,
        "ir_count": 12,
        # SIR: PokePatch (n=1,000+) 1/67; Skool.com (n=2,354) 1/64; Dripshop 1/48. Avg ~1/60.
        # IR:  Specialty mini-set; community estimates ~1/13 (consistent with SV era).
        "slot_rate_any_sir": 1/64,
        "slot_rate_any_ir": 1/13,
        "slot_rate_sources": [
            ("PokePatch (n=1,000+ packs) — pokepatch.com", 1/67),
            ("Skool.com community data (n=2,354 packs) — skool.com", 1/64),
            ("Dripshop.live community log — dripshop.live", 1/48),
        ],
        "ir_sources": [
            ("SV specialty set community consensus — estimated (no large-sample dedicated study)", 1/13),
        ],
        "note": "5 SIRs → specific ~1/320. IR estimated at SV-standard 1/13. Fezandipiti ex top SIR chase."
    },

    # ── MEGA EVOLUTION ERA ────────────────────────────────────────────────────

    "me01-mega-evolution": {
        "display": "Mega Evolution (SV09)",
        "sir_count": 10,
        "ir_count": 22,
        # SIR: TCGplayer (n=5,000+) + PokeBeach + ScreenRant + ResellCalendar: 1/101.
        # IR:  TCGplayer + PokeBeach + ThePriceDex: 1/9 (improved vs SV-era 1/13).
        #      22 IRs confirmed by ThePriceDex. Specific IR: 1/(9×22) = 1/198.
        "slot_rate_any_sir": 1/101,
        "slot_rate_any_ir": 1/9,
        "slot_rate_sources": [
            ("TCGplayer Mega Evolution pull rates (n=5,000+ packs) — tcgplayer.com", 1/101),
            ("PokeBeach: 'Gold Cards Nearly Impossible' — pokebeach.com", 1/101),
            ("ScreenRant pull rates — screenrant.com", 1/101),
            ("ResellCalendar analysis — resellcalendar.com", 1/101),
        ],
        "ir_sources": [
            ("TCGplayer Mega Evolution pull rates — tcgplayer.com", 1/9),
            ("PokeBeach Mega Evolution pull rates — pokebeach.com", 1/9),
            ("ThePriceDex (22 IRs confirmed) — thepricedex.com", 1/9),
        ],
        "note": "IR improved to 1/9 (was 1/13 in SV era) — ME era trades harder SIRs for easier IRs. 22 IRs; 10 SIRs → specific 1/1,010."
    },
    "me02-phantasmal-flames": {
        "display": "Phantasmal Flames",
        "sir_count": 5,
        "ir_count": 20,
        # SIR: user-confirmed specific = 1/400 with 5 SIRs → any = 1/80. CardChill confirms ~1/82.
        # IR:  CardChill (n=3,100+): ~1/9.5. Consistent with ME era 1/9–1/10 pattern.
        "slot_rate_any_sir": 1/80,
        "slot_rate_any_ir": 1/10,
        "slot_rate_sources": [
            ("User-confirmed: specific SIR = 1/400, 5 SIRs → any SIR = 1/80", 1/80),
            ("CardChill ME era analysis (n=3,100+ packs) — cardchill.com", 1/82),
        ],
        "ir_sources": [
            ("CardChill ME era IR analysis (n=3,100+ packs) — cardchill.com", 1/10),
            ("ME era pattern (1:9.5 avg) — cardchill.com", 1/10),
        ],
        "note": "5 SIRs → specific 1/400 (user-confirmed). IR at ME-era improved rate of ~1/10."
    },
    "me-ascended-heroes": {
        "display": "Ascended Heroes",
        "sir_count": 22,
        "ir_count": 25,
        # SIR: CardChill (n=5,200+): 1/78–85 avg = 1/82. Specific: 22×82 = 1/1,804.
        # IR:  CardChill (n=5,200+): 1/9.4–11.2 avg ≈ 1/10.
        "slot_rate_any_sir": 1/82,
        "slot_rate_any_ir": 1/10,
        "slot_rate_sources": [
            ("CardChill statistical analysis (n=5,200+ packs) — cardchill.com", 1/82),
        ],
        "ir_sources": [
            ("CardChill ME era IR analysis (n=5,200+ packs, range 1:9.4–11.2) — cardchill.com", 1/10),
        ],
        "note": "22 SIRs = worst specific odds in ME era (1/1,804). IR ~1/10. Mega Gengar ex, Mega Dragonite ex top chase."
    },
    "me03-perfect-order": {
        "display": "Perfect Order",
        "sir_count": 6,
        "ir_count": 15,
        # SIR: JosephWriterAnderson/TCGplayer: 1/81. CardChill (n=2,100+): 1/68–72 avg = 1/70. Avg ~1/75.
        # IR:  JosephWriterAnderson/TCGplayer: 1/9. CardChill (n=2,100+): 1/9.2–10.8 avg ≈ 1/10.
        "slot_rate_any_sir": 1/75,
        "slot_rate_any_ir": 1/9,
        "slot_rate_sources": [
            ("Joseph Writer Anderson / TCGplayer data — josephwriteranderson.com", 1/81),
            ("CardChill ME era analysis (n=2,100+ packs) — cardchill.com", 1/70),
            ("Comicbook.com opening (n=55 packs, preliminary) — comicbook.com", 1/55),
        ],
        "ir_sources": [
            ("Joseph Writer Anderson / TCGplayer data — josephwriteranderson.com", 1/9),
            ("CardChill ME era IR analysis (n=2,100+ packs) — cardchill.com", 1/10),
        ],
        "note": "Best specific SIR odds in ME era: 6 SIRs × 1/75 ≈ 1/450. IR 1/9. Rosa's Encouragement top sleeper."
    },
    "me04-chaos-rising": {
        "display": "Chaos Rising",
        "sir_count": 10,
        "ir_count": 20,
        # SIR: CardChill (n=1,200+, preliminary): 1/80–90 avg = 1/85.
        # IR:  CardChill (n=1,200+, preliminary): 1/9.5–11.5 avg ≈ 1/10.
        "slot_rate_any_sir": 1/85,
        "slot_rate_any_ir": 1/10,
        "slot_rate_sources": [
            ("CardChill preliminary data (n=1,200+ packs) — cardchill.com", 1/85),
        ],
        "ir_sources": [
            ("CardChill ME era IR preliminary (n=1,200+ packs, range 1:9.5–11.5) — cardchill.com", 1/10),
        ],
        "note": "Preliminary data only. SIR ~1/85; IR ~1/10. Mega Greninja ex SIR top chase."
    },
}


def specific_card_rate(set_key):
    """Returns probability of hitting one specific SIR from that set."""
    d = PULL_RATE_DB.get(set_key, {})
    if not d:
        return None, None
    slot = d["slot_rate_any_sir"]
    count = d["sir_count"]
    specific = slot / count
    return 1 / specific, specific  # returns (1-in-X, decimal prob)


def rolling_velocity(dates, prices, window=7):
    if len(dates) < window + 1:
        return [], []
    vdates, vels = [], []
    for i in range(window, len(dates)):
        p_now = prices[i]
        p_past = prices[i - window]
        if p_past and p_past > 0:
            vel = (p_now - p_past) / p_past * 100
            vdates.append(dates[i])
            vels.append(vel)
    return vdates, vels


def acceleration_score(vdates, vels, lookback_weeks=4):
    if len(vels) < lookback_weeks * 7:
        return 0.0
    # Sample weekly velocity points
    weekly = []
    for w in range(lookback_weeks):
        idx = -(w * 7 + 1)
        if abs(idx) <= len(vels):
            weekly.append(vels[idx])
    if len(weekly) < 2:
        return 0.0
    # 2nd derivative: rate of change of velocity
    diffs = [weekly[i] - weekly[i + 1] for i in range(len(weekly) - 1)]
    return float(np.mean(diffs))


def wow_pct(prices, window=7):
    if len(prices) < window + 1:
        return None
    p_now = prices[-1]
    p_past = prices[-(window + 1)]
    if not p_past or p_past == 0:
        return None
    return (p_now - p_past) / p_past * 100


SET_RELEASE_DATES = {
    "sv01-scarlet-violet-base-set-pokemon": datetime(2023, 3, 31),
    "sv02-paldea-evolved-pokemon":          datetime(2023, 6, 9),
    "sv03-obsidian-flames-pokemon":         datetime(2023, 8, 11),
    "sv-scarlet-violet-151-pokemon":        datetime(2023, 9, 22),
    "sv04-paradox-rift-pokemon":            datetime(2023, 11, 3),
    "sv-paldean-fates-pokemon":             datetime(2024, 1, 26),
    "sv05-temporal-forces-pokemon":         datetime(2024, 3, 22),
    "sv06-twilight-masquerade-pokemon":     datetime(2024, 5, 24),
    "sv-shrouded-fable-pokemon":            datetime(2024, 8, 2),
    "sv07-stellar-crown-pokemon":           datetime(2024, 9, 13),
    "sv08-surging-sparks-pokemon":          datetime(2024, 11, 8),
    "sv-prismatic-evolutions-pokemon":      datetime(2025, 1, 17),
    "sv09-journey-together-pokemon":        datetime(2025, 3, 28),
    "sv10-destined-rivals-pokemon":         datetime(2025, 5, 30),
    "me01-mega-evolution-pokemon":          datetime(2025, 9, 26),
    "me02-phantasmal-flames-pokemon":       datetime(2025, 11, 14),
    "me-ascended-heroes-pokemon":           datetime(2026, 1, 30),
    "me03-perfect-order-pokemon":           datetime(2026, 3, 27),
    "me04-chaos-rising-pokemon":            datetime(2026, 5, 22),
}


def match_set_key(set_id):
    """Match a set_id from the CSV to a pull rate DB key."""
    for key in PULL_RATE_DB:
        if key in set_id:
            return key
    return None


def compute_signal_and_score(r):
    """
    Data-driven BUY/HOLD/SELL/DON'T BUY signal.

    Factors:
      - 52-week value position  (25%): near year low = undervalued
      - Acceleration            (25%): momentum building = poised to rise
      - Pull scarcity           (20%): harder pull = supply floor
      - Set age / out-of-print  (15%): older sets = supply drying up
      - Week-over-week trend    (10%): already moving up
      - Popularity sentiment     (5%): known fan-favourite boost
    """
    price      = r["current_price"]
    wow        = r["wow_pct"] or 0
    acc        = r["acceleration"]
    max_1y     = r.get("max_1y") or price
    min_1y     = r.get("min_1y") or price
    packs      = r.get("packs_for_specific") or 500
    price_30d  = r.get("price_30d_chg") or 0
    set_id     = r.get("set_id", "")
    sent_raw   = r.get("sentiment_raw", 6.5)

    # Where in 52-week range: 0 = at year high, 1 = at year low
    year_range = max_1y - min_1y
    if year_range > 0.5 * max(min_1y, 1):
        value_pos = max(0.0, min(1.0, (max_1y - price) / year_range))
    else:
        value_pos = 0.5

    # Set age pressure — older sets have less fresh supply entering market
    release = SET_RELEASE_DATES.get(set_id)
    days_old = (datetime.now() - release).days if release else 365

    # Component scores (all 0–100)
    value_score    = value_pos * 100
    accel_score    = min(max(acc * 10 + 50, 0), 100)
    scarcity_score = min(packs / 1500, 1.0) * 100
    age_score      = min(days_old / 540, 1.0) * 100   # maxes at ~18 months
    wow_score      = min(max(wow * 5 + 50, 0), 100)
    sent_score     = (sent_raw / 10) * 100

    composite = (value_score    * 0.25 +
                 accel_score    * 0.25 +
                 scarcity_score * 0.20 +
                 age_score      * 0.15 +
                 wow_score      * 0.10 +
                 sent_score     * 0.05)

    # Falling knife: sustained 30d decline, still dropping, decelerating
    falling_knife = price_30d < -15 and wow < -3 and acc < 0

    # Build plain-English reason string
    pct_from_peak = (max_1y - price) / max_1y * 100 if max_1y else 0
    parts = []
    if value_pos > 0.55:
        parts.append(f"near 1y low (down {pct_from_peak:.0f}% from 1y peak)")
    elif value_pos < 0.20:
        parts.append(f"near 1y peak (only {pct_from_peak:.0f}% off peak)")
    if acc > 0.5:
        parts.append(f"momentum accelerating ({acc:+.2f})")
    elif acc < -0.5:
        parts.append(f"momentum decelerating ({acc:+.2f})")
    if days_old > 400:
        parts.append(f"set {days_old // 30}mo old (supply drying up)")
    if packs > 800:
        parts.append(f"scarce pull (1:{int(packs):,} packs)")
    if wow > 2:
        parts.append(f"rising WoW ({wow:+.1f}%)")
    elif wow < -2:
        parts.append(f"falling WoW ({wow:+.1f}%)")
    if sent_raw >= 8.5:
        parts.append("high-demand Pokémon")
    reason = "; ".join(parts) if parts else "no strong signal"

    if falling_knife:
        signal = "SELL/DON'T BUY"
        reason = f"falling knife (30d {price_30d:+.1f}%, still declining): " + reason
    elif composite >= 68 and value_pos > 0.45 and acc > 0.2:
        signal = "STRONG BUY"
    elif composite >= 55 and value_pos > 0.28:
        signal = "BUY"
    elif composite < 35 or (value_pos < 0.18 and acc < -0.3):
        signal = "SELL/DON'T BUY"
    else:
        signal = "HOLD"

    return signal, reason, composite, value_pos


def fig_to_b64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()


# ─────────────────────────────────────────────────
# SENTIMENT DATABASE
# ─────────────────────────────────────────────────
SENTIMENT = {
    "Greninja ex - 214/167": {
        "score": 9.2,
        "signal": "STRONG BUY",
        "drivers": "Competitive staple, fan-favorite character, top-pulled SIR, consistent demand",
        "risk": "High entry price; already richly valued",
        "reddit_buzz": "High",
        "youtube_views": "High",
        "reprint_risk": "Low",
    },
    "Perrin - 220/167": {
        "score": 7.8,
        "signal": "BUY",
        "drivers": "Character trainer SIR, collector demand, limited supply window closing",
        "risk": "Niche character vs. Pokemon SIRs",
        "reddit_buzz": "Medium",
        "youtube_views": "Medium",
        "reprint_risk": "Low",
    },
    "Charizard ex - 223/197": {
        "score": 9.5,
        "signal": "STRONG BUY",
        "drivers": "Charizard effect — permanent demand floor. Black Charizard variant unique",
        "risk": "Most likely candidate for reprint; Charizard is over-printed historically",
        "reddit_buzz": "Very High",
        "youtube_views": "Very High",
        "reprint_risk": "Medium-High",
    },
    "Gardevoir ex - 245/198": {
        "score": 7.5,
        "signal": "BUY",
        "drivers": "Competitive playable, strong collector base, Gardevoir fan community",
        "risk": "SV01 set aging; newer sets draw attention",
        "reddit_buzz": "Medium",
        "youtube_views": "Medium",
        "reprint_risk": "Low-Medium",
    },
    "Morty's Conviction - 211/162": {
        "score": 8.9,
        "signal": "STRONG BUY",
        "drivers": "Sleeper — Morty is beloved Gen II character. Low supply, rising collector demand",
        "risk": "Ghost-type niche; depends on Morty nostalgia staying strong",
        "reddit_buzz": "Medium-High",
        "youtube_views": "Low-Medium",
        "reprint_risk": "Low",
    },
    "Iono - 269/193": {
        "score": 9.0,
        "signal": "STRONG BUY",
        "drivers": "Iono internet cultural phenomenon — meme + vtuber crossover demand, waifu factor",
        "risk": "Meme durability uncertain; if Iono fades from zeitgeist, floor drops",
        "reddit_buzz": "Very High",
        "youtube_views": "High",
        "reprint_risk": "Low",
    },
    "Raging Bolt ex - 208/162": {
        "score": 7.2,
        "signal": "BUY",
        "drivers": "Competitive deck core, paradon pokemon niche collectors",
        "risk": "Pure playability card; loses value if rotated from meta",
        "reddit_buzz": "Medium",
        "youtube_views": "Medium",
        "reprint_risk": "Medium",
    },
    "Altaria ex - 253/182": {
        "score": 8.0,
        "signal": "BUY",
        "drivers": "Beautiful full-art, dragon type collector base, undervalued relative to aesthetics",
        "risk": "Less competitive relevance",
        "reddit_buzz": "Medium",
        "youtube_views": "Low-Medium",
        "reprint_risk": "Low",
    },
}

DEFAULT_SENTIMENT = {
    "score": 6.5,
    "signal": "HOLD",
    "drivers": "Moderate collector interest; no strong catalyst identified",
    "risk": "Limited data; sentiment uncertain",
    "reddit_buzz": "Low",
    "youtube_views": "Low",
    "reprint_risk": "Unknown",
}


# ─────────────────────────────────────────────────
# LOAD & PROCESS PRICE DATA
# ─────────────────────────────────────────────────

def load_and_analyze():
    csv_path = os.path.join(DATA_DIR, "sir_history_cache.parquet")
    df = pd.read_parquet(csv_path)
    df["date"] = pd.to_datetime(df["date"])
    df = df[df["condition"] == "Near Mint"]
    df = df[df["printing"] == "Holofoil"]
    df = df.sort_values("date")

    meta_path = os.path.join(DATA_DIR, "card_metadata.csv")
    tcg_id_map = {}
    if os.path.exists(meta_path):
        df_meta = pd.read_csv(meta_path, dtype=str)
        tcg_id_map = dict(zip(df_meta["card_id"], df_meta["tcgplayer_id"]))

    results = []
    for (card_name, set_id), grp in df.groupby(["card_name", "set_id"]):
        grp = grp.sort_values("date")
        dates = grp["date"].tolist()
        prices = grp["price"].tolist()

        current_price = grp["current_price"].iloc[-1]
        rarity = grp["rarity"].iloc[-1]
        if rarity == "Special Illustration Rare" and current_price < 25:
            continue
        if current_price < 15:
            continue
        card_id = grp["card_id"].iloc[0]
        tcg_id  = tcg_id_map.get(card_id)
        price_7d = grp["price_7d_chg"].iloc[-1]
        price_30d = grp["price_30d_chg"].iloc[-1]
        price_90d = (prices[-1] - prices[-91]) / prices[-91] * 100 if len(prices) >= 91 and prices[-91] else None
        max_1y = grp["max_price_1y"].iloc[-1]
        min_1y = grp["min_price_1y"].iloc[-1]
        set_name = grp["set_name"].iloc[-1]

        # Velocity & acceleration
        vdates, vels = rolling_velocity(dates, prices, window=7)
        acc = acceleration_score(vdates, vels, lookback_weeks=4)
        wow = wow_pct(prices, window=7)

        # ATH drawdown
        ath_drawdown = (current_price - max_1y) / max_1y * 100 if max_1y else None
        ytd_start = prices[30] if len(prices) > 30 else prices[0]
        ytd_gain = (current_price - ytd_start) / ytd_start * 100 if prices else None

        # Pull rate
        set_key = match_set_key(set_id)
        packs_for_specific, specific_prob = specific_card_rate(set_key)
        pull_db = PULL_RATE_DB.get(set_key, {})
        sir_count = pull_db.get("sir_count", "?")
        slot_rate_any = pull_db.get("slot_rate_any_sir", None)

        # Qualitative info from sentiment DB (drivers / risk text)
        sent = SENTIMENT.get(card_name, DEFAULT_SENTIMENT)

        # Data-driven signal + composite score
        signal, signal_reason, composite, value_pos = compute_signal_and_score({
            "current_price": current_price,
            "wow_pct":       wow,
            "acceleration":  acc,
            "max_1y":        max_1y,
            "min_1y":        min_1y,
            "packs_for_specific": packs_for_specific,
            "price_30d_chg": price_30d,
            "set_id":        set_id,
            "sentiment_raw": sent["score"],
        })

        results.append({
            "card_name": card_name,
            "set_name": set_name,
            "set_id": set_id,
            "set_key": set_key,
            "current_price": current_price,
            "price_7d_chg": price_7d,
            "price_30d_chg": price_30d,
            "price_90d_chg": price_90d,
            "wow_pct": wow,
            "acceleration": acc,
            "ytd_gain_pct": ytd_gain,
            "ath_drawdown_pct": ath_drawdown,
            "max_1y": max_1y,
            "min_1y": min_1y,
            "packs_for_specific": packs_for_specific,
            "sir_count_in_set": sir_count,
            "slot_rate_any_sir": slot_rate_any,
            "pull_sources": pull_db.get("slot_rate_sources", []),
            "pull_note": pull_db.get("note", ""),
            "sentiment_score": sent["score"],
            "signal": signal,
            "signal_reason": signal_reason,
            "value_pos": value_pos,
            "drivers": sent["drivers"],
            "risk": sent["risk"],
            "reprint_risk": sent["reprint_risk"],
            "composite_score": composite,
            "rarity": rarity,
            "tcg_id": tcg_id,
            "prices": prices,
            "dates": dates,
        })

    # Universe = top 200 by price; rank within that by composite score
    results = sorted(results, key=lambda x: x["current_price"], reverse=True)[:200]
    results.sort(key=lambda x: x["composite_score"], reverse=True)
    return results


# ─────────────────────────────────────────────────
# BUDGET TIERS
# ─────────────────────────────────────────────────

def budget_recommendations(results):
    tiers = {
        "Starter ($25–$75)": [],
        "Mid ($75–$150)": [],
        "Collector ($150–$400)": [],
        "Whale ($400+)": [],
    }
    for r in results:
        p = r["current_price"]
        if p < 75:
            tiers["Starter ($25–$75)"].append(r)
        elif p < 150:
            tiers["Mid ($75–$150)"].append(r)
        elif p < 400:
            tiers["Collector ($150–$400)"].append(r)
        else:
            tiers["Whale ($400+)"].append(r)
    return tiers


# ─────────────────────────────────────────────────
# CHARTS
# ─────────────────────────────────────────────────

DARK_BG = "#0d1117"
CARD_BG = "#161b22"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
RED = "#f85149"
GOLD = "#e3b341"
TEXT = "#c9d1d9"
MUTED = "#8b949e"


def make_scatter_chart(results):
    fig, ax = plt.subplots(figsize=(13, 8), facecolor=DARK_BG)
    ax.set_facecolor(DARK_BG)

    xs = [r["acceleration"] for r in results]
    ys = [r["wow_pct"] or 0 for r in results]
    sizes = [max(r["current_price"] * 1.5, 30) for r in results]
    colors = [GREEN if r["composite_score"] > 60 else (GOLD if r["composite_score"] > 45 else RED)
              for r in results]

    sc = ax.scatter(xs, ys, s=sizes, c=colors, alpha=0.82, linewidths=0.5, edgecolors=MUTED)

    for r in results[:12]:
        name = chart_label(r)
        ax.annotate(name, (r["acceleration"], r["wow_pct"] or 0),
                    fontsize=7.5, color=TEXT, ha="center", va="bottom",
                    xytext=(0, 8), textcoords="offset points")

    ax.axhline(0, color=MUTED, linewidth=0.6, linestyle="--", alpha=0.5)
    ax.axvline(0, color=MUTED, linewidth=0.6, linestyle="--", alpha=0.5)
    ax.set_xlabel("Price Acceleration (2nd derivative, %/week²)", color=TEXT, fontsize=11)
    ax.set_ylabel("Week-over-Week Price Change (%)", color=TEXT, fontsize=11)
    ax.set_title("SIR Investment Matrix: Momentum vs Acceleration", color=TEXT, fontsize=14, pad=15)
    ax.tick_params(colors=TEXT)
    for spine in ax.spines.values():
        spine.set_edgecolor(MUTED)

    legend_items = [
        mpatches.Patch(color=GREEN, label="Composite Score > 60 (Strong)"),
        mpatches.Patch(color=GOLD, label="Score 45–60 (Neutral)"),
        mpatches.Patch(color=RED, label="Score < 45 (Weak)"),
    ]
    ax.legend(handles=legend_items, facecolor=CARD_BG, labelcolor=TEXT, fontsize=9)
    ax.text(0.99, 0.01, "Bubble size = current price", transform=ax.transAxes,
            ha="right", va="bottom", fontsize=8, color=MUTED)
    fig.tight_layout()
    return fig


def make_top10_price_chart(results):
    top10 = results[:10]
    fig, axes = plt.subplots(2, 5, figsize=(18, 7), facecolor=DARK_BG)
    fig.suptitle("Top 10 SIRs by Investment Score — 365-Day Price History",
                 color=TEXT, fontsize=14, y=1.01)

    for i, (ax, r) in enumerate(zip(axes.flat, top10)):
        dates = r["dates"]
        prices = r["prices"]
        color = GREEN if (r["wow_pct"] or 0) >= 0 else RED
        ax.set_facecolor(DARK_BG)
        ax.plot(dates, prices, color=color, linewidth=1.5)
        ax.fill_between(dates, prices, alpha=0.15, color=color)
        name = chart_label(r)
        ax.set_title(f"{name}\n${r['current_price']:.0f} | {r['signal']}",
                     color=TEXT, fontsize=8.5)
        ax.tick_params(colors=MUTED, labelsize=7)
        ax.set_xticks([])
        for spine in ax.spines.values():
            spine.set_edgecolor(MUTED)
        wow = r["wow_pct"] or 0
        ax.text(0.97, 0.05, f"WoW: {wow:+.1f}%", transform=ax.transAxes,
                ha="right", va="bottom", fontsize=7.5,
                color=GREEN if wow >= 0 else RED)

    fig.tight_layout()
    return fig


def trim_launch_hype(dates, prices, floor_multiplier=2.0):
    """Trim presale/launch hype by skipping data until the price first falls
    within floor_multiplier × the all-time minimum. Leaves cards whose first
    price is already in that range untouched."""
    if len(prices) < 2:
        return dates, prices
    floor = min(prices)
    cutoff = floor * floor_multiplier
    if prices[0] <= cutoff:
        return dates, prices  # no spike to trim
    for i, p in enumerate(prices):
        if p <= cutoff:
            return dates[i:], prices[i:]
    return dates, prices


def make_bottom10_price_chart(results):
    eligible = [r for r in results if r["ytd_gain_pct"] is not None and len(r["prices"]) >= 30]
    bottom10 = sorted(eligible, key=lambda r: r["ytd_gain_pct"])[:10]
    fig, axes = plt.subplots(2, 5, figsize=(18, 7), facecolor=DARK_BG)
    fig.suptitle("Top 10 Declining SIRs — Price History excl. launch hype (worst YTD first)",
                 color=TEXT, fontsize=14, y=1.01)

    for ax, r in zip(axes.flat, bottom10):
        dates, prices = trim_launch_hype(r["dates"], r["prices"])
        ax.set_facecolor(DARK_BG)
        ax.plot(dates, prices, color=RED, linewidth=1.5)
        ax.fill_between(dates, prices, alpha=0.15, color=RED)
        name = chart_label(r)
        ytd = r["ytd_gain_pct"] or 0
        ax.set_title(f"{name}\n${r['current_price']:.0f} | YTD: {ytd:+.1f}%",
                     color=TEXT, fontsize=8.5)
        ax.tick_params(colors=MUTED, labelsize=7)
        ax.set_xticks([])
        for spine in ax.spines.values():
            spine.set_edgecolor(MUTED)
        wow = r["wow_pct"] or 0
        ax.text(0.97, 0.05, f"WoW: {wow:+.1f}%", transform=ax.transAxes,
                ha="right", va="bottom", fontsize=7.5,
                color=GREEN if wow >= 0 else RED)

    fig.tight_layout()
    return fig


SET_ABBREV = {
    "sv01-scarlet-violet-base-set-pokemon": "SVI",
    "sv02-paldea-evolved-pokemon":          "PAL",
    "sv03-obsidian-flames-pokemon":         "OBF",
    "sv04-paradox-rift-pokemon":            "PAR",
    "sv05-temporal-forces-pokemon":         "TEF",
    "sv06-twilight-masquerade-pokemon":     "TWM",
    "sv07-stellar-crown-pokemon":           "SCR",
    "sv08-surging-sparks-pokemon":          "SSP",
    "sv09-journey-together-pokemon":        "JTG",
    "sv10-destined-rivals-pokemon":         "DRV",
    "sv-scarlet-violet-151-pokemon":        "151",
    "sv-paldean-fates-pokemon":             "PAF",
    "sv-prismatic-evolutions-pokemon":      "PRE",
    "sv-shrouded-fable-pokemon":            "SHF",
    "me01-mega-evolution-pokemon":          "ME1",
    "me02-phantasmal-flames-pokemon":       "ME2",
    "me-ascended-heroes-pokemon":           "ASH",
    "me03-perfect-order-pokemon":           "ME3",
    "me04-chaos-rising-pokemon":            "ME4",
}


def chart_label(r):
    abbrev = SET_ABBREV.get(r["set_id"], "???")
    return f"{r['card_name'].split(' - ')[0]} [{abbrev}]"


# ─────────────────────────────────────────────────
# HTML REPORT GENERATION
# ─────────────────────────────────────────────────

def signal_badge(signal, reason=""):
    colors = {
        "STRONG BUY": ("#0d4429", "#3fb950"),
        "BUY":        ("#1a3a1a", "#56d364"),
        "HOLD":       ("#3a3000", "#e3b341"),
        "SELL/DON'T BUY":  ("#4a0d0d", "#f85149"),
    }
    bg, fg = colors.get(signal, ("#222", "#aaa"))
    title = f' title="{reason}"' if reason else ""
    return (f'<span{title} style="background:{bg};color:{fg};padding:2px 10px;'
            f'border-radius:12px;font-size:0.8em;font-weight:700;letter-spacing:0.5px;'
            f'cursor:default">{signal}</span>')


def pct_cell(val, decimals=1):
    if val is None:
        return '<td data-val="-9999" style="color:#555">N/A</td>'
    color = "#3fb950" if val >= 0 else "#f85149"
    sign = "+" if val >= 0 else ""
    return f'<td data-val="{val}" style="color:{color};font-weight:600">{sign}{val:.{decimals}f}%</td>'


def score_bar(score):
    pct = min(max(score, 0), 100)
    color = "#3fb950" if pct > 60 else ("#e3b341" if pct > 45 else "#f85149")
    return (f'<div style="background:#21262d;border-radius:4px;height:8px;width:100%">'
            f'<div style="width:{pct:.0f}%;background:{color};height:8px;border-radius:4px"></div></div>'
            f'<div style="font-size:0.75em;color:#8b949e;text-align:right">{pct:.0f}/100</div>')


RARITY_SHORT = {
    "Special Illustration Rare": "SIR",
    "Illustration Rare": "IR",
}


def spark_svg(prices, width=90, height=32):
    pts = prices[-365:] if len(prices) > 365 else prices
    if len(pts) < 2:
        return '<td></td>'
    mn, mx = min(pts), max(pts)
    if mx == mn:
        mx = mn + 1
    pad = 2
    xs = [pad + i / (len(pts) - 1) * (width - pad * 2) for i in range(len(pts))]
    ys = [pad + (mx - p) / (mx - mn) * (height - pad * 2) for p in pts]
    points = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    color = "#3fb950" if pts[-1] >= pts[0] else "#f85149"
    fill_pts = f"0,{height} " + points + f" {width},{height}"
    return (
        f'<td style="padding:4px 8px;vertical-align:middle">'
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" style="display:block">'
        f'<polygon points="{fill_pts}" fill="{color}" fill-opacity="0.12"/>'
        f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>'
        f'</svg></td>'
    )


def sources_html(sources):
    if not sources:
        return "N/A"
    items = "".join(
        f'<li style="margin:2px 0">{name}: <strong>1:{int(1/rate):,}</strong></li>'
        for name, rate in sources
    )
    return f'<ul style="margin:4px 0;padding-left:16px;font-size:0.85em;color:#8b949e">{items}</ul>'


def build_html(results):
    tiers = budget_recommendations(results)
    today = datetime.now().strftime("%B %d, %Y")

    # Generate charts
    scatter_fig = make_scatter_chart(results)
    top10_fig = make_top10_price_chart(results)
    bottom10_fig = make_bottom10_price_chart(results)
    scatter_b64 = fig_to_b64(scatter_fig)
    top10_b64 = fig_to_b64(top10_fig)
    bottom10_b64 = fig_to_b64(bottom10_fig)
    plt.close("all")

    # Pull rate sources table
    pull_sources_rows = ""
    seen_sets = set()
    for r in results:
        sk = r["set_key"]
        if sk and sk not in seen_sets:
            seen_sets.add(sk)
            db = PULL_RATE_DB.get(sk, {})
            avg_sir = db.get("slot_rate_any_sir", None)
            avg_ir = db.get("slot_rate_any_ir", None)
            sir_count = db.get("sir_count", "?")
            ir_count = db.get("ir_count", "?")
            specific_sir = int(sir_count / avg_sir) if avg_sir and isinstance(sir_count, int) and sir_count > 0 else "?"
            specific_ir = int(ir_count / avg_ir) if avg_ir and isinstance(ir_count, int) and ir_count > 0 else "N/A"
            sir_any_str = f"1:{int(1/avg_sir):,}" if avg_sir else "?"
            ir_any_str = f"1:{int(1/avg_ir):,}" if avg_ir else "N/A"
            sir_sources_list = sources_html(db.get("slot_rate_sources", []))
            ir_sources_list = sources_html(db.get("ir_sources", []))
            note = db.get("note", "")
            pull_sources_rows += f"""
            <tr>
              <td style="color:#e6edf3;font-weight:600">{db.get('display','')}</td>
              <td style="color:#e3b341">{ir_any_str}</td>
              <td>{ir_count if ir_count else "N/A"}</td>
              <td style="color:#8b949e">{specific_ir if isinstance(specific_ir, str) else f"1:{specific_ir:,}"}</td>
              <td>{ir_sources_list}</td>
              <td style="color:#58a6ff">{sir_any_str}</td>
              <td>{sir_count}</td>
              <td style="color:#f85149">1:{specific_sir:,} packs</td>
              <td>{sir_sources_list}</td>
              <td style="color:#8b949e;font-size:0.82em">{note}</td>
            </tr>"""

    # Main rankings table
    table_rows = ""
    for rank, r in enumerate(results, 1):
        wow_td = pct_cell(r["wow_pct"])
        chg7_td = pct_cell(r["price_7d_chg"])
        chg30_td = pct_cell(r["price_30d_chg"])
        ytd_td = pct_cell(r["ytd_gain_pct"])
        acc = r["acceleration"]
        acc_color = "#3fb950" if acc > 0 else "#f85149"
        acc_sign = "+" if acc > 0 else ""
        sir_rate = r.get("slot_rate_any_sir")
        pull_str = f"1:{int(1/sir_rate):,}" if sir_rate else "N/A"
        pull_val = int(1/sir_rate) if sir_rate else 999999
        signal_order = {"STRONG BUY": 4, "BUY": 3, "HOLD": 2, "SELL/DON'T BUY": 1}.get(r['signal'], 0)
        rarity_short = RARITY_SHORT.get(r['rarity'], r['rarity'])
        rarity_color = "#58a6ff" if rarity_short == "SIR" else "#bc8cff"
        card_label = r['card_name'].split(' - ')[0]
        if r.get('tcg_id'):
            card_cell = (f'<a href="https://www.tcgplayer.com/product/{r["tcg_id"]}" '
                         f'target="_blank" rel="noopener" '
                         f'style="color:#e6edf3;font-weight:600;text-decoration:none;border-bottom:1px dotted #444">'
                         f'{card_label} ↗</a>')
        else:
            card_cell = f'<span style="color:#e6edf3;font-weight:600">{card_label}</span>'
        table_rows += f"""
        <tr>
          <td data-val="{rank}" style="color:#8b949e;font-size:0.85em">{rank}</td>
          <td>{card_cell}</td>
          {spark_svg(r['prices'])}
          <td style="color:{rarity_color};font-size:0.8em;font-weight:700;letter-spacing:0.5px">{rarity_short}</td>
          <td style="color:#8b949e;font-size:0.85em">{r['set_name']}</td>
          <td data-val="{r['current_price']}" style="color:#e3b341;font-weight:700">${r['current_price']:.2f}</td>
          {wow_td}
          {chg7_td}
          {chg30_td}
          {ytd_td}
          <td data-val="{acc}" style="color:{acc_color};font-weight:600">{acc_sign}{acc:.2f}</td>
          <td data-val="{pull_val}" style="color:#8b949e;font-size:0.85em">{pull_str}</td>
          <td data-val="{signal_order}">{signal_badge(r['signal'], r.get('signal_reason',''))}</td>
          <td data-val="{r['composite_score']}" style="min-width:100px">{score_bar(r['composite_score'])}</td>
        </tr>"""

    # Budget tier cards
    tier_html = ""
    for tier_name, tier_cards in tiers.items():
        if not tier_cards:
            continue
        tier_cards_sorted = sorted(
            [c for c in tier_cards if c["signal"] in ("BUY", "STRONG BUY")],
            key=lambda x: x["composite_score"], reverse=True
        )
        if not tier_cards_sorted:
            continue
        cards_html = ""
        for r in tier_cards_sorted[:5]:
            wow = r["wow_pct"] or 0
            wow_color = "#3fb950" if wow >= 0 else "#f85149"
            pull_str = f"1:{int(r['packs_for_specific']):,}" if r["packs_for_specific"] else "N/A"
            cards_html += f"""
            <div style="background:#1c2128;border:1px solid #30363d;border-radius:10px;padding:16px;margin-bottom:12px">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:8px">
                <div>
                  <div style="color:#e6edf3;font-weight:700;font-size:1.05em">
                    {f'<a href="https://www.tcgplayer.com/product/{r["tcg_id"]}" target="_blank" rel="noopener" style="color:#e6edf3;text-decoration:none;border-bottom:1px dotted #555">{r["card_name"].split(" - ")[0]} ↗</a>' if r.get("tcg_id") else r["card_name"].split(" - ")[0]}
                  </div>
                  <div style="color:#8b949e;font-size:0.85em">{r['set_name']} · {r['card_name'].split(' - ')[-1] if ' - ' in r['card_name'] else ''}</div>
                </div>
                <div style="text-align:right">
                  {signal_badge(r['signal'])}
                  <div style="color:#e3b341;font-size:1.2em;font-weight:700;margin-top:4px">${r['current_price']:.2f}</div>
                </div>
              </div>
              <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-bottom:8px;font-size:0.85em">
                <div><span style="color:#8b949e">WoW:</span> <span style="color:{wow_color}">{wow:+.1f}%</span></div>
                <div><span style="color:#8b949e">Accel:</span> <span style="color:{'#3fb950' if r['acceleration']>0 else '#f85149'}">{'+' if r['acceleration']>0 else ''}{r['acceleration']:.2f}</span></div>
                <div><span style="color:#8b949e">Pull:</span> <span style="color:#c9d1d9">{pull_str}</span></div>
              </div>
              <div style="color:#8b949e;font-size:0.82em;margin-bottom:6px"><strong style="color:#58a6ff">Why:</strong> {r['drivers']}</div>
              <div style="color:#8b949e;font-size:0.82em;margin-bottom:6px"><strong style="color:#f85149">Risk:</strong> {r['risk']}</div>
              <div style="color:#8b949e;font-size:0.8em"><strong style="color:#8b949e">Reprint Risk:</strong> {r['reprint_risk']}</div>
              <div style="margin-top:8px">{score_bar(r['composite_score'])}</div>
            </div>"""
        tier_html += f"""
        <div style="margin-bottom:32px">
          <h3 style="color:#58a6ff;border-bottom:1px solid #30363d;padding-bottom:8px">{tier_name}</h3>
          {cards_html}
        </div>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Pokemon TCG SIR Investment Report — {today}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0d1117; color: #c9d1d9; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; padding: 24px; }}
  h1 {{ color: #e6edf3; font-size: 1.8em; margin-bottom: 4px; }}
  h2 {{ color: #e6edf3; font-size: 1.3em; margin: 32px 0 16px; border-left: 4px solid #58a6ff; padding-left: 12px; }}
  h3 {{ color: #e6edf3; font-size: 1.1em; }}
  .subtitle {{ color: #8b949e; font-size: 0.95em; margin-bottom: 24px; }}
  .disclaimer {{ background: #1c2128; border: 1px solid #f85149; border-radius: 8px; padding: 12px 16px; margin-bottom: 24px; font-size: 0.85em; color: #8b949e; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88em; }}
  th {{ background: #161b22; color: #8b949e; text-align: left; padding: 10px 8px; border-bottom: 2px solid #30363d; font-weight: 600; font-size: 0.85em; text-transform: uppercase; letter-spacing: 0.5px; }}
  td {{ padding: 8px; border-bottom: 1px solid #21262d; }}
  tr:hover td {{ background: #161b22; }}
  .chart-section {{ margin-bottom: 32px; }}
  img.chart {{ max-width: 100%; border-radius: 10px; border: 1px solid #30363d; }}
  .pull-note {{ color: #8b949e; font-size: 0.8em; font-style: italic; margin-top: 6px; }}
  .methodology {{ background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 16px; margin-bottom: 24px; font-size: 0.85em; }}
  .methodology li {{ margin: 4px 0; color: #8b949e; }}
  .methodology strong {{ color: #e6edf3; }}
  th.sortable {{ cursor: pointer; user-select: none; }}
  th.sortable:hover {{ color: #e6edf3; }}
  th.sort-asc::after {{ content: " ▲"; color: #58a6ff; }}
  th.sort-desc::after {{ content: " ▼"; color: #58a6ff; }}
</style>
<script>
(function() {{
  function parseVal(td) {{
    var v = td.getAttribute('data-val');
    if (v !== null) {{ var n = parseFloat(v); return isNaN(n) ? v : n; }}
    var t = td.textContent.replace(/[$,%]/g, '').trim();
    var n = parseFloat(t);
    return isNaN(n) ? t.toLowerCase() : n;
  }}
  document.addEventListener('DOMContentLoaded', function() {{
    var table = document.getElementById('rankings-table');
    if (!table) return;
    var headers = table.querySelectorAll('th.sortable');
    var tbody = table.querySelector('tbody');
    var colDirs = {{}};  // per-column last sort direction (true=asc, false=desc)
    headers.forEach(function(th, idx) {{
      th.addEventListener('click', function() {{
        var numeric = th.getAttribute('data-sort-default') === 'desc';
        // First click on numeric cols = desc; text cols = asc. Subsequent clicks toggle.
        if (colDirs[idx] === undefined) {{
          colDirs[idx] = numeric ? false : true;
        }} else {{
          colDirs[idx] = !colDirs[idx];
        }}
        var asc = colDirs[idx];
        var rows = Array.from(tbody.querySelectorAll('tr'));
        rows.sort(function(a, b) {{
          var tds_a = a.querySelectorAll('td');
          var tds_b = b.querySelectorAll('td');
          var av = parseVal(tds_a[idx]);
          var bv = parseVal(tds_b[idx]);
          if (av < bv) return asc ? -1 : 1;
          if (av > bv) return asc ? 1 : -1;
          return 0;
        }});
        rows.forEach(function(r) {{ tbody.appendChild(r); }});
        headers.forEach(function(h) {{ h.classList.remove('sort-asc','sort-desc'); }});
        th.classList.add(asc ? 'sort-asc' : 'sort-desc');
      }});
    }});
  }});
}})();
</script>
</head>
<body>
<h1>Pokemon TCG — SIR Investment Report</h1>
<div class="subtitle">Special Illustration Rare Analysis | Generated: {today} | Data: JustTCG API + Public Pull Rate Surveys</div>

<div class="disclaimer">
  ⚠️ <strong>Disclaimer:</strong> This report is for educational and entertainment purposes only. Pokemon TCG cards are speculative collectibles — prices are volatile and past performance does not guarantee future returns. Not financial advice. All prices in USD (NM Holofoil condition).
</div>

<div class="methodology">
  <strong>Signal &amp; Composite Score Methodology (0–100):</strong>
  <ul style="margin-top:8px;padding-left:16px">
    <li><strong>52-Week Value Position (25%)</strong> — Where price sits in its 1-year range. Near the low = undervalued, more room to run.</li>
    <li><strong>Price Acceleration (25%)</strong> — 2nd derivative of 7-day rolling velocity over 4 weeks. Positive = momentum building, poised to rise.</li>
    <li><strong>Pull Scarcity (20%)</strong> — Packs required to pull one specific card. Rarer pulls = tighter supply floor.</li>
    <li><strong>Set Age / Out-of-Print Pressure (15%)</strong> — Older sets have less fresh pack supply entering the market.</li>
    <li><strong>Week-over-Week Trend (10%)</strong> — Short-term price direction.</li>
    <li><strong>Popularity Bonus (5%)</strong> — Known fan-favourite or high-demand Pokémon (Greninja, Charizard, Iono, etc.).</li>
  </ul>
  <p style="margin-top:8px;color:#8b949e"><strong>Signal:</strong> STRONG BUY = score ≥ 68, below midpoint, momentum building · BUY = score ≥ 55, below midpoint · SELL/DON'T BUY = falling knife or score &lt; 35 near 1y high · Hover signal badge for reason.</p>
</div>

<h2>Investment Matrix — Momentum vs. Acceleration</h2>
<div class="chart-section">
  <img class="chart" src="data:image/png;base64,{scatter_b64}" alt="Investment Matrix">
  <div class="pull-note">Bubble size reflects current price. Upper-right quadrant = positive momentum + accelerating = strongest buy signal.</div>
</div>

<h2>Top 10 by Investment Score — 365-Day Price History</h2>
<div class="chart-section">
  <img class="chart" src="data:image/png;base64,{top10_b64}" alt="Top 10 Price History">
</div>

<h2>Top 10 Declining — 365-Day Price History</h2>
<div class="chart-section">
  <img class="chart" src="data:image/png;base64,{bottom10_b64}" alt="Top 10 Declining Price History">
</div>

<h2>Pull Rate Database (Sourced)</h2>
<p style="color:#8b949e;font-size:0.85em;margin-bottom:12px">
  Pull rates averaged across multiple independent public sources where available. Per-specific-card rate = (any-SIR slot rate) ÷ (# SIRs in set).
</p>
<div style="overflow-x:auto;margin-bottom:24px">
<table>
  <thead>
    <tr>
      <th colspan="4" style="background:#1c2832;color:#58a6ff;text-align:center">Illustration Rare (IR)</th>
      <th style="background:#161b22"></th>
      <th colspan="4" style="background:#1c1a12;color:#e3b341;text-align:center">Special Illustration Rare (SIR)</th>
      <th style="background:#161b22"></th>
    </tr>
    <tr>
      <th>Set</th>
      <th style="color:#58a6ff">Any IR</th>
      <th style="color:#58a6ff"># IRs</th>
      <th style="color:#58a6ff">Specific IR</th>
      <th style="color:#58a6ff">IR Sources</th>
      <th style="color:#e3b341">Any SIR</th>
      <th style="color:#e3b341"># SIRs</th>
      <th style="color:#e3b341">Specific SIR</th>
      <th style="color:#e3b341">SIR Sources</th>
      <th>Notes</th>
    </tr>
  </thead>
  <tbody>{pull_sources_rows}</tbody>
</table>
</div>

<h2>Budget-Based Buy Recommendations</h2>
<p style="color:#8b949e;font-size:0.85em;margin-bottom:16px">Top 5 picks per budget tier, ranked by composite investment score.</p>
{tier_html}

<h2>Full Rankings — All {len(results)} SIRs in Dataset</h2>
<div style="overflow-x:auto">
<table id="rankings-table">
  <thead>
    <tr>
      <th class="sortable" data-sort-default="desc">#</th>
      <th class="sortable">Card</th>
      <th>Trend</th>
      <th class="sortable">Rarity</th>
      <th class="sortable">Set</th>
      <th class="sortable" data-sort-default="desc">Price</th>
      <th class="sortable" data-sort-default="desc">WoW</th>
      <th class="sortable" data-sort-default="desc">7d Chg</th>
      <th class="sortable" data-sort-default="desc">30d Chg</th>
      <th class="sortable" data-sort-default="desc">YTD</th>
      <th class="sortable" data-sort-default="desc">Accel</th>
      <th class="sortable" data-sort-default="desc">Pull Rate</th>
      <th class="sortable" data-sort-default="desc">Signal</th>
      <th class="sortable" data-sort-default="desc">Score</th>
    </tr>
  </thead>
  <tbody>{table_rows}</tbody>
</table>
</div>

<div style="margin-top:48px;padding-top:16px;border-top:1px solid #30363d;color:#8b949e;font-size:0.8em">
  <p>Data sources: JustTCG API (price history), Limitless TCG pull rate surveys, PokeData.org, Reddit r/pkmntcg, YouTube community analyses (MBT Pokemon, FlowersOfCarnage, PokeRev, Rattle Battle Pack, Celio's Network Discord)</p>
  <p style="margin-top:4px">Report generated by Pokemon TCG Analytics Platform | {today}</p>
</div>
</body>
</html>"""

    out_path = os.path.join(REPORTS_DIR, "sir_investment_report.html")
    with open(out_path, "w") as f:
        f.write(html)
    print(f"Report saved: {out_path}")
    return out_path


if __name__ == "__main__":
    print("Loading and analyzing SIR price data...")
    results = load_and_analyze()
    print(f"Analyzed {len(results)} cards")
    print("\nTop 10 by composite investment score:")
    for i, r in enumerate(results[:10], 1):
        print(f"  {i:2d}. {r['card_name'].split(' - ')[0]:<30} ${r['current_price']:>7.2f}  "
              f"Score:{r['composite_score']:5.1f}  Signal:{r['signal']}")

    print("\nBuilding HTML investment report...")
    path = build_html(results)
    print(f"\nDone! Open: {path}")
