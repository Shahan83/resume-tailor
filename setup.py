"""
setup.py - first run only. Copies the placeholder files in templates/my-data into my-data/.

my-data/ is gitignored, so anything you put there stays on your machine. Existing files are never
overwritten, so it is safe to run again.

Usage: python setup.py
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "templates" / "my-data"
DST = ROOT / "my-data"


def main():
    created = kept = 0
    for f in sorted(SRC.rglob("*")):
        if not f.is_file():
            continue
        target = DST / f.relative_to(SRC)
        if target.exists():
            kept += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, target)
        created += 1
    (ROOT / "output").mkdir(exist_ok=True)
    print(f"Created {created} files in my-data/, kept {kept} existing.")
    print("Next: run claude in this folder and type /resume-setup. Or fill in my-data/ by hand and run: python lib/doctor.py")


if __name__ == "__main__":
    main()
