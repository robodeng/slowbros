#!/usr/bin/env bash
# Moves pipeline data between the repo checkout and the `data` branch.
#
#   ops/ci_data.sh restore   overlay the data branch onto the checkout (files tracked on main win)
#   ops/ci_data.sh save      snapshot every git-ignored data file back to the data branch and push
#
# The data branch holds ONE commit that is amended and force-pushed each day, so the parquet/CSV
# files that change daily don't pile up as git history (prices keep their own history inside the
# files). Daily rollback copies are kept as 14-day workflow artifacts instead (see the workflow).
# Unchanged files (card art, sprite sheets) are not re-uploaded: the old commit is the base.
set -euo pipefail

BASE="$(cd "$(dirname "$0")/.." && pwd)"
WT="${RUNNER_TEMP:-/tmp}/data-branch"
cd "$BASE"

case "${1:-}" in
restore)
  if git ls-remote --exit-code --heads origin data >/dev/null; then
    git fetch -q --depth=1 origin data
    git worktree add -q --detach "$WT" FETCH_HEAD
    # --ignore-existing: code/config tracked on main (era_config.json, frozen lists) always wins.
    # The two excluded report folders were deleted 2026-12; not restoring them drops them at the next save.
    rsync -a --ignore-existing --exclude '.git' \
      --exclude '/pokemon tcg analytics/data/gengar/' --exclude '/pokemon tcg analytics/data/mega_charizard_x/' \
      "$WT/" "$BASE/"
    find "$WT" -type f -not -path '*/.git/*' | wc -l | tr -d ' ' > "${RUNNER_TEMP:-/tmp}/data_file_count"
    echo "Restored data branch ($(cat "${RUNNER_TEMP:-/tmp}/data_file_count") files)."
  else
    echo "No data branch yet — starting empty."
    git worktree add -q --detach "$WT" HEAD
    (cd "$WT" && git rm -rq . )
    echo 0 > "${RUNNER_TEMP:-/tmp}/data_file_count"
  fi
  ;;
save)
  [ -d "$WT" ] || { echo "No restored data worktree — refusing to save (would wipe the data branch)."; exit 1; }
  (cd "$WT" && git rm -rq --ignore-unmatch . && git clean -fdxq)
  # Every ignored file except caches, logs and anything env-like.
  git ls-files -z --others --ignored --exclude-standard \
    | grep -zvE '(^|/)(__pycache__|logs|\.claude)/|\.pyc$|(^|/)\.env|\.DS_Store$' \
    | rsync -a --from0 --files-from=- "$BASE/" "$WT/"
  cd "$WT"
  NEW=$(find . -type f -not -path './.git/*' | wc -l | tr -d ' ')
  OLD=$(cat "${RUNNER_TEMP:-/tmp}/data_file_count" 2>/dev/null || echo 0)
  # Guard against saving a broken/partial tree over good data.
  if [ "$OLD" -gt 0 ] && [ "$NEW" -lt $(( OLD * 9 / 10 )) ]; then
    echo "::error::Data snapshot has $NEW files vs $OLD restored — refusing to overwrite the data branch."
    exit 1
  fi
  git add -A
  # Last line of defense: never commit a file containing a key's literal value.
  for v in "${JUSTTCG_API_KEY:-}" "${PRICECHARTING_API_KEY:-}"; do
    [ -n "$v" ] || continue
    if git diff --cached -z --name-only | xargs -0 -r grep -lIF -- "$v" >/dev/null 2>&1; then
      echo "::error::A data file contains an API key value — refusing to push."; exit 1
    fi
  done
  if git diff --cached -z --name-only | xargs -0 -r grep -lIE 'tcg_[0-9a-f]{20,}' >/dev/null 2>&1; then
    echo "::error::A data file looks like it contains a JustTCG key — refusing to push."; exit 1
  fi
  export GIT_AUTHOR_NAME="github-actions[bot]" GIT_COMMITTER_NAME="github-actions[bot]"
  export GIT_AUTHOR_EMAIL="41898099+github-actions[bot]@users.noreply.github.com"
  export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
  # A single parentless commit; the previous data commit is still the push's negotiation base,
  # so only changed files are uploaded.
  TREE=$(git write-tree)
  MSG="Data snapshot $(date -u +%Y-%m-%d) ($(sed -n 's/^status=//p' ops/last_run.txt 2>/dev/null || echo 'no status'))"
  git reset -q --soft "$(git commit-tree "$TREE" -m "$MSG")"
  git push -q --force origin HEAD:refs/heads/data
  echo "Saved $NEW files to the data branch ($(git rev-parse --short HEAD))."
  ;;
*) echo "usage: $0 restore|save"; exit 2 ;;
esac
