"""Regression tests. Standard library only. Runs on a temporary copy, never on your my-data."""
import json
import os
import shutil
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="rtt_test_"))
REPO = TMP / "repo"
shutil.copytree(ROOT, REPO, ignore=shutil.ignore_patterns("my-data", "output", ".git", "__pycache__", ".*"))
shutil.copytree(ROOT / "templates", REPO / "templates", dirs_exist_ok=True)
sys.dont_write_bytecode = True
sys.path[:0] = [str(REPO / "lib"), str(REPO / "office")]
import apply_ops, ats_coverage, extract_text, fact_ledger, linter, locate, normalize_ops, validate  # noqa: E402

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
SRC = REPO / "examples" / "filled" / "master-resume.docx"
_n = 0


def p(t="", style="", bold=False, li=False, tab="", raw=""):
    pp = (f'<w:pStyle w:val="{style}"/>' if style else "") + ('<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' if li else "")
    b = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return (f"<w:p><w:pPr>{pp}</w:pPr>" + (f"<w:r>{b}<w:t>{t}</w:t></w:r>" if t else "")
            + (f"<w:r>{b}<w:tab/><w:t>{tab}</w:t></w:r>" if tab else "") + raw + "</w:p>")


def build(*body, root=W):
    global _n
    _n += 1
    f = TMP / f"d{_n}.docx"
    with zipfile.ZipFile(SRC) as zi, zipfile.ZipFile(f, "w") as zo:
        for n in zi.namelist():
            zo.writestr(n, f'<?xml version="1.0" encoding="UTF-8"?><w:document {root}><w:body>{"".join(body)}<w:sectPr/></w:body></w:document>'
                        if n == "word/document.xml" else zi.read(n))
    return f


def texts(f, key):
    return [x["text"] for x in extract_text.extract(str(f), True)["sections"][key]]


def run(ops, src=SRC):
    global _n
    _n += 1
    out = TMP / f"o{_n}.docx"
    r = apply_ops.apply_operations(str(src), ops, str(out))
    assert validate.validate(str(out))[0], validate.validate(str(out))
    return r, out


def op(kind, section="role-1", o=None, **k):
    return {"op": kind, "section": section, ("after_ordinal" if kind == "insert_bullet" else "para_ordinal"): o, **k}


class Apply(unittest.TestCase):
    def setUp(self):
        self.s = texts(SRC, "role-1")

    def test_two_deletes_hit_the_right_bullets(self):
        for order in ((1, 2), (2, 1)):
            src = build(p("N"), p("a@b.co"), p("Experience", "Heading1"), p("T", bold=True), p("C", tab="2020"),
                        *[p(x, li=True) for x in ("Aa.", "Bb.", "Cc.", "Dd.", "Ee.")])
            _, f = run([op("delete_bullet", o=o) for o in order], src)
            self.assertEqual(texts(f, "role-1")[1:], ["Cc.", "Dd.", "Ee."])

    def test_two_inserts(self):
        _, f = run([op("insert_bullet", o=1, new="Aaa."), op("insert_bullet", o=2, new="Bbb.")])
        self.assertEqual(texts(f, "role-1"), [self.s[0], self.s[1], "Aaa.", self.s[2], "Bbb.", self.s[3]])

    def test_inserts_at_same_anchor_keep_order(self):
        _, f = run([op("insert_bullet", o=1, new="Aaa."), op("insert_bullet", o=1, new="Bbb.")])
        self.assertEqual(texts(f, "role-1")[1:4], [self.s[1], "Aaa.", "Bbb."])

    def test_delete_and_insert(self):
        _, f = run([op("delete_bullet", o=1), op("insert_bullet", o=3, new="Aaa.")])
        self.assertEqual(texts(f, "role-1"), [self.s[0], self.s[2], self.s[3], "Aaa."])

    def test_insert_after_deleted_bullet(self):
        _, f = run([op("delete_bullet", o=2), op("insert_bullet", o=2, new="Aaa.")])
        self.assertEqual(texts(f, "role-1"), [self.s[0], self.s[1], "Aaa.", self.s[3]])

    def test_delete_and_reorder(self):
        r, f = run([op("delete_bullet", o=1), {"op": "reorder_bullets", "section": "role-1", "new_order": [2, 1, 0]}])
        self.assertFalse(r["failed"])
        self.assertEqual(texts(f, "role-1"), [self.s[0], self.s[3], self.s[2]])

    def test_other_roles_untouched(self):
        _, f = run([op("delete_bullet", o=1), op("insert_bullet", o=2, new="Aaa.")])
        for k in ("role-2", "role-3", "skills", "education"):
            self.assertEqual(texts(f, k), texts(SRC, k))

    def test_protected(self):
        bad = [op("replace_para", o=0, new="X"), op("delete_bullet", o=0), op("replace_para", "education", 0, new="PhD"),
               op("replace_para", "title", 0, new="X"), op("replace_para", "header", 0, new="X"), op("set_bold", o=0, spans=[[0, 2]]),
               op("replace_para", "role", 1, new="X"), op("delete_bullet", "summary", 0)]
        r, f = run(bad)
        self.assertEqual(len(r["failed"]), len(bad))
        self.assertEqual(extract_text.extract(str(f)), extract_text.extract(str(SRC)))

    def test_filler_text_refused(self):
        for t in ("No change needed.", "PLACEHOLDER", "<Job title>", "  "):
            r, _ = run([op("replace_para", o=1, new=t)])
            self.assertEqual(len(r["failed"]), 1, t)

    def test_stale_old_text_refused(self):
        r, _ = run([op("replace_text", o=1, old="something else", new="X")])
        self.assertEqual(len(r["failed"]), 1)

    def test_bold_line_stays_bold(self):
        f = build(p("N"), p("a@b.co"), p("Skills", "Heading1"), p("One, Two", bold=True), p("Plain"))
        _, o = run([op("replace_para", "skills", 0, new="One, Three"), op("replace_para", "skills", 1, new="Other")], f)
        self.assertEqual(zipfile.ZipFile(o).read("word/document.xml").count(b"<w:b />"), 1)

    def test_set_bold_is_exact_and_once(self):
        _, o = run([op("set_bold", o=2, spans=[[0, 9]])])
        x = zipfile.ZipFile(o).read("word/document.xml").decode()
        self.assertIn("<w:b /><w:bCs /></w:rPr><w:t xml:space=\"preserve\">Scheduled</w:t>", x)
        self.assertEqual(texts(o, "role-1"), self.s)

    def test_link_and_image_paragraphs_refused(self):
        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        f = build(p("N"), p("a@b.co", raw=f'<w:r><w:drawing><a:x xmlns:a="{a}"/></w:drawing></w:r>'), p("Experience", "Heading1"),
                  p("T", bold=True), p("C", tab="2020"), p("See ", li=True, raw="<w:hyperlink><w:r><w:t>site</w:t></w:r></w:hyperlink>"), p("Two", li=True))
        r, o = run([op("replace_para", o=1, new="X"), op("replace_para", o=2, new="Y")], f)
        self.assertEqual(len(r["failed"]), 1)
        self.assertEqual(texts(o, "role-1")[1:], ["See site", "Y"])

    def test_ignorable_prefixes_survive(self):
        root = (W + ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
                    ' xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" mc:Ignorable="w14"')
        f = build(p("N"), p("a@b.co"), p("Experience", "Heading1"), p("T", bold=True), p("C", tab="2020"), p("One", li=True), root=root)
        run([op("replace_para", o=1, new="X")], f)


class Layouts(unittest.TestCase):
    def jobs(self, *body):
        return extract_text.extract(str(build(p("N"), p("a@b.co"), *body)), True)

    def test_layouts(self):
        b = [p("One", li=True), p("Two", li=True)]
        for name, h in {
            "title then company tab": lambda n: [p("Title" + n, bold=True), p("Co" + n, tab="2020")],
            "single line pipe": lambda n: [p(f"Co{n} | Title | 2020", bold=True)],
            "single line tab": lambda n: [p("Title, Co" + n, bold=True, tab="2020")],
            "company tab then title tab": lambda n: [p("Co" + n, bold=True, tab="City"), p("Title", tab="2020")],
            "heading 2": lambda n: [p("Title, Co" + n, "Heading2")],
        }.items():
            for title in ("Experience", "Work History", "Employment", "Professional Background"):
                r = self.jobs(p(title, "Heading1"), *h("A"), *b, *h("B"), *b)
                self.assertEqual([x["key"] for x in r["roles"]], ["role-1", "role-2"], name)
                for k in ("role-1", "role-2"):
                    self.assertEqual([x["text"] for x in r["sections"][k]][1:], ["One", "Two"], name)

    def test_two_jobs_same_employer_not_merged(self):
        r = extract_text.extract(str(SRC), True)
        self.assertEqual(len(r["roles"]), 3)

    def test_contact_line_is_not_a_headline(self):
        self.assertNotIn("title", extract_text.extract(str(SRC))["sections"])
        for c in ("a@b.co | City", "+1 555 010 0199", "linkedin.com/in/x"):
            self.assertNotIn("title", extract_text.extract(str(build(p("N"), p(c), p("Skills", "Heading1"), p("X"))))["sections"])

    def test_bold_bullet_with_pipe_is_not_a_job(self):
        r = self.jobs(p("Experience", "Heading1"), p("T", bold=True), p("C", tab="2020"), p("Built A | B", bold=True, li=True))
        self.assertEqual(len(r["roles"]), 1)

    def test_repeated_headings_kept(self):
        r = self.jobs(p("Skills", "Heading1"), p("X"), p("Technical Skills", "Heading1"), p("Y"))
        self.assertEqual({"skills", "skills-2"} & set(r["sections"]), {"skills", "skills-2"})

    def test_profile_is_summary_and_groups_skip_absent(self):
        r = extract_text.extract(str(SRC), True)
        self.assertEqual(r["groups"], {"top": ["summary", "skills"], "recent": ["role-1", "role-2", "role-3"]})


class Protection(unittest.TestCase):
    """Nothing but bullets, summary, skills and project lines may ever change."""
    B = [p("One thing done.", li=True), p("Two things done.", li=True), p("Three things done.", li=True)]

    def attack(self, *body):
        """Try every op on every paragraph of every section. Returns the texts that disappeared."""
        f = build(*body)
        info = extract_text.extract(str(f), True)
        gone = set()
        rows = [(k, r) for k, v in [("header", [{"ordinal": i, "text": ""} for i in range(4)]), *info["sections"].items()] for r in v]
        before = zipfile.ZipFile(f).read("word/document.xml").decode()
        for kind in ("replace_para", "delete_bullet"):
            _, out = run([op(kind, k, r["ordinal"], new="HACKED") for k, r in rows], f)
            after = zipfile.ZipFile(out).read("word/document.xml").decode()
            gone |= {t for t in re.findall(r"<w:t[^>]*>([^<]+)", before) if f">{t}<" not in after}
        return gone

    def test_only_expected_text_can_change(self):
        for head in ([p("Kofi Example"), p("a@b.co")], [p(""), p("Kofi Example"), p("a@b.co")],
                     [p("CURRICULUM VITAE"), p("Kofi Example")], [p("Kofi Example"), p("12 High Street, Leeds")]):
            gone = self.attack(*head, p("Summary", "Heading1"), p("A calm worker."),
                               p("Experience", "Heading1"), p("Engineer", bold=True), p("Acme", tab="2021 - now"), *self.B,
                               p("Junior", "Heading2"), p("2010 - 2021"), *[p(t, li=True) for t in ("Four done.", "Five done.", "Six done.")],
                               p("Skills and Education", "Heading1"), p("BSc Computing, Leeds, 2021"),
                               p("Certifications", "Heading1"), p("First aid"),
                               p("Skills", "Heading1"), p("Python, Go"), p("Licence: forklift"), p("Diploma in care"))
            self.assertEqual(gone, {"A calm worker.", "One thing done.", "Two things done.", "Three things done.",
                                    "Four done.", "Five done.", "Six done.", "Python, Go"})

    def test_job_without_header_is_never_editable_and_is_reported(self):
        f = build(p("N"), p("a@b.co"), p("Experience", "Heading1"), p("T", bold=True), p("C", tab="2020"), *self.B,
                  p("Junior", bold=True), p("Contoso Ltd, 2019 - 2021"), p("Four done.", li=True))
        info = extract_text.extract(str(f), True)
        self.assertEqual(info["stray"], ["Junior", "Contoso Ltd, 2019 - 2021"])

    def test_bold_line_before_first_bullet_is_reported(self):
        f = build(p("N"), p("a@b.co"), p("Experience", "Heading1"), p("T", bold=True), p("Northwind", tab="2022"),
                  p("Junior", bold=True), p("Contoso Ltd, 2019 - 2021"), *self.B)
        self.assertIn("Junior", extract_text.extract(str(f), True)["stray"])

    def test_qualifications_outside_education(self):
        f = build(p("N"), p("a@b.co"), p("Summary", "Heading1"), p("BSc Computing, Leeds, first class."), p("A calm worker."),
                  p("Skills", "Heading1"), p("Registered Nurse, Oklahoma"), p("Python"),
                  p("Projects", "Heading1"), p("Won first prize at the Leeds regional hack day in 2022."))
        self.assertEqual({k: v for k, v in extract_text.extract(str(f), True)["editable"].items() if v}, {"summary": [1], "skills": [1]})

    def test_small_content_control_is_counted(self):
        f = build(p("N"), p("a@b.co"), p("Skills", "Heading1"), p("X" * 900), f'<w:sdt><w:sdtContent>{p("one")}</w:sdtContent></w:sdt>')
        self.assertEqual(extract_text.extract(str(f))["content_controls"], 1)

    def test_bad_text_and_spans(self):
        for o in (op("replace_para", o=1, new="A\nB"), op("replace_para", o=1, new="A\tB"), op("set_bold", o=1, spans=["a"]), op("set_bold", o=1)):
            r, _ = run([o])
            self.assertEqual(len(r["failed"]), 1, o)

    def test_headline_is_opt_in(self):
        f = build(p("N"), p("Calm Worker"), p("a@b.co"), p("Skills", "Heading1"), p("X"))
        self.assertNotIn("title", extract_text.extract(str(f))["sections"])
        locate.CONFIG["headline"] = "calm worker"
        try:
            _, o = run([op("replace_para", "title", 0, new="Steady Worker")], f)
            self.assertIn(b"Steady Worker", zipfile.ZipFile(o).read("word/document.xml"))
        finally:
            locate.CONFIG["headline"] = ""

    def test_unreadable_text_is_measured(self):
        for wrap in ("<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>", "<w:tbl><w:tr><w:tc>{}</w:tc></w:tr></w:tbl>"):
            f = build(p("N"), p("a@b.co"), p("Skills", "Heading1"), p("X"), wrap.format(p("A whole second job is in here")))
            self.assertGreater(extract_text.extract(str(f))["unread_share"], 0.02)

    def test_breaks_tabs_and_special_hyphens(self):
        for raw in ("<w:r><w:br/><w:t>b</w:t></w:r>", "<w:r><w:noBreakHyphen/><w:t>6</w:t></w:r>", "<w:r><w:tab/><w:t>b</w:t></w:r>",
                    '<w:r><w:footnoteReference w:id="1"/></w:r>'):
            f = build(p("N"), p("a@b.co"), p("Skills", "Heading1"), p("5", raw=raw))
            for o in (op("replace_para", "skills", 0, new="X"), op("set_bold", "skills", 0, spans=[[0, 1]])):
                r, _ = run([o], f)
                self.assertEqual(len(r["failed"]), 1, raw)
        f = build(p("N"), p("a@b.co"), p("Skills", "Heading1"), p("5", raw="<w:r><w:noBreakHyphen/><w:t>6 wards</w:t></w:r>"))
        self.assertEqual(texts(f, "skills"), ["5-6 wards"])

    def test_conflicting_and_malformed_ops(self):
        r, _ = run([op("replace_para", o=1, new="Aaa."), op("replace_para", o=1, new="Bbb."), op("delete_bullet", o=1), "junk", None,
                    {"op": "reorder_bullets", "section": "role-1", "new_order": "x"}, op("replace_para", o="1", new="C.")])
        self.assertEqual((len(r["applied"]), len(r["failed"])), (1, 6))

    def test_two_bullet_floor_and_projects(self):
        r, f = run([op("delete_bullet", o=o) for o in (1, 2, 3)])
        self.assertEqual(len(r["applied"]), 1)
        f = build(p("N"), p("a@b.co"), p("Projects", "Heading1"), p("Tool A", bold=True), p("A long enough description of what tool A does."))
        r, _ = run([op("delete_bullet", "projects", 0), {"op": "reorder_bullets", "section": "projects", "new_order": [0]},
                    op("replace_para", "projects", 0, new="X")], f)
        self.assertEqual(len(r["failed"]), 3)

    def test_stand_ins_refused_real_text_kept(self):
        from config import not_resume_text as bad
        for t in ("No change required.", "Unchanged", "Same as original.", "N/A", "TBD", "[metric]", "{{bullet}}", "Cut costs by XX%.", "<Job title>", "", "No edit", "Same", "...", "<new text>", "Cut costs by [X]%."):
            self.assertTrue(bad(t), t)
        for t in ("Drew charts with <canvas> in HTML.", "Kept stock levels unchanged through the move.", "Cut errors by 20%.", "Built a [beta] kiosk.", "Fitted size XX uniforms.", "Same day repairs for 40 sites."):
            self.assertFalse(bad(t), t)


class Normalize(unittest.TestCase):
    def test_rejections(self):
        s = extract_text.extract(str(SRC), True)
        ops, _, rep = normalize_ops.normalize(["role-1", "role-2"], [
            op("replace_para", o=1, new="No change needed."), op("replace_para", o=0, new="X"),
            op("replace_para", "role-9", 1, new="X"), op("replace_para", o=2, new="Good.")], s)
        self.assertEqual([o["new"] for o in ops], ["Good."])
        self.assertEqual(len(rep["errors"]), 3)


class Lint(unittest.TestCase):
    def types(self, *ops, **k):
        return [v["type"] for v in linter.lint(list(ops), **k)["violations"]]

    def test_ordinary_writing_passes(self):
        for t in ("Ran an evidence-based programme on a 28-bed ward, 2007-2011.", "Led cross functional planning of the annual plan.",
                  "Treated deep vein thrombosis cases.", "Cut non value added steps in 2019–2021."):
            self.assertEqual(self.types(op("replace_para", o=4, new=t)), [], t)

    def test_em_dash(self):
        self.assertIn("em_dash", self.types(op("replace_para", o=1, new="A \u2014 b")))

    def test_verb_check_sees_unchanged_neighbours_only_when_adjacent(self):
        s = extract_text.extract(str(SRC), True)
        self.assertIn("consecutive_verb", self.types(op("replace_para", o=1, new="Scheduled staff."), structured=s))
        self.assertEqual(self.types(op("replace_para", o=1, new="Trained staff."), structured=s), [])

    def test_summary_list(self):
        self.assertIn("summary_first_sentence_list", self.types(op("replace_para", "summary", 1, new="A, b, c, d, e.")))


class Ledger(unittest.TestCase):
    T = "Ward, Nurse, 2019 to 2021"

    def how(self, approved, fact, section="role-1", tenure=T):
        e = {"id": fact_ledger.fact_id(approved, "", "role-1", self.T), "fact": approved, "tenure": self.T}
        return fact_ledger.find_match(fact, section, tenure, [e])[1]

    def test_only_the_same_fact_counts_as_approved(self):
        a = "Cut falls from 11 to 4 a year on the ward"
        self.assertEqual(self.how(a, "cut falls  from 11 to 4 a year on the ward."), "same")
        for x, y in ((a, "Cut falls from 4 to 11 a year on the ward"), (a, "Did not cut falls from 11 to 4 a year on the ward"),
                     ("Reduced waiting by 40 minutes", "Reduced waiting to 40 minutes"), ("Promoted from analyst to manager", "Promoted from manager to analyst"),
                     ("Saved $4M", "Saved €4M"), ("Grew 5%", "Grew 5"), ("Used C", "Used C++"), ("Grew -5", "Grew 5"),
                     ("Did the audit, not the report", "Did the report, not the audit")):
            self.assertNotEqual(self.how(x, y), "same", y)
        self.assertNotEqual(self.how(a, a, section="role-2"), "same")
        self.assertNotEqual(self.how(a, a, tenure="Clinic, Manager, 2022 to now"), "same")

    def cli(self, script, *a, ok=True):
        r = subprocess.run([sys.executable, str(REPO / "lib" / script), *a], capture_output=True, text=True, encoding="utf-8", cwd=REPO)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout

    def fresh(self):
        shutil.rmtree(REPO / "my-data", ignore_errors=True)
        self.cli("../setup.py")
        shutil.copy(SRC, REPO / "my-data")
        (TMP / "st.json").write_text(json.dumps(extract_text.extract(str(SRC), True)), encoding="utf-8")

    def digest(self, facts):
        kb, sp, ex = (str(TMP / n) for n in ("kb.json", "sp.json", "ex.json"))
        Path(kb).write_text(json.dumps({"facts": facts}), encoding="utf-8")
        st = str(TMP / "st.json")
        split = json.loads(self.cli("fact_ledger.py", "split", "--kb-facts", kb, "--structured", st, "--out", sp))
        export = lambda: (self.cli("fact_ledger.py", "export", "--kb-facts", sp, "--structured", st, "--run", "r1", "--out", ex),
                          json.loads(Path(ex).read_text(encoding="utf-8")))[1]
        return split, export, sp

    def test_gate_end_to_end(self):
        self.fresh()
        split, export, sp = self.digest({"role-1": [{"fact": "Wrote the rota", "tenure": "A"}, {"fact": "Ran 6 audits", "tenure": "A", "locked": True}]})
        ids = [x["id"] for x in split["needs_confirmation"]]
        self.assertEqual(len(ids), 2)
        self.assertEqual(export()["facts"], {})
        self.cli("fact_ledger.py", "approve", "--kb-facts", sp, "--run", "t", "--ids", ids[0])
        self.assertEqual([f["fact"] for f in export()["facts"]["role-1"]], ["Wrote the rota"])
        shipped = TMP / "sh.json"
        shipped.write_text(json.dumps([{"id": ids[0], "section": "role-1", "phrasing": "Wrote the weekly rota."}]))
        self.assertIn('"updated": 1', self.cli("fact_ledger.py", "record", "--shipped", str(shipped), "--run", "u"))
        self.assertEqual(export()["facts"]["role-1"][0]["approved_phrasing"], "Wrote the weekly rota.")

    def add(self, quote, kind="did", tenure="role-1", ok=True, *extra):
        out = self.cli("kb.py", "add", "--kind", kind, "--tenure", tenure, "--quote", quote, *extra, ok=ok)
        return json.loads(out)["id"] if ok else None

    def test_kb_lifecycle(self):
        self.fresh()
        boot = json.loads(self.cli("kb.py", "bootstrap", "--resume", "my-data/master-resume.docx"))
        self.assertEqual((boot["copied_from_resume"], boot["jobs"]), (8, 3))
        self.assertEqual(json.loads(self.cli("kb.py", "bootstrap", "--resume", "my-data/master-resume.docx"))["copied_from_resume"], 0)
        for bad in ("yes", "ok, go ahead.", "Yes please, all", "both", "   ", "ran it", "TBD", "not sure"):
            self.add(bad, ok=False)
        self.add("I ran the rota for the team", tenure="role-9", ok=False)
        jd = TMP / "jd.md"
        jd.write_text("You will lead volunteer management across three sites every year.")
        self.cli("kb.py", "add", "--kind", "did", "--tenure", "role-1", "--quote", "I lead volunteer management across three sites", "--jd", str(jd), ok=False)
        a = self.add("I wrote the survey and read every reply.", "did", "role-1", True, "--part", "decided", "--run", "r1")
        self.assertEqual(self.add("i wrote the  survey and read every reply"), a)
        n = self.add("I have not written a grant application", "not_done", "general")
        s = self.add("Never name Riverton Primary School", "never_say", "general")
        old = self.add("I ran tours at the canal trust", "did", "other: Canal Trust, Guide, 2014")
        _, export, _ = self.digest({"role-3": [{"kb_id": a, "fact": "LED EVERYTHING", "tenure": "x"}], "role-2": [{"kb_id": old}, {"kb_id": "nope"}]})
        e = export()
        self.assertEqual((e["facts"], e["confirmed_negatives"], e["never_say"]), ({}, [], []))
        self.assertIn("4 pending", self.cli("kb.py", "review"))
        self.cli("kb.py", "confirm", "--ids", a + ",zzz", ok=False)
        self.assertEqual(export()["facts"], {})
        self.cli("kb.py", "confirm", "--ids", ",".join((a, n, s, old)))
        split, export, _ = self.digest({"role-3": [{"kb_id": a, "fact": "LED EVERYTHING", "tenure": "x"}], "role-2": [{"kb_id": old}, {"kb_id": "nope"}]})
        self.assertEqual(split["unusable_kb_ids"], [old, "nope"])
        self.assertEqual(split["needs_confirmation"], [])
        e = export()
        self.assertEqual(list(e["facts"]), ["role-1"])                       # routed by its job, not by the digest
        self.assertEqual([(f["fact"], f["part"]) for f in e["facts"]["role-1"]], [("I wrote the survey and read every reply.", "decided")])
        self.assertEqual(e["never_say"], ["Never name Riverton Primary School"])
        self.assertIn("grant", e["confirmed_negatives"][0]["gap"])
        # usable in the same run even if the digest predates it, not in other runs
        self.assertEqual(list(self.digest({})[1]()["facts"]), ["role-1"])
        md = (REPO / "my-data" / "kb" / "confirmed-facts.md").read_text(encoding="utf-8")
        self.assertIn(f"[kb:{a}]", md)
        sh = TMP / "sh2.json"
        sh.write_text(json.dumps([{"id": e["facts"]["role-1"][0]["id"], "section": "role-1", "phrasing": "Wrote a monthly teacher survey."}]))
        self.assertIn('"updated": 1', self.cli("fact_ledger.py", "record", "--shipped", str(sh), "--run", "r1"))
        self.assertEqual(export()["facts"]["role-1"][0]["approved_phrasing"], "Wrote a monthly teacher survey.")
        self.cli("kb.py", "drop", "--ids", a)
        self.assertEqual(export()["facts"], {})

    def test_kb_conflicts(self):
        self.fresh()
        a = self.add("I trained 16 volunteers for the lighthouse tour")
        self.cli("kb.py", "confirm", "--ids", a)
        b = self.add("I trained 30 volunteers for the lighthouse tour")
        self.assertIn("CONFLICT", self.cli("kb.py", "review"))
        self.cli("kb.py", "confirm", "--ids", b, ok=False)
        x = self.add("I painted the ship in the museum yard", tenure="role-2")
        self.cli("kb.py", "confirm", "--ids", x)
        self.cli("kb.py", "confirm", "--ids", b, "--supersede", x, ok=False)
        self.cli("kb.py", "confirm", "--ids", b, "--supersede", a)
        n = self.add("I have not trained volunteers", "not_done", "general")
        self.cli("kb.py", "confirm", "--ids", n, ok=False)

    def test_kb_general_facts_only_reach_summary_and_skills(self):
        self.fresh()
        g = self.add("I speak Welsh well enough to teach", tenure="general")
        self.cli("kb.py", "confirm", "--ids", g)
        self.assertEqual(list(self.digest({"skills": [{"kb_id": g}]})[1]()["facts"]), ["skills"])
        self.assertEqual(self.digest({"role-1": [{"kb_id": g}]})[1]()["facts"], {})
        o = self.add("I ran tours at the canal trust", tenure="other: Canal Trust, Guide, 2014")
        self.cli("kb.py", "confirm", "--ids", o)
        self.assertEqual(list(self.digest({"summary": [{"kb_id": o}], "role-1": []})[1]()["facts"]), ["summary"])

    def test_removed_bullet_never_returns(self):
        self.fresh()
        self.cli("kb.py", "bootstrap", "--resume", "my-data/master-resume.docx")
        store = json.loads((REPO / "my-data" / "kb" / "facts.json").read_text(encoding="utf-8"))
        e = next(x for x in store if x["quote"].startswith("Scheduled 210"))
        for step in ("on resume", "removed"):
            if step == "removed":
                _, out = run([op("delete_bullet", o=2)])
                shutil.copy(out, REPO / "my-data" / "master-resume.docx")
                self.assertIn('"retired_no_longer_on_resume": 1', self.cli("kb.py", "bootstrap", "--resume", "my-data/master-resume.docx"))
            split, export, _ = self.digest({"role-1": [{"kb_id": e["id"]}]})
            self.assertEqual((split["unusable_kb_ids"], export()["facts"]), ([e["id"]], {}), step)
            self.assertNotIn("Scheduled 210", (REPO / "my-data" / "kb" / "confirmed-facts.md").read_text(encoding="utf-8"))

    def test_bootstrap_refuses_untrusted_layout(self):
        self.fresh()
        B = [p("One.", li=True), p("Two.", li=True)]
        bad = build(p("N"), p("a@b.co"), p("Experience", "Heading1"), p("T", bold=True), p("C", tab="2020"), *B,
                    p("Junior", bold=True), p("Elm School, 2019 - 2021"), *B)
        shutil.copy(bad, REPO / "my-data" / "master-resume.docx")
        self.cli("kb.py", "bootstrap", "--resume", "my-data/master-resume.docx", ok=False)
        self.assertFalse((REPO / "my-data" / "kb" / "facts.json").exists())

    def test_dropped_fact_does_not_revive_as_plain_text(self):
        self.fresh()
        a = self.add("I wrote the monthly visitor survey myself")
        self.cli("kb.py", "confirm", "--ids", a)
        fact = {"fact": "I wrote the monthly visitor survey myself", "tenure": extract_text.extract(str(SRC))["roles"][0]["header"]}
        split, _, sp = self.digest({"role-1": [fact]})
        self.cli("fact_ledger.py", "approve", "--kb-facts", sp, "--run", "t", "--ids", split["needs_confirmation"][0]["id"])
        self.assertEqual(len(self.digest({"role-1": [fact]})[1]()["facts"]), 1)
        self.cli("kb.py", "drop", "--ids", a)
        split, export, _ = self.digest({"role-1": [fact]})
        self.assertEqual((len(split["needs_confirmation"]), export()["facts"]), (1, {}))

    def test_never_say_terms_are_blocked_by_script(self):
        self.fresh()
        n = self.add("Never name Elm Street School", "never_say", "general", True, "--term", "Elm Street School")
        self.add("Never name the school", "never_say", "general", False, "--term", "Oak School")
        def attempt():
            o = REPO / "my-data" / "o.json"
            o.write_text(json.dumps([op("replace_para", o=1, new="Ran workshops at elm  street school.")]))
            a = subprocess.run([sys.executable, "lib/apply_ops.py", "--source", str(SRC), "--ops", str(o), "--output", "output/n/x.docx"], cwd=REPO, capture_output=True)
            return a.returncode, subprocess.run([sys.executable, "lib/linter.py", "--ops", str(o)], cwd=REPO, capture_output=True).returncode
        self.assertEqual(attempt(), (0, 0))
        self.cli("kb.py", "confirm", "--ids", n)
        self.assertEqual(attempt(), (1, 1))
        shutil.rmtree(REPO / "output")
        shutil.rmtree(REPO / "my-data")

    def test_header_edit_is_reported_and_repairable(self):
        self.fresh()
        shutil.copy(REPO / "examples" / "filled" / "profile.md", REPO / "my-data")
        a = self.add("I planned the rainy day schedule alone", tenure="role-3")
        self.cli("kb.py", "confirm", "--ids", a)
        f = REPO / "my-data" / "kb" / "facts.json"
        f.write_text(f.read_text(encoding="utf-8").replace("2016 to 2018", "2016 to 2019"), encoding="utf-8")
        self.assertIn("retenure", self.cli("doctor.py"))
        self.assertEqual(self.digest({"role-3": [{"kb_id": a}]})[0]["unusable_kb_ids"], [a])
        self.cli("kb.py", "retenure", "--ids", a, "--tenure", "role-3")
        self.assertEqual(list(self.digest({"role-3": [{"kb_id": a}]})[1]()["facts"]), ["role-3"])

    def test_job_order_change_does_not_move_facts(self):
        self.fresh()
        a = self.add("I planned the rainy day schedule alone", tenure="role-3")
        self.cli("kb.py", "confirm", "--ids", a)
        st = extract_text.extract(str(SRC), True)
        for r in st["roles"]:
            r["key"] = f"role-{int(r['key'][5:]) + 1}"
        (TMP / "st.json").write_text(json.dumps(st), encoding="utf-8")
        self.assertEqual(list(self.digest({"role-3": [{"kb_id": a}]})[1]()["facts"]), ["role-4"])


class Rebuild(unittest.TestCase):
    J = {"name": "Kofi Example", "contact": "k@example.org", "sections": [
        {"title": "Experience", "jobs": [{"title": "Engineer", "employer": "Acme", "dates": "2021 - now", "bullets": ["Cut build time from 9 to 4 minutes."]}]},
        {"title": "Skills", "lines": ["Python, C++"]}]}
    S = "Kofi Example\nk@example.org\nAcme Engineer 2021 - now\nCut build time from 9 to 4 minutes.\nPython, C++\nA line left out."

    def build(self, j, ok):
        (REPO / "my-data").mkdir(exist_ok=True)
        out = REPO / "my-data" / "rebuilt.docx"
        out.unlink(missing_ok=True)
        (TMP / "j.json").write_text(json.dumps(j), encoding="utf-8")
        (TMP / "s.txt").write_text(self.S, encoding="utf-8")
        r = subprocess.run([sys.executable, "lib/build_resume.py", "build", "--json", str(TMP / "j.json"), "--source-text", str(TMP / "s.txt"),
                            "--out", "my-data/rebuilt.docx"], cwd=REPO, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual((r.returncode == 0, out.exists()), (ok, ok), r.stdout + r.stderr)
        return r.stdout, out

    def test_rebuild(self):
        msg, out = self.build(self.J, True)
        self.assertIn("A line left out.", msg)
        self.assertEqual(texts(out, "role-1"), ["Acme\t2021 - now", "Cut build time from 9 to 4 minutes."])
        self.assertTrue(validate.validate(str(out))[0])

    def test_rebuild_refuses_changes(self):
        for b in ("Cut build time from 4 to 9 minutes.", "Cut build time from 9 to 3 minutes.", "Led a team. Cut build time from 9 to 4 minutes.",
                  "Cut build time from 9 to 4 minutes. Cut build time."):
            j = json.loads(json.dumps(self.J))
            j["sections"][0]["jobs"][0]["bullets"] = [b]
            self.build(j, False)

    def test_rebuild_refuses_re_pairing(self):
        src = "Omar Example\nomar@example.org\nEngineer\nAcme\n2019 - 2024\nFixed lifts daily.\nWrote the manual.\nClerk\nBirch\n2015 - 2018\nFiled every form."
        job = lambda t, e, d, *b: {"title": t, "employer": e, "dates": d, "bullets": list(b)}
        doc = lambda *jobs, **k: {"name": "Omar Example", "contact": "omar@example.org", "sections": [{"title": "Experience", "jobs": list(jobs)}], **k}
        a, b = job("Engineer", "Acme", "2019 - 2024", "Fixed lifts daily.", "Wrote the manual."), job("Clerk", "Birch", "2015 - 2018", "Filed every form.")
        keep, self.S = self.S, src
        try:
            self.build(doc(a, b), True)
            for bad in (doc(job("Engineer", "Acme", "2019 - 2024", "Filed every form."), job("Clerk", "Birch", "2015 - 2018", "Fixed lifts daily.")),
                        doc(job("Engineer", "Acme", "2019 - 2024", "Fixed lifts daily.", "Wrote the manual.", "Filed every form."), job("Clerk", "Birch", "2015 - 2018")),
                        doc(job("Engineer", "Birch", "2019 - 2024"), job("Clerk", "Acme", "2015 - 2018")), doc(job("Engineer", "Acme", "2015 - 2024"), b),
                        doc(job("Clerk", "Acme", "2019 - 2024"), b), doc(b, a), doc(a, b, contact="omar.example@org"),
                        doc(job("Engineer", "Acme", "2019 - 2024", "Wrote the manual.", "Fixed lifts daily."), b),
                        {**doc(a, b), "sections": [{"title": "Operations Director", "lines": []}, *doc(a, b)["sections"]]},
                        doc(job("Experience Engineer", "Acme", "2019 - 2024"), b)):
                self.build(bad, False)
        finally:
            self.S = keep

    def test_text_and_overwrite(self):
        (REPO / "my-data").mkdir(exist_ok=True)
        f = REPO / "my-data" / "o.txt"
        f.unlink(missing_ok=True)
        a = [sys.executable, "lib/build_resume.py", "text", "--docx", str(SRC), "--out", "my-data/o.txt"]
        self.assertEqual(subprocess.run(a, cwd=REPO, capture_output=True).returncode, 0)
        self.assertIn("Camp Leader", f.read_text(encoding="utf-8"))
        self.assertNotEqual(subprocess.run(a, cwd=REPO, capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run([*a[:-1], "o.txt"], cwd=REPO, capture_output=True).returncode, 0)


class Cli(unittest.TestCase):
    def py(self, *a):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run([sys.executable, *a], cwd=REPO, capture_output=True, env=env)

    def test_non_ascii_output(self):
        f = build(p("\u0141ukasz"), p("a@b.co"), p("Skills", "Heading1"), p("One \u00b7 Two \u2192 Three"))
        r = self.py("lib/extract_text.py", str(f))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("\u2192", r.stdout.decode("utf-8"))

    def test_ats_before_and_after(self):
        k = TMP / "k.json"
        k.write_text(json.dumps([{"term": "evaluation", "grounded_synonym_in_resume": "feedback", "sections": ["role-1"]},
                                 {"term": "safeguarding"}, {"term": "grant applications"}]))
        _, o = run([op("insert_bullet", o=1, new="Ran evaluation of each workshop.")])
        md = TMP / "c.md"
        for a in (["before", "--docx", str(SRC), "--route", str(TMP / "r.json")], ["after", "--docx", str(o), "--source", str(SRC)]):
            r = self.py("lib/ats_coverage.py", *a, "--keywords", str(k), "--out", str(md))
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("AFTER: 2 of 3", md.read_text(encoding="utf-8"))

    def test_ats_short_terms(self):
        f = build(p("N"), p("a@b.co"), p("Skills", "Heading1"), p("C++, R&amp;D, net revenue, go to market, AI, KPIs, CI/CD"))
        rows = {r["term"]: r["status"] for r in ats_coverage.classify(
            [{"term": t} for t in ("C", "R", ".NET", "Go", "C++", "AI", "KPI", "CI/CD", "go to market")], str(f))}
        self.assertEqual([t for t, s in rows.items() if s == "PRESENT"], ["C++", "AI", "KPI", "CI/CD", "go to market"])

    def test_output_must_be_ignored_by_git(self):
        o = TMP / "ops.json"
        o.write_text(json.dumps([op("replace_para", o=1, new="Aaa.")]))
        for out, ok in (("templates/x.docx", False), ("x.docx", False), ("output/a/x.docx", True)):
            r = self.py("lib/apply_ops.py", "--source", str(SRC), "--ops", str(o), "--output", out)
            self.assertEqual(r.returncode == 0, ok, r.stderr)
            self.assertEqual((REPO / out).exists(), ok)
        shutil.rmtree(REPO / "output")

    def test_setup_and_doctor(self):
        D = REPO / "my-data"
        shutil.rmtree(D, ignore_errors=True)
        doc = lambda: self.py("lib/doctor.py")
        self.assertIn(b"setup.py", doc().stdout)
        self.assertEqual(self.py("setup.py").returncode, 0)
        out = doc().stdout.decode()
        self.assertIn("NOT READY", out)
        self.assertIn("profile.md is still the blank template", out)
        E = REPO / "examples" / "filled"
        shutil.copy(E / "master-resume.docx", D)
        self.assertIn(b"NOT READY", doc().stdout)
        shutil.copy(E / "profile.md", D)
        r = doc()
        self.assertEqual(r.returncode, 0, r.stdout.decode())
        self.assertIn(b"No facts beyond the resume", r.stdout)
        shutil.copy(E / "career-kb.md", D / "kb")
        self.assertNotIn(b"No facts beyond", doc().stdout)
        self.py("setup.py")
        self.assertEqual((D / "profile.md").read_bytes(), (E / "profile.md").read_bytes())
        table = build(p("N"), p("a@b.co"), p("Experience", "Heading1"), f'<w:tbl><w:tr><w:tc>{p("Job in a table")}</w:tc></w:tr></w:tbl>', p(""))
        for bad in (table, build(p("N"), p("a@b.co"), p("No styles at all", bold=True), p("x", li=True)),
                    build(p("N"), p("a@b.co"), p("Experience", "Heading1"), p("Job without header", li=True))):
            shutil.copy(bad, D / "master-resume.docx")
            self.assertIn(b"NOT READY", doc().stdout)
        shutil.copy(E / "master-resume.docx", D)
        t = REPO / "templates" / "my-data" / "profile.md"
        keep = t.read_bytes()
        t.write_text("my real pay")
        self.assertIn(b"templates/my-data/profile.md was changed", doc().stdout)
        t.write_bytes(keep)
        extra = REPO / "examples" / "filled" / "mine.md"
        extra.write_text("x")
        self.assertIn(b"does not belong there", doc().stdout)
        extra.unlink()
        self.assertEqual(doc().returncode, 0, doc().stdout)
        for bad in ("# Profile\n", "x", "- TARGET_BAND: [level]\n- HOME_LOCATION: Here\n- FLOOR: 000,000\n",
                    "- TARGET_BAND: < level >\n- HOME_LOCATION: TBD\n", "- TARGET_BAND:\n- HOME_LOCATION: Here\n"):
            (D / "profile.md").write_text(bad)
            self.assertIn(b"NOT READY", doc().stdout, bad)
        shutil.copy(E / "profile.md", D)
        c = D / "config.json"
        keep = c.read_text()
        for bad in ('{"style": null}', '{"a": 1,}', '[]', '{"style": {"skills_min": "5"}}', '{"candidate_file_name": "../../x"}', '{"headline": "Not there"}'):
            c.write_text(bad)
            r = doc()
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertNotIn(b"Traceback", r.stderr, bad)
        c.write_text(keep)
        self.assertEqual(doc().returncode, 0)
        shutil.rmtree(D)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=1)
