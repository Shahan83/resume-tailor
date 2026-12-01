"""
fix_namespaces.py - restore namespace declarations ElementTree drops from <w:document>

ElementTree omits declarations it thinks are unused, while mc:Ignorable still names them, and Word then
reports the file as corrupted. This ADDS the missing declarations. It never removes or replaces any.
apply_ops.py calls it automatically.

Usage: python lib/fix_namespaces.py --source <master.docx> --docx <output.docx>
"""
import argparse
import os
import re
import shutil
import tempfile
import zipfile

ROOT_RE = re.compile(r"<w:document\b[^>]*>")


def fix(source: str, docx: str) -> list:
    with zipfile.ZipFile(source) as z:
        src_root = ROOT_RE.search(z.read("word/document.xml").decode("utf-8")).group(0)
    with zipfile.ZipFile(docx) as zin:
        xml = zin.read("word/document.xml").decode("utf-8")
        root = ROOT_RE.search(xml).group(0)
        have = set(re.findall(r"xmlns:(\w+)=", root))
        add = [(p, u) for p, u in re.findall(r'xmlns:(\w+)="([^"]*)"', src_root) if p not in have]
        ign = re.search(r'\bmc:Ignorable="[^"]*"', src_root)
        extra = "".join(f' xmlns:{p}="{u}"' for p, u in add)
        if ign and "mc:Ignorable=" not in root:
            extra += " " + ign.group(0)
        fixed = xml.replace(root, root[:-1] + extra + ">", 1)
        fd, tmp = tempfile.mkstemp(suffix=".docx")
        os.close(fd)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in sorted(zin.namelist(), key=lambda x: x != "[Content_Types].xml"):
                zout.writestr(n, fixed.encode("utf-8") if n == "word/document.xml" else zin.read(n))
    shutil.move(tmp, docx)
    return [p for p, _ in add]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--docx", required=True)
    a = ap.parse_args()
    print("declarations restored:", fix(a.source, a.docx) or "none needed")
