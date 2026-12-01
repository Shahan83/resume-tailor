"""
locate.py - map section keys to paragraph indices in document.xml

Section titles must use the Heading 1 style. Recognised titles become the keys summary, skills,
experience, projects and education. Any other title becomes a key made from its first word. A repeated
title gets a numeric suffix (skills, skills-2), it never replaces the first one.

Jobs inside the experience section become role-1, role-2 and so on, in document order. Supported job
headers:
  1. a bold title line, then a company + tab + dates line
  2. one bold line containing " | "
  3. one bold line containing a tab, optionally followed by a second line containing a tab
  4. a Heading 2 or Heading 3 line, optionally followed by a line containing a tab
Ordinal 0 of a role is the last header line. Earlier header lines are not addressable at all.

`editable` lists the only ordinals any operation may touch: bullets in the document's own list formatting
inside a role, text lines of the summary, skills lines and project lines. The headline is editable only if
its exact text is set as "headline" in my-data/config.json, because a name or an address can sit in the
same position. Everything else is read only.
"""
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import CONFIG

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

HEADING_WORDS = [
    # first, so "Skills and Education" is protected rather than editable
    ("education", ("education", "academic", "qualification", "certif", "licen", "degree", "award")),
    ("skills", ("skill", "competenc", "technologies", "expertise")),
    ("experience", ("experience", "employment", "work history", "career history",
                    "professional background", "professional history")),
    ("summary", ("summary", "profile", "objective", "about")),
    ("projects", ("project",)),
]
YEAR_RE = re.compile(r"\b(?:19|20)\d\d\b")
DEGREE_RE = re.compile(r"\b(?:degree|diploma|certif\w*|licen[cs]\w*|bachelor\w*|master'?s|ph\.?d|"
                       r"b\.?sc|m\.?sc|b\.?a|m\.?a|mba|university|college|certified|chartered|registered)\b", re.I)
BULLET_CHARS = "•·▪◦‣–—-*"
CONTACT_RE = re.compile(r"@|https?://|www\.|linkedin|github\.com|(?:\d[\s().-]?){7,}", re.I)


def _tag(local: str) -> str:
    return f"{{{W}}}{local}"


def style_of(para) -> str:
    ps = para.find(f"{_tag('pPr')}/{_tag('pStyle')}")
    return (ps.get(_tag("val"), "") if ps is not None else "").replace(" ", "").lower()


def text_of(para) -> str:
    out = []
    for r in para.iter(_tag("r")):
        for c in r:
            if c.tag == _tag("t"):
                out.append(c.text or "")
            elif c.tag in (_tag("br"), _tag("cr")):
                out.append("\n")
            elif c.tag == _tag("tab"):
                out.append("\t")
            elif c.tag == _tag("noBreakHyphen"):
                out.append("-")
            elif c.tag == _tag("sym"):
                out.append("?")
    return "".join(out)


def display(para) -> str:
    """Text with tabs shown as ' | ', for messages only."""
    out = []
    for r in para.iter(_tag("r")):
        for c in r:
            out.append(" | " if c.tag == _tag("tab") else (c.text or "") if c.tag == _tag("t") else "")
    return "".join(out).replace("\t", " | ").strip()


def is_bold(para) -> bool:
    for r in para.iter(_tag("r")):
        if not "".join(t.text or "" for t in r.findall(_tag("t"))).strip():
            continue
        b = r.find(f"{_tag('rPr')}/{_tag('b')}")
        return b is not None and b.get(_tag("val"), "1") not in ("0", "false")
    return False


def is_list(para) -> bool:
    return para.find(f"{_tag('pPr')}/{_tag('numPr')}") is not None or "list" in style_of(para)


def has_tab(para) -> bool:
    return "\t" in text_of(para)


def heading_key(text: str) -> str:
    t = text.strip().lower()
    for key, stems in HEADING_WORDS:
        if any(s in t for s in stems):
            return key
    return re.sub(r"[^a-z0-9]+", "", t.split()[0]) or "section"


def _is_heading1(el) -> bool:
    return style_of(el) == "heading1" and bool(text_of(el).strip())


def analyse(document_xml_path: str) -> dict:
    """-> {"map": {key: [body indices]}, "roles": [{"key", "header", "group"}], "loose_tables": int}"""
    body = ET.parse(document_xml_path).getroot().find(_tag("body"))
    if body is None:
        sys.exit("ERROR: no <w:body> found in document.xml")
    els = list(body)
    smap, roles = {}, []

    def new_key(base):
        key, n = base, 2
        while key in smap:
            key, n = f"{base}-{n}", n + 1
        smap[key] = []
        return key

    def para(i):
        return els[i] if i < len(els) and els[i].tag == _tag("p") else None

    def is_header_start(i):
        p = para(i)
        t = text_of(p).strip()
        if not t or is_list(p) or t[0] in BULLET_CHARS:
            return False
        if style_of(p) in ("heading2", "heading3"):
            return True
        if not is_bold(p):
            return False
        nxt = para(i + 1)
        return "|" in t or has_tab(p) or (nxt is not None and not is_list(nxt) and has_tab(nxt)
                                          and not _is_heading1(nxt))

    section = role = None
    in_exp = False
    i = 0
    while i < len(els):
        p = para(i)
        if p is None:
            i += 1
            continue
        if _is_heading1(p):
            base = heading_key(text_of(p))
            section = new_key(base)
            in_exp, role = base == "experience", None
        elif section is None:
            smap.setdefault("header", []).append(i)
            t, want = text_of(p).strip(), CONFIG.get("headline", "").strip()
            if want and t.casefold() == want.casefold() and "title" not in smap and not CONTACT_RE.search(t):
                smap["title"] = [i]
        elif in_exp and is_header_start(i):
            last, lines = i, [display(p)]
            while True:
                nxt = para(last + 1)
                if (nxt is None or is_list(nxt) or _is_heading1(nxt) or not has_tab(nxt)
                        or text_of(nxt).strip()[:1] in BULLET_CHARS):
                    break
                last += 1
                lines.append(display(nxt))
                if len(lines) == 2:
                    break
            role = new_key(f"role-{len(roles) + 1}")
            roles.append({"key": role, "header": " / ".join(lines)})
            smap[role].append(last)
            i = last
        else:
            smap[role if (in_exp and role) else section].append(i)
        i += 1

    for n, r in enumerate(roles):
        r["group"] = "recent" if n < 3 else "earlier"
    tables = sum(1 for e in els if e.tag == _tag("tbl")
                 and "".join(t.text or "" for t in e.iter(_tag("t"))).strip())
    editable, stray = {}, []
    for key, idx in smap.items():
        ps = [els[i] for i in idx]
        tx = [text_of(p).strip() for p in ps]
        if key.startswith("role-"):
            ok = [o for o, p in enumerate(ps) if o > 0 and tx[o] and is_list(p)]
            # header lines may follow ordinal 0, but plain text after the first bullet is a layout we cannot trust
            stray += [tx[o] for o in range(1, len(ps)) if tx[o] and o not in ok and (not ok or o > ok[0] or is_bold(ps[o]))]
        elif key == "summary":
            ok = [o for o, t in enumerate(tx) if t and not CONTACT_RE.search(t) and not DEGREE_RE.search(t)]
        elif re.fullmatch(r"skills(-\d+)?", key):
            ok = [o for o, t in enumerate(tx) if t and not DEGREE_RE.search(t) and not YEAR_RE.search(t)]
        elif re.fullmatch(r"projects(-\d+)?", key):
            ok = [o for o, p in enumerate(ps) if tx[o] and not has_tab(p) and not YEAR_RE.search(tx[o]) and not DEGREE_RE.search(tx[o]) and (is_list(p) or (not is_bold(p) and len(tx[o]) >= 40))]
        elif key == "title":
            ok = [0]
        else:
            ok = []
        editable[key] = ok

    count = lambda root: sum(len((t.text or "").strip()) for t in root.iter(_tag("t")))
    total = count(body)
    seen = sum(count(els[i]) for i in range(len(els)) if els[i].tag == _tag("p")
               and not any(True for _ in els[i].iter(_tag("txbxContent"))))
    return {"map": smap, "roles": roles, "loose_tables": tables, "editable": editable, "stray": stray,
            "content_controls": sum(1 for e in els if e.tag == _tag("sdt") and count(e)),
            "unread_share": 0 if not total else 1 - seen / total}


def build_map(document_xml_path: str) -> dict:
    return analyse(document_xml_path)["map"]


def resolve_section(section_key: str, section_map: dict) -> list:
    """Exact key only. A near miss must fail rather than edit the wrong section."""
    return section_map.get((section_key or "").lower().strip(), [])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: locate.py <document.xml>")
    print(json.dumps(analyse(sys.argv[1]), indent=2, ensure_ascii=False))
