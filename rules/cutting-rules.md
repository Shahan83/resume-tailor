# Overflow Cutting Rules

Load this file only when `lib/line_budget.py` reports `overflow_risk: true` on
the merged ops list. Most runs never touch this file.

A resume usually has room for a few more bullets before it spills
onto an extra page. `line_budget.py` bakes that in as
`style.free_bullet_budget` (3 by default): a run may net-ADD up to 3 bullets with no cutting at
all. Do NOT delete a grounded bullet just to offset an insert 1:1 while the run
is still inside that budget — inserts and deletes are independent decisions.
`overflow_risk` fires only when `net_delta` exceeds the budget, and then
`over_budget_by` is the number of bullets that must come out (not `net_delta`).

---

## Why this exists

This tool has no PDF render or page-count loop (the user inspects the `.docx`
and produces the PDF). That
means overflow has to be caught a cheaper way: `lib/line_budget.py` counts
`insert_bullet` ops against `delete_bullet` ops in the merged operation list.
If the run is net-adding bullets, something has to come out, or the resume
grows past its master length unreviewed.

**The rule this file exists to prevent:** cutting mechanically from the
oldest role (e.g. always trim the earliest employers first because they're furthest
back). That destroys signal that might matter more than what it displaced,
just because of tenure order. Cuts must be chosen by relevance, not recency.

---

## When this fires

After step 6 (merge all accepted ops), before `apply_ops.py` runs:

1. Run `python lib/line_budget.py --ops <all-ops.json>`.
2. If `overflow_risk` is `false`, skip this entirely — proceed to apply.
   (This includes a run that is net +1, +2, or +3 bullets — that is inside
   the master's headroom and needs no cut.)
3. If `true`, `over_budget_by` is the number of bullets that must come out
   (NOT `net_delta` — the first 3 net-new bullets are free). Do the scoring
   pass below, select that many `delete_bullet` ops, and merge them into the
   ops list before applying.

---

## What can never be cut

- The **scope bullet** in any role (`para_ordinal` 1, team size / direct
  reports / org scope — see `bullet-rules.md`). It's locked to position 1 or
  removed entirely by an explicit writer decision; the cutting pass does not
  make that call.
- Any bullet a `replace_text`/`replace_para` op in *this same run* already
  targets — it's already been through writer/verifier judgment this run,
  don't second-guess it mechanically.
- Any bullet the summary is grounded in. If the career arc in my-data/profile.md or the summary's specific claims trace back to
  this bullet as their only supporting evidence in the resume, cutting it
  would leave the summary making an ungrounded claim. Check this before
  scoring, not after — protected bullets are removed from the candidate
  pool entirely.
- Enough bullets to leave any role with **fewer than 2 remaining bullets**.
  A role reduced to a single line reads as an afterthought regardless of
  which single line survives.
- Newly `insert_bullet`-added bullets are NOT automatically protected. A
  weak new insert can outscore worse than a strong existing bullet — score
  everything in the same pool, old and new alike. To cut a new insert, remove its
  insert op. Ordinals refer to the source resume, so it cannot be a delete op.

## What's eligible

Every other bullet in a job that has at least 2 bullets remaining after
removal (nothing outside jobs can be deleted), excluding the always-protected set above.

---

## Scoring (relevance-weighted, low score cut first)

Score every eligible bullet on three dimensions. This is a judgment call for
the orchestrator (or a dedicated subagent) — not mechanical, unlike the line
count itself.

1. **JD relevance** — does this bullet's claim map to a JD priority or ATS
   keyword (from `jd-analysis.md` / `ats-coverage.md` this run)? A bullet
   with no connection to anything the JD asked for scores low here.
2. **Uniqueness in the document** — does another bullet already cover the
   same theme, tool, or outcome? A fully redundant bullet scores low — it's
   adding length without adding new signal (see `bullet-rules.md`'s
   thematic-overlap rule; a redundant bullet is a rule violation whether or
   not overflow is in play).
3. **Summary dependency** — if the summary references this bullet's fact
   even loosely (not just an exact grounding match, a thematic one), that
   raises the score — cutting it would leave the summary less supported
   even if not technically ungrounded.

Rank eligible bullets low-to-high on a rough combined read of the three
(don't force a fake numeric formula — state the reasoning per bullet you're
about to cut, the same way the verifier states reasoning). Emit
`delete_bullet` ops for the lowest-scoring `over_budget_by` bullets, respecting
the floor rules above.

If cutting the lowest-scoring candidate would violate a floor rule (drops a
role below 2 bullets), skip it and take the next-lowest eligible bullet
instead — do not violate a floor rule to hit the exact `over_budget_by` count.

---

## After cutting

- The emitted `delete_bullet` ops merge into `all-ops.json` like any other
  op — `apply_ops.py`'s existing changes.md generation already lists
  deletions, so cuts show up in the normal change log with no special
  handling needed.
- Re-run `line_budget.py` on the final merged list as a sanity check before
  applying. It should now report `overflow_risk: false`.
- If it's still `true` (not enough eligible, unprotected bullets existed to
  get inside the budget), do not force it. Surface the shortfall to the user in the
  terminal summary — the resume will run long this once, flagged, not
  silently shipped.
