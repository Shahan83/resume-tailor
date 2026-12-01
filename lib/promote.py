"""
promote.py — scan run history, count violation types, flag repeating catches for promotion

Usage:
  python promote.py [--history-dir <path>]

Prints a report of violations that fired 3+ times across runs.
These are candidates to promote into linter.py or writer.md.
NO auto-write — you review and apply manually.
"""
import sys
import json
import re
from pathlib import Path
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).parent))
from config import RUNS as HISTORY_DIR
PROMOTION_THRESHOLD = 3


def load_verdicts(history_dir: Path) -> list[dict]:
    verdicts = []
    for run_dir in sorted(history_dir.iterdir()):
        if not run_dir.is_dir():
            continue
        for verdict_file in run_dir.glob("verifier-*.json"):
            try:
                data = json.loads(verdict_file.read_text(encoding="utf-8"))
                data["_run"] = run_dir.name
                data["_file"] = verdict_file.name
                verdicts.append(data)
            except (json.JSONDecodeError, OSError):
                pass
    return verdicts


def extract_violation_types(verdicts: list[dict]) -> Counter:
    counter = Counter()
    examples = defaultdict(list)
    for v in verdicts:
        # Linter violations in verdicts
        for violation in (v.get("linter") or {}).get("violations", []):
            if not isinstance(violation, dict):
                continue
            vtype = violation.get("type", "unknown")
            counter[vtype] += 1
            if len(examples[vtype]) < 3:
                examples[vtype].append(f"{v['_run']}: {violation.get('detail', '')[:60]}")
        # Verifier LLM flags
        for flag in v.get("llm_flags", []):
            if not isinstance(flag, dict):
                continue
            vtype = flag.get("type", "llm_flag")
            counter[vtype] += 1
            if len(examples[vtype]) < 3:
                examples[vtype].append(f"{v['_run']}: {flag.get('detail', '')[:60]}")
    return counter, examples


def report(history_dir: Path) -> None:
    if not history_dir.exists():
        print(f"History directory not found: {history_dir}")
        return

    verdicts = load_verdicts(history_dir)
    if not verdicts:
        print("No verifier verdict files found in history.")
        return

    counter, examples = extract_violation_types(verdicts)
    total_runs = len({v["_run"] for v in verdicts})

    print(f"Scanned {len(verdicts)} verdicts across {total_runs} runs\n")

    promotable = {k: v for k, v in counter.items() if v >= PROMOTION_THRESHOLD}
    if not promotable:
        print(f"No violation type has fired {PROMOTION_THRESHOLD}+ times. Nothing to promote yet.")
        return

    print(f"=== PROMOTION CANDIDATES (fired {PROMOTION_THRESHOLD}+ times) ===\n")
    for vtype, count in sorted(promotable.items(), key=lambda x: -x[1]):
        print(f"  [{count}x] {vtype}")
        for ex in examples.get(vtype, []):
            print(f"        Example: {ex}")
        print()

    print("ACTION: Review these patterns. Put personal rules in my-data/candidate-rules.md, which is")
    print("        gitignored. Never paste the examples above into a tracked file.")
    print("        Do NOT auto-apply — review and apply manually.")

    low_fire = {k: v for k, v in counter.items() if 0 < v < PROMOTION_THRESHOLD}
    if low_fire:
        print(f"\n=== Tracking (below threshold, {PROMOTION_THRESHOLD-1} or fewer fires) ===")
        for vtype, count in sorted(low_fire.items(), key=lambda x: -x[1]):
            print(f"  [{count}x] {vtype}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-dir", default=str(HISTORY_DIR))
    args = parser.parse_args()
    report(Path(args.history_dir))
