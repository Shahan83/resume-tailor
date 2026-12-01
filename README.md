# Resume Tailor Tool

A Claude Code tool that tailors your Word resume to a job description without inventing anything. Word document in, Word document out, formatting kept.

## How it works

1. **Preflight.** Checks that your files are filled in and your resume layout can be read. Stops if not.
2. **Fit score.** Rates the job out of 100 and waits for your go ahead.
3. **Gap map.** Compares the job to your resume and pulls relevant facts from your career notes. You approve each new fact before it is used.
4. **Write and verify.** Writer agents propose edits. Separate verifier agents and a Python linter reject anything ungrounded.
5. **Apply.** Scripts edit the `.docx` directly and report keyword coverage before and after.

Skills you do not have are reported as gaps. Scripts only let edits touch job bullets, the summary, skills lines and project descriptions. Names, contact details, employers, job titles, dates and the education and certification sections cannot be edited. Qualifications mentioned inside your summary or skills are protected only when the wording makes them recognisable, so check those lines.

## Requirements

- [Claude Code](https://claude.com/claude-code)
- Python 3.10 or newer, no packages to install (use `python3` if `python` is not found)

## Setup

```
git clone <this repo>
cd <repo folder>
claude
```

Then type `/resume-setup`. It creates `my-data/`, reads your resume, asks about 20 short questions and saves your answers in your own words. Groups 1 and 2 are enough to start, the rest makes results better. Nothing is used until you have seen it in a list and confirmed it. If your resume layout cannot be read, setup offers to rebuild it word for word.

Run `/resume-setup` again any time to add more.

Prefer to do it by hand? Run `python setup.py`, replace `my-data/master-resume.docx`, fill in `my-data/profile.md`, then run `python lib/doctor.py` until it prints `READY`.

| File in `my-data/` | What goes in it | Needed? |
| --- | --- | --- |
| `master-resume.docx` | Your resume | Yes |
| `profile.md` | Target level, location, pay floor, career arc | Yes |
| `kb/facts.json` | What you told the tool, in your words. Managed by `lib/kb.py` | Built by setup |
| `kb/career-kb.md` | Anything you would rather write yourself | Optional |
| `candidate-rules.md` | Things that must never be overstated or named | Optional |
| `config.json` | Output file name and style settings | Optional |
| `kb/` (other files), `bank/` | Extra notes and reserve skills | Optional |
| `history/` | Written by the tool | Leave alone |

`examples/filled/` shows completed files for a fictional person.

## How it remembers

When you tell it something new while tailoring ("I also ran the volunteer rota"), it saves your exact words as pending. At the end of the session it shows the list and asks which to keep. Confirmed facts are available to every later job. "I have not done that" and "do not say that" are remembered too. Names and figures you rule out are blocked by script, longer wishes are checked by the verifier. There are no background hooks: you always see the list first.

## Resume layout

- Section titles use the Word style **Heading 1** (Summary, Experience, Skills, Education and so on).
- Each job starts with one of these, followed by a bulleted list:
  - a bold title line, then a line with employer, tab, dates
  - one bold line with `|` or a tab in it
  - a Heading 2 or Heading 3 line
- Bullets use Word's own bullet list, not typed dots.
- No text in tables, text boxes or content controls. PDF is not supported, save as `.docx` first.
- To let the tool edit the headline under your name, copy its exact text into `headline` in `my-data/config.json`.

## Use

Run `claude` in this folder, type `/tailor-resume` and paste a job description. Results land in `output/<company>-<jobtitle>/`. Always open the result in Word before you send it.

## Privacy

Git ignores everything in this folder except the tool's own files, so your resume, notes and job descriptions are not committed. Do not type personal data into `templates/`, `examples/`, `rules/` or `agents/`, because git tracks those. Your resume, notes and the job description are sent to Claude when you run the tool. If you set a pay floor, the job title and company may be sent to web search, and you are asked first.

## Known limits

- No page count check.
- Paragraphs that contain a link, image, line break, tab or footnote are left for you to edit by hand.
- The scripts check where edits land and which facts were approved. Whether a reworded bullet is still true is judged by the verifier agent, so read every change before you send the file.
- Resume conventions in `rules/` are opinionated. Style settings live in `my-data/config.json`.

## Tests

```
python tests/test_core.py
```

## License

MIT
