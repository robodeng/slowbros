"""
Shared "auto-discover new sets" logic, used by every fetcher across all three
Pokemon projects.

CANONICAL COPY lives here. Also copied, byte-identical, into:
  ~/Desktop/claude/pokemon sealed analytics/scripts/_set_discovery.py
  ~/Desktop/claude/pokemon swsh sealed analytics/scripts/_set_discovery.py
Same pattern as artifacts/_base_style.css in this project: there's no shared
Python package across these three independent project directories, so
duplication (not import) is the deliberate, consistent way they share code.
Fix a bug HERE, then re-copy to the other two — don't patch copies
individually, that's exactly how the dark-mode CSS bug happened before.

WHY THIS EXISTS: "ME: 30th Celebration" (released 2026-09-16) sat completely
untracked for 6 weeks because nobody remembered to manually add it to a
hardcoded set list. This scans the live catalog each run for set_ids nobody
has registered yet, and self-registers any a caller-supplied probe confirms
actually matter for that project — instead of relying on someone noticing.
"""

import os
import json
import time
from datetime import datetime, timezone

import requests

EMPTY_RECHECK_DAYS = 30  # re-verify a set found irrelevant this often, in
                          # case that changes later (e.g. API backfills it)


def load_discovered(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def save_discovered(path, d):
    with open(path, "w") as f:
        json.dump(d, f, indent=2, sort_keys=True)


def discover_new_sets(base_url, headers, known_set_ids, sidecar_path, probe_fn,
                       prefixes=None, release_window=None, game="pokemon"):
    """
    Scans {base_url}/sets for set_ids not already in known_set_ids.

    prefixes: tuple of allowed set_id prefixes, or None to skip the prefix
      check entirely. Use this when the project's known-set list is an
      open-ended "whatever's active in this era" AND set_ids in that era
      share a naming convention (e.g. sv-/me- for the still-releasing
      Scarlet & Violet / Mega Evolution eras).

    release_window: (start_date_str, end_date_str), both "YYYY-MM-DD"
      inclusive, or None to skip the date check entirely. Use this for a
      CLOSED era whose set_ids have no shared naming prefix (e.g. the SWSH
      projects — "champion-s-path-pokemon" doesn't start with "swsh" the way
      "swsh01-..." does). A closed era has a fixed real-world date range, so
      bounding candidates by release_date is the correct filter there — unlike
      `prefixes=None`, which (bug, fixed 2026-11-26) matched literally every
      set_id in JustTCG's full catalog across every era, not just this one. A
      candidate with no release_date in the catalog response is treated as
      OUT of the window (skipped) rather than passed through, since a closed
      era expects zero genuinely-new sets going forward.

    At least one of `prefixes` / `release_window` should narrow candidates
    for any project with a closed or naming-constrained known-set list.
    Passing neither means literally every unseen set_id across all of
    Pokemon TCG history is a candidate — only correct for a project meant to
    track every era (none of the three current callers want this).

    probe_fn(set_id) -> True / False / None
      True  = confirmed relevant to this project, auto-register it
      False = confirmed NOT relevant (e.g. no target rarity/category found),
              skip but remember so it isn't re-checked every single run
      None  = couldn't determine (network error, rate limited) — leave
              unrecorded entirely so it's retried fresh next run

    Returns {set_id: release_date_str} ("YYYY-MM-DD", possibly "") for newly
    confirmed-active sets. The caller merges this into its own release-date
    map, converting format (string vs. unix timestamp) as needed — this
    module doesn't assume which.

    Cost: 1 request to list all sets, plus 1 probe request per NEWLY-seen
    candidate. Zero extra cost on the near-totality of runs where nothing new
    has appeared since the last check.
    """
    discovered = load_discovered(sidecar_path)
    # Sets confirmed on an earlier run but missing from the caller's hardcoded list are
    # returned EVERY run (no re-probe, and even if the catalog call below fails).
    # Previously they were returned only on their discovery day and then dropped —
    # ME06 Delta Reign went untracked for 3 weeks that way (found 2026-11-05, fixed 2026-11-26).
    newly_active = {
        sid: (meta.get("release_date") or "")
        for sid, meta in discovered.items()
        if meta.get("status") == "active" and sid not in known_set_ids
        and (not prefixes or sid.startswith(prefixes))
    }

    try:
        r = requests.get(f"{base_url}/sets", headers=headers, params={"game": game}, timeout=20)
        if r.status_code == 429:
            print("Auto-discovery: rate limited listing sets — skipping this run.")
            return newly_active
        r.raise_for_status()
    except requests.exceptions.RequestException as e:
        print(f"Auto-discovery: failed to list sets ({e}) — skipping this run.")
        return newly_active

    all_catalog_sets = r.json().get("data", [])
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    candidates = []
    for s in all_catalog_sets:
        sid = s.get("id", "")
        if not sid:
            continue
        if prefixes and not sid.startswith(prefixes):
            continue
        if release_window:
            rd = (s.get("release_date") or s.get("releaseDate") or "")[:10]
            if not (rd and release_window[0] <= rd <= release_window[1]):
                continue
        if sid in known_set_ids:
            continue
        prior = discovered.get(sid)
        if prior and prior.get("status") == "active":
            continue  # already returned via the sidecar seed above
        if prior and prior.get("status") == "empty":
            last_checked = prior.get("checked_date", "1970-01-01")
            days_since = (datetime.now(timezone.utc)
                          - datetime.strptime(last_checked, "%Y-%m-%d").replace(tzinfo=timezone.utc)).days
            if days_since < EMPTY_RECHECK_DAYS:
                continue
        candidates.append(s)

    if not candidates:
        return newly_active

    print(f"Auto-discovery: {len(candidates)} new set(s) to check: {[c['id'] for c in candidates]}")

    for s in candidates:
        sid = s["id"]
        release_date = (s.get("release_date") or s.get("releaseDate") or "")[:10]
        try:
            relevant = probe_fn(sid)
        except Exception as e:
            print(f"      probe raised for {sid}: {e}")
            relevant = None
        time.sleep(0.5)

        if relevant is None:
            continue  # unrecorded — retry next run
        if relevant:
            print(f"  + {sid} — relevant, auto-registering (release {release_date or 'unknown'})")
            discovered[sid] = {"status": "active", "release_date": release_date, "checked_date": today_str}
            newly_active[sid] = release_date
        else:
            print(f"  - {sid} — not relevant, marking empty (will recheck in {EMPTY_RECHECK_DAYS}d)")
            discovered[sid] = {"status": "empty", "release_date": release_date, "checked_date": today_str}

    save_discovered(sidecar_path, discovered)
    return newly_active
