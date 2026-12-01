"""
normalize_ops.py — deterministic normalization of a writer's op batch (CLAUDE.md step 5b.i)

The writer gets the op JSON schema wrong nearly every run. Every fix listed in
step 5b.i is mechanical, so it should be a script, not model tokens spent
re-deriving the same corrections per group per run.

WHAT THIS SCRIPT DOES (all deterministic):
  1. UNWRAP     {"ops": [...], "skipped_terms": [...]} or a bare array
  2. ALIAS      op-name and key aliases the writer reaches for ("order" -> "new_order",
                "ordinal" -> "para_ordinal", "text" -> "new", ...)
  3. REORDER    reorder_bullets -> 0-based bullet indices EXCLUDING the header,
                asserted to be an exact permutation of 0..N-1 (per section)
  4. ORDINALS   every para_ordinal cross-checked against the --structured extract
                (per section)
  5. OLD-TEXT   `old` on replace_text checked against the real paragraph text;
                auto-corrects the ordinal when the text matches a different one
                (within the same section)
  6. ENCODING   "&amp;" -> "&", cp1252/UTF-8 mojibake repaired ("Â·" -> "·")
  7. CONFLICTS  drops reorder_bullets when the SAME SECTION's batch also inserts
                a bullet (writer.md: a new bullet has no stable pre-insert ordinal)
  8. ORDER      insert_bullet sorted last WITHIN EACH SECTION

Since the writer fan-out was collapsed from one writer per section to one writer
per GROUP of sections, a single op batch may now contain ops for several
sections at once. The `section` field on each op is therefore load-bearing: it
is VALIDATED against the group's section list, never force-overwritten. An op
whose `section` is missing or outside the group is dropped with an error
(single-section mode is the one exception: with exactly one section in scope,
a missing/wrong `section` is still auto-corrected, since there is no
ambiguity about what it should be).

WHAT THIS SCRIPT DELIBERATELY DOES NOT DO:
  The step-5b.i line "read every `new` field for claims/scope/tools/metrics NOT
  present in the matching `old`" is a judgment call, not a string operation.
  It stays with the Verifier, which already runs exactly that check (overfit /
  claim grounding). This script never edits the prose inside a `new` field
  beyond encoding repair.

Usage (group mode — one writer per group of sections):
  python lib/normalize_ops.py --sections title,summary,skills \
      --ops raw-ops-top.json \
      --structured structured.json \
      --out-dir my-data/history/runs/<run> \
      --combined-out my-data/history/runs/<run>/ops-top.json \
      --skipped-out my-data/history/runs/<run>/skipped-top.json

Usage (single-section mode — still used by the step-5c revision path):
  python lib/normalize_ops.py --section role-2 \
      --ops raw-ops-role-2.json \
      --structured structured.json \
      --out my-data/history/runs/<run>/ops-role-2.json \
      --skipped-out my-data/history/runs/<run>/skipped-role-2.json

Exit codes:
  0  clean, or warnings only (ops written, safe to verify)
  1  hard error (ops written minus the bad ops; report lists what needs revision)
"""
import sys
import json
import argparse
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import not_resume_text

VALID_OPS = {
    "replace_text", "replace_para", "reorder_bullets",
    "set_bold", "delete_bullet", "insert_bullet",
}

# op-name aliases the writer reaches for
OP_ALIASES = {
    "replace": "replace_text",
    "replace_paragraph": "replace_para",
    "reorder": "reorder_bullets",
    "reorder_bullet": "reorder_bullets",
    "bold": "set_bold",
    "delete": "delete_bullet",
    "remove_bullet": "delete_bullet",
    "insert": "insert_bullet",
    "add_bullet": "insert_bullet",
}

# field-name aliases, applied per op
KEY_ALIASES = {
    "ordinal": "para_ordinal",
    "para_index": "para_ordinal",
    "paragraph_ordinal": "para_ordinal",
    "index": "para_ordinal",
    "order": "new_order",
    "new_ordering": "new_order",
    "bullet_order": "new_order",
    "ordering": "new_order",
    "new_text": "new",
    "text": "new",
    "old_text": "old",
    "after": "after_ordinal",
    "insert_after": "after_ordinal",
}

MOJIBAKE_HINTS = ("Â", "â€", "Ã", "ï»¿")


# --------------------------------------------------------------------------
# encoding repair
# --------------------------------------------------------------------------

def fix_encoding(s: str) -> str:
    """Repair XML entities and cp1252-decoded-UTF-8 mojibake."""
    if not isinstance(s, str):
        return s
    s = s.replace("&amp;", "&")
    if any(h in s for h in MOJIBAKE_HINTS):
        try:
            repaired = s.encode("cp1252", errors="strict").decode("utf-8", errors="strict")
            # only accept the repair if it actually removed the hint characters
            if not any(h in repaired for h in MOJIBAKE_HINTS):
                s = repaired
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return s


def walk_fix(obj):
    if isinstance(obj, str):
        return fix_encoding(obj)
    if isinstance(obj, list):
        return [walk_fix(x) for x in obj]
    if isinstance(obj, dict):
        return {k: walk_fix(v) for k, v in obj.items()}
    return obj


# --------------------------------------------------------------------------

def load_json(path: str):
    text = Path(path).read_text(encoding="utf-8-sig")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Writer sometimes reasons in prose before the JSON. Keep the last
        # top level JSON value, skipping values nested inside an earlier one.
        dec, i, last = json.JSONDecoder(), 0, None
        while i < len(text):
            if text[i] in "[{":
                try:
                    val, end = dec.raw_decode(text, i)
                    last, i = val, end
                    continue
                except json.JSONDecodeError:
                    pass
            i += 1
        if last is None:
            raise
        return last


def unwrap(raw):
    """-> (ops_list, skipped_terms_list)"""
    if isinstance(raw, list):
        return raw, []
    if isinstance(raw, dict):
        ops = raw.get("ops")
        if ops is None:
            # a lone op object, not a batch
            if raw.get("op") or raw.get("operation"):
                return [raw], []
            ops = []
        skipped = raw.get("skipped_terms") or []
        return (ops if isinstance(ops, list) else []), skipped
    return [], []


def normalize_keys(op: dict) -> dict:
    out = {}
    for k, v in op.items():
        key = KEY_ALIASES.get(k, k)
        # never let an alias clobber an explicitly correct key
        if key in out and k != key:
            continue
        out[key] = v
    if "operation" in out and "op" not in out:
        out["op"] = out.pop("operation")
    return out


def normalize(section_keys: list, raw, structured: dict):
    """-> (ops, skipped_terms, report)

    section_keys: the group of section keys this batch is allowed to touch.
    A single-element list is the single-section (revision path) case.
    """
    errors, warnings, fixes = [], [], []

    role_keys = {r["key"] for r in structured.get("roles", [])}
    editable = structured.get("editable", {})
    if not section_keys:
        return [], [], {"section": None, "ops_in": 0, "ops_out": 0, "dropped": 0, "per_section": {}, "fixes": [],
                        "warnings": [], "errors": ["no sections given"], "skipped_terms": []}
    ctx = {}
    for key in section_keys:
        paras = structured.get("sections", {}).get(key)
        if paras is None:
            errors.append(f"section '{key}' not found in the structured extract")
            paras = []
        ctx[key] = {
            "text_by_ordinal": {p["ordinal"]: p.get("text", "") for p in paras},
            "n_paras": len(paras),
            "n_bullets": len(editable.get(key, [])),
        }

    ops_raw, skipped = unwrap(walk_fix(raw))
    ops = []

    for i, op_in in enumerate(ops_raw):
        if not isinstance(op_in, dict):
            errors.append(f"op[{i}] is not an object; dropped")
            continue
        op = normalize_keys(dict(op_in))

        name = str(op.get("op", "")).strip()
        if name in OP_ALIASES:
            fixes.append(f"op[{i}] op name '{name}' -> '{OP_ALIASES[name]}'")
            name = OP_ALIASES[name]
        op["op"] = name
        if name not in VALID_OPS:
            errors.append(f"op[{i}] unknown op '{name}'; dropped")
            continue

        # section field — validated, not overwritten (except the single-section
        # case, where there is no ambiguity about what it should be)
        sec = op.get("section")
        if sec not in ctx:
            if len(section_keys) == 1:
                if sec:
                    warnings.append(
                        f"op[{i}] section '{sec}' -> '{section_keys[0]}'")
                op["section"] = section_keys[0]
                sec = section_keys[0]
            else:
                errors.append(
                    f"op[{i}] section {sec!r} is not one of {section_keys}; dropped")
                continue
        else:
            op["section"] = sec

        c = ctx[sec]
        text_by_ordinal = c["text_by_ordinal"]
        n_paras = c["n_paras"]
        n_bullets = c["n_bullets"]

        if "new" in op and not_resume_text(op["new"]):
            errors.append(f"op[{i}] new text is a placeholder or a no-change marker; dropped. "
                          "To leave a bullet unchanged, emit no op for it")
            continue
        if name in ("insert_bullet", "delete_bullet", "reorder_bullets") and sec not in role_keys:
            errors.append(f"op[{i}] {name} is only allowed inside a job, not in '{sec}'; dropped")
            continue

        # ---- reorder_bullets -------------------------------------------------
        if name == "reorder_bullets":
            order = op.get("new_order")
            if not isinstance(order, list) or not order:
                errors.append(f"op[{i}] reorder_bullets has no usable new_order; dropped")
                continue
            try:
                order = [int(x) for x in order]
            except (TypeError, ValueError):
                errors.append(f"op[{i}] reorder_bullets new_order is not all integers; dropped")
                continue

            target = set(range(n_bullets))
            if set(order) == target:
                pass  # already 0-based bullet indices
            elif set(order) == set(range(1, n_bullets + 1)):
                order = [x - 1 for x in order]
                fixes.append(
                    f"op[{i}] reorder_bullets converted from para_ordinals to "
                    f"0-based bullet indices")
            else:
                errors.append(
                    f"op[{i}] reorder_bullets new_order {sorted(set(order))} is not a "
                    f"permutation of 0..{n_bullets - 1} (section '{sec}' has {n_bullets} "
                    f"bullets); dropped")
                continue
            if len(order) != len(set(order)):
                errors.append(f"op[{i}] reorder_bullets has duplicate indices; dropped")
                continue
            op["new_order"] = order
            ops.append(op)
            continue

        # ---- para_ordinal-bearing ops ---------------------------------------
        if name in ("replace_text", "replace_para", "set_bold", "delete_bullet"):
            po = op.get("para_ordinal")
            try:
                po = int(po)
            except (TypeError, ValueError):
                errors.append(f"op[{i}] {name} has no valid para_ordinal; dropped")
                continue
            op["para_ordinal"] = po

            if po not in text_by_ordinal:
                errors.append(
                    f"op[{i}] {name} para_ordinal {po} is outside section '{sec}' "
                    f"(valid 0..{n_paras - 1}); dropped")
                continue

            actual = text_by_ordinal[po]

            if name == "replace_text":
                old = op.get("old")
                if not isinstance(old, str) or not old.strip():
                    errors.append(f"op[{i}] replace_text has no `old` text; dropped")
                    continue
                if old.strip() != actual.strip():
                    # the writer may have the right text but the wrong ordinal
                    matches = [o for o, t in text_by_ordinal.items()
                               if t.strip() == old.strip()]
                    if len(matches) == 1:
                        fixes.append(
                            f"op[{i}] replace_text para_ordinal {po} -> {matches[0]} "
                            f"(matched on `old` text)")
                        op["para_ordinal"] = matches[0]
                    else:
                        errors.append(
                            f"op[{i}] replace_text `old` does not match the text at "
                            f"para_ordinal {po} in section '{sec}' and matches no other "
                            f"paragraph in it; dropped. "
                            f"expected={actual[:60]!r} got={old[:60]!r}")
                        continue

            if name in ("replace_text", "replace_para"):
                if not isinstance(op.get("new"), str) or not op["new"].strip():
                    errors.append(f"op[{i}] {name} has no `new` text; dropped")
                    continue

            if op["para_ordinal"] not in editable.get(sec, []):
                errors.append(f"op[{i}] {name} targets '{sec}' ordinal {op['para_ordinal']}, which is protected. "
                              f"Editable ordinals: {editable.get(sec, [])}; dropped")
                continue
            ops.append(op)
            continue

        # ---- insert_bullet ---------------------------------------------------
        if name == "insert_bullet":
            ao = op.get("after_ordinal")
            try:
                ao = int(ao)
            except (TypeError, ValueError):
                errors.append(f"op[{i}] insert_bullet has no valid after_ordinal; dropped")
                continue
            if ao not in text_by_ordinal:
                errors.append(
                    f"op[{i}] insert_bullet after_ordinal {ao} is outside section '{sec}' "
                    f"(valid 0..{n_paras - 1}); dropped")
                continue
            if not isinstance(op.get("new"), str) or not op["new"].strip():
                errors.append(f"op[{i}] insert_bullet has no `new` text; dropped")
                continue
            op["after_ordinal"] = ao
            ops.append(op)
            continue

    # ---- batch-level conflicts, scoped PER SECTION ---------------------------
    inserts_by_section = set(o["section"] for o in ops if o["op"] == "insert_bullet")
    if inserts_by_section:
        dropped_reorders = [o for o in ops
                             if o["op"] == "reorder_bullets" and o["section"] in inserts_by_section]
        if dropped_reorders:
            dropped_ids = {id(o) for o in dropped_reorders}
            ops = [o for o in ops if id(o) not in dropped_ids]
            by_section = {}
            for o in dropped_reorders:
                by_section.setdefault(o["section"], 0)
                by_section[o["section"]] += 1
            for sec_key, n in by_section.items():
                warnings.append(
                    f"dropped {n} reorder_bullets op(s) in section '{sec_key}': that section's "
                    "batch also inserts a bullet, and a new bullet has no stable pre-insert "
                    "ordinal to reorder against (writer.md). Re-run reordering separately if "
                    "it is still wanted.")

    # duplicate targets, keyed on (section, para_ordinal)
    seen = {}
    for o in ops:
        if o["op"] in ("replace_text", "replace_para") and "para_ordinal" in o:
            seen.setdefault((o["section"], o["para_ordinal"]), []).append(o["op"])
    for (sec_key, po), names in seen.items():
        if len(names) > 1:
            warnings.append(
                f"section '{sec_key}' para_ordinal {po} is targeted by {len(names)} rewrite "
                f"ops ({', '.join(names)}); the last one applied wins")

    # ---- apply order: insert_bullet last, WITHIN EACH SECTION ---------------
    # Stable sort keyed on (order of first appearance of the op's section,
    # is_insert). This groups each section's ops together in the order
    # sections first appeared in the batch, and within a section pushes
    # insert_bullet after every other op — without reordering one section's
    # ops relative to another's beyond that grouping.
    section_first_seen = {}
    for o in ops:
        section_first_seen.setdefault(o["section"], len(section_first_seen))
    ops.sort(key=lambda o: (section_first_seen[o["section"]],
                             1 if o["op"] == "insert_bullet" else 0))

    per_section = {}
    for o in ops:
        per_section[o["section"]] = per_section.get(o["section"], 0) + 1
    for key in section_keys:
        per_section.setdefault(key, 0)

    report = {
        "group" if len(section_keys) > 1 else "section":
            section_keys if len(section_keys) > 1 else section_keys[0],
        "ops_in": len(ops_raw),
        "ops_out": len(ops),
        "dropped": len(ops_raw) - len(ops),
        "per_section": per_section,
        "fixes": fixes,
        "warnings": warnings,
        "errors": errors,
        "skipped_terms": skipped,
    }
    return ops, skipped, report


def main():
    ap = argparse.ArgumentParser(description="Normalize a writer's op batch")
    ap.add_argument("--section", help="single SECTION_KEY (alias for --sections with one value)")
    ap.add_argument("--sections", help="comma-separated SECTION_KEYS for a group")
    ap.add_argument("--ops", required=True, help="raw writer output JSON")
    ap.add_argument("--structured", required=True,
                    help="extract_text.py --structured output JSON")
    ap.add_argument("--out", help="normalized ops JSON destination (single-section mode)")
    ap.add_argument("--out-dir", help="directory to write one ops-<section>.json per section (group mode)")
    ap.add_argument("--combined-out", help="single JSON file with all the group's ops (for the linter)")
    ap.add_argument("--skipped-out", help="skipped_terms JSON destination")
    args = ap.parse_args()

    if not args.section and not args.sections:
        ap.error("one of --section or --sections is required")
    section_keys = [args.section] if args.section else [
        s.strip() for s in args.sections.split(",") if s.strip()]

    raw = load_json(args.ops)
    structured = load_json(args.structured)

    ops, skipped, report = normalize(section_keys, raw, structured)

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(
            json.dumps(ops, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.out_dir:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for key in section_keys:
            section_ops = [o for o in ops if o["section"] == key]
            (out_dir / f"ops-{key}.json").write_text(
                json.dumps(section_ops, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.combined_out:
        Path(args.combined_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.combined_out).write_text(
            json.dumps(ops, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.skipped_out:
        Path(args.skipped_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.skipped_out).write_text(
            json.dumps(skipped, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(1 if report["errors"] else 0)


if __name__ == "__main__":
    main()
