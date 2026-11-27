#!/usr/bin/env bash
# Daily Pokemon TCG data refresh — all databases, in sequence.
# Invoked by launchd (com.bobatious.pokemon-tcg-daily) at 7:00 AM daily.
#
# WHY THIS LIVES IN ~/Library/Scripts AND NOT ~/Desktop/claude:
# macOS TCC protects ~/Desktop. A launchd-spawned /bin/bash cannot execute a
# script located there — it fails with "Operation not permitted" (exit 126)
# regardless of chmod. The previous version lived in ~/Desktop/claude and had
# been failing silently every day since early September. Scripts in
# ~/Library/Scripts are outside the TCC-protected paths and run fine, and can
# still read/write the project data under ~/Desktop/claude.
#
# Log: ~/Desktop/claude/logs/data_jobs_YYYY-MM-DD.log

set -uo pipefail   # deliberately NOT -e: one failing job must not skip the rest

PYTHON="/Users/bobatious/anaconda3/bin/python3"
BASE="$HOME/Desktop/claude"
LOG_DIR="$BASE/logs"
DATE=$(date +%Y-%m-%d)
LOG="$LOG_DIR/data_jobs_$DATE.log"
SENTINEL="$LOG_DIR/.last_success_$DATE"

mkdir -p "$LOG_DIR"

# ── Idempotency guard ────────────────────────────────────────────────────────
# This script is now invoked hourly (see the plist's StartInterval) rather than
# once at a fixed time, so it can catch up after the Mac was asleep/offline
# past 7am without waiting a full day. If today's run already fully succeeded,
# skip — no point re-hitting the API every hour once the job is done.
if [ -f "$SENTINEL" ]; then
  exit 0
fi

exec > >(tee -a "$LOG") 2>&1

echo "============================================================"
echo "Pokemon TCG data refresh — $DATE $(date +%H:%M:%S)"
echo "============================================================"

# ── Wait for network ──────────────────────────────────────────────────────────
# Root cause of the Oct 25-27 failures: launchd fired right after the Mac woke
# from sleep, before DNS/Wi-Fi had actually come up ("nodename nor servname
# provided" = DNS resolution failed, not an API problem). Give it up to 2
# minutes to come online before trying anything.
NETWORK_UP=0
PROBE=""
# The probe must send the API key, otherwise JustTCG answers MISSING_API_KEY and a
# spent daily quota is never detected. Costs 1 request per hourly attempt until success.
API_KEY=$(grep -E '^JUSTTCG_API_KEY=' "$BASE/pokemon tcg analytics/.env" 2>/dev/null | cut -d= -f2-)
for i in $(seq 1 24); do
  if PROBE=$(curl -s --max-time 4 -H "x-api-key: $API_KEY" "https://api.justtcg.com/v1/sets?game=pokemon&limit=1" 2>/dev/null); then
    NETWORK_UP=1
    break
  fi
  sleep 5
done
if [ "$NETWORK_UP" -eq 0 ]; then
  echo "Network/API unreachable after 2 minutes of waiting — will retry next hour."
  exit 0
fi
echo "Network check OK — proceeding."
echo ""

FAILED=()
RAN=0          # jobs that actually ran and succeeded in this invocation (not skipped)

run_job () {
  local label="$1" dir="$2" script="$3"
  # Per-job marker: if this job already succeeded today, don't re-run it (and re-spend
  # API quota) just because a different job failed. Added 2026-10-28.
  local marker="$LOG_DIR/.ok_${DATE}_$(echo "$label" | cut -d. -f1)"
  echo ""
  echo "--- $label ---"
  if [ -f "$marker" ]; then
    echo "[SKIP] already succeeded today"
    return
  fi
  if ! cd "$dir" 2>/dev/null; then
    echo "[FAIL] $label — cannot cd to $dir"
    FAILED+=("$label")
    return
  fi
  # Retry with growing backoff — this network has intermittent DNS failures
  # that a single 20s retry wasn't enough to ride out (observed: two failures
  # 20s apart on 2026-10-27 while the Mac was otherwise online and an
  # interactive shell resolved the same host instantly). Three attempts total,
  # waiting longer each time, gives a transient blip real room to clear.
  local backoffs=(20 60 120)
  local attempt=1
  local last_exit=0
  while true; do
    $PYTHON "$script"
    last_exit=$?
    if [ "$last_exit" -eq 0 ]; then
      echo "[OK] $label  $(date +%H:%M:%S)"
      touch "$marker"
      RAN=$((RAN+1))
      return
    fi
    if [ "$attempt" -le "${#backoffs[@]}" ]; then
      local wait="${backoffs[$((attempt-1))]}"
      echo "[RETRY $attempt/${#backoffs[@]}] $label failed (exit $last_exit), waiting ${wait}s..."
      sleep "$wait"
      attempt=$((attempt+1))
    else
      break
    fi
  done
  echo "[FAIL] $label (exit $last_exit, after ${#backoffs[@]} retries)"
  FAILED+=("$label")
}

# PriceCharting jobs run BEFORE the JustTCG quota check: they use their own key (Keychain)
# and must not be skipped on days the JustTCG quota is spent. 1 bulk CSV request/day for
# graded prices, then a rolling 300-card batch of PSA pop pages (~12 min, full cycle ~5 days),
# then the per-card summary (gem rate, grading EV) that job 7 merges into the dashboard.
run_job "12. PriceCharting graded prices"        "$BASE/pokemon tcg analytics/psa"  "scripts/fetch_pricecharting_daily.py"
run_job "13. PSA pop + gem rate (rolling batch)" "$BASE/pokemon tcg analytics/psa"  "scripts/fetch_psa_pop.py"
run_job "14. PSA summary + grading EV (no API)"  "$BASE/pokemon tcg analytics/psa"  "scripts/build_psa_summary.py"

# Daily quota exhausted: nothing can succeed until the limit resets, so don't burn
# the hourly retries re-running jobs (added 2026-10-28 after a quota-exhaustion loop).
# The build jobs below still run (once) so the dashboard picks up the PriceCharting data;
# no sentinel is written, so the hourly retry runs the JustTCG jobs after the reset.
QUOTA_SPENT=0
if echo "$PROBE" | grep -q "DAILY_LIMIT_EXCEEDED"; then
  echo "JustTCG daily request limit reached — skipping JustTCG jobs until the limit resets (6 PM CST)."
  QUOTA_SPENT=1
fi
RAN=0

if [ "$QUOTA_SPENT" -eq 0 ]; then
# Cadence (2026-11-27, to fit JustTCG's 10k/month cap): SM, SWSH, SV, ME refresh daily; XY and
# older plus Promos & specials every 3 days (job 19, era_config.json "refresh_days"); job 4
# every 14 days. Job 1 refreshes cached SV/ME sets by card ID (~40 requests) every day.
run_job "1. SIR/IR card history (SV + ME)"  "$BASE/pokemon tcg analytics"         "scripts/fetch_sir_incremental.py"
# Fills early history for cards added to tracking late (by-ID, 1y window). Makes no
# requests once nothing has a gap. Added 2026-11-26 for White Flare / Black Bolt.
run_job "17. Backfill late-added card history"   "$BASE/pokemon tcg analytics"      "scripts/backfill_card_history.py"
run_job "2. Card TCGplayer ID metadata"     "$BASE/pokemon tcg analytics"         "scripts/fetch_card_metadata.py"
run_job "3. Sealed history (SV + ME)"       "$BASE/pokemon sealed analytics"      "scripts/fetch_sealed_incremental.py"
run_job "4. Set total value history"        "$BASE/pokemon tcg analytics"         "scripts/fetch_set_value_daily.py"
run_job "5. SWSH sealed history"            "$BASE/pokemon swsh sealed analytics" "scripts/fetch_sealed_swsh.py"
run_job "6. SWSH chase-card history"        "$BASE/pokemon swsh sealed analytics" "scripts/fetch_swsh_chase_cards.py"
# Vintage/older eras (ORIG, NEO, PLAT, HGSS, XY, SM, MISC per data/era_config.json). Runs after
# jobs 1-6 so it only spends what they leave, stops at a 150-request reserve, resumes from its
# checkpoint next day. 30d refresh: SM daily, the rest every 3 days. Exits 0 when it stops for
# quota, so it never triggers the hourly retry loop.
run_job "19. Vintage era history (quota-guarded)" "$BASE/pokemon tcg analytics"    "scripts/vintage/fetch_vintage.py"
fi

# New JustTCG data this run: rebuild everything downstream even if the builds already ran
# today (e.g. on PriceCharting data only, while the quota was spent).
if [ "$RAN" -gt 0 ]; then
  for j in 15 18 9 7 20 8 10 11; do rm -f "$LOG_DIR/.ok_${DATE}_$j"; done
fi

# Regenerates artifacts/sir_top10_trends.html from fresh data — pure Python,
# no API calls, free. Keeps a ready-to-publish file on disk at all times so
# publishing it is a one-step manual action (the Artifact tool is only
# available in interactive Claude Code sessions, not headless/cron — tested
# and confirmed 2026-10-27, not assumed).
# Top 10 SIR/IR and All SIR/IR Cards are retired as of 2026-10-28 — Pokemon
# Chase Cards (below) is the one chase-card dashboard going forward, it
# covers everything those two did (SV + ME) plus SWSH. No more daily rebuild
# for the old pages; their published artifacts are left as last-updated
# snapshots since there's no way to delete an artifact outright.
# Era indexes (divisor index, no API) must run before job 7, which embeds them in the dashboard.
run_job "15. Era price indexes (no API)"         "$BASE/pokemon tcg analytics"      "scripts/build_era_index.py"
# Card signals (relative strength, valuation, risk, nadir) and retention curves feed the
# dashboard, so both run before jobs 7/8.
run_job "18. Card signals (no API)"              "$BASE/pokemon tcg analytics"      "scripts/build_card_signals.py"
run_job "9. Build retention-curves data"         "$BASE/pokemon tcg analytics"      "scripts/build_retention_data.py"
run_job "7. Build chase-cards data (SV/ME/SWSH)" "$BASE/pokemon tcg analytics"      "scripts/build_chase_cards_data.py"
# Card-art sprite sheets for the hover preview (published artifacts can't load TCGplayer CDN
# images). Downloads only images not cached yet in data/card_art/; no JustTCG quota.
run_job "20. Card art sprites"                   "$BASE/pokemon tcg analytics"      "scripts/build_card_art.py"
run_job "8. Build chase-cards artifact HTML"     "$BASE/pokemon tcg analytics"      "scripts/build_chase_cards_page.py"
run_job "10. Build retention-curves artifact HTML" "$BASE/pokemon tcg analytics"    "scripts/build_retention_page.py"
run_job "11. Pull-rate board (no API)"           "$BASE/pokemon tcg analytics"      "scripts/build_pull_rate_table.py"
# 21. Push code changes to GitHub (robodeng/slowbros). Data stays local (see the repo's
# .gitignore); a failed push is logged but doesn't fail the day.
echo ""
echo "--- 21. GitHub sync ---"
# One-line status pushed with the code (ops/last_run.txt) so the claude.ai Scheduled-tab
# monitor can tell whether today's refresh finished without seeing this Mac.
if [ "$QUOTA_SPENT" -eq 1 ]; then STATUS="waiting for JustTCG quota reset"
elif [ ${#FAILED[@]} -eq 0 ]; then STATUS="all jobs OK"
else STATUS="failed: ${FAILED[*]}"; fi
printf 'date=%s\ntime=%s\nstatus=%s\n' "$DATE" "$(date +%H:%M:%S%z)" "$STATUS" > "$LOG_DIR/last_run.txt"
/bin/bash "$HOME/Library/Scripts/pokemon_github_sync.sh" || echo "[WARN] GitHub sync failed — retried next run"

echo ""
echo "============================================================"
if [ "$QUOTA_SPENT" -eq 1 ]; then
  echo "Builds done; JustTCG jobs pending until the quota resets — will retry next hour."
elif [ ${#FAILED[@]} -eq 0 ]; then
  echo "ALL JOBS OK — $(date +%H:%M:%S)"
  touch "$SENTINEL"
  # Clean up any stale sentinels from prior days
  find "$LOG_DIR" -name '.last_success_*' -not -name ".last_success_$DATE" -delete 2>/dev/null || true
  find "$LOG_DIR" -name '.ok_*' -not -name ".ok_${DATE}_*" -delete 2>/dev/null || true
else
  echo "COMPLETED WITH ${#FAILED[@]} FAILURE(S): ${FAILED[*]}"
  echo "No success sentinel written — next hourly check will retry the whole run."
fi
echo "============================================================"

# Prune logs older than 30 days
find "$LOG_DIR" -name 'data_jobs_*.log' -mtime +30 -delete 2>/dev/null || true
