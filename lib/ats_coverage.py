"""
ats_coverage.py — deterministic JD keyword coverage check

Replaces the model-driven string matching at CLAUDE.md steps 4c (BEFORE snapshot)
and 6b (AFTER pass). "Does this exact term appear in the resume" is a string
operation, not a judgment call — it should not cost model tokens.

What still needs a model (and stays in the orchestrator):
  - pulling the 12 to 20 keywords out of the JD          (step 4c.a — Haiku)
  - deciding whether a MISSING term has a grounded        (step 4c.c — Sonnet)
    synonym already in the resume, and which section(s)
    hold that synonym

This script does everything else.

------------------------------------------------------------------------------
MATCHING NOTE (important — this is why it is not a plain substring check)

hard-rules.md bans hyphenated compound modifiers in resume output. So a JD
saying "cross-functional" can only ever be matched by a resume saying
"cross functional". A naive verbatim check would report that term MISSING and
send a writer chasing a keyword the linter forbids it to write.

Default matching therefore normalizes hyphen/dash to space (and "&" to "and")
on BOTH sides before comparing, so the banned and permitted spellings are
treated as the same term. Pass --strict for literal matching.
------------------------------------------------------------------------------

Keyword file format (JSON list). The orchestrator writes this; only `term` is
required for `check`:

  [
    {"term": "agile",
     "repeated": true,
     "grounded_synonym_in_resume": "scrum ceremonies",
     "sections": ["role-1", "role-2"],
     "note": "same practice, JD's word"},
    {"term": "FIX protocol"}
  ]

A missing term with a `grounded_synonym_in_resume` is GROUNDABLE.
A missing term without one is a TRUE-GAP and is never routed to a writer.

Usage:
  # 1. after Haiku extracts the raw term list
  python lib/ats_coverage.py check --keywords keywords.json --docx <source.docx>

  # 2. after the orchestrator annotates synonyms + sections
  python lib/ats_coverage.py before --keywords keywords.json --docx <source.docx> \
      --out <folder>/ats-coverage.md --route <folder>/missing-jd-terms.json

  # 3. after apply_ops.py has produced the tailored docx
  python lib/ats_coverage.py after --keywords keywords.json --docx <final.docx> \
      --source <source.docx> --out <folder>/ats-coverage.md --skipped skipped-terms.json
"""
import sys
import json
import re
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import extract_text


# --------------------------------------------------------------------------
# normalization + matching
# --------------------------------------------------------------------------

# hyphen, non-breaking hyphen, figure dash, en dash, em dash, minus
_DASHES = "-‑‒–—−"
_DASH_RE = re.compile(f"[{_DASHES}]")
_WS_RE = re.compile(r"\s+")
# keep + and # so "C++" and "C#" survive; drop the rest of the punctuation
_PUNCT_RE = re.compile(r"[^\w\s+#]")


def normalize(text: str, strict: bool = False) -> str:
    """Fold a string to its comparable form."""
    t = text.lower()
    if strict:
        return _WS_RE.sub(" ", t).strip()
    t = _DASH_RE.sub(" ", t)
    t = t.replace("&", " and ")
    t = t.replace("/", " ")
    t = _PUNCT_RE.sub(" ", t)
    t = _WS_RE.sub(" ", t)
    return t.strip()


def term_present(term: str, haystack_norm: str, strict: bool = False) -> bool:
    """Word-boundary match of a normalized term inside normalized resume text."""
    t = normalize(term, strict)
    if not t:
        return False
    # Plural-tolerant (KPI/KPIs, stakeholder/stakeholders): drop a trailing s on the term,
    # then allow an optional s/es on the resume side.
    base = t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t
    return re.search(rf"(?<!\w){re.escape(base)}(?:e?s)?(?!\w)", haystack_norm) is not None


def raw_present(term: str, raw: str) -> bool:
    """Case-sensitive match on the raw text, for short terms and names with symbols (R, Go, C++, .NET)."""
    t = term.strip()
    extra = r"(?!\s+to\b)" if t == "Go" else ""
    return re.search(rf"(?<![\w+#&.]){re.escape(t)}s?(?![\w+#&]|\.\w){extra}", raw) is not None


def needs_raw(term: str) -> bool:
    t = term.strip()
    return len(t) <= 3 or bool(re.search(r"[+#]|^\.", t))


def resume_text(docx_path: str) -> str:
    """Full visible text of the resume, all sections, one blob."""
    result = extract_text.extract(docx_path, structured=False)
    parts = [result.get("headline", "")]
    parts.extend(str(v) for v in result.get("sections", {}).values())
    return "\n".join(parts)


def load_keywords(path: str) -> list:
    # utf-8-sig: PowerShell's `-Encoding utf8` emits a BOM, and the orchestrator
    # writes these files from PowerShell. utf-8-sig reads BOM and BOM-less alike.
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("keywords", [])
    out = []
    for item in data:
        if isinstance(item, str):
            out.append({"term": item})
        else:
            out.append(dict(item))
    return out


# Acronym <-> expansion pairs. A JD saying "AI" is matched by a resume saying
# "artificial intelligence" and vice versa; the ATS may only know one spelling, so the
# report flags the match as via-variant when only the other form is present.
ACRONYM_PAIRS = {
    "ai": "artificial intelligence", "ml": "machine learning", "kpi": "key performance indicator",
    "bi": "business intelligence", "roi": "return on investment", "api": "application programming interface",
    "ux": "user experience", "hr": "human resources", "qa": "quality assurance", "crm": "customer relationship management",
    "ehr": "electronic health record", "cpr": "cardiopulmonary resuscitation", "seo": "search engine optimization",
    "p and l": "profit and loss", "ppe": "personal protective equipment", "cad": "computer aided design",
}
_VARIANTS = {}
for _a, _e in ACRONYM_PAIRS.items():
    _VARIANTS[_a] = _e
    _VARIANTS[_e] = _a

# Section groups for placement. Recruiters and ATS rank headline/summary/skills and the
# most recent roles highest; a term living only in an old role or projects is "buried".
_TOP = {"title", "summary", "skills"}


def _is_role(k: str) -> bool:
    return bool(re.fullmatch(r"role-\d+", k))


def _is_recent(k: str) -> bool:
    return _is_role(k) and int(k.split("-")[1]) <= 3


def resume_sections(docx_path: str, strict: bool = False) -> dict:
    """section_key -> normalized text (headline folded in as 'title')."""
    result = extract_text.extract(docx_path, structured=False)
    secs = {"title": normalize(result.get("headline", ""), strict)}
    for k, v in result.get("sections", {}).items():
        secs[k] = normalize(str(v), strict)
    return secs


def placement(found_in: list, repeated: bool) -> str:
    """STRONG / OK / THIN / BURIED for a PRESENT term."""
    f = set(found_in)
    if f and all((_is_role(k) and not _is_recent(k)) or k in ("projects", "education") for k in f):
        return "BURIED"
    if f & _TOP and any(_is_recent(k) for k in f):
        return "STRONG"
    if repeated and len(f) < 2:
        return "THIN"
    return "OK"


def classify(keywords: list, docx_path: str, strict: bool = False) -> list:
    """Tag every keyword PRESENT / GROUNDABLE / TRUE-GAP, plus placement for PRESENT ones."""
    secs = resume_sections(docx_path, strict)
    if not any(secs.values()):
        sys.exit("ERROR: no text found in the resume. Run python lib/doctor.py")
    hay = " \n ".join(secs.values())
    result = extract_text.extract(docx_path)
    raws = {"title": result.get("headline", ""), **{k: str(v) for k, v in result["sections"].items()}}
    raw_all = "\n".join(raws.values())
    in_section = lambda t, s: raw_present(t, raws.get(s, "")) if needs_raw(t) else term_present(t, secs[s], strict)
    rows = []
    for kw in keywords:
        term = kw.get("term", "").strip()
        if not term:
            continue
        row = dict(kw)
        row["term"] = term
        variant = _VARIANTS.get(normalize(term, strict))
        exact = raw_present(term, raw_all) if needs_raw(term) else term_present(term, hay, strict)
        via_variant = (not exact) and bool(variant) and (raw_present(variant.upper(), raw_all) if needs_raw(variant) else term_present(variant, hay, strict))
        if exact or via_variant:
            row["status"] = "PRESENT"
            probe = (variant.upper() if needs_raw(variant) else variant) if via_variant else term
            row["found_in"] = [s for s in secs if in_section(probe, s)]
            row["placement"] = placement(row["found_in"], bool(kw.get("repeated")))
            if via_variant:
                row["via_variant"] = variant
        elif kw.get("grounded_synonym_in_resume"):
            row["status"] = "GROUNDABLE"
        else:
            row["status"] = "TRUE-GAP"
        rows.append(row)
    return rows


# --------------------------------------------------------------------------
# report rendering
# --------------------------------------------------------------------------

def _table(rows: list) -> str:
    lines = [
        "| Keyword | Status | Where | Grounded synonym in resume | Note |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        term = r["term"] + (" *(repeated in JD)*" if r.get("repeated") else "")
        syn = r.get("grounded_synonym_in_resume") or "n/a"
        note = r.get("note") or ""
        if r.get("via_variant"):
            note = (note + f" Matched via '{r['via_variant']}' only; JD spelling absent.").strip()
        where = ""
        if r["status"] == "PRESENT":
            where = f"{r.get('placement', '')}: {', '.join(r.get('found_in', []))}"
        lines.append(f"| {term} | {r['status']} | {where} | {syn} | {note} |")
    return "\n".join(lines)


def _weak_placement(rows: list) -> list:
    """PRESENT terms that are BURIED or THIN, or matched only through the other spelling."""
    return [r for r in rows if r["status"] == "PRESENT"
            and (r.get("placement") in ("BURIED", "THIN") or r.get("via_variant"))]


def _render_weak(rows: list) -> list:
    weak = _weak_placement(rows)
    if not weak:
        return []
    out = ["## Present but weakly placed (candidates to surface)", ""]
    for r in weak:
        why = r.get("placement", "")
        if r.get("via_variant"):
            why = (why + " " if why in ("BURIED", "THIN") else "") + f"JD spelling absent, has '{r['via_variant']}'"
        out.append(f"- **{r['term']}** -- {why.strip()} ({', '.join(r.get('found_in', []))})")
    out.append("")
    return out


def render_before(rows: list) -> str:
    present = sum(1 for r in rows if r["status"] == "PRESENT")
    total = len(rows)
    groundable = [r for r in rows if r["status"] == "GROUNDABLE"]
    truegap = [r for r in rows if r["status"] == "TRUE-GAP"]

    out = [
        "# ATS Keyword Coverage",
        "",
        f"**BEFORE: {present} of {total} JD keywords present verbatim.**",
        "",
        f"Groundable gaps routed to writers: {len(groundable)}  |  "
        f"True gaps (never manufactured): {len(truegap)}",
        "",
        _table(rows),
        "",
    ]
    out += _render_weak(rows)
    if groundable:
        out += ["## Routed to writers (GROUNDABLE)", ""]
        for r in groundable:
            secs = ", ".join(r.get("sections", [])) or "unrouted"
            out.append(f"- **{r['term']}** -> {secs}  (synonym: {r['grounded_synonym_in_resume']})")
        out.append("")
    if truegap:
        out += [
            "## True gaps (surfaced to user, never written into the resume)",
            "",
        ]
        out += [f"- {r['term']}" for r in truegap]
        out.append("")
    return "\n".join(out)


def render_after(rows_after: list, before_present: int, skipped: dict) -> str:
    """rows_after carries the BEFORE status in `status_before`."""
    present = sum(1 for r in rows_after if r["status"] == "PRESENT")
    total = len(rows_after)

    adopted = [
        r for r in rows_after
        if r.get("status_before") == "GROUNDABLE" and r["status"] == "PRESENT"
    ]
    not_adopted = [
        r for r in rows_after
        if r.get("status_before") == "GROUNDABLE" and r["status"] != "PRESENT"
    ]
    truegap = [r for r in rows_after if r.get("status_before") == "TRUE-GAP"]
    groundable_total = len(adopted) + len(not_adopted)

    out = [
        "",
        "---",
        "",
        "## AFTER",
        "",
        f"**AFTER: {present} of {total} JD keywords present verbatim "
        f"(BEFORE was {before_present}).**",
        "",
    ]

    # under-customization sanity gate (CLAUDE.md 6b)
    if groundable_total >= 2 and len(adopted) < 2:
        out += [
            f"> **UNDER-CUSTOMIZATION WARNING.** {groundable_total} groundable terms were on "
            f"the table and only {len(adopted)} were adopted. Lead the terminal summary with "
            "this. It is the signature of a lazy run.",
            "",
        ]

    out += [f"### Adopted this run ({len(adopted)})", ""]
    out += [f"- {r['term']}" for r in adopted] or ["- none"]

    out += ["", f"### Groundable but NOT adopted ({len(not_adopted)})", ""]
    if not_adopted:
        for r in not_adopted:
            reason = skipped.get(r["term"].lower(), "no reason logged by writer")
            out.append(f"- **{r['term']}** -- {reason}")
    else:
        out.append("- none")

    out += ["", f"### True gaps ({len(truegap)}) -- for user awareness, never manufactured", ""]
    out += [f"- {r['term']}" for r in truegap] or ["- none"]
    out.append("")
    out += _render_weak(rows_after)
    return "\n".join(out)


def load_skipped(path: str) -> dict:
    """skipped_terms from the writers → {term_lower: reason}."""
    if not path or not Path(path).exists():
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("skipped_terms", [])
    out = {}
    for item in data:
        if isinstance(item, dict) and item.get("term"):
            out[item["term"].strip().lower()] = item.get("reason", "no reason given")
    return out


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("mode", choices=["check", "before", "after"])
    ap.add_argument("--keywords", required=True, help="JSON keyword file")
    ap.add_argument("--docx", required=True,
                    help="resume .docx to check against (the TAILORED output in mode 'after')")
    ap.add_argument("--source", help="original master .docx — required in mode 'after' "
                                     "to establish the BEFORE baseline")
    ap.add_argument("--out", help="ats-coverage.md path (before/after)")
    ap.add_argument("--route", help="write MISSING_JD_TERMS routing map JSON (before)")
    ap.add_argument("--skipped", help="writers' skipped_terms JSON (after)")
    ap.add_argument("--strict", action="store_true",
                    help="literal matching; default folds hyphen/dash to space")
    args = ap.parse_args()

    keywords = load_keywords(args.keywords)
    rows = classify(keywords, args.docx, args.strict)

    if args.mode == "check":
        print(json.dumps({
            "total": len(rows),
            "present": [r["term"] for r in rows if r["status"] == "PRESENT"],
            "missing": [r["term"] for r in rows if r["status"] != "PRESENT"],
        }, indent=2, ensure_ascii=False))
        return

    if args.mode == "before":
        report = render_before(rows)
        if args.out:
            Path(args.out).write_text(report, encoding="utf-8")
        else:
            print(report)

        # routing map for the writer fan-out
        route = {}
        for r in rows:
            if r["status"] != "GROUNDABLE":
                continue
            for sec in r.get("sections", []):
                route.setdefault(sec, []).append({
                    "term": r["term"],
                    "grounded_synonym_in_resume": r["grounded_synonym_in_resume"],
                    "note": r.get("note", ""),
                })
        if args.route:
            Path(args.route).write_text(
                json.dumps(route, indent=2, ensure_ascii=False), encoding="utf-8")

        unrouted = [r["term"] for r in rows
                    if r["status"] == "GROUNDABLE" and not r.get("sections")]
        summary = {
            "before_present": sum(1 for r in rows if r["status"] == "PRESENT"),
            "total": len(rows),
            "groundable": sum(1 for r in rows if r["status"] == "GROUNDABLE"),
            "true_gap": sum(1 for r in rows if r["status"] == "TRUE-GAP"),
            "routed_sections": sorted(route.keys()),
        }
        if unrouted:
            summary["WARNING_unrouted_groundable"] = unrouted
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return

    # after ------------------------------------------------------------------
    if not args.out:
        ap.error("--out is required for mode 'after'")
    if not args.source:
        ap.error("--source (the original master .docx) is required for mode 'after' — "
                 "BEFORE status must come from the source resume, not the tailored one")

    # rows = AFTER status (--docx is the tailored output)
    # before_rows = BEFORE status (--source is the untouched master)
    before_rows = {r["term"]: r["status"]
                   for r in classify(keywords, args.source, args.strict)}
    for r in rows:
        r["status_before"] = before_rows.get(r["term"], "TRUE-GAP")

    before_present = sum(1 for s in before_rows.values() if s == "PRESENT")

    coverage_path = Path(args.out)
    existing = coverage_path.read_text(encoding="utf-8") if coverage_path.exists() else ""

    report = render_after(rows, before_present, load_skipped(args.skipped))
    coverage_path.write_text(existing.rstrip() + "\n" + report, encoding="utf-8")

    adopted = sum(1 for r in rows
                  if r.get("status_before") == "GROUNDABLE" and r["status"] == "PRESENT")
    groundable_total = sum(1 for r in rows if r.get("status_before") == "GROUNDABLE")
    print(json.dumps({
        "before_present": before_present,
        "after_present": sum(1 for r in rows if r["status"] == "PRESENT"),
        "total": len(rows),
        "adopted": adopted,
        "under_customization_warning": groundable_total >= 2 and adopted < 2,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
