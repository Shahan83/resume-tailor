"""
extract_text.py - visible text per section of a .docx

Usage:
  python lib/extract_text.py <resume.docx> [--structured] [--out file.json]

Always prefer --out to shell redirection, which can change the encoding on Windows.

Output: {"headline": "...", "roles": [{"key", "header", "group"}], "groups": {...}, "sections": {...}}
With --structured each section is a list of {"ordinal", "text"}. `groups` is the writer/verifier
grouping and already omits sections this resume does not have. `editable` lists the only ordinals an
operation may touch in each section.
"""
import argparse
import json
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "office"))
sys.path.insert(0, str(Path(__file__).parent))

import locate
import unpack


def extract(docx_path: str, structured: bool = False) -> dict:
    tmp = tempfile.mkdtemp(prefix="rtt_extract_")
    try:
        unpack.unpack(docx_path, tmp)
        doc_xml = str(Path(tmp) / "word" / "document.xml")
        info = locate.analyse(doc_xml)
        paras = list(ET.parse(doc_xml).getroot().find(locate._tag("body")))
        text = lambda i: locate.text_of(paras[i]).strip()

        sections = {}
        for key, indices in info["map"].items():
            if key == "header":
                continue
            rows = [{"ordinal": o, "text": text(i)} for o, i in enumerate(indices)]
            sections[key] = rows if structured else "\n".join(r["text"] for r in rows if r["text"])

        roles = info["roles"]
        groups = {
            "top": [k for k in ("title", "summary", "skills") if k in sections],
            "recent": [r["key"] for r in roles if r["group"] == "recent"],
            "earlier": [r["key"] for r in roles if r["group"] == "earlier"]
                       + [k for k in ("projects",) if k in sections],
        }
        return {"headline": text(info["map"]["title"][0]) if "title" in info["map"] else "",
                "roles": roles, "groups": {k: v for k, v in groups.items() if v},
                "loose_tables": info["loose_tables"], "editable": info["editable"],
                "stray": info["stray"], "content_controls": info["content_controls"], "unread_share": round(info["unread_share"], 4), "sections": sections}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("docx")
    ap.add_argument("--structured", action="store_true")
    ap.add_argument("--out", help="write JSON here as UTF-8")
    args = ap.parse_args()
    out = json.dumps(extract(args.docx, args.structured), indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(out)
