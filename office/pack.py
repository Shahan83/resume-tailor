"""pack.py — repack an unpacked directory back into a .docx"""
import sys
import zipfile
import shutil
from pathlib import Path


def pack(input_dir: str, output_docx: str, original_docx: str = None) -> None:
    src = Path(input_dir)
    out = Path(output_docx)
    if not src.exists():
        sys.exit(f"ERROR: {src} not found")
    out.parent.mkdir(parents=True, exist_ok=True)
    # Write zip with deflate compression (same as Office produces)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src.rglob("*")):
            if f.is_file():
                arcname = f.relative_to(src).as_posix()
                # [Content_Types].xml and relationships must be stored, not deflated
                if arcname in ("[Content_Types].xml",) or arcname.endswith(".rels"):
                    z.write(f, arcname, compress_type=zipfile.ZIP_STORED)
                else:
                    z.write(f, arcname)
    # Basic sanity: re-open and check [Content_Types].xml present
    with zipfile.ZipFile(out, "r") as z:
        names = z.namelist()
    if "[Content_Types].xml" not in names:
        sys.exit("ERROR: packed file missing [Content_Types].xml")
    if "word/document.xml" not in names:
        sys.exit("ERROR: packed file missing word/document.xml")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("Usage: pack.py <input_dir> <output.docx> [original.docx]")
    original = sys.argv[3] if len(sys.argv) > 3 else None
    pack(sys.argv[1], sys.argv[2], original)
    print(f"Packed to {sys.argv[2]}")
