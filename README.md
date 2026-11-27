# slowbros

Daily Pokémon TCG price-tracking pipeline behind the Chase Cards dashboard (10 eras: Original, Neo, Platinum, HGSS, XY, Sun & Moon, Promos & specials, Sword & Shield, Scarlet & Violet, Mega Evolution).

- `pokemon tcg analytics/` — chase cards for every era, PriceCharting/PSA graded prices (`psa/`), vintage history (`scripts/vintage/`), era indexes, card signals, retention curves and the dashboard build scripts.
- `pokemon sealed analytics/` — SV/ME sealed products.
- `pokemon swsh sealed analytics/` — Sword & Shield chase cards (frozen top 600) and sealed products.
- `ops/` — the launchd job and refresh script that run everything, plus the sync script that pushes this repo.

Folder names match the local project folders exactly (spaces included) so the scripts' relative sibling paths work in a clone.

## Schedule

Runs on the Mac via launchd (`ops/com.bobatious.pokemon-tcg-daily.plist`), which starts `ops/pokemon_daily_refresh.sh` hourly until the day's jobs succeed. JustTCG's quota resets at 6 PM CST (00:00 UTC).

| Cadence | What |
|---|---|
| Daily | PriceCharting graded prices + PSA pop batch; SV/ME cards (by card ID), sealed, SWSH top 600 (by card ID), Sun & Moon; all builds; GitHub sync |
| Every 3 days | XY and older, Promos & specials (`data/era_config.json` `refresh_days`) |
| Every 14 days | Set total value history (job 4) |

If the JustTCG quota is spent, the builds still run on the PriceCharting data and the JustTCG jobs retry after the reset.

## Not in the repo

`.env` (JustTCG key), API keys (macOS Keychain: `pricecharting_api_key`, `psa_api_token`), logs, the card-art image caches (rebuilt by `scripts/build_card_art.py`) and generated page HTML. Copy `.env.example` to `.env` in each project folder to run locally.
