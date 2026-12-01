"""
fact_ledger.py - records which career facts the user has approved for resume use

THE RULE: a fact from the career KB is confirmed with the user the FIRST time it would be used. Only the
user approves. A fact counts as already approved only when its wording, its job and its tenure are the same as
what was approved (case, spacing and a final full stop are ignored). Anything else is asked again. Similar
facts are shown next to the approved one as "looks like".

Facts with a kb_id come from the store in lib/kb.py. Their text, job and status are read from that store, and
whatever the digest says about them is ignored. They were confirmed there, so they are not asked about again.

Ledger: my-data/history/used-facts.json

Usage:
  # step 4b: tag the digest
  python lib/fact_ledger.py split --kb-facts <run_dir>/kb-facts.json --structured <run_dir>/structured.json --out <run_dir>/kb-facts-split.json
  # after the user answers (there is deliberately no approve-all)
  python lib/fact_ledger.py approve --kb-facts <run_dir>/kb-facts-split.json --run <run> --ids id1,id2
  # the user says a "looks like" fact is the same as one already approved
  python lib/fact_ledger.py same --id <new id> --as <ledger id> --kb-facts <run_dir>/kb-facts-split.json
  # approved facts only. The ONLY facts file writers and verifiers may be given
  python lib/fact_ledger.py export --kb-facts <run_dir>/kb-facts-split.json --structured <run_dir>/structured.json --run <run> --out <run_dir>/kb-facts-approved.json
  # step 7b: the phrasing that shipped
  python lib/fact_ledger.py record --shipped <run_dir>/shipped-facts.json --run <run>
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kb as kbstore
from config import LEDGER

LOOKS_SIMILAR = 0.55      # only worth mentioning to the user


def normalize(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def same_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().rstrip(".").casefold()


def numbers(s: str) -> list:
    """In order, with sign, currency and unit, so a reversal or a changed unit is a difference."""
    return re.findall(r"[-+]?[$€£₹]?\d+(?:[.,]\d+)*\s?[%a-zA-Z+]?", s or "")


def fact_id(fact: str, source: str, section: str = "", tenure: str = "") -> str:
    key = "|".join(same_key(x) for x in (fact, section, tenure))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def load_ledger(path: Path = LEDGER) -> list:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        sys.exit(f"ERROR: {path} is not valid JSON. Fix or restore it before continuing.")


def save_ledger(entries: list, path: Path = LEDGER):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")


def find_match(fact: str, section: str, tenure: str, ledger: list):
    """-> (entry, "same" | "similar" | None). Only "same" counts as approved."""
    fid = fact_id(fact, "", section, tenure)
    for e in ledger:
        if fid == e.get("id") or fid in e.get("aliases", []):
            return e, "same"
    target, best, score = normalize(fact), None, 0.0
    for e in ledger:
        r = SequenceMatcher(None, target, normalize(e.get("fact", ""))).ratio()
        if r > score:
            best, score = e, r
    return (best, "similar") if best and score >= LOOKS_SIMILAR else (None, None)


def iter_facts(kb_facts: dict):
    """Yield (section_key, fact_dict) across the digest."""
    for section, facts in (kb_facts.get("facts") or {}).items():
        for f in facts or []:
            if isinstance(f, dict) and f.get("fact"):
                yield section, f


# --------------------------------------------------------------------------

def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _save(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _section_for(entry: dict, info: dict, hint: str):
    """The resume section a stored fact belongs to, from its job header. Never from the digest."""
    if entry["tenure"] == "general" or entry["tenure"].startswith("other: "):
        return hint if hint in ("summary", "skills") and hint in info["sections"] else None
    hits = [r["key"] for r in info["roles"] if r["header"] == entry["tenure"]]
    return hits[0] if len(hits) == 1 else None


def _withdrawn(fact: str) -> bool:
    """The user dropped or replaced this exact statement, or has not confirmed it yet."""
    hits = [e for e in kbstore.load() if e["kind"] == "did" and kbstore.norm(e["quote"]) == kbstore.norm(fact)]
    return any(e["status"] in ("dropped", "superseded", "pending", "retired") for e in hits) and not any(e["status"] in kbstore.KNOWN for e in hits)


def _hydrate(kb: dict, info: dict) -> tuple:
    """Replace kb_id references by the stored fact. Returns (digest, ids that cannot be used)."""
    store = {e["id"]: e for e in kbstore.load()}
    facts, unusable = {}, []
    for section, items in (kb.get("facts") or {}).items():
        for f in items or []:
            if not isinstance(f, dict):
                continue
            if f.get("kb_id"):
                e = store.get(f["kb_id"])
                where = _section_for(e, info, section) if e and e["kind"] == "did" and e["status"] in kbstore.LIVE else None
                if where is None:
                    unusable.append(f["kb_id"])
                    continue
                facts.setdefault(where, []).append({"kb_id": e["id"], "fact": e["quote"], "tenure": e["tenure"], "part": e["part"],
                                                    "source": "stated by the user", "relevance": f.get("relevance", "")})
            elif f.get("fact"):
                facts.setdefault(section, []).append(f)
    return {**kb, "facts": facts}, unusable


def cmd_split(args):
    ledger = load_ledger()
    kb, unusable = _hydrate(_load(args.kb_facts), _load(args.structured))
    ask, direct = [], []
    for section, f in iter_facts(kb):
        f["id"], f["section"] = fact_id(f["fact"], "", section, f.get("tenure", "")), section
        entry, how = find_match(f["fact"], section, f.get("tenure", ""), ledger)
        if not f.get("kb_id") and how == "same" and _withdrawn(f["fact"]):
            how = "similar"
        if f.get("kb_id") and how != "same":
            entry, how = {"id": f["id"]}, "same"      # confirmed in the store
        f["seen"] = how == "same"
        for k in ("ledger_id", "approved_phrasing", "looks_like"):
            f.pop(k, None)
        row = {k: f.get(k, "") for k in ("id", "section", "tenure", "fact", "source", "relevance")}
        if how == "same":
            f["ledger_id"] = entry["id"]
            if entry.get("approved_phrasing"):
                f["approved_phrasing"] = entry["approved_phrasing"]
            direct.append({**row, "approved_phrasing": entry.get("approved_phrasing")})
        else:
            if how == "similar":
                f["looks_like"] = row["looks_like"] = {k: entry.get(k, "") for k in ("id", "fact", "tenure")}
            ask.append(row)
    if args.out:
        _save(args.out, kb)
    print(json.dumps({"new_count": len(ask), "known_count": len(direct),
                      "unusable_kb_ids": unusable, "needs_confirmation": ask, "route_directly": direct}, indent=2, ensure_ascii=False))


def _entry(fid, fact, source, run, section, **extra):
    return {"id": fid, "fact": fact, "source": source, "approved_phrasing": None,
            "first_approved": date.today().isoformat(), "first_run": run, "times_used": 1,
            "sections": [section], **extra}


def cmd_approve(args):
    kb, ledger = _load(args.kb_facts), load_ledger()
    wanted = {i.strip() for i in args.ids.split(",") if i.strip()}
    have = {e["id"] for e in ledger}
    added = []
    for section, f in iter_facts(kb):
        fid = fact_id(f["fact"], "", section, f.get("tenure", ""))
        if fid in wanted and fid not in have:
            ledger.append(_entry(fid, f["fact"], f.get("source", ""), args.run, section,
                                 tenure=f.get("tenure", ""), locked=bool(f.get("locked"))))
            have.add(fid)
            added.append(fid)
    save_ledger(ledger)
    print(json.dumps({"approved": added, "unknown_ids": sorted(wanted - have), "ledger_size": len(ledger)}, indent=2))


def cmd_same(args):
    ledger = load_ledger()
    entry = next((e for e in ledger if e["id"] == args.as_id), None)
    if entry is None:
        sys.exit(f"ERROR: no ledger entry {args.as_id}")
    fact = next((f for _, f in iter_facts(_load(args.kb_facts)) if f.get("id") == args.id), None)
    if fact is None:
        sys.exit(f"ERROR: no fact {args.id} in {args.kb_facts}")
    if numbers(fact["fact"]) != numbers(entry["fact"]):
        sys.exit("ERROR: the numbers differ, so this is a different fact. Approve it separately.")
    if same_key(fact.get("tenure")) != same_key(entry.get("tenure")):
        sys.exit("ERROR: the tenure differs, so this is a different fact. Approve it separately.")
    entry.setdefault("aliases", []).append(args.id)
    save_ledger(ledger)
    print(json.dumps({"alias": args.id, "of": args.as_id}))


def cmd_export(args):
    ledger, info = load_ledger(), _load(args.structured)
    kb, _ = _hydrate(_load(args.kb_facts), info)
    store = kbstore.load()
    out, kept, dropped, done = {}, 0, 0, set()

    def keep(section, entry, relevance=""):
        nonlocal kept
        if entry["id"] in done:
            return
        done.add(entry["id"])
        # everything comes from the approved ledger entry, nothing from the unapproved digest
        row = {"id": entry["id"], "fact": entry["fact"], "tenure": entry.get("tenure", ""), "source": entry.get("source", ""),
               "relevance": relevance, "locked": bool(entry.get("locked")), "part": entry.get("part", "unstated")}
        if entry.get("approved_phrasing"):
            row["approved_phrasing"] = entry["approved_phrasing"]
        out.setdefault(section, []).append(row)
        kept += 1

    for section, f in iter_facts(kb):
        entry, how = find_match(f["fact"], section, f.get("tenure", ""), ledger)
        if f.get("kb_id"):
            # phrasing that shipped before travels with it, if there is any
            keep(section, {"id": f["id"] if "id" in f else fact_id(f["fact"], "", section, f["tenure"]), "fact": f["fact"], "tenure": f["tenure"],
                           "source": f["source"], "part": f["part"], "approved_phrasing": (entry or {}).get("approved_phrasing") if how == "same" else None},
                 f.get("relevance", ""))
        elif how == "same" and not _withdrawn(f["fact"]):
            keep(section, entry, f.get("relevance", ""))
        else:
            dropped += 1
    # facts the user stated and confirmed during this run, which the digest predates
    for e in store:
        if e["kind"] == "did" and e["status"] == "confirmed" and e.get("run") and e["run"] == args.run:
            where = _section_for(e, info, "summary")
            if where:
                entry, how = find_match(e["quote"], where, e["tenure"], ledger)
                keep(where, {"id": fact_id(e["quote"], "", where, e["tenure"]), "fact": e["quote"], "tenure": e["tenure"],
                             "source": "stated by the user", "part": e["part"],
                             "approved_phrasing": entry.get("approved_phrasing") if how == "same" else None})
    neg = list(kb.get("confirmed_negatives", []))
    neg += [{"gap": e["quote"], "source": "stated by the user"} for e in store if e["kind"] == "not_done" and e["status"] == "confirmed"]
    never = [e["quote"] for e in store if e["kind"] == "never_say" and e["status"] == "confirmed"]
    _save(args.out, {"facts": out, "confirmed_negatives": neg, "never_say": never,
                     "market_intelligence": kb.get("market_intelligence", [])})
    print(json.dumps({"approved_facts": kept, "withheld_unapproved": dropped, "out": args.out}))


def cmd_record(args):
    """Attach the phrasing that actually shipped, and bump usage counts."""
    shipped = json.loads(Path(args.shipped).read_text(encoding="utf-8-sig"))
    if isinstance(shipped, dict):
        shipped = shipped.get("shipped", [])
    ledger = load_ledger()
    by_id = {i: e for e in ledger for i in [e["id"], *e.get("aliases", [])]}

    updated, unmatched = [], []
    for item in shipped:
        fid = item.get("id")
        entry = by_id.get(fid) if fid else None
        if entry is None:
            e = next((x for x in kbstore.load() if x["kind"] == "did" and x["status"] in kbstore.LIVE
                      and fid == fact_id(x["quote"], "", item.get("section", ""), x["tenure"])), None)
            if e is None:
                unmatched.append(fid)
                continue
            entry = _entry(fid, e["quote"], "stated by the user", args.run, item.get("section", ""), tenure=e["tenure"])
            ledger.append(entry)
            by_id[fid] = entry
        if item.get("phrasing") and not entry.get("approved_phrasing"):
            entry["approved_phrasing"] = item["phrasing"]
        sec = item.get("section")
        if sec and sec not in entry.setdefault("sections", []):
            entry["sections"].append(sec)
        if args.run and args.run != entry.get("first_run"):
            entry["times_used"] = entry.get("times_used", 1) + 1
        updated.append(entry["id"])

    save_ledger(ledger)
    out = {"updated": len(updated), "ledger_size": len(ledger)}
    if unmatched:
        out["WARNING_unmatched"] = unmatched
    print(json.dumps(out, indent=2, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description="Career fact approval ledger")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def cmd(name, func, *flags, optional=()):
        p = sub.add_parser(name)
        for f in flags:
            p.add_argument(f, required=True, **({"dest": "as_id"} if f == "--as" else {}))
        for f in optional:
            p.add_argument(f)
        p.set_defaults(func=func)

    cmd("split", cmd_split, "--kb-facts", "--structured", optional=("--out",))
    cmd("approve", cmd_approve, "--kb-facts", "--run", "--ids")
    cmd("same", cmd_same, "--id", "--as", "--kb-facts")
    cmd("export", cmd_export, "--kb-facts", "--structured", "--run", "--out")
    cmd("record", cmd_record, "--shipped", optional=("--run",))
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
