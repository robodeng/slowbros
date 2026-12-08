#!/usr/bin/env bash
# Copy the latest pipeline data (the `data` branch) into the local project folders on the Mac,
# so local analysis and rebuilds use the same data the cloud pipeline has. Overwrites local data
# files with the cloud's; never touches code (the data branch holds only git-ignored files).
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$HOME/Desktop/claude}"
TMP=$(mktemp -d)
trap 'git -C "$REPO" worktree remove --force "$TMP/data" >/dev/null 2>&1 || true; rm -rf "$TMP"' EXIT
git -C "$REPO" fetch -q origin data
git -C "$REPO" worktree add -q --detach "$TMP/data" FETCH_HEAD
for p in "pokemon tcg analytics" "pokemon sealed analytics" "pokemon swsh sealed analytics"; do
  [ -d "$TMP/data/$p" ] && rsync -a "$TMP/data/$p/" "$DEST/$p/"
done
mkdir -p "$DEST/logs"; cp "$TMP/data/ops/last_run.txt" "$DEST/logs/last_run.txt" 2>/dev/null || true
echo "Pulled data snapshot: $(git -C "$REPO" log -1 --format='%s' FETCH_HEAD)"
