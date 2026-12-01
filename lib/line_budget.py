"""
line_budget.py — deterministic paragraph-count check for a merged ops list

Usage:
  python line_budget.py --ops <all-ops.json>

Returns JSON:
  {"inserts": N, "deletes": N, "net_delta": N, "free_budget": N,
   "over_budget_by": N, "overflow_risk": true/false}

A resume usually has room for a few more bullets before it
spills onto an extra page (set style.free_bullet_budget for yours). A run is
therefore allowed to net-ADD up to FREE_BULLET_BUDGET bullets without
triggering the cutting pass — inserts do NOT have to be offset 1:1 by
deletes. overflow_risk fires only when net_delta exceeds that budget.

What this checks and what it does not:
  - insert_bullet adds exactly one paragraph; delete_bullet removes exactly
    one. net_delta = inserts - deletes is a mechanical proxy for "does this
    run grow the document" — it does NOT measure word-wrap or page count.
  - This tool deliberately has no PDF render / page-count loop (the
    user inspects the .docx and produces the PDF). net_delta > 0 is the trigger the
    orchestrator uses to run a relevance-weighted cutting pass (see
    rules/cutting-rules.md) instead of shipping an unreviewed overflow.
  - replace_text/replace_para ops that make a line much longer than the
    original can still cause visual overflow even at net_delta == 0. This
    script cannot see that (no rendering) — it is a floor, not a guarantee.
"""
import sys
import json
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import STYLE

# Master resume headroom: net new bullets allowed before the cutting pass fires.
FREE_BULLET_BUDGET = STYLE["free_bullet_budget"]


def compute_line_budget(ops: list, free_budget: int = FREE_BULLET_BUDGET) -> dict:
    inserts = sum(1 for o in ops if o.get("op") == "insert_bullet")
    deletes = sum(1 for o in ops if o.get("op") == "delete_bullet")
    net_delta = inserts - deletes
    over_budget_by = max(0, net_delta - free_budget)
    return {
        "inserts": inserts,
        "deletes": deletes,
        "net_delta": net_delta,
        "free_budget": free_budget,
        "over_budget_by": over_budget_by,
        "overflow_risk": over_budget_by > 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ops", required=True, help="JSON file with the merged operation list")
    parser.add_argument("--free-budget", type=int, default=FREE_BULLET_BUDGET,
                        help=f"net new bullets allowed before overflow (default {FREE_BULLET_BUDGET})")
    args = parser.parse_args()

    with open(args.ops, encoding="utf-8-sig") as f:
        ops = json.load(f)

    result = compute_line_budget(ops, args.free_budget)
    print(json.dumps(result, indent=2))
    sys.exit(1 if result["overflow_risk"] else 0)
