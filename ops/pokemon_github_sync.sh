#!/usr/bin/env bash
# Mirror the three Pokemon project folders into the slowbros repo and push to GitHub
# (https://github.com/robodeng/slowbros, private). Called as the last job of
# pokemon_daily_refresh.sh; safe to run by hand. Folder names match the local ones (with
# spaces) so the scripts' sibling paths work in a clone too.
# Never copied: .env (JustTCG key), .claude/ (local settings, holds the key), logs, the
# card-art image caches (~160 MB, rebuilt by build_card_art.py) and generated page HTML.
# Push auth: fine-grained PAT in the macOS Keychain (git credential.helper osxkeychain).
set -euo pipefail
SRC="$HOME/Desktop/claude"
REPO="$SRC/slowbros"
cd "$REPO"
for p in "pokemon tcg analytics" "pokemon sealed analytics" "pokemon swsh sealed analytics"; do
  rsync -a --delete \
    --exclude '.env' --exclude '.claude/' --exclude 'logs/' --exclude '__pycache__/' \
    --exclude '.DS_Store' --exclude '*.bak*' --exclude '*.pyc' \
    --exclude 'data/card_art/' --exclude 'artifacts/art/' \
    --exclude 'artifacts/chase_cards.html' --exclude 'artifacts/retention_curves.html' \
    --exclude 'artifacts/sir_top10_trends.html' \
    "$SRC/$p/" "$REPO/$p/"
done
# Built dashboard for the claude.ai Scheduled-tab routine, which publishes it to the shared
# artifact link (cloud sessions have the Artifact tool; this Mac's headless runs don't).
# Sprite sheets are deterministic, so unchanged ones add nothing to git.
mkdir -p publish/art
cp "$SRC/pokemon tcg analytics/artifacts/chase_cards.html" publish/chase_cards.html
rsync -a --delete "$SRC/pokemon tcg analytics/artifacts/art/" publish/art/
# Fingerprint of the sheet set; the routine re-uploads the 99 sheets only when it differs
# from the art_manifest.txt already published with the page.
(cd publish/art && md5 -q sheet_*.webp | md5 -q) > publish/art_manifest.txt
mkdir -p ops
cp "$HOME/Library/Scripts/pokemon_daily_refresh.sh" "$HOME/Library/Scripts/pokemon_github_sync.sh" ops/
cp "$HOME/Library/LaunchAgents/com.bobatious.pokemon-tcg-daily.plist" ops/
[ -f "$SRC/logs/last_run.txt" ] && cp "$SRC/logs/last_run.txt" ops/
# Safety net: refuse to push anything that looks like a JustTCG key.
if git add -A && git diff --cached -z --name-only | xargs -0 grep -lIE 'tcg_[0-9a-f]{20,}' 2>/dev/null; then
  echo "Refusing to push: a file above contains what looks like an API key."; git reset -q; exit 1
fi
if git diff --cached --quiet; then echo "GitHub sync: nothing changed"; exit 0; fi
git commit -q -m "Daily data refresh $(date +%Y-%m-%d)"
git push -q origin main
echo "GitHub sync: pushed $(git rev-parse --short HEAD)"
