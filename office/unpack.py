"""unpack.py — extract a .docx (zip) into a directory"""
import sys
import zipfile
import shutil
from pathlib import Path


def unpack(docx_path: str, output_dir: str) -> None:
    docx = Path(docx_path)
    out = Path(output_dir)
    if not docx.exists():
        sys.exit(f"ERROR: {docx} not found")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    with zipfile.ZipFile(docx, "r") as z:
        z.extractall(out)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("Usage: unpack.py <source.docx> <output_dir>")
    unpack(sys.argv[1], sys.argv[2])
    print(f"Unpacked to {sys.argv[2]}")
