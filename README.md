# slowbros

Daily Pokemon TCG price-tracking pipeline across three eras:

- `pokemon-tcg-analytics/` — Scarlet & Violet + Mega Evolution SIR/IR chase cards, set values, pull rates, retention curves, and the published dashboards' build scripts.
- `pokemon-sealed-analytics/` — SV/ME sealed product (ETB, booster boxes, special collections) price history.
- `pokemon-swsh-sealed-analytics/` — Sword & Shield era (closed, 2020-02-07 through 2023-01-20) chase cards and sealed products.

Each subdirectory mirrors its source project's internal `scripts/`/`data/`/(`artifacts/`) layout so the fetch/build scripts' relative paths work unchanged whether run locally or by the cloud routine that clones this repo daily.

## Running locally

Each script expects `JUSTTCG_API_KEY` in the environment — copy `.env.example` to `.env` (per subdirectory, or at the repo root) and fill in a real key; `python-dotenv` loads it automatically when a script runs with its project directory as the working directory.

## Pipeline shape

All fetchers are incremental and append-only — they track what's already been fetched (via `fetch_log.json` / row-level dedup / `auto_discovered_sets.json`) and only pull new data, never re-pulling the full dataset. This is what keeps a daily cloud run cheap and fast.
