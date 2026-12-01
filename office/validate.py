"""validate.py — verify a .docx is structurally valid"""
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

REQUIRED_PARTS = [
    "[Content_Types].xml",
    "word/document.xml",
    "word/_rels/document.xml.rels",
]


def validate(docx_path: str) -> tuple[bool, list[str]]:
    path = Path(docx_path)
    errors = []
    if not path.exists():
        return False, [f"File not found: {path}"]
    if not zipfile.is_zipfile(path):
        return False, ["Not a valid zip/docx file"]
    with zipfile.ZipFile(path, "r") as z:
        names = z.namelist()
        for part in REQUIRED_PARTS:
            if part not in names:
                errors.append(f"Missing required part: {part}")
        if not errors:
            for part in [n for n in names if n.endswith((".xml", ".rels"))]:
                try:
                    with z.open(part) as f:
                        ET.parse(f)
                except ET.ParseError as e:
                    errors.append(f"{part} parse error: {e}")
            root = z.read("word/document.xml").decode("utf-8")[:20000]
            ign = re.search(r'mc:Ignorable="([^"]*)"', root)
            for p in (ign.group(1).split() if ign else []):
                if f"xmlns:{p}=" not in root:
                    errors.append(f"mc:Ignorable names undeclared prefix {p}")
    return len(errors) == 0, errors


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: validate.py <file.docx>")
    ok, errs = validate(sys.argv[1])
    if ok:
        print("VALID")
    else:
        print("INVALID")
        for e in errs:
            print(f"  {e}")
        sys.exit(1)
