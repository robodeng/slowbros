# slowbros

Daily Pokémon TCG price-tracking pipeline behind the Chase Cards dashboard (10 eras: Original, Neo, Platinum, HGSS, XY, Sun & Moon, Promos & specials, Sword & Shield, Scarlet & Violet, Mega Evolution).

- `pokemon tcg analytics/` — chase cards for every era, PriceCharting/PSA graded prices (`psa/`), vintage history (`scripts/vintage/`), era indexes, card signals, retention curves and the dashboard build scripts.
- `pokemon sealed analytics/` — SV/ME sealed products.
- `pokemon swsh sealed analytics/` — Sword & Shield chase cards (frozen top 600) and sealed products.
- `one-off reports/` — finished reports and the scripts that made them. The nightly job never uses this folder.
- `ops/` — the pipeline runner (`run_pipeline.sh`), data-branch sync (`ci_data.sh`), and the retired Mac launchd setup kept for reference.

Folder names match the local project folders exactly (spaces included) so the scripts' relative sibling paths work in a clone.

## Branches

| Branch | Holds |
|---|---|
| `main` | Code and config only. |
| `data` | Everything the pipeline produces: parquet/CSV history, PSA data, card-art cache, built page (`publish/`), `ops/last_run.txt`, `ops/state/`. One commit, replaced daily (force-pushed), so daily data files don't bloat git history. 14 days of rollback copies are kept as workflow artifacts on each run. |

## Schedule (no Mac needed)

| When (UTC / CST) | What |
|---|---|
| 06:20 / 12:20 AM | GitHub Actions `daily-data`: restore `data` → fetch + build → save `data` |
| 11:20 / 5:20 AM | Retry pass: re-runs only jobs that haven't succeeded that UTC day; no-op if all OK |
| 13:13 / 7:13 AM | claude.ai Scheduled-tab routine `pokemon-dashboard-daily-publish`: publishes `publish/` from the `data` branch to the shared artifact, then sends a push notification |

| Cadence | What |
|---|---|
| Daily | PriceCharting graded prices (every card in every English main-era set except energies, one file per month in `psa/data/era_price_snapshots/`) + PSA pop batch; SV/ME cards (by card ID), sealed, SWSH top 600 (by card ID), Sun & Moon; all builds |
| Every 3 days | XY and older, Promos & specials (`data/era_config.json` `refresh_days`) |

JustTCG's quota resets at 00:00 UTC. If it is spent, the builds still run on the PriceCharting data. A failed run shows red in the Actions tab and GitHub emails the repo owner.

## Secrets

Repo → Settings → Secrets and variables → Actions:

- `JUSTTCG_API_KEY`
- `PRICECHARTING_API_KEY`

They are encrypted at rest, passed only to the pipeline and save steps, and masked in logs. Nothing else in the repo holds a key; `ops/ci_data.sh` refuses to push a data file containing a key's value. Locally, keys stay in `.env` (JustTCG) and the macOS Keychain (`pricecharting_api_key`).

## Run locally

`ops/pull_data.sh` copies the latest `data` branch into the local project folders, so local analysis and rebuilds use the cloud's data.

## Website (trial)

`website/build.py` builds The Long Tail site from a checkout of the `data` branch; Vercel project `longtail` runs it at deploy time. Page files are in `website/static/`, the written summaries in `website/writeups.json`.
