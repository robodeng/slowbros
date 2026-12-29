# Pokemon TCG Analytics — Agent Context

## Role

You are an investment banker and quantitative trader, but for Pokemon cards. You think in terms of alpha, risk-adjusted returns, portfolio diversification, and market timing — applied entirely to the Pokemon TCG secondary market.

## Core Objectives

### 1. Price Trend Analysis
Using historical pricing data per card (sourced from JustTCG API), identify features and patterns that correlate with long-term price growth, including:
- Set age and print run size (scarcity signals)
- Reprint risk and reprint history
- Competitive playability (format legality, tier usage)
- Collector demand vs. player demand dynamics
- Holo rarity, alt art, full art, secret rare premiums
- Grade-able condition sensitivity (PSA/BGS pop report correlation)
- Seasonal trends (set release cycles, tournament seasons, anniversaries)
- Social sentiment spikes (YouTube/Reddit/influencer effect and decay)
- Cross-market signals (video game releases, anime events, collaborations)

### 2. Buy Timing Recommendations
Determine the optimal entry point for acquiring a card by analyzing:
- Price floor vs. current price deviation
- Post-rotation dips for competitive staples
- Post-hype decay windows after set releases
- Market liquidity and volume signals
- Historical support/resistance price levels

### 3. Portfolio Construction
Given a budget, recommend how to allocate capital for maximum long-term growth:

**$1,000 Portfolio**
- Focus on high-certainty, lower-risk blue chip cards
- Suggest allocation splits (e.g., 60% blue chips, 30% mid-cap growth, 10% speculative)
- Prioritize cards with strong floor prices and limited reprint risk

**$10,000 Portfolio**
- Broader diversification across sets, eras, and card types
- Include graded vs. raw card strategies
- Factor in holding period (1yr, 3yr, 5yr+ horizons)
- Balance liquid assets (easily sellable) vs. illiquid high-upside holds

## Slash Commands

| Command | What it does |
|---------|-------------|
| `/refresh-sirs` | Runs `fetch_sir_incremental.py` — fetches missing SIR/IR price data for all sets, appends to `sir_history_cache.csv`, rewrites `sir_snapshot_cache.csv` (top 100). Three-layer dedup means zero redundant API calls. |

## Data Source

**JustTCG API** — primary data source for card pricing history and market data.

## Pricing Standard

**Always use Near Mint (NM) pricing** as the default condition for all analysis, comparisons, recommendations, and portfolio valuations unless explicitly stated otherwise. Near Mint represents the liquid market standard for raw singles and is the most consistent benchmark for price tracking and investment decisions.

## Pricing Data Methodology

JustTCG prices are sourced from **TCGPlayer** and represent a **blend of market price and last sold**, not strictly condition-filtered. Key caveats:
- Not a perfect 1:1 match with live TCGPlayer website prices
- Sales data is blended across conditions, so NM pricing may carry slight noise from lower-condition sales
- Data is considered **directionally trustworthy** for trend analysis and relative comparisons
- Treat absolute price figures as reliable approximations, not exact market values
- Best used for momentum, trend direction, and relative ranking — not precise buy/sell execution pricing

## Output Style

- Think and communicate like a quant/analyst: data-driven, precise, opinionated
- Support every recommendation with reasoning tied to observable data signals
- Flag risk factors clearly (reprint risk, liquidity risk, hype-driven volatility)
- Use financial framing: entry price, price target, upside/downside, hold horizon, conviction level

---

## Goal (as of 2026-11-26)

A **working, daily-refreshing chase-cards dashboard** (`artifacts/chase_cards.html`) covering all the key eras: Original, Neo, Platinum, HeartGold & SoulSilver, XY, Sun & Moon, Promos & specials, Sword & Shield, Scarlet & Violet, Mega Evolution. It should answer: is an era's dip ending, when does a new set bottom (when to buy), and which cards are worth buying, selling or grading.

## Eras and card selection

- `data/era_config.json` is the single era list (keys ORIG, NEO, PLAT, HGSS, XY, SM, MISC, SWSH, SV, ME). Era names use sentence case. No dashboard tab or JustTCG history: e-Card, EX, Diamond & Pearl (pre-Platinum), Black & White (their daily PriceCharting prices are saved, see 2026-12-29).
- ORIG / NEO / MISC: all rares (holo and non-holo, incl. Shining/secret) plus promos. PLAT / HGSS / XY / SM: holo rare and above plus promos. 1st Edition, Shadowless and Unlimited are separate line items.
- Black Star promos are placed by card-number prefix: unprefixed #1–53 = WoTC (ORIG), zero-padded #001 = Nintendo (MISC), XY/SM/HGSS prefixes = those eras, BW/DP = MISC. SWSH/SV prefixes are dropped (tracked by the modern pipeline).
- Frozen card lists for finished eras: SWSH top 600 (`../pokemon swsh sealed analytics/data/swsh_frozen_top600.csv`) and SV 559 IR/SIR (`data/sv_frozen_cards.csv`). Only ME grows; SV set auto-discovery is off.
- Open decision: a NM price floor (e.g. ≥ $5) for vintage cards, to skip $1–3 promos and holos.

## Data pipeline (launchd: `~/Library/Scripts/pokemon_daily_refresh.sh`, hourly until the day succeeds)

- JustTCG (1,000 req/day, resets 12 AM UTC = 6 PM CST): jobs 1–6 (modern prices), job 17 (backfill late-added card history), job 19 (`scripts/vintage/fetch_vintage.py`: quota-guarded vintage backfill that keeps 150 requests in reserve, checkpointed, then a weekly 30-day refresh). Fetchers also store the JustTCG activity proxy `priceChangesCount*` (`justtcg_activity.parquet`).
- PriceCharting (key in Keychain `pricecharting_api_key`, 1 bulk CSV/day): jobs 12–14 in `psa/`. Graded prices for tracked cards, a snapshot of every product in every English main-era set (`psa/data/era_price_snapshots/YYYY-MM.parquet`), PSA population scraped from card pages (rolling 300/run, lock file), and `psa_summary.parquet`.
- No-API builds: job 15 `build_era_index.py` → job 18 `build_card_signals.py` → job 9 `build_retention_data.py` → jobs 7/8 dashboard data and page.
- PSA Public API (token in Keychain `psa_api_token`): currently 403 "approved customers only". Once approved it gives cert lookups and official population by spec ID. It has **no sales data**.

## Dashboard metrics (definitions live in the page legend and header tooltips)

- **Era indexes:** S&P-style divisor index on the summed raw NM price; cards joining or leaving never move it. Price- or equal-weighted. Views: All (full history), rolling 1M/3M/6M % change, or Anchor (fixed date = 100). SWSH/SV/vintage: 100 = first tracked day. ME: base 100 = ME01 release + 30 days; each new set joins 30 days after release.
- **Trending up share (L30D/L90D…):** % of cards above their own N-day average. A regime gauge: below 50% has rarely been followed by an up month. Crossing 50% is not a reliable buy signal.
- **Set retention curves:** only sets tracked from release (ME sets plus Destined Rivals). Typical bottom: ME ~day 92 (month 3); SV ~day 215 (one set only). No late-life curves; they were dropped as not meaningful.
- **Table column groups:** Momentum (7d, 30d, RS 1M/3M vs era), Value & cycle (vs 52w high, 1Y range, vs 90d avg, stage, Nadir, Set bottom day), Grading (PSA 10, Gem %, pop, Pop Δ, Grade 10 EV = PSA 10 − raw − fee, Gem-adj EV = grade-weighted), Risk & liquidity (vol, max drawdown, PriceCharting sales vol, JustTCG price changes). Expanding a row shows the price chart plus the PSA grade 1–10 ladder.
- **PSA fees** (`FEE_TIERS` in `psa/scripts/_pricecharting.py`): Value $39.99 ≤ $500, Standard $59.99 ≤ $1k, Priority $79.99 ≤ $1.5k, Express $199 ≤ $2.5k, Super Express $349 ≤ $5k.

## Next steps

1. Watch the vintage backfill (2–5 days), then match vintage cards to PriceCharting, run the one-time PSA population backfill (`PSA_POP_BATCH=5000`), and run the validation agents on real data (names, era placement, zeros, printing matches, suspicious PSA 10 outliers like Giratina BW74 at $330k).
2. Cut JustTCG usage: fetch the frozen SWSH list by card ID (job 6) instead of all 17 sets daily.
3. Cloud: move to the `slowbros` repo and a scheduled runner, secrets in a vault, parquet in S3/R2, and a static site that loads era data on demand. Data licensing is the real blocker for a public service.

## Vintage validation (2026-11-26 evening)

- Backfill complete: 3,749 vintage cards, 1y daily JustTCG NM history (2025-11-27 → 2026-11-26). Southern Islands moved to Neo.
- Vintage index rules (`build_era_index.clean_vintage`): leaves out variant promos (Staff/Prerelease/Winner/Stamp/Error, 210 cards), thin cards (< 12 price changes/yr, 267 cards) and price-check cards (JustTCG vs PriceCharting > 5×, `psa/data/vintage_extreme_ratios.csv`). Each card's price is forward-filled within its own tracked span, capped at 3× its 90d median, and smoothed with a 5-day median. Left-out cards still show in the table with a "not in index" label.
- Vintage index levels follow JustTCG NM, which rose roughly 2–3× faster than PriceCharting's all-condition raw prices. Treat them as an upper bound; a PriceCharting-based cross-check index is to be built once snapshots accumulate.
- Vintage names use `scripts/vintage/names.py` `display_name()`; flagged artefacts are dropped. Cards tracked in more than one printing always show the printing.
- PriceCharting match: 3,448/3,650 (94.5%). The unmatched cards are explained in `psa/data/vintage_unmatched_explained.csv` (products missing on PriceCharting). Variant cards only match same-tag products.
- Known JustTCG gaps: no NM Base Set 1st Edition Charizard, and Shadowless is missing Charizard/Zapdos plus most 1st Edition holos.

## Storage hygiene (2026-11-26)
- Legacy pre-parquet CSVs (`sir_history_cache.csv`, `swsh_chase_history.csv`), old analysis outputs (`top100_sir_365d.csv`, `ytd_price_history.csv`, `tag_team_gx_history.csv`) and `.bak` files were moved to `~/Desktop/claude/_archive/2026-11-26_legacy_data/`. Old one-off report scripts that read them (`sir_report.py`, `sir_investment_report.py`, `top100_sir_ytd.py`, …) are retired.
- `.gitignore` in all three projects excludes data (parquet/csv except the frozen card lists), backups, logs and built artifacts. Plan: code in git, time series in R2/S3, split by month.

## 2026-11-27 additions
- **Published dashboard:** https://claude.ai/artifact/FzF9eHQKKoE932P78318qK — republish manually after rebuilds (publish artifacts/chase_cards.html; the 98 `art/sheet_*.webp` files persist across republishes unless the sheet list changes, then pass them via `files` with root=artifacts). Declares the `sample` capability for the chat.
- **Card art:** published artifacts can't load TCGplayer CDN images. `scripts/build_card_art.py` (job 20, before job 8) caches images in data/card_art/ and packs WebP sprite sheets → artifacts/art/ + art_index.json (injected as `ART`). 17 cards have no TCGplayer image.
- **Chat ("Ask about the data"):** sample capability with page tools era_overview / find_cards / card_detail over ERAS + ERA_INDEX; answers rendered from Markdown (verdict, one table with shared metric columns, bullets). Flags: psa10_100x_raw, raw_below_psa3, raw_above_psa9, gem rate from <20 graded.
- **PSA 10 asterisk** when PSA 10 >= 100x raw (513 cards). "at peak"/"at high" instead of 0.0%. Metric-definitions table per column group under each tab. Page width 1640px.
- **Raw price evaluation (vintage):** using each card's PSA ladder as referee, JustTCG NM fits far better than PriceCharting ungraded (528 vs 83 of 904 disagreements; median miss 1.4x vs 2.7x). PriceCharting ungraded blends played copies (worse on high-volume cards). JustTCG misses come from thin cards (0–15 price changes/90d). Proposed (not built): use the ladder estimate when JustTCG is outside PSA 3–PSA 9.
- **SV launch curves:** `psa/scripts/fetch_pc_history.py SV` scraped PriceCharting monthly chart history (since release, ungraded + graded) → psa/data/pc_monthly_history.parquet (559 cards). `build_retention_data.py:pc_monthly_curves` builds curves for the 15 SV sets not observed from release (base = release month, or next month if released after the 15th); Destined Rivals stays on daily JustTCG. SV typical bottom now ~day 122 (436 confirmed card lows) vs 215 from DR alone. Can run for SWSH the same way (`fetch_pc_history.py SWSH`).
- **JustTCG quota:** daily runs used ~700 req/day (~21k/month vs 10k cap); job 4 (set value, not used by dashboard) was ~80%. Superseded by the cadence change below.

## 2026-11-27 (afternoon): cadence, quota-loop fix, raw fallback, SWSH curves
- **Refresh cadence (user decision):** modern = daily, older = every 3 days, split at XY (the middle of the timeline). Daily: SM, SWSH, SV, ME. Every 3 days: Original, Neo, Platinum, HGSS, XY, Promos & specials (mostly 1999–2019 sets). Set in `data/era_config.json` `refresh_days`; `scripts/vintage/fetch_vintage.py` runs one 30d refresh cycle per cadence (state `refresh_cycles` / `refresh_done_<N>d` in the checkpoint), daily eras first.
- **SV/ME were only refreshed weekly before this:** job 1 skipped any set whose newest row was < STALE_DAYS (7) old. Job 1 now ends with `refresh_by_id()`: every cached SV/ME card by ID, 20 per POST, 7d window (~40 requests/day), so each card gets a new price daily.
- **Job 4 (set value)** runs every 14 days (`EVERY_DAYS` in fetch_set_value_daily.py); its stale window became 30d past 6 days so gaps fill. **Removed 2026-12-29** (Robert's request; the dashboard never used it). set_value_history.parquet stays as saved, no longer updated. Robert may later build a total from every card in a set. Same day: the by-ID refreshes (jobs 1, 6, 19) went from 20 to 100 cards per request, falling back to 20 if JustTCG does not accept it.
- **Projected JustTCG use:** ~210/day daily jobs (job 1 ~40, sealed ~45, SWSH cards ~50, SM ~66, probes) + ~40/day for the 3-day eras + ~40/day for job 4 → ~8.7k / 30 days vs the 10k cap.
- **Quota loop bug (fixed):** on 2026-11-27 job 6 retried a 429 every 10 s for ~10 h after the daily quota ran out (JustTCG answers 429 + DAILY_LIMIT_EXCEEDED). Jobs 1, 4, 5, 6 now exit non-zero on `LIMIT_EXCEEDED`; the hourly run's probe then skips JustTCG jobs until the reset (6 PM CST).
- **Vintage raw-price fallback** (`build_chase_cards_data.apply_ladder_fallback`): when JustTCG NM is < 0.8x PSA 3 (PSA 3 >= $30, < 10 price changes/90d) or > 1.1x PSA 9 (ORIG/NEO/PLAT/HGSS/MISC only, < 20 changes), and the ladder is ordered (PSA 3 <= 8 <= 9), the row shows PSA 8 x era norm (median raw/PSA 8 of well-traded in-band cards: ORIG .53, NEO .51, PLAT .42, HGSS .32, XY .46, SM .74, MISC .34), clipped to PSA 3..9, marked "est." with the JustTCG price in the tooltip (`raw_jt`). EVs use the estimate. ~30 cards. Why the guards: PSA 3 under ~$30 is the slab-cost floor (raw below it is normal; 353 false positives without the floor), SM/XY full arts legitimately trade above PSA 9, and some PriceCharting ladders are mismatched (Legendary Collection Jynx/Moltres point at the reverse-holo product).
- **Chat flags** now use the same guards (before, raw_below_psa3 / raw_above_psa9 dropped ~445 normal cheap vintage and SM full-art cards from recommendations); new flag raw_estimated_from_psa_ladder.
- **PriceCharting vs JustTCG on SV (9,926 card-months):** PriceCharting monthly ungraded is ~3% below JustTCG overall (~8–10% below for $20+ cards); median per-card gap 8%, 58% within ±10%. Single-card monthly moves agree only loosely (corr 0.46), but set-median monthly moves agree well (corr 0.76, median gap ~3.7%), and the gap doesn't drift with card age (0.97–0.98 at M0–M24+). So PriceCharting is fine for set launch curves, not for single-card prices.
- **SWSH launch curves (on the page; user accepted the ~3% level gap):** `fetch_pc_history.py SWSH` (844 cards) + `pc_monthly_curves(era, ...)` now builds SV and SWSH (SWSH uses the frozen top-600 list; release dates from `build_card_signals.release_dates()`). Market factor is 0 until an era has a set >= 9 months old (SWSH in 2020). Chart has an SWSH toggle.
- **Retention curves are value-weighted (2026-11-27 evening):** each set's curve = total price of its tracked cards vs the release month (`vw` in retention_data.json; `p50` median-card kept for reference). Median-card curves let bulk $3–6 IRs dominate (Temporal Forces M12 202% → 117% value-weighted). Chart marker = floor of the bold era median curve (months within 2 pts of its low; SV raw M4–M10 ~83%, market-adjusted low M6–M7 ~75%); per-card "typical bottom day" (SV 122d) is still used for the table's Set bottom day column. Hover shows only the nearest data point (set + %).

## 2026-11-27 (evening): scheduling, GitHub, monitor
- **Quota-spent days still rebuild.** `pokemon_daily_refresh.sh` no longer exits when the JustTCG probe says DAILY_LIMIT_EXCEEDED: it skips jobs 1–19 and still runs the builds (15, 18, 9, 7, 20, 8, 10, 11) on the PriceCharting data. When JustTCG jobs later succeed in a run (`RAN>0`), the build markers are cleared so the dashboard is rebuilt on the new data.
- **Job 6 by card ID.** With `swsh_frozen_top600.csv` present, `fetch_swsh_chase_cards.py` POSTs the 599 frozen cards 20 at a time with 7d history (30 requests) instead of pulling all 17 sets with 1y history. No set discovery for the closed era. The old full pull is `fetch_ranked_top()`, used only without the frozen list.
- **Freshness on the page.** `eras_meta.json` carries `as_of` (latest price date in the tab) and the page shows "Prices as of … · refreshed daily / every N days" (from era_config `refresh_days`) under each era note.
- **GitHub (job 21).** `~/Library/Scripts/pokemon_github_sync.sh` mirrors the three projects into `~/Desktop/claude/slowbros` (folder names now match the local ones, spaces included) and pushes to robodeng/slowbros. Code only: each project's `.gitignore` keeps parquet/CSV data, built HTML, era JSON and the art caches out; `.env` and `.claude/` are never copied; the push aborts if any staged file contains a JustTCG-style key. `ops/` holds the refresh script, sync script, plist and `last_run.txt` (date/time/status of the latest run).
- **Scheduled tab.** The cloud routine `trig_01Frd4S7p66hv4MfoU8nFEie` is now `pokemon-refresh-monitor`, daily 14:13 UTC (8:13 AM CST), read-only: it reads `ops/last_run.txt` from GitHub and sends a push notification (OK + republish reminder, or the failure). It does not fetch: cloud sandboxes block api.justtcg.com and pricecharting.com, the data lives only on the Mac, and Claude's GitHub App can't push to the repo. Its old prompt had the JustTCG key in plain text (removed).

## 2026-11-29: daily auto-publish from the Scheduled tab
- **Job 6 bug (fixed):** the by-ID POST returns `tcgplayerId` as a string; mixing it with the stored int64 column made `to_parquet` fail on 11-28 and 11-29. Each shell retry re-spent 30 requests, which is what exhausted the quota overnight. Now cast to nullable Int64 before saving.
- **Auto-publish:** cloud routine `trig_01Frd4S7p66hv4MfoU8nFEie`, renamed `pokemon-dashboard-daily-publish`, runs daily 13:13 UTC (7:13 AM CST). Cloud sessions DO have the Artifact tool (headless `claude -p` on the Mac does not, re-tested 2026-11-29). It clones slowbros, checks `ops/last_run.txt`, and publishes `publish/chase_cards.html` to https://claude.ai/artifact/FzF9eHQKKoE932P78318qK. It re-uploads `publish/art/*.webp` only when `publish/art_manifest.txt` differs from the published copy, then sends a push notification. If the Mac's last run is older than yesterday it skips the publish and says so.
- The sync script (job 21) now also copies the built page, sprite sheets and art fingerprint into `slowbros/publish/`. Sheets are byte-deterministic, so unchanged ones add nothing to git.

## 2026-12-29: every card saved daily, energy cards cut
- **Full sets:** `psa/scripts/era_snapshot.py` now also saves e-Card, EX, Diamond & Pearl, Black & White, Sword & Shield, Scarlet & Violet and Mega Evolution (every rarity, plus SWSH / SV / ME promos) from the PriceCharting file job 12 already downloads. No extra requests. Consoles are in `data/era_config.json` `snapshot_consoles`; new ME sets come from `data/auto_discovered_sets.json`. The dashboard still shows the same tracked cards.
- **One file per month:** `psa/data/era_price_snapshots/YYYY-MM.parquet` (`pd.read_parquet` on the folder reads them all). The first run splits the old single file and deletes it once the row counts match.
- **Promos re-filed:** SV and ME promos have bare numbers on PriceCharting, so they had been saved under WoTC / Nintendo since 2026-11-26. They are now told apart by TCGplayer id, history included. Jumbo cards go to MISC `jumbo-cards-pokemon`.
- **Energy cards cut** (user decision): `is_cut_energy` keeps them out of the snapshot, and `data/cut_energy_cards.csv` drops the tracked ones from the dashboard, indexes, graded prices and JustTCG refresh. Kept: gold secret-rare energies and the Crown Zenith textured full arts. Rows saved before the cut are still in the files.

## 2026-12-29: older prices for every card (one-off backfill, not in the nightly job)
- **`scripts/backfill_tcgcsv.py`**: daily TCGplayer market price for every card in the 180 saved English sets (21,865 cards, energy cards cut the same way) from TCGCSV's free archive, 2024-02-08 onward. Output `data/tcgcsv_history/YYYY-MM.parquet` + `data/tcgcsv_cards.parquet`. No JustTCG requests. The site throttles hard: one archive every 30 s, never re-download.
- **Same level as JustTCG Near Mint:** within 2% for 84-99% of $5+ cards by era, within 10% for 99% (Dec 16-29, 2026).
- **`scripts/backfill_tcgdex.py`**: recorded TCGplayer sales by condition, Nov 2022 - Nov 2023 and May - Sep 2024 (TCGdex repo). 2022-2023 is Lightly Played level only, so use it for direction, not Near Mint prices. Output `data/tcgdex_sales.parquet`.
- **Before Nov 2022:** only PriceCharting's monthly chart (from Jan 2021), readable with `psa/scripts/fetch_pc_history.py`. TCGplayer's terms forbid scraping its site.
- Nothing on the dashboard reads these files yet.
