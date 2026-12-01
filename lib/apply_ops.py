"""
apply_ops.py - apply structured edit operations to a .docx

Usage:
  python lib/apply_ops.py --source <in.docx> --ops <ops.json> --output <out.docx>

Every ordinal refers to the SOURCE document. All targets are resolved to paragraph elements before
anything changes, so the order of operations cannot shift what another operation points at.

Only paragraphs listed as editable by locate.py can be touched. Refused, and reported as failed: everything
else, paragraphs holding a link, image, line break, tab or footnote, filler text such as "No change needed.",
a second edit to the same paragraph, deleting or reordering outside a job, and leaving a job with fewer than
two bullets. Other operations still apply and the script exits 1. The output is validated before it is kept.
"""
import argparse
import copy
import json
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "office"))
sys.path.insert(0, str(Path(__file__).parent))

import fix_namespaces
import locate
import pack as _pack
import unpack as _unpack
import validate as _validate
import kb as kbstore
from config import OUTPUT, not_resume_text

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
# elements that must come after w:spacing inside w:pPr (schema order)
AFTER_SPACING = ["ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection",
                 "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
                 "sectPr", "pPrChange"]


def wtag(local: str) -> str:
    return f"{{{W_NS}}}{local}"


def _runs(para) -> list:
    return [(r, "".join(t.text or "" for t in r.iter(wtag("t")))) for r in para if r.tag == wtag("r")]


def _run_bold(run) -> bool:
    b = run.find(f"{wtag('rPr')}/{wtag('b')}")
    return b is not None and b.get(wtag("val"), "1") not in ("0", "false")


def _unsafe(para) -> str:
    """Anything beyond plain runs of text cannot survive an edit, so refuse rather than lose it."""
    plain_para = {wtag(x) for x in ("pPr", "r", "proofErr", "bookmarkStart", "bookmarkEnd")}
    plain_run = {wtag(x) for x in ("rPr", "t", "lastRenderedPageBreak")}
    for child in para:
        if child.tag not in plain_para:
            return f"paragraph contains {child.tag.split('}')[-1]}, edit it by hand"
        if child.tag == wtag("r"):
            for c in child:
                if c.tag not in plain_run:
                    return f"paragraph contains {c.tag.split('}')[-1]}, edit it by hand"
    return ""


def _normalize_spacing(para) -> None:
    ppr = para.find(wtag("pPr"))
    if ppr is None:
        ppr = ET.Element(wtag("pPr"))
        para.insert(0, ppr)
    spacing = ppr.find(wtag("spacing"))
    if spacing is None:
        spacing = ET.Element(wtag("spacing"))
        later = {wtag(x) for x in AFTER_SPACING}
        pos = next((i for i, c in enumerate(ppr) if c.tag in later), len(ppr))
        ppr.insert(pos, spacing)
    spacing.set(wtag("after"), "0")


def _set_text(para, new_text: str, keep_bold: bool) -> None:
    runs = _runs(para)
    rpr = next((copy.deepcopy(r.find(wtag("rPr"))) for r, t in runs
                if t.strip() and r.find(wtag("rPr")) is not None), None)
    if rpr is not None and not keep_bold:
        for name in ("b", "bCs"):
            for el in rpr.findall(wtag(name)):
                rpr.remove(el)
    for child in list(para):
        if child.tag in (wtag("r"), wtag("proofErr")):
            para.remove(child)
    run = ET.SubElement(para, wtag("r"))
    if rpr is not None:
        run.append(rpr)
    t = ET.SubElement(run, wtag("t"))
    t.text = new_text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    _normalize_spacing(para)


def op_replace(para, op) -> str:
    current = locate.text_of(para).strip()
    old = (op.get("old") or "").strip()
    if op["op"] == "replace_text" and old != current:
        return f"text mismatch. expected {old[:80]!r}, found {current[:80]!r}"
    runs = [(r, t) for r, t in _runs(para) if t.strip()]
    if not runs:
        return "paragraph has no text to replace"
    _set_text(para, op["new"], keep_bold=all(_run_bold(r) for r, _ in runs))
    return ""


def op_set_bold(para, spans) -> str:
    total = sum(len(t) for _, t in _runs(para))
    if not total:
        return "no text in paragraph"
    for start, end in spans:
        if not (0 <= start < end <= total):
            return f"span [{start}, {end}] is outside the text (length {total})"
    flags = [any(s <= i < e for s, e in spans) for i in range(total)]
    pos = 0
    for run, text in _runs(para):
        if not text:
            continue
        pieces, i = [], 0
        while i < len(text):
            j = i
            while j < len(text) and flags[pos + j] == flags[pos + i]:
                j += 1
            pieces.append((text[i:j], flags[pos + i]))
            i = j
        pos += len(text)
        at = list(para).index(run)
        para.remove(run)
        for k, (piece, bold) in enumerate(pieces):
            new = copy.deepcopy(run)
            for t in [c for c in new if c.tag == wtag("t")]:
                new.remove(t)
            rpr = new.find(wtag("rPr"))
            if rpr is None:
                rpr = ET.Element(wtag("rPr"))
                new.insert(0, rpr)
            for name in ("b", "bCs"):
                for el in rpr.findall(wtag(name)):
                    rpr.remove(el)
            if bold:
                # w:b follows rStyle and rFonts
                idx = sum(1 for c in rpr if c.tag in (wtag("rStyle"), wtag("rFonts")))
                rpr.insert(idx, ET.Element(wtag("b")))
                rpr.insert(idx + 1, ET.Element(wtag("bCs")))
            t = ET.SubElement(new, wtag("t"))
            t.text = piece
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            para.insert(at + k, new)
    return ""


def apply_operations(source_docx: str, ops: list, output_docx: str) -> dict:
    tmp = tempfile.mkdtemp(prefix="rtt_apply_")
    res = {"applied": [], "failed": [], "output": output_docx}
    fail = lambda op, err: res["failed"].append({"op": op, "error": err})
    try:
        _unpack.unpack(source_docx, tmp)
        doc_xml = Path(tmp) / "word" / "document.xml"
        # keep the document's own prefixes
        for _, (prefix, uri) in ET.iterparse(str(doc_xml), events=("start-ns",)):
            if prefix and not re.match(r"ns\d+$", prefix):
                ET.register_namespace(prefix, uri)
        info = locate.analyse(str(doc_xml))
        tree = ET.parse(str(doc_xml))
        body = tree.getroot().find(wtag("body"))
        els = list(body)
        role_keys = {r["key"] for r in info["roles"]}
        secs = {k: [els[i] for i in v] for k, v in info["map"].items()}

        # 1. resolve and vet every operation against the untouched document
        plan, used, deletes = [], {}, {}
        for op in ops:
            if not isinstance(op, dict):
                fail({"op": repr(op)[:60]}, "not an operation object")
                continue
            kind, key = op.get("op"), str(op.get("section") or "").lower().strip()
            paras, ok = secs.get(key), info["editable"].get(key, [])
            if kind not in ("replace_text", "replace_para", "set_bold", "insert_bullet", "delete_bullet", "reorder_bullets"):
                fail(op, f"unknown op '{kind}'")
                continue
            if not paras:
                fail(op, f"section '{key}' not found. Available: {sorted(secs)}")
                continue
            if not ok:
                fail(op, f"section '{key}' is protected")
                continue
            if kind in ("insert_bullet", "delete_bullet", "reorder_bullets") and key not in role_keys:
                fail(op, f"{kind} is only allowed inside a job")
                continue
            if kind == "reorder_bullets":
                order = op.get("new_order")
                if not isinstance(order, list) or any(type(x) is not int for x in order) \
                        or sorted(order) != list(range(len(ok))):
                    fail(op, f"new_order is not a permutation of 0..{len(ok) - 1}")
                    continue
                if any(o is not op and isinstance(o, dict) and o.get("op") == "reorder_bullets"
                       and str(o.get("section") or "").lower().strip() == key for o in ops[:ops.index(op)]):
                    fail(op, "a second reorder of the same job")
                    continue
                plan.append((op, [paras[o] for o in ok]))
                continue
            o = op.get("after_ordinal" if kind == "insert_bullet" else "para_ordinal")
            if type(o) is not int or not 0 <= o < len(paras):
                fail(op, f"ordinal {o} is out of range (section has {len(paras)} paragraphs)")
                continue
            if kind == "insert_bullet":
                if o not in ok and o != ok[0] - 1:
                    fail(op, f"a bullet can only follow another bullet or the job header (ordinal {ok[0] - 1})")
                    continue
            else:
                if o not in ok:
                    fail(op, f"ordinal {o} of '{key}' is protected. Editable: {ok}")
                    continue
                err = "" if kind == "delete_bullet" else _unsafe(paras[o])
                if not err and used.get((key, o)) and {kind, used[(key, o)]} not in ({"replace_text", "set_bold"}, {"replace_para", "set_bold"}):
                    err = "another operation already changes this paragraph"
                if not err and kind == "delete_bullet":
                    if len(ok) - deletes.get(key, 0) - 1 < min(2, len(ok)):
                        err = "this would leave the job with fewer than two bullets"
                if err:
                    fail(op, err)
                    continue
            if kind in ("replace_text", "replace_para", "insert_bullet") and not_resume_text(op.get("new")):
                fail(op, "new text is empty, a placeholder or a no-change marker")
                continue
            if kind in ("replace_text", "replace_para", "insert_bullet"):
                if re.search(r"[\x00-\x1f]", op["new"]):
                    fail(op, "new text must be a single line without tabs or control characters")
                    continue
                term = kbstore.breaks_never_say(op["new"])
                if term:
                    fail(op, f"contains {term!r}, which the user ruled out")
                    continue
            if kind == "set_bold" and not (isinstance(op.get("spans"), list) and op["spans"] and all(
                    isinstance(s, (list, tuple)) and len(s) == 2 and all(type(x) is int for x in s) for s in op["spans"])):
                fail(op, "spans must be a list of [start, end] pairs")
                continue
            if kind not in ("insert_bullet",):
                used[(key, o)] = kind if kind != "set_bold" else used.get((key, o), kind)
            if kind == "delete_bullet":
                deletes[key] = deletes.get(key, 0) + 1
            plan.append((op, paras[o]))

        def each(*kinds):
            return [(op, target) for op, target in plan if op["op"] in kinds]

        for op, para in each("replace_text", "replace_para"):
            err = op_replace(para, op)
            fail(op, err) if err else res["applied"].append(op)
        for op, para in each("set_bold"):
            err = op_set_bold(para, op.get("spans", []))
            fail(op, err) if err else res["applied"].append(op)
        for op, slots in each("reorder_bullets"):
            where = [list(body).index(p) for p in slots]
            for at, k in zip(where, op["new_order"]):
                body[at] = slots[k]
            res["applied"].append(op)
        last_after = {}
        for op, anchor in each("insert_bullet"):
            paras = secs[op["section"].lower().strip()]
            usable = [paras[o] for o in info["editable"][op["section"].lower().strip()] if not _unsafe(paras[o])]
            template = usable[0] if usable else None
            if template is None:
                fail(op, "no existing bullet to copy the formatting from")
                continue
            new = copy.deepcopy(template)
            _set_text(new, op["new"], keep_bold=False)
            prev = last_after.get(id(anchor), anchor)
            body.insert(list(body).index(prev) + 1, new)
            last_after[id(anchor)] = new
            res["applied"].append(op)
        for op, para in each("delete_bullet"):
            if para in list(body):
                body.remove(para)
                res["applied"].append(op)
            else:
                fail(op, "paragraph already deleted")

        # 2. write, restore declarations, validate before the output is kept
        tree.write(str(doc_xml), xml_declaration=True, encoding="UTF-8")
        built = str(Path(tmp).parent / (Path(tmp).name + ".docx"))
        _pack.pack(tmp, built)
        fix_namespaces.fix(source_docx, built)
        ok, errors = _validate.validate(built)
        if not ok:
            Path(built).unlink(missing_ok=True)
            sys.exit("ERROR: the edited document is not valid, nothing was written: " + "; ".join(errors))
        Path(output_docx).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(built, output_docx)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return res


def _generate_changes_md(ops_result: dict, output_dir: Path) -> None:
    """Write changes.md from the result dict."""
    lines = []
    failed = ops_result.get("failed", [])
    applied = ops_result.get("applied", [])

    if failed:
        lines.append("## NOT APPLIED — review manually\n")
        for f in failed:
            op = f["op"]
            lines.append(f"- **{op.get('op')}** | section: `{op.get('section')}` | ordinal: {op.get('para_ordinal', '?')}")
            lines.append(f"  - Error: {f['error']}")
            if "new" in op:
                lines.append(f"  - Intended new text: {op['new'][:120]}")
        lines.append("")

    # Group applied by section
    by_section = {}
    for op in applied:
        s = op.get("section", "?")
        by_section.setdefault(s, []).append(op)

    lines.append("## Changes Applied\n")
    for section, section_ops in by_section.items():
        lines.append(f"### {section}\n")
        for op in section_ops:
            kind = op.get("op")
            if kind in ("replace_text", "replace_para"):
                old = op.get("old", "")
                new = op.get("new", "")
                lines.append(f"- **{kind}** (para {op.get('para_ordinal', '?')})")
                if old:
                    lines.append(f"  - Before: {old[:100]}")
                lines.append(f"  - After:  {new[:100]}")
            elif kind == "reorder_bullets":
                lines.append(f"- **reorder** → new order: {op.get('new_order')}")
            elif kind == "set_bold":
                lines.append(f"- **set_bold** (para {op.get('para_ordinal', '?')}) spans: {op.get('spans')}")
            elif kind == "delete_bullet":
                lines.append(f"- **delete** para {op.get('para_ordinal', '?')}")
            elif kind == "insert_bullet":
                lines.append(f"- **insert** after para {op.get('after_ordinal', '?')}")
                lines.append(f"  - New: {op.get('new', '')[:100]}")
        lines.append("")

    out = output_dir / "changes.md"
    out.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--ops", required=True, help="JSON file with list of operations")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    if Path(args.source).resolve() == Path(args.output).resolve():
        sys.exit("ERROR: --output must not be the master resume")
    if OUTPUT.resolve() not in Path(args.output).resolve().parents:
        sys.exit("ERROR: --output must be inside the output/ folder, which git ignores")
    ops = json.loads(Path(args.ops).read_text(encoding="utf-8-sig"))
    if not isinstance(ops, list):
        sys.exit("ERROR: --ops must hold a JSON list")
    result = apply_operations(args.source, ops, args.output)
    _generate_changes_md(result, Path(args.output).parent)
    print(json.dumps({"applied": len(result["applied"]), "failed": len(result["failed"]),
                      "output": result["output"]}, indent=2))
    for f in result["failed"]:
        print(f"FAILED {f['op'].get('op')} / {f['op'].get('section')}: {f['error']}")
    sys.exit(1 if result["failed"] else 0)
