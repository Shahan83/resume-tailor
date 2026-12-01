"""
build_resume.py - rebuild a resume in the supported layout, for people whose file doctor.py cannot read

Nothing is written unless every line is copied unchanged, each job's title, employer and dates sit close together
in the original, its bullets follow them in the same order, and jobs keep their order. The report lists original
lines that were left out. It never overwrites a resume. The user must still compare the result with the original.

  python lib/build_resume.py text  --docx my-data/original.docx --out my-data/original.txt
  python lib/build_resume.py build --json my-data/rebuild.json --source-text my-data/original.txt --out my-data/rebuilt-resume.docx

For a PDF, Claude reads the pages and saves the words unchanged to original.txt, and the user checks them.

rebuild.json:
  {"name": "", "headline": "", "contact": "", "sections": [
     {"title": "Summary", "lines": ["..."]},
     {"title": "Experience", "jobs": [{"title": "", "employer": "", "dates": "", "bullets": ["..."]}]},
     {"title": "Skills", "lines": ["..."]}, {"title": "Education", "lines": ["..."]}]}
"""
import argparse
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).parent))
from config import DATA, TEMPLATE

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
TOK = re.compile(r"[$€£₹]?\d+(?:[.,:/]\d+)*[%+]?|[^\W\d_]+[+#]*")


def toks(s):
    return [t.casefold() for t in TOK.findall(s)]


def cmd_text(a):
    with zipfile.ZipFile(a.docx) as z:
        names = [n for n in z.namelist() if re.match(r"word/(document|header\d*|footer\d*)\.xml$", n)]
        out = []
        for n in sorted(names, key=lambda n: n != "word/document.xml"):
            for p in ET.fromstring(z.read(n)).iter(f"{{{W}}}p"):
                t = "".join(e.text or "" if e.tag == f"{{{W}}}t" else " " if e.tag in (f"{{{W}}}tab", f"{{{W}}}br") else
                            "-" if e.tag == f"{{{W}}}noBreakHyphen" else "" for e in p.iter())
                if t.strip() and t.strip() not in out[-1:]:
                    out.append(t.strip())
    target(a.out).write_text("\n".join(out), encoding="utf-8")
    print(json.dumps({"lines": len(out), "out": a.out}))


def target(path):
    p = Path(path)
    if DATA.resolve() not in p.resolve().parents:
        sys.exit("ERROR: --out must be inside my-data/, which git ignores")
    if p.exists():
        sys.exit(f"ERROR: {path} already exists. Choose another name, nothing is overwritten")
    return p


def para(t="", style="", bold=False, bullet=False, tab=""):
    pp = (f'<w:pStyle w:val="{style}"/>' if style else "") + ('<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' if bullet else "")
    pp += '<w:tabs><w:tab w:val="right" w:pos="9360"/></w:tabs>' if tab else ""
    b = "<w:rPr><w:b/><w:bCs/></w:rPr>" if bold else ""
    r = f'<w:r>{b}<w:t xml:space="preserve">{escape(t)}</w:t></w:r>' if t else ""
    r += f"<w:r>{b}<w:tab/><w:t>{escape(tab)}</w:t></w:r>" if tab else ""
    return f"<w:p><w:pPr>{pp}</w:pPr>{r}</w:p>"


def cmd_build(a):
    d = json.loads(Path(a.json).read_text(encoding="utf-8-sig"))
    out = target(a.out)
    source = Path(a.source_text).read_text(encoding="utf-8-sig")
    body, used = [], []
    one = lambda s: re.sub(r"\s+", " ", str(s or "")).strip()

    def add(t, **k):
        body.append(para(one(t), **k))
        used.append(one(t))
        if k.get("tab"):
            used.append(k["tab"])

    add(d.get("name"), bold=True)
    for k in ("headline", "contact"):
        if one(d.get(k)):
            add(d[k], bold=k == "headline")
    for s in d.get("sections", []):
        add(s["title"], style="Heading1")
        for ln in s.get("lines", []):
            add(ln)
        for j in s.get("jobs", []):
            add(j.get("title"), bold=True)
            add(j.get("employer"), tab=one(j.get("dates")))
            if not one(j.get("title")) or not one(j.get("employer")) or not one(j.get("dates")):
                sys.exit(f"ERROR: every job needs a title, an employer and dates: {j}")
            for b in j.get("bullets", []):
                add(b, bullet=True)
    # section titles must be standard or copied. Nothing else may use words the original lacks
    known = {"summary", "profile", "experience", "work experience", "work history", "employment", "skills", "education", "projects",
             "certifications", "languages", "volunteering", "awards", "interests"}
    low_lines = {" ".join(toks(ln)) for ln in source.splitlines()}
    bad = [s["title"] for s in d.get("sections", []) if one(s["title"]).lower() not in known and " ".join(toks(s["title"])) not in low_lines]
    if bad:
        sys.exit(f"ERROR: these section titles are not in the original: {bad}. Nothing was written")
    for s in d.get("sections", []):
        used.remove(one(s["title"]))
    squeezed = re.sub(r"\s+", " ", source)
    for k in ("name", "headline", "contact"):
        if one(d.get(k)) and one(d[k]) not in squeezed:
            sys.exit(f"ERROR: {k} is not copied exactly from the original: {one(d[k])!r}. Nothing was written")
    have, want = Counter(toks(source)), Counter(toks("\n".join(used)))
    extra = sorted(t for t, n in want.items() if n > have[t])
    if extra:
        sys.exit(f"ERROR: not in the original, or used more often than there: {extra[:30]}. Nothing was written")
    flat = " ".join(toks(source))
    moved = [u for s in d.get("sections", []) for u in [*s.get("lines", []), *[b for j in s.get("jobs", []) for b in j.get("bullets", [])]]
             if " ".join(toks(one(u))) not in flat]
    if moved:
        sys.exit("ERROR: reworded or reordered compared with the original: " + " | ".join(m[:70] for m in moved[:8]) + ". Nothing was written")
    st, at = toks(source), 0

    def find(needle, start, end):
        n = toks(needle)
        return next((i for i in range(start, min(end, len(st)) - len(n) + 1) if n and st[i:i + len(n)] == n), None)

    for s in d.get("sections", []):
        for j in s.get("jobs", []):
            best = None
            for i in range(at, len(st)):
                spots = [find(one(j[k]), i, i + 30) for k in ("title", "employer", "dates")]
                if None not in spots and i in spots:
                    best = max(p + len(toks(one(j[k]))) for p, k in zip(spots, ("title", "employer", "dates")))
                    break
            if best is None:
                sys.exit(f"ERROR: title, employer and dates are not together in the original, in this order of jobs: {j['title']!r}, "
                         f"{j['employer']!r}, {j['dates']!r}. Nothing was written")
            at = best
            for b in j.get("bullets", []):
                p = find(one(b), at, len(st))
                if p is None:
                    sys.exit(f"ERROR: this bullet does not follow {j['employer']!r} in the original, or is out of order: {one(b)[:70]!r}. "
                             "Nothing was written")
                at = p + len(toks(one(b)))
            j["_end"] = at
    # a job's bullets may not reach past the next job's header
    order = [j for s in d.get("sections", []) for j in s.get("jobs", [])]
    for a1, b1 in zip(order, order[1:]):
        heads = [i for i in range(len(st)) if find(one(b1["employer"]), i, i + 30) == i and find(one(b1["title"]), max(0, i - 30), i + 30) is not None
                 and find(one(b1["dates"]), max(0, i - 30), i + 30) is not None]
        if heads and one(a1["employer"]) != one(b1["employer"]) and a1["_end"] > heads[0]:
            sys.exit(f"ERROR: a bullet under {a1['employer']!r} comes after {b1['employer']!r} in the original. Nothing was written")
    flat_used = " ".join(toks("\n".join(used)))
    left = [ln for ln in source.splitlines() if toks(ln) and " ".join(toks(ln)) not in flat_used]
    with zipfile.ZipFile(TEMPLATE / "master-resume.docx") as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zi.namelist():
            zo.writestr(n, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{W}"><w:body>{"".join(body)}<w:sectPr>'
                           '<w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1080" w:right="1440" w:bottom="1080" w:left="1440" w:header="720" '
                           'w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>' if n == "word/document.xml" else zi.read(n))
    print(json.dumps({"out": a.out, "original_lines_not_found_whole_in_the_rebuild": left}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("text")
    p.add_argument("--docx", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(f=cmd_text)
    p = s.add_parser("build")
    p.add_argument("--json", required=True)
    p.add_argument("--source-text", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(f=cmd_build)
    a = ap.parse_args()
    a.f(a)
