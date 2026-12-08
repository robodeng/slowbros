#!/usr/bin/env bash
# Daily Pokemon TCG data pipeline — cloud version (GitHub Actions, .github/workflows/daily-data.yml).
# Same jobs and order as the old Mac script (ops/pokemon_daily_refresh.sh), run from a repo checkout
# with the data branch restored on top (ops/ci_data.sh restore).
#
# Keys come only from the environment (JUSTTCG_API_KEY, PRICECHARTING_API_KEY), which the workflow
# fills from encrypted repo secrets for this one step. Never echo them; never use `set -x` here.
#
# Pipeline day = the UTC date, which is also JustTCG's quota day (resets 00:00 UTC). Jobs that succeed
# are recorded in ops/state/jobs_ok.txt (saved on the data branch), so the workflow's retry pass the
# same UTC day re-runs only what failed and never re-spends quota on finished jobs.

set -uo pipefail   # deliberately NOT -e: one failing job must not skip the rest

BASE="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
DATE=$(date -u +%Y-%m-%d)
STATE_DIR="$BASE/ops/state"
OK_FILE="$STATE_DIR/jobs_ok.txt"
mkdir -p "$STATE_DIR"
# Keep only today's entries.
[ -f "$OK_FILE" ] && { grep "^$DATE " "$OK_FILE" > "$OK_FILE.tmp" || true; mv "$OK_FILE.tmp" "$OK_FILE"; }
touch "$OK_FILE"

if [ -z "${JUSTTCG_API_KEY:-}" ] || [ -z "${PRICECHARTING_API_KEY:-}" ]; then
  echo "Missing JUSTTCG_API_KEY or PRICECHARTING_API_KEY (repo secrets) — aborting."
  exit 1
fi

echo "Pokemon TCG data pipeline — $DATE $(date -u +%H:%M:%S) UTC"

FAILED=()
RAN=0

job_done () { grep -q "^$DATE $1\$" "$OK_FILE"; }

run_job () {
  local label="$1" dir="$2" script="$3"
  local n; n=$(echo "$label" | cut -d. -f1)
  echo ""
  echo "::group::$label"
  if job_done "$n"; then
    echo "[SKIP] already succeeded today"; echo "::endgroup::"; return
  fi
  if ! cd "$BASE/$dir"; then
    echo "[FAIL] $label — cannot cd to $dir"; FAILED+=("$label"); echo "::endgroup::"; return
  fi
  # One retry only: a failure after a job has fetched re-spends its JustTCG requests on every
  # attempt (2026-11-28: three retries of job 6 burned the whole daily quota).
  local attempt
  for attempt in 1 2; do
    if "$PYTHON" "$script"; then
      echo "[OK] $label  $(date -u +%H:%M:%S)"
      echo "$DATE $n" >> "$OK_FILE"
      RAN=$((RAN+1))
      echo "::endgroup::"
      return
    fi
    [ "$attempt" -eq 1 ] && { echo "[RETRY] $label failed, waiting 60s..."; sleep 60; }
  done
  echo "[FAIL] $label"
  echo "::error::$label failed"
  FAILED+=("$label")
  echo "::endgroup::"
}

# JustTCG probe (1 request): detects a spent daily quota before any job spends more.
PROBE=$(curl -s --max-time 20 -H "x-api-key: $JUSTTCG_API_KEY" "https://api.justtcg.com/v1/sets?game=pokemon&limit=1" || true)
QUOTA_SPENT=0
if echo "$PROBE" | grep -q "LIMIT_EXCEEDED"; then
  echo "JustTCG request limit reached — JustTCG jobs skipped; builds still run."
  QUOTA_SPENT=1
fi

T="pokemon tcg analytics"; S="pokemon sealed analytics"; W="pokemon swsh sealed analytics"

# PriceCharting (own key, own limits) runs regardless of the JustTCG quota.
run_job "12. PriceCharting graded prices"        "$T/psa" "scripts/fetch_pricecharting_daily.py"
run_job "13. PSA pop + gem rate (rolling batch)" "$T/psa" "scripts/fetch_psa_pop.py"
run_job "14. PSA summary + grading EV (no API)"  "$T/psa" "scripts/build_psa_summary.py"

if [ "$QUOTA_SPENT" -eq 0 ]; then
  run_job "1. SIR/IR card history (SV + ME)"          "$T" "scripts/fetch_sir_incremental.py"
  run_job "17. Backfill late-added card history"      "$T" "scripts/backfill_card_history.py"
  run_job "2. Card TCGplayer ID metadata"             "$T" "scripts/fetch_card_metadata.py"
  run_job "3. Sealed history (SV + ME)"               "$S" "scripts/fetch_sealed_incremental.py"
  run_job "4. Set total value history"                "$T" "scripts/fetch_set_value_daily.py"
  run_job "5. SWSH sealed history"                    "$W" "scripts/fetch_sealed_swsh.py"
  run_job "6. SWSH chase-card history"                "$W" "scripts/fetch_swsh_chase_cards.py"
  run_job "19. Vintage era history (quota-guarded)"   "$T" "scripts/vintage/fetch_vintage.py"
fi

# New fetched data this run: rebuild downstream even if the builds already ran today.
if [ "$RAN" -gt 0 ]; then
  grep -vE "^$DATE (15|18|9|7|20|8|10|11)\$" "$OK_FILE" > "$OK_FILE.tmp" || true
  mv "$OK_FILE.tmp" "$OK_FILE"
fi

run_job "15. Era price indexes (no API)"            "$T" "scripts/build_era_index.py"
run_job "18. Card signals (no API)"                 "$T" "scripts/build_card_signals.py"
run_job "9. Build retention-curves data"            "$T" "scripts/build_retention_data.py"
run_job "7. Build chase-cards data (SV/ME/SWSH)"    "$T" "scripts/build_chase_cards_data.py"
run_job "20. Card art sprites"                      "$T" "scripts/build_card_art.py"
run_job "8. Build chase-cards artifact HTML"        "$T" "scripts/build_chase_cards_page.py"
run_job "10. Build retention-curves artifact HTML"  "$T" "scripts/build_retention_page.py"
run_job "11. Pull-rate board (no API)"              "$T" "scripts/build_pull_rate_table.py"

cd "$BASE"

# Built dashboard for the claude.ai Scheduled-tab routine, which publishes it to the shared link.
# art_manifest.txt = md5 of the sheet md5s (same text as the Mac's `md5 -q | md5 -q`), so the
# routine re-uploads the sprite sheets only when they change.
ART="$BASE/$T/artifacts"
if [ -f "$ART/chase_cards.html" ]; then
  mkdir -p publish/art
  cp "$ART/chase_cards.html" publish/chase_cards.html
  rsync -a --delete "$ART/art/" publish/art/
  (cd publish/art && md5sum sheet_*.webp | cut -d' ' -f1 | md5sum | cut -d' ' -f1) > publish/art_manifest.txt
fi

if [ "$QUOTA_SPENT" -eq 1 ]; then STATUS="waiting for JustTCG quota reset"
elif [ ${#FAILED[@]} -eq 0 ]; then STATUS="all jobs OK"
else STATUS="failed: ${FAILED[*]}"; fi
printf 'date=%s\ntime=%s\nstatus=%s\nrunner=github-actions\n' "$DATE" "$(date -u +%H:%M:%S)Z" "$STATUS" > ops/last_run.txt
echo ""
echo "Status: $STATUS"

[ ${#FAILED[@]} -eq 0 ] && [ "$QUOTA_SPENT" -eq 0 ]
