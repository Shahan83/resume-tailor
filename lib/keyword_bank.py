"""
keyword_bank.py — market keyword frequency mined from past runs

Every past run archived a keywords.json (12 to 20 JD terms, some annotated PRESENT-able /
GROUNDABLE / TRUE-GAP by the orchestrator). Pooled across runs, that is a market sample of
what the JDs you apply to actually ask for.

Modes:
  build   Pool all my-data/history/runs/*/keywords.json, count in how many JDs each term appears,
          check each against the master resume, write my-data/bank/keyword-bank.md.
  enrich  Take one JD's keywords.json and print market frequency per term, plus the
          market-frequent terms (>= --min-share of JDs) the JD did NOT list but the master
          lacks. Used at Phase 1 (step 4a) so ATS Keywords to Hit is not limited to one JD.

Usage:
  python lib/keyword_bank.py build  --master <master.docx> --out my-data/bank/keyword-bank.md
  python lib/keyword_bank.py enrich --keywords <run_dir>/keywords.json --master <master.docx>
"""
import sys
import json
import argparse
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ats_coverage as ac

from config import BANK, RUNS


def canon(term: str) -> str:
    """Canonical key: normalized, with acronyms folded to their short form."""
    n = ac.normalize(term)
    v = ac._VARIANTS.get(n)
    if v and len(v) < len(n):
        return v
    return n


MIN_RUNS = 20


def pool(skip: str = None) -> tuple:
    """term_key -> {display, jds, repeated_jds, true_gap, groundable}, and total JD count."""
    stats = defaultdict(lambda: {"display": Counter(), "jds": 0, "repeated": 0,
                                 "true_gap": 0, "groundable": 0})
    n_jds = 0
    for f in sorted(RUNS.glob("*/keywords.json")):
        if skip and f.resolve() == Path(skip).resolve():
            continue
        try:
            items = ac.load_keywords(str(f))
        except Exception:
            continue
        n_jds += 1
        seen = set()
        for kw in items:
            t = kw.get("term", "").strip()
            k = canon(t)
            if not k or k in seen:
                continue
            seen.add(k)
            s = stats[k]
            s["display"][t] += 1
            s["jds"] += 1
            s["repeated"] += 1 if kw.get("repeated") else 0
            if kw.get("grounded_synonym_in_resume"):
                s["groundable"] += 1
    return stats, n_jds


def master_status(stats: dict, master: str) -> dict:
    secs = ac.resume_sections(master)
    hay = " \n ".join(secs.values())
    out = {}
    for k, s in stats.items():
        term = s["display"].most_common(1)[0][0]
        variant = ac._VARIANTS.get(ac.normalize(term))
        found = ac.term_present(term, hay) or (variant and ac.term_present(variant, hay))
        where = []
        if found:
            probe = term if ac.term_present(term, hay) else variant
            where = [sec for sec, t in secs.items() if ac.term_present(probe, t)]
        out[k] = {"present": bool(found), "found_in": where,
                  "placement": ac.placement(where, False) if found else ""}
    return out


def cmd_build(args):
    stats, n = pool()
    if n < MIN_RUNS:
        sys.exit(f"Only {n} archived runs. Skip this step until there are {MIN_RUNS}.")
    ms = master_status(stats, args.master)
    ranked = sorted(stats.items(), key=lambda kv: (-kv[1]["jds"], kv[0]))
    lines = [
        "# Keyword Bank",
        "",
        f"Pooled from {n} past JDs (my-data/history/runs/*/keywords.json). Regenerate with "
        "`python lib/keyword_bank.py build`. Terms counted once per JD.",
        "",
        "## Master gaps worth a master-level fix (frequent AND absent or buried in master)",
        "",
        "| Term | JDs | Share | Repeated in JD | Groundable before | Master |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    gaps = [(k, s) for k, s in ranked if s["jds"] >= args.min_jds
            and (not ms[k]["present"] or ms[k]["placement"] == "BURIED")]
    for k, s in gaps[:args.top]:
        term = s["display"].most_common(1)[0][0]
        state = "ABSENT" if not ms[k]["present"] else "BURIED"
        lines.append(f"| {term} | {s['jds']} | {s['jds']*100//n}% | {s['repeated']} | "
                     f"{s['groundable']} | {state} |")
    lines += ["", f"## Top {args.top} market terms overall", "",
              "| Term | JDs | Share | Master |", "| --- | --- | --- | --- |"]
    for k, s in ranked[:args.top]:
        term = s["display"].most_common(1)[0][0]
        m = ms[k]
        state = f"{m['placement']}: {', '.join(m['found_in'])}" if m["present"] else "ABSENT"
        lines.append(f"| {term} | {s['jds']} | {s['jds']*100//n}% | {state} |")
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"jds_pooled": n, "distinct_terms": len(stats),
                      "master_gaps_listed": min(len(gaps), args.top), "out": args.out}, indent=2))


def cmd_enrich(args):
    stats, n = pool(skip=args.keywords)
    if n < MIN_RUNS:
        sys.exit(f"Only {n} archived runs. Skip this step until there are {MIN_RUNS}.")
    ms = master_status(stats, args.master)
    kws = ac.load_keywords(args.keywords)
    jd_keys = {canon(k["term"]) for k in kws}
    per_term = []
    for k in kws:
        s = stats.get(canon(k["term"]))
        per_term.append({"term": k["term"],
                         "market_jds": s["jds"] if s else 0,
                         "market_share_pct": (s["jds"] * 100 // n) if s else 0})
    reserve = []
    rf = BANK / "keyword-reserve.json"
    if rf.exists():
        for r in json.loads(rf.read_text(encoding="utf-8")).get("terms", []):
            if any(canon(p) in jd_keys for p in r["term"].split(" / ")):
                reserve.append(r)
    suggest = []
    for key, s in sorted(stats.items(), key=lambda kv: -kv[1]["jds"]):
        if key in jd_keys or s["jds"] * 100 / n < args.min_share:
            continue
        if not ms[key]["present"] or ms[key]["placement"] == "BURIED":
            suggest.append({"term": s["display"].most_common(1)[0][0],
                            "market_share_pct": s["jds"] * 100 // n,
                            "master": "ABSENT" if not ms[key]["present"] else "BURIED"})
    print(json.dumps({"jds_pooled": n, "jd_terms": per_term,
                      "reserve_matches_for_this_jd": reserve,
                      "market_frequent_not_in_this_jd_and_weak_in_master": suggest[:15]},
                     indent=2, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("mode", choices=["build", "enrich"])
    ap.add_argument("--master", required=True)
    ap.add_argument("--out", default=str(BANK / "keyword-bank.md"))
    ap.add_argument("--keywords")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--min-jds", type=int, default=5)
    ap.add_argument("--min-share", type=float, default=8.0)
    args = ap.parse_args()
    if args.mode == "enrich" and not args.keywords:
        ap.error("--keywords required for enrich")
    (cmd_build if args.mode == "build" else cmd_enrich)(args)


if __name__ == "__main__":
    main()
