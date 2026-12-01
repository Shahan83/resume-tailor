"""
doctor.py - preflight. Run before every tailoring session. Exits 1 if anything would mislead the run.

Usage: python lib/doctor.py
"""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import extract_text
import kb as kbstore
from template_manifest import MANIFEST
from config import CONFIG, DATA, ROOT, TEMPLATE, TOKEN

NEEDED = ["master-resume.docx", "config.json", "profile.md"]
OPTIONAL = ["candidate-rules.md", "kb/career-kb.md", "kb/signature-work.md", "kb/market-intelligence.md",
            "kb/decisions.md", "bank/master-bank.md"]
blocks, warns = [], []


def text_of(p):
    return p.read_text(encoding="utf-8-sig")


def check_files():
    if not DATA.exists():
        blocks.append("my-data/ does not exist. Run: python setup.py")
        return False
    for rel in NEEDED:
        f = DATA / rel
        if not f.exists():
            blocks.append(f"my-data/{rel} is missing. Run: python setup.py")
        elif f.read_bytes() == (TEMPLATE / rel).read_bytes() and rel != "config.json":
            blocks.append(f"my-data/{rel} is still the blank template. Fill it in.")
        elif f.suffix == ".md":
            m = TOKEN.search(text_of(f))
            if m:
                blocks.append(f"my-data/{rel} still contains {m.group()!r}. Fill it in or delete that line.")
    for rel in OPTIONAL:
        f = DATA / rel
        if f.exists() and TOKEN.search(text_of(f)):
            blocks.append(f"my-data/{rel} still holds template text. Fill it in, or delete the file if you do not need it.")
    kb = DATA / "kb" / "career-kb.md"
    body = re.sub(r"<!--.*?-->|^#[^\n]*$", "", text_of(kb) if kb.exists() else "", flags=re.S | re.M).strip()
    facts = kbstore.load()
    pending = sum(e["status"] == "pending" for e in facts)
    if pending:
        warns.append(f"{pending} facts are waiting for your confirmation. They are not used until then: python lib/kb.py review")
    if not body and not any(e["status"] == "confirmed" for e in facts):
        warns.append("No facts beyond the resume yet. Run /resume-setup in Claude Code to add some. Without them the tool can only reword.")
    prof = DATA / "profile.md"
    if prof.exists() and prof.read_bytes() != (TEMPLATE / "profile.md").read_bytes():
        t = text_of(prof)
        for field in ("TARGET_BAND", "HOME_LOCATION"):
            m = re.search(rf"{field}:[ \t]*([^\n]*)", t)
            if not m or len(re.sub(r"\W", "", m.group(1))) < 2 or re.match(r"\s*[\[<{]", m.group(1)):
                blocks.append(f"my-data/profile.md needs a {field} line with your answer.")
        if re.search(r"\b0{1,3}[,.]000\b|^\s*-?\s*\w+:\s*[\[<{]", t, re.M):
            blocks.append("my-data/profile.md still holds a stand-in value (000,000 or a bracketed token).")
    if TOKEN.search(json.dumps(CONFIG)):
        blocks.append("my-data/config.json still contains a <token>.")
    m = DATA / "master-resume.docx"
    return m.exists() and m.read_bytes() != (TEMPLATE / "master-resume.docx").read_bytes()


def check_templates():
    for rel, want in MANIFEST.items():
        f = ROOT / rel
        data = f.read_bytes() if f.exists() else b""
        if f.suffix != ".docx":
            data = data.replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != want:
            blocks.append(f"{rel} was changed. Git tracks that file, so personal data in it could be published. Move your "
                          "text to the matching file in my-data/, then run: git checkout -- templates examples")
    for d in (ROOT / "templates", ROOT / "examples"):
        for f in d.rglob("*"):
            rel = f.relative_to(ROOT).as_posix()
            if f.is_file() and rel not in MANIFEST and f.name != ".DS_Store":
                blocks.append(f"{rel} does not belong there. Move it to my-data/.")


def check_resume(path):
    try:
        info = extract_text.extract(str(path), structured=True)
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8")
    except (Exception, SystemExit) as e:
        blocks.append(f"master-resume.docx could not be read ({e}). Save it from Word as .docx.")
        return None
    secs = info["sections"]
    if not any(k for k in secs if k != "title"):
        blocks.append("No section titles found. Give each section title the Heading 1 style.")
    if "experience" not in secs:
        blocks.append("No experience section found. Title it Experience, Employment or Work History, in Heading 1.")
    elif not info["roles"]:
        blocks.append("No jobs recognised under experience. See \"Resume layout\" in README.md.")
    loose = [p["text"] for p in secs.get("experience", []) if p["text"]]
    if loose and info["roles"]:
        warns.append(f"{len(loose)} lines under experience belong to no job, starting {loose[0][:50]!r}.")
    for r in info["roles"]:
        n = len(info["editable"][r["key"]])
        if n == 0:
            blocks.append(f"Job {r['key']} ({r['header'][:60]}) has no bullets. Use Word's own bullet list, not typed dots.")
        if n > 15:
            warns.append(f"{r['key']} has {n} bullets. Check that two jobs were not merged.")
    for t in info["stray"]:
        blocks.append(f"Plain text after a job's bullets: {t[:60]!r}. If it starts a new job, give it one of the job "
                      "headers in README.md. If it is a bullet, put it in the bullet list.")
    if info["unread_share"] > 0.02:
        blocks.append(f"{info['unread_share']:.0%} of the text cannot be read. It is inside a table, text box or content "
                      "control. Move it into normal paragraphs.")
    if CONFIG.get("headline") and "title" not in secs:
        blocks.append("\"headline\" in config.json does not match any line above the first section.")
    if info["content_controls"]:
        blocks.append("Part of the resume sits in a Word content control and would be ignored. In Word, right click it and "
                      "choose Remove Content Control.")
    for r in info["roles"]:
        for p in info["sections"][r["key"]]:
            if p["ordinal"] in info["editable"][r["key"]] and re.search(
                    r"\b(?:19|20)\d\d\s*(?:-|–|to)\s*(?:(?:19|20)\d\d|now|present|current)\s*$", p["text"], re.I):
                warns.append(f"This bullet looks like a job header: {p['text'][:60]!r}. If it is one, take it out of the bullet list.")
    if path.parent == DATA:
        lost = kbstore.orphans({r["header"] for r in info["roles"]})
        if lost:
            warns.append(f"{len(lost)} saved facts belong to a job header that is no longer on the resume, so they cannot be used. If the "
                         "header was only edited, run: python lib/kb.py retenure --ids " + ",".join(e["id"] for e in lost) + " --tenure role-N")
    if info["loose_tables"]:
        blocks.append("Text inside a table would be ignored. Move it out of the table.")
    if "<w:txbxContent" in xml:
        blocks.append("Text inside a text box would be ignored. Move it into the page.")
    for k in ("summary", "skills"):
        if k not in secs:
            warns.append(f"No {k} section found. It will be skipped.")
    m = TOKEN.search(json.dumps(secs, ensure_ascii=False))
    if m:
        blocks.append(f"master-resume.docx still contains {m.group()!r}.")
    return info


def show(info):
    if not info:
        return
    secs = info["sections"]
    print("Jobs found:")
    for r in info["roles"]:
        print(f"  {r['key']}: {r['header']}")
    print("Headline:", repr(info["headline"]) + ", will be edited" if info["headline"] else
          "not set, so nothing above the first section is edited (set \"headline\" in config.json to change that)")
    print("Sections:", ", ".join(k for k in secs if not k.startswith("role-")))


if __name__ == "__main__":
    check_templates()
    if not CONFIG:
        blocks.append("config.json is missing. Run: python setup.py")
    if check_files():
        show(check_resume(DATA / "master-resume.docx"))
    for w in warns:
        print("WARN ", w)
    for b in blocks:
        print("BLOCK", b)
    print("NOT READY" if blocks else "READY")
    sys.exit(1 if blocks else 0)
